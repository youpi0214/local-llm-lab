"""Screen execution profiles and compare only evidence from matching tasks."""

import math
import re
from pathlib import Path

from .planner import catalog, screen
from .ranking import PRIORITIES, rank
from .recommend import OUTPUT_RESERVE_TOKENS, ROLES

CATALOG = Path(__file__).resolve().parents[1] / "configs/selection.json"
DESKTOP = {"os": ["Linux", "Windows"], "arch": ["x86_64", "amd64", "AMD64"]}
BACKENDS = {
    "cpu": {**DESKTOP, "avx2": True},
    "cuda": {**DESKTOP, "gpu_vendor": "NVIDIA"},
    "vulkan": {**DESKTOP, "gpu_vendor": "AMD"},
    "metal": {"os": ["Darwin"], "arch": ["arm64", "aarch64"]},
    "hybrid": {},
}
LIMITS = {
    "min_quality": ("quality_pct", 1),
    "min_speed": ("tokens_per_second", 1),
    "max_latency_ms": ("ttft_ms", -1),
    "max_watts": ("watts", -1),
}


def number(value: object, minimum: float = 0) -> bool:
    """Reject booleans and non-finite values in numerical constraints."""

    return type(value) in (int, float) and minimum <= value <= 10**12 and math.isfinite(value)


def validate_profile(model: dict) -> None:
    """Validate selection metadata before expanding the supported backends."""

    for field in ("source", "license", "model", "quantization"):
        if not isinstance(model[field], str) or not model[field].strip():
            raise ValueError("Missing selection metadata")

    for field in ("base_mib", "concurrency"):
        if type(model[field]) is not int or model[field] <= 0:
            raise ValueError("Invalid memory or session limits")

    backends = model["backends"]
    if not isinstance(backends, list) or not backends or len(set(backends)) != len(backends):
        raise ValueError("Expected unique backends")

    historical = backends == ["hybrid"]
    if type(model["kv_kib"]) is not int or model["kv_kib"] < (0 if historical else 1):
        raise ValueError("Invalid cache estimate")

    if historical and (
        not model.get("peak_source")
        or type(model.get("peak_input")) is not int
        or model["peak_input"] <= 0
        or not model["requirements"].get("vram_mib")
    ):
        raise ValueError("Missing historical capacity data")

    if "hybrid" in backends and not historical:
        raise ValueError("Hybrid memory uses a separate profile")

    for backend in backends:
        if not isinstance(backend, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", backend):
            raise ValueError("Use a backend identifier")

        if backend not in BACKENDS:
            pool = model.get("memory_pool")
            rules = model["requirements"]
            if pool not in ("system", "dedicated") or not {"os", "arch"} <= rules.keys():
                raise ValueError(
                    "New backends require a memory pool, operating system and architecture"
                )
            if pool == "dedicated" and not rules.get("gpu_vendor"):
                raise ValueError("Dedicated backends need a GPU vendor")

        for key, value in BACKENDS.get(backend, {}).items():
            if model["requirements"].get(key, value) != value:
                raise ValueError("Conflicting backend requirements")

    if model["privacy"] not in ("local", "external") or not number(model["api_usd"]):
        raise ValueError("Invalid privacy or API budget metadata")

    if "moe" in model and type(model["moe"]) is not bool:
        raise ValueError("Invalid MoE flag")


def profiles(path: Path = CATALOG) -> list[dict]:
    """Load the comparison catalog without changing the deployment catalog."""

    models = catalog(path)
    for model in models:
        validate_profile(model)

    return models


def evidence(data: dict, goals: dict) -> dict:
    """Require provenance and exact workload matching for a private comparison."""

    if not data:
        return {}

    for key in ("role", "context", "concurrency"):
        if type(data[key]) is not type(goals[key]) or data[key] != goals[key]:
            raise ValueError("Evidence workload mismatch")

    rows = data["results"]
    if not isinstance(rows, dict) or not rows:
        raise ValueError("Missing evidence rows")

    for metric in rows.values():
        if metric["evidence"] not in ("measured", "published", "estimated"):
            raise ValueError("Unknown evidence class")

        for name in ("suite", "source"):
            if not isinstance(metric[name], str) or not metric[name].strip():
                raise ValueError("Missing attribution")

        if not number(metric["quality_pct"]) or metric["quality_pct"] > 100:
            raise ValueError("Invalid quality score")

        for key in ("tokens_per_second", "ttft_ms", "watts"):
            if key != "watts" or key in metric:
                if not number(metric[key]) or metric[key] <= 0:
                    raise ValueError("Expected positive measurements")

    keys = ("quality_pct", "tokens_per_second", "ttft_ms", "watts", "suite", "source", "evidence")
    return {name: {k: row[k] for k in keys if k in row} for name, row in rows.items()}


def capacity(model: dict, backend: str, goals: dict) -> tuple[dict, int]:
    """Reserve per-session KV space and separate dedicated and unified memory."""

    total = (goals["context"] + OUTPUT_RESERVE_TOKENS) * goals["concurrency"]
    footprint = model["base_mib"] + math.ceil(total * model["kv_kib"] / 1024)
    requirements = {**model["requirements"], **BACKENDS.get(backend, {})}

    if backend == "hybrid":
        return requirements, footprint + requirements["vram_mib"]

    if backend in ("cuda", "vulkan") or (
        backend not in BACKENDS and model["memory_pool"] == "dedicated"
    ):
        requirements["vram_mib"] = max(requirements.get("vram_mib", 0), footprint)
        system = 8192
    else:
        system = footprint + 4096

    requirements["ram_mib"] = max(requirements.get("ram_mib", 0), system)
    return requirements, footprint


def constraints(model: dict, goals: dict, metrics: dict | None, check: dict) -> None:
    """Keep unknown measurements separate from confirmed conflicts."""

    conflicts = check["conflicts"]
    if goals["role"] not in model["roles"]:
        conflicts.append("role")
    if goals["context"] + OUTPUT_RESERVE_TOKENS > model["context"]:
        conflicts.append("context")
    if "peak_input" in model and goals["context"] > model["peak_input"]:
        check["unknown"].append("long_context_memory")
    if goals["concurrency"] > model["concurrency"]:
        conflicts.append("concurrency")
    if model["privacy"] != "local" and goals["privacy"] == "local":
        conflicts.append("privacy")
    if model["api_usd"] > goals["budget_usd"]:
        conflicts.append("budget_usd")

    for key, (field, direction) in LIMITS.items():
        limit = goals.get(key)
        if limit is None:
            continue

        if not metrics or metrics["evidence"] == "estimated" or field not in metrics:
            check["unknown"].append(field)
        elif (metrics[field] - limit) * direction < 0:
            conflicts.append(field)

    if conflicts:
        check["status"] = "incompatible"
    elif check["unknown"]:
        check["status"] = "inspect"


def compare(
    host: dict,
    models: list[dict],
    goals: dict,
    observations: dict,
    engine_status: dict[str, str] | None = None,
    baseline: str | None = None,
) -> dict:
    """Build a transparent shortlist, with a separate list of exclusions.

    ``engine_status`` maps a casefolded engine name to the compatibility
    screening verdict for this host. When present, an engine screened
    incompatible adds a ``compatibility`` conflict and an engine without
    compatible evidence stays unknown, so no row claims compatibility that
    the catalog cannot support. ``None`` keeps the hardware-only behavior.

    ``baseline`` opts into a matched baseline gate on measured evidence.
    The named shortlist id must appear in the evidence; candidates measured
    on another suite conflict with ``baseline_suite`` and candidates below
    the baseline quality conflict with ``baseline_quality``. Rows without
    measurements stay unknown, never fabricated.
    """

    if goals["role"] not in ROLES or goals["priority"] not in PRIORITIES:
        raise ValueError("Invalid role or priority")

    for field in ("context", "concurrency"):
        if type(goals[field]) is not int or not 0 < goals[field] <= 10**9:
            raise ValueError("Expected a positive count")

    if goals["privacy"] not in ("local", "allow-external") or not number(goals["budget_usd"]):
        raise ValueError("Invalid privacy or budget")

    for field in LIMITS:
        if goals.get(field) is not None and not number(goals[field]):
            raise ValueError("Invalid constraint")
    if goals.get("min_quality") is not None and goals["min_quality"] > 100:
        raise ValueError("Quality must be a percentage")

    metrics = evidence(observations, goals)
    baseline_info = None

    if baseline is not None:
        if not metrics:
            raise ValueError("A matched baseline requires evidence rows")

        if baseline not in metrics:
            raise ValueError("Matched baseline is missing from evidence")

        reference = metrics[baseline]
        baseline_info = {
            "id": baseline,
            "suite": reference["suite"],
            "quality_pct": reference["quality_pct"],
            "gated": [],
        }

    candidates, excluded = [], []
    for model in models:
        for backend in model["backends"]:
            key = model["id"] + "/" + backend
            requirements, footprint = capacity(model, backend, goals)
            gpu = (host.get("gpus") or [{}])[0]
            if gpu.get("unified_memory") and "vram_mib" in requirements:
                # The OS and GPU compete for one pool even if a driver reports a large aperture.
                requirements["ram_mib"] = requirements.get("ram_mib", 0) + requirements["vram_mib"]

            check = screen(host, dict(model, requirements=requirements, id=key))
            if goals.get("backend") and goals["backend"] != backend:
                check["conflicts"].append("backend")

            if goals.get("engine") and goals["engine"].casefold() != model["engine"].casefold():
                check["conflicts"].append("engine")

            if engine_status is not None:
                engine = model["engine"].casefold()
                verdict = engine_status.get(
                    f"{engine}/{backend.casefold()}", engine_status.get(engine)
                )

                if verdict == "incompatible":
                    check["conflicts"].append("compatibility")
                elif verdict != "compatible":
                    check["unknown"].append("compatibility")

            if goals.get("installed_only") and not model.get("detected"):
                check["unknown"].append("engine_installation")

            row = metrics.pop(key, None)

            if baseline_info is not None and row is None:
                check["unknown"].append("baseline_quality")

            if baseline_info is not None and row is not None:
                if row["suite"] != baseline_info["suite"]:
                    check["conflicts"].append("baseline_suite")
                    baseline_info["gated"].append(key)
                elif row["quality_pct"] < baseline_info["quality_pct"]:
                    check["conflicts"].append("baseline_quality")
                    baseline_info["gated"].append(key)

            constraints(model, goals, row, check)

            if check["status"] != "candidate":
                excluded.append({k: check[k] for k in ("id", "status", "unknown", "conflicts")})
                continue

            check.update(
                origin=model.get("origin", "catalog"),
                engine_detected=model.get("detected", False),
                model=model["model"],
                quantization=model["quantization"],
                backend=backend,
                context=model["context"],
                footprint_mib=footprint,
                requirements=requirements,
                source=model["source"],
                capacity_source=model.get(
                    "peak_source", "estimated weights, overhead and KV cache"
                ),
                license=model["license"],
                metrics=row,
                privacy=model["privacy"],
                api_usd=model["api_usd"],
                confidence="hardware estimate only" if not row else row["evidence"],
            )
            candidates.append(check)

    if metrics:
        raise ValueError("Evidence references unknown profiles")

    return {
        "shortlist": rank(candidates, goals["priority"]) if candidates else [],
        "excluded": excluded,
        "baseline": baseline_info,
    }
