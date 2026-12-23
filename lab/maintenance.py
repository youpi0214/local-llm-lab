"""Opt-in startup update notices and a read-only maintenance inventory."""

import argparse
import os
import re
import subprocess
import sys
import time
from contextlib import suppress
from pathlib import Path

from .deploy import ROOT, Client, checked_json, checkout_version, version_key
from .lifecycle import due, settings
from .releases import stable_tags

# Match the plugin's reservation grace period: the advisory check is bounded,
# so a much older lock can only belong to a crashed launcher.
LOCK_STALE_SECONDS = 15 * 60
RELEASE_URL = "https://github.com/youpi0214/local-llm-lab/releases/tag/v"
UNIT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.@-]*[.]service")


def claim_lock(path: Path) -> bool:
    """Claim the advisory startup lock. A fresh lock means another launch is running."""

    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.open("xb").close()
        return True
    except FileExistsError:
        pass
    except OSError:
        return False

    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return False

    if age < LOCK_STALE_SECONDS or path.is_symlink():
        return False

    # Reclaim a stale lock once. due() still serializes the daily check, so a
    # lost race can only duplicate a poll, never a notice or an install.
    try:
        path.unlink()
        path.open("xb").close()
        return True
    except OSError:
        return False


def launch(client: Client, now: int) -> str | None:
    """Return one advisory line for a newer release, or None when silent.

    The launcher never installs, never runs release-provided code and never
    raises: a suppressed or failed check leaves client startup untouched.
    """

    try:
        mode = settings(client)["mode"]
    except (OSError, ValueError):
        return (
            "Update settings unreadable. Preserve updates.json privately, move it aside, "
            "then choose a mode. Nothing was installed."
        )

    if mode == "off" or os.environ.get("LAB_OFFLINE") == "1":
        return None

    lock = client.state.parent / "launch.lock"
    if not claim_lock(lock):
        return None

    try:
        # due() records the check before polling, so a failure consumes the day.
        if due(client, now) in (None, "off"):
            return None

        tags = stable_tags()
        installed = (client.current() or {}).get("version") or checkout_version()
        latest = max(tags, key=version_key)
        if version_key(latest) <= version_key(installed):
            return None

        return (
            f"Update available: v{latest} (installed {installed}). "
            f"Review before approving: python3 -B -m lab.update review {latest}. "
            "Nothing was installed."
        )
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        return (
            f"Update check failed ({type(error).__name__}). "
            "Nothing was installed. See docs/updates.md."
        )
    finally:
        with suppress(OSError):
            lock.unlink(missing_ok=True)


def relationship(installed: str, checkout: str) -> str:
    """Describe the version gap between the managed client and this checkout."""

    old, new = version_key(installed), version_key(checkout)

    if new > old:
        return "Relationship: checkout is newer. Preview with python3 -B -m lab.update preview."

    if new < old:
        return (
            "Relationship: managed client is newer. Do not downgrade; "
            "run planning from a matching checkout."
        )

    return "Relationship: client and checkout match."


def opencode_report() -> str:
    """Probe the installed CLI once and compare it with the supported list."""

    supported: list[str] = []
    manifest = ROOT / "configs/client-release.json"

    if manifest.is_file():
        try:
            data = checked_json(manifest)
        except (OSError, ValueError):
            data = {}

        schema, versions = data.get("schema"), data.get("opencode")
        if type(schema) is int and schema == 1 and isinstance(versions, list):
            supported = [item for item in versions if isinstance(item, str)]

    try:
        result = subprocess.run(
            ["opencode", "--version"], timeout=10, check=True, capture_output=True, text=True
        )
    except (OSError, subprocess.SubprocessError):
        return "OpenCode CLI: unknown (not detected). Compatibility remains unknown."

    version = result.stdout.strip().removeprefix("opencode ").removeprefix("v")
    try:
        version_key(version)
    except ValueError:
        return "OpenCode CLI: unknown (unreadable version). Compatibility remains unknown."

    if not supported:
        return f"OpenCode CLI: {version} - supported list unavailable. Compatibility unknown."

    if version in supported:
        return f"OpenCode CLI: {version} - verified against configs/client-release.json."

    return f"OpenCode CLI: {version} - not in the supported list. Plan a manual migration."


def service_report(profile: Path) -> str:
    """List recorded user units without querying, starting or executing them."""

    if not profile.is_file():
        return "Services: none recorded. Toolkit updates never touch services."

    try:
        data = checked_json(profile)
    except ValueError as error:
        raise ValueError("Invalid service profile. Review it privately.") from error

    names = data.get("units")
    valid = (
        isinstance(names, list)
        and names
        and all(isinstance(name, str) and UNIT.fullmatch(name) for name in names)
    )
    if not valid:
        raise ValueError("Invalid service profile. Review it privately.")

    listed = ", ".join(names)
    return f"Services: {listed} - versions unknown. Verify with python3 -B -m lab.deploy server."


def inventory(client: Client, profile: Path) -> None:
    """Print an offline comparison of the checkout, managed client and services."""

    checkout = checkout_version()
    record = client.current()
    data = settings(client)

    print(f"Checkout: {checkout}")

    version = None
    if record is None:
        print("Managed client: unmanaged. Preview setup with python3 -B -m lab.deploy preview.")
    else:
        version = record.get("version")
        operation = record.get("operation") or "operation unknown"
        print(f"Managed client: {version or 'unversioned'} ({operation})")

        if client.pending.exists():
            print("Transaction: unfinished. Run python3 -B -m lab.update recover first.")

        try:
            changed = client.drift(record)
        except (KeyError, TypeError):
            changed = None

        if changed is None:
            print("Transaction record: unreadable. Review lab.deploy status manually.")
        elif changed:
            print(f"Drift since deployment: {', '.join(changed)}. Review before updating.")
        else:
            print("Managed files match the recorded deployment.")

    if version:
        try:
            print(relationship(version, checkout))
        except ValueError:
            print("Relationship: versions unreadable. Review the managed client manually.")

    print(opencode_report())
    print(service_report(profile))

    last = data["last_check"]
    stamp = time.strftime("%Y-%m-%d", time.localtime(last)) if last > 0 else "never"
    print(f"Update mode: {data['mode']} (last check {stamp}).")

    notes = [RELEASE_URL + checkout]
    if version and version != checkout:
        try:
            version_key(version)
        except ValueError:
            pass
        else:
            notes.append(RELEASE_URL + version)

    print("Notes: " + " ".join(notes))


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action")
    actions.add_parser("launch")
    actions.add_parser("opencode")
    review = actions.add_parser("inventory")
    review.add_argument(
        "--profile",
        type=Path,
        default=Path.home() / ".config/local-llm-lab/server.json",
        help="Private profile listing recorded user units",
    )

    return parser


def main() -> None:
    """Run one maintenance action without installing anything."""

    parser = build_parser()
    args = parser.parse_args()
    if args.action == "opencode":
        # A failed advisory process must never prevent the foreground client starting.
        with suppress(OSError):
            subprocess.Popen(
                [sys.executable, "-B", "-m", "lab.maintenance", "launch"],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=sys.stderr,
            )

        sys.exit(subprocess.call(["opencode"]))

    os.umask(0o077)

    try:
        client = Client(Path.home())
        action = args.action or "inventory"

        if action == "launch":
            notice = launch(client, int(time.time()))
            if notice:
                print(notice)
            return

        inventory(
            client, getattr(args, "profile", Path.home() / ".config/local-llm-lab/server.json")
        )
    except ValueError as error:
        sys.exit(str(error))
    except (
        OSError,
        OverflowError,
        subprocess.SubprocessError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        sys.exit(f"Check local state and prerequisites ({type(error).__name__}).")


if __name__ == "__main__":
    main()
