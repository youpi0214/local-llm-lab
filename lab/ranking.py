"""Deterministic ranking of eligible engine/model/quantization combinations.

Pure decisions only: no I/O, no dependencies and no service access. Metrics
are compared only when every eligible row reports one suite and one strong
evidence kind ('measured' or 'published'). Otherwise no winner is fabricated
and rows tie in id order. The 'memory' priority always ranks by estimated
footprint. Only the balanced priority produces a numeric score.
"""

from __future__ import annotations

PRIORITIES = ("balanced", "quality", "speed", "latency", "memory")

# Evidence kinds that support metric comparison. 'estimated' never does.
STRONG_EVIDENCE = ("measured", "published")

# Balanced policy: quality dominates; speed and inverse latency share the rest.
BALANCED_QUALITY_WEIGHT = 0.5
BALANCED_SPEED_WEIGHT = 0.25
BALANCED_LATENCY_WEIGHT = 0.25


def _has_comparable_metrics(rows: list[dict]) -> bool:
    """True when every row carries one suite and one strong evidence kind."""

    metrics = [row["metrics"] for row in rows]

    if any(item is None for item in metrics):
        return False

    suites = {item["suite"] for item in metrics}
    evidence = {item["evidence"] for item in metrics}

    return len(suites) == 1 and len(evidence) == 1 and next(iter(evidence)) in STRONG_EVIDENCE


def _best_metrics(rows: list[dict]) -> dict:
    """Best observed value per metric across the comparable rows."""

    metrics = [row["metrics"] for row in rows]

    return {
        "quality_pct": max(item["quality_pct"] for item in metrics),
        "tokens_per_second": max(item["tokens_per_second"] for item in metrics),
        "ttft_ms": min(item["ttft_ms"] for item in metrics),
    }


def _ratio_to_best(value: float, best: float) -> float:
    """Share of the best for a higher-is-better metric. Neutral when best is zero."""

    if best <= 0:
        return 1.0

    return value / best


def _inverse_ratio_to_best(value: float, best: float) -> float:
    """Share of the best for a lower-is-better metric. Neutral when value is zero."""

    if value <= 0:
        return 1.0

    return best / value


def _balanced_score(metrics: dict, best: dict) -> float:
    """50% quality, 25% speed and 25% inverse latency as ratios to the best."""

    quality = _ratio_to_best(metrics["quality_pct"], best["quality_pct"])
    speed = _ratio_to_best(metrics["tokens_per_second"], best["tokens_per_second"])
    latency = _inverse_ratio_to_best(metrics["ttft_ms"], best["ttft_ms"])

    return (
        BALANCED_QUALITY_WEIGHT * quality
        + BALANCED_SPEED_WEIGHT * speed
        + BALANCED_LATENCY_WEIGHT * latency
    )


def _score_for(row: dict, priority: str, comparable: bool, best: dict | None) -> float | None:
    """Balanced composite score. None for other priorities or weak evidence."""

    if not comparable or best is None or priority != "balanced":
        return None

    return _balanced_score(row["metrics"], best)


def _order_key(row: dict, score: float | None, priority: str, comparable: bool) -> float:
    """Sort value where a smaller value ranks first. Equal keys share a rank."""

    if priority == "memory":
        return float(row["footprint_mib"])

    if not comparable:
        return 0.0

    if score is not None:
        return -score

    metrics = row["metrics"]

    if priority == "quality":
        return -float(metrics["quality_pct"])

    if priority == "speed":
        return -float(metrics["tokens_per_second"])

    return float(metrics["ttft_ms"])


def _rationale(row: dict, priority: str, comparable: bool, score: float | None) -> str:
    """One sentence explaining how this row was ranked."""

    if priority == "memory":
        return f"Ranked by estimated footprint ({row['footprint_mib']} MiB, smaller is better)."

    if not comparable:
        return "Evidence is not comparable across rows. Tied in id order, no winner."

    metrics = row["metrics"]
    source = f"{metrics['evidence']} evidence on suite '{metrics['suite']}'"

    if priority == "quality":
        return f"Ranked by quality_pct {metrics['quality_pct']} ({source})."

    if priority == "speed":
        return f"Ranked by tokens_per_second {metrics['tokens_per_second']} ({source})."

    if priority == "latency":
        return f"Ranked by ttft_ms {metrics['ttft_ms']}, lower is better ({source})."

    return (
        f"Balanced score {score:.3f} from 50% quality, 25% speed and 25% "
        f"inverse latency as ratios to the best ({source})."
    )


def rank(rows: list[dict], priority: str) -> list[dict]:
    """Rank eligible engine/model/quant combinations for one priority.

    Ties share a competition rank (1, 1, 3) and order by id, so the result is
    deterministic. Each returned row is a copy carrying 'rank' (int), 'score'
    (float for the balanced composite, otherwise None) and 'rationale' (str).
    Input rows are never mutated. Raises ValueError for an unknown priority.
    """

    if priority not in PRIORITIES:
        raise ValueError("Invalid priority")

    if not rows:
        return []

    comparable = _has_comparable_metrics(rows)
    best = _best_metrics(rows) if comparable else None

    scored = [(row, _score_for(row, priority, comparable, best)) for row in rows]

    scored.sort(
        key=lambda item: (
            _order_key(item[0], item[1], priority, comparable),
            item[0]["id"],
        )
    )

    results: list[dict] = []
    previous_key: float | None = None
    current_rank = 0

    for index, (row, score) in enumerate(scored):
        key = _order_key(row, score, priority, comparable)

        if key != previous_key:
            current_rank = index + 1
            previous_key = key

        results.append(
            {
                **row,
                "rank": current_rank,
                "score": score,
                "rationale": _rationale(row, priority, comparable, score),
            }
        )

    return results
