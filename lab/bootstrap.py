"""Preview and acquire the latest published stable release into a new folder."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .deploy import version_key
from .releases import COMMIT, published, release_version, stable_tags, stage

MINIMUM_PYTHON = (3, 12)
GUIDE = "docs/onboarding.md"

INTERVIEW = [
    "What should the machine handle and what already works?",
    "Which folders hold existing installations that must be preserved?",
    "Is network access to GitHub allowed for this setup?",
]


def offline() -> bool:
    """Return True when the environment blocks network operations."""

    return os.environ.get("LAB_OFFLINE") == "1"


def require_online() -> None:
    """Refuse every network step while offline is set."""

    if offline():
        raise ValueError("LAB_OFFLINE=1 blocks network bootstrap. Use the manual guide.")


def latest_release() -> tuple[str, str]:
    """Resolve the newest published stable tag to its pinned commit."""

    version = release_version("latest")
    tags = stable_tags()
    if version not in tags:
        raise ValueError("Published release tag is missing. Retry preview later.")
    published(version)
    return version, tags[version]


def preview() -> dict:
    """Report the newest stable release without writing anything."""

    require_online()
    version, commit = latest_release()
    return {"version": version, "commit": commit, "writes": False, "guide": GUIDE}


def acquire(destination: Path, version: str, commit: str, consent: bool) -> None:
    """Stage a verified release into a new folder after explicit consent."""

    require_online()
    if not consent:
        raise ValueError("Consent required. Review preview, then repeat with --consent.")

    version_key(version)
    if not COMMIT.fullmatch(commit):
        raise ValueError("Provide the exact commit printed by preview.")

    tags = stable_tags()
    if tags.get(version) != commit or release_version("latest") != version:
        raise ValueError("Expected the exact previously reviewed release commit.")

    published(version)
    stage(destination, version, commit)


def capabilities(destination: Path | None) -> dict:
    """Check prerequisites offline and suggest safe alternatives for gaps."""

    python_ready = sys.version_info >= MINIMUM_PYTHON
    git_ready = shutil.which("git") is not None

    alternatives = []
    if not python_ready:
        alternatives.append("Install Python 3.12 or newer before continuing.")
    if not git_ready:
        alternatives.append(f"Install Git, or follow {GUIDE}#manual-steps by hand.")
    if offline():
        alternatives.append("Stay offline and plan with the local guides only.")

    return {
        "ready": python_ready and git_ready and not offline(),
        "python": list(sys.version_info[:3]),
        "git": git_ready,
        "offline": offline(),
        "destination_new": destination is None or not destination.exists(),
        "interview": INTERVIEW,
        "alternatives": alternatives,
        "guide": GUIDE,
    }


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action")
    actions.add_parser("check")
    actions.add_parser("preview")

    acquire_parser = actions.add_parser("acquire", allow_abbrev=False)
    acquire_parser.add_argument("--destination", type=Path, required=True, help="New folder")
    acquire_parser.add_argument("--version", required=True, help="Stable version from preview")
    acquire_parser.add_argument("--commit", required=True, help="Exact commit from preview")
    acquire_parser.add_argument(
        "--consent", action="store_true", help="Approve the network download and the new folder"
    )

    return parser


def main() -> None:
    """Run one read-only check or an explicitly consented acquisition."""

    parser = build_parser()
    args = parser.parse_args()
    action = args.action or "check"
    os.umask(0o077)

    try:
        if action == "check":
            report = capabilities(getattr(args, "destination", None))
            print(json.dumps(report, indent=2))
        elif action == "preview":
            print(json.dumps(preview(), indent=2))
        else:
            acquire(args.destination, args.version, args.commit, args.consent)
    except (
        OSError,
        subprocess.SubprocessError,
        KeyError,
        TypeError,
        AttributeError,
        SyntaxError,
    ) as error:
        sys.exit(f"Bootstrap step failed ({type(error).__name__}). Check {GUIDE}.")
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
