"""Prepare a user-local installation without starting or enabling services."""

import argparse
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DATA = Path.home() / ".local/share/basalt-local"
ASSETS = json.loads((ROOT / "configs/assets.json").read_text())


def fetch(asset: dict[str, str]) -> Path:
    """Verify cached and resumed downloads before exposing the final path."""

    destination = DATA / asset["file"]
    partial = destination.with_suffix(destination.suffix + ".part")

    if not destination.exists():
        subprocess.run(
            [
                "curl",
                "-fL",
                "--proto",
                "=https",
                "--retry",
                "3",
                "-C",
                "-",
                "-o",
                str(partial),
                asset["url"],
            ],
            check=True,
        )

    download = destination if destination.exists() else partial

    with download.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != asset["sha256"]:
            raise SystemExit(f"Checksum mismatch. Inspect {download} before retrying.")

    if download == partial:
        partial.rename(destination)

    return destination


def configure(model: Path) -> None:
    """Seed missing settings while preserving existing credentials and overrides."""

    configuration = json.loads((ROOT / "configs/basalt.json").read_text())
    configuration["models"][0]["model"] = str(model.resolve())

    if not (DATA / "api.key").exists():
        with (DATA / "api.key").open("x") as f:
            f.write(secrets.token_urlsafe(48))

    if not (DATA / "config.json").exists():
        (DATA / "config.json").write_text(json.dumps(configuration, indent=2) + "\n")


def extract_runtime(archive: Path, runtime: Path) -> None:
    """Stage a single release directory before moving it into place."""

    with tempfile.TemporaryDirectory(dir=DATA) as staging:
        with tarfile.open(archive) as t:
            t.extractall(staging, filter="data")

        candidates = list(Path(staging).rglob("bin/basalt"))

        if len(candidates) != 1:
            raise SystemExit("Unexpected archive layout")

        source = candidates[0].parents[1]

        if source == Path(staging):
            raise SystemExit("Expected a top-level release directory")

        source.rename(runtime)


def install() -> None:
    """Prepare the pinned runtime and weights without starting services."""

    archive = fetch(ASSETS["runtime"])
    runtime = DATA / "runtime"

    if not runtime.exists():
        extract_runtime(archive, runtime)

    subprocess.run(["uv", "sync", "--frozen"], cwd=runtime, check=True)

    model = fetch(ASSETS["model"])
    configure(model)


def create_webui_credentials() -> None:
    """Keep existing passwords and signing keys when setup runs again."""

    api_key = (DATA / "api.key").read_text().strip()

    private = DATA / "private.env"

    if not private.exists():
        with private.open("x") as file:
            file.write(f"WEBUI_SECRET_KEY={secrets.token_urlsafe(48)}\n")
            file.write(f"OPENAI_API_KEY={api_key}\n")

    bootstrap = DATA / "bootstrap.env"

    if not bootstrap.exists():
        with bootstrap.open("x") as file:
            file.write("WEBUI_ADMIN_EMAIL=admin@example.org\n")
            file.write(f"WEBUI_ADMIN_PASSWORD={secrets.token_urlsafe(24)}\n")


def prepare_search() -> None:
    """Create a private search configuration on first use."""

    directory = Path.home() / "basalt-search"
    directory.mkdir(mode=0o700, exist_ok=True)
    settings = directory / "settings.yml"

    if not settings.exists():
        template = (ROOT / "configs/searxng.yml.example").read_text()

        with settings.open("x") as file:
            file.write(template.replace("SECRET_KEY_PLACEHOLDER", secrets.token_hex(32)))

    print("Prepared", settings)


def webui(origin: str, search: bool = False) -> None:
    """Validate the selected origin before writing WebUI settings."""

    if origin != "http://127.0.0.1:18731" and not re.fullmatch(
        r"https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?", origin
    ):
        raise SystemExit("Use the exact local origin or an HTTPS hostname without a path.")

    create_webui_credentials()
    secure = urlsplit(origin).scheme == "https"

    settings = (ROOT / "configs/webui.env.example").read_text()
    settings += (
        f"WEBUI_URL={origin}\n"
        f"CORS_ALLOW_ORIGIN={origin}\n"
        f"WEBUI_SESSION_COOKIE_SECURE={secure}\n"
        f"WEBUI_AUTH_COOKIE_SECURE={secure}\n"
    )

    if search:
        settings += (
            "ENABLE_WEB_SEARCH=true\n"
            "WEB_SEARCH_ENGINE=searxng\n"
            "SEARXNG_QUERY_URL=http://127.0.0.1:18732/search?q=<query>\n"
            "WEB_SEARCH_RESULT_COUNT=5\n"
            "WEB_SEARCH_CONCURRENT_REQUESTS=2\n"
        )

    (DATA / "settings.env").write_text(settings)


def main() -> None:
    """Prepare only the selected components."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--webui",
        metavar="ORIGIN",
        help="Prepare optional WebUI after installing Basalt",
    )
    parser.add_argument("--searxng", action="store_true", help="Prepare private search settings")
    args = parser.parse_args()

    if sys.platform != "linux":
        sys.exit("The Basalt installer needs Linux. Run python -m lab plan --profile client instead.")

    os.umask(0o077)
    DATA.mkdir(parents=True, exist_ok=True)

    if args.searxng:
        prepare_search()

    if args.webui:
        webui(args.webui, args.searxng)
    elif not args.searxng:
        install()

    print("Prepared", DATA)


if __name__ == "__main__":
    main()
