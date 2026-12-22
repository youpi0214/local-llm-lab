"""Exercise mode selection and the actual worker with disposable homes."""

import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))

import quick
import sampling
from make_plan import build, mode_plan

ROOT = Path(__file__).resolve().parents[1]


class CampaignModes(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.state = self.home / ".local/state/ai-campaign"

    def invoke(self, *args: str, expected: int = 0) -> str:
        result = subprocess.run(
            [sys.executable, "-B", "orchestrator/campaign.py", *args],
            cwd=ROOT,
            env=dict(os.environ, HOME=str(self.home), PATH=str(self.home)),
            text=True,
            capture_output=True,
            timeout=25,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def test_preview_and_skip_make_no_workspace(self) -> None:
        modes = json.loads(self.invoke("preview"))
        self.assertEqual(
            {k: len(v["jobs"]) for k, v in modes.items()},
            {
                "skip": 0,
                "quick": 1,
                "standard": 4,
                "comprehensive": 6,
            },
        )

        self.invoke("init", "--mode", "skip")
        self.invoke("start", "--mode", "quick", expected=2)
        self.invoke("init", "other.json", "--mode", "standard", expected=2)
        self.assertFalse(self.state.exists())

    def test_presets_keep_pinned_inputs_and_selection(self) -> None:
        standard = mode_plan("standard")["jobs"]
        comprehensive = mode_plan("comprehensive")["jobs"]
        self.assertEqual(standard, comprehensive[:4])
        self.assertEqual(len({tuple(job["runtime"]) for job in standard}), 4)

        for job, original in zip(comprehensive, build()["jobs"], strict=True):
            self.assertEqual(job["weights"], original["weights"])
            self.assertIn("orchestrator/sampling.py", job["files"])

        for target in comprehensive[4:]:
            self.assertTrue(target["select"])
            self.assertEqual(target["needs"], [job["name"] for job in standard])

    def test_quick_never_overwrites_an_existing_study(self) -> None:
        self.invoke("init", "--mode", "quick")
        plan = self.state / "plan.json"
        original = plan.read_bytes()

        self.invoke("init", "--mode", "standard", expected=1)
        self.invoke("init", "--mode", "skip")
        self.assertEqual(plan.read_bytes(), original)
        self.assertFalse((self.state / "attempts").exists())

    def test_managed_server_key_precedes_fresh_install(self) -> None:
        default = self.home / ".local/share/basalt-local/api.key"
        default.parent.mkdir(parents=True)
        default.touch(mode=0o600)
        self.assertEqual(quick.key_path(self.home), default)

        profile = self.home / ".config/local-llm-lab/server.json"
        profile.parent.mkdir(parents=True)
        managed = self.home / "managed.key"
        profile.write_text(json.dumps({"key_file": str(managed)}))

        with self.assertRaises(ValueError):
            quick.key_path(self.home)

        managed.touch(mode=0o600)
        self.assertEqual(quick.key_path(self.home), managed)
        managed.chmod(0o644)
        with self.assertRaises(ValueError):
            quick.key_path(self.home)

    def test_quick_without_key_fails_once(self) -> None:
        self.invoke("init", "--mode", "quick")
        self.invoke("start", "--foreground", expected=2)
        self.invoke("resume", "--foreground", expected=2)
        row = self.rows()["basalt-quick"]
        self.assertEqual(row["state"], "failed")
        self.assertEqual(row["attempts"], 1)

    def rows(self) -> dict:
        return json.loads((self.state / "STATE.json").read_text())["jobs"]

    def prepare_mock_runtime(self) -> None:
        runtime = self.home / ".local/share/basalt-local/runtime"
        binary = runtime / "bin/basalt"
        binary.parent.mkdir(parents=True)
        binary.write_text(
            "#!" + sys.executable + "\n" + (ROOT / "tests/mock_basalt.py").read_text()
        )
        binary.chmod(0o700)

        task = runpy.run_path(str(ROOT / "benchmarks/fixtures.py"))["task"]
        for case, name in enumerate(("answer", "checkout", "deploy")):
            (runtime / f"{name}.json").write_text(json.dumps(task(case)[1]))

    def test_serial_selection_reports_and_resume(self) -> None:
        for mode in ("standard", "comprehensive"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                self.home = Path(tmp)
                self.state = self.home / ".local/state/ai-campaign"
                self.prepare_mock_runtime()
                plan = mode_plan(mode)
                plan["simulated"] = True

                for job in plan["jobs"]:
                    for field in ("weights", "vram_mib", "ram_mib"):
                        del job[field]

                    job["files"] = ["orchestrator/sampling.py"]
                    job["hardware"] = False

                source = self.home / "simulated.json"
                source.write_text(json.dumps(plan))
                self.invoke("init", str(source))
                self.invoke("start", "--foreground")
                before = self.rows()

                for row in before.values():
                    self.assertEqual(row["state"], "done")
                    self.assertGreater(row["result"]["peak_ram_mib"], 0)
                    self.assertIsNone(row["result"]["peak_vram_mib"])

                if mode == "comprehensive":
                    self.assertEqual(
                        before["basalt-232k-2"]["selected"], before["basalt-232k-1"]["selected"]
                    )
                    self.assertEqual(before["basalt-232k-2"]["result"]["input"], 232000)

                for ext in ("html", "md"):
                    report = self.state / ("comparison." + ext)
                    self.assertEqual(report.stat().st_mode & 0o777, 0o600)
                    self.assertIn(plan["jobs"][0]["name"], report.read_text())
                    self.assertIn("SIMULATED", report.read_text())
                    report.unlink()

                self.invoke("resume", "--foreground")
                self.assertEqual(before, self.rows())
                self.assertTrue((self.state / "comparison.html").is_file())


class ProbeTests(unittest.TestCase):
    def test_tool_and_patch_quality_are_separate(self) -> None:
        call = {"function": {"name": "submit_patch", "arguments": '{"choice":"A"}'}}
        response = {"choices": [{"message": {"tool_calls": [call]}}]}
        result = quick.evaluate(response, 0.5)
        self.assertEqual(result["checks"], {"answer": False, "tool": True})

        call["function"]["arguments"] = '{"choice":"B"}'
        self.assertTrue(quick.evaluate(response, 0.5)["passed"])

        response["choices"][0]["message"]["tool_calls"].append(call)
        self.assertFalse(quick.evaluate(response, 0.5)["passed"])

    def test_memory_peaks_use_device_zero(self) -> None:
        peaks = {}
        with (
            patch.object(
                sampling, "budget", return_value={"MemTotal": 10000, "MemAvailable": 3000}
            ),
            patch.object(sampling, "gpu", side_effect=["512\n8000", "128", None]),
        ):
            for _ in range(3):
                sampling.sample(peaks)

        self.assertEqual(peaks, {"peak_ram_mib": 7000, "peak_vram_mib": 512})
