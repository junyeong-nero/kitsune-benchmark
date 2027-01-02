import csv
from contextlib import nullcontext, redirect_stderr, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import benchmark as bench
from framework import pi as pi_harness
from framework import runner as run
from framework.launch import launch
from framework.transcript import summarize


T0, T1 = (t['id'] for t in bench.TASKS[:2])
# BENCH_WAP_SSH empty: no test reaches a site host the operator's shell may point at.
ENV = dict(BENCH_WAP_CORE='core', BENCH_KITSUNE_CHECKOUT='checkout', BENCH_FAMILY_ROOT='family', BENCH_WAP_SSH='')
# A fake BENCH_WAP_SSH: `true` (the probe) succeeds; anything else (prepare, grade) runs the body the test appends.
FAKE_SSH = 'import os, subprocess, sys, time\nif sys.argv[-1] == "true":\n    sys.exit(0)\n'
HANG = shlex.join([sys.executable, '-c', 'import time; time.sleep(60)'])


class BenchmarkTests(unittest.TestCase):
    def setUp(self):  # the plan of a macOS agent host, on any platform
        patcher = patch.object(bench, 'DEFAULT_ARMS', bench.ARMS)
        patcher.start(); self.addCleanup(patcher.stop)

    def test_default_plan(self):
        with redirect_stdout(io.StringIO()) as output, patch.object(bench, 'attempt', side_effect=AssertionError):
            self.assertEqual(bench.main([]), 0)
        plan = json.loads(output.getvalue())
        n = len(bench.TASKS) * len(bench.ARMS)
        self.assertEqual(len(plan), n)
        self.assertEqual({c['model'] for c in plan}, {'claude-opus-5-5'})
        self.assertEqual({c['harness'] for c in plan}, {'pi'})
        self.assertEqual([c['arm'] for c in plan[:8]], ['aside','egolite','playwright','kitsune','mozilla','dh1011','chrome-devtools','egolite'])
        with patch.object(bench, 'DEFAULT_ARMS', tuple(a for a in bench.ARMS if a not in bench.MAC_ONLY)):
            self.assertEqual({c['arm'] for c in bench.matrix()}, {'playwright', 'kitsune', 'mozilla', 'dh1011', 'chrome-devtools'})

    def test_model_override(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(bench.main(['--task', T0, '--model', 'anthropic/claude-sonnet-5-5:high']), 0)
        plan = json.loads(output.getvalue())
        self.assertEqual({c['model'] for c in plan}, {'anthropic/claude-sonnet-5-5:high'})

    def test_manifest_is_the_seeded_site_sample_of_the_pool(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)/'manifest-20.json'
            out = Path(tmp)/'manifest-36.json'
            subprocess.run([sys.executable, str(bench.ROOT/'scripts/wap_manifest.py'), str(bench.ROOT/'testset/webarena-pro-pool.json'),
                            '42f4a076', str(base), '--sample', '20', '--seed', '20261203'], check=True, capture_output=True)
            subprocess.run([sys.executable, str(bench.ROOT/'scripts/wap_manifest.py'), str(bench.ROOT/'testset/webarena-pro-pool.json'),
                            '42f4a076', str(out), '--sample', '36', '--base-sample', '20', '--seed', '20261203'], check=True, capture_output=True)
            self.assertEqual(json.loads(out.read_text(encoding='utf-8')), bench.TASKS)
            base_ids = {t['id'] for t in json.loads(base.read_text(encoding='utf-8'))}
            self.assertEqual(len(bench.TASKS), 36)
            self.assertTrue(base_ids.issubset({t['id'] for t in bench.TASKS}))
        self.assertEqual(len({t['sites'][0] for t in bench.TASKS}), 18)

    def test_published_four_way_dataset(self):
        with (bench.ROOT/'docs/results/2026-11-20-webarena-pro-four-way.csv').open() as f:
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
        self.assertEqual(svg, (bench.ROOT/f'docs/assets/{name}.svg').read_text())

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
            self.assertEqual(len(rows), len(bench.ARMS))
            self.assertEqual({r['browser_mode'] for r in rows if r['arm']=='kitsune'}, {'isolated'})
            self.assertEqual([r['harness'] for r in rows], ['pi']*len(bench.ARMS))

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
            self.assertEqual(folder.name, 'agent')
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
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', ENV), patch.object(run, 'wap_core', core), \
             patch.object(run,'agent',agent):
            result = run.attempt(cell, task, {'command':'pw','args':[]}, 'pi', Path(tmp)/'log')
        self.assertEqual(events,['prepare','agent','grade'])
        self.assertEqual((result['status'], result['score'], result['completed']), ('fail', 0.5, True))
        self.assertEqual(result['tokens'], dict(input=33, cached_input=20, output=5))
        self.assertEqual(result['cost_usd'], 0.01)
        self.assertEqual(result['compliance']['status'], 'clean')
        self.assertFalse(result['compliance']['policy_review_required'])

    def _fake_ssh(self, tmp, body):
        script = Path(tmp)/'fake_ssh.py'
        script.write_text(FAKE_SSH + body)
        return dict(ENV, BENCH_WAP_SSH=shlex.join([sys.executable, str(script)]), BENCH_WAP_SCRIPT='/tmp/wap_core.py')

    def test_infra_error_records_step_returncode_and_detail_but_no_secrets(self):
        body = ('print(json.dumps({"cookies": [{"name": "sid", "value": "COOKIE-SECRET"}], "password": "PASSWORD-SECRET"}))\n'
                'sys.stderr.write("Authorization: Bearer TOKEN-SECRET\\nHTTP 402: Usage of this codespace is currently '
                'disallowed: There is a billing issue\\n")\nsys.exit(255)\n')
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'out'
            env = dict(self._fake_ssh(tmp, 'import json\n' + body), BENCH_WAP_CORE='/core/CORE-SECRET')
            argv = ['--task', T0, '--harness', 'pi', '--arm', 'playwright', '--execute', '--out', str(out)]
            with patch.dict('os.environ', env), patch.object(bench, 'binary', side_effect=str), \
                 patch.object(bench, 'settings', return_value=nullcontext({})), patch.object(bench, 'site_down', return_value=None), \
                 redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                self.assertEqual(bench.main(argv), 2)
            text = (out/'results.jsonl').read_text()
        row = json.loads(text)
        self.assertEqual({k: row[k] for k in ('status', 'error', 'step', 'returncode', 'detail')},
                         {'status': 'infra_error', 'error': 'CalledProcessError', 'step': 'prepare', 'returncode': 255,
                          'detail': 'http_402_billing'})
        self.assertIn('CalledProcessError at prepare (http_402_billing)', err.getvalue())
        for secret in ('SECRET', 'Bearer', 'cookies', 'password', 'wap_core.py', 'uv run', 'HTTP 402'):
            self.assertNotIn(secret, text)
            self.assertNotIn(secret, err.getvalue())

    def test_infra_detail_classes(self):
        cpe = lambda rc, stderr: subprocess.CalledProcessError(rc, ['ssh'], 'out', stderr)
        refused = 'ConnectionRefusedError: [Errno 61] Connection refused'
        for ssh, exc, step, expected in (('ssh host', cpe(255, 'ssh: connect to host h port 22: Connection refused'), 'grade', 'ssh_unreachable'),
                                         ('ssh host', cpe(255, ''), 'preflight', 'ssh_unreachable'),
                                         ('ssh host', cpe(1, b'HTTP 402: ... billing issue'), 'ssh_probe', 'http_402_billing'),
                                         ('ssh host', cpe(1, refused), 'prepare', 'unknown'),  # a site, not the host
                                         ('ssh host', cpe(1, refused), 'sign_in', 'unknown'),
                                         ('ssh host', cpe(255, ''), 'sign_in', 'unknown'),
                                         ('', cpe(255, 'HTTP 402'), 'prepare', 'unknown'),  # local Core
                                         ('ssh host', subprocess.TimeoutExpired(['ssh'], 30, stderr=b''), 'ssh_probe', 'timeout'),
                                         ('ssh host', ValueError('Missing executable: claude'), 'browser_setup', 'unknown')):
            exc.step = step
            with patch.dict('os.environ', {'BENCH_WAP_SSH': ssh}):
                detail = bench.infra(exc)
            self.assertEqual((detail['step'], detail['detail']), (step, expected))
        self.assertEqual(bench.infra(subprocess.TimeoutExpired(['x'], 9))['returncode'], 'timeout')
        self.assertEqual(bench.infra(RuntimeError('x')), {'step': None, 'detail': 'unknown'})

    def test_preflight_names_a_site_without_http_response(self):
        with socket.socket() as s:  # a port nothing listens on
            s.bind(('127.0.0.1', 0)); closed = f'http://127.0.0.1:{s.getsockname()[1]}'
        site = bench.TASKS[0]['sites'][0]
        with launch() as url, tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'out'
            up = url.rsplit('/', 1)[0] + '/missing'  # a 404 still counts as up
            with patch.object(bench, 'SITE_URLS', {'up': up, 'down': closed}):
                self.assertIsNone(bench.site_down(['up']))
                self.assertEqual(bench.site_down(['up', 'down']), 'down')
            with tempfile.TemporaryDirectory() as fake, patch.dict('os.environ', self._fake_ssh(fake, 'sys.exit(1)\n')), \
                 patch.object(bench, 'SITE_URLS', {site: closed}), patch.object(bench, 'binary', side_effect=str), \
                 patch.object(bench, 'attempt', side_effect=AssertionError), redirect_stdout(io.StringIO()), \
                 redirect_stderr(io.StringIO()) as err:
                self.assertEqual(bench.main(['--task', T0, '--harness', 'pi', '--arm', 'playwright', '--execute',
                                             '--out', str(out)]), 2)
            self.assertFalse(out.exists())
        self.assertIn(f'Site check failed: no HTTP response from {site} at {closed}', err.getvalue())
        self.assertEqual(set(bench.SITE_URLS), {s for t in bench.TASKS for s in t['sites']})

    def test_hanging_site_host_fails_the_probe_before_prepare(self):
        cell = next(c for c in bench.matrix() if c['arm']=='playwright')
        start = time.monotonic()
        with patch.dict('os.environ', dict(ENV, BENCH_WAP_SSH=HANG, BENCH_WAP_SCRIPT='/tmp/wap_core.py')), \
             patch.object(run, 'PROBE_TIMEOUT', 0.5), patch.object(run, 'wap_core', side_effect=AssertionError('prepare called')), \
             tempfile.TemporaryDirectory() as tmp, self.assertRaises(subprocess.TimeoutExpired) as caught:
            run.attempt(cell, bench.TASKS[0], {}, 'pi', Path(tmp)/'log')
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(bench.infra(caught.exception), {'step': 'ssh_probe', 'returncode': 'timeout', 'detail': 'timeout'})

    def test_preflight_stops_before_the_first_cell(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'out'
            with patch.dict('os.environ', dict(ENV, BENCH_WAP_SSH=HANG, BENCH_WAP_SCRIPT='/tmp/wap_core.py')), \
                 patch.object(run, 'PROBE_TIMEOUT', 0.5), patch.object(bench, 'binary', side_effect=str), \
                 patch.object(bench, 'attempt', side_effect=AssertionError), redirect_stdout(io.StringIO()), \
                 redirect_stderr(io.StringIO()) as err:
                self.assertEqual(bench.main(['--task', T0, '--harness', 'pi', '--arm', 'playwright', '--execute',
                                             '--out', str(out)]), 2)
            self.assertFalse(out.exists())
        self.assertIn('Site host check `$BENCH_WAP_SSH true` failed: TimeoutExpired (timeout)', err.getvalue())

    @unittest.skipIf(os.name == 'nt', 'POSIX signals')
    def test_signal_stops_the_run_and_its_children(self):
        # prepare starts a child and hangs; SIGTERM, or SIGINT inherited as ignored (nohup ... &), must stop the run.
        body = ('child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])\n'
                'open(os.environ["FAKE_PIDS"] + ".tmp", "w").write(f"{os.getpid()} {child.pid}")\n'
                'os.replace(os.environ["FAKE_PIDS"] + ".tmp", os.environ["FAKE_PIDS"])\ntime.sleep(60)\n')
        ignore_sigint = lambda: signal.signal(signal.SIGINT, signal.SIG_IGN)
        for sig, preexec in ((signal.SIGTERM, None), (signal.SIGINT, ignore_sigint)):
            with self.subTest(signal=sig.name), tempfile.TemporaryDirectory() as tmp:
                out, pids = Path(tmp)/'out', Path(tmp)/'pids'
                env = {k: v for k, v in os.environ.items() if not k.startswith('BENCH_')}
                env.update(self._fake_ssh(tmp, body), FAKE_PIDS=str(pids), BENCH_PLAYWRIGHT=sys.executable,
                           BENCH_PI=sys.executable)
                # benchmark.py's main(), without the HTTP site preflight (no real site ports are touched).
                code = 'import sys, benchmark; benchmark.site_down = lambda sites: None; sys.exit(benchmark.main(sys.argv[1:]))'
                proc = subprocess.Popen([sys.executable, '-c', code, '--task', T0, '--harness', 'pi', '--arm', 'playwright',
                                         '--execute', '--out', str(out)], cwd=bench.ROOT,
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, preexec_fn=preexec)
                try:
                    deadline = time.monotonic() + 30
                    while not pids.exists() and time.monotonic() < deadline and proc.poll() is None:
                        time.sleep(0.05)
                    self.assertTrue(pids.exists(), 'fake prepare did not start')
                    proc.send_signal(sig)
                    _, stderr = proc.communicate(timeout=30)
                finally:
                    if proc.poll() is None:
                        proc.kill(); proc.wait()
                self.assertEqual(proc.returncode, 130, stderr)
                rows = [json.loads(line) for line in (out/'results.jsonl').read_text().splitlines()]
                self.assertEqual([(r['arm'], r['status'], r['error']) for r in rows], [('playwright', 'stopped', 'interrupted')])
                for pid in map(int, pids.read_text().split()):
                    deadline = time.monotonic() + 5
                    while self._alive(pid) and time.monotonic() < deadline:
                        time.sleep(0.05)
                    self.assertFalse(self._alive(pid), f'fake prepare process {pid} survived')

    @staticmethod
    def _alive(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True

    def test_main_restores_signal_handlers(self):
        before = {s: signal.getsignal(s) for s in bench.STOP_SIGNALS}
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', ENV), \
             patch.object(bench, 'binary', side_effect=str), patch.object(bench, 'settings', return_value=nullcontext({})), \
             patch.object(bench, 'attempt', side_effect=KeyboardInterrupt), redirect_stdout(io.StringIO()), \
             redirect_stderr(io.StringIO()):
            self.assertEqual(bench.main(['--task', T0, '--harness', 'pi', '--arm', 'playwright', '--execute',
                                         '--out', str(Path(tmp)/'out')]), 130)
            row = json.loads((Path(tmp)/'out/results.jsonl').read_text())
        self.assertEqual((row['status'], row['error']), ('stopped', 'interrupted'))
        self.assertEqual({s: signal.getsignal(s) for s in bench.STOP_SIGNALS}, before)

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
        self.assertEqual(ps['usage_source'], 'result')
        self.assertEqual(ps['cost_usd'], 0.005)
        self.assertEqual(ps['turns'], 2)
        self.assertEqual(ps['tool_calls'], 1)
        self.assertEqual(ps['tool_errors'], [{'tool': 'mcp__browser__browser_navigate', 'message': 'boom'}])
        self.assertTrue(ps['completed'])
        self.assertEqual(ps['final_answer'], 'done')
        partial_pi = summarize('pi', '\n'.join(json.dumps(e) for e in p_events[:3]))
        self.assertEqual((partial_pi['completed'], partial_pi['usage_source']), (False, 'partial_stream'))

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
        summary = lambda *args: subprocess.run([sys.executable, str(bench.ROOT/'summary.py'), *map(str, args)],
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

    def test_kitsune_settings_forwards_opt_in_server_env(self):
        runtime_env = {
            'BENCH_KITSUNE': '/fake/kitsune',
            'BENCH_KITSUNE_HTTP_PORT': '51001',
            'BENCH_KITSUNE_WS_PORT': '51002',
            'BENCH_KITSUNE_HOME': '/tmp/fake-home',
            'BENCH_KITSUNE_TOKEN': 'tok',
            'revision': '941c886',
        }
        class FakeProc:
            def poll(self): return None
            def terminate(self): pass
            def wait(self, timeout=None): return 0
        def fake_popen(argv, *args, **kwargs):
            folder = Path(argv[3])
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'env.json').write_text(json.dumps(runtime_env), encoding='utf-8')
            return FakeProc()
        base = {'BENCH_KITSUNE_CHECKOUT': '/fake/checkout', 'KITSUNE_HELPERS': '1'}
        with patch.object(bench.subprocess, 'Popen', side_effect=fake_popen):
            with patch.dict('os.environ', base, clear=True):
                with bench.settings({'arm': 'kitsune'}) as cfg:
                    self.assertNotIn('KITSUNE_COMPACT_OPERATIONS', cfg['env'])
                    self.assertNotIn('KITSUNE_OMIT_UNCHANGED_PREVIEWS', cfg['env'])
                    self.assertNotIn('KITSUNE_HELPERS', cfg['env'])
            with patch.dict('os.environ', {**base, 'KITSUNE_COMPACT_OPERATIONS': '1',
                                           'KITSUNE_OMIT_UNCHANGED_PREVIEWS': '1'}, clear=True):
                with bench.settings({'arm': 'kitsune'}) as cfg:
                    self.assertEqual(cfg['env']['KITSUNE_COMPACT_OPERATIONS'], '1')
                    self.assertEqual(cfg['env']['KITSUNE_OMIT_UNCHANGED_PREVIEWS'], '1')
                    self.assertNotIn('KITSUNE_HELPERS', cfg['env'])

