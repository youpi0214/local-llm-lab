"""Privacy path tests for the checkpoint store and the personalized guide.

These are offline fixture tests for the portable CI on every supported OS:
they exercise path refusal rules, private modes and CLI privacy wording.
Nothing here touches a model, an account, a network service or real hardware
inference. Simulated junctions cover the refusal branches everywhere; one
native test per module creates a real Windows junction with `cmd mklink /J`
and runs on Windows only. POSIX mode assertions stay guarded so Windows runs
assert content without claiming enforced modes.
"""

import argparse
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab import aftercare, guide, workflow

GUIDE_FACTS = {"engine": "ollama", "os": "linux", "service_manager": "systemd"}


def command_help(parser: argparse.ArgumentParser, *argv: str) -> str:
    """Capture one --help invocation without letting argparse exit the test."""

    output = io.StringIO()

    with redirect_stdout(output):
        try:
            parser.parse_args([*argv, "--help"])
        except SystemExit:
            pass

    return output.getvalue()


class PrivacyHome(unittest.TestCase):
    """One disposable resolved home; fixture paths stay absolute and real."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.state = self.home / "state" / "lab-workflow"
        self.store = workflow.CheckpointStore(self.state)
        self.facts = self.home / "facts.json"
        self.facts.write_text(json.dumps(GUIDE_FACTS), encoding="utf-8")

    def create_junction(self, link: Path, target: Path) -> None:
        """Create one native Windows junction and always remove it again."""

        result = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, "cmd mklink /J failed")
        self.addCleanup(link.rmdir)


class WorkflowPathRefusal(PrivacyHome):
    """The store refuses symlinked or junctioned state locations on every OS."""

    def test_simulated_junction_state_directory_is_rejected(self) -> None:
        junction = self.state

        def fake_is_junction(path: Path) -> bool:
            return path == junction

        with patch.object(Path, "is_junction", fake_is_junction):
            with self.assertRaises(workflow.WorkflowError) as caught:
                self.store.init()

        self.assertIn("junction", str(caught.exception))
        self.assertFalse(self.state.exists())

    def test_simulated_junction_parent_directory_is_rejected(self) -> None:
        junction = self.home / "state"

        def fake_is_junction(path: Path) -> bool:
            return path == junction

        with patch.object(Path, "is_junction", fake_is_junction):
            with self.assertRaises(workflow.WorkflowError):
                self.store.init()

        self.assertFalse((self.home / "state" / "lab-workflow").exists())

    def test_simulated_junction_database_file_is_rejected(self) -> None:
        self.store.init()
        database = self.store.database

        def fake_is_junction(path: Path) -> bool:
            return path == database

        with patch.object(Path, "is_junction", fake_is_junction):
            with self.assertRaises(workflow.WorkflowError) as caught:
                self.store.status()

        self.assertIn("junction", str(caught.exception))
        self.assertTrue(database.exists())

    @unittest.skipIf(os.name != "nt", "Native junctions are a Windows feature")
    def test_native_junction_state_paths_are_rejected(self) -> None:
        real = self.home / "elsewhere"
        alias = self.home / "alias"
        real.mkdir()
        self.create_junction(alias, real)
        self.assertTrue(alias.is_junction())

        with self.assertRaises(workflow.WorkflowError):
            workflow.CheckpointStore(alias).init()

        with self.assertRaises(workflow.WorkflowError):
            workflow.CheckpointStore(alias / "state").init()

        self.assertFalse((real / "state").exists())


class GuidePathRefusal(PrivacyHome):
    """The guide refuses linked locations and never writes through one."""

    def test_simulated_junction_output_directory_is_rejected(self) -> None:
        junction = self.home / "guide-out"

        def fake_is_junction(path: Path) -> bool:
            return path == junction

        with patch.object(Path, "is_junction", fake_is_junction):
            with self.assertRaises(guide.GuideError) as caught:
                guide.write_guide(self.facts, junction)

        self.assertIn("junction", str(caught.exception))
        self.assertFalse(junction.exists())

    def test_simulated_junction_parent_directory_is_rejected(self) -> None:
        junction = self.home / "private"

        def fake_is_junction(path: Path) -> bool:
            return path == junction

        with patch.object(Path, "is_junction", fake_is_junction):
            with self.assertRaises(guide.GuideError):
                guide.write_guide(self.facts, junction / "guide-out")

        self.assertFalse(junction.exists())

    def test_simulated_junction_facts_location_is_rejected(self) -> None:
        junction = self.home

        def fake_is_junction(path: Path) -> bool:
            return path == junction

        with patch.object(Path, "is_junction", fake_is_junction):
            with self.assertRaises(guide.GuideError):
                guide.write_guide(self.facts, self.home / "guide-out")

        self.assertFalse((self.home / "guide-out").exists())

    @unittest.skipIf(os.name != "nt", "Native junctions are a Windows feature")
    def test_native_junction_guide_locations_are_rejected(self) -> None:
        real = self.home / "elsewhere"
        alias = self.home / "alias"
        real.mkdir()
        self.create_junction(alias, real)
        self.assertTrue(alias.is_junction())

        with self.assertRaises(guide.GuideError):
            guide.write_guide(self.facts, alias)

        with self.assertRaises(guide.GuideError):
            guide.write_guide(alias / "facts.json", self.home / "guide-out")

        self.assertEqual(list(real.iterdir()), [])
        self.assertFalse((self.home / "guide-out").exists())


class PrivateModes(PrivacyHome):
    """POSIX modes are enforced; Windows runs assert content, never modes."""

    @unittest.skipIf(os.name == "nt", "POSIX modes are not enforced on Windows")
    def test_init_creates_a_private_directory_and_database_file(self) -> None:
        self.store.init()

        self.assertEqual(self.store.directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.store.database.stat().st_mode & 0o777, 0o600)

    @unittest.skipIf(os.name == "nt", "POSIX modes are not enforced on Windows")
    def test_guide_folder_and_file_are_private(self) -> None:
        out = self.home / "guide-out"

        guide.write_guide(self.facts, out)

        self.assertEqual(out.stat().st_mode & 0o777, 0o700)
        self.assertEqual((out / guide.GUIDE_FILENAME).stat().st_mode & 0o777, 0o600)


class CliPrivacyHelp(unittest.TestCase):
    """CLI help states the Windows owner ACL limitation before private writes."""

    def test_workflow_help_names_the_windows_acl_limitation(self) -> None:
        for command in ("init", "checkpoint", "resume"):
            with self.subTest(command=command):
                help_text = command_help(workflow.build_parser(), command)

                self.assertIn("Windows", help_text)
                self.assertIn("ACL", help_text)

    def test_aftercare_help_names_the_windows_acl_limitation(self) -> None:
        help_text = command_help(aftercare.build_parser())

        self.assertIn("Windows", help_text)
        self.assertIn("ACL", help_text)


if __name__ == "__main__":
    unittest.main()
