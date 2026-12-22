"""Register private search with OpenCode v2 on a laptop."""

import argparse
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit


def register(name: str, *command: str) -> None:
    """Register a command with the existing OpenCode installation."""

    subprocess.run(["opencode", "mcp", "add", name, "--global", "--", *command], check=True)


def install_search(origin: str) -> None:
    """Validate the HTTPS origin before copying the search adapter."""

    url = urlsplit(origin)

    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.path
        or url.query
        or url.fragment
    ):
        raise SystemExit("Expected an HTTPS origin without a path or credentials")

    uv = shutil.which("uv")

    if not uv:
        raise SystemExit("Install uv first")

    dest = Path.home() / ".local/share/basalt-search/search_mcp.py"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).with_name(dest.name), dest)
    register("searxng", uv, "run", "--script", str(dest), origin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    args = parser.parse_args()
    install_search(args.origin)
    subprocess.run(["opencode", "reload"], check=True)
    subprocess.run(["opencode", "mcp", "list"], check=True)
