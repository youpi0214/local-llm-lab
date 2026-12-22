"""Exercise optional examples in the existing offline CI job."""

import shutil
import subprocess
import unittest
from pathlib import Path


class AgentExamples(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_examples(self) -> None:
        folder = Path(__file__).resolve().parents[1] / "examples" / "agent-tools"
        files = ["github-reader.test.mjs", "progress-guard.test.mjs"]
        result = subprocess.run(
            ["node", "--test", *files], cwd=folder, capture_output=True, text=True, timeout=30
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
