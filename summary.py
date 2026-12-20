"""Export public numeric metrics from a private results.jsonl (or summarize an exported CSV)."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median

COMPLIANCE_FIELDS = (
    'compliance_status', 'policy_review_required',
    'eval_confirmed', 'eval_attempted', 'eval_indeterminate',
    'fs_confirmed', 'fs_attempted', 'fs_indeterminate',
)
FIELDS = ('harness','model','split','task','arm','status','score','agent_seconds','tool_calls','tool_errors','input','cached_input','output',
          'error','usage_source', *COMPLIANCE_FIELDS)  # trailing columns are absent from older exported CSVs
TOKENS = ('input','cached_input','output')


def metrics(row):
    tokens = row.get('tokens') or {}
    comp = row.get('compliance') or {}
    counts = comp.get('counts') or {}
    ev = counts.get('page_evaluation') or {}
    fs = counts.get('filesystem') or {}
    return {**{k: row.get(k) for k in FIELDS[:9]}, 'tool_errors': len(row.get('tool_errors') or []),
            **{k: tokens.get(k) for k in TOKENS}, 'error': row.get('error'), 'usage_source': row.get('usage_source'),
            'compliance_status': comp.get('status'),
            'policy_review_required': comp.get('policy_review_required'),
            'eval_confirmed': ev.get('confirmed'),
            'eval_attempted': ev.get('attempted'),
            'eval_indeterminate': ev.get('indeterminate'),
            'fs_confirmed': fs.get('confirmed'),
            'fs_attempted': fs.get('attempted'),
            'fs_indeterminate': fs.get('indeterminate')}


def flagged(row):
    val = row.get('policy_review_required')
    if isinstance(val, bool):
        return val
    return str(val or '').strip().lower() in ('true', '1', 'yes')


def outcome(row):
    """The status, with a timeout (status 'error', error 'timeout') counted apart from other errors."""
    return 'timeout' if row['status'] == 'error' and row.get('error') == 'timeout' else row['status']


def export(rows, path):
    with path.open('x', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator='\n')
        writer.writeheader(); writer.writerows(metrics(r) for r in rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path); p.add_argument('--csv', type=Path)
    p.add_argument('--include-partial-usage', action='store_true',
                   help='count usage summed from the stream of a cell without a result event (a timeout) in input and receipts')
    p.add_argument('--exclude-flagged', action='store_true',
                   help='exclude cells flagged for policy review (policy_review_required) from aggregated summary metrics')
    args = p.parse_args()
    if args.source.suffix == '.csv':
        if args.csv: p.error('--csv requires a results.jsonl source')
        with args.source.open() as f: rows = list(csv.DictReader(f))
    else:
        raw = [json.loads(line) for line in args.source.read_text().splitlines() if line.strip()]
        if args.csv: export(raw, args.csv)
        rows = list(map(metrics, raw))
    groups = defaultdict(list)
    for r in rows: groups[r['harness'], r['arm']].append(r)
    for key, group in groups.items():
        n_flagged = sum(flagged(r) for r in group)
        active = [r for r in group if not flagged(r)] if args.exclude_flagged else group
        times = [float(r['agent_seconds']) for r in active if r['agent_seconds'] not in ('', None)]
        usage = [r for r in active if r['input'] not in ('', None)
                 and (args.include_partial_usage or r.get('usage_source') != 'partial_stream')]
        outcomes = Counter(map(outcome, active))
        known = 'error' in group[0]  # a CSV exported before the error column cannot tell a timeout from an error
        extra = (('policy_review:', n_flagged, '(excluded)') if args.exclude_flagged else ('policy_review:', n_flagged)) if n_flagged else ()
        print(*key, dict(outcomes), 'timeouts:', outcomes['timeout'] if known else '-',
              'input:', sum(int(r['input']) for r in usage), 'usage receipts:', len(usage),
              'median seconds:', median(times) if times else '-', *extra)


if __name__ == '__main__': main()
