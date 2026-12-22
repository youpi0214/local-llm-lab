"""Exercise scoring, session isolation and failure reporting without model traffic."""

import hashlib
import json
import subprocess
import unittest
from unittest.mock import patch

from lab import evaluate


class EvaluationTests(unittest.TestCase):
    def test_single_solution(self) -> None:
        def transcript(text: str) -> str:
            return json.dumps({"type": "text", "part": {"text": text}})

        source = "def pages(a,b): return a//b"
        block = "```python\n" + source + "\n```"

        self.assertEqual(evaluate.extract(transcript(block)), source)
        self.assertEqual(evaluate.extract(transcript(source)), source)
        self.assertEqual(evaluate.extract(transcript(block + "\n" + block)), "")

    def test_only_the_final_answer_counts(self) -> None:
        draft = dict(type="text", part=dict(text="draft", messageID="a"))
        tool = dict(type="tool_use")
        final = dict(type="text", part=dict(text="final", messageID="b"))

        for events in ([draft, final], [draft, tool, final]):
            self.assertEqual(evaluate.extract("\n".join(map(json.dumps, events))), "final")

        self.assertEqual(evaluate.extract("\n".join(map(json.dumps, [draft, tool]))), "")

    def test_ambiguous_and_deferred_routes(self) -> None:
        identity = hashlib.sha256(b"one").hexdigest()[:16]
        start = dict(event="start", task="a", session=identity, mode="auto", model="local/model")
        finish = dict(start, event="finish", calls=0, pending=False)
        unrelated = dict(start, session="other", task="b")
        events = [start, unrelated, finish]

        self.assertEqual(evaluate.routing(events, "one")["route"], "local")
        self.assertEqual(evaluate.routing(events, "two")["route"], "unverified")
        self.assertEqual(evaluate.routing(events + [start], "one")["route"], "unverified")

        finish.update(calls=1, pending=True)
        self.assertEqual(evaluate.routing(events, "one")["route"], "unverified")

        events.insert(1, dict(start, event="attempt", agent="astra"))
        self.assertEqual(evaluate.routing(events, "one")["route"], "incomplete")

        finish.update(pending=False)
        events.insert(2, dict(start, event="returned", agent="astra", status="ok"))
        self.assertEqual(evaluate.routing(events, "one")["route"], "assisted")

    def test_offline_and_missing_runtime_never_call_client(self) -> None:
        with patch.object(evaluate, "request") as request, patch.object(evaluate, "score") as check:
            check.return_value = "pass"
            self.assertEqual(evaluate.evaluate("python", "offline")["result"], "control-passed")
            check.side_effect = FileNotFoundError()
            self.assertEqual(evaluate.evaluate("java", "local")["result"], "validator-unavailable")
            request.assert_not_called()

    def test_primary_mismatch_stops_live_request(self) -> None:
        config = dict(
            default_agent="main", model="example/local", agents={"main": {"model": "example/local"}}
        )
        policy = dict(primary=dict(agent="main", providerID="example", id="local"))
        evaluate.check_primary(config, policy)

        config["agents"]["main"]["model"] = "other/model"

        with self.assertRaises(ValueError):
            evaluate.check_primary(config, policy)

    def test_unavailable_endpoint(self) -> None:
        with (
            patch.object(evaluate, "score", return_value="pass"),
            patch.object(
                evaluate, "request", side_effect=subprocess.TimeoutExpired("opencode", 240)
            ),
        ):
            self.assertEqual(evaluate.evaluate("python", "local")["result"], "client-error")

    def test_advice_is_not_correctness(self) -> None:
        with (
            patch.object(evaluate, "request", return_value=("bad", {"route": "assisted"})),
            patch.object(evaluate, "score", side_effect=["pass", "wrong-output"]),
        ):
            result = evaluate.evaluate("integrity", "hybrid")

        self.assertEqual(result["route"], "assisted")
        self.assertEqual(result["result"], "wrong-output")

    def test_real_wrong_solution_when_sandbox_available(self) -> None:
        if evaluate.evaluate("python", "offline")["result"] != "control-passed":
            self.skipTest("Isolated Python unavailable")

        result = evaluate.score(evaluate.CASES["python"], "def pages(n,d): return n//d")

        self.assertEqual(result, "wrong-output")
