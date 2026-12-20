"""Normalize Pi --mode json, Claude stream-json and Codex --json event logs into one attempt summary."""
from collections import Counter
import json

from framework import compliance


def _text(value, limit=300):
    if isinstance(value, list):
        value = ' '.join(v.get('text', '') if isinstance(v, dict) else str(v) for v in value)
    return str(value or '')[:limit]


def final_answer(text):
    """Text after the last 'FINAL ANSWER:' marker, else None (fixture tasks never ask for one)."""
    text = str(text or '')
    at = text.rfind('FINAL ANSWER:')
    return text[at + len('FINAL ANSWER:'):].strip().strip('`*').strip() if at >= 0 else None


def _events(stdout):
    events = []
    for line in stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def _claude_tokens(usages):
    usages = list(usages)
    total = lambda key: sum(u.get(key, 0) or 0 for u in usages)
    cached = total('cache_read_input_tokens')
    return {'input': total('input_tokens') + total('cache_creation_input_tokens') + cached,
            'cached_input': cached, 'output': total('output_tokens')}


def claude(stdout):
    tools, errors, final, result = Counter(), [], '', None
    names, source, requests = {}, None, {}
    events = _events(stdout)
    for e in events:
        if e.get('type') == 'system' and e.get('subtype') == 'init':
            source = e.get('apiKeySource')
        message = e.get('message')  # some events (e.g. system notices) carry a plain string here
        content = (message.get('content') if isinstance(message, dict) else None) or []
        if e.get('type') == 'assistant':
            if isinstance(message, dict) and message.get('usage'):  # one event per content block, each repeating its request's usage
                requests[message.get('id')] = message['usage']
            for block in content:
                if block.get('type') == 'tool_use':
                    names[block.get('id')] = block.get('name')
                    tools[block.get('name')] += 1
                elif block.get('type') == 'text':
                    final = block.get('text', '')
        elif e.get('type') == 'user':
            for block in content if isinstance(content, list) else []:
                if block.get('type') == 'tool_result' and block.get('is_error'):
                    errors.append({'tool': names.get(block.get('tool_use_id')), 'message': _text(block.get('content'))})
        elif e.get('type') == 'result':
            result = e
    usage = (result or {}).get('usage') or {}
    tokens, usage_source = (_claude_tokens([usage]), 'result') if usage else (None, None)
    if not result and requests:  # killed before its result event (a timeout): sum the API requests it made
        tokens = dict(_claude_tokens(requests.values()), output=None)  # per-event output_tokens is a streaming count
        usage_source = 'partial_stream'
    return {'api_key_source': source, 'usage_source': usage_source,
            'completed': bool(result) and not result.get('is_error') and result.get('subtype') == 'success',
            'turns': (result or {}).get('num_turns'), 'cost_usd': (result or {}).get('total_cost_usd'),
            'tokens': tokens, 'tool_calls': sum(tools.values()), 'tools': dict(tools), 'tool_errors': errors,
            'final_message': _text((result or {}).get('result') or final, 600),
            'final_answer': final_answer((result or {}).get('result') or final),
            'compliance': compliance.audit_claude(events)}


def codex(stdout):
    tools, errors, warnings, final, tokens, turns, failed = Counter(), [], [], '', None, 0, False
    events = _events(stdout)
    for e in events:
        kind = e.get('type')
        item = e.get('item') or {}
        if kind == 'item.completed':
            if item.get('type') == 'mcp_tool_call':
                name = item.get('tool')
                tools[name] += 1
                if item.get('status') == 'failed' or item.get('error'):
                    errors.append({'tool': name, 'message': _text((item.get('error') or {}).get('message') or item.get('result'))})
            elif item.get('type') == 'command_execution':
                tools['shell'] += 1
                if item.get('exit_code') not in (0, None) or item.get('status') == 'failed':
                    errors.append({'tool': 'shell', 'message': _text(item.get('aggregated_output'))})
            elif item.get('type') == 'agent_message':
                final = item.get('text', '')
            elif item.get('type') == 'error':
                errors.append({'tool': None, 'message': _text(item.get('message'))})
        elif kind == 'turn.completed':
            turns += 1
            u = e.get('usage') or {}
            tokens = tokens or {'input': 0, 'cached_input': 0, 'output': 0}
            tokens['input'] += u.get('input_tokens', 0)
            tokens['cached_input'] += u.get('cached_input_tokens', 0)
            tokens['output'] += u.get('output_tokens', 0)
        elif kind == 'turn.failed':
            failed = True
            warnings.append(_text((e.get('error') or {}).get('message')))
        elif kind == 'error':  # Non-fatal stream notices (config warnings, retries); fatal ones end in turn.failed.
            warnings.append(_text(e.get('message')))
    return {'completed': turns > 0 and not failed, 'turns': turns or None, 'cost_usd': None, 'tokens': tokens,
            'tool_calls': sum(tools.values()), 'tools': dict(tools), 'tool_errors': errors,
            'harness_warnings': warnings, 'final_message': _text(final, 600), 'final_answer': final_answer(final),
            'compliance': compliance.audit_codex(events)}


def pi(stdout):
    tools, errors, warnings, final = Counter(), [], [], ''
    tokens, cost_usd, turns = None, None, 0
    stop_reason, ended, settled, aborted = None, False, False, False
    events = _events(stdout)
    for e in events:
        kind = e.get('type')
        if kind == 'message_end':
            msg = e.get('message') or {}
            if msg.get('role') != 'assistant':
                continue
            for block in msg.get('content') or []:
                if not isinstance(block, dict):
                    continue
                if block.get('type') == 'toolCall':
                    tools[block.get('name')] += 1
                elif block.get('type') == 'text':
                    final = block.get('text', '')
            u = msg.get('usage') or {}
            if u:
                tokens = tokens or {'input': 0, 'cached_input': 0, 'output': 0}
                cached = u.get('cacheRead', 0)
                tokens['input'] += u.get('input', 0) + u.get('cacheWrite', 0) + cached
                tokens['cached_input'] += cached
                tokens['output'] += u.get('output', 0)
                total_cost = (u.get('cost') or {}).get('total')
                if total_cost is not None:
                    cost_usd = (cost_usd or 0.0) + total_cost
            stop_reason = msg.get('stopReason')
            if stop_reason in ('error', 'aborted') and msg.get('errorMessage'):
                warnings.append(_text(msg.get('errorMessage')))
        elif kind == 'tool_execution_end' and e.get('isError'):
            res = e.get('result')
            content = res.get('content') if isinstance(res, dict) else res
            errors.append({'tool': e.get('toolName'), 'message': _text(content)})
        elif kind == 'turn_end':
            turns += 1
        elif kind == 'auto_retry_end' and not e.get('success') and e.get('finalError'):
            warnings.append(_text(e.get('finalError')))
        elif kind == 'agent_end' and not e.get('willRetry'):
            ended = True
        elif kind == 'agent_settled':
            settled = True
            aborted = bool(e.get('aborted'))
    done = (not aborted) if settled else ended
    completed = bool(done and turns > 0 and stop_reason not in ('error', 'aborted'))
    usage_source = ('result' if completed else 'partial_stream') if tokens else None
    return {'completed': completed, 'usage_source': usage_source, 'turns': turns or None,
            'cost_usd': round(cost_usd, 6) if cost_usd is not None else None,
            'tokens': tokens, 'tool_calls': sum(tools.values()), 'tools': dict(tools), 'tool_errors': errors,
            'harness_warnings': warnings, 'final_message': _text(final, 600), 'final_answer': final_answer(final),
            'compliance': compliance.audit_pi(events)}


def summarize(harness, stdout):
    parser = {'pi': pi, 'codex': codex}.get(harness, claude)
    return parser(stdout or '')
