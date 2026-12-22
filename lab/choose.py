"""Compare engine, model, backend and quantization options without installing them."""

import argparse
import json
from pathlib import Path

from .discovery import discover
from .ranking import PRIORITIES
from .recommend import OUTPUT_RESERVE_TOKENS, ROLES, load_simulated_host
from .selection import BACKENDS, CATALOG, compare, profiles

QUESTIONS = [
    "Which workload, languages, representative tasks and minimum quality matter?",
    "How much input context and how many simultaneous requests must fit?",
    "Which inference host and backends can you use? Is hardware inspection permitted?",
    "What first-token latency, sustained speed and power draw are acceptable?",
    "What may leave the host? What is the API budget per request in USD?",
    "Do you prefer quality, speed, latency, lower memory or a balance?",
    "May the agent research public model cards and engine documentation?",
]


def build_parser() -> argparse.ArgumentParser:
    """Keep discovery separate from simulation and the initial conversation."""

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--inspect", action="store_true", help="Inspect this inference host")
    source.add_argument("--simulate", type=Path, help="Use a hardware fixture instead")

    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--evidence", type=Path, help="Private observations for this workload")
    parser.add_argument("--role", choices=ROLES, default="coding")
    parser.add_argument("--priority", choices=PRIORITIES, default="balanced")
    parser.add_argument("--backend", choices=BACKENDS)
    parser.add_argument("--context", type=int, default=16384, help="Input tokens per request")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--privacy", choices=["local", "allow-external"], default="local")
    parser.add_argument("--budget-usd", type=float, default=0, help="API cost per request")
    parser.add_argument("--min-quality", type=float, help="Minimum task score in percent")
    parser.add_argument("--min-speed", type=float, help="Minimum generated tokens per second")
    parser.add_argument("--max-latency-ms", type=float, help="Maximum time to first token")
    parser.add_argument("--max-watts", type=float, help="Maximum measured system power")

    return parser


def report(args: argparse.Namespace) -> dict:
    """Read only explicitly selected sources and keep host identifiers out of output."""

    if not args.inspect and not args.simulate:
        return {"questions": QUESTIONS, "guide": "docs/selection.md"}

    observations = {}
    if args.evidence:
        observations = json.loads(args.evidence.read_text(encoding="utf-8"))
        if not isinstance(observations, dict) or not observations:
            raise ValueError("Expected an evidence object")
        if observations.get("synthetic", False) is not False and not args.simulate:
            raise ValueError("Synthetic evidence is for simulated hosts only")

    models = profiles(args.catalog)
    goals = {
        key: value
        for key, value in vars(args).items()
        if key not in ("inspect", "simulate", "catalog", "evidence")
    }
    host = load_simulated_host(args.simulate) if args.simulate else discover()
    result = compare(host, models, goals, observations)
    choices = result["shortlist"]
    leaders = [row["id"] for row in choices if row["rank"] == 1]

    if not choices:
        next_step = "Check conflicts and missing data. Review alternatives before installation."
    elif len(leaders) > 1:
        next_step = "Tied candidates. Gather comparable task results before choosing a winner."
    else:
        next_step = "Verify runtime support, free memory and task quality before deployment."

    return {
        "simulated": bool(args.simulate),
        "synthetic_evidence": observations.get("synthetic", False),
        "goals": goals,
        "output_reserve_tokens": OUTPUT_RESERVE_TOKENS,
        "leaders": leaders,
        "next_step": next_step,
        "memory_basis": "Estimated capacity only. Check available memory under load.",
        **result,
    }


def main() -> None:
    """Emit a JSON comparison or a private-input-safe error."""

    parser = build_parser()
    args = parser.parse_args()
    try:
        result = report(args)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError) as error:
        parser.error(
            f"Check goals, catalog, hardware and evidence against docs/selection.md ({type(error).__name__})."
        )

    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
