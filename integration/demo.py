"""汇总可运行的联调报告。

    python -m integration.demo

每节给出依据和结论；被拒的选项也保留，便于核对“当时为什么没走那条路”。
"""

from __future__ import annotations

import json
from pathlib import Path

from . import (berths, flow, geometry, handoff, hydraulics, lowwater, observations,
               permits, pumps, recovery, routing, wire)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'fixtures'


def load(name: str):
    path = FIXTURES / name
    if path.suffix == '.json':
        return json.loads(path.read_text(encoding='utf-8'))
    if path.suffix == '.ndjson':
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]
    if path.suffix == '.csv':
        import csv
        with path.open(encoding='utf-8', newline='') as handle:
            return list(csv.DictReader(handle))
    raise ValueError(f'不支持的文件类型: {name}')


def observe() -> dict:
    stations = load('stations.json')
    rules = load('routes.json')['rules']
    switchover = load('switchover.json')

    received = wire.frames_by_receive(load('gateway-rx.json'))
    frames = [frame for _, _, frame in received]
    old_cache = wire.legacy_frames([(FIXTURES / 'evening-cache.bin').read_bytes()])
    online = wire.legacy_frames([(FIXTURES / 'evening-online.bin').read_bytes()])
    series = observations.legacy_series(
        frames, node=17, setup=stations['setup'], clock=stations['clock'],
        labels={0: 'A17-early', 1: 'A17-late'}, assignment=stations['assignment'])
    evening = observations.legacy_series(
        old_cache + online, node=17, setup=stations['setup'], clock=[],
        assignment=stations['assignment'],
        forced_calibration=switchover['legacy_clock']['calibration'],
        offset=tuple(switchover['legacy_clock']['offset']))
    modern = observations.modern_series(
        wire.modern_rows((FIXTURES / 'evening-modern.ndjson').read_text(encoding='utf-8')),
        switchover['modern_clock'], stations['assignment'])
    witnesses = observations.walkable(
        switchover['field_samples'], switchover['watch_assignments'],
        start_ms=switchover['start_common_ms'], end_ms=switchover['observations_end_ms'],
        tolerance_ms=stations['handoff']['point_tolerance_ms'])
    witnessed = [{'point': row['point'], 'at': row['at'], 'depth_mm': row['depth_mm'],
                  'error_mm': 0} for row in witnesses]
    max_gap = {rule['point']: rule['max_gap_ms'] for rule in rules}
    verdicts = lowwater.continuous(series + evening + modern + witnessed, rules, witnesses)
    return {'day_samples': len(series), 'evening_samples': len(evening),
            'modern_samples': len(modern),
            'coverage': [observations.coverage(
                [row for row in evening if row['point'] == point],
                max_gap_ms=max_gap[point]) for point in max_gap],
            'witnesses': witnesses,
            'verdicts': [verdict.as_dict() for verdict in verdicts]}


def handoff_plan() -> dict:
    stations = load('stations.json')
    switchover = load('switchover.json')
    data = stations['handoff']
    tasks = [handoff.Task(row['need'], row['point'], row['slots'])
             for row in switchover['pending']]
    walk_ms = {row['point']: row['walk_ms'] for row in switchover['worker']['routes']}
    planned = handoff.plan_handoff(
        window=tuple(data['overlap']), slot_ms=data['slot_ms'], tasks=tasks,
        walk_ms=walk_ms, priority=[row['need'] for row in switchover['pending']])
    return {'feasibility': handoff.fits(
        window=tuple(data['overlap']), slot_ms=data['slot_ms'],
        old_frames=data['old_frames'], frames_per_slot=data['frames_per_slot'],
        backup_slots=data['backup_sync_slots'], workers=len(data['workers'])),
        'solo_options': [{'task': plan.name, 'point': plan.point,
                          'start_ms': plan.start_ms, 'end_ms': plan.end_ms,
                          'done': plan.done} for plan in planned['alternatives']],
        'serial': [{'task': plan.name, 'point': plan.point, 'start_ms': plan.start_ms,
                    'end_ms': plan.end_ms, 'done': plan.done, 'reason': plan.reason}
                   for plan in planned['chosen_order']],
        'deferred': [plan.name for plan in planned['chosen_order'] if not plan.done]}


def permit_rows() -> dict:
    order = load('corridor-order.json')
    raw = wire.legacy_tickets((FIXTURES / 'corridor-order.bin').read_bytes())
    tickets = permits.resolve_tickets(
        raw, current_epoch=order['epoch'], codes=order['codes'],
        offset=tuple(order['local_common_offset']))
    journal = load('legacy-route-journal.json')
    offset = (journal['time_basis']['local_to_common_lo_ms'],
              journal['time_basis']['local_to_common_hi_ms'])
    entries = [{'journal': row['journal_id'], 'van': row['van'], 'kind': row['kind'],
                'route': row['route'], 'at_ms': [row['local_ms'] + offset[0],
                                                 row['local_ms'] + offset[1]]}
               for row in journal['records']]
    return {'tickets': [{'id': ticket.id, 'vehicle': ticket.vehicle,
                         'route': ticket.route, 'mode': ticket.mode,
                         'recognized': ticket.recognized,
                         'issued': list(ticket.issued),
                         'expires': list(ticket.expires)} for ticket in tickets],
            'journal': entries,
            'positions': [{'vehicle': f"van-{row['vehicle']}", 'gate': row['gate'],
                           'at': row['at']} for row in order['position_samples']],
            'usage': order['terminal_usage']}


def flow_rows() -> dict:
    rows = flow.intervals(load('safe-bypass-intervals.ndjson'))
    offers = load('locked-flow-offers.ndjson')
    return {'bilateral': flow.covered_pairs(rows),
            'chain': flow.bilateral_chain(rows),
            'locked': flow.locked_bounds(offers)}


def survey() -> dict:
    case = load('survey-case.json')
    scans = wire.survey_scans((FIXTURES / 'road-profiles.bin').read_bytes())
    bands = [geometry.Band(*pair) for pair in case['wheel_bands_cm']]
    radius = case['sampling_radius_cm']['evidence_radius_per_valid_point']
    rows = []
    for scan in scans:
        coverage = geometry.bands_covered(scan['samples'], bands, radius_cm=radius)
        rows.append({'scan': scan['scan'], 'covered': coverage['covered'],
                     'bands': coverage['bands'],
                     'usable_width_cm': geometry.usable_width(scan['samples'], radius_cm=radius)})
    return {'scans': rows, 'static_usable': geometry.static_only(case['static_native']),
            'request': load('survey-recheck.json')}


def flows_and_pumps() -> dict:
    checks = load('stage-checks.json')
    reports = [pumps.check_scenario(scenario, checks['pipes'], checks['reports'])
               for scenario in checks['pump_scenarios'] if scenario.get('targets')]
    return {'scenarios': reports,
            'elevation': checks['elevation_records']}


def yard() -> dict:
    loading = load('loading.json')
    stops = {row['id']: berths.Stop(row['id'], row['section'], row['valid_until'],
                                    row['berths']) for row in loading['stops']}
    for row in loading['actual_berth_inputs']:
        stops[row['stop']].occupied = row['occupied']
    return {'admissions': [
        berths.admit(stops, stop='drop-A', at=58690,
                     width_cm=loading['actual_widths_cm']['north-lane'],
                     required_cm=loading['bay_limits'][0]['van_min_clear_width_cm']),
        berths.admit(stops, stop='drop-B', at=64090,
                     width_cm=loading['actual_widths_cm']['cross-lane'],
                     required_cm=loading['bay_limits'][1]['van_min_clear_width_cm'])]}


def routes() -> dict:
    geo = load('portable-geometry.json')
    network = routing.arcs(geo['arcs'])
    open_sections = {'north-link', 'footpath', 'west-exit', 'path-cut'}
    appointment = load('field-width-appointments.json')
    scans = wire.survey_scans((FIXTURES / 'road-profiles.bin').read_bytes())
    radius = load('survey-case.json')['sampling_radius_cm']['evidence_radius_per_valid_point']
    answers = []
    for van in appointment['candidate_orders']:
        bands = [geometry.Band(low, high) for low, high in van['needs_wheel_bands']]
        proof = [scan for scan in scans
                 if geometry.bands_covered(scan['samples'], bands, radius_cm=radius)['covered']]
        if not proof:
            answers.append({'van': van['van'], 'allowed': False,
                            'reason': '该轮架未在两条轮带上取得实测，须现场补采'})
            continue
        plan = routing.plan(
            arcs_list=network, source='depot', target='drop-B',
            van_width_cm=van['min_width_cm'], depart_at=62000,
            speed_m_per_ms=0.24, changes=geo['in_transit_changes'],
            open_sections=open_sections, berth_free=True, berth_until=65300,
            work_ms=300)
        answers.append({'van': van['van'], 'proof_scan': proof[0]['scan'],
                        'allowed': any(route['ok'] for route in plan['routes']),
                        'routes': plan['routes']})
    return {'appointment': appointment['room_input'], 'answers': answers}


def water_balance() -> dict:
    levels = load('balance-followup.json')['common_baseline']
    return {'outer_bend': hydraulics.bounds_under_datum(
        tuple(levels['direct_level_mm']), datum_mm=0.0,
        area_m2=tuple(levels['surface_m2'])),
        'legacy_rows': hydraulics.rows_to_legacy([
            {'reach': 'east-historic', 'at_ms': 2644, 'lower_l': 4.2,
             'upper_l': 5.6, 'route_revision': 'old-r4'},
            {'reach': 'west-historic', 'at_ms': 2691, 'lower_l': 2.2,
             'route_revision': 'old-r4'}])}


def interlock() -> dict:
    recovery_data = load('interlock-recovery.json')
    contacts = wire.pump_contacts((FIXTURES / 'pump-contact.bin').read_bytes())
    first = recovery.gate_open_requires(
        old_vehicle=recovery_data['old_vehicle'],
        new_vehicle=recovery_data['new_vehicle'],
        hydraulics=recovery_data['local_hydraulics'], witness=recovery_data['old_vehicle'])
    later = recovery.recheck_after_clear(
        old_vehicle=recovery_data['old_vehicle'],
        new_vehicle=recovery_data['new_vehicle'],
        hydraulics=recovery_data['local_hydraulics'])
    return {'local_stop': recovery.pump_local_stop(contacts),
            'first_request': first, 'after_clear': later,
            'recovery_round': recovery.reconcile_round(
                pump_state={'contact': 'detour-drain', 'epoch': 1, 'locally_applied': [
                    {'operation': 'yard-night-17/drain', 'action': 'detour-drain', 'epoch': 1}]},
                gate_state={'contact': 'closed', 'epoch': 2, 'locally_applied': []},
                old_operations=[
                    {'panel': 'pump', 'operation': 'yard-night-17/drain',
                     'action': 'detour-drain'},
                    {'panel': 'gate', 'operation': 'yard-night-17/out',
                     'action': 'return-spur-C'}])}


def report() -> dict:
    return {'observe': observe(), 'handoff': handoff_plan(), 'permits': permit_rows(),
            'flow': flow_rows(), 'survey': survey(), 'pumps': flows_and_pumps(),
            'yard': yard(), 'routes': routes(), 'water_balance': water_balance(),
            'interlock': interlock()}


def main() -> None:
    print(json.dumps(report(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
