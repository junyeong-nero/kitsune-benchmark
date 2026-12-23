from argparse import Namespace
from contextlib import nullcontext, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from framework import cli_image, miniwob, pi
import pilot


class PilotTests(unittest.TestCase):
    def test_six_arm_rotation_and_stable_subset(self):
        args = Namespace(track='miniwob', adapter=miniwob, source=Path('.'), seed=42, episode_seconds=120,
                         task=None, extended=False, all_tasks=True, all_arms=True, arm=None, model='test')
        with patch.object(pilot, 'checkout'):
            cells = list(pilot.matrix(args))
            args.task, args.all_tasks = ['enter-text'], False
            subset = list(pilot.matrix(args))
            args.all_arms, args.arm = False, ['playwright', 'playwright']
            single = list(pilot.matrix(args))
        self.assertEqual(len(cells), 216)
        self.assertEqual(len({(c['arm'], c['task']) for c in cells}), 216)
        self.assertEqual([c['arm'] for c in cells[:36:6]], list(miniwob.ARMS))
        self.assertEqual([c for c in cells if c['task'] == 'enter-text'], subset)
        self.assertEqual({c['arm'] for c in cells if c['browser_mode'] == 'existing-profile'}, {'aside', 'egolite'})
        self.assertEqual([c['arm'] for c in single], ['playwright'])

    def test_cli_uses_landing_page_and_same_grader(self):
        url = 'http://127.0.0.1:5000/task'
        events = [dict(type='message_end', message=dict(role='assistant', content=[])),
                  dict(type='turn_end'), dict(type='agent_settled')]
        output = '\n'.join(map(json.dumps, events))
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(pilot, 'prepare', return_value=nullcontext((url, 'instruction', lambda _: {'score': 1}))), \
                patch.object(pilot.benchmark, 'settings', return_value=nullcontext(['cli'])), \
                patch.object(pilot, 'launch', return_value=nullcontext('http://landing')), \
                patch.object(pilot, 'surface', return_value=nullcontext(({}, 'guide'))) as surface, \
                patch.object(pilot.runner, 'agent', return_value=(output, '', 0, False, 5)) as agent:
            for arm in ('aside', 'egolite'):
                row = pilot.attempt(dict(task='example', arm=arm, model='test', timeout=5), None, 'pi', Path(tmp))
                self.assertEqual(surface.call_args.args[3], 'http://landing')
                self.assertIn(url, agent.call_args.args[4])
                self.assertEqual(surface.call_args.kwargs['capture_url'], url)
                self.assertIn('task_screenshot', agent.call_args.args[4])
                self.assertIn('./browser', agent.call_args.args[4])
                self.assertEqual(row['status'], 'pass')
                self.assertTrue((Path(tmp) / f'example-{arm}.jsonl').is_file())

    def test_mozilla_releases_setup_session_and_reuses_blank_page(self):
        url = 'http://127.0.0.1:5000/task'
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(pilot, 'prepare', return_value=nullcontext((url, 'instruction', None))), \
                patch.object(pilot.benchmark, 'settings', return_value=nullcontext({'command': 'node'})), \
                patch.object(pilot.family, 'login') as login, \
                patch.object(pilot.runner, 'agent', return_value=('', '', 1, True, 5)) as agent:
            pilot.attempt(dict(task='example', arm='mozilla', model='test', timeout=5), None, 'pi', Path(tmp))
            login.assert_called_once_with('mozilla', [], [])
            self.assertIn('navigate_page', agent.call_args.args[4])
            self.assertIn(url, agent.call_args.args[4])

    def test_image_tool_keeps_cli_wrapper_without_enabling_other_tools(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(pi, 'prepare_agent_dir', return_value=tmp):
            cmd = pi.command('pi', 'test', {'pilot_image': {}}, {}, 'prompt', Path(tmp))
            self.assertEqual(cmd[cmd.index('--tools') + 1], 'bash,mcp__pilot_image__*')

    def test_image_transport_checks_url_and_rejects_non_images(self):
        url = 'http://127.0.0.1:5000/task'
        with patch.object(cli_image.subprocess, 'run') as run:
            run.return_value.stdout = json.dumps({'run': {'content': [{'type': 'image', 'data': '/9j/'}]}})
            self.assertEqual(cli_image.capture('aside', ['aside'], 'target', url)[1], 'jpeg')
            self.assertEqual(run.call_args.kwargs['input'].count(url), 2)
            run.return_value.stdout = ''
            run.return_value.stderr = 'IMAGE=iVBORw0KGgo=\n'
            self.assertEqual(cli_image.capture('egolite', ['ego-browser'], '3', url)[1], 'png')
            self.assertEqual(run.call_args.kwargs['input'].count(url), 2)
            run.return_value.stderr = 'IMAGE=dGV4dA==\n'
            with self.assertRaises(ValueError):
                cli_image.capture('egolite', ['ego-browser'], '3', url)

    def test_matrix_timeout_does_not_skip_remaining_arms(self):
        cells = [dict(task='example', source_sha='abc', arm=a) for a in ('playwright', 'mozilla')]
        outcomes = [dict(status='error', error='timeout', score=None), dict(status='pass', error=None, score=1)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(pilot, 'tool_versions', return_value={}), \
                patch.object(pilot.benchmark, 'pi_binary', return_value='pi'), patch.object(pilot, 'git', return_value='abc'), \
                patch.object(pilot, 'checkout'), patch.object(pilot.signal, 'signal'), patch.object(pilot.subprocess, 'check_output', return_value='1'), \
                patch.object(pilot, 'attempt', side_effect=outcomes), redirect_stdout(StringIO()):
            args = Namespace(source=Path('.'), out=Path(tmp) / 'results')
            self.assertEqual(pilot.execute(cells, args), 1)
            rows = [json.loads(line) for line in (args.out / 'results.jsonl').read_text().splitlines()]
            self.assertEqual([r['status'] for r in rows], ['error', 'pass'])

    def test_competitor_does_not_require_kitsune(self):
        with patch.object(pilot, 'checkout'), patch.object(pilot, 'execute', return_value=0) as execute, \
                patch.dict(pilot.os.environ, {}, clear=True):
            rc = pilot.main(['--source', '.', '--out', 'example', '--execute', 'miniwob', '--arm', 'playwright'])
        self.assertEqual(rc, 0)
        self.assertEqual(len(execute.call_args.args[0]), 6)

    def test_timeout_never_graded_as_pass(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(pilot, 'prepare', return_value=nullcontext(('http://localhost', 'instruction', None))), \
                patch.object(pilot.benchmark, 'settings', return_value=nullcontext({'command': 'kitsune'})), \
                patch.object(pilot.runner, 'agent', return_value=('', '', 1, True, 5)) as agent:
            row = pilot.attempt(dict(task='example', arm='kitsune', model='test', timeout=5), None, 'pi', Path(tmp))
            self.assertEqual((row['status'], row['error'], row['score']), ('error', 'timeout', None))
            self.assertEqual(list(agent.call_args.args[3][0]), ['browser'])
            self.assertIn('instruction', agent.call_args.args[4])
            self.assertNotIn('already signed in', agent.call_args.args[4])
            self.assertIn('compliance', row)
            self.assertTrue((Path(tmp) / row['transcript']).is_file())
