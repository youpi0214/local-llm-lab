"""Guide a first run without installing software or contacting a provider."""

import argparse
import json
from pathlib import Path

from .discovery import discover
from .planner import CATALOG, catalog
from .recommend import PRIORITIES, ROLES, load_simulated_host, recommend

QUESTIONS = [
    "Do you want a walkthrough or a plan for specific modules?",
    "What should the machine handle and how much input context do you need?",
    "Where should inference run? Choose single, server or client.",
    "Which models, endpoints and clients already work?",
    "What balance of quality, latency, speed and power matters for concurrent users?",
    "What may leave this machine and which downloads or costs are acceptable?",
]

RECOVERY = "Record the original state privately and agree on recovery before making changes."


def route(report: dict, existing: bool) -> tuple[str, str]:
    """Select the next conversation using evidence and the owner's intent."""

    if report["profile"] == "client":
        return "verify-endpoint", "docs/clients.md"

    if existing:
        return "inspect-existing", "docs/deployments.md"

    if not report["recommendations"]:
        return "review-constraints", "docs/recommendations.md"

    return "review-candidates", "docs/onboarding.md"


def guide(report: dict, existing: bool) -> dict:
    """Separate simulated evidence from an actual deployment decision."""

    path, guide_path = route(report, existing)
    steps = []

    if report["simulated"]:
        steps.append("Example only. Ask before inspecting the actual machine.")
    if existing:
        steps.append("Preserve the working setup. Verify it before proposing changes.")

    if path == "inspect-existing":
        steps.append("Identify the running service. Use Basalt checks only for a matching service.")
    elif path == "verify-endpoint":
        steps.append("Keep inference remote. Confirm the trusted endpoint and model privately.")
    elif path == "review-constraints":
        steps.append(
            "Stop before installing. Discuss missing evidence or a trusted remote endpoint."
        )
    else:
        steps.append(
            "Review the shortlist, runtime support, disk space and license with the owner."
        )

    steps.extend([RECOVERY, "Confirm scope before installation, downloads or live requests."])

    return {
        "path": path,
        "comparison_guide": None if report["profile"] == "client" else "docs/selection.md",
        "guide": guide_path,
        "completion_guide": "docs/completion.md",
        "existing": existing,
        "simulated": report["simulated"],
        "steps": steps,
        "verify": [
            "Check the expected endpoint and model identity before an approved small request.",
            "Verify a real reply in the chosen interface unless explicitly declined.",
            "Verify authenticated access off the home network unless explicitly declined.",
            "Test accepted tools separately. Simulated and blocked checks remain unfinished.",
        ],
        "assessment": report,
    }


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["client", "server", "single"])
    parser.add_argument("--existing", action="store_true")
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--role", choices=ROLES, default="coding")
    parser.add_argument("--context", type=int, default=16384)
    parser.add_argument("--priority", choices=PRIORITIES, default="balanced")

    source = parser.add_mutually_exclusive_group()
    source.add_argument("--simulate", type=Path)
    source.add_argument("--inspect", action="store_true", help="Run local hardware discovery")

    return parser


def main() -> None:
    """Without arguments print only questions for the user and their agent."""

    parser = build_parser()
    args = parser.parse_args()

    if not args.profile:
        if args.inspect or args.simulate or args.existing:
            parser.error("Choose --profile first")
        print(json.dumps({"questions": QUESTIONS, "guide": "docs/onboarding.md"}, indent=2))
        return

    if args.context <= 0:
        parser.error("Choose a positive input context")

    if args.profile == "client":
        if args.inspect or args.simulate:
            parser.error("Client planning does not require hardware discovery")
    elif not (args.inspect or args.simulate):
        parser.error("Choose --simulate PATH or authorize local discovery with --inspect")

    try:
        models = catalog(args.catalog)
        host = {}
        if args.simulate:
            host = load_simulated_host(args.simulate)
        elif args.inspect:
            host = discover()

        report = recommend(
            host, models, args.profile, args.role, args.context, args.priority, bool(args.simulate)
        )
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        parser.error(
            f"Check the catalog, hardware profile or system access ({type(error).__name__})"
        )

    print(json.dumps(guide(report, args.existing), indent=2))


if __name__ == "__main__":
    main()
