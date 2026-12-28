import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import php_site_preflight as pf


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.calls = []
        self.responses = {'info': 'aarch64', 'image': 'amd64', 'ps': 'a' * 64,
                          'logs': '', 'inspect': 'running 0 sha256:pin', 'port': '80/tcp -> 127.0.0.1:3101'}

    def command(self, *args):
        self.calls.append(args)
        if args[0] == 'colima':
            return '' if 'test' in args else 'dev 123 123 12345678 10% /var/lib/docker'
        if '{{.Id}}' in args:
            return 'sha256:pin'
        return self.responses[args[1]]

    def run_probe(self, results=([], []), **kwargs):
        with patch.object(pf, 'command', side_effect=self.command), patch.object(pf, 'probe', side_effect=results) as http:
            result = pf.preflight('nextcloud', 'test', self.root, colima=True, **kwargs)
        return result, http

    def test_login_does_not_imply_office_ready(self):
        result, http = self.run_probe(([], ['office_failed']))
        self.assertFalse(result['preflight_ok'])
        http.assert_called_with(3101, '/webarena-office-health.php', 'office-ready')
        self.assertTrue(result['architecture_mismatch'])
        self.assertTrue(self.run_probe()[0]['preflight_ok'])

    def test_missing_site_does_not_read_other_logs(self):
        self.responses['ps'] = ''
        report, http = self.run_probe()
        self.assertFalse(report['preflight_ok'])
        http.assert_not_called()
        self.assertFalse(any('logs' in args for args in self.calls))
        query = next(args for args in self.calls if 'ps' in args)
        self.assertIn('label=webarena-pro-core.exp-hash=test', query)
        self.assertIn('label=webarena-pro-core.site=nextcloud', query)

    def test_storage_mount_and_process_failures_are_sanitized(self):
        self.root = self.root / 'unshared'
        self.responses.update(logs='private-canary segmentation fault', inspect='exited 139 sha256:pin')
        report, http = self.run_probe(min_gib=50)
        http.assert_not_called()
        self.assertEqual(report['issues'], ['mount_unverified', 'process_crash', 'storage_insufficient_or_unknown'])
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
