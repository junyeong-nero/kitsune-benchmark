#!/usr/bin/env python3
"""CLI for previewing and executing scoped Docker teardown from a persisted run ledger.

Usage:
    python3 scripts/docker_teardown.py --ledger PATH --run-id RUN_ID [--dry-run] [--json]
                                       [--site-stop-cmd "CMD {site}"]

Only resources recorded in the ledger for the matching `run_id` AND verified via live Docker
labels (`kitsune-benchmark.managed=true`, `kitsune-benchmark.run-id=<RUN_ID>`) are eligible for
removal. Pre-existing resources, shared images, and unlabeled or mismatched resources are never
deleted. Missing, unreadable, corrupt, schema-invalid, or `run_id`-mismatched ledgers fail closed
with exit status 2.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Callable, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from framework.docker_cleanup import (  # noqa: E402
    DockerClient,
    SubprocessDockerClient,
    TeardownReport,
    UnsafeDockerCommandError,
    build_site_stopper,
    teardown_from_ledger,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Preview or execute scoped Docker teardown for a single benchmark run.'
    )
    parser.add_argument(
        '--ledger',
        required=True,
        type=Path,
        help='Path to the persisted run ledger JSON file.',
    )
    parser.add_argument(
        '--run-id',
        required=True,
        help='Expected run ID; must match the ledger run_id or teardown fails closed.',
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Preview planned teardown without executing any mutating Docker or site-stop commands.',
    )
    parser.add_argument(
        '--json',
        dest='as_json',
        action='store_true',
        help='Emit machine-readable JSON output.',
    )
    parser.add_argument(
        '--site-stop-cmd',
        default=None,
        help='Optional command template to stop each started site first (use {site} placeholder). '
             'Omit to skip site stopping when handled externally.',
    )
    return parser


def _emit(report: TeardownReport, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(report.format_text())


def main(
    argv: Sequence[str] | None = None,
    *,
    client: DockerClient | None = None,
    site_stopper: Callable[[str], None] | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    resolved_stopper = site_stopper
    if resolved_stopper is None and args.site_stop_cmd is not None:
        try:
            resolved_stopper = build_site_stopper(args.site_stop_cmd)
        except (ValueError, UnsafeDockerCommandError) as exc:
            report = TeardownReport(
                run_id=str(args.run_id),
                dry_run=bool(args.dry_run),
                fail_closed=True,
                fail_closed_reason=f'invalid --site-stop-cmd: {exc}',
            )
            _emit(report, as_json=args.as_json)
            return 2

    docker_client = client if client is not None else SubprocessDockerClient()
    report = teardown_from_ledger(
        args.ledger,
        args.run_id,
        docker_client,
        site_stopper=resolved_stopper,
        dry_run=args.dry_run,
    )
    _emit(report, as_json=args.as_json)
    if report.fail_closed:
        return 2
    if report.has_errors:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
