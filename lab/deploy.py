"""Manage the OpenCode client module and inspect existing server installations."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "modules/opencode"
FILES = ("index.ts", "provider.mjs", "router.mjs")
MARKER = "Hybrid consultation."


def version_key(version: str) -> tuple[int, ...]:
    """Compare stable release numbers numerically."""

    if not isinstance(version, str) or len(version.split(".")) != 3:
        raise ValueError("Expected a stable major.minor.patch version")

    for part in version.split("."):
        if not re.fullmatch(r"0|[1-9][0-9]{0,8}", part):
            raise ValueError("Invalid release number")

    return tuple(map(int, version.split(".")))


def checkout_version() -> str:
    """Read the toolkit version bundled with this checkout."""

    version = (ROOT / "version.txt").read_text(encoding="ascii").strip()
    version_key(version)

    return version


def encoded(data: dict) -> bytes:
    """Serialize settings with stable indentation and a final newline."""

    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()


def digest(path: Path) -> str | None:
    """Return the file fingerprint or None for an absent file."""

    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def atomic(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Replace a file using a temporary file in the same directory."""

    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
        if os.name != "nt":
            os.fchmod(handle.fileno(), mode)
        os.fsync(handle.fileno())

    Path(handle.name).replace(path)


def checked_json(path: Path) -> dict:
    """Read a JSON object from disk."""

    value = json.loads(path.read_text(encoding="utf-8-sig"))

    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")

    return value


class Client:
    """Manage one OpenCode installation under the supplied home directory."""

    def __init__(self, home: Path, *, release: Path | None = None) -> None:
        """Validate managed paths before any writes."""

        self.home = home
        self.release = release
        self.module = release / "modules/opencode" if release else MODULE
        self.state = home / ".local/state/local-llm-lab/opencode"
        self.manifest = self.state / "current.json"
        self.pending = self.state / "pending.json"
        self.cfg = home / ".config/opencode"
        self.plugin = self.cfg / "plugins/hybrid"
        self.paths = {name: self.plugin / name for name in FILES}
        self.paths.update(
            cli=home / ".local/bin/oc-hybrid",
            policy=self.cfg / "hybrid.json",
            config=self.cfg / "opencode.json",
        )

        for path in [self.state, self.manifest, self.pending, *self.paths.values()]:
            if path.is_symlink() or not path.resolve().is_relative_to(home.resolve()):
                raise ValueError("Review symlinked destinations manually")

    def current(self) -> dict | None:
        """Read the last deployment record if present."""

        return checked_json(self.manifest) if self.manifest.exists() else None

    def hashes(self) -> dict[str, str | None]:
        """Fingerprint the current managed files."""

        return {key: digest(path) for key, path in self.paths.items()}

    def drift(self, record: dict) -> list[str]:
        """List files that changed after deployment."""

        return [key for key, value in self.hashes().items() if record["after"][key] != value]

    @staticmethod
    def _primary(config: dict) -> dict:
        agent = config["default_agent"]
        main = config["agents"][agent]
        model = main["model"]
        provider, name = model.split("/", 1)

        if (
            main.get("mode") != "primary"
            or config["model"] != model
            or name not in config["providers"][provider]["models"]
        ):
            raise ValueError("Verify the existing default primary and local provider first")

        return dict(agent=agent, providerID=provider, id=name)

    def _verify_installation(self, previous: dict | None, adopt: bool) -> None:
        if previous and set(self.drift(previous)) - {"policy"}:
            raise ValueError("Local changes detected. Inspect status before updating")
        if self.plugin.exists() and any(f.name not in FILES for f in self.plugin.iterdir()):
            raise ValueError("Unrecognized plugin directory contents")

        if not previous and any(path.exists() for k, path in self.paths.items() if k != "config"):
            if not adopt:
                raise ValueError(
                    "Existing installation. Review and use --adopt for a verified predecessor"
                )

            # Upgrade only an intact installation tracked by the earlier Framework installer.
            legacy = checked_json(self.home / ".local/state/oc-hybrid/installed.json")

            if any(
                not path.is_file() or legacy.get(str(path)) != digest(path)
                for path in self.paths.values()
            ):
                raise ValueError("Cannot verify existing installation")

    def _policy(self, primary: dict) -> dict:
        settings = self.paths["policy"]
        policy = checked_json(settings if settings.exists() else self.module / "policy.json")

        if (
            policy.get("mode") not in ("local", "manual", "auto")
            or type(policy.get("available")) is not bool
        ):
            raise ValueError("Invalid consultation policy")

        policy["primary"] = primary

        return policy

    def _register_plugin(self, config: dict, previous: dict | None, adopt: bool) -> str:
        main = config["agents"][config["default_agent"]]
        plugins = config.setdefault("plugins", [])

        if self.plugin.as_uri() not in plugins:
            plugins.append(self.plugin.as_uri())

        prompt = main.get("system", "")
        instructions = (self.module / "instructions.md").read_text(encoding="utf-8").strip()

        if previous and prompt.endswith(previous["instructions"]):
            prompt = prompt.removesuffix(previous["instructions"])
        elif adopt and not previous and MARKER in prompt:
            prompt = prompt[: prompt.index(MARKER)]
        elif MARKER in prompt:
            raise ValueError("Review pre-existing hybrid instructions")

        main["system"] = (prompt.rstrip() + "\n" + instructions).lstrip("\n")

        return instructions

    def desired(self, adopt: bool = False) -> tuple[dict[str, bytes], str]:
        """Build the proposed files in memory after checking local ownership."""

        config = checked_json(self.paths["config"])
        primary = self._primary(config)
        previous = self.current()
        self._verify_installation(previous, adopt)
        policy = self._policy(primary)
        instructions = self._register_plugin(config, previous, adopt)
        wanted = {name: (self.module / "plugin" / name).read_bytes() for name in FILES}
        wanted.update(
            cli=(self.module / "oc-hybrid").read_bytes(),
            policy=encoded(policy),
            config=encoded(config),
        )

        return wanted, instructions

    def restore(self, record: dict) -> None:
        """Verify all backup hashes before restoring any files."""

        backup = self.state / record["backup"]
        if (
            "previous_hash" in record
            and digest(backup / "previous.json") != record["previous_hash"]
        ):
            raise ValueError("Previous deployment record failed verification")

        for key in self.paths:
            if record["before"][key] and digest(backup / key) != record["before"][key]:
                raise ValueError("Backup integrity failure")

        for key, target in reversed(list(self.paths.items())):
            original = backup / key

            if record["before"][key] is None:
                target.unlink(missing_ok=True)
            else:
                atomic(target, original.read_bytes(), record["modes"][key])

        if (backup / "previous.json").exists():
            atomic(self.manifest, (backup / "previous.json").read_bytes())
        else:
            self.manifest.unlink(missing_ok=True)

        if self.plugin.exists() and not any(self.plugin.iterdir()):
            self.plugin.rmdir()

    def _backup(
        self, before: dict, after: dict, instructions: str, version: str, operation: str
    ) -> dict:
        backup = self.state / str(time.time_ns())
        backup.mkdir(parents=True, mode=0o700)
        modes = {}

        for key, path in self.paths.items():
            if path.exists():
                modes[key] = path.stat().st_mode & 0o777
                shutil.copyfile(path, backup / key)

        if self.manifest.exists():
            shutil.copyfile(self.manifest, backup / "previous.json")

        record = dict(
            before=before,
            after=after,
            modes=modes,
            backup=backup.name,
            instructions=instructions,
            version=version,
            operation=operation,
            previous_hash=digest(self.manifest),
        )

        if digest(backup / "previous.json") != record["previous_hash"]:
            raise ValueError("Deployment record changed during backup")

        if self.hashes() != before:
            raise ValueError("Settings changed during backup")

        atomic(backup / "transaction.json", encoded(record))

        return record

    def deploy(self, apply: bool = False, adopt: bool = False, *, update: bool = False) -> None:
        """Preview changes or apply them with rollback on failure."""

        if self.pending.exists():
            raise ValueError(
                "Unfinished transaction. Close all installers and run lab.update recover."
            )

        previous = self.current()
        version = checkout_version()
        if self.release:
            version = (self.release / "version.txt").read_text(encoding="ascii").strip()
            version_key(version)
        installed = previous.get("version") if previous else None

        if installed is not None and version_key(installed) > version_key(version):
            raise ValueError("Refusing downgrade. Use a verified rollback.")

        before = self.hashes()
        if update and (not previous or previous["after"] != before):
            raise ValueError("Update requires an intact managed installation")

        wanted, instructions = self.desired(adopt)
        after = {key: hashlib.sha256(value).hexdigest() for key, value in wanted.items()}
        changes = [key for key in wanted if before[key] != after[key]]
        print("Changes", ", ".join(changes) or "none")

        record_version = update and installed != version
        if record_version and not changes:
            print("Only the managed version record will change.")

        if not apply or (
            not changes and previous and not record_version and not self.drift(previous)
        ):
            return

        if (self.home / ".local/state/oc-hybrid/running").exists():
            raise ValueError("Wait for the active consultation")

        operation = "update" if update else "install"
        record = self._backup(before, after, instructions, version, operation)

        self._commit(record, changes, wanted)

        print("Installed. Run opencode reload when idle.")

    def _commit(self, record: dict, changes: list[str], wanted: dict[str, bytes]) -> None:
        """Journal before replacing files and restore if validation fails."""

        with self.pending.open("xb") as handle:
            handle.write(encoded(record))
            handle.flush()
            os.fsync(handle.fileno())

        try:
            if (
                digest(self.manifest) != record["previous_hash"]
                or self.hashes() != record["before"]
            ):
                raise ValueError("Deployment changed before update")

            for key in changes:
                if digest(self.paths[key]) != record["before"][key]:
                    raise ValueError("File changed during deployment")

                atomic(self.paths[key], wanted[key], 0o700 if key == "cli" else 0o600)

            atomic(self.manifest, encoded(record))
            self._validate(record)
        except BaseException:
            self.recover()
            raise

        self.pending.unlink()

    def _validate(self, record: dict) -> None:
        """Verify exact bytes, configuration and local policy after installation."""

        if self.current() != record or self.drift(record):
            raise ValueError("Installed files failed verification")

        config = checked_json(self.paths["config"])
        policy = checked_json(self.paths["policy"])
        if self.plugin.as_uri() not in config["plugins"] or policy["primary"] != self._primary(
            config
        ):
            raise ValueError("Installed client registration failed verification")

        compile(self.paths["cli"].read_bytes(), "oc-hybrid", "exec")

    def recover(self) -> None:
        """Restore a stopped transaction only while every file has a known hash."""

        if not self.pending.exists():
            print("No interrupted deployment.")
            return

        if (self.home / ".local/state/oc-hybrid/running").exists():
            raise ValueError("Wait for the active consultation")

        record = checked_json(self.pending)
        backup = record["backup"]
        if not isinstance(backup, str) or not backup.isdecimal():
            raise ValueError("Invalid recovery directory")

        if checked_json(self.state / backup / "transaction.json") != record:
            raise ValueError("Recovery journal mismatch")

        if digest(self.manifest) != record["previous_hash"] and self.current() != record:
            raise ValueError("Deployment record changed. Review manually.")

        for key, actual in self.hashes().items():
            if actual not in (record["before"][key], record["after"][key]):
                raise ValueError("User changes detected. Preserve the backup and review manually.")

        self.restore(record)
        self.pending.unlink()
        print("Restored the previous deployment.")

    def check(self, rollback: bool = False) -> None:
        """Check for drift before previewing an update or restoring a backup."""

        if self.pending.exists():
            raise ValueError("Close all installers and run lab.update recover first.")

        record = self.current()

        if not record:
            raise ValueError("No managed installation")

        changes = self.drift(record)

        if changes:
            raise ValueError("Changed since deployment: " + ", ".join(changes))

        if rollback:
            if (self.home / ".local/state/oc-hybrid/running").exists():
                raise ValueError("Wait for the active consultation")

            self.restore(record)
            print("Restored. Run opencode reload when idle.")
        else:
            print("Managed files match deployment.")
            version = record.get("version")
            if version and version_key(version) > version_key(checkout_version()):
                self._validate(record)
                print("Managed client is newer than this checkout. Skipping downgrade preview.")
                return

            self.deploy()


def verify_server(profile: Path) -> None:
    """Check the requested user services and local Basalt endpoint."""

    # The private profile selects unit names and a key location, never a command or a remote URL.
    data = checked_json(profile)
    names = data["units"]

    if (
        not isinstance(names, list)
        or not names
        or not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.@-]*[.]service", n) for n in names)
    ):
        raise ValueError("Expected systemd user service names")

    for name in names:
        subprocess.run(["systemctl", "--user", "is-active", name], check=True, timeout=10)

    key = Path(data["key_file"]).expanduser()

    if not key.is_file() or key.stat().st_mode & 0o077:
        raise ValueError("Missing or insufficiently private service key")

    subprocess.run(
        [sys.executable, str(ROOT / "scripts/check.py"), "--key-file", str(key)],
        check=True,
        timeout=40,
        stderr=subprocess.DEVNULL,
    )


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preview", "install", "status", "rollback", "server"])
    parser.add_argument("--adopt", action="store_true", help="Verify and import legacy client")
    parser.add_argument(
        "--profile", type=Path, default=Path.home() / ".config/local-llm-lab/server.json"
    )

    return parser


def main() -> None:
    """Dispatch a deployment or verification command."""

    parser = build_parser()
    args = parser.parse_args()
    os.umask(0o077)

    if args.action == "server" and sys.platform != "linux":
        sys.exit("Server verification needs Linux and systemd. Run it on the inference host.")

    if args.action == "server":
        verify_server(args.profile)

        return

    client = Client(Path.home())

    if args.action in ("status", "rollback"):
        client.check(args.action == "rollback")
    else:
        client.deploy(args.action == "install", args.adopt)


if __name__ == "__main__":
    try:
        main()
    except (
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        SyntaxError,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(f"Check prerequisites and private configuration ({type(exc).__name__})")
    except ValueError as exc:
        sys.exit(str(exc))
