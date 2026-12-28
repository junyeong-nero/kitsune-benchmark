import http.server, json, os, socketserver, subprocess, sys, tempfile, threading, unittest, venv
from pathlib import Path
from unittest.mock import patch

import benchmark as bench
from framework import arms, worker_isolation as wi

_HAS_MAC_SANDBOX = sys.platform == 'darwin' and Path(wi.SANDBOX_EXEC).is_file()


def _server(cmd, home, port=51234, ws=51235, token='tok-private'):
    return {'command': str(cmd), 'env': {'KITSUNE_HOME': str(home), 'KITSUNE_HTTP_PORT': str(port),
                                         'KITSUNE_WS_PORT': str(ws), 'KITSUNE_TOKEN': token}}


class WorkerIsolationTests(unittest.TestCase):
    def test_opt_in_default_off_and_fail_closed_classifications(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            harness, home, cmd = root / 'harness', root / 'home', root / 'kitsune'
            harness.mkdir(); home.mkdir(); cmd.write_text('#!/bin/sh\n'); cmd.chmod(0o700)
            srv = _server(cmd, home)
            unchanged, info = wi.isolate_kitsune_worker(srv, harness, env={})
            self.assertEqual((unchanged, info['enforced'], info['status']), (srv, False, 'disabled'))
            for reason, kwargs in [
                ('invalid_isolation_mode', dict(mode='bogus')),
                ('unsupported_platform', dict(mode='macos-sandbox', platform='linux')),
                ('unsupported_platform', dict(mode='macos-sandbox', platform='win32')),
                ('missing_sandbox_exec', dict(mode='macos-sandbox', platform='darwin', sandbox_exec=str(root / 'nope'))),
            ]:
                with self.assertRaises(wi.WorkerIsolationError) as c:
                    wi.isolate_kitsune_worker(srv, harness, **kwargs)
                self.assertEqual(bench.infra(c.exception), {'step': 'worker_isolation', 'detail': reason})
            for reason, bad in [('operator_port_forbidden', _server(cmd, home, port=47651)),
                                ('operator_port_forbidden', _server(cmd, home, ws=47652)),
                                ('invalid_kitsune_home', _server(cmd, Path.home())),
                                ('invalid_kitsune_home', _server(cmd, root)),
                                ('invalid_kitsune_config', _server(cmd, home, token=''))]:
                with self.assertRaises(wi.WorkerIsolationError) as c:
                    wi.isolate_kitsune_worker(bad, harness, mode='macos-sandbox', platform='darwin', sandbox_exec=sys.executable)
                self.assertEqual(c.exception.reason, reason); self.assertNotIn('tok-private', str(c.exception))

    def test_surface_keeps_pre_login_unsandboxed_and_isolates_only_mcp_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            harness, work, home, vbin = root / 'harness', root / 'agent', root / 'home', root / 'venv' / 'bin'
            for d in (harness, work, home, vbin):
                d.mkdir(parents=True)
            cmd, py = vbin / 'kitsune', vbin / 'python'
            for exe in (cmd, py):
                exe.write_text('#!/bin/sh\n'); exe.chmod(0o700)
            state = harness / 's.json'; state.write_text(json.dumps({'cookies': [], 'origins': []}))
            seen = []
            with patch.dict('os.environ', {wi.ENV_VAR: 'macos-sandbox', 'ANTHROPIC_API_KEY': 'sk-secret'}), \
                 patch.object(wi, 'SANDBOX_EXEC', sys.executable), patch.object(wi.sys, 'platform', 'darwin'), \
                 patch.object(arms.subprocess, 'run', side_effect=lambda argv, **kw: seen.append(argv)):
                with arms.surface('kitsune', _server(cmd, home), harness, 'http://localhost',
                                  login={'states': {'s': state}, 'urls': {'s': 'http://localhost'}}, workdir=work) as (servers, _):
                    self.assertEqual((seen[0][0], servers['browser']['command']), (str(py), sys.executable))
                    joined = ' '.join(servers['browser']['args'])
                    self.assertNotIn('tok-private', joined); self.assertNotIn('sk-secret', joined)
                    self.assertTrue((harness / 'kitsune-worker.sb').is_file())

    @unittest.skipUnless(_HAS_MAC_SANDBOX, 'macOS sandbox-exec required')
    def test_macos_sandbox_positive_and_negative_absolute_paths(self):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(b'BRIDGE_OK')
            def log_message(self, *a): pass
        srv_ok, srv_no = socketserver.TCPServer(('127.0.0.1', 0), H), socketserver.TCPServer(('127.0.0.1', 0), H)
        p_ok, p_no = srv_ok.server_address[1], srv_no.server_address[1]
        for s in (srv_ok, srv_no):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                harness, work, home = root / 'harness', root / 'agent', root / 'home'
                for d in (harness, work, home):
                    d.mkdir(mode=0o700)
                secret = harness / 'auth.json'; secret.write_text('TOP_SECRET')
                (home / 'in.txt').write_text('PRIV_OK'); (home / 'escape.txt').symlink_to(secret)
                vdir = root / 'venv'; venv.create(vdir, with_pip=False, symlinks=True)
                wrapped, info = wi.isolate_kitsune_worker(
                    _server(vdir / 'bin' / 'python', home, port=p_ok), harness, work, mode='macos-sandbox',
                    env={wi.ENV_VAR: 'macos-sandbox', 'ANTHROPIC_API_KEY': 'sk-ant', 'WP_EVAL_TOKEN': 'wp-sec'})
                self.assertTrue(info['enforced'])
                self.assertNotIn('(allow default)', (harness / 'kitsune-worker.sb').read_text())
                probe = f"""
import json, os, subprocess, sys, urllib.request
from pathlib import Path
def denied(fn):
    try: fn(); return False
    except (PermissionError, OSError): return True
Path({str(home / 'out.txt')!r}).write_text('WROTE_OK')
child = subprocess.run([sys.executable, '-c',
    'from pathlib import Path\\ntry: Path(' + repr({str(secret)!r}) + ').read_text(); print("ALLOW")\\nexcept PermissionError: print("DENY")'
], capture_output=True, text=True)
print(json.dumps({{
    'read_priv': Path({str(home / 'in.txt')!r}).read_text(),
    'write_priv': Path({str(home / 'out.txt')!r}).read_text(),
    'bridge_ok': urllib.request.urlopen('http://127.0.0.1:{p_ok}/', timeout=3).read().decode(),
    'other_port_denied': denied(lambda: urllib.request.urlopen('http://127.0.0.1:{p_no}/', timeout=3)),
    'read_harness_denied': denied(lambda: Path({str(secret)!r}).read_text()),
    'list_harness_denied': denied(lambda: os.listdir({str(harness)!r})),
    'read_real_home_denied': denied(lambda: os.listdir({str(Path.home().resolve())!r})),
    'read_etc_passwd_denied': denied(lambda: Path('/etc/passwd').read_text()),
    'symlink_escape_denied': denied(lambda: Path({str(home / 'escape.txt')!r}).read_text()),
    'write_harness_denied': denied(lambda: Path({str(harness / 'x')!r}).write_text('no')),
    'write_workdir_denied': denied(lambda: Path({str(work / 'x')!r}).write_text('no')),
    'write_tmp_denied': denied(lambda: Path({str(root / 'outside')!r}).write_text('no')),
    'write_venv_denied': denied(lambda: Path({str(vdir / 'x')!r}).write_text('no')),
    'sh_exec_denied': denied(lambda: subprocess.run(['/bin/sh', '-c', 'echo no'])),
    'child_read_denied': child.returncode == 0 and child.stdout.strip() == 'DENY',
    'secrets_stripped': 'ANTHROPIC_API_KEY' not in os.environ and 'WP_EVAL_TOKEN' not in os.environ,
    'bridge_token_present': os.environ.get('KITSUNE_TOKEN') == 'tok-private',
}}))"""
                work.chmod(0o500)
                try:
                    proc = subprocess.run([wrapped['command'], *wrapped['args'], '-c', probe], cwd=str(work),
                                          env={**os.environ, 'ANTHROPIC_API_KEY': 'sk-ant', 'WP_EVAL_TOKEN': 'wp-sec', **wrapped['env']},
                                          capture_output=True, text=True, timeout=30)
                finally:
                    work.chmod(0o700)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                out = json.loads(proc.stdout)
                self.assertEqual((out['read_priv'], out['write_priv'], out['bridge_ok']), ('PRIV_OK', 'WROTE_OK', 'BRIDGE_OK'))
                self.assertTrue(all(v for k, v in out.items() if k not in ('read_priv', 'write_priv', 'bridge_ok')), out)
        finally:
            srv_ok.shutdown(); srv_no.shutdown(); srv_ok.server_close(); srv_no.server_close()

if __name__ == '__main__':
    unittest.main()
