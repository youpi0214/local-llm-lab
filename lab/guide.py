"""Generate one private, personalized aftercare guide from strict owner facts.

The guide is opt-in: the default `lab.aftercare` report stays read-only. Facts
are private structured JSON with a strict allowlist; unsafe values, unknown
fields, secrets, URLs, shell text and Markdown injection are rejected before
anything is written. The generated MY-LLM-GUIDE.md lands outside any Git
checkout in a 0700 folder as an exclusive 0600 file. Diagnostics never print
paths, raw fact values or secrets, and the guide never claims a live success.
"""

import json
import os
import re
import stat
from pathlib import Path

from . import workflow

GUIDE_FILENAME = "MY-LLM-GUIDE.md"
GUIDE_DIRECTORY_MODE = workflow.STATE_DIRECTORY_MODE
GUIDE_FILE_MODE = workflow.DATABASE_FILE_MODE
MAX_FACTS_BYTES = 65_536
MAX_FACTS_ITEMS = 32

OPERATING_SYSTEMS = ("linux", "macos", "windows")
SERVICE_MANAGERS = ("systemd", "launchd", "windows-service", "docker", "manual", "unknown")
INTERFACES = ("web", "cli", "desktop", "api", "unknown")
REMOTE_METHODS = ("none", "tailscale", "wireguard", "vpn", "reverse-proxy", "unknown")
DEVICES = ("computer", "phone")
TOOLS = ("terminal", "code-editor", "notes", "automation", "voice", "remote-desktop")
DECLINED_OPTIONS = ("interface", "remote-access", "phone", "tools", "updates", "service-management")

ENGINE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
MODEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")
SCHEME_SEPARATOR = "://"

REQUIRED_FIELDS = ("engine", "os", "service_manager")
DEFAULT_FACTS: dict[str, object] = {
    "model": None,
    "ui": "unknown",
    "remote": "unknown",
    "devices": ("computer",),
    "tools": (),
    "declined": (),
}

TOOL_HINTS = {
    "terminal": "run the commands in this guide one at a time and read each result",
    "code-editor": "edit configuration files carefully, one change at a time",
    "notes": "keep setup notes private and outside Git",
    "automation": "schedule only recurring work with the owner's approval",
    "voice": "use it for hands-free prompts, not for reading private output aloud",
    "remote-desktop": "reach the host only through the approved private route",
}

USAGE_BY_INTERFACE = {
    "web": "Open your chat interface in the browser you use and send one short prompt.",
    "cli": "Open your terminal and talk to the engine through the interface you chose.",
    "desktop": "Open the desktop application you installed and start a chat.",
    "api": "Point your client at the recorded endpoint and send one harmless request.",
}

ENGINE_MODEL_STEPS = {
    "ollama": (
        "Pull the new model with `ollama pull MODEL_ID`, switch the model selection"
        " in your interface, then verify one real reply. The previous model stays"
        " available for rollback."
    ),
    "llama.cpp": (
        "Download the new GGUF from a source you trust, point the server launch"
        " configuration at it through your service manager, restart and verify one"
        " real reply. Keep the old file until the new one answers."
    ),
    "vllm": (
        "Update the model argument in the launch command or service definition,"
        " restart the service and verify one real reply."
    ),
    "lmstudio": (
        "Add the model in the app's model library, select it in chat and verify one real reply."
    ),
    "text-generation-webui": (
        "Choose the new model in the loader tab, restart the engine and verify one real reply."
    ),
}

MANAGER_STEPS = {
    "systemd": (
        "The engine runs as a systemd unit. Use the unit name from your private"
        " profile, never a guessed one: check `systemctl status UNIT` and restart"
        " with `systemctl restart UNIT`. Use `systemctl start UNIT` or `systemctl stop UNIT`."
        " Replace UNIT with the recorded name. Add `--user` when the unit was installed"
        " for your account."
    ),
    "launchd": (
        "Manage the recorded label with launchctl: `launchctl print gui/$(id -u)/LABEL`"
        " shows status and `launchctl kickstart -k gui/$(id -u)/LABEL` restarts it."
    ),
    "windows-service": (
        "In services.msc select the recorded service to start, stop or restart. Check it with `Get-Service -Name SERVICE`, then restart"
        " it with `Restart-Service -Name SERVICE` when an elevated PowerShell is"
        " needed."
    ),
    "docker": (
        "Use `docker start NAME`, `docker stop NAME` or `docker restart NAME` with the recorded container name. If a compose file"
        " started it, use the compose commands from your setup notes instead."
    ),
    "manual": (
        "Start the engine with the command saved in your private setup notes and stop"
        " it with the interrupt in that terminal. Never stop unrelated processes."
    ),
    "unknown": (
        "How the engine starts is not recorded. Review docs/deployments.md, record the"
        " method in your facts and regenerate this guide."
    ),
}

NO_LIVE_CLAIM = (
    "This guide was generated from your recorded facts. It is not proof that the"
    " service currently runs: finish every step yourself and keep the evidence"
    " private."
)


class GuideError(ValueError):
    """Report a rejected fact, unsafe location or failed private write safely."""


def _reject_constant(value: str) -> None:
    """Refuse NaN or Infinity so facts stay strict JSON."""

    raise GuideError(f"Facts contain the non-finite constant {value}")


def _check_identifier(name: str, value: object, pattern: re.Pattern[str]) -> str:
    """Return one safe engine or model identifier or explain the rejection."""

    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise GuideError(f"Field '{name}' must be a safe identifier without paths or URLs")

    if (
        SCHEME_SEPARATOR in value
        or ".." in value
        or value.count("/") > 1
        or value.endswith("/")
        or ":/" in value
    ):
        raise GuideError(f"Field '{name}' must not contain URLs, paths or scheme separators")

    if workflow.CONTROL_CHARACTERS.search(value):
        raise GuideError(f"Field '{name}' contains control characters")

    for secret in workflow.SECRET_PATTERNS:
        if secret.search(value):
            raise GuideError(f"Field '{name}' looks like a secret or credential")

    return value


def _check_enum(name: str, value: object, allowed: tuple[str, ...]) -> str:
    """Return one approved enum value or list the allowed values safely."""

    if not isinstance(value, str) or value not in allowed:
        raise GuideError(f"Field '{name}' must be one of: {', '.join(allowed)}")

    return value


def _check_enum_list(name: str, value: object, allowed: tuple[str, ...]) -> tuple[str, ...]:
    """Return one list of approved enums without duplicates."""

    if not isinstance(value, list):
        raise GuideError(f"Field '{name}' must be a list")

    if len(value) > MAX_FACTS_ITEMS:
        raise GuideError(f"Field '{name}' exceeds {MAX_FACTS_ITEMS} items")

    items = tuple(dict.fromkeys(_check_enum(name, item, allowed) for item in value))

    return items


def _check_devices(value: object) -> tuple[str, ...]:
    """Return the recorded devices; a setup always needs at least one."""

    devices = _check_enum_list("devices", value, DEVICES)

    if not devices:
        raise GuideError("Field 'devices' needs at least one device")

    return devices


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise GuideError("Duplicate facts field")
        result[key] = value
    return result


def parse_facts(raw: str) -> dict:
    """Validate one strict facts document and fill the documented defaults."""

    try:
        document = json.loads(
            raw, parse_constant=_reject_constant, object_pairs_hook=_unique_fields
        )
    except GuideError:
        raise
    except (ValueError, RecursionError) as error:
        raise GuideError(f"Facts are not valid JSON ({type(error).__name__})") from error

    if not isinstance(document, dict):
        raise GuideError("Facts must be one JSON object")

    unknown = sorted(set(document) - set(REQUIRED_FIELDS) - set(DEFAULT_FACTS))
    if unknown:
        raise GuideError("Unknown facts fields. Check docs/aftercare.md for the allowlist.")

    missing = sorted(set(REQUIRED_FIELDS) - set(document))
    if missing:
        raise GuideError(f"Facts are missing fields: {', '.join(missing)}")

    facts = {
        "engine": _check_identifier("engine", document["engine"], ENGINE_PATTERN),
        "os": _check_enum("os", document["os"], OPERATING_SYSTEMS),
        "service_manager": _check_enum(
            "service_manager", document["service_manager"], SERVICE_MANAGERS
        ),
    }

    model = document.get("model")
    if model is not None:
        facts["model"] = _check_identifier("model", model, MODEL_PATTERN)

    facts["ui"] = _check_enum("ui", document.get("ui", "unknown"), INTERFACES)
    facts["remote"] = _check_enum("remote", document.get("remote", "unknown"), REMOTE_METHODS)
    facts["devices"] = _check_devices(document.get("devices", ["computer"]))
    facts["tools"] = _check_enum_list("tools", document.get("tools", []), TOOLS)
    facts["declined"] = _check_enum_list("declined", document.get("declined", []), DECLINED_OPTIONS)

    if "interface" in facts["declined"]:
        facts["ui"] = "declined"
    if "remote-access" in facts["declined"]:
        facts["remote"] = "none"
    return {**DEFAULT_FACTS, **facts}


def load_facts(path: Path) -> dict:
    """Read one private facts file, rejecting links, oversized files and bad JSON."""

    path = path.expanduser()

    check_output_location(path.absolute().parent)
    if path.is_symlink() or path.is_junction():
        raise GuideError("Refusing a symlinked facts file")

    try:
        info = path.stat()
    except OSError as error:
        raise GuideError(f"The facts file could not be read ({type(error).__name__})") from error

    if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FACTS_BYTES:
        raise GuideError("The facts file must be a regular file within the size limit")

    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise GuideError(f"The facts file could not be read ({type(error).__name__})") from error

    return parse_facts(raw)


def render_guide(facts: dict) -> str:
    """Return the personalized guide Markdown built from validated facts only."""

    declined = set(facts["declined"])
    sections = [
        _intro_section(),
        _setup_section(facts),
        _usage_section(facts, declined),
        _service_section(facts, declined),
        _model_section(facts),
        _tools_section(facts, declined),
        _updates_section(declined),
        _recovery_section(facts, declined),
        _privacy_section(),
    ]

    return "\n\n".join(section for section in sections if section) + "\n"


def _intro_section() -> str:
    """Explain what the guide is, what it never claims and how to regenerate."""

    return (
        "# My LLM Guide\n"
        "\n"
        "Replace uppercase placeholders with your recorded identifiers before running commands. "
        "Generated privately by `lab.aftercare` from your recorded facts. Keep this"
        " file outside Git and treat it as private. The tool never overwrites an"
        " existing guide: move or remove the old file before generating a new one.\n"
        "\n" + NO_LIVE_CLAIM
    )


def _setup_section(facts: dict) -> str:
    """List the recorded setup facts the rest of the guide builds on."""

    lines = [
        "## Your setup",
        "",
        f"- Engine: `{facts['engine']}`",
        f"- Model: `{facts['model']}`" if facts["model"] else "- Model: not recorded",
        f"- Operating system: {facts['os']}",
        f"- Service management: {facts['service_manager']}",
        f"- Interface: {facts['ui']}",
        f"- Remote access: {facts['remote']}",
        f"- Devices: {', '.join(facts['devices'])}",
    ]

    return "\n".join(lines)


def _usage_section(facts: dict, declined: set[str]) -> str:
    """Describe computer and phone use, honoring every independent decline."""

    lines = ["## Using it", ""]
    if "interface" in declined:
        lines.append("You declined a separate interface. Use your existing inference client.")
    else:
        interface = USAGE_BY_INTERFACE.get(facts["ui"])
        lines.append(interface or "Confirm your preferred client before connecting.")
    if facts["remote"] not in ("none", "unknown"):
        lines.append(f"For away access connect through {facts['remote']} before sending a request.")

    if "phone" not in facts["devices"]:
        return "\n".join(lines)

    if "phone" in declined:
        lines.append("Phone use was declined, so this guide stays on the computer.")
    elif "remote-access" in declined or facts["remote"] in ("none", "unknown"):
        lines.append(
            "Away access is not part of this setup. From your phone on the home"
            " network, use only an existing authenticated route. Do not open ports."
            " If you want away access later, review docs/networking.md and decide"
            " deliberately."
        )
    else:
        lines.append(
            f"From your phone off the home network, connect through {facts['remote']}"
            " first, then use your approved client. Verify once from an authorized device"
            " away from home and keep authentication enabled."
        )

    return "\n".join(lines)


def _service_section(facts: dict, declined: set[str]) -> str:
    """Give start, stop and restart directions for the recorded manager."""

    manager = facts["service_manager"]

    if "service-management" in declined:
        return "## Starting, stopping and restarting\n\nService management was declined."
    lines = [
        "## Starting, stopping and restarting",
        "",
        MANAGER_STEPS[manager],
        "Check status before and after every change, wait for the model to finish"
        " loading, then send one harmless prompt and confirm a real reply.",
    ]

    return "\n".join(lines)


def _model_section(facts: dict) -> str:
    """Explain how to change the model safely on this engine."""

    steps = ENGINE_MODEL_STEPS.get(facts["engine"])

    if steps is None:
        steps = (
            "Consult the engine's documentation for model selection. Keep the previous"
            " model available until the new one answers a real request, and record the"
            " change in your private notes."
        )

    lines = ["## Changing the model", ""]

    if facts["model"]:
        lines.append(f"Your current model is `{facts['model']}`.")

    lines.append("Confirm compatibility, space and approval before downloading or changing models.")
    lines.append(steps)
    lines.append(
        "Never let the interface silently request a different model than the one you"
        " intended; a wrong-model reply is a symptom to triage, not to ignore."
    )

    return "\n".join(lines)


def _tools_section(facts: dict, declined: set[str]) -> str | None:
    """Mention recorded tools, or state that tool suggestions were declined."""

    if "tools" in declined:
        return "## Tools\n\nTool suggestions were declined; this guide skips them."

    if not facts["tools"]:
        return None

    lines = ["## Tools", ""]
    lines.extend(f"- {tool}: {TOOL_HINTS[tool]}" for tool in facts["tools"])

    return "\n".join(lines)


def _updates_section(declined: set[str]) -> str | None:
    """Point to the update guide unless updates were declined."""

    if "updates" in declined:
        return (
            "## Updates\n\nUpdate guidance was declined. When you change your mind,"
            " review docs/updates.md and preview before syncing."
        )

    return (
        "## Updates\n\n"
        "Follow docs/updates.md: review before syncing, keep the previous checkout,"
        " and preview from the chosen release before applying anything. Never update"
        " while an installation transaction is unfinished."
    )


def _recovery_section(facts: dict, declined: set[str]) -> str:
    """Cover symptom triage, rollback and re-verification for this setup."""

    lines = [
        "## When something goes wrong",
        "",
        "For one symptom, run the read-only triage from the repository checkout:"
        " `python3 -B -m lab.aftercare --symptom NAME`. The symptom table lives in"
        " docs/aftercare.md. Then:",
        "",
        "- Check the endpoint, credentials and model selection before considering a restart.",
    ]

    if "remote-access" not in declined and facts["remote"] not in ("none", "unknown"):
        lines.append(
            f"- If away access broke, re-establish the {facts['remote']} route and"
            " verify from an authorized device off the home network."
        )

    lines.extend(
        [
            "- To roll back, restore the previous checkout or model with the"
            " documented procedure (docs/updates.md, docs/recovery.md), restart the"
            " service and re-verify. Never downgrade silently.",
            "- To re-verify, send one harmless prompt through your chosen interface,"
            " confirm a real reply, and record the evidence privately, never in Git.",
        ]
    )

    return "\n".join(lines)


def _privacy_section() -> str:
    """State the file protections, the Windows limitation and the no-claims rule."""

    return (
        "## Privacy and limits\n"
        "\n"
        "- The guide folder is private (0700) and this file is owner-only (0600) on"
        " POSIX systems. On Windows, POSIX modes are not enforced; protect the folder"
        " with NTFS permissions or encryption instead.\n"
        "- Never commit this file, never print its facts and keep raw model replies,"
        " keys and host inventories out of it.\n"
        "- Regenerate the guide whenever the setup changes; generation never overwrites"
        " an existing file.\n"
        "\n" + NO_LIVE_CLAIM
    )


def check_output_location(directory: Path) -> None:
    """Refuse symlinked, junction or in-checkout guide locations, as the workflow store does."""

    if ".." in directory.parts:
        raise GuideError("Choose a direct path without parent traversal")
    for part in (directory, *directory.parents):
        if part.is_symlink() or part.is_junction():
            raise GuideError("Refusing a symlinked or junction guide location")

    for parent in (directory, *directory.parents):
        if (parent / ".git").exists():
            raise GuideError("Keep the personalized guide outside a Git checkout")


def _prepare_directory(directory: Path) -> None:
    """Never change permissions on an existing owner directory."""

    if not directory.exists():
        directory.mkdir(parents=True, mode=GUIDE_DIRECTORY_MODE)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise GuideError("Choose a private directory")
    if os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise GuideError("Choose a private directory owned by this user (0700)")


def _write_private_file(directory: Path, content: str) -> None:
    """Write MY-LLM-GUIDE.md exclusively as a 0600 file and never overwrite."""

    target = directory / GUIDE_FILENAME

    if target.exists() or target.is_symlink():
        raise GuideError(
            "A guide already exists at the requested location; it is never overwritten"
        )

    try:
        descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, GUIDE_FILE_MODE)
    except OSError as error:
        raise GuideError(f"Could not create the guide file ({type(error).__name__})") from error

    try:
        if os.name != "nt":
            os.fchmod(descriptor, GUIDE_FILE_MODE)

        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            descriptor = -1
            stream.write(content)
    except OSError as error:
        if descriptor >= 0:
            os.close(descriptor)

        target.unlink(missing_ok=True)
        raise GuideError(f"Could not write the guide file ({type(error).__name__})") from error


def write_guide(facts_path: Path, directory: Path) -> None:
    """Validate the facts and write one private personalized guide into directory."""

    facts = load_facts(facts_path)
    content = render_guide(facts)
    location = directory.expanduser().absolute()

    check_output_location(location)
    _prepare_directory(location)
    _write_private_file(location, content)
