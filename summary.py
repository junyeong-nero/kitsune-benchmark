"""Export public numeric metrics from a private results.jsonl (or summarize an exported CSV)."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median

FIELDS = ('harness','model','split','task','arm','status','score','agent_seconds','tool_calls','tool_errors','input','cached_input','output',
          'error','usage_source')  # the last two are absent from CSVs exported before #174/#175
TOKENS = ('input','cached_input','output')


def metrics(row):
    tokens = row.get('tokens') or {}
    return {**{k: row.get(k) for k in FIELDS[:9]}, 'tool_errors': len(row.get('tool_errors') or []),
            **{k: tokens.get(k) for k in TOKENS}, 'error': row.get('error'), 'usage_source': row.get('usage_source')}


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
        times = [float(r['agent_seconds']) for r in group if r['agent_seconds'] not in ('', None)]
        usage = [r for r in group if r['input'] not in ('', None)
                 and (args.include_partial_usage or r.get('usage_source') != 'partial_stream')]
        outcomes = Counter(map(outcome, group))
        known = 'error' in group[0]  # a CSV exported before the error column cannot tell a timeout from an error
        print(*key, dict(outcomes), 'timeouts:', outcomes['timeout'] if known else '-',
              'input:', sum(int(r['input']) for r in usage), 'usage receipts:', len(usage),
              'median seconds:', median(times) if times else '-')


if __name__ == '__main__': main()
