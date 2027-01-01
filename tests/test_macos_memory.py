import unittest
from unittest.mock import patch

from scripts import macos_memory as ram


class MemoryTests(unittest.TestCase):
    def test_growth_and_shrink(self):
        low = ram.budget(8_589_934_592, 1, 1_100_000_000, 500_000_000, 2**31, 600_000_000)
        high = ram.budget(8_589_934_592, 1, 3_000_000_000, 500_000_000, 2**31, 600_000_000)
        self.assertLess(low.limit, high.limit)
        self.assertTrue(low.can_continue)
        self.assertFalse(low.can_start())
        self.assertTrue(high.can_start())
        self.assertFalse(high.can_start(previous_peak=high.limit))
        busy = ram.budget(8_589_934_592, 1, 3_000_000_000, 500_000_000, 2**31, 3_200_000_000)
        self.assertFalse(busy.can_start())

    def test_pressure_and_hard_ceiling(self):
        for level in (0, 2, 4):
            sample = ram.budget(16_000_000_000, level, 9_000_000_000, 500_000_000, 2**31, 0)
            self.assertFalse(sample.can_start())
            self.assertFalse(sample.can_continue)
        sample = ram.budget(16_000_000_000, 1, 8_000_000_000, 5_000_000_000, 3_000_000_000, 0)
        self.assertFalse(sample.can_continue)
        self.assertFalse(ram.budget(8_589_934_592, 1, 0, 1234, 2**31, 0).can_continue)

    def test_page_size_and_overlapping_counters(self):
        stats = ('Mach Virtual Memory Statistics: (page size of 16384 bytes)\n'
                 'Pages free: 10.\nPages inactive: 50.\nPages speculative: 7.\nFile-backed pages: 30.\n')
        self.assertEqual(ram.available_bytes(stats), 40 * 16384)
        with self.assertRaises((ValueError, KeyError)):
            ram.available_bytes('missing')

    def test_children_once_and_zen_separate(self):
        table = ('1 0 50 pi\n2 1 40 node\n3 2 80 /path with spaces/firefox helper\n'
                 '4 0 100 /Applications/Zen.app/Contents/MacOS/plugin-container\n5 0 300 unrelated')
        self.assertEqual(ram.process_bytes(table, 1), (170 * 1024, 100 * 1024))
        with self.assertRaises(ValueError):
            ram.process_bytes(table, 55)

    def test_remote_runs_require_positive_evidence_of_shutdown(self):
        stopped = '{"name":"default","status":"Stopped","runtime":"docker","memory":2147483648}'
        with patch.object(ram, 'read', return_value=stopped):
            self.assertEqual(ram.colima_memory(allow_stopped=True), 0)
            with self.assertRaises(ValueError):
                ram.colima_memory()
        for state in ('Starting', 'Unknown'):
            with patch.object(ram, 'read', return_value=stopped.replace('Stopped', state)):
                with self.assertRaises(ValueError):
                    ram.colima_memory(allow_stopped=True)
        self.assertFalse(ram.budget(8_589_934_592, 2, 4_000_000_000, 500_000_000, 0, 0).can_start())
        with patch.object(ram, 'read', return_value=stopped.replace('Stopped', 'Running')):
            self.assertEqual(ram.colima_memory(allow_stopped=True), 2**31)

    def test_colima_allocation_from_running_default(self):
        with patch.object(ram, 'read', return_value='{"status":"Running","name":"default","runtime":"docker","memory":3221225472}'):
            self.assertEqual(ram.colima_memory(), 3 * 1024**3)
        with patch.object(ram, 'read', return_value='{"status":"Stopped","name":"default"}'):
            with self.assertRaises(ValueError):
                ram.colima_memory()
