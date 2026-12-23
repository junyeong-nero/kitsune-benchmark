"""Isolated Pi coding-agent CLI invocation for MCP and CLI browser arms."""
import json
import os
from pathlib import Path
import shutil

# Provider credentials and Pi runtime vars forwarded into the clean subprocess environment.
FORWARD_EXACT = {
    'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_OAUTH_TOKEN',
    'AWS_PROFILE', 'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN',
    'AWS_BEARER_TOKEN_BEDROCK', 'AWS_REGION',
    'AZURE_OPENAI_BASE_URL', 'AZURE_OPENAI_RESOURCE_NAME', 'AZURE_OPENAI_API_VERSION',
    'AZURE_OPENAI_DEPLOYMENT_NAME_MAP',
    'CLOUDFLARE_ACCOUNT_ID', 'CLOUDFLARE_GATEWAY_ID',
    'PI_PACKAGE_DIR', 'PI_OFFLINE',
}


def _source_agent_dir():
    return Path(os.environ.get('PI_CODING_AGENT_DIR') or Path.home() / '.pi' / 'agent')


def prepare_agent_dir(folder, servers):
    """Create a per-attempt Pi config dir that shares auth/models but isolates MCP, settings and extensions."""
    agent_dir = folder / 'pi-agent'
    agent_dir.mkdir(mode=0o700, exist_ok=True)
    source = _source_agent_dir()
    for name in ('auth.json', 'models.json', 'models-store.json'):
        src = source / name
        dst = agent_dir / name
        if src.is_file() and not dst.exists():
            shutil.copy2(src, dst)
    for name in ('antigravity-auth-vault', 'claude-native'):
        src = source / name
        dst = agent_dir / name
        if src.is_dir() and not dst.exists():
            try:
                dst.symlink_to(src, target_is_directory=True)
            except OSError:
                shutil.copytree(src, dst)
    if servers:
        mcp_servers = {name: {**cfg, 'exposure': 'direct'} for name, cfg in servers.items()}
        (agent_dir / 'mcp.json').write_text(
            json.dumps({'autoEnableCodemode': False, 'mcpServers': mcp_servers}),
            encoding='utf-8',
        )
    return agent_dir


def _provider_extensions(model):
    source = _source_agent_dir()
    exts = [p for p in os.environ.get('BENCH_PI_EXTENSIONS', '').split(os.pathsep) if p]
    if 'antigravity' in model:
        candidate = source / 'npm/node_modules/@cortexkit/pi-antigravity-auth/dist/index.js'
        if candidate.is_file() and str(candidate) not in exts:
            exts.append(str(candidate))
    return exts


def command(executable, model, servers, env, prompt, folder, agent_root=None):
    agent_dir = prepare_agent_dir(agent_root or folder, servers)
    for key, value in os.environ.items():
        if key in FORWARD_EXACT or key.endswith('_API_KEY'):
            env[key] = value
    argv = [
        executable, '--mode', 'json', '--no-session', '--agent-dir', str(agent_dir), '--model', model,
        '--no-extensions', '--no-skills', '--no-prompt-templates', '--no-themes',
        '--no-context-files', '--no-approve', '--offline',
    ]
    for ext in _provider_extensions(model):
        argv.extend(['--extension', ext])
    if servers:
        tools = ','.join(f'mcp__{name}__*' for name in servers)
        if set(servers) == {'pilot_image'}:  # CLI actions still go through the ./browser wrapper.
            tools = 'bash,' + tools
        argv.extend(['--extension', 'builtin:mcp', '--tools', tools])
    else:
        argv.extend(['--no-mcp', '--tools', 'bash'])
    return [*argv, '--', prompt]
