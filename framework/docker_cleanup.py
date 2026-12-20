"""Scoped, fail-closed Docker teardown for benchmark runs.

Every Docker resource created during a benchmark run is tracked by two independent mechanisms:
1. Live Docker labels (`kitsune-benchmark.managed=true`, `kitsune-benchmark.run-id=<run_id>`, and
   optionally `kitsune-benchmark.site=<site>`).
2. A persisted per-run JSON ledger written atomically (mode `0o600`) that captures pre-existing
   resources before the run starts, sites started by the run, exact resource IDs/names registered
   at creation, and resources already verified removed.

Hard safety invariants enforced in code:
- Never invoke global Docker prune (`volume/system/container/network/image prune`).
- Never match or delete resources by name substring or wildcard.
- Never remove or force-remove Docker images (`rmi`, `image rm`).
- Never delete any resource observed before the run started (`preexisting`).
- Fail closed on missing, unreadable, corrupt, schema-invalid, or `run_id`-mismatched ledgers,
  and skip any individual resource whose live `inspect` metadata does not unambiguously match the
  run's ownership labels and exact ID/name.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import tempfile
import threading
from typing import Any, Callable, Literal, Protocol, Sequence, runtime_checkable

RUN_ID_LABEL = 'kitsune-benchmark.run-id'
SITE_LABEL = 'kitsune-benchmark.site'
MANAGED_LABEL = 'kitsune-benchmark.managed'
MANAGED_VALUE = 'true'

LEDGER_VERSION = 1
RESOURCE_KINDS: tuple[str, ...] = ('containers', 'volumes', 'networks')
STOP_SIGNALS: tuple[int, ...] = tuple(
    s for s in (getattr(signal, 'SIGTERM', None), getattr(signal, 'SIGINT', None)) if s is not None
)

_SAFE_ID_RE = re.compile(r'\A[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,255}\Z')
_NOT_FOUND_RE = re.compile(
    r'(?:no such (?:container|volume|network|object)|(?:container|volume|network)\s+\S+\s+not found)',
    re.IGNORECASE,
)
_PROHIBITED_DOCKER_TOKENS = frozenset({'prune', 'rmi', 'image', 'system'})
_SINGULAR_KIND: dict[str, Literal['container', 'volume', 'network']] = {
    'containers': 'container',
    'volumes': 'volume',
    'networks': 'network',
}


class DockerCleanupError(RuntimeError):
    """Base error for scoped Docker cleanup operations."""


class LedgerValidationError(DockerCleanupError):
    """Raised when a run ledger is missing, unreadable, corrupt, or schema-invalid."""


class UnsafeDockerCommandError(ValueError):
    """Raised when a disallowed or wildcard Docker command is constructed."""


class DockerError(DockerCleanupError):
    """Raised when a Docker CLI/daemon operation fails unexpectedly."""


class DockerNotFoundError(DockerError):
    """Raised when Docker definitively reports a resource no longer exists."""


class DockerAmbiguousError(DockerError):
    """Raised when Docker inspect metadata is malformed, multi-valued, or ambiguous."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_identifier(value: Any, label: str = 'identifier') -> str:
    """Validate an exact resource ID, volume name, site name, or run ID (no flags or wildcards)."""
    if not isinstance(value, str) or not value:
        raise ValueError(f'{label} must be a non-empty string')
    if any(ch in value for ch in ('*', '?', '[', ']')):
        raise ValueError(f'{label} must not contain wildcard characters: {value!r}')
    if not _SAFE_ID_RE.fullmatch(value):
        raise ValueError(f'invalid {label}: {value!r}')
    return value


def ownership_labels(run_id: str, site: str | None = None) -> dict[str, str]:
    """Return the canonical Docker ownership labels for a benchmark run."""
    rid = validate_identifier(run_id, 'run_id')
    labels = {
        MANAGED_LABEL: MANAGED_VALUE,
        RUN_ID_LABEL: rid,
    }
    if site is not None:
        labels[SITE_LABEL] = validate_identifier(site, 'site')
    return labels


def docker_label_args(run_id: str, site: str | None = None) -> list[str]:
    """Return deterministic `--label k=v` CLI flags for Docker resource creation."""
    args: list[str] = []
    for key, val in sorted(ownership_labels(run_id, site=site).items()):
        args.extend(['--label', f'{key}={val}'])
    return args


def _dedupe_preserve_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


@dataclass(frozen=True)
class OwnedResource:
    """A single run-owned Docker resource recorded in the run ledger."""

    id: str
    site: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {'id': self.id, 'site': self.site}

    @classmethod
    def from_dict(cls, data: Any, kind: str) -> OwnedResource:
        if not isinstance(data, dict):
            raise LedgerValidationError(f'owned.{kind} entry must be an object')
        extra = set(data) - {'id', 'site'}
        if extra or 'id' not in data:
            raise LedgerValidationError(f'owned.{kind} entry has invalid keys')
        try:
            rid = validate_identifier(data['id'], f'owned.{kind}.id')
            site = validate_identifier(data['site'], f'owned.{kind}.site') if data.get('site') is not None else None
        except ValueError as exc:
            raise LedgerValidationError(str(exc)) from exc
        return cls(id=rid, site=site)


@dataclass(frozen=True)
class DockerResourceInfo:
    """Live metadata returned by Docker inspect for a single container, volume, or network."""

    kind: Literal['container', 'volume', 'network']
    resource_id: str
    name: str | None = None
    labels: dict[str, str] | None = None
    running: bool | None = None


@dataclass
class ResourceReport:
    """Structured per-category teardown breakdown."""

    planned: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    already_gone: list[str] = field(default_factory=list)
    skipped_ambiguous: list[dict[str, str]] = field(default_factory=list)
    preserved_preexisting: list[str] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            'planned': list(self.planned),
            'removed': list(self.removed),
            'already_gone': list(self.already_gone),
            'skipped_ambiguous': [dict(item) for item in self.skipped_ambiguous],
            'preserved_preexisting': list(self.preserved_preexisting),
            'errors': [dict(item) for item in self.errors],
        }


@dataclass
class TeardownReport:
    """Structured teardown or dry-run preview report."""

    run_id: str
    dry_run: bool
    fail_closed: bool = False
    fail_closed_reason: str | None = None
    sites: ResourceReport = field(default_factory=ResourceReport)
    containers: ResourceReport = field(default_factory=ResourceReport)
    volumes: ResourceReport = field(default_factory=ResourceReport)
    networks: ResourceReport = field(default_factory=ResourceReport)

    @property
    def has_errors(self) -> bool:
        return any(bucket.errors for bucket in (self.sites, self.containers, self.volumes, self.networks))

    @property
    def has_ambiguous(self) -> bool:
        return any(bucket.skipped_ambiguous for bucket in (self.sites, self.containers, self.volumes, self.networks))

    @property
    def ok(self) -> bool:
        return not self.fail_closed and not self.has_errors

    def bucket(self, kind: str) -> ResourceReport:
        if kind == 'sites':
            return self.sites
        if kind == 'containers':
            return self.containers
        if kind == 'volumes':
            return self.volumes
        if kind == 'networks':
            return self.networks
        raise KeyError(f'unknown report bucket: {kind!r}')

    def to_dict(self) -> dict[str, Any]:
        return {
            'run_id': self.run_id,
            'dry_run': self.dry_run,
            'fail_closed': self.fail_closed,
            'fail_closed_reason': self.fail_closed_reason,
            'sites': self.sites.to_dict(),
            'containers': self.containers.to_dict(),
            'volumes': self.volumes.to_dict(),
            'networks': self.networks.to_dict(),
        }

    def format_text(self) -> str:
        mode = 'DRY-RUN PREVIEW' if self.dry_run else 'TEARDOWN'
        lines = [f'[{mode}] run_id={self.run_id}']
        if self.fail_closed:
            lines.append(f'FAIL CLOSED: {self.fail_closed_reason or "unknown reason"}')
            lines.append('No Docker resources or sites were modified.')
            return '\n'.join(lines)
        for name, bucket in (
            ('sites', self.sites),
            ('containers', self.containers),
            ('volumes', self.volumes),
            ('networks', self.networks),
        ):
            action = 'planned' if self.dry_run else 'removed'
            action_items = bucket.planned if self.dry_run else bucket.removed
            lines.append(
                f'{name}: {action}={len(action_items)} already_gone={len(bucket.already_gone)} '
                f'skipped_ambiguous={len(bucket.skipped_ambiguous)} '
                f'preserved_preexisting={len(bucket.preserved_preexisting)} errors={len(bucket.errors)}'
            )
            for item in action_items:
                lines.append(f'  {action}: {item}')
            for item in bucket.skipped_ambiguous:
                lines.append(f'  skipped_ambiguous: {item["id"]} ({item["reason"]})')
            for item in bucket.errors:
                lines.append(f'  error: {item["id"]} ({item["reason"]})')
        return '\n'.join(lines)


def _validate_id_list(raw: Any, label: str) -> list[str]:
    if not isinstance(raw, list):
        raise LedgerValidationError(f'{label} must be a list')
    out: list[str] = []
    for item in raw:
        try:
            out.append(validate_identifier(item, label))
        except ValueError as exc:
            raise LedgerValidationError(str(exc)) from exc
    return _dedupe_preserve_order(out)


def _validate_kind_id_map(raw: Any, section: str) -> dict[str, list[str]]:
    if not isinstance(raw, dict):
        raise LedgerValidationError(f'{section} must be an object')
    if set(raw) != set(RESOURCE_KINDS):
        raise LedgerValidationError(f'{section} must have exact keys {sorted(RESOURCE_KINDS)}')
    return {kind: _validate_id_list(raw[kind], f'{section}.{kind}') for kind in RESOURCE_KINDS}


@dataclass
class RunLedger:
    """Persisted ownership ledger for a single benchmark run."""

    run_id: str
    version: int = LEDGER_VERSION
    created_at: str = field(default_factory=_utc_now_iso)
    preexisting: dict[str, list[str]] = field(
        default_factory=lambda: {kind: [] for kind in RESOURCE_KINDS}
    )
    started_sites: list[str] = field(default_factory=list)
    stopped_sites: list[str] = field(default_factory=list)
    owned: dict[str, list[OwnedResource]] = field(
        default_factory=lambda: {kind: [] for kind in RESOURCE_KINDS}
    )
    removed: dict[str, list[str]] = field(
        default_factory=lambda: {kind: [] for kind in RESOURCE_KINDS}
    )

    def __post_init__(self) -> None:
        validate_identifier(self.run_id, 'run_id')
        if type(self.version) is not int or self.version != LEDGER_VERSION:
            raise LedgerValidationError(f'unsupported ledger version: {self.version!r}')
        if not isinstance(self.created_at, str) or not self.created_at.strip():
            raise LedgerValidationError('created_at must be a non-empty string')

    @classmethod
    def create(cls, run_id: str, client: DockerClient) -> RunLedger:
        """Create a new ledger capturing pre-existing containers, volumes, and networks."""
        rid = validate_identifier(run_id, 'run_id')
        preexisting = {
            'containers': sorted(_validate_id_list(client.list_container_ids(), 'preexisting.containers')),
            'volumes': sorted(_validate_id_list(client.list_volume_names(), 'preexisting.volumes')),
            'networks': sorted(_validate_id_list(client.list_network_ids(), 'preexisting.networks')),
        }
        return cls(run_id=rid, preexisting=preexisting)

    def record_site(self, site: str) -> None:
        name = validate_identifier(site, 'site')
        if name not in self.started_sites:
            self.started_sites.append(name)

    def _record_owned(self, kind: str, resource_id: str, site: str | None = None) -> None:
        rid = validate_identifier(resource_id, f'{kind} id')
        site_val = validate_identifier(site, 'site') if site is not None else None
        if rid in self.preexisting[kind]:
            raise ValueError(f'refusing to register preexisting {kind[:-1]} as run-owned: {rid}')
        for existing in self.owned[kind]:
            if existing.id == rid:
                if existing.site != site_val:
                    raise ValueError(
                        f'{kind[:-1]} {rid} already registered for site {existing.site!r}, got {site_val!r}'
                    )
                return
        self.owned[kind].append(OwnedResource(id=rid, site=site_val))

    def record_container(self, container_id: str, site: str | None = None) -> None:
        self._record_owned('containers', container_id, site=site)

    def record_volume(self, volume_name: str, site: str | None = None) -> None:
        self._record_owned('volumes', volume_name, site=site)

    def record_network(self, network_id: str, site: str | None = None) -> None:
        self._record_owned('networks', network_id, site=site)

    def mark_site_stopped(self, site: str) -> None:
        name = validate_identifier(site, 'site')
        if name not in self.stopped_sites:
            self.stopped_sites.append(name)

    def mark_removed(self, kind: str, resource_id: str) -> None:
        if kind not in RESOURCE_KINDS:
            raise ValueError(f'unknown resource kind: {kind!r}')
        rid = validate_identifier(resource_id, f'{kind} id')
        if rid not in self.removed[kind]:
            self.removed[kind].append(rid)

    def to_dict(self) -> dict[str, Any]:
        return {
            'version': self.version,
            'run_id': self.run_id,
            'created_at': self.created_at,
            'preexisting': {kind: list(self.preexisting[kind]) for kind in RESOURCE_KINDS},
            'started_sites': list(self.started_sites),
            'stopped_sites': list(self.stopped_sites),
            'owned': {kind: [entry.to_dict() for entry in self.owned[kind]] for kind in RESOURCE_KINDS},
            'removed': {kind: list(self.removed[kind]) for kind in RESOURCE_KINDS},
        }

    @classmethod
    def from_dict(cls, data: Any) -> RunLedger:
        if not isinstance(data, dict):
            raise LedgerValidationError('ledger root must be a JSON object')
        required_keys = {'version', 'run_id', 'created_at', 'preexisting', 'started_sites', 'owned', 'removed'}
        allowed_keys = required_keys | {'stopped_sites'}
        missing = required_keys - set(data)
        extra = set(data) - allowed_keys
        if missing:
            raise LedgerValidationError(f'ledger missing required keys: {sorted(missing)}')
        if extra:
            raise LedgerValidationError(f'ledger has unexpected keys: {sorted(extra)}')
        version = data['version']
        if type(version) is not int or version != LEDGER_VERSION:
            raise LedgerValidationError(f'unsupported ledger version: {version!r}')
        try:
            run_id = validate_identifier(data['run_id'], 'run_id')
        except ValueError as exc:
            raise LedgerValidationError(str(exc)) from exc
        created_at = data['created_at']
        if not isinstance(created_at, str) or not created_at.strip():
            raise LedgerValidationError('created_at must be a non-empty string')

        preexisting = _validate_kind_id_map(data['preexisting'], 'preexisting')
        started_sites = _validate_id_list(data['started_sites'], 'started_sites')
        stopped_sites = _validate_id_list(data.get('stopped_sites', []), 'stopped_sites')
        removed = _validate_kind_id_map(data['removed'], 'removed')

        raw_owned = data['owned']
        if not isinstance(raw_owned, dict) or set(raw_owned) != set(RESOURCE_KINDS):
            raise LedgerValidationError(f'owned must be an object with exact keys {sorted(RESOURCE_KINDS)}')
        owned: dict[str, list[OwnedResource]] = {}
        for kind in RESOURCE_KINDS:
            entries = raw_owned[kind]
            if not isinstance(entries, list):
                raise LedgerValidationError(f'owned.{kind} must be a list')
            seen: dict[str, str | None] = {}
            parsed: list[OwnedResource] = []
            for raw_entry in entries:
                entry = OwnedResource.from_dict(raw_entry, kind)
                if entry.id in seen:
                    if seen[entry.id] != entry.site:
                        raise LedgerValidationError(f'conflicting duplicate entry in owned.{kind}: {entry.id}')
                    continue
                seen[entry.id] = entry.site
                parsed.append(entry)
            owned[kind] = parsed

        return cls(
            run_id=run_id,
            version=version,
            created_at=created_at,
            preexisting=preexisting,
            started_sites=started_sites,
            stopped_sites=stopped_sites,
            owned=owned,
            removed=removed,
        )

    def save(self, path: Path | str) -> Path:
        """Persist ledger atomically via temp file + `os.replace` with `0o600` permissions."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), indent=2, sort_keys=False) + '\n'
        fd, tmp_name = tempfile.mkstemp(prefix='.docker-ledger-', suffix='.tmp', dir=str(target.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                if os.name != 'nt' and hasattr(os, 'fchmod'):
                    os.fchmod(handle.fileno(), 0o600)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            if os.name != 'nt' and not hasattr(os, 'fchmod'):
                os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, target)
            if os.name != 'nt':
                os.chmod(target, 0o600)
        except BaseException:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return target

    @classmethod
    def load(cls, path: Path | str) -> RunLedger:
        """Load and strictly validate a persisted run ledger."""
        target = Path(path)
        try:
            text = target.read_text(encoding='utf-8')
        except FileNotFoundError as exc:
            raise LedgerValidationError(f'ledger file not found: {target}') from exc
        except (OSError, UnicodeDecodeError) as exc:
            raise LedgerValidationError(f'ledger file unreadable: {type(exc).__name__}') from exc
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LedgerValidationError(f'ledger JSON is corrupted: line {exc.lineno} col {exc.colno}') from exc
        return cls.from_dict(data)


@runtime_checkable
class DockerClient(Protocol):
    """Minimal exact-ID Docker interface (no prune, wildcard, or image-removal methods)."""

    def list_container_ids(self) -> list[str]: ...
    def list_volume_names(self) -> list[str]: ...
    def list_network_ids(self) -> list[str]: ...
    def inspect_container(self, container_id: str) -> DockerResourceInfo: ...
    def inspect_volume(self, volume_name: str) -> DockerResourceInfo: ...
    def inspect_network(self, network_id: str) -> DockerResourceInfo: ...
    def stop_container(self, container_id: str, timeout: int = 10) -> None: ...
    def remove_container(self, container_id: str) -> None: ...
    def remove_volume(self, volume_name: str) -> None: ...
    def remove_network(self, network_id: str) -> None: ...


def validate_docker_argv(argv: Sequence[str], docker_bin: str = 'docker') -> None:
    """Enforce the exact-ID allowlist for Docker CLI commands.

    Rejects global prune, image removal, force/volume flags on `rm`, filter/wildcard matching,
    and any command shape outside the read-only listing/inspect and exact-ID stop/rm allowlist.
    """
    args = list(argv)
    if len(args) < 2 or args[0] != docker_bin:
        raise UnsafeDockerCommandError('command must invoke the configured docker executable')
    rest = args[1:]
    if rest[0] in _PROHIBITED_DOCKER_TOKENS or (
        len(rest) >= 2 and rest[0] != 'rm' and rest[1] in _PROHIBITED_DOCKER_TOKENS
    ):
        raise UnsafeDockerCommandError(f'prohibited docker subcommand in {rest!r}')
    if rest in (
        ['ps', '-aq', '--no-trunc'],
        ['volume', 'ls', '-q'],
        ['network', 'ls', '-q', '--no-trunc'],
    ):
        return
    if len(rest) == 3 and rest[:2] == ['inspect', '--type=container']:
        validate_identifier(rest[2], 'container_id')
        return
    if len(rest) == 3 and rest[:2] in (['volume', 'inspect'], ['network', 'inspect']):
        validate_identifier(rest[2], 'resource_id')
        return
    if len(rest) == 4 and rest[:2] == ['stop', '-t']:
        if not rest[2].isdigit():
            raise UnsafeDockerCommandError(f'invalid stop timeout: {rest[2]!r}')
        validate_identifier(rest[3], 'container_id')
        return
    if len(rest) == 2 and rest[0] == 'rm':
        validate_identifier(rest[1], 'container_id')
        return
    if len(rest) == 3 and rest[:2] in (['volume', 'rm'], ['network', 'rm']):
        validate_identifier(rest[2], 'resource_id')
        return
    raise UnsafeDockerCommandError(f'disallowed docker command shape: {rest!r}')


def _parse_labels(raw: Any) -> dict[str, str] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise DockerAmbiguousError('inspect labels field is not an object')
    labels: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise DockerAmbiguousError('inspect labels must map strings to strings')
        labels[key] = value
    return labels


class SubprocessDockerClient:
    """Safe Docker CLI client that invokes only allowlisted, exact-ID Docker commands."""

    def __init__(
        self,
        docker_bin: str = 'docker',
        *,
        timeout: float = 30.0,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ) -> None:
        if not isinstance(docker_bin, str) or not docker_bin.strip():
            raise ValueError('docker_bin must be a non-empty string')
        self.docker_bin = docker_bin
        self.timeout = timeout
        self._runner = runner

    def _run(self, *args: str) -> str:
        argv = [self.docker_bin, *args]
        validate_docker_argv(argv, docker_bin=self.docker_bin)
        op = ' '.join(args[:2])
        try:
            proc = self._runner(
                argv,
                shell=False,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DockerError(f'docker {op} timed out') from exc
        except OSError as exc:
            raise DockerError(f'docker {op} failed to start: {type(exc).__name__}') from exc
        if proc.returncode != 0:
            stderr = proc.stderr or ''
            if _NOT_FOUND_RE.search(stderr):
                raise DockerNotFoundError(f'resource not found during docker {op}')
            raise DockerError(f'docker {op} failed with exit status {proc.returncode}')
        return proc.stdout

    def list_container_ids(self) -> list[str]:
        out = self._run('ps', '-aq', '--no-trunc')
        return [line.strip() for line in out.splitlines() if line.strip()]

    def list_volume_names(self) -> list[str]:
        out = self._run('volume', 'ls', '-q')
        return [line.strip() for line in out.splitlines() if line.strip()]

    def list_network_ids(self) -> list[str]:
        out = self._run('network', 'ls', '-q', '--no-trunc')
        return [line.strip() for line in out.splitlines() if line.strip()]

    def _parse_single_inspect(self, raw_json: str, kind: str) -> dict[str, Any]:
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise DockerAmbiguousError(f'{kind} inspect returned invalid JSON') from exc
        if not isinstance(parsed, list) or len(parsed) != 1 or not isinstance(parsed[0], dict):
            raise DockerAmbiguousError(f'{kind} inspect did not return a single object')
        return parsed[0]

    def inspect_container(self, container_id: str) -> DockerResourceInfo:
        cid = validate_identifier(container_id, 'container_id')
        obj = self._parse_single_inspect(self._run('inspect', '--type=container', cid), 'container')
        live_id = obj.get('Id')
        if not isinstance(live_id, str) or not live_id:
            raise DockerAmbiguousError('container inspect missing Id')
        config = obj.get('Config')
        if not isinstance(config, dict):
            raise DockerAmbiguousError('container inspect missing Config')
        labels = _parse_labels(config.get('Labels'))
        state = obj.get('State')
        running = state.get('Running') if isinstance(state, dict) and isinstance(state.get('Running'), bool) else None
        name = obj.get('Name') if isinstance(obj.get('Name'), str) else None
        return DockerResourceInfo(kind='container', resource_id=live_id, name=name, labels=labels, running=running)

    def inspect_volume(self, volume_name: str) -> DockerResourceInfo:
        vname = validate_identifier(volume_name, 'volume_name')
        obj = self._parse_single_inspect(self._run('volume', 'inspect', vname), 'volume')
        live_name = obj.get('Name')
        if not isinstance(live_name, str) or not live_name:
            raise DockerAmbiguousError('volume inspect missing Name')
        labels = _parse_labels(obj.get('Labels'))
        return DockerResourceInfo(kind='volume', resource_id=live_name, name=live_name, labels=labels)

    def inspect_network(self, network_id: str) -> DockerResourceInfo:
        nid = validate_identifier(network_id, 'network_id')
        obj = self._parse_single_inspect(self._run('network', 'inspect', nid), 'network')
        live_id = obj.get('Id')
        if not isinstance(live_id, str) or not live_id:
            raise DockerAmbiguousError('network inspect missing Id')
        labels = _parse_labels(obj.get('Labels'))
        name = obj.get('Name') if isinstance(obj.get('Name'), str) else None
        return DockerResourceInfo(kind='network', resource_id=live_id, name=name, labels=labels)

    def stop_container(self, container_id: str, timeout: int = 10) -> None:
        cid = validate_identifier(container_id, 'container_id')
        if type(timeout) is not int or timeout < 0:
            raise ValueError('timeout must be a non-negative integer')
        self._run('stop', '-t', str(timeout), cid)

    def remove_container(self, container_id: str) -> None:
        cid = validate_identifier(container_id, 'container_id')
        self._run('rm', cid)

    def remove_volume(self, volume_name: str) -> None:
        vname = validate_identifier(volume_name, 'volume_name')
        self._run('volume', 'rm', vname)

    def remove_network(self, network_id: str) -> None:
        nid = validate_identifier(network_id, 'network_id')
        self._run('network', 'rm', nid)


def build_site_stopper(
    command_template: str,
    *,
    timeout: float = 120.0,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> Callable[[str], None]:
    """Build a safe, non-shell site stopper callable from a command template.

    Tokens are split with `shlex.split`. If `{site}` appears in any token it is substituted
    with the validated site name; otherwise the site name is appended as the final argument.
    Errors never include raw stdout, stderr, or command arguments that could contain secrets.
    """
    tokens = shlex.split(command_template)
    if not tokens:
        raise ValueError('site stop command template must not be empty')
    if Path(tokens[0]).name == 'docker' and any(tok in _PROHIBITED_DOCKER_TOKENS for tok in tokens[1:]):
        raise UnsafeDockerCommandError('site stop command must not invoke global docker prune or image removal')

    def stop_site(site: str) -> None:
        validated = validate_identifier(site, 'site')
        if any('{site}' in tok for tok in tokens):
            argv = [tok.replace('{site}', validated) for tok in tokens]
        else:
            argv = [*tokens, validated]
        try:
            proc = runner(
                argv,
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DockerCleanupError(f'site stop timed out for {validated}') from exc
        except OSError as exc:
            raise DockerCleanupError(f'site stop failed to start for {validated}: {type(exc).__name__}') from exc
        if proc.returncode != 0:
            raise DockerCleanupError(f'site stop failed for {validated} (exit {proc.returncode})')

    return stop_site


def _inspect_resource(client: DockerClient, kind: str, resource_id: str) -> DockerResourceInfo:
    if kind == 'containers':
        return client.inspect_container(resource_id)
    if kind == 'volumes':
        return client.inspect_volume(resource_id)
    if kind == 'networks':
        return client.inspect_network(resource_id)
    raise ValueError(f'unknown resource kind: {kind!r}')


def _verify_live_ownership(
    kind: str,
    entry: OwnedResource,
    ledger: RunLedger,
    info: DockerResourceInfo,
) -> str | None:
    """Return None when ownership is unambiguously verified, else a fail-closed reason."""
    expected_kind = _SINGULAR_KIND[kind]
    if info.kind != expected_kind:
        return f'unexpected resource kind: got {info.kind!r}, expected {expected_kind!r}'
    if info.resource_id != entry.id:
        return f'live id mismatch: inspect returned {info.resource_id!r}, ledger has {entry.id!r}'
    if not isinstance(info.labels, dict):
        return 'live resource has missing labels'
    managed = info.labels.get(MANAGED_LABEL)
    if managed != MANAGED_VALUE:
        return f'missing or invalid {MANAGED_LABEL} label: {managed!r}'
    live_run_id = info.labels.get(RUN_ID_LABEL)
    if live_run_id != ledger.run_id:
        return f'{RUN_ID_LABEL} mismatch: live={live_run_id!r}, expected={ledger.run_id!r}'
    if entry.site is not None and SITE_LABEL in info.labels and info.labels[SITE_LABEL] != entry.site:
        return f'{SITE_LABEL} mismatch: live={info.labels[SITE_LABEL]!r}, ledger={entry.site!r}'
    return None


def _persist_if_configured(ledger: RunLedger, ledger_path: Path | str | None, dry_run: bool) -> None:
    if ledger_path is not None and not dry_run:
        ledger.save(ledger_path)


def teardown(
    ledger: RunLedger,
    client: DockerClient,
    *,
    expected_run_id: str | None = None,
    ledger_path: Path | str | None = None,
    site_stopper: Callable[[str], None] | None = None,
    dry_run: bool = False,
    stop_timeout: int = 10,
) -> TeardownReport:
    """Execute or preview scoped teardown for a validated RunLedger.

    Teardown order:
    1. Stop sites in `ledger.started_sites` (reverse order) via `site_stopper`.
    2. Stop and remove verified run-owned containers (exact IDs).
    3. Remove verified run-owned volumes (exact names).
    4. Remove verified run-owned networks (exact IDs).
    Images and any pre-existing or ambiguous resources are never touched.
    """
    report_run_id = expected_run_id if isinstance(expected_run_id, str) and expected_run_id else ledger.run_id
    if expected_run_id is not None:
        try:
            validate_identifier(expected_run_id, 'expected_run_id')
        except ValueError as exc:
            return TeardownReport(
                run_id=str(expected_run_id),
                dry_run=dry_run,
                fail_closed=True,
                fail_closed_reason=str(exc),
            )
        if ledger.run_id != expected_run_id:
            return TeardownReport(
                run_id=expected_run_id,
                dry_run=dry_run,
                fail_closed=True,
                fail_closed_reason=f'run_id mismatch: ledger has {ledger.run_id!r}, expected {expected_run_id!r}',
            )

    try:
        # Defense-in-depth: validate in-memory ledger integrity before any mutation.
        RunLedger.from_dict(ledger.to_dict())
    except LedgerValidationError as exc:
        return TeardownReport(
            run_id=report_run_id,
            dry_run=dry_run,
            fail_closed=True,
            fail_closed_reason=str(exc),
        )

    report = TeardownReport(run_id=ledger.run_id, dry_run=dry_run)
    for kind in RESOURCE_KINDS:
        report.bucket(kind).preserved_preexisting.extend(ledger.preexisting[kind])

    # 1. Stop sites through the site lifecycle first (reverse start order).
    stopped_set = set(ledger.stopped_sites)
    for site in reversed(ledger.started_sites):
        if site in stopped_set:
            report.sites.already_gone.append(site)
            continue
        if dry_run:
            report.sites.planned.append(site)
            continue
        if site_stopper is None:
            continue
        try:
            site_stopper(site)
        except Exception as exc:
            report.sites.errors.append({'id': site, 'reason': str(exc) or type(exc).__name__})
        else:
            report.sites.removed.append(site)
            ledger.mark_site_stopped(site)
            stopped_set.add(site)
            _persist_if_configured(ledger, ledger_path, dry_run)

    # 2-4. Containers -> volumes -> networks (exact IDs only, live-verified before deletion).
    for kind in RESOURCE_KINDS:
        bucket = report.bucket(kind)
        preexisting_set = set(ledger.preexisting[kind])
        removed_set = set(ledger.removed[kind])

        for entry in ledger.owned[kind]:
            rid = entry.id
            if rid in preexisting_set:
                if rid not in bucket.preserved_preexisting:
                    bucket.preserved_preexisting.append(rid)
                continue
            if rid in removed_set:
                bucket.already_gone.append(rid)
                continue

            try:
                info = _inspect_resource(client, kind, rid)
            except DockerNotFoundError:
                bucket.already_gone.append(rid)
                if not dry_run:
                    ledger.mark_removed(kind, rid)
                    removed_set.add(rid)
                    _persist_if_configured(ledger, ledger_path, dry_run)
                continue
            except DockerAmbiguousError as exc:
                bucket.skipped_ambiguous.append({'id': rid, 'reason': str(exc)})
                continue
            except DockerError as exc:
                bucket.errors.append({'id': rid, 'reason': str(exc)})
                continue

            mismatch_reason = _verify_live_ownership(kind, entry, ledger, info)
            if mismatch_reason is not None:
                bucket.skipped_ambiguous.append({'id': rid, 'reason': mismatch_reason})
                continue

            if dry_run:
                bucket.planned.append(rid)
                continue

            try:
                if kind == 'containers':
                    if info.running is not False:
                        client.stop_container(rid, timeout=stop_timeout)
                    client.remove_container(rid)
                elif kind == 'volumes':
                    client.remove_volume(rid)
                elif kind == 'networks':
                    client.remove_network(rid)
            except DockerNotFoundError:
                bucket.already_gone.append(rid)
                ledger.mark_removed(kind, rid)
                removed_set.add(rid)
                _persist_if_configured(ledger, ledger_path, dry_run)
            except DockerError as exc:
                bucket.errors.append({'id': rid, 'reason': str(exc)})
            else:
                bucket.removed.append(rid)
                ledger.mark_removed(kind, rid)
                removed_set.add(rid)
                _persist_if_configured(ledger, ledger_path, dry_run)

    return report


def teardown_from_ledger(
    ledger_path: Path | str,
    run_id: str,
    client: DockerClient,
    *,
    site_stopper: Callable[[str], None] | None = None,
    dry_run: bool = False,
    stop_timeout: int = 10,
) -> TeardownReport:
    """Load a persisted run ledger, verify `run_id`, and run or preview scoped teardown.

    Fails closed (`fail_closed=True`, zero mutations) if the ledger is missing, unreadable,
    corrupted, schema-invalid, or belongs to a different `run_id`.
    """
    try:
        validated_run_id = validate_identifier(run_id, 'run_id')
    except ValueError as exc:
        return TeardownReport(
            run_id=str(run_id),
            dry_run=dry_run,
            fail_closed=True,
            fail_closed_reason=str(exc),
        )
    try:
        ledger = RunLedger.load(ledger_path)
    except LedgerValidationError as exc:
        return TeardownReport(
            run_id=validated_run_id,
            dry_run=dry_run,
            fail_closed=True,
            fail_closed_reason=str(exc),
        )
    return teardown(
        ledger,
        client,
        expected_run_id=validated_run_id,
        ledger_path=None if dry_run else ledger_path,
        site_stopper=site_stopper,
        dry_run=dry_run,
        stop_timeout=stop_timeout,
    )


def preview_teardown(
    ledger_path: Path | str,
    run_id: str,
    client: DockerClient,
    *,
    site_stopper: Callable[[str], None] | None = None,
) -> TeardownReport:
    """Dry-run teardown preview from a persisted ledger (guarantees zero mutations)."""
    return teardown_from_ledger(
        ledger_path,
        run_id,
        client,
        site_stopper=site_stopper,
        dry_run=True,
    )


class ScopedDockerLifecycle:
    """Context manager tracking run-owned Docker resources with signal-safe scoped teardown."""

    def __init__(
        self,
        run_id: str,
        ledger_path: Path | str,
        client: DockerClient,
        *,
        site_stopper: Callable[[str], None] | None = None,
        install_signal_handlers: bool = True,
        dry_run: bool = False,
        stop_timeout: int = 10,
    ) -> None:
        self.run_id = validate_identifier(run_id, 'run_id')
        self.ledger_path = Path(ledger_path)
        self.client = client
        self.site_stopper = site_stopper
        self.install_signal_handlers = install_signal_handlers
        self.dry_run = dry_run
        self.stop_timeout = stop_timeout
        self.ledger: RunLedger | None = None
        self.report: TeardownReport | None = None
        self.interrupted_signal: int | None = None
        self._previous_handlers: dict[int, Any] = {}
        self._defer_depth: int = 0
        self._pending_signal: int | None = None
        self._clean_teardown_done: bool = False

    def labels(self, site: str | None = None) -> dict[str, str]:
        return ownership_labels(self.run_id, site=site)

    def _require_ledger(self) -> RunLedger:
        if self.ledger is None:
            raise RuntimeError('ScopedDockerLifecycle must be entered before recording resources')
        return self.ledger

    def _record_and_persist(self, mutate: Callable[[RunLedger], None]) -> None:
        ledger = self._require_ledger()
        self._defer_depth += 1
        try:
            mutate(ledger)
            ledger.save(self.ledger_path)
            self._clean_teardown_done = False
        finally:
            self._defer_depth -= 1
        if self._defer_depth == 0 and self._pending_signal is not None:
            self._pending_signal = None
            if self._previous_handlers:
                for sig in STOP_SIGNALS:
                    signal.signal(sig, signal.SIG_IGN)
            raise KeyboardInterrupt

    def record_site(self, site: str) -> None:
        self._record_and_persist(lambda ledger: ledger.record_site(site))

    def record_container(self, container_id: str, site: str | None = None) -> None:
        self._record_and_persist(lambda ledger: ledger.record_container(container_id, site=site))

    def record_volume(self, volume_name: str, site: str | None = None) -> None:
        self._record_and_persist(lambda ledger: ledger.record_volume(volume_name, site=site))

    def record_network(self, network_id: str, site: str | None = None) -> None:
        self._record_and_persist(lambda ledger: ledger.record_network(network_id, site=site))

    def preview(self) -> TeardownReport:
        self._require_ledger()
        return preview_teardown(
            self.ledger_path,
            self.run_id,
            self.client,
            site_stopper=self.site_stopper,
        )

    def teardown(self, *, dry_run: bool | None = None) -> TeardownReport:
        self._require_ledger()
        effective_dry_run = self.dry_run if dry_run is None else dry_run
        report = teardown_from_ledger(
            self.ledger_path,
            self.run_id,
            self.client,
            site_stopper=self.site_stopper,
            dry_run=effective_dry_run,
            stop_timeout=self.stop_timeout,
        )
        self.report = report
        if not report.fail_closed and not effective_dry_run:
            self.ledger = RunLedger.load(self.ledger_path)
            self._clean_teardown_done = not report.has_errors
        return report

    def _handle_stop_signal(self, signum: int, _frame: Any) -> None:
        self.interrupted_signal = signum
        if self._defer_depth > 0:
            self._pending_signal = signum
            if self._previous_handlers:
                for sig in STOP_SIGNALS:
                    signal.signal(sig, signal.SIG_IGN)
            return
        for sig in STOP_SIGNALS:
            signal.signal(sig, signal.SIG_IGN)
        raise KeyboardInterrupt

    def _install_signals(self) -> None:
        if not self.install_signal_handlers:
            return
        if threading.current_thread() is not threading.main_thread():
            return
        self._previous_handlers = {sig: signal.signal(sig, self._handle_stop_signal) for sig in STOP_SIGNALS}

    def _restore_signals(self) -> None:
        for sig, handler in self._previous_handlers.items():
            signal.signal(sig, handler)
        self._previous_handlers = {}

    def __enter__(self) -> ScopedDockerLifecycle:
        if self.ledger_path.exists() or self.ledger_path.is_symlink():
            existing = RunLedger.load(self.ledger_path)
            if existing.run_id != self.run_id:
                raise LedgerValidationError(
                    f'existing ledger belongs to run_id {existing.run_id!r}, expected {self.run_id!r}'
                )
            self.ledger = existing
        else:
            ledger = RunLedger.create(self.run_id, self.client)
            ledger.save(self.ledger_path)
            self.ledger = ledger
        self._clean_teardown_done = False
        self._pending_signal = None
        self._defer_depth = 0
        self._install_signals()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Literal[False]:
        try:
            if self._previous_handlers:
                for sig in STOP_SIGNALS:
                    signal.signal(sig, signal.SIG_IGN)
            if self.ledger is not None and not self._clean_teardown_done:
                self.teardown()
        finally:
            self._restore_signals()
        return False
