"""Recommendation ranking, simulated discovery fixtures and the read-only CLI."""

import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lab.__main__ import main
from lab.planner import catalog
from lab.recommend import OUTPUT_RESERVE_TOKENS, load_simulated_host

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "examples" / "hardware"
FIXTURE_NAMES = (
    "reference.json",
    "low-vram.json",
    "amd.json",
    "apple-silicon.json",
    "cpu-only.json",
)


class FixtureRejectionTests(unittest.TestCase):
    def test_malformed_fixture_is_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"

            for text in ("[]", "null", '"host"', "42", "{not json"):
                path.write_text(text)

                with self.subTest(fixture=text), self.assertRaises(ValueError):
                    load_simulated_host(path)

    def test_malformed_catalog_samples_are_rejected(self) -> None:
        # The valid record stays inside the model's 32768-token window; every
        # rejection case is a real list hiding one broken sample.
        good = {"tokens": 16384, "ram_mib": 16000, "vram_mib": 9000, "source": "synthetic run"}
        bad_samples = [
            [good, {**good, "tokens": 0}],
            [good, {**good, "tokens": "16384"}],
            [good, {**good, "ram_mib": None}],
            [good, {**good, "vram_mib": -1}],
            [good, {**good, "tokens": 8192, "source": ""}],
            [good, {"tokens": 4096, "ram_mib": 16000, "source": "synthetic run"}],
            [good, {**good, "tokens": 40000}],
        ]

        with TemporaryDirectory() as tmp:
            catalog_path = Path(tmp) / "catalog.json"

            for samples in bad_samples:
                catalog_path.write_text(
                    json.dumps(
                        {
                            "schema": 1,
                            "models": [
                                {
                                    "id": "synthetic/bad",
                                    "engine": "synthetic",
                                    "status": "reference",
                                    "roles": ["coding"],
                                    "context": 32768,
                                    "samples": samples,
                                    "requirements": {"ram_mib": 16384},
                                    "review": ["Review"],
                                }
                            ],
                        }
                    )
                )

                with self.subTest(samples=samples), self.assertRaises(ValueError):
                    catalog(catalog_path)


class SimulatedCliTests(unittest.TestCase):
    def run_cli(self, *args: str) -> str:
        """Run the lab CLI from the repository root and return stdout."""

        proc = subprocess.run(
            [sys.executable, "-m", "lab", *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

        self.assertEqual(proc.returncode, 0, proc.stderr)

        return proc.stdout

    def test_every_fixture_produces_a_simulated_report(self) -> None:
        for name in FIXTURE_NAMES:
            with self.subTest(fixture=name):
                output = self.run_cli("recommend", "--simulate", str(FIXTURES / name))
                result = json.loads(output)

                self.assertIs(result["simulated"], True)
                self.assertEqual(result["context_tokens_requested"], 16384)
                self.assertEqual(result["output_reserve_tokens"], OUTPUT_RESERVE_TOKENS)
                self.assertTrue(result["steps"])
                self.assertTrue(any("simulation fixture" in note for note in result["notes"]))

    def test_reference_fixture_recommends_the_reference_model(self) -> None:
        output = self.run_cli("recommend", "--simulate", str(FIXTURES / "reference.json"))
        result = json.loads(output)

        self.assertIn("basalt/qwen4", [item["id"] for item in result["recommendations"]])
        self.assertTrue(all(item["simulated"] for item in result["recommendations"]))

    def test_low_vram_fixture_conflicts_on_gpu_memory(self) -> None:
        output = self.run_cli("recommend", "--simulate", str(FIXTURES / "low-vram.json"))
        result = json.loads(output)
        entry = result["not_recommended"][0]

        self.assertEqual(result["recommendations"], [])
        self.assertIn("vram_mib", entry["conflicts"])
        self.assertEqual(entry["headroom_mib"]["vram"], 8192 - 12000)

    def test_amd_fixture_conflicts_on_vendor(self) -> None:
        output = self.run_cli("recommend", "--simulate", str(FIXTURES / "amd.json"))
        result = json.loads(output)
        entry = result["not_recommended"][0]

        self.assertEqual(result["recommendations"], [])
        self.assertIn("gpu_vendor", entry["conflicts"])

    def test_apple_silicon_fixture_conflicts_on_platform(self) -> None:
        output = self.run_cli("recommend", "--simulate", str(FIXTURES / "apple-silicon.json"))
        result = json.loads(output)
        entry = result["not_recommended"][0]

        self.assertEqual(result["recommendations"], [])
        self.assertIn("os", entry["conflicts"])
        self.assertIn("arch", entry["conflicts"])

    def test_simulated_cli_never_probes_the_machine(self) -> None:
        argv = ["lab", "recommend", "--simulate", str(FIXTURES / "reference.json")]
        buffer = io.StringIO()

        with (
            patch.object(sys, "argv", argv),
            patch("lab.__main__.discover", side_effect=AssertionError("probed host")),
            redirect_stdout(buffer),
        ):
            main()

        result = json.loads(buffer.getvalue())

        self.assertIs(result["simulated"], True)
        self.assertIn("basalt/qwen4", [item["id"] for item in result["recommendations"]])

    def test_simulate_is_rejected_for_other_actions(self) -> None:
        fixture = str(FIXTURES / "reference.json")

        for action in ("discover", "plan", "catalog"):
            proc = subprocess.run(
                [sys.executable, "-m", "lab", action, "--simulate", fixture],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )

            with self.subTest(action=action):
                self.assertEqual(proc.returncode, 2)
                self.assertIn("--simulate applies only to recommend", proc.stderr)
