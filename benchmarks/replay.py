"""Replay one deterministic Basalt case on the local server."""

import argparse
import http.client
import json
import time
from pathlib import Path

import fixtures


def payload(case):
    rows, pad = [(3183, 507), (5790, 488), (5787, 489)][case]
    return {
        "model": "qwen4",
        "messages": [
            {
                "role": "system",
                "content": "Resolve the active issue using signed records only. Submit edits using the provided function. Preserve earlier tool receipts.",
            },
            {"role": "user", "content": fixtures.body(case, rows, " z" * pad)},
        ],
        "tools": [fixtures.tool],
        "reasoning_effort": "high",
        "temperature": 0,
        "seed": fixtures.seed,
        "max_tokens": 4096,
        "stream": True,
        "stream_options": {"include_usage": True},
    }


def score(case, stream, start):
    usage = {}
    name = arguments = ""
    thinking = False
    first = last = stop = None
    done = False
    for line in stream:
        t = time.monotonic() - start
        if not line.startswith(b"data:"):
            continue
        if line[5:].strip() == b"[DONE]":
            done = True
            break
        event = json.loads(line[5:])
        usage = event.get("usage") or usage
        for choice in event.get("choices", []):
            delta = choice.get("delta") or {}
            stop = choice.get("finish_reason") or stop
            thought = delta.get("reasoning_content") or delta.get("reasoning") or ""
            thinking |= bool(thought.strip())
            if thought or delta.get("content") or delta.get("tool_calls"):
                if first is None:
                    first = t
                last = t
            for call in delta.get("tool_calls", []):
                fn = call.get("function", {})
                name += fn.get("name") or ""
                arguments += fn.get("arguments") or ""
    try:
        args = json.loads(arguments)
    except ValueError:
        args = None
    count = usage.get("completion_tokens", 0)
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    target = 128000 if case == 0 else 232000
    checks = {
        "complete": done and stop in ("stop", "tool_calls"),
        "reasoning": thinking,
        "tool": name == "submit_patch",
        "answer": args == fixtures.task(case)[1],
        "cold": cached == 0,
        "context": usage.get("prompt_tokens") == target,
        "measured": count > 1 and first is not None and last > first,
    }
    return {
        "input": usage.get("prompt_tokens"),
        "cached": cached,
        "output": count,
        "first_s": first,
        "decode_tps": (count - 1) / (last - first) if checks["measured"] else None,
        "checks": checks,
        "passed": all(checks.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=int, choices=[0, 1, 2])
    parser.add_argument("--dry-run", action="store_true")
    opts = parser.parse_args()
    body = json.dumps(payload(opts.case)).encode()
    if opts.dry_run:
        print("Synthetic request bytes", len(body))
        raise SystemExit
    key = (Path.home() / ".local/share/basalt-local/api.key").read_text().strip()
    conn = http.client.HTTPConnection("127.0.0.1", 18730, timeout=600)
    start = time.monotonic()
    conn.request(
        "POST",
        "/v1/chat/completions",
        body,
        {"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    response = conn.getresponse()
    if response.status != 200:
        raise SystemExit(f"HTTP {response.status}")
    report = score(opts.case, response, start)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] else 1)
