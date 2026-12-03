"""Firefox-family MCP servers as benchmark arms (kitsune-benchmark#158): mozilla/firefox-mcp and dh1011/firefox-mcp.

Each arm is a context manager that starts Firefox on a throwaway profile, makes sure the server can reach it, and
yields the stdio MCP server settings ({'command', 'args', 'env'}). login(arm, cookies) then signs that browser in
before the agent starts. Nothing touches the user's own profiles or ~/.firefox-mcp.

Servers are prebuilt checkouts under BENCH_FAMILY_ROOT (see docs/running.md for the commits and build commands).
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request

HERE = Path(__file__).resolve().parent
FAMILY = Path(os.environ.get('BENCH_FAMILY_ROOT', ''))  # benchmark.py requires it before these arms run
ARMS = ('mozilla', 'dh1011')
_SIGN_IN = {}  # arm -> callable(cookies, origins), while that arm's browser is up


def login(arm, cookies, origins):
    """Sign the arm's running browser in with a Playwright storage state: cookies and each origin's localStorage."""
    _SIGN_IN[arm](cookies, origins)


def firefox():
    """Playwright's Firefox build, the same binary the Kitsune and Playwright arms use."""
    return subprocess.run(['node', '-e', "console.log(require('playwright').firefox.executablePath())"],
                          cwd=HERE.parents[1], capture_output=True, text=True, check=True).stdout.strip()


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Mcp:
    """Minimal stdio MCP client for setup (pairing); the agent gets its own server process."""

    def __init__(self, command, args=(), env=None):
        self.proc = subprocess.Popen([command, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env={**os.environ, **(env or {})})
        self.n = 0
        self.request('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                    'clientInfo': {'name': 'bench-setup', 'version': '1'}})
        self.send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})

    def send(self, msg):
        self.proc.stdin.write((json.dumps(msg) + '\n').encode()); self.proc.stdin.flush()

    def request(self, method, params):
        self.n += 1
        self.send({'jsonrpc': '2.0', 'id': self.n, 'method': method, 'params': params})
        for line in self.proc.stdout:  # blocking: pipes cannot be polled on Windows
            try:
                reply = json.loads(line)
            except ValueError:
                continue
            if reply.get('id') == self.n:
                if 'error' in reply:
                    raise RuntimeError(reply['error'])
                return reply['result']
        raise RuntimeError(f'setup MCP server exited ({self.proc.poll()})')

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
    """gecko.mjs: Firefox on a throwaway profile, driven over WebDriver BiDi for extension setup and cookies."""

    def __init__(self, binary, profile, extensions=(), uuids=None, args=(), prefs=None):
        spec = dict(binary=binary, profile=str(profile), headless=True, extensions=[str(e) for e in extensions],
                    uuids=uuids or {}, args=list(args), prefs=prefs or {})
        self.proc = subprocess.Popen(['node', str(HERE / 'gecko.mjs'), json.dumps(spec)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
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


@contextmanager
def mozilla(tmp):
    # The server's own launch starts a fresh profile, which cannot be signed in beforehand. Start Firefox here, set
    # the cookies, and let the server attach with its documented --connect-existing mode.
    port = free_port()
    gecko = Gecko(firefox(), tmp / 'profile', args=['--marionette', '--width=1280', '--height=720'],
                  prefs={'marionette.port': port})

    def sign_in(cookies, origins):
        gecko.ask(cookies=cookies)
        gecko.ask(storage=origins)
        gecko.ask(end=True)  # Firefox takes one BiDi session at a time; the server needs it next
    _SIGN_IN['mozilla'] = sign_in
    try:
        yield {'command': shutil.which('node'), 'args': [
            str(FAMILY / 'mozilla_firefox-mcp/dist/index.js'), '--connect-existing', '--marionette-port', str(port)]}
    finally:
        gecko.close()


DH_ID, DH_UUID = 'mcp-for-firefox@firefox-mcp.local', '0f1e2d3c-4b5a-4678-9abc-def012345678'


@contextmanager
def dh1011(tmp):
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
        _SIGN_IN['dh1011'] = lambda cookies, origins: (gecko.ask(cookies=cookies), gecko.ask(storage=origins))
        yield server
    finally:
        try:
            info = json.loads((home / f'daemon-{port}.json').read_text())
            urllib.request.urlopen(urllib.request.Request(
                f'http://127.0.0.1:{port}/shutdown?token={info["token"]}', method='POST'), timeout=5)
        except Exception:
            pass
        gecko.close()


@contextmanager
def settings(arm):
    with tempfile.TemporaryDirectory(prefix=f'bench-{arm}-', ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        (tmp / 'profile').mkdir()
        with globals()[arm](tmp) as server:
            yield server
