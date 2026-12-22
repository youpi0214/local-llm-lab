import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import deploy


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.app = deploy.Client(self.home)
        self.app.cfg.mkdir(parents=True)
        self.config = self.app.paths["config"]
        self.original = json.dumps(
            {
                "default_agent": "lead",
                "model": "private/model",
                "providers": {"private": {"models": {"model": {}}}},
                "agents": {
                    "lead": {
                        "mode": "primary",
                        "model": "private/model",
                        "system": "Respect project instructions.",
                    }
                },
                "permissions": ["original"],
                "plugins": ["other"],
                "mcp": {"servers": {"example": {}}},
            }
        )
        self.config.write_text(self.original)

    def test_full_lifecycle(self):
        self.app.deploy()

        self.assertFalse(self.app.state.exists())
        self.app.deploy(True)
        self.app.check()
        first = self.app.current()
        self.app.deploy(True)

        self.assertEqual(first, self.app.current())
        policy = deploy.checked_json(self.app.paths["policy"])

        self.assertEqual(policy["mode"], "local")
        self.assertEqual(policy["primary"], dict(agent="lead", providerID="private", id="model"))
        cfg = deploy.checked_json(self.config)

        for k in ["permissions", "mcp", "providers"]:
            self.assertEqual(cfg[k], json.loads(self.original)[k])

        self.assertIn("other", cfg["plugins"])
        self.assertIn("Respect project", cfg["agents"]["lead"]["system"])
        self.app.check(rollback=True)

        self.assertEqual(self.config.read_text(), self.original)
        self.assertFalse(self.app.plugin.exists())

    def test_restore_utf8_bom_and_line_endings(self) -> None:
        contents = self.original.replace("Respect", "Café").encode("utf-8-sig") + b"\r\n"
        self.config.write_bytes(contents)

        self.app.deploy(True)
        self.app.check(rollback=True)

        self.assertEqual(self.config.read_bytes(), contents)

    def test_refuse_drift(self):
        self.app.deploy(True)
        self.config.write_text(self.original + "\n")

        for action in [self.app.check, lambda: self.app.check(True), lambda: self.app.deploy(True)]:
            with self.assertRaises(ValueError):
                action()

        self.assertEqual(self.config.read_text(), self.original + "\n")

    def test_existing_unmanaged_file(self):
        self.app.paths["policy"].write_text("{}")

        with self.assertRaises(ValueError):
            self.app.deploy(True)

        self.assertEqual(self.app.paths["policy"].read_text(), "{}")

    def test_adoption(self):
        self.app.deploy(True)
        self.app.manifest.unlink()
        legacy = self.home / ".local/state/oc-hybrid/installed.json"
        legacy.parent.mkdir(parents=True)
        self.app.paths["policy"].write_text('{"mode":"auto","available":true}')
        legacy.write_text(json.dumps({str(p): deploy.digest(p) for p in self.app.paths.values()}))
        self.app.deploy(True, adopt=True)

        self.assertEqual(deploy.checked_json(self.app.paths["policy"])["mode"], "auto")
        self.app.check(True)

        self.assertEqual(self.app.paths["policy"].read_text(), '{"mode":"auto","available":true}')

    def test_partial_failure(self):
        original = deploy.atomic

        def interrupted(path, data, mode=0o600):
            if path == self.app.paths["cli"]:
                raise OSError("test")

            original(path, data, mode)

        with patch.object(deploy, "atomic", side_effect=interrupted):
            with self.assertRaises(OSError):
                self.app.deploy(True)

        self.assertEqual(self.config.read_text(), self.original)
        self.assertFalse(self.app.plugin.exists())

    @unittest.skipUnless(sys.platform == "linux", "systemd server check")
    def test_server_profile(self):
        profile, key = self.home / "server.json", self.home / "key"
        key.write_text("fixture")
        key.chmod(0o600)

        for unit in ("example.service", "--unsafe.service"):
            profile.write_text(json.dumps(dict(units=[unit], key_file=str(key))))

            with patch.object(deploy.subprocess, "run") as run:
                if unit.startswith("-"):
                    with self.assertRaises(ValueError):
                        deploy.verify_server(profile)

                    run.assert_not_called()
                else:
                    deploy.verify_server(profile)

                    self.assertEqual(run.call_count, 2)
                    self.assertNotIn("fixture", str(run.call_args))
