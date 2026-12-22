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


# --------------------------------------------------------------------- helpers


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
        # Missing binary, timeout, or any other spawn/exec failure -> unknown.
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


# ---------------------------------------------------------------------- Linux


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


# --------------------------------------------------------------------- NVIDIA


def _nvidia_gpus() -> list[dict]:
    """NVIDIA GPUs via ``nvidia-smi`` CSV output.

    An empty list means *not detected*, not "no NVIDIA hardware": the utility
    may be missing or the driver stack may be down. Serial numbers are
    deliberately not queried so no host identifiers leave the process.
    """
    out = _run(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.total,compute_cap",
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
        cap = row[2].strip()
        if cap in ("", "N/A", "[N/A]"):
            cap = None
        gpus.append(
            {
                "vendor": "NVIDIA",
                "name": name,
                "vram_mib": vram,
                "compute_cap": cap,
            }
        )
    return gpus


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
                dict(
                    vendor=vendor,
                    name=None,
                    compute_cap=None,
                    vram_mib=int(raw) // _MIB if raw.isdecimal() else None,
                )
            )
    return result


# --------------------------------------------------------------------- macOS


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


# ------------------------------------------------------------------- Windows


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


# ------------------------------------------------------------------- public API


def discover(tools: Sequence[str] = DEFAULT_TOOLS) -> dict:
    """Return a privacy-safe snapshot of the local machine.

    Keys: ``os``, ``arch``, ``ram_mib``, ``free_disk_mib``, ``cpu_threads``,
    ``avx2``, ``gpus``, ``tools``. ``None`` / empty values mean *unknown*,
    never confirmed absence of hardware.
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
        info["gpus"] = _drm_gpus()
    info["tools"] = _available_tools(tools)
    return info


if __name__ == "__main__":
    print(json.dumps(discover(), indent=2))
