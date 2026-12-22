"""Check the v0.6 comparison renderer with synthetic scheduler progress."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
from comparison import render
from outcomes import PLAN_LABELS

ALL_CHECKS = {
    "complete": True,
    "reasoning": True,
    "tool": True,
    "answer": True,
    "cold": True,
    "context": True,
    "measured": True,
}

SCREENS = (
    "basalt-128k-int8-dflash2",
    "basalt-128k-int8-mtp",
    "basalt-128k-nvfp4-dflash2",
    "basalt-128k-nvfp4-mtp",
)


def result(**overrides: object) -> dict:
    """One passing replay report with the fields the scheduler seals."""

    base = {
        "input": 128000,
        "first_s": 1.5,
        "decode_tps": 40.0,
        "checks": dict(ALL_CHECKS),
        "passed": True,
        "kv": "int8",
        "drafter": "mtp",
        "case": 0,
        "elapsed_s": 120.0,
        "peak_ram_mib": 16000,
        "peak_vram_mib": 12000,
    }
    base.update(overrides)

    return base


def row(state: str, reason: str, report: dict | None = None, attempts: int = 1) -> dict:
    """One scheduler.publish row with private fields a report must hide."""

    base = {
        "id": "0123abcd",
        "runtime": ["int8", "mtp"],
        "state": state,
        "reason": reason,
        "attempts": attempts,
        "evidence": "attempts/0123abcd/1-private-folder",
        "sha": "feedface",
    }

    if report is not None:
        base["result"] = report

    return base


def progress(**overrides: dict) -> dict:
    """A full plan snapshot: every built-in label pending until overridden."""

    base = {name: row("pending", "awaiting verification") for name in PLAN_LABELS}
    base.update(overrides)

    return base


class ComparisonTests(unittest.TestCase):
    def test_quick_mode_limits_metrics(self) -> None:
        snapshot = progress(**{SCREENS[0]: row("done", "validated", result())})
        markdown, html = render("quick", snapshot)

        # Quick keeps tool, answer, elapsed time and input tokens only.
        self.assertIn("Tool check", markdown)
        self.assertIn("Answer check", markdown)
        self.assertIn("Elapsed (s)", markdown)
        self.assertIn("Input (tokens)", markdown)
        self.assertIn("completed and verified", markdown)
        self.assertIn("128000", markdown)
        self.assertNotIn("tok/s", markdown)
        self.assertNotIn("40.00", markdown)
        self.assertNotIn("First token", markdown)
        self.assertNotIn("Peak VRAM", markdown)
        self.assertNotIn("## Stability", markdown)
        self.assertIn("Elapsed time (seconds)", html)
        self.assertNotIn("Decode throughput", html)

    def test_only_builtin_labels_render(self) -> None:
        snapshot = progress()
        snapshot["custom-secret-job"] = row("done", "validated", result())
        snapshot["basalt-128k-int8-mtp-oom"] = row("oom", "memory recovered")
        markdown, html = render("standard", snapshot)

        self.assertNotIn("custom-secret-job", markdown)
        self.assertNotIn("custom-secret-job", html)
        self.assertNotIn("-oom", markdown)
        self.assertIn("Skipped progress entries outside built-in labels: 2", markdown)

        for label in PLAN_LABELS:
            self.assertIn(label, markdown)

    def test_private_fields_never_render(self) -> None:
        snapshot = progress(**{SCREENS[0]: row("done", "validated", result())})
        markdown, html = render("comprehensive", snapshot)

        for private in ("0123abcd", "feedface", "private-folder", "attempts/", "runtime"):
            self.assertNotIn(private, markdown)
            self.assertNotIn(private, html)

    def test_invalid_numbers_become_unknown(self) -> None:
        broken = result(decode_tps="40", first_s=float("nan"), elapsed_s=-5, input=True)
        snapshot = progress(
            **{
                SCREENS[0]: row("done", "validated", broken),
                SCREENS[1]: row("done", "validated", result(decode_tps=1e9)),
            }
        )
        markdown, _ = render("standard", snapshot)

        self.assertIn("unknown", markdown)
        self.assertNotIn("40.00", markdown)
        self.assertNotIn("nan", markdown)
        self.assertNotIn("1000000000.00", markdown)

    def test_known_reasons_are_explained(self) -> None:
        snapshot = progress(
            **{
                SCREENS[0]: row("oom", "memory recovered"),
                SCREENS[1]: row("failed", "exit 124"),
                SCREENS[2]: row("blocked", "insufficient or unknown memory headroom"),
                SCREENS[3]: row(
                    "failed-checks",
                    "validated",
                    result(checks={**ALL_CHECKS, "answer": False}, passed=False),
                ),
            }
        )
        markdown, _ = render("standard", snapshot)

        self.assertIn("out of memory, then memory recovered", markdown)
        self.assertIn("process exited with status 124", markdown)
        self.assertIn("not enough free memory", markdown)
        self.assertIn("completed; quality checks failed", markdown)
        self.assertIn("failed checks: answer", markdown)

    def test_raw_reasons_are_never_echoed(self) -> None:
        snapshot = progress(
            **{
                SCREENS[0]: row("blocked", "OSError: /home/example/private/secret.log"),
            }
        )
        markdown, html = render("standard", snapshot)

        self.assertNotIn("/home/example", markdown)
        self.assertNotIn("OSError", html)
        self.assertIn("reason not classified", markdown)

    def test_stability_counts_without_rates(self) -> None:
        snapshot = progress(**{SCREENS[0]: row("done", "validated", result(), attempts=2)})
        markdown, _ = render("standard", snapshot)

        self.assertIn("2 attempts; checks passed 7/7", markdown)
        self.assertNotIn("%", markdown)

    def test_alternatives_stay_within_workload(self) -> None:
        snapshot = progress(
            **{
                SCREENS[0]: row("done", "validated", result(decode_tps=30.0)),
                SCREENS[1]: row("failed", "launch failed"),
                "basalt-232k-1": row("failed", "launch failed"),
            }
        )
        markdown, _ = render("standard", snapshot)

        # Same workload (case 0): the passing screen is offered as an alternative.
        self.assertIn(
            "measured passing alternatives (same workload): basalt-128k-int8-dflash2",
            markdown,
        )

        # A different case is a different workload: no cross-tier suggestion.
        line = next(item for item in markdown.splitlines() if item.startswith("- basalt-232k-1:"))
        self.assertNotIn("128k", line)
        self.assertIn("no measured passing configuration", markdown)

    def test_no_winner_on_partial_run(self) -> None:
        snapshot = progress(**{SCREENS[0]: row("done", "validated", result(decode_tps=90.0))})
        markdown, _ = render("standard", snapshot)

        self.assertIn("The run is partial", markdown)
        self.assertNotIn("winner basalt", markdown)
        self.assertIn("passing candidates: basalt-128k-int8-dflash2", markdown)

    def test_winner_when_run_complete(self) -> None:
        snapshot = progress(
            **{
                SCREENS[0]: row("done", "validated", result(decode_tps=30.0)),
                SCREENS[1]: row("done", "validated", result(decode_tps=50.0)),
                SCREENS[2]: row("done", "validated", result()),
                SCREENS[3]: row("done", "validated", result()),
                "basalt-232k-1": row("done", "validated", result(case=1, decode_tps=45.0)),
                "basalt-232k-2": row("done", "validated", result(case=2, decode_tps=44.0)),
                "basalt-quick": row("done", "validated", result(case=None)),
            }
        )
        markdown, _ = render("standard", snapshot)

        self.assertIn("Run complete: yes", markdown)
        self.assertIn("winner basalt-128k-int8-mtp at 50.00 tok/s", markdown)
        self.assertIn("232K (case-1) passed", markdown)
        self.assertIn("Quick passed", markdown)

    def test_html_is_static_and_accessible(self) -> None:
        snapshot = progress(**{SCREENS[0]: row("done", "validated", result())})
        markdown, html = render("comprehensive", snapshot)

        self.assertTrue(markdown.startswith("# Comparison report (comprehensive mode)"))
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn('<html lang="en">', html)
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertIn('aria-labelledby="results"', html)
        self.assertIn('class="chip pass"', html)
        self.assertIn('class="bar"', html)
        self.assertIn("Sampled peak memory", html)

    def test_comprehensive_shows_memory_and_check_detail(self) -> None:
        snapshot = progress(**{SCREENS[0]: row("done", "validated", result())})
        markdown, html = render("comprehensive", snapshot)

        self.assertIn("Peak RAM (MiB)", markdown)
        self.assertIn("Peak VRAM (MiB)", markdown)
        self.assertIn("16000", markdown)
        self.assertIn("12000", markdown)
        self.assertIn("Per-check results", html)

        standard_markdown, standard_html = render("standard", snapshot)
        self.assertIn("Peak RAM", standard_markdown)
        self.assertIn("Per-check results", standard_html)

    def test_check_values_and_vocabulary(self) -> None:
        odd = result(checks={"tool": "yes", "answer": False}, kv="fp8", drafter="evil")
        snapshot = progress(
            **{
                SCREENS[0]: row("done", "validated", odd),
                "basalt-232k-1": row("done", "validated", result(kv="fp8")),
            }
        )
        markdown, html = render("comprehensive", snapshot)

        # Non-boolean checks stay unknown; vocabulary outside the allowlist never renders.
        self.assertNotIn("fp8", markdown)
        self.assertNotIn("fp8", html)
        self.assertNotIn("evil", markdown)
        self.assertNotIn("evil", html)
        self.assertIn('class="badge unknown"', html)
        self.assertIn('class="badge fail"', html)

    def test_mode_validation(self) -> None:
        with self.assertRaises(ValueError):
            render("Quick", {})

        with self.assertRaises(ValueError):
            render("turbo", {})

    def test_empty_progress(self) -> None:
        markdown, html = render("standard", {})

        self.assertIn("Jobs reported: 0", markdown)
        self.assertIn("Run complete: no", markdown)
        self.assertIn("No jobs reported.", markdown)
        self.assertIn("No jobs reported.", html)


if __name__ == "__main__":
    unittest.main()
