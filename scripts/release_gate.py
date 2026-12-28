"""Offline integrity check for paired Kitsune/Pi WAP release manifests (#233)."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from framework import transcript


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def events(path):
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            if line.strip() == '# stderr':
                break
            if line.strip():
                yield json.loads(line)


def check_transcript(path, row, cell, counts, errors):
    log = list(events(path))
    starts, ends = (Counter(e['toolCallId'] for e in log if e['type'] == kind)
                    for kind in ('tool_execution_start', 'tool_execution_end'))
    counts.update(tool_call_starts=sum(starts.values()), tool_call_ends=sum(ends.values()),
                  unclosed_tool_calls=sum((starts - ends).values()))
    if ends - starts or any(n != 1 for n in starts.values()):
        errors.append('invalid_tool_events')
    actual = {f"{m['provider']}/{m['model']}:{m['thinkingLevel']}" for e in log
              if e['type'] == 'message_end' and (m := e['message'])['role'] == 'assistant'}
    if actual != {cell['model']}:
        errors.append('transcript_model_mismatch')
    summary = transcript.summarize('pi', path.read_text(encoding='utf-8').split('\n# stderr\n')[0])
    if row.get('error') != 'timeout' and (not summary['completed'] or starts != ends):
        errors.append('incomplete_transcript')
    if row['tool_calls'] != summary['tool_calls'] or row['tool_calls'] != sum(starts.values()):
        errors.append('tool_count_mismatch')
    for field in ('tokens', 'completed', 'usage_source', 'turns'):
        if field in row and row[field] != summary[field]:
            errors.append('receipt_mismatch')
    return any((r.get('compliance') or {}).get('policy_review_required') for r in (row, summary))


def evaluate_matrix(run_dir, plan_path=None, *, fail_on_timeout=False):
    root = Path(run_dir)
    meta = load(root / (plan_path or 'plan.json'))
    builds, models, plan = meta['builds'], meta['models'], meta['plan']
    if not plan or len(builds) != 2 or len({b['head'] for b in builds.values()}) != 2:
        raise ValueError('expected paired plan')
    if set(meta['python']) != set(builds) or len(set(meta['python'].values())) != 1:
        raise ValueError('python mismatch')
    for build in builds.values():
        if (not re.fullmatch('[0-9a-f]{40}', build['head']) or not re.fullmatch('[0-9a-f]{7,40}', build['revision'])
                or not build['head'].startswith(build['revision']) or build['porcelain'] != []):
            raise ValueError('invalid build')
    pins = {k: meta[k] for k in ('benchmark', 'core', 'pi', 'firefox')}
    if not all(pins.values()) or meta.get('benchmark_dirty'):
        raise ValueError('invalid pins')
    excluded = set()
    if plan_path and (root / 'plan.json').exists():
        excluded = set(load(root / 'plan.json')['models']) - set(models)
    totals, counts, pairs = Counter(), Counter(), defaultdict(dict)
    issues = defaultdict(list)
    sites, seen, paths = defaultdict(set), set(), set()
    for cell in plan:
        label, variant, site, task = (cell[k] for k in ('model_label', 'variant', 'site', 'task'))
        repeat = cell.get('repeat', 1)
        if not all(re.fullmatch(r'[A-Za-z0-9_-]+', s) for s in (label, variant, site, task)):
            raise ValueError('invalid cell')
        if type(repeat) is not int or repeat < 1 or cell['arm'] != 'kitsune' or cell['harness'] != 'pi':
            raise ValueError('unsupported cell')
        build = builds[variant]
        if cell['model'] != models[label] or cell['kitsune_revision'] != build['revision']:
            raise ValueError('plan pin mismatch')
        unit = (cell['model'], task, cell['arm'], repeat)
        folder = root / label / variant / task
        if 'repeat' in cell:
            folder /= f'r{repeat}'
        if (variant, unit) in seen or folder in paths:
            issues['duplicate_keys'].append(task)
            continue
        seen.add((variant, unit))
        paths.add(folder)
        archives = list(folder.glob('interrupted-*'))
        for archive in archives:
            for log in archive.glob('*.jsonl'):
                if log.name not in ('result.jsonl', 'results.jsonl'):
                    for evt in events(log):
                        if evt['type'] in ('tool_execution_start', 'tool_execution_end'):
                            counts['superseded_tool_call_' + evt['type'].split('_')[-1] + 's'] += 1
        path = folder / 'results.jsonl'
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []
        initial_errors = sum(map(len, issues.values()))
        if len(rows) > 1:
            issues['duplicate_keys'].append(task)
        row = rows[0] if rows else {}
        flagged = False
        counts['attempts_started'] += len(archives) + int(bool(rows) or (folder / (task + '.jsonl')).exists())
        if not rows:
            marker = root / f'{site}-infra.json'
            blocked = marker.is_file() and task in load(marker)['tasks']
            state = 'interrupted_unresolved' if folder.exists() else 'infra_blocked' if blocked else 'missing'
        elif row['status'] == 'infra_error':
            state = 'infra_blocked'
        elif row['status'] not in ('pass', 'fail') and row.get('error') != 'timeout':
            state = 'interrupted_unresolved'
        else:
            state = 'timed_out' if row.get('error') == 'timeout' else 'graded'
            img = meta['images'][site]
            local = folder / 'plan.json'
            snapshot = load(local) if local.is_file() else {}
            image_file = root / f'{site}-image.json'
            expected = dict(pins, benchmark_dirty=False, kitsune=build, image=img, cells=[cell])
            if (snapshot != expected or any(row.get(k) != v for k, v in cell.items()) or not img
                    or row.get('image') != img or not image_file.is_file() or load(image_file) != img):
                issues['pin_mismatches'].append({'task': task, 'reason': 'cell_pin_mismatch'})
            if row.get('ready') != build['revision']:
                issues['pin_mismatches'].append({'task': task, 'reason': 'ready_pin_mismatch'})
            if state == 'graded' and (row.get('error') or type(row.get('score')) not in (int, float)
                                      or not 0 <= row['score'] <= 1 or (row['score'] == 1) != (row['status'] == 'pass')):
                issues['invalid_grade'].append(task)
            log = folder / (task + '.jsonl')
            errors = []
            if row.get('transcript') != log.name or not log.is_file() or log.is_symlink():
                errors.append('missing_transcript')
            else:
                flagged = check_transcript(log, row, cell, counts, errors)
            issues['transcript_errors'].extend({'task': task, 'reason': e} for e in errors)
            totals['interrupted_superseded_attempts'] += len(archives)
        if sum(map(len, issues.values())) != initial_errors:
            state = 'invalid'
        totals[state] += 1
        sites[state].add(site)
        pairs[unit][variant] = (state, flagged, state == 'graded' and row.get('status') == 'pass')

    for file in root.rglob('results.jsonl'):
        parts = file.relative_to(root).parts
        if parts[0] not in excluded and file.parent not in paths and not any(s.startswith('interrupted-') for s in parts):
            issues['unexpected_results'].append('unexpected_cell')
    if {c['model_label'] for c in plan} != set(models):
        issues['invalid_plan'].append('missing_model')
    clean, fully_graded, policy = 0, 0, 0
    passed = Counter()
    for unit, outcomes in pairs.items():
        if set(outcomes) != set(builds):
            issues['invalid_plan'].append('unbalanced_pair')
            continue
        flagged = sum(flag for _, flag, _ in outcomes.values())
        if flagged:
            policy += 1
            totals['policy_flagged_cells'] += flagged
            totals['policy_excluded_counterpart_cells'] += len(builds) - flagged
        elif all(state in ('graded', 'timed_out') for state, _, _ in outcomes.values()):
            clean += 1
            fully_graded += all(state == 'graded' for state, _, _ in outcomes.values())
            for variant, (_, _, ok) in outcomes.items():
                passed[variant] += ok
    terminal = totals['graded'] + totals['timed_out']
    ok = not any(issues.values()) and clean == len(pairs) and not (fail_on_timeout and totals['timed_out'])
    counts['terminal_cells'] = terminal
    for key in ('tool_call_starts', 'tool_call_ends', 'superseded_tool_call_starts', 'superseded_tool_call_ends'):
        counts.setdefault(key, 0)
    for key in ('missing', 'infra_blocked', 'interrupted_unresolved', 'timed_out', 'graded', 'policy_flagged_cells'):
        totals.setdefault(key, 0)
    issues.update(missing_sites=sorted(sites['missing']), infra_blocked_sites=sorted(sites['infra_blocked']))
    return {'gate': {'passed': bool(ok)}, 'run': {'out_of_scope_model_dirs': sorted(excluded),
            'builds': {name: {'head': b['head'], 'tags': b['tags']} for name, b in builds.items()}},
            'totals': dict(totals, planned=len(plan), events=counts, policy_excluded_total_cells=policy * 2,
                           coverage={'terminal_rate': round(terminal / len(plan), 6)},
                           pairs=dict(planned=len(pairs), denominator=clean, graded_denominator=fully_graded,
                                      policy_flagged=policy, passes=passed)), 'integrity': dict(issues)}


def format_text(report):
    verdict = 'PASS' if report['gate']['passed'] else 'FAIL'
    return f'Release Matrix Gate: {verdict}\n' + json.dumps(report, indent=2) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', type=Path)
    parser.add_argument('--plan')
    parser.add_argument('--format', choices=('text', 'json'), default='text')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--fail-on-timeout', action='store_true')
    args = parser.parse_args(argv)
    try:
        report = evaluate_matrix(args.run_dir, args.plan, fail_on_timeout=args.fail_on_timeout)
        text = format_text(report) if args.format == 'text' else json.dumps(report) + '\n'
        if args.out:
            with args.out.open('x', encoding='utf-8') as stream:
                stream.write(text)
        else:
            sys.stdout.write(text)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        print('Invalid matrix evidence or output path', file=sys.stderr)
        return 2
    return 0 if report['gate']['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
