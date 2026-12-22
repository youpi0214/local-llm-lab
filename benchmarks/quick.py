"""Check patch selection and a single structured tool call on an existing server."""

import argparse
import http.client
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.adapters import Basalt, Registry, builtin_registry
from lab.planner import CATALOG, catalog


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


key_path = Basalt.key_path


def probe(profile: dict, registry: Registry) -> dict:
    """Measure one exchange and score the tool call independently of transport."""

    start = time.monotonic()
    response = registry.complete(profile, payload())

    return evaluate(response, time.monotonic() - start)


def run() -> int:
    """Run the trusted adapter for one explicitly selected catalog entry."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="basalt/qwen4")
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    options = parser.parse_args()

    if sys.platform != "linux":
        sys.exit("Run Quick on the Linux Basalt server. Use python -m lab doctor on the client.")

    profiles = {profile["id"]: profile for profile in catalog(options.catalog)}
    result = probe(profiles[options.model], builtin_registry())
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
        sys.exit("Check the selected adapter, local service, key permissions and response format.")
