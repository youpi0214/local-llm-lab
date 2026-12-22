"""Sample whole-host memory during a guarded job without delaying its watchdog."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from audit import budget, gpu


def sample(peaks: dict) -> None:
    try:
        memory = budget()
    except (OSError, KeyError, ValueError):
        return

    used = memory["MemTotal"] - memory["MemAvailable"]
    peaks["peak_ram_mib"] = max(used, peaks.get("peak_ram_mib", 0))

    values = gpu("memory.used")
    first = values.splitlines()[0] if values else ""

    if first.isdecimal():
        peaks["peak_vram_mib"] = max(int(first), peaks.get("peak_vram_mib", 0))


@contextmanager
def measure() -> Iterator[dict]:
    peaks = {}
    stop = threading.Event()

    def watch() -> None:
        while True:
            sample(peaks)
            if stop.wait(1):
                return

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()

    try:
        yield peaks
    finally:
        stop.set()
        thread.join()
