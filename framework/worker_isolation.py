"""Opt-in fail-closed macOS filesystem isolation for the Kitsune MCP worker (#230)."""
import os
import sys
from pathlib import Path

from framework import pi

ENV_VAR = 'BENCH_KITSUNE_ISOLATION'
SANDBOX_EXEC = '/usr/bin/sandbox-exec'
OPERATOR_PORTS = frozenset({'47651', '47652'})
_OFF = frozenset({'', '0', 'off', 'none', 'false'})
_ON = frozenset({'1', 'on', 'true', 'macos-sandbox'})


class WorkerIsolationError(RuntimeError):
    """Fail-closed isolation error carrying only a fixed sanitized reason code."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason
        self.step = 'worker_isolation'


def requested_mode(env=None):
    raw = ((os.environ if env is None else env).get(ENV_VAR) or '').strip().lower()
    if raw in _OFF:
        return 'off'
    if raw in _ON:
        return 'macos-sandbox'
    raise WorkerIsolationError('invalid_isolation_mode')


def status(env=None, platform=None):
    plat = sys.platform if platform is None else platform
    mode = requested_mode(env)
    if mode == 'off':
        return {'mode': 'off', 'enforced': False, 'status': 'disabled', 'platform': plat}
    return {'mode': mode, 'status': 'configured', 'platform': plat, 'mechanism': 'sandbox-exec'}


def _sbpl_str(path):
    text = str(path)
    if any(ch in text for ch in ('\x00', '\n', '\r')):
        raise WorkerIsolationError('invalid_path')
    return '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'


def _add_root(roots, path):
    try:
        resolved = Path(path).resolve()
    except OSError:
        return
    if resolved != Path('/') and resolved.exists() and resolved not in roots:
        roots.append(resolved)


def runtime_read_roots(command):
    """Collect minimal read-only runtime roots for a Kitsune venv/Python entrypoint."""
    # Never trust .pth/direct_url.json to widen the allowlist to a checkout or home.
    venv = Path(command).parent.parent.resolve()
    python = (venv / 'bin/python').resolve()
    if not python.is_file() or python.parent.name != 'bin':
        raise WorkerIsolationError('invalid_python_runtime')
    roots = [venv, python.parent.parent]
    source = venv.parent / 'src'
    if (source / 'kitsune').is_dir():
        roots.append(source.resolve())
    if any(root in (Path('/'), Path.home().resolve()) for root in roots):
        raise WorkerIsolationError('invalid_python_runtime')
    return roots


def render_profile(run_home, read_roots, bridge_port, agent_workdir=None):
    """Generate a deny-default macOS Seatbelt profile with explicit narrow read/write allowlists."""
    ro = list(read_roots)
    if agent_workdir is not None:
        _add_root(ro, agent_workdir)
    ro_expr = ' '.join(f'(subpath {_sbpl_str(p)})' for p in ro)
    exec_expr = ' '.join(f'(subpath {_sbpl_str(p)})' for p in read_roots)
    rh = _sbpl_str(run_home)
    return '\n'.join([
        '(version 1)', '(deny default)', '(allow process-fork)',
        f'(allow process-exec (literal "/usr/bin/env") {exec_expr})',
        '(allow process-info* (target same-sandbox))', '(allow signal (target same-sandbox))',
        '(allow sysctl-read)', '(allow mach-lookup)', '(allow ipc-posix-shm*)', '(allow file-ioctl)',
        f'(allow file-map-executable (subpath "/System") (subpath "/usr/lib") (subpath "/private/var/db/dyld") (literal "/usr/bin/env") {exec_expr})',
        f'(allow network-outbound (remote ip "localhost:{bridge_port}"))',
        '(allow file-read-metadata)',
        f'(allow file-read* (literal "/") (subpath "/System") (subpath "/usr/lib") (subpath "/usr/share") '
        f'(subpath "/private/var/db/dyld") (subpath "/dev") (literal "/usr/bin/env") '
        f'(literal "/private/etc/localtime") (literal "/private/etc/hosts") '
        f'(literal "/private/etc/resolv.conf") (literal "/private/var/run/resolv.conf") {ro_expr} (subpath {rh}))',
        f'(allow file-write* (subpath {rh}) (literal "/dev/null") (literal "/dev/zero") (literal "/dev/random") (literal "/dev/urandom"))',
        '',
    ])


def isolate_kitsune_worker(server, harness_dir, agent_workdir=None, *, mode=None, platform=None,
                           sandbox_exec=None, env=None):
    """Wrap a Kitsune MCP server config in macOS sandbox-exec when opted in; fail closed otherwise."""
    plat = sys.platform if platform is None else platform
    sandbox = SANDBOX_EXEC if sandbox_exec is None else sandbox_exec
    chosen = requested_mode(env) if mode is None else mode
    if chosen == 'off':
        return server, {'mode': 'off', 'enforced': False, 'status': 'disabled', 'platform': plat}
    if chosen != 'macos-sandbox':
        raise WorkerIsolationError('invalid_isolation_mode')
    if plat != 'darwin':
        raise WorkerIsolationError('unsupported_platform')
    if not (Path(sandbox).is_file() and os.access(sandbox, os.X_OK)):
        raise WorkerIsolationError('missing_sandbox_exec')
    if not isinstance(server, dict) or not server.get('command') or not isinstance(server.get('env'), dict):
        raise WorkerIsolationError('invalid_kitsune_config')
    cmd = Path(server['command'])
    if not (cmd.is_file() and os.access(cmd, os.X_OK)):
        raise WorkerIsolationError('invalid_kitsune_command')
    senv = server['env']
    raw_home, http_port, ws_port = senv.get('KITSUNE_HOME'), str(senv.get('KITSUNE_HTTP_PORT', '')), str(senv.get('KITSUNE_WS_PORT', ''))
    ports = (http_port, ws_port)
    if not raw_home or not senv.get('KITSUNE_TOKEN') or not all(
            port.isascii() and port.isdigit() and len(port) <= 5 and 1 <= int(port) <= 65535 for port in ports):
        raise WorkerIsolationError('invalid_kitsune_config')
    if any(str(int(port)) in OPERATOR_PORTS for port in ports):
        raise WorkerIsolationError('operator_port_forbidden')
    run_home, hres = Path(raw_home).resolve(), Path(harness_dir).resolve()
    if not run_home.is_dir() or run_home in {Path('/'), Path.home().resolve(), (Path.home() / '.kitsune').resolve()} or run_home in (hres, *hres.parents):
        raise WorkerIsolationError('invalid_kitsune_home')
    profile = Path(harness_dir) / 'kitsune-worker.sb'
    profile.write_text(render_profile(run_home, runtime_read_roots(cmd), http_port, agent_workdir), encoding='utf-8')
    profile.chmod(0o600)
    worker_env = dict(senv, HOME=str(run_home), TMPDIR=str(run_home), PATH='/usr/bin:/bin',
                      PYTHONDONTWRITEBYTECODE='1', PYTHONSAFEPATH='1')
    host_env = os.environ if env is None else env
    unset = sorted((set(pi.FORWARD_EXACT) | {k for k in host_env if k.endswith('_API_KEY') or k == 'WP_EVAL_TOKEN'}) - set(worker_env))
    env_args = [item for key in unset for item in ('-u', key)]
    wrapped = {'command': str(sandbox), 'args': ['-f', str(profile), '/usr/bin/env', *env_args, str(cmd), *list(server.get('args', ()))], 'env': worker_env}
    return wrapped, {'mode': 'macos-sandbox', 'enforced': True, 'status': 'enforced', 'platform': plat, 'mechanism': 'sandbox-exec'}
