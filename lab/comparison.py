"""Aggregate benchmark samples into a deterministic comparison summary.

Pure stdlib decision only: no I/O, no service access. The summary never
carries plan details, case prompts or raw error text; failures are counted,
not echoed. Each candidate row reports reliability, quality, median and
range metrics, observed context, estimated footprint and failure counts.

Leaders are recommended only when every candidate ran its full grid
(len(cases) * repeats samples) and produced at least one correct sample.
Otherwise 'leaders' is empty and 'evidence' is None. The evidence object
matches the shape validated by lab.selection.evidence and adds a top-level
synthetic flag. Ranking reuses lab.ranking.rank; tied candidates share
rank one and are listed together in 'leaders'.
"""

from __future__ import annotations

import math
import statistics

from .ranking import rank
from .selection import LIMITS

METRIC_FIELDS = ("tokens_per_second", "ttft_ms", "elapsed_ms")

SOURCE = "lab.comparison"


def _is_number(value: object) -> bool:
    """True for a finite int or float; booleans never qualify."""

    return type(value) in (int, float) and math.isfinite(value)


def _collect(samples: list[dict], field: str) -> list[float]:
    """Finite, non-negative values reported for one metric field."""

    values = []

    for sample in samples:
        value = sample.get(field)

        if _is_number(value) and value >= 0:
            values.append(float(value))

    return values


def _median_range(values: list[float]) -> dict | None:
    """Median plus the observed range; None when no value was reported."""

    if not values:
        return None

    return {
        "min": min(values),
        "median": statistics.median(values),
        "max": max(values),
    }


def _candidate_row(candidate: dict, samples: list[dict], expected: int) -> dict:
    """Aggregate one candidate's samples into a summary row.

    A sample carrying an 'error' key counts as a failure; the remaining
    samples are scored by their 'correct' flag. Unknown values stay None,
    distinct from zero.
    """

    errors = sum(1 for sample in samples if "error" in sample)
    successes = [sample for sample in samples if "error" not in sample]
    correct = sum(1 for sample in successes if sample.get("correct") is True)
    total = len(samples)

    contexts = [
        sample["prompt_tokens"]
        for sample in samples
        if type(sample.get("prompt_tokens")) is int and sample["prompt_tokens"] > 0
    ]

    row = {
        "id": candidate["id"],
        "footprint_mib": candidate["footprint_mib"],
        "samples": total,
        "expected": expected,
        "complete": total == expected and not errors,
        "errors": errors,
        "incorrect": len(successes) - correct,
        "correct": correct,
        "reliability": (total - errors) / total if total else None,
        "quality": correct / len(successes) if successes else None,
        "observed_context": max(contexts) if contexts else None,
    }

    for field in METRIC_FIELDS:
        row[field] = _median_range(_collect(successes, field))

    return row


def _ranking_row(row: dict, suite: str) -> dict:
    """One lab.ranking input row; metrics stay None without usable values."""

    metrics = None

    if row["quality"] is not None:
        tps = row["tokens_per_second"]["median"] if row["tokens_per_second"] else None
        ttft = row["ttft_ms"]["median"] if row["ttft_ms"] else None

        if tps and ttft:
            metrics = {
                "suite": suite,
                "source": SOURCE,
                "evidence": "measured",
                "quality_pct": row["quality"] * 100,
                "tokens_per_second": tps,
                "ttft_ms": ttft,
            }

    return {
        "id": row["id"],
        "footprint_mib": row["footprint_mib"],
        "metrics": metrics,
    }


def _evidence(plan: dict, ranked: list[dict]) -> dict | None:
    """A lab.selection.evidence-shaped object, or None without metric rows."""

    results = {row["id"]: row["metrics"] for row in ranked if row["metrics"] is not None}

    if not results:
        return None

    goals = plan["goals"]

    return {
        "role": goals["role"],
        "context": goals["context"],
        "concurrency": goals["concurrency"],
        "synthetic": plan["synthetic"],
        "results": results,
    }


def summarize(plan: dict, samples: list[dict]) -> dict:
    """Aggregate samples per candidate and rank the leaders.

    Samples for ids missing from the plan are ignored. Ranking reuses
    lab.ranking.rank with the plan priority, so leaders are the rank-one ids
    and tied candidates appear together. 'uncertainty' reports run
    completeness, the synthetic flag, total failed samples and whether the
    leaders are tied. The result never exposes the plan, case prompts or
    raw error text.
    """

    expected = len(plan["cases"]) * plan["repeats"]
    priority = plan["goals"]["priority"]

    grouped = {candidate["id"]: [] for candidate in plan["candidates"]}

    for sample in samples:
        if isinstance(sample, dict) and sample.get("id") in grouped:
            grouped[sample["id"]].append(sample)

    rows = [
        _candidate_row(candidate, grouped[candidate["id"]], expected)
        for candidate in plan["candidates"]
    ]

    complete = all(row["complete"] for row in rows)
    inputs = [_ranking_row(row, plan["suite"]) for row in rows]
    recommended = (
        complete
        and all(row["correct"] > 0 for row in rows)
        and all(item["metrics"] for item in inputs)
    )

    if recommended:
        for row, item in zip(rows, inputs, strict=True):
            metrics = item["metrics"]
            row["unmet_limits"] = [
                key
                for key, (field, direction) in LIMITS.items()
                if plan["goals"].get(key) is not None
                and (field not in metrics or (metrics[field] - plan["goals"][key]) * direction < 0)
            ]

        eligible = [item for item, row in zip(inputs, rows, strict=True) if not row["unmet_limits"]]
        ranked = rank(eligible, priority)
        leaders = [row["id"] for row in ranked if row["rank"] == 1]
        evidence = _evidence(plan, inputs)
    else:
        leaders, evidence = [], None

    return {
        "leaders": leaders,
        "ranking": ranked if recommended else [],
        "rows": rows,
        "uncertainty": {
            "complete": complete,
            "synthetic": plan["synthetic"],
            "failed_samples": sum(row["errors"] for row in rows),
            "ties": len(leaders) > 1,
        },
        "evidence": evidence,
    }
