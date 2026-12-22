"""Ranking of eligible combinations: comparability, priorities, ties and copies."""

import unittest

from lab.ranking import PRIORITIES, rank


def metrics_for(
    evidence: str = "measured",
    suite: str = "synthetic-suite",
    **overrides: object,
) -> dict:
    """Return one synthetic metric record with the given evidence kind."""

    record: dict = {
        "quality_pct": 80.0,
        "tokens_per_second": 20.0,
        "ttft_ms": 100.0,
        "suite": suite,
        "evidence": evidence,
    }
    record.update(overrides)

    return record


def combo(row_id: str, footprint_mib: int = 4096, metrics: dict | None = None) -> dict:
    """Return one synthetic eligible engine/model/quant combination."""

    return {"id": row_id, "footprint_mib": footprint_mib, "metrics": metrics}


class PriorityValidationTests(unittest.TestCase):
    def test_every_priority_is_accepted(self) -> None:
        rows = [combo("a", metrics=metrics_for())]

        for priority in PRIORITIES:
            self.assertEqual(len(rank(rows, priority)), 1)

    def test_invalid_priority_is_rejected(self) -> None:
        rows = [combo("a", metrics=metrics_for())]

        for priority in ("throughput", "Balanced", ""):
            with self.assertRaises(ValueError):
                rank(rows, priority)

    def test_empty_input_returns_empty_list(self) -> None:
        self.assertEqual(rank([], "balanced"), [])


class ComparabilityTests(unittest.TestCase):
    def test_missing_metrics_tie_in_id_order(self) -> None:
        rows = [combo("zeta"), combo("alpha", metrics=metrics_for())]

        results = rank(rows, "balanced")

        self.assertEqual([item["id"] for item in results], ["alpha", "zeta"])
        self.assertEqual([item["rank"] for item in results], [1, 1])
        self.assertTrue(all(item["score"] is None for item in results))
        self.assertIn("not comparable", results[0]["rationale"])

    def test_mixed_suites_do_not_compare(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(suite="suite-one")),
            combo("b", metrics=metrics_for(suite="suite-two")),
        ]

        results = rank(rows, "speed")

        self.assertEqual([item["rank"] for item in results], [1, 1])

    def test_mixed_evidence_kinds_do_not_compare(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(evidence="measured")),
            combo("b", metrics=metrics_for(evidence="published")),
        ]

        results = rank(rows, "quality")

        self.assertEqual([item["rank"] for item in results], [1, 1])

    def test_uniform_estimated_evidence_does_not_compare(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(evidence="estimated", quality_pct=99.0)),
            combo("b", metrics=metrics_for(evidence="estimated", quality_pct=10.0)),
        ]

        results = rank(rows, "quality")

        self.assertEqual([item["id"] for item in results], ["a", "b"])
        self.assertEqual([item["rank"] for item in results], [1, 1])

    def test_uniform_strong_evidence_compares(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(evidence="published", quality_pct=10.0)),
            combo("b", metrics=metrics_for(evidence="published", quality_pct=90.0)),
        ]

        results = rank(rows, "quality")

        self.assertEqual([item["id"] for item in results], ["b", "a"])
        self.assertEqual([item["rank"] for item in results], [1, 2])


class BalancedScoreTests(unittest.TestCase):
    def test_balanced_score_uses_ratios_to_best(self) -> None:
        rows = [
            combo(
                "a",
                metrics=metrics_for(quality_pct=100.0, tokens_per_second=10.0, ttft_ms=200.0),
            ),
            combo(
                "b",
                metrics=metrics_for(quality_pct=50.0, tokens_per_second=20.0, ttft_ms=100.0),
            ),
            combo(
                "c",
                metrics=metrics_for(quality_pct=80.0, tokens_per_second=15.0, ttft_ms=200.0),
            ),
        ]

        results = rank(rows, "balanced")
        scores = {item["id"]: item["score"] for item in results}

        # Bests are quality 100, throughput 20 and ttft 100; a and b tie.
        self.assertAlmostEqual(scores["a"], 0.75)
        self.assertAlmostEqual(scores["b"], 0.75)
        self.assertAlmostEqual(scores["c"], 0.7125)

        ordered = [item["id"] for item in results]
        self.assertEqual(ordered[:2], ["a", "b"])
        self.assertEqual([item["rank"] for item in results], [1, 1, 3])

    def test_tied_scores_share_rank_and_order_by_id(self) -> None:
        rows = [
            combo("z", metrics=metrics_for()),
            combo("a", metrics=metrics_for()),
            combo("m", metrics=metrics_for(quality_pct=10.0)),
        ]

        results = rank(rows, "balanced")

        self.assertEqual([item["id"] for item in results], ["a", "z", "m"])
        self.assertEqual([item["rank"] for item in results], [1, 1, 3])

    def test_zero_quality_best_does_not_divide(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(quality_pct=0.0, tokens_per_second=10.0)),
            combo("b", metrics=metrics_for(quality_pct=0.0, tokens_per_second=20.0)),
        ]

        results = rank(rows, "balanced")
        scores = {item["id"]: item["score"] for item in results}

        # With every quality at zero, both quality ratios stay neutral at 1.0.
        self.assertAlmostEqual(scores["a"], 0.875)
        self.assertAlmostEqual(scores["b"], 1.0)
        self.assertEqual(results[0]["id"], "b")

    def test_single_row_is_comparable_and_ranks_first(self) -> None:
        results = rank([combo("solo", metrics=metrics_for())], "balanced")

        self.assertEqual(results[0]["rank"], 1)
        self.assertAlmostEqual(results[0]["score"], 1.0)


class PriorityTests(unittest.TestCase):
    def test_quality_priority_ranks_by_quality_descending(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(quality_pct=50.0)),
            combo("b", metrics=metrics_for(quality_pct=90.0)),
            combo("c", metrics=metrics_for(quality_pct=90.0)),
        ]

        results = rank(rows, "quality")

        self.assertEqual([item["id"] for item in results], ["b", "c", "a"])
        self.assertEqual([item["rank"] for item in results], [1, 1, 3])
        self.assertTrue(all(item["score"] is None for item in results))

    def test_speed_priority_ranks_by_tokens_per_second(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(tokens_per_second=5.0)),
            combo("b", metrics=metrics_for(tokens_per_second=50.0)),
        ]

        results = rank(rows, "speed")

        self.assertEqual([item["id"] for item in results], ["b", "a"])
        self.assertEqual([item["rank"] for item in results], [1, 2])

    def test_latency_priority_ranks_by_ttft_ascending(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(ttft_ms=500.0)),
            combo("b", metrics=metrics_for(ttft_ms=50.0)),
        ]

        results = rank(rows, "latency")

        self.assertEqual([item["id"] for item in results], ["b", "a"])
        self.assertEqual([item["rank"] for item in results], [1, 2])

    def test_memory_priority_ranks_by_footprint_even_without_metrics(self) -> None:
        rows = [
            combo("z", footprint_mib=8000),
            combo("b", footprint_mib=4000),
            combo("a", footprint_mib=4000, metrics=metrics_for()),
        ]

        results = rank(rows, "memory")

        self.assertEqual([item["id"] for item in results], ["a", "b", "z"])
        self.assertEqual([item["rank"] for item in results], [1, 1, 3])
        self.assertTrue(all(item["score"] is None for item in results))

    def test_single_metric_priority_ties_without_comparable_evidence(self) -> None:
        rows = [
            combo("a", metrics=metrics_for(quality_pct=90.0)),
            combo("b"),
        ]

        results = rank(rows, "quality")

        self.assertEqual([item["id"] for item in results], ["a", "b"])
        self.assertEqual([item["rank"] for item in results], [1, 1])


class CopyTests(unittest.TestCase):
    def test_inputs_are_not_mutated_and_extra_fields_survive(self) -> None:
        row = {
            "id": "a",
            "footprint_mib": 4096,
            "engine": "synthetic-engine",
            "quant": "q4",
            "metrics": metrics_for(),
        }
        snapshot = dict(row)

        results = rank([row], "balanced")

        self.assertEqual(row, snapshot)
        self.assertNotIn("rank", row)
        self.assertIsNot(results[0], row)
        self.assertEqual(results[0]["engine"], "synthetic-engine")
        self.assertEqual(results[0]["quant"], "q4")
        self.assertIsInstance(results[0]["rank"], int)
        self.assertIsInstance(results[0]["rationale"], str)
        self.assertTrue(results[0]["rationale"])

    def test_repeated_ranking_is_deterministic(self) -> None:
        rows = [combo("a", metrics=metrics_for()), combo("b", metrics=metrics_for())]

        self.assertEqual(rank(rows, "balanced"), rank(rows, "balanced"))


if __name__ == "__main__":
    unittest.main()
