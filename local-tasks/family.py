"""Firefox-family MCP servers for the local track (kitsune-benchmark#158, step 3).

Each arm is a context manager that prepares a throwaway browser profile and server state, makes sure the server can
reach the browser, and yields the stdio MCP server settings ({'command', 'args', 'env'}). Nothing touches the user's
own profiles, ~/.firefox-mcp or ~/.zen; the Paxxio arm registers its native messaging host for the attempt only.

Servers are prebuilt checkouts under BENCH_FAMILY_ROOT (default /tmp/mcp158; see docs/results for commits).
"""
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import selectors
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
FAMILY = Path(os.environ.get('BENCH_FAMILY_ROOT', '/tmp/mcp158'))
ZEN = '/Applications/Zen.app/Contents/MacOS/zen'
ARMS = ('mozilla', 'dh1011', 'paxxio', 'foxmcp', 'sh6drack', 'spaxe', 'zenlink')
WAP_ARMS = ('mozilla', 'dh1011')  # arms that can be signed in before an attempt (login())
_SIGN_IN = {}  # arm -> callable(cookies), while that arm's browser is up


def login(arm, cookies):
    """Sign the arm's running browser in with Playwright storage-state cookies (WebArena-Pro)."""
    _SIGN_IN[arm](cookies)


def firefox():
    """Playwright's Firefox build (156), the same binary the Kitsune and Playwright arms use."""
    return subprocess.run(['node', '-e', "console.log(require('playwright').firefox.executablePath())"],
                          cwd=ROOT.parent, capture_output=True, text=True, check=True).stdout.strip()


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def wait_port(port, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as s:
            if s.connect_ex(('127.0.0.1', port)) == 0:
                return
        time.sleep(.25)
    raise RuntimeError(f'nothing listens on {port}')


class Mcp:
    """Minimal stdio MCP client for setup checks (pairing, warm-up); the agent gets its own server process."""

    def __init__(self, command, args=(), env=None):
        self.proc = subprocess.Popen([command, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env={**os.environ, **(env or {})})
        self.sel = selectors.DefaultSelector()
        self.sel.register(self.proc.stdout, selectors.EVENT_READ)
        self.n, self.buf = 0, b''
        self.request('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                    'clientInfo': {'name': 'bench-setup', 'version': '1'}})
        self.send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})

    def send(self, msg):
        self.proc.stdin.write((json.dumps(msg) + '\n').encode()); self.proc.stdin.flush()

    def request(self, method, params, timeout=120):
        self.n += 1
        self.send({'jsonrpc': '2.0', 'id': self.n, 'method': method, 'params': params})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            while b'\n' in self.buf:
                line, self.buf = self.buf.split(b'\n', 1)
                try:
                    reply = json.loads(line)
                except ValueError:
                    continue
                if reply.get('id') == self.n:
                    if 'error' in reply:
                        raise RuntimeError(reply['error'])
                    return reply['result']
            if self.sel.select(timeout=1):
                chunk = os.read(self.proc.stdout.fileno(), 1 << 16)
                if not chunk:
                    raise RuntimeError(f'setup MCP server exited ({self.proc.poll()})')
                self.buf += chunk
        raise TimeoutError(method)

    def call(self, name, args):
        r = self.request('tools/call', {'name': name, 'arguments': args})
        return bool(r.get('isError')), '\n'.join(c.get('text', '') for c in r.get('content', []))

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


class Gecko:
    """gecko.mjs: a browser on a throwaway profile, with extensions installed over BiDi."""

    def __init__(self, binary, profile, extensions=(), uuids=None, headless=True, args=(), env=None, prefs=None):
        spec = dict(binary=binary, profile=str(profile), headless=headless, extensions=[str(e) for e in extensions],
                    uuids=uuids or {}, args=list(args), prefs=prefs or {})
        self.proc = subprocess.Popen(['node', str(ROOT / 'gecko.mjs'), json.dumps(spec)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                     env={**os.environ, **(env or {})})
        ready = json.loads(self.proc.stdout.readline() or '{"error": "launcher exited"}')
        if not ready.get('ready'):
            raise RuntimeError(f'browser setup failed: {ready}')

    def ask(self, **req):
        self.proc.stdin.write(json.dumps(req) + '\n'); self.proc.stdin.flush()
        reply = json.loads(self.proc.stdout.readline())
        if 'error' in reply:
            raise RuntimeError(reply['error'])
        return reply.get('value')

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=15)
        except Exception:
            self.proc.kill()


def kill_profile(profile):
    """Best effort: browsers a server launched itself on this profile."""
    subprocess.run(['pkill', '-9', '-f', str(profile)], capture_output=True)


@contextmanager
def mozilla(tmp, logs, signed_in=False):
    if signed_in:
        # The server's own launch starts a fresh profile, so there is nothing to sign in beforehand. Start Firefox
        # here, set the cookies, and let the server attach with its documented --connect-existing mode.
        port = free_port()
        gecko = Gecko(firefox(), tmp / 'profile', args=['--marionette', '--width=1280', '--height=720'],
                      prefs={'marionette.port': port})

        def sign_in(cookies):
            gecko.ask(cookies=cookies)
            gecko.ask(end=True)  # Firefox takes one BiDi session at a time; the server needs it next
        _SIGN_IN['mozilla'] = sign_in
        try:
            yield {'command': shutil.which('node'), 'args': [
                str(FAMILY / 'mozilla_firefox-mcp/dist/index.js'), '--connect-existing', '--marionette-port', str(port)]}
        finally:
            gecko.close()
        return
    yield {'command': shutil.which('node'), 'args': [
        str(FAMILY / 'mozilla_firefox-mcp/dist/index.js'), '--headless', '--viewport', '1280x720',
        '--firefox-path', firefox(), '--profile-path', str(tmp / 'profile')]}
    kill_profile(tmp / 'profile')


DH_ID, DH_UUID = 'mcp-for-firefox@firefox-mcp.local', '0f1e2d3c-4b5a-4678-9abc-def012345678'


@contextmanager
def dh1011(tmp, logs, signed_in=False):
    home, port = tmp / 'home', free_port()
    home.mkdir()
    server = {'command': shutil.which('node'), 'args': [str(FAMILY / 'dh1011_firefox-mcp/dist/server/index.js'),
                                                        '--port', str(port)], 'env': {'FIREFOX_MCP_HOME': str(home)}}
    gecko = Gecko(firefox(), tmp / 'profile', [FAMILY / 'dh1011_firefox-mcp/dist/extension'], {DH_ID: DH_UUID})
    popup = f'moz-extension://{DH_UUID}/popup.html'
    try:
        gecko.ask(eval=f'await browser.runtime.sendMessage({{ type: "setPort", port: {port} }});', url=popup)
        app = Mcp(server['command'], server['args'], server['env'])
        try:
            error, text = app.call('browser', {'commands': 'tab list'})  # starts the daemon; asks for pairing
            if error:  # the user's one-time Allow click, as in the project's own e2e tests
                for _ in range(50):
                    if 'Code:' in (gecko.ask(eval='return document.getElementById("code")?.textContent ?? ""', url=popup) or ''):
                        break
                    time.sleep(.2)
                gecko.ask(eval='document.getElementById("allow").click();', url=popup)
                for _ in range(50):
                    error, text = app.call('browser', {'commands': 'tab list'})
                    if not error:
                        break
                    time.sleep(.3)
            if error:
                raise RuntimeError(f'dh1011 pairing failed: {text[:300]}')
        finally:
            app.close()  # the daemon outlives it, for the agent's own server process
        if signed_in:
            _SIGN_IN['dh1011'] = lambda cookies: gecko.ask(cookies=cookies)
        else:
            gecko.ask(end=True)
        yield server
    finally:
        try:
            info = json.loads((home / f'daemon-{port}.json').read_text())
            import urllib.request
            urllib.request.urlopen(urllib.request.Request(
                f'http://127.0.0.1:{port}/shutdown?token={info["token"]}', method='POST'), timeout=5)
        except Exception:
            pass
        gecko.close()


PAXXIO_HOST = Path.home() / 'Library/Application Support/Mozilla/NativeMessagingHosts/firefox_mcp_bridge.json'


@contextmanager
def paxxio(tmp, logs):
    root = FAMILY / 'Paxxio-Pty-Ltd_firefox-mcp'
    state = tmp / 'state'
    state.mkdir(mode=0o700)
    host = state / 'native-host.sh'
    # The host runs under Firefox, which passes its environment on: the state dir reaches the native host that way.
    host.write_text(f'#!/bin/sh\nexport FIREFOX_MCP_STATE_DIR="{state}"\nexec "{shutil.which("node")}" '
                    f'"{root}/server/src/native-host.js" "$@"\n')
    host.chmod(0o755)
    if PAXXIO_HOST.exists():
        raise RuntimeError(f'{PAXXIO_HOST} exists; not overwriting a real install')
    PAXXIO_HOST.parent.mkdir(parents=True, exist_ok=True)
    PAXXIO_HOST.write_text(json.dumps({'name': 'firefox_mcp_bridge', 'description': 'Firefox MCP Bridge native host',
                                       'path': str(host), 'type': 'stdio', 'allowed_extensions': ['firefox-mcp@paxxio.co.za']}))
    env = {'FIREFOX_MCP_STATE_DIR': str(state)}
    gecko = None
    try:
        gecko = Gecko(firefox(), tmp / 'profile', [root / 'extension'], env=env)
        gecko.ask(end=True)
        server = {'command': shutil.which('node'), 'args': [str(root / 'server/src/mcp-server.js')], 'env': env}
        app = Mcp(server['command'], server['args'], env)
        try:
            for _ in range(40):
                error, text = app.call('tabs_context', {})
                if not error:
                    break
                time.sleep(.5)
            if error:
                raise RuntimeError(f'paxxio not connected: {text[:300]}')
        finally:
            app.close()
        yield server
    finally:
        PAXXIO_HOST.unlink(missing_ok=True)
        if gecko:
            gecko.close()


@contextmanager
def foxmcp(tmp, logs):
    root = FAMILY / 'ThinkerYzu_foxmcp'
    gecko = Gecko(firefox(), tmp / 'profile', [root / 'extension'])
    gecko.ask(end=True)
    # --single-instance: the setup client starts one shared server that the extension connects to (default port
    # 8765), and the agent's own server process joins it instead of waiting for the extension to reconnect.
    server = {'command': str(root / '.venv/bin/foxmcp'), 'args': ['--stdio', '--single-instance',
                                                                  '--single-instance-idle-timeout', '900']}
    app = Mcp(server['command'], server['args'])
    try:
        for _ in range(60):
            error, text = app.call('profiles_list', {})
            if not error and 'window' in text.lower():
                break
            time.sleep(.5)
        if error:
            raise RuntimeError(f'foxmcp not connected: {text[:300]}')
        yield server
    finally:
        app.close()
        subprocess.run(['pkill', '-f', 'ThinkerYzu_foxmcp/.venv/.*foxmcp'], capture_output=True)  # the shared server
        gecko.close()


@contextmanager
def sh6drack(tmp, logs):
    port = free_port()
    profile = tmp / 'profile'
    proc = subprocess.Popen([ZEN, '--headless', '--no-remote', '--profile', str(profile), '--remote-debugging-port',
                             str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_port(port)
        yield {'command': shutil.which('node'), 'args': [str(FAMILY / 'sh6drack_zen-mcp/server.mjs')],
               'env': {'ZEN_DEBUG_PORT': str(port)}}
    finally:
        proc.kill()
        kill_profile(profile)


@contextmanager
def spaxe(tmp, logs):
    root = FAMILY / 'spaxe-dev_zen-mcp'
    env = {'ZEN_MCP_CONFIG': str(tmp / 'config.json'), 'ZEN_MCP_DATA_DIR': str(tmp / 'data'), 'ZEN_MCP_ZEN_PATH': ZEN,
           'ZEN_MCP_PROFILE': str(tmp / 'profile'),  # Marionette: Zen always uses 2828
           'ZEN_MCP_LAUNCH_ARGS': '--headless', 'ZEN_MCP_REQUIRE_CONSENT': '0',  # the one-time approval card
           'ZEN_MCP_NO_UPDATE_CHECK': '1', 'ZEN_MCP_NO_SKILL_PROMPT': '1'}
    cli = [shutil.which('node'), str(root / 'dist/cli.js')]
    # No policy.json means `restricted` (no browser launch at all); `normal` allows reads, navigation, clicks, typing.
    for args in (['policy', 'init'], ['policy', 'mode', 'normal']):
        subprocess.run(cli + args, env={**os.environ, **env}, capture_output=True, check=True, timeout=60)
    try:
        yield {'command': cli[0], 'args': [cli[1], 'serve'], 'env': env}
    finally:
        kill_profile(tmp / 'profile')


@contextmanager
def zenlink(tmp, logs):
    ext, mcp = FAMILY / 'zenlink-ext', FAMILY / 'JayQuan-McCleary_ZenLink-MCP'
    with ExitStack() as stack:
        log = stack.enter_context(open(tmp / 'bridge.log', 'w'))
        bridge = subprocess.Popen([str(mcp / '.venv/bin/python'), str(ext / 'native/bridge.py')], cwd=ext / 'native',
                                  stdout=log, stderr=log, env={**os.environ, 'HOME': str(tmp)})  # screenshot dir
        stack.callback(bridge.kill)
        wait_port(8765)
        gecko = Gecko(ZEN, tmp / 'profile', [ext / 'extension'])
        stack.callback(gecko.close)
        gecko.ask(end=True)
        # zenlink-mcp needs mcp<2 (it imports mcp.server.fastmcp); see the 2026-12-01 fixed-cost report.
        server = {'command': str(mcp / '.venv/bin/zenlink-mcp')}
        app = Mcp(server['command'])
        stack.callback(app.close)
        for _ in range(60):
            error, text = app.call('zen_status', {})
            if not error and json.loads(text).get('extension_connected'):
                break
            time.sleep(.5)
        else:
            raise RuntimeError(f'zenlink not connected: {text[:300]}')
        yield server


@contextmanager
def settings(arm, logs=None, signed_in=False):
    """signed_in: the caller will call login(arm, cookies) before the agent starts (WAP_ARMS only)."""
    with tempfile.TemporaryDirectory(prefix=f'bench-{arm}-') as tmp:
        tmp = Path(tmp)
        (tmp / 'profile').mkdir(exist_ok=True)
        with (globals()[arm](tmp, logs, signed_in=True) if signed_in else globals()[arm](tmp, logs)) as server:
            yield server
