"""Prepare a user-local installation without starting or enabling services."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DATA = Path.home() / ".local/share/basalt-local"
ASSETS = json.loads((ROOT / "configs/assets.json").read_text())


def fetch(asset):
    dest = DATA / asset["file"]
    part = dest.with_suffix(dest.suffix + ".part")
    if not dest.exists():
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
                str(part),
                asset["url"],
            ],
            check=True,
        )
    src = dest if dest.exists() else part
    with src.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != asset["sha256"]:
            raise SystemExit(f"Checksum mismatch. Inspect {src} before retrying.")
    if src == part:
        part.rename(dest)
    return dest


def configure(model):
    cfg = json.loads((ROOT / "configs/basalt.json").read_text())
    cfg["models"][0]["model"] = str(model.resolve())
    if not (DATA / "api.key").exists():
        with (DATA / "api.key").open("x") as f:
            f.write(secrets.token_urlsafe(48))
    if not (DATA / "config.json").exists():
        (DATA / "config.json").write_text(json.dumps(cfg, indent=2) + "\n")


def install():
    archive = fetch(ASSETS["runtime"])
    runtime = DATA / "runtime"
    if not runtime.exists():
        with tempfile.TemporaryDirectory(dir=DATA) as tmp:
            with tarfile.open(archive) as t:
                t.extractall(tmp, filter="data")
            candidates = list(Path(tmp).rglob("bin/basalt"))
            if len(candidates) != 1:
                raise SystemExit("Unexpected archive layout")
            source = candidates[0].parents[1]
            if source == Path(tmp):
                raise SystemExit("Expected a top-level release directory")
            source.rename(runtime)
    subprocess.run(["uv", "sync", "--frozen"], cwd=runtime, check=True)
    configure(fetch(ASSETS["model"]))


def webui(origin):
    import re

    if origin != "http://127.0.0.1:18731" and not re.fullmatch(
        r"https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?", origin
    ):
        raise SystemExit(
            "Use the exact local origin or an HTTPS hostname without a path."
        )
    key = (DATA / "api.key").read_text().strip()
    secure = urlsplit(origin).scheme == "https"
    settings = (ROOT / "configs/webui.env.example").read_text()
    settings += f"WEBUI_URL={origin}\nCORS_ALLOW_ORIGIN={origin}\nWEBUI_SESSION_COOKIE_SECURE={secure}\nWEBUI_AUTH_COOKIE_SECURE={secure}\n"
    private = DATA / "private.env"
    if not private.exists():
        with private.open("x") as f:
            f.write(
                "WEBUI_SECRET_KEY="
                + secrets.token_urlsafe(48)
                + "\nOPENAI_API_KEY="
                + key
                + "\n"
            )
        password = secrets.token_urlsafe(24)
        with (DATA / "bootstrap.env").open("x") as f:
            f.write(
                "WEBUI_ADMIN_EMAIL=admin@example.org\nWEBUI_ADMIN_PASSWORD="
                + password
                + "\n"
            )
    (DATA / "settings.env").write_text(settings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--webui",
        metavar="ORIGIN",
        help="Prepare optional WebUI after installing Basalt",
    )
    args = parser.parse_args()
    os.umask(0o077)
    DATA.mkdir(parents=True, exist_ok=True)
    if args.webui:
        webui(args.webui)
    else:
        install()
    print("Prepared", DATA)
