"""Hardware and tool discovery for local AI workloads.

Design rules:
- Python 3.12 standard library only; no network access, no filesystem writes.
- Results never contain host identifiers (paths, usernames, hostnames,
  serial numbers, IPs, or environment values).
- A missing utility means *unknown* (``None`` / empty list), never *absent*.
- Every subprocess call is bounded by ``SUBPROCESS_TIMEOUT``.
"""

from __future__ import annotations

import csv
import io
import json
import os
import platform
import re
import shutil
import subprocess
from collections.abc import Sequence

SUBPROCESS_TIMEOUT = 5.0

# Utility names probed for availability. Only names are reported, never paths.
DEFAULT_TOOLS: tuple[str, ...] = (
    "python3",
    "pip",
    "git",
    "opencode",
    "zed",
    "zeditor",
    "ollama",
    "llama-server",
    "uv",
    "tailscale",
    "podman",
    "docker",
    "node",
    "systemctl",
    "nvidia-smi",
)

_KIB = 1024
_MIB = 1024 * 1024


def _run(args: list[str]) -> str | None:
    """Run a read-only command with a bounded timeout; return stdout or None."""

    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=SUBPROCESS_TIMEOUT,
            check=False,
        )
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None

    if proc.returncode != 0 or not proc.stdout:
        return None

    return proc.stdout


def _detect_os() -> str:
    return {"Linux": "Linux", "Darwin": "Darwin", "Windows": "Windows"}.get(
        platform.system(), "Unknown"
    )


def _detect_arch() -> str:
    return (platform.machine() or "unknown").lower()


def _read_text(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _available_tools(names: Sequence[str]) -> list[str]:
    return [name for name in names if shutil.which(name)]


def _home_free_mib() -> int | None:
    """Free space in MiB on the filesystem that holds the home directory."""

    try:
        return shutil.disk_usage(os.path.expanduser("~")).free // _MIB
    except (OSError, RuntimeError, KeyError):
        return None


def _parse_meminfo_mib(text: str) -> int | None:
    """Total RAM in MiB parsed from /proc/meminfo (values are in kB)."""

    for line in text.splitlines():
        key, sep, rest = line.partition(":")

        if sep and key.strip() == "MemTotal":
            fields = rest.split()

            if fields:
                try:
                    return int(fields[0]) // _KIB
                except ValueError:
                    return None

    return None


def _parse_cpuinfo(text: str) -> tuple[int | None, bool | None]:
    """Return ``(cpu_threads, avx2)`` parsed from /proc/cpuinfo.

    ``None`` means unknown: e.g. architectures whose cpuinfo has no ``flags``
    line (ARM) must not be reported as lacking AVX2.
    """

    threads = 0
    avx2: bool | None = None

    for line in text.splitlines():
        key, sep, rest = line.partition(":")

        if not sep:
            continue

        key = key.strip().lower()

        if key == "processor":
            threads += 1
        elif key == "flags" and avx2 is None:
            avx2 = "avx2" in rest.split()

    return (threads or None), avx2


def _known_value(text: str) -> str | None:
    """Treat blank and nvidia-smi placeholders as unknown."""

    return text if text not in ("", "N/A", "[N/A]") else None


def _gpu_record(
    vendor: str,
    name: str | None,
    vram_mib: int | None,
    compute_cap: str | None,
    driver: str | None = None,
    backend: str | None = None,
    backend_version: str | None = None,
) -> dict:
    """One accelerator record with explicit unknowns; never host identifiers."""

    architecture = family = None
    if vendor == "NVIDIA":
        architecture = {"7.5": "Turing", "8.6": "Ampere", "8.9": "Ada", "12.0": "Blackwell"}.get(
            compute_cap
        )
        match = re.search(r"\bRTX (20|30|40|50)[56789]0\b", name or "", re.I)
        if match:
            family = "RTX " + match[1]
    elif vendor == "AMD":
        match = re.search(r"\bRX ([679])\d{3}(?: XTX?| GRE)?$", name or "", re.I)
        if match:
            architecture = {"6": "RDNA 2", "7": "RDNA 3", "9": "RDNA 4"}[match[1]]
            family = "RX " + match[1] + "000"
        elif re.search(r"\b8060S$", name or "", re.I):
            architecture, family = "RDNA 3.5", "8060S"
        elif re.search(r"\b780M$", name or "", re.I):
            architecture, family = "RDNA 3", "780M"

    return {
        "vendor": vendor,
        "name": name,
        "architecture": architecture,
        "family": family,
        "compute_cap": compute_cap,
        "vram_mib": vram_mib,
        "driver": driver,
        "backend": backend,
        "backend_version": backend_version,
    }


def _nvidia_gpus() -> list[dict]:
    """NVIDIA GPUs via ``nvidia-smi`` CSV output.

    An empty list means *not detected*, not "no NVIDIA hardware": the utility
    may be missing or the driver stack may be down. Serial numbers are
    deliberately not queried so no host identifiers leave the process. The
    driver version is read-only evidence; the CUDA runtime version stays
    unknown here and belongs to the manual inventory.
    """

    out = _run(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.total,compute_cap,driver_version,memory.free",
            "--format=csv,noheader,nounits",
        ]
    )

    if not out:
        return []

    gpus: list[dict] = []

    for row in csv.reader(io.StringIO(out)):
        if len(row) < 3:
            continue

        name = row[0].strip()

        try:
            vram: int | None = int(row[1].strip())
        except ValueError:
            vram = None

        if len(row) >= 5:
            free = row[4].strip()
            vram = min(int(free), vram) if free.isdecimal() and vram is not None else None

        gpus.append(
            _gpu_record(
                "NVIDIA",
                name,
                vram,
                _known_value(row[2].strip()),
                driver=_known_value(row[3].strip()) if len(row) > 3 else None,
            )
        )

    return gpus


def _rocm_series(out: str | None) -> list[str]:
    """Product series per GPU from ``rocm-smi --showproductname`` output.

    Only ``GPU[n] : Card Series:`` lines are read. Card model hex IDs and
    vendor strings are ignored, and an unparseable answer stays unknown.
    """

    if not out:
        return []

    names: dict[int, str] = {}

    for line in out.splitlines():
        match = re.match(r"^GPU\[(\d+)\]\s*:\s*Card Series:\s*(.+?)\s*$", line)

        if match and 0 < len(match[2]) <= 120:
            names[int(match[1])] = match[2]

    return [names[index] for index in sorted(names)]


def _amd_gpus() -> list[dict]:
    """AMD GPUs via ``rocm-smi`` where available.

    A working query proves the ROCm management stack is present, so records
    carry ``backend: rocm`` with an unknown version. Product names come from
    the bounded query; VRAM stays unknown because the product query does not
    report it. An empty list means unknown, never absent hardware.
    """

    names = _rocm_series(_run(["rocm-smi", "--showproductname"]))

    return [_gpu_record("AMD", name, None, None, backend="rocm") for name in names]


def _enrich_amd_names(gpus: list[dict]) -> None:
    """Fill unknown AMD product names from ``rocm-smi``.

    sysfs card order and rocm-smi GPU order are not guaranteed to align, so
    names are only filled for a single unambiguous AMD device; anything else stays unknown.
    """

    unnamed = [gpu for gpu in gpus if gpu["vendor"] == "AMD" and gpu["name"] is None]
    names = _rocm_series(_run(["rocm-smi", "--showproductname"]))

    if len(names) != 1 or len(unnamed) != 1:
        return

    for gpu, name in zip(unnamed, names, strict=True):
        gpu.update(_gpu_record("AMD", name, gpu.get("vram_mib"), None, backend="rocm"))


def _drm_gpus() -> list[dict]:
    """Probe PCI vendor codes without copying device paths or serials."""

    vendors = {"0x8086": "Intel", "0x1002": "AMD", "0x10de": "NVIDIA"}
    result = []

    for index in range(16):
        device = f"/sys/class/drm/card{index}/device/"
        vendor = vendors.get((_read_text(device + "vendor") or "").strip().lower())

        if vendor:
            raw = (_read_text(device + "mem_info_vram_total") or "").strip()
            result.append(
                _gpu_record(
                    vendor,
                    None,
                    int(raw) // _MIB if raw.isdecimal() else None,
                    None,
                )
            )

    return result


def _sysctl(args: list[str]) -> str | None:
    return _run(["sysctl", *args])


def _mac_ram_mib() -> int | None:
    out = _sysctl(["-n", "hw.memsize"])

    if not out:
        return None

    try:
        return int(out.strip()) // _MIB
    except ValueError:
        return None


def _mac_avx2() -> bool | None:
    """AVX2 from Intel leaf-7 features.

    A missing key means unknown (e.g. Apple Silicon), never False.
    """

    out = _sysctl(["-n", "machdep.cpu.leaf7_features"])

    if not out:
        return None

    return "AVX2" in out.split()


def _windows_ram_mib() -> int | None:
    """Total physical RAM via the Win32 API; None if unavailable."""

    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)

        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullTotalPhys) // _MIB
    except Exception:  # noqa: BLE001 - best effort; unknown is acceptable
        return None

    return None


def discover(tools: Sequence[str] = DEFAULT_TOOLS) -> dict:
    """Return a privacy-safe snapshot of the local machine.

    Keys: ``os``, ``arch``, ``ram_mib``, ``free_disk_mib``, ``cpu_threads``,
    ``avx2``, ``gpus``, ``tools``. ``None`` / empty values mean *unknown*,
    never confirmed absence of hardware. Each GPU record carries ``vendor``,
    ``name``, ``architecture``, ``family``, ``compute_cap``, ``vram_mib``,
    ``driver``, ``backend`` and ``backend_version``; architecture, family and
    runtime versions stay unknown unless a vendor query or the manual
    inventory establishes them.
    """

    os_name = _detect_os()
    info: dict = {
        "os": os_name,
        "arch": _detect_arch(),
        "ram_mib": None,
        "free_disk_mib": None,
        "cpu_threads": None,
        "avx2": None,
        "gpus": [],
        "tools": [],
    }

    if os_name == "Linux":
        meminfo = _read_text("/proc/meminfo")

        if meminfo is not None:
            info["ram_mib"] = _parse_meminfo_mib(meminfo)

        cpuinfo = _read_text("/proc/cpuinfo")

        if cpuinfo is not None:
            info["cpu_threads"], info["avx2"] = _parse_cpuinfo(cpuinfo)
    elif os_name == "Darwin":
        info["ram_mib"] = _mac_ram_mib()
        info["avx2"] = _mac_avx2()
    elif os_name == "Windows":
        info["ram_mib"] = _windows_ram_mib()
        # No stdlib CPUID access on Windows: report unknown, never False.

    if info["cpu_threads"] is None:
        info["cpu_threads"] = os.cpu_count()

    info["free_disk_mib"] = _home_free_mib()
    info["gpus"] = _nvidia_gpus()

    if os_name == "Linux" and not info["gpus"]:
        info["gpus"] = _drm_gpus() or _amd_gpus()
    elif os_name == "Windows" and not info["gpus"]:
        info["gpus"] = _amd_gpus()

    if any(gpu["name"] is None and gpu["vendor"] == "AMD" for gpu in info["gpus"]):
        _enrich_amd_names(info["gpus"])

    info["tools"] = _available_tools(tools)

    return info


if __name__ == "__main__":
    print(json.dumps(discover(), indent=2))
