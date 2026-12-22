"""Commit one verified result per job, even if the worker dies during commit."""

import json
import math
import os
import sqlite3
import tempfile
import time
from pathlib import Path

from audit import digest, filehash


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())

    # Persist the directory entry as well as the file contents.
    os.replace(file.name, path)

    fd = os.open(path.parent, os.O_DIRECTORY)

    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write(path, obj):
    atomic(path, json.dumps(obj, indent=2, allow_nan=False) + "\n")


def reject_constant(value):
    raise ValueError(value)


def load(path):
    return json.loads(path.read_text(), parse_constant=reject_constant)


def open_database(folder):
    db = sqlite3.connect(folder / "jobs.db", timeout=20)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=FULL;

    CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY,
        name TEXT,
        state TEXT,
        reason TEXT,
        result TEXT,
        sha TEXT
    );

    CREATE TABLE IF NOT EXISTS attempts (
        id TEXT,
        n INTEGER,
        started REAL,
        ended REAL,
        rc INTEGER,
        reason TEXT,
        folder TEXT,
        PRIMARY KEY(id, n)
    );

    """)

    return db


def valid_report(data):
    if not isinstance(data, dict) or type(data.get("passed")) is not bool:
        return False

    for metric in ("decode_tps", "elapsed_s"):
        value = data.get(metric)

        if value is not None and (
            type(value) not in (float, int) or not math.isfinite(value) or value < 0
        ):
            return False

    checks = data.get("checks")

    return (
        isinstance(checks, dict)
        and bool(checks)
        and all(type(value) is bool for value in checks.values())
        and data["passed"] == all(checks.values())
    )


def hash_artifacts(folder, files):
    results = {}

    for name in files:
        file = (folder / name).resolve()

        if (
            not file.is_relative_to(folder.resolve())
            or not file.is_file()
            or not file.stat().st_size
        ):
            raise ValueError("Missing or invalid job artifact")

        results[name] = filehash(file)

    return results


def read_receipt(folder, key):
    document = load(folder / "receipt.json")

    if document["id"] != key or not valid_report(document["report"]):
        raise ValueError("Invalid receipt")

    current_hashes = hash_artifacts(folder, document["artifacts"])
    expected_digest = digest([document["report"], current_hashes])

    if document["sha"] != expected_digest:
        raise ValueError("Checkpoint evidence changed")

    return document


def finish_attempt(db, key, number, exit_code, state, reason, document=None):
    with db:
        db.execute(
            "UPDATE attempts SET ended=?,rc=?,reason=? WHERE id=? AND n=?",
            (time.time(), exit_code, reason, key, number),
        )
        db.execute(
            "UPDATE jobs SET state=?,reason=?,result=?,sha=? WHERE id=?",
            (
                state,
                reason,
                json.dumps(document["report"]) if document else None,
                document["sha"] if document else None,
                key,
            ),
        )


def reconcile(db, folder):
    """A sealed receipt may exist even when SQLite still says running."""

    for attempt in db.execute("SELECT * FROM attempts WHERE ended IS NULL").fetchall():
        key, number = attempt["id"], attempt["n"]

        try:
            document = read_receipt(folder / attempt["folder"], key)
        except (ValueError, TypeError, KeyError, OSError):
            finish_attempt(db, key, number, 130, "retry", "interrupted")
        else:
            finish_attempt(db, key, number, 0, "done", "recovered receipt", document)


def begin_attempt(db, key, number, relative_path):
    """Commit intent before launching a process that can change the machine."""

    with db:
        db.execute(
            "UPDATE jobs SET state='running', reason='started' WHERE id=?",
            (key,),
        )
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,NULL,NULL,NULL,?)",
            (key, number, time.time(), relative_path),
        )


def seal_result(folder: Path, key: str, files: list[str], peaks: dict | None = None) -> dict:
    report = load(folder / "output.json")

    if not valid_report(report):
        raise ValueError("invalid report")

    if peaks is not None:
        for metric in ("peak_ram_mib", "peak_vram_mib"):
            report[metric] = peaks.get(metric)

    evidence = hash_artifacts(folder, files)
    document = {
        "id": key,
        "report": report,
        "artifacts": evidence,
        "sha": digest([report, evidence]),
    }

    write(folder / "receipt.json", document)

    return document


def latest_attempt(db, key):
    return db.execute(
        "SELECT * FROM attempts WHERE id=? ORDER BY n DESC LIMIT 1", (key,)
    ).fetchone()


def read_verified_result(db, folder, record):
    """Invalidate only the job whose recorded evidence is missing or corrupt."""

    try:
        document = read_receipt(folder, record["id"])

        if document["sha"] != record["sha"]:
            raise ValueError("changed evidence")

        return document

    except (OSError, KeyError, ValueError, TypeError):
        with db:
            db.execute(
                "UPDATE jobs SET state='pending', reason='invalid checkpoint' WHERE id=?",
                (record["id"],),
            )

        return None
