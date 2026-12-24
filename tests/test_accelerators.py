"""Offline coverage for accelerator evidence and compatibility screening.

Every case is synthetic. The loaders read only example and config files from
this checkout; screening is a pure decision step and never probes a host.
"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from lab import accelerators, choose

ROOT = Path(__file__).resolve().parents[1]
INVENTORIES = ROOT / "examples/inventory"
CATALOG = ROOT / "configs/compatibility.json"


def _entry(entry_id: str, engine: str, **constraints: object) -> dict:
    """A minimal well-formed entry for pure screening tests."""

    return {
        "id": entry_id,
        "engine": engine,
        "label": None,
        "source": "https://example.invalid/project",
        "revision": "unpinned",
        "verified": "2026-12-23",
        "maintenance": "unknown",
        "evidence": "upstream_claim",
        "constraints": constraints,
        "quantizations": [],
        "formats": [],
        "notes": [],
    }


def _host(**overrides: object) -> dict:
    host = {
        "os": "Linux",
        "arch": "x86_64",
        "avx2": True,
        "ram_mib": 32768,
        "free_disk_mib": 131072,
        "gpus": [],
    }
    host.update(overrides)
    return host


def _device(**overrides: object) -> dict:
    device = {
        "vendor": "NVIDIA",
        "name": "Synthetic GPU",
        "architecture": "Ada",
        "family": "RTX 40",
        "compute_cap": "8.9",
        "vram_mib": 24576,
        "driver": "580.65",
        "backend": "cuda",
        "backend_version": "13.0",
        "unified_memory": None,
    }
    device.update(overrides)
    return device


class InventoryLoader(unittest.TestCase):
    def write(self, data: object) -> Path:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "inventory.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_shipped_examples_load(self) -> None:
        for path in sorted(INVENTORIES.glob("*.json")):
            with self.subTest(fixture=path.name):
                host = accelerators.load_inventory(path)
                self.assertNotIn("tools", host)
                self.assertTrue(host["gpus"])

    def test_bundled_compatibility_catalog_loads(self) -> None:
        entries = accelerators.load_catalog(CATALOG)
        self.assertEqual(
            [entry["id"] for entry in entries],
            [
                "basalt-ada",
                "basalt-ampere",
                "caldera-rdna4",
                "llama-cpp-turing-cuda",
                "llama-cpp-sycl-arc",
                "llama-cpp-vulkan-amd",
                "mlx-lm-apple-silicon",
                "ik-llama-cpp",
                "basalt-blackwell",
                "caldera-rdna2",
                "caldera-rdna3",
                "caldera-rdna35",
                "llama-cpp-cpu",
                "llama-cpp-metal",
                "llama-cpp-cuda",
            ],
        )
        self.assertTrue(all(entry["evidence"] == "upstream_claim" for entry in entries))

    def test_unknown_top_level_field_is_rejected(self) -> None:
        base = json.loads((INVENTORIES / "rtx-4090.json").read_text())
        base["hostname"] = "secret"

        with self.assertRaises(ValueError):
            accelerators.load_inventory(self.write(base))

    def test_unknown_device_field_is_rejected(self) -> None:
        base = json.loads((INVENTORIES / "rtx-4090.json").read_text())
        base["gpus"][0]["serial"] = "secret"

        with self.assertRaises(ValueError):
            accelerators.load_inventory(self.write(base))

    def test_invalid_schema_values_are_rejected(self) -> None:
        for schema in (True, 1.0, "1", None, 2):
            base = json.loads((INVENTORIES / "rtx-4090.json").read_text())
            base["schema"] = schema

            with self.subTest(schema=schema), self.assertRaises(ValueError):
                accelerators.load_inventory(self.write(base))

    def test_invalid_labels_and_capacities_are_rejected(self) -> None:
        for change in (
            {"os": "Plan9"},
            {"avx2": "yes"},
            {"ram_mib": -1},
            {"gpus": [{"vendor": "NVIDIA", "vram_mib": True}]},
            {"gpus": [{"vendor": "NVIDIA", "unified_memory": "yes"}]},
            {"gpus": [{"vendor": "NVIDIA", "compute_cap": "eight"}]},
            {"gpus": [{"vendor": 7}]},
            {"gpus": list(range(17))},
        ):
            base = json.loads((INVENTORIES / "rtx-4090.json").read_text()) | change

            with self.subTest(change=change), self.assertRaises(ValueError):
                accelerators.load_inventory(self.write(base))

    def test_nulls_stay_unknown(self) -> None:
        host = accelerators.load_inventory(INVENTORIES / "unknown-gpu.json")
        device = host["gpus"][0]

        self.assertIsNone(device["name"])
        self.assertIsNone(device["driver"])
        self.assertIsNone(device["backend"])


class CatalogLoader(unittest.TestCase):
    def write(self, data: object) -> Path:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "compatibility.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_invalid_catalogs_are_rejected(self) -> None:
        good = json.loads(CATALOG.read_text())
        broken = [
            good | {"schema": True},
            good | {"schema": 2},
            good | {"entries": []},
            good | {"entries": {}},
            good | {"entries": good["entries"] * 2},
            good | {"entries": [good["entries"][0] | {"source": "github.com/x"}]},
            good | {"entries": [good["entries"][0] | {"verified": "23-12-2026"}]},
            good | {"entries": [good["entries"][0] | {"maintenance": "alive"}]},
            good | {"entries": [good["entries"][0] | {"evidence": "rumor"}]},
            good | {"entries": [good["entries"][0] | {"constraints": {}}]},
            good | {"entries": [good["entries"][0] | {"constraints": {"disk": 1}}]},
            good | {"entries": [good["entries"][0] | {"constraints": {"os": []}}]},
            good | {"entries": [good["entries"][0] | {"quantizations": "STQ"}]},
            good | {"entries": [good["entries"][0] | {"engine": ""}]},
        ]

        for index, data in enumerate(broken):
            with self.subTest(case=index), self.assertRaises(ValueError):
                accelerators.load_catalog(self.write(data))

    def test_optional_fields_default_to_empty(self) -> None:
        entry = _entry("demo", "demo", gpu_vendor="AMD")
        del entry["quantizations"]
        del entry["formats"]
        del entry["notes"]

        loaded = accelerators.load_catalog(self.write({"schema": 1, "entries": [entry]}))[0]

        self.assertEqual(loaded["quantizations"], [])
        self.assertEqual(loaded["formats"], [])
        self.assertEqual(loaded["notes"], [])


class Screening(unittest.TestCase):
    def setUp(self) -> None:
        self.entries = accelerators.load_catalog(CATALOG)

    def screen(self, fixture: str, entry_id: str) -> dict:
        host = accelerators.load_inventory(INVENTORIES / fixture)
        entry = next(item for item in self.entries if item["id"] == entry_id)
        return accelerators.screen_entry(entry, host)

    def test_rtx_4090_matches_the_specialized_ada_build(self) -> None:
        result = self.screen("rtx-4090.json", "basalt-ada")

        self.assertEqual(result["status"], "compatible")
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(result["unknown"], [])
        self.assertEqual(result["evidence"], "upstream_claim")

    def test_rx_9070_xt_matches_the_amd_fork_and_rejects_nvidia(self) -> None:
        host = accelerators.load_inventory(INVENTORIES / "rx-9070-xt.json")
        screened = accelerators.screen_host(host, self.entries)["entries"]
        results = {item["id"]: item for item in screened}

        self.assertEqual(results["caldera-rdna4"]["status"], "compatible")
        self.assertIn("gpu_vendor", results["basalt-ada"]["conflicts"])
        self.assertIn("gpu_vendor", results["basalt-ampere"]["conflicts"])

    def test_unsupported_generation_is_incompatible_with_reasons(self) -> None:
        result = self.screen("unsupported-gpu.json", "basalt-ada")

        self.assertEqual(result["status"], "incompatible")
        self.assertIn("gpu_architecture", result["conflicts"])
        self.assertIn("compute_cap", result["conflicts"])
        self.assertIn("driver_min", result["conflicts"])
        self.assertIn("backend_min", result["conflicts"])

    def test_missing_evidence_never_becomes_compatible(self) -> None:
        result = self.screen("unknown-gpu.json", "basalt-ada")

        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["conflicts"], [])

        for field in ("gpu_architecture", "compute_cap", "driver_min", "backend"):
            self.assertIn(field, result["unknown"])

    def test_screening_uses_the_selected_device_only(self) -> None:
        # GPU 0 is RDNA 3 and GPU 1 is RDNA 4: the verdict must follow the
        # selected device and never fall through to the other one.
        host = accelerators.load_inventory(INVENTORIES / "multi-gpu.json")
        rdna4 = _entry("demo/rdna4", "demo", gpu_vendor="AMD", gpu_architecture=["RDNA 4"])

        first = accelerators.screen_host(host, [*self.entries, rdna4])
        second = accelerators.screen_host(host, [*self.entries, rdna4], device_index=1)
        first_results = {item["id"]: item for item in first["entries"]}
        second_results = {item["id"]: item for item in second["entries"]}

        self.assertEqual(first["selected_device_index"], 0)
        self.assertEqual(second["selected_device_index"], 1)
        self.assertEqual([item["index"] for item in second["other_devices"]], [0])

        # GPU 0 is RX 7000 (RDNA 3) and GPU 1 is RX 9000 (RDNA 4): the
        # expanded caldera entry covers both generations.
        self.assertEqual(first_results["caldera-rdna3"]["status"], "compatible")
        self.assertEqual(second_results["caldera-rdna4"]["status"], "compatible")

        # The narrow RDNA 4 entry follows the selection, not the whole host.
        self.assertEqual(first_results["demo/rdna4"]["status"], "incompatible")
        self.assertIn("gpu_architecture", first_results["demo/rdna4"]["conflicts"])
        self.assertEqual(second_results["demo/rdna4"]["status"], "compatible")

        self.assertEqual(first["by_engine"]["basalt-ada"], "incompatible")

    def test_device_index_bounds_are_errors(self) -> None:
        single = accelerators.load_inventory(INVENTORIES / "rtx-4090.json")
        cpu_only = _host()

        for bad in (1, -1):
            with self.subTest(index=bad), self.assertRaises(ValueError):
                accelerators.screen_host(single, self.entries, device_index=bad)

        with self.assertRaises(ValueError):
            accelerators.screen_host(cpu_only, self.entries, device_index=1)

        # The default index works on a host without devices.
        accelerators.screen_host(cpu_only, self.entries)

    def test_compatible_families_and_backend_isolation(self) -> None:
        for arch, family in (("RDNA 2", "RX 6000"), ("RDNA 3", "780M"), ("RDNA 3.5", "8060S")):
            gpu = _device(vendor="AMD", architecture=arch, family=family, backend="rocm")
            screened = accelerators.screen_host(_host(gpus=[gpu]), self.entries)
            self.assertEqual(screened["by_backend"]["caldera"]["rocm"], "compatible")

        gpu = _device(architecture="Blackwell", compute_cap="12.0")
        screened = accelerators.screen_host(_host(gpus=[gpu]), self.entries)
        self.assertEqual(screened["by_backend"]["basalt"]["cuda"], "compatible")

    def test_cpu_only_host_never_claims_a_gpu_build(self) -> None:
        results = {
            item["id"]: item for item in accelerators.screen_host(_host(), self.entries)["entries"]
        }
        gpu_ids = (
            "basalt-ada",
            "basalt-ampere",
            "caldera-rdna4",
            "llama-cpp-turing-cuda",
            "llama-cpp-sycl-arc",
            "llama-cpp-vulkan-amd",
        )

        for entry_id in gpu_ids:
            with self.subTest(entry=entry_id):
                self.assertNotEqual(results[entry_id]["status"], "compatible")
                self.assertTrue(results[entry_id]["unknown"])

        # The CPU build is judged on host fields alone and matches here.
        self.assertEqual(results["ik-llama-cpp"]["status"], "compatible")
        self.assertEqual(results["ik-llama-cpp"]["unknown"], [])
        self.assertEqual(results["ik-llama-cpp"]["conflicts"], [])

    def test_cpu_build_conflicts_without_avx2(self) -> None:
        entry = next(item for item in self.entries if item["id"] == "ik-llama-cpp")

        result = accelerators.screen_entry(entry, _host(avx2=False))

        self.assertEqual(result["status"], "incompatible")
        self.assertEqual(result["conflicts"], ["avx2"])

    def test_cpu_build_claims_no_device_evidence(self) -> None:
        host = _host(gpus=[_device()])
        entry = next(item for item in self.entries if item["id"] == "ik-llama-cpp")

        result = accelerators.screen_entry(entry, host)

        self.assertEqual(result["status"], "compatible")
        for field in ("gpu_vendor", "gpu_architecture", "compute_cap", "backend"):
            self.assertNotIn(field, result["unknown"] + result["conflicts"])
        self.assertNotIn("Synthetic GPU", json.dumps(result))

    def test_unified_memory_is_evidence_and_never_extra_ram(self) -> None:
        shared = _host(
            gpus=[_device(vendor="AMD", vram_mib=8192, unified_memory=True)],
            ram_mib=32768,
        )
        claims_shared = _entry("demo/unified", "demo", gpu_vendor="AMD", unified_memory=True)
        claims_dedicated = _entry("demo/dedicated", "demo", gpu_vendor="AMD", unified_memory=False)
        oversized = _entry("demo/oversized", "demo", gpu_vendor="AMD", vram_mib=16384)

        self.assertEqual(accelerators.screen_entry(claims_shared, shared)["status"], "compatible")
        self.assertIn(
            "unified_memory", accelerators.screen_entry(claims_dedicated, shared)["conflicts"]
        )

        # An unconfirmed pool stays unknown, never a match.
        unconfirmed = _host(gpus=[_device(vendor="AMD", unified_memory=None)])
        unknown = accelerators.screen_entry(claims_shared, unconfirmed)
        self.assertEqual(unknown["status"], "unknown")
        self.assertIn("unified_memory", unknown["unknown"])

        # The 8 GiB shared pool is not added to 32 GiB of RAM.
        result = accelerators.screen_entry(oversized, shared)
        self.assertEqual(result["status"], "incompatible")
        self.assertIn("vram_mib", result["conflicts"])

    def test_ampere_and_turing_builds_track_their_generation(self) -> None:
        ampere = accelerators.load_inventory(INVENTORIES / "unsupported-gpu.json")
        turing = _host(
            gpus=[
                _device(
                    architecture="Turing",
                    family="RTX 20",
                    compute_cap="7.5",
                    driver="570.86",
                    backend_version="12.6",
                )
            ]
        )

        ampere_results = {
            item["id"]: item for item in accelerators.screen_host(ampere, self.entries)["entries"]
        }
        turing_results = {
            item["id"]: item for item in accelerators.screen_host(turing, self.entries)["entries"]
        }

        self.assertEqual(ampere_results["basalt-ampere"]["status"], "compatible")
        self.assertIn("gpu_architecture", ampere_results["basalt-ada"]["conflicts"])
        self.assertIn("compute_cap", ampere_results["llama-cpp-turing-cuda"]["conflicts"])

        self.assertEqual(turing_results["llama-cpp-turing-cuda"]["status"], "compatible")
        self.assertIn("gpu_architecture", turing_results["basalt-ampere"]["conflicts"])

    def test_arc_and_amd_vulkan_backends_stay_separate(self) -> None:
        arc = _host(
            gpus=[
                _device(
                    vendor="Intel",
                    architecture="Arc",
                    family=None,
                    compute_cap=None,
                    backend="sycl",
                )
            ]
        )
        vulkan = _host(
            gpus=[
                _device(
                    vendor="AMD",
                    architecture="RDNA 2",
                    family="RX 6000",
                    compute_cap=None,
                    backend="vulkan",
                )
            ]
        )

        arc_results = {
            item["id"]: item for item in accelerators.screen_host(arc, self.entries)["entries"]
        }
        vulkan_results = {
            item["id"]: item for item in accelerators.screen_host(vulkan, self.entries)["entries"]
        }

        self.assertEqual(arc_results["llama-cpp-sycl-arc"]["status"], "compatible")
        self.assertIn("gpu_vendor", arc_results["llama-cpp-vulkan-amd"]["conflicts"])

        self.assertEqual(vulkan_results["llama-cpp-vulkan-amd"]["status"], "compatible")
        self.assertIn("gpu_vendor", vulkan_results["llama-cpp-sycl-arc"]["conflicts"])
        # RDNA2 through ROCm is the caldera path, not the Vulkan entry.
        self.assertIn("backend", vulkan_results["caldera-rdna4"]["conflicts"])

    def test_apple_silicon_entry_requires_darwin_arm64(self) -> None:
        apple = _host(os="Darwin", arch="arm64", avx2=None)

        apple_results = {
            item["id"]: item for item in accelerators.screen_host(apple, self.entries)["entries"]
        }
        desktop_results = {
            item["id"]: item for item in accelerators.screen_host(_host(), self.entries)["entries"]
        }

        self.assertEqual(apple_results["mlx-lm-apple-silicon"]["status"], "compatible")
        self.assertEqual(apple_results["ik-llama-cpp"]["status"], "incompatible")
        self.assertIn("arch", desktop_results["mlx-lm-apple-silicon"]["conflicts"])

    def test_memory_is_never_summed_across_devices(self) -> None:
        host = _host(
            gpus=[_device(vram_mib=12288), _device(vram_mib=12288)],
        )
        entry = _entry("demo/vram", "demo", gpu_vendor="NVIDIA", vram_mib=20480)

        result = accelerators.screen_entry(entry, host)

        self.assertEqual(result["status"], "incompatible")
        self.assertIn("vram_mib", result["conflicts"])

    def test_driver_and_backend_versions_compare_numerically(self) -> None:
        host = _host(gpus=[_device(driver="579.9", backend_version="12.8")])
        entry = _entry("demo/versions", "demo", driver_min="580", backend_min="13.0")

        result = accelerators.screen_entry(entry, host)

        self.assertIn("driver_min", result["conflicts"])
        self.assertIn("backend_min", result["conflicts"])

    def test_backend_without_version_stays_unknown(self) -> None:
        host = _host(gpus=[_device(backend_version=None)])
        entry = _entry("demo/backend", "demo", backend="cuda", backend_min="13.0")

        result = accelerators.screen_entry(entry, host)

        self.assertEqual(result["status"], "unknown")
        self.assertIn("backend_min", result["unknown"])

    def test_specialized_entries_are_evaluated_first(self) -> None:
        host = _host(gpus=[_device()])
        generic = _entry("aaa-generic", "demo", gpu_vendor="NVIDIA")
        specialized = _entry("zzz-specialized", "demo", gpu_vendor="NVIDIA", compute_cap=["8.9"])

        results = accelerators.screen_host(host, [generic, specialized])["entries"]

        self.assertEqual([item["id"] for item in results], ["zzz-specialized", "aaa-generic"])

    def test_by_engine_keeps_the_best_verdict(self) -> None:
        host = _host(gpus=[_device()])
        entries = [
            _entry("demo/incompatible", "demo", gpu_vendor="AMD"),
            _entry("demo/compatible", "demo", gpu_vendor="NVIDIA"),
        ]

        screened = accelerators.screen_host(host, entries)

        self.assertEqual(screened["by_engine"]["demo"], "compatible")

    def test_result_names_no_device_values(self) -> None:
        host = accelerators.load_inventory(INVENTORIES / "rtx-4090.json")
        blob = json.dumps(accelerators.screen_host(host, self.entries))

        self.assertNotIn("RTX 4090", blob)
        self.assertNotIn("580.65", blob)


class ChooseIntegration(unittest.TestCase):
    def report(self, *flags: str) -> dict:
        args = choose.build_parser().parse_args(list(flags))
        with patch.object(choose, "discover", side_effect=AssertionError):
            return choose.report(args)

    def test_inventory_source_is_reported_without_host_values(self) -> None:
        result = self.report(
            "--inventory",
            str(INVENTORIES / "rtx-4090.json"),
            "--compatibility",
            str(CATALOG),
            "--no-bundled",
        )

        self.assertTrue(result["manual_inventory"])
        self.assertFalse(result["simulated"])
        self.assertEqual(result["compatibility"]["by_engine"]["basalt-ada"], "compatible")

        blob = json.dumps(result)
        self.assertNotIn("RTX 4090", blob)
        self.assertNotIn("580.65", blob)

    def test_incompatible_engine_is_an_explicit_exclusion(self) -> None:
        result = self.report(
            "--inventory",
            str(INVENTORIES / "unsupported-gpu.json"),
            "--compatibility",
            str(CATALOG),
            "--no-bundled",
        )
        entries = {item["id"]: item for item in result["compatibility"]["entries"]}

        self.assertEqual(entries["basalt-ada"]["status"], "incompatible")
        self.assertEqual(entries["caldera-rdna4"]["status"], "incompatible")
        # The same Ampere card is the declared scope of the Ampere fork.
        self.assertEqual(entries["basalt-ampere"]["status"], "compatible")

    def test_device_index_override_selects_another_gpu(self) -> None:
        catalog = {
            "schema": 1,
            "entries": [
                {
                    "id": "rdna4-only",
                    "engine": "caldera",
                    "source": "https://example.invalid/project",
                    "revision": "unpinned",
                    "verified": "2026-12-23",
                    "maintenance": "unknown",
                    "evidence": "upstream_claim",
                    "constraints": {"gpu_vendor": "AMD", "gpu_architecture": ["RDNA 4"]},
                }
            ],
        }
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "compatibility.json"
        path.write_text(json.dumps(catalog), encoding="utf-8")
        flags = (
            "--inventory",
            str(INVENTORIES / "multi-gpu.json"),
            "--compatibility",
            str(path),
            "--no-bundled",
        )

        first = self.report(*flags)
        second = self.report(*flags, "--device-index", "1")

        self.assertEqual(first["compatibility"]["entries"][0]["status"], "incompatible")
        self.assertEqual(second["compatibility"]["entries"][0]["status"], "compatible")
        self.assertEqual(second["compatibility"]["selected_device_index"], 1)
        self.assertNotIn("device_index", second["goals"])

    def test_device_index_needs_a_catalog_and_a_recorded_device(self) -> None:
        with self.assertRaises(ValueError):
            self.report("--inventory", str(INVENTORIES / "multi-gpu.json"), "--device-index", "1")

        with self.assertRaises(ValueError):
            self.report(
                "--inventory",
                str(INVENTORIES / "rtx-4090.json"),
                "--compatibility",
                str(CATALOG),
                "--device-index",
                "1",
                "--no-bundled",
            )

        with self.assertRaises(ValueError):
            self.report(
                "--inventory",
                str(INVENTORIES / "rtx-4090.json"),
                "--compatibility",
                str(CATALOG),
                "--device-index",
                "-1",
                "--no-bundled",
            )

    def test_profiles_need_compatibility_evidence_when_screening(self) -> None:
        profile = {
            "id": "acme/basalt-cuda",
            "engine": "basalt-ada",
            "model": "demo",
            "quantization": "demo",
            "source": "synthetic fixture",
            "license": "fixture",
            "roles": ["coding"],
            "backends": ["cuda"],
            "status": "experimental",
            "base_mib": 512,
            "kv_kib": 32,
            "context": 32768,
            "concurrency": 1,
            "privacy": "local",
            "api_usd": 0,
            "review": ["Verify locally"],
            "requirements": {"free_disk_mib": 1024, "vram_mib": 2048},
        }
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "profiles.json"
        path.write_text(json.dumps({"schema": 1, "models": [profile]}), encoding="utf-8")
        flags = ("--local-profiles", str(path), "--no-bundled")
        screening = ("--compatibility", str(CATALOG))

        supported = self.report(
            "--inventory", str(INVENTORIES / "rtx-4090.json"), *screening, *flags
        )
        self.assertEqual(supported["leaders"], ["acme/basalt-cuda/cuda"])

        mixed = json.loads((INVENTORIES / "rtx-4090.json").read_text())
        mixed["gpus"].append(dict(mixed["gpus"][0], vram_mib=256))
        inventory = Path(temp.name) / "mixed.json"
        inventory.write_text(json.dumps(mixed))
        selected = ("--inventory", str(inventory), "--device-index", "1", *screening, *flags)
        self.assertFalse(self.report(*selected)["leaders"])

        mixed["ram_mib"] = 8192
        mixed["gpus"][1].update(vram_mib=4096, unified_memory=True)
        inventory.write_text(json.dumps(mixed))
        self.assertFalse(self.report(*selected)["leaders"])

        unknown_host = self.report(
            "--inventory", str(INVENTORIES / "unknown-gpu.json"), *screening, *flags
        )
        self.assertEqual(unknown_host["shortlist"], [])
        self.assertTrue(any("compatibility" in row["unknown"] for row in unknown_host["excluded"]))

        excluded = self.report(
            "--inventory", str(INVENTORIES / "unsupported-gpu.json"), *screening, *flags
        )
        self.assertTrue(any("compatibility" in row["conflicts"] for row in excluded["excluded"]))

    def test_low_memory_keeps_cpu_fallback_without_screening(self) -> None:
        result = self.report("--inventory", str(INVENTORIES / "low-memory.json"))
        backends = {row["backend"] for row in result["shortlist"]}

        # The 8 GiB Ada card cannot carry the hybrid reference profile, but
        # CPU options stay available as the fallback.
        self.assertIn("cpu", backends)
        self.assertNotIn("hybrid", backends)

    def test_one_host_evidence_source_at_a_time(self) -> None:
        # The argument parser rejects mixed sources; the report also guards
        # programmatic callers that assemble the namespace by hand.
        with (
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            self.report("--inventory", str(INVENTORIES / "rtx-4090.json"), "--inspect")

        with (
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            self.report(
                "--inventory",
                str(INVENTORIES / "rtx-4090.json"),
                "--simulate",
                str(ROOT / "examples/hardware/cpu-only.json"),
            )

        inventory = str(INVENTORIES / "rtx-4090.json")
        args = choose.build_parser().parse_args(["--inventory", inventory])
        args.inspect = True

        with self.assertRaises(ValueError):
            choose.report(args)

    def test_manual_inventory_cannot_check_path(self) -> None:
        with self.assertRaises(ValueError):
            self.report("--inventory", str(INVENTORIES / "rtx-4090.json"), "--command", "ollama")

    def test_ollama_detection_never_wins_by_detection(self) -> None:
        host = {
            "os": "Linux",
            "arch": "x86_64",
            "ram_mib": 32768,
            "free_disk_mib": 131072,
            "cpu_threads": 8,
            "avx2": True,
            "gpus": [],
            "tools": ["ollama"],
        }
        profiles = [
            {
                "id": "ollama/big",
                "engine": "ollama",
                "model": "demo",
                "quantization": "demo",
                "source": "synthetic fixture",
                "license": "fixture",
                "roles": ["coding"],
                "backends": ["cpu"],
                "status": "experimental",
                "base_mib": 4096,
                "kv_kib": 32,
                "context": 32768,
                "concurrency": 1,
                "privacy": "local",
                "api_usd": 0,
                "review": ["Verify locally"],
                "requirements": {"free_disk_mib": 1024},
            },
            {
                "id": "tiny/small",
                "engine": "tiny",
                "model": "demo",
                "quantization": "demo",
                "source": "synthetic fixture",
                "license": "fixture",
                "roles": ["coding"],
                "backends": ["cpu"],
                "status": "experimental",
                "base_mib": 128,
                "kv_kib": 32,
                "context": 32768,
                "concurrency": 1,
                "privacy": "local",
                "api_usd": 0,
                "review": ["Verify locally"],
                "requirements": {"free_disk_mib": 1024},
            },
        ]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        fixture = Path(temp.name) / "host.json"
        fixture.write_text(json.dumps(host), encoding="utf-8")
        catalog = Path(temp.name) / "profiles.json"
        catalog.write_text(json.dumps({"schema": 1, "models": profiles}), encoding="utf-8")

        result = self.report(
            "--simulate",
            str(fixture),
            "--local-profiles",
            str(catalog),
            "--no-bundled",
            "--priority",
            "memory",
        )

        self.assertEqual(result["leaders"], ["tiny/small/cpu"])
        ollama_rows = [row for row in result["shortlist"] if row["id"] == "ollama/big/cpu"]
        self.assertTrue(ollama_rows[0]["engine_detected"])
        self.assertEqual(ollama_rows[0]["rank"], 2)


if __name__ == "__main__":
    unittest.main()
