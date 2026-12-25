from pathlib import Path
import tempfile
import unittest

from framework.pilot_checkpoint import save, session, stem


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / 'run'
        self.cells = [dict(task='click-button', arm=arm, seed=2, model='neon')
                      for arm in ('kitsune', 'mozilla', 'aside', 'egolite')]
        self.plan = dict(benchmark_dirty=False, benchmark='abc', kitsune={'revision': '123abcd'}, cells=self.cells)
        with session(self.out, self.plan, False):
            pass

    def result(self, i, status, error=None):
        cell = self.cells[i]
        name = stem(cell) + '.jsonl'
        (self.out / name).write_text('{}\n')
        row = dict(cell, status=status, transcript=name, error=error)
        if cell['arm'] == 'kitsune':
            row['kitsune_revision'] = '123abcd'
        return row

    def test_preserves_terminal_prefix_and_archives_only_interrupted_cell(self):
        done = [self.result(0, 'pass'), self.result(1, 'fail'), self.result(2, 'error', 'timeout')]
        interrupted = self.result(3, 'stopped', 'interrupted')
        save(self.out, done + [interrupted])
        with session(self.out, self.plan, True) as rows:
            self.assertEqual(rows, done)
            self.assertTrue(next(self.out.glob('interrupted-*/result.jsonl')).is_file())
            self.assertFalse((self.out / interrupted['transcript']).exists())
            with self.assertRaises(ValueError), session(self.out, self.plan, True):
                pass
            save(self.out, rows + [self.result(3, 'pass')])
        with session(self.out, self.plan, True) as rows:
            self.assertEqual(len(rows), 4)

    def test_rejects_changed_plan_build_duplicate_or_missing_evidence(self):
        row = self.result(0, 'pass')
        for plan, rows in [(self.plan | {'benchmark': 'new'}, [row]),
                           (self.plan | {'cells': self.cells[::-1]}, [row]),
                           (self.plan, [row | {'kitsune_revision': 'other'}]),
                           (self.plan, [row, row]), (self.plan, [row | {'model': 'other'}])]:
            save(self.out, rows)
            with self.assertRaises(ValueError), session(self.out, plan, True):
                pass
        save(self.out, [row])
        (self.out / row['transcript']).unlink()
        with self.assertRaises(ValueError), session(self.out, self.plan, True):
            pass

    def test_hard_stop_archives_orphan(self):
        log = self.result(0, 'pass')['transcript']
        with session(self.out, self.plan, True) as rows:
            self.assertEqual(rows, [])
            self.assertTrue(next(self.out.glob('interrupted-*/' + log)).is_file())
