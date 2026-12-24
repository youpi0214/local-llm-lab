"""Compare engine, model, backend and quantization options without installing them."""

import argparse
import json
import re
from pathlib import Path

from . import accelerators, advisor
from .discovery import DEFAULT_TOOLS, discover
from .inventory import TOOL_ENGINES, inventory
from .ranking import PRIORITIES
from .recommend import OUTPUT_RESERVE_TOKENS, ROLES, load_simulated_host
from .selection import CATALOG, compare, profiles

QUESTIONS = [
    "Which engines, models and quantizations already work? What must be kept or ruled out?",
    "Which model directories may be listed privately? Are any runtimes outside PATH?",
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
    source.add_argument(
        "--inventory", type=Path, help="Use a strict manual accelerator inventory instead"
    )

    base = parser.add_mutually_exclusive_group()
    base.add_argument("--catalog", type=Path, help="Replace the bundled profiles")
    base.add_argument("--no-bundled", action="store_true", help="Skip the bundled catalog")
    parser.add_argument("--local-profiles", type=Path, action="append", default=[])
    parser.add_argument(
        "--research", type=Path, action="append", default=[], help="Reviewed offline profile file"
    )
    parser.add_argument(
        "--compatibility", type=Path, help="Optional engine compatibility catalog for this host"
    )
    parser.add_argument(
        "--device-index",
        type=int,
        default=0,
        help="Device ordinal screened against the compatibility catalog (default GPU 0)",
    )
    parser.add_argument(
        "--model-dir", type=Path, action="append", default=[], help="List model basenames privately"
    )
    parser.add_argument(
        "--command", action="append", default=[], help="Additional runtime executable name"
    )
    parser.add_argument("--engine", help="Limit candidates to one engine")
    parser.add_argument(
        "--installed-only", action="store_true", help="Require engine detection on PATH"
    )
    parser.add_argument("--evidence", type=Path, help="Private observations for this workload")
    parser.add_argument(
        "--baseline",
        metavar="ID",
        help="Gate measured candidates against this matched shortlist id",
    )
    parser.add_argument(
        "--advise",
        action="store_true",
        help="Add read-only optimization advice for the result",
    )
    parser.add_argument("--role", choices=ROLES, default="coding")
    parser.add_argument("--priority", choices=PRIORITIES, default="balanced")
    parser.add_argument("--backend", help="Bundled or custom backend identifier")
    parser.add_argument("--context", type=int, default=16384, help="Input tokens per request")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--privacy", choices=["local", "allow-external"], default="local")
    parser.add_argument("--budget-usd", type=float, default=0, help="API cost per request")
    parser.add_argument("--min-quality", type=float, help="Minimum task score in percent")
    parser.add_argument("--min-speed", type=float, help="Minimum generated tokens per second")
    parser.add_argument("--max-latency-ms", type=float, help="Maximum time to first token")
    parser.add_argument("--max-watts", type=float, help="Maximum measured system power")

    return parser


def inspect_inputs(args: argparse.Namespace) -> tuple[dict, dict]:
    """Observe host software before consulting any catalogs."""

    if args.simulate and args.model_dir:
        raise ValueError("Simulation cannot inspect real model directories")

    for name in args.command:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", name):
            raise ValueError("Supply a command name without paths or arguments")

    if args.inventory:
        if args.command:
            raise ValueError("A manual inventory cannot check PATH; remove --command")

        host = accelerators.load_inventory(args.inventory)
        return host, inventory(host, args.model_dir, [])

    extra = tuple(sorted((set(TOOL_ENGINES) | set(args.command)) - set(DEFAULT_TOOLS)))
    host = load_simulated_host(args.simulate) if args.simulate else discover(DEFAULT_TOOLS + extra)
    tools = host.get("tools", [])
    if not isinstance(tools, list) or not all(isinstance(name, str) for name in tools):
        raise ValueError("Expected a list of tool names")

    return host, inventory(host, args.model_dir, args.command)


def collect(args: argparse.Namespace, engines: list[str]) -> list[dict]:
    """Keep origins explicit and reject ambiguous profile or observation IDs."""

    sources = [(p, "local") for p in args.local_profiles]
    sources.extend((p, "research") for p in args.research)
    if not args.no_bundled:
        sources.append((args.catalog or CATALOG, "custom" if args.catalog else "bundled"))

    seen = set()
    detected = {engine.casefold() for engine in engines}
    result = []
    for path, origin in sources:
        for profile in profiles(path):
            key = profile["id"]
            if key in seen:
                raise ValueError("Duplicate profile ID across sources")

            seen.add(key)
            profile["origin"] = origin
            profile["detected"] = profile["engine"].casefold() in detected
            result.append(profile)

    return result


def report(args: argparse.Namespace) -> dict:
    """Read only explicitly selected sources and keep host identifiers out of output."""

    if args.inventory and (args.inspect or args.simulate):
        raise ValueError("Choose one host evidence source")

    if args.device_index < 0:
        raise ValueError("The device index cannot be negative")

    if args.device_index and not args.compatibility:
        raise ValueError("--device-index needs a compatibility catalog; add --compatibility")

    if args.baseline and not args.evidence:
        raise ValueError("A matched baseline requires --evidence")

    if not args.inspect and not args.simulate and not args.inventory:
        return {"questions": QUESTIONS, "guide": "docs/selection.md"}

    observations = {}
    if args.evidence:
        observations = json.loads(args.evidence.read_text(encoding="utf-8"))
        if not isinstance(observations, dict) or not observations:
            raise ValueError("Expected an evidence object")
        if observations.get("synthetic", False) is not False and not args.simulate:
            raise ValueError("Synthetic evidence is for simulated hosts only")

    host, local = inspect_inputs(args)
    models = collect(args, local["engines"])
    goals = {
        key: value
        for key, value in vars(args).items()
        if key
        not in (
            "inspect",
            "simulate",
            "inventory",
            "catalog",
            "compatibility",
            "device_index",
            "evidence",
            "baseline",
            "advise",
            "command",
            "local_profiles",
            "research",
            "model_dir",
            "no_bundled",
        )
    }

    compatibility = None
    engine_status = None
    if args.compatibility:
        entries = accelerators.load_catalog(args.compatibility)
        compatibility = accelerators.screen_host(host, entries, device_index=args.device_index)
        host = accelerators.select_device(host, args.device_index)
        engine_status = dict(compatibility["by_engine"])
        for engine, builds in compatibility["by_backend"].items():
            engine_status[engine] = "unknown"
            for backend, verdict in builds.items():
                engine_status[f"{engine}/{backend}"] = verdict
                if engine == "basalt" and backend == "cuda":
                    engine_status["basalt/hybrid"] = verdict

    result = compare(host, models, goals, observations, engine_status, baseline=args.baseline)
    if args.advise:
        result["advice"] = advisor.advise(host, models, goals, result)
    choices = result["shortlist"]
    leaders = [row["id"] for row in choices if row["rank"] == 1]

    represented = {
        model["engine"].casefold()
        for model in models
        if args.role in model["roles"] and model["status"] in ("reference", "experimental")
    }
    missing = [name for name in local["engines"] if name.casefold() not in represented]
    if args.engine and args.engine.casefold() not in represented | {
        name.casefold() for name in missing
    }:
        missing.append(args.engine)

    specialized = [
        entry["id"]
        for entry in (compatibility or {}).get("entries", [])
        if entry["status"] == "compatible"
    ]

    if missing:
        next_step = "Review uncovered engines with the owner before choosing. Add local profiles or request research permission."
    elif not choices:
        if specialized:
            next_step = (
                "A specialized engine build claims this accelerator, but no profile covers it. "
                "Upstream claims are untested; review the exact revision with the owner first."
            )
        else:
            next_step = "Check conflicts and missing data. Review alternatives before installation."
    elif len(leaders) > 1:
        next_step = "Tied candidates. Gather comparable task results before choosing a winner."
    else:
        next_step = "Verify runtime support, free memory and task quality before deployment."

    return {
        "inventory": local,
        "unprofiled_engines": missing,
        "profile_sources": sorted({model["origin"] for model in models}),
        "simulated": bool(args.simulate),
        "manual_inventory": bool(args.inventory),
        "synthetic_evidence": observations.get("synthetic", False),
        "compatibility": compatibility,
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
