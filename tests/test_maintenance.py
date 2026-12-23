"""Exercise startup notices and the maintenance inventory offline."""

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab import deploy, lifecycle, maintenance
from scripts.check_docs import command_error

SHA = "a" * 40


class Maintenance(unittest.TestCase):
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
        self.enterContext(patch.object(maintenance, "checkout_version", return_value="0.10.0"))
        self.enterContext(patch.dict(os.environ, {"LAB_OFFLINE": "0"}))
        self.tags = self.enterContext(
            patch.object(maintenance, "stable_tags", return_value={"0.10.1": SHA})
        )

    def inventory_text(self, profile: Path, run: object = None) -> str:
        """Run the inventory with a fixed CLI probe and capture its report."""

        probe = (
            patch.object(subprocess, "run", return_value=run)
            if run is not None
            else patch.object(subprocess, "run", side_effect=FileNotFoundError)
        )
        with probe, redirect_stdout(io.StringIO()) as output:
            maintenance.inventory(self.client, profile)

        return output.getvalue()

    def test_notice_is_once_daily_and_never_installs(self) -> None:
        notice = maintenance.launch(self.client, 1_000)
        self.assertIn("0.10.1", notice)
        self.assertIn("Nothing was installed", notice)
        self.assertFalse((self.client.state.parent / "launch.lock").exists())

        self.assertIsNone(maintenance.launch(self.client, 1_001))
        self.tags.assert_called_once()

        lifecycle.settings(self.client, "off")
        self.assertIsNone(maintenance.launch(self.client, 1_000 + lifecycle.DAY))
        self.tags.assert_called_once()
        self.assertEqual(self.client.hashes(), self.before)
        self.assertEqual(self.client.current()["version"], "0.10.0")

    def test_offline_suppresses_without_consuming_the_day(self) -> None:
        with patch.dict(os.environ, {"LAB_OFFLINE": "1"}):
            self.assertIsNone(maintenance.launch(self.client, 1_000))

        self.tags.assert_not_called()
        self.assertEqual(lifecycle.settings(self.client)["last_check"], 0)
        self.assertIn("0.10.1", maintenance.launch(self.client, 1_001))

    def test_unreadable_settings_report_without_polling(self) -> None:
        (self.client.state.parent / "updates.json").write_bytes(b"{invalid")

        notice = maintenance.launch(self.client, 1_000)
        self.assertIn("Update settings unreadable", notice)
        self.assertIn("Nothing was installed", notice)
        self.tags.assert_not_called()

    def test_concurrent_startup_skips_and_stale_lock_recovers(self) -> None:
        lock = self.client.state.parent / "launch.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_bytes(b"")

        self.assertIsNone(maintenance.launch(self.client, 1_000))
        self.tags.assert_not_called()

        stale = time.time() - maintenance.LOCK_STALE_SECONDS - 1
        os.utime(lock, (stale, stale))
        self.assertIn("0.10.1", maintenance.launch(self.client, 1_001))
        self.assertFalse(lock.exists())

    def test_failed_check_consumes_the_day(self) -> None:
        self.tags.side_effect = OSError("network down")
        notice = maintenance.launch(self.client, 1_000)
        self.assertIn("failed", notice)
        self.assertIn("Nothing was installed", notice)
        self.assertFalse((self.client.state.parent / "launch.lock").exists())

        self.assertIsNone(maintenance.launch(self.client, 1_001))
        self.tags.assert_called_once()

        self.tags.side_effect = None
        self.assertIn("0.10.1", maintenance.launch(self.client, 1_000 + lifecycle.DAY))
        self.assertEqual(self.tags.call_count, 2)

    def test_older_or_equal_tags_stay_silent(self) -> None:
        self.tags.return_value = {"0.10.0": SHA, "0.9.0": "b" * 40}
        self.assertIsNone(maintenance.launch(self.client, 1_000))
        self.assertIsNone(maintenance.launch(self.client, 1_000 + lifecycle.DAY))
        self.assertEqual(self.tags.call_count, 2)

    def test_unmanaged_client_compares_with_checkout(self) -> None:
        self.client.manifest.unlink()
        with patch.object(maintenance, "checkout_version", return_value="0.10.0"):
            notice = maintenance.launch(self.client, 1_000)

        self.assertIn("installed 0.10.0", notice)

    def test_inventory_reports_verified_and_recorded_parts(self) -> None:
        profile = self.home / "server.json"
        profile.write_bytes(json.dumps({"units": ["basalt.service"]}).encode())
        detected = subprocess.CompletedProcess([], 0, stdout="opencode v2.6.6\n")

        text = self.inventory_text(profile, run=detected)
        self.assertIn("Checkout: 0.10.0", text)
        self.assertIn("Managed client: 0.10.0 (install)", text)
        self.assertIn("match the recorded deployment", text)
        self.assertIn("Relationship: client and checkout match", text)
        self.assertIn("OpenCode CLI: 2.6.6 - verified against configs/client-release.json", text)
        self.assertIn("Services: basalt.service - versions unknown", text)
        self.assertIn("Update mode: notify (last check never).", text)
        self.assertIn("Notes: " + maintenance.RELEASE_URL + "0.10.0", text)

    def test_inventory_flags_drift_pending_and_unknown_cli(self) -> None:
        self.client.paths["config"].write_bytes(b"{}")
        self.client.pending.write_bytes(b"{}")

        text = self.inventory_text(self.home / "missing.json")
        self.assertIn("Transaction: unfinished", text)
        self.assertIn("Drift since deployment: config", text)
        self.assertIn("OpenCode CLI: unknown (not detected)", text)
        self.assertIn("Services: none recorded", text)

    def test_inventory_flags_unmanaged_client(self) -> None:
        self.client.manifest.unlink()

        text = self.inventory_text(self.home / "missing.json")
        self.assertIn("Managed client: unmanaged", text)
        self.assertIn("lab.deploy preview", text)
        self.assertNotIn("Relationship", text)

    def test_inventory_flags_newer_client_with_two_notes(self) -> None:
        record = self.client.current()
        record["version"] = "0.11.0"
        self.client.manifest.write_bytes(deploy.encoded(record))

        with patch.object(maintenance, "checkout_version", return_value="0.10.0"):
            text = self.inventory_text(self.home / "missing.json")

        self.assertIn("Relationship: managed client is newer", text)
        self.assertIn(maintenance.RELEASE_URL + "0.10.0", text)
        self.assertIn(maintenance.RELEASE_URL + "0.11.0", text)

    def test_inventory_rejects_invalid_service_profile(self) -> None:
        profile = self.home / "server.json"
        profile.write_bytes(b'{"units": ["not a unit"]}')

        with self.assertRaisesRegex(ValueError, "service profile"):
            self.inventory_text(profile)

    def test_notice_start_failure_does_not_block_opencode(self) -> None:
        with (
            patch.object(sys, "argv", ["lab.maintenance", "opencode"]),
            patch.object(subprocess, "Popen", side_effect=OSError),
            patch.object(subprocess, "call", return_value=0) as client,
            self.assertRaises(SystemExit) as result,
        ):
            maintenance.main()

        client.assert_called_once_with(["opencode"])
        self.assertEqual(result.exception.code, 0)

    def test_main_launch_is_nonblocking_when_check_fails(self) -> None:
        with (
            patch.object(os, "umask"),
            patch.object(Path, "home", return_value=self.home),
            patch.object(sys, "argv", ["lab.maintenance", "launch"]),
            patch.object(maintenance, "stable_tags", side_effect=OSError),
            redirect_stdout(io.StringIO()) as output,
        ):
            maintenance.main()

        self.assertIn("failed", output.getvalue())

    def test_documented_invocations_parse(self) -> None:
        self.assertIsNone(command_error("python3 -B -m lab.maintenance launch"))
        inventory = "python3 -B -m lab.maintenance inventory --profile /tmp/x.json"
        self.assertIsNone(command_error(inventory))
        self.assertIsNotNone(command_error("python3 -B -m lab.maintenance missing"))


if __name__ == "__main__":
    unittest.main()
