"""Find references to a legacy Basalt workspace without displaying private paths."""

import argparse
import os
import re
import sys
from pathlib import Path

from .deploy import checked_json
from .server import Server, runtime_paths


def references(text: str, root: Path, home: Path) -> bool:
    """Recognize literal, shell and systemd home paths at a directory boundary."""

    expanded = text
    for prefix in ("%h/", "~/", "$HOME/", "${HOME}/"):
        expanded = expanded.replace(prefix, f"{home}/")

    return bool(re.search(re.escape(str(root)) + r"""(?=$|[/\s"'\x00:])""", expanded))


def process_count(root: Path, home: Path, proc: Path) -> tuple[int, int]:
    """Count accessible user processes referencing the tree without recording arguments."""

    active = skipped = 0

    for entry in proc.glob("[0-9]*"):
        if entry.name == str(os.getpid()):
            continue

        try:
            if entry.stat().st_uid != os.getuid():
                continue

            paths = [os.readlink(entry / name) for name in ("cwd", "exe")]
            paths.append((entry / "cmdline").read_text(errors="replace"))
            paths.append((entry / "maps").read_text(errors="replace"))

            if any(references(path, root, home) for path in paths):
                active += 1
        except OSError:
            skipped += 1

    return active, skipped


def audit(app: Server, root: Path, proc: Path = Path("/proc")) -> dict:
    """Inventory references, never authorizing removal from a negative scan."""

    if not root.is_dir() or root.is_symlink() or root.resolve() != root or root == app.home:
        raise ValueError("Supply a real absolute legacy directory without symlinks")

    config, key = runtime_paths(app.unit, app.home)
    record = checked_json(app.record)
    locations = {
        "service": app.unit,
        "production config": config,
        "verification profile": app.profile,
        "rollback journal": app.record,
    }
    hits = set()

    for label, path in locations.items():
        if path.resolve().is_relative_to(root) or references(path.read_text(), root, app.home):
            hits.add(label)

    if key.is_relative_to(root):
        hits.add("authentication key")

    if Path(record["source"]).resolve().is_relative_to(root):
        hits.add("original unit")

    containers = app.home / ".config/containers/systemd"
    for unit in containers.glob("*.container"):
        if references(unit.read_text(), root, app.home):
            hits.add("container definition")

    active, skipped = process_count(root, app.home, proc)

    return {"references": sorted(hits), "processes": active, "unreadable": skipped}


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--profile", type=Path, default=Path.home() / ".config/local-llm-lab/server.json"
    )

    return parser


def main() -> None:
    """Run on the server after adoption."""

    if sys.platform != "linux":
        sys.exit(
            "Server management needs Linux. Run this on the inference host or use python -m lab doctor."
        )

    parser = build_parser()
    args = parser.parse_args()

    try:
        app = Server(Path.home(), args.profile)
        result = audit(app, args.directory)
    except (OSError, KeyError, ValueError, IndexError, TypeError):
        sys.exit("Check the legacy directory, adopted unit, journal and private profile")

    print("References:", ", ".join(result["references"]) or "none detected")
    print("Matching processes:", result["processes"], "Unreadable:", result["unreadable"])
    print("Partial inventory only. Preserve the original workspace.")


if __name__ == "__main__":
    main()
