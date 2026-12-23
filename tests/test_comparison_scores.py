"""Check ranking, uncertainty and evidence export for comparative benchmarks."""

import json
import unittest

from lab.comparison import summarize
from lab.selection import evidence as selection_evidence

COMPARISON_GOALS = {"role": "coding", "context": 8192, "concurrency": 1, "priority": "balanced"}


def comparison_plan(**overrides: object) -> dict:
    """A validated two-candidate plan: two cases, two repeats each."""

    base = {
        "goals": dict(COMPARISON_GOALS),
        "suite": "fixtures/v1",
        "synthetic": True,
        "repeats": 2,
        "cases": [{"prompt": "leak-check-one"}, {"prompt": "leak-check-two"}],
        "candidates": [
            {"id": "alpha", "footprint_mib": 8000},
            {"id": "beta", "footprint_mib": 6000},
        ],
    }
    base.update(overrides)

    return base


def comparison_sample(id: str, case: int, repeat: int, **overrides: object) -> dict:
    """One successful sample with the fields a finished run reports."""

    base = {
        "id": id,
        "case": case,
        "repeat": repeat,
        "correct": True,
        "tokens_per_second": 40.0,
        "ttft_ms": 100.0,
        "prompt_tokens": 1000,
        "elapsed_ms": 5000.0,
    }
    base.update(overrides)

    return base


def comparison_failure(id: str, case: int, repeat: int, error: str = "launch failed") -> dict:
    """One errored sample; its error text must never reach the summary."""

    return {"id": id, "case": case, "repeat": repeat, "error": error}


def full_samples(id: str, **overrides: object) -> list[dict]:
    """The complete four-sample grid for one candidate."""

    return [
        comparison_sample(id, case, repeat, **overrides) for case in range(2) for repeat in range(2)
    ]


class LabComparisonTests(unittest.TestCase):
    def test_incomplete_run_recommends_nothing(self) -> None:
        samples = full_samples("alpha") + full_samples("beta")[:2]
        summary = summarize(comparison_plan(), samples)

        self.assertEqual(summary["leaders"], [])
        self.assertIsNone(summary["evidence"])
        self.assertFalse(summary["uncertainty"]["complete"])

        rows = {row["id"]: row for row in summary["rows"]}
        self.assertTrue(rows["alpha"]["complete"])
        self.assertFalse(rows["beta"]["complete"])
        self.assertEqual(rows["beta"]["samples"], 2)
        self.assertEqual(rows["beta"]["expected"], 4)

    def test_candidate_without_correct_samples_blocks_recommendation(self) -> None:
        samples = full_samples("alpha") + [
            comparison_sample("beta", case, repeat, correct=False)
            for case in range(2)
            for repeat in range(2)
        ]
        summary = summarize(comparison_plan(), samples)

        self.assertEqual(summary["leaders"], [])
        self.assertIsNone(summary["evidence"])
        self.assertTrue(summary["uncertainty"]["complete"])

        beta = summary["rows"][1]
        self.assertEqual(beta["correct"], 0)
        self.assertEqual(beta["incorrect"], 4)
        self.assertEqual(beta["quality"], 0.0)

    def test_complete_run_recommends_the_faster_candidate(self) -> None:
        samples = full_samples("alpha") + full_samples("beta", tokens_per_second=60.0)
        summary = summarize(comparison_plan(), samples)

        self.assertEqual(summary["leaders"], ["beta"])
        self.assertFalse(summary["uncertainty"]["ties"])

        alpha = summary["rows"][0]
        self.assertEqual(alpha["reliability"], 1.0)
        self.assertEqual(alpha["quality"], 1.0)
        self.assertEqual(alpha["footprint_mib"], 8000)
        self.assertEqual(alpha["observed_context"], 1000)
        self.assertEqual(alpha["tokens_per_second"], {"min": 40.0, "median": 40.0, "max": 40.0})

        evidence = summary["evidence"]
        self.assertIsNotNone(evidence)
        self.assertTrue(evidence["synthetic"])
        self.assertEqual(evidence["role"], "coding")
        self.assertEqual(evidence["context"], 8192)
        self.assertEqual(evidence["concurrency"], 1)
        self.assertAlmostEqual(evidence["results"]["beta"]["quality_pct"], 100.0)
        self.assertEqual(evidence["results"]["alpha"]["tokens_per_second"], 40.0)

    def test_evidence_passes_the_selection_validator(self) -> None:
        plan = comparison_plan()
        samples = full_samples("alpha") + full_samples("beta", tokens_per_second=60.0)
        summary = summarize(plan, samples)

        validated = selection_evidence(summary["evidence"], plan["goals"])

        self.assertEqual(set(validated), {"alpha", "beta"})
        self.assertEqual(validated["beta"]["evidence"], "measured")
        self.assertEqual(validated["beta"]["suite"], "fixtures/v1")
        self.assertAlmostEqual(validated["beta"]["tokens_per_second"], 60.0)

    def test_tied_candidates_share_the_leadership(self) -> None:
        samples = full_samples("alpha") + full_samples("beta")
        summary = summarize(comparison_plan(), samples)

        self.assertEqual(summary["leaders"], ["alpha", "beta"])
        self.assertTrue(summary["uncertainty"]["ties"])

    def test_memory_priority_uses_the_estimated_footprint(self) -> None:
        plan = comparison_plan(goals={**COMPARISON_GOALS, "priority": "memory"})
        samples = full_samples("alpha", tokens_per_second=90.0) + full_samples("beta")
        summary = summarize(plan, samples)

        self.assertEqual(summary["leaders"], ["beta"])

    def test_counts_reliability_quality_and_ranges(self) -> None:
        samples = [
            comparison_failure("alpha", 0, 0, error="private failure detail"),
            comparison_sample("alpha", 0, 1, tokens_per_second=10.0),
            comparison_sample("alpha", 1, 0, correct=False, tokens_per_second=20.0),
            comparison_sample("alpha", 1, 1, tokens_per_second=30.0),
        ] + full_samples("beta", tokens_per_second=50.0)
        summary = summarize(comparison_plan(), samples)

        alpha = summary["rows"][0]
        self.assertEqual(alpha["samples"], 4)
        self.assertEqual(alpha["errors"], 1)
        self.assertEqual(alpha["correct"], 2)
        self.assertEqual(alpha["incorrect"], 1)
        self.assertEqual(alpha["reliability"], 0.75)
        self.assertAlmostEqual(alpha["quality"], 2 / 3)
        self.assertEqual(alpha["tokens_per_second"], {"min": 10.0, "median": 20.0, "max": 30.0})
        self.assertEqual(summary["uncertainty"]["failed_samples"], 1)
        self.assertEqual(summary["leaders"], [])

    def test_unknown_values_stay_distinct_from_zero(self) -> None:
        samples = full_samples("beta")
        summary = summarize(comparison_plan(), samples)

        alpha = summary["rows"][0]
        self.assertFalse(alpha["complete"])
        self.assertEqual(alpha["errors"], 0)
        self.assertIsNone(alpha["reliability"])
        self.assertIsNone(alpha["quality"])
        self.assertIsNone(alpha["observed_context"])
        self.assertIsNone(alpha["tokens_per_second"])

    def test_plan_prompts_and_error_text_never_surface(self) -> None:
        samples = [comparison_failure("alpha", 0, 0, error="read /home/example/secret.log")]
        samples += full_samples("alpha")[1:]
        samples += full_samples("beta")
        summary = summarize(comparison_plan(), samples)

        dump = json.dumps(summary)
        self.assertNotIn("leak-check-one", dump)
        self.assertNotIn("leak-check-two", dump)
        self.assertNotIn("/home/example", dump)
        self.assertNotIn("secret.log", dump)
        self.assertNotIn("cases", summary)

    def test_unknown_candidate_and_junk_entries_are_ignored(self) -> None:
        samples = full_samples("alpha") + full_samples("beta")
        samples.append(comparison_sample("gamma", 0, 0))
        samples.append("junk")
        summary = summarize(comparison_plan(), samples)

        self.assertEqual([row["id"] for row in summary["rows"]], ["alpha", "beta"])
        self.assertEqual(summary["leaders"], ["alpha", "beta"])
        self.assertEqual(summary["uncertainty"]["failed_samples"], 0)

    def test_synthetic_flag_follows_the_plan(self) -> None:
        plan = comparison_plan(synthetic=False)
        samples = full_samples("alpha") + full_samples("beta")
        summary = summarize(plan, samples)

        self.assertFalse(summary["uncertainty"]["synthetic"])
        self.assertFalse(summary["evidence"]["synthetic"])

    def test_observed_context_tracks_the_largest_prompt(self) -> None:
        samples = [
            comparison_sample("alpha", 0, 0, prompt_tokens=500),
            comparison_sample("alpha", 0, 1, prompt_tokens=4000),
            comparison_sample("alpha", 1, 0),
            comparison_sample("alpha", 1, 1, prompt_tokens=None),
        ] + full_samples("beta")
        summary = summarize(comparison_plan(), samples)

        self.assertEqual(summary["rows"][0]["observed_context"], 4000)


class BaselineGateTests(unittest.TestCase):
    """A designated baseline gates regressions and leaks, never the run shape."""

    def test_faster_regressing_candidate_cannot_win_or_leak(self) -> None:
        plan = comparison_plan(baseline="alpha")
        samples = full_samples("alpha") + [
            comparison_sample("beta", 0, 0, tokens_per_second=60.0),
            comparison_sample("beta", 0, 1, tokens_per_second=60.0),
            comparison_sample("beta", 1, 0, correct=False, tokens_per_second=60.0),
            comparison_sample("beta", 1, 1, tokens_per_second=60.0),
        ]
        summary = summarize(plan, samples)

        self.assertEqual(summary["leaders"], ["alpha"])
        self.assertEqual(summary["uncertainty"]["gated"], ["beta"])
        self.assertEqual(list(summary["evidence"]["results"]), ["alpha"])
        self.assertEqual(set(selection_evidence(summary["evidence"], plan["goals"])), {"alpha"})

        finding = next(item for item in summary["negative_findings"] if item["id"] == "beta")
        self.assertTrue(finding["gated"])
        self.assertEqual(finding["regressed_cases"], [1])

        tradeoff = next(item for item in summary["tradeoffs"] if item["id"] == "beta")
        self.assertAlmostEqual(tradeoff["speed"]["change"], 1.5)
        self.assertEqual(tradeoff["speed"]["vs_baseline"], "better")
        self.assertEqual(tradeoff["latency"]["vs_baseline"], "equal")
        self.assertAlmostEqual(tradeoff["quality"]["change"], -25.0)
        self.assertEqual(tradeoff["quality"]["vs_baseline"], "worse")
        self.assertAlmostEqual(tradeoff["memory"]["change"], 2000)
        self.assertEqual(tradeoff["memory"]["vs_baseline"], "better")
        self.assertTrue(tradeoff["gated"])

    def test_unstable_candidate_is_gated_and_suppresses_the_run(self) -> None:
        plan = comparison_plan(baseline="alpha")
        samples = full_samples("alpha") + [
            comparison_failure("beta", 0, 0),
            comparison_sample("beta", 0, 1),
            comparison_sample("beta", 1, 0),
            comparison_sample("beta", 1, 1),
        ]
        summary = summarize(plan, samples)

        # The unchanged global contract still suppresses every leader.
        self.assertEqual(summary["leaders"], [])
        self.assertIsNone(summary["evidence"])
        self.assertEqual(summary["uncertainty"]["gated"], ["beta"])

        finding = next(item for item in summary["negative_findings"] if item["id"] == "beta")
        self.assertEqual(finding["stability_errors"], 1)
        self.assertTrue(finding["gated"])
        self.assertEqual(finding["regressed_cases"], [])

    def test_baseline_cases_need_full_agreement(self) -> None:
        plan = comparison_plan(baseline="alpha")
        samples = [
            comparison_sample("alpha", 0, 0),
            comparison_sample("alpha", 0, 1),
            comparison_sample("alpha", 1, 0),
            comparison_sample("alpha", 1, 1, correct=False),
        ] + [
            comparison_sample("beta", 0, 0, correct=False),
            comparison_sample("beta", 0, 1),
            comparison_sample("beta", 1, 0),
            comparison_sample("beta", 1, 1),
        ]
        summary = summarize(plan, samples)

        # Case 1 was not fully passed by the baseline, so only case 0 counts.
        self.assertEqual(summary["baseline"]["passed_cases"], [0])
        self.assertEqual(summary["leaders"], ["alpha"])
        self.assertEqual(summary["uncertainty"]["gated"], ["beta"])

        finding = next(item for item in summary["negative_findings"] if item["id"] == "beta")
        self.assertEqual(finding["regressed_cases"], [0])

    def test_unknown_baseline_candidate_is_rejected(self) -> None:
        plan = comparison_plan(baseline="gamma")

        with self.assertRaises(ValueError):
            summarize(plan, full_samples("alpha") + full_samples("beta"))

    def test_without_a_baseline_the_summary_stays_legacy(self) -> None:
        plan = comparison_plan()
        samples = full_samples("alpha") + full_samples("beta")
        summary = summarize(plan, samples)

        self.assertIsNone(summary["baseline"])
        self.assertIsNone(summary["tradeoffs"])
        self.assertEqual(summary["negative_findings"], [])
        self.assertEqual(summary["comparison_kind"], "unknown")
        self.assertEqual(summary["uncertainty"]["gated"], [])
        self.assertEqual(summary["leaders"], ["alpha", "beta"])

    def test_tradeoffs_stay_unknown_without_medians(self) -> None:
        plan = comparison_plan(baseline="alpha")
        beta = []

        for case in range(2):
            for repeat in range(2):
                sample = comparison_sample("beta", case, repeat)
                del sample["tokens_per_second"]
                beta.append(sample)

        summary = summarize(plan, full_samples("alpha") + beta)
        tradeoff = summary["tradeoffs"][0]

        self.assertIsNone(tradeoff["speed"]["value"])
        self.assertIsNone(tradeoff["speed"]["change"])
        self.assertEqual(tradeoff["speed"]["vs_baseline"], "unknown")


class ComparisonKindTests(unittest.TestCase):
    """Configuration records classify engine vs configuration vs model runs."""

    def record(self, **overrides: object) -> dict:
        base = {"model_revision": "rev-1", "engine_build": "build-1", "quant": "q4_k_m"}
        base.update(overrides)

        return base

    def kind(self, records: dict) -> str:
        plan = comparison_plan(configurations=records)
        samples = full_samples("alpha") + full_samples("beta")

        return summarize(plan, samples)["comparison_kind"]

    def test_equal_model_precision_engine_comparison(self) -> None:
        records = {"alpha": self.record(), "beta": self.record(engine_build="build-2")}

        self.assertEqual(self.kind(records), "engine")

    def test_engine_and_cache_change_is_mixed(self) -> None:
        records = {
            "alpha": self.record(),
            "beta": self.record(engine_build="build-2", kv_cache="q8"),
        }

        self.assertEqual(self.kind(records), "mixed")

    def test_configuration_tradeoff(self) -> None:
        records = {"alpha": self.record(), "beta": self.record(kv_cache="q8")}

        self.assertEqual(self.kind(records), "configuration")

    def test_model_and_mixed_comparisons(self) -> None:
        other_model = self.record(model_revision="rev-2")
        self.assertEqual(self.kind({"alpha": self.record(), "beta": other_model}), "model")
        self.assertEqual(
            self.kind(
                {
                    "alpha": self.record(),
                    "beta": self.record(model_revision="rev-2", engine_build="build-2"),
                }
            ),
            "mixed",
        )

    def test_thin_evidence_stays_unknown(self) -> None:
        # Partial coverage, a missing identity field and identical records
        # all leave the compared dimension unknown.
        thin_identity = {"alpha": {"quant": "q8"}, "beta": self.record(engine_build="build-2")}
        self.assertEqual(self.kind({"alpha": self.record()}), "unknown")
        self.assertEqual(self.kind(thin_identity), "unknown")
        self.assertEqual(self.kind({"alpha": self.record(), "beta": self.record()}), "unknown")

    def test_rows_carry_their_configuration_record(self) -> None:
        plan = comparison_plan(configurations={"beta": {"kv_cache": "q8"}})
        summary = summarize(plan, full_samples("alpha") + full_samples("beta"))
        rows = {row["id"]: row for row in summary["rows"]}

        self.assertEqual(rows["beta"]["configuration"], {"kv_cache": "q8"})
        self.assertIsNone(rows["alpha"]["configuration"])


if __name__ == "__main__":
    unittest.main()
