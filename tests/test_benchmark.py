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
from framework import runner as run
from framework.transcript import summarize


T0, T1 = (t['id'] for t in bench.TASKS[:2])
ENV = dict(BENCH_WAP_CORE='core', BENCH_KITSUNE_CHECKOUT='checkout', BENCH_FAMILY_ROOT='family', ANTHROPIC_API_KEY='k')


class BenchmarkTests(unittest.TestCase):
    def setUp(self):  # the plan of a macOS agent host, on any platform
        patcher = patch.object(bench, 'DEFAULT_ARMS', bench.ARMS)
        patcher.start(); self.addCleanup(patcher.stop)

    def test_default_plan(self):
        with redirect_stdout(io.StringIO()) as output, patch.object(bench, 'attempt', side_effect=AssertionError):
            self.assertEqual(bench.main([]), 0)
        plan = json.loads(output.getvalue())
        n = len(bench.TASKS) * 6
        self.assertEqual(len(plan), 2 * n)
        self.assertEqual({c['model'] for c in plan}, {'claude-opus-5-5'})
        self.assertEqual({c['harness'] for c in plan[:n]}, {'claude-api'})
        self.assertEqual({c['harness'] for c in plan[n:]}, {'claude'})
        self.assertEqual([c['arm'] for c in plan[:7]], ['aside','egolite','playwright','kitsune','mozilla','dh1011','egolite'])
        key = lambda c: (c['task'], c['arm'])
        self.assertEqual(set(map(key, plan[:n])), set(map(key, plan[n:])))
        with patch.object(bench, 'DEFAULT_ARMS', tuple(a for a in bench.ARMS if a not in bench.MAC_ONLY)):
            self.assertEqual({c['arm'] for c in bench.matrix()}, {'playwright', 'kitsune', 'mozilla', 'dh1011'})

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

    def test_single_task_execution_records_twelve_cells(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'out'
            argv = ['--task',T0,'--execute','--allow-api-billing','--out',str(out)]
            with patch.dict('os.environ', ENV), patch.object(bench, 'kitsune_synced', return_value=True), \
                 patch.object(bench, 'binary', side_effect=str), patch.object(bench, 'settings', return_value=nullcontext({})), \
                 patch.object(bench, 'attempt', return_value={'status':'fail','score':0}), redirect_stdout(io.StringIO()):
                self.assertEqual(bench.main(argv), 0)
                with self.assertRaises(FileExistsError):
                    bench.main(argv)
            rows = [json.loads(line) for line in (out/'results.jsonl').read_text().splitlines()]
            self.assertEqual(len(rows), 12)
            self.assertEqual({r['browser_mode'] for r in rows if r['arm']=='kitsune'}, {'isolated'})
            self.assertEqual([r['harness'] for r in rows], ['claude-api']*6 + ['claude']*6)

    def test_api_cells_need_explicit_billing_opt_in(self):
        with patch.dict('os.environ', ENV), \
             patch.object(bench, 'attempt', side_effect=AssertionError), redirect_stdout(io.StringIO()), \
             patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
            bench.main(['--task',T0,'--execute'])

    def test_windows_needs_a_native_claude(self):
        with patch.object(bench, 'WINDOWS', True), patch.object(bench, 'binary', return_value='C:/npm/claude.cmd'), \
             self.assertRaises(ValueError):
            bench.claude_binary()

    def test_filters_select_a_subset_in_matrix_order(self):
        argv = ['--task', T0, '--task', T1, '--harness', 'claude', '--arm', 'kitsune', '--arm', 'dh1011']
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(bench.main(argv), 0)
        plan = json.loads(output.getvalue())
        full = [c for c in bench.matrix() if c['harness'] == 'claude' and c['task'] in (T0, T1)
                and c['arm'] in ('kitsune', 'dh1011')]
        self.assertEqual(plan, full)
        self.assertEqual(len(plan), 4)
        self.assertEqual({c['model'] for c in plan}, {'claude-opus-5-5'})
        with redirect_stdout(io.StringIO()), patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
            bench.main(['--harness', 'codex'])

    def test_prepare_login_agent_grade(self):
        result = self._attempt('ANTHROPIC_API_KEY')
        self.assertEqual((result['status'], result['score'], result['api_key_source']), ('fail', 0.5, 'ANTHROPIC_API_KEY'))
        # An API-billed cell that fell back to the subscription is an error, which stops the matrix.
        result = self._attempt('none')
        self.assertEqual((result['status'], result['error']), ('error', 'billing_mismatch'))

    def _attempt(self, source):
        cell = next(c for c in bench.matrix() if c['arm']=='playwright')
        self.assertEqual(cell['harness'], 'claude-api')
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
            init = {'type':'system','subtype':'init','apiKeySource':source}
            result = {'type':'result','is_error':False,'subtype':'success','result':'FINAL ANSWER: Denver'}
            return json.dumps(init) + '\n' + json.dumps(result), '', 0, False, 1.0
        with tempfile.TemporaryDirectory() as tmp, patch.object(run, 'wap_core', core), patch.object(run,'agent',agent):
            result = run.attempt(cell, task, {'command':'pw','args':[]}, 'claude', Path(tmp)/'log')
        self.assertEqual(events,['prepare','agent','grade'])
        return result

    def test_token_accounting(self):
        c = {'type':'result','usage':{'input_tokens':3,'cache_creation_input_tokens':4,'cache_read_input_tokens':5,'output_tokens':6}}
        x = {'type':'turn.completed','usage':{'input_tokens':40,'cached_input_tokens':10,'output_tokens':5}}
        self.assertEqual(summarize('claude',json.dumps(c))['tokens'],dict(input=12,cached_input=5,output=6))
        self.assertEqual(summarize('codex',json.dumps(x))['tokens'],dict(input=40,cached_input=10,output=5))

    def test_claude_usage_from_assistant_events_without_result(self):
        # Synthetic stream-json: an event per content block repeats its request's usage, with a streaming output count.
        usage = lambda creation, read, out: {'input_tokens':2,'cache_creation_input_tokens':creation,'cache_read_input_tokens':read,'output_tokens':out}
        step = lambda mid, u, *blocks: [{'type':'assistant','message':{'id':mid,'usage':u,'content':[b]}} for b in blocks]
        init = {'type':'system','subtype':'init','apiKeySource':'none'}
        stream = [init, *step('msg_a', usage(100,50,4), {'type':'thinking'}, {'type':'tool_use','id':'t1','name':'browse'}),
                  {'type':'user','message':{'content':[{'type':'tool_result','tool_use_id':'t1'}]}},
                  *step('msg_b', usage(30,150,8), {'type':'text','text':'FINAL ANSWER: Denver'})]
        result = {'type':'result','subtype':'success','is_error':False,'total_cost_usd':0.1,'usage':usage(130,200,900)}
        result['usage']['input_tokens'] = 4
        lines = lambda events: '\n'.join(map(json.dumps, events))
        done, killed = summarize('claude', lines(stream + [result])), summarize('claude', lines(stream) + '\n# stderr\nkilled')
        self.assertEqual((done['tokens'], done['usage_source']), (dict(input=334,cached_input=200,output=900), 'result'))
        self.assertEqual((killed['tokens'], killed['usage_source']), (dict(input=334,cached_input=200,output=None), 'partial_stream'))
        self.assertEqual((killed['cost_usd'], killed['completed'], killed['tool_calls']), (None, False, 1))
        self.assertIsNone(summarize('claude', lines([init]))['usage_source'])

    def test_summary_counts_timeouts_and_partial_usage(self):
        import subprocess, sys
        row = dict(harness='claude', model='m', split='test', arm='kitsune', score=0.0, tool_calls=1, tool_errors=[], error=None)
        rows = [dict(row, task='a', status='pass', agent_seconds=10, tokens=dict(input=100, cached_input=50, output=5), usage_source='result'),
                dict(row, task='b', status='fail', agent_seconds=20, tokens=dict(input=200, cached_input=50, output=5)),
                dict(row, task='c', status='error', error='timeout', agent_seconds=600,
                     tokens=dict(input=1000, cached_input=900, output=None), usage_source='partial_stream'),
                dict(row, task='d', status='error', error='agent_exit_1', agent_seconds=30, tokens=None)]
        line = "claude kitsune {'pass': 1, 'fail': 1, 'timeout': 1, 'error': 1} timeouts: 1 input: %d usage receipts: %d median seconds: 25.0\n"
        summary = lambda *args: subprocess.run([sys.executable, str(bench.ROOT.parent/'summary.py'), *map(str, args)],
                                               check=True, capture_output=True, text=True).stdout
        with tempfile.TemporaryDirectory() as tmp:
            results, exported, old = Path(tmp)/'results.jsonl', Path(tmp)/'metrics.csv', Path(tmp)/'old.csv'
            results.write_text(''.join(json.dumps(r) + '\n' for r in rows))
            self.assertEqual(summary(results, '--csv', exported), line % (300, 2))
            self.assertEqual(summary(exported), line % (300, 2))
            self.assertEqual(summary(results, '--include-partial-usage'), line % (1300, 3))
            self.assertEqual(summary(exported, '--include-partial-usage'), line % (1300, 3))
            with exported.open() as f: old_rows = list(csv.DictReader(f))
            with old.open('w', newline='') as f:  # a CSV exported before the error and usage_source columns
                writer = csv.DictWriter(f, fieldnames=list(old_rows[0])[:13], extrasaction='ignore'); writer.writeheader(); writer.writerows(old_rows)
            self.assertEqual(summary(old), "claude kitsune {'pass': 1, 'fail': 1, 'error': 2} timeouts: - input: 1300 usage receipts: 3 median seconds: 25.0\n")
        spec = importlib.util.spec_from_file_location('figure', bench.ROOT/'scripts/figure.py')
        figure = importlib.util.module_from_spec(spec); spec.loader.exec_module(figure)
        self.assertEqual(figure.summarize(old_rows, 'claude', cost_exclude=('d',))['kitsune']['mean_input_tokens'], 150)
