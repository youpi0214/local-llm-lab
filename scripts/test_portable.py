"""Check native discovery and exercise the portable client with offline fixtures."""

import json
import platform
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.discovery import discover

ROOT = Path(__file__).resolve().parents[1]
SUITES = (
    "aftercare",
    "compare",
    "comparison_scores",
    "deployment",
    "discovery",
    "discovery_selection",
    "doctor",
    "guide",
    "inventory",
    "lifecycle",
    "planner",
    "portable",
    "privacy",
    "public_examples",
    "recommend",
    "recommend_cli",
    "ranking",
    "rehearse",
    "stable",
    "release_notes",
    "selection",
    "start",
    "tooling",
    "update",
)


def main() -> None:
    """Require a native discovery result and run cross-platform tests."""

    snapshot = discover()
    if (
        snapshot["os"] != platform.system()
        or not snapshot["ram_mib"]
        or not snapshot["cpu_threads"]
    ):
        sys.exit("Native OS, RAM or CPU discovery did not produce a result.")

    print("Native discovery passed", snapshot["os"], snapshot["arch"], flush=True)

    for args in (["doctor", "--export"], ["plan", "--profile", "client"], ["adapters"]):
        result = subprocess.check_output(
            [sys.executable, "-B", "-m", "lab", *args], cwd=ROOT, timeout=35
        )
        if not isinstance(json.loads(result), dict):
            sys.exit("Expected a JSON object")

    suite = unittest.TestSuite()
    for name in SUITES:
        batch = unittest.TestLoader().discover(str(ROOT / "tests"), pattern=f"test_{name}.py")
        if not batch.countTestCases():
            sys.exit(f"No tests found in {name}")
        suite.addTests(batch)

    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        sys.exit(1)


if __name__ == "__main__":
    main()
