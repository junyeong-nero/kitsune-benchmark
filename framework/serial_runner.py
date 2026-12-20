"""Resumable serial per-site benchmark runner with scoped Docker lifecycle (#199, #218).

Runs planned WebArena-Pro cells grouped by `tuple(sorted(task['sites']))` so only the required
local site(s) for the current group are active at once. Persists an atomic (`0o600`) run manifest
(`manifest.json`), enforces strict compatible resume with failed-attempt preservation under
`failed_attempts/`, and delegates per-site Docker teardown to `framework.docker_cleanup.ScopedDockerLifecycle`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
from typing import Any, Callable, Mapping, Sequence

import benchmark
from framework import docker_cleanup as dc
from framework import runner

ROOT = Path(__file__).resolve().parents[1]

MANIFEST_VERSION = 1
MANIFEST_FILENAME = 'manifest.json'
RESULTS_FILENAME = 'results.jsonl'
FAILED_ATTEMPTS_DIR = 'failed_attempts'
DOCKER_LEDGERS_DIR = 'docker-ledgers'

CELL_STATUSES = frozenset({
    'pending',
    'in_progress',
    'completed',
    'failed_attempt',
    'infra_error',
    'stopped',
})
STOP_SIGNALS = dc.STOP_SIGNALS
_PROHIBITED_DOCKER_TOKENS = frozenset({'prune', 'rmi', 'image', 'system'})

CellExecutor = Callable[[dict[str, Any], dict[str, Any], Path, Path], dict[str, Any]]
SiteStarter = Callable[[str, dict[str, str], dict[str, str]], Mapping[str, Sequence[str]] | None]
SiteStopper = Callable[[str], None]


class SerialRunnerError(RuntimeError):
    """Base error for resumable serial runner failures."""


class ManifestValidationError(SerialRunnerError):
    """Raised when a run manifest is missing, unreadable, corrupt, or schema-invalid."""


class ResumeCompatibilityError(SerialRunnerError):
    """Raised when resume configuration or pins do not match the persisted run manifest."""


class DuplicateCellExecutionError(SerialRunnerError):
    """Raised if execution is attempted for a cell that is already completed."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_text(path: Path, payload: str, *, mode: int = 0o600) -> Path:
    """Atomically write UTF-8 text via temp file + fsync + os.replace with restricted permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}-', suffix='.tmp', dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            if os.name != 'nt' and hasattr(os, 'fchmod'):
                os.fchmod(handle.fileno(), mode)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name != 'nt' and not hasattr(os, 'fchmod'):
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
        if os.name != 'nt':
            os.chmod(path, mode)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


def _ensure_private_dir(path: Path, *, exist_ok: bool = True) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=exist_ok)
    if os.name != 'nt':
        os.chmod(path, 0o700)
    return path


def _git_head_sha(repo_dir: Path | str) -> str | None:
    try:
        proc = subprocess.run(
            ['git', '-C', str(repo_dir), 'rev-parse', 'HEAD'],
            shell=False,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    sha = proc.stdout.strip()
    return sha if sha and all(ch in '0123456789abcdefABCDEF' for ch in sha) else None


def _sanitize_pin_value(key: str, value: Any) -> str:
    if not isinstance(key, str) or not key.strip():
        raise ValueError('pin key must be a non-empty string')
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'pin value for {key!r} must be a non-empty string')
    if any(ch in value for ch in ('\n', '\r', '\x00')):
        raise ValueError(f'pin value for {key!r} must not contain control characters')
    return value.strip()


def collect_pins(
    explicit_pins: Mapping[str, str] | None = None,
    *,
    repo_root: Path = ROOT,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Collect sanitized build/version pins without leaking raw paths, tokens, or secrets."""
    source_env = os.environ if env is None else env
    pins: dict[str, str] = {}
    bench_sha = _git_head_sha(repo_root)
    pins['benchmark_sha'] = bench_sha or 'unknown'

    kitsune_checkout = source_env.get('BENCH_KITSUNE_CHECKOUT')
    if kitsune_checkout:
        pins['kitsune_sha'] = _git_head_sha(kitsune_checkout) or 'unknown'

    wap_core = source_env.get('BENCH_WAP_CORE')
    if wap_core:
        pins['wap_core_sha'] = _git_head_sha(wap_core) or 'unknown'

    if explicit_pins:
        for key, value in sorted(explicit_pins.items()):
            clean_key = key.strip() if isinstance(key, str) else ''
            pins[clean_key] = _sanitize_pin_value(clean_key, value)
    return dict(sorted(pins.items()))


def site_group_key(sites: Sequence[str]) -> str:
    """Return a deterministic, identifier-safe group key for a non-empty site sequence."""
    if not sites:
        raise ValueError('task must specify at least one site')
    normalized = sorted({dc.validate_identifier(site, 'site') for site in sites})
    key = '__'.join(normalized)
    return dc.validate_identifier(key, 'site_group')


def make_run_id(prefix: str = 'serial') -> str:
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    return dc.validate_identifier(f'{prefix}-{stamp}-{secrets.token_hex(4)}', 'run_id')


def make_cell_id(repeat: int, harness: str, task_id: str, arm: str) -> str:
    if type(repeat) is not int or repeat < 1:
        raise ValueError(f'repeat must be a positive integer, got {repeat!r}')
    raw = f'r{repeat:02d}-{harness}-{task_id}-{arm}'
    return dc.validate_identifier(raw, 'cell_id')


def transcript_filename(cell_id: str) -> str:
    return f'{dc.validate_identifier(cell_id, "cell_id")}.jsonl'


def _is_safe_run_filename(name: Any) -> bool:
    if not isinstance(name, str) or not name:
        return False
    if name in ('.', '..') or '/' in name or '\\' in name:
        return False
    return Path(name).name == name


def _resolve_run_child(run_dir: Path, name: Any) -> Path | None:
    """Resolve a direct child filename inside `run_dir`, rejecting traversal paths and symlinks."""
    if not _is_safe_run_filename(name):
        return None
    candidate = run_dir / name
    if candidate.is_symlink():
        return None
    try:
        if candidate.resolve().parent != run_dir.resolve():
            return None
    except OSError:
        return None
    return candidate


def group_run_id(run_id: str, site_group: str) -> str:
    return dc.validate_identifier(f'{run_id}-{site_group}', 'group_run_id')


def plan_serial_cells(
    tasks: Sequence[Mapping[str, Any]] | None = None,
    *,
    arms: Sequence[str] | None = None,
    model: str | None = None,
    harness: str = 'pi',
    repeats: int = 1,
    timeout: int = 600,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build the deterministic site-grouped serial plan and site-group summary.

    Tasks are grouped by `tuple(sorted(task['sites']))` in first-seen group order so only the
    required site(s) for one group are active at a time. Within each site group, counterbalanced
    arm rotation is preserved across tasks and repeats.
    """
    if type(repeats) is not int or repeats < 1:
        raise ValueError(f'repeats must be an integer >= 1, got {repeats!r}')
    if type(timeout) is not int or timeout < 1:
        raise ValueError(f'timeout must be an integer >= 1, got {timeout!r}')
    selected_tasks = list(benchmark.TASKS if tasks is None else tasks)
    if not selected_tasks:
        raise ValueError('at least one task is required')
    seen_task_ids: set[str] = set()
    for task in selected_tasks:
        raw_tid = task.get('id')
        if not isinstance(raw_tid, str) or not raw_tid.strip():
            raise ValueError(f'task id must be a non-empty string, got {raw_tid!r}')
        tid = dc.validate_identifier(raw_tid, 'task_id')
        if tid in seen_task_ids:
            raise ValueError(f'duplicate task id: {tid!r}')
        seen_task_ids.add(tid)

    raw_arms = list(benchmark.DEFAULT_ARMS if arms is None else arms)
    if not raw_arms:
        raise ValueError('at least one arm is required')
    seen_arms: set[str] = set()
    selected_arms: list[str] = []
    for arm in raw_arms:
        clean_arm = dc.validate_identifier(arm, 'arm')
        if clean_arm in seen_arms:
            raise ValueError(f'duplicate arm: {clean_arm!r}')
        seen_arms.add(clean_arm)
        selected_arms.append(clean_arm)

    chosen_model = model or benchmark.DEFAULT_MODEL
    if not isinstance(chosen_model, str) or not chosen_model.strip():
        raise ValueError('model must be a non-empty string')
    dc.validate_identifier(harness, 'harness')

    grouped_tasks: dict[tuple[str, ...], list[tuple[int, Mapping[str, Any]]]] = {}
    for task_index, task in enumerate(selected_tasks):
        sites = tuple(sorted({dc.validate_identifier(s, 'site') for s in task.get('sites') or ()}))
        if not sites:
            raise ValueError(f'task {task.get("id")!r} has no sites')
        grouped_tasks.setdefault(sites, []).append((task_index, task))

    site_groups: list[dict[str, Any]] = []
    cells: list[dict[str, Any]] = []
    order = 0
    for sites_tuple, indexed_tasks in grouped_tasks.items():
        group_key = site_group_key(sites_tuple)
        site_groups.append({
            'site_group': group_key,
            'sites': list(sites_tuple),
            'tasks': [str(t['id']) for _, t in indexed_tasks],
        })
        for repeat in range(1, repeats + 1):
            for task_index, task in indexed_tasks:
                start = (task_index + (repeat - 1)) % len(selected_arms)
                rotated_arms = selected_arms[start:] + selected_arms[:start]
                for arm in rotated_arms:
                    order += 1
                    task_id = str(task['id'])
                    cell_id = make_cell_id(repeat, harness, task_id, arm)
                    cells.append({
                        'cell_id': cell_id,
                        'order': order,
                        'repeat': repeat,
                        'site_group': group_key,
                        'sites': list(sites_tuple),
                        'harness': harness,
                        'model': chosen_model,
                        'task': task_id,
                        'split': str(task.get('split', '')),
                        'arm': arm,
                        'browser_mode': 'existing-profile' if arm in ('aside', 'egolite') else 'isolated',
                        'timeout': timeout,
                    })
    return cells, site_groups


def _default_cell_state(now: str | None = None) -> dict[str, Any]:
    return {
        'status': 'pending',
        'attempts': 0,
        'transcript': None,
        'result_status': None,
        'error': None,
        'infra': None,
        'archived_attempts': [],
        'updated_at': now or _utc_now_iso(),
    }


@dataclass
class RunManifest:
    """Persisted run manifest stored atomically (`0o600`) in `<run_dir>/manifest.json`."""

    run_id: str
    config: dict[str, Any]
    plan: list[dict[str, Any]]
    cells: dict[str, dict[str, Any]]
    version: int = MANIFEST_VERSION
    created_at: str = field(default_factory=_utc_now_iso)
    updated_at: str = field(default_factory=_utc_now_iso)

    @classmethod
    def create(
        cls,
        *,
        run_id: str,
        tasks: Sequence[Mapping[str, Any]],
        arms: Sequence[str],
        model: str,
        harness: str = 'pi',
        repeats: int = 1,
        pins: Mapping[str, str] | None = None,
        timeout: int = 600,
    ) -> RunManifest:
        rid = dc.validate_identifier(run_id, 'run_id')
        plan, site_groups = plan_serial_cells(
            tasks,
            arms=arms,
            model=model,
            harness=harness,
            repeats=repeats,
            timeout=timeout,
        )
        now = _utc_now_iso()
        config = {
            'model': model,
            'harness': harness,
            'arms': list(arms),
            'tasks': [str(t['id']) for t in tasks],
            'repeats': repeats,
            'site_groups': site_groups,
            'pins': dict(sorted((pins or {}).items())),
        }
        cells = {cell['cell_id']: _default_cell_state(now) for cell in plan}
        return cls(
            run_id=rid,
            config=config,
            plan=plan,
            cells=cells,
            created_at=now,
            updated_at=now,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'version': self.version,
            'run_id': self.run_id,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
            'config': self.config,
            'plan': self.plan,
            'cells': self.cells,
        }

    @classmethod
    def from_dict(cls, data: Any) -> RunManifest:
        if not isinstance(data, dict):
            raise ManifestValidationError('manifest root must be a JSON object')
        required = {'version', 'run_id', 'created_at', 'config', 'plan', 'cells'}
        allowed = required | {'updated_at'}
        missing = required - set(data)
        extra = set(data) - allowed
        if missing:
            raise ManifestValidationError(f'manifest missing required keys: {sorted(missing)}')
        if extra:
            raise ManifestValidationError(f'manifest has unexpected keys: {sorted(extra)}')
        version = data['version']
        if type(version) is not int or version != MANIFEST_VERSION:
            raise ManifestValidationError(f'unsupported manifest version: {version!r}')
        try:
            run_id = dc.validate_identifier(data['run_id'], 'run_id')
        except ValueError as exc:
            raise ManifestValidationError(str(exc)) from exc
        created_at = data['created_at']
        updated_at = data.get('updated_at', created_at)
        if not isinstance(created_at, str) or not created_at.strip():
            raise ManifestValidationError('manifest created_at must be a non-empty string')
        if not isinstance(updated_at, str) or not updated_at.strip():
            raise ManifestValidationError('manifest updated_at must be a non-empty string')

        config = data['config']
        if not isinstance(config, dict):
            raise ManifestValidationError('manifest config must be an object')
        required_cfg = {'model', 'harness', 'arms', 'tasks', 'repeats', 'site_groups', 'pins'}
        missing_cfg = required_cfg - set(config)
        if missing_cfg:
            raise ManifestValidationError(f'manifest config missing required keys: {sorted(missing_cfg)}')
        if not isinstance(config['model'], str) or not config['model'].strip():
            raise ManifestValidationError('manifest config.model must be a non-empty string')
        if not isinstance(config['harness'], str) or not config['harness'].strip():
            raise ManifestValidationError('manifest config.harness must be a non-empty string')
        if not isinstance(config['arms'], list) or not config['arms'] or not all(isinstance(a, str) for a in config['arms']):
            raise ManifestValidationError('manifest config.arms must be a non-empty list of strings')
        if not isinstance(config['tasks'], list) or not config['tasks'] or not all(isinstance(t, str) for t in config['tasks']):
            raise ManifestValidationError('manifest config.tasks must be a non-empty list of strings')
        if type(config['repeats']) is not int or config['repeats'] < 1:
            raise ManifestValidationError('manifest config.repeats must be a positive integer')
        if not isinstance(config['site_groups'], list) or not config['site_groups']:
            raise ManifestValidationError('manifest config.site_groups must be a non-empty list')
        valid_site_groups: set[str] = set()
        for group in config['site_groups']:
            if not isinstance(group, dict):
                raise ManifestValidationError('manifest config.site_groups entries must be objects')
            if not {'site_group', 'sites', 'tasks'}.issubset(group):
                raise ManifestValidationError('manifest site_group entry missing required keys')
            try:
                sg_id = dc.validate_identifier(group['site_group'], 'site_group')
            except ValueError as exc:
                raise ManifestValidationError(str(exc)) from exc
            if sg_id in valid_site_groups:
                raise ManifestValidationError(f'duplicate site_group in manifest config: {sg_id!r}')
            valid_site_groups.add(sg_id)
            if not isinstance(group['sites'], list) or not group['sites']:
                raise ManifestValidationError('manifest site_group.sites must be a non-empty list')
            for site in group['sites']:
                try:
                    dc.validate_identifier(site, 'site')
                except ValueError as exc:
                    raise ManifestValidationError(str(exc)) from exc
            if (
                not isinstance(group['tasks'], list)
                or not group['tasks']
                or not all(isinstance(t, str) and t.strip() for t in group['tasks'])
            ):
                raise ManifestValidationError('manifest site_group.tasks must be a non-empty list of strings')
        if not isinstance(config['pins'], dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in config['pins'].items()
        ):
            raise ManifestValidationError('manifest config.pins must be an object mapping strings to strings')

        raw_plan = data['plan']
        if not isinstance(raw_plan, list) or not raw_plan:
            raise ManifestValidationError('manifest plan must be a non-empty list')
        plan_ids: list[str] = []
        seen_ids: set[str] = set()
        for idx, cell in enumerate(raw_plan, 1):
            if not isinstance(cell, dict):
                raise ManifestValidationError('manifest plan entry must be an object')
            req_cell = {'cell_id', 'order', 'repeat', 'site_group', 'sites', 'harness', 'model', 'task', 'arm'}
            if not req_cell.issubset(cell):
                raise ManifestValidationError(f'manifest plan entry {idx} missing keys: {sorted(req_cell - set(cell))}')
            try:
                cid = dc.validate_identifier(cell['cell_id'], 'cell_id')
                cell_sg = dc.validate_identifier(cell['site_group'], 'site_group')
            except ValueError as exc:
                raise ManifestValidationError(str(exc)) from exc
            if cell_sg not in valid_site_groups:
                raise ManifestValidationError(
                    f'manifest plan entry {cid} references unknown site_group: {cell_sg!r}'
                )
            if cid in seen_ids:
                raise ManifestValidationError(f'duplicate cell_id in manifest plan: {cid}')
            if type(cell['order']) is not int or cell['order'] != idx:
                raise ManifestValidationError(f'manifest plan order mismatch at index {idx}: {cell["order"]!r}')
            if type(cell['repeat']) is not int or cell['repeat'] < 1:
                raise ManifestValidationError(f'invalid repeat in manifest plan entry {cid}')
            if not isinstance(cell['sites'], list) or not cell['sites']:
                raise ManifestValidationError(f'invalid sites in manifest plan entry {cid}')
            cell_timeout = cell.get('timeout', 600)
            if type(cell_timeout) is not int or cell_timeout < 1:
                raise ManifestValidationError(f'invalid timeout in manifest plan entry {cid}: {cell_timeout!r}')
            seen_ids.add(cid)
            plan_ids.append(cid)

        raw_cells = data['cells']
        if not isinstance(raw_cells, dict):
            raise ManifestValidationError('manifest cells must be an object')
        if set(raw_cells) != seen_ids:
            raise ManifestValidationError('manifest cells keys must exactly match manifest plan cell_ids')
        cells: dict[str, dict[str, Any]] = {}
        for cid in plan_ids:
            entry = raw_cells[cid]
            if not isinstance(entry, dict):
                raise ManifestValidationError(f'manifest cells[{cid!r}] must be an object')
            status = entry.get('status')
            if status not in CELL_STATUSES:
                raise ManifestValidationError(f'invalid status for {cid}: {status!r}')
            attempts = entry.get('attempts', 0)
            if type(attempts) is not int or attempts < 0:
                raise ManifestValidationError(f'invalid attempts count for {cid}: {attempts!r}')
            transcript_val = entry.get('transcript')
            if transcript_val is not None and not _is_safe_run_filename(transcript_val):
                raise ManifestValidationError(f'invalid transcript filename for {cid}: {transcript_val!r}')
            archived = entry.get('archived_attempts', [])
            if not isinstance(archived, list) or not all(isinstance(item, str) for item in archived):
                raise ManifestValidationError(f'invalid archived_attempts for {cid}')
            cells[cid] = dict(entry)

        return cls(
            run_id=run_id,
            version=version,
            created_at=created_at,
            updated_at=updated_at,
            config=dict(config),
            plan=[dict(cell) for cell in raw_plan],
            cells=cells,
        )

    def save(self, run_dir: Path | str) -> Path:
        self.updated_at = _utc_now_iso()
        target = Path(run_dir) / MANIFEST_FILENAME
        payload = json.dumps(self.to_dict(), indent=2, sort_keys=False) + '\n'
        return _atomic_write_text(target, payload, mode=0o600)

    @classmethod
    def load(cls, run_dir: Path | str) -> RunManifest:
        target = Path(run_dir) / MANIFEST_FILENAME
        try:
            text = target.read_text(encoding='utf-8')
        except FileNotFoundError as exc:
            raise ManifestValidationError(f'manifest file not found: {target}') from exc
        except (OSError, UnicodeDecodeError) as exc:
            raise ManifestValidationError(f'manifest file unreadable: {type(exc).__name__}') from exc
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ManifestValidationError(f'manifest JSON is corrupted: line {exc.lineno} col {exc.colno}') from exc
        return cls.from_dict(data)


def validate_resume_compatibility(
    manifest: RunManifest,
    *,
    model: str | None = None,
    harness: str | None = None,
    arms: Sequence[str] | None = None,
    tasks: Sequence[Mapping[str, Any]] | None = None,
    repeats: int | None = None,
    pins: Mapping[str, str] | None = None,
    strict_pins: bool = True,
) -> None:
    """Strictly validate that requested run configuration matches a persisted manifest.

    Fails closed with `ResumeCompatibilityError` on any stale or incompatible parameter.
    """
    cfg = manifest.config
    if model is not None and model != cfg['model']:
        raise ResumeCompatibilityError(f'model mismatch: requested {model!r}, manifest has {cfg["model"]!r}')
    if harness is not None and harness != cfg['harness']:
        raise ResumeCompatibilityError(f'harness mismatch: requested {harness!r}, manifest has {cfg["harness"]!r}')
    if arms is not None and list(arms) != list(cfg['arms']):
        raise ResumeCompatibilityError(f'arms mismatch: requested {list(arms)!r}, manifest has {cfg["arms"]!r}')
    if tasks is not None:
        req_task_ids = [str(t['id']) for t in tasks]
        if req_task_ids != list(cfg['tasks']):
            raise ResumeCompatibilityError(f'tasks mismatch: requested {req_task_ids!r}, manifest has {cfg["tasks"]!r}')
    if repeats is not None and repeats != cfg['repeats']:
        raise ResumeCompatibilityError(f'repeats mismatch: requested {repeats!r}, manifest has {cfg["repeats"]!r}')

    if pins is not None:
        manifest_pins = dict(cfg['pins'])
        req_pins = dict(pins)
        if strict_pins:
            if req_pins != manifest_pins:
                raise ResumeCompatibilityError(
                    f'pins mismatch: requested {req_pins!r}, manifest has {manifest_pins!r}'
                )
        else:
            for key, value in req_pins.items():
                if key not in manifest_pins:
                    raise ResumeCompatibilityError(f'pin {key!r} is not present in manifest pins')
                if manifest_pins[key] != value:
                    raise ResumeCompatibilityError(
                        f'pin {key!r} mismatch: requested {value!r}, manifest has {manifest_pins[key]!r}'
                    )

    if tasks is not None:
        expected_plan, expected_groups = plan_serial_cells(
            tasks,
            arms=cfg['arms'] if arms is None else arms,
            model=cfg['model'] if model is None else model,
            harness=cfg['harness'] if harness is None else harness,
            repeats=cfg['repeats'] if repeats is None else repeats,
        )
        expected_order = [
            (c['order'], c['cell_id'], c['site_group'], c['task'], c['arm'], c['repeat']) for c in expected_plan
        ]
        actual_order = [
            (c['order'], c['cell_id'], c['site_group'], c['task'], c['arm'], c['repeat']) for c in manifest.plan
        ]
        if expected_order != actual_order or expected_groups != cfg['site_groups']:
            raise ResumeCompatibilityError('planned cell order or site grouping does not match manifest')


def validate_transcript(path: Path) -> tuple[bool, str | None]:
    """Verify a transcript exists, is non-empty, and has no truncated JSONL event lines."""
    if not path.is_file():
        return False, 'missing_transcript'
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return False, 'unreadable_transcript'
    if not text.strip():
        return False, 'empty_transcript'

    event_section = text.split('\n# stderr\n', 1)[0]
    if event_section.startswith('# stderr\n') or event_section.strip() == '# stderr':
        return False, 'empty_transcript'
    lines = [line for line in event_section.splitlines() if line.strip()]
    if not lines:
        return False, 'empty_transcript'
    for line in lines:
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            return False, 'truncated_transcript'
        if not isinstance(parsed, dict):
            return False, 'truncated_transcript'
    return True, None


def _load_results_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse results.jsonl into valid dict rows and any corrupted/truncated raw lines."""
    if not path.is_file():
        return [], []
    valid_rows: list[dict[str, Any]] = []
    corrupt_lines: list[str] = []
    for raw_line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if not raw_line.strip():
            continue
        try:
            obj = json.loads(raw_line)
        except json.JSONDecodeError:
            corrupt_lines.append(raw_line)
            continue
        if isinstance(obj, dict):
            valid_rows.append(obj)
        else:
            corrupt_lines.append(raw_line)
    return valid_rows, corrupt_lines


def _row_matches_cell(row: Mapping[str, Any], cell: Mapping[str, Any]) -> bool:
    if 'cell_id' in row:
        return row.get('cell_id') == cell['cell_id']
    return (
        row.get('harness') == cell['harness']
        and row.get('task') == cell['task']
        and row.get('arm') == cell['arm']
        and row.get('repeat', 1) == cell['repeat']
    )


@dataclass(frozen=True)
class CellClassification:
    """Resume classification for a single planned cell."""

    cell_id: str
    order: int
    site_group: str
    task: str
    arm: str
    repeat: int
    action: str  # 'skip' | 'run' | 'archive_and_rerun'
    reason: str
    manifest_status: str
    result_status: str | None = None
    result_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            'cell_id': self.cell_id,
            'order': self.order,
            'site_group': self.site_group,
            'task': self.task,
            'arm': self.arm,
            'repeat': self.repeat,
            'action': self.action,
            'reason': self.reason,
            'manifest_status': self.manifest_status,
            'result_status': self.result_status,
            'result_error': self.result_error,
        }


def classify_cells_for_resume(
    manifest: RunManifest,
    run_dir: Path,
    *,
    retry_timeouts: bool = False,
) -> list[CellClassification]:
    """Classify every planned cell using manifest + results.jsonl + transcript validity.

    File existence alone is never proof of completion. Only cells with manifest status
    `'completed'`, a valid `results.jsonl` row, and a valid non-empty/non-truncated transcript
    are skipped (with timeouts controlled by `retry_timeouts`).
    """
    rows, _ = _load_results_jsonl(run_dir / RESULTS_FILENAME)
    classifications: list[CellClassification] = []

    for cell in manifest.plan:
        cid = cell['cell_id']
        mstate = manifest.cells[cid]
        mstatus = mstate['status']
        matching_rows = [row for row in rows if _row_matches_cell(row, cell)]
        latest_row = matching_rows[-1] if matching_rows else None
        row_status = latest_row.get('status') if latest_row else None
        row_error = latest_row.get('error') if latest_row else None

        tx_name = (
            (latest_row.get('transcript') if latest_row else None)
            or mstate.get('transcript')
            or transcript_filename(cid)
        )
        tx_path = _resolve_run_child(run_dir, tx_name)
        default_tx_path = _resolve_run_child(run_dir, transcript_filename(cid))
        runtime_dir = _resolve_run_child(run_dir, f'{cid}-runtime')
        has_artifacts = (
            mstatus != 'pending'
            or bool(matching_rows)
            or (tx_path is not None and tx_path.exists())
            or (default_tx_path is not None and default_tx_path.exists())
            or (runtime_dir is not None and runtime_dir.exists())
        )

        # Fresh cell with no prior execution state or artifacts.
        if not has_artifacts:
            classifications.append(
                CellClassification(
                    cell_id=cid,
                    order=cell['order'],
                    site_group=cell['site_group'],
                    task=cell['task'],
                    arm=cell['arm'],
                    repeat=cell['repeat'],
                    action='run',
                    reason='pending',
                    manifest_status=mstatus,
                )
            )
            continue

        # Explicitly incomplete or failed manifest states always archive and rerun.
        if mstatus in ('in_progress', 'stopped', 'infra_error', 'failed_attempt'):
            classifications.append(
                CellClassification(
                    cell_id=cid,
                    order=cell['order'],
                    site_group=cell['site_group'],
                    task=cell['task'],
                    arm=cell['arm'],
                    repeat=cell['repeat'],
                    action='archive_and_rerun',
                    reason=mstatus,
                    manifest_status=mstatus,
                    result_status=row_status,
                    result_error=row_error,
                )
            )
            continue

        # Must have a valid results.jsonl row.
        if latest_row is None:
            classifications.append(
                CellClassification(
                    cell_id=cid,
                    order=cell['order'],
                    site_group=cell['site_group'],
                    task=cell['task'],
                    arm=cell['arm'],
                    repeat=cell['repeat'],
                    action='archive_and_rerun',
                    reason='missing_result_row',
                    manifest_status=mstatus,
                )
            )
            continue

        # Must have a valid, non-empty, non-truncated transcript inside run_dir.
        if tx_path is None:
            classifications.append(
                CellClassification(
                    cell_id=cid,
                    order=cell['order'],
                    site_group=cell['site_group'],
                    task=cell['task'],
                    arm=cell['arm'],
                    repeat=cell['repeat'],
                    action='archive_and_rerun',
                    reason='invalid_transcript_path',
                    manifest_status=mstatus,
                    result_status=row_status,
                    result_error=row_error,
                )
            )
            continue

        tx_ok, tx_reason = validate_transcript(tx_path)
        if not tx_ok:
            classifications.append(
                CellClassification(
                    cell_id=cid,
                    order=cell['order'],
                    site_group=cell['site_group'],
                    task=cell['task'],
                    arm=cell['arm'],
                    repeat=cell['repeat'],
                    action='archive_and_rerun',
                    reason=tx_reason or 'invalid_transcript',
                    manifest_status=mstatus,
                    result_status=row_status,
                    result_error=row_error,
                )
            )
            continue

        # Manifest status must be completed (e.g., pending with stray row/transcript still reruns).
        if mstatus != 'completed':
            classifications.append(
                CellClassification(
                    cell_id=cid,
                    order=cell['order'],
                    site_group=cell['site_group'],
                    task=cell['task'],
                    arm=cell['arm'],
                    repeat=cell['repeat'],
                    action='archive_and_rerun',
                    reason=f'manifest_{mstatus}',
                    manifest_status=mstatus,
                    result_status=row_status,
                    result_error=row_error,
                )
            )
            continue

        if row_status in ('pass', 'fail'):
            classifications.append(
                CellClassification(
                    cell_id=cid,
                    order=cell['order'],
                    site_group=cell['site_group'],
                    task=cell['task'],
                    arm=cell['arm'],
                    repeat=cell['repeat'],
                    action='skip',
                    reason=f'completed_{row_status}',
                    manifest_status=mstatus,
                    result_status=row_status,
                    result_error=row_error,
                )
            )
            continue

        if row_status == 'error' and row_error == 'timeout':
            if retry_timeouts:
                classifications.append(
                    CellClassification(
                        cell_id=cid,
                        order=cell['order'],
                        site_group=cell['site_group'],
                        task=cell['task'],
                        arm=cell['arm'],
                        repeat=cell['repeat'],
                        action='archive_and_rerun',
                        reason='retry_timeout',
                        manifest_status=mstatus,
                        result_status=row_status,
                        result_error=row_error,
                    )
                )
            else:
                classifications.append(
                    CellClassification(
                        cell_id=cid,
                        order=cell['order'],
                        site_group=cell['site_group'],
                        task=cell['task'],
                        arm=cell['arm'],
                        repeat=cell['repeat'],
                        action='skip',
                        reason='completed_timeout',
                        manifest_status=mstatus,
                        result_status=row_status,
                        result_error=row_error,
                    )
                )
            continue

        # Any remaining status (non-timeout error, stopped, infra_error, unknown) is unfinished.
        classifications.append(
            CellClassification(
                cell_id=cid,
                order=cell['order'],
                site_group=cell['site_group'],
                task=cell['task'],
                arm=cell['arm'],
                repeat=cell['repeat'],
                action='archive_and_rerun',
                reason='non_timeout_error' if row_status == 'error' else f'unfinished_{row_status}',
                manifest_status=mstatus,
                result_status=row_status,
                result_error=row_error,
            )
        )

    return classifications


def _next_attempt_dir(run_dir: Path, cell_id: str) -> tuple[int, Path]:
    base = _ensure_private_dir(run_dir / FAILED_ATTEMPTS_DIR)
    attempt_num = 1
    while True:
        candidate = base / f'{cell_id}-attempt-{attempt_num}'
        if not candidate.exists():
            _ensure_private_dir(candidate, exist_ok=False)
            return attempt_num, candidate
        attempt_num += 1


def archive_failed_attempt(
    run_dir: Path,
    manifest: RunManifest,
    cell: Mapping[str, Any],
    *,
    reason: str,
) -> Path:
    """Preserve prior failed/partial artifacts under `failed_attempts/<cell_id>-attempt-<n>/`.

    Never deletes or overwrites prior attempts. Removes superseded rows for `cell_id` from active
    `results.jsonl` after writing them safely into the archive directory.
    """
    cid = cell['cell_id']
    mstate = manifest.cells[cid]
    attempt_num, archive_dir = _next_attempt_dir(run_dir, cid)
    archived_files: list[str] = []

    results_path = run_dir / RESULTS_FILENAME
    rows, corrupt_lines = _load_results_jsonl(results_path)
    matched_rows = [row for row in rows if _row_matches_cell(row, cell)]
    remaining_rows = [row for row in rows if not _row_matches_cell(row, cell)]

    if matched_rows:
        _atomic_write_text(
            archive_dir / 'result.jsonl',
            ''.join(json.dumps(r) + '\n' for r in matched_rows),
            mode=0o600,
        )
        archived_files.append('result.jsonl')

    if corrupt_lines:
        _atomic_write_text(
            archive_dir / 'corrupt-results-lines.txt',
            '\n'.join(corrupt_lines) + '\n',
            mode=0o600,
        )
        archived_files.append('corrupt-results-lines.txt')

    candidate_tx_names: list[str] = []
    for row in matched_rows:
        if row.get('transcript'):
            candidate_tx_names.append(str(row['transcript']))
    if mstate.get('transcript'):
        candidate_tx_names.append(str(mstate['transcript']))
    candidate_tx_names.append(transcript_filename(cid))

    moved_tx: set[Path] = set()
    for tx_name in candidate_tx_names:
        src = _resolve_run_child(run_dir, tx_name)
        if src is None:
            continue
        if src.is_file() and src.resolve() not in moved_tx:
            dest = archive_dir / src.name
            shutil.move(str(src), str(dest))
            moved_tx.add(src.resolve())
            archived_files.append(dest.name)

    runtime_dir = _resolve_run_child(run_dir, f'{cid}-runtime')
    if runtime_dir is not None and runtime_dir.exists():
        dest_runtime = archive_dir / runtime_dir.name
        shutil.move(str(runtime_dir), str(dest_runtime))
        archived_files.append(dest_runtime.name)

    metadata = {
        'cell_id': cid,
        'attempt': attempt_num,
        'archived_at': _utc_now_iso(),
        'reason': reason,
        'previous_manifest_status': mstate.get('status'),
        'archived_files': archived_files,
    }
    _atomic_write_text(archive_dir / 'metadata.json', json.dumps(metadata, indent=2) + '\n', mode=0o600)

    if results_path.is_file() and (matched_rows or corrupt_lines):
        _atomic_write_text(
            results_path,
            ''.join(json.dumps(r) + '\n' for r in remaining_rows),
            mode=0o600,
        )

    rel_archive = str(archive_dir.relative_to(run_dir))
    mstate.setdefault('archived_attempts', []).append(rel_archive)
    mstate['transcript'] = None
    mstate['result_status'] = None
    mstate['error'] = None
    mstate['infra'] = None
    mstate['status'] = 'pending'
    mstate['updated_at'] = _utc_now_iso()
    manifest.save(run_dir)
    return archive_dir


def _persist_cell_state(run_dir: Path, manifest: RunManifest, cell_id: str) -> None:
    """Persist one cell's state atomically without clobbering external updates to other cells."""
    target = run_dir / MANIFEST_FILENAME
    if target.is_file():
        disk = RunManifest.load(run_dir)
        for other_id, other_state in disk.cells.items():
            if other_id != cell_id and other_id in manifest.cells:
                manifest.cells[other_id] = other_state
    manifest.save(run_dir)


def _append_result_row(run_dir: Path, row: Mapping[str, Any]) -> None:
    results_path = run_dir / RESULTS_FILENAME
    line = json.dumps(dict(row)) + '\n'
    fd = os.open(str(results_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        with os.fdopen(fd, 'a', encoding='utf-8') as handle:
            if os.name != 'nt' and hasattr(os, 'fchmod'):
                os.fchmod(handle.fileno(), 0o600)
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        raise


def build_site_starter(
    command_template: str,
    *,
    timeout: float = 300.0,
    runner_fn: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> SiteStarter:
    """Build a safe, non-shell site starter callable from a command template.

    Tokens are split with `shlex.split`. `{site}` is replaced with the validated site name, and
    `{labels}` expands into deterministic `--label key=value` tokens. Ownership metadata is also
    provided via `env` (`KITSUNE_BENCH_RUN_ID`, `KITSUNE_BENCH_SITE`,
    `KITSUNE_BENCH_DOCKER_LABELS`, `KITSUNE_BENCH_DOCKER_LABEL_ARGS`).
    """
    tokens = shlex.split(command_template)
    if not tokens:
        raise ValueError('site start command template must not be empty')
    if Path(tokens[0]).name == 'docker' and any(tok in _PROHIBITED_DOCKER_TOKENS for tok in tokens[1:]):
        raise dc.UnsafeDockerCommandError('site start command must not invoke global docker prune or image removal')

    def start_site(site: str, env: dict[str, str], labels: dict[str, str]) -> None:
        validated = dc.validate_identifier(site, 'site')
        label_tokens: list[str] = []
        for k, v in sorted(labels.items()):
            label_tokens.extend(['--label', f'{k}={v}'])

        argv: list[str] = []
        saw_site = False
        for tok in tokens:
            if tok == '{labels}':
                argv.extend(label_tokens)
            elif '{labels}' in tok:
                argv.append(tok.replace('{labels}', shlex.join(label_tokens)))
            elif '{site}' in tok:
                saw_site = True
                argv.append(tok.replace('{site}', validated))
            else:
                argv.append(tok)
        if not saw_site:
            argv.append(validated)

        full_env = {**os.environ, **env}
        try:
            proc = runner_fn(
                argv,
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=full_env,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SerialRunnerError(f'site start timed out for {validated}') from exc
        except OSError as exc:
            raise SerialRunnerError(f'site start failed to start for {validated}: {type(exc).__name__}') from exc
        if proc.returncode != 0:
            raise SerialRunnerError(f'site start failed for {validated} (exit {proc.returncode})')
        return None

    return start_site


def default_cell_executor(
    cell: dict[str, Any],
    task: dict[str, Any],
    log_path: Path,
    runtime_dir: Path,
) -> dict[str, Any]:
    """Execute one cell via `benchmark.settings` and `framework.runner.attempt`."""
    executable = benchmark.pi_binary()
    with benchmark.settings(cell, runtime_dir) as browser:
        return runner.attempt(cell, task, browser, executable, log_path)


def _discover_and_record_owned_resources(
    lifecycle: dc.ScopedDockerLifecycle,
    client: dc.DockerClient,
    site: str | None = None,
) -> None:
    """Discover newly created Docker resources whose live labels unambiguously match this lifecycle."""
    ledger = lifecycle.ledger
    if ledger is None:
        return
    expected_run_id = lifecycle.run_id
    checks = (
        ('containers', client.list_container_ids, client.inspect_container, lifecycle.record_container),
        ('volumes', client.list_volume_names, client.inspect_volume, lifecycle.record_volume),
        ('networks', client.list_network_ids, client.inspect_network, lifecycle.record_network),
    )
    for kind, list_fn, inspect_fn, record_fn in checks:
        preexisting = set(ledger.preexisting[kind])
        known_owned = {entry.id for entry in ledger.owned[kind]}
        try:
            live_ids = list_fn()
        except dc.DockerError:
            continue
        for rid in live_ids:
            if rid in preexisting or rid in known_owned:
                continue
            try:
                info = inspect_fn(rid)
            except dc.DockerError:
                continue
            labels = info.labels
            if not isinstance(labels, dict):
                continue
            if labels.get(dc.MANAGED_LABEL) != dc.MANAGED_VALUE:
                continue
            if labels.get(dc.RUN_ID_LABEL) != expected_run_id:
                continue
            live_site = labels.get(dc.SITE_LABEL)
            if site is not None and live_site is not None and live_site != site:
                continue
            record_site = live_site or site
            try:
                record_fn(rid, site=record_site)
            except ValueError:
                continue


def _ledger_has_pending_cleanup(ledger: dc.RunLedger) -> bool:
    stopped = set(ledger.stopped_sites)
    if any(site not in stopped for site in ledger.started_sites):
        return True
    for kind in dc.RESOURCE_KINDS:
        removed = set(ledger.removed[kind])
        preexisting = set(ledger.preexisting[kind])
        if any(entry.id not in removed and entry.id not in preexisting for entry in ledger.owned[kind]):
            return True
    return False


def _archive_completed_ledger(ledger_path: Path, site_group: str) -> Path:
    attempt = 1
    while True:
        dest = ledger_path.parent / f'{site_group}-attempt-{attempt}.json'
        if not dest.exists():
            shutil.move(str(ledger_path), str(dest))
            if os.name != 'nt':
                os.chmod(dest, 0o600)
            return dest
        attempt += 1


def _prepare_site_group_ledger(
    ledger_path: Path,
    site_group: str,
    expected_gid: str,
    client: dc.DockerClient,
    site_stopper: SiteStopper | None,
    stop_timeout: int,
    *,
    archive_if_clean: bool = True,
) -> dc.TeardownReport | None:
    """Recover any leaked resources from a prior crashed ledger, then archive it when safe."""
    if not ledger_path.exists() and not ledger_path.is_symlink():
        return None
    try:
        existing = dc.RunLedger.load(ledger_path)
    except dc.LedgerValidationError as exc:
        return dc.TeardownReport(
            run_id=expected_gid,
            dry_run=False,
            fail_closed=True,
            fail_closed_reason=str(exc),
        )
    if existing.run_id != expected_gid:
        return dc.TeardownReport(
            run_id=expected_gid,
            dry_run=False,
            fail_closed=True,
            fail_closed_reason=f'run_id mismatch: ledger has {existing.run_id!r}, expected {expected_gid!r}',
        )
    recovery_report: dc.TeardownReport | None = None
    if _ledger_has_pending_cleanup(existing):
        recovery_report = dc.teardown_from_ledger(
            ledger_path,
            expected_gid,
            client,
            site_stopper=site_stopper,
            dry_run=False,
            stop_timeout=stop_timeout,
        )
        if not recovery_report.ok or recovery_report.has_ambiguous:
            return recovery_report
        _archive_completed_ledger(ledger_path, site_group)
        return recovery_report
    if archive_if_clean:
        _archive_completed_ledger(ledger_path, site_group)
    return None


def _preview_existing_ledgers(
    run_dir: Path,
    manifest: RunManifest,
    docker_client: dc.DockerClient | None,
    site_stopper: SiteStopper | None,
) -> dict[str, dict[str, Any]]:
    ledgers_dir = run_dir / DOCKER_LEDGERS_DIR
    if not ledgers_dir.is_dir():
        return {}
    previews: dict[str, dict[str, Any]] = {}
    client = docker_client if docker_client is not None else dc.SubprocessDockerClient()
    for group in manifest.config['site_groups']:
        sg = group['site_group']
        ledger_path = ledgers_dir / f'{sg}.json'
        if not ledger_path.exists() and not ledger_path.is_symlink():
            continue
        expected_gid = group_run_id(manifest.run_id, sg)
        report = dc.preview_teardown(ledger_path, expected_gid, client, site_stopper=site_stopper)
        previews[sg] = report.to_dict()
    return previews


@dataclass
class SerialRunResult:
    """Structured outcome of `plan_serial_run` or `run_serial`."""

    run_id: str
    run_dir: str | None
    dry_run: bool
    resumed: bool
    exit_code: int
    status: str  # 'planned' | 'completed' | 'interrupted' | 'infra_error' | 'agent_error' | 'teardown_error'
    site_groups: list[dict[str, Any]]
    plan: list[dict[str, Any]]
    classifications: list[dict[str, Any]]
    executed_cells: list[str] = field(default_factory=list)
    skipped_cells: list[str] = field(default_factory=list)
    archived_cells: list[dict[str, str]] = field(default_factory=list)
    docker_reports: dict[str, dict[str, Any]] = field(default_factory=dict)
    interrupted_signal: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            'run_id': self.run_id,
            'run_dir': self.run_dir,
            'dry_run': self.dry_run,
            'resumed': self.resumed,
            'exit_code': self.exit_code,
            'status': self.status,
            'site_groups': self.site_groups,
            'plan': self.plan,
            'classifications': self.classifications,
            'executed_cells': self.executed_cells,
            'skipped_cells': self.skipped_cells,
            'archived_cells': self.archived_cells,
            'docker_reports': self.docker_reports,
            'interrupted_signal': self.interrupted_signal,
            'error': self.error,
        }

    def format_text(self) -> str:
        mode = 'DRY-RUN' if self.dry_run else 'SERIAL RUN'
        lines = [
            f'[{mode}] run_id={self.run_id} status={self.status} resumed={self.resumed} exit_code={self.exit_code}'
        ]
        if self.run_dir:
            lines.append(f'run_dir: {self.run_dir}')
        if self.error:
            lines.append(f'error: {self.error}')
        lines.append(f'site_groups: {len(self.site_groups)} cells: {len(self.plan)}')
        counts: dict[str, int] = {'run': 0, 'skip': 0, 'archive_and_rerun': 0}
        for item in self.classifications:
            counts[item['action']] = counts.get(item['action'], 0) + 1
        lines.append(
            f'plan_actions: run={counts["run"]} skip={counts["skip"]} archive_and_rerun={counts["archive_and_rerun"]}'
        )
        for group in self.site_groups:
            lines.append(f'  site_group {group["site_group"]} (sites={group["sites"]}, tasks={group["tasks"]})')
            for item in self.classifications:
                if item['site_group'] == group['site_group']:
                    lines.append(
                        f'    [{item["order"]:03d}] {item["cell_id"]} -> {item["action"]} ({item["reason"]})'
                    )
        if self.docker_reports:
            lines.append('docker_reports:')
            for sg, report in self.docker_reports.items():
                fail_closed = report.get('fail_closed', False)
                lines.append(f'  {sg}: dry_run={report.get("dry_run")} fail_closed={fail_closed}')
        return '\n'.join(lines)


def plan_serial_run(
    *,
    tasks: Sequence[Mapping[str, Any]] | None = None,
    arms: Sequence[str] | None = None,
    model: str | None = None,
    harness: str | None = None,
    repeats: int | None = None,
    pins: Mapping[str, str] | None = None,
    strict_pins: bool = True,
    out_dir: Path | str | None = None,
    resume_dir: Path | str | None = None,
    retry_timeouts: bool = False,
    docker_client: dc.DockerClient | None = None,
    site_stopper: SiteStopper | None = None,
    run_id: str | None = None,
    timeout: int = 600,
) -> SerialRunResult:
    """Produce a zero-mutation serial execution plan, resume classification, and Docker preview."""
    if out_dir is not None and resume_dir is not None:
        raise ValueError('cannot specify both out_dir and resume_dir')

    if resume_dir is not None:
        rdir = Path(resume_dir)
        manifest = RunManifest.load(rdir)
        validate_resume_compatibility(
            manifest,
            model=model,
            harness=harness,
            arms=arms,
            tasks=tasks,
            repeats=repeats,
            pins=pins,
            strict_pins=strict_pins,
        )
        classifications = classify_cells_for_resume(manifest, rdir, retry_timeouts=retry_timeouts)
        docker_previews = _preview_existing_ledgers(rdir, manifest, docker_client, site_stopper)
        for sg, report in docker_previews.items():
            if report.get('fail_closed'):
                return SerialRunResult(
                    run_id=manifest.run_id,
                    run_dir=str(rdir),
                    dry_run=True,
                    resumed=True,
                    exit_code=2,
                    status='teardown_error',
                    site_groups=list(manifest.config['site_groups']),
                    plan=list(manifest.plan),
                    classifications=[c.to_dict() for c in classifications],
                    skipped_cells=[c.cell_id for c in classifications if c.action == 'skip'],
                    docker_reports=docker_previews,
                    error=report.get('fail_closed_reason') or f'fail-closed docker ledger preview for {sg}',
                )
        return SerialRunResult(
            run_id=manifest.run_id,
            run_dir=str(rdir),
            dry_run=True,
            resumed=True,
            exit_code=0,
            status='planned',
            site_groups=list(manifest.config['site_groups']),
            plan=list(manifest.plan),
            classifications=[c.to_dict() for c in classifications],
            skipped_cells=[c.cell_id for c in classifications if c.action == 'skip'],
            docker_reports=docker_previews,
        )

    eff_tasks = list(benchmark.TASKS if tasks is None else tasks)
    eff_arms = list(benchmark.DEFAULT_ARMS if arms is None else arms)
    eff_model = model or benchmark.DEFAULT_MODEL
    eff_harness = harness or 'pi'
    eff_repeats = 1 if repeats is None else repeats
    eff_run_id = dc.validate_identifier(run_id, 'run_id') if run_id else make_run_id()
    plan, site_groups = plan_serial_cells(
        eff_tasks,
        arms=eff_arms,
        model=eff_model,
        harness=eff_harness,
        repeats=eff_repeats,
        timeout=timeout,
    )
    classifications = [
        CellClassification(
            cell_id=c['cell_id'],
            order=c['order'],
            site_group=c['site_group'],
            task=c['task'],
            arm=c['arm'],
            repeat=c['repeat'],
            action='run',
            reason='pending',
            manifest_status='pending',
        ).to_dict()
        for c in plan
    ]
    return SerialRunResult(
        run_id=eff_run_id,
        run_dir=str(out_dir) if out_dir is not None else None,
        dry_run=True,
        resumed=False,
        exit_code=0,
        status='planned',
        site_groups=site_groups,
        plan=plan,
        classifications=classifications,
    )


def run_serial(
    *,
    out_dir: Path | str | None = None,
    resume_dir: Path | str | None = None,
    tasks: Sequence[Mapping[str, Any]] | None = None,
    arms: Sequence[str] | None = None,
    model: str | None = None,
    harness: str | None = None,
    repeats: int | None = None,
    pins: Mapping[str, str] | None = None,
    strict_pins: bool = True,
    retry_timeouts: bool = False,
    dry_run: bool = False,
    docker_client: dc.DockerClient | None = None,
    site_starter: SiteStarter | None = None,
    site_stopper: SiteStopper | None = None,
    cell_executor: CellExecutor | None = None,
    install_signal_handlers: bool = True,
    stop_timeout: int = 10,
    run_id: str | None = None,
    timeout: int = 600,
) -> SerialRunResult:
    """Execute (or dry-run preview) a resumable serial per-site benchmark run."""
    if out_dir is not None and resume_dir is not None:
        raise ValueError('cannot specify both out_dir and resume_dir')

    if dry_run:
        return plan_serial_run(
            tasks=tasks,
            arms=arms,
            model=model,
            harness=harness,
            repeats=repeats,
            pins=pins,
            strict_pins=strict_pins,
            out_dir=out_dir,
            resume_dir=resume_dir,
            retry_timeouts=retry_timeouts,
            docker_client=docker_client,
            site_stopper=site_stopper,
            run_id=run_id,
            timeout=timeout,
        )

    resumed = resume_dir is not None
    all_tasks_list = list(benchmark.TASKS if tasks is None else tasks)
    task_map = {str(t['id']): dict(t) for t in all_tasks_list}

    if resumed:
        run_path = Path(resume_dir)
        manifest = RunManifest.load(run_path)
        validate_resume_compatibility(
            manifest,
            model=model,
            harness=harness,
            arms=arms,
            tasks=tasks,
            repeats=repeats,
            pins=pins,
            strict_pins=strict_pins,
        )
        # Ensure task definitions are available for every task in manifest.
        missing_task_defs = [tid for tid in manifest.config['tasks'] if tid not in task_map]
        if missing_task_defs:
            for t in benchmark.TASKS:
                task_map.setdefault(str(t['id']), dict(t))
            missing_task_defs = [tid for tid in manifest.config['tasks'] if tid not in task_map]
            if missing_task_defs:
                raise ResumeCompatibilityError(f'missing task definitions for manifest tasks: {missing_task_defs}')
        if tasks is None:
            resolved_tasks = [task_map[tid] for tid in manifest.config['tasks']]
            validate_resume_compatibility(manifest, tasks=resolved_tasks)
    else:
        if out_dir is None:
            raise ValueError('out_dir is required for a new live serial run')
        run_path = Path(out_dir)
        if run_path.exists():
            raise SerialRunnerError(f'output directory already exists (use --resume to resume): {run_path}')
        eff_arms = list(benchmark.DEFAULT_ARMS if arms is None else arms)
        eff_model = model or benchmark.DEFAULT_MODEL
        eff_harness = harness or 'pi'
        eff_repeats = 1 if repeats is None else repeats
        eff_run_id = dc.validate_identifier(run_id, 'run_id') if run_id else make_run_id()
        eff_pins = collect_pins() if pins is None else dict(pins)
        manifest = RunManifest.create(
            run_id=eff_run_id,
            tasks=all_tasks_list,
            arms=eff_arms,
            model=eff_model,
            harness=eff_harness,
            repeats=eff_repeats,
            pins=eff_pins,
            timeout=timeout,
        )
        _ensure_private_dir(run_path, exist_ok=False)
        manifest.save(run_path)

    classifications = classify_cells_for_resume(manifest, run_path, retry_timeouts=retry_timeouts)
    class_by_id = {c.cell_id: c for c in classifications}

    executor = cell_executor if cell_executor is not None else default_cell_executor
    client = docker_client if docker_client is not None else dc.SubprocessDockerClient()
    ledgers_dir = _ensure_private_dir(run_path / DOCKER_LEDGERS_DIR)

    executed_cells: list[str] = []
    skipped_cells: list[str] = [c.cell_id for c in classifications if c.action == 'skip']
    archived_cells: list[dict[str, str]] = []
    docker_reports: dict[str, dict[str, Any]] = {}
    interrupted_signal: int | None = None

    outer_prev_handlers: dict[int, Any] = {}
    outer_sig: int | None = None

    def _outer_stop_handler(signum: int, _frame: Any) -> None:
        nonlocal outer_sig
        outer_sig = signum
        for sig in STOP_SIGNALS:
            signal.signal(sig, signal.SIG_IGN)
        raise KeyboardInterrupt

    if install_signal_handlers and threading.current_thread() is threading.main_thread():
        outer_prev_handlers = {sig: signal.signal(sig, _outer_stop_handler) for sig in STOP_SIGNALS}

    try:
        for group in manifest.config['site_groups']:
            sg = group['site_group']
            group_cells = [c for c in manifest.plan if c['site_group'] == sg]
            runnable_cells = [c for c in group_cells if class_by_id[c['cell_id']].action != 'skip']
            gid = group_run_id(manifest.run_id, sg)
            ledger_path = ledgers_dir / f'{sg}.json'
            if ledger_path.exists() or ledger_path.is_symlink():
                prior_recovery = _prepare_site_group_ledger(
                    ledger_path,
                    sg,
                    gid,
                    client,
                    site_stopper,
                    stop_timeout,
                    archive_if_clean=bool(runnable_cells),
                )
                if prior_recovery is not None:
                    docker_reports[f'{sg}:recovery'] = prior_recovery.to_dict()
                    if not prior_recovery.ok or prior_recovery.has_ambiguous:
                        recovery_error = (
                            prior_recovery.fail_closed_reason
                            or (
                                f'ambiguous ownership during prior ledger recovery for {sg}'
                                if prior_recovery.has_ambiguous
                                else None
                            )
                            or f'prior ledger recovery failed for {sg}'
                        )
                        return SerialRunResult(
                            run_id=manifest.run_id,
                            run_dir=str(run_path),
                            dry_run=False,
                            resumed=resumed,
                            exit_code=2,
                            status='teardown_error',
                            site_groups=list(manifest.config['site_groups']),
                            plan=list(manifest.plan),
                            classifications=[c.to_dict() for c in classifications],
                            executed_cells=executed_cells,
                            skipped_cells=skipped_cells,
                            archived_cells=archived_cells,
                            docker_reports=docker_reports,
                            error=recovery_error,
                        )
            if not runnable_cells:
                continue

            lifecycle = dc.ScopedDockerLifecycle(
                gid,
                ledger_path,
                client,
                site_stopper=site_stopper,
                install_signal_handlers=install_signal_handlers,
                dry_run=False,
                stop_timeout=stop_timeout,
            )

            stop_status: str | None = None
            stop_exit_code = 0
            stop_error: str | None = None

            try:
                with lifecycle:
                    # 1. Start each site in this site group (one site group active at a time).
                    for site in group['sites']:
                        lifecycle.record_site(site)
                        if site_starter is not None:
                            labels = lifecycle.labels(site=site)
                            label_args = dc.docker_label_args(gid, site=site)
                            site_env = {
                                'KITSUNE_BENCH_RUN_ID': gid,
                                'KITSUNE_BENCH_SITE': site,
                                'KITSUNE_BENCH_DOCKER_LABELS': json.dumps(labels, sort_keys=True),
                                'KITSUNE_BENCH_DOCKER_LABEL_ARGS': shlex.join(label_args),
                            }
                            try:
                                created = site_starter(site, site_env, labels)
                            except BaseException:
                                _discover_and_record_owned_resources(lifecycle, client, site=site)
                                raise
                            if isinstance(created, Mapping):
                                for cid_res in created.get('containers') or ():
                                    lifecycle.record_container(str(cid_res), site=site)
                                for vid_res in created.get('volumes') or ():
                                    lifecycle.record_volume(str(vid_res), site=site)
                                for nid_res in created.get('networks') or ():
                                    lifecycle.record_network(str(nid_res), site=site)
                        _discover_and_record_owned_resources(lifecycle, client, site=site)

                    # 2. Execute all pending/rerun cells for this active site group.
                    for cell in group_cells:
                        cid = cell['cell_id']
                        classification = class_by_id[cid]
                        if classification.action == 'skip':
                            continue
                        # Double-check against duplicate execution of already-completed cells.
                        live_manifest = RunManifest.load(run_path)
                        live_check = {
                            c.cell_id: c
                            for c in classify_cells_for_resume(live_manifest, run_path, retry_timeouts=retry_timeouts)
                        }[cid]
                        if live_check.action == 'skip':
                            raise DuplicateCellExecutionError(f'refusing duplicate execution of completed cell: {cid}')

                        if classification.action == 'archive_and_rerun':
                            archive_dir = archive_failed_attempt(
                                run_path, manifest, cell, reason=classification.reason
                            )
                            archived_cells.append({
                                'cell_id': cid,
                                'reason': classification.reason,
                                'archive': str(archive_dir.relative_to(run_path)),
                            })

                        mstate = manifest.cells[cid]
                        mstate['status'] = 'in_progress'
                        mstate['attempts'] = int(mstate.get('attempts', 0)) + 1
                        mstate['error'] = None
                        mstate['infra'] = None
                        mstate['updated_at'] = _utc_now_iso()
                        _persist_cell_state(run_path, manifest, cid)

                        log_path = run_path / transcript_filename(cid)
                        runtime_dir = run_path / f'{cid}-runtime'
                        task_def = task_map[cell['task']]

                        try:
                            row = executor(dict(cell), dict(task_def), log_path, runtime_dir)
                        except KeyboardInterrupt:
                            mstate['status'] = 'stopped'
                            mstate['result_status'] = 'stopped'
                            mstate['error'] = 'interrupted'
                            mstate['transcript'] = log_path.name if log_path.is_file() else None
                            mstate['updated_at'] = _utc_now_iso()
                            _persist_cell_state(run_path, manifest, cid)
                            stopped_row = dict(cell, status='stopped', error='interrupted')
                            if log_path.is_file():
                                stopped_row['transcript'] = log_path.name
                            _append_result_row(run_path, stopped_row)
                            raise
                        except Exception as exc:
                            detail = benchmark.infra(exc)
                            mstate['status'] = 'infra_error'
                            mstate['result_status'] = 'infra_error'
                            mstate['error'] = type(exc).__name__
                            mstate['infra'] = detail
                            mstate['transcript'] = log_path.name if log_path.is_file() else None
                            mstate['updated_at'] = _utc_now_iso()
                            _persist_cell_state(run_path, manifest, cid)
                            infra_row = dict(cell, status='infra_error', error=type(exc).__name__, **detail)
                            if log_path.is_file():
                                infra_row['transcript'] = log_path.name
                            _append_result_row(run_path, infra_row)
                            stop_status = 'infra_error'
                            stop_exit_code = 2
                            stop_error = f'{type(exc).__name__} ({detail.get("detail", "unknown")})'
                            break

                        executed_cells.append(cid)
                        full_row = dict(cell, **row, transcript=log_path.name)
                        _append_result_row(run_path, full_row)

                        r_status = row.get('status')
                        r_error = row.get('error')
                        mstate['transcript'] = log_path.name
                        mstate['result_status'] = r_status
                        mstate['error'] = r_error
                        mstate['updated_at'] = _utc_now_iso()

                        tx_ok, tx_reason = validate_transcript(log_path)
                        if r_status in ('pass', 'fail') and tx_ok:
                            mstate['status'] = 'completed'
                        elif r_status == 'error' and r_error == 'timeout' and tx_ok:
                            mstate['status'] = 'completed'
                        else:
                            mstate['status'] = 'failed_attempt'
                        _persist_cell_state(run_path, manifest, cid)

                        if mstate['status'] != 'completed':
                            stop_status = 'agent_error'
                            stop_exit_code = 2
                            stop_error = tx_reason or str(r_error or 'failed_attempt')
                            break

                    # Capture any labeled resources created during cell execution before teardown.
                    _discover_and_record_owned_resources(lifecycle, client)
            except KeyboardInterrupt:
                interrupted_signal = lifecycle.interrupted_signal or outer_sig
                if lifecycle.report is not None:
                    docker_reports[sg] = lifecycle.report.to_dict()
                return SerialRunResult(
                    run_id=manifest.run_id,
                    run_dir=str(run_path),
                    dry_run=False,
                    resumed=resumed,
                    exit_code=130,
                    status='interrupted',
                    site_groups=list(manifest.config['site_groups']),
                    plan=list(manifest.plan),
                    classifications=[c.to_dict() for c in classifications],
                    executed_cells=executed_cells,
                    skipped_cells=skipped_cells,
                    archived_cells=archived_cells,
                    docker_reports=docker_reports,
                    interrupted_signal=interrupted_signal,
                    error='interrupted',
                )
            except DuplicateCellExecutionError:
                raise
            except Exception as exc:
                # Site startup failure (outside cell try/except): teardown already ran via __exit__.
                if lifecycle.report is not None:
                    docker_reports[sg] = lifecycle.report.to_dict()
                detail = benchmark.infra(exc)
                return SerialRunResult(
                    run_id=manifest.run_id,
                    run_dir=str(run_path),
                    dry_run=False,
                    resumed=resumed,
                    exit_code=2,
                    status='infra_error',
                    site_groups=list(manifest.config['site_groups']),
                    plan=list(manifest.plan),
                    classifications=[c.to_dict() for c in classifications],
                    executed_cells=executed_cells,
                    skipped_cells=skipped_cells,
                    archived_cells=archived_cells,
                    docker_reports=docker_reports,
                    error=f'site_lifecycle_error: {type(exc).__name__} ({detail.get("detail", "unknown")})',
                )

            if lifecycle.report is not None:
                docker_reports[sg] = lifecycle.report.to_dict()
                if not lifecycle.report.ok or lifecycle.report.has_ambiguous:
                    teardown_error = (
                        lifecycle.report.fail_closed_reason
                        or (
                            f'ambiguous ownership during docker teardown for site group {sg}'
                            if lifecycle.report.has_ambiguous
                            else None
                        )
                        or f'docker teardown failed for site group {sg}'
                    )
                    return SerialRunResult(
                        run_id=manifest.run_id,
                        run_dir=str(run_path),
                        dry_run=False,
                        resumed=resumed,
                        exit_code=2,
                        status='teardown_error',
                        site_groups=list(manifest.config['site_groups']),
                        plan=list(manifest.plan),
                        classifications=[c.to_dict() for c in classifications],
                        executed_cells=executed_cells,
                        skipped_cells=skipped_cells,
                        archived_cells=archived_cells,
                        docker_reports=docker_reports,
                        error=teardown_error,
                    )

            if stop_status is not None:
                return SerialRunResult(
                    run_id=manifest.run_id,
                    run_dir=str(run_path),
                    dry_run=False,
                    resumed=resumed,
                    exit_code=stop_exit_code,
                    status=stop_status,
                    site_groups=list(manifest.config['site_groups']),
                    plan=list(manifest.plan),
                    classifications=[c.to_dict() for c in classifications],
                    executed_cells=executed_cells,
                    skipped_cells=skipped_cells,
                    archived_cells=archived_cells,
                    docker_reports=docker_reports,
                    error=stop_error,
                )

    except KeyboardInterrupt:
        return SerialRunResult(
            run_id=manifest.run_id,
            run_dir=str(run_path),
            dry_run=False,
            resumed=resumed,
            exit_code=130,
            status='interrupted',
            site_groups=list(manifest.config['site_groups']),
            plan=list(manifest.plan),
            classifications=[c.to_dict() for c in classifications],
            executed_cells=executed_cells,
            skipped_cells=skipped_cells,
            archived_cells=archived_cells,
            docker_reports=docker_reports,
            interrupted_signal=outer_sig,
            error='interrupted',
        )
    finally:
        for sig, handler in outer_prev_handlers.items():
            signal.signal(sig, handler)

    return SerialRunResult(
        run_id=manifest.run_id,
        run_dir=str(run_path),
        dry_run=False,
        resumed=resumed,
        exit_code=0,
        status='completed',
        site_groups=list(manifest.config['site_groups']),
        plan=list(manifest.plan),
        classifications=[c.to_dict() for c in classifications],
        executed_cells=executed_cells,
        skipped_cells=skipped_cells,
        archived_cells=archived_cells,
        docker_reports=docker_reports,
    )
