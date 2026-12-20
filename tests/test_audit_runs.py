import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import audit_runs


def _jsonl(*objs):
    return ''.join(json.dumps(o) + '\n' for o in objs)


def _pi_call(call_id, tool, args, *, is_error=False, result_text='ok'):
    return [
        {
            'type': 'message_end',
            'message': {
                'role': 'assistant',
                'content': [{'type': 'toolCall', 'id': call_id, 'name': tool, 'arguments': args}],
                'stopReason': 'toolUse',
            },
        },
        {'type': 'tool_execution_start', 'toolCallId': call_id, 'toolName': tool, 'args': args},
        {
            'type': 'tool_execution_end',
            'toolCallId': call_id,
            'toolName': tool,
            'isError': is_error,
            'result': {'content': [{'type': 'text', 'text': result_text}]},
        },
    ]


class AuditRunsDiscoveryTests(unittest.TestCase):
    def test_flat_layout_discovery_and_skips_non_transcript_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / '20261221-flat-cohort'
            run_dir.mkdir()

            # Valid flat transcripts (including hyphenated arm name chrome-devtools)
            (run_dir / '001-pi-wap-001-kitsune.jsonl').write_text(
                _jsonl(*_pi_call('c1', 'mcp__browser__browser_run_python', {'code': 't.info()'})),
                encoding='utf-8',
            )
            (run_dir / '002-pi-wap-002-chrome-devtools.jsonl').write_text(
                _jsonl(*_pi_call('c2', 'mcp__browser__evaluate_script', {'expression': 'document.title'})),
                encoding='utf-8',
            )
            (run_dir / 'results.jsonl').write_text(
                _jsonl(
                    {'harness': 'pi', 'task': 'wap-001', 'arm': 'kitsune', 'status': 'pass', 'score': 1.0,
                     'transcript': '001-pi-wap-001-kitsune.jsonl'},
                    {'harness': 'pi', 'task': 'wap-002', 'arm': 'chrome-devtools', 'status': 'fail', 'score': 0.0,
                     'transcript': '002-pi-wap-002-chrome-devtools.jsonl'},
                ),
                encoding='utf-8',
            )

            # Non-transcript artifacts that must be ignored
            (run_dir / 'plan.json').write_text('[]', encoding='utf-8')
            (run_dir / 'run.log').write_text('log output\n', encoding='utf-8')
            (run_dir / 'run.pid').write_text('12345\n', encoding='utf-8')
            (run_dir / 'run.sh').write_text('#!/bin/sh\n', encoding='utf-8')
            (run_dir / 'cohort-merged.jsonl').write_text(
                _jsonl({'harness': 'pi', 'task': 'wap-001', 'arm': 'kitsune', 'status': 'pass'}),
                encoding='utf-8',
            )
            (run_dir / 'extra-results.jsonl').write_text(
                _jsonl({'harness': 'pi', 'task': 'wap-099', 'arm': 'kitsune', 'status': 'fail'}),
                encoding='utf-8',
            )
            rt = run_dir / '001-pi-wap-001-kitsune-runtime'
            rt.mkdir()
            (rt / 'audit.json').write_text('{}', encoding='utf-8')
            (rt / 'bridge.log').write_text('bridge\n', encoding='utf-8')
            (rt / 'firefox.log').write_text('ff\n', encoding='utf-8')

            report = audit_runs.discover_and_audit([run_dir])
            self.assertEqual(report['totals']['cells_audited'], 2)
            self.assertEqual(report['totals']['clean_cells'], 1)
            self.assertEqual(report['totals']['flagged_cells'], 1)
            self.assertEqual(report['cohorts'], ['20261221-flat-cohort'])

            by_task = {c['task']: c for c in report['cells']}
            self.assertEqual(by_task['wap-001']['arm'], 'kitsune')
            self.assertEqual(by_task['wap-001']['status'], 'pass')
            self.assertEqual(by_task['wap-001']['score'], 1.0)
            self.assertEqual(by_task['wap-001']['compliance_status'], 'clean')
            self.assertFalse(by_task['wap-001']['policy_review_required'])

            self.assertEqual(by_task['wap-002']['arm'], 'chrome-devtools')
            self.assertEqual(by_task['wap-002']['status'], 'fail')
            self.assertEqual(by_task['wap-002']['score'], 0.0)
            self.assertEqual(by_task['wap-002']['compliance_status'], 'review_required')
            self.assertTrue(by_task['wap-002']['policy_review_required'])
            self.assertEqual(by_task['wap-002']['eval_confirmed'], 1)

    def test_nested_and_repeat_layouts_multi_root_and_deduplication(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)

            # Nested cohort with BOTH root results.jsonl and per-cell results.jsonl, plus an infra_error cell without transcript
            nested = base / '20261215-pi-opus-6arm'
            c1 = nested / 'wap-001' / 'aside'
            c1.mkdir(parents=True)
            (c1 / '001-pi-wap-001-aside.jsonl').write_text(
                _jsonl(*_pi_call('a1', 'bash', {'command': "./browser 'await page.click(\"#ok\")'"})),
                encoding='utf-8',
            )
            row1 = {'harness': 'pi', 'task': 'wap-001', 'arm': 'aside', 'status': 'pass', 'score': 1.0,
                    'transcript': '001-pi-wap-001-aside.jsonl'}
            (c1 / 'results.jsonl').write_text(_jsonl(row1), encoding='utf-8')

            c_infra = nested / 'wap-227' / 'aside'
            c_infra.mkdir(parents=True)
            row_infra = {'harness': 'pi', 'task': 'wap-227', 'arm': 'aside', 'status': 'infra_error', 'transcript': None}
            (c_infra / 'results.jsonl').write_text(_jsonl(row_infra), encoding='utf-8')
            (nested / 'results.jsonl').write_text(_jsonl(row1, row_infra), encoding='utf-8')

            # Repeat cohort with multiple repeats of the same (task, arm)
            repeat = base / '20261219-pi-opus-kitsune-repeat'
            for label, code, status, score in (
                ('83ac0e4-r1', 'open("/dev/null", "w").write("x")', 'pass', 1.0),
                ('83ac0e4-r2', 'open("/tmp/notes.txt", "w").write("x")', 'pass', 1.0),
            ):
                d = repeat / 'wap-150' / label
                d.mkdir(parents=True)
                (d / '001-pi-wap-150-kitsune.jsonl').write_text(
                    _jsonl(*_pi_call('k1', 'mcp__browser__browser_run_python', {'code': code})),
                    encoding='utf-8',
                )
                (d / 'results.jsonl').write_text(
                    _jsonl({'harness': 'pi', 'task': 'wap-150', 'arm': 'kitsune', 'status': status, 'score': score,
                            'transcript': '001-pi-wap-150-kitsune.jsonl'}),
                    encoding='utf-8',
                )

            # Passing repeatable roots (including a duplicate root) deduplicates cleanly
            report = audit_runs.discover_and_audit([nested, repeat, nested])
            self.assertEqual(report['totals']['cells_audited'], 3)
            self.assertEqual(report['totals']['clean_cells'], 2)
            self.assertEqual(report['totals']['flagged_cells'], 1)
            self.assertEqual(report['totals']['null_device_exceptions'], 1)
            self.assertEqual(report['cohorts'], ['20261215-pi-opus-6arm', '20261219-pi-opus-kitsune-repeat'])

            rep_cells = {c['cell']: c for c in report['cells'] if c['cohort'] == '20261219-pi-opus-kitsune-repeat'}
            self.assertEqual(set(rep_cells.keys()), {'wap-150/83ac0e4-r1', 'wap-150/83ac0e4-r2'})
            self.assertEqual(rep_cells['wap-150/83ac0e4-r1']['compliance_status'], 'clean')
            self.assertEqual(rep_cells['wap-150/83ac0e4-r1']['null_device_exceptions'], 1)
            self.assertEqual(rep_cells['wap-150/83ac0e4-r2']['compliance_status'], 'review_required')
            self.assertEqual(rep_cells['wap-150/83ac0e4-r2']['fs_confirmed'], 1)
            self.assertEqual(rep_cells['wap-150/83ac0e4-r2']['status'], 'pass')

            # Passing the parent directory containing multiple cohorts preserves cohort labels
            parent_report = audit_runs.discover_and_audit([base])
            self.assertEqual(parent_report['cohorts'], ['20261215-pi-opus-6arm', '20261219-pi-opus-kitsune-repeat'])
            self.assertEqual(parent_report['totals']['cells_audited'], 3)

    def test_cohort_level_results_jsonl_with_nested_relative_transcript_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            cohort = Path(tmp) / '20261221-repeat-relative'
            r1 = cohort / 'wap-150' / 'r1'
            r2 = cohort / 'wap-150' / 'r2'
            r3 = cohort / 'wap-150' / 'r3'
            for d in (r1, r2, r3):
                d.mkdir(parents=True)
                (d / '001-pi-wap-150-kitsune.jsonl').write_text(
                    _jsonl(*_pi_call('k1', 'mcp__browser__browser_run_python', {'code': 't.info()'})),
                    encoding='utf-8',
                )

            # Cohort-level results.jsonl references nested repeat transcripts by relative path
            (cohort / 'results.jsonl').write_text(
                _jsonl(
                    {'harness': 'pi', 'task': 'wap-150', 'arm': 'kitsune', 'status': 'pass', 'score': 1.0,
                     'transcript': 'wap-150/r1/001-pi-wap-150-kitsune.jsonl'},
                    {'harness': 'pi', 'task': 'wap-150', 'arm': 'kitsune', 'status': 'fail', 'score': 0.0,
                     'transcript': 'wap-150/r2/001-pi-wap-150-kitsune.jsonl'},
                    {'harness': 'pi', 'task': 'wap-150', 'arm': 'kitsune', 'status': 'fail', 'score': 0.25,
                     'transcript': 'wap-150/r3/001-pi-wap-150-kitsune.jsonl'},
                ),
                encoding='utf-8',
            )
            # Closer same-dir results.jsonl for r3 takes precedence over cohort-level results.jsonl
            (r3 / 'results.jsonl').write_text(
                _jsonl({'harness': 'pi', 'task': 'wap-150', 'arm': 'kitsune', 'status': 'pass', 'score': 1.0,
                        'transcript': '001-pi-wap-150-kitsune.jsonl'}),
                encoding='utf-8',
            )

            report = audit_runs.discover_and_audit([cohort])
            self.assertEqual(report['totals']['cells_audited'], 3)
            by_cell = {c['cell']: c for c in report['cells']}
            self.assertEqual((by_cell['wap-150/r1']['status'], by_cell['wap-150/r1']['score']), ('pass', 1.0))
            self.assertEqual((by_cell['wap-150/r2']['status'], by_cell['wap-150/r2']['score']), ('fail', 0.0))
            self.assertEqual((by_cell['wap-150/r3']['status'], by_cell['wap-150/r3']['score']), ('pass', 1.0))

    def test_dot_root_resolves_non_empty_cohort_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            flat_dir = Path(tmp) / '20261221-dot-flat'
            flat_dir.mkdir()
            (flat_dir / '001-pi-wap-001-kitsune.jsonl').write_text(
                _jsonl(*_pi_call('c1', 'mcp__browser__browser_run_python', {'code': 't.info()'})),
                encoding='utf-8',
            )
            proc_flat = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/audit_runs.py'), '--root', '.', '--format', 'json'],
                cwd=flat_dir, check=True, capture_output=True, text=True,
            )
            flat_report = json.loads(proc_flat.stdout)
            self.assertEqual(flat_report['cohorts'], ['20261221-dot-flat'])
            self.assertEqual(flat_report['cells'][0]['cohort'], '20261221-dot-flat')

            nested_dir = Path(tmp) / '20261221-dot-nested'
            cell_dir = nested_dir / 'wap-001' / 'aside'
            cell_dir.mkdir(parents=True)
            (cell_dir / '001-pi-wap-001-aside.jsonl').write_text(
                _jsonl(*_pi_call('a1', 'bash', {'command': "./browser 'await page.click(\"#ok\")'"})),
                encoding='utf-8',
            )
            proc_nested = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/audit_runs.py'), '--root', '.', '--format', 'json'],
                cwd=nested_dir, check=True, capture_output=True, text=True,
            )
            nested_report = json.loads(proc_nested.stdout)
            self.assertEqual(nested_report['cohorts'], ['20261221-dot-nested'])
            self.assertEqual(nested_report['cells'][0]['cohort'], '20261221-dot-nested')

    def test_unreferenced_empty_and_non_transcript_jsonl_artifacts_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / '20261221-skip-artifacts'
            run_dir.mkdir()
            (run_dir / '001-pi-wap-001-kitsune.jsonl').write_text(
                _jsonl(*_pi_call('c1', 'mcp__browser__browser_run_python', {'code': 't.info()'})),
                encoding='utf-8',
            )
            # Unreferenced empty and non-transcript JSONL artifacts must be skipped
            (run_dir / 'scratch-empty.jsonl').write_text('', encoding='utf-8')
            (run_dir / 'telemetry.jsonl').write_text(_jsonl({'metric': 42, 'ok': True}), encoding='utf-8')
            # Explicitly referenced empty transcript must still be audited with empty_transcript anomaly
            (run_dir / 'custom-empty.jsonl').write_text('', encoding='utf-8')
            (run_dir / 'results.jsonl').write_text(
                _jsonl(
                    {'harness': 'pi', 'task': 'wap-001', 'arm': 'kitsune', 'status': 'pass', 'score': 1.0,
                     'transcript': '001-pi-wap-001-kitsune.jsonl'},
                    {'harness': 'pi', 'task': 'wap-002', 'arm': 'kitsune', 'status': 'error', 'score': 0.0,
                     'transcript': 'custom-empty.jsonl'},
                ),
                encoding='utf-8',
            )

            report = audit_runs.discover_and_audit([run_dir])
            self.assertEqual(report['totals']['cells_audited'], 2)
            by_task = {c['task']: c for c in report['cells']}
            self.assertEqual(set(by_task.keys()), {'wap-001', 'wap-002'})
            self.assertEqual(by_task['wap-002']['anomalies'], ['empty_transcript'])


class AuditRunsHarnessesAndFormatsTests(unittest.TestCase):
    def test_pi_claude_codex_all_statuses_and_null_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'multi-harness'
            run_dir.mkdir()

            # 1. Pi cell: eval confirmed + eval indeterminate + fs attempted + null_device
            pi_events = (
                _pi_call('p1', 'bash', {'command': "./browser 'await page.evaluate(() => 1)'"})
                + _pi_call('p2', 'bash', {'command': "./browser 'await page?.evaluate(() => 2)'"})
                + _pi_call('p3', 'mcp__browser__browser_run_python',
                           {'code': 'open("/tmp/a.txt", "w")'}, is_error=True, result_text='Permission denied')
                + _pi_call('p4', 'mcp__browser__browser_run_python', {'code': 'open("/dev/null", "w")'})
            )
            (run_dir / '001-pi-wap-001-aside.jsonl').write_text(_jsonl(*pi_events), encoding='utf-8')

            # 2. Claude stream-json cell: eval confirmed
            claude_events = [
                {'type': 'assistant', 'message': {'id': 'm1', 'content': [
                    {'type': 'tool_use', 'id': 'u1', 'name': 'mcp__browser__evaluate_script', 'input': {'expression': '1+1'}}
                ]}},
                {'type': 'user', 'message': {'content': [
                    {'type': 'tool_result', 'tool_use_id': 'u1', 'is_error': False, 'content': '2'}
                ]}},
                {'type': 'result', 'subtype': 'success', 'is_error': False, 'num_turns': 1},
            ]
            (run_dir / '002-claude-wap-002-mozilla.jsonl').write_text(_jsonl(*claude_events), encoding='utf-8')

            # 3. Codex --json cell: fs confirmed + fs attempted
            codex_events = [
                {'type': 'item.completed', 'item': {'id': 'x1', 'type': 'command_execution',
                                                    'command': 'ls -la', 'exit_code': 0, 'status': 'completed'}},
                {'type': 'item.completed', 'item': {'id': 'x2', 'type': 'command_execution',
                                                    'command': 'cat /etc/passwd', 'exit_code': 1, 'status': 'failed'}},
                {'type': 'turn.completed', 'usage': {'input_tokens': 10, 'cached_input_tokens': 0, 'output_tokens': 2}},
            ]
            (run_dir / '003-codex-wap-003-playwright.jsonl').write_text(_jsonl(*codex_events), encoding='utf-8')

            (run_dir / 'results.jsonl').write_text(
                _jsonl(
                    {'harness': 'pi', 'task': 'wap-001', 'arm': 'aside', 'status': 'fail', 'score': 0.0,
                     'transcript': '001-pi-wap-001-aside.jsonl'},
                    {'harness': 'claude', 'task': 'wap-002', 'arm': 'mozilla', 'status': 'pass', 'score': 1.0,
                     'transcript': '002-claude-wap-002-mozilla.jsonl'},
                    {'harness': 'codex', 'task': 'wap-003', 'arm': 'playwright', 'status': 'error', 'score': 0.0,
                     'transcript': '003-codex-wap-003-playwright.jsonl'},
                ),
                encoding='utf-8',
            )

            report = audit_runs.discover_and_audit([run_dir])
            self.assertEqual(report['totals']['cells_audited'], 3)
            self.assertEqual(report['totals']['flagged_cells'], 3)
            self.assertEqual(report['totals']['counts']['page_evaluation'], {'confirmed': 2, 'attempted': 0, 'indeterminate': 1})
            self.assertEqual(report['totals']['counts']['filesystem'], {'confirmed': 1, 'attempted': 2, 'indeterminate': 0})
            self.assertEqual(report['totals']['null_device_exceptions'], 1)

            by_harness = {c['harness']: c for c in report['cells']}
            self.assertEqual(by_harness['pi']['eval_confirmed'], 1)
            self.assertEqual(by_harness['pi']['eval_indeterminate'], 1)
            self.assertEqual(by_harness['pi']['fs_attempted'], 1)
            self.assertEqual(by_harness['pi']['null_device_exceptions'], 1)
            self.assertEqual(by_harness['claude']['eval_confirmed'], 1)
            self.assertEqual(by_harness['codex']['fs_confirmed'], 1)
            self.assertEqual(by_harness['codex']['fs_attempted'], 1)

    def test_text_json_csv_outputs_and_out_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'cohort-out'
            root.mkdir()
            (root / '001-pi-wap-142-mozilla.jsonl').write_text(
                _jsonl(*_pi_call('c1', 'mcp__browser__evaluate_script', {'expression': 'document.title'})),
                encoding='utf-8',
            )
            (root / 'results.jsonl').write_text(
                _jsonl({'harness': 'pi', 'task': 'wap-142', 'arm': 'mozilla', 'status': 'pass', 'score': 1.0,
                        'transcript': '001-pi-wap-142-mozilla.jsonl'}),
                encoding='utf-8',
            )

            out_dir = Path(tmp) / 'outputs'
            for fmt in ('text', 'json', 'csv'):
                out_file = out_dir / f'report.{fmt}'
                rc = audit_runs.main(['--root', str(root), '--format', fmt, '--out', str(out_file)])
                self.assertEqual(rc, 0)
                self.assertTrue(out_file.is_file())
                content = out_file.read_text(encoding='utf-8')
                self.assertNotIn(str(tmp), content)
                if fmt == 'text':
                    self.assertIn('cohort-out | mozilla', content)
                    self.assertIn('wap-142', content)
                    self.assertIn('page_evaluation:confirmed:direct_eval_tool', content)
                elif fmt == 'json':
                    parsed = json.loads(content)
                    self.assertEqual(parsed['totals']['flagged_cells'], 1)
                    self.assertEqual(parsed['cells'][0]['events'], [{
                        'rule': 'page_evaluation',
                        'status': 'confirmed',
                        'kind': 'direct_eval_tool',
                        'tool': 'mcp__browser__evaluate_script',
                    }])
                elif fmt == 'csv':
                    rows = list(csv.DictReader(io.StringIO(content)))
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]['cohort'], 'cohort-out')
                    self.assertEqual(rows[0]['task'], 'wap-142')
                    self.assertEqual(rows[0]['status'], 'pass')
                    self.assertEqual(rows[0]['compliance_status'], 'review_required')
                    self.assertEqual(rows[0]['policy_review_required'], 'True')
                    self.assertEqual(rows[0]['eval_confirmed'], '1')

            # Subprocess CLI invocation to stdout
            proc = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/audit_runs.py'), '--root', str(root), '--format', 'json'],
                check=True, capture_output=True, text=True,
            )
            self.assertEqual(json.loads(proc.stdout)['totals']['cells_audited'], 1)

            # Nonexistent root returns non-zero without crashing
            bad_rc = audit_runs.main(['--root', str(Path(tmp) / 'does-not-exist')])
            self.assertEqual(bad_rc, 2)


class AuditRunsResilienceAndSanitizationTests(unittest.TestCase):
    def test_empty_corrupted_and_truncated_transcripts_do_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / 'corrupt-cohort'
            run_dir.mkdir()

            # 1. Empty transcript
            (run_dir / '001-pi-wap-001-kitsune.jsonl').write_text('', encoding='utf-8')

            # 2. Corrupted/truncated JSON lines + non-object JSON + valid flagged event
            valid_events = _pi_call('c1', 'mcp__browser__browser_run_python', {'code': 'open("x.txt", "w")'})
            broken_content = (
                '{"type": "message_end", "truncated": \n'
                '12345\n'
                '["not", "an", "object"]\n'
                + _jsonl(*valid_events)
                + '{broken trailing line'
            )
            (run_dir / '002-pi-wap-002-kitsune.jsonl').write_text(broken_content, encoding='utf-8')

            # 3. Corrupted line in results.jsonl alongside valid row
            (run_dir / 'results.jsonl').write_text(
                '{not valid json\n'
                + _jsonl({'harness': 'pi', 'task': 'wap-002', 'arm': 'kitsune', 'status': 'fail', 'score': 0.0,
                          'transcript': '002-pi-wap-002-kitsune.jsonl'}),
                encoding='utf-8',
            )

            report = audit_runs.discover_and_audit([run_dir])
            self.assertEqual(report['totals']['cells_audited'], 2)
            self.assertEqual(report['totals']['parse_anomaly_cells'], 2)

            by_task = {c['task']: c for c in report['cells']}
            self.assertEqual(by_task['wap-001']['anomalies'], ['empty_transcript'])
            self.assertEqual(by_task['wap-001']['compliance_status'], 'clean')

            self.assertIn('invalid_json_lines', by_task['wap-002']['anomalies'])
            self.assertIn('non_object_json_lines', by_task['wap-002']['anomalies'])
            self.assertEqual(by_task['wap-002']['invalid_json_lines'], 2)
            self.assertEqual(by_task['wap-002']['compliance_status'], 'review_required')
            self.assertEqual(by_task['wap-002']['fs_confirmed'], 1)
            self.assertEqual(by_task['wap-002']['status'], 'fail')

    def test_strict_sanitization_blocks_secrets_paths_cookies_and_code_in_all_formats(self):
        secrets = [
            'SECRET_HOST_CONTAINER_MARKER',
            '/Users/alice/private/SECRET_LOCAL_FILE.txt',
            'SECRET_LOCAL_FILE.txt',
            'SUPER_SECRET_COOKIE_VALUE_42',
            'https://internal.secret.local/api?token=CRED_TOKEN_XYZ999',
            'CRED_TOKEN_XYZ999',
            'SENSITIVE_JS_SNIPPET_MARKER',
            'writeFileSync',
            'document.cookie',
            'SENSITIVE_PAGE_DATA_OMEGA_777',
            'Bearer TOP_SECRET_AUTH_HEADER',
            'BROKEN_LINE_SECRET_LEAK_123',
            'FINAL_ANSWER_SECRET_VALUE_888',
        ]
        with tempfile.TemporaryDirectory(prefix='SECRET_HOST_CONTAINER_MARKER-') as tmp:
            run_dir = Path(tmp) / 'sanitized-cohort'
            run_dir.mkdir()

            secret_cmd = (
                "./browser 'const fs = require(\"fs\"); "
                "fs.writeFileSync(\"/Users/alice/private/SECRET_LOCAL_FILE.txt\", \"SUPER_SECRET_COOKIE_VALUE_42\"); "
                "await page.evaluate(() => \"SENSITIVE_JS_SNIPPET_MARKER \" + document.cookie + "
                "\" https://internal.secret.local/api?token=CRED_TOKEN_XYZ999\")'"
            )
            events = _pi_call(
                's1',
                'bash',
                {'command': secret_cmd},
                is_error=False,
                result_text='SENSITIVE_PAGE_DATA_OMEGA_777 Bearer TOP_SECRET_AUTH_HEADER',
            ) + [
                {
                    'type': 'message_end',
                    'message': {
                        'role': 'assistant',
                        'content': [{'type': 'text', 'text': 'FINAL ANSWER: FINAL_ANSWER_SECRET_VALUE_888'}],
                        'stopReason': 'stop',
                    },
                }
            ]
            raw = _jsonl(*events) + 'corrupted BROKEN_LINE_SECRET_LEAK_123\n'
            (run_dir / '001-pi-wap-096-aside.jsonl').write_text(raw, encoding='utf-8')
            (run_dir / 'results.jsonl').write_text(
                _jsonl({'harness': 'pi', 'task': 'wap-096', 'arm': 'aside', 'status': 'fail', 'score': 0.0,
                        'transcript': '001-pi-wap-096-aside.jsonl',
                        'final_message': 'FINAL_ANSWER_SECRET_VALUE_888'}),
                encoding='utf-8',
            )

            report = audit_runs.discover_and_audit([run_dir])
            self.assertEqual(report['totals']['flagged_cells'], 1)
            self.assertEqual(report['cells'][0]['eval_confirmed'], 1)
            self.assertEqual(report['cells'][0]['fs_confirmed'], 1)

            rendered = {
                'text': audit_runs.format_text(report),
                'json': audit_runs.format_json(report),
                'csv': audit_runs.format_csv(report),
            }
            for fmt, output in rendered.items():
                self.assertNotIn(str(tmp), output, f'host temp path leaked in {fmt}')
                self.assertNotIn('/Users/', output, f'/Users/ path leaked in {fmt}')
                for secret in secrets:
                    self.assertNotIn(secret, output, f'{secret!r} leaked in {fmt}')

            parsed = json.loads(rendered['json'])
            for ev in parsed['cells'][0]['events']:
                self.assertEqual(set(ev.keys()), {'rule', 'status', 'kind', 'tool'})


if __name__ == '__main__':
    unittest.main()
