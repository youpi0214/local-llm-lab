"""Check local Markdown links and parse documented lab commands without running them."""

import io
import re
import shlex
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab import (
    __main__,
    aftercare,
    bootstrap,
    choose,
    compare,
    dependencies,
    deploy,
    evaluate,
    maintenance,
    rehearse,
    runtime,
    server,
    start,
    tooling,
    update,
    workflow,
)

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {
    "lab": __main__,
    "lab.aftercare": aftercare,
    "lab.bootstrap": bootstrap,
    "lab.choose": choose,
    "lab.compare": compare,
    "lab.rehearse": rehearse,
    "lab.start": start,
    "lab.tooling": tooling,
    "lab.update": update,
    "lab.deploy": deploy,
    "lab.dependencies": dependencies,
    "lab.maintenance": maintenance,
    "lab.server": server,
    "lab.runtime": runtime,
    "lab.evaluate": evaluate,
    "lab.workflow": workflow,
}

FENCE = re.compile(r"^ {0,3}(?P<marker>`{3,}|~{3,})(?P<info>.*)$")
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(?P<text>.*?)(?:\s+#+)?\s*$")
LAB_COMMAND = re.compile(
    r"(?<!\S)(?:python[\d.]*|py\s+-\d+)(?:\s+-[A-Za-z](?:=\S+)?)*"
    r"\s+-m\s+(?P<module>lab(?:\.[A-Za-z_]\w*)*)(?![\w.])"
)
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def mask_fenced_blocks(text: str) -> tuple[str, list[tuple[int, str]]]:
    """Blank fenced regions and return their (line number, content) pairs.

    Blanking keeps line numbers of every other line unchanged.
    """

    lines = text.split("\n")
    masked: list[str] = []
    fenced: list[tuple[int, str]] = []
    fence_char = ""
    fence_length = 0

    for number, line in enumerate(lines, start=1):
        match = FENCE.match(line)

        if fence_char == "":
            if match:
                fence_char = match["marker"][0]
                fence_length = len(match["marker"])
            masked.append("" if match else line)
            continue

        closes = (
            match is not None
            and match["marker"][0] == fence_char
            and len(match["marker"]) >= fence_length
            and not match["info"].strip()
        )
        if closes:
            fence_char = ""
            fence_length = 0
        else:
            fenced.append((number, line))
        masked.append("")

    return "\n".join(masked), fenced


def strip_inline_markup(text: str) -> str:
    """Reduce heading text to rendered words for slug generation."""

    cleaned = re.sub(r"<[^>]+>", "", text)
    for _ in range(3):
        cleaned = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", cleaned)
    return cleaned.replace("`", "").replace("*", "")


def slugify(heading: str) -> str:
    """Normalize punctuation and whitespace in a Markdown heading."""

    text = re.sub(r"[^\w\s-]", "", strip_inline_markup(heading).lower())
    return re.sub(r"\s", "-", text)


def heading_slugs(text: str) -> list[str]:
    """Return GitHub-style slugs for ATX headings, with duplicate suffixes."""

    slugs: list[str] = []
    counts: dict[str, int] = {}

    for line in text.split("\n"):
        match = HEADING.match(line)
        if not match:
            continue

        slug = slugify(match["text"])
        seen = counts.get(slug, 0)
        counts[slug] = seen + 1
        slugs.append(slug if seen == 0 else f"{slug}-{seen}")

    return slugs


def command_error(source: str) -> str | None:
    """Validate one literal invocation using only the bundled argument parsers."""

    match = LAB_COMMAND.match(source.strip())
    if not match:
        return None

    command = COMMANDS.get(match["module"])
    if command is None:
        return "Unknown lab command"

    parser = command.build_parser()
    parser.allow_abbrev = False
    errors = io.StringIO()
    try:
        args = shlex.split(source.strip()[match.end() :], comments=True)
        with redirect_stdout(io.StringIO()), redirect_stderr(errors):
            parser.parse_args(args)
    except ValueError:
        return "Invalid quoting"
    except SystemExit as exit_request:
        if exit_request.code:
            return errors.getvalue().splitlines()[-1]

    return None


@dataclass
class Audit:
    """Accumulate actionable diagnostics without opening external destinations."""

    root: Path
    errors: list[str] = field(default_factory=list)
    anchors: dict[Path, set[str]] = field(default_factory=dict)
    links: int = 0
    commands: int = 0

    def link_error(self, source: Path, destination: str) -> str | None:
        """Reject missing destinations, broken heading links and checkout escapes."""

        if SCHEME.match(destination) or destination.startswith("//"):
            return None

        self.links += 1
        name, _, anchor = destination.partition("#")
        target = (source.parent / unquote(name)).resolve() if name else source
        if not target.is_relative_to(self.root) or not target.exists():
            return f"Missing or out-of-tree link {destination}"

        if anchor and target.suffix == ".md":
            if target not in self.anchors:
                text, _ = mask_fenced_blocks(target.read_text(encoding="utf-8"))
                self.anchors[target] = set(heading_slugs(text))

            if unquote(anchor).lower() not in self.anchors[target]:
                return f"Unknown heading {destination}"

        return None

    def check(self, path: Path) -> None:
        """Read inline links and commands in inline code and fenced shell examples."""

        name = path.relative_to(self.root)
        prose, examples = mask_fenced_blocks(path.read_text(encoding="utf-8"))

        for number, line in enumerate(prose.splitlines(), start=1):
            examples.extend((number, code) for code in re.findall(r"`([^`]+)`", line))
            line = re.sub(r"`[^`]+`", "", line)
            for target in re.findall(r"\]\(([^)\s]+)", line):
                error = self.link_error(path, target)
                if error:
                    self.errors.append(f"{name}:{number} {error}")

        for number, code in examples:
            if not LAB_COMMAND.match(code.strip()):
                continue

            self.commands += 1
            error = command_error(code)
            if error:
                self.errors.append(f"{name}:{number} {error}")


def main() -> None:
    """Audit the Markdown tracked by this Git checkout."""

    files = subprocess.check_output(["git", "ls-files", "-z", "*.md"], cwd=ROOT)
    paths = files.decode("utf-8").rstrip("\0").split("\0")
    audit = Audit(ROOT)
    for name in paths:
        audit.check(ROOT / name)

    print(
        f"Checked {len(paths)} Markdown files, {audit.links} links and {audit.commands} commands."
    )
    if audit.errors:
        sys.exit("\n".join(audit.errors))


if __name__ == "__main__":
    main()
