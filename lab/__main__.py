"""Local LLM Lab. Inspect locally without installing software or contacting providers."""

import argparse
import json

from .adapters import API_VERSION, builtin_registry
from .deploy import checkout_version
from .discovery import discover
from .doctor import doctor, sanitized
from .planner import CATALOG, catalog, plan
from .recommend import OUTPUT_RESERVE_TOKENS, PRIORITIES, ROLES, load_simulated_host, recommend


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=checkout_version())
    parser.add_argument(
        "action", choices=["discover", "plan", "catalog", "recommend", "adapters", "doctor"]
    )
    parser.add_argument("--profile", choices=["single", "server", "client"], default="single")
    parser.add_argument("--role", default="coding")
    parser.add_argument("--catalog", default=CATALOG)
    parser.add_argument(
        "--context",
        type=int,
        default=16384,
        help=f"Input tokens in addition to the {OUTPUT_RESERVE_TOKENS}-token reply reserve.",
    )
    parser.add_argument(
        "--priority", choices=PRIORITIES, default="balanced", help="Ranking goal for 'recommend'."
    )
    parser.add_argument(
        "--simulate",
        metavar="PATH",
        default=None,
        help="Read a JSON discovery fixture instead of probing this machine.",
    )
    parser.add_argument(
        "--export", action="store_true", help="Print a coarse doctor summary for manual review."
    )

    return parser


def main() -> None:
    """Print a read-only report for the chosen action."""

    parser = build_parser()
    args = parser.parse_args()

    if args.export and args.action != "doctor":
        parser.error("--export applies only to doctor")

    if args.action == "recommend" and args.role not in ROLES:
        parser.error("Choose a role from " + ", ".join(ROLES))

    if args.action == "recommend" and args.context <= 0:
        parser.error("--context requires a positive input token count")

    if args.simulate is not None and args.action not in ("recommend", "doctor"):
        parser.error("--simulate applies only to recommend and doctor")

    try:
        if args.action == "doctor":
            simulated = args.simulate is not None
            host = load_simulated_host(args.simulate) if simulated else discover()
            report = doctor(host, simulated=simulated)
            result = sanitized(report) if args.export else report
        elif args.action == "discover":
            result = discover()
        elif args.action == "adapters":
            registry = builtin_registry()
            result = {
                "api_version": API_VERSION,
                "clients": registry.client_ids(),
                "profiles": [registry.describe(profile) for profile in catalog(args.catalog)],
            }
        elif args.action == "catalog":
            result = catalog(args.catalog)
        elif args.action == "recommend":
            if args.simulate is not None:
                host = load_simulated_host(args.simulate)
            else:
                host = {} if args.profile == "client" else discover()

            result = recommend(
                host,
                catalog(args.catalog),
                args.profile,
                role=args.role,
                context=args.context,
                priority=args.priority,
                simulated=args.simulate is not None,
            )
        else:
            result = plan(discover(), catalog(args.catalog), args.profile, args.role)
    except (OSError, KeyError, TypeError, AttributeError, ValueError) as exc:
        parser.error(f"Cannot build report. Check catalog or system access ({type(exc).__name__}).")

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
