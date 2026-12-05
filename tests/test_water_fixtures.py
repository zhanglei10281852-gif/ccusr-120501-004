import json
from pathlib import Path
import struct
import unittest
import zlib


FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'


class EquipmentFiles(unittest.TestCase):
    def test_gateway_chunks_contain_cross_gateway_repeat_and_valid_crc(self):
        rows = json.loads((FIXTURES / 'gateway-rx.json').read_text(encoding='utf-8'))
        by_gateway = {gateway: b''.join(bytes.fromhex(row['chunk_hex']) for row in rows if row['gateway'] == gateway)
                      for gateway in ('dock-west', 'dock-new')}
        self.assertEqual(by_gateway['dock-west'][:16], by_gateway['dock-new'][:16])
        for gateway, stream in by_gateway.items():
            with self.subTest(gateway=gateway):
                while stream:
                    self.assertEqual(stream[:2], b'\xa5\x5a')
                    end = stream[2] + 3
                    self.assertEqual(struct.unpack('<I', stream[end:end + 4])[0], zlib.crc32(stream[3:end]))
                    stream = stream[end + 4:]

    def test_station_route_links_refer_to_installed_locations(self):
        stations = json.loads((FIXTURES / 'stations.json').read_text(encoding='utf-8'))
        routes = json.loads((FIXTURES / 'routes.json').read_text(encoding='utf-8'))
        known = {item['point'] for item in stations['probes']}
        self.assertTrue(all(set(section['points']) <= known for section in routes['sections']))
        modern = [json.loads(line) for line in (FIXTURES / 'modern.ndjson').read_text(encoding='utf-8').splitlines()]
        self.assertLess(min(row['depth_mm'] for row in modern), max(row['depth_mm'] for row in modern))

    def test_handoff_resources_fit_one_radio_operation_at_a_time(self):
        stations = json.loads((FIXTURES / 'stations.json').read_text(encoding='utf-8'))
        handoff = stations['handoff']
        start, end = handoff['overlap']
        slots = (end - start) // handoff['slot_ms']
        cache_slots = (handoff['old_frames'] + handoff['frames_per_slot'] - 1) // handoff['frames_per_slot']
        self.assertLessEqual(max(cache_slots, handoff['backup_sync_slots']), slots)
        self.assertGreater(cache_slots + handoff['backup_sync_slots'], slots)
        self.assertEqual(len(handoff['workers']), 1)

    def test_evening_has_separate_cache_and_online_observations(self):
        handoff = json.loads((FIXTURES / 'switchover.json').read_text(encoding='utf-8'))
        cache = (FIXTURES / 'evening-cache.bin').read_bytes()
        online = (FIXTURES / 'evening-online.bin').read_bytes()
        cache_ticks = [struct.unpack_from('<BHIH', cache, i + 3)[2] for i in range(0, len(cache), 16)]
        online_ticks = [struct.unpack_from('<BHIH', online, i + 3)[2] for i in range(0, len(online), 16)]
        self.assertEqual(len(cache_ticks), 5)
        self.assertLess(max(cache_ticks), min(online_ticks))
        self.assertGreater(max(online_ticks) + max(handoff['legacy_clock']['offset']), handoff['old_gateway_deadline_ms'])
        sections = json.loads((FIXTURES / 'routes.json').read_text(encoding='utf-8'))['sections']
        barriers = json.loads((FIXTURES / 'barriers.json').read_text(encoding='utf-8'))['edges']
        self.assertEqual({item['id'] for item in sections}, {edge['section'] for edge in barriers})
