from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import benchmark as bench
from framework import runner as run


FAKE_SID = 'S-1-5-21-3623811015-3361044348-30300820-1013'
FAKE_WHOAMI_CSV = f'"DESKTOP-TEST\\alice","{FAKE_SID}"\r\n'
BASE_ENV = dict(BENCH_WAP_CORE='core', BENCH_WAP_SSH='')


def _completed(args, returncode=0, stdout='', stderr=''):
    return subprocess.CompletedProcess(args=args, returncode=returncode, stdout=stdout, stderr=stderr)


def _ok_pi_stream():
    events = [
        {'type': 'message_end', 'message': {
            'role': 'assistant',
            'content': [{'type': 'text', 'text': 'FINAL ANSWER: done'}],
            'stopReason': 'stop',
        }},
        {'type': 'turn_end'},
        {'type': 'agent_settled', 'aborted': False},
    ]
    return '\n'.join(json.dumps(e) for e in events)


def _fake_wap_core(task):
    def core(cmd, task_id, state, *args):
        if cmd == 'grade':
            return {'success': True, 'score': 1.0, 'nodes': []}
        return {
            'urls': {s: 'http://localhost' for s in task['sites']},
            'states': {s: {'cookies': []} for s in task['sites']},
            'credentials': {},
        }
    return core


class WindowsBoundaryTests(unittest.TestCase):
    def test_windows_normal_completion_locks_and_unlocks_before_cleanup(self):
        cell = next(c for c in bench.matrix() if c['arm'] == 'playwright')
        task = bench.TASKS[0]
        events = []
        sub_calls = []
        seen = {}

        def fake_run(cmd, **kwargs):
            sub_calls.append((cmd, kwargs))
            if cmd[0] == 'whoami':
                events.append(('whoami', cmd))
                return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
            if cmd[0] == 'icacls' and '/deny' in cmd:
                events.append(('deny', cmd, Path(cmd[1]).exists()))
                return _completed(cmd, 0, stdout='processed file')
            if cmd[0] == 'icacls' and '/remove:d' in cmd:
                events.append(('remove_d', cmd, Path(cmd[1]).exists()))
                return _completed(cmd, 0, stdout='processed file')
            raise AssertionError(f'Unexpected command: {cmd}')

        def fake_agent(h, exe, model, surfaced, prompt, folder, timeout):
            seen['workdir'] = folder
            events.append(('agent', str(folder)))
            return _ok_pi_stream(), '', 0, False, 0.25

        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', BASE_ENV), \
             patch.object(run, '_os_name', return_value='nt'), \
             patch.object(run.subprocess, 'run', side_effect=fake_run), \
             patch.object(run, 'wap_core', _fake_wap_core(task)), \
             patch.object(run, 'agent', fake_agent):
            result = run.attempt(cell, task, {'command': 'pw', 'args': []}, 'pi', Path(tmp) / 'log')

        workdir = seen['workdir']
        expected_principal = f'*{FAKE_SID}'
        self.assertEqual([e[0] for e in events], ['whoami', 'deny', 'agent', 'remove_d'])
        self.assertEqual(events[0][1], ['whoami', '/user', '/fo', 'csv', '/nh'])
        self.assertEqual(events[1][1], ['icacls', str(workdir), '/deny', f'{expected_principal}:(OI)(CI)(W,DC)'])
        self.assertTrue(events[1][2])
        self.assertEqual(events[3][1], ['icacls', str(workdir), '/remove:d', expected_principal])
        self.assertTrue(events[3][2])  # unlocked before TemporaryDirectory deleted workdir
        self.assertFalse(workdir.exists())  # TemporaryDirectory cleaned up cleanly
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['compliance']['status'], 'clean')
        for cmd, kwargs in sub_calls:
            self.assertIsInstance(cmd, list)
            self.assertIs(kwargs.get('shell'), False)

    def test_windows_unlocks_and_cleans_up_on_agent_error_timeout_and_interrupt(self):
        cell = next(c for c in bench.matrix() if c['arm'] == 'playwright')
        task = bench.TASKS[0]
        cases = [
            ('runtime_error', RuntimeError('agent boom'), RuntimeError, 'agent'),
            ('timeout_expired', subprocess.TimeoutExpired(cmd=['pi'], timeout=5), subprocess.TimeoutExpired, 'agent'),
            ('keyboard_interrupt', KeyboardInterrupt(), KeyboardInterrupt, None),
        ]

        for label, exc_to_raise, expected_exc, expected_step in cases:
            with self.subTest(case=label):
                calls = []
                seen = {}

                def fake_run(cmd, **kwargs):
                    calls.append((cmd, Path(cmd[1]).exists() if cmd[0] == 'icacls' else None))
                    if cmd[0] == 'whoami':
                        return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
                    return _completed(cmd, 0)

                def failing_agent(h, exe, model, surfaced, prompt, folder, timeout):
                    seen['workdir'] = folder
                    raise exc_to_raise

                with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', BASE_ENV), \
                     patch.object(run, '_os_name', return_value='nt'), \
                     patch.object(run.subprocess, 'run', side_effect=fake_run), \
                     patch.object(run, 'wap_core', _fake_wap_core(task)), \
                     patch.object(run, 'agent', failing_agent):
                    with self.assertRaises(expected_exc) as caught:
                        run.attempt(cell, task, {'command': 'pw', 'args': []}, 'pi', Path(tmp) / 'log')

                if expected_step is not None:
                    self.assertEqual(getattr(caught.exception, 'step', None), expected_step)
                workdir = seen['workdir']
                self.assertEqual(len(calls), 3)
                self.assertEqual(calls[1][0], ['icacls', str(workdir), '/deny', f'*{FAKE_SID}:(OI)(CI)(W,DC)'])
                self.assertEqual(calls[2][0], ['icacls', str(workdir), '/remove:d', f'*{FAKE_SID}'])
                self.assertTrue(calls[2][1])  # unlock ran before TemporaryDirectory removed workdir
                self.assertFalse(workdir.exists())

    def test_windows_unlocks_on_agent_returned_timeout(self):
        cell = next(c for c in bench.matrix() if c['arm'] == 'playwright')
        task = bench.TASKS[0]
        calls = []
        seen = {}

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[0] == 'whoami':
                return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
            return _completed(cmd, 0)

        def timed_out_agent(h, exe, model, surfaced, prompt, folder, timeout):
            seen['workdir'] = folder
            return '', '', -1, True, 600.0

        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', BASE_ENV), \
             patch.object(run, '_os_name', return_value='nt'), \
             patch.object(run.subprocess, 'run', side_effect=fake_run), \
             patch.object(run, 'wap_core', _fake_wap_core(task)), \
             patch.object(run, 'agent', timed_out_agent):
            result = run.attempt(cell, task, {'command': 'pw', 'args': []}, 'pi', Path(tmp) / 'log')

        self.assertEqual(result['error'], 'timeout')
        self.assertEqual(calls[1], ['icacls', str(seen['workdir']), '/deny', f'*{FAKE_SID}:(OI)(CI)(W,DC)'])
        self.assertEqual(calls[2], ['icacls', str(seen['workdir']), '/remove:d', f'*{FAKE_SID}'])
        self.assertFalse(seen['workdir'].exists())

    def test_windows_whoami_quoted_comma_and_env_fallbacks(self):
        # Quoted comma inside display name must still parse the SID column cleanly.
        quoted = f'"CORP\\Doe, Jane","{FAKE_SID}"\r\n'
        with patch.object(run.subprocess, 'run', return_value=_completed(['whoami'], 0, stdout=quoted)):
            self.assertEqual(run._windows_current_principal(), f'*{FAKE_SID}')

        # Fallback to USERDOMAIN\USERNAME when whoami fails.
        for failure in (
            FileNotFoundError('whoami missing'),
            subprocess.TimeoutExpired(cmd=['whoami'], timeout=15),
            _completed(['whoami'], 1, stderr='error'),
            _completed(['whoami'], 0, stdout='garbage-without-sid'),
        ):
            def fake_run(cmd, _failure=failure, **kwargs):
                if isinstance(_failure, BaseException):
                    raise _failure
                return _failure

            with patch.object(run.subprocess, 'run', side_effect=fake_run), \
                 patch.dict('os.environ', {'USERDOMAIN': 'CORP-PC', 'USERNAME': 'Jane Doe'}, clear=True):
                self.assertEqual(run._windows_current_principal(), 'CORP-PC\\Jane Doe')

            # Fallback to USERNAME alone when USERDOMAIN is empty or unset.
            with patch.object(run.subprocess, 'run', side_effect=fake_run), \
                 patch.dict('os.environ', {'USERNAME': 'alice.smith'}, clear=True):
                self.assertEqual(run._windows_current_principal(), 'alice.smith')

        # Verify fallback principal flows into exact icacls deny/remove:d calls.
        icacls_calls = []

        def run_with_fallback(cmd, **kwargs):
            if cmd[0] == 'whoami':
                return _completed(cmd, 1, stderr='whoami failed')
            icacls_calls.append((cmd, kwargs))
            return _completed(cmd, 0)

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(run, '_os_name', return_value='nt'), \
             patch.object(run.subprocess, 'run', side_effect=run_with_fallback), \
             patch.dict('os.environ', {'USERDOMAIN': 'CORP', 'USERNAME': 'alice'}, clear=True):
            workdir = Path(tmp) / 'agent'
            workdir.mkdir()
            with run.agent_workdir_boundary(workdir):
                pass

        self.assertEqual(icacls_calls[0][0], ['icacls', str(workdir), '/deny', 'CORP\\alice:(OI)(CI)(W,DC)'])
        self.assertEqual(icacls_calls[1][0], ['icacls', str(workdir), '/remove:d', 'CORP\\alice'])
        self.assertIs(icacls_calls[0][1].get('shell'), False)
        self.assertIs(icacls_calls[1][1].get('shell'), False)

    def test_windows_rejects_empty_and_suspicious_fallback_tokens(self):
        bad_envs = [
            {},
            {'USERNAME': ''},
            {'USERNAME': '   '},
            {'USERNAME': 'alice:(F)'},
            {'USERNAME': '*S-1-5-18'},
            {'USERNAME': '/grant'},
            {'USERNAME': '-opt'},
            {'USERNAME': 'alice;whoami'},
            {'USERNAME': 'alice\nbob'},
            {'USERNAME': 'DOM\\evil'},
            {'USERDOMAIN': 'CORP:bad', 'USERNAME': 'alice'},
            {'USERDOMAIN': '/bad', 'USERNAME': 'alice'},
        ]

        for env in bad_envs:
            with self.subTest(env=env):
                seen_cmds = []

                def fake_run(cmd, **kwargs):
                    seen_cmds.append(cmd)
                    return _completed(cmd, 1, stderr='whoami unavailable')

                err = io.StringIO()
                with tempfile.TemporaryDirectory() as tmp, \
                     patch.object(run, '_os_name', return_value='nt'), \
                     patch.object(run.subprocess, 'run', side_effect=fake_run), \
                     patch.dict('os.environ', env, clear=True), \
                     redirect_stderr(err):
                    workdir = Path(tmp) / 'agent'
                    workdir.mkdir()
                    with run.agent_workdir_boundary(workdir) as state:
                        self.assertIsNone(state)

                # Only whoami ran; icacls deny and remove:d must NOT be called.
                self.assertEqual(len(seen_cmds), 1)
                self.assertEqual(seen_cmds[0][0], 'whoami')
                warning = err.getvalue()
                self.assertIn('warning:', warning)
                self.assertIn('principal unavailable', warning)
                self.assertNotIn(str(workdir), warning)
                for val in env.values():
                    if val.strip():
                        self.assertNotIn(val.strip(), warning)

    def test_windows_icacls_missing_or_failure_falls_back_cleanly_without_unlock(self):
        cell = next(c for c in bench.matrix() if c['arm'] == 'playwright')
        task = bench.TASKS[0]
        secret_stderr = 'Access denied for C:\\Users\\secret_user\\auth_token=sk-live-9999'

        scenarios = [
            ('missing_icacls', FileNotFoundError(2, 'missing', 'C:\\secret\\icacls.exe'), 'icacls unavailable'),
            ('nonzero_exit', _completed(['icacls'], 5, stdout=secret_stderr, stderr=secret_stderr), 'exit 5'),
            ('timeout', subprocess.TimeoutExpired(cmd=['icacls', 'C:\\secret\\agent'], timeout=15), 'TimeoutExpired'),
        ]

        for label, icacls_outcome, expected_fragment in scenarios:
            with self.subTest(scenario=label):
                calls = []
                seen = {}

                def fake_run(cmd, _outcome=icacls_outcome, **kwargs):
                    calls.append(cmd)
                    if cmd[0] == 'whoami':
                        return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
                    if isinstance(_outcome, BaseException):
                        raise _outcome
                    return _outcome

                def fake_agent(h, exe, model, surfaced, prompt, folder, timeout):
                    seen['workdir'] = folder
                    return _ok_pi_stream(), '', 0, False, 0.1

                err = io.StringIO()
                with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', BASE_ENV), \
                     patch.object(run, '_os_name', return_value='nt'), \
                     patch.object(run.subprocess, 'run', side_effect=fake_run), \
                     patch.object(run, 'wap_core', _fake_wap_core(task)), \
                     patch.object(run, 'agent', fake_agent), \
                     redirect_stderr(err):
                    result = run.attempt(cell, task, {'command': 'pw', 'args': []}, 'pi', Path(tmp) / 'log')

                self.assertEqual(result['status'], 'pass')
                self.assertEqual(result['compliance']['status'], 'clean')
                self.assertFalse(seen['workdir'].exists())
                # Only whoami + failed /deny ran; no unnecessary /remove:d unlock call.
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0][0], 'whoami')
                self.assertIn('/deny', calls[1])
                self.assertFalse(any('/remove:d' in c for c in calls))

                warning = err.getvalue()
                self.assertIn('warning:', warning)
                self.assertIn(expected_fragment, warning)
                self.assertNotIn(str(seen['workdir']), warning)
                self.assertNotIn('secret_user', warning)
                self.assertNotIn('sk-live-9999', warning)
                self.assertNotIn('C:\\secret', warning)
                self.assertNotIn(FAKE_SID, warning)

    def test_windows_unlock_failure_warning_is_sanitized_and_does_not_mask_agent_exception(self):
        cell = next(c for c in bench.matrix() if c['arm'] == 'playwright')
        task = bench.TASKS[0]
        secret_err = 'icacls failed on C:\\Users\\secret_user\\tok=sk-98765'

        unlock_failures = [
            ('nonzero', _completed(['icacls'], 5, stderr=secret_err), 'exit 5'),
            ('permission_error', PermissionError(13, 'denied', 'C:\\secret\\agent\\tok'), 'PermissionError'),
            ('missing_icacls', FileNotFoundError(2, 'missing', 'C:\\secret\\icacls.exe'), 'icacls unavailable'),
        ]

        for label, unlock_outcome, expected_fragment in unlock_failures:
            with self.subTest(failure=label):
                seen = {}

                def fake_run(cmd, _outcome=unlock_outcome, **kwargs):
                    if cmd[0] == 'whoami':
                        return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
                    if '/deny' in cmd:
                        return _completed(cmd, 0)
                    if '/remove:d' in cmd:
                        if isinstance(_outcome, BaseException):
                            raise _outcome
                        return _outcome
                    raise AssertionError(f'Unexpected command: {cmd}')

                def boom_agent(h, exe, model, surfaced, prompt, folder, timeout):
                    seen['workdir'] = folder
                    raise RuntimeError('original agent failure')

                err = io.StringIO()
                with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', BASE_ENV), \
                     patch.object(run, '_os_name', return_value='nt'), \
                     patch.object(run.subprocess, 'run', side_effect=fake_run), \
                     patch.object(run, 'wap_core', _fake_wap_core(task)), \
                     patch.object(run, 'agent', boom_agent), \
                     redirect_stderr(err):
                    with self.assertRaises(RuntimeError) as caught:
                        run.attempt(cell, task, {'command': 'pw', 'args': []}, 'pi', Path(tmp) / 'log')

                self.assertEqual(str(caught.exception), 'original agent failure')
                self.assertEqual(getattr(caught.exception, 'step', None), 'agent')
                self.assertFalse(seen['workdir'].exists())

                warning = err.getvalue()
                self.assertIn('warning:', warning)
                self.assertIn(expected_fragment, warning)
                self.assertNotIn(str(seen['workdir']), warning)
                self.assertNotIn('secret_user', warning)
                self.assertNotIn('sk-98765', warning)
                self.assertNotIn('C:\\secret', warning)
                self.assertNotIn(FAKE_SID, warning)

    def test_windows_write_dac_never_denied_and_shell_always_false(self):
        self.assertEqual(run.WINDOWS_DENY_PERMS, '(OI)(CI)(W,DC)')
        for forbidden in ('WRITE_DAC', 'WDAC', '(F)', '(M)'):
            self.assertNotIn(forbidden, run.WINDOWS_DENY_PERMS)

        recorded = []

        def fake_run(cmd, **kwargs):
            recorded.append((cmd, kwargs))
            if cmd[0] == 'whoami':
                return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
            return _completed(cmd, 0)

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(run, '_os_name', return_value='nt'), \
             patch.object(run.subprocess, 'run', side_effect=fake_run):
            workdir = Path(tmp) / 'agent'
            workdir.mkdir()
            with run.agent_workdir_boundary(workdir):
                pass

        self.assertEqual(len(recorded), 3)
        for cmd, kwargs in recorded:
            self.assertIsInstance(cmd, list)
            self.assertIs(kwargs.get('shell'), False)
        deny_arg = recorded[1][0][3]
        self.assertTrue(deny_arg.endswith(':(OI)(CI)(W,DC)'))
        self.assertNotIn('WRITE_DAC', deny_arg.upper())
        self.assertNotIn('WDAC', deny_arg.upper())

    def test_windows_unlock_clears_readonly_attributes(self):
        chmod_calls = []
        real_chmod = os.chmod

        def tracking_chmod(path, mode):
            chmod_calls.append((Path(path), mode))
            return real_chmod(path, mode)

        def fake_run(cmd, **kwargs):
            if cmd[0] == 'whoami':
                return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
            return _completed(cmd, 0)

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(run, '_os_name', return_value='nt'), \
             patch.object(run.subprocess, 'run', side_effect=fake_run), \
             patch.object(run.os, 'chmod', side_effect=tracking_chmod):
            workdir = Path(tmp) / 'agent'
            workdir.mkdir()
            child = workdir / 'note.txt'
            child.write_text('x', encoding='utf-8')
            with run.agent_workdir_boundary(workdir):
                pass

        self.assertIn((workdir, 0o700), chmod_calls)
        self.assertIn((child, 0o700), chmod_calls)

    def test_windows_unlock_skips_symlinks_when_clearing_readonly_attributes(self):
        chmod_calls = []
        real_chmod = os.chmod

        def tracking_chmod(path, mode):
            chmod_calls.append((Path(path), mode))
            return real_chmod(path, mode)

        def fake_run(cmd, **kwargs):
            if cmd[0] == 'whoami':
                return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
            return _completed(cmd, 0)

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(run, '_os_name', return_value='nt'), \
             patch.object(run.subprocess, 'run', side_effect=fake_run), \
             patch.object(run.os, 'chmod', side_effect=tracking_chmod):
            root = Path(tmp)
            outside = root / 'outside.txt'
            outside.write_text('keep', encoding='utf-8')
            workdir = root / 'agent'
            workdir.mkdir()
            child = workdir / 'note.txt'
            child.write_text('x', encoding='utf-8')
            link = workdir / 'outside-link.txt'
            link.symlink_to(outside)

            with run.agent_workdir_boundary(workdir):
                pass

        self.assertIn((workdir, 0o700), chmod_calls)
        self.assertIn((child, 0o700), chmod_calls)
        self.assertNotIn((link, 0o700), chmod_calls)
        self.assertNotIn((outside, 0o700), chmod_calls)

    def test_windows_subprocess_encoding_and_devnull_redirection(self):
        recorded = []

        def fake_run(cmd, **kwargs):
            recorded.append((cmd, kwargs))
            if cmd[0] == 'whoami':
                return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
            return _completed(cmd, 0)

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(run, '_os_name', return_value='nt'), \
             patch.object(run.subprocess, 'run', side_effect=fake_run):
            workdir = Path(tmp) / 'agent'
            workdir.mkdir()
            with run.agent_workdir_boundary(workdir):
                pass

        self.assertEqual(len(recorded), 3)
        whoami_cmd, whoami_kwargs = recorded[0]
        self.assertEqual(whoami_cmd[0], 'whoami')
        self.assertIs(whoami_kwargs.get('text'), True)
        self.assertEqual(whoami_kwargs.get('errors'), 'replace')
        self.assertIs(whoami_kwargs.get('shell'), False)

        for cmd, kwargs in recorded[1:]:
            self.assertEqual(cmd[0], 'icacls')
            self.assertIs(kwargs.get('stdout'), subprocess.DEVNULL)
            self.assertIs(kwargs.get('stderr'), subprocess.DEVNULL)
            self.assertFalse(kwargs.get('capture_output', False))
            self.assertFalse(kwargs.get('text', False))
            self.assertIs(kwargs.get('shell'), False)

    def test_windows_keyboard_interrupt_during_icacls_deny_runs_idempotent_unlock(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[0] == 'whoami':
                return _completed(cmd, 0, stdout=FAKE_WHOAMI_CSV)
            if '/deny' in cmd:
                raise KeyboardInterrupt()
            if '/remove:d' in cmd:
                return _completed(cmd, 0)
            raise AssertionError(f'Unexpected command: {cmd}')

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(run, '_os_name', return_value='nt'), \
             patch.object(run.subprocess, 'run', side_effect=fake_run):
            workdir = Path(tmp) / 'agent'
            workdir.mkdir()
            with self.assertRaises(KeyboardInterrupt):
                with run.agent_workdir_boundary(workdir):
                    self.fail('body must not run when lock is interrupted')

        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0], ['whoami', '/user', '/fo', 'csv', '/nh'])
        self.assertEqual(calls[1], ['icacls', str(workdir), '/deny', f'*{FAKE_SID}:(OI)(CI)(W,DC)'])
        self.assertEqual(calls[2], ['icacls', str(workdir), '/remove:d', f'*{FAKE_SID}'])
        self.assertFalse(workdir.exists())

    def test_windows_whoami_nul_byte_and_csv_error_fall_back_cleanly(self):
        nul_output = f'"CORP\\alice\x00","{FAKE_SID}"\r\n'
        self.assertIsNone(run._parse_whoami_sid(nul_output))
        with patch.object(run.subprocess, 'run', return_value=_completed(['whoami'], 0, stdout=nul_output)), \
             patch.dict('os.environ', {'USERDOMAIN': 'CORP', 'USERNAME': 'alice'}, clear=True):
            self.assertEqual(run._windows_current_principal(), 'CORP\\alice')

        # Also cover csv.Error (e.g. Python 3.10 NUL handling or oversized CSV fields).
        with patch.object(run.csv, 'reader', side_effect=run.csv.Error('line contains NUL')):
            self.assertIsNone(run._parse_whoami_sid(FAKE_WHOAMI_CSV))
        with patch.object(run.subprocess, 'run', return_value=_completed(['whoami'], 0, stdout=FAKE_WHOAMI_CSV)), \
             patch.object(run.csv, 'reader', side_effect=run.csv.Error('line contains NUL')), \
             patch.dict('os.environ', {'USERDOMAIN': 'CORP', 'USERNAME': 'alice'}, clear=True):
            self.assertEqual(run._windows_current_principal(), 'CORP\\alice')

    @unittest.skipIf(os.name != 'posix', 'POSIX directory permission locking')
    def test_posix_boundary_locks_0o500_and_restores_0o700_including_browser_wrapper(self):
        # Normal completion with ./browser wrapper present
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / 'agent'
            workdir.mkdir(mode=0o700)
            wrapper = workdir / 'browser'
            wrapper.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            wrapper.chmod(0o700)

            with run.agent_workdir_boundary(workdir):
                self.assertEqual(stat.S_IMODE(workdir.stat().st_mode), 0o500)
                self.assertEqual(stat.S_IMODE(wrapper.stat().st_mode), 0o500)
                with self.assertRaises(PermissionError):
                    (workdir / 'blocked.txt').write_text('nope', encoding='utf-8')

            self.assertEqual(stat.S_IMODE(workdir.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(wrapper.stat().st_mode), 0o700)

        # Exception and KeyboardInterrupt also restore 0o700 so TemporaryDirectory cleans up cleanly
        for exc_cls in (RuntimeError, KeyboardInterrupt):
            with self.subTest(exc=exc_cls.__name__):
                with tempfile.TemporaryDirectory() as tmp:
                    workdir = Path(tmp) / 'agent'
                    workdir.mkdir(mode=0o700)
                    with self.assertRaises(exc_cls):
                        with run.agent_workdir_boundary(workdir):
                            self.assertEqual(stat.S_IMODE(workdir.stat().st_mode), 0o500)
                            raise exc_cls('stop')
                    self.assertEqual(stat.S_IMODE(workdir.stat().st_mode), 0o700)
                self.assertFalse(workdir.exists())


if __name__ == '__main__':
    unittest.main()
