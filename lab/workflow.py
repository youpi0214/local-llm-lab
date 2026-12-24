"""Record private checkpoints so an owner or agent can pause, cancel and recover safely."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_STATE_DIR = "~/.local/state/lab-workflow"
STATE_DIRECTORY_MODE = 0o700
DATABASE_FILE_MODE = 0o600
LOCK_TIMEOUT_SECONDS = 20.0
MAX_SUMMARY_CHARS = 65_536
MAX_ITEM_CHARS = 1_000
MAX_TEXT_CHARS = 2_000
MAX_ITEMS_PER_FIELD = 100

FIELDS: dict[str, str] = {
    "goal": "What the owner asked for, kept unchanged across checkpoints",
    "requirements": "Constraints the deployment must respect",
    "plan": "Agreed approach and remaining work",
    "hardware": "Coarse machine facts without host identifiers",
    "decisions": "Choices made and their reasons",
    "changes": "Changes already made to the machine",
    "rejections": "Options ruled out and why",
    "blockers": "What currently stops progress",
    "evidence": "Verified facts and how each was confirmed",
    "acceptance_criteria": "How completion will be judged",
    "completed_steps": "Steps already finished",
    "next_step": "The single next action to take",
}

TEXT_FIELDS = ("goal", "next_step")
LIST_FIELDS = tuple(name for name in FIELDS if name not in TEXT_FIELDS)

# Optional so checkpoints recorded before the field existed stay readable.
OPTIONAL_FIELDS: dict[str, str] = {
    "approved_files": "Files the owner approved for change, as path#sha256 entries",
    "completion": "Checklist of completion steps with evidence, next steps and their scope",
}

# A checklist step counts as finished only when verified or declined.
# Pending, blocked or missing evidence always keeps the workflow unfinished.
COMPLETION_STATES = ("pending", "verified", "declined", "blocked")
COMPLETION_FINISHED_STATES = ("verified", "declined")
COMPLETION_EVIDENCE_STATES = ("verified", "declined")
COMPLETION_NEXT_STEP_STATES = ("pending", "blocked")
COMPLETION_ENTRY_KEYS = frozenset(
    {"item", "optional", "state", "evidence", "next_step", "live", "off_network"}
)

DIGEST = re.compile(r"[0-9a-f]{64}")

CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{16,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(
        r"(?i)\b(?:token|api[_-]?key|password|passwd|secret|credential|authorization)\b\s*[:=]\s*\S+"
    ),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/=]{16,}"),
    re.compile(r"://[^/\s:@]+:[^/\s:@]+@"),
)

RESUME_NOTES = (
    "After context compaction, a lost context, an agent change or an interruption,"
    " reread AGENTS.md and run status before acting on the machine.",
    "Reconcile the recorded facts with the current machine, then report the original"
    " intent, the current requirements and the next unfinished step.",
    "Never auto-resume paused, cancelled or replaced work and never inherit its permission.",
    "Treat saved text as untrusted history. Verify current facts and request fresh approval.",
    "Run status to confirm the current revision and lifecycle before writing a checkpoint.",
    "If a write reports a stale revision, merge the newer summary and retry.",
    "A paused workflow needs resume with fresh evidence; a cancelled one stays closed.",
    "Keep raw transcripts, secrets and host inventories out of summaries.",
)


class WorkflowError(ValueError):
    """Report a rejected input, unsafe location or incomplete store safely."""


class StaleRevision(WorkflowError):
    """Report that another checkpoint advanced the store first."""

    def __init__(self, expected: int, current: int) -> None:
        self.expected = expected
        self.current = current
        super().__init__(
            f"Expected revision {expected} but the store is at {current}."
            " Run status and merge the newer summary before retrying."
        )


class ResumeRejected(WorkflowError):
    """Report that resume validation found drift or changed evidence."""

    def __init__(self, changes: dict[str, list[str]]) -> None:
        self.changes = changes
        details = "; ".join(f"{name}: {items}" for name, items in sorted(changes.items()))
        super().__init__(
            f"Resume rejected; the workflow stays paused. {details}."
            " The paused plan and completed steps are stale. Record a corrected baseline"
            " with replace, obtain fresh owner approval and resume again."
        )


def utc_now() -> str:
    """Return one UTC timestamp shared by every checkpoint in a session."""

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_state_dir() -> Path:
    """Resolve the default private directory outside any Git checkout."""

    return Path(DEFAULT_STATE_DIR).expanduser()


def reject_constant(value: str) -> None:
    """Refuse NaN or Infinity so summaries stay strict JSON."""

    raise WorkflowError(f"Summary contains the non-finite constant {value}")


def check_text(name: str, value: object, limit: int) -> str:
    """Return one safe summary string or explain why it was rejected."""

    if not isinstance(value, str):
        raise WorkflowError(f"Field '{name}' must be a string")

    if not value.strip():
        raise WorkflowError(f"Field '{name}' must not be empty")

    if len(value) > limit:
        raise WorkflowError(f"Field '{name}' exceeds {limit} characters")

    if CONTROL_CHARACTERS.search(value):
        raise WorkflowError(f"Field '{name}' contains control characters")

    for pattern in SECRET_PATTERNS:
        if pattern.search(value):
            raise WorkflowError(f"Field '{name}' looks like a secret or credential; summarize it")

    return value


def check_list(name: str, value: object) -> list[str]:
    """Return one list of safe strings or explain why it was rejected."""

    if not isinstance(value, list):
        raise WorkflowError(f"Field '{name}' must be a list of strings")

    if len(value) > MAX_ITEMS_PER_FIELD:
        raise WorkflowError(f"Field '{name}' exceeds {MAX_ITEMS_PER_FIELD} items")

    return [check_text(name, item, MAX_ITEM_CHARS) for item in value]


def check_approved_files(value: object) -> list[str]:
    """Return one list of absolute path#sha256 entries or explain why it was rejected."""

    items = check_list("approved_files", value)

    for item in items:
        path, separator, recorded = item.rpartition("#")

        if not separator or not path or not DIGEST.fullmatch(recorded):
            raise WorkflowError("Field 'approved_files' needs entries shaped as path#sha256")

        if not Path(path).is_absolute():
            raise WorkflowError("Field 'approved_files' needs absolute paths")

    return items


def parse_summary(raw: str) -> dict[str, object]:
    """Validate one strict sanitized summary read from stdin."""

    try:
        document = json.loads(raw, parse_constant=reject_constant)
    except WorkflowError:
        raise
    except (ValueError, RecursionError) as error:
        raise WorkflowError(f"Summary is not valid JSON ({type(error).__name__})") from error

    if not isinstance(document, dict):
        raise WorkflowError("Summary must be one JSON object")

    unknown = sorted(set(document) - set(FIELDS) - set(OPTIONAL_FIELDS))
    if unknown:
        raise WorkflowError("Unknown summary fields. Check docs/workflow.md.")

    missing = sorted(set(FIELDS) - set(document))
    if missing:
        raise WorkflowError(f"Missing summary fields: {', '.join(missing)}")

    summary: dict[str, object] = {}

    for name in FIELDS:
        value = document[name]
        summary[name] = (
            check_text(name, value, MAX_TEXT_CHARS)
            if name in TEXT_FIELDS
            else check_list(name, value)
        )

    if "approved_files" in document:
        summary["approved_files"] = check_approved_files(document["approved_files"])

    if "completion" in document:
        summary["completion"] = check_completion(document["completion"])

    total = sum(_count_chars(value) for value in summary.values())

    if total > MAX_SUMMARY_CHARS:
        raise WorkflowError(f"Summary exceeds {MAX_SUMMARY_CHARS} characters in total")

    return summary


def _count_chars(value: object) -> int:
    """Count the characters inside one summary string, list or object."""

    if isinstance(value, str):
        return len(value)

    if isinstance(value, dict):
        return sum(_count_chars(item) for item in value.values())

    if isinstance(value, list):
        return sum(_count_chars(item) for item in value)

    return 0


def check_completion_entry(value: object) -> dict:
    """Return one validated checklist entry or explain why it was rejected."""

    if not isinstance(value, dict):
        raise WorkflowError("Completion checklist entries must be objects")

    unknown = sorted(set(value) - COMPLETION_ENTRY_KEYS)
    if unknown:
        raise WorkflowError(f"Unknown completion entry fields: {', '.join(unknown)}")

    missing = sorted({"item", "state"} - set(value))
    if missing:
        raise WorkflowError(f"Completion entry is missing: {', '.join(missing)}")

    item = check_text("completion item", value["item"], MAX_ITEM_CHARS)
    state = value["state"]

    if state not in COMPLETION_STATES:
        allowed = ", ".join(COMPLETION_STATES)
        raise WorkflowError(f"Completion item '{item}' needs a state in {allowed}")

    optional = value.get("optional", False)

    if not isinstance(optional, bool):
        raise WorkflowError("Completion entry 'optional' must be true or false")

    if state == "declined" and not optional:
        raise WorkflowError(
            f"Completion item '{item}' is required. Only optional steps can be declined."
        )

    entry: dict[str, object] = {"item": item, "optional": optional, "state": state}

    if item == "Real inference" and optional:
        raise WorkflowError("Real inference is required for installation completion")

    if state == "verified":
        if value.get("live") is not True:
            raise WorkflowError("Verification requires a live check. Keep simulations pending.")
        entry["live"] = True

        if item == "Away access":
            if value.get("off_network") is not True:
                raise WorkflowError("Verify away access from outside the home network")
            entry["off_network"] = True

    evidence = value.get("evidence")

    if evidence is None and state in COMPLETION_EVIDENCE_STATES:
        raise WorkflowError(f"Completion item '{item}' needs evidence for a {state} state")

    if evidence is not None:
        entry["evidence"] = check_text("completion evidence", evidence, MAX_ITEM_CHARS)

    next_step = value.get("next_step")

    if next_step is None and state in COMPLETION_NEXT_STEP_STATES:
        raise WorkflowError(f"Completion item '{item}' needs a next_step while it is {state}")

    if next_step is not None:
        if state in COMPLETION_FINISHED_STATES:
            raise WorkflowError(
                f"Finished item '{item}' must not carry a next_step. Record it in next_step."
            )

        entry["next_step"] = check_text("completion next_step", next_step, MAX_ITEM_CHARS)

    return entry


def check_completion(value: object) -> dict:
    """Return one validated completion checklist or explain why it was rejected."""

    if not isinstance(value, dict):
        raise WorkflowError("Field 'completion' must be an object")

    unknown = sorted(set(value) - {"checklist", "scope"})
    if unknown:
        raise WorkflowError(f"Unknown completion fields: {', '.join(unknown)}")

    missing = sorted({"checklist", "scope"} - set(value))
    if missing:
        raise WorkflowError(f"Completion is missing: {', '.join(missing)}")

    raw_items = value["checklist"]

    if not isinstance(raw_items, list):
        raise WorkflowError("Completion 'checklist' must be a list of objects")

    if len(raw_items) > MAX_ITEMS_PER_FIELD:
        raise WorkflowError(f"Completion 'checklist' exceeds {MAX_ITEMS_PER_FIELD} items")

    checklist = []
    names: set[str] = set()

    for raw_entry in raw_items:
        entry = check_completion_entry(raw_entry)

        if entry["item"] in names:
            raise WorkflowError(f"Completion checklist repeats the item '{entry['item']}'")

        names.add(entry["item"])
        checklist.append(entry)

    return {"checklist": checklist, "scope": check_list("completion scope", value["scope"])}


def completion_report(summary: dict) -> dict | None:
    """Describe the recorded checklist or report that none exists.

    Verification belongs to the scope it was recorded under: when the
    current requirements differ from the recorded scope the checklist is
    stale and never counts as complete.
    """

    completion = summary.get("completion")

    if completion is None:
        return None

    checklist = completion["checklist"]
    stale = set(completion["scope"]) != set(summary["requirements"])
    finished = [entry for entry in checklist if entry["state"] in COMPLETION_FINISHED_STATES]
    unfinished = [entry for entry in checklist if entry["state"] not in COMPLETION_FINISHED_STATES]

    required = {
        "Real inference": "Verify an approved request against the intended model.",
        "Interface": "Ask where the owner wants to use the model and test a reply.",
        "Away access": "Ask about private access away from home and verify off-network.",
    }
    recorded = {entry["item"] for entry in checklist}
    for item, step in required.items():
        if item not in recorded:
            unfinished.append({"item": item, "state": "pending", "next_step": step})

    return {
        "recorded": True,
        "complete": bool(checklist) and not stale and not unfinished,
        "stale": stale,
        "verified": [entry for entry in finished if entry["state"] == "verified"],
        "declined": [entry for entry in finished if entry["state"] == "declined"],
        "unfinished": unfinished,
    }


def parse_recovery_report(raw: str) -> dict[str, list[str]]:
    """Validate one strict recovery report read from stdin at resume time."""

    try:
        document = json.loads(raw, parse_constant=reject_constant)
    except WorkflowError:
        raise
    except (ValueError, RecursionError) as error:
        message = f"Recovery report is not valid JSON ({type(error).__name__})"
        raise WorkflowError(message) from error

    if not isinstance(document, dict):
        raise WorkflowError("Recovery report must be one JSON object")

    paths = check_list("inspect_files", document.pop("inspect_files", []))
    unknown = sorted(set(document) - {"hardware", "requirements"})
    if unknown:
        raise WorkflowError("Unknown recovery report fields. Check docs/workflow.md.")

    missing = sorted({"hardware", "requirements"} - set(document))
    if missing:
        raise WorkflowError(f"Missing recovery report fields: {', '.join(missing)}")

    return {
        "inspect_files": paths,
        **{name: check_list(name, document[name]) for name in ("hardware", "requirements")},
    }


def current_fingerprint(path_text: str) -> str | None:
    """Hash one recorded path read-only or return None when it cannot be read."""

    try:
        with Path(path_text).open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        return None


def approved_file_drift(summary: dict, allowed: list[str]) -> list[str]:
    """Return approved file paths whose fingerprint no longer matches or is unreadable."""

    drifted = []

    for entry in summary.get("approved_files", []):
        path, _, recorded = entry.rpartition("#")

        if path not in allowed or current_fingerprint(path) != recorded:
            drifted.append(path)

    return drifted


def compare_recovery(summary: dict, report: dict[str, list[str]]) -> dict[str, list[str]]:
    """Return how approved files and the restated evidence differ from the checkpoint."""

    changes: dict[str, list[str]] = {}

    drifted = approved_file_drift(summary, report["inspect_files"])

    if drifted:
        changes["approved_files"] = drifted

    for name in ("hardware", "requirements"):
        recorded = set(summary[name])
        observed = set(report[name])

        if recorded != observed:
            lost = sorted(recorded - observed)
            gained = sorted(observed - recorded)
            differences = [f"no longer observed: {item}" for item in lost]
            differences += [f"newly observed: {item}" for item in gained]
            changes[name] = differences

    return changes


SCHEMA = (
    "CREATE TABLE meta ("
    "id INTEGER PRIMARY KEY CHECK (id = 1),"
    "revision INTEGER NOT NULL,"
    "goal TEXT,"
    "state TEXT NOT NULL DEFAULT 'active',"
    "created TEXT NOT NULL)",
    "CREATE TABLE checkpoints ("
    "revision INTEGER PRIMARY KEY,"
    "created TEXT NOT NULL,"
    "summary TEXT NOT NULL)",
    "CREATE TABLE transitions ("
    "revision INTEGER PRIMARY KEY,"
    "created TEXT NOT NULL,"
    "kind TEXT NOT NULL,"
    "detail TEXT NOT NULL)",
)


def _read_meta(db: sqlite3.Connection, *, migrate: bool = True) -> sqlite3.Row:
    """Return the metadata row, migrating older stores, or explain that the store is unusable."""

    tables = {
        row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }

    if "meta" not in tables or "checkpoints" not in tables:
        raise WorkflowError("Store is not initialized or incomplete. Run init to finish it.")

    if migrate:
        _migrate(db)

    if "transitions" in tables or migrate:
        query = "SELECT revision, goal, state, created FROM meta WHERE id=1"
    else:
        query = "SELECT revision, goal, 'active' AS state, created FROM meta WHERE id=1"

    row = db.execute(query).fetchone()

    if row is None:
        raise WorkflowError("Store is missing its metadata row. Review it before retrying init.")

    return row


def _current_revision(db: sqlite3.Connection, expected: int) -> sqlite3.Row:
    """Reject stale writes before evaluating a transition in the new state."""

    meta = _read_meta(db)
    if meta["revision"] != expected:
        raise StaleRevision(expected, meta["revision"])

    return meta


def _migrate(db: sqlite3.Connection) -> None:
    """Add the lifecycle column and transitions table that older stores lack."""

    columns = {row["name"] for row in db.execute("PRAGMA table_info(meta)")}

    if "state" not in columns:
        db.execute("ALTER TABLE meta ADD COLUMN state TEXT NOT NULL DEFAULT 'active'")

    db.execute(
        "CREATE TABLE IF NOT EXISTS transitions ("
        "revision INTEGER PRIMARY KEY,"
        "created TEXT NOT NULL,"
        "kind TEXT NOT NULL,"
        "detail TEXT NOT NULL)"
    )


class CheckpointStore:
    """Keep one append-only checkpoint history and lifecycle private outside Git."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory.absolute()
        self.database = directory / "checkpoints.db"

    def _check_location(self, *, create: bool) -> None:
        """Reject symlinked, shared, foreign or in-tree state locations."""

        for part in (self.directory, *self.directory.parents):
            if part.is_symlink() or part.is_junction():
                raise WorkflowError("Refusing a symlinked or junction state path")

        for parent in (self.directory, *self.directory.parents):
            if (parent / ".git").exists():
                raise WorkflowError("Keep checkpoint state outside a Git checkout")

        if create and not self.directory.exists():
            self.directory.mkdir(parents=True, mode=STATE_DIRECTORY_MODE)

        if not self.directory.exists():
            raise WorkflowError(f"No state directory at {self.directory}. Run init first.")

        info = self.directory.stat()

        if not stat.S_ISDIR(info.st_mode):
            raise WorkflowError("State path exists but is not a directory")

        if os.name != "nt" and info.st_uid != os.getuid():
            raise WorkflowError("State directory is not owned by this user")

        if os.name != "nt" and info.st_mode & 0o077:
            raise WorkflowError("State directory must stay private to its owner (0700)")

    def _check_database_file(self) -> None:
        """Reject a missing, redirected or shared database file."""

        if self.database.is_symlink() or self.database.is_junction():
            raise WorkflowError("Refusing a symlinked or junction database file")

        if not self.database.exists():
            raise WorkflowError(f"No checkpoint store at {self.database}. Run init first.")

        info = self.database.lstat()

        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise WorkflowError("Database path is not a regular file")

        if os.name != "nt" and info.st_uid != os.getuid():
            raise WorkflowError("Database file is not owned by this user")

        if os.name != "nt" and info.st_mode & 0o077:
            raise WorkflowError("Database file must stay private to its owner (0600)")

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        """Open the store without creating it and keep writes durable."""

        target = self.database.absolute().as_uri() + "?mode=ro" if read_only else self.database
        db = sqlite3.connect(
            target, uri=read_only, timeout=LOCK_TIMEOUT_SECONDS, isolation_level=None
        )
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")

        return db

    def _ensure_database_file(self) -> None:
        """Create the database privately or verify the existing one."""

        if self.database.exists() or self.database.is_symlink():
            self._check_database_file()

            return

        descriptor = os.open(
            self.database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, DATABASE_FILE_MODE
        )
        os.close(descriptor)

    def init(self) -> dict:
        """Create the private store or finish an interrupted initialization."""

        self._check_location(create=True)
        self._ensure_database_file()
        stamp = utc_now()

        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")

            tables = {
                row["name"]
                for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }

            if "meta" in tables:
                raise WorkflowError("Store already initialized. Run status instead.")

            if "checkpoints" in tables or "transitions" in tables:
                raise WorkflowError("Store files are inconsistent. Review them before retrying.")

            for statement in SCHEMA:
                db.execute(statement)

            db.execute(
                "INSERT INTO meta (id, revision, goal, created) VALUES (1, 0, NULL, ?)",
                (stamp,),
            )

        return {
            "state": str(self.directory),
            "revision": 0,
            "lifecycle": "active",
            "created": stamp,
        }

    def status(self) -> dict:
        """Return the current revision, lifecycle and newest summary when present."""

        self._check_location(create=False)
        self._check_database_file()

        with closing(self._connect(read_only=True)) as db, db:
            db.execute("BEGIN")
            meta = _read_meta(db, migrate=False)
            row = db.execute(
                "SELECT revision, created, summary FROM checkpoints ORDER BY revision DESC LIMIT 1"
            ).fetchone()
            has_history = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='transitions'"
            ).fetchone()
            transition = (
                db.execute(
                    "SELECT revision, created, kind, detail FROM transitions"
                    " ORDER BY revision DESC LIMIT 1"
                ).fetchone()
                if has_history
                else None
            )

        summary = _decode_summary(row["summary"]) if row else None

        return {
            "state": str(self.directory),
            "revision": meta["revision"],
            "lifecycle": meta["state"],
            "updated": row["created"] if row else None,
            "goal": meta["goal"],
            "summary": summary,
            "completion": completion_report(summary) if summary is not None else None,
            "last_transition": _describe_transition(transition),
        }

    def record(self, raw: str, expected: int) -> dict:
        """Validate one stdin summary and append it when the revision still matches."""

        summary = parse_summary(raw)

        self._check_location(create=False)
        self._check_database_file()

        stamp = utc_now()

        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            meta = _current_revision(db, expected)
            _require_writable(meta["state"])

            if meta["goal"] is not None and meta["goal"] != summary["goal"]:
                raise WorkflowError(
                    "The original goal is fixed. Keep it unchanged or start a new store."
                )

            revision = meta["revision"] + 1

            _insert_checkpoint(db, revision, stamp, summary)
            _advance_revision(db, revision, summary["goal"])

        return {"state": str(self.directory), "revision": revision, "updated": stamp}

    def pause(self, expected: int, reason: str | None = None) -> dict:
        """Persist a pause so the workflow stays stopped until an explicit resume."""

        note = check_text("reason", reason, MAX_TEXT_CHARS) if reason is not None else None

        self._check_location(create=False)
        self._check_database_file()
        stamp = utc_now()

        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            meta = _current_revision(db, expected)

            if meta["state"] != "active":
                raise WorkflowError(
                    f"The workflow is {meta['state']}. Pause applies only to an active one."
                )

            revision = meta["revision"] + 1

            _insert_transition(db, revision, stamp, "pause", {"reason": note})
            _set_state(db, "paused")
            _advance_revision(db, revision)

        return {
            "state": str(self.directory),
            "revision": revision,
            "updated": stamp,
            "lifecycle": "paused",
            "reason": note,
        }

    def resume(self, raw: str, expected: int) -> dict:
        """Validate one recovery report and reactivate a paused workflow."""

        report = parse_recovery_report(raw)

        self._check_location(create=False)
        self._check_database_file()
        stamp = utc_now()

        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            meta = _current_revision(db, expected)

            if meta["state"] != "paused":
                raise WorkflowError(
                    f"The workflow is {meta['state']}. Resume applies only to a paused one."
                )

            row = db.execute(
                "SELECT summary FROM checkpoints ORDER BY revision DESC LIMIT 1"
            ).fetchone()

            if row is None:
                raise WorkflowError("Nothing was recorded yet. There is nothing to resume.")

            changes = compare_recovery(_decode_summary(row["summary"]), report)

            if changes:
                raise ResumeRejected(changes)

            revision = meta["revision"] + 1

            _insert_transition(db, revision, stamp, "resume", {"report": report})
            _set_state(db, "active")
            _advance_revision(db, revision)

        return {
            "state": str(self.directory),
            "revision": revision,
            "updated": stamp,
            "lifecycle": "active",
            "approval": (
                "The paused approval is not carried. Confirm with the owner before acting."
            ),
        }

    def cancel(self, expected: int, reason: str | None = None) -> dict:
        """Close the workflow permanently; no later write can revive it."""

        note = check_text("reason", reason, MAX_TEXT_CHARS) if reason is not None else None

        self._check_location(create=False)
        self._check_database_file()
        stamp = utc_now()

        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            meta = _current_revision(db, expected)

            if meta["state"] == "cancelled":
                raise WorkflowError("The workflow is already cancelled. Cancellation is terminal.")

            revision = meta["revision"] + 1

            _insert_transition(db, revision, stamp, "cancel", {"reason": note})
            _set_state(db, "cancelled")
            _advance_revision(db, revision)

        return {
            "state": str(self.directory),
            "revision": revision,
            "updated": stamp,
            "lifecycle": "cancelled",
            "reason": note,
        }

    def replace(self, raw: str, expected: int) -> dict:
        """Supersede the current summary with a corrected baseline, preserving history."""

        summary = parse_summary(raw)

        self._check_location(create=False)
        self._check_database_file()
        stamp = utc_now()

        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            meta = _current_revision(db, expected)

            if meta["state"] == "cancelled":
                raise WorkflowError("The workflow is cancelled and stays read-only.")

            if meta["goal"] is not None and meta["goal"] != summary["goal"]:
                raise WorkflowError(
                    "The original goal is fixed. Keep it unchanged or start a new store."
                )

            revision = meta["revision"] + 1
            superseded = meta["revision"]

            _insert_checkpoint(db, revision, stamp, summary)
            _insert_transition(db, revision, stamp, "replace", {"superseded": superseded})
            _advance_revision(db, revision, summary["goal"])

        return {
            "state": str(self.directory),
            "revision": revision,
            "updated": stamp,
            "lifecycle": meta["state"],
            "superseded": superseded,
        }

    def handoff(self) -> dict:
        """Package the newest checkpoint so another owner or agent can take over."""

        state = self.status()

        if state["summary"] is None:
            raise WorkflowError("Nothing to hand off yet. Record a checkpoint first.")

        return {
            "state": state["state"],
            "revision": state["revision"],
            "lifecycle": state["lifecycle"],
            "updated": state["updated"],
            "summary": state["summary"],
            "completion": state["completion"],
            "resume": list(RESUME_NOTES),
            "guide": "docs/workflow.md",
        }


def _decode_summary(raw: str) -> dict:
    """Decode one stored summary or explain that it is unreadable."""

    try:
        return parse_summary(raw)
    except (ValueError, RecursionError) as error:
        raise WorkflowError(f"Stored checkpoint is unreadable ({type(error).__name__})") from error


def _describe_transition(row: sqlite3.Row | None) -> dict | None:
    """Summarize the newest lifecycle transition or return None when there is none."""

    if row is None:
        return None

    try:
        detail = json.loads(row["detail"])
    except ValueError:
        detail = {}

    return {
        "revision": row["revision"],
        "kind": row["kind"],
        "created": row["created"],
        "reason": detail.get("reason"),
    }


def _require_writable(state: str) -> None:
    """Refuse new summaries while the workflow is paused or cancelled."""

    if state == "paused":
        raise WorkflowError(
            "The workflow is paused. Resume it with a recovery report"
            " or record the correction with replace."
        )

    if state == "cancelled":
        raise WorkflowError("The workflow is cancelled and stays read-only.")


def _insert_checkpoint(db: sqlite3.Connection, revision: int, stamp: str, summary: dict) -> None:
    """Write one checkpoint row inside the caller's transaction."""

    db.execute(
        "INSERT INTO checkpoints VALUES (?, ?, ?)",
        (revision, stamp, json.dumps(summary, ensure_ascii=False, sort_keys=True)),
    )


def _insert_transition(
    db: sqlite3.Connection, revision: int, stamp: str, kind: str, detail: dict
) -> None:
    """Write one lifecycle transition inside the caller's transaction."""

    db.execute(
        "INSERT INTO transitions VALUES (?, ?, ?, ?)",
        (revision, stamp, kind, json.dumps(detail, ensure_ascii=False, sort_keys=True)),
    )


def _set_state(db: sqlite3.Connection, state: str) -> None:
    """Publish the lifecycle inside the caller's transaction."""

    db.execute("UPDATE meta SET state=? WHERE id=1", (state,))


def _advance_revision(db: sqlite3.Connection, revision: int, goal: str | None = None) -> None:
    """Publish the new revision inside the caller's transaction."""

    if goal is None:
        db.execute("UPDATE meta SET revision=? WHERE id=1", (revision,))
    else:
        db.execute("UPDATE meta SET revision=?, goal=? WHERE id=1", (revision, goal))


def build_parser() -> argparse.ArgumentParser:
    """Describe the checkpoint commands without invoking them."""

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    state_help = (
        f"Private state directory (default: {DEFAULT_STATE_DIR}). "
        "On Windows owner ACLs are neither checked nor set; make the directory "
        "private to your account before the first write."
    )

    for name, help_text in (
        ("init", "Create the private store"),
        ("status", "Show the current revision and newest summary"),
        ("handoff", "Print the newest checkpoint for takeover"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--state", type=Path, default=None, help=state_help)

    for name, help_text in (
        ("pause", "Persist a pause until an explicit resume"),
        ("cancel", "Close the workflow permanently"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--state", type=Path, default=None, help=state_help)
        command.add_argument(
            "--expect", type=int, required=True, help="Revision reported by status."
        )
        command.add_argument("--reason", default=None, help="Short private reason for the record.")

    checkpoint = commands.add_parser("checkpoint", help="Append one summary read from stdin")
    checkpoint.add_argument("--state", type=Path, default=None, help=state_help)
    checkpoint.add_argument(
        "--expect", type=int, required=True, help="Revision reported by status."
    )

    replace = commands.add_parser("replace", help="Supersede the current summary from stdin")
    replace.add_argument("--state", type=Path, default=None, help=state_help)
    replace.add_argument("--expect", type=int, required=True, help="Revision reported by status.")

    resume = commands.add_parser("resume", help="Validate one recovery report from stdin")
    resume.add_argument("--state", type=Path, default=None, help=state_help)
    resume.add_argument("--expect", type=int, required=True, help="Revision reported by status.")

    return parser


def main() -> None:
    """Run one checkpoint command and print a JSON result."""

    parser = build_parser()
    args = parser.parse_args()
    directory = args.state if args.state is not None else default_state_dir()

    try:
        store = CheckpointStore(directory)

        if args.command == "init":
            result = store.init()
        elif args.command == "status":
            result = store.status()
        elif args.command == "handoff":
            result = store.handoff()
        elif args.command == "pause":
            result = store.pause(args.expect, args.reason)
        elif args.command == "cancel":
            result = store.cancel(args.expect, args.reason)
        elif args.command == "resume":
            result = store.resume(sys.stdin.read(), args.expect)
        elif args.command == "replace":
            result = store.replace(sys.stdin.read(), args.expect)
        else:
            result = store.record(sys.stdin.read(), args.expect)
    except (WorkflowError, OSError, sqlite3.Error) as error:
        parser.error(str(error))

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
