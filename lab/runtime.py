"""Manage a staged Basalt service cutover and its recovery journal."""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from .assets import Assets, inventory, private_file
from .deploy import ROOT, atomic, checked_json, digest
from .server import Server, runtime_paths, service_property

if sys.platform == "linux":
    import fcntl


def systemctl(*args: str) -> None:
    """Run only fixed user-service operations without logging service output."""

    subprocess.run(
        ["systemctl", "--user", *args],
        check=True,
        timeout=100,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def validate_unit(path: Path) -> None:
    """Check staged systemd syntax without loading the unit."""

    subprocess.run(
        ["systemd-analyze", "--user", "verify", path],
        check=True,
        timeout=20,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def check_start(app: Server) -> None:
    """Wait for authenticated discovery, then exercise the original inference endpoint."""

    for attempt in range(12):
        try:
            app.verify()
            break
        except subprocess.CalledProcessError:
            if attempt == 11:
                raise

            time.sleep(2)

    _, key = runtime_paths(app.unit, app.home)
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/check.py"), "--key-file", key, "--chat"],
        check=True,
        timeout=600,
        stderr=subprocess.DEVNULL,
    )


class Migration:
    """Keep the original service links stable while swapping their managed contents."""

    def __init__(self, assets: Assets) -> None:
        self.assets = assets
        self.app = assets.app
        self.directory = assets.journal
        self.marker = self.directory / "phase"
        private_file(self.directory / "plan.json")
        self.plan = checked_json(self.directory / "plan.json")

        if str(assets.root) != self.plan["root"]:
            raise ValueError("Wrong legacy root for this transaction")

    def phase(self) -> str:
        """Read the last durable transition marker."""

        if not self.marker.exists():
            return "staged"

        private_file(self.marker)

        return self.marker.read_text()

    def verify(self, deep: bool = False) -> str:
        """Accept only complete snapshots or a known interruption between replacements."""

        phase = self.phase()
        expected = {
            "staged": "before",
            "restored": "before",
            "active": "after",
            "activating": None,
            "restoring": None,
        }[phase]

        for name, path in self.assets.paths.items():
            private_file(path)

            for side in ("before", "after"):
                snapshot = self.directory / f"{side}-{name}"
                private_file(snapshot)
                if digest(snapshot) != self.plan[side][name]:
                    raise ValueError("Recovery snapshot changed")

            allowed = [expected] if expected else ["before", "after"]
            if digest(path) not in [self.plan[side][name] for side in allowed]:
                raise ValueError("Live settings changed since staging")

        for path in (self.assets.source, self.assets.key, self.assets.config):
            private_file(path)

            if digest(path) != self.plan["settings"][path.name]:
                raise ValueError("Staged settings changed")

        links = checked_json(self.directory / "before-record")["links"]
        if len(links) != 1 + int(self.app.boot.is_symlink()) or (
            self.app.boot.exists() and not self.app.boot.is_symlink()
        ):
            raise ValueError("Unexpected boot link")

        for link in (self.app.unit, self.app.boot)[: len(links)]:
            if not link.is_symlink() or link.readlink() != self.app.managed:
                raise ValueError("Managed links changed")

        if deep and inventory(self.assets.data) != self.plan["assets"]:
            raise ValueError("Staged runtime failed integrity checks")

        return phase

    def original(self) -> None:
        """Ensure the rollback configuration and original service are intact."""

        record = checked_json(self.directory / "before-record")
        source = Path(record["source"])
        if digest(source) != record["service"]:
            raise ValueError("Original unit changed")

        config, key = runtime_paths(source, self.app.home)
        private_file(key)
        self.assets.check_launcher(source, self.assets.root)

        for model in checked_json(config)["models"]:
            path = Path(model["model"])
            if not path.is_file() or not path.resolve().is_relative_to(self.assets.root / "models"):
                raise ValueError("Original model unavailable for rollback")

        if digest(config) != record["config"] or digest(key) != digest(self.assets.key):
            raise ValueError("Original configuration or key changed")

    def switch(self, side: str) -> None:
        """Change files only after the single running service has stopped."""

        systemctl("stop", self.app.name)
        if service_property(self.app.name, "MainPID") != "0":
            raise ValueError("Service did not stop")

        self.verify()

        for name, path in self.assets.paths.items():
            snapshot = self.directory / f"{side}-{name}"
            atomic(path, snapshot.read_bytes())

        systemctl("daemon-reload")
        systemctl("start", self.app.name)
        check_start(self.app)

        if set(self.app.inspect(checked_json(self.app.record))) != {"managed"}:
            raise ValueError("Unexpected link after startup")

        if service_property(self.app.name, "NeedDaemonReload") != "no":
            raise ValueError("User manager did not load the selected service")

        final = "active" if side == "after" else "restored"
        atomic(self.marker, final.encode())

    def transition(self, action: str) -> None:
        """Automatically restore the previous deployment after an unsuccessful cutover."""

        if action not in ("activate", "rollback"):
            raise ValueError("Unknown migration operation")

        phase = self.verify(deep=action == "activate")
        if service_property(self.app.name, "FragmentPath") != str(
            self.app.unit
        ) or service_property(self.app.name, "DropInPaths"):
            raise ValueError("Service location or overrides changed")

        if action == "rollback":
            if phase in ("staged", "restored"):
                print("Original configuration remains selected.")
                return

            self.original()
            atomic(self.marker, b"restoring")
            self.switch("before")
            return

        if phase == "active":
            self.app.verify()
            return

        if phase not in ("staged", "restored"):
            raise ValueError("Interrupted migration. Run rollback first")

        self.original()
        self.assets.check_launcher(self.assets.source, self.assets.data)
        self.app.verify()
        validate_unit(self.assets.source)
        if service_property(self.app.name, "NeedDaemonReload") != "no":
            raise ValueError("Review pending user service changes")

        self.verify()
        atomic(self.marker, b"activating")
        try:
            self.switch("after")
        except BaseException:
            atomic(self.marker, b"restoring")
            self.switch("before")
            print("Cutover failed. Original service restored and tested.", file=sys.stderr)
            raise


def build_parser() -> argparse.ArgumentParser:
    """Describe this command without invoking it."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preview", "stage", "status", "activate", "rollback"])
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--profile", type=Path, default=Path.home() / ".config/local-llm-lab/server.json"
    )
    parser.add_argument("--copy", action="store_true", help="Allow full copies instead of reflinks")
    parser.add_argument("--deep", action="store_true", help="Rehash staged assets on status")
    parser.add_argument("--maintenance", action="store_true", help="Allow a service interruption")

    return parser


def main() -> None:
    """Dispatch a read-only inspection or an explicitly requested transaction."""

    if sys.platform != "linux":
        sys.exit(
            "Server management needs Linux. Run this on the inference host or use python -m lab doctor."
        )

    parser = build_parser()
    args = parser.parse_args()
    os.umask(0o077)

    if args.copy and args.action != "stage":
        parser.error("--copy applies only to stage")

    if args.action in ("activate", "rollback") and not args.maintenance:
        parser.error("Service interruption requires --maintenance")

    app = Server(Path.home(), args.profile)
    assets = Assets(app, args.directory)

    if args.action == "preview":
        assets.baseline()
        app.verify()
        print("Adopted service ready for staging. The original workspace will be retained.")
        return

    if args.action == "status":
        phase = Migration(assets).verify(args.deep)
        print("Runtime phase:", phase)
        if phase in ("activating", "restoring"):
            raise ValueError("Interrupted transition. Run rollback during maintenance")

        app.run("status")
        return

    with (app.state / "lock").open("r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        if args.action == "stage":
            if not (assets.journal / "plan.json").exists():
                app.verify()
                assets.stage(args.copy)

            validate_unit(assets.source)
            print("Runtime phase:", Migration(assets).verify(True))
        else:
            migration = Migration(assets)
            migration.transition(args.action)
            print("Runtime phase:", migration.verify())


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, KeyError, IndexError, TypeError) as exc:
        sys.exit(f"Check private state, disk and service health ({type(exc).__name__})")
    except ValueError as exc:
        sys.exit(str(exc))
