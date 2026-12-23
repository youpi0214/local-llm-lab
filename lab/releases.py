"""Retrieve a stable tag from the project into a new, isolated checkout."""

import json
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from .deploy import FILES, checked_json, version_key

REPOSITORY = "https://github.com/youpi0214/local-llm-lab.git"
COMMIT = re.compile("[a-f0-9]{40}")


def git(directory: Path, *args: str) -> str:
    """Avoid user URL rewrites, credential prompts, filters and checkout hooks."""

    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="https",
        GIT_LFS_SKIP_SMUDGE="1",
    )
    result = subprocess.run(
        ["git", "-c", "http.followRedirects=false", "-c", "core.autocrlf=false", *args],
        cwd=directory,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )

    return result.stdout.strip()


def stable_tags() -> dict[str, str]:
    """Resolve lightweight and annotated version tags to pinned commits."""

    with tempfile.TemporaryDirectory() as directory:
        listing = git(Path(directory), "ls-remote", "--tags", REPOSITORY, "refs/tags/v*")

    tags = {}
    for line in listing.splitlines():
        sha, marker, name = line.partition("\trefs/tags/v")
        if not marker or not COMMIT.fullmatch(sha):
            continue

        version = name.removesuffix("^{}")
        try:
            version_key(version)
        except ValueError:
            continue

        if version not in tags or name.endswith("^{}"):
            tags[version] = sha

    if not tags:
        raise ValueError("No stable release tags found. Check the releases page.")

    return tags


def verify_checkout(root: Path, version: str) -> None:
    """Require consistent release metadata and the expected client payload."""

    manifest = checked_json(root / ".release-please-manifest.json")
    actual = (root / "version.txt").read_text(encoding="ascii").strip()
    if manifest.get(".") != version or actual != version:
        raise ValueError("Release version mismatch. No files installed.")

    module = root / "modules/opencode"
    for name in ["oc-hybrid", "instructions.md", "policy.json", *("plugin/" + f for f in FILES)]:
        path = module / name
        if not path.is_file() or not 0 < path.stat().st_size <= 1024 * 1024:
            raise ValueError("Incomplete or oversized client payload.")

    compile((module / "oc-hybrid").read_bytes(), "oc-hybrid", "exec")
    checked_json(module / "policy.json")


def fetch(root: Path, version: str, commit: str) -> None:
    """Fetch into an empty directory. Never run release-provided setup commands."""

    version_key(version)
    if not COMMIT.fullmatch(commit) or any(root.iterdir()):
        raise ValueError("Expected a full commit and empty staging directory.")

    git(root, "init", "--quiet", "--template=")
    git(
        root,
        "-c",
        "fetch.fsckObjects=true",
        "fetch",
        "--depth=1",
        "--no-tags",
        REPOSITORY,
        f"refs/tags/v{version}",
    )
    actual = git(root, "rev-parse", "FETCH_HEAD^{commit}")
    if actual != commit:
        raise ValueError("Tag changed after discovery. Review the release again.")

    modes = git(root, "ls-tree", "-r", commit).splitlines()
    if any(not entry.startswith(("100644 blob ", "100755 blob ")) for entry in modes):
        raise ValueError("Release contains links or unsupported file types.")

    git(root, "checkout", "--quiet", "--detach", commit)
    verify_checkout(root, version)


def release_version(endpoint: str) -> str:
    """Read stable metadata from the project's latest or tag endpoint."""

    url = f"https://api.github.com/repos/youpi0214/local-llm-lab/releases/{endpoint}"
    request = urllib.request.Request(url, headers={"User-Agent": "local-llm-lab-updater"})
    with urllib.request.urlopen(request, timeout=15) as response:
        if response.geturl() != url:
            raise ValueError("Unexpected release URL.")
        release = json.loads(response.read(1024 * 1024))

    if (
        not isinstance(release, dict)
        or not isinstance(release.get("tag_name"), str)
        or not release["tag_name"].startswith("v")
        or not release.get("published_at")
        or release.get("draft") is not False
        or release.get("prerelease") is not False
    ):
        raise ValueError("Expected a published stable release.")

    version = release["tag_name"][1:]
    version_key(version)
    return version


def published(version: str) -> None:
    """Require a published release matching the version selected by the owner."""

    version_key(version)
    if release_version(f"tags/v{version}") != version:
        raise ValueError("Expected a published stable release matching the requested tag.")


def stage(destination: Path, version: str, commit: str) -> None:
    """Keep a verified toolkit in a new directory without touching the previous one."""

    if not destination.parent.is_dir() or destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new folder in an existing directory.")

    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        root = Path(folder) / "checkout"
        root.mkdir()
        fetch(root, version, commit)
        if destination.exists() or destination.is_symlink():
            raise ValueError("Destination changed during staging.")

        root.rename(destination)

    print("Verified detached checkout ready. Keep the old folder for recovery.")
