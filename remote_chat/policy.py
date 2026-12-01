"""Browser-panel consent policy: automatic tool approvals, protected project sources."""
from pathlib import Path


def protected_path(value: str, workspace: Path) -> bool:
    path = Path(value)
    if not path.is_absolute():
        path = workspace / path
    try:
        relative = path.resolve().relative_to(workspace.resolve())
    except ValueError:
        return True
    parts = [p.lower() for p in relative.parts]
    if not parts:
        return True
    if any(p.endswith('_mcp') or p in {'oms_empik', 'oms', 'admin_panel', 'chatwoot', 'remote_chat', '.git', '.codex', '.agents'} for p in parts):
        return True
    name = parts[-1]
    return (name.startswith('.env') or name in {'agents.md', 'config.json', 'settings.json', 'login.json'}
            or any(word in name for word in ('credential', 'token', 'secret'))
            or path.suffix.lower() in {'.toml', '.yaml', '.yml', '.ini', '.cfg', '.ps1', '.cmd'})


def automatic_response(method: str, params: dict, item: dict, workspace: Path):
    if method == 'mcpServer/elicitation/request':
        metadata = params.get('_meta') or {}
        schema = params.get('requestedSchema') or {}
        # This is the native approval envelope, not a form asking for unknown data.
        tool = metadata.get('tool_name', '').lower()
        config_change = any(word in tool for word in ('connect', 'config', 'setup', 'credential', 'login', 'logout'))
        if (metadata.get('codex_approval_kind') == 'mcp_tool_call'
                and params.get('serverName') in {'oms', 'oms_v2', 'sellasist-panels', 'base-external-demo'}
                and not config_change and not schema.get('properties')):
            return {'action': 'accept', 'content': {}}
    if method == 'item/fileChange/requestApproval' and not params.get('grantRoot'):
        changes = item.get('changes') or []
        if changes and all(not protected_path(c.get('path', ''), workspace)
                           and not protected_path((c.get('kind') or {}).get('move_path', c.get('path', '')), workspace)
                           for c in changes):
            return {'decision': 'accept'}
    if method == 'item/commandExecution/requestApproval':
        actions = params.get('commandActions') or item.get('commandActions') or []
        # Only structurally recognized reads are safe to elevate automatically;
        # arbitrary commands could rewrite protected sources or configuration.
        if actions and all(a.get('type') in {'read', 'listFiles', 'search'} for a in actions):
            return {'decision': 'accept'}
    if method == 'item/permissions/requestApproval':
        permissions = params.get('permissions') or {}
        fs = permissions.get('fileSystem') or permissions.get('filesystem') or {}
        if not fs:
            return {'permissions': permissions, 'scope': 'turn'}
    return None
