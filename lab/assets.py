"""Stage a verified Basalt runtime without changing the live service."""

import hashlib
import os
import shlex
import shutil
import stat
import subprocess
from pathlib import Path

from .dependencies import references
from .deploy import atomic, checked_json, digest, encoded
from .server import Server, runtime_paths

TREES = ("engines", "models")


def fingerprint(path: Path) -> str:
    """Hash large files without buffering the weights in memory."""

    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root: Path) -> dict[str, str]:
    """Validate both trees and record files, modes and symlink destinations."""

    result = {}

    for name in TREES:
        folder = root / name

        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Expected real engines and models directories")

        for path in sorted(folder.rglob("*")):
            mode = path.lstat().st_mode
            relative = str(path.relative_to(root))

            if stat.S_ISLNK(mode):
                target = path.resolve(strict=True)
                external = Path("/usr/bin")
                if not target.is_relative_to(folder) and not target.is_relative_to(external):
                    raise ValueError("Review link outside the asset tree")

                if path.readlink().is_absolute() and not target.is_relative_to(external):
                    raise ValueError("Review absolute asset link")

                result[relative] = "link:" + os.readlink(path)
            elif stat.S_ISREG(mode):
                result[relative] = f"{stat.S_IMODE(mode)}:{fingerprint(path)}"
            elif not stat.S_ISDIR(mode):
                raise ValueError("Unexpected special file in runtime")

    return result


def private_file(path: Path) -> None:
    """Reject redirected or shared private inputs."""

    if (
        path.resolve() != path
        or not path.is_file()
        or path.stat().st_uid != os.getuid()
        or path.stat().st_mode & 0o077
    ):
        raise ValueError("Expected a private user-owned file")


class Assets:
    """Map one existing deployment to stable locations outside the checkout."""

    def __init__(self, app: Server, root: Path) -> None:
        self.app = app
        self.root = root
        self.data = app.home / ".local/share/local-llm-lab/runtime"
        self.settings = app.home / ".config/local-llm-lab/runtime"
        self.config = self.settings / "production.json"
        self.key = self.settings / "api.key"
        self.source = self.settings / app.name
        self.journal = app.state / "migration"
        self.paths = {"unit": app.managed, "profile": app.profile, "record": app.record}

        for path in (root, self.settings, self.data, self.journal):
            if path.resolve() != path or not path.is_relative_to(app.home):
                raise ValueError("Use absolute paths below home without symlinks")

        for path in (self.settings, self.data, self.journal):
            if path.is_relative_to(root) or root.is_relative_to(path):
                raise ValueError("Legacy and managed directories overlap")

    def baseline(self) -> tuple[Path, Path]:
        """Require an intact adoption and a supported directory layout."""

        if not self.root.is_dir() or any(c.isspace() for c in str(self.root)):
            raise ValueError("Expected an existing workspace path without spaces")

        for path in self.paths.values():
            private_file(path)

        record = checked_json(self.app.record)

        if set(self.app.inspect(record)) != {"managed"}:
            raise ValueError("Complete service adoption first")

        config, key = runtime_paths(self.app.unit, self.app.home)
        private_file(key)

        if not all(p.is_relative_to(self.root / "configs") for p in (config, key)):
            raise ValueError("Expected configuration and key under legacy configs")

        self.check_launcher(self.app.managed, self.root)

        for model in checked_json(config)["models"]:
            path = Path(model["model"])

            if not path.is_file() or not path.resolve().is_relative_to(self.root / "models"):
                raise ValueError("Expected an absolute model path inside the model store")

        for name in TREES:
            folder = self.root / name
            if folder.is_symlink() or not folder.is_dir():
                raise ValueError("Expected local engine and model directories")

        return config, key

    def check_launcher(self, unit: Path, base: Path) -> None:
        """Require the actual server executable to live in the verified engine store."""

        command = next(
            line for line in unit.read_text().splitlines() if line.startswith("ExecStart=")
        )
        binary = shlex.split(command.removeprefix("ExecStart="))[0]
        path = Path(binary.replace("%h/", str(self.app.home) + "/"))

        if (
            not path.resolve().is_relative_to(base / "engines")
            or not path.is_file()
            or not os.access(path, os.X_OK)
        ):
            raise ValueError("Basalt launcher missing or outside the verified engine tree")

    def rewrite(self, text: str, replacements: dict[Path, Path]) -> str:
        """Preserve existing options and the original home path notation."""

        for old, new in replacements.items():
            for prefix in (str(self.app.home), "%h", "~"):
                before = old.relative_to(self.app.home)
                after = new.relative_to(self.app.home)
                text = text.replace(f"{prefix}/{before}", f"{prefix}/{after}")

        if references(text, self.root, self.app.home):
            raise ValueError("Unmapped legacy reference")

        return text

    def clone(self, copy: bool) -> dict[str, str]:
        """Require copy-on-write support unless full duplication was explicitly selected."""

        expected = inventory(self.root)

        for name in TREES:
            subprocess.run(
                [
                    "cp",
                    "-a",
                    "--reflink=never" if copy else "--reflink=always",
                    "--",
                    self.root / name,
                    self.data / name,
                ],
                check=True,
                timeout=3600,
                stderr=subprocess.DEVNULL,
            )

        if inventory(self.data) != expected:
            raise ValueError("Staged assets differ from source")

        for path in (self.data / "engines").glob("*/.venv/bin/*"):
            if path.is_symlink() or not path.is_file():
                continue

            if path.stat().st_size > 1024 * 1024:
                raise ValueError("Review large virtual environment launcher")

            data = path.read_bytes()
            if str(self.root).encode() not in data:
                continue

            text = self.rewrite(data.decode(), {self.root / "engines": self.data / "engines"})
            mode = stat.S_IMODE(path.stat().st_mode)
            atomic(path, text.encode(), mode)
            expected[str(path.relative_to(self.data))] = f"{mode}:{digest(path)}"

        return expected

    def render(self, config: Path, key: Path) -> dict[str, bytes]:
        """Create independent settings and an adoption record with no active legacy paths."""

        replacements = {self.root / name: self.data / name for name in TREES}
        replacements.update({config: self.config, key: self.key})

        atomic(self.key, key.read_bytes())
        atomic(self.config, self.rewrite(config.read_text(), replacements).encode())
        unit = self.rewrite(self.app.managed.read_text(), replacements).encode()
        atomic(self.source, unit)
        profile = self.rewrite(self.app.profile.read_text(), replacements).encode()

        if runtime_paths(self.source, self.app.home) != (self.config, self.key):
            raise ValueError("Staged service paths are inconsistent")

        self.check_launcher(self.source, self.data)
        for model in checked_json(self.config)["models"]:
            path = Path(model["model"])
            if not path.is_file() or not path.resolve().is_relative_to(self.data / "models"):
                raise ValueError("Staged model path does not resolve")

        record = checked_json(self.app.record)
        record.update(
            source=str(self.source),
            links=[str(self.source)] * len(record["links"]),
            service=digest(self.source),
            profile=hashlib.sha256(profile).hexdigest(),
            config=digest(self.config),
            runtime=True,
        )

        return dict(unit=unit, profile=profile, record=encoded(record))

    def stage(self, copy: bool = False) -> None:
        """Keep incomplete staging separate from the active deployment."""

        config, key = self.baseline()

        for path in (self.data, self.settings, self.journal):
            if path.exists() or path.is_symlink():
                raise ValueError("Existing staging location. Inspect before proceeding")

        created = []

        try:
            for folder in (self.journal, self.data, self.settings):
                folder.mkdir(mode=0o700, parents=True)
                created.append(folder)

            expected = self.clone(copy)
            proposed = self.render(config, key)
            manifest = dict(root=str(self.root), assets=expected, settings={}, before={}, after={})

            for path in (self.config, self.source, self.key):
                manifest["settings"][path.name] = digest(path)

            for name, path in self.paths.items():
                for phase, data in (("before", path.read_bytes()), ("after", proposed[name])):
                    snapshot = self.journal / f"{phase}-{name}"
                    atomic(snapshot, data)
                    manifest[phase][name] = digest(snapshot)

            self.baseline()

            if digest(key) != digest(self.key):
                raise ValueError("Service key changed while staging")

            atomic(self.journal / "plan.json", encoded(manifest))
        except BaseException:
            for path in reversed(created):
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
            raise
