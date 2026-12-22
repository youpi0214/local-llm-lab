"""Create private experiment notes without importing a previous experiment."""

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
NOTE_NAMES = (
    "HARDWARE.md",
    "RESEARCH.md",
    "SELECTIONS.md",
    "PLAN.md",
    "DECISIONS.md",
)


def prepare_notes(folder: Path) -> None:
    """Seed missing notes only. Existing notes belong to the experiment owner."""

    for name in NOTE_NAMES:
        content = (TEMPLATES / name).read_text(encoding="utf-8")
        destination = folder / name

        try:
            with destination.open("x", encoding="utf-8") as note:
                note.write(content)
        except FileExistsError:
            continue


def job_index(plan: dict) -> str:
    """Keep the scheduler's job order separate from the editable study plan."""

    names = [f"- {job['name']}" for job in plan["jobs"]]

    return f"# Campaign {plan['id']}\n\n" + "\n".join(names) + "\n"
