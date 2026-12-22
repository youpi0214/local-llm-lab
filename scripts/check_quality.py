"""Check newly introduced source files without rewriting existing code."""

import os
import subprocess
import sys
from pathlib import Path


def added_files(base: str, head: str) -> list[str]:
    """Read NUL-delimited names so spaces and newlines remain unambiguous."""

    output = subprocess.check_output(
        ["git", "diff", "--name-only", "-z", "--diff-filter=A", base, head, "--"]
    )

    return [os.fsdecode(name) for name in output.split(b"\0") if name]


def check(files: list[str]) -> None:
    """Run pinned development tools against added source files."""

    python = []
    javascript = []

    for name in files:
        path = Path(name)

        if path.is_symlink() or not path.is_file():
            continue

        if path.suffix == ".py":
            python.append(name)
        elif path.suffix in {".js", ".cjs", ".mjs", ".ts", ".tsx", ".jsx"}:
            javascript.append(name)

    if python:
        subprocess.run(["ruff", "check", "--", *python], check=True)
        subprocess.run(["ruff", "format", "--check", "--", *python], check=True)

    if javascript:
        subprocess.run(["prettier", "--check", "--", *javascript], check=True)


if __name__ == "__main__":
    check(added_files(sys.argv[1], sys.argv[2]))
