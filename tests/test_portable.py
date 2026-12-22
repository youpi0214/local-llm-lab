import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PortableCommands(unittest.TestCase):
    def invoke(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-B", "-m", *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=15,
        )

    def test_shared_report_labels_simulation(self) -> None:
        result = self.invoke(
            "lab", "doctor", "--simulate", "examples/hardware/apple-silicon.json", "--export"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["simulated"])
        self.assertNotIn("apple-silicon.json", result.stdout)

    def test_export_cannot_accidentally_print_raw_discovery(self) -> None:
        result = self.invoke("lab", "discover", "--export")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")

    @unittest.skipIf(sys.platform == "linux", "Native non-Linux guards")
    def test_host_tools_explain_linux_requirement(self) -> None:
        for module in ("lab.server", "lab.runtime", "lab.dependencies", "lab.evaluate"):
            with self.subTest(module=module):
                result = self.invoke(module)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Linux", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
