"""Tie an isolated process group to a pipe held open by the worker."""

import contextlib
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

INTERRUPTED = 130
TIMEOUT = 124
stop_requested = False


def request_stop(*_):
    global stop_requested
    stop_requested = True


def terminate_group(process):
    """Clean up descendants even when their direct parent has already exited."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)

        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass

        os.killpg(process.pid, signal.SIGKILL)

    process.wait()


def watch(process, folder, timeout, stall):
    started = last_activity = time.monotonic()
    files = [folder / name for name in ("progress", "output.json", "attempt.log")]
    previous = None

    while process.poll() is None:
        # No data travels over stdin. Readability signals that the worker closed it.
        if stop_requested or select.select([sys.stdin], [], [], 0.1)[0]:
            return INTERRUPTED

        now = time.monotonic()
        timestamps = tuple(
            file.stat().st_mtime_ns if file.exists() else 0 for file in files
        )

        if timestamps != previous:
            previous = timestamps
            last_activity = now

        if now - started > timeout or now - last_activity > stall:
            return TIMEOUT

    return process.returncode if process.returncode >= 0 else 128 - process.returncode


def main():
    # Keep the inherited worker lock until the entire job group has exited.
    timeout, stall = map(float, sys.argv[1:3])
    folder = Path(os.environ["JOB_DIR"])

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    with (folder / "output.json").open("xb") as output:
        process = subprocess.Popen(
            sys.argv[3:],
            stdout=output,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )

        try:
            return watch(process, folder, timeout, stall)
        finally:
            terminate_group(process)


if __name__ == "__main__":
    sys.exit(main())
