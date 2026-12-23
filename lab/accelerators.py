"""Portable accelerator evidence and engine compatibility screening.

Strict loaders turn owner-confirmed inventories and reviewed compatibility
catalogs into plain data. Screening is a pure decision step: it never probes
PATH, runs processes, reads devices or contacts the network. Discovery and
the manual inventory supply the evidence; this module only interprets it.

Invariants:

- Screening evaluates one device at a time, selected by index (default GPU 0).
  Memory is never summed across devices.
- Device-specific builds never become compatible without matching device
  evidence; CPU builds are judged on host fields only.
- A missing evidence value is unknown, never a match and never a conflict.
- An entry is ``compatible`` only when every declared constraint has evidence
  that matches. Unknown values keep the verdict unknown.
- ``upstream_claim`` evidence reports what the source says; it is never a
  tested build and always carries its source, revision and verified date.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

MAX_DEVICES = 16

# Constraint keys and the snapshot attribute each one reads. Device keys are
# read from the selected device; the rest come from the host snapshot.
DEVICE_FIELDS = {
    "gpu_vendor": "vendor",
    "gpu_architecture": "architecture",
    "gpu_family": "family",
    "compute_cap": "compute_cap",
    "vram_mib": "vram_mib",
    "driver_min": "driver",
    "backend": "backend",
    "backend_min": "backend_version",
    "unified_memory": "unified_memory",
}
HOST_FIELDS = {
    "os": "os",
    "arch": "arch",
    "avx2": "avx2",
    "ram_mib": "ram_mib",
    "free_disk_mib": "free_disk_mib",
}
CONSTRAINT_FIELDS = {**DEVICE_FIELDS, **HOST_FIELDS}

# Device keys that describe a specific accelerator rather than the machine.
SPECIALIZED_KEYS = ("gpu_vendor", "gpu_architecture", "gpu_family", "compute_cap")

MAINTENANCE_STATES = ("active", "maintenance", "unmaintained", "unknown")
EVIDENCE_CLASSES = ("upstream_claim", "verified", "measured")

_OS_LABELS = ("Linux", "Windows", "Darwin")
_INVENTORY_FIELDS = {
    "schema",
    "os",
    "arch",
    "avx2",
    "ram_mib",
    "free_disk_mib",
    "cpu_threads",
    "gpus",
}
_DEVICE_LABELS = {
    "vendor": (1, 120),
    "name": (1, 120),
    "architecture": (1, 80),
    "family": (1, 80),
    "compute_cap": (1, 8),
    "driver": (1, 64),
    "backend": (1, 40),
    "backend_version": (1, 64),
}
_VERSION = re.compile(r"\d+(?:\.\d+)*")
_COMPUTE_CAP = re.compile(r"\d{1,2}\.\d{1,2}")


def _text(value: object, field: str, limits: tuple[int, int]) -> str:
    """Accept bounded printable text; reject booleans, numbers and controls."""

    if not isinstance(value, str):
        raise ValueError(f"Expected text for {field}")

    text = value.strip()

    if not limits[0] <= len(text) <= limits[1] or not text.isprintable():
        raise ValueError(f"Invalid text for {field}")

    return text


def _capacity(value: object, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"Expected a non-negative integer for {field}")

    return value


def _device(record: object) -> dict:
    """Validate one manual device record; every field may be null (unknown)."""

    if not isinstance(record, dict):
        raise ValueError("Expected device objects in gpus")

    unknown = set(record) - (set(_DEVICE_LABELS) | {"vram_mib", "unified_memory"})

    if unknown:
        raise ValueError("Unknown device fields: " + ", ".join(sorted(unknown)))

    device: dict = {}

    for field, (low, high) in _DEVICE_LABELS.items():
        value = record.get(field)

        if value is None:
            device[field] = None
        elif field == "compute_cap":
            text = _text(value, field, (low, high))

            if not _COMPUTE_CAP.fullmatch(text):
                raise ValueError("compute_cap must look like a major.minor number")

            device[field] = text
        else:
            device[field] = _text(value, field, (low, high))

    if (value := record.get("vram_mib")) is not None:
        device["vram_mib"] = _capacity(value, "vram_mib")

    unified = record.get("unified_memory")

    if unified is not None and type(unified) is not bool:
        raise ValueError("Expected true, false or null for unified_memory")

    device["unified_memory"] = unified

    return device


def load_inventory(path: Path | str) -> dict:
    """Read a strict owner-confirmed accelerator inventory.

    The file is a schema-1 object. Known keys are ``schema``, ``os``, ``arch``,
    ``avx2``, ``ram_mib``, ``free_disk_mib``, ``cpu_threads`` and ``gpus``;
    anything else is rejected. Every evidence field may be null, which stays
    unknown. The result has the discovery snapshot shape so later steps are
    shared, but it carries no ``tools`` key: a manual inventory never probes.
    """

    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))

    if not isinstance(data, dict):
        raise ValueError("Inventory must be a JSON object")

    unknown = set(data) - _INVENTORY_FIELDS

    if unknown:
        raise ValueError("Unknown inventory fields: " + ", ".join(sorted(unknown)))

    if type(data.get("schema")) is not int or data["schema"] != 1:
        raise ValueError("Expected inventory schema 1")

    host: dict = {}

    for field in ("os", "arch"):
        value = data.get(field)

        if value is None:
            host[field] = None
        elif field == "os":
            if value not in _OS_LABELS:
                raise ValueError("Unknown operating system label")

            host[field] = value
        else:
            host[field] = _text(value, field, (1, 40))

    avx2 = data.get("avx2")

    if avx2 is not None and type(avx2) is not bool:
        raise ValueError("Expected true, false or null for avx2")

    host["avx2"] = avx2

    for field in ("ram_mib", "free_disk_mib", "cpu_threads"):
        value = data.get(field)
        host[field] = None if value is None else _capacity(value, field)

    gpus = data.get("gpus", [])

    if not isinstance(gpus, list) or len(gpus) > MAX_DEVICES:
        raise ValueError(f"Expected a gpus list of at most {MAX_DEVICES} devices")

    host["gpus"] = [_device(record) for record in gpus]

    return host


def _constraint_value(key: str, value: object) -> object:
    """Validate one catalog constraint against its declared type."""

    if key in ("os", "arch", "gpu_architecture", "gpu_family", "compute_cap"):
        if not isinstance(value, list) or not value:
            raise ValueError(f"Expected a non-empty list for {key}")

        choices = []

        for choice in value:
            if not isinstance(choice, str) or not choice.strip():
                raise ValueError(f"Invalid choices for {key}")

            choices.append(choice.strip())

        if key == "compute_cap" and any(not _COMPUTE_CAP.fullmatch(c) for c in choices):
            raise ValueError("compute_cap choices must look like major.minor numbers")

        return choices

    if key in ("avx2", "unified_memory"):
        if type(value) is not bool:
            raise ValueError(f"Expected a boolean for {key}")

        return value

    if key in ("vram_mib", "ram_mib", "free_disk_mib"):
        if type(value) is not int or value < 0:
            raise ValueError(f"Expected a non-negative integer for {key}")

        return value

    if key in ("driver_min", "backend_min"):
        text = _text(value, key, (1, 64))

        if not _VERSION.fullmatch(text):
            raise ValueError(f"{key} must look like a version number")

        return text

    return _text(value, key, (1, 80))


def _entry(record: object, seen: set[str]) -> dict:
    """Validate one compatibility catalog entry."""

    if not isinstance(record, dict):
        raise ValueError("Expected compatibility entry objects")

    entry_id = record.get("id")

    if not isinstance(entry_id, str) or not re.fullmatch(r"[\w.-]+", entry_id):
        raise ValueError("Entry ids must be simple names")

    if entry_id in seen:
        raise ValueError("Duplicate compatibility entry id: " + entry_id)

    seen.add(entry_id)

    engine = record.get("engine")

    if not isinstance(engine, str) or not re.fullmatch(r"[\w.-]+", engine):
        raise ValueError("Entries need an engine identifier")

    source = record.get("source")

    if not isinstance(source, str) or not re.match(r"https?://\S+", source):
        raise ValueError("Entries need an http(s) source URL")

    revision = _text(record.get("revision"), "revision", (1, 120))

    verified = record.get("verified")

    if not isinstance(verified, str):
        raise ValueError("Entries need a verified date")

    try:
        date.fromisoformat(verified)
    except ValueError:
        raise ValueError("The verified date must be ISO format (YYYY-MM-DD)") from None

    maintenance = record.get("maintenance")

    if maintenance not in MAINTENANCE_STATES:
        raise ValueError("Unknown maintenance state")

    evidence = record.get("evidence")

    if evidence not in EVIDENCE_CLASSES:
        raise ValueError("Unknown evidence class")

    constraints = record.get("constraints")

    if not isinstance(constraints, dict) or not constraints:
        raise ValueError("Entries need explicit constraints")

    unknown = set(constraints) - set(CONSTRAINT_FIELDS)

    if unknown:
        raise ValueError("Unknown constraint fields: " + ", ".join(sorted(unknown)))

    constraints = {key: _constraint_value(key, value) for key, value in constraints.items()}
    entry = {
        "id": entry_id,
        "engine": engine,
        "source": source,
        "revision": revision,
        "verified": verified,
        "maintenance": maintenance,
        "evidence": evidence,
        "constraints": constraints,
    }

    if "profile_backend" in record:
        backend = _text(record["profile_backend"], "profile_backend", (1, 40))
        if constraints.get("backend", backend) != backend:
            raise ValueError("Profile backend disagrees with the device constraint")
        entry["profile_backend"] = backend

    for field in ("label",):
        value = record.get(field)

        if value is not None:
            entry[field] = _text(value, field, (1, 120))

    for field in ("quantizations", "formats", "notes"):
        value = record.get(field, [])

        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            raise ValueError(f"Expected a list of non-empty strings for {field}")

        entry[field] = [item.strip() for item in value]

    return entry


def load_catalog(path: Path | str) -> list[dict]:
    """Read an extensible engine compatibility catalog (schema 1).

    Every entry declares an engine, a source URL, a revision, the date a
    reviewer last checked that source, a maintenance state, an evidence class
    and explicit constraints. ``quantizations``, ``formats`` and ``notes`` are
    optional; an empty list means the catalog does not declare them.
    """

    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))

    if not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1:
        raise ValueError("Expected a compatibility catalog with schema 1")

    entries = data.get("entries")

    if not isinstance(entries, list) or not entries:
        raise ValueError("Expected a non-empty entries array")

    seen: set[str] = set()

    return [_entry(record, seen) for record in entries]


def _version_parts(value: str) -> tuple[int, ...] | None:
    """Parse a dotted version into integer parts; None when unparseable."""

    if not _VERSION.fullmatch(value):
        return None

    return tuple(int(part) for part in value.split("."))


def _matches(key: str, actual: object, expected: object) -> bool:
    """Compare one piece of evidence against one declared constraint."""

    if key in ("vram_mib", "ram_mib", "free_disk_mib"):
        return type(actual) is int and actual >= expected

    if key in ("driver_min", "backend_min"):
        actual_parts = _version_parts(str(actual))
        expected_parts = _version_parts(str(expected))

        if actual_parts is None or expected_parts is None:
            return False

        return actual_parts >= expected_parts

    if isinstance(expected, list):
        return str(actual).casefold() in {item.casefold() for item in expected}

    return str(actual).casefold() == str(expected).casefold()


def _verdict(conflicts: list[str], unknown: list[str]) -> str:
    if conflicts:
        return "incompatible"

    if unknown:
        return "unknown"

    return "compatible"


def screen_entry(entry: dict, host: dict) -> dict:
    """Judge one catalog entry against one host snapshot.

    The snapshot's first device supplies every device constraint; host
    fields come from the snapshot. Missing evidence stays unknown, capacity
    rules are inclusive minimums and version rules compare dotted integers.
    The result never contains device values, only constraint names.
    """

    gpus = host.get("gpus") or []
    gpu = gpus[0] if gpus else {}
    conflicts: list[str] = []
    unknown: list[str] = []

    constraints = dict(entry["constraints"])
    if entry["engine"] == "basalt-ada" and host.get("os") == "Linux":
        constraints["avx2"] = True

    for key, expected in constraints.items():
        field = DEVICE_FIELDS.get(key, HOST_FIELDS.get(key, key))
        scope = host if key in HOST_FIELDS else gpu
        actual = scope.get(field)

        if actual is None:
            unknown.append(key)
        elif not _matches(key, actual, expected):
            conflicts.append(key)

    return {
        "id": entry["id"],
        "engine": entry["engine"],
        "label": entry.get("label"),
        "notes": entry.get("notes", []),
        "source": entry["source"],
        "revision": entry["revision"],
        "verified": entry["verified"],
        "maintenance": entry["maintenance"],
        "evidence": entry["evidence"],
        "quantizations": list(entry["quantizations"]),
        "formats": list(entry["formats"]),
        "status": _verdict(conflicts, unknown),
        "conflicts": conflicts,
        "unknown": unknown,
    }


def _specificity(entry: dict) -> int:
    """Count device-specific constraints; more means a narrower build."""

    return sum(1 for key in entry["constraints"] if key in SPECIALIZED_KEYS)


def select_device(host: dict, device_index: int) -> dict:
    """Return a host snapshot holding only the device to screen against.

    A negative index or one beyond the recorded devices is an error, so an
    explicit ``--device-index`` override can never silently fall back to GPU 0.
    A host without devices keeps its snapshot; device evidence stays unknown.
    """

    gpus = host.get("gpus") or []

    if device_index < 0:
        raise ValueError("The device index cannot be negative")

    if not gpus:
        if device_index:
            raise ValueError("This host records no devices; no index selects one")

        return host

    if device_index >= len(gpus):
        raise ValueError("The device index is beyond the recorded devices")

    return {**host, "gpus": [gpus[device_index]]}


def screen_host(host: dict, entries: list[dict], device_index: int = 0) -> dict:
    """Screen every catalog entry against one device, specialized first.

    The ``device_index`` selects which device supplies the device evidence,
    default GPU 0. Results order by declared device specificity, then id.
    Nothing about PATH detection, installation state or popularity influences
    the order. The notes repeat the evidence limits so the report cannot read
    as a compatibility guarantee.
    """

    selected = select_device(host, device_index)
    gpus = host.get("gpus") or []
    ordered = sorted(entries, key=lambda entry: (-_specificity(entry), entry["id"]))
    results = [screen_entry(entry, selected) for entry in ordered]

    by_engine: dict[str, str] = {}
    rank = {"compatible": 2, "unknown": 1, "incompatible": 0}

    by_backend: dict[str, dict[str, str]] = {}
    for entry, result in zip(ordered, results, strict=True):
        engine = result["engine"].casefold()
        backend = entry.get("profile_backend") or entry["constraints"].get("backend")
        if backend:
            builds = by_backend.setdefault(engine, {})
            key = backend.casefold()
            if key not in builds or rank[result["status"]] > rank[builds[key]]:
                builds[key] = result["status"]

        current = by_engine.get(engine)

        if current is None or rank[result["status"]] > rank[current]:
            by_engine[engine] = result["status"]

    return {
        "entries": results,
        "by_engine": by_engine,
        "by_backend": by_backend,
        "selected_device_index": device_index,
        "other_devices": [
            {
                "index": index,
                "entries": [screen_entry(entry, {**host, "gpus": [gpu]}) for entry in ordered],
            }
            for index, gpu in enumerate(gpus)
            if index != device_index
        ],
        "notes": [
            f"Ranking uses device {device_index} only; memory is never summed across devices.",
            "A unified-memory device shares one pool with system RAM; its VRAM is not extra memory.",
            "Device-specific builds stay unknown without matching device evidence.",
            "Upstream claims are not verified builds; review the exact revision first.",
            "Engines without an entry have no compatibility evidence on this host.",
            "Missing evidence keeps a verdict unknown; it is never a match.",
        ],
    }
