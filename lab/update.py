"""Check public release tags or update a managed OpenCode client from this checkout."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from .deploy import Client, checkout_version, version_key

REPOSITORY = "https://github.com/youpi0214/local-llm-lab.git"


def latest_tag() -> str:
    """Read stable versions without fetching code or changing local Git refs."""

    result = subprocess.run(
        ["git", "ls-remote", "--tags", "--refs", REPOSITORY, "refs/tags/v*"],
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )

    versions = []
    for line in result.stdout.splitlines():
        _, marker, version = line.partition("\trefs/tags/v")
        if not marker:
            continue

        try:
            versions.append(version_key(version))
        except ValueError:
            continue

    if not versions:
        raise ValueError("No stable release tags found. Check the releases page.")

    return ".".join(map(str, max(versions)))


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
        client.check(rollback=True)
        return

    if client.drift(previous):
        raise ValueError("Managed files changed. Review docs/updates.md before updating.")

    client.deploy(apply=action == "apply", update=True)


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "preview", "apply", "rollback", "recover"])

    return parser


def main() -> None:
    """Require an explicit action, including for the public network check."""

    parser = build_parser()
    args = parser.parse_args()
    os.umask(0o077)

    try:
        run(Client(Path.home()), args.action)
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, AttributeError) as error:
        sys.exit(f"Check Git access and local configuration ({type(error).__name__}).")
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
