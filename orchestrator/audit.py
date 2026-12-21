"""Local-only snapshots. Exclude node names, addresses and serial numbers."""

import hashlib
import json
import platform
import shutil
import subprocess
import time
from pathlib import Path


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def filehash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def gpu(fields):
    try:
        return (
            subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=" + fields,
                    "--format=csv,noheader,nounits",
                ],
                stderr=subprocess.DEVNULL,
                timeout=6,
                text=True,
            ).strip()
            or None
        )
    except (OSError, subprocess.SubprocessError):
        return None


def budget():
    """Read current headroom in MiB separately from stable hardware identity."""
    memory = {}

    for line in Path("/proc/meminfo").read_text().splitlines():
        field, value = line.split(":", 1)
        if field in ("MemTotal", "MemAvailable"):
            memory[field] = int(value.split()[0]) // 1024

    readings = gpu("memory.free")
    first_gpu = readings.splitlines()[0] if readings else ""
    memory["gpu_free_mib"] = int(first_gpu) if first_gpu.isdigit() else None

    return memory


def cpu_profile():
    first_cpu = Path("/proc/cpuinfo").read_text().split("\n\n")[0]
    fields = {}

    for line in first_cpu.splitlines():
        field, _, value = line.partition(":")
        if field.strip() in ("model name", "cpu cores", "siblings", "flags"):
            fields[field.strip()] = value.strip()

    return fields


def snapshot(folder):
    memory = budget()

    hardware = {
        "schema": 1,
        "arch": platform.machine(),
        "cpu": cpu_profile(),
        "ram_mib": memory["MemTotal"],
        "gpu": gpu(
            "name,memory.total,compute_cap,pcie.link.gen.max,pcie.link.width.max"
        ),
    }

    environment = {
        "kernel": platform.release(),
        "python": platform.python_version(),
        "driver_power": gpu("driver_version,power.limit"),
    }

    return {
        "time": time.time(),
        "hardware": hardware,
        "environment": environment,
        "hardware_sha": digest(hardware),
        "environment_sha": digest(environment),
        "budget": memory,
        "disk_free": shutil.disk_usage(folder).free,
    }
