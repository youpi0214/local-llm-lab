"""Check the scheduler's pure decisions without a worker or live GPU."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
from scheduler import attempt_timeout, fastest_screen


class SchedulingTests(unittest.TestCase):
    def test_timeout_bounds(self) -> None:
        self.assertEqual(attempt_timeout({}), 1800)
        self.assertEqual(attempt_timeout({"pilot_seconds": 1}), 300)
        self.assertEqual(attempt_timeout({"pilot_seconds": 32.25}), 383)
        self.assertEqual(attempt_timeout({"pilot_seconds": 100, "timeout": 90}), 90)

    def test_first_passing_screen_wins_tie(self) -> None:
        passing = {"state": "done", "result": {"decode_tps": 40}}
        failed = {"state": "failed", "result": {"decode_tps": 100}}
        parents = {"bad": failed, "first": passing, "second": passing}

        self.assertEqual(fastest_screen(parents), "first")

    def test_missing_or_zero_rate_cannot_win(self) -> None:
        with self.assertRaisesRegex(ValueError, "no passing screen"):
            fastest_screen(
                {
                    "empty": {"state": "done", "result": {}},
                    "zero": {"state": "done", "result": {"decode_tps": 0}},
                }
            )
