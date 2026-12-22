"""Adopt a linked Basalt user service without restarting inference."""

import argparse
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from .deploy import atomic, checked_json, digest, encoded, verify_server

if sys.platform == "linux":
    import fcntl


def service_property(unit: str, field: str) -> str:
    """Read one effective user unit property."""

    return subprocess.check_output(
        ["systemctl", "--user", "show", unit, "-p", field, "--value"],
        timeout=10,
        text=True,
    ).strip()


def runtime_paths(unit: Path, home: Path) -> tuple[Path, Path]:
    """Recognize the supported single-command Basalt layout without executing it."""

    commands = [line for line in unit.read_text().splitlines() if line.startswith("ExecStart=")]
    if len(commands) != 1:
        raise ValueError("Expected one ExecStart line")

    args = shlex.split(commands[0].removeprefix("ExecStart="))
    if len(args) < 2 or Path(args[0]).name != "basalt" or args[1] != "serve":
        raise ValueError("Expected a direct Basalt serve command")

    paths = []
    for flag in ("--config", "--api-key-file"):
        if args.count(flag) != 1 or args[-1] == flag:
            raise ValueError("Expected one configuration and one key file")

        value = args[args.index(flag) + 1]
        path = home / value[3:] if value.startswith("%h/") else Path(value)

        if not path.is_absolute() or not path.is_file():
            raise ValueError("Expected existing absolute or %h/ paths")

        paths.append(path.resolve())

    return paths[0], paths[1]


def relink(path: Path, target: str) -> None:
    """Replace a link without an interval where the service file is absent."""

    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        link = Path(directory) / path.name
        link.symlink_to(target)
        link.replace(path)


class Server:
    """Track the user unit and its optional boot link as one reversible operation."""

    def __init__(self, home: Path, profile: Path) -> None:
        self.home = home
        self.profile = profile
        self.name = checked_json(profile)["units"][0]

        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.@-]*[.]service", self.name):
            raise ValueError("Invalid service name")

        folder = home / ".config/systemd/user"
        self.unit = folder / self.name
        self.boot = folder / "default.target.wants" / self.name
        self.state = home / ".local/state/local-llm-lab/server"
        self.record = self.state / "current.json"
        self.managed = self.state / self.name

        for path in (self.state, folder, self.boot.parent):
            if path.resolve() != path:
                raise ValueError("Review redirected state or service directories manually")

    def verify(self) -> None:
        """Confirm the live service matches the inspected unit and profile."""

        if service_property(self.name, "FragmentPath") != str(self.unit):
            raise ValueError("Profile must list the linked Basalt user unit first")

        if service_property(self.name, "DropInPaths"):
            raise ValueError("Review systemd overrides before adoption")

        verify_server(self.profile)

    def snapshot(self) -> dict:
        """Capture original link text and fingerprints without recording credentials."""

        if not self.unit.is_symlink() or not self.unit.is_file():
            raise ValueError("Only linked user services can be adopted")

        if service_property(self.name, "NeedDaemonReload") != "no":
            raise ValueError("Review pending systemd changes before adoption")

        source = self.unit.resolve()
        if source == self.managed or source.stat().st_uid != os.getuid():
            raise ValueError("Expected a user-owned original service")

        config, key = runtime_paths(source, self.home)
        if key != Path(checked_json(self.profile)["key_file"]).expanduser().resolve():
            raise ValueError("The service key path differs from the private profile")

        links = [os.readlink(self.unit)]
        if self.boot.exists() or self.boot.is_symlink():
            if not self.boot.is_symlink() or self.boot.resolve() != source:
                raise ValueError("Unexpected boot link")

            links.append(os.readlink(self.boot))

        return dict(
            unit=self.name,
            links=links,
            source=str(source),
            service=digest(source),
            profile=digest(self.profile),
            config=digest(config),
        )

    def inspect(self, record: dict) -> list[str]:
        """Reject unknown edits while allowing a known interrupted transition."""

        if record["unit"] != self.name or record["profile"] != digest(self.profile):
            raise ValueError("Server profile changed")

        source = Path(record["source"])
        if source.resolve() != source or digest(source) != record["service"]:
            raise ValueError("Original service changed")

        config, _ = runtime_paths(source, self.home)
        if digest(config) != record["config"]:
            raise ValueError("Production configuration changed")

        if self.managed.is_symlink() or digest(self.managed) != record["service"]:
            raise ValueError("Managed service changed")

        links = record["links"]
        original = self.unit.parent / links[0]

        if original.resolve() != source:
            raise ValueError("Original service target changed")

        if len(links) == 2:
            boot_target = self.boot.parent / links[1]
            if Path(os.path.abspath(boot_target)) != self.unit and boot_target.resolve() != source:
                raise ValueError("Original boot target changed")

        if len(links) != 1 + int(self.boot.is_symlink()) or (
            self.boot.exists() and not self.boot.is_symlink()
        ):
            raise ValueError("Boot link changed")

        states = []
        for path, old in zip((self.unit, self.boot), links, strict=False):
            target = os.readlink(path)
            if target not in (old, str(self.managed)) or digest(path) != record["service"]:
                raise ValueError("Service link changed")

            states.append("original" if target == old else "managed")

        return states

    def transition(self, record: dict, rollback: bool) -> None:
        """Keep a journal until the links and endpoint have been verified."""

        states = self.inspect(record)
        paths = (self.unit, self.boot)[: len(states)]
        previous = [os.readlink(path) for path in paths]
        targets = record["links"] if rollback else [str(self.managed)] * len(paths)
        changed = []

        try:
            for i, path in enumerate(paths):
                if previous[i] != targets[i]:
                    self.inspect(record)
                    relink(path, targets[i])
                    changed.append(i)

            expected = "original" if rollback else "managed"
            if set(self.inspect(record)) != {expected}:
                raise ValueError("Unexpected final links")

            if not rollback:
                self.verify()
        except BaseException:
            for i in reversed(changed):
                if os.readlink(paths[i]) == targets[i]:
                    relink(paths[i], previous[i])
            raise

        if rollback:
            self.record.replace(self.state / "restored.json")

            print("Original links restored. Checking service health.")
            self.verify()
        else:
            print("Managed service verified.")

    def run(self, action: str) -> None:
        """Preview or verify without writes. Serialize changes under private state."""

        if action in ("preview", "status"):
            if self.record.exists():
                states = self.inspect(checked_json(self.record))
                if set(states) != {"managed"}:
                    raise ValueError("Interrupted transition. Run adopt or rollback")

                print("Managed service matches baseline.")
            else:
                record = self.snapshot()
                print("Unmanaged. Links to adopt:", len(record["links"]))
                if action == "status":
                    raise ValueError("Preview before adopting this service")

            self.verify()
            return

        if action not in ("adopt", "rollback"):
            raise ValueError("Unknown server operation")

        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.state.stat().st_mode & 0o077 or self.state.stat().st_uid != os.getuid():
            raise ValueError("Expected private server state")

        with (self.state / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

            if (self.state / "migration/plan.json").exists():
                raise ValueError("Managed runtime staged. Use lab.runtime for transitions")

            if self.record.exists():
                record = checked_json(self.record)

                if action == "adopt":
                    self.inspect(record)
                    self.verify()
            elif action == "rollback":
                raise ValueError("No active adoption")
            else:
                record = self.snapshot()
                self.verify()

                if self.managed.is_symlink() or (
                    self.managed.exists() and digest(self.managed) != record["service"]
                ):
                    raise ValueError("Review existing managed copy before adoption")

                atomic(self.managed, self.unit.read_bytes())
                atomic(self.record, encoded(record))

            self.transition(record, action == "rollback")


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preview", "status", "adopt", "rollback"])
    parser.add_argument(
        "--profile", type=Path, default=Path.home() / ".config/local-llm-lab/server.json"
    )

    return parser


def main() -> None:
    """Run one operation against the private server profile."""

    if sys.platform != "linux":
        sys.exit(
            "Server management needs Linux. Run this on the inference host or use python -m lab doctor."
        )

    parser = build_parser()
    args = parser.parse_args()
    os.umask(0o077)

    try:
        Server(Path.home(), args.profile).run(args.action)
    except (OSError, subprocess.SubprocessError, KeyError, IndexError, TypeError) as exc:
        sys.exit(f"Check service, links and private profile ({type(exc).__name__})")
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
