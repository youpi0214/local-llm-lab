"""Read-only readiness check for local AI deployment planning.

``doctor`` interprets a discovery snapshot (or a simulated fixture) together
with the shipped model catalog. It runs no probes of its own: no subprocesses,
no service queries, no network access and no host reads beyond the catalog.
Tool presence never implies that an application works or can connect, and
unknown values stay explicit instead of becoming confirmed absences.

``sanitized`` reduces a doctor report to a strict export allowlist for
``python -m lab doctor --export``: coarse memory bands, validated hardware
labels and only doctor-authored sentences. No arbitrary host strings and no
exact capacities leave the process.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from . import planner

KNOWN_OS = ("Linux", "Darwin", "Windows")

# Conservative hardware labels only. Anything else is an explicit unknown so
# neither the report nor an export can carry an arbitrary host string.
KNOWN_ARCH = frozenset(
    {
        "x86_64",
        "amd64",
        "aarch64",
        "arm64",
        "armv7l",
        "armv8",
        "i386",
        "i686",
        "riscv64",
        "loongarch64",
        "ppc64le",
        "s390x",
    }
)

GPU_VENDORS = {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel"}

# Report key -> binary names that satisfy it. Discovery only produces these.
EDITOR_TOOLS = {
    "opencode": ("opencode",),
    "zed": ("zed", "zeditor"),
}

FOUND = "found_on_path"
NOT_FOUND = "not_found"
UNKNOWN = "unknown"
TOOL_STATES = (FOUND, NOT_FOUND, UNKNOWN)

SERVICE_TOOL = "systemctl"
_MAX_GPUS = 16

# Coarse export bands. Exact MiB values never leave the process.
_RAM_BANDS = ((8192, "under_8_gib"), (16384, "8_to_16_gib"), (32768, "16_to_32_gib"))
_RAM_FALLBACK = "32_gib_or_more"
_VRAM_BANDS = (
    (4096, "under_4_gib"),
    (8192, "4_to_8_gib"),
    (12288, "8_to_12_gib"),
    (16384, "12_to_16_gib"),
    (24576, "16_to_24_gib"),
)
_VRAM_FALLBACK = "24_gib_or_more"
_DISK_BANDS = ((10240, "under_10_gib"), (40960, "10_to_40_gib"), (102400, "40_to_100_gib"))
_DISK_FALLBACK = "100_gib_or_more"

_PLANNER_FIELDS = frozenset(planner.RULES)
_FIT_STATUSES = ("candidate", "inspect", "incompatible", "research")
_EVIDENCE_STATUSES = ("reference", "experimental", "simulated", "planned")

_MODEL_ID = re.compile(r"[\w.-]+/[\w./-]+")
_ENGINE = re.compile(r"[\w.-]+")
_COMPUTE_CAP = re.compile(r"\d{1,2}\.\d{1,2}")

_CATALOG_UNAVAILABLE = "The model catalog could not be read; planner fit is unavailable."

_NOTE_SIMULATED = "This report describes a simulated host fixture, not this machine."
_NOTE_READ_ONLY = "Read-only local checks. No service or network requests were made."
_NOTE_TOOL_SEMANTICS = (
    "Tool states reflect PATH visibility at discovery time. They never confirm "
    "an application is installed, configured, running or able to connect."
)
_NOTE_UNKNOWN = (
    "Unknown values mean the snapshot could not establish them; they are never confirmed absences."
)
_NOTE_EVIDENCE = (
    "Some catalog entries carry simulated or planned evidence; treat their fit "
    "as research-stage, not measured."
)

_LIMITATIONS_LINUX = (
    "Service, worker and sandbox state was not probed; nothing here confirms "
    "that any service, worker or sandbox is running.",
    "A systemd or container tool on PATH only means the binary was visible at discovery time.",
    "Worker state belongs to the campaign tooling; the doctor did not inspect it.",
)
_LIMITATIONS_OTHER = (
    "The Linux systemd service and worker model does not apply on this platform.",
    "Run the Basalt installer and Bubblewrap evaluations on Linux. Use the client profile here.",
)

_STEP_PLATFORM_UNKNOWN = (
    "The platform is unknown; re-run discovery to confirm the operating system."
)
_STEP_ARCH_UNKNOWN = "The CPU architecture is unknown; re-run discovery before choosing a runtime."
_STEP_RAM_UNKNOWN = "Total RAM is unknown; re-run discovery before sizing a workload."
_STEP_DISK_UNKNOWN = "Free disk space is unknown; re-run discovery before planning downloads."
_STEP_AVX2_UNKNOWN = (
    "AVX2 support is unknown on this platform; confirm it before relying on a CPU feature gate."
)
_STEP_NO_GPU = (
    "No accelerator was detected. That is not proof one is absent; check "
    "drivers or plan a CPU-only review."
)
_STEP_TOOL_FOUND = {
    "opencode": "OpenCode was found on PATH; verify its configuration before use.",
    "zed": "Zed was found on PATH; verify its configuration before use.",
}
_STEP_TOOL_NOT_FOUND = {
    "opencode": (
        "OpenCode was not found on PATH at discovery time; verify how it is "
        "installed before relying on it."
    ),
    "zed": (
        "Zed was not found on PATH at discovery time; verify how it is "
        "installed before relying on it."
    ),
}
_STEP_TOOL_UNKNOWN = "Tool availability is unknown; re-run discovery to establish it."
_STEP_CATALOG = "The model catalog could not be read; fix it before using planner fit."
_STEP_CANDIDATE = (
    "A catalog model screens as a candidate. Review prerequisites with the "
    "owner before any installation."
)
_STEP_NO_MATCH = (
    "No confirmed model match. Resolve unknowns or conflicts, or plan with a "
    "client profile and a trusted endpoint."
)
_STEP_LINUX_SERVICE = (
    "Verify any existing service, worker or sandbox state with the dedicated "
    "tooling before making changes."
)
_STEP_SERVICE_OTHER = (
    "Service management was not probed; consult platform documentation before changing services."
)

# Every sentence the doctor may emit. The export keeps only these.
_STEP_TEXTS = frozenset(
    {
        _STEP_PLATFORM_UNKNOWN,
        _STEP_ARCH_UNKNOWN,
        _STEP_RAM_UNKNOWN,
        _STEP_DISK_UNKNOWN,
        _STEP_AVX2_UNKNOWN,
        _STEP_NO_GPU,
        _STEP_TOOL_UNKNOWN,
        _STEP_CATALOG,
        _STEP_CANDIDATE,
        _STEP_NO_MATCH,
        _STEP_LINUX_SERVICE,
        _STEP_SERVICE_OTHER,
        *_STEP_TOOL_FOUND.values(),
        *_STEP_TOOL_NOT_FOUND.values(),
    }
)
_NOTE_TEXTS = frozenset(
    {
        _NOTE_SIMULATED,
        _NOTE_READ_ONLY,
        _NOTE_TOOL_SEMANTICS,
        _NOTE_UNKNOWN,
        _NOTE_EVIDENCE,
    }
)
_LIMITATION_TEXTS = frozenset({*_LIMITATIONS_LINUX, *_LIMITATIONS_OTHER})


def _int_or_none(value: object) -> int | None:
    """Strict non-negative int. Bool, float, string and junk become unknown."""

    if type(value) is int and value >= 0:
        return value

    return None


def _bool_or_none(value: object) -> bool | None:
    if type(value) is bool:
        return value

    return None


def _os_label(value: object) -> str | None:
    return value if isinstance(value, str) and value in KNOWN_OS else None


def _arch_label(value: object) -> str | None:
    if isinstance(value, str) and value.lower() in KNOWN_ARCH:
        return value.lower()

    return None


def _gpu_vendor(value: object) -> str | None:
    if isinstance(value, str):
        return GPU_VENDORS.get(value.strip().casefold())

    return None


def _compute_cap(value: object) -> str | None:
    if isinstance(value, str) and _COMPUTE_CAP.fullmatch(value.strip()):
        return value.strip()

    return None


def _gpu_name(value: object) -> str | None:
    """Product name from nvidia-smi; bounded printable text or unknown."""

    if isinstance(value, str) and 0 < len(value) <= 120 and value.isprintable():
        return value.strip()

    return None


def _gpu_list(source: dict) -> list[dict]:
    """Validated GPU records in order; malformed entries are skipped."""

    raw = source.get("gpus")

    if not isinstance(raw, list):
        return []

    gpus: list[dict] = []

    for item in raw[:_MAX_GPUS]:
        if not isinstance(item, dict):
            item = {}

        gpus.append(
            {
                "vendor": _gpu_vendor(item.get("vendor")),
                "name": _gpu_name(item.get("name")),
                "vram_mib": _int_or_none(item.get("vram_mib")),
                "compute_cap": _compute_cap(item.get("compute_cap")),
            }
        )

    return gpus


def _view(host: dict) -> dict:
    """Normalize a host snapshot into validated fields; junk becomes unknown."""

    return {
        "os": _os_label(host.get("os")),
        "arch": _arch_label(host.get("arch")),
        "cpu_threads": _int_or_none(host.get("cpu_threads")),
        "avx2": _bool_or_none(host.get("avx2")),
        "ram_mib": _int_or_none(host.get("ram_mib")),
        "free_disk_mib": _int_or_none(host.get("free_disk_mib")),
        "gpus": _gpu_list(host),
    }


def _host_tools(host: dict) -> list[str] | None:
    """The discovered tool names, or None when the snapshot lacks them."""

    raw = host.get("tools")

    if isinstance(raw, list) and all(isinstance(item, str) for item in raw):
        return raw

    return None


def _host_tool_state(host: dict, aliases: Sequence[str]) -> str:
    tools = _host_tools(host)

    if tools is None:
        return UNKNOWN

    if any(alias in tools for alias in aliases):
        return FOUND

    return NOT_FOUND


def _service_observations(host: dict) -> dict[str, bool | None]:
    tools = _host_tools(host)

    if tools is None:
        return {
            "systemctl_on_path": None,
            "podman_on_path": None,
            "docker_on_path": None,
        }

    return {
        "systemctl_on_path": SERVICE_TOOL in tools,
        "podman_on_path": "podman" in tools,
        "docker_on_path": "docker" in tools,
    }


def _planner_fit(view: dict) -> dict:
    """Screen the normalized view against the shipped catalog.

    Reading the catalog is the only I/O the doctor performs. A broken
    catalog degrades to an explicit unavailable fit instead of hiding the
    rest of the report.
    """

    try:
        models = planner.catalog()
    except (OSError, ValueError, KeyError, TypeError):
        return {"status": "unavailable", "reason": _CATALOG_UNAVAILABLE, "models": []}

    fits: list[dict] = []

    for model in models:
        screened = planner.screen(view, model)

        fits.append(
            {
                "id": screened["id"],
                "engine": screened["engine"],
                "evidence": screened["evidence"],
                "status": screened["status"],
                "unknown": list(screened["unknown"]),
                "conflicts": list(screened["conflicts"]),
            }
        )

    return {"status": "ok", "reason": None, "models": fits}


def _steps(view: dict, tools: dict[str, str], fit: dict) -> list[str]:
    """Static next steps chosen from validated fields; no host text is used."""

    steps: list[str] = []

    if view["os"] is None:
        steps.append(_STEP_PLATFORM_UNKNOWN)

    if view["arch"] is None:
        steps.append(_STEP_ARCH_UNKNOWN)

    if view["ram_mib"] is None:
        steps.append(_STEP_RAM_UNKNOWN)

    if view["free_disk_mib"] is None:
        steps.append(_STEP_DISK_UNKNOWN)

    if view["avx2"] is None:
        steps.append(_STEP_AVX2_UNKNOWN)

    if not view["gpus"]:
        steps.append(_STEP_NO_GPU)

    for name, state in tools.items():
        if state == FOUND:
            steps.append(_STEP_TOOL_FOUND[name])
        elif state == NOT_FOUND:
            steps.append(_STEP_TOOL_NOT_FOUND[name])
        else:
            steps.append(_STEP_TOOL_UNKNOWN)

    if fit["status"] == "unavailable":
        steps.append(_STEP_CATALOG)
    elif any(entry["status"] == "candidate" for entry in fit["models"]):
        steps.append(_STEP_CANDIDATE)
    else:
        steps.append(_STEP_NO_MATCH)

    if view["os"] == "Linux":
        steps.append(_STEP_LINUX_SERVICE)
    else:
        steps.append(_STEP_SERVICE_OTHER)

    return list(dict.fromkeys(steps))


def _notes(simulated: bool, fit: dict) -> list[str]:
    notes: list[str] = []

    if simulated:
        notes.append(_NOTE_SIMULATED)

    notes.append(_NOTE_READ_ONLY)
    notes.append(_NOTE_TOOL_SEMANTICS)
    notes.append(_NOTE_UNKNOWN)

    if any(entry["evidence"] in ("simulated", "planned") for entry in fit["models"]):
        notes.append(_NOTE_EVIDENCE)

    return notes


def doctor(host: dict, simulated: bool = False) -> dict:
    """Build a read-only readiness report from a discovery snapshot.

    ``host`` is the dict produced by ``lab.discovery.discover()`` or a
    simulated fixture. Every field is validated; anything unexpected becomes
    an explicit unknown. The only I/O is reading the model catalog for
    planner fit. No probe, service query or network call happens here, and
    nothing in the report claims connectivity or that an application works.
    """

    if type(simulated) is not bool:
        raise ValueError("simulated must be a bool")

    if not isinstance(host, dict):
        raise ValueError("host must be a dict")

    view = _view(host)
    tools = {name: _host_tool_state(host, aliases) for name, aliases in EDITOR_TOOLS.items()}
    fit = _planner_fit(view)

    return {
        "simulated": simulated,
        "platform": {
            "os": view["os"],
            "arch": view["arch"],
            "cpu_threads": view["cpu_threads"],
            "avx2": view["avx2"],
        },
        "memory": {
            "ram_mib": view["ram_mib"],
            "free_disk_mib": view["free_disk_mib"],
        },
        "gpus": view["gpus"],
        "tools": tools,
        "service": {
            "observations": _service_observations(host),
            "limitations": _LIMITATIONS_LINUX if view["os"] == "Linux" else _LIMITATIONS_OTHER,
        },
        "planner_fit": fit,
        "steps": _steps(view, tools, fit),
        "notes": _notes(simulated, fit),
    }


def _section(report: dict, key: str) -> dict:
    value = report.get(key)

    return value if isinstance(value, dict) else {}


def _known_text(value: object, allowed: frozenset[str]) -> list[str]:
    """Keep only doctor-authored sentences; drop anything else."""

    if not isinstance(value, (list, tuple)):
        return []

    return [item for item in value if isinstance(item, str) and item in allowed]


def _known_field_names(value: object) -> list[str]:
    if not isinstance(value, list):
        return []

    return [item for item in value if isinstance(item, str) and item in _PLANNER_FIELDS]


def _memory_band(mib: object, bands: Sequence[tuple[int, str]], fallback: str) -> str | None:
    """Coarse band for a capacity. Unknown stays unknown (None)."""

    value = _int_or_none(mib)

    if value is None:
        return None

    for limit, label in bands:
        if value < limit:
            return label

    return fallback


def _report_tool_state(report: dict, name: str) -> str:
    tools = report.get("tools")

    if not isinstance(tools, dict):
        return UNKNOWN

    state = tools.get(name)

    return state if state in TOOL_STATES else UNKNOWN


def _sanitized_gpu(gpu: dict) -> dict:
    """Export shape: validated labels and a coarse VRAM band; no product name."""

    return {
        "vendor": gpu["vendor"],
        "compute_cap": gpu["compute_cap"],
        "vram": _memory_band(gpu["vram_mib"], _VRAM_BANDS, _VRAM_FALLBACK),
    }


def _sanitized_fit_entry(item: object) -> dict | None:
    if not isinstance(item, dict):
        return None

    model_id = item.get("id")
    engine = item.get("engine")

    if not isinstance(model_id, str) or not _MODEL_ID.fullmatch(model_id):
        return None

    if not isinstance(engine, str) or not _ENGINE.fullmatch(engine):
        return None

    evidence = item.get("evidence")
    status = item.get("status")

    return {
        "evidence": evidence if evidence in _EVIDENCE_STATUSES else None,
        "status": status if status in _FIT_STATUSES else None,
        "unknown": _known_field_names(item.get("unknown")),
        "conflicts": _known_field_names(item.get("conflicts")),
    }


def _sanitized_fit(fit: object) -> dict:
    if not isinstance(fit, dict) or fit.get("status") not in ("ok", "unavailable"):
        return {"status": "unavailable", "models": []}

    models = fit.get("models")

    if not isinstance(models, list):
        return {"status": fit["status"], "models": []}

    entries: list[dict] = []

    for item in models:
        entry = _sanitized_fit_entry(item)

        if entry is not None:
            entries.append(entry)

    return {"status": fit["status"], "models": entries}


def sanitized(report: dict) -> dict:
    """Reduce a doctor report to the strict export allowlist.

    Rules for ``python -m lab doctor --export``: only allowlisted fields,
    coarse memory bands instead of exact capacities, validated hardware
    labels, GPU product names dropped and only doctor-authored sentences.
    Review before sharing. A combination of platform and hardware bands
    can still identify an uncommon configuration.
    """

    if not isinstance(report, dict):
        raise ValueError("report must be a dict")

    platform = _section(report, "platform")
    memory = _section(report, "memory")
    service = _section(report, "service")
    observations = _section(service, "observations")

    return {
        "simulated": report.get("simulated") is True,
        "platform": {
            "os": _os_label(platform.get("os")),
            "arch": _arch_label(platform.get("arch")),
            "avx2": _bool_or_none(platform.get("avx2")),
        },
        "memory": {
            "ram": _memory_band(memory.get("ram_mib"), _RAM_BANDS, _RAM_FALLBACK),
            "free_disk": _memory_band(memory.get("free_disk_mib"), _DISK_BANDS, _DISK_FALLBACK),
        },
        "gpus": [_sanitized_gpu(gpu) for gpu in _gpu_list(report)],
        "tools": {name: _report_tool_state(report, name) for name in EDITOR_TOOLS},
        "service": {
            "observations": {
                "systemctl_on_path": _bool_or_none(observations.get("systemctl_on_path")),
                "podman_on_path": _bool_or_none(observations.get("podman_on_path")),
                "docker_on_path": _bool_or_none(observations.get("docker_on_path")),
            },
            "limitations": _known_text(service.get("limitations"), _LIMITATION_TEXTS),
        },
        "planner_fit": _sanitized_fit(report.get("planner_fit")),
        "steps": _known_text(report.get("steps"), _STEP_TEXTS),
        "notes": _known_text(report.get("notes"), _NOTE_TEXTS),
    }
