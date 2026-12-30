"""Read-only local preflight for an already started WAP PHP site (#232, #245)."""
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
import xml.etree.ElementTree as ET

SITES = {'firefly': (4801, '/healthcheck', 'ok'), 'nextcloud': (3101, '/login', 'password')}
SIGNATURES = {
    'mount_failure': r'mounts? denied|invalid mount config|error mounting|bind source path does not exist',
    'storage_insufficient': r'no space left on device|enospc|disk quota exceeded',
    'binary_incompatibility': r'exec format error|cannot execute binary file|rosetta error|no_glibc',
    'process_crash': r'segmentation fault|sigsegv|signal 11\b|exit (code |status )?139\b|core dumped',
    'office_failed': r'office startup failed',
    'slow_startup': r'timed out waiting|still starting|wait timeout',
}
BINARY_FAILURE = r'exec format error|cannot execute|rosetta error|segmentation fault|sigsegv|signal 11\b|core dumped|exit (?:code |status )?(?:126|127|139)\b|killed'
STAGE_FAILURE = BINARY_FAILURE + r'|requires fuse|no such file|permission denied|failed to (?:start|execute|mount)'
BINARY_STAGES = {
    'appimage': (r'collabora_online\.appimage|\bappimage\b', STAGE_FAILURE),
    'coolwsd': (r'\b(?:coolwsd|coolforkit|coolmount|lokit)\b', STAGE_FAILURE),
    'php_occ': (r'\b(?:php(?:\d+(?:\.\d+)?)?|occ)\b|richdocuments:activate-config|configure-office\.php', BINARY_FAILURE),
}
# Bounded read-only check matching seedDir/office-ready.sh and seedDir/office-health.php.
OFFICE_INSPECT_SCRIPT = (
    "mode=absent; [ -f /tmp/webarena-office.ready ] && mode=$(head -c 32 /tmp/webarena-office.ready);"
    "failed=0; [ -f /tmp/webarena-office.failed ] && failed=1;"
    "proc=absent; if [ -f /tmp/richdocumentscode-33/coolwsd.pid ]; then "
    "pid=$(head -c 16 /tmp/richdocumentscode-33/coolwsd.pid | tr -cd '0-9'); "
    "if [ -n \"$pid\" ] && [ \"$(cat /proc/$pid/comm 2>/dev/null)\" = coolwsd ] && ! grep -Eq '^[0-9]+ \\(.*\\) Z ' /proc/$pid/stat 2>/dev/null; "
    "then proc=alive; else proc=dead; fi; fi;"
    "app=absent; [ -f /var/www/html/custom_apps/richdocumentscode/proxy.php ] && app=richdocumentscode;"
    "[ -f /var/www/html/custom_apps/richdocumentscode_arm64/proxy.php ] && app=richdocumentscode_arm64;"
    "printf 'mode=%s failed=%s proc=%s app=%s\\n' \"$mode\" \"$failed\" \"$proc\" \"$app\";"
    "[ -f /tmp/webarena-office-startup.log ] && tail -n 100 /tmp/webarena-office-startup.log | head -c 32768 || true"
)
DISCOVERY_ISSUES = {
    'no_glibc': ['binary_incompatibility', 'office_discovery_no_glibc'],
    'not_supported': ['office_discovery_not_supported'], 'binary_incompatibility': ['binary_incompatibility'],
    'endpoint_missing': ['office_discovery_missing'], 'pending': ['office_discovery_pending'],
    'invalid_response': ['office_discovery_invalid'],
}


def classify_failure(text):
    return [name for name, pattern in SIGNATURES.items() if re.search(pattern, text, re.I)]


def classify_binary_stages(text):
    # Identify a failing binary stage only from positive evidence in observed output.
    stages = {'glibc_probe'} if re.search(r'\bno_glibc\b', text, re.I) else set()
    for line in text.splitlines():
        stages.update(s for s, (b, f) in BINARY_STAGES.items() if re.search(b, line, re.I) and re.search(f, line, re.I))
    return sorted(stages)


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


def http_get(port, path):
    # Never follow redirects or use a host proxy. A passing login page alone is insufficient.
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        conn.request('GET', path)
        response = conn.getresponse()
        return response.status, response.read(1024 * 1024).decode(errors='replace').strip()
    except TimeoutError:
        return 'timeout', ''
    except (OSError, http.client.HTTPException):
        return None, ''
    finally:
        conn.close()


def probe(port, path, sentinel):
    status, body = http_get(port, path)
    if status in ('timeout', None):
        return ['slow_startup' if status == 'timeout' else 'unreachable']
    matches = sentinel in body.lower() if path == '/login' else body.lower() == sentinel
    if status == 200 and matches:
        return []
    return classify_failure(body) or ['slow_startup' if status == 503 else 'readiness_failed']


def classify_office_health(status, body):
    # Matches Core 42f4a07 state_reset.py and seedDir/office-health.php.
    if status in ('timeout', None):
        label = 'slow_startup' if status == 'timeout' else 'unreachable'
        return label, [label]
    lower = body.lower()
    if status == 200 and body == 'office-ready':
        return 'ready', []
    if status == 404:
        return 'endpoint_missing', ['office_health_missing']
    if status == 503 and lower.startswith('office startup failed'):
        return 'startup_failed', ['office_failed']
    if status == 503:
        return ('pending' if 'office startup pending' in lower else 'slow_startup'), classify_failure(body) or ['slow_startup']
    return 'readiness_failed', classify_failure(body) or ['readiness_failed']


def parse_discovery(status, body):
    if status in ('timeout', None, 404):
        return {'timeout': 'pending', None: 'unreachable', 404: 'endpoint_missing'}[status], 'unverified'
    lower = body.lower()
    if status == 200 and '<!entity' not in lower and '<wopi-discovery' in lower:
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            return 'invalid_response', 'unverified'
        if root.tag.rsplit('}', 1)[-1].lower() != 'wopi-discovery':
            return 'invalid_response', 'unverified'
        has_xlsx = any(e.tag.rsplit('}', 1)[-1].lower() == 'action' and (e.attrib.get('ext') or '').strip().lower() == 'xlsx'
                       and (e.attrib.get('name') or '').strip().lower() == 'edit' and (e.attrib.get('urlsrc') or '').strip()
                       for e in root.iter())
        return 'ready', ('advertised_xlsx_edit' if has_xlsx else 'no_xlsx_edit')
    for label, pat in (('no_glibc', r'\bno_glibc\b'), ('not_supported', r'not_supported|unsupported'),
                       ('binary_incompatibility', SIGNATURES['binary_incompatibility'])):
        if re.search(pat, lower):
            return label, 'unverified'
    if status == 503 or re.search(r'\bstarting\b|office startup pending|timed out', lower):
        return 'pending', 'unverified'
    return ('invalid_response' if status == 200 else 'failed'), 'unverified'


def nextcloud_state(login='not_checked', office_health='not_checked', discovery='not_checked', mode='not_checked',
                    status='not_checked', coolwsd_process='not_checked', failing_binary_stages=(),
                    failure_categories=(), spreadsheet_support='unverified'):
    return {'login': login, 'office_health': office_health, 'discovery': discovery,
            'bundled_startup': {'mode': mode, 'status': status, 'coolwsd_process': coolwsd_process,
                                'failing_binary_stages': list(failing_binary_stages),
                                'failure_categories': list(failure_categories)},
            'spreadsheet_support': spreadsheet_support,
            'spreadsheet_open': 'unverified'}  # HTTP 200 or discovery never confirms a browser spreadsheet open.


def diagnose_nextcloud(container_id, port, container_logs):
    login_issues = probe(port, '/login', 'password')
    login = 'ready' if not login_issues else (login_issues[0] if login_issues[0] in ('slow_startup', 'unreachable') else 'readiness_failed')
    office_health, health_issues = classify_office_health(*http_get(port, '/webarena-office-health.php'))
    inspect_out = command('docker', 'exec', container_id, 'sh', '-c', OFFICE_INSPECT_SCRIPT)
    header, _, startup_log = (inspect_out or '').partition('\n')
    match = re.fullmatch(r'mode=(bundled|external|absent) failed=([01]) proc=(alive|dead|absent) '
                         r'app=(absent|richdocumentscode(?:_arm64)?)', header.strip())
    if not match:
        return nextcloud_state(login, office_health, mode='unknown', status='unknown'), [
            *login_issues, *health_issues, 'office_diagnostics_unavailable']
    mode, failure_flag, proc, app = match.groups()
    failed = failure_flag == '1'
    issues = list(login_issues) + list(health_issues) + classify_failure(startup_log)
    discovery_body = ''
    if mode == 'external':
        discovery, support, proc = 'external_not_probed', 'unverified', 'not_applicable'
    elif app == 'absent':
        discovery, support = 'endpoint_missing', 'unverified'
        issues.append('office_discovery_missing')
    elif mode == 'absent' and not failed:
        # Discovery can launch CODE. Do not race Core's own initialization.
        discovery, support = 'not_checked', 'unverified'
    else:
        disc_status, discovery_body = http_get(port, f'/custom_apps/{app}/proxy.php?req=/hosting/discovery')
        discovery, support = parse_discovery(disc_status, discovery_body)
        if discovery != 'ready':
            issues.extend(DISCOVERY_ISSUES.get(discovery, ['office_discovery_failed']))
        elif support != 'advertised_xlsx_edit':
            issues.append('spreadsheet_support_missing')

    evidence = '\n'.join(p for p in (container_logs, startup_log, discovery_body) if p)
    categories = sorted(set(classify_failure(evidence) + (['office_failed'] if failed else [])))
    stages = classify_binary_stages(evidence)
    if failed:
        issues.append('office_failed')
    if mode == 'bundled' and proc != 'alive':
        issues.append('office_process_dead')
    if mode == 'absent' and office_health == 'ready':
        issues.append('office_startup_unready')
    fatal = {'binary_incompatibility', 'office_failed', 'process_crash', 'storage_insufficient', 'mount_failure'}
    if mode == 'external':
        status = 'external' if office_health == 'ready' and not failed else ('failed' if failed or office_health == 'startup_failed' else 'pending')
    elif mode == 'bundled' and proc == 'dead':
        status = 'process_dead'
    elif failed or office_health == 'startup_failed' or stages or (fatal & set(categories)):
        status = 'failed'
    elif mode == 'bundled' and proc == 'alive' and office_health == 'ready':
        status = 'ready'
    else:
        status = 'pending'
    if status == 'failed' and not issues:
        issues.append('office_startup_failed')
    return nextcloud_state(login, office_health, discovery, mode, status, proc, stages, categories, support), issues


def preflight(site, experiment, mount_dir, colima=False, min_gib=2, image_pin=None):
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
    pin, nc = None, (nextcloud_state() if site == 'nextcloud' else None)
    # Require both WAP labels and the exact experiment name before reading logs or probing HTTP.
    ids = command('docker', 'ps', '-aq', '--no-trunc', '--filter', f'name=^/{site}--{experiment}$',
                  '--filter', f'label=webarena-pro-core.exp-hash={experiment}',
                  '--filter', f'label=webarena-pro-core.site={site}')
    if not ids or not re.fullmatch('[0-9a-f]{64}', ids):
        issues.append('site_container_missing_or_ambiguous')
    else:
        state = command('docker', 'inspect', '--format', '{{.State.Status}} {{.State.ExitCode}} {{.Image}}', ids)
        pin = command('docker', 'image', 'inspect', '--format', '{{.Id}}', image)
        parts = (state or '').split()
        container_image = parts[2] if len(parts) == 3 else None
        if not pin or container_image != pin or (image_pin and pin != image_pin):
            issues.append('image_pin_mismatch')
        else:
            logs = command('docker', 'logs', '--tail', '100', ids) or ''
            issues.extend(classify_failure(logs))
            bindings = command('docker', 'port', ids)
            if state and ' 139 ' in state:
                issues.append('process_crash')
            elif not pin or state != f'running 0 {pin}':
                issues.append('site_not_running_or_image_mismatch')
            elif not re.search(rf' -> (?:127\.0\.0\.1|0\.0\.0\.0):{port}$', bindings or '', re.M):
                issues.append('unexpected_site_port')
            elif site == 'nextcloud':
                nc, nc_issues = diagnose_nextcloud(ids, port, logs)
                issues.extend(nc_issues)
            else:
                issues.extend(probe(port, path, sentinel))
            if site == 'nextcloud' and nc['login'] == 'not_checked':
                nc = nextcloud_state(failing_binary_stages=classify_binary_stages(logs),
                                     failure_categories=sorted(set(classify_failure(logs))))
    result = {'site': site, 'host_arch': host, 'daemon_arch': daemon, 'image_arch': image_arch,
              'image_id': pin if pin and re.fullmatch(r'sha256:[0-9a-f]{64}', pin) else None,
              'architecture_mismatch': len({host, daemon, image_arch}) > 1,
              'host_free_bytes': host_free, 'docker_free_bytes': docker_free,
              'issues': sorted(set(issues)), 'preflight_ok': not issues}
    if site == 'nextcloud':
        result['nextcloud'] = nc
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site', choices=SITES)
    parser.add_argument('--experiment', required=True, help='WP_EXP_HASH of this benchmark')
    parser.add_argument('--colima', action='store_true', help='Local default Colima VM')
    parser.add_argument('--mount-dir', type=Path, default=Path(tempfile.gettempdir()))
    parser.add_argument('--min-free-gib', type=int, default=2)
    parser.add_argument('--image-pin', help='Expected local image digest (sha256:...)')
    args = parser.parse_args()
    if (not re.fullmatch('[a-zA-Z0-9_-]+', args.experiment) or args.min_free_gib <= 0
            or (args.image_pin and not re.fullmatch(r'sha256:[0-9a-f]{64}', args.image_pin))):
        parser.error('invalid experiment ID, minimum free space, or image pin')
    try:
        result = preflight(args.site, args.experiment, args.mount_dir, args.colima, args.min_free_gib, args.image_pin)
    except (OSError, RuntimeError):
        result = {'preflight_ok': False, 'issues': ['environment_unavailable']}
    print(json.dumps(result))
    return 0 if result['preflight_ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
