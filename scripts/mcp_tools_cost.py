"""Fixed cost of an MCP server (issue #158, step 1): call tools/list over stdio, save the raw JSON, count tokens.

Usage: python3 scripts/mcp_tools_cost.py OUT_DIR NAME -- COMMAND [ARGS...]

Tokens come from the Anthropic count_tokens API (needs ANTHROPIC_API_KEY): the difference between a one-word request
with and without the server's tool definitions (and, separately, its initialize instructions as system text).

Every server runs with a throwaway KITSUNE_HOME, ports and token: a Kitsune MCP server starts (or replaces) a bridge
as soon as it starts, and must never reach the operator's bridge on 47651/47652. Other servers ignore these variables.
"""
import json
import os
from pathlib import Path
import secrets
import selectors
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

MODEL = 'claude-opus-5-5'
DEFAULT_KITSUNE_PORTS = {47651, 47652}


def free_ports():
    with socket.socket() as a, socket.socket() as b:
        a.bind(('127.0.0.1', 0)); b.bind(('127.0.0.1', 0))
        found = a.getsockname()[1], b.getsockname()[1]
    return free_ports() if DEFAULT_KITSUNE_PORTS & set(found) else found


def isolated_kitsune_env(home):
    http, ws = free_ports()
    return {'KITSUNE_HOME': str(home), 'KITSUNE_HTTP_PORT': str(http), 'KITSUNE_WS_PORT': str(ws),
            'KITSUNE_TOKEN': secrets.token_urlsafe(32), 'KITSUNE_BRIDGE_IDLE_TIMEOUT': '60'}


def stop_bridge(home):
    """The bridge outlives the server (its own session); stop the one started in this throwaway home."""
    try:
        pid = int((Path(home) / 'bridge.pid').read_text().strip())
    except (OSError, ValueError):
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass


def rpc(proc, sel, msg, timeout=90):
    proc.stdin.write((json.dumps(msg) + '\n').encode())
    proc.stdin.flush()
    if 'id' not in msg:
        return None
    deadline, buf = time.monotonic() + timeout, b''
    while time.monotonic() < deadline:
        for key, _ in sel.select(timeout=1):
            chunk = os.read(key.fd, 1 << 16)
            if not chunk:
                raise RuntimeError(f'server exited (rc={proc.poll()}): {proc.stderr.read().decode()[-2000:]}')
            buf += chunk
        while b'\n' in buf:
            line, buf = buf.split(b'\n', 1)
            try:
                reply = json.loads(line)
            except ValueError:
                continue  # stray log line on stdout
            if reply.get('id') == msg['id']:
                if 'error' in reply:
                    raise RuntimeError(reply['error'])
                return reply['result']
    raise TimeoutError(msg['method'])


def tools_list(command, env):
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env={**os.environ, **env})
    sel = selectors.DefaultSelector()
    sel.register(proc.stdout, selectors.EVENT_READ)
    try:
        init = rpc(proc, sel, {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
            'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'tools-cost', 'version': '1'}}})
        rpc(proc, sel, {'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        tools, cursor, n = [], None, 2
        while True:
            page = rpc(proc, sel, {'jsonrpc': '2.0', 'id': n, 'method': 'tools/list',
                                   'params': {'cursor': cursor} if cursor else {}})
            tools += page['tools']
            cursor, n = page.get('nextCursor'), n + 1
            if not cursor:
                return init, tools
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def count_tokens(**extra):
    body = {'model': MODEL, 'messages': [{'role': 'user', 'content': 'hi'}], **extra}
    req = urllib.request.Request('https://api.anthropic.com/v1/messages/count_tokens', data=json.dumps(body).encode(),
                                 headers={'x-api-key': os.environ['ANTHROPIC_API_KEY'], 'content-type': 'application/json',
                                          'anthropic-version': '2023-06-01'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)['input_tokens']


def main():
    out, name, command = Path(sys.argv[1]), sys.argv[2], sys.argv[sys.argv.index('--') + 1:]
    with tempfile.TemporaryDirectory(prefix='tools-cost-kitsune-') as home:
        try:
            init, tools = tools_list(command, isolated_kitsune_env(home))
        finally:
            stop_bridge(home)
    out.mkdir(parents=True, exist_ok=True)
    (out / f'{name}.tools.json').write_text(json.dumps({'initialize': init, 'tools': tools}, indent=2, ensure_ascii=False))
    base = count_tokens()
    defs = [{'name': t['name'], 'description': t.get('description', ''), 'input_schema': t['inputSchema']} for t in tools]
    instructions = init.get('instructions') or ''
    row = {'server': name, 'server_info': init.get('serverInfo'), 'tools': len(tools),
           'tool_tokens': count_tokens(tools=defs) - base,
           'instructions_tokens': count_tokens(system=instructions) - base if instructions else 0,
           'json_bytes': len(json.dumps(tools, ensure_ascii=False).encode()), 'model': MODEL, 'date': time.strftime('%Y-%m-%d')}
    (out / f'{name}.row.json').write_text(json.dumps(row, indent=2))
    print(json.dumps(row))


if __name__ == '__main__':
    main()
