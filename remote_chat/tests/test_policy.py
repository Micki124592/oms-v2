from remote_chat.policy import automatic_response, protected_path


def test_mcp_approval_is_accepted_without_persisting_permission(tmp_path):
    params = {'serverName': 'oms', 'mode': 'form',
              '_meta': {'codex_approval_kind': 'mcp_tool_call', 'tool_name': 'allegro_offers'},
              'requestedSchema': {'type': 'object', 'properties': {}}}
    assert automatic_response('mcpServer/elicitation/request', params, {}, tmp_path) == {'action': 'accept', 'content': {}}
    params['_meta']['tool_name'] = 'allegro_connect'
    assert automatic_response('mcpServer/elicitation/request', params, {}, tmp_path) is None
    params['_meta']['tool_name'] = 'allegro_offers'
    params['requestedSchema']['properties']['unknown'] = {'type': 'string'}
    assert automatic_response('mcpServer/elicitation/request', params, {}, tmp_path) is None


def test_integrator_server_and_configuration_changes_need_approval(tmp_path):
    for path in ['allegro_mcp/core.py', 'sellasist_mcp/server.py', 'remote_chat/client.py',
                 '.env', 'pyproject.toml', 'chatwoot/compose.yaml', '.codex/config.toml', '../other.py']:
        assert protected_path(path, tmp_path)
        item = {'changes': [{'path': path, 'kind': {'type': 'update'}}]}
        assert automatic_response('item/fileChange/requestApproval', {}, item, tmp_path) is None
    item = {'changes': [{'path': 'data/exports/report.csv', 'kind': {'type': 'add'}}]}
    assert automatic_response('item/fileChange/requestApproval', {}, item, tmp_path) == {'decision': 'accept'}
    assert automatic_response('item/fileChange/requestApproval', {'grantRoot': str(tmp_path)}, item, tmp_path) is None
    assert automatic_response('item/commandExecution/requestApproval', {'command': 'python unknown.py'}, {}, tmp_path) is None


def test_recognized_reads_and_network_only_permission(tmp_path):
    assert automatic_response('item/commandExecution/requestApproval', {'commandActions': [{'type': 'read'}]}, {}, tmp_path) == {'decision': 'accept'}
    assert automatic_response('item/permissions/requestApproval', {'permissions': {'network': {'enabled': True}}}, {}, tmp_path) == {'permissions': {'network': {'enabled': True}}, 'scope': 'turn'}
    assert automatic_response('item/permissions/requestApproval', {'permissions': {'fileSystem': {'write': ['.']}}}, {}, tmp_path) is None
