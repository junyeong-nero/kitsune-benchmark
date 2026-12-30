import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import php_site_preflight as pf

PIN = 'sha256:cd9fe1743d0773a4393514a926474ec9380d6bf1598e486ef5ed5e2e6788e792'
WOPI_XLSX_XML = (
    '<?xml version="1.0" encoding="utf-8"?><wopi-discovery><net-zone name="external-http">'
    '<app name="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet">'
    '<action ext="xlsx" name="edit" urlsrc="http://localhost:3101/browser/cool.html?"/>'
    '</app></net-zone></wopi-discovery>'
)
WOPI_DOCX_ONLY_XML = (
    '<?xml version="1.0" encoding="utf-8"?><wopi-discovery><net-zone name="external-http">'
    '<app name="application/vnd.openxmlformats-officedocument.wordprocessingml.document">'
    '<action ext="docx" name="edit" urlsrc="http://localhost:3101/browser/cool.html?"/>'
    '</app></net-zone></wopi-discovery>'
)


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.calls = []
        self.responses = {
            'info': 'aarch64', 'image': 'amd64', 'ps': 'a' * 64,
            'logs': '', 'inspect': f'running 0 {PIN}', 'port': '80/tcp -> 127.0.0.1:3101',
            'exec': 'mode=bundled failed=0 proc=alive app=richdocumentscode',
        }
        self.http_map = {
            '/login': (200, '<input type="password" name="password">'),
            '/webarena-office-health.php': (200, 'office-ready'),
            '/custom_apps/richdocumentscode/proxy.php?req=/hosting/discovery': (200, WOPI_XLSX_XML),
            '/healthcheck': (200, 'ok'),
        }

    def command(self, *args):
        self.calls.append(args)
        if args[0] == 'colima':
            return '' if 'test' in args else 'dev 123 123 12345678 10% /var/lib/docker'
        if '{{.Id}}' in args:
            return PIN
        return self.responses[args[1]]

    def fake_http(self, port, path):
        return self.http_map[path]

    def run_preflight(self, site='nextcloud', **kwargs):
        with patch.object(pf, 'command', side_effect=self.command), \
                patch.object(pf, 'http_get', side_effect=self.fake_http) as http:
            result = pf.preflight(site, 'test', self.root, colima=True, **kwargs)
        return result, http

    def test_healthy_nextcloud_separates_spreadsheet_support_from_open(self):
        result, http = self.run_preflight(image_pin=PIN)
        self.assertTrue(result['preflight_ok'])
        self.assertEqual(result['image_id'], PIN)
        self.assertTrue(result['architecture_mismatch'])
        nc = result['nextcloud']
        self.assertEqual(nc['login'], 'ready')
        self.assertEqual(nc['office_health'], 'ready')
        self.assertEqual(nc['discovery'], 'ready')
        self.assertEqual(nc['bundled_startup'], {
            'mode': 'bundled', 'status': 'ready', 'coolwsd_process': 'alive',
            'failing_binary_stages': [], 'failure_categories': [],
        })
        self.assertEqual(nc['spreadsheet_support'], 'advertised_xlsx_edit')
        self.assertEqual(nc['spreadsheet_open'], 'unverified')
        self.assertEqual([c.args for c in http.call_args_list], [
            (3101, '/login'),
            (3101, '/webarena-office-health.php'),
            (3101, '/custom_apps/richdocumentscode/proxy.php?req=/hosting/discovery'),
        ])

    def test_firefly_behavior_preserved(self):
        self.responses['port'] = '80/tcp -> 127.0.0.1:4801'
        result, http = self.run_preflight(site='firefly')
        self.assertTrue(result['preflight_ok'])
        self.assertNotIn('nextcloud', result)
        self.assertFalse(any('exec' in args for args in self.calls))
        http.assert_called_once_with(4801, '/healthcheck')

    def test_login_office_discovery_no_glibc_and_appimage_stage_sanitized(self):
        self.http_map['/webarena-office-health.php'] = (503, 'Office startup failed; secret-health-canary')
        self.http_map['/custom_apps/richdocumentscode/proxy.php?req=/hosting/discovery'] = (
            200, '{"error":"no_glibc","detail":"secret-discovery-canary"}'
        )
        self.responses['exec'] = (
            'mode=absent failed=1 proc=absent app=richdocumentscode\n'
            'sh: 1: Collabora_Online.AppImage: cannot execute binary file: Exec format error secret-startup-canary'
        )
        result, _ = self.run_preflight(image_pin=PIN)
        self.assertFalse(result['preflight_ok'])
        nc = result['nextcloud']
        self.assertEqual(nc['login'], 'ready')
        self.assertEqual(nc['office_health'], 'startup_failed')
        self.assertEqual(nc['discovery'], 'no_glibc')
        self.assertEqual(nc['bundled_startup']['status'], 'failed')
        self.assertEqual(nc['bundled_startup']['failing_binary_stages'], ['appimage', 'glibc_probe'])
        self.assertEqual(nc['spreadsheet_support'], 'unverified')
        self.assertEqual(nc['spreadsheet_open'], 'unverified')
        self.assertIn('office_discovery_no_glibc', result['issues'])
        self.assertIn('office_failed', result['issues'])
        serialized = json.dumps(result)
        for canary in ('secret-health-canary', 'secret-discovery-canary', 'secret-startup-canary'):
            self.assertNotIn(canary, serialized)

    def test_binary_stages_require_positive_evidence(self):
        self.assertEqual(pf.classify_binary_stages('Exec format error\nrosetta error'), [])
        self.assertEqual(pf.classify_binary_stages('Using Collabora_Online.AppImage\nOffice startup failed'), [])
        self.assertEqual(pf.classify_binary_stages('Starting coolwsd\ntimed out waiting'), [])
        self.assertEqual(pf.classify_binary_stages('php occ richdocuments:activate-config failed to connect'), [])
        self.assertEqual(pf.classify_binary_stages('coolwsd: Exec format error'), ['coolwsd'])
        self.assertEqual(pf.classify_binary_stages('Segmentation fault running php occ richdocuments:activate-config'),
                         ['php_occ'])

    def test_http_200_or_discovery_never_bypasses_core_readiness_or_claims_open(self):
        # Bare HTTP 200 on discovery fails closed.
        self.http_map['/custom_apps/richdocumentscode/proxy.php?req=/hosting/discovery'] = (200, 'ok')
        result, _ = self.run_preflight()
        self.assertFalse(result['preflight_ok'])
        self.assertEqual(result['nextcloud']['discovery'], 'invalid_response')
        self.assertEqual(result['nextcloud']['spreadsheet_support'], 'unverified')
        self.assertEqual(result['nextcloud']['spreadsheet_open'], 'unverified')

        # Valid discovery without xlsx edit action fails closed.
        self.http_map['/custom_apps/richdocumentscode/proxy.php?req=/hosting/discovery'] = (200, WOPI_DOCX_ONLY_XML)
        result, _ = self.run_preflight()
        self.assertFalse(result['preflight_ok'])
        self.assertEqual(result['nextcloud']['discovery'], 'ready')
        self.assertEqual(result['nextcloud']['spreadsheet_support'], 'no_xlsx_edit')
        self.assertEqual(result['nextcloud']['spreadsheet_open'], 'unverified')

        # Valid xlsx discovery still fails closed when Core office-health is 503 pending or 404 missing.
        self.http_map['/custom_apps/richdocumentscode/proxy.php?req=/hosting/discovery'] = (200, WOPI_XLSX_XML)
        for status, body, expected_health in [(503, 'Office startup pending', 'pending'),
                                              (404, 'Not Found', 'endpoint_missing')]:
            self.http_map['/webarena-office-health.php'] = (status, body)
            result, _ = self.run_preflight()
            self.assertFalse(result['preflight_ok'])
            self.assertEqual(result['nextcloud']['office_health'], expected_health)
            self.assertEqual(result['nextcloud']['spreadsheet_support'], 'advertised_xlsx_edit')
            self.assertEqual(result['nextcloud']['spreadsheet_open'], 'unverified')

    def test_dead_coolwsd_and_missing_exec_diagnostics_fail_closed(self):
        self.responses['exec'] = 'mode=bundled failed=0 proc=dead app=richdocumentscode'
        result, _ = self.run_preflight()
        self.assertFalse(result['preflight_ok'])
        self.assertEqual(result['nextcloud']['bundled_startup']['status'], 'process_dead')
        self.assertIn('office_process_dead', result['issues'])

        self.responses['exec'] = None
        result, _ = self.run_preflight()
        self.assertFalse(result['preflight_ok'])
        self.assertEqual(result['nextcloud']['bundled_startup']['status'], 'unknown')
        self.assertIn('office_diagnostics_unavailable', result['issues'])

    def test_unconfirmed_app_path_does_not_trigger_discovery(self):
        for header in (None, 'invalid', 'mode=bundled failed=0 proc=alive app=absent',
                       'mode=absent failed=0 proc=absent app=richdocumentscode'):
            with self.subTest(header=header):
                self.responses['exec'] = header
                result, http = self.run_preflight()
                self.assertFalse(result['preflight_ok'])
                self.assertEqual(http.call_count, 2)

    def test_pending_startup_keeps_retryable_slow_startup(self):
        self.responses['exec'] = 'mode=absent failed=0 proc=absent app=richdocumentscode'
        self.http_map['/webarena-office-health.php'] = (503, 'Office startup pending')
        result, http = self.run_preflight()
        self.assertEqual(result['issues'], ['slow_startup'])
        self.assertEqual(http.call_count, 2)

    def test_positive_binary_failure_never_returns_green(self):
        self.responses['exec'] += '\nCollabora_Online.AppImage: exit status 126'
        result, _ = self.run_preflight()
        self.assertFalse(result['preflight_ok'])
        self.assertEqual(result['nextcloud']['bundled_startup']['failing_binary_stages'], ['appimage'])
        self.assertEqual(pf.classify_binary_stages('coolwsd running without errors'), [])

    def test_container_image_drift_blocks_even_without_explicit_pin(self):
        self.responses['inspect'] = 'running 0 sha256:' + '0' * 64
        result, http = self.run_preflight()
        self.assertEqual(result['issues'], ['image_pin_mismatch'])
        http.assert_not_called()
        self.assertFalse(any(args[1] in ('logs', 'exec') for args in self.calls if args[0] == 'docker'))

    def test_external_mode_and_arm64_app_path(self):
        self.responses['exec'] = 'mode=external failed=0 proc=absent app=richdocumentscode'
        result, http = self.run_preflight()
        self.assertTrue(result['preflight_ok'])
        self.assertEqual(result['nextcloud']['discovery'], 'external_not_probed')
        self.assertEqual(result['nextcloud']['bundled_startup']['coolwsd_process'], 'not_applicable')
        self.assertEqual(result['nextcloud']['spreadsheet_open'], 'unverified')
        self.assertEqual(len(http.call_args_list), 2)

        self.responses['exec'] = 'mode=bundled failed=0 proc=alive app=richdocumentscode_arm64'
        self.http_map['/custom_apps/richdocumentscode_arm64/proxy.php?req=/hosting/discovery'] = (200, WOPI_XLSX_XML)
        result, http = self.run_preflight()
        self.assertTrue(result['preflight_ok'])
        self.assertEqual(http.call_args_list[-1].args,
                         (3101, '/custom_apps/richdocumentscode_arm64/proxy.php?req=/hosting/discovery'))

    def test_missing_site_or_image_pin_mismatch_does_not_read_logs_or_exec(self):
        self.responses['ps'] = ''
        report, http = self.run_preflight()
        self.assertFalse(report['preflight_ok'])
        http.assert_not_called()
        self.assertFalse(any(args[1] in ('logs', 'exec') for args in self.calls if args[0] == 'docker'))
        query = next(args for args in self.calls if 'ps' in args)
        self.assertIn('label=webarena-pro-core.exp-hash=test', query)
        self.assertIn('label=webarena-pro-core.site=nextcloud', query)

        self.calls.clear()
        self.responses['ps'] = 'a' * 64
        report, http = self.run_preflight(image_pin='sha256:' + '0' * 64)
        self.assertFalse(report['preflight_ok'])
        self.assertIn('image_pin_mismatch', report['issues'])
        http.assert_not_called()
        self.assertFalse(any(args[1] in ('logs', 'exec') for args in self.calls if args[0] == 'docker'))

    def test_storage_mount_and_process_failures_are_sanitized(self):
        self.root = self.root / 'unshared'
        self.responses.update(logs='private-canary segmentation fault', inspect=f'exited 139 {PIN}')
        report, http = self.run_preflight(min_gib=50)
        http.assert_not_called()
        self.assertEqual(report['issues'], ['mount_unverified', 'process_crash', 'storage_insufficient_or_unknown'])
        self.assertEqual(report['nextcloud']['login'], 'not_checked')
        self.assertNotIn('private-canary', json.dumps(report))

    def test_differentiate_failures(self):
        for text, label in [('Mounts denied', 'mount_failure'), ('signal 11', 'process_crash'),
                            ('no_glibc', 'binary_incompatibility'), ('timed out waiting', 'slow_startup')]:
            self.assertEqual(pf.classify_failure(text), [label])

    def test_http_readiness_does_not_follow_redirects(self):
        with patch.object(pf.http.client, 'HTTPConnection') as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 302
            response.read.return_value = b'ok'
            self.assertEqual(pf.probe(4801, '/healthcheck', 'ok'), ['readiness_failed'])
            response.status = 200
            self.assertEqual(pf.probe(4801, '/healthcheck', 'ok'), [])
            self.assertEqual(pf.probe(3101, '/webarena-office-health.php', 'office-ready'), ['readiness_failed'])
