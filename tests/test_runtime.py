"""Test runtime migration against a real disposable filesystem and simulated services."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import runtime, server
from lab.assets import Assets, inventory
from lab.dependencies import audit
from lab.deploy import atomic, checked_json


class RuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.enterContext(patch.dict("os.environ", HOME=str(self.home)))
        self.root = self.home / "legacy"
        self.engine = self.root / "engines/basalt"
        (self.engine / "bin").mkdir(parents=True)
        atomic(self.engine / "bin/basalt", b"fixture", 0o700)
        self.launcher = self.engine / ".venv/bin/activate"
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_text(str(self.engine))
        (self.engine / "cuda.so").write_bytes(b"cuda")
        (self.engine / "lib.so").symlink_to("cuda.so")
        self.weights = self.root / "models/example"
        self.weights.parent.mkdir()
        self.weights.write_bytes(b"weights")
        self.key = self.root / "configs/local.key"
        self.key.parent.mkdir()
        atomic(self.key, b"private-test-key")
        self.config = self.root / "configs/production.json"
        self.config.write_text(
            json.dumps({"models": [{"model": str(self.weights), "kv": "original"}]})
        )
        profile = self.home / ".config/local-llm-lab/server.json"
        atomic(
            profile,
            json.dumps(
                {"key_file": "~/legacy/configs/local.key", "units": ["basalt.service"]}
            ).encode(),
        )
        self.app = server.Server(self.home, profile)
        self.source = self.root / "basalt.service"
        self.source.write_text(
            "[Service]\nWorkingDirectory=%h/legacy/engines/basalt\n"
            "ExecStart=%h/legacy/engines/basalt/bin/basalt serve --config %h/legacy/configs/production.json "
            "--api-key-file %h/legacy/configs/local.key --temperature 1.0\n"
        )
        self.app.boot.parent.mkdir(parents=True)
        self.app.unit.symlink_to(self.source)
        self.app.boot.symlink_to(self.source)
        props = dict(
            FragmentPath=str(self.app.unit), DropInPaths="", NeedDaemonReload="no", MainPID="0"
        )
        for module in (runtime, server):
            self.enterContext(
                patch.object(module, "service_property", side_effect=lambda _, key: props[key])
            )

        self.enterContext(patch.object(server, "verify_server"))
        self.enterContext(patch.object(runtime, "validate_unit"))
        self.control = self.enterContext(patch.object(runtime, "systemctl"))
        self.health = self.enterContext(patch.object(runtime, "check_start"))
        self.app.run("adopt")
        self.assets = Assets(self.app, self.root)
        self.original = {k: p.read_bytes() for k, p in self.assets.paths.items()}

    def stage(self) -> runtime.Migration:
        self.assets.stage(copy=True)
        return runtime.Migration(self.assets)

    def assert_original(self) -> None:
        self.assertEqual({k: p.read_bytes() for k, p in self.assets.paths.items()}, self.original)
        self.assertEqual(self.key.read_bytes(), b"private-test-key")
        self.assertEqual(self.weights.read_bytes(), b"weights")

    def test_staging_preserves_original_and_links(self) -> None:
        migration = self.stage()
        self.assertEqual(migration.verify(True), "staged")
        self.control.assert_not_called()
        self.assert_original()

        self.assertEqual((self.assets.data / "engines/basalt/lib.so").readlink(), Path("cuda.so"))
        self.assertNotIn(
            "legacy", (self.assets.data / "engines/basalt/.venv/bin/activate").read_text()
        )
        self.assertNotEqual(
            self.weights.stat().st_ino, (self.assets.data / "models/example").stat().st_ino
        )
        self.assertEqual(self.assets.key.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("private-test-key", json.dumps(migration.plan))
        with self.assertRaises(ValueError):
            self.app.run("rollback")

    def test_roundtrip_and_independent_cold_start(self) -> None:
        migration = self.stage()
        migration.transition("activate")
        migration.transition("activate")

        self.assertEqual(self.health.call_count, 1)
        self.assertEqual(migration.verify(True), "active")
        self.assertIn("--temperature 1.0", self.app.unit.read_text())
        self.assertEqual(checked_json(self.assets.config)["models"][0]["kv"], "original")
        self.assertFalse(audit(self.app, self.root, self.home / "proc")["references"])

        offline = self.home / "offline"
        self.root.rename(offline)
        self.app.run("status")
        self.assertEqual(migration.verify(True), "active")
        offline.rename(self.root)

        migration.transition("rollback")
        migration.transition("rollback")
        self.assertEqual(self.health.call_count, 2)
        self.assert_original()

    def test_startup_failure_restores_service(self) -> None:
        migration = self.stage()
        self.health.side_effect = [TimeoutError(), None]

        with self.assertRaises(TimeoutError):
            migration.transition("activate")

        self.assert_original()
        self.assertEqual(migration.verify(), "restored")
        self.assertEqual(
            [c.args[0] for c in self.control.call_args_list], ["stop", "daemon-reload", "start"] * 2
        )

    def test_interrupted_replacement(self) -> None:
        migration = self.stage()
        atomic(migration.marker, b"activating")
        atomic(self.app.managed, (migration.directory / "after-unit").read_bytes())

        with self.assertRaises(ValueError):
            migration.transition("activate")

        migration.transition("rollback")
        self.assert_original()

    def test_drift_never_stops_service(self) -> None:
        migration = self.stage()

        for file in (
            self.assets.data / "models/example",
            self.assets.config,
            self.app.profile,
            self.assets.key,
            migration.directory / "before-record",
            self.source,
        ):
            data = file.read_bytes()
            file.write_bytes(data + b"change")
            with self.subTest(name=file.name), self.assertRaises(ValueError):
                migration.transition("activate")
            file.write_bytes(data)

        self.control.assert_not_called()

    def test_reflink_failure_never_copies_silently(self) -> None:
        with patch(
            "lab.assets.subprocess.run", side_effect=subprocess.CalledProcessError(1, "cp")
        ) as cp:
            with self.assertRaises(subprocess.CalledProcessError):
                self.assets.stage()

        self.assertEqual(cp.call_count, 1)
        self.assertIn("--reflink=always", cp.call_args.args[0])
        self.assertFalse(self.assets.journal.exists())
        self.assert_original()

    def test_unknown_destination_and_escaping_link(self) -> None:
        self.assets.settings.mkdir()
        existing = self.assets.settings / "user"
        existing.write_text("untouched")

        with self.assertRaises(ValueError):
            self.stage()

        self.assertEqual(existing.read_text(), "untouched")
        (self.engine / "bad").symlink_to(self.key)

        with self.assertRaises(ValueError):
            inventory(self.root)

    def test_maintenance_flag_required(self) -> None:
        with (
            patch("sys.argv", ["runtime", "activate", str(self.root)]),
            self.assertRaises(SystemExit),
        ):
            runtime.main()

        self.control.assert_not_called()

    def test_missing_rollback_model_blocks_activation(self) -> None:
        migration = self.stage()
        self.weights.rename(self.weights.with_suffix(".moved"))

        with self.assertRaisesRegex(ValueError, "Original model"):
            migration.transition("activate")

        self.control.assert_not_called()

    def test_failed_write_rolls_back_before_restart(self) -> None:
        migration = self.stage()
        failed = False

        def fail_once(path: Path, data: bytes, mode: int = 0o600) -> None:
            nonlocal failed

            if path == self.app.profile and not failed:
                failed = True
                raise OSError("interrupted write")

            atomic(path, data, mode)

        with patch.object(runtime, "atomic", side_effect=fail_once), self.assertRaises(OSError):
            migration.transition("activate")

        self.assert_original()
        self.assertEqual(migration.verify(), "restored")
