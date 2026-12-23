"""Offline completion-checklist tests: states, declines, evidence, scope and handoff."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab import workflow

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ["Keep all data on the local machine"]
WIDENED = REQUIREMENTS + ["Keep inference off the public internet"]


def summary(**overrides: object) -> dict:
    """Return one valid summary with the given fields replaced."""

    base = {
        "goal": "Run a private coding assistant on this machine",
        "requirements": REQUIREMENTS,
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


def entry(item: str, state: str, optional: bool = False, **extra: object) -> dict:
    """Return one checklist entry with the given fields."""

    result = {"item": item, "optional": optional, "state": state}
    if state == "verified":
        result["live"] = True

    result.update(extra)

    return result


def completion(*entries: dict, scope: list[str] | None = None) -> dict:
    """Return one completion object around the given checklist entries."""

    return {"checklist": list(entries), "scope": REQUIREMENTS if scope is None else scope}


class CompletionValidation(unittest.TestCase):
    """Strict structure for the optional completion object."""

    def test_valid_completion_round_trips(self) -> None:
        done = entry("Real inference", "verified", evidence="A real prompt returned a reply")
        declined = entry("Away access", "declined", optional=True, evidence="The owner declined")
        recorded = completion(done, declined)
        parsed = workflow.parse_summary(json.dumps(summary(completion=recorded)))

        self.assertEqual(parsed["completion"], recorded)
        self.assertEqual(list(parsed)[:12], list(workflow.FIELDS))
        self.assertEqual(list(parsed)[-1], "completion")

    def test_old_summaries_without_the_field_stay_readable(self) -> None:
        parsed = workflow.parse_summary(json.dumps(summary()))

        self.assertNotIn("completion", parsed)
        self.assertIsNone(workflow.completion_report(parsed))

    def test_unknown_and_missing_fields_are_rejected(self) -> None:
        extra = {"checklist": [], "scope": REQUIREMENTS, "notes": 1}
        no_scope = {"checklist": []}
        no_checklist = {"scope": REQUIREMENTS}

        for value in (extra, no_scope, no_checklist):
            with self.subTest(value=value), self.assertRaises(workflow.WorkflowError):
                workflow.check_completion(value)

    def test_wrong_types_are_rejected(self) -> None:
        text_checklist = {"checklist": "not a list", "scope": REQUIREMENTS}
        text_entries = {"checklist": ["not an object"], "scope": REQUIREMENTS}
        text_scope = {"checklist": [], "scope": "not a list"}
        non_boolean = completion(entry("Editor", "pending", next_step="go", optional="yes"))

        for value in ("not an object", text_checklist, text_entries, text_scope):
            with self.subTest(value=value), self.assertRaises(workflow.WorkflowError):
                workflow.check_completion(value)

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(non_boolean)

    def test_invalid_states_are_rejected(self) -> None:
        unknown = completion(entry("Real inference", "done", evidence="e"))

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(unknown)

    def test_declined_steps_must_be_optional_and_recorded(self) -> None:
        # A required step cannot be declined.
        required = completion(entry("Real inference", "declined", evidence="The owner said no"))

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(required)

        # An optional decline without the owner's recorded reason is rejected.
        silent = completion(entry("Away access", "declined", optional=True))

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(silent)

        declined = entry("Away access", "declined", optional=True, evidence="The owner declined")
        parsed = workflow.check_completion(completion(declined))

        self.assertEqual(parsed["checklist"], [declined])

    def test_verified_steps_need_evidence_and_no_next_step(self) -> None:
        silent = completion(entry("Real inference", "verified"))

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(silent)

        carried = completion(entry("Real inference", "verified", evidence="e", next_step="more"))

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(carried)

    def test_unfinished_steps_need_a_next_step(self) -> None:
        for state in ("pending", "blocked"):
            silent = completion(entry("Editor", state))

            with self.subTest(state=state), self.assertRaises(workflow.WorkflowError):
                workflow.check_completion(silent)

        pending = entry("Editor", "pending", next_step="Ask the owner")
        parsed = workflow.check_completion(completion(pending))

        self.assertEqual(parsed["checklist"], [pending])

    def test_duplicate_item_names_are_rejected(self) -> None:
        repeated = completion(
            entry("Editor", "verified", evidence="e"),
            entry("Editor", "pending", next_step="go"),
        )

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(repeated)

    def test_oversized_and_secret_like_items_are_rejected(self) -> None:
        long_item = entry("x" * (workflow.MAX_ITEM_CHARS + 1), "verified", evidence="e")

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(completion(long_item))

        secret = entry("use api_key: abc12345678", "pending", next_step="go")

        with self.assertRaises(workflow.WorkflowError):
            workflow.check_completion(completion(secret))


class CompletionStore(unittest.TestCase):
    """Durable checklist behaviour in a disposable home, across sessions."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.state = self.home / "state" / "lab-workflow"
        self.store = workflow.CheckpointStore(self.state)
        self.store.init()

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

    def record(self, payload: dict, revision: int) -> None:
        """Record one summary through the public store API."""

        self.store.record(json.dumps(payload), revision)

    def test_checklist_travels_between_sessions_through_status_and_handoff(self) -> None:
        done = entry("Real inference", "verified", evidence="A real prompt returned a reply")
        pending = entry(
            "Editor integration",
            "pending",
            optional=True,
            evidence="The owner wants the editor tool",
            next_step="Verify the editor after the runtime update",
        )
        self.record(summary(completion=completion(done, pending)), 0)

        # A second session reads the same checklist through status and handoff.
        takeover = workflow.CheckpointStore(self.state)
        status = takeover.status()
        handoff = takeover.handoff()

        self.assertEqual(status["completion"], handoff["completion"])
        self.assertFalse(status["completion"]["complete"])
        self.assertFalse(status["completion"]["stale"])

        items = status["completion"]["verified"]

        self.assertEqual([item["item"] for item in items], ["Real inference"])

        unfinished = status["completion"]["unfinished"]

        self.assertEqual(unfinished[0]["item"], "Editor integration")
        self.assertEqual(unfinished[0]["state"], "pending")
        self.assertEqual(unfinished[0]["next_step"], "Verify the editor after the runtime update")
        self.assertEqual(unfinished[0]["evidence"], "The owner wants the editor tool")

    def test_cli_status_and_handoff_print_the_completion_report(self) -> None:
        done = entry("Real inference", "verified", evidence="A real prompt returned a reply")
        payload = json.dumps(summary(completion=completion(done)))

        self.run_cli("checkpoint", "--state", str(self.state), "--expect", "0", stdin=payload)

        status = self.run_cli("status", "--state", str(self.state))
        handoff = self.run_cli("handoff", "--state", str(self.state))

        self.assertTrue(status["completion"]["recorded"])
        self.assertFalse(status["completion"]["complete"])
        self.assertEqual(
            [item["item"] for item in status["completion"]["unfinished"]],
            ["Interface", "Away access"],
        )
        self.assertEqual(handoff["completion"], status["completion"])

    def test_absent_and_empty_checklists_never_claim_completion(self) -> None:
        # An old checkpoint without the field reports no checklist at all.
        self.record(summary(), 0)

        self.assertIsNone(self.store.status()["completion"])
        self.assertIsNone(self.store.handoff()["completion"])

        # An empty checklist is recorded but unfinished.
        self.record(summary(completion=completion()), 1)
        report = self.store.status()["completion"]

        self.assertTrue(report["recorded"])
        self.assertFalse(report["complete"])
        self.assertEqual(len(report["unfinished"]), 3)

    def test_a_fully_verified_setup_with_separate_declines_is_complete(self) -> None:
        checklist = completion(
            entry("Real inference", "verified", evidence="A real prompt returned a reply"),
            entry("Interface", "verified", evidence="The interface answered a real prompt"),
            entry("Away access", "declined", optional=True, evidence="The owner declined away"),
            entry("Editor integration", "declined", optional=True, evidence="The owner passed"),
        )
        self.record(summary(completion=checklist), 0)

        report = self.store.status()["completion"]

        self.assertTrue(report["complete"])
        self.assertEqual(report["unfinished"], [])

        declined = [item["item"] for item in report["declined"]]

        self.assertEqual(declined, ["Away access", "Editor integration"])

    def test_declining_a_required_step_leaves_the_store_unchanged(self) -> None:
        refused = entry("Real inference", "declined", evidence="The owner said no")
        declined = summary(completion=completion(refused))

        with self.assertRaises(workflow.WorkflowError):
            self.record(declined, 0)

        self.assertEqual(self.store.status()["revision"], 0)
        self.assertIsNone(self.store.status()["completion"])

    def test_blocked_steps_stay_unfinished_until_their_next_step_runs(self) -> None:
        blocked = entry(
            "Editor integration",
            "blocked",
            evidence="The extension waits on a compatible runtime",
            next_step="Retry after the update",
        )
        self.record(summary(completion=completion(blocked)), 0)

        report = self.store.status()["completion"]

        self.assertFalse(report["complete"])
        self.assertEqual(report["unfinished"][0]["state"], "blocked")
        self.assertEqual(report["unfinished"][0]["next_step"], "Retry after the update")

    def test_real_reply_and_off_network_evidence_are_required(self) -> None:
        inference = entry("Real inference", "verified", evidence="Received a model reply")
        interface = entry("Interface", "declined", optional=True, evidence="Owner declined UI")
        away = entry("Away access", "verified", evidence="Authenticated mobile reply")

        for invalid in (
            dict(inference, live=False),
            dict(inference, optional=True, state="declined"),
            away,
            dict(away, off_network=False),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(workflow.WorkflowError):
                self.record(summary(completion=completion(invalid)), 0)

        self.record(summary(completion=completion(inference, interface)), 0)
        self.assertFalse(self.store.status()["completion"]["complete"])

        self.record(
            summary(completion=completion(inference, interface, dict(away, off_network=True))), 1
        )
        self.assertTrue(self.store.handoff()["completion"]["complete"])

    def test_scope_change_invalidates_recorded_verification(self) -> None:
        done = entry("Real inference", "verified", evidence="A real prompt returned a reply")
        choices = [
            entry(item, "declined", optional=True, evidence="Owner explicitly declined")
            for item in ("Interface", "Away access")
        ]
        self.record(summary(completion=completion(done, *choices)), 0)

        self.assertTrue(self.store.status()["completion"]["complete"])

        # The owner widens the scope; a carried checklist keeps the old scope.
        widened = summary(requirements=WIDENED, completion=completion(done, *choices))
        self.record(widened, 1)

        status = self.store.status()["completion"]

        self.assertTrue(status["stale"])
        self.assertFalse(status["complete"])

        items = status["verified"]

        self.assertEqual([item["item"] for item in items], ["Real inference"])

        # Re-deriving the checklist under the new scope restores completion.
        reverified = entry("Real inference", "verified", evidence="Re-verified in the new scope")
        rederived = summary(
            requirements=WIDENED, completion=completion(reverified, *choices, scope=WIDENED)
        )
        self.record(rederived, 2)

        handoff = self.store.handoff()["completion"]

        self.assertFalse(handoff["stale"])
        self.assertTrue(handoff["complete"])

    def test_a_corrected_baseline_must_rederive_before_it_can_complete(self) -> None:
        done = entry("Real inference", "verified", evidence="A real prompt returned a reply")
        self.record(summary(completion=completion(done)), 0)

        corrected = summary(
            requirements=["Keep all data off the public internet"],
            completed_steps=[],
            next_step="Re-derive the plan and the checklist",
        )
        replaced = self.store.replace(json.dumps(corrected), 1)

        self.assertEqual(replaced["superseded"], 1)
        self.assertIsNone(self.store.status()["completion"])

        new_scope = ["Keep all data off the public internet"]
        pending = entry("Real inference", "pending", next_step="Send one approved prompt")
        rederived = summary(
            requirements=new_scope,
            completed_steps=[],
            next_step="Re-verify inference under the new scope",
            completion=completion(pending, scope=new_scope),
        )
        self.record(rederived, 2)

        report = self.store.status()["completion"]

        self.assertFalse(report["stale"])
        self.assertFalse(report["complete"])

    def test_paused_and_cancelled_stores_keep_the_report_readable(self) -> None:
        pending = entry("Real inference", "pending", next_step="Send one approved prompt")
        self.record(summary(completion=completion(pending)), 0)
        self.store.pause(1, reason="The owner asked a question")

        self.assertEqual(self.store.status()["lifecycle"], "paused")
        self.assertFalse(self.store.status()["completion"]["complete"])

        self.store.cancel(2, reason="The owner closed the workflow")
        handoff = self.store.handoff()["completion"]

        self.assertEqual(self.store.status()["lifecycle"], "cancelled")
        self.assertFalse(handoff["complete"])

    def test_handoff_repeats_the_recovery_guidance(self) -> None:
        pending = entry("Real inference", "pending", next_step="Send one approved prompt")
        self.record(summary(completion=completion(pending)), 0)

        notes = " ".join(self.store.handoff()["resume"])

        self.assertIn("AGENTS.md", notes)
        self.assertIn("reread", notes.lower())
        self.assertIn("original intent", notes)
        self.assertIn("next unfinished step", notes)
        self.assertIn("Never auto-resume paused, cancelled or replaced work", notes)

    def test_synthetic_evidence_is_never_reported_as_live_completion(self) -> None:
        # The report never invents completion: an absent checklist reports
        # nothing and a checklist without finished steps stays incomplete.
        self.record(summary(), 0)

        self.assertIsNone(self.store.status()["completion"])

        pending = entry("Real inference", "pending", next_step="Send one approved prompt")
        self.record(summary(completion=completion(pending)), 1)
        report = self.store.status()["completion"]

        self.assertFalse(report["complete"])
        self.assertEqual(report["verified"], [])

        # The guide keeps the rule: simulations, rehearsals and fixtures
        # never count as live verification.
        guide = (ROOT / "docs" / "completion.md").read_text(encoding="utf-8")

        self.assertIn("never counts as live verification", guide)


if __name__ == "__main__":
    unittest.main()
