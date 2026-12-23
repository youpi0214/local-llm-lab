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

Optional plan extensions:

- ``configurations`` maps candidate ids to reviewed configuration records.
  ``comparison_kind`` classifies them as an equal-model precision engine
  comparison, a configuration tradeoff, a model comparison, a mix or
  unknown.
- ``baseline`` names one candidate as the reference. A candidate that loses
  a case the baseline passed or fails stability is gated: it cannot lead
  and its metrics are withheld from evidence. ``tradeoffs`` compares every
  other candidate with the baseline per goal, ``negative_findings`` records
  regressions, instability, incomplete grids and unmet limits, and
  ``uncertainty['gated']`` lists the withheld ids.
"""

from __future__ import annotations

import math
import statistics

from .ranking import rank
from .selection import LIMITS

METRIC_FIELDS = ("tokens_per_second", "ttft_ms", "elapsed_ms")

SOURCE = "lab.comparison"

# Configuration fields that identify what is being compared; the rest are
# runtime knobs whose variation makes the run a configuration tradeoff.
IDENTITY_FIELDS = ("model_revision", "engine_build", "quant")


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


def _median(row: dict, field: str) -> float | None:
    """Median of one metric field for a candidate row, or None."""

    block = row[field]

    return block["median"] if block else None


def _comparison_kind(configurations: dict, candidate_ids: list[str]) -> str:
    """Classify the compared dimension; 'unknown' whenever evidence is thin.

    Every candidate needs a record with non-empty identity fields. One model
    with several engine builds is an engine comparison; one engine with
    several models is a model comparison; both differ is a mix. Equal
    identity with differing runtime knobs is a configuration tradeoff.
    """

    records = [configurations.get(candidate_id) for candidate_id in candidate_ids]

    if any(not isinstance(record, dict) for record in records):
        return "unknown"

    identities = [tuple(record.get(field) for field in IDENTITY_FIELDS) for record in records]

    for item in identities:
        if any(not isinstance(value, str) or not value.strip() for value in item):
            return "unknown"

    models = {(model, quant) for model, _, quant in identities}
    engines = {engine for _, engine, _ in identities}

    if len(models) > 1 and len(engines) > 1:
        return "mixed"
    if len(models) > 1:
        return "model"
    if len(engines) > 1:
        controls = [{k: v for k, v in r.items() if k not in IDENTITY_FIELDS} for r in records]
        if any(control != controls[0] for control in controls[1:]):
            return "mixed"

        return "engine"

    if any(record != records[0] for record in records[1:]):
        return "configuration"

    return "unknown"


def _baseline_reference(plan: dict, grouped: dict[str, list[dict]]) -> dict | None:
    """The designated baseline, its fully passed cases and its medians."""

    reference_id = plan.get("baseline")

    if reference_id is None:
        return None

    rows = {candidate["id"]: candidate for candidate in plan["candidates"]}

    if reference_id not in rows:
        raise ValueError("Unknown baseline candidate")

    samples = grouped[reference_id]
    by_case: dict[int, list[dict]] = {}

    for sample in samples:
        case = sample.get("case")

        if type(case) is int:
            by_case.setdefault(case, []).append(sample)

    passed = [
        index
        for index in range(len(plan["cases"]))
        if by_case.get(index) and all(sample.get("correct") is True for sample in by_case[index])
    ]

    expected = len(plan["cases"]) * plan["repeats"]
    row = _candidate_row(rows[reference_id], samples, expected)

    return {
        "id": reference_id,
        "passed_cases": passed,
        "quality_pct": row["quality"] * 100 if row["quality"] is not None else None,
        "tokens_per_second": _median(row, "tokens_per_second"),
        "ttft_ms": _median(row, "ttft_ms"),
        "footprint_mib": row["footprint_mib"],
    }


def _regressed_cases(samples: list[dict], passed: list[int]) -> list[int]:
    """Case indices the baseline fully passed but this candidate answered wrong."""

    regressed = set()

    for sample in samples:
        case = sample.get("case")

        if (
            type(case) is int
            and case in passed
            and "error" not in sample
            and sample.get("correct") is not True
        ):
            regressed.add(case)

    return sorted(regressed)


def _gated_ids(
    grouped: dict[str, list[dict]], rows: list[dict], baseline: dict | None
) -> tuple[set[str], dict[str, list[int]]]:
    """Candidates blocked from leadership and evidence, with their regressed cases.

    A gated candidate lost a case the baseline fully passed or failed
    stability (errors or an incomplete grid). The baseline never gates
    itself. The global completeness contract is unchanged; gating adds a
    per-case regression check on top.
    """

    if baseline is None:
        return set(), {}

    gated, regressed = set(), {}

    for row in rows:
        candidate_id = row["id"]

        if candidate_id == baseline["id"]:
            continue

        lost = _regressed_cases(grouped[candidate_id], baseline["passed_cases"])

        lower_quality = (
            baseline["quality_pct"] is not None
            and row["quality"] is not None
            and row["quality"] * 100 < baseline["quality_pct"]
        )
        if lost or lower_quality or not row["complete"]:
            gated.add(candidate_id)
            regressed[candidate_id] = lost

    return gated, regressed


def _unmet_limits(row: dict, goals: dict) -> list[str]:
    """Goal limits the row's medians miss, or cannot verify without metrics."""

    if row["quality"] is None:
        return []

    metrics = {
        "quality_pct": row["quality"] * 100,
        "tokens_per_second": _median(row, "tokens_per_second"),
        "ttft_ms": _median(row, "ttft_ms"),
    }

    unmet = []

    for key, (field, direction) in LIMITS.items():
        limit = goals.get(key)

        if limit is None:
            continue

        value = metrics.get(field)

        if value is None or (value - limit) * direction < 0:
            unmet.append(key)

    return unmet


def _ratio_status(ratio: float | None) -> str:
    """Direction of a ratio to the baseline; above one is better."""

    if ratio is None:
        return "unknown"
    if ratio == 1:
        return "equal"

    return "better" if ratio > 1 else "worse"


def _delta_status(delta: float | None) -> str:
    """Direction of a positive-is-better change against the baseline."""

    if delta is None:
        return "unknown"
    if delta == 0:
        return "equal"

    return "better" if delta > 0 else "worse"


def _goal_shift(row: dict, baseline: dict, field: str, higher_better: bool) -> dict:
    """One metric as a ratio to the baseline; None without both medians."""

    value = _median(row, field)
    base = baseline[field]

    if value is None or base is None or base <= 0 or value <= 0:
        return {"value": value, "change": None, "vs_baseline": "unknown"}

    ratio = value / base if higher_better else base / value

    return {"value": value, "change": ratio, "vs_baseline": _ratio_status(ratio)}


def _quality_shift(row: dict, baseline: dict) -> dict:
    """Quality percentage point change against the baseline."""

    value = row["quality"] * 100 if row["quality"] is not None else None
    base = baseline["quality_pct"]
    delta = None if value is None or base is None else value - base

    return {"value": value, "change": delta, "vs_baseline": _delta_status(delta)}


def _memory_shift(row: dict, baseline: dict) -> dict:
    """Footprint saving in MiB against the baseline; positive is better."""

    value = row["footprint_mib"]
    delta = baseline["footprint_mib"] - value

    return {"value": value, "change": delta, "vs_baseline": _delta_status(delta)}


def _tradeoffs(rows: list[dict], baseline: dict | None, gated: set[str]) -> list[dict] | None:
    """Per-goal shifts of every non-baseline candidate against the baseline."""

    if baseline is None:
        return None

    entries = []

    for row in rows:
        if row["id"] == baseline["id"]:
            continue

        entries.append(
            {
                "id": row["id"],
                "speed": _goal_shift(row, baseline, "tokens_per_second", True),
                "latency": _goal_shift(row, baseline, "ttft_ms", False),
                "quality": _quality_shift(row, baseline),
                "memory": _memory_shift(row, baseline),
                "gated": row["id"] in gated,
            }
        )

    return entries


def _negative_findings(
    rows: list[dict], goals: dict, baseline: dict | None, gated: set[str], regressed: dict
) -> list[dict]:
    """What did not work per candidate: regressions, instability and missed goals.

    A candidate appears when it regressed a baseline case, failed stability,
    missed or could not verify a goal limit, or was gated. 'regressed_cases'
    is present only when the plan designates a baseline.
    """

    findings = []

    for row in rows:
        candidate_id = row["id"]
        lost = regressed.get(candidate_id, [])
        unmet = _unmet_limits(row, goals)
        incomplete = row["samples"] < row["expected"]

        if not (lost or candidate_id in gated or row["errors"] or incomplete or unmet):
            continue

        entry = {
            "id": candidate_id,
            "gated": candidate_id in gated,
            "stability_errors": row["errors"],
            "incomplete": incomplete,
            "unmet_limits": unmet,
        }

        if baseline is not None:
            entry["regressed_cases"] = lost

        findings.append(entry)

    return findings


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


def _evidence(plan: dict, ranked: list[dict], excluded: set[str]) -> dict | None:
    """A lab.selection.evidence-shaped object, or None without metric rows.

    Gated candidates are withheld: their measurements must not leak into
    the evidence consumed by lab.selection.
    """

    results = {
        row["id"]: row["metrics"]
        for row in ranked
        if row["metrics"] is not None and row["id"] not in excluded
    }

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
    completeness, the synthetic flag, total failed samples, baseline-gated
    ids and whether the leaders are tied. The result never exposes the plan,
    case prompts or raw error text.

    Plan 'configurations' add a per-row 'configuration' record and a
    'comparison_kind' classification. Plan 'baseline' activates the quality
    gate: candidates that lost a baseline case or failed stability cannot
    lead and are withheld from evidence. 'tradeoffs' then compares every
    other candidate with the baseline per goal and 'negative_findings'
    records regressions, instability, incomplete grids and unmet limits.
    """

    expected = len(plan["cases"]) * plan["repeats"]
    goals = plan["goals"]
    priority = goals["priority"]
    candidate_ids = [candidate["id"] for candidate in plan["candidates"]]

    grouped = {candidate_id: [] for candidate_id in candidate_ids}

    for sample in samples:
        if isinstance(sample, dict) and sample.get("id") in grouped:
            grouped[sample["id"]].append(sample)

    rows = [
        _candidate_row(candidate, grouped[candidate["id"]], expected)
        for candidate in plan["candidates"]
    ]

    configurations = plan.get("configurations", {})

    for row in rows:
        row["configuration"] = configurations.get(row["id"])

    baseline = _baseline_reference(plan, grouped)
    gated, regressed = _gated_ids(grouped, rows, baseline)

    complete = all(row["complete"] for row in rows)
    inputs = [_ranking_row(row, plan["suite"]) for row in rows]
    recommended = (
        complete
        and all(row["correct"] > 0 for row in rows)
        and all(item["metrics"] for item in inputs)
    )

    if recommended:
        for row in rows:
            row["unmet_limits"] = _unmet_limits(row, goals)

        eligible = [
            item
            for item, row in zip(inputs, rows, strict=True)
            if not row["unmet_limits"] and row["id"] not in gated
        ]
        ranked = rank(eligible, priority)
        leaders = [row["id"] for row in ranked if row["rank"] == 1]
        evidence = _evidence(plan, inputs, gated)
    else:
        ranked, leaders, evidence = [], [], None

    return {
        "leaders": leaders,
        "ranking": ranked,
        "rows": rows,
        "comparison_kind": _comparison_kind(configurations, candidate_ids),
        "baseline": baseline,
        "tradeoffs": _tradeoffs(rows, baseline, gated),
        "negative_findings": _negative_findings(rows, goals, baseline, gated, regressed),
        "uncertainty": {
            "complete": complete,
            "synthetic": plan["synthetic"],
            "failed_samples": sum(row["errors"] for row in rows),
            "gated": sorted(gated),
            "ties": len(leaders) > 1,
        },
        "evidence": evidence,
    }
