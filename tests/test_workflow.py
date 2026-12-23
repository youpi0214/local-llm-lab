"""Offline checkpoint tests using disposable homes, stale edits, invalid input and recovery."""

import hashlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab import workflow


def summary(**overrides: object) -> dict:
    """Return one valid summary with the given fields replaced."""

    base = {
        "goal": "Run a private coding assistant on this machine",
        "requirements": ["Keep all data on the local machine"],
        "plan": ["Install the runtime, then verify discovery"],
        "hardware": ["One Linux host with a dedicated GPU"],
        "decisions": ["Use the bundled profile for the first deployment"],
        "changes": [],
        "rejections": [],
        "blockers": [],
        "evidence": [],
        "acceptance_criteria": ["A short approved prompt receives a reply"],
        "completed_steps": ["Confirmed the owner approved the plan"],
        "next_step": "Install the runtime on the approved host",
    }
    base.update(overrides)

    return base


class SummaryValidation(unittest.TestCase):
    """Strict structure, sanitized content and size limits."""

    def test_valid_summary_round_trips_in_field_order(self) -> None:
        parsed = workflow.parse_summary(json.dumps(summary()))

        self.assertEqual(list(parsed), list(workflow.FIELDS))
        self.assertEqual(parsed["goal"], summary()["goal"])
        self.assertEqual(parsed["blockers"], [])

    def test_empty_lists_are_allowed_but_empty_text_is_not(self) -> None:
        parsed = workflow.parse_summary(json.dumps(summary(changes=[], blockers=[])))
        self.assertEqual(parsed["changes"], [])

        for field in ("goal", "next_step"):
            with self.subTest(field=field), self.assertRaises(workflow.WorkflowError):
                workflow.parse_summary(json.dumps(summary(**{field: "   "})))

    def test_unknown_and_missing_fields_are_rejected(self) -> None:
        with self.assertRaises(workflow.WorkflowError):
            workflow.parse_summary(json.dumps(summary(extra="value")))

        broken = summary()
        del broken["blockers"]
        with self.assertRaises(workflow.WorkflowError):
            workflow.parse_summary(json.dumps(broken))

    def test_wrong_types_are_rejected(self) -> None:
        for field, value in (
            ("goal", ["a string list"]),
            ("requirements", "not a list"),
            ("evidence", [42]),
            ("plan", [None]),
        ):
            with self.subTest(field=field), self.assertRaises(workflow.WorkflowError):
                workflow.parse_summary(json.dumps(summary(**{field: value})))

    def test_control_characters_and_oversized_content_are_rejected(self) -> None:
        with self.assertRaises(workflow.WorkflowError):
            workflow.parse_summary(json.dumps(summary(goal="line\nbreak")))

        with self.assertRaises(workflow.WorkflowError):
            workflow.parse_summary(
                json.dumps(summary(next_step="x" * (workflow.MAX_TEXT_CHARS + 1)))
            )

        with self.assertRaises(workflow.WorkflowError):
            workflow.parse_summary(
                json.dumps(summary(requirements=["ok"] * (workflow.MAX_ITEMS_PER_FIELD + 1)))
            )

    def test_secret_like_content_is_rejected(self) -> None:
        for value in (
            "use api_key: abc12345678",
            "Authorization: Bearer abcdefghijklmnop",
            "token sk-1234567890abcdef",
            "fetch https://user:hunter2@example.invalid/model",
            "-----BEGIN OPENSSH PRIVATE KEY-----",
        ):
            with self.subTest(value=value), self.assertRaises(workflow.WorkflowError):
                workflow.parse_summary(json.dumps(summary(changes=[value])))

    def test_invalid_json_and_non_finite_constants_are_rejected(self) -> None:
        for raw in ("{", "[]", '"text"', '{"goal": NaN}'):
            with self.subTest(raw=raw), self.assertRaises(workflow.WorkflowError):
                workflow.parse_summary(raw)


class StoreLifecycle(unittest.TestCase):
    """Private-location rules, revision flow and handoff in a disposable home."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.state = self.home / "state" / "lab-workflow"
        self.store = workflow.CheckpointStore(self.state)
        self.last_errors = io.StringIO()

    def run_cli(self, command: str, *args: str, stdin: str = "") -> dict:
        """Run one CLI command in-process and return its parsed JSON result."""

        output = io.StringIO()
        errors = io.StringIO()
        self.last_errors = errors

        with (
            patch("sys.argv", ["lab.workflow", command, *args]),
            patch("sys.stdin", io.StringIO(stdin)),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            workflow.main()

        return json.loads(output.getvalue())

    def test_init_creates_a_private_store(self) -> None:
        result = self.run_cli("init", "--state", str(self.state))

        self.assertEqual(result["revision"], 0)
        if os.name != "nt":
            self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
            self.assertEqual(self.store.database.stat().st_mode & 0o777, 0o600)

        status = self.run_cli("status", "--state", str(self.state))

        self.assertEqual(status["revision"], 0)
        self.assertIsNone(status["summary"])

    def test_commands_before_init_fail_clearly(self) -> None:
        for command in ("status", "handoff"):
            with self.subTest(command=command), self.assertRaises(SystemExit) as exit_request:
                self.run_cli(command, "--state", str(self.state))

            self.assertEqual(exit_request.exception.code, 2)

        with self.assertRaises(workflow.WorkflowError):
            self.store.record(json.dumps(summary()), 0)

    def test_init_twice_is_rejected(self) -> None:
        self.run_cli("init", "--state", str(self.state))

        with self.assertRaises(SystemExit):
            self.run_cli("init", "--state", str(self.state))

    def test_checkpoint_reads_stdin_and_advances_the_revision(self) -> None:
        self.run_cli("init", "--state", str(self.state))

        result = self.run_cli(
            "checkpoint",
            "--state",
            str(self.state),
            "--expect",
            "0",
            stdin=json.dumps(summary()),
        )

        self.assertEqual(result["revision"], 1)

        status = self.run_cli("status", "--state", str(self.state))

        self.assertEqual(status["goal"], summary()["goal"])
        self.assertEqual(status["summary"]["next_step"], summary()["next_step"])

    def test_checkpoint_without_expect_is_rejected_by_the_parser(self) -> None:
        self.run_cli("init", "--state", str(self.state))

        with self.assertRaises(SystemExit) as exit_request:
            self.run_cli("checkpoint", "--state", str(self.state))

        self.assertEqual(exit_request.exception.code, 2)

    def test_stale_concurrent_edit_is_rejected(self) -> None:
        self.run_cli("init", "--state", str(self.state))
        first = workflow.CheckpointStore(self.state)
        second = workflow.CheckpointStore(self.state)

        first.record(json.dumps(summary(next_step="Install the runtime")), 0)

        with self.assertRaises(workflow.StaleRevision) as stale:
            second.record(json.dumps(summary(next_step="Another step")), 0)

        self.assertEqual(stale.exception.expected, 0)
        self.assertEqual(stale.exception.current, 1)

        # The losing writer can retry once it has observed the newer revision.
        retried = second.record(json.dumps(summary(next_step="Another step")), 1)

        self.assertEqual(retried["revision"], 2)
        self.assertEqual(second.status()["revision"], 2)

    def test_invalid_input_never_changes_the_store(self) -> None:
        self.run_cli("init", "--state", str(self.state))

        with self.assertRaises(workflow.WorkflowError):
            self.store.record("{not json", 0)

        self.assertEqual(self.store.status()["revision"], 0)

    def test_original_goal_cannot_change(self) -> None:
        self.run_cli("init", "--state", str(self.state))
        self.store.record(json.dumps(summary()), 0)

        with self.assertRaises(workflow.WorkflowError) as error:
            self.store.record(json.dumps(summary(goal="A different goal")), 1)

        self.assertIn("original goal", str(error.exception))
        self.assertEqual(self.store.status()["revision"], 1)

    def test_interrupted_checkpoint_leaves_no_partial_state(self) -> None:
        self.run_cli("init", "--state", str(self.state))
        self.store.record(json.dumps(summary()), 0)

        with patch.object(workflow, "_advance_revision", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.store.record(json.dumps(summary(next_step="Retry after the crash")), 1)

        with closing(sqlite3.connect(self.store.database)) as db:
            rows = db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0]

        self.assertEqual(rows, 1)
        self.assertEqual(self.store.status()["summary"], summary())
        self.assertEqual(self.store.status()["revision"], 1)

        retried = self.store.record(json.dumps(summary(next_step="Retry after the crash")), 1)

        self.assertEqual(retried["revision"], 2)

    def test_interrupted_init_can_finish(self) -> None:
        self.state.mkdir(parents=True, mode=0o700)
        (self.state / "checkpoints.db").touch(mode=0o600)

        result = self.store.init()

        self.assertEqual(result["revision"], 0)
        self.assertEqual(self.store.status()["revision"], 0)

    def test_state_inside_a_git_checkout_is_rejected(self) -> None:
        checkout = self.home / "repo"
        checkout.mkdir()
        (checkout / ".git").mkdir()

        with self.assertRaises(workflow.WorkflowError) as error:
            workflow.CheckpointStore(checkout / "state").init()

        self.assertIn("outside a Git checkout", str(error.exception))

    @unittest.skipIf(os.name == "nt", "Requires POSIX modes or symlink privileges")
    def test_shared_directory_is_rejected_without_being_modified(self) -> None:
        self.state.mkdir(parents=True, mode=0o755)
        self.state.chmod(0o755)

        with self.assertRaises(workflow.WorkflowError):
            self.store.init()

        self.assertEqual(self.state.stat().st_mode & 0o777, 0o755)

    @unittest.skipIf(os.name == "nt", "Requires POSIX modes or symlink privileges")
    def test_symlinked_state_path_is_rejected(self) -> None:
        real = self.home / "real"
        alias = self.home / "alias"
        real.mkdir()
        alias.symlink_to(real)

        with self.assertRaises(workflow.WorkflowError):
            workflow.CheckpointStore(alias).init()

    @unittest.skipIf(os.name == "nt", "Requires POSIX modes or symlink privileges")
    def test_symlinked_database_file_is_rejected(self) -> None:
        self.run_cli("init", "--state", str(self.state))
        elsewhere = self.home / "elsewhere.db"
        elsewhere.touch(mode=0o600)

        self.store.database.unlink()
        self.store.database.symlink_to(elsewhere)

        with self.assertRaises(workflow.WorkflowError):
            self.store.status()

    @unittest.skipIf(os.name == "nt", "Requires POSIX modes or symlink privileges")
    def test_loose_database_permissions_are_rejected(self) -> None:
        self.run_cli("init", "--state", str(self.state))
        self.store.database.chmod(0o644)

        with self.assertRaises(workflow.WorkflowError):
            self.store.status()

    def test_handoff_packages_the_latest_checkpoint(self) -> None:
        self.run_cli("init", "--state", str(self.state))

        with self.assertRaises(SystemExit):
            self.run_cli("handoff", "--state", str(self.state))

        self.store.record(json.dumps(summary()), 0)
        handoff = self.run_cli("handoff", "--state", str(self.state))

        self.assertEqual(handoff["revision"], 1)
        self.assertEqual(handoff["summary"], self.store.status()["summary"])
        self.assertEqual(handoff["guide"], "docs/workflow.md")
        self.assertTrue(handoff["resume"])

    def test_default_state_directory_lives_outside_the_checkout(self) -> None:
        default = workflow.default_state_dir()

        self.assertEqual(default, Path.home() / ".local/state/lab-workflow")
        self.assertFalse(default.is_relative_to(Path(__file__).resolve().parents[1]))


class LifecycleRecovery(unittest.TestCase):
    """Pause, resume, cancel, replace and drift validation in a disposable home."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.state = self.home / "state" / "lab-workflow"
        self.store = workflow.CheckpointStore(self.state)
        self.run_cli("init", "--state", str(self.state))

    def run_cli(self, command: str, *args: str, stdin: str = "") -> dict:
        """Run one CLI command in-process and return its parsed JSON result."""

        output = io.StringIO()

        with (
            patch("sys.argv", ["lab.workflow", command, *args]),
            patch("sys.stdin", io.StringIO(stdin)),
            redirect_stdout(output),
        ):
            workflow.main()

        return json.loads(output.getvalue())

    def recovery_report(self, **overrides: object) -> str:
        """Return one recovery report restating the recorded evidence."""

        report = {
            "hardware": summary()["hardware"],
            "requirements": summary()["requirements"],
        }
        report.update(overrides)

        return json.dumps(report)

    def approved_entry(self) -> tuple[Path, str]:
        """Create one approved file and return its path and fingerprint entry."""

        approved = self.home / "approved.txt"
        approved.write_text("agreed content", encoding="utf-8")
        entry = f"{approved}#{hashlib.sha256(approved.read_bytes()).hexdigest()}"

        return approved, entry

    def test_pause_is_persistent_and_blocks_checkpoints(self) -> None:
        self.store.record(json.dumps(summary()), 0)

        paused = self.run_cli(
            "pause",
            "--state",
            str(self.state),
            "--expect",
            "1",
            "--reason",
            "The owner asked a question",
        )

        self.assertEqual(paused["lifecycle"], "paused")

        # A second session sees the same durable pause.
        other = workflow.CheckpointStore(self.state)
        status = other.status()

        self.assertEqual(status["lifecycle"], "paused")
        self.assertEqual(status["last_transition"]["kind"], "pause")
        self.assertEqual(status["last_transition"]["reason"], "The owner asked a question")

        with self.assertRaises(workflow.WorkflowError):
            other.record(json.dumps(summary(next_step="Ignore the pause")), 2)

        self.assertEqual(other.status()["revision"], 2)

    def test_agent_swap_resumes_with_a_validated_recovery_report(self) -> None:
        approved, entry = self.approved_entry()

        self.store.record(json.dumps(summary(approved_files=[entry])), 0)
        self.store.pause(1, reason="Tangent: the owner asked about backups")

        handoff = self.store.handoff()

        self.assertEqual(handoff["lifecycle"], "paused")
        self.assertEqual(handoff["summary"]["approved_files"], [entry])

        # Another session takes over and resumes with freshly reverified evidence.
        takeover = workflow.CheckpointStore(self.state)
        with patch.object(workflow, "current_fingerprint", side_effect=AssertionError):
            with self.assertRaises(workflow.ResumeRejected):
                takeover.resume(self.recovery_report(), 2)

        resumed = takeover.resume(self.recovery_report(inspect_files=[str(approved)]), 2)

        self.assertEqual(resumed["lifecycle"], "active")
        self.assertIn("not carried", resumed["approval"])

        result = takeover.record(json.dumps(summary(next_step="Install the runtime")), 3)

        self.assertEqual(result["revision"], 4)
        self.assertTrue(approved.is_file())

    def test_resume_rejects_manual_drift_in_approved_files(self) -> None:
        approved, entry = self.approved_entry()

        self.store.record(json.dumps(summary(approved_files=[entry])), 0)
        self.store.pause(1)

        approved.write_text("edited by hand while paused", encoding="utf-8")

        with self.assertRaises(workflow.ResumeRejected) as rejected:
            self.store.resume(self.recovery_report(inspect_files=[str(approved)]), 2)

        self.assertEqual(rejected.exception.changes["approved_files"], [str(approved)])
        self.assertEqual(self.store.status()["lifecycle"], "paused")
        self.assertEqual(self.store.status()["revision"], 2)

        # A missing approved file is drift too.
        approved.unlink()

        with self.assertRaises(workflow.ResumeRejected):
            self.store.resume(self.recovery_report(inspect_files=[str(approved)]), 2)

    def test_resume_rejects_changed_hardware_evidence(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        self.store.pause(1)

        with self.assertRaises(workflow.ResumeRejected) as rejected:
            self.store.resume(self.recovery_report(hardware=["A different machine"]), 2)

        changes = rejected.exception.changes["hardware"]

        self.assertTrue(any("no longer observed" in item for item in changes))
        self.assertTrue(any("newly observed" in item for item in changes))
        self.assertEqual(self.store.status()["lifecycle"], "paused")

    def test_changed_requirements_need_a_replacement_before_resume(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        self.store.pause(1)

        with self.assertRaises(workflow.ResumeRejected):
            self.store.resume(self.recovery_report(requirements=["A new constraint"]), 2)

        corrected = summary(
            requirements=["A new constraint"],
            plan=["Re-derive the plan for the new constraint"],
            completed_steps=[],
        )

        replaced = self.store.replace(json.dumps(corrected), 2)

        self.assertEqual(replaced["superseded"], 2)
        self.assertEqual(replaced["lifecycle"], "paused")
        self.assertEqual(self.store.status()["summary"]["requirements"], ["A new constraint"])

        resumed = self.store.resume(self.recovery_report(requirements=["A new constraint"]), 3)

        self.assertEqual(resumed["lifecycle"], "active")

        # The superseded baseline stays readable as history.
        with closing(sqlite3.connect(self.store.database)) as db:
            rows = db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0]

        self.assertEqual(rows, 2)

    def test_replace_while_active_supersedes_the_baseline(self) -> None:
        self.store.record(json.dumps(summary()), 0)

        replaced = self.store.replace(json.dumps(summary(next_step="A corrected step")), 1)

        self.assertEqual(replaced["superseded"], 1)
        self.assertEqual(replaced["lifecycle"], "active")
        self.assertEqual(self.store.status()["summary"]["next_step"], "A corrected step")

        with closing(sqlite3.connect(self.store.database)) as db:
            rows = db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0]
            kinds = [row[0] for row in db.execute("SELECT kind FROM transitions ORDER BY revision")]

        self.assertEqual(rows, 2)
        self.assertEqual(kinds, ["replace"])

    def test_cancel_is_terminal_and_leaves_reads_available(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        self.store.pause(1)

        cancelled = self.store.cancel(2, reason="The owner abandoned the workflow")

        self.assertEqual(cancelled["lifecycle"], "cancelled")

        for action in (
            lambda: self.store.record(json.dumps(summary()), 3),
            lambda: self.store.pause(3),
            lambda: self.store.resume(self.recovery_report(), 3),
            lambda: self.store.replace(json.dumps(summary()), 3),
            lambda: self.store.cancel(3),
        ):
            with self.assertRaises(workflow.WorkflowError):
                action()

        status = self.store.status()

        self.assertEqual(status["lifecycle"], "cancelled")
        self.assertEqual(status["summary"], summary())
        self.assertEqual(self.store.handoff()["lifecycle"], "cancelled")

    def test_duplicate_and_out_of_order_transitions_are_rejected(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        self.store.pause(1)

        with self.assertRaises(workflow.WorkflowError):
            self.store.pause(2)

        self.store.resume(self.recovery_report(), 2)

        with self.assertRaises(workflow.WorkflowError):
            self.store.resume(self.recovery_report(), 3)

        self.store.cancel(3)

        with self.assertRaises(workflow.WorkflowError):
            self.store.cancel(4)

    def test_interrupted_transitions_leave_no_partial_state(self) -> None:
        self.store.record(json.dumps(summary()), 0)

        with patch.object(workflow, "_set_state", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.store.pause(1)

        status = self.store.status()

        self.assertEqual(status["lifecycle"], "active")
        self.assertEqual(status["revision"], 1)

        with closing(sqlite3.connect(self.store.database)) as db:
            rows = db.execute("SELECT COUNT(*) FROM transitions").fetchone()[0]

        self.assertEqual(rows, 0)

        self.store.pause(1)

        with patch.object(workflow, "_insert_transition", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.store.resume(self.recovery_report(), 2)

        status = self.store.status()

        self.assertEqual(status["lifecycle"], "paused")
        self.assertEqual(status["revision"], 2)

    def test_lifecycle_writes_respect_stale_revisions(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        first = workflow.CheckpointStore(self.state)
        second = workflow.CheckpointStore(self.state)

        first.pause(1)

        with self.assertRaises(workflow.StaleRevision):
            second.pause(1)

        self.assertEqual(second.status()["revision"], 2)

    def test_invalid_recovery_report_changes_nothing(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        self.store.pause(1)

        for raw in (
            "{not json",
            "[]",
            json.dumps({"hardware": summary()["hardware"]}),
            json.dumps({"hardware": summary()["hardware"], "requirements": [], "extra": 1}),
        ):
            with self.subTest(raw=raw), self.assertRaises(workflow.WorkflowError):
                self.store.resume(raw, 2)

        status = self.store.status()

        self.assertEqual(status["lifecycle"], "paused")
        self.assertEqual(status["revision"], 2)

    def test_approved_files_need_absolute_path_and_digest_entries(self) -> None:
        for value in (
            ["approved.txt#" + "0" * 64],
            ["/abs/file#not-a-digest"],
            ["/abs/file#"],
            ["/abs/file"],
        ):
            with self.subTest(value=value), self.assertRaises(workflow.WorkflowError):
                workflow.parse_summary(json.dumps(summary(approved_files=value)))

        entry = "/abs/file#" + "0" * 64
        parsed = workflow.parse_summary(json.dumps(summary(approved_files=[entry])))

        self.assertEqual(parsed["approved_files"], [entry])
        self.assertNotIn("approved_files", workflow.parse_summary(json.dumps(summary())))

    def test_old_store_migrates_and_keeps_its_history(self) -> None:
        old_state = self.home / "old-state"
        old_state.mkdir(mode=0o700)
        (old_state / "checkpoints.db").touch(mode=0o600)

        stored = json.dumps(summary(), ensure_ascii=False, sort_keys=True)
        stamp = "2026-01-01T00:00:00+00:00"

        with closing(sqlite3.connect(old_state / "checkpoints.db")) as db:
            db.executescript(
                "CREATE TABLE meta (id INTEGER PRIMARY KEY CHECK (id = 1),"
                "revision INTEGER NOT NULL, goal TEXT, created TEXT NOT NULL);"
                "CREATE TABLE checkpoints (revision INTEGER PRIMARY KEY,"
                "created TEXT NOT NULL, summary TEXT NOT NULL);"
            )
            db.execute("INSERT INTO meta VALUES (1, 1, ?, ?)", (summary()["goal"], stamp))
            db.execute("INSERT INTO checkpoints VALUES (1, ?, ?)", (stamp, stored))
            db.commit()

        old_store = workflow.CheckpointStore(old_state)
        status = old_store.status()

        self.assertEqual(status["lifecycle"], "active")
        self.assertEqual(status["revision"], 1)
        self.assertEqual(status["summary"], summary())
        self.assertIsNone(status["last_transition"])

        old_store.pause(1)

        self.assertEqual(old_store.status()["lifecycle"], "paused")

    def test_failed_action_survives_the_pause_and_resume(self) -> None:
        self.store.record(
            json.dumps(
                summary(
                    changes=["Copied the profile into the private directory"],
                    blockers=["Install failed: the runtime archive was missing"],
                    next_step="Re-run the install later",
                )
            ),
            0,
        )
        self.store.pause(1)

        resumed = self.store.resume(self.recovery_report(), 2)

        self.assertEqual(resumed["lifecycle"], "active")

        recorded = self.store.status()["summary"]

        self.assertIn("Install failed", recorded["blockers"][0])
        self.assertEqual(recorded["next_step"], "Re-run the install later")
