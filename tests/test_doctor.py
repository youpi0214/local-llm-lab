"""Unit tests for doctor.py.

The host snapshot is always injected, so the tests make no host observations,
run no probes and perform no network access. The model catalog is mocked for
determinism except in one contract test that exercises the shipped catalog.
"""

from __future__ import annotations

import json
import unittest
from unittest import mock

from lab import doctor, planner


def _model(**overrides: object) -> dict:
    """A catalog model shaped for ``planner.screen``."""

    model = {
        "id": "test/model",
        "engine": "test-engine",
        "status": "reference",
        "roles": ["coding"],
        "context": 8192,
        "requirements": {"os": ["Linux"], "ram_mib": 1024},
        "review": ["Reviewed by a maintainer"],
    }
    model.update(overrides)

    return model


def _run_doctor(host: dict, models: tuple[dict, ...] = (), simulated: bool = False) -> dict:
    """Call ``doctor.doctor`` with a mocked catalog; no file access happens."""

    with mock.patch.object(planner, "catalog", return_value=list(models)):
        return doctor.doctor(host, simulated=simulated)


LINUX_HOST = {
    "os": "Linux",
    "arch": "x86_64",
    "ram_mib": 32768,
    "free_disk_mib": 102400,
    "cpu_threads": 16,
    "avx2": True,
    "gpus": [
        {
            "vendor": "NVIDIA",
            "name": "NVIDIA GeForce RTX 4090",
            "vram_mib": 24576,
            "compute_cap": "8.9",
        }
    ],
    "tools": ["python3", "git", "opencode", "zed", "systemctl", "podman"],
}

TOP_LEVEL_KEYS = {
    "simulated",
    "platform",
    "memory",
    "gpus",
    "tools",
    "service",
    "planner_fit",
    "steps",
    "notes",
}


class DoctorReportTests(unittest.TestCase):
    def test_top_level_keys_and_platform(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(),))

        self.assertEqual(set(report), TOP_LEVEL_KEYS)
        self.assertIs(report["simulated"], False)
        self.assertEqual(report["platform"]["os"], "Linux")
        self.assertEqual(report["platform"]["arch"], "x86_64")
        self.assertEqual(report["platform"]["cpu_threads"], 16)
        self.assertIs(report["platform"]["avx2"], True)
        self.assertEqual(report["memory"]["ram_mib"], 32768)
        self.assertEqual(report["memory"]["free_disk_mib"], 102400)

    def test_service_observations_come_from_the_tools_list(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(),))

        self.assertEqual(
            report["service"]["observations"],
            {"systemctl_on_path": True, "podman_on_path": True, "docker_on_path": False},
        )

    def test_steps_and_notes_are_doctor_authored_only(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(),))

        self.assertTrue(set(report["steps"]) <= doctor._STEP_TEXTS)
        self.assertTrue(set(report["notes"]) <= doctor._NOTE_TEXTS)
        self.assertIn(doctor._STEP_CANDIDATE, report["steps"])
        self.assertIn(doctor._STEP_LINUX_SERVICE, report["steps"])

    def test_simulated_flag_is_explicit(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(),), simulated=True)

        self.assertIs(report["simulated"], True)
        self.assertEqual(report["notes"][0], doctor._NOTE_SIMULATED)

    def test_report_is_json_serializable_and_deterministic(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(),))
        again = _run_doctor(LINUX_HOST, (_model(),))

        self.assertEqual(report, again)
        json.dumps(report)

    def test_host_is_never_mutated(self) -> None:
        host = {**LINUX_HOST, "gpus": [dict(LINUX_HOST["gpus"][0])]}
        before = json.dumps(host, sort_keys=True)

        _run_doctor(host, (_model(),))

        self.assertEqual(json.dumps(host, sort_keys=True), before)

    def test_invalid_arguments_raise(self) -> None:
        with self.assertRaises(ValueError):
            doctor.doctor("not a host")

        with self.assertRaises(ValueError):
            doctor.doctor({}, simulated="yes")

        with self.assertRaises(ValueError):
            doctor.doctor({}, simulated=1)


class PlatformTests(unittest.TestCase):
    def test_linux_limitations_cover_service_worker_and_sandbox(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(),))

        self.assertEqual(report["service"]["limitations"], doctor._LIMITATIONS_LINUX)

    def test_windows_keeps_avx2_unknown(self) -> None:
        host = {**LINUX_HOST, "os": "Windows", "avx2": None}

        report = _run_doctor(host, (_model(),))

        self.assertIsNone(report["platform"]["avx2"])
        self.assertEqual(report["service"]["limitations"], doctor._LIMITATIONS_OTHER)
        self.assertIn(doctor._STEP_SERVICE_OTHER, report["steps"])

    def test_darwin_report(self) -> None:
        host = {**LINUX_HOST, "os": "Darwin", "arch": "arm64", "avx2": None}

        report = _run_doctor(host, (_model(),))

        self.assertEqual(report["platform"]["os"], "Darwin")
        self.assertEqual(report["platform"]["arch"], "arm64")
        self.assertEqual(report["service"]["limitations"], doctor._LIMITATIONS_OTHER)

    def test_unknown_platform_is_explicit(self) -> None:
        host = {**LINUX_HOST, "os": "FreeBSD"}

        report = _run_doctor(host, (_model(),))

        self.assertIsNone(report["platform"]["os"])
        self.assertIn(doctor._STEP_PLATFORM_UNKNOWN, report["steps"])
        self.assertIn(doctor._STEP_SERVICE_OTHER, report["steps"])


class ToolReadinessTests(unittest.TestCase):
    def test_found_tools_are_path_visibility_only(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(),))

        self.assertEqual(report["tools"], {"opencode": doctor.FOUND, "zed": doctor.FOUND})
        self.assertIn(doctor._NOTE_TOOL_SEMANTICS, report["notes"])

    def test_zeditor_counts_as_zed(self) -> None:
        host = {**LINUX_HOST, "tools": ["zeditor"]}

        report = _run_doctor(host, (_model(),))

        self.assertEqual(report["tools"]["zed"], doctor.FOUND)
        self.assertEqual(report["tools"]["opencode"], doctor.NOT_FOUND)

    def test_missing_tools_list_is_unknown_not_absent(self) -> None:
        host = {key: value for key, value in LINUX_HOST.items() if key != "tools"}

        report = _run_doctor(host, (_model(),))

        self.assertEqual(report["tools"], {"opencode": doctor.UNKNOWN, "zed": doctor.UNKNOWN})
        self.assertEqual(
            report["service"]["observations"],
            {"systemctl_on_path": None, "podman_on_path": None, "docker_on_path": None},
        )
        self.assertIn(doctor._STEP_TOOL_UNKNOWN, report["steps"])

    def test_tools_without_editors_are_not_found(self) -> None:
        host = {**LINUX_HOST, "tools": ["git", "python3"]}

        report = _run_doctor(host, (_model(),))

        self.assertEqual(report["tools"]["opencode"], doctor.NOT_FOUND)
        self.assertIn(doctor._STEP_TOOL_NOT_FOUND["opencode"], report["steps"])

    def test_malformed_tools_list_is_unknown(self) -> None:
        for tools in ("opencode", ["opencode", 5], {"zed": True}, None):
            host = {**LINUX_HOST, "tools": tools}

            report = _run_doctor(host, (_model(),))

            self.assertEqual(report["tools"]["opencode"], doctor.UNKNOWN)
            self.assertEqual(report["tools"]["zed"], doctor.UNKNOWN)


class PlannerFitTests(unittest.TestCase):
    def test_fit_screens_each_catalog_model(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(), _model(id="test/other", engine="e2")))

        fit = report["planner_fit"]

        self.assertEqual(fit["status"], "ok")
        self.assertIsNone(fit["reason"])
        self.assertEqual([entry["id"] for entry in fit["models"]], ["test/model", "test/other"])

    def test_conflicts_are_reported(self) -> None:
        model = _model(requirements={"os": ["Windows"]})

        report = _run_doctor(LINUX_HOST, (model,))
        entry = report["planner_fit"]["models"][0]

        self.assertEqual(entry["status"], "incompatible")
        self.assertEqual(entry["conflicts"], ["os"])

    def test_unknowns_stay_explicit_for_an_empty_host(self) -> None:
        report = _run_doctor({}, (_model(),))
        entry = report["planner_fit"]["models"][0]

        self.assertEqual(entry["status"], "inspect")
        self.assertEqual(entry["unknown"], ["os", "ram_mib"])
        self.assertEqual(entry["conflicts"], [])

    def test_broken_catalog_degrades_explicitly(self) -> None:
        for error in (OSError("missing"), ValueError("bad json"), KeyError("id")):
            with mock.patch.object(planner, "catalog", side_effect=error):
                report = doctor.doctor(LINUX_HOST)

            self.assertEqual(report["planner_fit"]["status"], "unavailable")
            self.assertEqual(report["planner_fit"]["models"], [])
            self.assertEqual(report["planner_fit"]["reason"], doctor._CATALOG_UNAVAILABLE)
            self.assertIn(doctor._STEP_CATALOG, report["steps"])

    def test_research_evidence_is_flagged_in_notes(self) -> None:
        model = _model(status="simulated")

        report = _run_doctor(LINUX_HOST, (model,))
        entry = report["planner_fit"]["models"][0]

        self.assertEqual(entry["evidence"], "simulated")
        self.assertEqual(entry["status"], "research")
        self.assertIn(doctor._NOTE_EVIDENCE, report["notes"])

    def test_only_the_catalog_is_read(self) -> None:
        with mock.patch.object(planner, "catalog", return_value=[]) as catalog:
            report = doctor.doctor(LINUX_HOST)

        catalog.assert_called_once_with()
        self.assertEqual(report["planner_fit"], {"status": "ok", "reason": None, "models": []})


class MaliciousHostTests(unittest.TestCase):
    def test_junk_strings_never_reach_the_report(self) -> None:
        host = {
            "os": "Linux\nrm -rf /home/secret",
            "arch": "secret-host",
            "ram_mib": "16384",
            "free_disk_mib": True,
            "cpu_threads": -4,
            "avx2": "true",
            "gpus": "nvidia",
            "tools": "opencode",
        }

        report = _run_doctor(host, (_model(),))
        blob = json.dumps(report).lower()

        self.assertIsNone(report["platform"]["os"])
        self.assertIsNone(report["platform"]["arch"])
        self.assertIsNone(report["platform"]["cpu_threads"])
        self.assertIsNone(report["platform"]["avx2"])
        self.assertIsNone(report["memory"]["ram_mib"])
        self.assertIsNone(report["memory"]["free_disk_mib"])
        self.assertEqual(report["gpus"], [])
        self.assertEqual(report["tools"]["opencode"], doctor.UNKNOWN)
        self.assertNotIn("secret", blob)
        self.assertNotIn("rm -rf", blob)
        self.assertNotIn("16384", blob)

    def test_gpu_records_are_validated_field_by_field(self) -> None:
        host = {
            **LINUX_HOST,
            "gpus": [
                42,
                None,
                "gpu",
                {"vendor": "secret", "name": 123, "vram_mib": True, "compute_cap": "secret"},
                {"vendor": " NVIDIA ", "name": "Test GPU", "vram_mib": 24576, "compute_cap": "8.9"},
            ],
        }

        report = _run_doctor(host, (_model(),))

        self.assertEqual(len(report["gpus"]), 5)
        self.assertEqual(report["gpus"][0]["vendor"], None)
        self.assertEqual(report["gpus"][-1]["vendor"], "NVIDIA")
        self.assertEqual(report["gpus"][-1]["compute_cap"], "8.9")

    def test_gpu_list_is_capped(self) -> None:
        host = {**LINUX_HOST, "gpus": [dict(LINUX_HOST["gpus"][0])] * 40}

        report = _run_doctor(host, (_model(),))

        self.assertEqual(len(report["gpus"]), doctor._MAX_GPUS)

    def test_labels_are_normalized_not_trusted(self) -> None:
        host = {
            **LINUX_HOST,
            "arch": "X86_64",
            "gpus": [{"vendor": "nvidia", "compute_cap": "12.0"}],
        }

        report = _run_doctor(host, (_model(),))

        self.assertEqual(report["platform"]["arch"], "x86_64")
        self.assertEqual(report["gpus"][0]["vendor"], "NVIDIA")

    def test_screen_receives_the_normalized_view(self) -> None:
        host = {**LINUX_HOST, "os": "Linux\nsecret"}

        with (
            mock.patch.object(planner, "catalog", return_value=[_model()]),
            mock.patch.object(planner, "screen", side_effect=planner.screen) as screen,
        ):
            doctor.doctor(host)

        self.assertIsNone(screen.call_args.args[0]["os"])


class SanitizedTests(unittest.TestCase):
    def test_export_has_the_allowlisted_shape(self) -> None:
        report = _run_doctor(LINUX_HOST, (_model(),))
        export = doctor.sanitized(report)

        self.assertEqual(set(export), TOP_LEVEL_KEYS)
        self.assertEqual(set(export["memory"]), {"ram", "free_disk"})
        self.assertEqual(set(export["planner_fit"]), {"status", "models"})
        self.assertEqual(export["service"]["limitations"], list(doctor._LIMITATIONS_LINUX))
        self.assertEqual(
            export["gpus"][0],
            {"vendor": "NVIDIA", "compute_cap": "8.9", "vram": "24_gib_or_more"},
        )

    def test_export_replaces_capacities_with_coarse_bands(self) -> None:
        host = {
            **LINUX_HOST,
            "ram_mib": 20000,
            "free_disk_mib": 50000,
            "gpus": [{"vendor": "NVIDIA", "vram_mib": 13000}],
        }

        export = doctor.sanitized(_run_doctor(host, (_model(),)))
        blob = json.dumps(export)

        self.assertEqual(export["memory"]["ram"], "16_to_32_gib")
        self.assertEqual(export["memory"]["free_disk"], "40_to_100_gib")
        self.assertEqual(export["gpus"][0]["vram"], "12_to_16_gib")
        self.assertNotIn("20000", blob)
        self.assertNotIn("50000", blob)
        self.assertNotIn("13000", blob)

    def test_band_edges_are_inclusive(self) -> None:
        cases = (
            (8191, "under_8_gib"),
            (8192, "8_to_16_gib"),
            (16383, "8_to_16_gib"),
            (16384, "16_to_32_gib"),
            (32767, "16_to_32_gib"),
            (32768, "32_gib_or_more"),
        )

        for ram_mib, expected in cases:
            export = doctor.sanitized({"memory": {"ram_mib": ram_mib}})

            self.assertEqual(export["memory"]["ram"], expected)

    def test_unknown_capacity_stays_unknown(self) -> None:
        export = doctor.sanitized({"memory": {"ram_mib": None, "free_disk_mib": "junk"}})

        self.assertIsNone(export["memory"]["ram"])
        self.assertIsNone(export["memory"]["free_disk"])

    def test_gpu_product_names_are_dropped(self) -> None:
        export = doctor.sanitized(
            {"gpus": [{"vendor": "NVIDIA", "name": "SECRET-SERIAL-1234", "vram_mib": 8000}]}
        )
        blob = json.dumps(export)

        self.assertEqual(set(export["gpus"][0]), {"vendor", "compute_cap", "vram"})
        self.assertNotIn("SECRET", blob)
        self.assertNotIn("1234", blob)

    def test_simulated_flag_is_strict(self) -> None:
        self.assertIs(doctor.sanitized({"simulated": True})["simulated"], True)
        self.assertIs(doctor.sanitized({"simulated": "yes"})["simulated"], False)
        self.assertIs(doctor.sanitized({})["simulated"], False)

    def test_malicious_report_is_filtered(self) -> None:
        report = {
            "simulated": "yes",
            "platform": {
                "os": "Linux\nsecret",
                "arch": "secret-host",
                "cpu_threads": "16",
                "avx2": "true",
                "hostname": "secret-host",
            },
            "memory": {"ram_mib": "32768", "free_disk_mib": -1, "extra": "secret"},
            "gpus": [
                {
                    "vendor": "secret",
                    "name": "SECRET-SERIAL-1234",
                    "vram_mib": "x",
                    "compute_cap": "secret",
                }
            ],
            "tools": {"opencode": "working", "zed": "connected"},
            "service": {
                "observations": {
                    "systemctl_on_path": "yes",
                    "podman_on_path": 1,
                    "docker_on_path": True,
                },
                "limitations": ["secret limitation", doctor._LIMITATIONS_LINUX[0], {"evil": 1}],
            },
            "planner_fit": {
                "status": "ok",
                "reason": "secret",
                "models": [
                    {
                        "id": "secret id",
                        "engine": "e",
                        "evidence": "hacked",
                        "status": "owned",
                        "unknown": ["os", "secret"],
                        "conflicts": [None, "ram_mib"],
                    },
                    "junk",
                    {
                        "id": "test/model",
                        "engine": "test-engine",
                        "evidence": "hacked",
                        "status": "owned",
                        "unknown": ["os", "secret"],
                        "conflicts": [None, "ram_mib"],
                    },
                ],
            },
            "steps": ["secret step", doctor._STEP_LINUX_SERVICE, 42],
            "notes": [{"secret": 1}, doctor._NOTE_READ_ONLY],
            "extra": "secret",
        }

        export = doctor.sanitized(report)
        blob = json.dumps(export).lower()

        self.assertNotIn("secret", blob)
        self.assertNotIn("working", blob)
        self.assertNotIn("connected", blob)
        self.assertNotIn("hacked", blob)
        self.assertNotIn("owned", blob)
        self.assertNotIn("32768", blob)

        self.assertIs(export["simulated"], False)
        self.assertIsNone(export["platform"]["os"])
        self.assertIsNone(export["platform"]["arch"])
        self.assertEqual(export["memory"], {"ram": None, "free_disk": None})
        self.assertEqual(export["tools"], {"opencode": doctor.UNKNOWN, "zed": doctor.UNKNOWN})
        self.assertEqual(
            export["service"]["observations"],
            {"systemctl_on_path": None, "podman_on_path": None, "docker_on_path": True},
        )
        self.assertEqual(export["service"]["limitations"], [doctor._LIMITATIONS_LINUX[0]])
        self.assertEqual(export["steps"], [doctor._STEP_LINUX_SERVICE])
        self.assertEqual(export["notes"], [doctor._NOTE_READ_ONLY])
        self.assertEqual(len(export["planner_fit"]["models"]), 1)

        entry = export["planner_fit"]["models"][0]

        self.assertNotIn("id", entry)
        self.assertNotIn("engine", entry)
        self.assertIsNone(entry["evidence"])
        self.assertIsNone(entry["status"])
        self.assertEqual(entry["unknown"], ["os"])
        self.assertEqual(entry["conflicts"], ["ram_mib"])

    def test_export_of_unknown_report_is_explicit(self) -> None:
        export = doctor.sanitized({})

        self.assertEqual(set(export), TOP_LEVEL_KEYS)
        self.assertEqual(export["platform"]["os"], None)
        self.assertEqual(export["gpus"], [])
        self.assertEqual(export["planner_fit"], {"status": "unavailable", "models": []})
        self.assertEqual(export["steps"], [])
        self.assertEqual(export["notes"], [])

    def test_invalid_report_raises(self) -> None:
        with self.assertRaises(ValueError):
            doctor.sanitized("not a report")

        with self.assertRaises(ValueError):
            doctor.sanitized(None)


class ContractTests(unittest.TestCase):
    def test_no_probes_or_network_during_reporting(self) -> None:
        with (
            mock.patch("subprocess.run", side_effect=AssertionError("unexpected process")),
            mock.patch("socket.socket", side_effect=AssertionError("unexpected network")),
            mock.patch("shutil.which", side_effect=AssertionError("unexpected probe")),
        ):
            doctor.sanitized(_run_doctor(LINUX_HOST, (_model(),)))

    def test_shipped_catalog_produces_a_consistent_fit(self) -> None:
        report = doctor.doctor(LINUX_HOST)
        fit = report["planner_fit"]

        self.assertEqual(fit["status"], "ok")
        self.assertTrue(fit["models"])

        for entry in fit["models"]:
            self.assertIn(entry["status"], doctor._FIT_STATUSES)
            self.assertIn(entry["evidence"], doctor._EVIDENCE_STATUSES)
            self.assertTrue(set(entry["unknown"]) <= set(doctor._PLANNER_FIELDS))
            self.assertTrue(set(entry["conflicts"]) <= set(doctor._PLANNER_FIELDS))


if __name__ == "__main__":
    unittest.main()
