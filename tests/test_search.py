import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SearchSetup(unittest.TestCase):
    def test_preserve_secret_and_generate_webui_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            data = home / ".local/share/basalt-local"
            data.mkdir(parents=True)
            (data / "api.key").write_text("test")
            command = [sys.executable, ROOT / "scripts/setup.py", "--searxng"]
            env = dict(os.environ, HOME=directory)
            subprocess.run(command, env=env, check=True)
            settings = home / "basalt-search/settings.yml"
            first = settings.read_text()
            self.assertNotIn("SECRET_KEY_PLACEHOLDER", first)
            subprocess.run(
                command + ["--webui", "http://127.0.0.1:18731"], env=env, check=True
            )
            self.assertEqual(first, settings.read_text())
            web = (data / "settings.env").read_text()
            self.assertIn("WEB_SEARCH_ENGINE=searxng", web)
            self.assertIn("ENABLE_WEB_SEARCH=true", web)

    def test_reject_insecure_origin(self):
        result = subprocess.run(
            [sys.executable, ROOT / "scripts/setup-client.py", "http://example.invalid"],
            capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"HTTPS", result.stderr)
