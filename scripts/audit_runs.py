"""Offline backfill compliance audit for benchmark run transcripts (#217).

Recursively discovers flat and nested benchmark run transcripts, audits them with
``framework.transcript.summarize`` / ``framework.compliance``, and emits strictly
sanitized diagnostics only (never raw transcripts, arguments, code, commands,
URLs, file paths from transcripts, host absolute paths, cookies, or page data).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import io
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from framework import compliance, transcript

HARNESSES = ('pi', 'claude', 'codex')
KNOWN_ARMS = (
    'chrome-devtools',
    'playwright',
    'kitsune',
    'mozilla',
    'egolite',
    'dh1011',
    'aside',
)
TRANSCRIPT_NAME_RE = re.compile(r'^\d+-(pi|claude|codex)-(.+)\.jsonl$')
SKIP_RESULTS_SUFFIXES = ('-merged.jsonl', '-valid.jsonl')

CSV_FIELDS = (
    'cohort',
    'cell',
    'task',
    'arm',
    'harness',
    'status',
    'score',
    'compliance_status',
    'policy_review_required',
    'eval_confirmed',
    'eval_attempted',
    'eval_indeterminate',
    'fs_confirmed',
    'fs_attempted',
    'fs_indeterminate',
    'null_device_exceptions',
    'invalid_json_lines',
    'anomalies',
)


def _load_results_file(path: Path) -> list[dict]:
    """Read valid JSON-object rows from a results.jsonl file without crashing."""
    rows: list[dict] = []
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return rows
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def _parse_transcript_filename(path: Path) -> tuple[str | None, str | None, str | None]:
    """Infer (harness, task, arm) from a standard `<NNN>-<harness>-<task>-<arm>.jsonl` name."""
    m = TRANSCRIPT_NAME_RE.match(path.name)
    if not m:
        return None, None, None
    harness, rest = m.group(1), m.group(2)

    # Prefer matching known arms (longest first, e.g. chrome-devtools before shorter names).
    for arm in sorted(KNOWN_ARMS, key=len, reverse=True):
        suffix = f'-{arm}'
        if rest.endswith(suffix) and len(rest) > len(suffix):
            return harness, rest[:-len(suffix)], arm

    # Fallback: check if parent directory name matches the arm suffix.
    parent_name = path.parent.name
    if parent_name and rest.endswith(f'-{parent_name}') and len(rest) > len(parent_name) + 1:
        return harness, rest[:-(len(parent_name) + 1)], parent_name

    # Fallback: wap-<digits>-<arm> or split on last hyphen.
    wap_match = re.match(r'^(wap-\d+)-(.+)$', rest)
    if wap_match:
        return harness, wap_match.group(1), wap_match.group(2)

    if '-' in rest:
        task, arm = rest.rsplit('-', 1)
        return harness, task, arm
    return harness, rest, None


def _sniff_harness(events: list[dict]) -> str | None:
    """Detect transcript harness format ('pi' | 'claude' | 'codex') from parsed event dicts."""
    pi_types = {'session', 'message_end', 'tool_execution_start', 'tool_execution_end',
                'turn_end', 'agent_end', 'agent_settled', 'auto_retry_end'}
    claude_types = {'system', 'assistant', 'user', 'result'}
    codex_types = {'thread.started', 'turn.started', 'turn.completed', 'turn.failed',
                   'item.started', 'item.completed'}

    for ev in events:
        etype = ev.get('type')
        if etype in pi_types:
            return 'pi'
        if etype in codex_types:
            return 'codex'
        if etype in claude_types:
            return 'claude'
    return None


def _looks_like_results_jsonl(events: list[dict]) -> bool:
    """Return True if parsed JSONL dicts look like benchmark results rows, not transcripts."""
    if not events:
        return False
    sample = events[:10]
    return all(
        'type' not in ev and {'task', 'arm', 'status'}.issubset(ev.keys())
        for ev in sample
    )


def _read_transcript_events(path: Path) -> tuple[list[dict], list[str], int, list[str]]:
    """Read a transcript JSONL file safely.

    Returns (events, clean_json_lines, invalid_json_lines, anomalies).
    """
    anomalies: list[str] = []
    try:
        raw = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return [], [], 0, ['unreadable_file']

    if not raw.strip():
        return [], [], 0, ['empty_transcript']

    events: list[dict] = []
    clean_lines: list[str] = []
    invalid_json_lines = 0
    non_object_lines = 0

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            invalid_json_lines += 1
            continue
        if not isinstance(obj, dict):
            non_object_lines += 1
            continue
        events.append(obj)
        clean_lines.append(stripped)

    if invalid_json_lines:
        anomalies.append('invalid_json_lines')
    if non_object_lines:
        anomalies.append('non_object_json_lines')
    if not events and not anomalies:
        anomalies.append('empty_transcript')
    return events, clean_lines, invalid_json_lines, anomalies


def _resolve_cohort_and_cell(root: Path, transcript_path: Path, task: str | None, arm: str | None) -> tuple[str, str]:
    """Derive relative cohort label and cohort-relative cell identifier (never absolute paths)."""
    rel = transcript_path.relative_to(root)
    parts = rel.parts
    root_label = root.resolve().name

    # Flat layout directly inside root: <root>/<NNN>-<harness>-<task>-<arm>.jsonl
    if len(parts) == 1:
        return root_label, transcript_path.stem

    # Determine if `root` itself is a cohort directory or a parent of multiple cohorts.
    root_is_cohort = (
        (task is not None and parts[0] == task)
        or (arm is not None and parts[0] == arm)
        or (root / 'results.jsonl').is_file()
        or (root / 'plan.json').is_file()
    )
    if root_is_cohort:
        cohort = root_label
        cell_parts = parts[:-1]
    elif task is not None and task in parts[:-1]:
        task_idx = parts[:-1].index(task)
        cohort = '/'.join(parts[:task_idx])
        cell_parts = parts[task_idx:-1]
    else:
        cohort = parts[0]
        cell_parts = parts[1:-1]

    cell = '/'.join(cell_parts) if cell_parts else transcript_path.stem
    return cohort, cell


def _audit_events(harness: str, clean_lines: list[str], events: list[dict]) -> tuple[dict, bool]:
    """Run framework.transcript.summarize with safe fallback to framework.compliance."""
    audit_fn = {
        'pi': compliance.audit_pi,
        'claude': compliance.audit_claude,
        'codex': compliance.audit_codex,
    }.get(harness)
    if audit_fn is None:
        return compliance.clean_report(), False

    if not clean_lines:
        return compliance.clean_report(), False

    try:
        summary = transcript.summarize(harness, '\n'.join(clean_lines))
        comp = summary.get('compliance')
        if isinstance(comp, dict) and 'counts' in comp:
            return comp, False
    except Exception:
        pass

    return audit_fn(events), True


def _sanitize_events(comp: dict) -> list[dict]:
    """Extract strictly sanitized event descriptors (`rule`, `status`, `kind`, `tool`)."""
    out: list[dict] = []
    for ev in comp.get('events') or ():
        if not isinstance(ev, dict):
            continue
        rule = ev.get('rule')
        status = ev.get('status')
        kind = ev.get('kind')
        tool = ev.get('tool')
        out.append({
            'rule': str(rule) if rule is not None else '',
            'status': str(status) if status is not None else '',
            'kind': str(kind) if kind is not None else '',
            'tool': str(tool) if tool is not None else '',
        })
    return out


def discover_and_audit(roots: list[Path]) -> dict:
    """Recursively discover transcripts under ``roots`` and return a sanitized audit report."""
    seen_files: set[Path] = set()
    records: list[dict] = []
    cohorts_seen: list[str] = []

    for root in roots:
        root = Path(root)
        if not root.exists():
            raise FileNotFoundError(f'root directory not found: {root.name}')
        if not root.is_dir():
            raise NotADirectoryError(f'root is not a directory: {root.name}')

        # First pass: index all results.jsonl files under this root.
        by_dir_transcript: dict[tuple[Path, str], dict] = {}
        by_resolved_transcript: dict[Path, tuple[int, dict]] = {}
        by_dir_task_arm: dict[tuple[Path, str, str], dict] = {}
        referenced_transcripts: set[Path] = set()

        all_jsonls = sorted(
            p for p in root.rglob('*.jsonl')
            if p.is_file() and not any(part.endswith('-runtime') for part in p.relative_to(root).parts[:-1])
        )

        for p in all_jsonls:
            if p.name != 'results.jsonl':
                continue
            rdir = p.parent.resolve()
            for row in _load_results_file(p):
                tname = row.get('transcript')
                if isinstance(tname, str) and tname:
                    by_dir_transcript[(rdir, tname)] = row
                    candidate = (p.parent / tname).resolve()
                    if candidate.is_file():
                        referenced_transcripts.add(candidate)
                        try:
                            dist = len(candidate.relative_to(rdir).parts)
                        except ValueError:
                            dist = 999999
                        prev = by_resolved_transcript.get(candidate)
                        if prev is None or dist <= prev[0]:
                            by_resolved_transcript[candidate] = (dist, row)
                rtask, rarm = row.get('task'), row.get('arm')
                if isinstance(rtask, str) and isinstance(rarm, str):
                    by_dir_task_arm[(rdir, rtask, rarm)] = row

        # Second pass: audit each transcript .jsonl file.
        for p in all_jsonls:
            if p.name == 'results.jsonl' or p.name.endswith(SKIP_RESULTS_SUFFIXES):
                continue
            resolved = p.resolve()
            if resolved in seen_files:
                continue

            fname_harness, fname_task, fname_arm = _parse_transcript_filename(p)
            is_standard_name = fname_harness is not None
            is_referenced = resolved in referenced_transcripts

            # Match results row: same directory by filename, then resolved relative transcript path,
            # then same/ancestor dir by (task, arm).
            pdir = p.parent.resolve()
            resolved_entry = by_resolved_transcript.get(resolved)
            res_row = by_dir_transcript.get((pdir, p.name)) or (resolved_entry[1] if resolved_entry else None)
            if res_row is None and fname_task and fname_arm:
                cur = p.parent.resolve()
                root_resolved = root.resolve()
                while True:
                    res_row = by_dir_task_arm.get((cur, fname_task, fname_arm))
                    if res_row is not None or cur == root_resolved or cur.parent == cur:
                        break
                    cur = cur.parent

            events, clean_lines, invalid_json_lines, anomalies = _read_transcript_events(p)

            # Skip non-transcript JSONL files (e.g. standalone results or unreferenced non-transcript artifacts).
            if not is_referenced and not is_standard_name and (
                _looks_like_results_jsonl(events) or _sniff_harness(events) is None
            ):
                continue

            harness = (
                (res_row.get('harness') if isinstance(res_row, dict) else None)
                or fname_harness
                or _sniff_harness(events)
                or 'unknown'
            )
            task = (
                (res_row.get('task') if isinstance(res_row, dict) else None)
                or fname_task
                or p.parent.name
            )
            arm = (
                (res_row.get('arm') if isinstance(res_row, dict) else None)
                or fname_arm
                or 'unknown'
            )
            if harness not in HARNESSES:
                anomalies.append('unknown_harness')

            comp, used_fallback = _audit_events(harness, clean_lines, events)
            if used_fallback:
                anomalies.append('transcript_summary_fallback')

            counts = comp.get('counts') or {}
            ev_counts = counts.get('page_evaluation') or {}
            fs_counts = counts.get('filesystem') or {}
            exceptions = comp.get('exceptions') or {}

            cohort, cell = _resolve_cohort_and_cell(root, p, task, arm)
            if cohort not in cohorts_seen:
                cohorts_seen.append(cohort)

            seen_files.add(resolved)
            records.append({
                'cohort': cohort,
                'cell': cell,
                'task': task,
                'arm': arm,
                'harness': harness,
                'status': res_row.get('status') if isinstance(res_row, dict) else None,
                'score': res_row.get('score') if isinstance(res_row, dict) else None,
                'compliance_status': comp.get('status', 'clean'),
                'policy_review_required': bool(comp.get('policy_review_required', False)),
                'eval_confirmed': int(ev_counts.get('confirmed', 0)),
                'eval_attempted': int(ev_counts.get('attempted', 0)),
                'eval_indeterminate': int(ev_counts.get('indeterminate', 0)),
                'fs_confirmed': int(fs_counts.get('confirmed', 0)),
                'fs_attempted': int(fs_counts.get('attempted', 0)),
                'fs_indeterminate': int(fs_counts.get('indeterminate', 0)),
                'null_device_exceptions': int(exceptions.get('null_device', 0)),
                'invalid_json_lines': invalid_json_lines,
                'anomalies': anomalies,
                'events': _sanitize_events(comp),
            })

    records.sort(key=lambda r: (r['cohort'], r['arm'], r['task'], r['cell']))
    return _aggregate(records, cohorts_seen)


def _empty_counts() -> dict[str, dict[str, int]]:
    return {rule: {s: 0 for s in compliance.STATUSES} for rule in compliance.RULES}


def _aggregate(records: list[dict], cohorts_seen: list[str]) -> dict:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for rec in records:
        groups[(rec['cohort'], rec['arm'])].append(rec)

    totals_counts = _empty_counts()
    totals = {
        'cells_audited': len(records),
        'clean_cells': sum(1 for r in records if not r['policy_review_required']),
        'flagged_cells': sum(1 for r in records if r['policy_review_required']),
        'counts': totals_counts,
        'null_device_exceptions': sum(r['null_device_exceptions'] for r in records),
        'parse_anomaly_cells': sum(1 for r in records if r['anomalies']),
    }

    summary = []
    for (cohort, arm) in sorted(groups.keys()):
        group = groups[(cohort, arm)]
        g_counts = _empty_counts()
        flagged = []
        null_exc = 0
        for rec in group:
            g_counts['page_evaluation']['confirmed'] += rec['eval_confirmed']
            g_counts['page_evaluation']['attempted'] += rec['eval_attempted']
            g_counts['page_evaluation']['indeterminate'] += rec['eval_indeterminate']
            g_counts['filesystem']['confirmed'] += rec['fs_confirmed']
            g_counts['filesystem']['attempted'] += rec['fs_attempted']
            g_counts['filesystem']['indeterminate'] += rec['fs_indeterminate']
            null_exc += rec['null_device_exceptions']

            if rec['policy_review_required']:
                breakdown = Counter(
                    (e['rule'], e['status'], e['kind'], e['tool'])
                    for e in rec['events']
                )
                flagged.append({
                    'task': rec['task'],
                    'arm': rec['arm'],
                    'cell': rec['cell'],
                    'status': rec['status'],
                    'score': rec['score'],
                    'eval_confirmed': rec['eval_confirmed'],
                    'eval_attempted': rec['eval_attempted'],
                    'eval_indeterminate': rec['eval_indeterminate'],
                    'fs_confirmed': rec['fs_confirmed'],
                    'fs_attempted': rec['fs_attempted'],
                    'fs_indeterminate': rec['fs_indeterminate'],
                    'breakdown': [
                        {'rule': rule, 'status': st, 'kind': kind, 'tool': tool, 'count': cnt}
                        for (rule, st, kind, tool), cnt in sorted(breakdown.items())
                    ],
                })

        for rule in compliance.RULES:
            for st in compliance.STATUSES:
                totals_counts[rule][st] += g_counts[rule][st]

        summary.append({
            'cohort': cohort,
            'arm': arm,
            'cells_audited': len(group),
            'clean_cells': sum(1 for r in group if not r['policy_review_required']),
            'flagged_cells': len(flagged),
            'counts': g_counts,
            'null_device_exceptions': null_exc,
            'flagged': flagged,
        })

    return {
        'compliance_version': compliance.VERSION,
        'cohorts': sorted(cohorts_seen),
        'totals': totals,
        'summary': summary,
        'cells': records,
    }


def format_json(report: dict) -> str:
    return json.dumps(report, indent=2) + '\n'


def format_csv(report: dict) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator='\n')
    writer.writeheader()
    for rec in report['cells']:
        row = {k: rec.get(k) for k in CSV_FIELDS}
        row['anomalies'] = ';'.join(rec.get('anomalies') or ())
        writer.writerow(row)
    return buf.getvalue()


def format_text(report: dict) -> str:
    lines: list[str] = []
    totals = report['totals']
    tc = totals['counts']
    lines.append(
        f"Compliance Backfill Audit (v{report['compliance_version']}): "
        f"{totals['cells_audited']} cells audited, {totals['clean_cells']} clean, "
        f"{totals['flagged_cells']} review_required"
    )
    lines.append(
        f"Totals: page_evaluation C/A/I="
        f"{tc['page_evaluation']['confirmed']}/{tc['page_evaluation']['attempted']}/{tc['page_evaluation']['indeterminate']}, "
        f"filesystem C/A/I="
        f"{tc['filesystem']['confirmed']}/{tc['filesystem']['attempted']}/{tc['filesystem']['indeterminate']}, "
        f"null_device_exceptions={totals['null_device_exceptions']}, "
        f"parse_anomaly_cells={totals['parse_anomaly_cells']}"
    )
    lines.append('')
    lines.append('Summary by (cohort, arm):')
    for entry in report['summary']:
        ev = entry['counts']['page_evaluation']
        fs = entry['counts']['filesystem']
        lines.append(
            f"  {entry['cohort']} | {entry['arm']}: "
            f"audited={entry['cells_audited']} clean={entry['clean_cells']} flagged={entry['flagged_cells']} "
            f"eval={ev['confirmed']}/{ev['attempted']}/{ev['indeterminate']} "
            f"fs={fs['confirmed']}/{fs['attempted']}/{fs['indeterminate']} "
            f"null_dev={entry['null_device_exceptions']}"
        )

    flagged_entries = [e for e in report['summary'] if e['flagged']]
    lines.append('')
    if not flagged_entries:
        lines.append('Flagged cells: none')
    else:
        lines.append('Flagged cells (policy_review_required):')
        for entry in flagged_entries:
            lines.append(f"  [{entry['cohort']} | {entry['arm']}]")
            for item in entry['flagged']:
                raw_grade = item['status'] if item['status'] is not None else 'unknown'
                score_str = f" score={item['score']}" if item['score'] is not None else ''
                parts = ', '.join(
                    f"{b['rule']}:{b['status']}:{b['kind']}({b['tool']}x{b['count']})"
                    for b in item['breakdown']
                )
                lines.append(
                    f"    - {item['task']} ({item['cell']}) raw={raw_grade}{score_str} -> {parts}"
                )

    anomaly_cells = [r for r in report['cells'] if r['anomalies']]
    if anomaly_cells:
        lines.append('')
        lines.append('Parse anomalies:')
        for rec in anomaly_cells:
            lines.append(
                f"  - {rec['cohort']} | {rec['arm']} | {rec['task']} ({rec['cell']}): "
                f"{','.join(rec['anomalies'])} (invalid_json_lines={rec['invalid_json_lines']})"
            )

    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--root',
        action='append',
        required=True,
        type=Path,
        help='target run directory to audit recursively (repeatable)',
    )
    parser.add_argument(
        '--format',
        choices=('text', 'json', 'csv'),
        default='text',
        help='output format (default: text)',
    )
    parser.add_argument(
        '--out',
        type=Path,
        help='optional output file path (writes to stdout if omitted)',
    )
    args = parser.parse_args(argv)

    try:
        report = discover_and_audit(args.root)
    except (FileNotFoundError, NotADirectoryError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2

    formatter = {'text': format_text, 'json': format_json, 'csv': format_csv}[args.format]
    rendered = formatter(report)

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding='utf-8')
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
