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


if __name__ == "__main__":
    unittest.main()
