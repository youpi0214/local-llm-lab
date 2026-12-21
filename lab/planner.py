"""Conservative compatibility screening. A match is never permission to install."""
import json
import re
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "configs/catalog.json"
RULES = {
    "os": list, "arch": list, "avx2": bool, "free_disk_mib": int,
    "ram_mib": int, "gpu_vendor": str, "compute_cap": list, "vram_mib": int,
}


def catalog(path=CATALOG):
    data = json.loads(Path(path).read_text())
    if data.get("schema") != 1 or not isinstance(data.get("models"), list):
        raise ValueError("Expected schema 1 and a models array")
    seen = set()
    for model in data["models"]:
        key = model["id"]
        if key in seen or not re.fullmatch(r"[\w.-]+/[\w./-]+", key):
            raise ValueError("Duplicate or invalid model id")
        seen.add(key)
        if model["status"] not in ("reference", "experimental", "simulated", "planned"):
            raise ValueError("Unknown evidence status")
        if not isinstance(model["engine"], str) or not model["engine"]:
            raise ValueError("Missing engine")
        if type(model["context"]) is not int or model["context"] <= 0:
            raise ValueError("Invalid context")
        for field in ("roles", "review"):
            if not isinstance(model[field], list) or not model[field] or not all(
                isinstance(v, str) and v for v in model[field]
            ):
                raise ValueError("Invalid " + field)
        rules = model["requirements"]
        if not isinstance(rules, dict) or not rules:
            raise ValueError("Explicit hardware requirements required")
        for name, value in rules.items():
            if type(value) is not RULES.get(name) or not value:
                raise ValueError("Unknown or invalid requirement: " + name)
            if isinstance(value, list) and not all(isinstance(v, str) and v for v in value):
                raise ValueError("Invalid choices for " + name)
            if type(value) is int and value < 0:
                raise ValueError("Negative capacity")
    return data["models"]


def screen(host, model):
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
            continue
        if type(expected) is int:
            match = actual >= expected
        elif isinstance(expected, list):
            match = actual in expected
        else:
            match = str(actual).casefold() == str(expected).casefold()
        if not match:
            conflicts.append(key)
    status = "incompatible" if conflicts else "inspect" if missing else "candidate"
    if model["status"] in ("planned", "simulated") and not conflicts:
        status = "research"
    return dict(id=model["id"], engine=model["engine"], evidence=model["status"],
                status=status, unknown=missing, conflicts=conflicts, review=model["review"])


def plan(host, models, profile, role="coding"):
    if profile == "client":
        return dict(profile=profile, candidates=[], steps=[
            "Keep inference on the server. Verify its endpoint, authentication and model list.",
            "Check client permissions and external processing preferences before any integration.",
            "Follow docs/clients.md for compatible providers.",
        ])
    if profile not in ("single", "server"):
        raise ValueError("Invalid profile")
    results = [screen(host, m) for m in models if role in m["roles"]]
    steps = ["Check existing services and occupied ports. Preserve any active deployment."]
    if any(r["status"] == "candidate" for r in results):
        steps.append("Review prerequisites, workload and sampling with the owner before installation.")
    else:
        steps.append("No confirmed match. Resolve unknowns, evaluate another model or use a remote client.")
    if profile == "single":
        steps.append("Reserve memory for the editor and OS. Prefer loopback and one generation at a time.")
    else:
        steps.append("Test loopback before considering authenticated access from a separate client.")
    return dict(profile=profile, candidates=results, steps=steps)
