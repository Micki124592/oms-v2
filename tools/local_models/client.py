"""Windows credential-backed client for the private Home model APIs."""
import argparse
import ctypes
from ctypes import wintypes
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
MODELS = {
    "qwen": ("oms-qwen", "https://home.tail6f0542.ts.net:18443/v1", "OMS_QWEN_API_KEY"),
    "router": ("oms-router", "https://home.tail6f0542.ts.net:18444/v1", "OMS_ROUTER_API_KEY"),
}


class Credential(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def vault_api():
    api = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
    api.CredWriteW.argtypes = [ctypes.POINTER(Credential), wintypes.DWORD]
    api.CredWriteW.restype = wintypes.BOOL
    api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                             ctypes.POINTER(ctypes.POINTER(Credential))]
    api.CredReadW.restype = wintypes.BOOL
    api.CredFree.argtypes = [ctypes.c_void_p]
    return api


def store_key(name, secret):
    data = secret.strip().encode("utf-16-le")
    if not data:
        raise ValueError("Empty credential")
    blob = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    credential = Credential()
    credential.Type = 1  # CRED_TYPE_GENERIC
    credential.TargetName = "OMS-model-client/" + name
    credential.CredentialBlobSize = len(data)
    credential.CredentialBlob = blob
    credential.Persist = 2  # This Windows account, this machine.
    credential.UserName = "OMS-model-client"
    if not vault_api().CredWriteW(ctypes.byref(credential), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def read_key(name):
    environment_key = os.environ.get(MODELS[name][2])
    if environment_key:
        return environment_key
    api = vault_api()
    pointer = ctypes.POINTER(Credential)()
    if not api.CredReadW("OMS-model-client/" + name, 1, 0, ctypes.byref(pointer)):
        raise RuntimeError("Missing Windows credential: " + name)
    try:
        return ctypes.string_at(pointer.contents.CredentialBlob,
                                pointer.contents.CredentialBlobSize).decode("utf-16-le")
    finally:
        api.CredFree(pointer)


def request(name, path, payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        MODELS[name][1] + path, data=body,
        headers={"Authorization": "Bearer " + read_key(name),
                 "Content-Type": "application/json"},
    )
    return urllib.request.urlopen(req, timeout=180)


def smoke():
    results = []
    for name, (model, _, _) in MODELS.items():
        record = {"model": model}
        try:
            with request(name, "/models") as response:
                identifiers = [item["id"] for item in json.load(response)["data"]]
            if model not in identifiers:
                raise RuntimeError("Expected model absent from model list")
            record["list"] = "PASS"
            payload = {"model": model, "messages": [
                {"role": "user", "content": "Reply with exactly: POLACZENIE_OK"}],
                "max_tokens": 48, "temperature": 0, "stream": False}
            with request(name, "/chat/completions", payload) as response:
                completion = json.load(response)
            content = completion["choices"][0]["message"].get("content") or ""
            if "POLACZENIE_OK" not in content:
                raise RuntimeError("Reply does not contain expected marker")
            record["reply"] = "PASS"
            payload["stream"] = True
            chunks, done, finished, streamed = 0, False, False, ""
            with request(name, "/chat/completions", payload) as response:
                for line in response:
                    value = line.decode("utf-8").strip()
                    if not value.startswith("data:"):
                        continue
                    value = value[5:].strip()
                    if value == "[DONE]":
                        done = True
                        break
                    event = json.loads(value)
                    for choice in event.get("choices", []):
                        part = choice.get("delta", {}).get("content") or ""
                        streamed += part
                        chunks += bool(part)
                        finished |= choice.get("finish_reason") is not None
            if not (done and finished and chunks and "POLACZENIE_OK" in streamed):
                raise RuntimeError("Incomplete stream or missing reply marker")
            record.update(stream="PASS", done=done, finish_reason=finished, chunks=chunks)
        except Exception as exc:
            # Do not emit bodies, request headers, or credentials.
            record["error"] = ("HTTP " + str(exc.code) if isinstance(exc, urllib.error.HTTPError)
                               else type(exc).__name__ + ": " + str(exc)[:160])
        results.append(record)
        print(json.dumps(record, ensure_ascii=False), flush=True)
    output = ROOT / "data/local-model-client/smoke-results.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return int(any("error" in item for item in results))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["store", "smoke", "opencode", "opencode-test", "connector", "task"])
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.action == "store":
        for name in MODELS:
            store_key(name, getpass.getpass(name + " API key: "))
        print("Credentials saved in Windows Credential Manager.")
        return 0
    if args.action == "smoke":
        return smoke()
    if args.action == "task":
        sys.path.insert(0, str(ROOT))
        from oms.agent.runner import main as task_main
        return task_main(args.arguments, credential=lambda: read_key('qwen'))
    child_env = os.environ.copy()
    child_env.pop("OMS_QWEN_API_KEY", None)
    child_env.pop("OMS_ROUTER_API_KEY", None)
    working_directory = ROOT
    if args.action in ("opencode", "opencode-test"):
        if args.action == 'opencode':
            sys.path.insert(0, str(ROOT))
            from oms.agent.runner import sync_opencode_config
            sync_opencode_config()
        child_env["OMS_QWEN_API_KEY"] = read_key("qwen")
        binary = Path(os.environ["LOCALAPPDATA"]) / "Programs/ai.opencode.desktop/resources/opencode-cli.exe"
        if not binary.is_file():
            raise RuntimeError("Installed OpenCode CLI not found")
        command = [str(binary), "--standalone"] + args.arguments
        if args.action == "opencode-test":
            working_directory = Path(tempfile.mkdtemp(prefix="oms-opencode-smoke-"))
            config = json.loads((ROOT / "opencode.json").read_text(encoding="utf-8"))
            test_config = {
                "$schema": config["$schema"], "model": "oms/oms-qwen",
                "providers": {"oms": config["providers"]["oms"]},
                "default_agent": "connection-test", "snapshots": False,
                "agents": {"connection-test": {
                    "mode": "primary", "system": "Reply briefly. Do not call tools.",
                    "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
                }},
            }
            (working_directory / "opencode.json").write_text(
                json.dumps(test_config), encoding="utf-8")
            command = [str(binary), "run", "--standalone", "--model", "oms/oms-qwen",
                       "--agent", "connection-test", "--format", "json",
                       "Reply with exactly: OPENCODE_POLACZENIE_OK"]
    else:
        child_env["OMS_ROUTER_API_KEY"] = read_key("router")
        command = args.arguments
        if not command:
            parser.error("connector requires a command to launch")
    return subprocess.call(command, env=child_env, cwd=working_directory)


if __name__ == "__main__":
    sys.exit(main())
