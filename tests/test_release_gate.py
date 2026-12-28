import io, json, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from scripts import release_gate as rg

MODEL = 'google/antigravity-gemini-4-neon:high'
BUILDS = {
    'rc': {'head': '12d099d04874f517d76b791d0b3ffa59b8f03319', 'revision': '12d099d', 'describe': 'v0.9.3-31-g12d099d', 'tags': [], 'version': '0.9.4', 'porcelain': []},
    'base': {'head': '4355008749c46ed0c2935380d08095bb8090cf54', 'revision': '4355008', 'describe': 'v0.9.3', 'tags': ['v0.9.3'], 'version': '0.9.3', 'porcelain': []},
}
IMAGES = {'erp-next': 'sha256:aaa', 'firefly': 'sha256:bbb', 'mydrive': 'sha256:ccc'}

def _pi_events(tool_code='t.info()', *, model='antigravity-gemini-4-neon', completed=True, close_tool=True):
    evs = [
        {'type': 'message_end', 'message': {'role': 'assistant', 'provider': 'google', 'model': model, 'stopReason': 'toolUse',
         'content': [{'type': 'toolCall', 'id': 'c1', 'name': 'mcp__browser__browser_run_python', 'arguments': {'code': tool_code}}]}},
        {'type': 'tool_execution_start', 'toolCallId': 'c1', 'toolName': 'mcp__browser__browser_run_python', 'args': {'code': tool_code}},
    ]
    if close_tool:
        evs.append({'type': 'tool_execution_end', 'toolCallId': 'c1', 'toolName': 'mcp__browser__browser_run_python', 'isError': False, 'result': {'content': [{'type': 'text', 'text': 'ok'}]}})
    if completed:
        evs += [{'type': 'message_end', 'message': {'role': 'assistant', 'provider': 'google', 'model': model, 'stopReason': 'stop', 'content': [{'type': 'text', 'text': 'FINAL ANSWER: done'}]}},
                {'type': 'turn_end'}, {'type': 'agent_end', 'willRetry': False}]
    for event in evs:
        if event['type'] == 'message_end':
            event['message']['thinkingLevel'] = 'high'
    return evs

def _build_run(root, tasks=(('erp-next', 'wap-042'), ('firefly', 'wap-057')), *, manifest='plan-neon.json'):
    plan = [{'harness': 'pi', 'model': MODEL, 'task': t, 'split': 'test', 'arm': 'kitsune', 'browser_mode': 'isolated',
             'timeout': 600, 'site': s, 'variant': v, 'model_label': 'neon', 'kitsune_revision': BUILDS[v]['revision']}
            for s, t in tasks for v in ('rc', 'base')]
    meta = {'benchmark': 'b73df84d', 'core': '42f4a076', 'builds': BUILDS, 'pi': '1.11.0', 'firefox': 'Mozilla Firefox 162.0',
            'models': {'neon': MODEL}, 'plan': plan, 'images': {s: IMAGES[s] for s, _ in tasks}, 'python': {'rc': 'Python 3.12.6', 'base': 'Python 3.12.6'}}
    (root / manifest).write_text(json.dumps(meta), encoding='utf-8')
    for s, _ in tasks: (root / f'{s}-image.json').write_text(json.dumps(IMAGES[s]), encoding='utf-8')
    return meta

def _write_cell(root, meta, c, *, status='pass', error=None, events=None, ready=None, image=None, extra=(), stderr_note=None):
    cdir = root / c['model_label'] / c['variant'] / c['task']
    cdir.mkdir(parents=True, exist_ok=True)
    cplan = {'benchmark': meta['benchmark'], 'benchmark_dirty': False, 'kitsune': BUILDS[c['variant']], 'core': meta['core'], 'pi': meta['pi'], 'firefox': meta['firefox'], 'image': IMAGES[c['site']], 'cells': [c]}
    (cdir / 'plan.json').write_text(json.dumps(cplan), encoding='utf-8')
    tname, evs = f"{c['task']}.jsonl", (_pi_events() if events is None else events)
    (cdir / tname).write_text(''.join(json.dumps(e) + '\n' for e in evs) + (f'\n# stderr\n{stderr_note}\n' if stderr_note else ''), encoding='utf-8')
    row = dict(c, status=status, error=error, score=1.0 if status == 'pass' else 0.0,
               ready=BUILDS[c['variant']]['revision'] if ready is None else ready, transcript=tname, image=IMAGES[c['site']] if image is None else image,
               tool_calls=sum(1 for e in evs if e.get('type') == 'message_end' for b in e['message'].get('content', []) if b.get('type') == 'toolCall'),
               turns=sum(1 for e in evs if e.get('type') == 'turn_end') or None)
    (cdir / 'results.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in (row, *extra)), encoding='utf-8')
    return cdir

class ReleaseGateTests(unittest.TestCase):
    def test_clean_complete_matrix_and_subset_manifest_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'rc2-wap-12d099d'; root.mkdir()
            meta = _build_run(root)
            (root / 'plan.json').write_text(json.dumps(dict(meta, models={'neon': MODEL, 'opus': 'anthropic/claude-opus-4-6:high'})))
            (root / 'opus' / 'rc' / 'wap-042').mkdir(parents=True)
            (root / 'opus' / 'rc' / 'wap-042' / 'results.jsonl').write_text(json.dumps({'task': 'wap-042', 'arm': 'kitsune', 'model': 'anthropic/claude-opus-4-6:high', 'variant': 'rc', 'status': 'pass'}) + '\n')
            for c in meta['plan']: _write_cell(root, meta, c, status='pass' if c['variant'] == 'rc' else 'fail', stderr_note='SECRET_TOKEN_XYZ')
            out, txt_file = io.StringIO(), Path(tmp) / 'gate.txt'
            with redirect_stdout(out): rc = rg.main([str(root), '--plan', 'plan-neon.json', '--format', 'json'])
            self.assertEqual(rc, 0)
            self.assertEqual(rg.main([str(root), '--plan', 'plan-neon.json', '--out', str(txt_file)]), 0)
            rep = json.loads(out.getvalue())
            self.assertTrue(rep['gate']['passed'])
            self.assertEqual((rep['totals']['planned'], rep['totals']['graded'], rep['totals']['pairs']['denominator']), (4, 4, 2))
            self.assertEqual((rep['totals']['events']['tool_call_starts'], rep['totals']['events']['tool_call_ends']), (4, 4))
            self.assertEqual(rep['run']['out_of_scope_model_dirs'], ['opus'])
            self.assertIn('Release Matrix Gate: PASS', txt_file.read_text())
            self.assertNotIn('SECRET_TOKEN_XYZ', out.getvalue() + txt_file.read_text())
            self.assertNotIn(str(root), out.getvalue() + txt_file.read_text())

    def test_missing_pins_wrong_thinking_and_incomplete_tool_refuse_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = _build_run(root)
            for c in meta['plan']:
                _write_cell(root, meta, c)
            first = meta['plan'][0]
            for case in ('missing_plan', 'wrong_thinking', 'unfinished_call', 'duplicate_end'):
                events = _pi_events(close_tool=case != 'unfinished_call')
                if case == 'wrong_thinking':
                    events[0]['message']['thinkingLevel'] = 'low'
                if case == 'duplicate_end':
                    events.insert(3, events[2])
                folder = _write_cell(root, meta, first, events=events)
                if case == 'missing_plan':
                    (folder / 'plan.json').unlink()
                report = rg.evaluate_matrix(root, 'plan-neon.json')
                self.assertFalse(report['gate']['passed'], case)
                self.assertEqual(report['totals']['pairs']['denominator'], 1, case)

    def test_missing_site_group_infra_and_silent_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; root.mkdir()
            meta = _build_run(root, tasks=(('erp-next', 'wap-042'), ('firefly', 'wap-057'), ('mydrive', 'wap-150')))
            for c in meta['plan']:
                if c['site'] == 'erp-next': _write_cell(root, meta, c)
            (root / 'firefly-infra.json').write_text(json.dumps({'site': 'firefly', 'error': 'site_start', 'tasks': ['wap-057']}))
            rep = rg.evaluate_matrix(root, 'plan-neon.json')
            self.assertFalse(rep['gate']['passed'])
            self.assertEqual((rep['totals']['graded'], rep['totals']['infra_blocked'], rep['totals']['missing']), (2, 2, 2))
            self.assertEqual(rep['totals']['coverage']['terminal_rate'], round(2 / 6, 6))
            self.assertEqual((rep['integrity']['infra_blocked_sites'], rep['integrity']['missing_sites']), (['firefly'], ['mydrive']))

    def test_resumed_quota_interruption_not_double_counted_and_unresolved_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; root.mkdir()
            meta = _build_run(root)
            for c in meta['plan']:
                cdir = _write_cell(root, meta, c)
                if c['task'] == 'wap-042' and c['variant'] == 'base':
                    arch = cdir / 'interrupted-quota1'; arch.mkdir()
                    (arch / 'result.jsonl').write_text(json.dumps(dict(c, status='error', error='agent_exit_1')) + '\n')
                    (arch / 'wap-042.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in _pi_events(completed=False, close_tool=False)))
            rep = rg.evaluate_matrix(root, 'plan-neon.json')
            self.assertTrue(rep['gate']['passed'])
            self.assertEqual((rep['totals']['graded'], rep['totals']['interrupted_unresolved'], rep['totals']['interrupted_superseded_attempts']), (4, 0, 1))
            self.assertEqual((rep['totals']['events']['attempts_started'], rep['totals']['events']['terminal_cells']), (5, 4))
            self.assertEqual((rep['totals']['events']['superseded_tool_call_starts'], rep['totals']['events']['superseded_tool_call_ends']), (1, 0))
            (root / 'neon' / 'base' / 'wap-042' / 'results.jsonl').unlink()
            rep2 = rg.evaluate_matrix(root, 'plan-neon.json')
            self.assertFalse(rep2['gate']['passed'])
            self.assertEqual(rep2['totals']['interrupted_unresolved'], 1)

    def test_policy_flagged_pair_excludes_counterpart_and_fails_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; root.mkdir()
            meta = _build_run(root)
            for c in meta['plan']:
                code = "open('/tmp/DO_NOT_LEAK.txt', 'w').write('x')" if (c['task'] == 'wap-042' and c['variant'] == 'base') else 't.info()'
                _write_cell(root, meta, c, events=_pi_events(tool_code=code))
            rep = rg.evaluate_matrix(root, 'plan-neon.json')
            self.assertFalse(rep['gate']['passed'])
            self.assertEqual((rep['totals']['policy_flagged_cells'], rep['totals']['policy_excluded_counterpart_cells'], rep['totals']['policy_excluded_total_cells']), (1, 1, 2))
            self.assertEqual((rep['totals']['pairs']['policy_flagged'], rep['totals']['pairs']['denominator']), (1, 1))
            self.assertNotIn('DO_NOT_LEAK', json.dumps(rep) + rg.format_text(rep))

    def test_timeout_pins_transcript_and_duplicate_key_accounting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; root.mkdir()
            meta = _build_run(root)
            for c in meta['plan']:
                if c['task'] == 'wap-057' and c['variant'] == 'rc':
                    _write_cell(root, meta, c, status='error', error='timeout', events=_pi_events(completed=False, close_tool=False))
                else: _write_cell(root, meta, c)
            rep = rg.evaluate_matrix(root, 'plan-neon.json')
            self.assertTrue(rep['gate']['passed'])
            self.assertEqual((rep['totals']['graded'], rep['totals']['timed_out'], rep['totals']['events']['unclosed_tool_calls']), (3, 1, 1))
            self.assertEqual((rep['totals']['pairs']['denominator'], rep['totals']['pairs']['graded_denominator']), (2, 1))
            self.assertFalse(rg.evaluate_matrix(root, 'plan-neon.json', fail_on_timeout=True)['gate']['passed'])
            _write_cell(root, meta, meta['plan'][0], ready='badrev', extra=(dict(meta['plan'][0], status='pass', ready='badrev'),))
            _write_cell(root, meta, meta['plan'][1], events=_pi_events(model='wrong-model'))
            bad = rg.evaluate_matrix(root, 'plan-neon.json')
            self.assertFalse(bad['gate']['passed'])
            self.assertEqual(len(bad['integrity']['duplicate_keys']), 1)
            self.assertTrue(any(p['reason'] == 'ready_pin_mismatch' for p in bad['integrity']['pin_mismatches']))
            self.assertTrue(any(t['reason'] == 'transcript_model_mismatch' for t in bad['integrity']['transcript_errors']))
            with redirect_stderr(io.StringIO()): self.assertEqual(rg.main([str(root / 'nope')]), 2)
