"""Read-only local preflight for an already started WAP PHP site (#232)."""
import argparse
import http.client
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

SITES = {'firefly': (4801, '/healthcheck', 'ok'), 'nextcloud': (3101, '/login', 'password')}
SIGNATURES = {
    'mount_failure': r'mounts? denied|invalid mount config|error mounting|bind source path does not exist',
    'storage_insufficient': r'no space left on device|enospc|disk quota exceeded',
    'binary_incompatibility': r'exec format error|cannot execute binary file|rosetta error|no_glibc',
    'process_crash': r'segmentation fault|sigsegv|signal 11\b|exit (code |status )?139\b|core dumped',
    'office_failed': r'office startup failed',
    'slow_startup': r'timed out waiting|still starting|wait timeout',
}


def classify_failure(text):
    return [name for name, pattern in SIGNATURES.items() if re.search(pattern, text, re.I)]


def command(*args):
    try:
        proc = subprocess.run(args, capture_output=True, text=True, errors='replace', timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode == 0:
        return proc.stdout.strip() + (proc.stderr if args[:2] == ('docker', 'logs') else '')
    return None


def arch(name):
    return {'x86_64': 'amd64', 'amd64': 'amd64', 'arm64': 'arm64', 'aarch64': 'arm64'}.get(name, 'unknown')


def probe(port, path, sentinel):
    # Never follow redirects or use a host proxy. A passing login page alone is insufficient.
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        conn.request('GET', path)
        response = conn.getresponse()
        body = response.read(1024 * 1024).decode(errors='replace').strip()
        matches = sentinel in body.lower() if path == '/login' else body.lower() == sentinel
        if response.status == 200 and matches:
            return []
        return classify_failure(body) or ['slow_startup' if response.status == 503 else 'readiness_failed']
    except TimeoutError:
        return ['slow_startup']
    except (OSError, http.client.HTTPException):
        return ['unreachable']
    finally:
        conn.close()


def preflight(site, experiment, mount_dir, colima=False, min_gib=2):
    host = arch(platform.machine())
    daemon = arch(command('docker', 'info', '--format', '{{.Architecture}}'))
    image = 'webarenapro/' + site + ':latest'
    image_arch = arch(command('docker', 'image', 'inspect', '--format', '{{.Architecture}}', image))
    issues = []
    if 'unknown' in (host, daemon, image_arch):
        issues.append('unknown_architecture_or_image')
    mount = str(mount_dir.resolve())
    visible = mount_dir.is_dir() and os.access(mount_dir, os.W_OK | os.X_OK)
    if colima:
        # Colima may pass arguments to a remote shell; reject paths with shell syntax.
        visible = visible and bool(re.fullmatch(r'/[a-zA-Z0-9_./-]+', mount)) and command(
            'colima', 'ssh', '--', 'test', '-d', mount) == ''
        if mount_dir.is_dir() and visible:
            # Check a unique path, not a directory that might also exist independently in the VM.
            with tempfile.NamedTemporaryFile(dir=mount_dir) as marker:
                visible = command('colima', 'ssh', '--', 'test', '-f', str(Path(marker.name).resolve())) == ''
        disk = command('colima', 'ssh', '--', 'df', '-Pk', '/var/lib/docker')
        try:
            docker_free = int(disk.splitlines()[-1].split()[3]) * 1024
        except (AttributeError, IndexError, ValueError):
            docker_free = None
    else:
        root = command('docker', 'info', '--format', '{{.DockerRootDir}}')
        docker_free = shutil.disk_usage(root).free if root and Path(root).is_dir() else None
        if platform.system() != 'Linux':
            issues.append('unsupported_runtime')
    if not visible:
        issues.append('mount_unverified')
    host_free = shutil.disk_usage(mount_dir).free if mount_dir.is_dir() else None
    if not all(n is not None and n >= min_gib * 2**30 for n in (host_free, docker_free)):
        issues.append('storage_insufficient_or_unknown')

    port, path, sentinel = SITES[site]
    # Require both WAP labels and the exact experiment name before reading logs or probing HTTP.
    ids = command('docker', 'ps', '-aq', '--no-trunc', '--filter', f'name=^/{site}--{experiment}$',
                  '--filter', f'label=webarena-pro-core.exp-hash={experiment}',
                  '--filter', f'label=webarena-pro-core.site={site}')
    if not ids or not re.fullmatch('[0-9a-f]{64}', ids):
        issues.append('site_container_missing_or_ambiguous')
    else:
        logs = command('docker', 'logs', '--tail', '100', ids)
        issues.extend(classify_failure(logs or ''))
        state = command('docker', 'inspect', '--format', '{{.State.Status}} {{.State.ExitCode}} {{.Image}}', ids)
        pin = command('docker', 'image', 'inspect', '--format', '{{.Id}}', image)
        bindings = command('docker', 'port', ids)
        if state and ' 139 ' in state:
            issues.append('process_crash')
        elif not pin or state != f'running 0 {pin}':
            issues.append('site_not_running_or_image_mismatch')
        elif not re.search(rf' -> (?:127\.0\.0\.1|0\.0\.0\.0):{port}$', bindings or '', re.M):
            issues.append('unexpected_site_port')
        else:
            issues.extend(probe(port, path, sentinel))
            if site == 'nextcloud':
                issues.extend(probe(port, '/webarena-office-health.php', 'office-ready'))
    return {'site': site, 'host_arch': host, 'daemon_arch': daemon, 'image_arch': image_arch,
            'architecture_mismatch': len({host, daemon, image_arch}) > 1,
            'host_free_bytes': host_free, 'docker_free_bytes': docker_free,
            'issues': sorted(set(issues)), 'preflight_ok': not issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site', choices=SITES)
    parser.add_argument('--experiment', required=True, help='WP_EXP_HASH of this benchmark')
    parser.add_argument('--colima', action='store_true', help='Local default Colima VM')
    parser.add_argument('--mount-dir', type=Path, default=Path(tempfile.gettempdir()))
    parser.add_argument('--min-free-gib', type=int, default=2)
    args = parser.parse_args()
    if not re.fullmatch('[a-zA-Z0-9_-]+', args.experiment) or args.min_free_gib <= 0:
        parser.error('invalid experiment ID or minimum free space')
    try:
        result = preflight(args.site, args.experiment, args.mount_dir, args.colima, args.min_free_gib)
    except (OSError, RuntimeError):
        result = {'preflight_ok': False, 'issues': ['environment_unavailable']}
    print(json.dumps(result))
    return 0 if result['preflight_ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
