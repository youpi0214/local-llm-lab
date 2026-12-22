"""Deterministic hardware-aware model recommendations. Read-only.

A recommendation is never permission to install. Ranking uses only screened
compatibility, signed headroom against declared requirements and optional
historical working-set samples. Unknown measurements never count as a match.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from .planner import plan

ROLES = ("coding", "chat", "agent")
PRIORITIES = ("balanced", "context", "memory")

# Tokens kept for the reply on top of the requested prompt context. The headroom
# calculation must cover output, not only the prompt.
OUTPUT_RESERVE_TOKENS = 4096

# Unknown measurements must rank last, never first.
_UNKNOWN = float("-inf")


def _positive_int(value: object, name: str) -> int:
    """Reject booleans, floats and numeric strings."""

    if type(value) is not int:
        raise ValueError(f"{name} must be an integer")

    if value <= 0:
        raise ValueError(f"{name} must be greater than zero")

    return value


def load_simulated_host(path: Path | str) -> dict:
    """Read and validate a discovery fixture without probing any devices."""

    data = json.loads(Path(path).read_text())

    if not isinstance(data, dict):
        raise ValueError("Simulation fixture must be a JSON object")

    gpus = data.get("gpus", [])

    if not isinstance(gpus, list) or any(not isinstance(gpu, dict) for gpu in gpus):
        raise ValueError("Expected a list of GPU records")

    capacities = [data.get("ram_mib"), data.get("free_disk_mib")]
    capacities.extend(gpu.get("vram_mib") for gpu in gpus)

    for value in capacities:
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("Invalid simulated capacity")

    labels = [data.get("os"), data.get("arch")]
    for gpu in gpus:
        labels.extend([gpu.get("vendor"), gpu.get("compute_cap")])

    if any(label is not None and not isinstance(label, str) for label in labels):
        raise ValueError("Expected text or null for hardware labels")

    if data.get("avx2") is not None and type(data["avx2"]) is not bool:
        raise ValueError("Expected true, false or null for AVX2")

    return data


def _gpu0(host: dict) -> dict:
    # The pinned runtime selects device zero. Never add memory across GPUs.
    gpus = host.get("gpus") or []

    return gpus[0] if gpus else {}


def _headroom(actual: int | None, required: int | None) -> int | None:
    """Signed surplus of an actual capacity over a declared minimum."""

    if actual is None or required is None:
        return None

    return actual - required


def _requirement_headroom(host: dict, model: dict) -> dict[str, int | None]:
    """Compare RAM, GPU 0 VRAM and free disk against the declared minimums."""

    requirements = model["requirements"]

    return {
        "ram": _headroom(host.get("ram_mib"), requirements.get("ram_mib")),
        "vram": _headroom(_gpu0(host).get("vram_mib"), requirements.get("vram_mib")),
        "disk": _headroom(host.get("free_disk_mib"), requirements.get("free_disk_mib")),
    }


def _compare_samples(samples: Sequence[dict], host: dict) -> dict:
    """Match historical working-set samples against total memory.

    Only samples that fit both total RAM and GPU 0 VRAM count as supported.
    The estimate stops at the largest fitting sample: no extrapolation and no
    capacity promises. Unknown totals mean unknown support.
    """

    ram_mib = host.get("ram_mib")
    vram_mib = _gpu0(host).get("vram_mib")

    comparisons = []
    largest = None

    for sample in samples:
        ram = _headroom(ram_mib, sample["ram_mib"])
        vram = _headroom(vram_mib, sample["vram_mib"])

        if any(value is not None and value < 0 for value in (ram, vram)):
            verdict = "exceeds"
        elif ram is None or vram is None:
            verdict = "unknown"
        else:
            verdict = "fits"

        if verdict == "fits" and (largest is None or sample["tokens"] > largest):
            largest = sample["tokens"]

        comparisons.append(
            {
                "tokens": sample["tokens"],
                "ram_mib": sample["ram_mib"],
                "vram_mib": sample["vram_mib"],
                "source": sample["source"],
                "verdict": verdict,
                "headroom_mib": {"ram": ram, "vram": vram},
            }
        )

    return {
        "samples": comparisons,
        "largest_supported_sampled_context_tokens": largest,
    }


def _tradeoffs(
    headroom: dict[str, int | None],
    context_window: int,
    requested_total: int,
    context_headroom: int,
    samples: Sequence[dict],
) -> list[str]:
    """Actionable notes about what the numbers mean for the owner."""

    notes: list[str] = []
    labels = {"ram": "Total RAM", "vram": "Total VRAM on GPU 0", "disk": "Free disk"}

    for field, label in labels.items():
        difference = headroom[field]

        if difference is None:
            continue

        if difference == 0:
            notes.append(f"{label} exactly meets the declared minimum.")
        elif difference < 0:
            notes.append(f"{label} is short of the declared minimum by {-difference} MiB.")
        else:
            notes.append(f"{label} exceeds the declared minimum by {difference} MiB.")

    if context_headroom >= 0:
        notes.append(
            f"A {requested_total}-token request leaves {context_headroom} tokens "
            f"unused inside the {context_window}-token window."
        )
    else:
        notes.append(
            f"The {requested_total}-token request exceeds the {context_window}-token "
            f"window by {-context_headroom} tokens."
        )

    if samples:
        peak_ram = max(sample["ram_mib"] for sample in samples)
        peak_vram = max(sample["vram_mib"] for sample in samples)
        notes.append(
            f"Historical peaks reached {peak_ram} MiB RAM and {peak_vram} MiB VRAM "
            "system-wide. Confirm free memory under load before starting."
        )

    return notes


def _unmet_goals(
    status: str,
    headroom: dict[str, int | None],
    context_headroom: int,
) -> list[str]:
    """Goals from the request that this model cannot satisfy."""

    goals: list[str] = []

    if context_headroom < 0:
        goals.append("Requested context plus output reserve does not fit the model window.")

    if status != "candidate":
        goals.append(f"Not a confirmed match: status '{status}'.")

    for key, value in headroom.items():
        if value is not None and value < 0:
            goals.append(f"Declared {key} requirement is not met.")

    return goals


def _rank_key(entry: dict, priority: str) -> tuple:
    """Deterministic ordering; ties break by model id, never by luck."""

    headroom = entry["headroom_mib"]
    known = [v for v in (headroom["ram"], headroom["vram"]) if v is not None]
    memory = min(known) if known else _UNKNOWN
    context = entry["context_headroom_tokens"]

    if priority == "context":
        return (-context, -memory, entry["id"])

    if priority == "memory":
        return (-memory, -context, entry["id"])

    return (
        entry["evidence"] != "reference",
        not entry["sample_covers_request"],
        -memory,
        -context,
        entry["id"],
    )


def _reason(screened: dict) -> str:
    """One actionable sentence explaining why a model is not recommended."""

    if screened["conflicts"]:
        return "Conflicts with declared requirements: " + ", ".join(screened["conflicts"]) + "."
    if screened["status"] == "research":
        return "Simulated or planned evidence requires further research."
    if screened["unknown"]:
        return "Missing evidence: " + ", ".join(screened["unknown"]) + "."

    return "Not a confirmed match."


def _assess(
    model: dict,
    host: dict,
    screened: dict,
    requested_total: int,
    simulated: bool,
) -> dict:
    """Build one recommendation entry from screened data and headroom math."""

    headroom = _requirement_headroom(host, model)
    context_window = model["context"]
    context_headroom = context_window - requested_total

    entry = {
        **screened,
        "simulated": simulated or model["status"] == "simulated",
        "roles": list(model["roles"]),
        "context_tokens": context_window,
        "context_headroom_tokens": context_headroom,
        "headroom_mib": headroom,
    }

    entry.update(_compare_samples(model.get("samples", []), host))

    entry["tradeoffs"] = _tradeoffs(
        headroom, context_window, requested_total, context_headroom, entry["samples"]
    )
    entry["unmet_goals"] = _unmet_goals(screened["status"], headroom, context_headroom)

    requested_input = requested_total - OUTPUT_RESERVE_TOKENS
    entry["sample_covers_request"] = False
    entry["comparison_input_tokens"] = None
    entry["estimated_system_peak_mib"] = None

    if screened["status"] != "candidate":
        entry["reason"] = _reason(screened)
        entry["largest_supported_sampled_context_tokens"] = None
        return entry

    if context_headroom < 0:
        entry["status"] = "incompatible"
        entry["reason"] = "Reduce the input or select a model with a larger context window."
        return entry

    if not entry["samples"]:
        entry["tradeoffs"].append(
            "Only declared requirements are available. Measure memory before deployment."
        )
        return entry

    covering = [sample for sample in entry["samples"] if sample["tokens"] >= requested_input]
    comparison = min(covering, key=lambda sample: sample["tokens"], default=None)

    if comparison:
        entry["comparison_input_tokens"] = comparison["tokens"]
        entry["estimated_system_peak_mib"] = {
            "ram": comparison["ram_mib"],
            "vram": comparison["vram_mib"],
        }
        entry["sample_covers_request"] = comparison["verdict"] == "fits"

    if not entry["sample_covers_request"]:
        entry["status"] = "inspect"
        reason = "Check memory before trying this input size."
        smaller = [
            s["tokens"]
            for s in entry["samples"]
            if s["verdict"] == "fits" and s["tokens"] < requested_input
        ]

        if smaller:
            reason = f"Try {max(smaller)} input tokens and verify the workload locally."

        entry["reason"] = reason
        entry["unmet_goals"].append("No covering sample was verified against both memory totals.")

    return entry


def recommend(
    host: dict,
    models: list[dict],
    profile: str,
    role: str = "coding",
    context: int = 16384,
    priority: str = "balanced",
    simulated: bool = False,
) -> dict:
    """Rank role matches for the profile without changing anything.

    Reuses ``plan`` (and therefore ``screen``) for compatibility, GPU 0 only,
    missing-versus-conflict semantics and the client no-local-inference path.
    Only confirmed candidates are ranked; everything else is listed with a
    reason. The result never contains host identifiers.
    """

    if profile not in ("single", "server", "client"):
        raise ValueError("Invalid profile")
    if role not in ROLES:
        raise ValueError("Invalid role")
    if priority not in PRIORITIES:
        raise ValueError("Invalid priority")

    requested = _positive_int(context, "context")
    requested_total = requested + OUTPUT_RESERVE_TOKENS

    base = plan(host, models, profile, role)

    if profile == "client":
        return {
            "contains_simulated_results": False,
            "simulated": simulated,
            "profile": profile,
            "role": role,
            "priority": priority,
            "context_tokens_requested": requested,
            "output_reserve_tokens": OUTPUT_RESERVE_TOKENS,
            "recommendations": [],
            "not_recommended": [],
            "unmet_goals": [
                "The client profile keeps inference on the server. No local model is needed."
            ],
            "notes": ["Follow the client steps below to verify the remote endpoint."],
            "steps": base["steps"],
        }

    by_id = {model["id"]: model for model in models}
    entries = [
        _assess(by_id[item["id"]], host, item, requested_total, simulated)
        for item in base["candidates"]
    ]

    recommended = [entry for entry in entries if entry["status"] == "candidate"]
    others = [entry for entry in entries if entry["status"] != "candidate"]
    recommended.sort(key=lambda entry: _rank_key(entry, priority))

    unmet: list[str] = []

    if not recommended:
        base["steps"] = [
            "Preserve the existing deployment. Review conflicts and unknowns.",
            "Try a reviewed alternative catalog or use the client profile with a trusted endpoint.",
        ]
        unmet.append(f"No confirmed match for role '{role}' on profile '{profile}'.")

    windows = [model["context"] for model in models if role in model["roles"]]

    if windows and max(windows) < requested_total:
        unmet.append(
            f"The requested context ({context} tokens) plus a "
            f"{OUTPUT_RESERVE_TOKENS}-token output reserve exceeds every {role} "
            f"window in the catalog (maximum {max(windows)} tokens)."
        )

    notes = [
        {
            "context": "Prefer the largest remaining context window, then memory headroom.",
            "memory": "Prefer the largest minimum memory surplus, then context headroom.",
            "balanced": "Prefer reference evidence, then sample coverage, memory and context headroom.",
        }[priority],
        "Break ties by model ID. Actual free memory can be lower than total capacity.",
    ]

    if simulated:
        notes.insert(0, "This report uses a simulation fixture.")

    if any(item["simulated"] for item in entries) and not simulated:
        notes.append("Entries marked simulated describe hypothetical models.")

    if any(item["samples"] for item in entries):
        notes.append(
            "Working-set samples are historical system-wide peaks, not minimums, "
            "free-memory figures or capacity promises."
        )

    return {
        "simulated": simulated,
        "contains_simulated_results": any(item["simulated"] for item in entries),
        "profile": profile,
        "role": role,
        "priority": priority,
        "context_tokens_requested": requested,
        "output_reserve_tokens": OUTPUT_RESERVE_TOKENS,
        "recommendations": recommended,
        "not_recommended": others,
        "unmet_goals": unmet,
        "notes": notes,
        "steps": base["steps"],
    }
