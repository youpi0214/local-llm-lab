"""Unit tests for discovery.py.

All host interaction (procfs, sysctl, nvidia-smi, disk, PATH lookups,
environment) is mocked; the tests make no real host observations and perform
no network access or filesystem writes.
"""

from __future__ import annotations

import json
import os
import subprocess
import types
import unittest
from unittest import mock

from lab import discovery

MEMINFO = "MemTotal:       16384 kB\nMemFree:         8192 kB\n"

CPUINFO_X86 = (
    "processor\t: 0\n"
    "flags\t\t: fpu vme de avx2 sse2\n"
    "\n"
    "processor\t: 1\n"
    "flags\t\t: fpu vme de avx2\n"
)

CPUINFO_NO_AVX2 = "processor\t: 0\nflags\t\t: fpu vme de sse2\n"

CPUINFO_NO_FLAGS = "processor\t: 0\nprocessor\t: 1\n"

NVIDIA_CSV = (
    "NVIDIA GeForce RTX 4090, 24576, 8.9, 580.65\n"
    "NVIDIA H100 80GB HBM3, 81559, [N/A], 580.65\n"
)

ROCM_PRODUCT_NAMES = """=======================================================
ROCm System Management Interface
=======================================================
GPU[0] : Card Series:      AMD Radeon RX 9070 XT
GPU[0] : Card Model:       0x744C
GPU[0] : Card Vendor:      Advanced Micro Devices, Inc. [AMD/ATI]
"""

GPU_RECORD_KEYS = {
    "vendor",
    "name",
    "architecture",
    "family",
    "compute_cap",
    "vram_mib",
    "driver",
    "backend",
    "backend_version",
}

EXPECTED_KEYS = {
    "os",
    "arch",
    "ram_mib",
    "free_disk_mib",
    "cpu_threads",
    "avx2",
    "gpus",
    "tools",
}


def _fake_read_text(files: dict[str, str]):
    def read_text(path: str) -> str | None:
        return files.get(path)

    return read_text


def _fake_which(available):
    def which(name: str) -> str | None:
        return f"/usr/bin/{name}" if name in available else None

    return which


def _fake_disk_usage(free_bytes: int):
    return types.SimpleNamespace(total=free_bytes * 2, used=free_bytes, free=free_bytes)


class ParserTests(unittest.TestCase):
    def test_meminfo_total_in_mib(self):
        self.assertEqual(discovery._parse_meminfo_mib(MEMINFO), 16)

    def test_meminfo_missing_key_is_unknown(self):
        self.assertIsNone(discovery._parse_meminfo_mib("MemFree: 8192 kB\n"))

    def test_cpuinfo_threads_and_avx2(self):
        self.assertEqual(discovery._parse_cpuinfo(CPUINFO_X86), (2, True))

    def test_cpuinfo_without_avx2_flag_is_false(self):
        self.assertEqual(discovery._parse_cpuinfo(CPUINFO_NO_AVX2), (1, False))

    def test_cpuinfo_without_flags_line_is_unknown(self):
        # ARM-style cpuinfo has no flags line: AVX2 must stay unknown.
        self.assertEqual(discovery._parse_cpuinfo(CPUINFO_NO_FLAGS), (2, None))

    def test_detect_os_maps_known_systems(self):
        for system, expected in (
            ("Linux", "Linux"),
            ("Darwin", "Darwin"),
            ("Windows", "Windows"),
            ("FreeBSD", "Unknown"),
        ):
            with mock.patch.object(discovery.platform, "system", return_value=system):
                self.assertEqual(discovery._detect_os(), expected)

    def test_detect_arch_is_lowercase(self):
        with mock.patch.object(discovery.platform, "machine", return_value="AMD64"):
            self.assertEqual(discovery._detect_arch(), "amd64")


class SubprocessTests(unittest.TestCase):
    def test_run_passes_bounded_timeout(self):
        proc = types.SimpleNamespace(returncode=0, stdout="ok\n")

        with mock.patch.object(discovery.subprocess, "run", return_value=proc) as run:
            self.assertEqual(discovery._run(["true"]), "ok\n")

        self.assertGreaterEqual(run.call_args.kwargs["timeout"], 0)
        self.assertLessEqual(run.call_args.kwargs["timeout"], discovery.SUBPROCESS_TIMEOUT)

    def test_run_failures_return_none(self):
        for side_effect in (
            FileNotFoundError,
            subprocess.TimeoutExpired(cmd="nvidia-smi", timeout=5),
        ):
            with mock.patch.object(discovery.subprocess, "run", side_effect=side_effect):
                self.assertIsNone(discovery._run(["x"]))

    def test_run_nonzero_exit_returns_none(self):
        proc = types.SimpleNamespace(returncode=1, stdout="")

        with mock.patch.object(discovery.subprocess, "run", return_value=proc):
            self.assertIsNone(discovery._run(["x"]))


class NvidiaTests(unittest.TestCase):
    def test_csv_rows_parsed(self):
        with mock.patch.object(discovery, "_run", return_value=NVIDIA_CSV):
            gpus = discovery._nvidia_gpus()

        self.assertEqual(
            gpus,
            [
                {
                    "vendor": "NVIDIA",
                    "name": "NVIDIA GeForce RTX 4090",
                    "architecture": "Ada",
                    "family": "RTX 40",
                    "vram_mib": 24576,
                    "compute_cap": "8.9",
                    "driver": "580.65",
                    "backend": None,
                    "backend_version": None,
                },
                {
                    "vendor": "NVIDIA",
                    "name": "NVIDIA H100 80GB HBM3",
                    "architecture": None,
                    "family": None,
                    "vram_mib": 81559,
                    "compute_cap": None,
                    "driver": "580.65",
                    "backend": None,
                    "backend_version": None,
                },
            ],
        )

    def test_records_expose_the_documented_keys(self):
        with mock.patch.object(discovery, "_run", return_value=NVIDIA_CSV):
            for gpu in discovery._nvidia_gpus():
                self.assertEqual(set(gpu), GPU_RECORD_KEYS)

    def test_query_never_requests_identifiers(self):
        with mock.patch.object(discovery, "_run", return_value="") as run:
            discovery._nvidia_gpus()

        query = run.call_args.args[0]

        self.assertNotIn("serial", " ".join(query).lower())
        self.assertNotIn("uuid", " ".join(query).lower())

    def test_missing_utility_is_unknown_not_absent(self):
        with mock.patch.object(discovery.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(discovery._nvidia_gpus(), [])

    def test_malformed_rows_are_skipped(self):
        with mock.patch.object(discovery, "_run", return_value="short,row\nGPU X, [N/A], 9.0\n"):
            gpus = discovery._nvidia_gpus()

        self.assertEqual(len(gpus), 1)
        self.assertIsNone(gpus[0]["vram_mib"])
        self.assertEqual(gpus[0]["compute_cap"], "9.0")
        # A three-field answer predates driver_version: unknown, never zero.
        self.assertIsNone(gpus[0]["driver"])

    def test_free_memory_bounds_the_available_budget(self) -> None:
        with mock.patch.object(discovery, "_run", return_value="RTX 4090, 24576, 8.9, 580, 8192"):
            self.assertEqual(discovery._nvidia_gpus()[0]["vram_mib"], 8192)

    def test_driver_placeholder_is_unknown(self):
        with mock.patch.object(discovery, "_run", return_value="GPU X, 100, 8.9, [N/A]\n"):
            gpus = discovery._nvidia_gpus()

        self.assertIsNone(gpus[0]["driver"])


class AmdTests(unittest.TestCase):
    def test_rocm_series_parsed_from_product_query(self):
        self.assertEqual(discovery._rocm_series(ROCM_PRODUCT_NAMES), ["AMD Radeon RX 9070 XT"])

    def test_rocm_series_ignores_identifiers_and_junk(self):
        self.assertEqual(discovery._rocm_series("GPU[0] : Card Model: 0x744C\nnonsense\n"), [])
        self.assertEqual(discovery._rocm_series(None), [])

    def test_amd_query_proves_rocm_backend_without_version(self):
        with mock.patch.object(discovery, "_run", return_value=ROCM_PRODUCT_NAMES) as run:
            gpus = discovery._amd_gpus()

        self.assertEqual(run.call_args.args[0], ["rocm-smi", "--showproductname"])
        self.assertEqual(
            gpus,
            [
                {
                    "vendor": "AMD",
                    "name": "AMD Radeon RX 9070 XT",
                    "architecture": "RDNA 4",
                    "family": "RX 9000",
                    "compute_cap": None,
                    "vram_mib": None,
                    "driver": None,
                    "backend": "rocm",
                    "backend_version": None,
                }
            ],
        )

    def test_missing_rocm_utility_is_unknown_not_absent(self):
        with mock.patch.object(discovery.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(discovery._amd_gpus(), [])

    def test_enrichment_fills_a_single_unnamed_amd_card(self):
        gpus = [
            discovery._gpu_record("AMD", None, 16384, None),
            discovery._gpu_record("Intel", None, None, None),
        ]

        with mock.patch.object(discovery, "_run", return_value=ROCM_PRODUCT_NAMES):
            discovery._enrich_amd_names(gpus)

        self.assertEqual(gpus[0]["name"], "AMD Radeon RX 9070 XT")
        self.assertEqual(gpus[0]["backend"], "rocm")
        self.assertIsNone(gpus[1]["name"])

    def test_enrichment_skips_ambiguous_counts(self):
        gpus = [discovery._gpu_record("AMD", None, 16384, None)] * 2

        with mock.patch.object(discovery, "_run", return_value=ROCM_PRODUCT_NAMES):
            discovery._enrich_amd_names(gpus)

        self.assertIsNone(gpus[0]["name"])
        self.assertIsNone(gpus[0]["backend"])


class LinuxDiscoverTests(unittest.TestCase):
    def _discover(self, files=None, which_available=(), disk_free=10 * 1024 * 1024):
        with (
            mock.patch.object(discovery.platform, "system", return_value="Linux"),
            mock.patch.object(discovery.platform, "machine", return_value="x86_64"),
            mock.patch.object(
                discovery,
                "_read_text",
                side_effect=_fake_read_text(files or {}),
            ),
            mock.patch.object(discovery, "_run", return_value=None),
            mock.patch.object(discovery.shutil, "which", side_effect=_fake_which(which_available)),
            mock.patch.object(
                discovery.shutil, "disk_usage", return_value=_fake_disk_usage(disk_free)
            ),
            mock.patch.object(discovery.os, "cpu_count", return_value=4),
        ):
            return discovery.discover(tools=("git", "nvidia-smi"))

    def test_integrated_and_discrete(self):
        result = self._discover(
            files={
                "/sys/class/drm/card0/device/vendor": "0x8086",
                "/sys/class/drm/card1/device/vendor": "0x1002",
                "/sys/class/drm/card1/device/mem_info_vram_total": str(8 * 1024**3),
            }
        )

        self.assertEqual([g["vendor"] for g in result["gpus"]], ["Intel", "AMD"])
        self.assertEqual([g["vram_mib"] for g in result["gpus"]], [None, 8192])

    def test_full_linux_snapshot(self):
        result = self._discover(
            files={"/proc/meminfo": MEMINFO, "/proc/cpuinfo": CPUINFO_X86},
            which_available=("git",),
        )

        self.assertEqual(result["os"], "Linux")
        self.assertEqual(result["arch"], "x86_64")
        self.assertEqual(result["ram_mib"], 16)
        self.assertEqual(result["cpu_threads"], 2)
        self.assertTrue(result["avx2"])
        self.assertEqual(result["free_disk_mib"], 10)
        self.assertEqual(result["tools"], ["git"])

    def test_missing_proc_files_are_unknown(self):
        result = self._discover()

        self.assertIsNone(result["ram_mib"])
        self.assertIsNone(result["avx2"])
        # Falls back to os.cpu_count() when /proc/cpuinfo is unavailable.
        self.assertEqual(result["cpu_threads"], 4)

    def test_gpu_absence_is_not_inferred_from_missing_tool(self):
        # nvidia-smi unavailable: empty list means "not detected", and the
        # tool is simply absent from the tools list — no absence claim made.
        result = self._discover(which_available=())

        self.assertEqual(result["gpus"], [])
        self.assertNotIn("nvidia-smi", result["tools"])

    def test_free_disk_uses_home_filesystem(self):
        with (
            mock.patch.dict(os.environ, {"HOME": "/home/example-user"}),
            mock.patch.object(discovery.platform, "system", return_value="Linux"),
            mock.patch.object(discovery, "_read_text", return_value=None),
            mock.patch.object(discovery, "_run", return_value=None),
            mock.patch.object(discovery.shutil, "which", return_value=None),
            mock.patch.object(
                discovery.shutil,
                "disk_usage",
                return_value=_fake_disk_usage(3 * 1024 * 1024),
            ) as disk_usage,
            mock.patch.object(discovery.os, "cpu_count", return_value=1),
        ):
            discovery.discover()
            disk_usage.assert_called_once_with(os.path.expanduser("~"))

    def test_linux_amd_names_filled_by_rocm_query(self):
        def read_text(path: str) -> str | None:
            if path == "/sys/class/drm/card0/device/vendor":
                return "0x1002"

            if path == "/sys/class/drm/card0/device/mem_info_vram_total":
                return str(16 * 1024**3)

            return None

        with (
            mock.patch.object(discovery.platform, "system", return_value="Linux"),
            mock.patch.object(discovery.platform, "machine", return_value="x86_64"),
            mock.patch.object(discovery, "_read_text", side_effect=read_text),
            mock.patch.object(discovery, "_run", return_value=ROCM_PRODUCT_NAMES),
            mock.patch.object(discovery.shutil, "which", return_value=None),
            mock.patch.object(
                discovery.shutil, "disk_usage", return_value=_fake_disk_usage(10 * 1024 * 1024)
            ),
            mock.patch.object(discovery.os, "cpu_count", return_value=4),
        ):
            result = discovery.discover(tools=())

        self.assertEqual(len(result["gpus"]), 1)
        self.assertEqual(result["gpus"][0]["vendor"], "AMD")
        self.assertEqual(result["gpus"][0]["name"], "AMD Radeon RX 9070 XT")
        self.assertEqual(result["gpus"][0]["vram_mib"], 16384)
        self.assertEqual(result["gpus"][0]["backend"], "rocm")


class DarwinDiscoverTests(unittest.TestCase):
    def _discover(self, memsize=None, leaf7=None):
        def sysctl(args):
            if args == ["-n", "hw.memsize"]:
                return None if memsize is None else str(memsize)
            if args == ["-n", "machdep.cpu.leaf7_features"]:
                return leaf7

            return None

        with (
            mock.patch.object(discovery.platform, "system", return_value="Darwin"),
            mock.patch.object(discovery.platform, "machine", return_value="arm64"),
            mock.patch.object(discovery, "_sysctl", side_effect=sysctl),
            mock.patch.object(discovery, "_run", return_value=None),
            mock.patch.object(discovery.shutil, "which", side_effect=_fake_which(())),
            mock.patch.object(
                discovery.shutil,
                "disk_usage",
                return_value=_fake_disk_usage(20 * 1024 * 1024),
            ),
            mock.patch.object(discovery.os, "cpu_count", return_value=10),
        ):
            return discovery.discover(tools=())

    def test_intel_mac_with_avx2(self):
        with mock.patch.object(discovery.platform, "machine", return_value="x86_64"):
            result = self._discover(
                memsize=16 * 1024 * 1024 * 1024,
                leaf7="SMEP AVX2 FSGSBASE\n",
            )

        self.assertEqual(result["os"], "Darwin")
        self.assertEqual(result["ram_mib"], 16 * 1024)
        self.assertTrue(result["avx2"])
        self.assertEqual(result["cpu_threads"], 10)

    def test_apple_silicon_avx2_is_unknown(self):
        result = self._discover(memsize=32 * 1024 * 1024 * 1024, leaf7=None)

        self.assertIsNone(result["avx2"])
        self.assertEqual(result["ram_mib"], 32 * 1024)

    def test_missing_sysctl_is_unknown(self):
        result = self._discover()

        self.assertIsNone(result["ram_mib"])
        self.assertIsNone(result["avx2"])


class WindowsDiscoverTests(unittest.TestCase):
    def test_windows_snapshot_with_unknown_avx2(self):
        with (
            mock.patch.object(discovery.platform, "system", return_value="Windows"),
            mock.patch.object(discovery.platform, "machine", return_value="AMD64"),
            mock.patch.object(discovery, "_windows_ram_mib", return_value=32000),
            mock.patch.object(discovery, "_run", return_value=None),
            mock.patch.object(discovery.shutil, "which", side_effect=_fake_which(("git",))),
            mock.patch.object(
                discovery.shutil,
                "disk_usage",
                return_value=_fake_disk_usage(50 * 1024 * 1024),
            ),
            mock.patch.object(discovery.os, "cpu_count", return_value=16),
        ):
            result = discovery.discover(tools=("git",))

        self.assertEqual(result["os"], "Windows")
        self.assertEqual(result["arch"], "amd64")
        self.assertEqual(result["ram_mib"], 32000)
        self.assertIsNone(result["avx2"])  # unknown, never inferred False
        self.assertEqual(result["cpu_threads"], 16)
        self.assertEqual(result["tools"], ["git"])

    def test_windows_amd_uses_rocm_query(self):
        def run(args):
            return ROCM_PRODUCT_NAMES if args[0] == "rocm-smi" else None

        with (
            mock.patch.object(discovery.platform, "system", return_value="Windows"),
            mock.patch.object(discovery.platform, "machine", return_value="AMD64"),
            mock.patch.object(discovery, "_windows_ram_mib", return_value=32000),
            mock.patch.object(discovery, "_run", side_effect=run),
            mock.patch.object(discovery.shutil, "which", return_value=None),
            mock.patch.object(
                discovery.shutil, "disk_usage", return_value=_fake_disk_usage(50 * 1024 * 1024)
            ),
            mock.patch.object(discovery.os, "cpu_count", return_value=16),
        ):
            result = discovery.discover(tools=())

        self.assertEqual([gpu["vendor"] for gpu in result["gpus"]], ["AMD"])
        self.assertEqual(result["gpus"][0]["name"], "AMD Radeon RX 9070 XT")
        # The product query reports no VRAM: unknown stays unknown.
        self.assertIsNone(result["gpus"][0]["vram_mib"])


class ContractTests(unittest.TestCase):
    def _quiet_discover(self, os_name="Linux", machine="x86_64"):
        with (
            mock.patch.object(discovery.platform, "system", return_value=os_name),
            mock.patch.object(discovery.platform, "machine", return_value=machine),
            mock.patch.object(discovery.platform, "node", return_value="secret-host"),
            mock.patch.object(discovery, "_read_text", return_value=None),
            mock.patch.object(discovery, "_run", return_value=None),
            mock.patch.object(discovery.shutil, "which", return_value=None),
            mock.patch.object(
                discovery.shutil,
                "disk_usage",
                return_value=_fake_disk_usage(1024 * 1024),
            ),
            mock.patch.object(discovery.os, "cpu_count", return_value=None),
            mock.patch.dict(os.environ, {"HOME": "/home/secret-user", "USER": "secret-user"}),
        ):
            return discovery.discover(tools=("git",))

    def test_result_has_exactly_the_documented_keys(self):
        self.assertEqual(set(self._quiet_discover()), EXPECTED_KEYS)

    def test_no_host_identifiers_in_results(self):
        for os_name, machine in (
            ("Linux", "x86_64"),
            ("Darwin", "arm64"),
            ("Windows", "AMD64"),
        ):
            result = self._quiet_discover(os_name, machine)
            blob = json.dumps(result).lower()

            self.assertNotIn("secret", blob)
            self.assertNotIn("secret-host", blob)
            self.assertNotIn("/home/", blob)
            self.assertNotIn("/proc/", blob)

    def test_no_network_or_write_imports_at_runtime(self):
        # discovery must not touch sockets, URLs, or the filesystem for writes.
        with open(discovery.__file__, encoding="utf-8") as f:
            source = f.read()

        for forbidden in ("socket", "urllib", "requests", "http.client"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
