#!/usr/bin/env python3
"""Opt-in live Docker/Colima smoke test for ScopedDockerLifecycle (#218).

Safely exercises the REAL `SubprocessDockerClient` and `ScopedDockerLifecycle` against a local
Docker daemon using ONLY an already-cached tiny image (`alpine:latest` by default).

Safety guarantees:
- Never pulls images unless `--allow-pull` is explicitly passed.
- Never removes any Docker image (verifies the chosen image ID is identical before and after).
- Never runs global prune (`system/volume/container/network/image prune`) or wildcard matching.
- Never touches any pre-existing container, volume, network, or Kitsune bridge process.
- Tracks ONLY the exact fixture IDs created by this script and removes ONLY those exact IDs in
  `finally:`.

Usage:
    python3 scripts/smoke_docker_teardown.py [--image alpine:latest] [--allow-pull] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from framework import docker_cleanup as dc  # noqa: E402

DEFAULT_IMAGE = 'alpine:latest'
_CONTAINER_CMD = ['sh', '-c', 'trap "exit 0" TERM INT; while true; do sleep 1; done']


def _docker_raw(argv: Sequence[str], *, timeout: float = 30.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ['docker', *argv],
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _docker_server_version() -> str:
    proc = _docker_raw(['version', '--format', '{{.Server.Version}}'])
    if proc.returncode != 0:
        raise RuntimeError(f'Docker daemon is not reachable (exit {proc.returncode}): {proc.stderr.strip()}')
    return proc.stdout.strip()


def _inspect_image_id(image: str) -> str | None:
    proc = _docker_raw(['image', 'inspect', '--format', '{{.Id}}', image])
    if proc.returncode != 0:
        return None
    img_id = proc.stdout.strip()
    return img_id or None


def _create_container(name: str, image: str, label_args: Sequence[str] = ()) -> str:
    proc = _docker_raw(['run', '-d', '--name', name, *label_args, image, *_CONTAINER_CMD])
    if proc.returncode != 0:
        raise RuntimeError(f'failed to create smoke container {name}: {proc.stderr.strip()}')
    cid = proc.stdout.strip()
    return dc.validate_identifier(cid, 'container_id')


def _create_volume(name: str, label_args: Sequence[str] = ()) -> str:
    proc = _docker_raw(['volume', 'create', *label_args, name])
    if proc.returncode != 0:
        raise RuntimeError(f'failed to create smoke volume {name}: {proc.stderr.strip()}')
    vname = proc.stdout.strip()
    return dc.validate_identifier(vname, 'volume_name')


def _create_network(name: str, label_args: Sequence[str] = ()) -> str:
    proc = _docker_raw(['network', 'create', *label_args, name])
    if proc.returncode != 0:
        raise RuntimeError(f'failed to create smoke network {name}: {proc.stderr.strip()}')
    nid = proc.stdout.strip()
    return dc.validate_identifier(nid, 'network_id')


def _exists_container(client: dc.SubprocessDockerClient, cid: str) -> bool:
    try:
        client.inspect_container(cid)
        return True
    except dc.DockerNotFoundError:
        return False


def _exists_volume(client: dc.SubprocessDockerClient, vname: str) -> bool:
    try:
        client.inspect_volume(vname)
        return True
    except dc.DockerNotFoundError:
        return False


def _exists_network(client: dc.SubprocessDockerClient, nid: str) -> bool:
    try:
        client.inspect_network(nid)
        return True
    except dc.DockerNotFoundError:
        return False


def _cleanup_exact_ids(
    client: dc.SubprocessDockerClient,
    *,
    containers: Sequence[str],
    volumes: Sequence[str],
    networks: Sequence[str],
) -> list[str]:
    """Remove ONLY the exact fixture IDs created by this smoke script (idempotent)."""
    errors: list[str] = []
    for cid in containers:
        if not cid:
            continue
        try:
            info = client.inspect_container(cid)
            if info.running is not False:
                client.stop_container(cid, timeout=2)
            client.remove_container(cid)
        except dc.DockerNotFoundError:
            pass
        except dc.DockerError as exc:
            errors.append(f'container {cid}: {exc}')
    for vname in volumes:
        if not vname:
            continue
        try:
            client.remove_volume(vname)
        except dc.DockerNotFoundError:
            pass
        except dc.DockerError as exc:
            errors.append(f'volume {vname}: {exc}')
    for nid in networks:
        if not nid:
            continue
        try:
            client.remove_network(nid)
        except dc.DockerNotFoundError:
            pass
        except dc.DockerError as exc:
            errors.append(f'network {nid}: {exc}')
    return errors


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}-', suffix='.tmp', dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(json.dumps(payload))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _run_sigterm_child(
    *,
    run_id: str,
    ledger_path: Path,
    ready_file: Path,
    image: str,
    nonce: str,
) -> int:
    """Internal child mode: create owned fixtures under ScopedDockerLifecycle, then await SIGTERM."""
    client = dc.SubprocessDockerClient()
    stopped_sites: list[str] = []
    label_args = dc.docker_label_args(run_id, site='acidwave')
    try:
        with dc.ScopedDockerLifecycle(
            run_id,
            ledger_path,
            client,
            site_stopper=stopped_sites.append,
            install_signal_handlers=True,
            stop_timeout=2,
        ) as lifecycle:
            lifecycle.record_site('acidwave')
            cid = _create_container(f'wap-acidwave-smoke-sigterm-{nonce}', image, label_args)
            lifecycle.record_container(cid, site='acidwave')
            vname = _create_volume(f'wap-smoke-sigterm-vol-{nonce}', label_args)
            lifecycle.record_volume(vname, site='acidwave')
            nid = _create_network(f'wap-smoke-sigterm-net-{nonce}', label_args)
            lifecycle.record_network(nid, site='acidwave')

            ready_payload = {
                'run_id': run_id,
                'container_id': cid,
                'volume_name': vname,
                'network_id': nid,
            }
            _atomic_write_json(ready_file, ready_payload)
            # Wait for parent to send SIGTERM (bounded so an orphaned child never hangs forever).
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                time.sleep(0.05)
        return 1
    except KeyboardInterrupt:
        return 130


def run_smoke_test(*, image: str = DEFAULT_IMAGE, allow_pull: bool = False) -> dict[str, Any]:
    started = time.monotonic()
    server_version = _docker_server_version()
    image_id_before = _inspect_image_id(image)
    if image_id_before is None:
        if not allow_pull:
            raise RuntimeError(
                f'local image {image!r} is not cached; refusing to pull without --allow-pull'
            )
        pull = _docker_raw(['pull', image], timeout=120.0)
        if pull.returncode != 0:
            raise RuntimeError(f'failed to pull {image!r}: {pull.stderr.strip()}')
        image_id_before = _inspect_image_id(image)
        if image_id_before is None:
            raise RuntimeError(f'image {image!r} still unavailable after pull')

    client = dc.SubprocessDockerClient()
    nonce = secrets.token_hex(6)
    run_id = f'smoke-teardown-{nonce}'
    sig_run_id = f'smoke-sigterm-{nonce}'

    # Track ONLY the exact IDs created by this smoke script for guaranteed clean teardown.
    created_containers: list[str] = []
    created_volumes: list[str] = []
    created_networks: list[str] = []

    scenarios: dict[str, dict[str, Any]] = {}
    ok = False
    cleanup_errors: list[str] = []

    try:
        with tempfile.TemporaryDirectory(prefix='kitsune-smoke-docker-') as tmp:
            tmp_path = Path(tmp)
            ledger_path = tmp_path / 'smoke-ledger.json'

            # 1. Create unrelated fixtures BEFORE ledger creation (no kitsune-benchmark labels).
            unrelated_cid = _create_container(f'wap-acidwave-smoke-unrelated-{nonce}', image)
            created_containers.append(unrelated_cid)
            unrelated_vol = _create_volume(f'wap-smoke-unrelated-vol-{nonce}')
            created_volumes.append(unrelated_vol)

            # 2. Capture preexisting snapshot in RunLedger, then create 3 run-owned fixtures.
            ledger = dc.RunLedger.create(run_id, client)
            assert unrelated_cid in ledger.preexisting['containers']
            assert unrelated_vol in ledger.preexisting['volumes']

            owned_labels = dc.docker_label_args(run_id, site='acidwave')
            owned_cid = _create_container(f'wap-acidwave-smoke-owned-{nonce}', image, owned_labels)
            created_containers.append(owned_cid)
            owned_vol = _create_volume(f'wap-smoke-owned-vol-{nonce}', owned_labels)
            created_volumes.append(owned_vol)
            owned_nid = _create_network(f'wap-smoke-owned-net-{nonce}', owned_labels)
            created_networks.append(owned_nid)

            ledger.record_site('acidwave')
            ledger.record_container(owned_cid, site='acidwave')
            ledger.record_volume(owned_vol, site='acidwave')
            ledger.record_network(owned_nid, site='acidwave')
            ledger.save(ledger_path)

            # Scenario A: --dry-run preview (zero mutations, all 5 fixtures intact).
            t0 = time.monotonic()
            dry_report = dc.preview_teardown(ledger_path, run_id, client)
            assert dry_report.dry_run and dry_report.ok and not dry_report.fail_closed
            assert dry_report.sites.planned == ['acidwave']
            assert dry_report.containers.planned == [owned_cid]
            assert dry_report.volumes.planned == [owned_vol]
            assert dry_report.networks.planned == [owned_nid]
            assert unrelated_cid in dry_report.containers.preserved_preexisting
            assert unrelated_vol in dry_report.volumes.preserved_preexisting
            assert _exists_container(client, unrelated_cid)
            assert _exists_volume(client, unrelated_vol)
            assert _exists_container(client, owned_cid)
            assert _exists_volume(client, owned_vol)
            assert _exists_network(client, owned_nid)
            assert _inspect_image_id(image) == image_id_before
            scenarios['dry_run_preview'] = {
                'passed': True,
                'seconds': round(time.monotonic() - t0, 3),
                'planned': {
                    'sites': dry_report.sites.planned,
                    'containers': len(dry_report.containers.planned),
                    'volumes': len(dry_report.volumes.planned),
                    'networks': len(dry_report.networks.planned),
                },
            }

            # Scenario B: Normal teardown via ScopedDockerLifecycle.
            t0 = time.monotonic()
            stopped_sites: list[str] = []
            with dc.ScopedDockerLifecycle(
                run_id,
                ledger_path,
                client,
                site_stopper=stopped_sites.append,
                install_signal_handlers=False,
                stop_timeout=2,
            ) as lifecycle:
                pass
            normal_report = lifecycle.report
            assert normal_report is not None and normal_report.ok and not normal_report.fail_closed
            assert stopped_sites == ['acidwave']
            assert normal_report.sites.removed == ['acidwave']
            assert normal_report.containers.removed == [owned_cid]
            assert normal_report.volumes.removed == [owned_vol]
            assert normal_report.networks.removed == [owned_nid]
            # Verify owned are gone, unrelated + shared image are 100% intact.
            assert not _exists_container(client, owned_cid)
            assert not _exists_volume(client, owned_vol)
            assert not _exists_network(client, owned_nid)
            assert _exists_container(client, unrelated_cid)
            assert _exists_volume(client, unrelated_vol)
            assert _inspect_image_id(image) == image_id_before
            scenarios['normal_teardown'] = {
                'passed': True,
                'seconds': round(time.monotonic() - t0, 3),
                'removed': {
                    'sites': normal_report.sites.removed,
                    'containers': len(normal_report.containers.removed),
                    'volumes': len(normal_report.volumes.removed),
                    'networks': len(normal_report.networks.removed),
                },
                'unrelated_preserved': True,
                'image_preserved': True,
            }

            # Scenario C: Retry/resume idempotency from the same ledger.
            t0 = time.monotonic()
            retry_report = dc.teardown_from_ledger(
                ledger_path,
                run_id,
                client,
                site_stopper=stopped_sites.append,
                stop_timeout=2,
            )
            assert retry_report.ok and not retry_report.fail_closed and not retry_report.has_errors
            assert stopped_sites == ['acidwave']  # not called a second time
            assert retry_report.sites.already_gone == ['acidwave']
            assert retry_report.containers.already_gone == [owned_cid]
            assert retry_report.volumes.already_gone == [owned_vol]
            assert retry_report.networks.already_gone == [owned_nid]
            assert retry_report.containers.removed == []
            assert retry_report.volumes.removed == []
            assert retry_report.networks.removed == []
            assert _exists_container(client, unrelated_cid)
            assert _exists_volume(client, unrelated_vol)
            assert _inspect_image_id(image) == image_id_before
            scenarios['retry_idempotency'] = {
                'passed': True,
                'seconds': round(time.monotonic() - t0, 3),
                'already_gone': {
                    'sites': retry_report.sites.already_gone,
                    'containers': len(retry_report.containers.already_gone),
                    'volumes': len(retry_report.volumes.already_gone),
                    'networks': len(retry_report.networks.already_gone),
                },
                'unrelated_preserved': True,
            }

            # Scenario D: SIGTERM interruption in a child process using ScopedDockerLifecycle.
            t0 = time.monotonic()
            sig_ledger_path = tmp_path / 'sigterm-ledger.json'
            ready_file = tmp_path / 'sigterm-ready.json'
            child = subprocess.Popen(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    '--_sigterm-child',
                    '--image',
                    image,
                    '--_run-id',
                    sig_run_id,
                    '--_ledger',
                    str(sig_ledger_path),
                    '--_ready-file',
                    str(ready_file),
                    '--_nonce',
                    nonce,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            sig_info: dict[str, str] | None = None
            try:
                deadline = time.monotonic() + 20.0
                while not ready_file.is_file():
                    if child.poll() is not None:
                        _, err = child.communicate(timeout=5)
                        raise RuntimeError(f'SIGTERM child exited early ({child.returncode}): {err.strip()}')
                    if time.monotonic() > deadline:
                        raise RuntimeError('SIGTERM child timed out waiting for fixture readiness')
                    time.sleep(0.05)
                sig_info = json.loads(ready_file.read_text(encoding='utf-8'))
                created_containers.append(sig_info['container_id'])
                created_volumes.append(sig_info['volume_name'])
                created_networks.append(sig_info['network_id'])

                # Verify child fixtures exist before sending SIGTERM.
                assert _exists_container(client, sig_info['container_id'])
                assert _exists_volume(client, sig_info['volume_name'])
                assert _exists_network(client, sig_info['network_id'])

                child.send_signal(signal.SIGTERM)
                _, err = child.communicate(timeout=20)
                if child.returncode != 130:
                    raise RuntimeError(f'expected child exit code 130 on SIGTERM, got {child.returncode}: {err.strip()}')
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)
                if sig_info is None and sig_ledger_path.is_file():
                    dc.teardown_from_ledger(sig_ledger_path, sig_run_id, client, stop_timeout=2)

            assert sig_info is not None
            assert not _exists_container(client, sig_info['container_id'])
            assert not _exists_volume(client, sig_info['volume_name'])
            assert not _exists_network(client, sig_info['network_id'])
            assert _exists_container(client, unrelated_cid)
            assert _exists_volume(client, unrelated_vol)
            assert _inspect_image_id(image) == image_id_before
            scenarios['sigterm_teardown'] = {
                'passed': True,
                'seconds': round(time.monotonic() - t0, 3),
                'child_exit_code': 130,
                'owned_cleaned_up': True,
                'unrelated_preserved': True,
                'image_preserved': True,
            }
            ok = True
    finally:
        cleanup_errors = _cleanup_exact_ids(
            client,
            containers=created_containers,
            volumes=created_volumes,
            networks=created_networks,
        )

    # Post-cleanup verification: zero leaked fixtures from this smoke script, shared image intact.
    leaked_containers = [cid for cid in created_containers if _exists_container(client, cid)]
    leaked_volumes = [v for v in created_volumes if _exists_volume(client, v)]
    leaked_networks = [nid for nid in created_networks if _exists_network(client, nid)]
    image_id_after = _inspect_image_id(image)
    zero_leaks = not (leaked_containers or leaked_volumes or leaked_networks) and not cleanup_errors
    image_intact = image_id_after == image_id_before

    return {
        'ok': bool(ok and zero_leaks and image_intact),
        'docker_server_version': server_version,
        'image': image,
        'image_id': image_id_before,
        'image_intact': image_intact,
        'run_id': run_id,
        'sigterm_run_id': sig_run_id,
        'total_seconds': round(time.monotonic() - started, 3),
        'scenarios': scenarios,
        'post_cleanup': {
            'zero_leaks': zero_leaks,
            'leaked_containers': leaked_containers,
            'leaked_volumes': leaked_volumes,
            'leaked_networks': leaked_networks,
            'cleanup_errors': cleanup_errors,
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Run a safe live Docker/Colima smoke test for ScopedDockerLifecycle.'
    )
    parser.add_argument(
        '--image',
        default=DEFAULT_IMAGE,
        help=f'Already-cached local image to use for temporary smoke containers (default: {DEFAULT_IMAGE}).',
    )
    parser.add_argument(
        '--allow-pull',
        action='store_true',
        help='Allow pulling --image if it is not already cached locally (off by default).',
    )
    parser.add_argument(
        '--json',
        dest='as_json',
        action='store_true',
        help='Emit machine-readable JSON summary.',
    )
    # Internal flags used only for the SIGTERM child process scenario.
    parser.add_argument('--_sigterm-child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--_run-id', default=None, help=argparse.SUPPRESS)
    parser.add_argument('--_ledger', type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument('--_ready-file', type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument('--_nonce', default=None, help=argparse.SUPPRESS)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args._sigterm_child:
        if not (args._run_id and args._ledger and args._ready_file and args._nonce):
            return 2
        return _run_sigterm_child(
            run_id=args._run_id,
            ledger_path=args._ledger,
            ready_file=args._ready_file,
            image=args.image,
            nonce=args._nonce,
        )

    try:
        summary = run_smoke_test(image=args.image, allow_pull=args.allow_pull)
    except Exception as exc:
        if args.as_json:
            print(json.dumps({'ok': False, 'error': str(exc)}, indent=2))
        else:
            print(f'SMOKE TEST FAILED: {exc}', file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f'Docker {summary["docker_server_version"]} | image={summary["image"]} '
            f'({summary["image_id"][:19]}) | ok={summary["ok"]} | {summary["total_seconds"]}s'
        )
        for name, info in summary['scenarios'].items():
            print(f'  {name}: passed={info["passed"]} ({info["seconds"]}s)')
        print(f'  post_cleanup: zero_leaks={summary["post_cleanup"]["zero_leaks"]} image_intact={summary["image_intact"]}')
    return 0 if summary['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
