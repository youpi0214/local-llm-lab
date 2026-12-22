"""Validate optional capability planning without invoking any integration."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import tooling

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "hardware"


class ToolPlanning(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def plan(self, *args: str) -> dict:
        parsed = tooling.build_parser().parse_args(args)
        return tooling.report(parsed)

    def test_questions_and_simulation_are_offline(self) -> None:
        with patch.object(tooling, "discover", side_effect=AssertionError):
            self.assertIn("questions", self.plan())
            for workload, profile in tooling.WORKLOADS.items():
                result = self.plan(
                    "--simulate", str(FIXTURES / "cpu-only.json"), "--workload", workload
                )
                self.assertEqual(result["profile"], profile)
                self.assertEqual(result["inventory"], {"git": ["PATH/git"]})

            with self.assertRaises(ValueError):
                self.plan(
                    "--simulate", str(FIXTURES / "cpu-only.json"), "--opencode-dir", str(self.root)
                )

    def test_every_profile_has_a_purpose_and_alternative(self) -> None:
        for profile, choices in tooling.PROFILES.items():
            result = self.plan("--simulate", str(FIXTURES / "cpu-only.json"), "--profile", profile)
            self.assertEqual(tuple(item["capability"] for item in result["plan"]), choices)
            for item in result["plan"]:
                self.assertTrue(item["purpose"] and item["alternative"])
                if item["capability"] in tooling.EXTERNAL:
                    self.assertEqual(item["action"], "hold")

    def test_configuration_contents_never_enter_the_report(self) -> None:
        config = {
            "mcp": {
                "servers": {
                    "context7": {"headers": {"key": "secret-value"}},
                    "github": {"enabled": False},
                    "private-name": {"args": ["secret-value"]},
                }
            }
        }
        (self.root / "opencode.json").write_text(json.dumps(config))
        plugin = self.root / "plugins" / "progress-guard"
        plugin.mkdir(parents=True)
        (plugin / "index.ts").write_text("secret-value")
        with patch.object(
            tooling, "discover", return_value={"tools": ["opencode", "docker", "podman"]}
        ):
            report = self.plan(
                "--inspect", "--opencode-dir", str(self.root), "--have", "language-server"
            )

        self.assertEqual(
            report["inventory"],
            {
                "containers": ["PATH/docker", "PATH/podman"],
                "progress-guard": ["plugin/progress-guard"],
                "documentation": ["mcp/context7"],
                "language-server": ["owner"],
            },
        )
        for value in ("secret-value", "private-name", str(self.root)):
            self.assertNotIn(value, json.dumps(report))

    def test_configuration_is_opt_in(self) -> None:
        with (
            patch.object(tooling, "configured", side_effect=AssertionError),
            patch.object(tooling, "discover", return_value={"tools": ["gh"]}),
        ):
            result = self.plan("--inspect", "--privacy", "external-review")
            self.assertEqual(result["plan"][2]["action"], "verify-existing")
            with self.assertRaises(ValueError):
                self.plan("--inspect", "--agent", "other", "--opencode-dir", str(self.root))

    def test_host_agent_and_budget_gates(self) -> None:
        args = ["--inspect", "--profile", "advanced-agent", "--privacy", "external-review"]
        with patch.object(tooling, "discover", return_value={"os": "Windows", "ram_mib": 4096}):
            plan = {x["capability"]: x for x in self.plan(*args, "--agent", "other")["plan"]}
        self.assertEqual(len(plan["browser"]["checks"]), 2)
        self.assertEqual(len(plan["hybrid"]["checks"]), 2)
        self.assertEqual(plan["progress-guard"]["action"], "hold")

        with patch.object(tooling, "discover", return_value={"os": "Linux", "ram_mib": 16000}):
            result = self.plan(*args, "--agent", "opencode", "--budget", "existing-plan")
        self.assertEqual(result["plan"][-1]["action"], "discuss")

    def test_privacy_first_excludes_network_tools(self) -> None:
        result = self.plan(
            "--simulate",
            str(FIXTURES / "cpu-only.json"),
            "--profile",
            "privacy-first",
            "--privacy",
            "external-review",
        )
        self.assertFalse(
            set(tooling.EXTERNAL).intersection(row["capability"] for row in result["plan"])
        )

    def test_invalid_configuration_fails_closed(self) -> None:
        (self.root / "opencode.json").write_text('{"mcp":{"servers":[]}}')
        with self.assertRaises(ValueError):
            tooling.configured(self.root)
