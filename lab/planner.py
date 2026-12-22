"""Conservative compatibility screening. A match is never permission to install."""

import json
import re
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "configs/catalog.json"
RULES = {
    "os": list,
    "arch": list,
    "avx2": bool,
    "free_disk_mib": int,
    "ram_mib": int,
    "gpu_vendor": str,
    "compute_cap": list,
    "vram_mib": int,
}


def _validate_requirements(rules: dict) -> None:
    if not isinstance(rules, dict) or not rules:
        raise ValueError("Explicit hardware requirements required")

    for name, value in rules.items():
        if type(value) is not RULES.get(name) or not value:
            raise ValueError("Unknown or invalid requirement: " + name)
        if isinstance(value, list) and not all(isinstance(v, str) and v for v in value):
            raise ValueError("Invalid choices for " + name)
        if type(value) is int and value < 0:
            raise ValueError("Negative capacity")


def _validate_metadata(model: dict) -> None:
    if model["status"] not in ("reference", "experimental", "simulated", "planned"):
        raise ValueError("Unknown evidence status")
    if not isinstance(model["engine"], str) or not model["engine"]:
        raise ValueError("Missing engine")
    if type(model["context"]) is not int or model["context"] <= 0:
        raise ValueError("Invalid context")

    for field in ("roles", "review"):
        if (
            not isinstance(model[field], list)
            or not model[field]
            or not all(isinstance(v, str) and v for v in model[field])
        ):
            raise ValueError("Invalid " + field)

    _validate_samples(model.get("samples", []), model["context"])


def _validate_samples(samples: list, window: int) -> None:
    """Working-set samples are optional but must be honest numeric records."""

    if not isinstance(samples, list):
        raise ValueError("Invalid samples")

    sizes = set()

    for sample in samples:
        if not isinstance(sample, dict):
            raise ValueError("Invalid sample")

        for field in ("tokens", "ram_mib", "vram_mib"):
            if type(sample.get(field)) is not int or sample[field] <= 0:
                raise ValueError("Invalid sample measurement")

        if sample["tokens"] > window or sample["tokens"] in sizes:
            raise ValueError("Sample input size exceeds context or duplicates another sample")

        sizes.add(sample["tokens"])

        if not isinstance(sample.get("source"), str) or not sample["source"].strip():
            raise ValueError("Invalid sample source")


def catalog(path: Path | str = CATALOG) -> list[dict]:
    """Load a model catalog and reject invalid metadata or hardware rules."""

    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))

    if not isinstance(data, dict) or type(data.get("schema")) is not int:
        raise ValueError("Expected a catalog object with an integer schema")

    if data["schema"] != 1 or not isinstance(data.get("models"), list):
        raise ValueError("Expected schema 1 and a models array")

    seen = set()

    for model in data["models"]:
        key = model["id"]

        if key in seen or not re.fullmatch(r"[\w.-]+/[\w./-]+", key):
            raise ValueError("Duplicate or invalid model id")

        seen.add(key)
        _validate_metadata(model)
        _validate_requirements(model["requirements"])

    return data["models"]


def _matches(actual: str | int | bool, expected: str | int | bool | list[str]) -> bool:
    # Capacity rules use minimums. Boolean feature flags must not act like integers.
    if type(expected) is int:
        return actual >= expected
    if isinstance(expected, list):
        return actual in expected

    return str(actual).casefold() == str(expected).casefold()


def _status(evidence: str, missing: list[str], conflicts: list[str]) -> str:
    if conflicts:
        return "incompatible"
    if evidence in ("planned", "simulated"):
        return "research"
    if missing:
        return "inspect"

    return "candidate"


def screen(host: dict, model: dict) -> dict:
    """Report known conflicts separately from missing evidence for one model."""

    missing, conflicts = [], []
    # The pinned runtime selects device zero. Never add memory across GPUs.
    gpu = (host.get("gpus") or [{}])[0]

    for key, expected in model["requirements"].items():
        if key in ("gpu_vendor", "compute_cap", "vram_mib"):
            actual = gpu.get("vendor" if key == "gpu_vendor" else key)
        else:
            actual = host.get(key)

        if actual is None:
            missing.append(key)
        elif not _matches(actual, expected):
            conflicts.append(key)

    status = _status(model["status"], missing, conflicts)

    return dict(
        id=model["id"],
        engine=model["engine"],
        evidence=model["status"],
        status=status,
        unknown=missing,
        conflicts=conflicts,
        review=model["review"],
    )


def plan(host: dict, models: list[dict], profile: str, role: str = "coding") -> dict:
    """Return a role-specific plan without changing the host."""

    if profile == "client":
        return dict(
            profile=profile,
            candidates=[],
            steps=[
                "Keep inference on the server. Verify its endpoint, authentication and model list.",
                "Check client permissions and external processing preferences before any integration.",
                "Follow docs/clients.md for compatible providers.",
            ],
        )

    if profile not in ("single", "server"):
        raise ValueError("Invalid profile")

    results = [screen(host, model) for model in models if role in model["roles"]]
    steps = ["Check existing services and occupied ports. Preserve any active deployment."]

    if any(r["status"] == "candidate" for r in results):
        steps.append(
            "Review prerequisites, workload and sampling with the owner before installation."
        )
    else:
        steps.append(
            "No confirmed match. Resolve unknowns, evaluate another model or use a remote client."
        )

    if profile == "single":
        steps.append(
            "Reserve memory for the editor and OS. Prefer loopback and one generation at a time."
        )
    else:
        steps.append(
            "Test loopback before considering authenticated access from a separate client."
        )

    return dict(profile=profile, candidates=results, steps=steps)
