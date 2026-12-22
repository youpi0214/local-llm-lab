import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lab.planner import catalog, plan, screen


class PlannerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.model = catalog()[0]
        self.host = dict(
            os="Linux",
            arch="x86_64",
            avx2=True,
            free_disk_mib=50000,
            gpus=[dict(vendor="NVIDIA", compute_cap="12.0", vram_mib=16000)],
        )

    def test_reference(self) -> None:
        self.assertEqual(screen(self.host, self.model)["status"], "candidate")
        self.host["gpus"][0]["compute_cap"] = "8.9"

        self.assertIn("compute_cap", screen(self.host, self.model)["conflicts"])

    def test_client_does_not_require_server_gpu(self) -> None:
        self.assertEqual(plan({}, catalog(), "client")["candidates"], [])
        self.assertEqual(screen({}, self.model)["status"], "inspect")

    def test_memory_is_per_device(self) -> None:
        self.host["gpus"][0]["vram_mib"] = 8000
        self.host["gpus"] *= 2

        self.assertIn("vram_mib", screen(self.host, self.model)["conflicts"])

    def test_different_platform(self) -> None:
        for os_name in ("Darwin", "Windows"):
            self.assertEqual(screen({"os": os_name}, self.model)["status"], "incompatible")

    def test_extension_and_invalid_rule(self) -> None:
        with TemporaryDirectory() as tmp:
            catalog_path = Path(tmp) / "catalog.json"
            extra = dict(
                self.model, id="sample/demo", status="simulated", requirements={"ram_mib": 32}
            )
            catalog_path.write_text(json.dumps(dict(schema=1, models=[self.model, extra])))

            self.assertEqual(
                screen({"ram_mib": 500}, catalog(catalog_path)[1])["status"], "research"
            )
            extra["requirements"]["typo"] = 7
            catalog_path.write_text(json.dumps(dict(schema=1, models=[extra])))

            with self.assertRaises(ValueError):
                catalog(catalog_path)

    def test_conflict_takes_priority_over_unknown_or_unverified_data(self) -> None:
        for status in ("planned", "simulated"):
            model = dict(self.model, status=status)

            self.assertEqual(screen({}, model)["status"], "research")
            result = screen({"os": "Windows"}, model)

            self.assertEqual(result["status"], "incompatible")
            self.assertIn("vram_mib", result["unknown"])

    def test_minimums_are_inclusive(self) -> None:
        self.host["free_disk_mib"] = self.model["requirements"]["free_disk_mib"]
        self.host["gpus"][0]["vram_mib"] = self.model["requirements"]["vram_mib"]

        self.assertEqual(screen(self.host, self.model)["status"], "candidate")
        self.host["avx2"] = False

        self.assertEqual(screen(self.host, self.model)["conflicts"], ["avx2"])
