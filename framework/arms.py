"""Browser arms for the Pi harness: official stdin CLIs (Aside, EgoLite) and native stdio MCP servers.

Arms: Aside, EgoLite, Playwright MCP, Kitsune, and two other Firefox MCP servers (family.py).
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
import tempfile
import time
from uuid import uuid4

from framework import family, worker_isolation

ARMS = ('aside', 'egolite', 'playwright', 'kitsune') + family.ARMS + ('chrome-devtools',)
MAC_ONLY = ('aside', 'egolite')  # signed macOS apps


def chrome_binary():
    candidates = [os.environ.get('BENCH_CHROME')] if os.environ.get('BENCH_CHROME') else [
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        shutil.which('google-chrome'), shutil.which('chromium'), shutil.which('chromium-browser'),
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return str(Path(path).absolute())
    raise ValueError('Missing Chrome executable (set BENCH_CHROME or install Google Chrome)')


@contextmanager
def chrome_devtools():
    """Isolated headless Chrome driven by chrome-devtools-mcp over --browserUrl (allows CDP pre-login)."""
    import urllib.request
    root = Path(__file__).resolve().parents[1]
    script = root / 'node_modules/chrome-devtools-mcp/out/Default/gen/src/bin/chrome-devtools-mcp.js'
    if not script.is_file():
        raise ValueError(f'Missing chrome-devtools-mcp entrypoint: {script}')
    port = family.free_port()
    with tempfile.TemporaryDirectory(prefix='bench-chrome-devtools-', ignore_cleanup_errors=True) as tmp:
        proc = subprocess.Popen(
            [chrome_binary(), '--headless=new', '--no-first-run', '--no-default-browser-check',
             '--disable-background-networking', '--window-size=1280,720',
             f'--user-data-dir={Path(tmp) / "profile"}', f'--remote-debugging-port={port}', 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 30
            while True:
                try:
                    with opener.open(f'http://127.0.0.1:{port}/json/version', timeout=2) as r:
                        if r.status == 200:
                            break
                except OSError:
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError('isolated headless Chrome failed to start')
                    time.sleep(0.2)
            yield {'command': binary('node'), 'args': [
                str(script), '--browserUrl', f'http://127.0.0.1:{port}', '--no-usage-statistics']}
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def binary(name):
    found = shutil.which(name)
    if not found:
        raise ValueError(f'Missing executable: {name}')
    return str(Path(found).absolute())


def config(arm):
    root = Path(__file__).resolve().parents[1]  # repository root
    if arm == 'aside':
        return [binary('aside'), 'repl', '--host', 'local', '--file', '-']
    if arm == 'egolite':
        if sys.platform == 'darwin':
            # Non-strict: Finder xattrs (com.apple.FinderInfo) fail --strict without invalidating signature/notarization.
            app = '/Applications/ego lite.app'
            if any(subprocess.run(c + [app], capture_output=True).returncode
                   for c in (['codesign', '--verify'], ['spctl', '-a'])):
                raise ValueError('EgoLite app failed codesign --verify or Gatekeeper; existing-profile run not started.')
        return [binary('ego-browser'), 'nodejs']
    if arm == 'playwright':
        # node + the package script: node_modules/.bin holds a .cmd shim on Windows, which a stdio MCP client cannot run.
        cmd, script = ((binary(os.environ['BENCH_PLAYWRIGHT']), []) if os.environ.get('BENCH_PLAYWRIGHT') else
                       (binary('node'), [str(root / 'node_modules/@playwright/mcp/cli.js')]))
        return {'command': cmd, 'args': [*script, '--browser', 'firefox', '--isolated', '--headless', '--viewport-size', '1280x720']}
    raise ValueError(f'Arm {arm} uses its own runtime setup, not config()')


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
    if arm == 'chrome-devtools':
        url = settings['args'][settings['args'].index('--browserUrl') + 1]
        cookies = [{k: c[k] for k in ('name', 'value', 'domain', 'path', 'httpOnly', 'secure')}
                   | ({'sameSite': c['sameSite']} if c.get('sameSite') != 'None' or c.get('secure') else {})
                   | ({'expires': c['expires']} if c.get('expires', -1) > 0 else {}) for _, c in _cookies(login)]
        cdp_js = (
            'const [base, cookies, origins] = JSON.parse(require("fs").readFileSync(0, "utf8"));\n'
            '(async () => {\n'
            '  const pages = await (await fetch(base + "/json/list")).json();\n'
            '  const page = pages.find(p => p.type === "page" && p.webSocketDebuggerUrl);\n'
            '  if (!page) throw new Error("No page target");\n'
            '  const ws = new WebSocket(page.webSocketDebuggerUrl);\n'
            '  await new Promise((ok, fail) => { ws.onopen = ok; ws.onerror = fail; });\n'
            '  let id = 1; const pending = new Map(); const listeners = [];\n'
            '  ws.onmessage = (e) => { const m = JSON.parse(e.data);\n'
            '    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }\n'
            '    else if (m.method) { for (const fn of [...listeners]) fn(m); } };\n'
            '  const send = (method, params = {}) => new Promise((ok, fail) => {\n'
            '    const n = id++; pending.set(n, (m) => m.error ? fail(new Error(method + ": " + m.error.message)) : ok(m.result));\n'
            '    ws.send(JSON.stringify({ id: n, method, params }));\n'
            '  });\n'
            '  await send("Page.enable");\n'
            '  for (const c of cookies) {\n'
            '    const r = await send("Network.setCookie", c);\n'
            '    if (!r.success) throw new Error("Cookie rejected: " + c.name);\n'
            '  }\n'
            '  for (const o of origins) {\n'
            '    const loaded = new Promise(ok => { const fn = (m) => { if (m.method === "Page.loadEventFired") { listeners.splice(listeners.indexOf(fn), 1); ok(); } }; listeners.push(fn); });\n'
            '    await send("Page.navigate", { url: o.origin });\n'
            '    await Promise.race([loaded, new Promise(ok => setTimeout(ok, 15000))]);\n'
            '    const expr = "for (const [k, v] of " + JSON.stringify(o.localStorage.map(i => [i.name, i.value])) + ") localStorage.setItem(k, v); 1";\n'
            '    await send("Runtime.evaluate", { expression: expr });\n'
            '  }\n'
            '  if (origins.length) await send("Page.navigate", { url: "about:blank" });\n'
            '  ws.close();\n'
            '})().catch(e => { console.error(e); process.exit(1); });\n'
        )
        subprocess.run([binary('node'), '-e', cdp_js],
                       input=json.dumps([url, cookies, _origins(login)]),
                       text=True, capture_output=True, check=True, timeout=120)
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
def surface(arm, settings, folder, url, login=None, workdir=None, capture_url=None):
    if login:
        settings = pre_login(arm, settings, folder, login)
    if isinstance(settings, dict):
        if arm == 'kitsune':
            settings, _ = worker_isolation.isolate_kitsune_worker(settings, folder, agent_workdir=workdir)
        yield ({'browser': settings}, f'Open {url} in a fresh benchmark tab using the browser MCP tools.')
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
    wrapper = (workdir or folder) / 'browser'
    wrapper.write_text('#!/bin/sh\n[ "$#" -eq 1 ] || exit 2\n{ ' + prefix + 'printf "%s\\n" "$1"; } | ' + shlex.join(settings) + '\n')
    wrapper.chmod(0o500)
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
        servers = {}
        if capture_url:
            config = [arm, settings, target if arm == 'aside' else space, capture_url]
            servers['pilot_image'] = {'command': sys.executable, 'args': [
                str(Path(__file__).resolve().with_name('cli_image.py')), json.dumps(config)]}
        yield (servers, f'Use bash only as ./browser followed by one quoted JavaScript argument. {hint}\nCLI reference:\n{guide}')
    finally:
        # Best effort: a cleanup failure must not discard the attempt's result.
        try:
            if close:
                vendor(settings, close)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f'warning: {arm} cleanup failed: {type(exc).__name__}', file=sys.stderr)
