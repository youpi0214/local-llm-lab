"""Offline newcomer journey: route links, prompt to recovery, declines, stale states, aftercare."""

import json
import tempfile
import unittest
from pathlib import Path

from lab import aftercare, guide, workflow
from scripts.check_docs import Audit

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ["Keep all data on the local machine"]
WIDENED = REQUIREMENTS + ["Keep inference off the public internet"]
TASK_GUIDE = "docs/agent-paths.md"
ROUTE_FILES = (ROOT / "AGENTS.md", ROOT / "docs" / "agent-paths.md", ROOT / "README.md")


def summary(**overrides: object) -> dict:
    """Return one valid synthetic summary with the given fields replaced."""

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


def entry(item: str, state: str, optional: bool = False, **extra: object) -> dict:
    """Return one synthetic completion entry with the given fields."""

    result = {"item": item, "optional": optional, "state": state}

    if state == "verified":
        result["live"] = True

    result.update(extra)

    return result


def checklist(*entries: dict, scope: list[str] | None = None) -> dict:
    """Return one completion object around the given synthetic entries."""

    recorded = REQUIREMENTS if scope is None else scope

    return {"checklist": list(entries), "scope": list(recorded)}


def facts_json(**overrides: object) -> str:
    """Return one realistic synthetic facts document with overrides applied."""

    document = {
        "engine": "ollama",
        "model": "qwen3:8b",
        "os": "linux",
        "service_manager": "systemd",
        "ui": "web",
        "remote": "tailscale",
        "devices": ["computer", "phone"],
        "tools": ["terminal", "code-editor"],
        "declined": [],
    }
    document.update(overrides)

    return json.dumps(document)


class RouteLinks(unittest.TestCase):
    """The documented route resolves: files, heading anchors and lab commands."""

    def test_route_files_audit_clean(self) -> None:
        audit = Audit(ROOT)

        for path in ROUTE_FILES:
            with self.subTest(path=path.name):
                audit.check(path)

        self.assertEqual(audit.errors, [])
        self.assertGreater(audit.links, 20)

    def test_guide_links_the_campaign_sections_and_back(self) -> None:
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        campaigns = (ROOT / "docs" / "agent-paths.md").read_text(encoding="utf-8")

        self.assertIn(TASK_GUIDE, agents)
        self.assertIn("../AGENTS.md", campaigns)

        for heading in (
            "## Keep reference material separate",
            "## First steps on every campaign return",
            "## Temperature choice for both paths",
            "## Path A · Reproduce the server",
            "## Path B · Tune for the owner's machine",
        ):
            with self.subTest(heading=heading):
                self.assertIn(heading, campaigns)

    def test_route_offers_the_shortest_and_staged_paths(self) -> None:
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

        for marker in (
            "## Documentation route",
            "A server already works",
            "lab.start --profile client --existing",
            "Fresh setup",
            "Troubleshooting",
            "Maintenance",
            "### On-demand triggers",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, agents)

    def test_central_rules_stay_in_the_guide(self) -> None:
        agents = " ".join((ROOT / "AGENTS.md").read_text(encoding="utf-8").split())

        for obligation in (
            "## Onboarding contract",
            "## Recover after an interruption",
            "## Checkpoint workflow and tangent recovery",
            "## Code and privacy",
            "## Releases",
            "Ask one question at a time",
            "Never assume past permission",
            "Never auto-resume paused, cancelled or replaced work",
            "Never carry approval across a pause or a handoff",
            "The `cancel` command is terminal",
        ):
            with self.subTest(obligation=obligation):
                self.assertIn(obligation, agents)


class StablePromptJourney(unittest.TestCase):
    """One synthetic newcomer session through the documented route."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.state = self.home / "state" / "lab-workflow"
        self.store = workflow.CheckpointStore(self.state)
        self.store.init()

    def recovery_report(self, **overrides: object) -> str:
        """Return one recovery report restating the recorded synthetic evidence."""

        report = {
            "hardware": summary()["hardware"],
            "requirements": summary()["requirements"],
        }
        report.update(overrides)

        return json.dumps(report)

    def test_prompt_reaches_the_guide_and_the_first_checkpoint(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

        self.assertIn("Read and follow AGENTS.md first", readme)
        self.assertIn("## Onboarding contract", agents)

        self.store.record(json.dumps(summary()), 0)
        status = self.store.status()

        self.assertEqual(status["lifecycle"], "active")
        self.assertEqual(status["revision"], 1)
        self.assertEqual(status["goal"], summary()["goal"])

    def test_interruption_recovers_without_inherited_permission(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        self.store.pause(1, reason="The owner stepped away")

        handoff = self.store.handoff()
        notes = " ".join(handoff["resume"])

        self.assertEqual(handoff["lifecycle"], "paused")
        self.assertIn("AGENTS.md", notes)
        self.assertIn("Never auto-resume paused, cancelled or replaced work", notes)

        takeover = workflow.CheckpointStore(self.state)

        self.assertEqual(takeover.status()["lifecycle"], "paused")

        with self.assertRaises(workflow.WorkflowError):
            takeover.record(json.dumps(summary(next_step="Ignore the pause")), 2)

        resumed = takeover.resume(self.recovery_report(), 2)

        self.assertEqual(resumed["lifecycle"], "active")
        self.assertIn("not carried", resumed["approval"])

    def test_requirement_change_needs_a_corrected_baseline(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        self.store.pause(1)

        with self.assertRaises(workflow.ResumeRejected) as rejected:
            self.store.resume(self.recovery_report(requirements=["A new constraint"]), 2)

        self.assertIn("stale", str(rejected.exception))

        corrected = summary(
            requirements=["A new constraint"],
            plan=["Re-derive the plan for the new constraint"],
            completed_steps=[],
        )
        replaced = self.store.replace(json.dumps(corrected), 2)

        self.assertEqual(replaced["lifecycle"], "paused")

        resumed = self.store.resume(self.recovery_report(requirements=["A new constraint"]), 3)

        self.assertEqual(resumed["lifecycle"], "active")
        self.assertEqual(self.store.status()["summary"]["requirements"], ["A new constraint"])

    def test_declines_are_independent_and_real_inference_stays_required(self) -> None:
        inference = entry(
            "Real inference", "verified", evidence="A synthetic reply returned from the model"
        )
        interface = entry(
            "Interface", "declined", optional=True, evidence="The owner declined the interface"
        )
        away = entry(
            "Away access", "declined", optional=True, evidence="The owner declined away access"
        )
        recorded = summary(completion=checklist(inference, interface, away))
        self.store.record(json.dumps(recorded), 0)

        report = self.store.status()["completion"]

        self.assertTrue(report["complete"])
        self.assertEqual(
            [item["item"] for item in report["declined"]], ["Interface", "Away access"]
        )

        refused = entry("Real inference", "declined", evidence="The owner said no")

        with self.assertRaises(workflow.WorkflowError):
            self.store.record(json.dumps(summary(completion=checklist(refused))), 1)

        self.assertEqual(self.store.status()["revision"], 1)

        guide_text = guide.render_guide(guide.parse_facts(facts_json(declined=["interface"])))

        self.assertNotIn("Open your chat interface", guide_text)
        self.assertIn("connect through tailscale", guide_text)

        away_guide = guide.render_guide(guide.parse_facts(facts_json(declined=["remote-access"])))

        self.assertIn("Away access is not part of this setup", away_guide)
        self.assertNotIn("connect through tailscale", away_guide)

    def test_stale_blocked_and_verified_states_stay_distinct(self) -> None:
        done = entry("Real inference", "verified", evidence="A synthetic reply returned")
        choices = [
            entry(item, "declined", optional=True, evidence="The owner explicitly declined")
            for item in ("Interface", "Away access")
        ]
        self.store.record(json.dumps(summary(completion=checklist(done, *choices))), 0)

        self.assertTrue(self.store.status()["completion"]["complete"])

        widened = summary(requirements=WIDENED, completion=checklist(done, *choices))
        self.store.record(json.dumps(widened), 1)

        report = self.store.status()["completion"]

        self.assertTrue(report["stale"])
        self.assertFalse(report["complete"])

        pending = entry("Editor integration", "pending", next_step="Ask which interface to verify")
        blocked = entry(
            "Phone use",
            "blocked",
            evidence="Waits on an authorized device",
            next_step="Arrange the device",
        )
        rederived = summary(
            requirements=WIDENED,
            completion=checklist(done, pending, blocked, *choices, scope=WIDENED),
        )
        self.store.record(json.dumps(rederived), 2)

        report = self.store.status()["completion"]

        self.assertFalse(report["stale"])
        self.assertFalse(report["complete"])

        states = {item["item"]: item["state"] for item in report["unfinished"]}

        self.assertEqual(states["Editor integration"], "pending")
        self.assertEqual(states["Phone use"], "blocked")
        self.assertEqual([item["item"] for item in report["verified"]], ["Real inference"])

    def test_aftercare_reads_the_journey_without_mutating_it(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        self.store.pause(1, reason="The owner asked a question")

        paused = aftercare.build_report("interrupted-setup", self.state, self.home, False)

        self.assertEqual(paused["mode"], "read-only")
        self.assertEqual(paused["workflow"]["lifecycle"], "paused")
        self.assertTrue(
            any("Resume needs a recovery report" in step for step in paused["next_steps"])
        )
        self.assertTrue(paused["diagnosis"]["checks"])
        self.assertNotIn(summary()["goal"], json.dumps(paused))

        self.store.resume(self.recovery_report(), 2)
        self.store.cancel(3, reason="The owner closed the workflow")

        cancelled = aftercare.build_report(None, self.state, self.home, False)

        self.assertEqual(cancelled["workflow"]["lifecycle"], "cancelled")
        self.assertTrue(any("new store" in step for step in cancelled["next_steps"]))
        self.assertEqual(self.store.status()["revision"], 4)

    def test_cancellation_is_terminal_and_reads_stay_available(self) -> None:
        self.store.record(json.dumps(summary()), 0)
        cancelled = self.store.cancel(1, reason="The owner abandoned the workflow")

        self.assertEqual(cancelled["lifecycle"], "cancelled")

        for action in (
            lambda: self.store.record(json.dumps(summary()), 2),
            lambda: self.store.pause(2),
            lambda: self.store.resume(self.recovery_report(), 2),
            lambda: self.store.replace(json.dumps(summary()), 2),
            lambda: self.store.cancel(2),
        ):
            with self.assertRaises(workflow.WorkflowError):
                action()

        self.assertEqual(self.store.status()["lifecycle"], "cancelled")
        self.assertEqual(self.store.status()["summary"], summary())
        self.assertEqual(self.store.handoff()["lifecycle"], "cancelled")


if __name__ == "__main__":
    unittest.main()
