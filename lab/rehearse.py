"""Rehearse the OpenCode client deployment offline with synthetic data.

Every step runs the real lab.deploy.Client inside a disposable temporary
home. Nothing touches the real home directory, the network, a subprocess
or hardware discovery. The command prints one JSON status object.
"""

import argparse
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

from . import deploy

BASE_SYSTEM = "Respect project instructions."
LEGACY_POLICY = b'{"mode":"auto","available":true}'
PRIMARY = {"agent": "lead", "providerID": "private", "id": "model"}
STEPS = (
    "preview",
    "install",
    "status",
    "idempotent",
    "rollback",
    "legacy-simulated",
    "refusal",
    "adoption",
    "restoration",
)


class RehearsalError(RuntimeError):
    """Report an observed difference that stops the rehearsal."""


def require(condition: bool, message: str) -> None:
    """Stop the rehearsal when an observed value differs from the expectation."""

    if not condition:
        raise RehearsalError(message)


def synthetic_config() -> dict:
    """Describe a plausible existing OpenCode configuration to preserve."""

    return {
        "default_agent": "lead",
        "model": "private/model",
        "providers": {"private": {"models": {"model": {}}}},
        "agents": {"lead": {"mode": "primary", "model": "private/model", "system": BASE_SYSTEM}},
        "permissions": ["original"],
        "plugins": ["other"],
        "mcp": {"servers": {"example": {}}},
    }


def seed(client: deploy.Client) -> bytes:
    """Create the synthetic existing configuration and return its exact bytes."""

    client.cfg.mkdir(parents=True)
    original = deploy.encoded(synthetic_config())
    client.paths["config"].write_bytes(original)

    return original


def fresh_steps(client: deploy.Client, original: bytes) -> list[str]:
    """Walk a new module through preview, install, status, idempotence and rollback."""

    completed: list[str] = []
    base = synthetic_config()

    client.deploy()
    require(not client.state.exists(), "preview created deployment state")
    require(client.paths["config"].read_bytes() == original, "preview modified the config")
    completed.append("preview")

    client.deploy(apply=True)
    record = client.current()
    require(record is not None and record["operation"] == "install", "install left no record")
    config = deploy.checked_json(client.paths["config"])
    require(config["permissions"] == base["permissions"], "install dropped permissions")
    require(config["mcp"] == base["mcp"], "install dropped MCP servers")
    require(config["providers"] == base["providers"], "install changed providers")
    require("other" in config["plugins"], "install dropped an unrelated plugin")
    require(client.plugin.as_uri() in config["plugins"], "install did not register the plugin")
    require(BASE_SYSTEM in config["agents"]["lead"]["system"], "install dropped the agent prompt")
    policy = deploy.checked_json(client.paths["policy"])
    require(policy["mode"] == "local", "a fresh install did not start locally")
    require(policy["primary"] == PRIMARY, "install bound the wrong primary")
    installed = client.hashes()
    completed.append("install")

    client.check()
    completed.append("status")

    manifest = client.manifest.read_bytes()
    client.deploy(apply=True)
    require(client.manifest.read_bytes() == manifest, "a repeat install changed the record")
    require(client.hashes() == installed, "a repeat install changed managed files")
    completed.append("idempotent")

    client.check(rollback=True)
    require(client.paths["config"].read_bytes() == original, "rollback changed the config bytes")
    require(not client.plugin.exists(), "rollback left the plugin directory")
    require(not client.paths["cli"].exists(), "rollback left the CLI")
    require(not client.paths["policy"].exists(), "rollback left the policy")
    require(client.current() is None, "rollback left a deployment record")
    completed.append("rollback")

    return completed


def simulate_legacy(client: deploy.Client) -> None:
    """Recreate the documented hash-tracked legacy installation in this home.

    The managed tree is materialized with the current installer as
    tests/test_deployment.py does, then the new manager's record is removed
    and the earlier private hash ledger takes its place.
    """

    client.deploy(apply=True)
    client.manifest.unlink()
    client.paths["policy"].write_bytes(LEGACY_POLICY)

    legacy = client.home / ".local/state/oc-hybrid/installed.json"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    hashes = {str(path): deploy.digest(path) for path in client.paths.values()}
    legacy.write_text(json.dumps(hashes))


def legacy_steps(client: deploy.Client) -> list[str]:
    """Prove a normal install refuses the legacy tree, adopt it and restore it exactly."""

    completed: list[str] = ["legacy-simulated"]
    legacy_files = {key: path.read_bytes() for key, path in client.paths.items()}

    before = client.hashes()
    try:
        client.deploy(apply=True)
    except ValueError:
        pass
    else:
        raise RehearsalError("a normal install accepted an unadopted legacy tree")

    require(client.hashes() == before, "the refused install modified managed files")
    require(client.current() is None, "the refused install created a deployment record")
    completed.append("refusal")

    client.deploy(adopt=True)
    require(client.hashes() == before, "adoption preview changed files")
    client.deploy(apply=True, adopt=True)
    client.check()
    policy = deploy.checked_json(client.paths["policy"])
    require(policy["mode"] == "auto", "adoption replaced the legacy consultation mode")
    require(policy["primary"] == PRIMARY, "adoption bound the wrong primary")
    system = deploy.checked_json(client.paths["config"])["agents"]["lead"]["system"]
    require(system.count(deploy.MARKER) == 1, "adoption duplicated the hybrid instructions")
    completed.append("adoption")

    client.check(rollback=True)
    for key, data in legacy_files.items():
        require(client.paths[key].read_bytes() == data, f"restoration changed the {key} bytes")

    require(client.current() is None, "restoration left a deployment record")
    completed.append("restoration")

    return completed


def rehearse() -> dict:
    """Run both scenarios in disposable homes and summarize the observed steps."""

    steps: list[str] = []

    with tempfile.TemporaryDirectory() as root, contextlib.redirect_stdout(io.StringIO()):
        fresh = Path(root) / "fresh"
        fresh.mkdir()
        client = deploy.Client(fresh)
        original = seed(client)
        steps.extend(fresh_steps(client, original))

        legacy_home = Path(root) / "legacy"
        legacy_home.mkdir()
        client = deploy.Client(legacy_home)
        seed(client)
        simulate_legacy(client)
        steps.extend(legacy_steps(client))

    require(tuple(steps) == STEPS, "the rehearsal finished in an unexpected order")

    return {"simulation": True, "status": "ok", "steps": steps}


def safe_error(exc: BaseException) -> str:
    """Describe a failure without leaking filesystem paths."""

    if isinstance(exc, RehearsalError):
        return str(exc)

    return type(exc).__name__


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    return argparse.ArgumentParser(description=__doc__)


def main() -> None:
    """Print one JSON status object and exit non-zero when a check fails."""

    build_parser().parse_args()

    try:
        result = rehearse()
    except (
        RehearsalError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        SyntaxError,
    ) as error:
        print(json.dumps({"simulation": True, "status": "failed", "error": safe_error(error)}))
        sys.exit(1)

    print(json.dumps(result))


if __name__ == "__main__":
    main()
