"""Preview or authorize a bounded comparison of already running local models."""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from .comparison import summarize
from .ranking import PRIORITIES
from .recommend import ROLES

SPEC_FIELDS = {"cases", "candidates", "repeats", "seconds", "max_tokens"}
OPTIONAL_SPEC_FIELDS = {"configurations", "baseline"}

# Reviewed configuration facts a candidate record may list. Identity fields
# describe what is compared; the rest describe how it runs.
CONFIG_TEXT_FIELDS = (
    "model_revision",
    "engine_build",
    "quant",
    "cpu",
    "ram_bandwidth",
    "ram",
    "storage",
    "gpu",
    "kv_cache",
    "offload",
    "expert_placement",
    "caching",
    "kernels",
)
CONFIG_BOOL_FIELDS = ("nvme_streaming", "speculation", "mtp", "prefix_cache")


def digest(data: dict) -> str:
    """Bind approval to normalized private inputs."""

    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def require(condition: object) -> None:
    if not condition:
        raise ValueError("Invalid comparison input")


def integer(value: int, low: int, high: int) -> int:
    require(type(value) is int and low <= value <= high)
    return value


def text(value: str, limit: int) -> str:
    require(isinstance(value, str) and value.strip() and len(value.encode()) <= limit)
    return value


def candidates(bindings: list, shortlist: list) -> list[dict]:
    """Allow only distinct zero-cost local choices and explicit loopback ports."""

    require(isinstance(bindings, list) and 2 <= len(bindings) <= 4)
    available = {row["id"]: row for row in shortlist}
    require(len(available) == len(shortlist))
    choices = []

    for item in bindings:
        require(set(item) == {"id", "port", "model"})
        require(text(item["id"], 256) in available)
        row = available[item["id"]]
        require(row["privacy"] == "local" and row["api_usd"] == 0)
        integer(item["port"], 1024, 65535)
        text(item["model"], 256)
        choices.append({**item, "footprint_mib": integer(row["footprint_mib"], 1, 10**9)})

    require(len({c["id"] for c in choices}) == len(choices))
    require(len({(c["port"], c["model"]) for c in choices}) == len(choices))
    return choices


def configurations(spec: dict, candidate_ids: set[str]) -> dict:
    """Validate optional per-candidate configuration records.

    A record lists any reviewed fact about one candidate: the exact model
    revision, engine build and quant, CPU, RAM bandwidth, RAM, storage, GPU,
    KV cache, offload, expert placement, caching, NVMe streaming,
    speculation, MTP, prefix cache and kernels. Facts stay unknown when
    omitted. Text fields are non-empty strings, feature flags are booleans,
    and unknown fields or candidate ids abort the preview.
    """

    if "configurations" not in spec:
        return {}

    records = spec["configurations"]
    require(isinstance(records, dict) and records)
    allowed = set(CONFIG_TEXT_FIELDS) | set(CONFIG_BOOL_FIELDS)

    for candidate_id, record in records.items():
        require(text(candidate_id, 256) in candidate_ids)
        require(isinstance(record, dict) and record and set(record) <= allowed)

        for field, value in record.items():
            if field in CONFIG_TEXT_FIELDS:
                text(value, 256)
            else:
                require(type(value) is bool)

    return records


def baseline(spec: dict, candidate_ids: set[str]) -> str | None:
    """Validate the optional baseline reference against the candidate ids."""

    reference = spec.get("baseline")

    if reference is None:
        return None

    require(text(reference, 256) in candidate_ids)
    return reference


def prepare(selection: dict, spec: dict) -> dict:
    """Validate workload, destination bindings and total budget before any request.

    Optional 'configurations' records and a 'baseline' reference are part of
    the spec and therefore bound into the approval fingerprint.
    """

    require(SPEC_FIELDS <= set(spec) <= SPEC_FIELDS | OPTIONAL_SPEC_FIELDS)
    goals = selection["goals"]
    require(isinstance(goals, dict))
    require(goals["role"] in ROLES and goals["priority"] in PRIORITIES)
    integer(goals["concurrency"], 1, 1)
    context = integer(goals["context"], 1, 1048576)
    require(type(selection["simulated"]) is bool)
    require(selection["synthetic_evidence"] is False or selection["simulated"])

    cases = spec["cases"]
    require(isinstance(cases, list) and 1 <= len(cases) <= 6)
    for case in cases:
        require(set(case) == {"prompt", "expected"})
        text(case["prompt"], min(context, 65536))
        text(case["expected"], 4096)

    choices = candidates(spec["candidates"], selection["shortlist"])
    ids = {choice["id"] for choice in choices}
    configurations(spec, ids)
    baseline(spec, ids)
    repeats = integer(spec["repeats"], 1, 5)
    requests = len(choices) * len(cases) * repeats
    require(requests <= 36)
    integer(spec["seconds"], 1, 600)
    tokens = integer(spec["max_tokens"], 1, 512)

    return {
        **spec,
        "protocol": 1,
        "temperature": 0,
        "max_output_tokens_total": tokens * requests,
        "candidates": choices,
        "goals": goals,
        "requests": requests,
        "synthetic": selection["simulated"],
        "suite": digest({"cases": cases, "tokens": tokens, "repeats": repeats, "protocol": 1}),
        "approval": digest({"selection": selection, "spec": spec, "protocol": 1}),
    }


def exchange(request: dict, remaining: float) -> dict:
    """Enforce a wall clock limit even when a server trickles partial bytes."""

    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).with_name("stream_probe.py"))],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            timeout=min(60, remaining),
            check=True,
        )
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except (OSError, ValueError, subprocess.CalledProcessError):
        return {"error": "worker"}


def run(plan: dict, approval: str) -> dict:
    """Interleave candidates sequentially and stop sending after an endpoint failure."""

    require(not plan["synthetic"] and approval == plan["approval"])
    start = time.monotonic()
    deadline = start + plan["seconds"]
    samples = []
    failed = set()
    choices = plan["candidates"]

    for repeat in range(plan["repeats"]):
        for index, case in enumerate(plan["cases"]):
            offset = (repeat + index) % len(choices)
            for choice in choices[offset:] + choices[:offset]:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    result = {"error": "budget"}
                elif choice["id"] in failed:
                    result = {"error": "skipped"}
                else:
                    request = {
                        **choice,
                        **case,
                        "max_tokens": plan["max_tokens"],
                        "context": plan["goals"]["context"],
                    }
                    result = exchange(request, remaining)
                    if "error" in result:
                        failed.add(choice["id"])

                samples.append({"id": choice["id"], "case": index, "repeat": repeat, **result})

    summary = summarize(plan, samples)
    settings = {k: v for k, v in plan.items() if k != "cases"}
    return {
        **summary,
        "settings": settings,
        "samples": samples,
        "elapsed_s": time.monotonic() - start,
    }


def load(path: Path) -> dict:
    require(path.is_file() and path.stat().st_size <= 2**20)
    return json.loads(path.read_text(encoding="utf-8"))


def reserve(folder: Path) -> Path:
    """Create a fresh private directory and never overwrite a previous result."""

    target = folder.resolve()
    require(not target.is_relative_to(Path(__file__).resolve().parents[1]))
    require(not any((parent / ".git").exists() for parent in target.parents))
    target.mkdir(mode=0o700)
    return target


def save(target: Path, report: dict) -> None:
    """Persist redacted measurements and reusable evidence when available."""

    for name, data in (("report", report), ("evidence", report["evidence"])):
        if data is not None:
            with (target / f"{name}.json").open("x", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2, allow_nan=False)


def build_parser() -> argparse.ArgumentParser:
    """Preview by default and require an exact approval plus a new private output path."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("selection", type=Path)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--approve")
    parser.add_argument("--out", type=Path)
    return parser


def main() -> None:
    """Check approval and reserve output before launching any worker."""

    parser = build_parser()
    args = parser.parse_args()

    try:
        plan = prepare(load(args.selection), load(args.spec))
        if args.approve is None and args.out is None:
            print(json.dumps({k: v for k, v in plan.items() if k != "cases"}, indent=2))
            return

        require(args.out is not None and args.approve == plan["approval"] and not plan["synthetic"])
        target = reserve(args.out)
        save(target, run(plan, args.approve))
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OSError,
        RecursionError,
        OverflowError,
    ):
        parser.error("Check the shortlist, workload, budgets, approval and private output path.")

    if not (args.out / "evidence.json").exists():
        parser.exit(1, "Incomplete comparison. Review report.json before retrying.\n")
    print("Comparison complete. Review report.json and evidence.json privately.")


if __name__ == "__main__":
    main()
