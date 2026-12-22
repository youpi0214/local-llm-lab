import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import deploy, update


class ClientUpdates(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.client = deploy.Client(Path(folder.name))
        self.client.cfg.mkdir(parents=True)
        self.client.paths["config"].write_bytes(
            deploy.encoded(
                {
                    "model": "example/demo",
                    "default_agent": "local",
                    "agents": {"local": {"mode": "primary", "model": "example/demo"}},
                    "providers": {"example": {"models": {"demo": {}}}},
                    "permissions": ["existing"],
                }
            )
        )

    def install(self) -> None:
        with patch.object(deploy, "checkout_version", return_value="0.1.0"):
            self.client.deploy(True)

    def test_unmanaged_client_is_never_installed(self) -> None:
        for action in ("preview", "apply", "rollback"):
            with self.assertRaisesRegex(ValueError, "No managed"):
                update.run(self.client, action)

        self.assertFalse(self.client.state.exists())

    def test_legacy_update_and_restore(self) -> None:
        self.install()
        record = self.client.current()
        del record["version"]
        del record["operation"]

        self.client.paths["router.mjs"].write_bytes(b"earlier release")
        record["after"] = self.client.hashes()
        self.client.manifest.write_bytes(deploy.encoded(record))
        original = self.client.manifest.read_bytes()

        with patch.object(update, "latest_tag", side_effect=AssertionError):
            update.run(self.client, "preview")
            self.assertEqual(original, self.client.manifest.read_bytes())
            self.assertEqual(record["after"], self.client.hashes())

            update.run(self.client, "apply")
            current = self.client.current()
            self.assertEqual(current["version"], deploy.checkout_version())
            self.assertNotEqual(current["after"]["router.mjs"], record["after"]["router.mjs"])
            self.assertEqual(current["after"]["config"], record["after"]["config"])
            self.assertEqual(current["after"]["policy"], record["after"]["policy"])

            update.run(self.client, "apply")
            self.assertEqual(current, self.client.current())

            update.run(self.client, "rollback")
            self.assertEqual(original, self.client.manifest.read_bytes())
            self.assertEqual(record["after"], self.client.hashes())

    def test_version_only_transaction_cannot_undo_initial_install(self) -> None:
        self.install()
        initial = self.client.current()

        update.run(self.client, "apply")
        self.assertEqual(initial["after"], self.client.hashes())
        update.run(self.client, "rollback")

        with self.assertRaisesRegex(ValueError, "not an update"):
            update.run(self.client, "rollback")
        self.assertEqual(initial, self.client.current())

    def test_refuse_downgrade_busy_or_changed_install(self) -> None:
        self.install()
        before = self.client.current()

        with patch.object(deploy, "checkout_version", return_value="0.0.1"):
            with self.assertRaisesRegex(ValueError, "downgrade"):
                update.run(self.client, "apply")

        busy = self.client.home / ".local/state/oc-hybrid/running"
        busy.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "consultation"):
            update.run(self.client, "apply")
        busy.rmdir()

        settings = self.client.paths["policy"]
        settings.write_text(json.dumps({"mode": "manual"}))
        with self.assertRaisesRegex(ValueError, "changed"):
            update.run(self.client, "apply")

        self.assertEqual(before, self.client.current())
        self.assertEqual(json.loads(settings.read_text()), {"mode": "manual"})

    def test_corrupt_previous_receipt_blocks_rollback_before_writes(self) -> None:
        self.install()
        update.run(self.client, "apply")
        record = self.client.current()
        backup = self.client.state / record["backup"]
        (backup / "previous.json").unlink()

        with self.assertRaisesRegex(ValueError, "failed verification"):
            update.run(self.client, "rollback")

        self.assertEqual(record, self.client.current())
        self.assertEqual(record["after"], self.client.hashes())

    def test_validation_failure_restores_prior_state(self) -> None:
        self.install()
        before = self.client.hashes(), self.client.manifest.read_bytes()

        with patch.object(self.client, "_validate", side_effect=ValueError("failed verification")):
            with self.assertRaisesRegex(ValueError, "verification"):
                update.run(self.client, "apply")

        self.assertEqual(before, (self.client.hashes(), self.client.manifest.read_bytes()))
        self.assertFalse(self.client.pending.exists())

    def test_resume_interrupted_install_preserves_unknown_edits(self) -> None:
        self.install()
        original = self.client.paths["cli"]
        original.write_bytes(b"# previous release")
        record = self.client.current()
        record["after"] = self.client.hashes()
        self.client.manifest.write_bytes(deploy.encoded(record))

        with (
            patch.object(self.client, "_validate", side_effect=KeyboardInterrupt),
            patch.object(self.client, "recover", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            update.run(self.client, "apply")

        self.assertTrue(self.client.pending.exists())
        restarted = deploy.Client(self.client.home)
        with self.assertRaisesRegex(ValueError, "Unfinished"):
            update.run(restarted, "apply")

        installed = original.read_bytes()
        original.write_bytes(b"user edit")
        with self.assertRaisesRegex(ValueError, "User changes"):
            update.run(restarted, "recover")
        self.assertEqual(original.read_bytes(), b"user edit")

        original.write_bytes(installed)
        update.run(restarted, "recover")
        update.run(restarted, "recover")
        self.assertEqual(record, restarted.current())
        self.assertEqual(record["after"], restarted.hashes())

    def test_stable_tags_are_sorted_numerically(self) -> None:
        with patch.object(update.subprocess, "run") as git:
            git.return_value.stdout = "".join(
                f"{'a' * 40}\trefs/tags/v{tag}\n" for tag in ("0.10.0", "0.9.0", "1.0.0-rc1", "bad")
            )
            self.assertEqual(update.latest_tag(), "0.10.0")

            git.return_value.stdout = ""
            with self.assertRaisesRegex(ValueError, "No stable"):
                update.latest_tag()
