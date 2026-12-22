"""Exercise executable bindings through public commands without provider traffic."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab import evaluate
from lab.__main__ import main
from lab.adapters import Basalt, OpenCode, Qwen4, builtin_registry
from lab.planner import catalog

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

import quick
from make_plan import mode_plan


class AdapterPaths(unittest.TestCase):
    def test_inventory_is_offline_and_exposes_unbound_profiles(self) -> None:
        profile = catalog()[0]
        other = dict(profile, id="example/demo", engine="other")
        inventory = io.StringIO()

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "catalog.json"
            path.write_text(json.dumps({"schema": 1, "models": [profile, other]}))

            with (
                patch.object(sys, "argv", ["lab", "adapters", "--catalog", str(path)]),
                patch.object(Basalt, "key_path") as key,
                patch.object(OpenCode, "run") as run,
                redirect_stdout(inventory),
            ):
                main()

        key.assert_not_called()
        run.assert_not_called()
        data = json.loads(inventory.getvalue())
        self.assertEqual(data["clients"], ["opencode"])
        self.assertEqual(data["api_version"], 1)
        self.assertEqual([entry["executable"] for entry in data["profiles"]], [True, False])

    def test_quick_scores_the_reply_after_alias_validation(self) -> None:
        call = {"function": {"name": "submit_patch", "arguments": '{"choice":"B"}'}}
        message = {"tool_calls": [call]}
        reply = {"model": "qwen4", "choices": [{"message": message}]}
        registry = builtin_registry()

        with patch.object(Basalt, "complete", return_value=reply) as send:
            report = quick.probe(catalog()[0], registry)
            self.assertTrue(report["passed"])
            self.assertEqual(send.call_args.args[0]["model"], "qwen4")

            reply["model"] = "unrequested"
            with self.assertRaises(ValueError):
                quick.probe(catalog()[0], registry)

        self.assertNotIn("choices", report)

    def test_wrong_payload_alias_never_reaches_engine(self) -> None:
        with (
            patch.object(Qwen4, "prepare", return_value={"model": "different"}),
            patch.object(Basalt, "complete") as send,
            self.assertRaises(ValueError),
        ):
            quick.probe(catalog()[0], builtin_registry())

        send.assert_not_called()

    def test_campaign_tracks_adapter_changes(self) -> None:
        files = mode_plan("quick")["jobs"][0]["files"]
        self.assertTrue({"configs/catalog.json", "lab/adapters.py", "lab/planner.py"} <= set(files))

    def test_local_evaluation_keeps_marker_and_session(self) -> None:
        config = {
            "default_agent": "main",
            "model": "test/local",
            "agents": {"main": {"model": "test/local"}},
        }
        policy = {"primary": {"agent": "main", "providerID": "test", "id": "local"}}

        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            log = home / ".local/state/oc-hybrid/events.jsonl"
            log.parent.mkdir(parents=True)
            log.write_text("older records are ignored\n")

            def respond(prompt: str, folder: Path) -> str:
                self.assertTrue(prompt.startswith("[local] "))
                self.assertTrue((folder / ".opencode-local-only").is_file())
                return json.dumps(
                    {"type": "text", "sessionID": "test-session", "part": {"text": "answer"}}
                )

            with (
                patch.object(Path, "home", return_value=home),
                patch.object(evaluate, "checked_json", side_effect=[config, policy]),
                patch.object(OpenCode, "run", side_effect=respond),
                patch.object(evaluate, "routing", return_value={"route": "local"}) as route,
            ):
                answer, trace = evaluate.request(evaluate.CASES["python"], False)

        route.assert_called_once_with([], "test-session")
        self.assertEqual((answer, trace), ("answer", {"route": "local"}))
