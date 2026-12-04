"""One Claude Code harness; official stdin CLIs or native stdio MCP servers.

Arms: the four-way tools (Aside, EgoLite, Playwright MCP, Kitsune) and two other Firefox MCP servers (family.py).
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time
from uuid import uuid4

from framework import family

ARMS = ('aside', 'egolite', 'playwright', 'kitsune') + family.ARMS
MAC_ONLY = ('aside', 'egolite')  # signed macOS apps


def binary(name):
    found = shutil.which(name)
    if not found:
        raise ValueError(f'Missing executable: {name}')
    return str(Path(found).absolute())


def required(key):
    value = os.environ.get(key)
    if not value:
        raise ValueError(f'Set {key} for a dedicated benchmark browser (no default profile).')
    return value


def config(arm, mode='isolated'):
    root = Path(__file__).resolve().parents[2]  # repository root
    if arm == 'kitsune':
        cmd = binary(os.environ.get('BENCH_KITSUNE') or shutil.which('kitsune') or str(root.parent / 'kitsune/.venv/bin/kitsune'))
    if arm == 'playwright':
        # node + the package script: node_modules/.bin holds a .cmd shim on Windows, which a stdio MCP client cannot run.
        cmd, script = ((binary(os.environ['BENCH_PLAYWRIGHT']), []) if os.environ.get('BENCH_PLAYWRIGHT') else
                       (binary('node'), [str(root / 'node_modules/@playwright/mcp/cli.js')]))
    if mode == 'existing-profile':
        if arm == 'aside':
            return [binary('aside'), 'repl', '--host', 'local', '--file', '-']
        if arm == 'egolite':
            if sys.platform == 'darwin':
                # Changing the profile does not waive the native app integrity check. Non-strict: Finder xattrs
                # (com.apple.FinderInfo) fail --strict without invalidating the signature or notarization.
                app = '/Applications/ego lite.app'
                if any(subprocess.run(c + [app], capture_output=True).returncode
                       for c in (['codesign', '--verify'], ['spctl', '-a'])):
                    raise ValueError('EgoLite app failed codesign --verify or Gatekeeper; existing-profile run not started.')
            return [binary('ego-browser'), 'nodejs']
        if arm == 'playwright':
            return {'command': cmd, 'args': [*script, '--extension']}
        return {'command': cmd, 'env': {'KITSUNE_USER_TABS': 'read-only', 'KITSUNE_NO_BRIDGE_RESTART': '1'}}
    if mode != 'isolated':
        raise ValueError(f'Unknown browser mode: {mode}')
    if arm == 'aside':
        return [binary('aside'), 'repl', '--host', 'local', '--profile', required('BENCH_ASIDE_PROFILE'), '--file', '-']
    if arm == 'egolite':
        return [binary('ego-browser'), '--ego-server-name=' + required('BENCH_EGO_SERVICE'), 'nodejs']
    if arm == 'playwright':
        return {'command': cmd, 'args': [*script, '--browser', 'firefox', '--isolated', '--headless', '--viewport-size', '1280x720']}
    port = int(required('BENCH_KITSUNE_HTTP_PORT'))
    if not 1024 <= port <= 65535 or port == 47651:
        raise ValueError('Use a dedicated, non-default Kitsune bridge port.')
    return {'command': cmd, 'env': {
        'KITSUNE_HTTP_PORT': str(port), 'KITSUNE_TOKEN': required('BENCH_KITSUNE_TOKEN'),
        'KITSUNE_HOME': str(Path(required('BENCH_KITSUNE_HOME')).resolve()), 'KITSUNE_NO_BRIDGE_RESTART': '1'}}


def vendor(argv, code=None):
    # EgoLite prints console.log output on stderr; Aside on stdout.
    p = subprocess.run(argv, input=code, text=True, capture_output=True, check=True, timeout=90)
    return p.stdout + p.stderr


def open_in_aside(url):
    subprocess.run(['open', '-g', '-a', 'Aside', url], check=True, timeout=30)


def aside_target(settings, url):
    """One-shot `aside repl` sessions close tabs they open, so the app opens the tab and each call attaches."""
    open_in_aside(url)
    find = f'const t=(await listBrowserTabs()).find(t=>t.url==={json.dumps(url)});console.log("TARGET="+(t?t.targetId:""))'
    for _ in range(20):
        match = re.search(r'\bTARGET=([0-9A-F]+)\b', vendor(settings, find))
        if match:
            return match[1]
        time.sleep(0.5)
    raise ValueError('Aside did not report the fixture tab')


def _cookies(login):
    """(site URL, Playwright cookie) pairs from the harness's per-site storage states."""
    return [(login['urls'][site], c) for site, path in login['states'].items()
            for c in json.loads(Path(path).read_text())['cookies']]


def _origins(login):
    """Playwright storage-state origins that carry localStorage (acidwave signs in there, not with a cookie)."""
    return [o for path in login['states'].values()
            for o in json.loads(Path(path).read_text()).get('origins', []) if o.get('localStorage')]


def _set_storage_js(origin):
    return f'for (const [k, v] of {json.dumps([[i["name"], i["value"]] for i in origin["localStorage"]])}) localStorage.setItem(k, v)'


def pre_login(arm, settings, folder, login):
    """Sign the arm's browser in before the agent starts (WebArena-Pro); returns settings for this attempt."""
    if arm == 'playwright':
        merged = folder / 'storage-state.json'
        merged.write_text(json.dumps({'cookies': [c for _, c in _cookies(login)], 'origins': _origins(login)}))
        return {**settings, 'args': [*settings.get('args', []), '--storage-state', str(merged)]}
    if arm in family.ARMS:
        family.login(arm, [c for _, c in _cookies(login)], _origins(login))
    if arm == 'kitsune':
        # new_tab without its load wait: on penpot that wait sometimes times out although the page has loaded.
        code = ('import json, sys, time, kitsune\nb = kitsune.connect()\ncookies, origins = json.load(sys.stdin)\n'
                'for url, c in cookies:\n'
                '    r = b.cookies.set(url, c["name"], c["value"], path=c["path"])\n'
                '    assert r.get("ok"), r\n'
                'for o in origins:\n'
                '    t = b.new_tab(o["origin"], wait=False)\n'
                '    for _ in range(120):\n'
                '        info = t.info()\n'
                '        if info.get("url", "").startswith(o["origin"]) and info.get("readyState") != "loading": break\n'
                '        time.sleep(0.5)\n'
                '    for i in o["localStorage"]:\n'
                '        r = t.local_storage.set(i["name"], i["value"])\n'
                '        assert r.get("ok"), r\n'
                '    t.close()\n')
        subprocess.run([str(Path(settings['command']).with_name('python')), '-c', code],
                       input=json.dumps([_cookies(login), _origins(login)]),
                       text=True, capture_output=True, check=True, timeout=120, env={**os.environ, **settings.get('env', {})})
    return settings


@contextmanager
def surface(arm, settings, folder, url, mode='isolated', login=None):
    if login:
        settings = pre_login(arm, settings, folder, login)
    if isinstance(settings, dict):
        hint = f'Open {url} in a fresh benchmark tab using the browser MCP tools.'
        if mode == 'existing-profile':
            hint = (f'Your first browser action must be browser_tabs(action="new", url="{url}"). ' if arm == 'kitsune' else
                    f'Your first browser action must be browser_tabs(action="new"), then browser_navigate to {url} in that new tab. ')
            hint += ('Never list, inspect, select or change a pre-existing tab. If creating a new tab fails, stop. '
                     'After submission leave the fixture tab open for the operator. Do not close the browser.')
        yield ({'browser': settings}, '', 'mcp__browser__*', hint)
        return
    # Only this CLI invocation is pre-approved. JS is one argument, passed unchanged on stdin.
    prefix = ''
    if arm == 'aside':
        guide = vendor([settings[0], 'guide', 'repl'])
        target = aside_target(settings, login['launch'] if login else url)
        attach = f'await attachBrowserTab({json.dumps(target)});\n'
        if login:  # Aside's REPL exposes no cookie or CDP API, so sign in through each site's login form.
            flow = (Path(__file__).with_name('wap_login.js')).read_text()
            for site in login['states']:
                head = (f'const SITE={json.dumps(site)}, BASE={json.dumps(login["urls"][site])}, '
                        f'CRED={json.dumps(login["credentials"][site])};\n')
                if 'LOGIN_OK' not in vendor(settings, attach + head + flow):
                    raise ValueError(f'Aside UI login failed for {site}')
            vendor(settings, attach + f'await page.goto({json.dumps(url)})')
        prefix = f'printf "%s\\n" {shlex.quote(attach.strip())}; '
        hint = ('Every ./browser call is a fresh REPL session that the wrapper first attaches to the fixture tab, so `page` '
                'is already the fixture. Variables do not persist between calls. Never call openTab, closeTab, '
                'listBrowserTabs or attachBrowserTab yourself.')
        # REPL sessions cannot close app-opened tabs (closeTab only detaches) and goto(about:/data:) never reports
        # readiness on them. Blank the tab from the page instead, so finished tabs hold no site memory.
        close = attach + 'await page.evaluate(() => { setTimeout(() => location.replace("about:blank"), 0); });'
    else:
        guide = vendor([settings[0], 'skill'])
        receipt = vendor(settings, f'const t=await taskSpace("bench-{uuid4().hex}");console.log("SPACE="+t.spaceId)')
        match = re.search(r'\bSPACE=(\d+)\b', receipt)
        if not match:
            raise ValueError('EgoLite returned no TaskSpace ID')
        space = match[1]
        close = f'await (await taskSpace({space})).finish({{keep:[]}})'
        hint = f'Resume taskSpace({space}); use page("p1"). Do not finish it.'
    wrapper = folder / 'browser'
    wrapper.write_text('#!/bin/sh\n[ "$#" -eq 1 ] || exit 2\n{ ' + prefix + 'printf "%s\\n" "$1"; } | ' + shlex.join(settings) + '\n')
    wrapper.chmod(0o700)
    try:
        if arm == 'egolite':
            page = f'const p=(await taskSpace({space})).page("p1");\n'
            if login:
                # Core logs in with Firefox, which records an unspecified SameSite as "None". Chromium rejects
                # SameSite=None without Secure, so send those as unspecified (Chromium's Lax default), as the server did.
                cookies = [{k: c[k] for k in ('name', 'value', 'domain', 'path', 'httpOnly', 'secure')}
                           | ({'sameSite': c['sameSite']} if c.get('sameSite') != 'None' or c.get('secure') else {})
                           | ({'expires': c['expires']} if c.get('expires', -1) > 0 else {}) for _, c in _cookies(login)]
                if 'penpot' in login['states']:
                    # Cookies are per host, not per port, so the app profile sends every benchmark site's cookies to
                    # each site, and Penpot answers 500 past 32 cookies ("UT000046"). Expire the ones a page can see
                    # (EgoLite does not allow reading cookies over CDP, so HttpOnly ones stay).
                    expire = ('for (const c of document.cookie.split(";")) { const n = c.split("=")[0].trim(); '
                              'if (n) document.cookie = n + "=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/"; }')
                    vendor(settings, page + f'await p.goto({json.dumps(login["urls"]["penpot"])});\n'
                           f'await p.cdp("Runtime.evaluate", {{expression: {json.dumps(expire)}}})')
                out = vendor(settings, page + f'for (const c of {json.dumps(cookies)}) {{ const r = await p.cdp("Network.setCookie", c); '
                             'if (!r.success) console.log("COOKIE_REJECTED " + c.name); }')
                if 'COOKIE_REJECTED' in out:
                    raise ValueError('EgoLite rejected a sign-in cookie: ' + out.strip()[-200:])
                for origin in _origins(login):
                    vendor(settings, page + f'await p.goto({json.dumps(origin["origin"])});\n'
                           f'await p.cdp("Runtime.evaluate", {{expression: {json.dumps(_set_storage_js(origin))}}})')
            vendor(settings, page + f'await p.goto({json.dumps(url)})')
        yield ({}, 'Bash', 'Bash(./browser:*)', f'Use Bash only as ./browser followed by one quoted JavaScript argument. {hint}\nCLI reference:\n{guide}')
    finally:
        # Best effort: a cleanup failure must not discard the attempt's result.
        try:
            if close:
                vendor(settings, close)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f'warning: {arm} cleanup failed: {type(exc).__name__}', file=sys.stderr)
