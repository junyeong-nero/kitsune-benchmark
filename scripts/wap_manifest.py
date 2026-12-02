"""Write the task manifest (four-way/testset/webarena-pro.json) from a WebArena-Pro checkout.

Usage: python3 scripts/wap_manifest.py CORE_DIR COMMIT OUT TASK_ID [TASK_ID...]

Only tasks that `four-way/framework/wap_core.py tasks` lists can be prepared and graded: every rubric node must start
with a backend_state or answer_match check, and every site must be one the site host runs.
"""
import json
from pathlib import Path
import sys


def raw_tasks(core):
    config = Path(core) / 'src/webarena_pro_core/config'
    def load(path):
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, list) else data['tasks']
    dev_tasks = load(config / 'splits/dev.json')
    tasks = {str(t['task_id']): t for t in dev_tasks}
    for path in sorted(config.glob('*.raw.json')):
        for task in load(path):
            tasks.setdefault(str(task['task_id']), task)
    return tasks, {str(t['task_id']) for t in dev_tasks}


def entry(task, split, commit):
    names = task.get('login_usernames') or {}
    return {'id': 'wap-' + str(task['task_id']), 'suite': 'webarena-pro', 'task_id': str(task['task_id']), 'split': split,
            'sites': task['sites'], 'users': {s: names.get(s, task.get('login_username')) for s in task['sites']}, 'intent': task['intent'],
            'source': f'McGill-NLP/webarena-pro@{commit}'}


def main():
    core, commit, out, *ids = sys.argv[1:]
    tasks, dev = raw_tasks(core)
    manifest = [entry(tasks[i], 'dev' if i in dev else 'test', commit) for i in sorted(ids)]
    Path(out).write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(len(manifest), 'tasks')


if __name__ == '__main__':
    main()
