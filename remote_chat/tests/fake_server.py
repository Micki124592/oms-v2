"""Deterministic protocol fixture. This is NOT a real model or auth test."""
import json
import sys


def emit(value):
    print(json.dumps(value), flush=True)


for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    method, params = request.get("method"), request.get("params", {})
    result = {}
    if method == "initialize":
        result = {"userAgent": "FAKE TEST SERVER"}
    elif method == "account/read":
        result = {"account": {"type": "chatgpt", "email": "fixture@example.invalid", "planType": "plus"}}
    elif method == "model/list":
        result = {"data": [{"id": "fixture", "model": "fixture", "displayName": "Fixture",
                           "supportedReasoningEfforts": [{"reasoningEffort": "medium"}]}]}
    elif method in {"thread/start", "thread/resume"}:
        if method == 'thread/resume':
            assert params.get('excludeTurns') is True
        result = {"thread": {"id": params.get("threadId", "fixture-thread")}}
    elif method == "turn/start":
        text = params["input"][0]["text"]
        if text == "MCP":
            emit({'id': 777, 'method': 'mcpServer/elicitation/request', 'params': {
                'serverName': 'oms', 'mode': 'form', '_meta': {
                    'codex_approval_kind': 'mcp_tool_call', 'tool_name': 'allegro_accounts'},
                'requestedSchema': {'type': 'object', 'properties': {}}}})
            reply = json.loads(sys.stdin.readline())
            assert reply == {'id': 777, 'result': {'action': 'accept', 'content': {}}}
        if text == "FAIL":
            emit({"id": request["id"], "error": {"message": "quota secret-token-DO-NOT-EXPOSE"}})
            continue
        result = {"turn": {"id": "fixture-turn"}}
        if text != "WAIT":
            # Notifications deliberately arrive before the RPC response.
            common = {"threadId": "fixture-thread", "turnId": "fixture-turn"}
            emit({"method": "item/agentMessage/delta", "params": dict(common, itemId="msg", delta="CODEX_")})
            emit({"method": "item/agentMessage/delta", "params": dict(common, itemId="msg", delta="OK")})
            emit({"method": "turn/completed", "params": dict(common, turn={"id": "fixture-turn", "status": "completed"})})
    elif method == "turn/interrupt":
        emit({"method": "turn/completed", "params": {
            "threadId": params["threadId"], "turn": {"id": params["turnId"], "status": "interrupted"}}})
    emit({"id": request["id"], "result": result})
