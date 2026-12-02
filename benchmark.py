"""Plan (default) or execute the serial Claude Opus, four-browser WebArena-Pro matrix: API key first, then subscription."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parent / 'four-way'
sys.path[:0] = [str(ROOT), str(ROOT.parent / 'local-tasks')]
import family
from framework.arms import ARMS, binary, config
from framework.procs import WINDOWS, kill_tree
from framework.runner import attempt

# Same Claude Code harness and model; only billing differs. API-key cells run first. Codex is not in the matrix.
MODELS = {'claude-api': 'claude-opus-5-5', 'claude': 'claude-opus-5-5'}
TASKS = json.loads((ROOT / 'testset/webarena-pro.json').read_text())


def matrix(tasks=TASKS, arms=ARMS):
    for harness, model in MODELS.items():
        for i, task in enumerate(tasks):
            start = i % len(arms)
            for arm in arms[start:] + arms[:start]:
                yield dict(harness=harness, model=model, task=task['id'], split=task['split'], arm=arm,
                           browser_mode='existing-profile' if arm in ('aside', 'egolite') else 'isolated', timeout=600)


@contextmanager
def settings(cell, logs=None):
    """Browser settings for one cell. With logs, keep the private Kitsune bridge and browser logs there."""
    arm = cell['arm']
    if arm in family.WAP_ARMS:
        with family.settings(arm, logs, signed_in=True) as server:
            yield server
        return
    if arm != 'kitsune':
        yield config(arm, cell['browser_mode'])
        return
    # Private runtime only for the Kitsune attempt; do not target the user's bridge/profile.
    with tempfile.TemporaryDirectory(prefix='bench-kitsune-') as tmp:
        folder = Path(tmp) / 'runtime'
        proc = subprocess.Popen([sys.executable, str(ROOT / 'scripts/kitsune_runtime.py'),
                                 os.environ['BENCH_KITSUNE_CHECKOUT'], str(folder)])
        try:
            deadline = time.monotonic() + 140
            while not (folder / 'env.json').is_file():
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('private Kitsune bridge/Firefox failed to start')
                time.sleep(.25)
            env = json.loads((folder / 'env.json').read_text(encoding='utf-8'))
            yield {'command': env['BENCH_KITSUNE'], 'env': {k.removeprefix('BENCH_'): env[k] for k in
                   ('BENCH_KITSUNE_HTTP_PORT', 'BENCH_KITSUNE_HOME', 'BENCH_KITSUNE_TOKEN')} | {'KITSUNE_NO_BRIDGE_RESTART': '1'}}
        finally:
            if logs:
                audit(folder, logs)
            if WINDOWS:
                kill_tree(proc)  # terminate() would skip the runtime's own cleanup of its bridge and browser
            elif proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=30)
            if logs:
                logs.mkdir(parents=True, exist_ok=True)
                for name in ('bridge.log', 'firefox.log'):
                    if (folder / name).is_file():
                        shutil.copy(folder / name, logs / name)


def audit(runtime, logs):
    """Best effort: save the private bridge's command audit (no typed values or secrets) before teardown."""
    try:
        env = json.loads((runtime / 'env.json').read_text(encoding='utf-8'))
        request = urllib.request.Request(f'http://127.0.0.1:{env["BENCH_KITSUNE_HTTP_PORT"]}/api/audit', data=b'{"limit": 100000}',
                                         headers={'Authorization': 'Bearer ' + env['BENCH_KITSUNE_TOKEN'],
                                                  'Content-Type': 'application/json'})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as response:
            body = response.read()
        logs.mkdir(parents=True, exist_ok=True)
        (logs / 'audit.json').write_bytes(body)
    except (OSError, ValueError, KeyError) as exc:
        print(f'warning: Kitsune audit not saved: {type(exc).__name__}', file=sys.stderr)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--execute', action='store_true', help='actually reset sites and invoke Claude Code')
    p.add_argument('--allow-api-billing', action='store_true', help='required to execute claude-api cells (ANTHROPIC_API_KEY)')
    p.add_argument('--out', type=Path, help='new private run directory (default: runs/<timestamp>)')
    p.add_argument('--task', action='append', choices=[t['id'] for t in TASKS],
                   help='only these tasks (repeatable; one task alone is the 8-cell smoke)')
    p.add_argument('--harness', action='append', choices=list(MODELS), help='only these agents (repeatable)')
    p.add_argument('--arm', action='append', choices=ARMS + family.WAP_ARMS,
                   help=f'only these browser arms (repeatable; default {", ".join(ARMS)}; '
                        f'{", ".join(family.WAP_ARMS)} are opt-in Firefox-family servers, #158)')
    args = p.parse_args(argv)
    tasks = {t['id']: t for t in TASKS}
    # Filters keep the full matrix's order, so a subset runs its cells in the published arm rotation.
    # Naming an opt-in arm replaces the matrix's arms with the named ones, rotated the same way.
    extra = set(args.arm or ()) & set(family.WAP_ARMS)
    arms = tuple(a for a in ARMS + family.WAP_ARMS if a in args.arm) if extra else ARMS
    cells = [c for c in matrix(arms=arms) if all(not chosen or c[key] in chosen for key, chosen in
                                                 (('task', args.task), ('harness', args.harness), ('arm', args.arm)))]
    if not args.execute:
        print(json.dumps(cells, indent=2)); return 0
    api = any(c['harness'] == 'claude-api' for c in cells)
    if api and not args.allow_api_billing:
        p.error('claude-api cells bill ANTHROPIC_API_KEY; pass --allow-api-billing or --harness claude')
    for key in ['BENCH_WAP_CORE', 'BENCH_KITSUNE_CHECKOUT'] + (['BENCH_WAP_SCRIPT'] if os.getenv('BENCH_WAP_SSH') else []) \
            + (['ANTHROPIC_API_KEY'] if api else []):
        if not os.getenv(key):
            p.error(f'set {key} first (see README)')
    executables = {h: binary('claude') for h in MODELS}
    folder = args.out or Path('runs') / time.strftime('%Y%m%d-%H%M%S')
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    (folder / 'plan.json').write_text(json.dumps(cells, indent=2))
    with (folder / 'results.jsonl').open('x') as out:
        for i, cell in enumerate(cells, 1):
            log = folder / f'{i:03}-{cell["harness"]}-{cell["task"]}-{cell["arm"]}.jsonl'
            print(f'[{i}/{len(cells)}] {log.stem}', flush=True)
            try:
                with settings(cell) as browser:
                    row = attempt(cell, tasks[cell['task']], browser, executables[cell['harness']], log)
            except Exception as exc:
                # Do not leak commands, storage state or credentials. Never count infra errors as task failures.
                out.write(json.dumps(dict(cell, status='infra_error', error=type(exc).__name__)) + '\n')
                print(f'Infrastructure failure: {type(exc).__name__}; stopped. See {folder}', file=sys.stderr)
                return 2
            out.write(json.dumps(dict(cell, **row, transcript=log.name)) + '\n'); out.flush()
            if row['status'] == 'error' and row['error'] != 'timeout':
                return 2  # subscription/agent failure: do not burn through the remaining matrix
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
