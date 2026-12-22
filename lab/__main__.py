"""Local LLM Lab. Inspect locally without installing software or contacting providers."""

import argparse
import json

from .discovery import discover
from .planner import CATALOG, catalog, plan


def main() -> None:
    """Print a read-only report for the chosen action."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["discover", "plan", "catalog"])
    parser.add_argument("--profile", choices=["single", "server", "client"], default="single")
    parser.add_argument("--role", default="coding")
    parser.add_argument("--catalog", default=CATALOG)
    args = parser.parse_args()

    try:
        if args.action == "discover":
            result = discover()
        elif args.action == "catalog":
            result = catalog(args.catalog)
        else:
            result = plan(discover(), catalog(args.catalog), args.profile, args.role)
    except (OSError, KeyError, TypeError, AttributeError, ValueError) as exc:
        parser.error(f"Cannot build report. Check catalog or system access ({type(exc).__name__}).")

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
