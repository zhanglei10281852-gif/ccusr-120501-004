"""两个独立启动的现场柜：一处回包丢失，一处重启并重用本机顺序号。"""

from pathlib import Path
import subprocess
import sys
import unittest

from integration import panels


ROOT = Path(__file__).resolve().parents[1]
DEVICE = ROOT / 'device' / 'legacy_interlocks.py'


def start(role):
    process = subprocess.Popen([sys.executable, '-I', str(DEVICE), role, '0'],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    port = int(process.stdout.readline())
    return process, panels.Panel('127.0.0.1', port)


class CabinetTests(unittest.TestCase):
    def tearDown(self):
        for process in getattr(self, '_processes', []):
            process.terminate()
            for pipe in (process.stdout, process.stderr):
                if pipe is not None:
                    pipe.close()
            process.wait(timeout=5)

    def _start(self, role):
        process, panel = start(role)
        self._processes = getattr(self, '_processes', []) + [process]
        return panel

    def test_missing_reply_does_not_mean_not_executed(self):
        pump = self._start('pump')
        prepared = pump.prepare(epoch=1, operation='yard-night-17/switch', action='detour-drain')
        # 第一次采用按合成资料丢掉回包，但柜体已经动作。
        self.assertIsNone(pump.apply(epoch=1, operation='yard-night-17/switch',
                                     action='detour-drain', ticket=prepared['ticket']))
        state = pump.inspect()
        self.assertEqual(state['contact'], 'detour-drain')
        self.assertEqual([row['operation'] for row in state['locally_applied']],
                         ['yard-night-17/switch'])

    def test_gate_restart_reuses_order_with_new_epoch(self):
        gate = self._start('gate')
        first = gate.prepare(epoch=1, operation='yard-night-17/out', action='return-spur-C')
        self.assertEqual(first['order'], 1)
        self.assertIsNone(gate.apply(epoch=1, operation='yard-night-17/out',
                                     action='return-spur-C', ticket=first['ticket']))
        state = gate.inspect()
        self.assertEqual(state['epoch'], 2)
        self.assertEqual(state['contact'], 'closed')
        self.assertEqual(state['locally_applied'], [])
        second = gate.prepare(epoch=2, operation='yard-night-17/in', action='new-S1')
        self.assertEqual(second['order'], 1)
        result = gate.apply(epoch=2, operation='yard-night-17/in', action='new-S1',
                            ticket=second['ticket'])
        self.assertEqual(result['contact'], 'new-S1')

    def test_stale_epoch_is_refused(self):
        gate = self._start('gate')
        gate.prepare(epoch=1, operation='old', action='closed')
        gate.apply(epoch=1, operation='old', action='closed', ticket='x')
        reply = gate.call({'kind': 'prepare', 'epoch': 1, 'operation': 'new',
                           'action': 'new-S1'})
        self.assertEqual(reply['kind'], 'outdated-epoch')

    def test_reconcile_compares_business_ids_not_sequence(self):
        state = {'contact': 'closed', 'locally_applied': [
            {'operation': 'yard-night-17/out', 'action': 'return-spur-C', 'epoch': 1}]}
        results = panels.reconcile(state, [{'operation': 'yard-night-17/out',
                                            'action': 'closed'},
                                           {'operation': 'yard-night-17/in',
                                            'action': 'new-S1'}])
        self.assertEqual(results[0]['state'], 'different-action')
        self.assertEqual(results[1]['state'], 'missing')


if __name__ == '__main__':
    unittest.main()
