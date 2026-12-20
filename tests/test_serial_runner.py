"""Unit tests for the resumable serial per-site runner (#199) and ScopedDockerLifecycle wiring (#218).

All tests use mocked cell executors and in-memory FakeDockerClient instances; they never contact
a real Docker daemon, never start real browsers, and never touch any host Kitsune processes.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import unittest

from framework import docker_cleanup as dc
from framework import serial_runner as sr
from scripts import serial_benchmark as cli
from tests.test_docker_cleanup import FakeDockerClient, make_host_docker

ROOT = Path(__file__).resolve().parents[1]

SAMPLE_TASKS = [
    {
        'id': 'wap-001',
        'task_id': '001',
        'split': 'test',
        'sites': ['acidwave'],
        'intent': 'acidwave task 1',
    },
    {
        'id': 'wap-128',
        'task_id': '128',
        'split': 'test',
        'sites': ['metabase'],
        'intent': 'metabase task',
    },
    {
        'id': 'wap-003',
        'task_id': '003',
        'split': 'test',
        'sites': ['acidwave'],
        'intent': 'acidwave task 2',
    },
]

VALID_TRANSCRIPT = (
    json.dumps({'type': 'turn_end'}) + '\n' + json.dumps({'type': 'agent_end', 'willRetry': False}) + '\n'
)


def _ok_row(status: str = 'pass', error: str | None = None) -> dict:
    return {
        'completed': status in ('pass', 'fail'),
        'graded': status if status in ('pass', 'fail') else 'fail',
        'status': status,
        'error': error,
        'score': 1.0 if status == 'pass' else 0.0,
        'agent_seconds': 1.25,
        'turns': 2,
        'tool_calls': 3,
        'tool_errors': [],
        'tokens': {'input': 100, 'cached_input': 50, 'output': 20},
        'usage_source': 'result' if status in ('pass', 'fail') else 'partial_stream',
    }


class SerialSiteGroupingAndPlanningTests(unittest.TestCase):
    def test_site_grouping_runs_one_site_at_a_time_with_counterbalanced_repeats(self):
        events: list[tuple] = []
        active_sites: set[str] = set()
        docker = make_host_docker()
        initial_images = set(docker.images)

        def start_site(site: str, env: dict[str, str], labels: dict[str, str]):
            # Only one site may be active at a time for single-site groups.
            self.assertEqual(active_sites, set(), f'site {site} started while {active_sites} still active')
            active_sites.add(site)
            events.append(('start', site))
            self.assertEqual(env['KITSUNE_BENCH_SITE'], site)
            self.assertEqual(labels[dc.MANAGED_LABEL], 'true')
            self.assertEqual(labels[dc.SITE_LABEL], site)
            cid = f'c_{site}_{len(events)}'
            vid = f'v_{site}_{len(events)}'
            nid = f'n_{site}_{len(events)}'
            docker.add_container(cid, name=f'/wap-{site}', labels=labels, running=True)
            docker.add_volume(vid, labels=labels)
            docker.add_network(nid, name=f'net-{site}', labels=labels)
            return {'containers': [cid], 'volumes': [vid], 'networks': [nid]}

        def stop_site(site: str) -> None:
            self.assertIn(site, active_sites)
            active_sites.remove(site)
            events.append(('stop', site))

        def executor(cell: dict, task: dict, log_path: Path, runtime_dir: Path) -> dict:
            self.assertEqual(active_sites, set(cell['sites']))
            events.append(('cell', cell['cell_id'], cell['site_group'], cell['arm'], cell['repeat']))
            log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            return _ok_row('pass')

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'run-serial-01'
            result = sr.run_serial(
                out_dir=out_dir,
                tasks=SAMPLE_TASKS,
                arms=['kitsune', 'playwright'],
                model='test-model',
                repeats=2,
                pins={'benchmark_sha': 'abc123', 'kitsune_sha': 'def456'},
                docker_client=docker,
                site_starter=start_site,
                site_stopper=stop_site,
                cell_executor=executor,
                install_signal_handlers=False,
                run_id='serial-group-01',
            )

            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.status, 'completed')
            self.assertEqual(active_sites, set())

            # Site acidwave (wap-001 + wap-003) runs completely before metabase (wap-128) starts.
            start_stop_seq = [e for e in events if e[0] in ('start', 'stop')]
            self.assertEqual(
                start_stop_seq,
                [('start', 'acidwave'), ('stop', 'acidwave'), ('start', 'metabase'), ('stop', 'metabase')],
            )

            # Verify counterbalanced arm rotation across tasks and repeats.
            cell_events = [e for e in events if e[0] == 'cell']
            self.assertEqual(len(cell_events), 12)  # 3 tasks * 2 arms * 2 repeats
            # First 8 cells belong to acidwave, last 4 to metabase.
            self.assertTrue(all(e[2] == 'acidwave' for e in cell_events[:8]))
            self.assertTrue(all(e[2] == 'metabase' for e in cell_events[8:]))
            # wap-001 repeat 1 starts with kitsune (idx 0 + 0), repeat 2 starts with playwright (idx 0 + 1).
            r1_001 = [e[3] for e in cell_events if e[1].startswith('r01-pi-wap-001-')]
            r2_001 = [e[3] for e in cell_events if e[1].startswith('r02-pi-wap-001-')]
            self.assertEqual(r1_001, ['kitsune', 'playwright'])
            self.assertEqual(r2_001, ['playwright', 'kitsune'])

            # Manifest permissions and deterministic plan order.
            manifest_path = out_dir / sr.MANIFEST_FILENAME
            self.assertTrue(manifest_path.is_file())
            if os.name != 'nt':
                self.assertEqual(stat.S_IMODE(manifest_path.stat().st_mode), 0o600)
            manifest = sr.RunManifest.load(out_dir)
            self.assertEqual([c['order'] for c in manifest.plan], list(range(1, 13)))
            self.assertTrue(all(st['status'] == 'completed' for st in manifest.cells.values()))

            # All owned Docker resources cleaned up; pre-existing/unrelated/images preserved.
            self.assertEqual(
                set(docker.containers),
                {'pre_c_postgres', 'pre_c_acidwave_dev', 'other_run_c1'},
            )
            self.assertEqual(
                set(docker.volumes),
                {'pre_v_unused_data', 'pre_v_wap_acidwave_cache', 'other_run_v1'},
            )
            self.assertEqual(set(docker.networks), {'pre_n_bridge', 'pre_n_operator', 'other_run_n1'})
            self.assertEqual(docker.images, initial_images)

    def test_multi_site_tasks_group_on_sorted_sites_tuple(self):
        multi_tasks = [
            {'id': 'multi-1', 'task_id': 'm1', 'split': 'test', 'sites': ['metabase', 'acidwave']},
            {'id': 'single-1', 'task_id': 's1', 'split': 'test', 'sites': ['firefly']},
            {'id': 'multi-2', 'task_id': 'm2', 'split': 'test', 'sites': ['acidwave', 'metabase']},
        ]
        events: list[tuple] = []
        docker = make_host_docker()

        def start_site(site, env, labels):
            events.append(('start', site))
            return None

        def stop_site(site):
            events.append(('stop', site))

        def executor(cell, task, log_path, runtime_dir):
            events.append(('cell', cell['task'], cell['site_group']))
            log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            return _ok_row('pass')

        with tempfile.TemporaryDirectory() as tmp:
            result = sr.run_serial(
                out_dir=Path(tmp) / 'multi',
                tasks=multi_tasks,
                arms=['kitsune'],
                model='test-model',
                pins={'benchmark_sha': 'abc'},
                docker_client=docker,
                site_starter=start_site,
                site_stopper=stop_site,
                cell_executor=executor,
                install_signal_handlers=False,
            )
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(
                events,
                [
                    ('start', 'acidwave'),
                    ('start', 'metabase'),
                    ('cell', 'multi-1', 'acidwave__metabase'),
                    ('cell', 'multi-2', 'acidwave__metabase'),
                    ('stop', 'metabase'),
                    ('stop', 'acidwave'),
                    ('start', 'firefly'),
                    ('cell', 'single-1', 'firefly'),
                    ('stop', 'firefly'),
                ],
            )


class DryRunAndResumeSemanticsTests(unittest.TestCase):
    def test_dry_run_new_and_resume_with_docker_preview_zero_mutations(self):
        docker = make_host_docker()
        started: list[str] = []
        stopped: list[str] = []
        executed: list[str] = []

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'never-created'
            # Dry-run on new plan creates NOTHING.
            plan_res = sr.run_serial(
                out_dir=out_dir,
                tasks=SAMPLE_TASKS[:2],
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                dry_run=True,
                docker_client=docker,
                site_starter=lambda s, e, l: started.append(s),
                site_stopper=stopped.append,
                cell_executor=lambda c, t, lp, rd: executed.append(c['cell_id']) or _ok_row(),
            )
            self.assertTrue(plan_res.dry_run)
            self.assertEqual(plan_res.exit_code, 0)
            self.assertFalse(out_dir.exists())
            self.assertEqual(started, [])
            self.assertEqual(stopped, [])
            self.assertEqual(executed, [])
            self.assertEqual(docker.mutating_calls, [])

            # Create a partial run directory with a crashed Docker ledger, then dry-run resume it.
            run_dir = Path(tmp) / 'resume-preview'
            run_dir.mkdir(mode=0o700)
            manifest = sr.RunManifest.create(
                run_id='serial-dry-01',
                tasks=SAMPLE_TASKS[:2],
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
            )
            # Mark cell 1 completed with valid transcript + results row; cell 2 pending.
            c1 = manifest.plan[0]
            tx1 = run_dir / sr.transcript_filename(c1['cell_id'])
            tx1.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            (run_dir / sr.RESULTS_FILENAME).write_text(
                json.dumps(dict(c1, **_ok_row('pass'), transcript=tx1.name)) + '\n',
                encoding='utf-8',
            )
            manifest.cells[c1['cell_id']]['status'] = 'completed'
            manifest.cells[c1['cell_id']]['transcript'] = tx1.name
            manifest.cells[c1['cell_id']]['result_status'] = 'pass'
            manifest.save(run_dir)

            # Seed an uncleaned ledger for acidwave.
            gid = sr.group_run_id('serial-dry-01', 'acidwave')
            ledger_path = run_dir / sr.DOCKER_LEDGERS_DIR / 'acidwave.json'
            ledger = dc.RunLedger.create(gid, docker)
            ledger.record_site('acidwave')
            docker.add_container('leaked_c1', name='/wap-leaked', labels=dc.ownership_labels(gid, site='acidwave'))
            ledger.record_container('leaked_c1', site='acidwave')
            ledger.save(ledger_path)

            before_manifest = (run_dir / sr.MANIFEST_FILENAME).read_bytes()
            before_ledger = ledger_path.read_bytes()

            preview = sr.run_serial(
                resume_dir=run_dir,
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                dry_run=True,
                docker_client=docker,
                site_starter=lambda s, e, l: started.append(s),
                site_stopper=stopped.append,
                cell_executor=lambda c, t, lp, rd: executed.append(c['cell_id']) or _ok_row(),
            )
            self.assertTrue(preview.dry_run)
            self.assertTrue(preview.resumed)
            self.assertEqual(preview.exit_code, 0)
            self.assertEqual(preview.classifications[0]['action'], 'skip')
            self.assertEqual(preview.classifications[1]['action'], 'run')
            self.assertIn('acidwave', preview.docker_reports)
            self.assertTrue(preview.docker_reports['acidwave']['dry_run'])
            self.assertEqual(preview.docker_reports['acidwave']['containers']['planned'], ['leaked_c1'])
            self.assertEqual(preview.docker_reports['acidwave']['sites']['planned'], ['acidwave'])
            # Zero mutations anywhere.
            self.assertEqual(docker.mutating_calls, [])
            self.assertIn('leaked_c1', docker.containers)
            self.assertEqual((run_dir / sr.MANIFEST_FILENAME).read_bytes(), before_manifest)
            self.assertEqual(ledger_path.read_bytes(), before_ledger)
            self.assertEqual(started, [])
            self.assertEqual(stopped, [])
            self.assertEqual(executed, [])

    def test_resume_handles_pass_fail_timeout_empty_truncated_missing_row_in_progress_infra_and_error(self):
        # 8 single-site cells covering every resume state in one deterministic run.
        tasks = [
            {'id': f'wap-{i:03d}', 'task_id': f'{i:03d}', 'split': 'test', 'sites': ['acidwave']}
            for i in range(1, 9)
        ]
        docker = make_host_docker()

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'resume-matrix'
            run_dir.mkdir(mode=0o700)
            manifest = sr.RunManifest.create(
                run_id='serial-res-01',
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
            )
            rows_to_write: list[dict] = []

            # Cell 0: completed pass + valid transcript -> SKIP
            c0 = manifest.plan[0]
            tx0 = run_dir / sr.transcript_filename(c0['cell_id'])
            tx0.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            rows_to_write.append(dict(c0, **_ok_row('pass'), transcript=tx0.name))
            manifest.cells[c0['cell_id']].update(status='completed', result_status='pass', transcript=tx0.name, attempts=1)

            # Cell 1: completed fail + valid transcript -> SKIP
            c1 = manifest.plan[1]
            tx1 = run_dir / sr.transcript_filename(c1['cell_id'])
            tx1.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            rows_to_write.append(dict(c1, **_ok_row('fail'), transcript=tx1.name))
            manifest.cells[c1['cell_id']].update(status='completed', result_status='fail', transcript=tx1.name, attempts=1)

            # Cell 2: completed timeout + valid transcript -> SKIP by default, RERUN with retry_timeouts=True
            c2 = manifest.plan[2]
            tx2 = run_dir / sr.transcript_filename(c2['cell_id'])
            tx2.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            rows_to_write.append(dict(c2, **_ok_row('error', error='timeout'), transcript=tx2.name))
            manifest.cells[c2['cell_id']].update(
                status='completed', result_status='error', error='timeout', transcript=tx2.name, attempts=1
            )

            # Cell 3: EMPTY transcript file despite pass row -> ARCHIVE AND RERUN
            c3 = manifest.plan[3]
            tx3 = run_dir / sr.transcript_filename(c3['cell_id'])
            tx3.write_text('', encoding='utf-8')
            rows_to_write.append(dict(c3, **_ok_row('pass'), transcript=tx3.name))
            manifest.cells[c3['cell_id']].update(status='completed', result_status='pass', transcript=tx3.name, attempts=1)

            # Cell 4: TRUNCATED partial transcript -> ARCHIVE AND RERUN
            c4 = manifest.plan[4]
            tx4 = run_dir / sr.transcript_filename(c4['cell_id'])
            tx4.write_text('{"type": "turn_end"}\n{"type": "partial_unclosed', encoding='utf-8')
            rows_to_write.append(dict(c4, **_ok_row('pass'), transcript=tx4.name))
            manifest.cells[c4['cell_id']].update(status='completed', result_status='pass', transcript=tx4.name, attempts=1)

            # Cell 5: MISSING results.jsonl row despite transcript -> ARCHIVE AND RERUN
            c5 = manifest.plan[5]
            tx5 = run_dir / sr.transcript_filename(c5['cell_id'])
            tx5.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            manifest.cells[c5['cell_id']].update(status='completed', result_status='pass', transcript=tx5.name, attempts=1)

            # Cell 6: in_progress (crashed mid-cell) -> ARCHIVE AND RERUN
            c6 = manifest.plan[6]
            tx6 = run_dir / sr.transcript_filename(c6['cell_id'])
            tx6.write_text('{"type": "turn_end"}\n', encoding='utf-8')
            manifest.cells[c6['cell_id']].update(status='in_progress', transcript=tx6.name, attempts=1)

            # Cell 7: infra_error -> ARCHIVE AND RERUN
            c7 = manifest.plan[7]
            rows_to_write.append(dict(c7, status='infra_error', error='RuntimeError', step='prepare', detail='unknown'))
            manifest.cells[c7['cell_id']].update(status='infra_error', result_status='infra_error', error='RuntimeError', attempts=1)

            (run_dir / sr.RESULTS_FILENAME).write_text(
                ''.join(json.dumps(r) + '\n' for r in rows_to_write), encoding='utf-8'
            )
            manifest.save(run_dir)

            # First resume with retry_timeouts=False (default): cells 0, 1, 2 skipped; cells 3..7 archived & rerun.
            executed: list[str] = []

            def executor(cell, task, log_path, runtime_dir):
                executed.append(cell['cell_id'])
                log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
                return _ok_row('pass')

            res1 = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                retry_timeouts=False,
                docker_client=docker,
                cell_executor=executor,
                install_signal_handlers=False,
            )
            self.assertEqual(res1.exit_code, 0)
            self.assertEqual(res1.skipped_cells, [c0['cell_id'], c1['cell_id'], c2['cell_id']])
            self.assertEqual(executed, [c3['cell_id'], c4['cell_id'], c5['cell_id'], c6['cell_id'], c7['cell_id']])
            self.assertEqual(len(res1.archived_cells), 5)

            # Verify every archived attempt is preserved separately under failed_attempts/ with metadata.
            for item in res1.archived_cells:
                arch_dir = run_dir / item['archive']
                self.assertTrue(arch_dir.is_dir())
                self.assertTrue((arch_dir / 'metadata.json').is_file())
            # Truncated transcript from cell 4 is preserved in archive, NOT deleted!
            c4_arch = run_dir / sr.FAILED_ATTEMPTS_DIR / f'{c4["cell_id"]}-attempt-1'
            self.assertIn('partial_unclosed', (c4_arch / tx4.name).read_text(encoding='utf-8'))
            self.assertTrue((c4_arch / 'result.jsonl').is_file())

            # Active results.jsonl has exactly 8 rows (one per cell, no duplicates).
            active_rows = [
                json.loads(line)
                for line in (run_dir / sr.RESULTS_FILENAME).read_text(encoding='utf-8').splitlines()
                if line.strip()
            ]
            self.assertEqual(len(active_rows), 8)
            self.assertEqual(len({r['cell_id'] for r in active_rows}), 8)

            # Second resume with retry_timeouts=True: ONLY cell 2 (timeout) is archived and rerun!
            executed.clear()
            res2 = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                retry_timeouts=True,
                docker_client=docker,
                cell_executor=executor,
                install_signal_handlers=False,
            )
            self.assertEqual(res2.exit_code, 0)
            self.assertEqual(executed, [c2['cell_id']])
            self.assertEqual(len(res2.skipped_cells), 7)
            c2_arch = run_dir / sr.FAILED_ATTEMPTS_DIR / f'{c2["cell_id"]}-attempt-1'
            self.assertTrue((c2_arch / 'result.jsonl').is_file())
            self.assertEqual(
                json.loads((c2_arch / 'result.jsonl').read_text(encoding='utf-8').strip())['error'],
                'timeout',
            )

            # Third resume: ALL 8 cells completed -> zero cells executed, site not even started!
            executed.clear()
            sites_started: list[str] = []
            res3 = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                retry_timeouts=True,
                docker_client=docker,
                site_starter=lambda s, e, l: sites_started.append(s),
                cell_executor=executor,
                install_signal_handlers=False,
            )
            self.assertEqual(res3.exit_code, 0)
            self.assertEqual(executed, [])
            self.assertEqual(sites_started, [])
            self.assertEqual(len(res3.skipped_cells), 8)

    def test_non_timeout_error_and_infra_error_redact_secrets_and_preserve_multiple_failed_attempts(self):
        docker = make_host_docker()
        tasks = SAMPLE_TASKS[:1]

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'multi-retry'

            # Attempt 1: infra_error with secrets in exception message & stderr.
            def fail_infra(cell, task, log_path, runtime_dir):
                exc = subprocess.CalledProcessError(
                    1,
                    ['secret-cmd', '--token', 'SECRET_CMD_TOKEN'],
                    output='SECRET_OUT',
                    stderr='Bearer SECRET_STDERR_TOKEN',
                )
                exc.step = 'prepare'
                raise exc

            res1 = sr.run_serial(
                out_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                cell_executor=fail_infra,
                install_signal_handlers=False,
            )
            self.assertEqual(res1.exit_code, 2)
            self.assertEqual(res1.status, 'infra_error')
            # Neither manifest.json nor results.jsonl leaks any secret text!
            for fname in (sr.MANIFEST_FILENAME, sr.RESULTS_FILENAME):
                content = (run_dir / fname).read_text(encoding='utf-8')
                self.assertNotIn('SECRET_CMD_TOKEN', content)
                self.assertNotIn('SECRET_OUT', content)
                self.assertNotIn('SECRET_STDERR_TOKEN', content)

            # Attempt 2 (resume): non-timeout agent error -> archived attempt-1, fails with agent_error.
            def fail_agent(cell, task, log_path, runtime_dir):
                log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
                return _ok_row('error', error='agent_exit_1')

            res2 = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                cell_executor=fail_agent,
                install_signal_handlers=False,
            )
            self.assertEqual(res2.exit_code, 2)
            self.assertEqual(res2.status, 'agent_error')

            # Attempt 3 (resume): succeeds -> archived attempt-2 alongside attempt-1!
            def pass_cell(cell, task, log_path, runtime_dir):
                log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
                return _ok_row('pass')

            res3 = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                cell_executor=pass_cell,
                install_signal_handlers=False,
            )
            self.assertEqual(res3.exit_code, 0)
            self.assertEqual(res3.status, 'completed')
            cid = 'r01-pi-wap-001-kitsune'
            self.assertTrue((run_dir / sr.FAILED_ATTEMPTS_DIR / f'{cid}-attempt-1' / 'metadata.json').is_file())
            self.assertTrue((run_dir / sr.FAILED_ATTEMPTS_DIR / f'{cid}-attempt-2' / 'metadata.json').is_file())
            manifest = sr.RunManifest.load(run_dir)
            self.assertEqual(len(manifest.cells[cid]['archived_attempts']), 2)
            self.assertEqual(manifest.cells[cid]['status'], 'completed')

    def test_duplicate_execution_guard_refuses_completed_cell_and_tears_down_site(self):
        docker = make_host_docker()
        stopped_sites: list[str] = []
        tasks = SAMPLE_TASKS[:1]

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'dup-guard'
            executed: list[str] = []

            def executor_marking_cell2_externally(cell, task, log_path, runtime_dir):
                executed.append(cell['cell_id'])
                log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
                # Simulate another process completing cell 2 on disk while cell 1 runs.
                if cell['order'] == 1:
                    m = sr.RunManifest.load(run_dir)
                    c2 = m.plan[1]
                    tx2 = run_dir / sr.transcript_filename(c2['cell_id'])
                    tx2.write_text(VALID_TRANSCRIPT, encoding='utf-8')
                    with (run_dir / sr.RESULTS_FILENAME).open('a', encoding='utf-8') as f:
                        f.write(json.dumps(dict(c2, **_ok_row('pass'), transcript=tx2.name)) + '\n')
                    m.cells[c2['cell_id']].update(
                        status='completed', result_status='pass', transcript=tx2.name, attempts=1
                    )
                    m.save(run_dir)
                return _ok_row('pass')

            with self.assertRaises(sr.DuplicateCellExecutionError):
                sr.run_serial(
                    out_dir=run_dir,
                    tasks=tasks,
                    arms=['kitsune', 'playwright'],
                    model='m1',
                    pins={'benchmark_sha': 'sha1'},
                    docker_client=docker,
                    site_stopper=stopped_sites.append,
                    cell_executor=executor_marking_cell2_externally,
                    install_signal_handlers=False,
                )
            # Cell 2 was never executed a second time, and acidwave was still torn down cleanly.
            self.assertEqual(len(executed), 1)
            self.assertEqual(stopped_sites, ['acidwave'])

    def test_fail_closed_on_corrupt_manifest_and_stale_config(self):
        docker = make_host_docker()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # Missing manifest
            with self.assertRaises(sr.ManifestValidationError):
                sr.run_serial(resume_dir=base / 'missing', docker_client=docker, dry_run=True)

            # Corrupt JSON manifest
            corrupt_dir = base / 'corrupt'
            corrupt_dir.mkdir()
            (corrupt_dir / sr.MANIFEST_FILENAME).write_text('{bad json', encoding='utf-8')
            with self.assertRaises(sr.ManifestValidationError):
                sr.run_serial(resume_dir=corrupt_dir, docker_client=docker, dry_run=True)

            # Schema-invalid manifest (bool version)
            bad_schema = base / 'bad-schema'
            bad_schema.mkdir()
            manifest = sr.RunManifest.create(
                run_id='serial-bad-01',
                tasks=SAMPLE_TASKS[:1],
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
            )
            raw = manifest.to_dict()
            raw['version'] = True
            (bad_schema / sr.MANIFEST_FILENAME).write_text(json.dumps(raw), encoding='utf-8')
            with self.assertRaises(sr.ManifestValidationError):
                sr.run_serial(resume_dir=bad_schema, docker_client=docker, dry_run=True)

            # Valid manifest, incompatible resume params -> ResumeCompatibilityError
            valid_dir = base / 'valid'
            valid_dir.mkdir()
            manifest.save(valid_dir)
            incompat_cases = [
                ('different_model', dict(model='other-model', pins={'benchmark_sha': 'sha1'})),
                ('different_pin', dict(model='m1', pins={'benchmark_sha': 'sha2'})),
                ('extra_pin', dict(model='m1', pins={'benchmark_sha': 'sha1', 'kitsune_sha': 'xyz'})),
                ('different_arms', dict(model='m1', arms=['playwright'], pins={'benchmark_sha': 'sha1'})),
                ('different_tasks', dict(model='m1', tasks=SAMPLE_TASKS[:2], pins={'benchmark_sha': 'sha1'})),
                ('different_repeats', dict(model='m1', repeats=2, pins={'benchmark_sha': 'sha1'})),
            ]
            for label, kwargs in incompat_cases:
                with self.subTest(case=label):
                    with self.assertRaises(sr.ResumeCompatibilityError):
                        sr.run_serial(
                            resume_dir=valid_dir,
                            docker_client=docker,
                            cell_executor=lambda *a: self.fail('must not execute'),
                            **kwargs,
                        )


class ScopedDockerIntegrationTests(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'POSIX signals')
    def test_sigterm_tears_down_owned_resources_preserves_unrelated_and_allows_clean_resume(self):
        before_signals = {s: signal.getsignal(s) for s in sr.STOP_SIGNALS}
        docker = make_host_docker()
        initial_images = set(docker.images)
        stopped_sites: list[str] = []
        started_sites: list[str] = []
        counter = [0]

        def start_site(site: str, env: dict[str, str], labels: dict[str, str]):
            started_sites.append(site)
            counter[0] += 1
            n = counter[0]
            # Create owned container/volume/network WITH ownership labels (test auto-discovery too:
            # return container explicitly, let volume & network be auto-discovered by labels!).
            cid = f'owned_c_{site}_{n}'
            vid = f'owned_v_{site}_{n}'
            nid = f'owned_n_{site}_{n}'
            docker.add_container(cid, name=f'/wap-{site}-run-{n}', labels=labels, running=True)
            docker.add_volume(vid, labels=labels)
            docker.add_network(nid, name=f'wap-{site}-net-{n}', labels=labels)
            # Also simulate an unrelated similarly named container appearing mid-run (NO labels!).
            docker.add_container(f'midrun_unrelated_{n}', name=f'/wap-{site}-operator-sidecar', labels=None)
            return {'containers': [cid]}

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'sigterm-run'

            # Run 1: cell 1 passes, cell 2 receives SIGTERM.
            def executor_with_sigterm(cell, task, log_path, runtime_dir):
                if cell['order'] == 1:
                    log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
                    return _ok_row('pass')
                log_path.write_text('{"type": "partial', encoding='utf-8')
                os.kill(os.getpid(), signal.SIGTERM)
                return _ok_row('pass')

            res1 = sr.run_serial(
                out_dir=run_dir,
                tasks=SAMPLE_TASKS[:2],  # acidwave, then metabase
                arms=['kitsune', 'playwright'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_starter=start_site,
                site_stopper=stopped_sites.append,
                cell_executor=executor_with_sigterm,
                install_signal_handlers=True,
                run_id='serial-sig-01',
            )
            self.assertEqual(res1.exit_code, 130)
            self.assertEqual(res1.status, 'interrupted')
            self.assertEqual(res1.interrupted_signal, signal.SIGTERM)
            self.assertEqual(stopped_sites, ['acidwave'])
            # Owned resources for session 1 were completely cleaned up (including auto-discovered vol/net).
            self.assertNotIn('owned_c_acidwave_1', docker.containers)
            self.assertNotIn('owned_v_acidwave_1', docker.volumes)
            self.assertNotIn('owned_n_acidwave_1', docker.networks)
            # Pre-existing, other-run, mid-run unlabeled containers, unused volumes, and images survived!
            self.assertIn('pre_c_acidwave_dev', docker.containers)
            self.assertIn('other_run_c1', docker.containers)
            self.assertIn('midrun_unrelated_1', docker.containers)
            self.assertIn('pre_v_unused_data', docker.volumes)
            self.assertEqual(docker.images, initial_images)
            self.assertEqual({s: signal.getsignal(s) for s in sr.STOP_SIGNALS}, before_signals)

            # Run 2: Resume completes cell 2 (archiving stopped attempt) and metabase cells,
            # cleanly stopping acidwave again AND metabase!
            executed_on_resume: list[str] = []

            def executor_ok(cell, task, log_path, runtime_dir):
                executed_on_resume.append(cell['cell_id'])
                log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
                return _ok_row('pass')

            res2 = sr.run_serial(
                resume_dir=run_dir,
                tasks=SAMPLE_TASKS[:2],
                arms=['kitsune', 'playwright'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_starter=start_site,
                site_stopper=stopped_sites.append,
                cell_executor=executor_ok,
                install_signal_handlers=True,
            )
            self.assertEqual(res2.exit_code, 0)
            self.assertEqual(res2.status, 'completed')
            self.assertEqual(len(res2.skipped_cells), 1)
            self.assertEqual(len(executed_on_resume), 3)
            self.assertEqual(len(res2.archived_cells), 1)
            self.assertEqual(stopped_sites, ['acidwave', 'acidwave', 'metabase'])
            # Session 2 owned resources all cleaned up; unrelated fixtures & images still intact.
            for n in (1, 2, 3):
                for site in ('acidwave', 'metabase'):
                    self.assertNotIn(f'owned_c_{site}_{n}', docker.containers)
                    self.assertNotIn(f'owned_v_{site}_{n}', docker.volumes)
                    self.assertNotIn(f'owned_n_{site}_{n}', docker.networks)
            self.assertIn('pre_c_acidwave_dev', docker.containers)
            self.assertIn('midrun_unrelated_1', docker.containers)
            self.assertIn('pre_v_unused_data', docker.volumes)
            self.assertEqual(docker.images, initial_images)

    def test_exception_in_site_starter_still_cleans_up_partially_created_owned_resources(self):
        docker = make_host_docker()
        stopped_sites: list[str] = []

        def crashing_starter(site: str, env: dict[str, str], labels: dict[str, str]):
            docker.add_container('partial_c1', name='/wap-partial', labels=labels, running=True)
            docker.add_volume('partial_v1', labels=labels)
            raise RuntimeError('site failed healthcheck SECRET_PASSWORD')

        with tempfile.TemporaryDirectory() as tmp:
            res = sr.run_serial(
                out_dir=Path(tmp) / 'start-crash',
                tasks=SAMPLE_TASKS[:1],
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_starter=crashing_starter,
                site_stopper=stopped_sites.append,
                cell_executor=lambda *a: self.fail('must not run cells after starter crash'),
                install_signal_handlers=False,
            )
            self.assertEqual(res.exit_code, 2)
            self.assertEqual(res.status, 'infra_error')
            self.assertNotIn('SECRET_PASSWORD', res.error or '')
            self.assertEqual(stopped_sites, ['acidwave'])
            self.assertNotIn('partial_c1', docker.containers)
            self.assertNotIn('partial_v1', docker.volumes)
            self.assertIn('pre_c_acidwave_dev', docker.containers)
            self.assertIn('pre_v_unused_data', docker.volumes)

    def test_resume_recovers_leaked_resources_from_hard_killed_ledger(self):
        docker = make_host_docker()
        stopped_sites: list[str] = []

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'hard-kill'
            run_dir.mkdir(mode=0o700)
            manifest = sr.RunManifest.create(
                run_id='serial-sigkill-01',
                tasks=SAMPLE_TASKS[:1],
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
            )
            manifest.save(run_dir)

            # Simulate a SIGKILL crash: ledger exists with unstopped site + leaked owned container.
            gid = sr.group_run_id('serial-sigkill-01', 'acidwave')
            ledger_path = run_dir / sr.DOCKER_LEDGERS_DIR / 'acidwave.json'
            ledger = dc.RunLedger.create(gid, docker)
            ledger.record_site('acidwave')
            docker.add_container('leaked_sigkill_c1', name='/wap-leaked', labels=dc.ownership_labels(gid, site='acidwave'))
            ledger.record_container('leaked_sigkill_c1', site='acidwave')
            ledger.save(ledger_path)

            res = sr.run_serial(
                resume_dir=run_dir,
                tasks=SAMPLE_TASKS[:1],
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_stopper=stopped_sites.append,
                cell_executor=lambda c, t, lp, rd: (lp.write_text(VALID_TRANSCRIPT, encoding='utf-8'), _ok_row('pass'))[1],
                install_signal_handlers=False,
            )
            self.assertEqual(res.exit_code, 0)
            self.assertIn('acidwave:recovery', res.docker_reports)
            self.assertEqual(res.docker_reports['acidwave:recovery']['containers']['removed'], ['leaked_sigkill_c1'])
            self.assertNotIn('leaked_sigkill_c1', docker.containers)
            self.assertIn('pre_c_acidwave_dev', docker.containers)
            self.assertTrue((run_dir / sr.DOCKER_LEDGERS_DIR / 'acidwave-attempt-1.json').is_file())

    def test_build_site_starter_placeholder_expansion_and_secret_redaction(self):
        with self.assertRaises(dc.UnsafeDockerCommandError):
            sr.build_site_starter('docker system prune -af')
        with self.assertRaises(dc.UnsafeDockerCommandError):
            sr.build_site_starter('docker rmi {site}')

        seen_argv: list[list[str]] = []
        seen_env: list[dict[str, str]] = []

        def ok_runner(argv, **kwargs):
            self.assertIs(kwargs.get('shell'), False)
            seen_argv.append(list(argv))
            seen_env.append(dict(kwargs.get('env') or {}))
            return subprocess.CompletedProcess(argv, 0, 'ok', '')

        starter = sr.build_site_starter('site-ctl start {site} {labels}', runner_fn=ok_runner)
        labels = dc.ownership_labels('run-01', site='acidwave')
        starter('acidwave', {'KITSUNE_BENCH_SITE': 'acidwave'}, labels)
        self.assertEqual(
            seen_argv,
            [[
                'site-ctl', 'start', 'acidwave',
                '--label', 'kitsune-benchmark.managed=true',
                '--label', 'kitsune-benchmark.run-id=run-01',
                '--label', 'kitsune-benchmark.site=acidwave',
            ]],
        )
        self.assertEqual(seen_env[0]['KITSUNE_BENCH_SITE'], 'acidwave')

        def fail_runner(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 1, 'SECRET_OUT', 'SECRET_ERR')

        failing = sr.build_site_starter('site-ctl start {site}', runner_fn=fail_runner)
        with self.assertRaises(sr.SerialRunnerError) as ctx:
            failing('acidwave', {}, labels)
        self.assertNotIn('SECRET_OUT', str(ctx.exception))
        self.assertNotIn('SECRET_ERR', str(ctx.exception))


class SerialBenchmarkCLITests(unittest.TestCase):
    def test_cli_validation_errors_and_unsafe_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            d1 = Path(tmp) / 'a'
            d2 = Path(tmp) / 'b'
            cases = [
                (['--out', str(d1), '--resume', str(d2), '--json'], 'cannot specify both'),
                (['--out', str(d1), '--dry-run', '--pin', 'badpin', '--json'], 'expected key=value'),
                (['--out', str(d1), '--dry-run', '--site-start-cmd', 'docker system prune -af', '--json'], 'invalid --site-start-cmd'),
                (['--out', str(d1), '--dry-run', '--site-stop-cmd', 'docker rmi {site}', '--json'], 'invalid --site-stop-cmd'),
            ]
            for argv, expected_substr in cases:
                with self.subTest(argv=argv):
                    out = io.StringIO()
                    with redirect_stdout(out):
                        code = cli.main(argv, tasks=SAMPLE_TASKS)
                    self.assertEqual(code, 2)
                    payload = json.loads(out.getvalue())
                    self.assertFalse(payload['ok'])
                    self.assertIn(expected_substr, payload['error'])

    def test_cli_end_to_end_dry_run_live_and_resume_with_stale_pin_refusal(self):
        docker = make_host_docker()
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'cli-run'

            # 1. Dry-run JSON plan.
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(
                    [
                        '--out', str(run_dir),
                        '--dry-run', '--json',
                        '--model', 'cli-model',
                        '--task', 'wap-001',
                        '--arm', 'kitsune',
                        '--repeats', '2',
                        '--pin', 'kitsune_sha=aaa111',
                    ],
                    tasks=SAMPLE_TASKS,
                    docker_client=docker,
                )
            self.assertEqual(code, 0)
            plan_payload = json.loads(out.getvalue())
            self.assertTrue(plan_payload['dry_run'])
            self.assertEqual(len(plan_payload['plan']), 2)
            self.assertFalse(run_dir.exists())

            # 2. Live run where repeat 1 times out and repeat 2 passes.
            def cli_executor(cell, task, log_path, runtime_dir):
                log_path.write_text(VALID_TRANSCRIPT, encoding='utf-8')
                if cell['repeat'] == 1:
                    return _ok_row('error', error='timeout')
                return _ok_row('pass')

            out2 = io.StringIO()
            with redirect_stdout(out2):
                code2 = cli.main(
                    [
                        '--out', str(run_dir),
                        '--json',
                        '--model', 'cli-model',
                        '--task', 'wap-001',
                        '--arm', 'kitsune',
                        '--repeats', '2',
                        '--pin', 'kitsune_sha=aaa111',
                    ],
                    tasks=SAMPLE_TASKS,
                    docker_client=docker,
                    cell_executor=cli_executor,
                )
            self.assertEqual(code2, 0)

            # 3. Resume with mismatched pin -> fail closed exit 2.
            out3 = io.StringIO()
            with redirect_stdout(out3):
                code3 = cli.main(
                    ['--resume', str(run_dir), '--json', '--pin', 'kitsune_sha=bbb222'],
                    tasks=SAMPLE_TASKS,
                    docker_client=docker,
                    cell_executor=lambda *a: self.fail('must not run on pin mismatch'),
                )
            self.assertEqual(code3, 2)
            self.assertIn('mismatch', json.loads(out3.getvalue())['error'])

            # 4. Resume with --retry-timeouts reruns only the timeout cell.
            reran: list[str] = []
            out4 = io.StringIO()
            with redirect_stdout(out4):
                code4 = cli.main(
                    ['--resume', str(run_dir), '--json', '--retry-timeouts'],
                    tasks=SAMPLE_TASKS,
                    docker_client=docker,
                    cell_executor=lambda c, t, lp, rd: (
                        reran.append(c['cell_id']),
                        lp.write_text(VALID_TRANSCRIPT, encoding='utf-8'),
                        _ok_row('pass'),
                    )[2],
                )
            self.assertEqual(code4, 0)
            self.assertEqual(reran, ['r01-pi-wap-001-kitsune'])

    def test_cli_subprocess_dry_run_and_missing_resume(self):
        script = ROOT / 'scripts/serial_benchmark.py'
        proc = subprocess.run(
            [sys.executable, str(script), '--dry-run', '--json', '--task', 'wap-001', '--arm', 'kitsune'],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload['dry_run'])
        self.assertEqual(len(payload['plan']), 1)
        self.assertEqual(payload['plan'][0]['cell_id'], 'r01-pi-wap-001-kitsune')

        with tempfile.TemporaryDirectory() as tmp:
            missing = subprocess.run(
                [sys.executable, str(script), '--resume', str(Path(tmp) / 'nope'), '--json'],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(missing.returncode, 2)
            self.assertFalse(json.loads(missing.stdout)['ok'])


class ReviewFindingRegressionTests(unittest.TestCase):
    def test_finding_1_all_skipped_site_group_recovers_crash_ledger_and_fails_closed_on_corrupt(self):
        # 2 site groups: acidwave (all cells already completed) and metabase (pending).
        tasks = SAMPLE_TASKS[:2]
        docker = make_host_docker()
        stopped_sites: list[str] = []

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'all-skipped-recovery'
            run_dir.mkdir(mode=0o700)
            manifest = sr.RunManifest.create(
                run_id='serial-skip-rec-01',
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
            )
            # Mark acidwave cell completed with valid transcript + results row.
            c0 = manifest.plan[0]
            tx0 = run_dir / sr.transcript_filename(c0['cell_id'])
            tx0.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            (run_dir / sr.RESULTS_FILENAME).write_text(
                json.dumps(dict(c0, **_ok_row('pass'), transcript=tx0.name)) + '\n',
                encoding='utf-8',
            )
            manifest.cells[c0['cell_id']].update(
                status='completed', result_status='pass', transcript=tx0.name, attempts=1
            )
            manifest.save(run_dir)

            # Seed an uncleaned crash ledger for all-skipped acidwave!
            gid_acid = sr.group_run_id('serial-skip-rec-01', 'acidwave')
            ledger_path = run_dir / sr.DOCKER_LEDGERS_DIR / 'acidwave.json'
            ledger = dc.RunLedger.create(gid_acid, docker)
            ledger.record_site('acidwave')
            docker.add_container(
                'leaked_skip_c1',
                name='/wap-acidwave-leaked',
                labels=dc.ownership_labels(gid_acid, site='acidwave'),
            )
            ledger.record_container('leaked_skip_c1', site='acidwave')
            ledger.save(ledger_path)

            started_sites: list[str] = []
            executed: list[str] = []
            res = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_starter=lambda s, e, l: started_sites.append(s),
                site_stopper=stopped_sites.append,
                cell_executor=lambda c, t, lp, rd: (
                    executed.append(c['cell_id']),
                    lp.write_text(VALID_TRANSCRIPT, encoding='utf-8'),
                    _ok_row('pass'),
                )[2],
                install_signal_handlers=False,
            )
            self.assertEqual(res.exit_code, 0)
            self.assertIn('acidwave:recovery', res.docker_reports)
            self.assertEqual(res.docker_reports['acidwave:recovery']['containers']['removed'], ['leaked_skip_c1'])
            self.assertNotIn('leaked_skip_c1', docker.containers)
            self.assertIn('pre_c_acidwave_dev', docker.containers)
            self.assertEqual(started_sites, ['metabase'])
            self.assertEqual(stopped_sites, ['acidwave', 'metabase'])
            self.assertEqual(executed, ['r01-pi-wap-128-kitsune'])
            # Recovered ledger was archived; active clean metabase ledger stays unarchived on next all-skipped resume.
            self.assertTrue((run_dir / sr.DOCKER_LEDGERS_DIR / 'acidwave-attempt-1.json').is_file())
            self.assertTrue((run_dir / sr.DOCKER_LEDGERS_DIR / 'metabase.json').is_file())

            # Re-resuming now that everything is clean skips both groups without archiving clean metabase.json.
            res2 = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_starter=lambda s, e, l: self.fail('must not start any site'),
                site_stopper=lambda s: self.fail('must not stop any site'),
                cell_executor=lambda *a: self.fail('must not run any cell'),
                install_signal_handlers=False,
            )
            self.assertEqual(res2.exit_code, 0)
            self.assertTrue((run_dir / sr.DOCKER_LEDGERS_DIR / 'metabase.json').is_file())
            self.assertFalse((run_dir / sr.DOCKER_LEDGERS_DIR / 'metabase-attempt-1.json').exists())

            # Corrupt ledger on all-skipped group must fail closed with exit 2 and zero mutations.
            (run_dir / sr.DOCKER_LEDGERS_DIR / 'acidwave.json').write_text('{corrupt', encoding='utf-8')
            res3 = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_starter=lambda *a: self.fail('must not start site on corrupt ledger'),
                cell_executor=lambda *a: self.fail('must not run cell on corrupt ledger'),
                install_signal_handlers=False,
            )
            self.assertEqual(res3.exit_code, 2)
            self.assertEqual(res3.status, 'teardown_error')
            self.assertTrue(res3.docker_reports['acidwave:recovery']['fail_closed'])

    def test_finding_2_transcript_path_traversal_and_symlink_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / 'outside-secret.jsonl'
            outside.write_text(VALID_TRANSCRIPT, encoding='utf-8')
            run_dir = base / 'run'
            run_dir.mkdir(mode=0o700)

            manifest = sr.RunManifest.create(
                run_id='serial-path-01',
                tasks=SAMPLE_TASKS[:1],
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
            )
            c0 = manifest.plan[0]
            cid = c0['cell_id']

            # 1. RunManifest.from_dict rejects traversal / absolute / nested transcript filenames.
            for bad_name in ('../outside-secret.jsonl', '/etc/passwd', 'sub/file.jsonl', '.', '..', 'a\\b.jsonl'):
                with self.subTest(bad_manifest_transcript=bad_name):
                    raw = manifest.to_dict()
                    raw['cells'][cid] = dict(raw['cells'][cid], transcript=bad_name)
                    with self.assertRaises(sr.ManifestValidationError):
                        sr.RunManifest.from_dict(raw)

            # 2. Crafted results.jsonl transcript pointing outside run_dir is rejected and NEVER read or moved.
            manifest.cells[cid].update(status='completed', result_status='pass', transcript=None, attempts=1)
            manifest.save(run_dir)
            (run_dir / sr.RESULTS_FILENAME).write_text(
                json.dumps(dict(c0, **_ok_row('pass'), transcript='../outside-secret.jsonl')) + '\n',
                encoding='utf-8',
            )
            cls_list = sr.classify_cells_for_resume(manifest, run_dir)
            self.assertEqual(cls_list[0].action, 'archive_and_rerun')
            self.assertEqual(cls_list[0].reason, 'invalid_transcript_path')

            sr.archive_failed_attempt(run_dir, manifest, c0, reason='invalid_transcript_path')
            # Outside file MUST remain completely untouched!
            self.assertTrue(outside.is_file())
            self.assertEqual(outside.read_text(encoding='utf-8'), VALID_TRANSCRIPT)

            # 3. Symlink inside run_dir pointing outside run_dir is rejected and NEVER moved or read.
            if os.name != 'nt':
                sym = run_dir / sr.transcript_filename(cid)
                sym.symlink_to(outside)
                manifest.cells[cid].update(status='completed', result_status='pass', transcript=sym.name, attempts=1)
                manifest.save(run_dir)
                (run_dir / sr.RESULTS_FILENAME).write_text(
                    json.dumps(dict(c0, **_ok_row('pass'), transcript=sym.name)) + '\n',
                    encoding='utf-8',
                )
                cls_sym = sr.classify_cells_for_resume(manifest, run_dir)
                self.assertEqual(cls_sym[0].action, 'archive_and_rerun')
                self.assertEqual(cls_sym[0].reason, 'invalid_transcript_path')
                sr.archive_failed_attempt(run_dir, manifest, c0, reason='invalid_transcript_path')
                self.assertTrue(outside.is_file())
                self.assertTrue(sym.is_symlink())

    def test_finding_3_ambiguous_recovery_teardown_and_dry_run_fail_closed(self):
        tasks = SAMPLE_TASKS[:2]
        docker = make_host_docker()

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'ambig-run'
            run_dir.mkdir(mode=0o700)
            manifest = sr.RunManifest.create(
                run_id='serial-ambig-01',
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
            )
            manifest.save(run_dir)

            # 1. Corrupt ledger during --resume --dry-run -> exit_code=2, status='teardown_error'.
            ledger_path = run_dir / sr.DOCKER_LEDGERS_DIR / 'acidwave.json'
            ledger_path.parent.mkdir(parents=True, exist_ok=True)
            ledger_path.write_text('{broken ledger', encoding='utf-8')
            dry_fail = sr.plan_serial_run(resume_dir=run_dir, docker_client=docker)
            self.assertEqual(dry_fail.exit_code, 2)
            self.assertEqual(dry_fail.status, 'teardown_error')
            self.assertTrue(dry_fail.docker_reports['acidwave']['fail_closed'])
            self.assertTrue(dry_fail.error)

            # 2. Ambiguous live ownership during prior crash-ledger recovery -> exit_code=2, NOT archived!
            gid = sr.group_run_id('serial-ambig-01', 'acidwave')
            ledger = dc.RunLedger.create(gid, docker)
            ledger.record_site('acidwave')
            # Container lacks ownership labels -> skipped_ambiguous during recovery.
            docker.add_container('ambig_c1', name='/wap-ambig', labels=None)
            ledger.record_container('ambig_c1', site='acidwave')
            ledger.save(ledger_path)

            res = sr.run_serial(
                resume_dir=run_dir,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                cell_executor=lambda *a: self.fail('must not run cells after ambiguous recovery'),
                install_signal_handlers=False,
            )
            self.assertEqual(res.exit_code, 2)
            self.assertEqual(res.status, 'teardown_error')
            self.assertIn('ambiguous', res.error or '')
            self.assertTrue(ledger_path.is_file())
            self.assertFalse((run_dir / sr.DOCKER_LEDGERS_DIR / 'acidwave-attempt-1.json').exists())
            self.assertIn('ambig_c1', docker.containers)

            # 3. Ambiguous ownership during normal site teardown fails closed before starting next site group.
            run_dir2 = Path(tmp) / 'ambig-live'
            started: list[str] = []

            def starter_with_unlabeled_container(site, env, labels):
                started.append(site)
                docker.add_container('live_ambig_c', name='/wap-unlabeled', labels=None)
                return {'containers': ['live_ambig_c']}

            res2 = sr.run_serial(
                out_dir=run_dir2,
                tasks=tasks,
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_starter=starter_with_unlabeled_container,
                cell_executor=lambda c, t, lp, rd: (lp.write_text(VALID_TRANSCRIPT, encoding='utf-8'), _ok_row('pass'))[1],
                install_signal_handlers=False,
            )
            self.assertEqual(res2.exit_code, 2)
            self.assertEqual(res2.status, 'teardown_error')
            self.assertEqual(started, ['acidwave'])  # metabase never started!
            self.assertIn('live_ambig_c', docker.containers)

    def test_finding_4_failed_attempt_from_invalid_transcript_exits_nonzero_after_teardown(self):
        docker = make_host_docker()
        stopped_sites: list[str] = []
        executed: list[str] = []

        def empty_transcript_executor(cell, task, log_path, runtime_dir):
            executed.append(cell['cell_id'])
            # Writes empty transcript despite returning status='pass'!
            log_path.write_text('', encoding='utf-8')
            return _ok_row('pass')

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'bad-tx'
            res = sr.run_serial(
                out_dir=run_dir,
                tasks=SAMPLE_TASKS[:2],
                arms=['kitsune'],
                model='m1',
                pins={'benchmark_sha': 'sha1'},
                docker_client=docker,
                site_stopper=stopped_sites.append,
                cell_executor=empty_transcript_executor,
                install_signal_handlers=False,
            )
            self.assertEqual(res.exit_code, 2)
            self.assertEqual(res.status, 'agent_error')
            self.assertEqual(res.error, 'empty_transcript')
            self.assertEqual(executed, ['r01-pi-wap-001-kitsune'])
            self.assertEqual(stopped_sites, ['acidwave'])
            manifest = sr.RunManifest.load(run_dir)
            self.assertEqual(manifest.cells['r01-pi-wap-001-kitsune']['status'], 'failed_attempt')

    def test_finding_5_reject_duplicate_arms_and_duplicate_tasks_before_creating_out_dir(self):
        docker = make_host_docker()
        with tempfile.TemporaryDirectory() as tmp:
            out1 = Path(tmp) / 'dup-arms'
            with self.assertRaisesRegex(ValueError, 'duplicate arm'):
                sr.run_serial(
                    out_dir=out1,
                    tasks=SAMPLE_TASKS[:1],
                    arms=['kitsune', 'kitsune'],
                    model='m1',
                    docker_client=docker,
                    cell_executor=lambda *a: _ok_row(),
                )
            self.assertFalse(out1.exists())

            out2 = Path(tmp) / 'dup-tasks'
            with self.assertRaisesRegex(ValueError, 'duplicate task'):
                sr.run_serial(
                    out_dir=out2,
                    tasks=[SAMPLE_TASKS[0], SAMPLE_TASKS[0]],
                    arms=['kitsune'],
                    model='m1',
                    docker_client=docker,
                    cell_executor=lambda *a: _ok_row(),
                )
            self.assertFalse(out2.exists())

            with self.assertRaises(ValueError):
                sr.plan_serial_cells(SAMPLE_TASKS[:1], arms=['*bad*'])

    def test_finding_6_manifest_consistency_and_resume_plan_order_check_when_tasks_omitted(self):
        manifest = sr.RunManifest.create(
            run_id='serial-consist-01',
            tasks=SAMPLE_TASKS[:2],
            arms=['kitsune', 'playwright'],
            model='m1',
            pins={'benchmark_sha': 'sha1'},
        )
        # 1. Empty group['tasks']
        raw1 = manifest.to_dict()
        raw1['config'] = dict(raw1['config'], site_groups=[dict(raw1['config']['site_groups'][0], tasks=[])])
        with self.assertRaises(sr.ManifestValidationError):
            sr.RunManifest.from_dict(raw1)

        # 2. Plan entry referencing unknown site_group
        raw2 = manifest.to_dict()
        raw2['plan'] = [dict(raw2['plan'][0], site_group='nonexistent'), *raw2['plan'][1:]]
        with self.assertRaises(sr.ManifestValidationError):
            sr.RunManifest.from_dict(raw2)

        # 3. Non-positive or bool timeout in plan entry
        for bad_timeout in (True, 0, -5, '600'):
            with self.subTest(bad_timeout=bad_timeout):
                raw3 = manifest.to_dict()
                raw3['plan'] = [dict(raw3['plan'][0], timeout=bad_timeout), *raw3['plan'][1:]]
                with self.assertRaises(sr.ManifestValidationError):
                    sr.RunManifest.from_dict(raw3)

        # 4. Resuming with tasks=None still validates plan order against resolved tasks!
        docker = make_host_docker()
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'tampered-order'
            run_dir.mkdir(mode=0o700)
            tampered = manifest.to_dict()
            # Swap order of first two cells in acidwave (violating arm rotation order).
            c0, c1 = dict(tampered['plan'][0]), dict(tampered['plan'][1])
            c0['order'], c1['order'] = 2, 1
            tampered['plan'][0], tampered['plan'][1] = c1, c0
            (run_dir / sr.MANIFEST_FILENAME).write_text(json.dumps(tampered), encoding='utf-8')
            with self.assertRaises(sr.ResumeCompatibilityError):
                sr.run_serial(
                    resume_dir=run_dir,
                    tasks=None,
                    pins={'benchmark_sha': 'sha1'},
                    docker_client=docker,
                    cell_executor=lambda *a: self.fail('must not execute tampered plan'),
                    install_signal_handlers=False,
                )

    def test_finding_7_collect_pins_records_unknown_for_non_git_env_dirs_and_fails_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            non_git = Path(tmp) / 'not-a-git-repo'
            non_git.mkdir()
            pins = sr.collect_pins(
                env={
                    'BENCH_KITSUNE_CHECKOUT': str(non_git),
                    'BENCH_WAP_CORE': str(non_git),
                },
            )
            self.assertEqual(pins['kitsune_sha'], 'unknown')
            self.assertEqual(pins['wap_core_sha'], 'unknown')

            manifest = sr.RunManifest.create(
                run_id='serial-pin-01',
                tasks=SAMPLE_TASKS[:1],
                arms=['kitsune'],
                model='m1',
                pins={
                    'benchmark_sha': pins['benchmark_sha'],
                    'kitsune_sha': 'abc1234',
                    'wap_core_sha': 'def5678',
                },
            )
            with self.assertRaises(sr.ResumeCompatibilityError):
                sr.validate_resume_compatibility(manifest, pins=pins, strict_pins=False)


if __name__ == '__main__':
    unittest.main()
