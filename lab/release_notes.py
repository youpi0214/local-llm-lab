"""Summarize Release Please changelog entries for a planned version range."""

import re
from dataclasses import dataclass

from .deploy import version_key

VERSION_PART = r"(?:0|[1-9][0-9]{0,8})"
RELEASE_HEADING = re.compile(
    rf"^##\s+\[?({VERSION_PART}\.{VERSION_PART}\.{VERSION_PART})\]?(?=[\s(]|$)"
)
BULLET = re.compile(r"^\s*[*-]\s+(.*)$")
BREAKING_HEADING = re.compile(r"^#+[^#\n]*\bbreaking changes?\b", re.IGNORECASE)
BREAKING_FOOTER = re.compile(r"^\s*(?:[-*]\s*)?BREAKING[ -]CHANGE\b", re.IGNORECASE)
CONVENTIONAL_BANG = re.compile(r"\b[a-z]+(?:\([a-z0-9.,_/-]+\))?!:(?=\s|$)")
MIGRATION_NOTE = re.compile(r"\bmigrat", re.IGNORECASE)
MIGRATION_WARNING = re.compile(
    r"warn|must|requir|manual|incompatib|caution|attent|break|urgent", re.IGNORECASE
)


@dataclass
class Draft:
    """Counters collected under one Release Please version heading."""

    version: str
    key: tuple[int, ...]
    features: int = 0
    fixes: int = 0
    other: int = 0
    breaking: bool = False


def parse_releases(text: str) -> list[Draft]:
    """Split Release Please changelog text into one draft per version heading.

    Content outside a version heading is ignored. Level four headings such as
    "⚠ BREAKING CHANGES" end the current section, so their bullets are
    flagged instead of counted.
    """

    drafts: list[Draft] = []
    draft: Draft | None = None
    section = ""

    for line in text.splitlines():
        heading = RELEASE_HEADING.match(line)

        if heading:
            version = heading.group(1)
            draft = Draft(version=version, key=version_key(version))
            drafts.append(draft)
            section = ""
            continue

        if draft and BREAKING_HEADING.match(line):
            draft.breaking = True

        if line.startswith("# ") or line.startswith("## "):
            draft = None
            section = ""
            continue

        if draft is None:
            continue

        flag_breaking(draft, line)

        if line.startswith("### "):
            section = line[4:].strip()
        elif line.startswith("####"):
            section = ""
        elif section and BULLET.match(line):
            count_bullet(draft, section)

    return drafts


def flag_breaking(draft: Draft, line: str) -> None:
    """Record a breaking signal found in one changelog line.

    A signal is a BREAKING CHANGES heading or footer, a conventional "!"
    commit type, or a migration note paired with warning wording.
    """

    if BREAKING_HEADING.match(line) or BREAKING_FOOTER.match(line):
        draft.breaking = True
    elif CONVENTIONAL_BANG.search(line):
        draft.breaking = True
    elif MIGRATION_NOTE.search(line) and MIGRATION_WARNING.search(line):
        draft.breaking = True


def count_bullet(draft: Draft, section: str) -> None:
    """Add one bullet to the feature, fix or other bucket of its section."""

    name = section.lower()

    if "feature" in name:
        draft.features += 1
    elif "fix" in name:
        draft.fixes += 1
    else:
        draft.other += 1


def summarize(text: str, installed: str | None, target: str) -> dict:
    """Count Release Please changes between an installed and target version.

    ``features``, ``fixes`` and ``other`` count the bullets of every release
    newer than ``installed`` up to and including ``target``. ``breaking`` is
    true when any release in that range records a breaking change, including
    conventional "!" types, a BREAKING CHANGES section or footer and
    migration warnings. ``complete`` is true only when both endpoints appear
    in the changelog. An unknown ``installed`` version or missing history
    leaves it false so a human must review the release notes manually. Raw
    changelog text is never returned.

    Raises ValueError when ``target`` is not a stable major.minor.patch
    version, or ``installed`` is neither None nor a stable version.
    """

    target_key = version_key(target)
    installed_key = version_key(installed) if installed is not None else None

    releases = parse_releases(text)

    if installed_key is None:
        return {"features": 0, "fixes": 0, "other": 0, "breaking": False, "complete": False}

    in_range = [release for release in releases if installed_key < release.key <= target_key]
    versions = {release.version for release in releases}
    complete = target in versions and (installed in versions or installed_key >= target_key)

    return {
        "features": sum(release.features for release in in_range),
        "fixes": sum(release.fixes for release in in_range),
        "other": sum(release.other for release in in_range),
        "breaking": any(release.breaking for release in in_range),
        "complete": complete,
    }
