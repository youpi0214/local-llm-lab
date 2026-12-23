"""Offline coverage for the read-only optimization advisor."""

import json
import unittest
from pathlib import Path

from lab import advisor, choose, selection
from lab.recommend import load_simulated_host

ROOT = Path(__file__).resolve().parents[1]
HOSTS = ROOT / "examples/hardware"
DEMO = ROOT / "examples/selection/demo.json"
CPU_ONLY = str(HOSTS / "cpu-only.json")


def report(*flags: str) -> dict:
    """Run the real CLI path offline against the CPU fixture."""

    args = choose.build_parser().parse_args(["--simulate", CPU_ONLY, *flags])
    return choose.report(args)


class Advisor(unittest.TestCase):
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

    def result(self, **changes: object) -> dict:
        return selection.compare(self.host, self.models, self.goals | changes, {})

    def model(self, model_id: str) -> dict:
        return next(item for item in self.models if item["id"] == model_id)

    def test_breakdown_separates_weights_and_kv(self) -> None:
        estimate = advisor.breakdown(
            self.model("llama.cpp/qwen3-4b-q4_k_m"), "cpu", self.goals, self.host
        )

        self.assertEqual(estimate["base_mib"], 3406)
        self.assertEqual(estimate["kv_mib"], 3200)
        self.assertEqual(estimate["reserved_tokens"], 20480)
        self.assertEqual(estimate["footprint_mib"], 6606)
        self.assertEqual(set(estimate["pools"]), {"ram"})
        self.assertEqual(estimate["pools"]["ram"]["required_mib"], 10702)
        self.assertEqual(estimate["pools"]["ram"]["headroom"], "adequate")

    def test_kv_scales_with_context_and_concurrency(self) -> None:
        goals = self.goals | {"context": 8192, "concurrency": 2}
        estimate = advisor.breakdown(
            self.model("llama.cpp/qwen3-4b-q4_k_m"), "cpu", goals, self.host
        )

        self.assertEqual(estimate["reserved_tokens"], (8192 + 4096) * 2)
        self.assertEqual(estimate["kv_mib"], 24576 * 160 // 1024)

    def test_unified_memory_is_never_pooled_twice(self) -> None:
        self.host["gpus"] = [{"vendor": "NVIDIA", "unified_memory": True, "vram_mib": 24576}]
        self.host["ram_mib"] = 16384
        estimate = advisor.breakdown(
            self.model("llama.cpp/coder-1.5b-q4_k_m"), "cuda", self.goals, self.host
        )

        # The GPU share counts once inside the shared pool; the aperture
        # adds nothing beyond system RAM.
        self.assertEqual(set(estimate["pools"]), {"shared"})
        self.assertEqual(estimate["pools"]["shared"]["required_mib"], 10922)
        self.assertEqual(estimate["pools"]["shared"]["headroom"], "adequate")

        self.host["ram_mib"] = 10000
        estimate = advisor.breakdown(
            self.model("llama.cpp/coder-1.5b-q4_k_m"), "cuda", self.goals, self.host
        )
        self.assertEqual(estimate["pools"]["shared"]["headroom"], "insufficient")

    def test_headroom_classification(self) -> None:
        self.assertEqual(advisor.headroom(100, None), "unknown")
        self.assertEqual(advisor.headroom(100, 90), "insufficient")
        self.assertEqual(advisor.headroom(100, 100), "tight")
        self.assertEqual(advisor.headroom(100, 110), "tight")
        self.assertEqual(advisor.headroom(100, 112), "adequate")

    def test_no_match_labels_and_agreed_only_alternatives(self) -> None:
        goals = self.goals | {"concurrency": 2}
        advice = advisor.advise(self.host, self.models, goals, self.result(concurrency=2))

        self.assertEqual(advice["status"], "no_match")
        self.assertIsNone(advice["recommendation"])
        self.assertEqual(advice["experiments"], [])
        self.assertTrue(advice["alternatives"])

        for option in advice["alternatives"]:
            self.assertTrue(option["requires_agreement"])
            self.assertEqual(option["concurrency"], 1)
            self.assertGreater(option["footprint_mib"], 0)
            self.assertNotIn(option["backend"], ("cuda", "vulkan", "metal"))

        # The advisor never mutates the requested goals.
        self.assertEqual(goals["concurrency"], 2)

    def test_context_reduction_leaves_output_reserve(self) -> None:
        goals = self.goals | {"context": 10**6}
        advice = advisor.advise(self.host, self.models, goals, self.result(context=10**6))

        self.assertTrue(advice["alternatives"])
        for item in advice["alternatives"]:
            self.assertLessEqual(item["context"] + 4096, self.model(item["profile"])["context"])

    def test_unmet_quality_limit_cannot_be_fixed_by_a_smaller_context(self) -> None:
        goals = self.goals | {"context": 10**6, "min_quality": 95}
        report = self.result(context=10**6, min_quality=95)

        self.assertEqual(advisor.advise(self.host, self.models, goals, report)["alternatives"], [])

    def test_unknown_availability_never_offers_an_alternative(self) -> None:
        self.host.pop("ram_mib")
        advice = advisor.advise(self.host, self.models, self.goals, self.result())

        self.assertEqual(advice["status"], "no_match")
        self.assertEqual(advice["alternatives"], [])
        self.assertIn("unknown", advice["next_step"])

    def test_tie_stays_uncertain_without_a_winner(self) -> None:
        advice = advisor.advise(self.host, self.models, self.goals, self.result())

        self.assertEqual(advice["status"], "uncertain")
        self.assertTrue(any("tied" in reason for reason in advice["uncertain"]))
        self.assertIsNone(advice["recommendation"])
        self.assertEqual(advice["experiments"], [])
        self.assertTrue(all("unknown" in row["quality"] for row in advice["tradeoffs"]))

    def test_measured_leader_is_recommended(self) -> None:
        goals = self.goals | {"role": "chat"}
        observations = json.loads(DEMO.read_text())
        result = selection.compare(self.host, self.models, goals, observations)
        advice = advisor.advise(self.host, self.models, goals, result)

        self.assertEqual(advice["status"], "ok")
        self.assertEqual(advice["uncertain"], [])
        self.assertEqual(advice["recommendation"]["id"], "llama.cpp/qwen3-4b-q4_k_m/cpu")
        self.assertEqual(advice["recommendation"]["confidence"], "measured")
        self.assertEqual(advice["estimate"]["kv_mib"], 3200)
        self.assertEqual(advice["alternatives"], [])

    def test_experiments_follow_workload_and_profile_facts(self) -> None:
        goals = self.goals | {"role": "chat"}
        observations = json.loads(DEMO.read_text())
        result = selection.compare(self.host, self.models, goals, observations)
        advice = advisor.advise(self.host, self.models, goals, result)

        variables = {trial["variable"] for trial in advice["experiments"]}
        self.assertIn("engine", variables)
        self.assertIn("quantization", variables)
        self.assertIn("offload", variables)
        self.assertIn("kv_precision", variables)
        self.assertIn("speculation", variables)
        self.assertIn("mtp", variables)
        self.assertIn("concurrency", variables)
        self.assertNotIn("expert_placement", variables)
        self.assertNotIn("prefix_cache", variables)
        self.assertNotIn("nvme_streaming", variables)

        for trial in advice["experiments"]:
            self.assertTrue(trial["prerequisites"])
            self.assertTrue(trial["measure"])
            self.assertTrue(trial["failure_condition"])
            self.assertTrue(trial["rollback"])

    def test_moe_profile_offers_expert_placement(self) -> None:
        host = load_simulated_host(HOSTS / "reference.json")
        trials = advisor.experiments(
            self.model("basalt/qwen4"), "hybrid", self.goals, host, self.models
        )

        self.assertIn("expert_placement", {trial["variable"] for trial in trials})
        self.assertNotIn("quantization", {trial["variable"] for trial in trials})

    def test_baseline_gate_and_advice_stay_consistent(self) -> None:
        result = report(
            "--role",
            "chat",
            "--evidence",
            str(DEMO),
            "--baseline",
            "llama.cpp/qwen3-8b-q4_k_m/cpu",
            "--advise",
        )
        advice = result["advice"]

        self.assertEqual(result["leaders"], ["llama.cpp/qwen3-8b-q4_k_m/cpu"])
        self.assertEqual(advice["recommendation"]["id"], "llama.cpp/qwen3-8b-q4_k_m/cpu")
        self.assertEqual(advice["baseline"]["quality_pct"], 92)
        gated = {row["id"] for row in result["excluded"] if "baseline_quality" in row["conflicts"]}
        self.assertEqual(gated, {"llama.cpp/qwen3-4b-q4_k_m/cpu", "llama.cpp/qwen3-4b-q8_0/cpu"})
        self.assertNotIn(advice["recommendation"]["id"], gated)

    def test_advise_flag_is_opt_in_and_not_a_goal(self) -> None:
        plain = report("--role", "chat")
        advised = report("--role", "chat", "--advise")

        self.assertNotIn("advice", plain)
        self.assertIn("advice", advised)
        self.assertNotIn("advise", advised["goals"])
        self.assertEqual(plain["shortlist"], advised["shortlist"])

    def test_advice_never_prints_host_values(self) -> None:
        advice = report("--role", "chat", "--evidence", str(DEMO), "--advise")["advice"]
        text = json.dumps(advice)

        self.assertNotIn("32768", text)
        self.assertNotIn("cpu-only", text)


if __name__ == "__main__":
    unittest.main()
