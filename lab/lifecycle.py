"""Plan and apply managed client releases without replacing the user's checkout."""

import os
import subprocess
import tempfile
import time
from pathlib import Path

from .deploy import FILES, Client, atomic, checked_json, checkout_version, encoded, version_key
from .release_notes import parse_releases, summarize
from .releases import fetch, published, stable_tags, stage

MODES = ("off", "notify", "automatic")
DAY = 24 * 60 * 60


def settings(client: Client, mode: str | None = None) -> dict:
    """Keep cadence and consent private and independent of deployment rollback."""

    path = client.state.parent / "updates.json"
    if path.is_symlink():
        raise ValueError("Review symlinked update settings.")

    data = checked_json(path) if path.exists() else {"mode": "notify", "last_check": 0}
    if mode is not None:
        data = {"mode": mode, "last_check": 0}

    if data.get("mode") not in MODES or type(data.get("last_check")) is not int:
        raise ValueError("Invalid preferences. Reset with lab.update mode off.")

    if mode is not None:
        atomic(path, encoded(data))

    return data


def due(client: Client, now: int) -> str | None:
    """Throttle even failed polls to avoid a network retry loop."""

    data = settings(client)
    elapsed = now - data["last_check"]
    if data["mode"] == "off" or (data["last_check"] and 0 <= elapsed < DAY):
        return None

    data["last_check"] = now
    atomic(client.state.parent / "updates.json", encoded(data))

    return data["mode"]


def review_notes(root: Path, installed: str | None, version: str, tags: dict) -> dict:
    """Require every published version in the comparison to appear exactly once."""

    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    summary = summarize(text, installed, version)
    entries = [draft.version for draft in parse_releases(text)]

    if installed and summary["complete"]:
        low, high = version_key(installed), version_key(version)
        required = [tag for tag in tags if low <= version_key(tag) <= high]
        summary["complete"] = all(entries.count(tag) == 1 for tag in required)

    if summary["complete"]:
        print(
            f"Changes: {summary['features']} features, {summary['fixes']} fixes, {summary['other']} other."
        )
        print(
            "Breaking or migration warning detected."
            if summary["breaking"]
            else "No breaking warning detected in the changelog."
        )
    else:
        print("Incomplete release history. Review changes and migration requirements manually.")
    print("Review", "https://github.com/youpi0214/local-llm-lab/releases/tag/v" + version)
    return summary


def eligible(root: Path, installed: str | None, version: str, summary: dict) -> str:
    """Fail closed on unknown compatibility and require opt-in for patch automation."""

    manifest = root / "configs/client-release.json"
    if not manifest.is_file() or not installed or not summary["complete"] or summary["breaking"]:
        return "manual migration"

    data = checked_json(manifest)
    if type(data.get("schema")) is not int or data["schema"] != 1:
        return "manual migration"

    versions = data.get("opencode")
    if not isinstance(versions, list) or not versions:
        return "manual migration"

    result = subprocess.run(
        ["opencode", "--version"], timeout=10, check=True, capture_output=True, text=True
    )
    actual = result.stdout.strip().removeprefix("opencode ").removeprefix("v")
    version_key(actual)
    if actual not in versions:
        return "manual migration"

    old, new = version_key(installed), version_key(version)
    if new[0] != old[0] or new <= old:
        return "manual migration"

    if (
        old[:2] == new[:2]
        and new[2] == old[2] + 1
        and data.get("automatic_patch") is True
        and summary["fixes"] > 0
        and not summary["features"]
        and not summary["other"]
    ):
        return "automatic patch"

    return "approval required"


def validate_plugin(root: Path) -> None:
    """Check syntax without importing the staged plugin or running its scripts."""

    for name in FILES:
        path = root / "modules/opencode/plugin" / name
        subprocess.run(["node", "--check", str(path)], timeout=15, capture_output=True, check=True)


def process(client: Client, tags: dict, version: str, action: str) -> None:
    """Use the running installer and only the selected release's client payload."""

    previous = client.current()
    installed = previous.get("version") if previous else None
    print("Managed client", installed or ("unversioned" if previous else "unmanaged"))
    print("Selected release", version, tags[version])
    if action == "review":
        print(
            f"Toolkit copy: python3 -B -m lab.update stage {version} --commit {tags[version]} --destination ../local-llm-lab-{version}"
        )

    if installed and version_key(installed) >= version_key(version):
        if client.drift(previous):
            raise ValueError("Managed files changed. Review before continuing.")
        print("No newer client selected.")
        return

    with tempfile.TemporaryDirectory(prefix="lab-release-") as directory:
        root = Path(directory)
        fetch(root, version, tags[version])
        summary = review_notes(root, installed, version, tags)
        decision = eligible(root, installed, version, summary)
        print("Eligibility", decision)

        if decision == "manual migration":
            if action == "upgrade":
                raise ValueError("Follow docs/updates.md. Automatic migration is unsupported.")
            return

        candidate = Client(client.home, release=root)
        if candidate.current() != previous:
            raise ValueError("Client changed during review. Preview again.")

        apply = action == "upgrade" or (action == "automatic" and decision == "automatic patch")
        if apply:
            validate_plugin(root)

        candidate.deploy(apply=apply, update=True)
        if apply:
            print("Verified managed client", version)
        if not apply:
            print(
                f"After approval run python3 -B -m lab.update upgrade {version} --commit {tags[version]}"
            )


def online(
    client: Client,
    action: str,
    version: str | None,
    commit: str | None,
    destination: Path | None = None,
) -> None:
    """Poll on use or act on one explicitly selected version."""

    if os.environ.get("LAB_OFFLINE") == "1":
        raise ValueError("LAB_OFFLINE=1 blocks network updates.")

    if client.pending.exists():
        raise ValueError("Close installers and run lab.update recover first.")

    if action == "sync":
        mode = due(client, int(time.time()))
        if not mode:
            print("Automatic checks disabled or not due.")
            return
        action = mode

    tags = stable_tags()
    target = version or max(tags, key=version_key)
    if target not in tags:
        raise ValueError("Selected stable tag is unavailable.")

    if action in ("upgrade", "stage") and tags[target] != commit:
        raise ValueError("Expected the exact previously reviewed release commit.")

    published(target)
    if action == "stage":
        if destination is None:
            raise ValueError("Provide a new destination.")
        stage(destination, target, tags[target])
        return

    if action == "notify":
        installed = (client.current() or {}).get("version") or checkout_version()
        print("Latest stable tag", "v" + target)
        if version_key(target) > version_key(installed):
            print("Update available. Run python3 -B -m lab.update review", target)
        return

    process(client, tags, target, action)
