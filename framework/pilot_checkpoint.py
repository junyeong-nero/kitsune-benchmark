"""Crash-safe, ordered checkpoints for the serial pilot runner."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile

from framework.serial_runner import _atomic_write_text


def stem(cell):
    return cell['task'] if cell['arm'] == 'kitsune' else f"{cell['task']}-{cell['arm']}"


def save(out, rows):
    _atomic_write_text(out / 'results.jsonl', ''.join(json.dumps(r) + '\n' for r in rows))


def _resume(out, plan):
    if plan['benchmark_dirty'] or json.loads((out / 'plan.json').read_text(encoding='utf-8')) != plan:
        raise ValueError('resume requires the identical clean benchmark, builds, model and ordered plan')
    lines = (out / 'results.jsonl').read_text(encoding='utf-8').splitlines()
    cells = plan['cells']
    if len(lines) > len(cells):
        raise ValueError('extra rows in checkpoint')
    completed = []
    for i, line in enumerate(lines):
        row, cell = json.loads(line), cells[i]
        if any(row.get(k) != v for k, v in cell.items()):
            raise ValueError(f'checkpoint cell {i + 1} differs from plan')
        if cell['arm'] == 'kitsune' and row.get('kitsune_revision') != plan['kitsune']['revision']:
            raise ValueError('checkpoint Kitsune revision mismatch')
        timeout = row['status'] == 'error' and row.get('error') == 'timeout'
        if row['status'] in ('pass', 'fail') or timeout:
            log = out / (stem(cell) + '.jsonl')
            if row.get('transcript') != log.name or not log.is_file() or (not timeout and not log.stat().st_size):
                raise ValueError(f'missing transcript for cell {i + 1}')
            completed.append(row)
        elif i != len(lines) - 1 or row['status'] not in ('stopped', 'infra_error', 'error'):
            raise ValueError('unexpected non-terminal row in checkpoint')
    if len(completed) < len(cells):
        # Include orphaned artifacts from a hard stop between transcript and result publication.
        name = stem(cells[len(completed)])
        paths = [out / (name + suffix) for suffix in ('.jsonl', '-runtime')]
        if len(lines) > len(completed) or any(p.exists() for p in paths):
            archive = Path(tempfile.mkdtemp(prefix='interrupted-', dir=out))
            if len(lines) > len(completed):
                _atomic_write_text(archive / 'result.jsonl', lines[-1] + '\n')
            for path in paths:
                if path.exists():
                    path.rename(archive / path.name)
            save(out, completed)
    return completed


@contextmanager
def session(out, plan, resume):
    if not resume:
        out.mkdir(mode=0o700, parents=True)
    # The OS releases the lock even after a hard stop. Never unlink a locked inode.
    with (out / '.run.lock').open('a+b') as lock:
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('pilot output directory already locked') from exc
        if resume:
            rows = _resume(out, plan)
        else:
            _atomic_write_text(out / 'plan.json', json.dumps(plan, indent=2))
            rows = []
            save(out, rows)
        yield rows
