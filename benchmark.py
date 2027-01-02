"""Plan (default) or execute the serial Pi WebArena-Pro matrix.

Arms: Aside, EgoLite, Playwright MCP, Kitsune, mozilla/firefox-mcp and dh1011/firefox-mcp. The agent host can be
macOS, Linux or Windows; Aside and EgoLite are macOS apps and are left out of the default plan elsewhere.
"""
import argparse
from contextlib import ExitStack, contextmanager
import http.client
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from framework import family
from framework.arms import ARMS, MAC_ONLY, binary, chrome_devtools, config
from framework.procs import WINDOWS, kill_tree
from framework.runner import attempt, ssh_probe, step
from framework.worker_isolation import WorkerIsolationError

DEFAULT_MODEL = 'claude-opus-5-5'
MODELS = {'pi': DEFAULT_MODEL}
TASKS = json.loads((ROOT / 'testset/webarena-pro.json').read_text(encoding='utf-8'))
DEFAULT_ARMS = ARMS if sys.platform == 'darwin' else tuple(a for a in ARMS if a not in MAC_ONLY)
STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)
REMOTE_STEPS = ('preflight', 'ssh_probe', 'prepare', 'grade')  # run over BENCH_WAP_SSH when it is set
# Core's port-mode site URLs (wap_core.py tasks), the ports BENCH_WAP_SSH forwards; the preflight GETs each planned site.
SITE_URLS = {site: url for task in json.loads((ROOT / 'testset/webarena-pro-pool.json').read_text(encoding='utf-8'))
             for site, url in task['urls'].items()}
# Opt-in Kitsune MCP server env vars forwarded from the benchmark host environment when explicitly set.
KITSUNE_SERVER_ENV = ('KITSUNE_COMPACT_OPERATIONS', 'KITSUNE_OMIT_UNCHANGED_PREVIEWS')
SITE_TIMEOUT = 10


def matrix(tasks=TASKS, arms=None, model=None):
    arms = arms or DEFAULT_ARMS
    models = {h: model or default for h, default in MODELS.items()}
    for harness, chosen in models.items():
        for i, task in enumerate(tasks):
            start = i % len(arms)
            for arm in arms[start:] + arms[:start]:
                yield dict(harness=harness, model=chosen, task=task['id'], split=task['split'], arm=arm,
                           browser_mode='existing-profile' if arm in ('aside', 'egolite') else 'isolated', timeout=600)


@contextmanager
def settings(cell, logs=None):
    """Browser settings for one cell. With logs, keep the private Kitsune bridge and browser logs there."""
    arm = cell['arm']
    if arm in family.ARMS:
        with ExitStack() as stack:
            with step('browser_setup'):
                server = stack.enter_context(family.settings(arm))
            yield server
        return
    if arm == 'chrome-devtools':
        with ExitStack() as stack:
            with step('browser_setup'):
                server = stack.enter_context(chrome_devtools())
            yield server
        return
    if arm != 'kitsune':
        with step('browser_setup'):
            browser = config(arm)
        yield browser
        return
    # Private runtime only for the Kitsune attempt; do not target the user's bridge/profile.
    with tempfile.TemporaryDirectory(prefix='bench-kitsune-') as tmp:
        folder = Path(tmp) / 'runtime'
        proc = subprocess.Popen([sys.executable, str(ROOT / 'scripts/kitsune_runtime.py'),
                                 os.environ['BENCH_KITSUNE_CHECKOUT'], str(folder)])
        try:
            with step('kitsune_runtime'):
                deadline = time.monotonic() + 140
                while not (folder / 'env.json').is_file():
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError('private Kitsune bridge/Firefox failed to start')
                    time.sleep(.25)
                env = json.loads((folder / 'env.json').read_text(encoding='utf-8'))
                if 'kitsune_revision' in cell and env['revision'] != cell['kitsune_revision']:
                    raise RuntimeError('private Kitsune revision differs from the recorded checkout')
            server_env = {k.removeprefix('BENCH_'): env[k] for k in
                          ('BENCH_KITSUNE_HTTP_PORT', 'BENCH_KITSUNE_WS_PORT', 'BENCH_KITSUNE_HOME', 'BENCH_KITSUNE_TOKEN')}
            server_env['KITSUNE_NO_BRIDGE_RESTART'] = '1'
            for key in KITSUNE_SERVER_ENV:
                if value := os.environ.get(key):
                    server_env[key] = value
            yield {'command': env['BENCH_KITSUNE'], 'env': server_env}
        finally:
            if logs:
                audit(folder, logs)
            if WINDOWS:
                kill_tree(proc)  # terminate() would skip the runtime's own cleanup of its bridge and browser
            elif proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=30)
            if logs:
                logs.mkdir(parents=True, exist_ok=True)
                for name in ('bridge.log', 'firefox.log'):
                    if (folder / name).is_file():
                        shutil.copy(folder / name, logs / name)


def audit(runtime, logs):
    """Best effort: save the private bridge's command audit (no typed values or secrets) before teardown."""
    try:
        env = json.loads((runtime / 'env.json').read_text(encoding='utf-8'))
        request = urllib.request.Request(f'http://127.0.0.1:{env["BENCH_KITSUNE_HTTP_PORT"]}/api/audit', data=b'{"limit": 100000}',
                                         headers={'Authorization': 'Bearer ' + env['BENCH_KITSUNE_TOKEN'],
                                                  'Content-Type': 'application/json'})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as response:
            body = response.read()
        logs.mkdir(parents=True, exist_ok=True)
        (logs / 'audit.json').write_bytes(body)
    except (OSError, ValueError, KeyError) as exc:
        print(f'warning: Kitsune audit not saved: {type(exc).__name__}', file=sys.stderr)


def pi_binary():
    path = binary(os.environ.get('BENCH_PI') or 'pi')
    if WINDOWS and Path(path).suffix.lower() in ('.cmd', '.bat'):
        # cmd.exe cuts an argument at its first newline, and the prompt has several.
        raise ValueError(f'pi resolves to the {path} shim; set BENCH_PI to a native pi executable')
    return path


def infra(exc):
    """What results.jsonl may say about an infrastructure error: the step, the return code ('timeout' for a timeout)
    and a fixed classification. Never the exception text: commands, stdout and stderr can hold storage state and
    credentials."""
    out = {'step': getattr(exc, 'step', None)}
    stderr = ''
    if isinstance(exc, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
        out['returncode'] = 'timeout' if isinstance(exc, subprocess.TimeoutExpired) else exc.returncode
        stderr = exc.stderr.decode(errors='replace') if isinstance(exc.stderr, bytes) else exc.stderr or ''
    # Only a call over BENCH_WAP_SSH is classified as a site host problem; stderr is matched, never recorded.
    if isinstance(exc, WorkerIsolationError):
        return dict(out, detail=exc.reason)
    remote = bool(os.getenv('BENCH_WAP_SSH')) and out['step'] in REMOTE_STEPS
    detail = ('http_402_billing' if remote and 'HTTP 402' in stderr else  # gh codespace ssh on a codespace stopped for billing
              'ssh_unreachable' if remote and out.get('returncode') == 255 else  # ssh's own exit status for its errors
              'timeout' if out.get('returncode') == 'timeout' else 'unknown')
    return dict(out, detail=detail)


def site_down(sites):
    """The first of sites whose URL gives no HTTP response (any status counts as up), or None."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for site in sites:
        try:
            opener.open(SITE_URLS[site], timeout=SITE_TIMEOUT).close()
        except urllib.error.HTTPError as exc:
            exc.close()
        except (OSError, http.client.HTTPException):
            return site
    return None


def stop_on_signal(signum, frame):
    """SIGTERM/SIGINT: raise in the main thread so settings() and agent() tear down what they started."""
    for sig in STOP_SIGNALS:
        signal.signal(sig, signal.SIG_IGN)  # a repeated signal must not cut that teardown short
    raise KeyboardInterrupt


def kitsune_synced(checkout):
    """Whether the checkout's .venv matches its uv.lock. A stale venv (e.g. without Windows-only psutil) looks like a bug."""
    return subprocess.run(['uv', 'sync', '--locked', '--check', '--directory', checkout], capture_output=True).returncode == 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--execute', action='store_true', help='actually reset sites and invoke Pi')
    p.add_argument('--out', type=Path, help='new private run directory (default: runs/<timestamp>)')
    p.add_argument('--model', default=DEFAULT_MODEL,
                   help='Pi model pattern (provider/id[:thinking], default: %(default)s)')
    p.add_argument('--task', action='append', choices=[t['id'] for t in TASKS],
                   help='only these tasks (repeatable; one task alone is a smoke run)')
    p.add_argument('--harness', action='append', choices=list(MODELS), help='only these agents (repeatable)')
    p.add_argument('--arm', action='append', choices=DEFAULT_ARMS, help='only these browser arms (repeatable)')
    args = p.parse_args(argv)
    tasks = {t['id']: t for t in TASKS}
    # Filters keep the full matrix's order, so a subset runs its cells in the published arm rotation.
    cells = [c for c in matrix(model=args.model) if all(not chosen or c[key] in chosen for key, chosen in
                                                        (('task', args.task), ('harness', args.harness), ('arm', args.arm)))]
    if not args.execute:
        print(json.dumps(cells, indent=2)); return 0
    used = {c['arm'] for c in cells}
    for key in ['BENCH_WAP_CORE'] + (['BENCH_WAP_SCRIPT'] if os.getenv('BENCH_WAP_SSH') else []) \
            + (['BENCH_KITSUNE_CHECKOUT'] if 'kitsune' in used else []) \
            + (['BENCH_FAMILY_ROOT'] if used & set(family.ARMS) else []):
        if not os.getenv(key):
            p.error(f'set {key} first (see README)')
    if 'kitsune' in used and not kitsune_synced(os.environ['BENCH_KITSUNE_CHECKOUT']):
        p.error('BENCH_KITSUNE_CHECKOUT: .venv does not match uv.lock; run `uv sync --locked` there first')
    executables = {h: pi_binary() for h in MODELS}
    # SIGINT too: a run started in the background (nohup ... &) inherits it as ignored.
    previous = {sig: signal.signal(sig, stop_on_signal) for sig in STOP_SIGNALS}
    try:
        return execute(cells, tasks, executables, args.out or Path('runs') / time.strftime('%Y%m%d-%H%M%S'))
    except KeyboardInterrupt:
        print('Interrupted; stopped.', file=sys.stderr)
        return 130
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def execute(cells, tasks, executables, folder):
    # Preflight over BENCH_WAP_SSH: the host answers, then every planned site answers through its forwarded port.
    try:
        with step('preflight'):
            ssh_probe()
    except Exception as exc:
        print(f'Site host check `$BENCH_WAP_SSH true` failed: {type(exc).__name__} ({infra(exc)["detail"]}); stopped.',
              file=sys.stderr)
        return 2
    down = os.getenv('BENCH_WAP_SSH') and site_down(sorted({s for c in cells for s in tasks[c['task']]['sites']}))
    if down:
        print(f'Site check failed: no HTTP response from {down} at {SITE_URLS[down]}; stopped.', file=sys.stderr)
        return 2
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    (folder / 'plan.json').write_text(json.dumps(cells, indent=2))
    with (folder / 'results.jsonl').open('x', encoding='utf-8') as out:
        for i, cell in enumerate(cells, 1):
            log = folder / f'{i:03}-{cell["harness"]}-{cell["task"]}-{cell["arm"]}.jsonl'
            print(f'[{i}/{len(cells)}] {log.stem}', flush=True)
            try:
                with settings(cell, folder / (log.stem + '-runtime')) as browser:
                    row = attempt(cell, tasks[cell['task']], browser, executables[cell['harness']], log)
            except KeyboardInterrupt:  # from stop_on_signal(), after the cell's teardown ran
                out.write(json.dumps(dict(cell, status='stopped', error='interrupted')) + '\n')
                print(f'Interrupted; stopped. See {folder}', file=sys.stderr)
                return 130
            except Exception as exc:
                # Do not leak commands, storage state or credentials. Never count infra errors as task failures.
                detail = infra(exc)
                out.write(json.dumps(dict(cell, status='infra_error', error=type(exc).__name__, **detail)) + '\n')
                print(f'Infrastructure failure: {type(exc).__name__} at {detail["step"] or "an unnamed step"} '
                      f'({detail["detail"]}); stopped. See {folder}', file=sys.stderr)
                return 2
            out.write(json.dumps(dict(cell, **row, transcript=log.name)) + '\n'); out.flush()
            if row['status'] == 'error' and row['error'] != 'timeout':
                return 2  # subscription/agent failure: do not burn through the remaining matrix
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
