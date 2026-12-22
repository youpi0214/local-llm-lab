"""Offline inventory of inference engines and local model artifacts.

The module is a pure decision step: it never probes PATH, starts
processes, touches the network or reads file contents. Directory scans
use names and stat metadata only, and results never contain full paths.
"""

from __future__ import annotations

import stat
from pathlib import Path

MAX_ARTIFACTS = 100

# Known binary name -> engine identity. Tools outside this table are ignored.
TOOL_ENGINES: dict[str, str] = {
    "ollama": "ollama",
    "llama-server": "llama.cpp",
    "llama-cli": "llama.cpp",
    "basalt": "basalt",
    "vllm": "vllm",
    "sglang": "sglang",
    "mlx_lm.generate": "mlx-lm",
}

# Weight extensions reported as artifacts.
ARTIFACT_SUFFIXES: tuple[str, ...] = (".gguf", ".safetensors", ".basalt")


def _artifact_names(folder: Path) -> list[str]:
    """Return matching basenames of regular files directly inside ``folder``."""

    names: list[str] = []

    for entry in folder.iterdir():
        mode = entry.lstat().st_mode

        # lstat rejects symlinks and special files without following links.
        if not stat.S_ISREG(mode):
            continue

        if entry.suffix.lower() in ARTIFACT_SUFFIXES:
            names.append(entry.name)

    return names


def inventory(host: dict, directories: list[Path], commands: list[str]) -> dict:
    """Return sorted engine names and artifact basenames found on this host.

    ``host["tools"]`` binary names are mapped through :data:`TOOL_ENGINES`;
    unknown tools are ignored. ``commands`` lists custom engine names the
    caller wants checked against the host tools. Artifact scans cover each
    directory's direct children only: no recursion, no symlinks and no file
    contents. Missing, non-directory or symlinked folders raise
    ``ValueError``. At most ``MAX_ARTIFACTS`` basenames are returned.
    """

    engines = {TOOL_ENGINES[name] for name in host.get("tools", []) if name in TOOL_ENGINES}
    engines.update(
        name for name in commands if name in host.get("tools", []) and name not in TOOL_ENGINES
    )

    artifacts: set[str] = set()

    for folder in directories:
        if folder.is_symlink() or folder.is_junction() or not folder.is_dir():
            raise ValueError("Expected real directories for inventory")

        artifacts.update(_artifact_names(folder))

    return {
        "engines": sorted(engines),
        "artifacts": sorted(artifacts)[:MAX_ARTIFACTS],
    }
