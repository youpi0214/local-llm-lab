import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
sys.path.insert(0, str(ROOT / "scripts"))
import replay
import setup


class ProjectTests(unittest.TestCase):
    def test_config(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(setup, "DATA", Path(tmp)),
        ):
            here = Path(tmp)
            model = here / setup.ASSETS["model"]["file"]
            setup.configure(model)
            key = (here / "api.key").read_text()
            setup.configure(model)
            self.assertEqual(key, (here / "api.key").read_text())
            self.assertGreaterEqual(len(key), 40)
            config = json.loads((here / "config.json").read_text())
            self.assertEqual(config["models"][0]["model"], str(model))
            self.assertEqual(config["server"], {"host": "127.0.0.1", "port": 18730})
            setup.webui("https://tower.example.invalid:8443")
            self.assertIn("OPENAI_API_KEY=" + key, (here / "private.env").read_text())
            self.assertNotIn(key, (here / "settings.env").read_text())
            with self.assertRaises(SystemExit):
                setup.webui("http://outside.example.invalid")

    def test_download_integrity(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(setup, "DATA", Path(tmp)),
        ):
            path = Path(tmp) / "test"
            path.write_bytes(b"content")
            asset = {"file": "test", "sha256": hashlib.sha256(b"content").hexdigest()}
            self.assertEqual(setup.fetch(asset), path)
            path.write_bytes(b"corrupt")
            with self.assertRaises(SystemExit):
                setup.fetch(asset)

    def test_synthetic_cases(self):
        for i in range(3):
            body = replay.payload(i)
            self.assertEqual(body["model"], "qwen4")
            self.assertGreater(len(body["messages"][1]["content"]), 250000)
            answer = json.dumps(replay.fixtures.task(i)[1])

            def event(delta):
                return (
                    b"data: "
                    + json.dumps(
                        {"choices": [{"delta": delta, "finish_reason": "tool_calls"}]}
                    ).encode()
                )

            stream = [
                event({"reasoning_content": "ok"}),
                event(
                    {
                        "tool_calls": [
                            {"function": {"name": "submit_patch", "arguments": answer}}
                        ]
                    }
                ),
                b"data: "
                + json.dumps(
                    {
                        "usage": {
                            "prompt_tokens": 232000 if i else 128000,
                            "prompt_tokens_details": {"cached_tokens": 0},
                            "completion_tokens": 100,
                        }
                    }
                ).encode(),
                b"data: [DONE]",
            ]
            with patch("replay.time.monotonic", side_effect=[1, 2, 3, 4]):
                result = replay.score(i, stream, 0)
            self.assertTrue(result["passed"])
            self.assertEqual(result["decode_tps"], 99)
            self.assertFalse(replay.score(i, stream[:-1], 0)["passed"])
            self.assertFalse(replay.score(i, stream[1:], 0)["passed"])

    def test_archive(self):
        archive = ROOT / "archive/reference-experiment"
        runs = json.loads((archive / "benchmark-results.json").read_text())
        versions = json.loads((archive / "versions.json").read_text())
        self.assertEqual(set(versions), {"Basalt", "SmallTide", "Strata"})
        self.assertEqual(len(runs), 17)
        self.assertEqual({r["engine"] for r in runs}, {"Basalt", "SmallTide", "Strata"})
        for r in runs:
            self.assertEqual(r["passed"], all(r["tests"].values()))
            self.assertFalse(
                {"snapshot", "log", "environment", "hardware", "messages"} & r.keys()
            )
        for p in (ROOT / "configs").glob("*.json"):
            json.loads(p.read_text())
