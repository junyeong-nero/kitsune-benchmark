import io
import json
import unittest
from unittest.mock import patch

from scripts.penpot_diagnostic import diagnose, main


def layer(width, target='private-id', height=200):
    return {'type': 'rect', 'id': target, 'width': width, 'height': height, 'name': 'secret'}


def bundle(before=700, grouped=700, saved=700):
    return {'target_layer_id': 'private-id', 'before_grouping': [layer(before)],
            'after_grouping': [layer(grouped)], 'after_reload': [layer(saved)],
            'backend_responses': [{'data': {'pages-index': {'p': {'objects': {'r': layer(saved)}}}}}]}


class PenpotDiagnosticTests(unittest.TestCase):
    def test_intended_layer_and_redaction(self):
        data = bundle()
        data['grader_result'] = {'success': False, 'nodes': [{'id': 'secret'}]}
        report = diagnose(data)
        self.assertEqual(report['classification'], 'verified')
        self.assertIsNone(report['width_rubric_disagreement'])
        self.assertNotIn('secret', json.dumps(report))
        self.assertNotIn('private-id', json.dumps(report))
        data['grader_width_passed'] = False
        self.assertTrue(diagnose(data)['width_rubric_disagreement'])

    def test_same_width_elsewhere_is_not_selection_evidence(self):
        data = bundle(420, 420, 420)
        data['before_grouping'].append(layer(700, 'other'))
        data['input_readback'] = {'values': ['700px', 'private']}
        self.assertEqual(diagnose(data)['classification'], 'inconclusive')
        data['input_readback']['selected_layer_id'] = 'other'
        self.assertEqual(diagnose(data)['classification'], 'target_selection')
        data['input_readback'].update(selected_layer_id='private-id', committed=False)
        self.assertEqual(diagnose(data)['classification'], 'ui_commit')

    def test_changed_geometry(self):
        self.assertEqual(diagnose(bundle(700, 640, 640))['classification'], 'grouping_mutation')
        self.assertEqual(diagnose(bundle(700, 700, 420))['classification'], 'persistence')
        data = bundle()
        data['after_grouping'] = [layer(700, height=120)]
        self.assertEqual(diagnose(data)['classification'], 'grouping_mutation')

    def test_insufficient_identity_or_evidence(self):
        for key, value in [('before_grouping', None), ('after_grouping', [layer(700, 'replaced')]),
                           ('after_reload', [layer(700), layer(700)]), ('backend_responses', []),
                           ('backend_responses', [[layer(700)], [layer(420)]]),
                           ('backend_responses', [[layer(420)]])]:
            with self.subTest(key=key):
                self.assertEqual(diagnose({**bundle(), key: value})['classification'], 'inconclusive')

    def test_cli(self):
        with patch('sys.stdin', io.StringIO(json.dumps(bundle()))), patch('sys.stdout', io.StringIO()) as out:
            self.assertEqual(main(), 0)
            self.assertEqual(json.loads(out.getvalue())['classification'], 'verified')
        with patch('sys.stdin', io.StringIO('private')), patch('sys.stderr', io.StringIO()) as err:
            self.assertEqual(main(), 2)
            self.assertNotIn('private', err.getvalue())
