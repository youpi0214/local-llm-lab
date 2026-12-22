"""Check public release tags or update a managed OpenCode client from this checkout."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from .deploy import Client, checkout_version, version_key
from .lifecycle import MODES, online, settings
from .releases import COMMIT, stable_tags


def latest_tag() -> str:
    """Select the latest stable version numerically."""

    return max(stable_tags(), key=version_key)


def run(client: Client, action: str) -> None:
    """Keep network discovery separate from local deployment."""

    if action == "recover":
        client.recover()
        return

    target = checkout_version()
    previous = client.current()
    installed = previous.get("version") if previous else None
    label = "unversioned" if previous else "unmanaged"

    if installed is not None:
        version_key(installed)

    print("Checkout", target)
    print("Managed client", installed or label)

    if action == "check":
        if os.environ.get("LAB_OFFLINE") == "1":
            raise ValueError("LAB_OFFLINE=1 blocks network updates.")
        latest = latest_tag()
        print("Latest stable tag", "v" + latest)
        if version_key(latest) > version_key(target):
            print("Newer checkout available. Follow docs/updates.md before applying.")
        if installed and version_key(latest) > version_key(installed):
            print("Newer toolkit available for this client. Preview from the selected release.")
        return

    if not previous:
        raise ValueError("No managed installation. Use lab.deploy preview for initial setup.")

    if action == "rollback":
        if previous.get("operation") != "update":
            raise ValueError("Latest transaction was not an update. Review lab.deploy status.")
        if settings(client)["mode"] == "automatic":
            settings(client, "notify")
            print("Switched to notify before rollback.")
        client.check(rollback=True)
        return

    if client.drift(previous):
        raise ValueError("Managed files changed. Review docs/updates.md before updating.")

    client.deploy(apply=action == "apply", update=True)


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="sync",
        choices=[
            "check",
            "preview",
            "apply",
            "rollback",
            "recover",
            "mode",
            "sync",
            "review",
            "upgrade",
            "stage",
        ],
    )
    parser.add_argument("value", nargs="?", help="Stable version or off, notify, automatic")
    parser.add_argument("--destination", type=Path, help="A new toolkit folder for stage")
    parser.add_argument("--commit", help="Full commit printed by review")

    return parser


def main() -> None:
    """Keep automatic checks on the update entry point only."""

    parser = build_parser()
    args = parser.parse_args()
    os.umask(0o077)

    try:
        client = Client(Path.home())
        if args.commit is not None and args.action not in ("upgrade", "stage"):
            parser.error("--commit applies only to upgrade and stage")
        if (args.action == "stage") != (args.destination is not None):
            parser.error("--destination is required for stage only")

        if args.action == "mode":
            if args.value is not None and args.value not in MODES:
                parser.error("Choose off, notify or automatic")
            print("Update mode", settings(client, args.value)["mode"])
            return

        if args.value is not None:
            if args.action not in ("review", "upgrade", "stage"):
                parser.error("Unexpected version")
            version_key(args.value)

        if args.action in ("upgrade", "stage") and (
            not args.value or not COMMIT.fullmatch(args.commit or "")
        ):
            parser.error("Review the release first. This command requires a version and --commit.")

        if args.action in ("sync", "review", "upgrade", "stage"):
            online(client, args.action, args.value, args.commit, args.destination)
        else:
            run(client, args.action)
    except subprocess.CalledProcessError as error:
        sys.exit(f"Update prerequisite failed ({Path(error.cmd[0]).name}). Check docs/updates.md.")
    except (
        OSError,
        subprocess.SubprocessError,
        KeyError,
        TypeError,
        AttributeError,
        SyntaxError,
    ) as error:
        sys.exit(
            f"Check network, Git, Node, OpenCode and local configuration ({type(error).__name__})."
        )
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
