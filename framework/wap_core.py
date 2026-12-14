"""WebArena-Pro Core bridge. Runs inside the webarena-pro-core virtualenv (Python 3.12+), not the runner's.

  tasks                      -> JSON list of the tasks this harness can grade on the sites below
  prepare TASK_ID DIR        -> reset the task's sites, log in, write DIR/{prepare.json,<site>.json}
  grade TASK_ID DIR ANSWER   -> run the task's evaluation DAG; print {score, success, nodes}
  control DIR [TASK_ID...]   -> negative control: each task (default all), reset and graded with no action, must fail
                                with the answers 'done' and BAIT

Only tasks whose every rubric node starts with an authoritative backend_state or answer_match check are
selected, so grading never depends on which browser tool produced the trajectory. Later strategies (browser
event, UI evidence, LLM judge) are dropped before grading, so they cannot award credit: the answer reaches Core
as the last action, which a browser_event regex would match (#170). A node a backend check cannot prove fails.
"""
from datetime import date
import json
from pathlib import Path
import os
import re
import sys
import time
import urllib.request

from webarena_pro_core.autologin.sync_api import AutoLogin
from webarena_pro_core.eval.dag import DAGEvaluator, EvalContext, parse_eval_dag
from webarena_pro_core.state_reset import reset_site
from webarena_pro_core.task import load_task_configs
from webarena_pro_core.website_metadata import deployed_website_urls

# Every WebArena-Pro site except yt-lite (30 GB image) and immich (7 GB), which have no task this harness can grade
# on their own anyway. The first 26-task set used only the first eight.
LIGHT = {'flight-search', 'minerva-lite', 'password-manager', 'pipedrive', 'travelmap', 'thunderbird', 'x-lite',
         'jobportal', 'acidwave', 'mydrive', 'erp-next', 'firefly', 'metabase', 'penpot', 'mattermost', 'notion',
         'nextcloud', 'peppermint'}
AUTHORITATIVE = {'backend_state', 'answer_match'}
# Every Tier-1 action_regex of the pool in one answer: wap-079 "(?i)select flight", "(?i)select"; wap-137 "(?i)KIX|osaka".
BAIT = 'select flight osaka KIX'


def _first(node):
    strategies = (node.get('eval_config') or {}).get('strategies')
    return strategies[0]['type'] if strategies else node.get('type')


def subset():
    out = {}
    for split in ('test', 'dev'):
        for task in load_task_configs(split=split):
            ev = task.raw_task.get('eval') or {}
            nodes = ev.get('nodes') or []
            if (set(task.sites) <= LIGHT and nodes and not ev.get('baseline')
                    and all(_first(n) in AUTHORITATIVE for n in nodes)):
                out[task.task_id] = (split, task)
    return out


def _users(task):
    raw = task.raw_task
    users = dict(raw.get('login_usernames') or {})
    for site in task.sites:
        users.setdefault(site, raw.get('login_username'))
    return users


def tasks():
    return [{'id': f'wap-{tid}', 'task_id': tid, 'split': split, 'sites': list(t.sites), 'intent': t.intent,
             'urls': deployed_website_urls(t.sites), 'users': _users(t)} for tid, (split, t) in subset().items()]


def prepare(task_id, folder):
    _, task = subset()[task_id]
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    login = AutoLogin()
    credentials = {}
    for site in task.sites:
        # Recreate from the seed image: some in-place restores (pipedrive's restore-seed-if-empty) keep mutations.
        reset_site(site, backend='container')
    if 'flight-search' in task.sites:
        # Its backend geolocates the host's public IP (currency, nearby airports). Without container egress it falls
        # back to New York/USD, the paper's conditions; anything else means the egress block is missing.
        url = deployed_website_urls(['flight-search'])['flight-search'] + '/api/geolocation'
        with urllib.request.urlopen(url, timeout=30) as response:
            geo = json.load(response)
        if (geo.get('country_code'), geo.get('currency')) != ('US', 'USD'):
            raise RuntimeError(f'flight-search geolocated to {geo.get("country_code")}/{geo.get("currency")}; '
                               'block container internet egress (see README)')
    for site, user in _users(task).items():
        login.save_storage_state(site, folder / f'{site}.json', username=user, browser_name='firefox')
        if site == 'flight-search':
            credentials[site] = {'passkey': login.resolve_passkey(site)}
        else:
            name, password = login.resolve_credentials(site, username=user)
            credentials[site] = {'username': name, 'password': password}
            if site == 'jobportal':
                credentials[site]['user_type'] = login.resolve_jobportal_user_type(name)
    start = {'task_start_time_ms': int(time.time() * 1000), 'task_start_date': date.today().isoformat(),
             'urls': deployed_website_urls(task.sites), 'credentials': credentials}
    (folder / 'prepare.json').write_text(json.dumps(start))
    # Everything the harness needs, so it can run on another machine than Core (e.g. a codespace).
    return {**start, 'states': {site: json.loads((folder / f'{site}.json').read_text()) for site in task.sites}}


def authoritative(ev):
    """The eval DAG with only backend_state and answer_match strategies in each tiered node."""
    def keep(node):
        config = node.get('eval_config') or {}
        if 'strategies' not in config:
            return node
        strategies = [s for s in config['strategies'] if s['type'] in AUTHORITATIVE]
        return {**node, 'eval_config': {**config, 'strategies': strategies}}
    return {**ev, 'nodes': [keep(n) for n in ev['nodes']]}


def cause(node_type, reason):
    """The first failed authoritative check in Core's node reason, e.g. "answer_match: must_include missing [...]".

    A tiered reason reads `decided_by=T.. | <reason> | trail=T0:<type>=<verdict>[(<detail>)] [trust=.., source=..] -> ..`;
    a step carries its detail only when it escalated, otherwise the decided reason is its detail."""
    if ' | trail=' not in reason:  # a plain node, or a node skipped for a failed dependency
        return reason if reason.startswith('dependency failed') else f'{node_type}: {reason}'
    head, trail = reason.rsplit(' | trail=', 1)
    decided = head.split(' | ', 1)[-1]
    for step in re.split(r' \[trust=\w+, source=\w+\](?: -> |$)', trail):
        m = re.match(r'T\d+:(\w+)=(?:FAIL|INCONCLUSIVE|ERR)(?:\((.*)\))?', step, re.S)
        if m and m[1] in AUTHORITATIVE:
            return f'{m[1]}: {m[2] or decided}'
    return reason


def grade(task_id, folder, answer):
    _, task = subset()[task_id]
    start = json.loads((Path(folder) / 'prepare.json').read_text())
    dag = parse_eval_dag(authoritative(task.raw_task['eval']))
    # answer_match reads the answer from last_action; with Tier-1 strategies dropped nothing else does.
    context = EvalContext(task_config=task.raw_task, last_action=f'send_msg_to_user({json.dumps(answer)})',
                          chat_messages=[{'role': 'assistant', 'message': answer}],
                          task_start_date=date.fromisoformat(start['task_start_date']),
                          task_start_time_ms=start['task_start_time_ms'])
    score, details = DAGEvaluator(dag).evaluate(context)
    types = {n.id: n.type for n in dag.nodes}
    nodes = [{'id': k, 'passed': v.get('passed'), 'reason': str(v.get('reason', ''))[:400],
              'cause': None if v.get('passed') else cause(types[k], str(v.get('reason', '')))[:400]}
             for k, v in details.items()]
    return {'score': score, 'success': score >= 1.0, 'nodes': nodes}


def control(folder, *task_ids):
    """Each task reset and graded with no action, answering 'done' and BAIT: neither may pass."""
    out = {}
    for task_id in task_ids or subset():
        prepare(task_id, Path(folder) / task_id)
        results = {answer: grade(task_id, Path(folder) / task_id, answer) for answer in ('done', BAIT)}
        out[task_id] = {answer: {'score': r['score'], 'success': r['success']} for answer, r in results.items()}
    return {'ok': not any(r['success'] for t in out.values() for r in t.values()), 'tasks': out}


if __name__ == '__main__':
    os.umask(0o077)  # Core writes temporary storage states, including on a shared remote host.
    command, *args = sys.argv[1:]
    result = {'tasks': tasks, 'prepare': prepare, 'grade': grade, 'control': control}[command](*args)
    print(json.dumps(result, default=str))
