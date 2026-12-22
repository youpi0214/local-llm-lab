"""Render v0.6 comparison reports from a scheduler progress snapshot.

Pure standard-library rendering of the dict produced by
``Campaign.publish`` into Markdown and a private static HTML page. Only
built-in job labels, validated measurements and a fixed vocabulary reach the
output: raw reason strings, evidence paths, logs and unknown fields are never
rendered.
"""

from __future__ import annotations

import math
import re

MODES = ("quick", "standard", "comprehensive")

# Built-in labels: the reference plan from make_plan.py plus the quick probe.
# Any other progress entry is skipped instead of rendered.
PLAN_LABELS = (
    "basalt-128k-int8-dflash2",
    "basalt-128k-int8-mtp",
    "basalt-128k-nvfp4-dflash2",
    "basalt-128k-nvfp4-mtp",
    "basalt-232k-1",
    "basalt-232k-2",
    "basalt-quick",
)

TERMINAL_STATES = frozenset({"done", "failed-checks", "failed", "blocked", "oom"})

SCREEN_LABEL = re.compile(r"basalt-128k-(int8|nvfp4)-(dflash2|mtp)")
LONG_LABEL = re.compile(r"basalt-232k-([12])")
EXIT_STATUS = re.compile(r"exit (\d{1,3})")

KV_FORMATS = ("int8", "nvfp4")
DRAFTERS = ("dflash2", "mtp")
CHECK_NAMES = ("complete", "reasoning", "tool", "answer", "cold", "context", "measured")
QUICK_CHECKS = ("tool", "answer")

# Fixed outcome vocabulary: only these strings and pairs are rendered.
STATE_TEXT = {
    "pending": "pending",
    "running": "running",
    "retry": "retrying",
    "done": "done",
    "failed-checks": "failed checks",
    "failed": "failed",
    "blocked": "blocked",
    "oom": "out of memory",
}

CHIP_CLASS = {
    "done": "pass",
    "failed-checks": "fail",
    "failed": "fail",
    "blocked": "warn",
    "oom": "warn",
    "pending": "idle",
    "running": "idle",
    "retry": "idle",
}

# Built-in (state, reason) pairs produced by scheduler.py and checkpoints.py.
OUTCOMES = {
    ("pending", "awaiting verification"): "awaiting verification",
    ("pending", "invalid checkpoint"): "awaiting re-run; stored evidence failed re-verification",
    ("running", "started"): "running",
    ("retry", "transient"): "retrying after a transient engine error",
    ("done", "validated"): "completed and verified",
    ("done", "recovered receipt"): "completed from a recovered receipt",
    ("failed-checks", "validated"): "completed; quality checks failed",
    ("blocked", "insufficient or unknown memory headroom"): "blocked: not enough free memory",
    ("blocked", "invalid checkpoint"): "blocked: stored evidence failed re-verification",
    ("blocked", "unavailable prerequisites"): "blocked: a prerequisite job did not pass",
    ("blocked", "GPU or driver evidence unavailable"): "blocked: GPU or driver evidence missing",
    ("blocked", "locked weight mismatch"): "blocked: locked weight hash mismatch",
    ("blocked", "no passing screen"): "blocked: no passing screen to select from",
    ("failed", "launch failed"): "failed: process launch failed",
    ("failed", "invalid output or changed input"): "failed: output invalid or inputs changed",
    ("failed", "timeout or stall"): "failed: timed out or stalled",
    ("failed", "interrupted"): "failed: interrupted before completion",
    ("oom", "memory recovered"): "out of memory, then memory recovered",
    ("oom", "memory recovery unverified"): "out of memory; recovery not verified",
}

# Built-in reason fragments that may pair with other states.
REASON_TEXT = {
    "transient": "transient engine error",
    "timeout or stall": "timed out or stalled",
    "interrupted": "interrupted before completion",
}

SCOPE_TEXT = {
    "quick": "Scope: tool and answer checks, elapsed time and input tokens only.",
    "standard": (
        "Scope: checks, decode throughput, first-token latency, elapsed time, "
        "input tokens, attempts, sampled peak memory and configuration."
    ),
    "comprehensive": "Four configuration screens at 128K and two follow-up cases at 232K.",
}

MEASUREMENT_NOTES = (
    "Job counts reflect scheduler status. Memory peaks are sampled system-wide and can miss short spikes.",
    "No planner estimates are included.",
    "unknown marks a metric that was not measured, absent or invalid; it is never zero.",
    "Stability uses attempt counts and pass counts only; no success rate is computed.",
)


def job_info(name: str) -> dict | None:
    """Return built-in metadata for an allowlisted label, else None."""

    if not isinstance(name, str):
        return None

    if name == "basalt-quick":
        return {"group": "quick", "tier": "quick", "case": None, "kv": None, "drafter": None}

    match = SCREEN_LABEL.fullmatch(name)

    if match:
        return {
            "group": "case-0",
            "tier": "128K",
            "case": 0,
            "kv": match[1],
            "drafter": match[2],
        }

    match = LONG_LABEL.fullmatch(name)

    if match:
        case = int(match[1])
        return {
            "group": f"case-{case}",
            "tier": "232K",
            "case": case,
            "kv": None,
            "drafter": None,
        }

    return None


def measurement(result: dict, key: str, maximum: float, whole: bool = False) -> float | None:
    """Return one finite in-range measurement, or None when absent or invalid."""

    value = result.get(key)

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None

    if not 0 <= value <= maximum or not math.isfinite(value):
        return None

    if whole and value != int(value):
        return None

    return float(value)


def counted(row: dict, key: str, maximum: int) -> int | None:
    """Return one small non-negative integer from a progress row."""

    value = row.get(key)

    if type(value) is not int or not 0 <= value <= maximum:
        return None

    return value


def check_outcome(result: dict, name: str) -> str:
    """Classify one built-in check as pass, fail or unknown."""

    checks = result.get("checks")

    if not isinstance(checks, dict):
        return "unknown"

    value = checks.get(name)

    if type(value) is bool:
        return "pass" if value else "fail"

    return "unknown"


def state_of(row: dict) -> str:
    """Return the row state when it is a plain string, else unknown."""

    state = row.get("state")

    return state if isinstance(state, str) else "unknown"


def explain(row: dict) -> str:
    """Describe the outcome using only built-in wording, never the raw reason."""

    state = state_of(row)
    reason = row.get("reason")
    state_text = STATE_TEXT.get(state, "unknown state")

    if isinstance(reason, str):
        pair = OUTCOMES.get((state, reason))

        if pair:
            return pair

        if reason in REASON_TEXT:
            return f"{state_text}: {REASON_TEXT[reason]}"

        match = EXIT_STATUS.fullmatch(reason)

        if match:
            return f"{state_text}: process exited with status {match[1]}"

        if reason:
            return f"{state_text}; reason not classified"

    return state_text


def collect(progress: dict) -> tuple[list[dict], int]:
    """Keep allowlisted rows in plan order and count skipped entries."""

    jobs = []
    skipped = 0

    for name, row in progress.items():
        info = job_info(name) if isinstance(row, dict) else None

        if info is None:
            skipped += 1
            continue

        jobs.append({"name": name, "info": info, "row": row})

    return jobs, skipped


def enrich(job: dict) -> None:
    """Attach validated measurements and outcome wording to one job."""

    row = job["row"]
    result = row.get("result") if isinstance(row.get("result"), dict) else {}
    info = job["info"]

    job["text"] = explain(row)
    job["state"] = state_of(row)
    job["terminal"] = job["state"] in TERMINAL_STATES
    job["attempts"] = counted(row, "attempts", 99)
    job["checks"] = {name: check_outcome(result, name) for name in CHECK_NAMES}
    job["decode_tps"] = measurement(result, "decode_tps", 100000)
    job["first_s"] = measurement(result, "first_s", 100000)
    job["elapsed_s"] = measurement(result, "elapsed_s", 1000000)
    job["input"] = measurement(result, "input", 10000000, whole=True)
    job["ram_mib"] = measurement(result, "peak_ram_mib", 100000000, whole=True)
    job["vram_mib"] = measurement(result, "peak_vram_mib", 100000000, whole=True)

    kv = result.get("kv")
    drafter = result.get("drafter")
    case = result.get("case")

    job["kv"] = kv if kv in KV_FORMATS else info["kv"]
    job["drafter"] = drafter if drafter in DRAFTERS else info["drafter"]
    job["case"] = case if type(case) is int and case in (0, 1, 2) else info["case"]


def run_facts(jobs: list[dict]) -> dict:
    """Count outcome categories and decide whether the run is complete."""

    waiting = sum(1 for job in jobs if not job["terminal"])

    return {
        "passed": sum(1 for job in jobs if job["state"] == "done"),
        "failed": sum(1 for job in jobs if job["state"] in ("failed", "failed-checks")),
        "blocked": sum(1 for job in jobs if job["state"] == "blocked"),
        "oom": sum(1 for job in jobs if job["state"] == "oom"),
        "waiting": waiting,
        "complete": bool(jobs)
        and not waiting
        and all(job["state"] not in ("blocked", "failed") for job in jobs),
    }


def passing_in_group(jobs: list[dict], job: dict) -> list[dict]:
    """List measured passing jobs from the same workload group only."""

    return [
        other
        for other in jobs
        if other is not job
        and other["info"]["group"] == job["info"]["group"]
        and other["state"] == "done"
    ]


def fastest(jobs: list[dict], group: str) -> dict | None:
    """Pick the first passing job with the highest measured decode rate."""

    candidates = [
        job
        for job in jobs
        if job["info"]["group"] == group and job["state"] == "done" and (job["decode_tps"] or 0) > 0
    ]

    return max(candidates, key=lambda job: job["decode_tps"]) if candidates else None


def decision_lines(jobs: list[dict], facts: dict) -> list[str]:
    """Report per-group outcomes without a winner on a partial run."""

    if not jobs:
        return ["No jobs to report."]

    lines = []

    if not facts["complete"]:
        lines.append("The run is partial, so no winner is declared.")
        lines.append("Passing jobs are candidates only until every job is terminal.")

    seen = []

    for job in jobs:
        group = job["info"]["group"]

        if group in seen:
            continue

        seen.append(group)
        tier = job["info"]["tier"]
        winner = fastest(jobs, group)
        candidates = [
            other["name"]
            for other in jobs
            if other["info"]["group"] == group and other["state"] == "done"
        ]

        if not candidates:
            lines.append(f"{tier} ({group}): no measured passing configuration.")
        elif group == "quick":
            lines.append("Quick passed. Run Standard on a reserved GPU to compare configurations.")
        elif group != "case-0":
            lines.append(f"{tier} ({group}) passed on the selected configuration.")
        elif facts["complete"] and winner:
            rate = fixed(winner["decode_tps"], 2)
            lines.append(f"{tier} ({group}): winner {winner['name']} at {rate} tok/s decode.")
        elif facts["complete"]:
            lines.append(f"{tier} ({group}): passing jobs lack a measured decode rate; no winner.")
        else:
            names = ", ".join(candidates)
            lines.append(f"{tier} ({group}): passing candidates: {names}.")

    if any(job["state"] == "blocked" for job in jobs):
        lines.append("Verify local inputs and memory availability, then resume the campaign.")

    if any(job["state"] == "oom" for job in jobs):
        lines.append("Try a smaller workload or a reviewed lower-memory profile.")

    return lines


def failure_lines(jobs: list[dict]) -> list[str]:
    """Explain every non-success job with built-in wording only."""

    lines = []

    for job in jobs:
        if job["state"] == "done":
            continue

        detail = job["text"]

        if job["state"] == "failed-checks":
            failed = [name for name in CHECK_NAMES if job["checks"][name] == "fail"]

            if failed:
                detail += "; failed checks: " + ", ".join(failed)

        passing = passing_in_group(jobs, job)

        if passing:
            names = ", ".join(other["name"] for other in passing)
            detail += f"; measured passing alternatives (same workload): {names}"

        lines.append(f"{job['name']}: {detail}")

    if lines:
        return lines

    return ["No jobs to report."] if not jobs else ["No failures; every reported job passed."]


def stability_lines(jobs: list[dict], checks: tuple[str, ...]) -> list[str]:
    """Report attempts and pass counts without inventing rates."""

    lines = []

    for job in jobs:
        passed = passed_count(job, checks)
        attempts = job["attempts"]

        if attempts is None:
            lines.append(f"{job['name']}: attempts unknown; checks passed {passed}.")
        elif attempts == 1:
            lines.append(f"{job['name']}: first attempt; checks passed {passed}.")
        else:
            lines.append(f"{job['name']}: {attempts} attempts; checks passed {passed}.")

    return lines or ["No jobs to report."]


def passed_count(job: dict, checks: tuple[str, ...]) -> str:
    """Count passed checks out of the built-in checks shown for the mode."""

    if job["state"] not in ("done", "failed-checks"):
        return "unknown"

    passed = sum(1 for name in checks if job["checks"][name] == "pass")
    total = sum(1 for name in checks if job["checks"][name] != "unknown")

    return f"{passed}/{total}" if total else "unknown"


def fixed(value: float | None, digits: int) -> str:
    """Format a measurement for display, marking missing values as unknown."""

    return "unknown" if value is None else f"{value:.{digits}f}"


def whole_text(value: float | None) -> str:
    """Format a whole-number measurement, marking missing values as unknown."""

    return "unknown" if value is None else str(int(value))


def known(value: str | None) -> str:
    """Render an allowlisted vocabulary string or mark it unknown."""

    return value if value else "unknown"
