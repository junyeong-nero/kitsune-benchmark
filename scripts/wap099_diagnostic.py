"""Opt-in offline secondary diagnostic for wap-099 answers (#203).

Compares one answer from stdin against whole-string templates built from
explicitly supplied --service, --version, and --owner values. Non-official:
does not touch official tasks, grades, historical metrics, or runner behavior.
"""
from __future__ import annotations

import argparse
import json
import sys


def _normalize(text: str) -> str:
    raw = text.strip()
    if not raw or '\n' in raw or '\r' in raw:
        return ''
    return ' '.join(raw.split()).casefold()


def allowed_templates(service: str, version: str, owner: str) -> tuple[str, frozenset[str]]:
    s, v, o = _normalize(service), _normalize(version), _normalize(owner)
    if not (s and v and o):
        raise ValueError('service, version, and owner must be non-empty single-line strings')
    canonical = f'{s} {v}; {o}'
    vers = (f'{s} {v}', f'{s} ({v})')
    seps = (', owned by ', '; owned by ', ' - owned by ', ' — owned by ', ' owned by ', ' is owned by ')
    forms = {canonical, f'{s} ({v}); {o}', *(f'{sv}{sep}{o}' for sv in vers for sep in seps)}
    return canonical, frozenset(forms)


def check_answer(answer: str, service: str, version: str, owner: str) -> dict:
    canonical, forms = allowed_templates(service, version, owner)
    norm = _normalize(answer)
    if norm.startswith('`') and norm.endswith('`'):
        norm = norm[1:-1]
    if norm not in forms and norm.endswith('.') and not norm.endswith('..'):
        norm = norm[:-1].rstrip()
    if norm == canonical:
        kind = 'canonical'
    elif norm in forms:
        kind = 'normalized'
    else:
        kind = 'mismatch'
    return {'diagnostic': 'wap-099-secondary-offline', 'non_official': True, 'match': kind != 'mismatch', 'kind': kind}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='Opt-in offline secondary diagnostic for wap-099 (#203).')
    p.add_argument('--service', required=True)
    p.add_argument('--version', required=True)
    p.add_argument('--owner', required=True)
    args = p.parse_args(argv)
    try:
        result = check_answer(sys.stdin.read(), args.service, args.version, args.owner)
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
