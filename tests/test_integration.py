import json
from pathlib import Path
import unittest

from integration import berths, flow, geometry, handoff, lowwater, observations, permits, pumps, wire


FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'


def load(name):
    path = FIXTURES / name
    if path.suffix == '.ndjson':
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]
    return json.loads(path.read_text(encoding='utf-8'))


class WireTests(unittest.TestCase):
    def test_gateways_each_close_their_own_frames(self):
        rows = load('gateway-rx.json')
        received = wire.frames_by_receive(rows)
        west = [frame for _, gateway, frame in received if gateway == 'dock-west']
        new = [frame for _, gateway, frame in received if gateway == 'dock-new']
        self.assertIn(wire.LegacyFrame(17, 0, 7, 1052), new)
        self.assertNotIn(wire.LegacyFrame(17, 0, 7, 1052), west)

    def test_corrupted_crc_is_skipped_not_trusted(self):
        good = (FIXTURES / 'corridor-order.bin').read_bytes()[:24]
        broken = bytearray(good)
        broken[5] ^= 0xFF
        with self.assertRaises(wire.WireError):
            wire.legacy_tickets(bytes(broken))

    def test_survey_frames_decode_with_quality(self):
        scans = wire.survey_scans((FIXTURES / 'road-profiles.bin').read_bytes())
        self.assertEqual([scan['scan'] for scan in scans], [13, 14, 15])
        self.assertEqual(scans[1]['samples'][3]['quality'], 0)


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.stations = load('stations.json')
        self.switchover = load('switchover.json')

    def test_restart_zeroes_cycle_but_changes_tick(self):
        frames = wire.legacy_frames([(FIXTURES / 'evening-cache.bin').read_bytes()])
        groups = observations.split_boots(frames)
        self.assertEqual(len(groups), 1)
        wrapped = [wire.LegacyFrame(17, 65535, 5000, 1043),
                   wire.LegacyFrame(17, 0, 6000, 1045)]
        self.assertEqual(len(observations.split_boots(wrapped)), 1)

    def test_evening_cache_and_online_cover_one_site(self):
        cache = wire.legacy_frames([(FIXTURES / 'evening-cache.bin').read_bytes()])
        online = wire.legacy_frames([(FIXTURES / 'evening-online.bin').read_bytes()])
        samples = observations.legacy_series(
            cache + online, node=17, setup=self.stations['setup'], clock=[],
            assignment=self.stations['assignment'],
            forced_calibration=self.switchover['legacy_clock']['calibration'],
            offset=tuple(self.switchover['legacy_clock']['offset']))
        self.assertEqual(len(samples), 12)
        runs = observations.coverage(samples, max_gap_ms=1500)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]['calibration'], 'A17-s1')

    def test_new_probe_uses_its_own_setup_boot(self):
        rows = wire.modern_rows((FIXTURES / 'evening-modern.ndjson').read_text(encoding='utf-8'))
        samples = observations.modern_series(rows, self.switchover['modern_clock'],
                                             self.stations['assignment'])
        self.assertTrue(all(row['calibration'] in {'u3-1', 'bx9-1'} for row in samples))
        self.assertEqual({row['point'] for row in samples}, {'path-cut', 'under-west'})

    def test_new_probe_rows_without_clock_are_dropped(self):
        rows = wire.modern_rows((FIXTURES / 'evening-modern.ndjson').read_text(encoding='utf-8'))
        clock = [entry for entry in self.switchover['modern_clock'] if entry['node'] == 'U3']
        samples = observations.modern_series(rows, clock, self.stations['assignment'])
        self.assertEqual({row['point'] for row in samples}, {'path-cut'})


class LowWaterTests(unittest.TestCase):
    def test_error_bound_breaks_low_water(self):
        rule = {'point': 'p', 'low_mm': 32, 'duration_ms': 4000, 'max_gap_ms': 1000}
        samples = [{'at': t, 'depth_mm': 30, 'error_mm': 3} for t in range(0, 6000, 1000)]
        verdict = lowwater.judge(samples, rule, witness_at=[{'at': 3000, 'depth_mm': 30}])
        self.assertFalse(verdict.ok)
        self.assertIn('误差上界', verdict.reasons[0])

    def test_gap_breaks_continuity(self):
        rule = {'point': 'p', 'low_mm': 40, 'duration_ms': 4000, 'max_gap_ms': 1000}
        samples = ([{'at': t, 'depth_mm': 20} for t in range(0, 3000, 1000)]
                   + [{'at': 6000, 'depth_mm': 20}, {'at': 7000, 'depth_mm': 20}])
        longest = lowwater.running_windows(samples, rule)
        self.assertEqual([len(window) for window in longest], [3, 2])
        verdict = lowwater.judge(samples, rule, witness_at=[{'at': 7000, 'depth_mm': 20}])
        self.assertFalse(verdict.ok)
        self.assertIn('不足 4000 ms', verdict.reasons[0])

    def test_witness_must_be_inside_and_carry_depth(self):
        rule = {'point': 'p', 'low_mm': 40, 'duration_ms': 2000, 'max_gap_ms': 1000}
        samples = [{'at': t, 'depth_mm': 20} for t in range(0, 5000, 1000)]
        verdict = lowwater.judge(samples, rule, witness_at=[{'at': 9000}])
        self.assertFalse(verdict.ok)
        self.assertIn('见证不在本区间内', verdict.reasons)


class HandoffTests(unittest.TestCase):
    def test_two_radio_tasks_do_not_share_a_slot(self):
        plan = handoff.plan_handoff(
            window=(12000, 17000), slot_ms=1000,
            tasks=[handoff.Task('read_old_cache', 'under-east', 3),
                   handoff.Task('backup_clock_sync', 'under-west', 3)],
            walk_ms={'under-east': 2100, 'under-west': 2600},
            priority=['read_old_cache', 'backup_clock_sync'])
        first, second = plan['chosen_order']
        self.assertTrue(first.done)
        self.assertFalse(second.done)
        self.assertLessEqual(first.end_ms, 17000)
        self.assertGreater(second.start_ms, first.end_ms)

    def test_both_cannot_fit_the_window(self):
        summary = handoff.fits(window=(12000, 17000), slot_ms=1000, old_frames=5,
                               frames_per_slot=2, backup_slots=3, workers=1)
        self.assertTrue(summary['one_at_a_time'])
        self.assertFalse(summary['both_serial'])


class PermitTests(unittest.TestCase):
    def test_unknown_epoch_is_preserved_not_guessed(self):
        order = load('corridor-order.json')
        raw = wire.legacy_tickets((FIXTURES / 'corridor-order.bin').read_bytes())
        tickets = permits.resolve_tickets(raw, current_epoch=order['epoch'],
                                          codes=order['codes'],
                                          offset=tuple(order['local_common_offset']))
        stale = [ticket for ticket in tickets if ticket.mode == 2][0]
        self.assertFalse(stale.recognized)
        self.assertIsNone(stale.route)

    def test_retreat_entry_cannot_take_a_new_berth(self):
        ledger = permits.Ledger()
        ledger.open_entry('van-2', route='north-link', ticket='gate-A-95',
                          entered_at=(54512, 54524))
        ledger.note_unload('van-2', stop='drop-A', crates=['BX-41'])
        ledger.grant_retreat('van-2', witness='west-warden-92')
        with self.assertRaises(permits.PermitError):
            ledger.assign_berth('van-2', stop='spur-C')

    def test_unload_requires_actual_entry(self):
        ledger = permits.Ledger()
        ledger.open_entry('van-3', route='footpath', ticket='gate-B-77',
                          entered_at=(64090, 64095))
        with self.assertRaises(KeyError):
            ledger.note_unload('van-4', stop='drop-B', crates=['X'])


class FlowTests(unittest.TestCase):
    def test_net_requires_both_ports_on_the_same_channel(self):
        rows = flow.intervals(load('safe-bypass-intervals.ndjson'))
        inlet = [row for row in rows if row.port == 'I2'][0]
        outlet = [row for row in rows if row.port == 'O2'][0]
        old = [row for row in rows if row.port == 'O1'][0]
        self.assertIsNotNone(flow.net(inlet, outlet))
        self.assertIsNone(flow.net(inlet, old))
        self.assertIsNone(flow.net(old, outlet))
        self.assertIsNone(flow.net(inlet, inlet))

    def test_disjoint_intervals_have_no_window(self):
        left = flow.Interval('inlet', 'I2', 'outer-bend', 'safe-bypass',
                             (66017, 66020), (66432, 66437), 7.8, 8.3)
        right = flow.Interval('outlet', 'O2', 'outer-bend', 'safe-bypass',
                              (66441, 66452), (66930, 66935), 11.7, 12.4)
        self.assertIsNone(flow.usable_window(left, right))

    def test_bilateral_chain_requires_both_edges_to_touch(self):
        rows = flow.intervals(load('safe-bypass-intervals.ndjson'))
        chain = flow.bilateral_chain(rows)
        self.assertEqual(len(chain), 2)
        for block in chain:
            self.assertEqual(block['segments'], 1)
        # 第二轮进口止于 67014、出口止于 66935，两端都未与下一段相接。
        self.assertEqual(chain[1]['inlet_bounds'][1], [67010, 67014])

    def test_locked_offers_must_overlap(self):
        summary = flow.locked_bounds(load('locked-flow-offers.ndjson'))
        self.assertFalse(summary['ok'])
        self.assertEqual(summary['usable'], [66031, 66915])


class GeometryTests(unittest.TestCase):
    def test_side_blocked_scan_does_not_count_as_measured(self):
        scans = wire.survey_scans((FIXTURES / 'road-profiles.bin').read_bytes())
        bands = [geometry.Band(-98, -72), geometry.Band(72, 98)]
        blocked = scans[1]['samples']
        verdict = geometry.bands_covered(blocked, bands, radius_cm=7)
        self.assertFalse(verdict['covered'])
        self.assertFalse(verdict['bands'][1]['covered'])

    def test_wide_frame_needs_samples_across_the_whole_band(self):
        scans = wire.survey_scans((FIXTURES / 'road-profiles.bin').read_bytes())
        wide = [geometry.Band(-116, -102), geometry.Band(102, 116)]
        for scan in scans:
            self.assertFalse(geometry.bands_covered(scan['samples'], wide,
                                                    radius_cm=7)['covered'])
        narrow = [geometry.Band(-98, -72), geometry.Band(72, 98)]
        same = geometry.bands_covered(scans[2]['samples'], narrow, radius_cm=7)
        self.assertTrue(same['covered'])

    def test_static_reader_only_when_stopped(self):
        rows = load('survey-case.json')['static_native']
        usable = geometry.static_only(rows)
        self.assertEqual([row['tick'] for row in usable], [50])


class PumpTests(unittest.TestCase):
    def test_stage_flow_must_match_target_pipe(self):
        checks = load('stage-checks.json')
        report = pumps.check_scenario(checks['pump_scenarios'][0], checks['pipes'],
                                      checks['reports'])
        self.assertTrue(report['complete'])
        self.assertEqual([entry['pipe'] for entry in report['entered']],
                         ['mobile-run-4', 'mobile-run-5', 'mobile-run-5'])

    def test_old_stage_does_not_vouch_for_new_outlet(self):
        checks = load('stage-checks.json')
        verdict = pumps.check_bypass({'pipe': 'mobile-run-4'}, 'mobile-run-5', checks['pipes'])
        self.assertFalse(verdict['ok'])
        self.assertIn('旧输出管', verdict['reason'])


class BerthTests(unittest.TestCase):
    def test_cargo_cannot_be_counted_at_two_stations(self):
        yard = berths.Yard()
        yard.unload(station='drop-A', stop='drop-A', ids=['BX-41', 'BX-42', 'BX-56'], at=58690)
        with self.assertRaises(berths.BerthError):
            yard.unload(station='spur-C', stop='spur-C', ids=['BX-41'], at=59940)

    def test_transfer_needs_receiving_feedback(self):
        yard = berths.Yard()
        yard.unload(station='drop-A', stop='drop-A', ids=['BX-41'], at=58690)
        yard.transfer(ids=['BX-41'], from_station='drop-A', to_station='spur-C',
                      received_at=59500, by='shift-pallet-7')
        self.assertEqual(yard.locations(['BX-41'])[0]['counted'], False)
        yard.receive(ids=['BX-41'], station='spur-C', at=60330)
        self.assertEqual(yard.locations(['BX-41'])[0]['counted'], True)

    def test_full_berth_queues(self):
        stops = {'drop-B': berths.Stop('drop-B', 'footpath', 64500, 1, occupied=1)}
        verdict = berths.admit(stops, stop='drop-B', at=64090, width_cm=269, required_cm=250)
        self.assertFalse(verdict['ok'])
        self.assertTrue(verdict['queue'])


if __name__ == '__main__':
    unittest.main()


class StationTests(unittest.TestCase):
    def test_merge_requires_verified_origin_and_datum(self):
        from integration import stations
        left = {'station': 'drop-A', 'reference_id': 'yard-b7', 'start_ms': 0, 'end_ms': 5000,
                'low_mm': 10, 'high_mm': 25, 'datum_mm': 0, 'calibration': 'A17-s1'}
        right = {'station': 'drop-A', 'reference_id': 'yard-b7', 'start_ms': 6000,
                 'end_ms': 9000, 'low_mm': 12, 'high_mm': 20, 'datum_mm': 0,
                 'calibration': 'BX9'}
        merged = stations.merge_intervals(left, right, station='drop-A', datum_mm=0,
                                          max_gap_ms=2000)
        self.assertTrue(merged['ok'])
        moved = dict(right, datum_mm=-19)
        self.assertFalse(stations.merge_intervals(left, moved, station='drop-A',
                                                  datum_mm=0, max_gap_ms=2000)['ok'])
        late = dict(right, start_ms=8000)
        self.assertFalse(stations.merge_intervals(left, late, station='drop-A',
                                                  datum_mm=0, max_gap_ms=2000)['ok'])

    def test_old_zero_does_not_carry_over_without_measurement(self):
        from integration import stations
        moved = stations.gauge_relocation(old_zero_mm=0, new_mark_mm=128,
                                          measured_surface_mm=145, tolerance_mm=3)
        self.assertFalse(moved['ok'])
        kept = stations.gauge_relocation(old_zero_mm=0, new_mark_mm=128,
                                         measured_surface_mm=130, tolerance_mm=3)
        self.assertTrue(kept['ok'])


class RoutingTests(unittest.TestCase):
    def test_in_transit_rise_blocks_wide_vehicle(self):
        from integration import routing
        geo = load('portable-geometry.json')
        network = routing.arcs(geo['arcs'])
        wide = routing.plan(arcs_list=network, source='spur-C', target='drop-B',
                            van_width_cm=252, depart_at=62000, speed_m_per_ms=0.24,
                            changes=geo['in_transit_changes'],
                            open_sections={'path-cut', 'footpath'},
                            berth_free=True, berth_until=65300, work_ms=300)
        self.assertEqual(wide['routes'], [])
        narrow = routing.plan(arcs_list=network, source='spur-C', target='drop-B',
                              van_width_cm=210, depart_at=62000, speed_m_per_ms=0.24,
                              changes=geo['in_transit_changes'],
                              open_sections={'path-cut', 'footpath'},
                              berth_free=True, berth_until=65300, work_ms=300)
        self.assertTrue(any(route['ok'] for route in narrow['routes']))

    def test_closure_deadline_blocks_late_departure(self):
        from integration import routing
        geo = load('portable-geometry.json')
        network = routing.arcs(geo['arcs'])
        late = routing.plan(arcs_list=network, source='depot', target='drop-A',
                            van_width_cm=252, depart_at=58700, speed_m_per_ms=0.24,
                            changes=geo['in_transit_changes'],
                            open_sections={'north-link'}, berth_free=True,
                            berth_until=61000, work_ms=300)
        self.assertEqual(late['routes'], [])


class RecoveryTests(unittest.TestCase):
    def test_gate_direction_waits_for_old_vehicle(self):
        from integration import recovery
        data = load('interlock-recovery.json')
        first = recovery.gate_open_requires(
            old_vehicle=data['old_vehicle'], new_vehicle=data['new_vehicle'],
            hydraulics=data['local_hydraulics'], witness=data['old_vehicle'])
        self.assertFalse(first['ok'])
        self.assertEqual(first['gate_from'], 'return-spur-C')
        later = recovery.recheck_after_clear(
            old_vehicle=data['old_vehicle'], new_vehicle=data['new_vehicle'],
            hydraulics=data['local_hydraulics'])
        self.assertTrue(later['ok'])
        self.assertEqual(later['gate_from'], 'new-S1')

    def test_local_cut_uses_pump_contact(self):
        from integration import recovery
        contacts = wire.pump_contacts((FIXTURES / 'pump-contact.bin').read_bytes())
        state = recovery.pump_local_stop(contacts)
        self.assertTrue(state['locally_cut'])
        self.assertFalse(state['can_reopen'])

    def test_reconcile_reports_new_ticket_after_restart(self):
        from integration import recovery
        round_ = recovery.reconcile_round(
            pump_state={'contact': 'old-drain', 'epoch': 1, 'locally_applied': []},
            gate_state={'contact': 'closed', 'epoch': 2, 'locally_applied': []},
            old_operations=[{'panel': 'pump', 'operation': 'drain',
                             'action': 'detour-drain'}])
        self.assertEqual(round_['operations'][0]['state'], 'needs-new-ticket')


class LowWaterSelectionTests(unittest.TestCase):
    def test_witness_selects_the_qualifying_window(self):
        rule = {'point': 'p', 'low_mm': 40, 'duration_ms': 4000, 'max_gap_ms': 1000}
        samples = ([{'at': t, 'depth_mm': 20} for t in range(0, 5000, 1000)]
                   + [{'at': t, 'depth_mm': 20} for t in range(9000, 14000, 1000)])
        verdict = lowwater.judge(samples, rule, witness_at=[
            {'at': 12000, 'depth_mm': 20, 'witness': 'gauge-2'}])
        self.assertTrue(verdict.ok)
        self.assertEqual(verdict.start_ms, 9000)
        self.assertEqual(verdict.end_ms, 13000)
        self.assertEqual(verdict.witness, 'gauge-2')
        no_witness = lowwater.judge(samples, rule)
        self.assertFalse(no_witness.ok)
        self.assertIn('缺少独立值守见证', no_witness.reasons)
