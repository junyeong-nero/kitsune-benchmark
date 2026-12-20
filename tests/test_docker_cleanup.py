"""Unit tests for scoped, fail-closed Docker teardown (#209).

All tests run against in-memory/mocked Docker clients and never contact a real Docker daemon
or touch any host containers, volumes, networks, images, or Kitsune processes.
"""
from __future__ import annotations

from contextlib import redirect_stdout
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
from unittest.mock import patch

from framework import docker_cleanup as dc
from scripts import docker_teardown as cli

ROOT = Path(__file__).resolve().parents[1]


class FakeDockerClient:
    """Realistic in-memory Docker daemon recording every read and mutation call."""

    def __init__(self) -> None:
        self.containers: dict[str, dict] = {}
        self.volumes: dict[str, dict] = {}
        self.networks: dict[str, dict] = {}
        self.images: set[str] = {
            'wap/acidwave:latest',
            'wap/flight-search:latest',
            'wap/metabase:latest',
            'postgres:16-alpine',
        }
        self.calls: list[tuple] = []
        self.mutating_calls: list[tuple] = []
        self.ambiguous_ids: set[str] = set()
        self.live_id_overrides: dict[str, str] = {}
        self.fail_remove_once: set[str] = set()
        self.fail_remove_always: set[str] = set()

    def add_container(
        self,
        cid: str,
        *,
        name: str,
        image: str = 'wap/acidwave:latest',
        labels: dict[str, str] | None = None,
        running: bool = True,
    ) -> None:
        self.images.add(image)
        self.containers[cid] = {
            'name': name,
            'image': image,
            'labels': dict(labels) if labels is not None else None,
            'running': running,
        }

    def add_volume(self, name: str, *, labels: dict[str, str] | None = None) -> None:
        self.volumes[name] = {'labels': dict(labels) if labels is not None else None}

    def add_network(self, nid: str, *, name: str, labels: dict[str, str] | None = None) -> None:
        self.networks[nid] = {
            'name': name,
            'labels': dict(labels) if labels is not None else None,
        }

    def list_container_ids(self) -> list[str]:
        self.calls.append(('list_container_ids',))
        return list(self.containers)

    def list_volume_names(self) -> list[str]:
        self.calls.append(('list_volume_names',))
        return list(self.volumes)

    def list_network_ids(self) -> list[str]:
        self.calls.append(('list_network_ids',))
        return list(self.networks)

    def inspect_container(self, container_id: str) -> dc.DockerResourceInfo:
        self.calls.append(('inspect_container', container_id))
        if container_id in self.ambiguous_ids:
            raise dc.DockerAmbiguousError(f'ambiguous inspect response for {container_id}')
        item = self.containers.get(container_id)
        if item is None:
            raise dc.DockerNotFoundError(f'no such container: {container_id}')
        return dc.DockerResourceInfo(
            kind='container',
            resource_id=self.live_id_overrides.get(container_id, container_id),
            name=item['name'],
            labels=dict(item['labels']) if item['labels'] is not None else None,
            running=item['running'],
        )

    def inspect_volume(self, volume_name: str) -> dc.DockerResourceInfo:
        self.calls.append(('inspect_volume', volume_name))
        if volume_name in self.ambiguous_ids:
            raise dc.DockerAmbiguousError(f'ambiguous inspect response for {volume_name}')
        item = self.volumes.get(volume_name)
        if item is None:
            raise dc.DockerNotFoundError(f'no such volume: {volume_name}')
        return dc.DockerResourceInfo(
            kind='volume',
            resource_id=self.live_id_overrides.get(volume_name, volume_name),
            name=volume_name,
            labels=dict(item['labels']) if item['labels'] is not None else None,
        )

    def inspect_network(self, network_id: str) -> dc.DockerResourceInfo:
        self.calls.append(('inspect_network', network_id))
        if network_id in self.ambiguous_ids:
            raise dc.DockerAmbiguousError(f'ambiguous inspect response for {network_id}')
        item = self.networks.get(network_id)
        if item is None:
            raise dc.DockerNotFoundError(f'no such network: {network_id}')
        return dc.DockerResourceInfo(
            kind='network',
            resource_id=self.live_id_overrides.get(network_id, network_id),
            name=item['name'],
            labels=dict(item['labels']) if item['labels'] is not None else None,
        )

    def stop_container(self, container_id: str, timeout: int = 10) -> None:
        call = ('stop_container', container_id, timeout)
        self.calls.append(call)
        self.mutating_calls.append(call)
        if container_id not in self.containers:
            raise dc.DockerNotFoundError(f'no such container: {container_id}')
        self.containers[container_id]['running'] = False

    def remove_container(self, container_id: str) -> None:
        call = ('remove_container', container_id)
        self.calls.append(call)
        self.mutating_calls.append(call)
        if container_id in self.fail_remove_once:
            self.fail_remove_once.remove(container_id)
            raise dc.DockerError('transient container removal failure')
        if container_id in self.fail_remove_always:
            raise dc.DockerError('persistent container removal failure')
        if container_id not in self.containers:
            raise dc.DockerNotFoundError(f'no such container: {container_id}')
        del self.containers[container_id]

    def remove_volume(self, volume_name: str) -> None:
        call = ('remove_volume', volume_name)
        self.calls.append(call)
        self.mutating_calls.append(call)
        if volume_name in self.fail_remove_once:
            self.fail_remove_once.remove(volume_name)
            raise dc.DockerError('transient volume removal failure')
        if volume_name in self.fail_remove_always:
            raise dc.DockerError('persistent volume removal failure')
        if volume_name not in self.volumes:
            raise dc.DockerNotFoundError(f'no such volume: {volume_name}')
        del self.volumes[volume_name]

    def remove_network(self, network_id: str) -> None:
        call = ('remove_network', network_id)
        self.calls.append(call)
        self.mutating_calls.append(call)
        if network_id in self.fail_remove_once:
            self.fail_remove_once.remove(network_id)
            raise dc.DockerError('transient network removal failure')
        if network_id in self.fail_remove_always:
            raise dc.DockerError('persistent network removal failure')
        if network_id not in self.networks:
            raise dc.DockerNotFoundError(f'no such network: {network_id}')
        del self.networks[network_id]


def make_host_docker() -> FakeDockerClient:
    """Seed a FakeDockerClient with realistic pre-existing, unrelated, and other-run resources."""
    docker = FakeDockerClient()
    # Pre-existing operator containers, including one with a site-name substring and no labels.
    docker.add_container('pre_c_postgres', name='/operator-postgres', image='postgres:16-alpine', labels=None)
    docker.add_container(
        'pre_c_acidwave_dev',
        name='/wap-acidwave-operator-dev',
        image='wap/acidwave:latest',
        labels={'env': 'dev'},
    )
    # Resource belonging to a different benchmark run.
    docker.add_container(
        'other_run_c1',
        name='/wap-acidwave-other-run',
        image='wap/acidwave:latest',
        labels=dc.ownership_labels('run-other-999', site='acidwave'),
    )
    # Pre-existing unrelated unused volumes and networks.
    docker.add_volume('pre_v_unused_data', labels=None)
    docker.add_volume('pre_v_wap_acidwave_cache', labels={'owner': 'operator'})
    docker.add_volume('other_run_v1', labels=dc.ownership_labels('run-other-999', site='acidwave'))
    docker.add_network('pre_n_bridge', name='bridge', labels=None)
    docker.add_network('pre_n_operator', name='wap-operator-net', labels={'owner': 'operator'})
    docker.add_network('other_run_n1', name='wap-other-net', labels=dc.ownership_labels('run-other-999'))
    return docker


class ScopedDockerCleanupTests(unittest.TestCase):
    def test_ownership_labels_and_cli_args(self):
        self.assertEqual(
            dc.ownership_labels('run-123'),
            {
                dc.MANAGED_LABEL: 'true',
                dc.RUN_ID_LABEL: 'run-123',
            },
        )
        self.assertEqual(
            dc.ownership_labels('run-123', site='acidwave'),
            {
                dc.MANAGED_LABEL: 'true',
                dc.RUN_ID_LABEL: 'run-123',
                dc.SITE_LABEL: 'acidwave',
            },
        )
        self.assertEqual(
            dc.docker_label_args('run-123', site='acidwave'),
            [
                '--label', 'kitsune-benchmark.managed=true',
                '--label', 'kitsune-benchmark.run-id=run-123',
                '--label', 'kitsune-benchmark.site=acidwave',
            ],
        )
        for bad in ('', '--all', '*wap*', 'run with space', 'run?1', 'run-1\n', 'run-1\r\n'):
            with self.assertRaises(ValueError):
                dc.ownership_labels(bad)

    def test_normal_completion_order_and_isolation(self):
        docker = make_host_docker()
        initial_images = set(docker.images)
        events: list[tuple] = []

        def stop_site(site: str) -> None:
            events.append(('stop_site', site))

        orig_stop = docker.stop_container
        orig_rm_c = docker.remove_container
        orig_rm_v = docker.remove_volume
        orig_rm_n = docker.remove_network

        def wrap(name, fn):
            def inner(*args, **kwargs):
                events.append((name, args[0]))
                return fn(*args, **kwargs)
            return inner

        docker.stop_container = wrap('stop_container', orig_stop)
        docker.remove_container = wrap('remove_container', orig_rm_c)
        docker.remove_volume = wrap('remove_volume', orig_rm_v)
        docker.remove_network = wrap('remove_network', orig_rm_n)

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'run-01.ledger.json'
            run_id = 'run-20261204-01'

            with dc.ScopedDockerLifecycle(run_id, ledger_path, docker, site_stopper=stop_site) as lc:
                # Ledger is persisted with 0o600 permissions on POSIX.
                self.assertTrue(ledger_path.is_file())
                if os.name != 'nt':
                    self.assertEqual(stat.S_IMODE(ledger_path.stat().st_mode), 0o600)

                # Start two sites and create run-owned resources.
                lc.record_site('acidwave')
                docker.add_container(
                    'run_c_acidwave',
                    name='/wap-acidwave-run1',
                    labels=lc.labels(site='acidwave'),
                    running=True,
                )
                docker.add_volume('run_v_acidwave', labels=lc.labels(site='acidwave'))
                docker.add_network('run_n_acidwave', name='wap-acidwave-net', labels=lc.labels(site='acidwave'))
                lc.record_container('run_c_acidwave', site='acidwave')
                lc.record_volume('run_v_acidwave', site='acidwave')
                lc.record_network('run_n_acidwave', site='acidwave')

                lc.record_site('flight-search')
                docker.add_container(
                    'run_c_flight_stopped',
                    name='/wap-flight-run1',
                    labels=lc.labels(site='flight-search'),
                    running=False,
                )
                lc.record_container('run_c_flight_stopped', site='flight-search')

                # A new unrelated container appears mid-run (same site substring, no label).
                docker.add_container('midrun_unrelated', name='/wap-acidwave-manual', labels=None)
                docker.add_volume('midrun_unused_vol', labels=None)

            report = lc.report
            self.assertIsNotNone(report)
            self.assertTrue(report.ok)
            self.assertFalse(report.fail_closed)

            # Exact teardown order: sites (reverse order) -> containers -> volumes -> networks.
            self.assertEqual(
                events,
                [
                    ('stop_site', 'flight-search'),
                    ('stop_site', 'acidwave'),
                    ('stop_container', 'run_c_acidwave'),
                    ('remove_container', 'run_c_acidwave'),
                    ('remove_container', 'run_c_flight_stopped'),
                    ('remove_volume', 'run_v_acidwave'),
                    ('remove_network', 'run_n_acidwave'),
                ],
            )

            self.assertEqual(report.sites.removed, ['flight-search', 'acidwave'])
            self.assertEqual(report.containers.removed, ['run_c_acidwave', 'run_c_flight_stopped'])
            self.assertEqual(report.volumes.removed, ['run_v_acidwave'])
            self.assertEqual(report.networks.removed, ['run_n_acidwave'])

            # Pre-existing, unrelated, other-run, and mid-run unlabeled resources survive intact.
            self.assertEqual(
                set(docker.containers),
                {'pre_c_postgres', 'pre_c_acidwave_dev', 'other_run_c1', 'midrun_unrelated'},
            )
            self.assertEqual(
                set(docker.volumes),
                {'pre_v_unused_data', 'pre_v_wap_acidwave_cache', 'other_run_v1', 'midrun_unused_vol'},
            )
            self.assertEqual(set(docker.networks), {'pre_n_bridge', 'pre_n_operator', 'other_run_n1'})
            self.assertEqual(docker.images, initial_images)

            # Persisted ledger reflects completed removals and stopped sites.
            saved = dc.RunLedger.load(ledger_path)
            self.assertEqual(saved.stopped_sites, ['flight-search', 'acidwave'])
            self.assertEqual(saved.removed['containers'], ['run_c_acidwave', 'run_c_flight_stopped'])
            self.assertEqual(saved.removed['volumes'], ['run_v_acidwave'])
            self.assertEqual(saved.removed['networks'], ['run_n_acidwave'])

    def test_site_stopper_failure_does_not_abort_verified_leftover_cleanup(self):
        docker = make_host_docker()
        stopped: list[str] = []

        def flaky_stopper(site: str) -> None:
            if site == 'acidwave':
                raise RuntimeError('site stop script exited 1')
            stopped.append(site)

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'ledger.json'
            with dc.ScopedDockerLifecycle('run-flaky', ledger_path, docker, site_stopper=flaky_stopper) as lc:
                lc.record_site('acidwave')
                lc.record_site('metabase')
                docker.add_container('run_c1', name='/wap-acidwave-c1', labels=lc.labels(site='acidwave'))
                lc.record_container('run_c1', site='acidwave')

            self.assertFalse(lc.report.fail_closed)
            self.assertTrue(lc.report.has_errors)
            self.assertEqual(stopped, ['metabase'])
            self.assertEqual(lc.report.sites.removed, ['metabase'])
            self.assertEqual(lc.report.sites.errors[0]['id'], 'acidwave')
            # Verified run-owned container was still safely removed.
            self.assertEqual(lc.report.containers.removed, ['run_c1'])
            self.assertNotIn('run_c1', docker.containers)
            # Unrelated containers untouched.
            self.assertIn('pre_c_acidwave_dev', docker.containers)

    def test_exception_in_body_still_runs_teardown_and_restores_signals(self):
        docker = make_host_docker()
        before = {s: signal.getsignal(s) for s in dc.STOP_SIGNALS}

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'ledger.json'
            lc = dc.ScopedDockerLifecycle('run-exc', ledger_path, docker)
            with self.assertRaisesRegex(RuntimeError, 'task crashed'):
                with lc:
                    docker.add_container('run_c_crash', name='/wap-crash', labels=lc.labels())
                    lc.record_container('run_c_crash')
                    raise RuntimeError('task crashed')

            self.assertEqual(lc.report.containers.removed, ['run_c_crash'])
            self.assertNotIn('run_c_crash', docker.containers)
            self.assertIn('pre_c_postgres', docker.containers)
        self.assertEqual({s: signal.getsignal(s) for s in dc.STOP_SIGNALS}, before)

    @unittest.skipIf(os.name == 'nt', 'POSIX signals')
    def test_sigterm_and_sigint_trigger_scoped_teardown_and_restore_handlers(self):
        before = {s: signal.getsignal(s) for s in dc.STOP_SIGNALS}
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signal=sig.name), tempfile.TemporaryDirectory() as tmp:
                docker = make_host_docker()
                stopped_sites: list[str] = []
                ledger_path = Path(tmp) / f'{sig.name}.ledger.json'
                lc = dc.ScopedDockerLifecycle(
                    f'run-{sig.name.lower()}',
                    ledger_path,
                    docker,
                    site_stopper=stopped_sites.append,
                )
                with self.assertRaises(KeyboardInterrupt):
                    with lc:
                        lc.record_site('acidwave')
                        docker.add_container('run_c_sig', name='/wap-sig', labels=lc.labels(site='acidwave'))
                        docker.add_volume('run_v_sig', labels=lc.labels(site='acidwave'))
                        lc.record_container('run_c_sig', site='acidwave')
                        lc.record_volume('run_v_sig', site='acidwave')
                        os.kill(os.getpid(), sig)

                self.assertEqual(lc.interrupted_signal, sig)
                self.assertEqual(stopped_sites, ['acidwave'])
                self.assertNotIn('run_c_sig', docker.containers)
                self.assertNotIn('run_v_sig', docker.volumes)
                self.assertIn('pre_c_acidwave_dev', docker.containers)
                self.assertIn('other_run_c1', docker.containers)
                self.assertEqual({s: signal.getsignal(s) for s in dc.STOP_SIGNALS}, before)

    @unittest.skipIf(os.name == 'nt', 'POSIX signals')
    def test_signal_during_exit_teardown_does_not_abort_cleanup(self):
        before = {s: signal.getsignal(s) for s in dc.STOP_SIGNALS}
        docker = make_host_docker()
        stopped_sites: list[str] = []

        def stop_and_signal(site: str) -> None:
            stopped_sites.append(site)
            # Signal arrives mid-teardown during normal exit; cleanup must still complete.
            os.kill(os.getpid(), signal.SIGTERM)

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'exit-sig.ledger.json'
            with dc.ScopedDockerLifecycle('run-exit-sig', ledger_path, docker, site_stopper=stop_and_signal) as lc:
                lc.record_site('acidwave')
                docker.add_container('run_c_exit', name='/wap-exit', labels=lc.labels(site='acidwave'))
                docker.add_volume('run_v_exit', labels=lc.labels(site='acidwave'))
                lc.record_container('run_c_exit', site='acidwave')
                lc.record_volume('run_v_exit', site='acidwave')

            self.assertTrue(lc.report.ok)
            self.assertEqual(stopped_sites, ['acidwave'])
            self.assertEqual(lc.report.containers.removed, ['run_c_exit'])
            self.assertEqual(lc.report.volumes.removed, ['run_v_exit'])
            self.assertNotIn('run_c_exit', docker.containers)
            self.assertNotIn('run_v_exit', docker.volumes)
        self.assertEqual({s: signal.getsignal(s) for s in dc.STOP_SIGNALS}, before)

    @unittest.skipIf(os.name == 'nt', 'POSIX signals')
    def test_signal_during_record_save_completes_persistence_before_unwinding(self):
        before = {s: signal.getsignal(s) for s in dc.STOP_SIGNALS}
        docker = make_host_docker()
        orig_save = dc.RunLedger.save
        sent = False

        def save_with_sigterm(ledger_self, path):
            nonlocal sent
            if not sent and any(e.id == 'run_c_mid_save' for e in ledger_self.owned['containers']):
                sent = True
                os.kill(os.getpid(), signal.SIGTERM)
            return orig_save(ledger_self, path)

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'save-sig.ledger.json'
            lc = dc.ScopedDockerLifecycle('run-save-sig', ledger_path, docker)
            with patch.object(dc.RunLedger, 'save', autospec=True, side_effect=save_with_sigterm):
                with self.assertRaises(KeyboardInterrupt):
                    with lc:
                        docker.add_container('run_c_mid_save', name='/wap-mid-save', labels=lc.labels())
                        lc.record_container('run_c_mid_save')

            self.assertTrue(sent)
            self.assertEqual(lc.interrupted_signal, signal.SIGTERM)
            # Newly recorded resource was persisted and then cleaned up on unwind.
            self.assertEqual(lc.report.containers.removed, ['run_c_mid_save'])
            self.assertNotIn('run_c_mid_save', docker.containers)
            saved = dc.RunLedger.load(ledger_path)
            self.assertIn('run_c_mid_save', saved.removed['containers'])
        self.assertEqual({s: signal.getsignal(s) for s in dc.STOP_SIGNALS}, before)

    def test_manual_teardown_inside_with_skips_redundant_exit_teardown(self):
        docker = make_host_docker()
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'manual.ledger.json'
            with dc.ScopedDockerLifecycle('run-manual', ledger_path, docker) as lc:
                docker.add_container('run_c1', name='/c1', labels=lc.labels())
                lc.record_container('run_c1')
                manual_report = lc.teardown(dry_run=False)
                calls_after_manual = len(docker.calls)

            # __exit__ skipped redundant teardown and preserved the manual report.
            self.assertIs(lc.report, manual_report)
            self.assertEqual(lc.report.containers.removed, ['run_c1'])
            self.assertEqual(lc.report.containers.already_gone, [])
            self.assertEqual(len(docker.calls), calls_after_manual)

            # Recording a new resource after manual teardown triggers teardown again on __exit__.
            ledger_path2 = Path(tmp) / 'manual2.ledger.json'
            with dc.ScopedDockerLifecycle('run-manual-2', ledger_path2, docker) as lc2:
                docker.add_container('run_c2', name='/c2', labels=lc2.labels())
                lc2.record_container('run_c2')
                lc2.teardown(dry_run=False)
                docker.add_container('run_c3', name='/c3', labels=lc2.labels())
                lc2.record_container('run_c3')

            self.assertEqual(lc2.report.containers.already_gone, ['run_c2'])
            self.assertEqual(lc2.report.containers.removed, ['run_c3'])
            self.assertNotIn('run_c3', docker.containers)

    def test_ledger_save_cleans_up_temp_file_on_base_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'ledger.json'
            ledger = dc.RunLedger(run_id='run-base-exc')
            with patch('os.fsync', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    ledger.save(target)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_retry_and_resume_idempotency(self):
        docker = make_host_docker()
        stopped_sites: list[str] = []
        run_id = 'run-retry-01'

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'retry.ledger.json'
            ledger = dc.RunLedger.create(run_id, docker)
            ledger.record_site('acidwave')
            docker.add_container('run_c1', name='/c1', labels=dc.ownership_labels(run_id, site='acidwave'))
            docker.add_container('run_c2', name='/c2', labels=dc.ownership_labels(run_id, site='acidwave'))
            docker.add_volume('run_v1', labels=dc.ownership_labels(run_id, site='acidwave'))
            ledger.record_container('run_c1', site='acidwave')
            ledger.record_container('run_c2', site='acidwave')
            ledger.record_volume('run_v1', site='acidwave')
            ledger.save(ledger_path)

            # First teardown hits a transient error on run_c2; run_c1 and run_v1 succeed.
            docker.fail_remove_once.add('run_c2')
            first = dc.teardown_from_ledger(ledger_path, run_id, docker, site_stopper=stopped_sites.append)
            self.assertFalse(first.ok)
            self.assertEqual(first.sites.removed, ['acidwave'])
            self.assertEqual(first.containers.removed, ['run_c1'])
            self.assertEqual([e['id'] for e in first.containers.errors], ['run_c2'])
            self.assertEqual(first.volumes.removed, ['run_v1'])

            # Second teardown retries: acidwave, run_c1, run_v1 are already_gone; run_c2 is removed.
            second = dc.teardown_from_ledger(ledger_path, run_id, docker, site_stopper=stopped_sites.append)
            self.assertTrue(second.ok)
            self.assertEqual(stopped_sites, ['acidwave'])  # site_stopper was not called a second time
            self.assertEqual(second.sites.already_gone, ['acidwave'])
            self.assertEqual(second.containers.already_gone, ['run_c1'])
            self.assertEqual(second.containers.removed, ['run_c2'])
            self.assertEqual(second.volumes.already_gone, ['run_v1'])

            # Third teardown performs ZERO mutating calls.
            docker.mutating_calls.clear()
            third = dc.teardown_from_ledger(ledger_path, run_id, docker, site_stopper=stopped_sites.append)
            self.assertTrue(third.ok)
            self.assertEqual(docker.mutating_calls, [])
            self.assertEqual(third.containers.already_gone, ['run_c1', 'run_c2'])
            self.assertEqual(third.volumes.already_gone, ['run_v1'])

    def test_lifecycle_resume_preserves_original_preexisting_and_rejects_other_run(self):
        docker = make_host_docker()
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'resume.ledger.json'
            # Simulate an interrupted run that persisted a container before hard-kill.
            initial = dc.RunLedger.create('run-resume', docker)
            docker.add_container('leaked_c1', name='/leaked', labels=dc.ownership_labels('run-resume'))
            initial.record_container('leaked_c1')
            initial.save(ledger_path)

            # A different run_id must fail closed and refuse to clobber the existing ledger.
            with self.assertRaises(dc.LedgerValidationError):
                with dc.ScopedDockerLifecycle('run-different', ledger_path, docker):
                    pass
            self.assertIn('leaked_c1', docker.containers)

            # Resuming with the same run_id keeps the original preexisting snapshot and cleans leaked_c1.
            with dc.ScopedDockerLifecycle('run-resume', ledger_path, docker) as lc:
                self.assertNotIn('leaked_c1', lc.ledger.preexisting['containers'])
            self.assertEqual(lc.report.containers.removed, ['leaked_c1'])
            self.assertNotIn('leaked_c1', docker.containers)

    def test_midrun_ledger_corruption_fails_closed_on_exit(self):
        docker = make_host_docker()
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'corrupted-midrun.json'
            with dc.ScopedDockerLifecycle('run-midcorrupt', ledger_path, docker) as lc:
                docker.add_container('run_c1', name='/c1', labels=lc.labels())
                lc.record_container('run_c1')
                ledger_path.write_text('{corrupted', encoding='utf-8')

            self.assertTrue(lc.report.fail_closed)
            self.assertEqual(docker.mutating_calls, [])
            self.assertIn('run_c1', docker.containers)

    def test_fail_closed_on_missing_corrupt_invalid_and_mismatched_ledgers(self):
        docker = make_host_docker()
        stopped: list[str] = []

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cases = [
                ('missing', base / 'does-not-exist.json', None, 'run-1'),
                ('corrupt_json', base / 'corrupt.json', '{not valid json', 'run-1'),
                ('non_object', base / 'list.json', '[]', 'run-1'),
                ('wrong_version', base / 'v99.json', json.dumps({'version': 99, 'run_id': 'run-1'}), 'run-1'),
                (
                    'bool_version',
                    base / 'vbool.json',
                    json.dumps({
                        'version': True,
                        'run_id': 'run-1',
                        'created_at': '2026-12-04T00:00:00+00:00',
                        'preexisting': {'containers': [], 'volumes': [], 'networks': []},
                        'started_sites': [],
                        'owned': {'containers': [], 'volumes': [], 'networks': []},
                        'removed': {'containers': [], 'volumes': [], 'networks': []},
                    }),
                    'run-1',
                ),
                (
                    'wildcard_owned_id',
                    base / 'wildcard.json',
                    json.dumps({
                        'version': 1,
                        'run_id': 'run-1',
                        'created_at': '2026-12-04T00:00:00+00:00',
                        'preexisting': {'containers': [], 'volumes': [], 'networks': []},
                        'started_sites': [],
                        'owned': {'containers': [{'id': '*acidwave*', 'site': None}], 'volumes': [], 'networks': []},
                        'removed': {'containers': [], 'volumes': [], 'networks': []},
                    }),
                    'run-1',
                ),
                (
                    'run_id_mismatch',
                    base / 'mismatch.json',
                    json.dumps({
                        'version': 1,
                        'run_id': 'run-actual',
                        'created_at': '2026-12-04T00:00:00+00:00',
                        'preexisting': {'containers': [], 'volumes': [], 'networks': []},
                        'started_sites': ['acidwave'],
                        'owned': {'containers': [], 'volumes': [], 'networks': []},
                        'removed': {'containers': [], 'volumes': [], 'networks': []},
                    }),
                    'run-expected',
                ),
                ('directory_path', base, None, 'run-1'),
            ]
            for name, path, content, expected_run in cases:
                with self.subTest(case=name):
                    if content is not None:
                        path.write_text(content, encoding='utf-8')
                    docker.mutating_calls.clear()
                    stopped.clear()
                    report = dc.teardown_from_ledger(path, expected_run, docker, site_stopper=stopped.append)
                    self.assertTrue(report.fail_closed)
                    self.assertTrue(report.fail_closed_reason)
                    self.assertEqual(docker.mutating_calls, [])
                    self.assertEqual(stopped, [])

    def test_fail_closed_on_ambiguous_or_mismatched_live_ownership(self):
        docker = make_host_docker()
        run_id = 'run-verify-01'

        # Create several resources with bad/ambiguous live metadata alongside one valid resource.
        docker.add_container('c_no_labels', name='/no-labels', labels=None)
        docker.add_container('c_missing_managed', name='/no-managed', labels={dc.RUN_ID_LABEL: run_id})
        docker.add_container('c_wrong_run', name='/wrong-run', labels=dc.ownership_labels('run-other'))
        docker.add_container('c_wrong_site', name='/wrong-site', labels=dc.ownership_labels(run_id, site='metabase'))
        docker.add_container('c_id_mismatch', name='/id-mismatch', labels=dc.ownership_labels(run_id))
        docker.live_id_overrides['c_id_mismatch'] = 'different_live_id'
        docker.add_container('c_ambiguous', name='/ambig', labels=dc.ownership_labels(run_id))
        docker.ambiguous_ids.add('c_ambiguous')
        docker.add_container('c_valid', name='/valid', labels=dc.ownership_labels(run_id, site='acidwave'))

        docker.add_volume('v_no_labels', labels=None)
        docker.add_volume('v_valid', labels=dc.ownership_labels(run_id, site='acidwave'))

        docker.add_network('n_wrong_run', name='n-wrong', labels=dc.ownership_labels('run-other'))
        docker.add_network('n_valid', name='n-valid', labels=dc.ownership_labels(run_id, site='acidwave'))

        ledger = dc.RunLedger(run_id=run_id)
        for cid in ('c_no_labels', 'c_missing_managed', 'c_wrong_run', 'c_id_mismatch', 'c_ambiguous'):
            ledger.record_container(cid)
        ledger.record_container('c_wrong_site', site='acidwave')
        ledger.record_container('c_valid', site='acidwave')
        ledger.record_volume('v_no_labels')
        ledger.record_volume('v_valid', site='acidwave')
        ledger.record_network('n_wrong_run')
        ledger.record_network('n_valid', site='acidwave')

        report = dc.teardown(ledger, docker, expected_run_id=run_id)
        self.assertFalse(report.fail_closed)
        self.assertTrue(report.has_ambiguous)

        # Only strictly verified resources were removed.
        self.assertEqual(report.containers.removed, ['c_valid'])
        self.assertEqual(report.volumes.removed, ['v_valid'])
        self.assertEqual(report.networks.removed, ['n_valid'])

        skipped_c = {item['id'] for item in report.containers.skipped_ambiguous}
        self.assertEqual(
            skipped_c,
            {'c_no_labels', 'c_missing_managed', 'c_wrong_run', 'c_wrong_site', 'c_id_mismatch', 'c_ambiguous'},
        )
        self.assertEqual([item['id'] for item in report.volumes.skipped_ambiguous], ['v_no_labels'])
        self.assertEqual([item['id'] for item in report.networks.skipped_ambiguous], ['n_wrong_run'])

        # Every ambiguous/mismatched resource still exists untouched.
        for cid in skipped_c:
            self.assertIn(cid, docker.containers)
        self.assertIn('v_no_labels', docker.volumes)
        self.assertIn('n_wrong_run', docker.networks)

    def test_preexisting_resource_cannot_be_deleted_even_if_mislabeled_or_collided(self):
        docker = make_host_docker()
        run_id = 'run-collision'
        ledger = dc.RunLedger.create(run_id, docker)

        # Runtime registration rejects preexisting resources immediately.
        with self.assertRaises(ValueError):
            ledger.record_container('pre_c_acidwave_dev')
        with self.assertRaises(ValueError):
            ledger.record_volume('pre_v_unused_data')
        with self.assertRaises(ValueError):
            ledger.record_network('pre_n_operator')

        # Even if a persisted ledger is tampered with AND the preexisting resource carries run labels,
        # teardown MUST still preserve it and never delete it.
        docker.containers['pre_c_acidwave_dev']['labels'] = dc.ownership_labels(run_id)
        docker.volumes['pre_v_unused_data']['labels'] = dc.ownership_labels(run_id)
        docker.networks['pre_n_operator']['labels'] = dc.ownership_labels(run_id)

        raw = ledger.to_dict()
        raw['owned']['containers'].append({'id': 'pre_c_acidwave_dev', 'site': None})
        raw['owned']['volumes'].append({'id': 'pre_v_unused_data', 'site': None})
        raw['owned']['networks'].append({'id': 'pre_n_operator', 'site': None})

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'tampered.json'
            ledger_path.write_text(json.dumps(raw), encoding='utf-8')
            report = dc.teardown_from_ledger(ledger_path, run_id, docker)

        self.assertTrue(report.ok)
        self.assertEqual(docker.mutating_calls, [])
        self.assertIn('pre_c_acidwave_dev', report.containers.preserved_preexisting)
        self.assertIn('pre_v_unused_data', report.volumes.preserved_preexisting)
        self.assertIn('pre_n_operator', report.networks.preserved_preexisting)
        self.assertIn('pre_c_acidwave_dev', docker.containers)
        self.assertIn('pre_v_unused_data', docker.volumes)
        self.assertIn('pre_n_operator', docker.networks)

    def test_dry_run_preview_performs_zero_mutations_and_leaves_ledger_untouched(self):
        docker = make_host_docker()
        run_id = 'run-dry-01'
        stopped: list[str] = []

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'dry.ledger.json'
            ledger = dc.RunLedger.create(run_id, docker)
            ledger.record_site('acidwave')
            ledger.record_site('metabase')
            docker.add_container('run_c1', name='/c1', labels=dc.ownership_labels(run_id, site='acidwave'))
            docker.add_container('run_c_ambig', name='/ambig', labels=None)
            docker.add_volume('run_v1', labels=dc.ownership_labels(run_id, site='acidwave'))
            docker.add_network('run_n1', name='n1', labels=dc.ownership_labels(run_id, site='acidwave'))
            ledger.record_container('run_c1', site='acidwave')
            ledger.record_container('run_c_ambig', site='acidwave')
            ledger.record_container('run_c_already_deleted', site='acidwave')
            ledger.record_volume('run_v1', site='acidwave')
            ledger.record_network('run_n1', site='acidwave')
            ledger.save(ledger_path)
            before_bytes = ledger_path.read_bytes()

            report = dc.preview_teardown(ledger_path, run_id, docker, site_stopper=stopped.append)

            self.assertTrue(report.dry_run)
            self.assertTrue(report.ok)
            self.assertEqual(docker.mutating_calls, [])
            self.assertEqual(stopped, [])
            self.assertEqual(ledger_path.read_bytes(), before_bytes)
            self.assertEqual(report.sites.planned, ['metabase', 'acidwave'])
            self.assertEqual(report.containers.planned, ['run_c1'])
            self.assertEqual(report.containers.already_gone, ['run_c_already_deleted'])
            self.assertEqual([i['id'] for i in report.containers.skipped_ambiguous], ['run_c_ambig'])
            self.assertIn('pre_c_acidwave_dev', report.containers.preserved_preexisting)
            self.assertEqual(report.volumes.planned, ['run_v1'])
            self.assertEqual(report.networks.planned, ['run_n1'])
            self.assertIn('run_c1', docker.containers)
            self.assertIn('run_v1', docker.volumes)
            self.assertIn('run_n1', docker.networks)
            self.assertIn('[DRY-RUN PREVIEW]', report.format_text())


class SubprocessDockerClientTests(unittest.TestCase):
    def test_validate_docker_argv_blocks_prohibited_and_wildcard_commands(self):
        disallowed = [
            ['docker', 'system', 'prune', '-af'],
            ['docker', 'volume', 'prune', '-f'],
            ['docker', 'container', 'prune', '-f'],
            ['docker', 'network', 'prune', '-f'],
            ['docker', 'image', 'prune', '-af'],
            ['docker', 'rmi', 'wap/acidwave:latest'],
            ['docker', 'rmi', '-f', 'wap/acidwave:latest'],
            ['docker', 'image', 'rm', 'wap/acidwave:latest'],
            ['docker', 'rm', '-f', 'abc123'],
            ['docker', 'rm', '-v', 'abc123'],
            ['docker', 'rm', '--all'],
            ['docker', 'rm', '*wap*'],
            ['docker', 'rm', 'acidwave*'],
            ['docker', 'volume', 'rm', '*bench*'],
            ['docker', 'network', 'rm', 'net?1'],
            ['docker', 'ps', '--filter', 'name=acidwave'],
            ['docker', 'rm', 'abc123\n'],
            ['docker', 'stop', '-t', '-1', 'abc123'],
            ['not-docker', 'ps', '-aq', '--no-trunc'],
        ]
        for argv in disallowed:
            with self.subTest(argv=argv):
                with self.assertRaises((dc.UnsafeDockerCommandError, ValueError)):
                    dc.validate_docker_argv(argv)

        # Valid volume names that happen to equal prohibited subcommand words are allowed in the ID position.
        for allowed in (
            ['docker', 'volume', 'inspect', 'image'],
            ['docker', 'volume', 'rm', 'image'],
            ['docker', 'volume', 'inspect', 'system'],
            ['docker', 'volume', 'rm', 'system'],
        ):
            with self.subTest(allowed=allowed):
                dc.validate_docker_argv(allowed)

    def test_subprocess_client_exact_commands_and_error_handling(self):
        seen: list[list[str]] = []
        responses: dict[tuple[str, ...], subprocess.CompletedProcess[str]] = {
            ('docker', 'ps', '-aq', '--no-trunc'): subprocess.CompletedProcess([], 0, 'c1\nc2\n', ''),
            ('docker', 'volume', 'ls', '-q'): subprocess.CompletedProcess([], 0, 'v1\n', ''),
            ('docker', 'network', 'ls', '-q', '--no-trunc'): subprocess.CompletedProcess([], 0, 'n1\n', ''),
            ('docker', 'inspect', '--type=container', 'c1'): subprocess.CompletedProcess(
                [],
                0,
                json.dumps([{'Id': 'c1', 'Name': '/c1', 'Config': {'Labels': {'k': 'v'}}, 'State': {'Running': True}}]),
                '',
            ),
            ('docker', 'volume', 'inspect', 'v1'): subprocess.CompletedProcess(
                [],
                0,
                json.dumps([{'Name': 'v1', 'Labels': None}]),
                '',
            ),
            ('docker', 'network', 'inspect', 'n1'): subprocess.CompletedProcess(
                [],
                0,
                json.dumps([{'Id': 'n1', 'Name': 'net1', 'Labels': {'a': 'b'}}]),
                '',
            ),
            ('docker', 'stop', '-t', '10', 'c1'): subprocess.CompletedProcess([], 0, 'c1\n', ''),
            ('docker', 'rm', 'c1'): subprocess.CompletedProcess([], 0, 'c1\n', ''),
            ('docker', 'volume', 'rm', 'v1'): subprocess.CompletedProcess([], 0, 'v1\n', ''),
            ('docker', 'network', 'rm', 'n1'): subprocess.CompletedProcess([], 0, 'n1\n', ''),
            ('docker', 'inspect', '--type=container', 'missing'): subprocess.CompletedProcess(
                [], 1, '', 'Error response from daemon: No such container: missing'
            ),
            ('docker', 'network', 'inspect', 'missing_net'): subprocess.CompletedProcess(
                [], 1, '', 'Error response from daemon: network missing_net not found'
            ),
            ('docker', 'network', 'rm', 'missing_net'): subprocess.CompletedProcess(
                [], 1, '', 'Error response from daemon: network missing_net not found'
            ),
            ('docker', 'inspect', '--type=container', 'cmd_err'): subprocess.CompletedProcess(
                [], 127, '', 'docker: command not found SECRET_TOKEN_12345'
            ),
            ('docker', 'inspect', '--type=container', 'multi'): subprocess.CompletedProcess(
                [], 0, json.dumps([{'Id': 'a'}, {'Id': 'b'}]), ''
            ),
        }

        def fake_runner(argv, **kwargs):
            self.assertIs(kwargs.get('shell'), False)
            seen.append(list(argv))
            return responses[tuple(argv)]

        client = dc.SubprocessDockerClient(runner=fake_runner)
        self.assertEqual(client.list_container_ids(), ['c1', 'c2'])
        self.assertEqual(client.list_volume_names(), ['v1'])
        self.assertEqual(client.list_network_ids(), ['n1'])

        c_info = client.inspect_container('c1')
        self.assertEqual((c_info.kind, c_info.resource_id, c_info.labels, c_info.running), ('container', 'c1', {'k': 'v'}, True))
        v_info = client.inspect_volume('v1')
        self.assertEqual((v_info.kind, v_info.resource_id, v_info.labels), ('volume', 'v1', None))
        n_info = client.inspect_network('n1')
        self.assertEqual((n_info.kind, n_info.resource_id, n_info.labels), ('network', 'n1', {'a': 'b'}))

        client.stop_container('c1')
        client.remove_container('c1')
        client.remove_volume('v1')
        client.remove_network('n1')

        with self.assertRaises(dc.DockerNotFoundError):
            client.inspect_container('missing')
        with self.assertRaises(dc.DockerNotFoundError):
            client.inspect_network('missing_net')
        with self.assertRaises(dc.DockerNotFoundError):
            client.remove_network('missing_net')
        # "command not found" must NOT be classified as DockerNotFoundError and must not leak stderr secrets.
        with self.assertRaises(dc.DockerError) as err_ctx:
            client.inspect_container('cmd_err')
        self.assertNotIsInstance(err_ctx.exception, dc.DockerNotFoundError)
        self.assertNotIn('SECRET_TOKEN_12345', str(err_ctx.exception))

        with self.assertRaises(dc.DockerAmbiguousError):
            client.inspect_container('multi')

    def test_build_site_stopper_safety_and_secret_redaction(self):
        with self.assertRaises(dc.UnsafeDockerCommandError):
            dc.build_site_stopper('docker system prune -af')
        with self.assertRaises(dc.UnsafeDockerCommandError):
            dc.build_site_stopper('docker rmi {site}')

        invoked: list[list[str]] = []

        def ok_runner(argv, **kwargs):
            self.assertIs(kwargs.get('shell'), False)
            invoked.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, 'ok', '')

        stopper = dc.build_site_stopper('uv run webarena-pro env stop {site}', runner=ok_runner)
        stopper('acidwave')
        self.assertEqual(invoked, [['uv', 'run', 'webarena-pro', 'env', 'stop', 'acidwave']])

        def fail_runner(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 1, 'Bearer TOP_SECRET_OUT', 'password=TOP_SECRET_ERR')

        failing = dc.build_site_stopper('stop-site', runner=fail_runner)
        with self.assertRaises(dc.DockerCleanupError) as ctx:
            failing('acidwave')
        self.assertNotIn('TOP_SECRET_OUT', str(ctx.exception))
        self.assertNotIn('TOP_SECRET_ERR', str(ctx.exception))


class DockerTeardownCLITests(unittest.TestCase):
    def _write_sample_ledger(self, folder: Path, docker: FakeDockerClient, run_id: str) -> Path:
        ledger_path = folder / 'ledger.json'
        ledger = dc.RunLedger.create(run_id, docker)
        ledger.record_site('acidwave')
        docker.add_container('run_c1', name='/wap-c1', labels=dc.ownership_labels(run_id, site='acidwave'))
        docker.add_volume('run_v1', labels=dc.ownership_labels(run_id, site='acidwave'))
        docker.add_network('run_n1', name='wap-n1', labels=dc.ownership_labels(run_id, site='acidwave'))
        ledger.record_container('run_c1', site='acidwave')
        ledger.record_volume('run_v1', site='acidwave')
        ledger.record_network('run_n1', site='acidwave')
        ledger.save(ledger_path)
        return ledger_path

    def test_cli_dry_run_json_and_text_zero_mutations(self):
        docker = make_host_docker()
        run_id = 'run-cli-01'
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = self._write_sample_ledger(Path(tmp), docker, run_id)

            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(
                    ['--ledger', str(ledger_path), '--run-id', run_id, '--dry-run', '--json'],
                    client=docker,
                )
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertTrue(payload['dry_run'])
            self.assertFalse(payload['fail_closed'])
            self.assertEqual(payload['sites']['planned'], ['acidwave'])
            self.assertEqual(payload['containers']['planned'], ['run_c1'])
            self.assertEqual(payload['volumes']['planned'], ['run_v1'])
            self.assertEqual(payload['networks']['planned'], ['run_n1'])
            self.assertEqual(docker.mutating_calls, [])

            text_out = io.StringIO()
            with redirect_stdout(text_out):
                code = cli.main(
                    ['--ledger', str(ledger_path), '--run-id', run_id, '--dry-run'],
                    client=docker,
                )
            self.assertEqual(code, 0)
            self.assertIn('[DRY-RUN PREVIEW]', text_out.getvalue())
            self.assertEqual(docker.mutating_calls, [])

    def test_cli_live_execution_and_site_stop_cmd(self):
        docker = make_host_docker()
        run_id = 'run-cli-live'
        stopped: list[str] = []

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = self._write_sample_ledger(Path(tmp), docker, run_id)
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(
                    ['--ledger', str(ledger_path), '--run-id', run_id, '--json'],
                    client=docker,
                    site_stopper=stopped.append,
                )
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(stopped, ['acidwave'])
            self.assertEqual(payload['sites']['removed'], ['acidwave'])
            self.assertEqual(payload['containers']['removed'], ['run_c1'])
            self.assertEqual(payload['volumes']['removed'], ['run_v1'])
            self.assertEqual(payload['networks']['removed'], ['run_n1'])
            self.assertIn('pre_c_acidwave_dev', docker.containers)
            self.assertIn('other_run_c1', docker.containers)

    def test_cli_subprocess_fail_closed_and_secret_redaction(self):
        script = ROOT / 'scripts/docker_teardown.py'
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ledger_path = base / 'ledger.json'
            dc.RunLedger(run_id='run-actual', started_sites=['acidwave']).save(ledger_path)

            # Mismatched --run-id -> exit 2, fail_closed=True.
            proc = subprocess.run(
                [sys.executable, str(script), '--ledger', str(ledger_path), '--run-id', 'run-wrong', '--json'],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload['fail_closed'])
            self.assertIn('run_id mismatch', payload['fail_closed_reason'])

            # Missing ledger -> exit 2, fail_closed=True.
            missing_proc = subprocess.run(
                [sys.executable, str(script), '--ledger', str(base / 'missing.json'), '--run-id', 'run-actual', '--json'],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(missing_proc.returncode, 2)
            self.assertTrue(json.loads(missing_proc.stdout)['fail_closed'])

            # Unsafe --site-stop-cmd -> exit 2, fail_closed=True.
            unsafe_proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    '--ledger',
                    str(ledger_path),
                    '--run-id',
                    'run-actual',
                    '--site-stop-cmd',
                    'docker system prune -af',
                    '--json',
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(unsafe_proc.returncode, 2)
            self.assertTrue(json.loads(unsafe_proc.stdout)['fail_closed'])

            # Failing --site-stop-cmd that prints a secret to stderr must exit 1 and NOT leak the secret.
            leak_script = base / 'fail_stop.py'
            leak_script.write_text(
                'import sys\nsys.stderr.write("Authorization: Bearer SUPER_SECRET_XYZ\\n")\nsys.exit(3)\n',
                encoding='utf-8',
            )
            err_proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    '--ledger',
                    str(ledger_path),
                    '--run-id',
                    'run-actual',
                    '--site-stop-cmd',
                    f'{sys.executable} {leak_script} {{site}}',
                    '--json',
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(err_proc.returncode, 1)
            self.assertNotIn('SUPER_SECRET_XYZ', err_proc.stdout)
            self.assertNotIn('SUPER_SECRET_XYZ', err_proc.stderr)
            err_payload = json.loads(err_proc.stdout)
            self.assertFalse(err_payload['fail_closed'])
            self.assertEqual(err_payload['sites']['errors'][0]['id'], 'acidwave')


if __name__ == '__main__':
    unittest.main()
