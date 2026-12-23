"""Read-only optimization advice for one lab.choose comparison.

Pure decisions only: no I/O, no service access and no execution. Advice
never invents per-model quality, never ranks by popularity, never counts
unified memory twice and never applies a change. Alternatives stay
proposals until the owner agrees to the exact goals, and experiments stay
previews until a verified installation and an approved lab.compare run
exist. Host measurements inform decisions but never appear in output.
"""

from __future__ import annotations

import math

from .recommend import OUTPUT_RESERVE_TOKENS
from .selection import BACKENDS, capacity

# Version of this advice object, independent of the release version.
ADVICE_SCHEMA = 1

# A pool with less margin than this share of its capacity counts as tight.
TIGHT_FRACTION = 0.1

# Proposal cap so the reply stays readable; the order stays deterministic.
MAX_ALTERNATIVES = 3

# Context granularity for proposed reductions, in input tokens.
CONTEXT_STEP = 1024

# These priorities motivate throughput and latency experiments.
FAST_PRIORITIES = ("balanced", "speed", "latency")

# Long-input threshold for KV precision advice, in input tokens.
KV_CONTEXT_MIN = 4096

# Strong evidence classes; anything weaker keeps a recommendation uncertain.
STRONG_EVIDENCE = ("measured", "published")

MEASURE = (
    "quality_pct on the agreed suite against the baseline gate",
    "tokens_per_second",
    "ttft_ms",
    "peak memory under load",
    "watts when a sensor exists",
)

POLICY = (
    "Read-only advice. Experiments apply only after a verified installation; "
    "preview each trial with lab.compare and require owner approval before any run."
)


def headroom(required_mib: int, available_mib: int | None) -> str:
    """Classify free margin without printing any host value."""

    if available_mib is None:
        return "unknown"
    if available_mib < required_mib:
        return "insufficient"
    if available_mib - required_mib < TIGHT_FRACTION * available_mib:
        return "tight"

    return "adequate"


def memory_plan(
    model: dict, backend: str, goals: dict, host: dict
) -> tuple[int, dict, bool | None]:
    """Return footprint, per-pool requirements and availability, and unified flag.

    Unified memory is one shared pool: the driver aperture adds nothing to
    system RAM, mirroring the comparison screening rule.
    """

    gpu = (host.get("gpus") or [{}])[0]
    unified = gpu.get("unified_memory")
    requirements, footprint = capacity(model, backend, goals)

    if unified and "vram_mib" in requirements:
        requirements["ram_mib"] = requirements.get("ram_mib", 0) + requirements["vram_mib"]

    if unified and "vram_mib" in requirements:
        # One shared pool: the GPU share is counted once and the driver
        # aperture never adds capacity beyond system RAM.
        available = host.get("ram_mib")
        aperture = gpu.get("vram_mib")
        if available is None or aperture is None:
            available = None
        elif requirements["vram_mib"] > aperture:
            available = aperture
        shared = {"required_mib": requirements["ram_mib"], "available_mib": available}
        pools = {"shared": shared}
    else:
        ram = {"required_mib": requirements.get("ram_mib"), "available_mib": host.get("ram_mib")}
        pools = {"ram": ram}
        if "vram_mib" in requirements:
            pools["vram"] = {
                "required_mib": requirements["vram_mib"],
                "available_mib": gpu.get("vram_mib"),
            }

    return footprint, pools, unified


def breakdown(model: dict, backend: str, goals: dict, host: dict) -> dict:
    """Conservative estimate: weights, KV cache and per-pool headroom."""

    tokens = (goals["context"] + OUTPUT_RESERVE_TOKENS) * goals["concurrency"]
    footprint, pools, unified = memory_plan(model, backend, goals, host)

    return {
        "base_mib": model["base_mib"],
        "kv_mib": math.ceil(tokens * model["kv_kib"] / 1024),
        "reserved_tokens": tokens,
        "footprint_mib": footprint,
        "pools": {
            name: {
                "required_mib": pool["required_mib"],
                "headroom": headroom(pool["required_mib"], pool["available_mib"]),
            }
            for name, pool in pools.items()
        },
        "unified_memory": unified,
        "note": "Conservative catalog estimate. Check available memory under load.",
    }


def _eligible(model: dict, goals: dict) -> bool:
    """Apply the workload, privacy and explicitly requested catalog filters."""

    if goals["role"] not in model["roles"]:
        return False
    if model["privacy"] != "local" and goals["privacy"] == "local":
        return False
    if model["api_usd"] > goals["budget_usd"]:
        return False
    if goals.get("backend") and goals["backend"] not in model["backends"]:
        return False
    if goals.get("engine") and goals["engine"].casefold() != model["engine"].casefold():
        return False

    return True


def _fits(model: dict, backend: str, goals: dict, host: dict) -> bool | None:
    """True when every known pool fits; None when availability is unknown."""

    if goals["context"] + OUTPUT_RESERVE_TOKENS > model["context"]:
        return False
    if goals["concurrency"] > model["concurrency"]:
        return False
    if "peak_input" in model and goals["context"] > model["peak_input"]:
        return None

    unknown = False
    for pool in memory_plan(model, backend, goals, host)[1].values():
        available = pool["available_mib"]
        if available is None:
            unknown = True
        elif available < pool["required_mib"]:
            return False

    return None if unknown else True


def _context_ceiling(model: dict, backend: str, goals: dict, host: dict) -> int:
    """Largest confirmed input context that still fits, rounded down to a step."""

    if _fits(model, backend, goals | {"context": 1}, host) is not True:
        return 0

    low, high = 1, model["context"]
    while low < high:
        middle = (low + high + 1) // 2
        if _fits(model, backend, goals | {"context": middle}, host) is True:
            low = middle
        else:
            high = middle - 1

    return low // CONTEXT_STEP * CONTEXT_STEP


def _platform_ok(backend: str, host: dict) -> bool:
    """Reject backends whose preset platform the host cannot provide.

    Custom backends carry their own os and arch rules in the profile, which
    the comparison screening re-checks when the owner agrees and reruns.
    """

    gpu = (host.get("gpus") or [{}])[0]
    for key, expected in BACKENDS.get(backend, {}).items():
        actual = gpu.get("vendor") if key == "gpu_vendor" else host.get(key)
        if isinstance(expected, list):
            if actual not in expected:
                return False
        elif type(expected) is bool:
            if actual is not expected:
                return False
        elif str(actual).casefold() != str(expected).casefold():
            return False

    return True


def _reductions(model: dict, backend: str, goals: dict, host: dict) -> list[dict]:
    """One concurrency reduction and one context reduction for one profile."""

    reduced = []

    low, high = 0, min(goals["concurrency"] - 1, model["concurrency"])
    while low < high:
        count = (low + high + 1) // 2
        if _fits(model, backend, goals | {"concurrency": count}, host) is True:
            low = count
        else:
            high = count - 1

    if low:
        reduced.append(goals | {"concurrency": low})

    ceiling = _context_ceiling(model, backend, goals, host)
    if 0 < ceiling < goals["context"]:
        reduced.append(goals | {"context": ceiling})

    return [
        {
            "profile": model["id"],
            "backend": backend,
            "context": trial["context"],
            "concurrency": trial["concurrency"],
            "footprint_mib": memory_plan(model, backend, trial, host)[0],
            "requires_agreement": True,
        }
        for trial in reduced
    ]


def alternatives(models: list[dict], goals: dict, host: dict) -> list[dict]:
    """Quantified context or concurrency reductions that still fit.

    Only confirmed fits are proposed and every entry requires owner
    agreement. Unknown availability yields no proposal, never a guess.
    """

    proposals = []
    for model in models:
        if not _eligible(model, goals):
            continue

        for backend in model["backends"]:
            if goals.get("backend") and backend != goals["backend"]:
                continue
            if not _platform_ok(backend, host):
                continue
            proposals.extend(_reductions(model, backend, goals, host))

    proposals.sort(
        key=lambda item: (
            -item["context"],
            -item["concurrency"],
            item["profile"],
            item["backend"],
        )
    )
    return proposals[:MAX_ALTERNATIVES]


def _applicable(
    model: dict, backend: str, goals: dict, host: dict, models: list[dict]
) -> list[tuple]:
    """Review the experiment variables for one candidate and this host."""

    trials = []
    engines = {item["engine"] for item in models if goals["role"] in item["roles"]}
    quants = {item["quantization"] for item in models if item["model"] == model["model"]}
    _, pools, _ = memory_plan(model, backend, goals, host)
    vram = pools.get("vram")
    margin = "unknown" if vram is None else headroom(vram["required_mib"], vram["available_mib"])
    tight = vram is not None and margin != "adequate"

    if len(engines) > 1:
        trials.append(
            (
                "engine",
                "engine_build",
                (
                    "Owner approval",
                    "A compatibility verdict for this host",
                    "The same model revision in the other engine",
                ),
                "Quality below the agreed baseline or any failed case",
            )
        )
    if len(quants) > 1:
        trials.append(
            (
                "quantization",
                "quant",
                ("Owner approval", "The quantized artifact present on this host"),
                "Quality below the agreed baseline gate",
            )
        )
    if len(model["backends"]) > 1:
        trials.append(
            (
                "offload",
                "offload",
                ("Owner approval", "Memory for every resident part of the split"),
                "Out-of-memory, sustained slowdown or a quality change",
            )
        )
    if model.get("moe"):
        trials.append(
            (
                "expert_placement",
                "expert_placement",
                (
                    "Owner approval",
                    "Engine support for MoE placement",
                    "Memory for the expert cache",
                ),
                "Quality regression, crashes or higher latency",
            )
        )
    if tight:
        trials.append(
            (
                "nvme_streaming",
                "nvme_streaming",
                (
                    "Owner approval",
                    "NVMe storage confirmed by the owner",
                    "Engine support for weight streaming",
                ),
                "Stalls, timeouts or I/O errors during streaming",
            )
        )
    if model["kv_kib"] and goals["context"] >= KV_CONTEXT_MIN:
        trials.append(
            (
                "kv_precision",
                "kv_cache",
                ("Owner approval", "Engine support for the KV cache format"),
                "Quality loss on long-context cases",
            )
        )
    if goals["priority"] in FAST_PRIORITIES:
        trials.append(
            (
                "speculation",
                "speculation",
                ("Owner approval", "A matching draft model and engine support"),
                "Quality regression or slower end-to-end speed",
            )
        )
        trials.append(
            (
                "mtp",
                "mtp",
                ("Owner approval", "Engine support for MTP draft heads"),
                "Quality regression or instability",
            )
        )
    if goals["concurrency"] > 1 or goals["role"] == "agent":
        trials.append(
            (
                "prefix_cache",
                "prefix_cache",
                (
                    "Owner approval",
                    "Engine support for prefix caching",
                    "Trusted repeated prompts only",
                ),
                "Stale or incorrect cached prefixes across sessions",
            )
        )
    trials.append(
        (
            "concurrency",
            None,
            ("Owner approval", "A separately reviewed multi-session profile"),
            "Queueing delays, memory pressure or quality loss under load",
        )
    )

    return trials


def experiments(
    model: dict, backend: str, goals: dict, host: dict, models: list[dict]
) -> list[dict]:
    """Single-variable trials for one verified installation.

    Applicability follows the workload, backend and known profile facts.
    Unknown engine support stays a prerequisite, never an assumption.
    """

    trials = []
    for variable, record, prerequisites, failure in _applicable(
        model, backend, goals, host, models
    ):
        trials.append(
            {
                "variable": variable,
                "record": record,
                "prerequisites": list(prerequisites),
                "measure": list(MEASURE),
                "failure_condition": failure,
                "rollback": "Restore the previous setting and rerun the lab.compare preview.",
            }
        )

    return trials


def _tradeoffs(shortlist: list[dict]) -> list[dict]:
    """Rank-aware differences without inventing any quality claim."""

    best = min((row["footprint_mib"] for row in shortlist), default=0)
    rows = []
    for row in shortlist:
        metrics = row["metrics"]
        quality = (
            f"{metrics['evidence']} quality_pct {metrics['quality_pct']} "
            f"on suite '{metrics['suite']}'"
            if metrics
            else "unknown; no matching measurement, none claimed"
        )
        rows.append(
            {
                "id": row["id"],
                "rank": row["rank"],
                "footprint_mib": row["footprint_mib"],
                "footprint_delta_mib": row["footprint_mib"] - best,
                "quality": quality,
                "rationale": row["rationale"],
            }
        )

    return rows


def _profile(models: list[dict], candidate_id: str) -> dict | None:
    """Find the catalog profile behind one shortlist id."""

    for model in models:
        if candidate_id.startswith(model["id"] + "/"):
            return model

    return None


def _next_step(status: str, has_alternatives: bool) -> str:
    """One concrete read-only next move for each advice status."""

    if status == "no_match":
        if has_alternatives:
            return (
                "Review the quantified alternatives with the owner or add a reviewed profile. "
                "Nothing is applied automatically."
            )
        return (
            "Memory availability is unknown or nothing fits. Confirm free memory, "
            "then review goals or add a reviewed profile."
        )
    if status == "uncertain":
        return (
            "Gather comparable measured evidence before choosing; this uncertainty stays open here."
        )

    return (
        "Verify the installation, then preview one-variable trials "
        "with lab.compare before any tuning."
    )


def advise(host: dict, models: list[dict], goals: dict, result: dict) -> dict:
    """Build read-only advice for one comparison result."""

    shortlist = result["shortlist"]
    leaders = [row for row in shortlist if row["rank"] == 1]
    uncertain: list[str] = []
    recommendation = None
    estimate = None

    if not shortlist:
        status = "no_match"
        uncertain.append("No profile fits the current goals.")
    else:
        if len(leaders) > 1:
            uncertain.append("Leaders are tied; no winner is fabricated.")

        if len(leaders) == 1:
            leader = leaders[0]
            model = _profile(models, leader["id"])
            if model is not None:
                recommendation = {
                    "id": leader["id"],
                    "model": leader["model"],
                    "quantization": leader["quantization"],
                    "engine": leader["engine"],
                    "backend": leader["backend"],
                    "footprint_mib": leader["footprint_mib"],
                    "rationale": leader["rationale"],
                    "confidence": leader["confidence"],
                }
                estimate = breakdown(model, leader["backend"], goals, host)
                if leader["confidence"] not in STRONG_EVIDENCE:
                    uncertain.append("The leader lacks strong measured evidence.")
                for name, pool in estimate["pools"].items():
                    if pool["headroom"] == "unknown":
                        uncertain.append(f"Memory headroom is unknown for the {name} pool.")

        status = "uncertain" if uncertain else "ok"

    tight = any(
        pool["headroom"] != "adequate" for pool in (estimate or {}).get("pools", {}).values()
    )
    # Changing token counts cannot fix a platform, quality or permission conflict.
    allowed = {row["id"] for row in shortlist}
    for excluded in result.get("excluded", []):
        issues = set(excluded["conflicts"] + excluded["unknown"])
        if issues and issues <= {
            "context",
            "concurrency",
            "ram_mib",
            "vram_mib",
            "long_context_memory",
        }:
            allowed.add(excluded["id"])

    eligible = [
        dict(model, backends=[b for b in model["backends"] if f"{model['id']}/{b}" in allowed])
        for model in models
        if model["status"] in ("reference", "experimental")
    ]
    options = alternatives(eligible, goals, host) if status == "no_match" or tight else []

    trials = (
        experiments(
            _profile(models, recommendation["id"]),
            recommendation["backend"],
            goals,
            host,
            models,
        )
        if recommendation is not None
        else []
    )

    return {
        "schema": ADVICE_SCHEMA,
        "status": status,
        "uncertain": uncertain,
        "recommendation": recommendation,
        "estimate": estimate,
        "tradeoffs": _tradeoffs(shortlist),
        "alternatives": options,
        "experiments": trials,
        "baseline": result.get("baseline"),
        "policy": POLICY,
        "guide": "docs/advisor.md",
        "next_step": _next_step(status, bool(options)),
    }
