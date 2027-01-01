import unittest
from unittest.mock import patch

from scripts import macos_memory as ram


class MemoryTests(unittest.TestCase):
    def test_resumed_start_needs_fresh_window_with_previous_peak(self):
        good = ram.budget(8_589_934_592, 1, 3_000_000_000, 700_000_000, 0, 0)
        low = ram.budget(8_589_934_592, 1, 1_000_000_000, 700_000_000, 0, 0)
        tight = ram.budget(8_589_934_592, 1, 500_000_000, 700_000_000, 0, 0)
        self.assertTrue(low.can_start())
        for interruption in (tight, low, None):
            window = ram.StartWindow(previous_peak=1_748_254_720)
            for now in range(30):
                self.assertFalse(window.ready(good, now))
            if interruption is not None:
                self.assertFalse(window.ready(interruption, 30))
            for now in range(32, 62):
                self.assertFalse(window.ready(good, now))
            self.assertTrue(window.ready(good, 62))
            self.assertFalse(ram.StartWindow(window.previous_peak).ready(good, 63))

    def test_peak_does_not_double_count_baseline(self):
        trace = ram.PeakSample(900_000_000, 10.0)
        for i, used in enumerate((1_150_000_000, 1_420_000_000, 960_000_000), 1):
            self.assertTrue(trace.record(ram.budget(8_589_934_592, 1, 2_000_000_000, used, 0, 0), 10.0 + i))
        self.assertEqual(trace.report(completed=True), dict(
            baseline_bytes=900_000_000, peak_bytes=1_420_000_000, increase_bytes=520_000_000,
            samples=3, max_gap_seconds=1.0, valid=True))
        self.assertFalse(trace.report(completed=False)['valid'])

    def test_incomplete_or_unsafe_trace_is_not_calibration_data(self):
        for delay, available in [(2.1, 3_000_000_000), (1, 0)]:
            trace = ram.PeakSample(500_000_000, 0)
            self.assertFalse(trace.report(completed=True)['valid'])
            self.assertFalse(trace.record(ram.budget(8_589_934_592, 1, available, 800_000_000, 0, 0), delay))
            self.assertFalse(trace.report(completed=True)['valid'])

    def test_growth_and_shrink(self):
        low = ram.budget(8_589_934_592, 1, 600_000_000, 500_000_000, 2**31, 600_000_000)
        high = ram.budget(8_589_934_592, 1, 3_000_000_000, 500_000_000, 2**31, 600_000_000)
        self.assertLess(low.limit, high.limit)
        self.assertTrue(low.can_continue)
        self.assertFalse(low.can_start())
        self.assertTrue(high.can_start())
        self.assertFalse(high.can_start(previous_peak=high.limit))
        busy = ram.budget(8_589_934_592, 1, 3_000_000_000, 500_000_000, 2**31, 3_800_000_000)
        self.assertFalse(busy.can_start())

    def test_pressure_telemetry_and_hard_ceiling(self):
        for level in (0, 2, 4):
            sample = ram.budget(16_000_000_000, level, 9_000_000_000, 500_000_000, 2**31, 0)
            self.assertEqual(sample.pressure, level)
            self.assertTrue(sample.can_start())
            self.assertTrue(sample.can_continue)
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
        self.assertTrue(ram.budget(8_589_934_592, 2, 4_000_000_000, 500_000_000, 0, 0).can_start())
        with patch.object(ram, 'read', return_value=stopped.replace('Stopped', 'Running')):
            self.assertEqual(ram.colima_memory(allow_stopped=True), 2**31)

    def test_colima_allocation_from_running_default(self):
        with patch.object(ram, 'read', return_value='{"status":"Running","name":"default","runtime":"docker","memory":3221225472}'):
            self.assertEqual(ram.colima_memory(), 3 * 1024**3)
        with patch.object(ram, 'read', return_value='{"status":"Stopped","name":"default"}'):
            with self.assertRaises(ValueError):
                ram.colima_memory()
