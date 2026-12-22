"""Exercise the public CLI using an isolated home and synthetic event records."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(__file__).resolve().parents[1] / "modules/opencode/oc-hybrid"


class HybridCliTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.policy = self.home / ".config/opencode/hybrid.json"
        self.policy.parent.mkdir(parents=True)
        self.policy.write_text('{"mode":"auto","calls":3}')
        self.state = self.home / ".local/state/oc-hybrid"
        self.state.mkdir(parents=True)

    def invoke(self, *args: str) -> str:
        return subprocess.check_output(
            [sys.executable, str(CLI), *args],
            env=dict(os.environ, HOME=str(self.home)),
            timeout=5,
            text=True,
        )

    def test_mode_and_pending_flags(self) -> None:
        pending = self.state / ("pending-" + "a" * 20)
        pending.touch()
        pending.with_suffix(".private").touch()

        self.assertIn("Pending 1 busy False cooldown seconds 0", self.invoke())

        for mode in ("manual", "local", "auto"):
            self.invoke(mode)

            self.assertEqual(json.loads(self.policy.read_text()), {"mode": mode, "calls": 3})

    def test_retry_keeps_pending_work(self) -> None:
        cooldown = self.state / "cooldown"
        cooldown.write_text("123")
        pending = self.state / ("pending-" + "b" * 20)
        pending.touch()
        self.invoke("retry")

        self.assertFalse(cooldown.exists())
        self.assertTrue(pending.exists())
        self.assertIn("Cooldown cleared", self.invoke("retry"))

    def test_counts_turns_separately_from_attempts(self) -> None:
        self.assertIn("review 0 n/a", self.invoke("stats"))
        local = dict(event="finish", task="a", calls=0, pending=False, resolved=None)
        attempt = dict(event="attempt", agent="sol", reason="complex", bytes=100)
        assisted = dict(local, task="b", calls=2, resolved=True, tokens={"input": 5})
        events = [local, local, attempt, attempt, {"event": "returned"}, assisted]
        (self.state / "events.jsonl").write_text("\n".join(map(json.dumps, events)))
        output = self.invoke("stats")

        self.assertIn("Finished turns 2 local without pending review 1 50.0%", output)
        self.assertIn("Replies 1 / 2 observed passing validation after advice 1", output)
        self.assertIn("Handoff bytes attempted 200", output)
        self.assertIn("{'input': 5}", output)

    def test_validation_counts_each_advised_turn_once(self) -> None:
        reply = dict(event="returned", status="ok", task="a")
        finish = dict(event="finish", task="a", calls=2, pending=False, validation="pass")
        deferred = dict(event="deferred", why="usage-reserve")
        events = [reply, reply, finish, deferred]
        (self.state / "events.jsonl").write_text("\n".join(map(json.dumps, events)))

        output = self.invoke("stats")

        self.assertIn("with advice {'pass': 1}", output)
        self.assertIn("Deferrals {'usage-reserve': 1}", output)
