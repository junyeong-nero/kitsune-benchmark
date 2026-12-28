"""Execute one WebArena-Pro cell; the public matrix entry point is benchmark.py."""
from contextlib import contextmanager
import csv
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

from framework import pi, transcript, worker_isolation
from framework.arms import surface
from framework.launch import launch
from framework.procs import GROUP, kill_tree

ROOT = Path(__file__).resolve().parents[1]
POLICY = ('Use only the designated browser and the task websites\' UI. No other websites, tabs you did not open, '
          'profiles, agents, shell commands, filesystem, page evaluation, source, storage, direct HTTP or site API calls. '
          'You are already signed in; do not sign out. The harness owns setup and teardown. If blocked, report it; '
          'do not switch tools.')
FINISH = ('When you are done, end your reply with one line: FINAL ANSWER: <answer>. If the task only asks you to '
          'change something, write FINAL ANSWER: done.')
KEEP = {'HOME','PATH','TMPDIR','LANG','USER','SHELL'}
# Windows: the profile and app-data folders (CLI sign-in), temp and executable lookup.
KEEP_WINDOWS = {'USERPROFILE','HOMEDRIVE','HOMEPATH','APPDATA','LOCALAPPDATA','PROGRAMDATA','TEMP','TMP','SYSTEMROOT',
                'SYSTEMDRIVE','WINDIR','COMSPEC','PATHEXT','USERNAME'}
PROBE_TIMEOUT = 30  # seconds for `BENCH_WAP_SSH true`; a lost site host otherwise hangs prepare for up to 900 s
WINDOWS_ACL_TIMEOUT = 15  # seconds for `whoami` / `icacls` boundary calls
# Deny write and delete-child (inherited by files/subdirs) while keeping READ/EXECUTE and WRITE_DAC intact
# so the unprivileged directory owner can always remove the deny ACE via `/remove:d` during teardown.
WINDOWS_DENY_PERMS = '(OI)(CI)(W,DC)'
_WINDOWS_SID_RE = re.compile(r'^S-1-\d+(?:-\d+)+$')
_WINDOWS_UNSAFE_PRINCIPAL_RE = re.compile(r'[:(),;/\\*?"\'<>|&`$\x00-\x1f\x7f]')


def _os_name():
    return os.name


def _warn_workdir_boundary(message):
    print(f'warning: {message}', file=sys.stderr)


def _parse_whoami_sid(output):
    if '\x00' in output:
        return None
    try:
        for row in csv.reader(io.StringIO(output)):
            if len(row) >= 2:
                candidate = row[1].strip()
                if _WINDOWS_SID_RE.fullmatch(candidate):
                    return candidate
    except csv.Error:
        return None
    return None


def _valid_windows_token(value):
    token = (value or '').strip()
    if not token or len(token) > 256:
        return None
    if token[0] in '*-/\\' or _WINDOWS_UNSAFE_PRINCIPAL_RE.search(token):
        return None
    return token


def _windows_current_principal():
    """Resolve the current Windows user as `*<SID>` via whoami, falling back to validated env vars."""
    try:
        proc = subprocess.run(
            ['whoami', '/user', '/fo', 'csv', '/nh'],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors='replace',
            timeout=WINDOWS_ACL_TIMEOUT,
            shell=False,
        )
    except (OSError, subprocess.SubprocessError):
        proc = None
    if proc is not None and proc.returncode == 0 and proc.stdout:
        sid = _parse_whoami_sid(proc.stdout)
        if sid:
            return f'*{sid}'
    user = _valid_windows_token(os.environ.get('USERNAME', ''))
    if not user:
        return None
    raw_domain = os.environ.get('USERDOMAIN', '')
    if raw_domain.strip():
        domain = _valid_windows_token(raw_domain)
        if not domain:
            return None
        return f'{domain}\\{user}'
    return user


def _clear_windows_readonly(workdir):
    """Best-effort clear of Windows read-only attributes before TemporaryDirectory cleanup."""
    try:
        os.chmod(workdir, 0o700)
    except OSError:
        pass
    try:
        for child in workdir.rglob('*'):
            try:
                if child.is_symlink():
                    continue
                os.chmod(child, 0o700)
            except OSError:
                pass
    except OSError:
        pass


def _lock_agent_workdir(agent_workdir):
    """Enforce a write-restricted boundary on agent_workdir before launching the agent.

    Returns an opaque lock state for `_unlock_agent_workdir`, or None when locking was skipped or failed.
    """
    workdir = agent_workdir if isinstance(agent_workdir, Path) else Path(agent_workdir)
    platform = _os_name()
    if platform == 'posix':
        wrapper = workdir / 'browser'
        if wrapper.exists():
            wrapper.chmod(0o500)
        workdir.chmod(0o500)
        return {'platform': 'posix'}
    if platform == 'nt':
        principal = _windows_current_principal()
        if not principal:
            _warn_workdir_boundary('windows agent workdir lock skipped (principal unavailable)')
            return None
        cmd = ['icacls', str(workdir), '/deny', f'{principal}:{WINDOWS_DENY_PERMS}']
        try:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=WINDOWS_ACL_TIMEOUT,
                shell=False,
            )
        except FileNotFoundError:
            _warn_workdir_boundary('windows agent workdir lock skipped (icacls unavailable)')
            return None
        except (OSError, subprocess.SubprocessError) as exc:
            _warn_workdir_boundary(f'windows agent workdir lock failed ({type(exc).__name__})')
            return None
        except BaseException:
            # Best-effort idempotent teardown if interrupted while icacls /deny may already have written the ACE.
            _unlock_agent_workdir(workdir, {'platform': 'nt', 'principal': principal})
            raise
        if proc.returncode != 0:
            _warn_workdir_boundary(f'windows agent workdir lock failed (exit {proc.returncode})')
            return None
        return {'platform': 'nt', 'principal': principal}
    return None


def _unlock_agent_workdir(agent_workdir, lock_state):
    """Restore agent_workdir permissions before TemporaryDirectory cleanup."""
    if not lock_state:
        return
    workdir = agent_workdir if isinstance(agent_workdir, Path) else Path(agent_workdir)
    platform = lock_state.get('platform')
    if platform == 'posix':
        if workdir.exists():
            workdir.chmod(0o700)
            wrapper = workdir / 'browser'
            if wrapper.exists():
                wrapper.chmod(0o700)
        return
    if platform == 'nt':
        principal = lock_state.get('principal')
        if principal and workdir.exists():
            cmd = ['icacls', str(workdir), '/remove:d', principal]
            try:
                proc = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=WINDOWS_ACL_TIMEOUT,
                    shell=False,
                )
            except FileNotFoundError:
                _warn_workdir_boundary('windows agent workdir unlock skipped (icacls unavailable)')
            except (OSError, subprocess.SubprocessError) as exc:
                _warn_workdir_boundary(f'windows agent workdir unlock failed ({type(exc).__name__})')
            else:
                if proc.returncode != 0:
                    _warn_workdir_boundary(f'windows agent workdir unlock failed (exit {proc.returncode})')
        if workdir.exists():
            _clear_windows_readonly(workdir)


@contextmanager
def agent_workdir_boundary(agent_workdir):
    """Lock agent_workdir against writes for the duration of an agent run and always restore on exit."""
    lock_state = _lock_agent_workdir(agent_workdir)
    try:
        yield lock_state
    finally:
        _unlock_agent_workdir(agent_workdir, lock_state)


@contextmanager
def step(name):
    """Tag an exception with the stage it came from, unless an inner stage already did (benchmark.py records it)."""
    try:
        yield
    except Exception as exc:
        if not hasattr(exc, 'step'):
            exc.step = name
        raise


def run_group(cmd, timeout):
    """Run cmd in its own process group and kill the group on return, timeout or interrupt: an ssh wrapper's own
    children (e.g. gh codespace ssh -> ssh) would otherwise outlive it. Raises like subprocess.run(check=True)."""
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          env={**os.environ, 'WP_URL_MODE': 'port'}, **GROUP) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        finally:
            kill_tree(proc)
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, cmd, stdout, stderr)
    return stdout


def ssh_probe():
    """With BENCH_WAP_SSH, check that the site host still answers before using it."""
    ssh = shlex.split(os.environ.get('BENCH_WAP_SSH', ''))
    if ssh:
        run_group([*ssh, 'true'], PROBE_TIMEOUT)


def wap_core(*args):
    core = os.environ['BENCH_WAP_CORE']
    ssh = shlex.split(os.environ.get('BENCH_WAP_SSH', ''))
    script = os.environ['BENCH_WAP_SCRIPT'] if ssh else str(ROOT / 'framework/wap_core.py')
    cmd = ['uv', 'run', '--locked', '--directory', core, 'python', script, *args]
    if ssh:
        cmd = [*ssh, 'export PATH=$HOME/.local/bin:$PATH WP_URL_MODE=port; ' + shlex.join(cmd)]
    return json.loads(run_group(cmd, 900).strip().splitlines()[-1])


def agent(harness, executable, model, surfaced, prompt, folder, timeout, harness_dir=None):
    if harness != 'pi':
        raise ValueError(f'Unsupported harness: {harness}')
    servers, _ = surfaced
    env = {k: v for k, v in os.environ.items() if k in KEEP | KEEP_WINDOWS}
    agent_root = harness_dir or (folder.parent / 'harness' if folder.name == 'agent' and (folder.parent / 'harness').is_dir() else folder)
    cmd = pi.command(executable, model, servers, env, prompt, folder, agent_root=agent_root)
    start = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, encoding='utf-8', errors='replace', **GROUP)
    expired = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        expired = True
    finally:
        kill_tree(proc)
        if expired:
            stdout, stderr = proc.communicate()
        proc.wait()
    return stdout, stderr, proc.returncode, expired, round(time.monotonic() - start, 3)


def attempt(cell, task, settings, executable, log):
    with tempfile.TemporaryDirectory(prefix='browser-bench-') as tmp, launch() as launch_url:
        folder = Path(tmp)
        harness_dir = folder / 'harness'
        harness_dir.mkdir(mode=0o700)
        if _os_name() == 'posix':
            harness_dir.chmod(0o700)
        agent_workdir = folder / 'agent'
        agent_workdir.mkdir(mode=0o700)
        state = (f'/tmp/wap-bench/{folder.name}' if os.environ.get('BENCH_WAP_SSH') else str(harness_dir / 'wap'))
        with step('ssh_probe'):
            ssh_probe()
        with step('prepare'):
            prep = wap_core('prepare', task['task_id'], state)
        urls = prep['urls']; states = {}
        for site, storage in prep['states'].items():
            states[site] = harness_dir / f'{site}.json'
            states[site].write_text(json.dumps(storage))
        login = dict(states=states, urls=urls, credentials=prep['credentials'], launch=launch_url)
        # An error while entering surface() is the sign-in; one inside its body is the agent's.
        try:
            with step('sign_in'), surface(cell['arm'], settings, harness_dir, urls[task['sites'][0]], login,
                                          workdir=agent_workdir) as surfaced:
                sites = '\n'.join(f'- {s}: {urls[s]}' for s in task['sites'])
                prompt = f'{surfaced[1]}\n\nTask websites:\n{sites}\nRules: {POLICY}\nTask: {task["intent"]}\n{FINISH}'
                with agent_workdir_boundary(agent_workdir), step('agent'):
                    stdout, stderr, rc, expired, seconds = agent(
                        cell['harness'], executable, cell['model'], surfaced, prompt, agent_workdir, cell['timeout'])
        finally:
            if _os_name() == 'posix':
                if agent_workdir.exists():
                    agent_workdir.chmod(0o700)
                wrapper = agent_workdir / 'browser'
                if wrapper.exists():
                    wrapper.chmod(0o700)
        log.write_text(stdout + ('\n# stderr\n' + stderr if stderr else ''), encoding='utf-8')
        summary = transcript.summarize(cell['harness'], stdout)
        answer = summary.get('final_answer') or ''
        with step('ssh_probe'):
            ssh_probe()  # the host may have gone away during the agent's run
        with step('grade'):
            grade = wap_core('grade', task['task_id'], state, answer)
        graded = 'pass' if grade['success'] else 'fail'
        error = 'timeout' if expired else f'agent_exit_{rc}' if rc else None if summary['completed'] else 'incomplete'
        row = dict(summary, graded=graded, status='error' if error else graded, error=error, agent_seconds=seconds,
                   score=grade['score'], answer=answer, rubrics=grade['nodes'])
        if cell['arm'] == 'kitsune':
            row['worker_isolation'] = worker_isolation.status()
        return row
