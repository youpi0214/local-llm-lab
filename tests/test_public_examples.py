"""Verify the published demos stay reproducible without credentials or live providers."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def example(name: str, *args: str) -> str:
    """Run a standalone example using the same entry point as the guide."""

    return subprocess.check_output(
        [sys.executable, "-B", f"examples/{name}.py", *args],
        cwd=ROOT,
        text=True,
        timeout=10,
    )


class PublicExamples(unittest.TestCase):
    def test_adapter_demo_uses_its_own_registry(self) -> None:
        result = json.loads(example("adapter_demo"))

        self.assertEqual(result, {"simulated": True, "alias": "tiny", "choices": 1})

    def test_report_examples_match_the_renderer(self) -> None:
        for extension in ("md", "html"):
            with self.subTest(extension=extension):
                expected = ROOT / "examples" / "reports" / f"standard.{extension}"
                actual = example("report_demo", "--format", extension)

                self.assertEqual(actual, expected.read_text())
                self.assertIn("SIMULATED", actual)
                self.assertIn("winner basalt-128k-nvfp4-mtp at 140.00", actual)
                self.assertIn("failed checks: answer", actual)
                self.assertNotIn("<script", actual.lower())
                self.assertNotIn("://", actual)
