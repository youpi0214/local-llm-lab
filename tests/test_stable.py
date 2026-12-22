"""Exercise the public first-run commands and explicit major migration offline."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import deploy, lifecycle, planner, selection
from scripts.client_smoke import PROFILE, environment

ROOT = Path(__file__).resolve().parents[1]


class StableInterface(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.env = {**environment(self.home), "LAB_OFFLINE": "1"}

    def command(self, *args: str, root: Path = ROOT) -> str:
        """Run the same Python entry points users invoke, isolated from personal settings."""

        return subprocess.run(
            [sys.executable, "-B", "-m", *args],
            cwd=root,
            env=self.env,
            check=True,
            capture_output=True,
            timeout=30,
            encoding="utf-8",
        ).stdout.strip()

    def test_checkout_version_and_adapter_contract(self) -> None:
        version = self.command("lab", "--version")
        self.assertEqual(version, deploy.checkout_version())
        manifest = deploy.checked_json(ROOT / ".release-please-manifest.json")
        self.assertEqual(manifest["."], version)

        adapters = json.loads(self.command("lab", "adapters"))
        self.assertEqual(adapters["api_version"], 1)
        self.assertIsInstance(adapters["profiles"], list)

    def test_disposable_first_run(self) -> None:
        interview = json.loads(self.command("lab.start"))
        self.assertTrue(interview["questions"])

        for fixture, route in (
            ("low-vram", "review-constraints"),
            ("reference", "review-candidates"),
        ):
            path = f"examples/hardware/{fixture}.json"
            result = json.loads(
                self.command("lab.start", "--profile", "single", "--simulate", path)
            )
            self.assertTrue(result["simulated"])
            self.assertEqual(result["path"], route)
            self.assertTrue((ROOT / result["guide"]).is_file())

        client = json.loads(self.command("lab.start", "--profile", "client", "--existing"))
        self.assertEqual(client["path"], "verify-endpoint")
        self.assertFalse((self.home / ".config/opencode").exists())

    def test_schema_requires_integer_version(self) -> None:
        path = self.home / "catalog.json"
        for reader in (planner.catalog, selection.profiles):
            for schema in (True, 1.0, "1", None, 2):
                path.write_bytes(deploy.encoded({"schema": schema, "models": []}))
                with self.assertRaises(ValueError):
                    reader(path)

    def test_major_change_requires_manual_migration(self) -> None:
        notes = {"complete": True, "breaking": False, "features": 0, "other": 0, "fixes": 1}
        with patch.object(lifecycle.subprocess, "run") as runtime:
            runtime.return_value.stdout = deploy.checked_json(ROOT / "configs/client-release.json")[
                "opencode"
            ][0]
            self.assertEqual(lifecycle.eligible(ROOT, "0.13.0", "1.0.0", notes), "manual migration")
            self.assertEqual(lifecycle.eligible(ROOT, "1.0.0", "1.0.1", notes), "automatic patch")

    def test_explicit_upgrade_and_two_stage_rollback(self) -> None:
        release = self.home / "checkout"
        shutil.copytree(ROOT / "lab", release / "lab", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(deploy.MODULE, release / "modules/opencode")
        version = release / "version.txt"
        version.write_text("0.13.0", encoding="ascii")

        client = deploy.Client(self.home)
        client.cfg.mkdir(parents=True)
        original = deploy.encoded(PROFILE)
        client.paths["config"].write_bytes(original)
        self.command("lab.deploy", "install", root=release)
        before = client.hashes()
        receipt = client.manifest.read_bytes()

        version.write_text("1.0.0", encoding="ascii")
        self.command("lab.update", "preview", root=release)
        self.assertEqual(client.manifest.read_bytes(), receipt)
        self.command("lab.update", "apply", root=release)
        self.assertEqual(client.current()["version"], "1.0.0")
        self.command("lab.deploy", "status", root=release)

        self.command("lab.update", "rollback", root=release)
        self.assertEqual(client.manifest.read_bytes(), receipt)
        self.assertEqual(client.hashes(), before)
        self.command("lab.deploy", "rollback", root=release)
        self.assertEqual(client.paths["config"].read_bytes(), original)
        self.assertFalse(client.plugin.exists())
