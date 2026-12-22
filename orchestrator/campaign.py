"""Manage one durable local benchmark campaign per Linux user."""

import argparse
import json
import math
import os
import subprocess
import sys
import uuid
from pathlib import Path

from checkpoints import atomic, load, open_database, write
from make_plan import MODES, build, mode_plan
from workspace import job_index, prepare_notes

if sys.platform == "linux":
    import fcntl

    from scheduler import SERVICE, worker

HOME = Path.home() / ".local/state/ai-campaign"


def validate_plan(plan):
    names = set()

    for job in plan["jobs"]:
        name = job["name"]

        if (
            not isinstance(name, str)
            or not name
            or name in names
            or not set(job.get("needs", [])) <= names
        ):
            raise ValueError("Use unique names and list prerequisites before each job")

        if name.endswith(("-oom", "-fallback")):
            raise ValueError("Reserved job suffix")

        for field in ("args", "runtime", "fallback", "files", "needs", "artifacts"):
            if not isinstance(job.get(field, []), list) or not all(
                isinstance(x, str) for x in job.get(field, [])
            ):
                raise ValueError(field)

        if not isinstance(job["script"], str):
            raise TypeError("Expected a Python script and string arguments")
        if job.get("select") and not job.get("needs"):
            raise ValueError("Missing candidates")

        for field in ("timeout", "stall"):
            seconds = job.get(field, 600)

            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError(field)

        names.add(name)

    if not names:
        raise ValueError("Empty plan")


def initialize(folder, source, mode=None):
    plan_path = folder / "plan.json"

    if plan_path.exists():
        raise SystemExit("A campaign already exists. Resume it or archive it first.")

    if any((folder / name).exists() for name in ("jobs.db", "STATE.json", "attempts")):
        raise SystemExit(
            "Existing campaign evidence found. Restore its plan or archive the workspace first."
        )

    if mode:
        plan = mode_plan(mode)
    else:
        plan = load(Path(source)) if source else build()

    validate_plan(plan)
    plan["id"] = uuid.uuid4().hex

    prepare_notes(folder)
    atomic(folder / "JOBS.md", job_index(plan))
    write(plan_path, plan)

    write(
        folder / "STATE.json",
        {
            "campaign": plan["id"],
            "phase": "planned",
            "jobs": {},
            "next_action": "start",
        },
    )
    print(folder)


def status(folder):
    if (folder / "STATE.json").exists():
        print((folder / "STATE.json").read_text())

    for flag in ("paused", "stop"):
        if (folder / flag).exists():
            print("Control flag", flag)

    with (folder / "worker.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Worker lock held")
        else:
            print("Worker idle")

    if (folder / "jobs.db").exists():
        db = open_database(folder)

        for r in db.execute("SELECT name,substr(id,1,12),state,reason FROM jobs ORDER BY rowid"):
            print(*r)


def retry_failed(folder, prefix):
    if not prefix or len(prefix) < 8:
        raise SystemExit("Supply a failed job ID prefix")

    db = open_database(folder)

    with db:
        jobs = db.execute(
            "SELECT id FROM jobs WHERE state IN ('failed','oom') AND substr(id,1,?)=?",
            (len(prefix), prefix),
        ).fetchall()

        if len(jobs) != 1:
            raise SystemExit("Expected one failed job")

        db.execute(
            "UPDATE jobs SET state='pending',reason='manual retry' WHERE id=?",
            (jobs[0][0],),
        )

    print("Retry authorized. Run resume or worker.")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "preview",
            "prepare",
            "init",
            "worker",
            "start",
            "status",
            "pause",
            "resume",
            "stop",
            "retry-failed",
            "report",
        ],
    )
    parser.add_argument("value", nargs="?")
    parser.add_argument("--foreground", action="store_true")

    parser.add_argument("--mode", choices=MODES)
    options = parser.parse_args()

    if options.mode and (options.action not in ("init", "preview") or options.value):
        parser.error("Use --mode with preview or init without a plan file")

    if options.action == "preview" and options.value:
        parser.error("Choose a preset with --mode")

    return options


def run_exclusive(folder, options):
    with (folder / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Worker active")

        if options.action == "prepare":
            prepare_notes(folder)
            print(folder)

            return

        if options.action == "init":
            return initialize(folder, options.value, options.mode)

        return retry_failed(folder, options.value)


def main():
    os.umask(0o077)
    options = parse_args()
    if options.action == "preview" or options.mode == "skip":
        modes = [options.mode] if options.mode else MODES
        print(
            json.dumps(
                {name: {"description": MODES[name], **mode_plan(name)} for name in modes}, indent=2
            )
        )
        return

    if sys.platform != "linux":
        sys.exit(
            "Campaign execution needs Linux. Use preview here and run jobs on the Linux inference host."
        )

    folder = HOME
    folder.mkdir(parents=True, exist_ok=True)
    plan_path = folder / "plan.json"

    if options.action in ("prepare", "init", "retry-failed"):
        return run_exclusive(folder, options)

    if options.action == "status":
        return status(folder)

    if not plan_path.exists():
        raise SystemExit("Run init first")

    if options.action in ("pause", "stop"):
        flag = "paused" if options.action == "pause" else "stop"
        atomic(folder / flag, "1")

        return

    if options.action == "report":
        print((folder / "report.md").read_text())

        return

    plan = load(plan_path)
    validate_plan(plan)

    if options.action == "resume":
        for flag in ("paused", "stop"):
            (folder / flag).unlink(missing_ok=True)

    if options.action == "worker" or options.foreground:
        return worker(folder, plan)

    if any((folder / flag).exists() for flag in ("paused", "stop")):
        raise SystemExit("Use resume to clear pause or stop")

    return subprocess.call(["systemctl", "--user", "start", SERVICE])


if __name__ == "__main__":
    sys.exit(main())
