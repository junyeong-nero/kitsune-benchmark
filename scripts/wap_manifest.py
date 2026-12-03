"""Write the task manifest (four-way/testset/webarena-pro.json) from the tasks the harness can grade.

Usage: python3 scripts/wap_manifest.py POOL COMMIT OUT TASK_ID [TASK_ID...]
       python3 scripts/wap_manifest.py POOL COMMIT OUT --sample N [--seed SEED] [--skip-site SITE ...]

POOL is the JSON that `four-way/framework/wap_core.py tasks` prints on the site host: every task whose rubric nodes
all start with a backend_state or answer_match check, on the sites that host runs.

--sample draws a subset stratified by site from the single-site tasks, without looking at any tool's results:
every site gets one task, the remaining seats go to sites in proportion to their number of tasks (largest
remainder), and tasks within a site are drawn with random.Random(SEED).
"""
import json
from pathlib import Path
import random
import sys


def allocate(sizes, n):
    """Seats per site: one each, the rest by largest remainder of the proportional quota, capped at the site's size."""
    seats = {site: 1 for site in sizes}
    quota = {site: size * n / sum(sizes.values()) for site, size in sizes.items()}
    while sum(seats.values()) < n:
        open_sites = [s for s in sizes if seats[s] < sizes[s]]
        if not open_sites:
            break
        site = max(open_sites, key=lambda s: (quota[s] - seats[s], sizes[s], s))
        seats[site] += 1
    return seats


def sample(pool, n, seed, skip):
    by_site = {}
    for task in pool:
        if len(task['sites']) == 1 and task['sites'][0] not in skip:
            by_site.setdefault(task['sites'][0], []).append(task['task_id'])
    seats = allocate({site: len(ids) for site, ids in by_site.items()}, n)
    rng = random.Random(seed)
    chosen = []
    for site in sorted(by_site):
        chosen += rng.sample(sorted(by_site[site]), seats[site])
        print(f'{site:18} {seats[site]} of {len(by_site[site])}')
    return chosen


def main():
    pool_path, commit, out, *rest = sys.argv[1:]
    pool = json.loads(Path(pool_path).read_text(encoding='utf-8'))
    if rest[0] == '--sample':
        seed = int(rest[rest.index('--seed') + 1]) if '--seed' in rest else 0
        skip = rest[rest.index('--skip-site') + 1:] if '--skip-site' in rest else []
        ids = sample(pool, int(rest[1]), seed, skip)
    else:
        ids = rest
    tasks = {t['task_id']: t for t in pool}
    manifest = [{'id': 'wap-' + i, 'suite': 'webarena-pro', 'task_id': i, 'split': tasks[i]['split'], 'sites': tasks[i]['sites'],
                 'users': tasks[i]['users'], 'intent': tasks[i]['intent'], 'source': f'McGill-NLP/webarena-pro@{commit}'}
                for i in sorted(ids)]
    Path(out).write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(len(manifest), 'tasks')


if __name__ == '__main__':
    main()
