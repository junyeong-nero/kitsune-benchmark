"""Plan or run isolated, Kitsune-only pilots outside the WAP matrix."""
import argparse
from importlib import import_module
from importlib.util import find_spec
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import tomllib

import benchmark
from framework import runner, transcript
from framework.arms import surface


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


def prepare(cell, args):
    return args.adapter.prepare(args.source, cell)


def attempt(cell, args, executable, out):
    name = cell['task']
    with prepare(cell, args) as (url, intent, grade), benchmark.settings(cell, out / f'{name}-runtime') as settings, \
            tempfile.TemporaryDirectory(prefix='bench-pilot-') as tmp:
        work, harness = Path(tmp) / 'agent', Path(tmp) / 'harness'
        for folder in (work, harness):
            folder.mkdir(mode=0o700)
        policy = runner.POLICY.replace('You are already signed in; do not sign out.', 'Do not sign in.')
        with surface('kitsune', settings, harness, url, workdir=work) as tools, runner.agent_workdir_boundary(work):
            prompt = f'{tools[1]}\nRules: {policy}\nTask: {intent}\n{runner.FINISH}'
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


def execute(cells, args):
    executable = benchmark.pi_binary()
    path = Path(os.environ['BENCH_KITSUNE_CHECKOUT']).resolve()
    build = kitsune_build(path)
    browser = subprocess.check_output(['node', '-p', "require('playwright').firefox.executablePath()"],
                                      cwd=benchmark.ROOT, text=True).strip()
    meta = dict(kitsune=build, benchmark=git(benchmark.ROOT, 'rev-parse', 'HEAD'),
                benchmark_dirty=bool(git(benchmark.ROOT, 'status', '--porcelain')),
                firefox=subprocess.check_output([browser, '--version'], text=True).strip(),
                pi=subprocess.check_output([executable, '--version'], text=True).strip(), cells=cells)
    args.out.mkdir(mode=0o700, parents=True)
    (args.out / 'plan.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    for sig in benchmark.STOP_SIGNALS:
        signal.signal(sig, benchmark.stop_on_signal)
    with (args.out / 'results.jsonl').open('x', encoding='utf-8') as results:
        for cell in cells:
            cell = dict(cell, kitsune_revision=build['revision'])
            try:
                checkout(args.source, cell['source_sha'])
                checkout(path, build['head'])
                row = attempt(cell, args, executable, args.out)
            except KeyboardInterrupt:
                print(json.dumps(dict(cell, status='stopped', error='interrupted', score=None)), file=results)
                return 130
            except Exception as exc:
                print(json.dumps(dict(cell, status='infra_error', error=type(exc).__name__, score=None)), file=results)
                print(f"{cell['task']}: {type(exc).__name__} during setup or grading; see docs/pilots.md")
                return 2
            print(json.dumps(dict(cell, **row)), file=results, flush=True)
            print(cell['task'], row['status'], flush=True)
            if row['status'] == 'error':
                return 1
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True, help='clean pinned upstream checkout')
    p.add_argument('--model', default=benchmark.DEFAULT_MODEL)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--out', type=Path, help='new private output directory (required with --execute)')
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
    try:
        cells = [dict(c, harness='pi', arm='kitsune', model=args.model, browser_mode='isolated', split='pilot')
                 for c in plan(args)]
        if not args.execute:
            print(json.dumps(cells, indent=2))
            return 0
        if not args.out or not os.getenv('BENCH_KITSUNE_CHECKOUT'):
            p.error('--execute requires --out and BENCH_KITSUNE_CHECKOUT')
        return execute(cells, args)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
