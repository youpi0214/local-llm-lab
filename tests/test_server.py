"""Exercise linked-service management using a disposable home and simulated systemd."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import server


class AdoptionTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name).resolve()
        self.key = home / "key"
        self.key.write_text("fixture-secret")
        self.key.chmod(0o600)
        self.config = home / "config"
        self.config.write_text("{}")
        self.source = home / "basalt.service"
        self.source.write_text(
            "[Service]\nExecStart=/bin/basalt serve --config %h/config --api-key-file %h/key\n"
        )

        profile = home / "server.json"
        profile.write_text(json.dumps(dict(units=[self.source.name], key_file=str(self.key))))
        self.app = server.Server(home, profile)
        self.app.boot.parent.mkdir(parents=True)
        self.app.unit.symlink_to(self.source)
        self.app.boot.symlink_to("../basalt.service")

        self.props = dict(FragmentPath=str(self.app.unit), DropInPaths="", NeedDaemonReload="no")
        self.enterContext(
            patch.object(server, "service_property", side_effect=lambda _, k: self.props[k])
        )
        self.health = self.enterContext(patch.object(server, "verify_server"))

    def test_round_trip(self) -> None:
        app = self.app
        app.run("preview")
        self.assertFalse(app.state.exists())

        app.run("adopt")
        baseline = app.record.read_bytes()
        app.run("adopt")
        app.run("status")

        self.assertEqual(app.record.read_bytes(), baseline)
        self.assertEqual(app.managed.read_bytes(), self.source.read_bytes())
        self.assertEqual(app.boot.resolve(), app.managed)
        self.assertEqual(app.unit.resolve(), app.managed)
        self.assertEqual(app.managed.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(b"fixture-secret", baseline)

        app.run("rollback")

        self.assertEqual(os.readlink(app.boot), "../basalt.service")
        self.assertEqual(app.unit.resolve(), self.source)
        self.assertFalse(app.record.exists())

    def test_disabled_stays_disabled(self) -> None:
        self.app.boot.unlink()
        for action in ("adopt", "status", "rollback"):
            self.app.run(action)
            self.assertFalse(self.app.boot.is_symlink())

    def test_recover_interruption(self) -> None:
        app = self.app
        app.run("adopt")
        server.relink(app.boot, "../basalt.service")

        with self.assertRaisesRegex(ValueError, "Interrupted"):
            app.run("status")

        app.run("adopt")
        app.run("status")
        server.relink(app.unit, str(self.source))
        app.run("rollback")

        self.assertEqual(app.boot.resolve(), self.source)

    def test_health_failure_restores_links(self) -> None:
        self.health.side_effect = [None, TimeoutError(), None]
        with self.assertRaises(TimeoutError):
            self.app.run("adopt")

        self.assertEqual(self.app.unit.resolve(), self.source)
        self.assertEqual(os.readlink(self.app.boot), "../basalt.service")
        self.app.run("rollback")

    def test_refuse_drift(self) -> None:
        app = self.app
        app.run("adopt")
        for path in (self.source, self.config, app.profile, app.managed):
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            for action in ("status", "adopt", "rollback"):
                with self.subTest(path=path.name, action=action), self.assertRaises(ValueError):
                    app.run(action)

            path.write_bytes(original)

        server.relink(app.unit, str(self.config))
        with self.assertRaises(ValueError):
            app.run("rollback")

        self.assertEqual(app.unit.resolve(), self.config)

    def test_reject_unsupported_inputs(self) -> None:
        app = self.app
        for prop in self.props:
            with patch.dict(self.props, {prop: "unexpected"}), self.assertRaises(ValueError):
                app.run("preview")

        self.source.write_text(
            "ExecStart=/bin/other serve --config %h/config --api-key-file %h/key"
        )
        with self.assertRaises(ValueError):
            app.run("adopt")

        self.assertFalse(app.record.exists())

    def test_second_link_failure(self) -> None:
        real_link = server.relink

        def replace(path: Path, target: str) -> None:
            if path == self.app.boot:
                raise OSError("simulated link failure")

            real_link(path, target)

        with patch.object(server, "relink", side_effect=replace), self.assertRaises(OSError):
            self.app.run("adopt")

        self.assertEqual(self.app.unit.resolve(), self.source)
        self.assertEqual(self.app.boot.resolve(), self.source)

        self.app.run("adopt")
        self.app.run("status")

    def test_rollback_during_outage(self) -> None:
        self.app.run("adopt")
        self.health.side_effect = TimeoutError()

        with self.assertRaises(TimeoutError):
            self.app.run("rollback")

        self.assertFalse(self.app.record.exists())
        self.assertEqual(self.app.unit.resolve(), self.source)
        self.assertEqual(self.app.boot.resolve(), self.source)
