"""Check patch selection and a single structured tool call on an existing server."""

import http.client
import json
import sys
import time
from pathlib import Path


def payload() -> dict:
    task = (
        "Fix count(xs), which must return the number of elements including duplicates. "
        "Choose A: return len(set(xs)) or B: return len(xs). "
        "Call submit_patch exactly once with your choice."
    )
    function = {
        "name": "submit_patch",
        "description": "Select the correct replacement.",
        "parameters": {
            "type": "object",
            "properties": {"choice": {"type": "string", "enum": ["A", "B"]}},
            "required": ["choice"],
        },
    }

    return {
        "model": "qwen4",
        "messages": [{"role": "user", "content": task}],
        "tools": [{"type": "function", "function": function}],
        "max_tokens": 512,
    }


def evaluate(response: dict, seconds: float) -> dict:
    calls = response["choices"][0]["message"].get("tool_calls") or []
    function = calls[0]["function"] if len(calls) == 1 else {}

    try:
        arguments = json.loads(function.get("arguments", "null"))
    except (TypeError, ValueError):
        arguments = None

    checks = {
        "tool": function.get("name") == "submit_patch"
        and arguments in ({"choice": "A"}, {"choice": "B"}),
        "answer": arguments == {"choice": "B"},
    }
    tokens = (response.get("usage") or {}).get("prompt_tokens")

    return {
        "input": tokens if type(tokens) is int and tokens > 0 else None,
        "elapsed_s": seconds,
        "checks": checks,
        "passed": all(checks.values()),
    }


def key_path(home: Path) -> Path:
    profile = home / ".config/local-llm-lab/server.json"
    key = home / ".local/share/basalt-local/api.key"

    if profile.exists():
        key = Path(json.loads(profile.read_text())["key_file"]).expanduser()
        if not key.is_absolute():
            raise ValueError("Use an absolute service key path")

    if not key.is_file() or key.stat().st_mode & 0o077:
        raise ValueError("Missing or insufficiently private key")

    return key


def run() -> int:
    key = key_path(Path.home()).read_text().strip()
    if not key:
        return 1

    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    connection = http.client.HTTPConnection("127.0.0.1", 18730, timeout=120)
    start = time.monotonic()

    try:
        connection.request("POST", "/v1/chat/completions", json.dumps(payload()), headers=headers)
        response = connection.getresponse()

        if response.status != 200:
            return 1

        result = evaluate(json.load(response), time.monotonic() - start)
    finally:
        connection.close()

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run())
    except (
        OSError,
        http.client.HTTPException,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        AttributeError,
    ):
        sys.exit("Check the local Basalt endpoint, its API key and response format.")
