"""Offline checkpoint tests using disposable homes, stale edits and invalid input."""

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
