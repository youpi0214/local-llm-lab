#!/usr/bin/env python3
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request as u

root = pathlib.Path.home() / ".local/share/basalt-local"
key = (root / "api.key").read_text().strip()
base = "http://127.0.0.1:18730"
client = u.build_opener(u.ProxyHandler({}))


def call(path, data=None, auth=True):
    req = u.Request(
        base + path,
        None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )
    if auth:
        req.add_header("Authorization", "Bearer " + key)
    return client.open(req, timeout=180)


def check(b, reason):
    if not b:
        raise RuntimeError(reason)


h = json.load(call("/health"))
check(
    h["model"] == "qwen4" and h["api_key"] and h["max_context"] == 262144,
    "unexpected service profile",
)
print("Healthy. Model", h["model"], "context", h["max_context"], "loaded", h["loaded"])
if "--unload" in sys.argv:
    result = json.load(call("/v1/unload", {"model": "qwen4"}))
    print("Unload status", result.get("status"))
    check(not result.get("loaded"), "model still loaded")
    sys.exit()
try:
    call("/v1/chat/completions", {"model": "qwen4", "messages": []}, False)
    raise RuntimeError("unauthenticated request accepted")
except urllib.error.HTTPError as e:
    check(e.code in (401, 403), "unexpected auth response")
models = json.load(call("/v1/models"))["data"]
check(any(m["id"] == "qwen4" for m in models), "qwen4 unavailable")
print("Authentication and model discovery passed.")
if "--chat" not in sys.argv:
    sys.exit()
payload = {
    "model": "qwen4",
    "messages": [
        {"role": "user", "content": "Reply with just the number equal to 17 plus 25."}
    ],
    "max_tokens": 512,
}
start = time.monotonic()
result = json.load(call("/v1/chat/completions", payload))
msg = result["choices"][0]["message"]
check("42" in (msg.get("content") or ""), "no correct chat answer")
check(bool(msg.get("reasoning_content") or msg.get("reasoning")), "no reasoning output")
print(
    "Default reasoning and chat passed. Seconds including model load",
    round(time.monotonic() - start, 1),
)
payload.update(stream=True, reasoning_effort="none")
text = ""
with call("/v1/chat/completions", payload) as response:
    for line in response:
        if not line.startswith(b"data:"):
            continue
        if line[5:].strip() == b"[DONE]":
            break
        for c in json.loads(line[5:]).get("choices", []):
            text += c["delta"].get("content") or ""
check("42" in text, "missing streamed answer")
print("Streaming passed.")

payload = {
    "model": "qwen4",
    "max_tokens": 512,
    "messages": [{"role": "user", "content": "Use the lookup tool once with id 42."}],
    "tools": [
        {
            "type": "function",
            "function": {
                "name": "lookup",
                "description": "Get an item by id",
                "parameters": {
                    "type": "object",
                    "properties": {"id": {"type": "integer"}},
                    "required": ["id"],
                },
            },
        }
    ],
}
result = json.load(call("/v1/chat/completions", payload))
tool = result["choices"][0]["message"]["tool_calls"][0]["function"]
check(
    tool["name"] == "lookup" and json.loads(tool["arguments"]) == {"id": 42},
    "tool call format",
)
print("Tool call format passed.")
