"""Replay one deterministic Basalt case on the local server."""

import argparse
import http.client
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import fixtures

# Calibrated with the pinned tokenizer. Both counts affect the exact input length.
ROWS_AND_PADDING = [(3183, 507), (5790, 488), (5787, 489)]


def payload(case):
    rows, pad = ROWS_AND_PADDING[case]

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


@dataclass
class StreamResult:
    """Accumulate partial tool arguments without retaining generated text."""

    usage: dict = field(default_factory=dict)
    name: str = ""
    arguments: str = ""
    thinking: bool = False
    first: float | None = None
    last: float | None = None
    stop: str | None = None
    done: bool = False

    def observe(self, choice, elapsed):
        delta = choice.get("delta") or {}
        self.stop = choice.get("finish_reason") or self.stop

        thought = delta.get("reasoning_content") or delta.get("reasoning") or ""
        self.thinking |= bool(thought.strip())

        if thought or delta.get("content") or delta.get("tool_calls"):
            if self.first is None:
                self.first = elapsed

            self.last = elapsed

        for call in delta.get("tool_calls", []):
            function = call.get("function", {})
            self.name += function.get("name") or ""
            self.arguments += function.get("arguments") or ""

    def evaluate(self, case):
        try:
            answer = json.loads(self.arguments)
        except ValueError:
            answer = None

        count = self.usage.get("completion_tokens", 0)
        cached = (self.usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        target = 128000 if case == 0 else 232000

        checks = {
            "complete": self.done and self.stop in ("stop", "tool_calls"),
            "reasoning": self.thinking,
            "tool": self.name == "submit_patch",
            "answer": answer == fixtures.task(case)[1],
            "cold": cached == 0,
            "context": self.usage.get("prompt_tokens") == target,
            "measured": count > 1 and self.first is not None and self.last > self.first,
        }

        # The first streamed token ends prefill and starts the decode interval.
        rate = (count - 1) / (self.last - self.first) if checks["measured"] else None

        return {
            "input": self.usage.get("prompt_tokens"),
            "cached": cached,
            "output": count,
            "first_s": self.first,
            "decode_tps": rate,
            "checks": checks,
            "passed": all(checks.values()),
        }


def score(case, stream, start):
    result = StreamResult()

    for line in stream:
        elapsed = time.monotonic() - start

        if not line.startswith(b"data:"):
            continue

        if line[5:].strip() == b"[DONE]":
            result.done = True
            break

        event = json.loads(line[5:])
        result.usage = event.get("usage") or result.usage

        for choice in event.get("choices", []):
            result.observe(choice, elapsed)

    return result.evaluate(case)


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
