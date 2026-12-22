"""Render a fixed simulated comparison without opening any campaign or log."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

from comparison import render
from outcomes import CHECK_NAMES


def sample_progress() -> dict:
    """Show a faster screen rejected for a wrong patch despite a valid tool call."""

    progress = {}
    for cache, draft, rate, ram, vram, correct in (
        ("int8", "dflash2", 100, 24000, 15000, True),
        ("int8", "mtp", 120, 23000, 14800, True),
        ("nvfp4", "dflash2", 160, 22000, 13600, False),
        ("nvfp4", "mtp", 140, 21000, 13200, True),
    ):
        checks = dict.fromkeys(CHECK_NAMES, True)
        checks["answer"] = correct
        result = {
            "input": 128000,
            "decode_tps": rate,
            "peak_ram_mib": ram,
            "peak_vram_mib": vram,
            "passed": correct,
            "checks": checks,
        }

        progress[f"basalt-128k-{cache}-{draft}"] = {
            "state": "done" if correct else "failed-checks",
            "reason": "validated",
            "attempts": 1,
            "result": result,
        }

    return progress


def main() -> None:
    """Write the selected public example to standard output."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=["md", "html"], default="md")
    args = parser.parse_args()

    markdown, html = render("standard", sample_progress(), simulated=True)
    sys.stdout.write(html if args.format == "html" else markdown)


if __name__ == "__main__":
    main()
