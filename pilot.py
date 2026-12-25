"""Plan or run browser pilots outside the WAP matrix."""
import argparse
from contextlib import nullcontext
from importlib import import_module, metadata
from importlib.util import find_spec
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import tomllib

import benchmark
from framework import arms, family, pilot_checkpoint, runner, transcript
from framework.arms import surface
from framework.launch import launch


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).strip()


def checkout(path, expected=None):
    head = git(path, 'rev-parse', 'HEAD')
    if expected and head != expected:
        raise ValueError(f'expected {expected}, found {head}')
    if git(path, 'status', '--porcelain'):
        raise ValueError(f'need a clean checkout: {path}')
    return head


def kitsune_build(path):
    head = checkout(path)
    if not benchmark.kitsune_synced(path):
        raise ValueError('run uv sync --locked in the dedicated Kitsune checkout')
    project = tomllib.loads((path / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    return dict(head=head, revision=git(path, 'rev-parse', '--short', 'HEAD'),
                describe=git(path, 'describe', '--tags', '--always', '--dirty'),
                tags=git(path, 'tag', '--points-at', 'HEAD').splitlines(), version=project['version'], porcelain=[])


def plan(args):
    track = args.adapter
    checkout(args.source, track.REVISION)
    selected = track.selected(args) if hasattr(track, 'selected') else args.task or track.TASKS
    return [dict(track=args.track, task=t, source_sha=track.REVISION, **track.options(args, t))
            for t in track.TASKS if t in selected]


def matrix(args):
    selected = ('kitsune',)
    if args.track == 'miniwob':
        selected = args.adapter.ARMS if args.all_arms else tuple(dict.fromkeys(args.arm or selected))
    for task in plan(args):
        # Keep a task's starting arm stable when filtering the task list for a retry.
        start = args.adapter.TASKS.index(task['task']) % len(selected)
        for arm in selected[start:] + selected[:start]:
            yield dict(task, harness='pi', arm=arm, model=args.model, split='pilot',
                       browser_mode='existing-profile' if arm in arms.MAC_ONLY else 'isolated')


def prepare(cell, args):
    return args.adapter.prepare(args.source, cell)


def attempt(cell, args, executable, out):
    arm = cell['arm']
    cli = arm in arms.MAC_ONLY
    name = pilot_checkpoint.stem(cell)
    with prepare(cell, args) as (url, intent, grade), benchmark.settings(cell, out / f'{name}-runtime') as settings, \
            tempfile.TemporaryDirectory(prefix='bench-pilot-') as tmp:
        work, harness = Path(tmp) / 'agent', Path(tmp) / 'harness'
        for folder in (work, harness):
            folder.mkdir(mode=0o700)
        policy = runner.POLICY.replace('You are already signed in; do not sign out.', 'Do not sign in.')
        if arm == 'mozilla':
            # Release the setup BiDi session before the stdio server connects, even without login.
            family.login(arm, [], [])
        # The CLI surfaces pre-open a tab. Use a disposable landing page so startup does not
        # consume the one-shot task URL or start its timer before Pi takes control.
        with (launch() if cli else nullcontext(url)) as initial, \
                surface(arm, settings, harness, initial, workdir=work, capture_url=url if cli else None) as tools, \
                runner.agent_workdir_boundary(work):
            guide = tools[1]
            if arm == 'mozilla':
                # --connect-existing already has a dedicated empty page. Avoid a second
                # browsingContext.create, which can time out even when it creates a tab.
                guide = (f'The selected about:blank tab was opened for this task. Use navigate_page '
                         f'to navigate that tab to {url} once, without creating a new page.')
            if cli or arm == 'mozilla':
                policy = policy.replace('tabs you did not open', 'tabs other than the designated fixture tab')
            if cli:
                policy = policy.replace('shell commands', 'shell commands except the supplied ./browser wrapper')
                intent = (f'The designated fixture tab is on a blank setup page. First navigate that same tab '
                          f'to {url} once using goto. For visual checks use the task_screenshot tool, not '
                          f'display(), file paths or screenshot data in shell output. {intent}')
            prompt = f'{guide}\nRules: {policy}\nTask: {intent}\n{runner.FINISH}'
            stdout, stderr, rc, expired, seconds = runner.agent('pi', executable, cell['model'], tools, prompt,
                                                                work, cell['timeout'], harness_dir=harness)
        log = out / f'{name}.jsonl'
        log.write_text(stdout + ('\n# stderr\n' + stderr if stderr else ''), encoding='utf-8')
        summary = transcript.summarize('pi', stdout)
        error = 'timeout' if expired else f'agent_exit_{rc}' if rc else None if summary['completed'] else 'incomplete'
        row = dict(summary, transcript=log.name, agent_seconds=seconds, error=error)
        if error:
            return dict(row, status='error', score=None)
        result = grade(summary['final_answer'] or '')
        graded = 'pass' if result['score'] == 1 else 'fail'
        return dict(row, **result, graded=graded, status=graded)


def tool_versions(used):
    versions = {}
    if used.intersection(arms.MAC_ONLY):
        if sys.platform != 'darwin':
            raise ValueError('Aside and EgoLite need macOS; select individual MCP arms with --arm')
        if find_spec('mcp') is None:
            raise ValueError('install mcp==1.26.0 in the pilot Python environment for CLI screenshots')
        versions['cli_image_mcp'] = metadata.version('mcp')
    for arm in sorted(used.intersection(arms.MAC_ONLY)):
        versions[arm] = subprocess.check_output([arms.config(arm)[0], '--version'], text=True,
                                                stderr=subprocess.STDOUT, timeout=15).strip()
    if 'mozilla' in used:
        root = family.FAMILY / 'mozilla_firefox-mcp'
        if not os.getenv('BENCH_FAMILY_ROOT') or not (root / 'dist/index.js').is_file():
            raise ValueError('set BENCH_FAMILY_ROOT to the parent of a built mozilla_firefox-mcp checkout')
        versions['mozilla'] = git(root, 'rev-parse', 'HEAD')
    if used.intersection(('kitsune', 'playwright', 'mozilla')):
        versions['firefox'] = subprocess.check_output([family.firefox(), '--version'], text=True).strip()
    if 'chrome-devtools' in used:
        versions['chrome'] = subprocess.check_output([arms.chrome_binary(), '--version'], text=True).strip()
    for arm, package in [('chrome-devtools', 'chrome-devtools-mcp'), ('playwright', '@playwright/mcp')]:
        if arm not in used:
            continue
        if arm == 'playwright' and os.getenv('BENCH_PLAYWRIGHT'):
            versions[arm] = subprocess.check_output([arms.config(arm)['command'], '--version'], text=True).strip()
        else:
            manifest = benchmark.ROOT / 'node_modules' / package / 'package.json'
            versions[arm] = json.loads(manifest.read_text(encoding='utf-8'))['version']
    return versions


def execute(cells, args):
    executable = benchmark.pi_binary()
    used = {cell['arm'] for cell in cells}
    versions = tool_versions(used)
    if 'kitsune' in used:
        path = Path(os.environ['BENCH_KITSUNE_CHECKOUT']).resolve()
        build = kitsune_build(path)
        versions['kitsune'] = build
    meta = dict(benchmark=git(benchmark.ROOT, 'rev-parse', 'HEAD'),
                benchmark_dirty=bool(git(benchmark.ROOT, 'status', '--porcelain')),
                pi=subprocess.check_output([executable, '--version'], text=True).strip(), cells=cells, **versions)
    for sig in benchmark.STOP_SIGNALS:
        signal.signal(sig, benchmark.stop_on_signal)
    with pilot_checkpoint.session(args.out, meta, getattr(args, 'resume', False)) as rows:
        timed_out = any(r.get('error') == 'timeout' for r in rows)
        print(f'{len(rows)}/{len(cells)} checkpointed', flush=True)
        for cell in cells[len(rows):]:
            print(f'[{len(rows) + 1}/{len(cells)}]', cell['task'], cell['arm'], flush=True)
            if cell['arm'] == 'kitsune':
                cell = dict(cell, kitsune_revision=build['revision'])
            try:
                checkout(args.source, cell['source_sha'])
                if cell['arm'] == 'kitsune':
                    checkout(path, build['head'])
                row = attempt(cell, args, executable, args.out)
            except KeyboardInterrupt:
                pilot_checkpoint.save(args.out, rows + [dict(cell, status='stopped', error='interrupted', score=None)])
                return 130
            except Exception as exc:
                pilot_checkpoint.save(args.out, rows + [dict(cell, status='infra_error', error=type(exc).__name__, score=None)])
                print(f"{cell['task']}: {type(exc).__name__} during setup or grading; see docs/pilots.md")
                return 2
            rows.append(dict(cell, **row))
            pilot_checkpoint.save(args.out, rows)
            print(cell['task'], cell['arm'], row['status'], flush=True)
            if row['error'] == 'timeout' and len(used) > 1:
                timed_out = True  # Keep other arms measurable, but signal an incomplete run.
            elif row['status'] == 'error':
                return 1
    return int(timed_out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True, help='clean pinned upstream checkout')
    p.add_argument('--model', default=benchmark.DEFAULT_MODEL)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--resume', action='store_true', help='with --execute, resume the exact plan in --out')
    p.add_argument('--out', type=Path, help='private output directory (required with --execute)')
    tracks = p.add_subparsers(dest='track', required=True)
    for name, module in [('miniwob', 'framework.miniwob'), ('vwa', 'framework.visualwebarena')]:
        if find_spec(module) is not None:
            adapter = import_module(module)
            sub = tracks.add_parser(name)
            sub.set_defaults(adapter=adapter)
            adapter.arguments(sub)
            if not hasattr(adapter, 'selected'):
                sub.add_argument('--task', action='append', choices=adapter.TASKS)
    args = p.parse_args(argv)
    if args.resume and not args.execute:
        p.error('--resume requires --execute')
    try:
        cells = list(matrix(args))
        if not args.execute:
            print(json.dumps(cells, indent=2))
            return 0
        if not args.out:
            p.error('--execute requires --out')
        if any(c['arm'] == 'kitsune' for c in cells) and not os.getenv('BENCH_KITSUNE_CHECKOUT'):
            p.error('the kitsune arm requires BENCH_KITSUNE_CHECKOUT')
        return execute(cells, args)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
