from contextlib import nullcontext
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pilot


class PilotTests(unittest.TestCase):
    def test_timeout_never_graded_as_pass(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(pilot, 'prepare', return_value=nullcontext(('http://localhost', 'instruction', None))), \
                patch.object(pilot.benchmark, 'settings', return_value=nullcontext({'command': 'kitsune'})), \
                patch.object(pilot.runner, 'agent', return_value=('', '', 1, True, 5)) as agent:
            row = pilot.attempt(dict(task='example', model='test', timeout=5), None, 'pi', Path(tmp))
            self.assertEqual((row['status'], row['error'], row['score']), ('error', 'timeout', None))
            self.assertEqual(list(agent.call_args.args[3][0]), ['browser'])
            self.assertIn('instruction', agent.call_args.args[4])
            self.assertNotIn('already signed in', agent.call_args.args[4])
            self.assertIn('compliance', row)
            self.assertTrue((Path(tmp) / row['transcript']).is_file())
