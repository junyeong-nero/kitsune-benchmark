#!/usr/bin/env python3
"""CLI for the resumable serial per-site WebArena-Pro benchmark runner (#199, #218).

Usage:
    python3 scripts/serial_benchmark.py --out runs/serial-01 --dry-run [--json]
    python3 scripts/serial_benchmark.py --out runs/serial-01 --task wap-001 --arm kitsune --repeats 2
    python3 scripts/serial_benchmark.py --resume runs/serial-01 [--dry-run] [--retry-timeouts]

Exit codes:
    0   - Dry-run preview succeeded or all planned cells completed cleanly.
    2   - Fail-closed error (invalid arguments, manifest/config/pin mismatch, unsafe site command,
          infrastructure error, non-timeout agent error, or Docker teardown failure).
    130 - Interrupted by SIGTERM/SIGINT (after scoped per-site Docker teardown).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import benchmark  # noqa: E402
from framework import docker_cleanup as dc  # noqa: E402
from framework import family  # noqa: E402
from framework import serial_runner as sr  # noqa: E402


def _parse_pins(raw_pins: Sequence[str] | None) -> dict[str, str]:
    pins: dict[str, str] = {}
    for item in raw_pins or ():
        if '=' not in item:
            raise ValueError(f'invalid --pin value {item!r}: expected key=value')
        key, value = item.split('=', 1)
        clean_key = key.strip()
        clean_value = value.strip()
        if not clean_key or not clean_value:
            raise ValueError(f'invalid --pin value {item!r}: key and value must be non-empty')
        if any(ch in clean_value for ch in ('\n', '\r', '\x00')):
            raise ValueError(f'invalid --pin value for {clean_key!r}: control characters are not allowed')
        pins[clean_key] = clean_value
    return pins


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f'must be an integer, got {value!r}') from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError(f'must be >= 1, got {parsed}')
    return parsed


def build_parser(tasks: Sequence[Mapping[str, Any]] | None = None) -> argparse.ArgumentParser:
    task_pool = list(benchmark.TASKS if tasks is None else tasks)
    task_ids = [str(t['id']) for t in task_pool]
    parser = argparse.ArgumentParser(
        description='Run or resume a serial per-site WebArena-Pro benchmark matrix with scoped Docker teardown.'
    )
    parser.add_argument(
        '--out',
        type=Path,
        default=None,
        help='New private run directory (cannot be combined with --resume).',
    )
    parser.add_argument(
        '--resume',
        type=Path,
        default=None,
        help='Existing run directory to strictly validate and resume (cannot be combined with --out).',
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Emit site-grouped plan, resume classification, and Docker teardown preview with zero mutations.',
    )
    parser.add_argument(
        '--json',
        dest='as_json',
        action='store_true',
        help='Emit machine-readable JSON output.',
    )
    parser.add_argument(
        '--model',
        default=None,
        help=f'Pi model pattern (default for new runs: {benchmark.DEFAULT_MODEL}).',
    )
    parser.add_argument(
        '--harness',
        default=None,
        choices=list(benchmark.MODELS),
        help='Agent harness (default for new runs: pi).',
    )
    parser.add_argument(
        '--task',
        action='append',
        choices=task_ids,
        default=None,
        help='Only these tasks (repeatable).',
    )
    parser.add_argument(
        '--arm',
        action='append',
        choices=list(benchmark.DEFAULT_ARMS),
        default=None,
        help='Only these browser arms (repeatable).',
    )
    parser.add_argument(
        '--repeats',
        type=_positive_int,
        default=None,
        help='Number of repeats per task/arm with counterbalanced arm rotation (default for new runs: 1).',
    )
    parser.add_argument(
        '--pin',
        action='append',
        default=None,
        metavar='KEY=VALUE',
        help='Build/tool/browser pin recorded in manifest and verified on resume (repeatable).',
    )
    parser.add_argument(
        '--site-start-cmd',
        default=None,
        help='Optional command template to start each site (supports {site} and {labels} placeholders).',
    )
    parser.add_argument(
        '--site-stop-cmd',
        default=None,
        help='Optional command template to stop each site on teardown (supports {site} placeholder).',
    )
    parser.add_argument(
        '--retry-timeouts',
        action='store_true',
        help='On resume, archive and rerun completed timeout cells instead of skipping them.',
    )
    return parser


def _emit_error(message: str, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps({'ok': False, 'exit_code': 2, 'error': message}, indent=2))
    else:
        print(f'error: {message}', file=sys.stderr)


def _emit_result(result: sr.SerialRunResult, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(result.format_text())


def _validate_live_env(arms: Sequence[str]) -> str | None:
    used = set(arms)
    required = ['BENCH_WAP_CORE']
    if os.getenv('BENCH_WAP_SSH'):
        required.append('BENCH_WAP_SCRIPT')
    if 'kitsune' in used:
        required.append('BENCH_KITSUNE_CHECKOUT')
    if used & set(family.ARMS):
        required.append('BENCH_FAMILY_ROOT')
    for key in required:
        if not os.getenv(key):
            return f'set {key} first (see README)'
    if 'kitsune' in used and not benchmark.kitsune_synced(os.environ['BENCH_KITSUNE_CHECKOUT']):
        return 'BENCH_KITSUNE_CHECKOUT: .venv does not match uv.lock; run `uv sync --locked` there first'
    return None


def main(
    argv: Sequence[str] | None = None,
    *,
    tasks: Sequence[Mapping[str, Any]] | None = None,
    docker_client: dc.DockerClient | None = None,
    site_starter: sr.SiteStarter | None = None,
    site_stopper: sr.SiteStopper | None = None,
    cell_executor: sr.CellExecutor | None = None,
) -> int:
    task_pool = list(benchmark.TASKS if tasks is None else tasks)
    parser = build_parser(task_pool)
    args = parser.parse_args(argv)

    if args.out is not None and args.resume is not None:
        _emit_error('cannot specify both --out and --resume', as_json=args.as_json)
        return 2

    try:
        explicit_pins = _parse_pins(args.pin)
    except ValueError as exc:
        _emit_error(str(exc), as_json=args.as_json)
        return 2

    resolved_starter = site_starter
    if resolved_starter is None and args.site_start_cmd is not None:
        try:
            resolved_starter = sr.build_site_starter(args.site_start_cmd)
        except (ValueError, dc.UnsafeDockerCommandError) as exc:
            _emit_error(f'invalid --site-start-cmd: {exc}', as_json=args.as_json)
            return 2

    resolved_stopper = site_stopper
    if resolved_stopper is None and args.site_stop_cmd is not None:
        try:
            resolved_stopper = dc.build_site_stopper(args.site_stop_cmd)
        except (ValueError, dc.UnsafeDockerCommandError) as exc:
            _emit_error(f'invalid --site-stop-cmd: {exc}', as_json=args.as_json)
            return 2

    selected_tasks: list[Mapping[str, Any]] | None = None
    if args.task is not None:
        chosen_ids = set(args.task)
        selected_tasks = [t for t in task_pool if str(t['id']) in chosen_ids]

    if args.resume is not None:
        resume_pins = sr.collect_pins(explicit_pins)
        # Validate live environment only for actual default execution.
        if not args.dry_run and cell_executor is None:
            try:
                manifest_preview = sr.RunManifest.load(args.resume)
            except sr.ManifestValidationError as exc:
                _emit_error(str(exc), as_json=args.as_json)
                return 2
            env_err = _validate_live_env(manifest_preview.config['arms'])
            if env_err:
                _emit_error(env_err, as_json=args.as_json)
                return 2

        try:
            result = sr.run_serial(
                resume_dir=args.resume,
                tasks=selected_tasks,
                arms=args.arm,
                model=args.model,
                harness=args.harness,
                repeats=args.repeats,
                pins=resume_pins,
                strict_pins=False,
                retry_timeouts=args.retry_timeouts,
                dry_run=args.dry_run,
                docker_client=docker_client,
                site_starter=resolved_starter,
                site_stopper=resolved_stopper,
                cell_executor=cell_executor,
            )
        except (sr.SerialRunnerError, ValueError, dc.DockerCleanupError) as exc:
            _emit_error(str(exc), as_json=args.as_json)
            return 2
        _emit_result(result, as_json=args.as_json)
        return result.exit_code

    eff_tasks = selected_tasks if selected_tasks is not None else task_pool
    eff_arms = list(args.arm) if args.arm is not None else list(benchmark.DEFAULT_ARMS)
    eff_model = args.model or benchmark.DEFAULT_MODEL
    eff_harness = args.harness or 'pi'
    eff_repeats = args.repeats if args.repeats is not None else 1
    eff_pins = sr.collect_pins(explicit_pins)
    out_dir = args.out
    if out_dir is None and not args.dry_run:
        out_dir = Path('runs') / f'serial-{time.strftime("%Y%m%d-%H%M%S")}'

    if not args.dry_run and cell_executor is None:
        env_err = _validate_live_env(eff_arms)
        if env_err:
            _emit_error(env_err, as_json=args.as_json)
            return 2

    try:
        result = sr.run_serial(
            out_dir=out_dir,
            tasks=eff_tasks,
            arms=eff_arms,
            model=eff_model,
            harness=eff_harness,
            repeats=eff_repeats,
            pins=eff_pins,
            retry_timeouts=args.retry_timeouts,
            dry_run=args.dry_run,
            docker_client=docker_client,
            site_starter=resolved_starter,
            site_stopper=resolved_stopper,
            cell_executor=cell_executor,
        )
    except (sr.SerialRunnerError, ValueError, dc.DockerCleanupError) as exc:
        _emit_error(str(exc), as_json=args.as_json)
        return 2
    _emit_result(result, as_json=args.as_json)
    return result.exit_code


if __name__ == '__main__':
    raise SystemExit(main())
