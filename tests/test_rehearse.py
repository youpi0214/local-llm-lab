"""Offline coverage for the newcomer deployment rehearsal command."""

import argparse
import io
import json
import socket
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab import deploy, rehearse


class RehearsalTests(unittest.TestCase):
    def run_demo(self) -> str:
        """Run the demo command with controlled argv and return its raw output."""

        output = io.StringIO()

        with patch("sys.argv", ["lab.rehearse"]), redirect_stdout(output):
            rehearse.main()

        return output.getvalue()

    def invoke(self) -> dict:
        """Parse the single JSON status line the demo command prints."""

        text = self.run_demo()
        lines = text.splitlines()
        self.assertEqual(len(lines), 1, "the demo must print exactly one JSON line")

        return json.loads(lines[0])

    def test_reports_documented_steps(self) -> None:
        status = self.invoke()

        self.assertEqual(status["simulation"], True)
        self.assertEqual(status["status"], "ok")
        self.assertEqual(status["steps"], list(rehearse.STEPS))

    def test_output_holds_no_paths(self) -> None:
        text = self.run_demo()
        status = json.loads(text)

        self.assertNotIn(str(Path.home()), text)
        self.assertNotIn(str(Path.cwd()), text)
        self.assertTrue(all("/" not in step for step in status["steps"]))

    def test_stays_offline_and_touches_only_temporary_homes(self) -> None:
        with (
            patch.object(Path, "home", side_effect=AssertionError("real home")),
            patch.object(subprocess, "Popen", side_effect=AssertionError("subprocess")),
            patch.object(socket, "socket", side_effect=AssertionError("network")),
        ):
            status = self.invoke()

        self.assertEqual(status["status"], "ok")

    def test_fresh_walkthrough_ends_clean(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            home.mkdir()
            client = deploy.Client(home)
            original = rehearse.seed(client)

            steps = rehearse.fresh_steps(client, original)

            self.assertEqual(steps, ["preview", "install", "status", "idempotent", "rollback"])
            self.assertEqual(client.current(), None)
            self.assertFalse(client.plugin.exists())
            self.assertFalse(client.paths["cli"].exists())
            self.assertFalse(client.paths["policy"].exists())
            self.assertEqual(client.paths["config"].read_bytes(), original)

    def test_legacy_walkthrough_refuses_adopts_and_restores(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "legacy"
            home.mkdir()
            client = deploy.Client(home)
            rehearse.seed(client)
            rehearse.simulate_legacy(client)

            self.assertEqual(client.current(), None)
            self.assertEqual(client.paths["policy"].read_bytes(), rehearse.LEGACY_POLICY)

            with self.assertRaises(ValueError):
                client.deploy(apply=True)

            steps = rehearse.legacy_steps(client)

            self.assertEqual(steps, ["legacy-simulated", "refusal", "adoption", "restoration"])
            self.assertEqual(client.paths["policy"].read_bytes(), rehearse.LEGACY_POLICY)
            self.assertEqual(client.current(), None)
            self.assertTrue(all(path.is_file() for path in client.paths.values()))

    def test_require_stops_on_unexpected_difference(self) -> None:
        rehearse.require(True, "expected value")

        with self.assertRaises(rehearse.RehearsalError):
            rehearse.require(False, "observed difference")

    def test_main_reports_failure_without_paths(self) -> None:
        output = io.StringIO()
        failure = rehearse.RehearsalError("observed difference")

        with (
            patch("sys.argv", ["lab.rehearse"]),
            patch.object(rehearse, "rehearse", side_effect=failure),
            redirect_stdout(output),
            self.assertRaises(SystemExit) as exit_request,
        ):
            rehearse.main()

        self.assertEqual(exit_request.exception.code, 1)
        status = json.loads(output.getvalue())
        self.assertTrue(status["simulation"])
        self.assertEqual(status["status"], "failed")
        self.assertEqual(status["error"], "observed difference")

    def test_safe_error_hides_filesystem_details(self) -> None:
        self.assertEqual(rehearse.safe_error(OSError("/home/private/file")), "OSError")
        self.assertEqual(rehearse.safe_error(ValueError("private details")), "ValueError")

    def test_parser_accepts_the_documented_invocation(self) -> None:
        parser = rehearse.build_parser()

        self.assertEqual(parser.parse_args([]), argparse.Namespace())


if __name__ == "__main__":
    unittest.main()
