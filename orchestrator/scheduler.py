"""Schedule dependency-ordered work and reuse only verified checkpoints."""

from __future__ import annotations

import fcntl
import math
import os
import signal
import subprocess
import sys
import time
import uuid
from contextlib import nullcontext
from pathlib import Path
from typing import TextIO

from audit import budget, digest, filehash, snapshot
from checkpoints import (
    atomic,
    begin_attempt,
    finish_attempt,
    latest_attempt,
    open_database,
    read_verified_result,
    reconcile,
    seal_result,
    write,
)
from comparison import render
from outcomes import MODES
from sampling import measure

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SERVICE = "ai-campaign.service"
STOP = False
MAX_ATTEMPTS = 2
DEFAULT_TIMEOUT_SECONDS = 1800
MINIMUM_PILOT_TIMEOUT_SECONDS = 300
PILOT_SCALE = 10
STARTUP_ALLOWANCE_SECONDS = 60
RAM_TOLERANCE_MIB = 512
VRAM_TOLERANCE_MIB = 256
RECOVERY_POLLS = 16
TRANSIENT_FAILURES = {75: "transient", 124: "timeout or stall", 130: "interrupted"}


def cancel(*_: object) -> None:
    """Request a cooperative stop from the signal handler."""

    global STOP
    STOP = True


def path(filename: str) -> Path:
    """Resolve inputs against the checkout."""

    return ROOT / Path(filename).expanduser()


def hashes(job: dict, cache: dict) -> dict:
    """Hash job inputs and verify pinned weights."""

    inputs = {}

    # Hash large weights once per worker unless their file metadata changes.
    for filename in [job["script"], *job.get("files", []), *job.get("weights", {})]:
        source = path(filename)
        stat = source.stat()
        signature = (
            str(source),
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
            stat.st_ctime_ns,
        )

        if signature not in cache:
            cache[signature] = filehash(source)

        inputs[filename] = cache[signature]

    for filename, expected in job.get("weights", {}).items():
        if inputs[filename] != expected:
            raise ValueError("locked weight mismatch")

    return inputs


def ready(memory: dict, job: dict) -> bool:
    """Check host and device memory before launch."""

    return memory["MemAvailable"] >= job.get("ram_mib", 0) and (
        memory["gpu_free_mib"] or 0
    ) >= job.get("vram_mib", 0)


def recovered(before: dict) -> bool:
    """Wait for memory usage to return within tolerance."""

    for _ in range(RECOVERY_POLLS):
        now = budget()

        if (
            now["MemAvailable"] >= before["MemAvailable"] - RAM_TOLERANCE_MIB
            and (now["gpu_free_mib"] or 0) >= (before["gpu_free_mib"] or 0) - VRAM_TOLERANCE_MIB
        ):
            return True

        if STOP:
            break

        time.sleep(1)

    return False


def attempt_timeout(job: dict) -> int:
    """Use a pilot estimate when available, without exceeding the job limit."""

    limit = job.get("timeout", DEFAULT_TIMEOUT_SECONDS)
    pilot = job.get("pilot_seconds")

    if not pilot:
        return limit

    estimate = math.ceil(pilot * PILOT_SCALE + STARTUP_ALLOWANCE_SECONDS)

    return min(limit, max(MINIMUM_PILOT_TIMEOUT_SECONDS, estimate))


def fastest_screen(parents: dict) -> str:
    """Prefer the first passing screen in plan order when measured rates tie."""

    rates = {}

    for name, result in parents.items():
        if result["state"] != "done":
            continue

        rate = result["result"].get("decode_tps") or 0

        if rate > 0:
            rates[name] = rate

    if not rates:
        raise ValueError("no passing screen")

    return max(rates, key=rates.__getitem__)


class Campaign:
    """Run jobs serially and maintain durable progress and evidence."""

    def __init__(self, folder: Path, lock: TextIO, plan: dict) -> None:
        self.folder, self.lock, self.plan = folder, lock, plan
        self.mode = plan.get("benchmark_mode")
        self.db = open_database(folder)
        self.rows = {}
        self.cache = {}

        self.audit = snapshot(folder)
        self.inventory_path = "inventory-" + uuid.uuid4().hex + ".json"
        write(folder / self.inventory_path, self.audit)

        reconcile(self.db, folder)

    def publish(self, phase: str) -> None:
        """Write the current state and human-readable report."""

        progress = {
            job["name"]: self.rows.get(
                job["name"], {"state": "pending", "reason": "awaiting verification"}
            )
            for job in self.plan["jobs"]
        }
        progress.update(self.rows)

        state = {
            "campaign": self.plan["id"],
            "service": SERVICE,
            "phase": phase,
            "inventory": self.inventory_path,
            "jobs": progress,
            "last_verified": next(
                (k for k, v in reversed(self.rows.items()) if v["state"] == "done"),
                None,
            ),
            "next_action": "none"
            if phase == "complete"
            else "Inspect blockers and resume verified work",
            "updated": time.time(),
        }
        write(self.folder / "STATE.json", state)
        self.write_report(phase, progress)

        if self.mode in MODES:
            markdown, html = render(
                self.mode, progress, simulated=self.plan.get("simulated", False)
            )
            atomic(self.folder / "comparison.md", markdown)
            atomic(self.folder / "comparison.html", html)

    def write_report(self, phase: str, progress: dict) -> None:
        """Render the progress table with evidence paths."""

        lines = [
            ("# SIMULATED campaign " if self.plan.get("simulated") else "# Campaign ")
            + self.plan["id"],
            "",
            phase,
            "",
            "| Job | State | Reason | Decode tok/s | Evidence |",
            "|---|---|---|---:|---|",
        ]

        for name, row in progress.items():
            evidence = row.get("evidence", "")
            rate = row.get("result", {}).get("decode_tps")
            display = f"{rate:.2f}" if rate else ""
            lines.append(f"| {name} | {row['state']} | {row['reason']} | {display} | {evidence} |")

        atomic(self.folder / "report.md", "\n".join(lines) + "\n")

    def held(self) -> bool:
        """Check both pause and stop requests."""

        return STOP or (self.folder / "paused").exists() or (self.folder / "stop").exists()

    def launch(self, job: dict, attempt: Path, timeout: int) -> int:
        """Run the job under the guard while holding the worker lock."""

        env = dict(os.environ, JOB_DIR=str(attempt), PYTHONDONTWRITEBYTECODE="1")
        argv = [
            sys.executable,
            str(HERE / "guard.py"),
            str(timeout),
            str(job.get("stall", min(timeout, 600))),
            sys.executable,
            "-u",
            str(path(job["script"])),
            *job.get("args", []),
            *job.get("runtime", []),
        ]

        with (
            (attempt / "attempt.log").open("wb") as log,
            subprocess.Popen(
                argv,
                cwd=ROOT,
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=log,
                env=env,
                pass_fds=(self.lock.fileno(),),
            ) as guard,
        ):
            while guard.poll() is None:
                if STOP or (self.folder / "stop").exists():
                    guard.stdin.close()
                    break

                time.sleep(0.15)

            return guard.wait()

    def identity(self, job: dict, parents: dict) -> dict:
        """Collect inputs that invalidate an earlier checkpoint."""

        if job.get("vram_mib") and (
            not self.audit["hardware"]["gpu"] or not self.audit["environment"]["driver_power"]
        ):
            raise ValueError("GPU or driver evidence unavailable")

        inputs = hashes(job, self.cache)
        identity = {
            "job": job,
            "inputs": inputs,
            "parents": parents,
            "python": sys.version,
            "campaign": self.plan["id"],
            "protocol": 1,
        }

        if job.get("hardware", True):
            identity.update(hw=self.audit["hardware_sha"], env=self.audit["environment_sha"])

        return identity

    def job(self, job: dict, parents: dict) -> dict:
        """Recheck durable state after every attempt, including automatic retries."""

        identity = self.identity(job, parents)
        key = digest(identity)

        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO jobs VALUES(?,?,'pending','new',NULL,NULL)",
                (key, job["name"]),
            )

        while True:
            row = self.current_row(job, key)
            self.rows[job["name"]] = row

            if row["state"] not in ("pending", "retry") or self.held():
                return row

            memory = budget()

            if not ready(memory, job):
                row.update(state="blocked", reason="insufficient or unknown memory headroom")

                return row

            if self.held():
                return row

            self.run_attempt(identity, row, memory)

    def current_row(self, job: dict, key: str) -> dict:
        """Read the latest attempt and verify completed evidence."""

        record = self.db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
        previous = latest_attempt(self.db, key)
        count = previous["n"] if previous else 0

        row = {
            "id": key,
            "runtime": job.get("runtime", []),
            "state": record["state"],
            "reason": record["reason"],
            "attempts": count,
        }

        if previous:
            row["evidence"] = previous["folder"]

        if row["state"] == "done":
            document = read_verified_result(self.db, self.folder / row["evidence"], record)

            if document is None:
                row.update(state="pending", reason="invalid checkpoint")

                return row

            row.update(result=document["report"], sha=document["sha"])

            if not document["report"]["passed"]:
                row["state"] = "failed-checks"

        if row["state"] == "retry" and count >= MAX_ATTEMPTS:
            with self.db:
                self.db.execute("UPDATE jobs SET state='failed' WHERE id=?", (key,))

            row["state"] = "failed"

        return row

    def run_attempt(self, identity: dict, row: dict, memory: dict) -> None:
        """Persist the attempt before starting the guarded process."""

        job = identity["job"]
        key = row["id"]
        number = row["attempts"] + 1
        relative = f"attempts/{key}/{number}-{uuid.uuid4().hex[:8]}"
        attempt = self.folder / relative
        attempt.mkdir(parents=True)

        timeout = attempt_timeout(job)

        write(
            attempt / "job.json",
            {
                "identity": identity,
                "inventory": self.inventory_path,
                "memory": memory,
                "id": key,
                "timeout": timeout,
            },
        )
        begin_attempt(self.db, key, number, relative)

        row.update(state="running", reason="started", attempts=number, evidence=relative)
        self.publish("running")
        print(job["name"], "attempt", number, flush=True)

        try:
            with measure() if self.mode in MODES else nullcontext() as peaks:
                code = self.launch(job, attempt, timeout)
        except OSError:
            finish_attempt(self.db, key, number, 1, "failed", "launch failed")

            return

        if code == 0:
            self.save_result(identity, row, attempt, peaks)

            return

        if code == 42:
            reason = "memory recovered" if recovered(memory) else "memory recovery unverified"
            finish_attempt(self.db, key, number, code, "oom", reason)

            return

        state = "retry" if code in TRANSIENT_FAILURES else "failed"
        reason = TRANSIENT_FAILURES.get(code, f"exit {code}")
        finish_attempt(self.db, key, number, code, state, reason)

        if code == 75 and not self.held():
            time.sleep(1)

    def save_result(self, identity: dict, row: dict, attempt: Path, peaks: dict | None) -> None:
        """Validate and seal the result before marking it complete."""

        key = row["id"]
        number = row["attempts"]
        job = identity["job"]

        try:
            if hashes(job, self.cache) != identity["inputs"]:
                raise ValueError("inputs changed")

            document = seal_result(attempt, key, job.get("artifacts", []), peaks)
        except (ValueError, KeyError, TypeError, OSError):
            finish_attempt(self.db, key, number, 0, "failed", "invalid output or changed input")

            return

        finish_attempt(self.db, key, number, 0, "done", "validated", document)

    def dependencies(self, job: dict) -> dict:
        """Normal jobs need all parents. A target needs one passing screen."""

        parents = {name: self.rows[name] for name in job.get("needs", [])}

        if job.get("select"):
            winner = fastest_screen(parents)
            selected = parents[winner]
            job["selected"] = winner
            job["runtime"] = selected["runtime"]
            job["pilot_seconds"] = selected["result"].get("elapsed_s")
            parents = {winner: selected}

        if any(row["state"] != "done" for row in parents.values()):
            raise ValueError("unavailable prerequisites")

        return {name: (row["id"], row["sha"]) for name, row in parents.items()}

    def schedule(self, job: dict) -> None:
        """Resolve dependencies and apply an eligible fallback once."""

        parents = self.dependencies(job)
        row = self.job(job, parents)
        name = job["name"]

        # A fallback gets a new ID. Keep the original OOM visible in the report.
        if (
            row["state"] == "oom"
            and row["reason"] == "memory recovered"
            and job.get("fallback")
            and not self.held()
        ):
            fallback = dict(job, name=name + "-fallback", runtime=job["fallback"])
            fallback.pop("fallback")
            self.rows[name + "-oom"] = row

            row = self.job(fallback, parents)
            self.rows.pop(fallback["name"])
            self.rows[name] = row

        if job.get("selected"):
            row["selected"] = job["selected"]

    def run(self) -> int:
        """Schedule one pass and report incomplete work."""

        if self.held():
            print("Pause or stop requested. Use resume.")

            return 0

        if self.plan.get("simulated"):
            print("SIMULATED campaign", flush=True)

        self.publish("verifying")

        for job in self.plan["jobs"]:
            if self.held():
                break

            try:
                self.schedule(job.copy())
            except (ValueError, OSError, KeyError) as error:
                self.rows[job["name"]] = {"state": "blocked", "reason": str(error)}

            self.publish("running")

        phase = "complete"

        if self.held():
            phase = "paused"
        elif any(self.rows[job["name"]]["state"] != "done" for job in self.plan["jobs"]):
            phase = "needs attention"

        self.publish(phase)
        print(phase, flush=True)

        return 2 if phase == "needs attention" else 0


def worker(folder: Path, plan: dict) -> int:
    """Acquire the exclusive campaign lock and release resources on exit."""

    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGINT, cancel)

    with (folder / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Worker or cleanup still active")

            return 9

        campaign = Campaign(folder, lock, plan)

        try:
            return campaign.run()
        finally:
            campaign.db.close()
