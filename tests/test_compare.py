"""Exercise approval, local streaming and evidence handoff with disposable responders."""

import json
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

from lab import compare, selection, stream_probe


class Responder(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = request["model"]
        self.server.calls.append(model)
        self.send_response(200)
        self.end_headers()

        events = [
            {
                "model": model,
                "choices": [{"delta": {"content": "private-answer"}, "finish_reason": "stop"}],
            },
            {"choices": [], "usage": {"prompt_tokens": 13, "completion_tokens": 2}},
        ]
        for event in events:
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


class Compare(unittest.TestCase):
    def setUp(self) -> None:
        self.selection = {
            "simulated": False,
            "synthetic_evidence": False,
            "goals": {"context": 1024, "role": "chat", "concurrency": 1, "priority": "quality"},
            "shortlist": [
                {"id": name, "footprint_mib": 100, "privacy": "local", "api_usd": 0}
                for name in ("a", "b")
            ],
        }
        self.spec = {
            "cases": [{"prompt": "private-case", "expected": "private-answer"}],
            "candidates": [{"id": name, "port": 8080, "model": name} for name in ("a", "b")],
            "max_tokens": 32,
            "repeats": 2,
            "seconds": 30,
        }

    def plan(self) -> dict:
        return compare.prepare(self.selection, self.spec)

    def test_approval_binds_inputs_and_forbids_simulation(self) -> None:
        token = self.plan()["approval"]
        self.spec["cases"][0]["prompt"] = "other"
        with patch.object(compare, "exchange") as send:
            with self.assertRaises(ValueError):
                compare.run(self.plan(), token)

            self.selection["simulated"] = True
            with self.assertRaises(ValueError):
                compare.run(self.plan(), self.plan()["approval"])
            send.assert_not_called()

    def test_limits_and_destinations(self) -> None:
        for key, value in (("seconds", 601), ("repeats", True), ("max_tokens", 513)):
            with patch.dict(self.spec, {key: value}), self.assertRaises(ValueError):
                self.plan()

        for key, value in (
            ("id", "unknown"),
            ("port", "external"),
            ("url", "remote"),
            ("model", "b"),
        ):
            with (
                patch.dict(self.spec["candidates"][0], {key: value}),
                self.assertRaises(ValueError),
            ):
                self.plan()

        self.selection["shortlist"][0]["privacy"] = "external"
        with self.assertRaises(ValueError):
            self.plan()

    def test_partial_failure_blocks_recommendation(self) -> None:
        ok = {
            "correct": True,
            "tokens_per_second": 2,
            "prompt_tokens": 10,
            "ttft_ms": 1,
            "elapsed_ms": 50,
        }
        with patch.object(compare, "exchange", side_effect=[ok, ok, ok, {"error": "timeout"}]):
            report = compare.run(self.plan(), self.plan()["approval"])

        self.assertFalse(report["leaders"])
        self.assertIsNone(report["evidence"])
        self.assertFalse(report["uncertainty"]["complete"])

    def test_failed_endpoints_are_not_retried(self) -> None:
        with patch.object(compare, "exchange", return_value={"error": "transport"}) as send:
            report = compare.run(self.plan(), self.plan()["approval"])

        self.assertEqual(send.call_count, 2)
        self.assertEqual(report["samples"][-1]["error"], "skipped")

    def test_unverified_power_limit_blocks_leadership(self) -> None:
        self.selection["goals"]["max_watts"] = 20
        sample = {
            "correct": True,
            "tokens_per_second": 2,
            "prompt_tokens": 10,
            "ttft_ms": 1,
            "elapsed_ms": 50,
        }
        with patch.object(compare, "exchange", return_value=sample):
            report = compare.run(self.plan(), self.plan()["approval"])

        self.assertEqual(report["leaders"], [])
        self.assertEqual(report["rows"][0]["unmet_limits"], ["max_watts"])

    def test_expired_budget(self) -> None:
        with (
            patch.object(compare.time, "monotonic", side_effect=[0, 31, 32, 33, 34, 35]),
            patch.object(compare, "exchange") as send,
        ):
            report = compare.run(self.plan(), self.plan()["approval"])
            send.assert_not_called()
        self.assertEqual(report["samples"][0]["error"], "budget")

    def test_optional_configuration_records(self) -> None:
        self.spec["configurations"] = {
            "a": {
                "model_revision": "rev-a",
                "engine_build": "build-1",
                "quant": "q4_k_m",
                "kv_cache": "q8",
                "mtp": True,
                "nvme_streaming": False,
            }
        }
        self.assertEqual(self.plan()["configurations"], self.spec["configurations"])

        for bad in ({"unknown_field": "x"}, {"mtp": "yes"}, {}, {"model_revision": " "}):
            with (
                patch.dict(self.spec["configurations"]["a"], bad, clear=True),
                self.assertRaises(ValueError),
            ):
                self.plan()

        self.spec["configurations"]["missing"] = {"quant": "q4_k_m"}
        with self.assertRaises(ValueError):
            self.plan()

        for broken in ([], {}, "records"):
            self.spec["configurations"] = broken
            with self.assertRaises(ValueError):
                self.plan()

    def test_baseline_must_name_a_candidate(self) -> None:
        self.spec["baseline"] = "a"
        self.assertEqual(self.plan()["baseline"], "a")

        self.spec["baseline"] = "missing"
        with self.assertRaises(ValueError):
            self.plan()

        self.spec["baseline"] = 5
        with self.assertRaises(ValueError):
            self.plan()

    def test_optional_fields_bind_approval(self) -> None:
        plain = self.plan()["approval"]

        self.spec["configurations"] = {"a": {"quant": "q4_k_m"}}
        self.assertNotEqual(plain, self.plan()["approval"])

        self.spec.pop("configurations")
        self.spec["baseline"] = "b"
        self.assertNotEqual(plain, self.plan()["approval"])

    def test_unknown_spec_keys_stay_rejected(self) -> None:
        self.spec["extra"] = 1
        with self.assertRaises(ValueError):
            self.plan()

    def test_run_applies_the_baseline_gate(self) -> None:
        self.spec["baseline"] = "a"
        ok = {
            "correct": True,
            "tokens_per_second": 2,
            "prompt_tokens": 10,
            "ttft_ms": 1,
            "elapsed_ms": 50,
        }
        fast_wrong = {
            "correct": False,
            "tokens_per_second": 9,
            "prompt_tokens": 10,
            "ttft_ms": 1,
            "elapsed_ms": 20,
        }
        # One case, two repeats, rotating order (a,b) then (b,a);
        # b answers the case wrong on the second repeat.
        results = [ok, ok, fast_wrong, ok]

        with patch.object(compare, "exchange", side_effect=results):
            report = compare.run(self.plan(), self.plan()["approval"])

        self.assertEqual(report["leaders"], ["a"])
        self.assertEqual(report["uncertainty"]["gated"], ["b"])
        self.assertEqual(list(report["evidence"]["results"]), ["a"])
        self.assertEqual(report["settings"]["baseline"], "a")

        tradeoff = report["tradeoffs"][0]
        self.assertTrue(tradeoff["gated"])
        self.assertEqual(tradeoff["speed"]["vs_baseline"], "better")

    def test_cli_loopback_report_and_no_overwrite(self) -> None:
        server = HTTPServer(("127.0.0.1", 0), Responder)
        server.calls = []
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)

        for item in self.spec["candidates"]:
            item["port"] = server.server_port

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out = root / "result"
            (root / "selection").write_text(json.dumps(self.selection))
            (root / "spec").write_text(json.dumps(self.spec))
            args = ["compare", str(root / "selection"), str(root / "spec")]
            with (
                patch.object(sys, "argv", args),
                patch("sys.stdout", new_callable=StringIO) as preview,
            ):
                compare.main()
                token = json.loads(preview.getvalue())["approval"]
                self.assertFalse(server.calls)

            args.extend(["--approve", token, "--out", str(out)])
            with patch.object(sys, "argv", args), redirect_stderr(StringIO()):
                try:
                    compare.main()
                except SystemExit:
                    report = json.loads((out / "report.json").read_text())
                    self.fail([row.get("error") for row in report["samples"]])

                with self.assertRaises(SystemExit):
                    compare.main()

            self.assertEqual(server.calls, ["a", "b", "b", "a"])
            report = (out / "report.json").read_text()
            self.assertNotIn("private-", report)
            self.assertEqual(json.loads(report)["leaders"], ["a", "b"])
            evidence = json.loads((out / "evidence.json").read_text())
            self.assertEqual(set(selection.evidence(evidence, self.selection["goals"])), {"a", "b"})


class StreamChecks(unittest.TestCase):
    def test_fast_stream_uses_high_resolution_time(self) -> None:
        request = {"model": "a", "expected": "yes", "context": 100, "max_tokens": 8}
        stream = BytesIO(
            b'data: {"model":"a","choices":[{"delta":{"content":"yes"},"finish_reason":"stop"}]}\n'
            b'data: {"usage":{"prompt_tokens":6,"completion_tokens":1}}\n'
            b"data: [DONE]\n"
        )
        with (
            patch.object(stream_probe.time, "monotonic", return_value=1),
            patch.object(stream_probe.time, "perf_counter", side_effect=[1.001, 1.002]),
        ):
            sample = stream_probe.read_stream(stream, request, 1)
        self.assertAlmostEqual(sample["ttft_ms"], 1)
        self.assertAlmostEqual(sample["tokens_per_second"], 500)

    def test_wrong_model_and_truncated_stream(self) -> None:
        request = {"model": "expected"}
        mismatch = BytesIO(b'data: {"model":"other"}\n')
        self.assertEqual(
            stream_probe.read_stream(mismatch, request, 0), {"error": "model_mismatch"}
        )

        truncated = BytesIO(b'data: {"model":"expected","choices":[]}\n')
        self.assertEqual(
            stream_probe.read_stream(truncated, request, 0), {"error": "incomplete_stream"}
        )

    def test_missing_usage_and_exceeded_limits(self) -> None:
        request = {"expected": "answer", "context": 100, "max_tokens": 10}
        for usage, reason in [
            ({}, "missing_usage"),
            ({"prompt_tokens": 101, "completion_tokens": 3}, "token_limit"),
            ({"prompt_tokens": 1, "completion_tokens": 11}, "token_limit"),
        ]:
            self.assertEqual(
                stream_probe.measure(request, usage, 0, 1, "answer"), {"error": reason}
            )

    def test_child_timeout_becomes_a_sanitized_failure(self) -> None:
        with patch.object(
            compare.subprocess, "run", side_effect=compare.subprocess.TimeoutExpired("probe", 1)
        ) as child:
            self.assertEqual(compare.exchange({}, 1), {"error": "timeout"})
            self.assertEqual(child.call_args.kwargs["timeout"], 1)
