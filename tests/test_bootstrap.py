"""Exercise bootstrap discovery, consent and staging without network access."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import bootstrap

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


class BootstrapDiscovery(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.object(bootstrap, "release_version", return_value="1.2.0"))
        guard = patch.dict(os.environ)
        guard.start()
        self.addCleanup(guard.stop)
        os.environ.pop("LAB_OFFLINE", None)

    def test_offline_blocks_preview_and_acquire(self) -> None:
        with (
            patch.dict(os.environ, {"LAB_OFFLINE": "1"}),
            patch.object(bootstrap, "stable_tags", side_effect=AssertionError("network")),
        ):
            with self.assertRaisesRegex(ValueError, "LAB_OFFLINE"):
                bootstrap.preview()
            with self.assertRaisesRegex(ValueError, "LAB_OFFLINE"):
                bootstrap.acquire(Path("new"), "1.2.0", SHA, consent=True)

    def test_preview_reports_latest_published_release(self) -> None:
        tags = {"9.9.9": "c" * 40, "1.1.0": "b" * 40, "1.2.0": SHA}
        with (
            patch.object(bootstrap, "stable_tags", return_value=tags),
            patch.object(bootstrap, "published") as verified,
        ):
            report = bootstrap.preview()

        self.assertEqual(report["version"], "1.2.0")
        self.assertEqual(report["commit"], SHA)
        self.assertFalse(report["writes"])
        verified.assert_called_once_with("1.2.0")

    def test_acquire_stages_only_the_reviewed_release(self) -> None:
        destination = Path(tempfile.gettempdir()) / "bootstrap-never-created"
        with (
            patch.object(bootstrap, "stable_tags", return_value={"1.2.0": SHA}),
            patch.object(bootstrap, "published") as verified,
            patch.object(bootstrap, "stage") as staged,
        ):
            bootstrap.acquire(destination, "1.2.0", SHA, consent=True)

        verified.assert_called_once_with("1.2.0")
        staged.assert_called_once_with(destination, "1.2.0", SHA)
        self.assertFalse(destination.exists())

    def test_acquire_requires_consent_and_exact_commit(self) -> None:
        with self.assertRaisesRegex(ValueError, "Consent"):
            bootstrap.acquire(Path("new"), "1.2.0", SHA, consent=False)

        with (
            patch.object(bootstrap, "stable_tags", return_value={"1.2.0": SHA}),
            patch.object(bootstrap, "stage") as staged,
            patch.object(bootstrap, "published") as verified,
            self.assertRaisesRegex(ValueError, "previously reviewed"),
        ):
            bootstrap.acquire(Path("new"), "1.2.0", "f" * 40, consent=True)

        with (
            patch.object(bootstrap, "stable_tags", return_value={"1.2.0": "f" * 40}),
            patch.object(bootstrap, "stage") as staged,
            patch.object(bootstrap, "published") as verified,
            self.assertRaisesRegex(ValueError, "previously reviewed"),
        ):
            bootstrap.acquire(Path("new"), "1.2.0", SHA, consent=True)

        staged.assert_not_called()
        verified.assert_not_called()

    def test_latest_rejects_unpublished_and_malformed_releases(self) -> None:
        from lab import releases

        valid = dict(tag_name="v1.2.0", draft=False, prerelease=False, published_at="2026-12-23")
        with patch("urllib.request.urlopen") as get:
            reply = get.return_value.__enter__.return_value
            reply.geturl.return_value = (
                "https://api.github.com/repos/youpi0214/local-llm-lab/releases/latest"
            )
            for change in (
                dict(draft=True),
                dict(prerelease=True),
                dict(tag_name="v2-beta"),
                dict(published_at=None),
            ):
                reply.read.return_value = json.dumps(valid | change).encode()
                with self.subTest(change=change), self.assertRaises(ValueError):
                    releases.release_version("latest")

    def test_new_publication_requires_fresh_preview(self) -> None:
        with (
            patch.object(bootstrap, "release_version", return_value="1.3.0"),
            patch.object(bootstrap, "stable_tags", return_value={"1.2.0": SHA}),
            patch.object(bootstrap, "stage", side_effect=AssertionError),
            self.assertRaises(ValueError),
        ):
            bootstrap.acquire(Path("new"), "1.2.0", SHA, True)


class BootstrapCapabilities(unittest.TestCase):
    def setUp(self) -> None:
        guard = patch.dict(os.environ)
        guard.start()
        self.addCleanup(guard.stop)
        os.environ.pop("LAB_OFFLINE", None)

    def test_missing_git_offers_a_safe_alternative(self) -> None:
        with patch("shutil.which", return_value=None):
            report = bootstrap.capabilities(None)

        self.assertFalse(report["ready"])
        self.assertFalse(report["git"])
        self.assertTrue(any("manual-steps" in text for text in report["alternatives"]))

    def test_ready_machine_reports_interview_questions(self) -> None:
        with patch("shutil.which", return_value="/usr/bin/git"):
            report = bootstrap.capabilities(None)

        self.assertTrue(report["ready"])
        self.assertTrue(report["interview"])
        self.assertEqual(report["alternatives"], [])


class BootstrapCommandLine(unittest.TestCase):
    def test_check_runs_offline_and_prints_json(self) -> None:
        env = {**os.environ, "LAB_OFFLINE": "1"}
        result = subprocess.run(
            [sys.executable, "-B", "-m", "lab.bootstrap", "check"],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
            timeout=30,
            encoding="utf-8",
        )
        report = json.loads(result.stdout)
        self.assertIn("ready", report)
        self.assertIn("interview", report)


if __name__ == "__main__":
    unittest.main()
