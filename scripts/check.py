#!/usr/bin/env python3
import argparse
import json
import pathlib
import time
import urllib.error
import urllib.request as u

DATA = pathlib.Path.home() / ".local/share/basalt-local"
KEY_FILE = DATA / "api.key"
BASE_URL = "http://127.0.0.1:18730"
client = u.build_opener(u.ProxyHandler({}))


def call(path, data=None, auth=True):
    req = u.Request(
        BASE_URL + path,
        None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )

    if auth:
        key = KEY_FILE.read_text().strip()
        req.add_header("Authorization", "Bearer " + key)

    return client.open(req, timeout=180)


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def check_profile():
    health = json.load(call("/health"))
    check(
        health["model"] == "qwen4"
        and health["api_key"]
        and health["max_context"] == 262144,
        "unexpected service profile",
    )
    print(
        "Healthy. Model",
        health["model"],
        "context",
        health["max_context"],
        "loaded",
        health["loaded"],
    )


def show_temperature():
    settings = json.load(call("/props"))["default_generation_settings"]
    print("Server default temperature", settings["params"]["temperature"])


def unload():
    result = json.load(call("/v1/unload", {"model": "qwen4"}))
    print("Unload status", result.get("status"))
    check(not result.get("loaded"), "model still loaded")


def check_authentication():
    try:
        call("/v1/chat/completions", {"model": "qwen4", "messages": []}, False)
        raise RuntimeError("unauthenticated request accepted")
    except urllib.error.HTTPError as e:
        check(e.code in (401, 403), "unexpected auth response")

    models = json.load(call("/v1/models"))["data"]
    check(any(m["id"] == "qwen4" for m in models), "qwen4 unavailable")
    print("Authentication and model discovery passed.")


def check_reasoning():
    payload = {
        "model": "qwen4",
        "messages": [
            {
                "role": "user",
                "content": "Reply with just the number equal to 17 plus 25.",
            }
        ],
        "max_tokens": 512,
    }

    start = time.monotonic()
    result = json.load(call("/v1/chat/completions", payload))
    msg = result["choices"][0]["message"]

    check("42" in (msg.get("content") or ""), "no correct chat answer")
    check(
        bool(msg.get("reasoning_content") or msg.get("reasoning")),
        "no reasoning output",
    )
    print(
        "Default reasoning and chat passed. Seconds including model load",
        round(time.monotonic() - start, 1),
    )

    return payload


def check_streaming(payload):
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


def check_tool_call():
    payload = {
        "model": "qwen4",
        "max_tokens": 512,
        "messages": [
            {"role": "user", "content": "Use the lookup tool once with id 42."}
        ],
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


def check_web():
    with client.open("http://127.0.0.1:18731/health", timeout=10) as response:
        check(json.load(response)["status"] is True, "WebUI health failed")
    print("WebUI healthy.")
    url = "http://127.0.0.1:18732/search?q=python&format=json"
    with client.open(url, timeout=30) as response:
        rows = json.load(response)["results"]
        check(any(row.get("url") for row in rows), "No search results")
    print("SearXNG returned", len(rows), "results.")


def main():
    global KEY_FILE
    parser = argparse.ArgumentParser(description="Check the local Basalt service.")
    parser.add_argument("--key-file", type=pathlib.Path, default=KEY_FILE)
    parser.add_argument("--web", action="store_true", help="Check WebUI and send a sample search")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--unload", action="store_true", help="Release the loaded model"
    )
    actions.add_argument(
        "--chat", action="store_true", help="Run live inference checks"
    )
    options = parser.parse_args()

    KEY_FILE = options.key_file
    check_profile()
    show_temperature()
    if options.unload:
        unload()
        return

    check_authentication()
    if options.web:
        check_web()
    if options.chat:
        payload = check_reasoning()
        check_streaming(payload)
        check_tool_call()


if __name__ == "__main__":
    main()
