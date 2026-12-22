"""Verify that private sources can replace or extend all shipped choices."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import choose

ROOT = Path(__file__).resolve().parents[1]


class OpenSelection(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.host = Path(temp.name) / "machine.json"
        self.extension = self.host.with_name("options.json")

        data = json.loads((ROOT / "examples/hardware/cpu-only.json").read_text())
        data["tools"] = ["new-engine", "ollama"]
        self.host.write_text(json.dumps(data))
        self.model = {
            "id": "custom/demo",
            "engine": "new-engine",
            "model": "demo",
            "quantization": "custom",
            "source": "synthetic fixture",
            "license": "fixture",
            "roles": ["coding"],
            "backends": ["new-device"],
            "status": "experimental",
            "memory_pool": "system",
            "base_mib": 512,
            "kv_kib": 32,
            "context": 32768,
            "concurrency": 1,
            "privacy": "local",
            "api_usd": 0,
            "review": ["Verify locally"],
            "requirements": {"os": ["Linux"], "arch": ["x86_64"], "ram_mib": 4096},
        }

    def report(self, *extra: str) -> dict:
        self.extension.write_text(json.dumps({"schema": 1, "models": [self.model]}))
        args = choose.build_parser().parse_args(
            ["--simulate", str(self.host), "--command", "new-engine", *extra]
        )
        with patch.object(choose, "discover", side_effect=AssertionError):
            return choose.report(args)

    def test_inventory_without_any_catalog(self) -> None:
        response = self.report("--no-bundled", "--command", "missing-engine")
        self.assertEqual(response["unprofiled_engines"], ["new-engine", "ollama"])
        self.assertEqual(response["shortlist"], [])

    def test_local_unknown_engine_and_backend_work_alone(self) -> None:
        response = self.report(
            "--local-profiles",
            str(self.extension),
            "--no-bundled",
            "--installed-only",
            "--backend",
            "new-device",
        )
        self.assertEqual(response["leaders"], ["custom/demo/new-device"])
        self.assertEqual(response["unprofiled_engines"], ["ollama"])
        self.assertEqual(response["shortlist"][0]["origin"], "local")

    def test_research_extends_bundled_without_overwriting(self) -> None:
        result = self.report("--research", str(self.extension))
        self.assertEqual(result["profile_sources"], ["bundled", "research"])
        self.assertGreater(len(result["shortlist"]), 1)
        self.assertEqual(
            self.report("--research", str(self.extension), "--engine", "new-engine")["leaders"],
            ["custom/demo/new-device"],
        )
        with self.assertRaises(ValueError):
            self.report("--research", str(self.extension), "--local-profiles", str(self.extension))

    def test_custom_profiles_still_need_compatibility(self) -> None:
        self.model["requirements"]["ram_mib"] = 999999
        flags = ("--research", str(self.extension), "--no-bundled")
        self.assertFalse(self.report(*flags)["shortlist"])
        self.model["memory_pool"] = "dedicated"
        with self.assertRaises(ValueError):
            self.report(*flags)
        self.model["requirements"]["gpu_vendor"] = "AMD"
        self.assertFalse(self.report(*flags)["shortlist"])

    def test_requested_engine_is_never_assumed_installed(self) -> None:
        self.model["engine"] = "missing-engine"
        report = self.report(
            "--installed-only", "--command", "missing-engine", "--research", str(self.extension)
        )
        self.assertFalse(report["shortlist"])
        self.assertTrue(any("engine_installation" in row["unknown"] for row in report["excluded"]))

    def test_simulation_cannot_enumerate_host_files(self) -> None:
        with self.assertRaises(ValueError):
            self.report("--model-dir", str(self.host.parent))
        with self.assertRaises(ValueError):
            self.report("--command", "../outside")
