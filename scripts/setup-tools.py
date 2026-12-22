# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp==1.30.0"]
# ///
"""Install and test isolated OpenCode tools, then register them on request."""

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path.home() / ".local/share/basalt-tools"
PACKAGES = ["@playwright/mcp@0.0.88", "@upstash/context7-mcp@4.9.15"]


def run(*args: str) -> None:
    """Run one setup command and stop on failure."""

    subprocess.run(args, check=True)


def install() -> dict[str, list[str]]:
    """Install the pinned packages and build their launch commands."""

    ROOT.mkdir(parents=True, exist_ok=True)
    node = shutil.which("node")

    if not node or not shutil.which("npm"):
        raise SystemExit("Install Node.js 22+ and npm first")

    run(node, "-e", "if (+process.versions.node.split('.')[0] < 22) process.exit(1)")
    run(
        "npm",
        "install",
        "--prefix",
        str(ROOT),
        "--ignore-scripts",
        "--no-audit",
        "--no-fund",
        "--save-exact",
        *PACKAGES,
    )
    binaries = ROOT / "node_modules/.bin"
    browser = shutil.which("chromium") or shutil.which("google-chrome")

    if not browser:
        raise SystemExit("Install Chromium or Chrome first")

    return {
        "context7": [node, str(binaries / "context7-mcp")],
        "playwright": [
            node,
            str(binaries / "playwright-mcp"),
            "--headless",
            "--isolated",
            "--sandbox",
            "--executable-path",
            browser,
        ],
    }


async def verify(commands: dict[str, list[str]]) -> None:
    """Smoke-test each server before registration."""

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    for name, (program, *args) in commands.items():
        params = StdioServerParameters(command=program, args=args)
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()

                if name == "context7":
                    result = await session.call_tool(
                        "resolve-library-id",
                        {
                            "libraryName": "react",
                            "query": "React useState documentation",
                        },
                    )
                    expected = "/react"
                else:
                    result = await session.call_tool(
                        "browser_navigate", {"url": "https://example.com/"}
                    )
                    expected = "Example Domain"

                text = " ".join(getattr(item, "text", "") for item in result.content)

                if result.isError or expected.lower() not in text.lower():
                    raise RuntimeError(f"{name} smoke test failed: {text[:250]}")

                print(name, "passed", text[:100])


def register(commands: dict[str, list[str]]) -> None:
    """Refuse conflicts and back up settings before adding missing servers."""

    config = Path.home() / ".config/opencode/opencode.json"
    original = json.loads(config.read_text())
    existing = original.get("mcp", {}).get("servers", {})

    for name, command in commands.items():
        if name in existing and existing[name].get("command") != command:
            raise SystemExit(f"Existing {name} differs. Review before replacing.")

    backup = config.with_suffix(".json.before-tools")

    if not backup.exists():
        with backup.open("xb") as file:
            file.write(config.read_bytes())

    for name, command in commands.items():
        if name not in existing:
            run("opencode", "mcp", "add", name, "--global", "--", *command)

    run("opencode", "reload")
    wait_for_connections(commands)


def wait_for_connections(commands: dict[str, list[str]]) -> None:
    """Allow OpenCode time to reconnect after reloading its settings."""

    for _ in range(15):
        status = subprocess.check_output(["opencode", "mcp", "list"], text=True)
        connected = [
            line.split() for line in status.splitlines() if line.split()[-1:] == ["connected"]
        ]

        if all(any(name in fields for fields in connected) for name in commands):
            print(status)

            return

        time.sleep(1)

    raise SystemExit("Check OpenCode MCP status after reload: " + status)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", action="store_true")
    args = parser.parse_args()
    commands = install()
    asyncio.run(verify(commands))

    if args.register:
        register(commands)
