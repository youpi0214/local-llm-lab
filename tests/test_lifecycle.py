"""Exercise scheduled checks and staged upgrades without network or credentials."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import deploy, lifecycle, releases, update

SHA = "a" * 40
NOTES = """## [0.10.1]
### Bug Fixes
* one repair
## [0.10.0]
### Features
* first release
"""


def staged(root: Path, version: str, commit: str) -> None:
    """Prepare a synthetic release from the local client assets."""

    shutil.copytree(deploy.MODULE, root / "modules/opencode")
    (root / "configs").mkdir()
    shutil.copy(deploy.ROOT / "configs/client-release.json", root / "configs")
    (root / "version.txt").write_text(version)
    (root / ".release-please-manifest.json").write_bytes(deploy.encoded({".": version}))
    (root / "CHANGELOG.md").write_text(NOTES)
    with (root / "modules/opencode/plugin/router.mjs").open("a") as stream:
        stream.write("\n// fixture update\n")


class Lifecycle(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.client = deploy.Client(self.home)
        self.client.cfg.mkdir(parents=True)
        self.client.paths["config"].write_bytes(
            deploy.encoded(
                {
                    "default_agent": "lead",
                    "model": "demo/local",
                    "providers": {"demo": {"models": {"local": {}}}},
                    "agents": {"lead": {"mode": "primary", "model": "demo/local"}},
                }
            )
        )
        with patch.object(deploy, "checkout_version", return_value="0.10.0"):
            self.client.deploy(True)
        self.before = self.client.hashes()
        self.enterContext(patch.object(lifecycle, "published"))
        self.tags = self.enterContext(
            patch.object(lifecycle, "stable_tags", return_value={"0.10.1": SHA})
        )
        self.fetch = self.enterContext(patch.object(lifecycle, "fetch", side_effect=staged))
        self.runtime = self.enterContext(patch.object(subprocess, "run"))
        self.runtime.return_value.stdout = "opencode v2.6.6\n"
        self.enterContext(patch.dict(os.environ, {"LAB_OFFLINE": "0"}))

    def sync(self) -> None:
        lifecycle.online(self.client, "sync", None, None)

    def test_notify_once_then_off_and_offline(self) -> None:
        self.sync()
        self.sync()
        self.tags.assert_called_once()
        self.fetch.assert_not_called()

        lifecycle.settings(self.client, "off")
        self.sync()
        self.tags.assert_called_once()

        with patch.dict(os.environ, {"LAB_OFFLINE": "1"}):
            with self.assertRaisesRegex(ValueError, "OFFLINE"):
                lifecycle.online(self.client, "review", None, None)
        self.tags.assert_called_once()

    def test_failed_poll_is_throttled(self) -> None:
        self.tags.side_effect = OSError("network down")
        with self.assertRaises(OSError):
            self.sync()
        self.sync()
        self.tags.assert_called_once()

    def test_elapsed_interval(self) -> None:
        self.assertEqual(lifecycle.due(self.client, 1), "notify")
        self.assertIsNone(lifecycle.due(self.client, lifecycle.DAY))
        self.assertEqual(lifecycle.due(self.client, lifecycle.DAY + 1), "notify")

    def test_automatic_patch_then_rollback(self) -> None:
        lifecycle.settings(self.client, "automatic")
        self.sync()

        self.assertNotEqual(self.before["router.mjs"], self.client.hashes()["router.mjs"])
        self.assertEqual(self.client.current()["version"], "0.10.1")
        self.assertEqual(self.before["policy"], self.client.hashes()["policy"])
        self.assertEqual(self.runtime.call_count, 4)
        with patch.object(deploy, "checkout_version", return_value="0.10.0"):
            self.client.check()

        update.run(self.client, "rollback")
        self.assertEqual(self.client.hashes(), self.before)
        self.assertEqual(lifecycle.settings(self.client)["mode"], "notify")

    def test_review_pinned_apply_and_repeat(self) -> None:
        lifecycle.online(self.client, "review", None, None)
        self.assertEqual(self.before, self.client.hashes())

        with self.assertRaisesRegex(ValueError, "exact"):
            lifecycle.online(self.client, "upgrade", "0.10.1", "b" * 40)

        lifecycle.online(self.client, "upgrade", "0.10.1", SHA)
        after = self.client.current()
        lifecycle.online(self.client, "upgrade", "0.10.1", SHA)
        self.assertEqual(self.client.current(), after)
        self.assertEqual(self.fetch.call_count, 2)

    def test_incompatible_runtime_and_unknown_history(self) -> None:
        self.runtime.return_value.stdout = "opencode v1.0.0"
        lifecycle.settings(self.client, "automatic")
        self.sync()
        self.assertEqual(self.before, self.client.hashes())

        self.runtime.return_value.stdout = "opencode v2.6.6"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            staged(root, "0.10.1", SHA)
            for old in (None, "0.9.0"):
                notes = lifecycle.review_notes(root, old, "0.10.1", {})
                self.assertEqual(lifecycle.eligible(root, old, "0.10.1", notes), "manual migration")

    def test_breaking_minor_and_feature_patch_are_not_automatic(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            staged(root, "0.10.1", SHA)
            for text in ("## BREAKING CHANGES", "* migration required", "### Features\n* new"):
                (root / "CHANGELOG.md").write_text(NOTES.replace("* one repair", text))
                notes = lifecycle.review_notes(root, "0.10.0", "0.10.1", {})
                self.assertNotEqual(
                    lifecycle.eligible(root, "0.10.0", "0.10.1", notes), "automatic patch"
                )

            notes = {"complete": True, "breaking": False, "fixes": 1, "features": 0, "other": 0}
            self.assertEqual(
                lifecycle.eligible(root, "0.10.0", "0.11.0", notes), "approval required"
            )

    def test_corrupt_receipt_version_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            staged(root, "0.10.1", SHA)
            releases.verify_checkout(root, "0.10.1")
            (root / "version.txt").write_text("1.0.0")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                releases.verify_checkout(root, "0.10.1")

    def test_remote_tag_move_and_links_stop_before_checkout(self) -> None:
        for actual, tree in (("b" * 40, ""), (SHA, "120000 blob link")):
            with (
                tempfile.TemporaryDirectory() as folder,
                patch.object(releases, "git", side_effect=["", "", actual, tree]),
                self.assertRaises(ValueError),
            ):
                releases.fetch(Path(folder), "0.10.1", SHA)

    def test_annotated_tags_and_unstable_tags(self) -> None:
        refs = f"{SHA}\trefs/tags/v0.10.1\n{'b' * 40}\trefs/tags/v0.10.1^{{}}\n{SHA}\trefs/tags/v1.0.0-rc"
        with patch.object(releases, "git", return_value=refs):
            self.assertEqual(releases.stable_tags(), {"0.10.1": "b" * 40})

    def test_new_checkout_never_overwrites_old_folder(self) -> None:
        destination = self.home / "new checkout"
        with patch.object(releases, "fetch", side_effect=staged):
            lifecycle.online(self.client, "stage", "0.10.1", SHA, destination)
            with self.assertRaisesRegex(ValueError, "new folder"):
                lifecycle.online(self.client, "stage", "0.10.1", SHA, destination)
        self.assertEqual((destination / "version.txt").read_text(), "0.10.1")
        self.assertEqual(self.client.hashes(), self.before)

    def test_unpublished_or_prerelease_is_refused(self) -> None:
        with patch.object(releases.urllib.request, "urlopen") as request:
            response = request.return_value.__enter__.return_value
            response.geturl.return_value = (
                "https://api.github.com/repos/youpi0214/local-llm-lab/releases/tags/v0.10.1"
            )
            for override in (
                {"draft": True},
                {"prerelease": True},
                {"tag_name": "v0.10.2"},
                {"published_at": None},
            ):
                metadata = dict(
                    tag_name="v0.10.1", published_at="today", draft=False, prerelease=False
                )
                response.read.return_value = deploy.encoded(metadata | override)
                with self.assertRaisesRegex(ValueError, "published stable"):
                    releases.published("0.10.1")

    def test_invalid_plugin_stops_before_backup(self) -> None:
        self.runtime.side_effect = [
            subprocess.CompletedProcess([], 0, stdout="opencode v2.6.6"),
            subprocess.CalledProcessError(1, ["node"]),
        ]
        before = self.client.current()
        with self.assertRaises(subprocess.CalledProcessError):
            lifecycle.online(self.client, "upgrade", "0.10.1", SHA)
        self.assertEqual(before, self.client.current())
        self.assertEqual(self.before, self.client.hashes())

    def test_unpublished_never_downloads(self) -> None:
        with (
            patch.object(lifecycle, "published", side_effect=ValueError("draft")),
            self.assertRaisesRegex(ValueError, "draft"),
        ):
            lifecycle.online(self.client, "upgrade", "0.10.1", SHA)
        self.fetch.assert_not_called()

    def test_skipped_release_history_is_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            staged(root, "0.10.2", SHA)
            (root / "CHANGELOG.md").write_text(NOTES.replace("0.10.1", "0.10.2"))
            summary = lifecycle.review_notes(
                root, "0.10.0", "0.10.2", {"0.10.1": SHA, "0.10.2": SHA}
            )
            self.assertFalse(summary["complete"])
