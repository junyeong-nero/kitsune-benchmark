import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import wap099_diagnostic as diag


class Wap099DiagnosticTests(unittest.TestCase):
    def test_accepts_canonical_and_conservative_normalized_templates(self):
        self.assertEqual(diag.check_answer('Service v1; Owner', 'Service', 'v1', 'Owner')['kind'], 'canonical')
        self.assertEqual(diag.check_answer('service  v1;  owner.', 'Service', 'v1', 'Owner')['kind'], 'canonical')
        for ans in (
            'Service (v1); Owner', 'Service (v1), owned by Owner', 'Service (v1), owned by Owner.',
            'Service (v1) owned by Owner', 'Service (v1) is owned by Owner',
            'Service (v1) - owned by Owner', 'Service (v1) — owned by Owner',
            'Service (v1); owned by Owner', 'Service v1, owned by Owner', 'Service v1 is owned by Owner',
        ):
            res = diag.check_answer(ans, 'Service', 'v1', 'Owner')
            self.assertTrue(res['match'], ans)
            self.assertEqual(res['kind'], 'normalized', ans)
            self.assertTrue(res['non_official'])
            self.assertNotIn('score', res)

    def test_rejects_wrong_components_aliases_and_extra_owner_suffixes(self):
        for ans in (
            'Other v1; Owner', 'Service v2; Owner', 'Service (v1.0), owned by Owner',
            'Service (1), owned by Owner', 'Service v1; Other', 'Service (v1), owned by Owner Smith',
            'Service (v1), owned by Owner Jr.', 'Service (v1), owned by Owner (Ops)', 'Service; Owner', '',
        ):
            self.assertFalse(diag.check_answer(ans, 'Service', 'v1', 'Owner')['match'], ans)
        self.assertTrue(diag.check_answer('Service (v1), owned by Jordan Lee', 'Service', 'v1', 'Jordan Lee')['match'])
        self.assertFalse(diag.check_answer('Service (v1), owned by Jordan', 'Service', 'v1', 'Jordan Lee')['match'])

    def test_answer_punctuation_does_not_change_expected_components(self):
        for answer in ('Acme Inc. v1; J. Lee', '`Acme Inc. (v1), owned by J. Lee.`'):
            self.assertTrue(diag.check_answer(answer, 'Acme Inc.', 'v1', 'J. Lee')['match'])
        for answer in ('Acme Inc v1; J. Lee', '`Acme Inc. v1; J. Lee', 'Acme Inc. v1; J. Lee`'):
            self.assertFalse(diag.check_answer(answer, 'Acme Inc.', 'v1', 'J. Lee')['match'])

    def test_rejects_negation_and_conflicting_or_trailing_answers(self):
        for ans in (
            'Not Service v1; Owner',
            'Service (v1), not owned by Owner',
            'Service (v1) is not owned by Owner',
            'Service v1; not Owner',
            'Service v1; Owner; Other v2; Bob',
            'Service (v1), owned by Owner or Bob',
            'Service (v1), owned by Owner and Bob',
            'Service (v1), owned by Owner (scheduled for Tuesday)',
            'Service v1; Owner\nOther v2; Bob',
            'The Tuesday service is Service (v1), owned by Owner',
            'Service v1; Owner...',
        ):
            self.assertFalse(diag.check_answer(ans, 'Service', 'v1', 'Owner')['match'], ans)

    def test_cli_stdin_sanitized_output_and_invalid_args(self):
        cmd = [sys.executable, str(ROOT / 'scripts/wap099_diagnostic.py'),
               '--service', 'SyntheticSvc', '--version', 'v1', '--owner', 'SyntheticOwner']
        proc = subprocess.run(cmd, input='SyntheticSvc (v1), owned by SyntheticOwner\n',
                              capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload, {'diagnostic': 'wap-099-secondary-offline', 'non_official': True,
                                   'match': True, 'kind': 'normalized'})
        self.assertNotIn('SyntheticSvc', proc.stdout)
        self.assertNotIn('SyntheticOwner', proc.stdout)
        bad = subprocess.run([sys.executable, str(ROOT / 'scripts/wap099_diagnostic.py'), '--service', 'S'],
                             input='S v1; O', capture_output=True, text=True, check=False)
        self.assertNotEqual(bad.returncode, 0)
