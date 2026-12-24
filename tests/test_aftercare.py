"""Offline aftercare tests: read-only diagnosis, privacy and proof of no mutation."""

import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab import aftercare, deploy, workflow

REQUIREMENTS = ["Keep all data on the local machine"]
MANAGED_KEYS = (*deploy.FILES, "cli", "policy", "config")


def summary(**overrides: object) -> dict:
    """Return one valid summary with the given fields replaced."""

    base = {
        "goal": "Run a private coding assistant on this machine",
        "requirements": list(REQUIREMENTS),
        "plan": ["Install the runtime, then verify discovery"],
        "hardware": ["One Linux host with a dedicated GPU"],
        "decisions": [],
        "changes": [],
        "rejections": [],
        "blockers": [],
        "evidence": [],
        "acceptance_criteria": ["A short approved prompt receives a reply"],
        "completed_steps": [],
        "next_step": "Install the runtime on the approved host",
    }
    base.update(overrides)

    return base


def fingerprint_tree(directory: Path) -> dict[str, str]:
    """Hash every file under a directory so any mutation becomes visible."""

    files = {}

    for path in sorted(directory.rglob("*")):
        if path.is_file():
            files[str(path.relative_to(directory))] = hashlib.sha256(path.read_bytes()).hexdigest()

    return files


class AftercareTestBase(unittest.TestCase):
    """Shared disposable home and in-process CLI runner."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.state = self.home / "state" / "lab-workflow"

    def run_report(self, *args: str, state: Path | None = None, home: Path | None = None) -> dict:
        """Run one report in-process and return its parsed JSON."""

        argv = [
            "lab.aftercare",
            "--state",
            str(state or self.state),
            "--home",
            str(home or self.home),
            *args,
        ]
        output = io.StringIO()
        errors = io.StringIO()

        with (
            patch("sys.argv", argv),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            aftercare.main()

        return json.loads(output.getvalue())


class MissingStore(AftercareTestBase):
    """A report without a store stays useful and creates nothing."""

    def test_missing_store_is_reported_and_never_created(self) -> None:
        report = self.run_report()

        self.assertFalse(report["workflow"]["available"])
        self.assertNotIn(str(self.state), json.dumps(report))
        self.assertFalse(self.state.exists())
        self.assertTrue(any("lab.workflow init" in step for step in report["next_steps"]))

    def test_report_shape_and_offline_defaults(self) -> None:
        report = self.run_report()

        self.assertEqual(report["mode"], "read-only")
        self.assertTrue(report["offline"])
        self.assertIsNone(report["client"])
        self.assertIsNone(report["symptom"])
        self.assertIsNone(report["diagnosis"])
        self.assertIn("No live verification", report["notice"])
        self.assertTrue(
            any("--symptom" in step for step in report["next_steps"]),
            "A report without a symptom should hint at --symptom.",
        )

    def test_default_directory_comes_from_the_workflow_module(self) -> None:
        default = self.home / "state" / "default"

        with patch("lab.workflow.default_state_dir", return_value=default):
            report = aftercare.build_report(None, None, self.home, False)

        self.assertFalse(report["workflow"]["available"])
        self.assertNotIn(str(default), json.dumps(report))


class NoMutation(AftercareTestBase):
    """Reading a store must leave every byte and every file alone."""

    def setUp(self) -> None:
        super().setUp()
        store = workflow.CheckpointStore(self.state)
        store.init()
        store.record(json.dumps(summary()), 0)

    def test_report_leaves_the_store_untouched(self) -> None:
        before = fingerprint_tree(self.home)

        report = self.run_report("--symptom", "slow", "--check-client")

        self.assertTrue(report["workflow"]["available"])
        self.assertEqual(fingerprint_tree(self.home), before)

    def test_legacy_store_is_read_without_migration(self) -> None:
        legacy = self.home / "state" / "legacy"
        legacy.mkdir(mode=0o700)
        legacy.chmod(0o700)
        database = legacy / "checkpoints.db"

        db = sqlite3.connect(database)

        try:
            db.executescript(
                "CREATE TABLE meta ("
                "id INTEGER PRIMARY KEY CHECK (id = 1),"
                "revision INTEGER NOT NULL, goal TEXT, created TEXT NOT NULL);"
                "CREATE TABLE checkpoints ("
                "revision INTEGER PRIMARY KEY,"
                "created TEXT NOT NULL, summary TEXT NOT NULL);"
            )
            db.execute(
                "INSERT INTO meta VALUES (1, 1, ?, '2026-01-01T00:00:00+00:00')",
                (summary()["goal"],),
            )
            db.execute(
                "INSERT INTO checkpoints VALUES (1, '2026-01-01T00:00:00+00:00', ?)",
                (json.dumps(summary()),),
            )
            db.commit()
        finally:
            db.close()

        database.chmod(0o600)
        before = fingerprint_tree(legacy)

        report = self.run_report(state=legacy)

        workflow_state = report["workflow"]

        self.assertTrue(workflow_state["available"])
        self.assertEqual(workflow_state["lifecycle"], "active")
        self.assertEqual(workflow_state["revision"], 1)
        self.assertNotIn("updated", workflow_state)
        self.assertEqual(fingerprint_tree(legacy), before)

        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            tables = {
                row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }

        self.assertEqual(tables, {"meta", "checkpoints"})


class CompletionClassification(AftercareTestBase):
    """Counts distinguish verified, declined, unfinished and stale without text."""

    def setUp(self) -> None:
        super().setUp()
        self.checklist = [
            {
                "item": "Real inference",
                "state": "verified",
                "live": True,
                "evidence": "A short approved prompt returned a reply",
            },
            {
                "item": "Interface",
                "optional": True,
                "state": "pending",
                "next_step": "Ask which interface to verify",
            },
            {
                "item": "Away access",
                "optional": True,
                "state": "declined",
                "evidence": "The owner declined away verification",
            },
            {
                "item": "Editor polish",
                "optional": True,
                "state": "blocked",
                "evidence": "Waits on a compatible runtime",
                "next_step": "Ask the owner whether to retry after the update",
            },
        ]
        self.store = workflow.CheckpointStore(self.state)
        self.store.init()
        self.store.record(json.dumps(self.record(REQUIREMENTS)), 0)

    def record(self, requirements: list[str]) -> dict:
        """Return one summary around the shared checklist."""

        completion = {"checklist": self.checklist, "scope": list(REQUIREMENTS)}

        return summary(requirements=list(requirements), completion=completion)

    def test_counts_distinguish_states_without_copying_text(self) -> None:
        report = self.run_report()
        completion = report["workflow"]["completion"]

        self.assertTrue(completion["recorded"])
        self.assertFalse(completion["complete"])
        self.assertFalse(completion["stale"])
        self.assertEqual(completion["verified"], 1)
        self.assertEqual(completion["declined"], 1)
        self.assertEqual(completion["unfinished"], 2)

        text = json.dumps(report)

        for private in (
            summary()["goal"],
            "Editor polish",
            "A short approved prompt returned a reply",
            "Ask which interface to verify",
        ):
            self.assertNotIn(private, text)

        self.assertTrue(any("unfinished" in step for step in report["next_steps"]))

    def test_scope_change_marks_completion_stale(self) -> None:
        widened = REQUIREMENTS + ["Keep inference off the public internet"]
        self.store.replace(json.dumps(self.record(widened)), 1)

        report = self.run_report()

        self.assertTrue(report["workflow"]["completion"]["stale"])
        self.assertTrue(any("stale" in step for step in report["next_steps"]))

    def test_missing_checklist_is_reported_as_unrecorded(self) -> None:
        other = self.home / "state" / "no-checklist"
        store = workflow.CheckpointStore(other)
        store.init()
        store.record(json.dumps(summary()), 0)

        report = self.run_report(state=other)

        self.assertFalse(report["workflow"]["completion"]["recorded"])
        self.assertTrue(any("No completion checklist" in step for step in report["next_steps"]))


class Lifecycle(AftercareTestBase):
    """Paused and cancelled workflows stay closed and gain explicit next steps."""

    def setUp(self) -> None:
        super().setUp()
        store = workflow.CheckpointStore(self.state)
        store.init()
        store.record(json.dumps(summary()), 0)
        self.store = store

    def test_paused_workflow_needs_explicit_resume(self) -> None:
        self.store.pause(1, "the owner stepped away")

        report = self.run_report()

        self.assertEqual(report["workflow"]["lifecycle"], "paused")
        self.assertTrue(
            any("Resume needs a recovery report" in step for step in report["next_steps"])
        )

    def test_cancelled_workflow_is_terminal(self) -> None:
        self.store.cancel(1, "replaced by another store")

        report = self.run_report()

        self.assertEqual(report["workflow"]["lifecycle"], "cancelled")
        self.assertTrue(any("new store" in step for step in report["next_steps"]))


class SymptomGuidance(AftercareTestBase):
    """Every symptom maps to checks, recovery and re-verification."""

    def test_every_symptom_has_diagnosis_recovery_and_reverification(self) -> None:
        for name in aftercare.SYMPTOMS:
            with self.subTest(symptom=name):
                report = self.run_report("--symptom", name)
                diagnosis = report["diagnosis"]

                self.assertEqual(report["symptom"], name)
                self.assertIsNotNone(diagnosis)
                self.assertEqual(set(diagnosis), {"checks", "recovery", "reverify"})

                for section in ("checks", "recovery", "reverify"):
                    self.assertTrue(diagnosis[section])
                    self.assertTrue(all(item.strip() for item in diagnosis[section]))

                for step in diagnosis["recovery"] + diagnosis["reverify"]:
                    self.assertIn(step, report["next_steps"])

    def test_unknown_symptom_is_rejected_by_the_parser(self) -> None:
        with self.assertRaises(SystemExit) as exit_request:
            self.run_report("--symptom", "teleport")

        self.assertEqual(exit_request.exception.code, 2)


class ClientInspection(AftercareTestBase):
    """Managed client findings appear only when the owner asks."""

    def make_home(
        self, *, manifest: dict | None, pending: bool = False, busy: bool = False
    ) -> Path:
        home = self.home / "client-home"
        state = home / ".local/state/local-llm-lab/opencode"
        state.mkdir(parents=True)

        if manifest is not None:
            (state / "current.json").write_text(json.dumps(manifest))

        if pending:
            (state / "pending.json").write_text("{}")

        if busy:
            (home / ".local/state/oc-hybrid").mkdir()
            (home / ".local/state/oc-hybrid/running").write_text("")

        return home

    def manifest(self) -> dict:
        """Return one deployment record whose files all differ from disk."""

        return {
            "before": {},
            "after": {key: "0" * 64 for key in MANAGED_KEYS},
            "modes": {},
            "backup": "123",
            "instructions": "",
            "version": "1.0.0",
            "operation": "install",
            "previous_hash": None,
        }

    def test_client_inspection_is_opt_in(self) -> None:
        home = self.make_home(manifest={"after": {}}, pending=True)

        default = self.run_report(home=home)
        inspected = self.run_report("--check-client", home=home)

        self.assertIsNone(default["client"])
        self.assertTrue(inspected["client"]["unfinished_transaction"])

    def test_unmanaged_and_missing_homes_stay_readable(self) -> None:
        empty = self.make_home(manifest=None)
        report = self.run_report("--check-client", home=empty)

        self.assertTrue(report["client"]["available"])
        self.assertFalse(report["client"]["managed"])
        self.assertTrue(any("No managed client" in step for step in report["next_steps"]))

        report = self.run_report("--check-client", home=self.home / "nowhere")

        self.assertFalse(report["client"]["managed"])

    def test_drift_and_missing_files_are_listed(self) -> None:
        home = self.make_home(manifest=self.manifest())

        client = self.run_report("--check-client", home=home)["client"]

        self.assertTrue(client["managed"])
        self.assertEqual(client["drift"], list(MANAGED_KEYS))
        self.assertEqual(client["missing_files"], list(MANAGED_KEYS))

    def test_first_install_can_be_interrupted_before_manifest(self) -> None:
        home = self.make_home(manifest=None, pending=True)
        report = self.run_report("--check-client", "--symptom", "login", home=home)
        self.assertTrue(report["client"]["unfinished_transaction"])
        self.assertIn("lab.update recover", " ".join(report["next_steps"]))
        self.assertNotIn(report["diagnosis"]["recovery"][0], report["next_steps"])

    def test_missing_dependencies_are_names_only(self) -> None:
        home = self.make_home(manifest=self.manifest())
        with patch("lab.aftercare.shutil.which", return_value=None):
            report = self.run_report("--check-client", home=home)
        self.assertEqual(report["client"]["missing_dependencies"], ["node", "opencode"])

    def test_busy_marker_asks_to_wait(self) -> None:
        home = self.make_home(manifest=self.manifest(), pending=True, busy=True)

        report = self.run_report("--check-client", home=home)

        self.assertTrue(report["client"]["busy"])
        self.assertTrue(any("wait for it to finish" in step for step in report["next_steps"]))

    def test_unreadable_record_is_reported_without_crash(self) -> None:
        home = self.make_home(manifest=None)
        (home / ".local/state/local-llm-lab/opencode/current.json").write_text("{not json")

        report = self.run_report("--check-client", home=home)

        self.assertFalse(report["client"]["available"])
        self.assertTrue(any("lab.deploy status" in step for step in report["next_steps"]))


class NoSideEffects(unittest.TestCase):
    """The report never executes processes or contacts the network."""

    def test_report_never_executes_processes(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()

        argv = [
            "lab.aftercare",
            "--state",
            str(home / "missing-state"),
            "--home",
            str(home / "missing-home"),
            "--symptom",
            "oom",
        ]
        output = io.StringIO()

        with (
            patch("sys.argv", argv),
            patch("subprocess.run", side_effect=AssertionError("no shell")),
            patch("subprocess.Popen", side_effect=AssertionError("no shell")),
            patch("socket.socket", side_effect=AssertionError("no network")),
            redirect_stdout(output),
        ):
            aftercare.main()

        report = json.loads(output.getvalue())

        self.assertTrue(report["offline"])
        self.assertEqual(report["diagnosis"]["reverify"], aftercare.SYMPTOMS["oom"]["reverify"])


if __name__ == "__main__":
    unittest.main()
