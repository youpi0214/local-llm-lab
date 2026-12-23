"""Offline coverage for comparison, exclusions, unknowns and machine roles."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import choose, selection
from lab.recommend import load_simulated_host

ROOT = Path(__file__).resolve().parents[1]
HOSTS = ROOT / "examples/hardware"
DEMO = ROOT / "examples/selection/demo.json"


class Selection(unittest.TestCase):
    def setUp(self) -> None:
        self.models = selection.profiles()
        self.goals = dict(
            role="coding",
            priority="balanced",
            context=16384,
            concurrency=1,
            privacy="local",
            budget_usd=0,
        )
        self.host = load_simulated_host(HOSTS / "cpu-only.json")

    def compare(self, **changes: object) -> dict:
        return selection.compare(self.host, self.models, self.goals | changes, {})

    def example(self, *flags: str) -> dict:
        args = choose.build_parser().parse_args(
            [
                "--simulate",
                str(HOSTS / "cpu-only.json"),
                "--role",
                "chat",
                "--evidence",
                str(DEMO),
                *flags,
            ]
        )
        return choose.report(args)

    def test_interview_and_simulation_never_probe(self) -> None:
        with patch.object(choose, "discover", side_effect=AssertionError):
            self.assertIn("questions", choose.report(choose.build_parser().parse_args([])))
            self.assertTrue(self.example()["simulated"])

    def test_backends_and_every_profile(self) -> None:
        candidates = set()
        for name, backend in (
            ("cpu-only", "cpu"),
            ("amd", "vulkan"),
            ("apple-silicon", "metal"),
            ("low-vram", "cuda"),
            ("reference", "hybrid"),
        ):
            self.host = load_simulated_host(HOSTS / (name + ".json"))
            report = self.compare()
            self.assertIn(backend, {row["backend"] for row in report["shortlist"]})
            candidates.update(row["id"] for row in report["shortlist"])

        expected = {m["id"] + "/" + backend for m in self.models for backend in m["backends"]}
        self.assertEqual(candidates, expected)

    def test_windows_and_low_vram_fallback(self) -> None:
        self.host.update(os="Windows", arch="AMD64", gpus=[{"vendor": "NVIDIA", "vram_mib": 2048}])
        self.assertEqual({row["backend"] for row in self.compare()["shortlist"]}, {"cpu"})

    def test_reference_uses_observed_peaks_instead_of_nominal_ram(self) -> None:
        self.host = load_simulated_host(HOSTS / "reference.json")
        self.host["ram_mib"] = 31886
        self.host["gpus"][0]["vram_mib"] = 16303
        result = self.compare(backend="hybrid", context=232000)
        self.assertEqual(result["shortlist"][0]["id"], "basalt/qwen4/hybrid")
        self.assertFalse(self.compare(backend="hybrid", context=240000)["shortlist"])

    def test_constraints_and_unknown_metrics(self) -> None:
        for goals in (
            {"concurrency": 2},
            {"context": 32768},
            {"max_watts": 100},
            {"min_quality": 90},
            {"min_speed": 5},
            {"max_latency_ms": 900},
        ):
            self.assertFalse(self.compare(**goals)["shortlist"])

        self.host.pop("ram_mib")
        self.assertFalse(self.compare()["shortlist"])

    def test_budget_and_privacy_are_independent(self) -> None:
        self.models = [copy.deepcopy(self.models[1])]
        self.models[0].update(privacy="external", api_usd=1)
        self.assertFalse(self.compare(budget_usd=2)["shortlist"])
        self.assertFalse(self.compare(privacy="allow-external")["shortlist"])
        self.assertTrue(self.compare(privacy="allow-external", budget_usd=1)["shortlist"])

    def test_synthetic_tradeoffs(self) -> None:
        self.assertTrue(self.example()["synthetic_evidence"])
        self.assertIn("8b", self.example("--priority", "quality")["leaders"][0])
        self.assertIn("4b", self.example("--priority", "speed")["leaders"][0])
        self.assertEqual(
            len(self.example("--max-watts", "85", "--min-quality", "75")["shortlist"]), 1
        )
        self.assertFalse(self.example("--min-speed", "33")["leaders"])
        self.assertFalse(self.example("--max-latency-ms", "299")["leaders"])

    def test_no_synthetic_metrics_on_live_host(self) -> None:
        args = choose.build_parser().parse_args(["--inspect", "--evidence", str(DEMO)])
        with (
            patch.object(choose, "discover", side_effect=AssertionError),
            self.assertRaises(ValueError),
        ):
            choose.report(args)

    def test_invalid_workloads_and_evidence(self) -> None:
        for goals in (
            {"context": True},
            {"concurrency": 0},
            {"budget_usd": float("nan")},
            {"min_quality": 101},
        ):
            with self.assertRaises(ValueError):
                self.compare(**goals)

        for change in ({"role": "coding"}, {"context": 100}, {"concurrency": 2}):
            with self.assertRaises(ValueError):
                selection.evidence(
                    json.loads(DEMO.read_text()) | change, self.goals | {"role": "chat"}
                )

    def test_estimates_cannot_meet_hard_constraints(self) -> None:
        data = json.loads(DEMO.read_text())
        for metric in data["results"].values():
            metric["evidence"] = "estimated"
        goals = self.goals | {"role": "chat", "min_speed": 1}
        self.assertFalse(selection.compare(self.host, self.models, goals, data)["shortlist"])

    def test_matched_baseline_gates_lower_quality(self) -> None:
        baseline_id = "llama.cpp/qwen3-8b-q4_k_m/cpu"
        result = self.example("--baseline", baseline_id)

        self.assertEqual(result["leaders"], [baseline_id])
        self.assertEqual(
            result["baseline"],
            {
                "id": baseline_id,
                "suite": "fictional-chat-cpu-v1",
                "quality_pct": 92,
                "gated": [
                    "llama.cpp/qwen3-4b-q4_k_m/cpu",
                    "llama.cpp/qwen3-4b-q8_0/cpu",
                ],
            },
        )
        conflicts = {
            row["id"]
            for row in result["excluded"]
            if "baseline_quality" in row["conflicts"]
        }
        self.assertEqual(
            conflicts,
            {"llama.cpp/qwen3-4b-q4_k_m/cpu", "llama.cpp/qwen3-4b-q8_0/cpu"},
        )
        self.assertNotIn("baseline", result["goals"])

    def test_matched_baseline_suite_must_match(self) -> None:
        data = json.loads(DEMO.read_text())
        data["results"]["llama.cpp/qwen3-4b-q8_0/cpu"]["suite"] = "fictional-chat-cpu-v2"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.json"
            path.write_text(json.dumps(data))
            args = choose.build_parser().parse_args(
                [
                    "--simulate",
                    str(HOSTS / "cpu-only.json"),
                    "--role",
                    "chat",
                    "--evidence",
                    str(path),
                    "--baseline",
                    "llama.cpp/qwen3-4b-q4_k_m/cpu",
                ]
            )
            result = choose.report(args)

        self.assertEqual(result["baseline"]["gated"], ["llama.cpp/qwen3-4b-q8_0/cpu"])
        q8 = next(row for row in result["excluded"] if row["id"] == "llama.cpp/qwen3-4b-q8_0/cpu")
        self.assertIn("baseline_suite", q8["conflicts"])

    def test_matched_baseline_requires_matching_evidence(self) -> None:
        with self.assertRaises(ValueError):
            self.example("--baseline", "llama.cpp/missing/cpu")

        args = choose.build_parser().parse_args(
            ["--simulate", str(HOSTS / "cpu-only.json"), "--role", "chat", "--baseline", "x"]
        )
        with self.assertRaises(ValueError):
            choose.report(args)

    def test_baseline_is_absent_by_default(self) -> None:
        self.assertIsNone(self.compare()["baseline"])
