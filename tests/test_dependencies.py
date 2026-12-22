"""Check dependency detection without accessing a real server."""

import json
import tempfile
import unittest
from pathlib import Path

from lab.dependencies import audit, references
from lab.server import Server


class DependencyTests(unittest.TestCase):
    def test_prefix_boundaries(self) -> None:
        home = Path("/home/example")
        root = home / "old"

        for prefix in ("~", "%h", "$HOME", "${HOME}", str(home)):
            self.assertTrue(references(f"Environment=PATH={prefix}/old/lib", root, home))
            self.assertFalse(references(f"{prefix}/older/lib", root, home))

    def test_private_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            root = home / "old"
            root.mkdir()
            profile = home / "server.json"
            profile.write_text(json.dumps({"units": ["example.service"], "key_file": "~/old/key"}))
            app = Server(home, profile)
            app.unit.parent.mkdir(parents=True)
            app.state.mkdir(parents=True)
            app.record.write_text(json.dumps({"source": str(root / "original")}))
            app.unit.write_text(
                "ExecStart=/bin/basalt serve --config %h/config --api-key-file %h/old/key"
            )
            (home / "config").write_text('{"model":"~/old/model"}')
            (root / "key").write_text("never-print")
            process = home / "proc/9999999"
            process.mkdir(parents=True)
            for name in ("exe", "cwd"):
                (process / name).symlink_to(home)
            (process / "cmdline").write_text("worker")
            (process / "maps").write_text(str(root / "lib"))
            before = app.record.read_bytes()

            report = audit(app, root, home / "proc")

            self.assertEqual(report["processes"], 1)
            self.assertEqual(len(report["references"]), 6)
            self.assertNotIn("never-print", str(report))
            self.assertNotIn(str(home), str(report))
            self.assertEqual(before, app.record.read_bytes())
