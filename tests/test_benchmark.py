import csv
from contextlib import nullcontext, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import benchmark as bench
from framework import pi as pi_harness
from framework import runner as run
from framework.transcript import summarize


T0, T1 = (t['id'] for t in bench.TASKS[:2])
ENV = dict(BENCH_WAP_CORE='core', BENCH_KITSUNE_CHECKOUT='checkout', BENCH_FAMILY_ROOT='family')


class BenchmarkTests(unittest.TestCase):
    def setUp(self):  # the plan of a macOS agent host, on any platform
        patcher = patch.object(bench, 'DEFAULT_ARMS', bench.ARMS)
        patcher.start(); self.addCleanup(patcher.stop)

    def test_default_plan(self):
        with redirect_stdout(io.StringIO()) as output, patch.object(bench, 'attempt', side_effect=AssertionError):
            self.assertEqual(bench.main([]), 0)
        plan = json.loads(output.getvalue())
        n = len(bench.TASKS) * 6
        self.assertEqual(len(plan), n)
        self.assertEqual({c['model'] for c in plan}, {'claude-opus-5-5'})
        self.assertEqual({c['harness'] for c in plan}, {'pi'})
        self.assertEqual([c['arm'] for c in plan[:7]], ['aside','egolite','playwright','kitsune','mozilla','dh1011','egolite'])
        with patch.object(bench, 'DEFAULT_ARMS', tuple(a for a in bench.ARMS if a not in bench.MAC_ONLY)):
            self.assertEqual({c['arm'] for c in bench.matrix()}, {'playwright', 'kitsune', 'mozilla', 'dh1011'})

    def test_model_override(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(bench.main(['--task', T0, '--model', 'anthropic/claude-sonnet-5-5:high']), 0)
        plan = json.loads(output.getvalue())
        self.assertEqual({c['model'] for c in plan}, {'anthropic/claude-sonnet-5-5:high'})

    def test_manifest_is_the_seeded_site_sample_of_the_pool(self):
        import subprocess, sys
        root = bench.ROOT.parent
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'manifest.json'
            subprocess.run([sys.executable, str(root/'scripts/wap_manifest.py'), str(bench.ROOT/'testset/webarena-pro-pool.json'),
                            '42f4a076', str(out), '--sample', '20', '--seed', '20261203'], check=True, capture_output=True)
            self.assertEqual(json.loads(out.read_text(encoding='utf-8')), bench.TASKS)
        self.assertEqual(len({t['sites'][0] for t in bench.TASKS}), 18)

    def test_published_four_way_dataset(self):
        with (bench.ROOT.parent/'docs/results/2026-11-20-webarena-pro-four-way.csv').open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 208)
        self.assertEqual(sum(r['status']=='error' for r in rows), 4)
        self.assertEqual(sum(bool(r['input']) for r in rows), 204)

    def test_grouped_figure_matches_published_svg(self):
        spec = importlib.util.spec_from_file_location('figure', bench.ROOT/'scripts/figure.py')
        figure = importlib.util.module_from_spec(spec); spec.loader.exec_module(figure)
        name = '2026-12-03-webarena-pro-grouped'
        fig = figure.FIGURES[name]
        summaries = figure.load(fig)
        mcp = summaries[0]
        self.assertEqual([{k: (v['pass'], v['attempts']) for k, v in s.items()} for s in summaries],
                         [{'kitsune': (12, 13), 'playwright': (13, 13), 'mozilla': (12, 13)}, {'aside': (12, 13), 'egolite': (12, 13)}])
        # The headline ratio and the note on Kitsune's 2026-11-20 numbers follow from the CSVs.
        ratio = max(v['mean_input_tokens'] for s in summaries for v in s.values()) / mcp['kitsune']['mean_input_tokens']
        self.assertIn(f'Up to {ratio:.1f}×', fig['headline'])
        with (figure.RESULTS/fig['groups'][0][0]).open() as f:
            tasks = {r['task'] for r in csv.DictReader(f)}
        with (figure.RESULTS/fig['groups'][1][0]).open() as f:
            kitsune = figure.summarize(csv.DictReader(f), 'claude', tasks)['kitsune']
        self.assertIn(f'{kitsune["pass"]}/13, with {kitsune["mean_input_tokens"] / 1000:.0f}k input and '
                      f'{kitsune["mean_tool_calls"]:.1f} calls', ' '.join(fig['notes']))
        svg = figure.render(summaries, fig)
        self.assertEqual(svg, (bench.ROOT.parent/f'docs/assets/{name}.svg').read_text())

    def test_single_task_execution_records_six_cells(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'out'
            argv = ['--task',T0,'--execute','--out',str(out)]
            with patch.dict('os.environ', ENV), patch.object(bench, 'kitsune_synced', return_value=True), \
                 patch.object(bench, 'binary', side_effect=str), patch.object(bench, 'settings', return_value=nullcontext({})), \
                 patch.object(bench, 'attempt', return_value={'status':'fail','score':0}), redirect_stdout(io.StringIO()):
                self.assertEqual(bench.main(argv), 0)
                with self.assertRaises(FileExistsError):
                    bench.main(argv)
            rows = [json.loads(line) for line in (out/'results.jsonl').read_text().splitlines()]
            self.assertEqual(len(rows), 6)
            self.assertEqual({r['browser_mode'] for r in rows if r['arm']=='kitsune'}, {'isolated'})
            self.assertEqual([r['harness'] for r in rows], ['pi']*6)

    def test_windows_needs_a_native_pi(self):
        with patch.object(bench, 'WINDOWS', True), patch.object(bench, 'binary', return_value='C:/npm/pi.cmd'), \
             self.assertRaises(ValueError):
            bench.pi_binary()

    def test_filters_select_a_subset_in_matrix_order(self):
        argv = ['--task', T0, '--task', T1, '--harness', 'pi', '--arm', 'kitsune', '--arm', 'dh1011']
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(bench.main(argv), 0)
        plan = json.loads(output.getvalue())
        full = [c for c in bench.matrix() if c['harness'] == 'pi' and c['task'] in (T0, T1)
                and c['arm'] in ('kitsune', 'dh1011')]
        self.assertEqual(plan, full)
        self.assertEqual(len(plan), 4)
        self.assertEqual({c['model'] for c in plan}, {'claude-opus-5-5'})
        with redirect_stdout(io.StringIO()), patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
            bench.main(['--harness', 'codex'])

    def test_pi_command_mcp_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/'src-agent'; src.mkdir()
            (src/'auth.json').write_text('{}')
            (src/'mcp.json').write_text('{"mcpServers":{"user":{"command":"nope"}}}')
            mcp_dir = Path(tmp)/'mcp-run'; mcp_dir.mkdir()
            env = {}
            with patch.dict('os.environ', {'PI_CODING_AGENT_DIR': str(src), 'ANTHROPIC_API_KEY': 'sk-test'}, clear=False):
                cmd = pi_harness.command('pi', 'claude-opus-5-5',
                                         {'browser': {'command': 'pw', 'args': ['--headless']}},
                                         env, 'do task', mcp_dir)
            self.assertEqual(env.get('ANTHROPIC_API_KEY'), 'sk-test')
            self.assertIn('--mode', cmd); self.assertIn('json', cmd)
            self.assertIn('builtin:mcp', cmd)
            self.assertIn('mcp__browser__*', cmd)
            self.assertNotIn('--no-mcp', cmd)
            agent_dir = mcp_dir/'pi-agent'
            self.assertTrue((agent_dir/'auth.json').exists())
            mcp_cfg = json.loads((agent_dir/'mcp.json').read_text())
            self.assertFalse(mcp_cfg['autoEnableCodemode'])
            self.assertEqual(mcp_cfg['mcpServers']['browser']['exposure'], 'direct')
            self.assertNotIn('user', mcp_cfg['mcpServers'])

            cli_dir = Path(tmp)/'cli-run'; cli_dir.mkdir()
            with patch.dict('os.environ', {'PI_CODING_AGENT_DIR': str(src)}, clear=False):
                cli_cmd = pi_harness.command('pi', 'claude-opus-5-5', {}, {}, 'do task', cli_dir)
            self.assertIn('--no-mcp', cli_cmd)
            self.assertIn('--tools', cli_cmd); self.assertIn('bash', cli_cmd)
            self.assertFalse((cli_dir/'pi-agent'/'mcp.json').exists())

    def test_prepare_login_agent_grade(self):
        cell = next(c for c in bench.matrix() if c['arm']=='playwright')
        self.assertEqual(cell['harness'], 'pi')
        task = bench.TASKS[0]
        events = []
        def core(cmd, task_id, state, *args):
            events.append(cmd)
            if cmd == 'grade':
                self.assertEqual(args, ('Denver',))
                return {'success':False, 'score':0.5, 'nodes':[]}
            return {'urls':{s:'http://localhost' for s in task['sites']}, 'states':{s:{'cookies':[]} for s in task['sites']}, 'credentials':{}}
        def agent(h, exe, model, surfaced, prompt, folder, timeout):
            events.append('agent')
            self.assertIn('--storage-state', surfaced[0]['browser']['args'])
            self.assertIn(task['intent'], prompt)
            stream = [
                {'type':'session','version':3,'id':'s1'},
                {'type':'message_end','message':{
                    'role':'assistant',
                    'content':[{'type':'text','text':'FINAL ANSWER: Denver'}],
                    'usage':{'input':10,'output':5,'cacheRead':20,'cacheWrite':3,'totalTokens':38,'cost':{'total':0.01}},
                    'stopReason':'stop',
                }},
                {'type':'turn_end','message':{'role':'assistant'},'toolResults':[]},
                {'type':'agent_end','messages':[],'willRetry':False},
                {'type':'agent_settled','aborted':False},
            ]
            return '\n'.join(json.dumps(e) for e in stream), '', 0, False, 1.0
        with tempfile.TemporaryDirectory() as tmp, patch.object(run, 'wap_core', core), patch.object(run,'agent',agent):
            result = run.attempt(cell, task, {'command':'pw','args':[]}, 'pi', Path(tmp)/'log')
        self.assertEqual(events,['prepare','agent','grade'])
        self.assertEqual((result['status'], result['score'], result['completed']), ('fail', 0.5, True))
        self.assertEqual(result['tokens'], dict(input=33, cached_input=20, output=5))
        self.assertEqual(result['cost_usd'], 0.01)

    def test_token_accounting(self):
        c = {'type':'result','usage':{'input_tokens':3,'cache_creation_input_tokens':4,'cache_read_input_tokens':5,'output_tokens':6}}
        x = {'type':'turn.completed','usage':{'input_tokens':40,'cached_input_tokens':10,'output_tokens':5}}
        p_events = [
            {'type':'message_end','message':{
                'role':'assistant',
                'content':[{'type':'toolCall','id':'1','name':'mcp__browser__browser_navigate','arguments':{}}],
                'usage':{'input':3,'cacheWrite':4,'cacheRead':5,'output':6,'cost':{'total':0.002}},
                'stopReason':'toolUse',
            }},
            {'type':'tool_execution_end','toolCallId':'1','toolName':'mcp__browser__browser_navigate',
             'result':{'content':[{'type':'text','text':'boom'}]},'isError':True},
            {'type':'turn_end','message':{'role':'assistant'},'toolResults':[]},
            {'type':'message_end','message':{
                'role':'assistant',
                'content':[{'type':'text','text':'FINAL ANSWER: done'}],
                'usage':{'input':10,'cacheWrite':0,'cacheRead':20,'output':4,'cost':{'total':0.003}},
                'stopReason':'stop',
            }},
            {'type':'turn_end','message':{'role':'assistant'},'toolResults':[]},
            {'type':'agent_settled','aborted':False},
        ]
        self.assertEqual(summarize('claude',json.dumps(c))['tokens'],dict(input=12,cached_input=5,output=6))
        self.assertEqual(summarize('codex',json.dumps(x))['tokens'],dict(input=40,cached_input=10,output=5))
        ps = summarize('pi', '\n'.join(json.dumps(e) for e in p_events))
        self.assertEqual(ps['tokens'], dict(input=42, cached_input=25, output=10))
        self.assertEqual(ps['cost_usd'], 0.005)
        self.assertEqual(ps['turns'], 2)
        self.assertEqual(ps['tool_calls'], 1)
        self.assertEqual(ps['tool_errors'], [{'tool': 'mcp__browser__browser_navigate', 'message': 'boom'}])
        self.assertTrue(ps['completed'])
        self.assertEqual(ps['final_answer'], 'done')
