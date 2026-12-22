"""Plan optional agent tools offline using observed and owner-confirmed capabilities."""

import argparse
import json
from pathlib import Path

from .discovery import DEFAULT_TOOLS, discover
from .recommend import load_simulated_host

BINARIES = {
    "git": "git",
    "gh": "github",
    "docker": "containers",
    "podman": "containers",
    "playwright": "browser",
    "pyright-langserver": "language-server",
    "typescript-language-server": "language-server",
    "jdtls": "language-server",
    "clangd": "language-server",
}

SERVERS = {
    "github": "github",
    "searxng": "search",
    "context7": "documentation",
    "playwright": "browser",
    "memory": "memory",
}

PLUGINS = {
    "github-lab": "github",
    "hybrid": "hybrid",
    "progress-guard": "progress-guard",
    "playwright-cleanup": "browser-cleanup",
}

PROFILES = {
    "minimal": ("git",),
    "developer": ("git", "language-server", "github", "containers"),
    "web": ("git", "language-server", "browser", "documentation"),
    "research": ("search", "documentation", "memory"),
    "advanced-agent": (
        "git",
        "language-server",
        "github",
        "containers",
        "browser",
        "search",
        "documentation",
        "memory",
        "progress-guard",
        "hybrid",
    ),
    "privacy-first": ("git", "language-server", "memory", "progress-guard"),
}

WORKLOADS = {
    "editing": "minimal",
    "coding": "developer",
    "frontend": "web",
    "research": "research",
    "automation": "advanced-agent",
}

ALTERNATIVES = {
    "git": "Retain local snapshots and review changes manually.",
    "language-server": "Use the project's compiler or existing editor diagnostics.",
    "github": "Review local Git history and patches offline.",
    "containers": "Reuse existing runtimes or an isolated development environment.",
    "browser": "Review a local fixture manually in an isolated browser profile.",
    "search": "Use approved offline documentation.",
    "documentation": "Use versioned documentation from installed packages.",
    "memory": "Keep short private notes outside version control.",
    "progress-guard": "Checkpoint findings manually when a step repeats.",
    "hybrid": "Keep the existing agent and local model.",
}

BENEFITS = {
    "git": "Review local diffs and recover earlier changes.",
    "language-server": "Check symbols and types in the project language.",
    "github": "Use one read-only route for PR and CI status.",
    "containers": "Reproduce isolated dependencies when the project requires them.",
    "browser": "Test interactive flows with disposable browser state.",
    "search": "Find public sources when local references are insufficient.",
    "documentation": "Check version-specific library usage against current docs.",
    "memory": "Carry reviewed decisions between sessions.",
    "progress-guard": "Interrupt repeated reads while keeping the next read available.",
    "hybrid": "Consult a specialist on unresolved tasks with owner-approved context.",
}

EXTERNAL = {"github", "search", "documentation", "hybrid", "browser"}
HEAVY = {"containers", "browser", "search"}
HOOKS = {"progress-guard", "hybrid"}


def build_parser() -> argparse.ArgumentParser:
    """Ask questions before inspecting any machine or agent configuration."""

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--inspect", action="store_true")
    source.add_argument("--simulate", type=Path)
    parser.add_argument("--opencode-dir", type=Path)
    parser.add_argument("--have", choices=ALTERNATIVES, action="append", default=[])
    parser.add_argument("--workload", choices=WORKLOADS, default="coding")
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--agent", choices=("opencode", "other"))
    parser.add_argument("--privacy", choices=("offline", "external-review"), default="offline")
    parser.add_argument("--budget", choices=("free", "existing-plan"), default="free")
    return parser


def configured(folder: Path) -> dict[str, list[str]]:
    """Read only a selected JSON config and known plugin entry names. Never emit values."""

    if not folder.is_dir():
        raise ValueError

    result = {}
    config = folder / "opencode.json"
    if config.exists():
        if not config.is_file() or config.stat().st_size > 2**20:
            raise ValueError
        mcp = json.loads(config.read_text(encoding="utf-8")).get("mcp", {})
        servers = mcp.get("servers", mcp)
        if not isinstance(servers, dict):
            raise ValueError

        for name, capability in SERVERS.items():
            entry = servers.get(name)
            if isinstance(entry, dict) and entry.get("enabled", True) is True:
                result.setdefault(capability, []).append(f"mcp/{name}")

    for name, capability in PLUGINS.items():
        if (folder / "plugins" / name / "index.ts").is_file():
            result.setdefault(capability, []).append(f"plugin/{name}")

    return result


def inventory(args: argparse.Namespace, host: dict) -> dict[str, list[str]]:
    """Merge evidence while treating missing detection as unknown."""

    tools = host.get("tools", [])
    if not isinstance(tools, list) or not all(isinstance(name, str) for name in tools):
        raise ValueError

    result = {}
    if args.opencode_dir:
        if not args.inspect or args.agent == "other":
            raise ValueError
        result = configured(args.opencode_dir)

    for binary, capability in BINARIES.items():
        if binary in tools:
            result.setdefault(capability, []).append(f"PATH/{binary}")

    for capability in sorted(set(args.have)):
        result.setdefault(capability, []).append("owner")

    return result


def assess(
    name: str, evidence: list[str], profile: str, host: dict, args: argparse.Namespace
) -> dict:
    """Apply privacy, resource and compatibility checks even to existing tools."""

    reasons = []
    if name in EXTERNAL and (args.privacy == "offline" or profile == "privacy-first"):
        reasons.append("keep network access off")
    if name == "hybrid" and args.budget == "free":
        reasons.append("no existing frontier allowance declared")
    if name in HOOKS and args.agent != "opencode":
        reasons.append("confirm compatible agent hooks")

    if name == "language-server" and args.agent != "opencode" and not evidence:
        reasons.append("check editor and agent diagnostics first")
    if name in HEAVY:
        ram = host.get("ram_mib")
        if not ram or ram < 8192:
            reasons.append("review available memory before adding services")
        if host.get("os") != "Linux":
            reasons.append("review platform support and isolation")

    if reasons:
        action = "hold"
    elif evidence:
        action = "verify-existing"
    else:
        action = "discuss"

    return {
        "capability": name,
        "action": action,
        "purpose": BENEFITS[name],
        "evidence": evidence,
        "checks": reasons,
        "alternative": ALTERNATIVES[name],
    }


def report(args: argparse.Namespace) -> dict:
    """Produce an advisory plan with no service calls or configuration changes."""

    if not args.inspect and not args.simulate:
        if args.opencode_dir:
            raise ValueError
        return {
            "questions": [
                "Which tasks and agent should these tools support?",
                "Which tools already work in your editor or on another host?",
                "What can leave the machine and which subscriptions are available?",
                "May I inspect this host and the selected agent configuration?",
            ],
            "profiles": list(PROFILES),
        }

    if args.simulate:
        host = load_simulated_host(args.simulate)
    else:
        host = discover(tuple(dict.fromkeys((*DEFAULT_TOOLS, *BINARIES, "code", "codex"))))

    observed = inventory(args, host)
    profile = args.profile or WORKLOADS[args.workload]
    return {
        "simulated": bool(args.simulate),
        "platform": host.get("os"),
        "ram_mib": host.get("ram_mib"),
        "clients": [
            name
            for name in ("opencode", "zed", "zeditor", "code", "codex")
            if name in host.get("tools", [])
        ],
        "profile": profile,
        "agent": args.agent,
        "privacy": args.privacy,
        "budget": args.budget,
        "inventory": observed,
        "plan": [
            assess(name, observed.get(name, []), profile, host, args) for name in PROFILES[profile]
        ],
        "guide": "docs/agent-tools.md",
    }


def main() -> None:
    """Suppress private input errors and never print configuration contents."""

    parser = build_parser()
    try:
        print(json.dumps(report(parser.parse_args()), indent=2))
    except (
        ValueError,
        OSError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
        KeyError,
    ):
        parser.error("Check inspection permission, agent choice, JSON input and directory.")


if __name__ == "__main__":
    main()
