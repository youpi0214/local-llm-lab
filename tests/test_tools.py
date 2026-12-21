import json
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

register = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/setup-tools.py")
)["register"]


class ToolRegistration(unittest.TestCase):
    def test_backup_and_conflict(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(Path, "home", return_value=Path(directory)),
            patch("subprocess.run") as run,
            patch("subprocess.check_output", return_value="✓ context7 connected"),
        ):
            config = Path(directory) / ".config/opencode/opencode.json"
            config.parent.mkdir(parents=True)
            original = '{"mcp":{"servers":{"searxng":{}}}}'
            config.write_text(original)
            register({"context7": ["node", "server"]})
            self.assertEqual(
                config.with_suffix(".json.before-tools").read_text(), original
            )
            run.assert_any_call(
                (
                    "opencode",
                    "mcp",
                    "add",
                    "context7",
                    "--global",
                    "--",
                    "node",
                    "server",
                ),
                check=True,
            )
            config.write_text(
                json.dumps({"mcp": {"servers": {"context7": {"command": ["custom"]}}}})
            )
            run.reset_mock()
            with self.assertRaises(SystemExit):
                register({"context7": ["node", "server"]})
            run.assert_not_called()
