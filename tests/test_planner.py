import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from lab.planner import catalog, plan, screen


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.model = catalog()[0]
        self.host = dict(os="Linux", arch="x86_64", avx2=True, free_disk_mib=50000,
                         gpus=[dict(vendor="NVIDIA", compute_cap="12.0", vram_mib=16000)])

    def test_reference(self):
        self.assertEqual(screen(self.host, self.model)["status"], "candidate")
        self.host["gpus"][0]["compute_cap"] = "8.9"
        self.assertIn("compute_cap", screen(self.host, self.model)["conflicts"])

    def test_client_does_not_require_server_gpu(self):
        self.assertEqual(plan({}, catalog(), "client")["candidates"], [])
        self.assertEqual(screen({}, self.model)["status"], "inspect")

    def test_memory_is_per_device(self):
        self.host["gpus"][0]["vram_mib"] = 8000
        self.host["gpus"] *= 2
        self.assertIn("vram_mib", screen(self.host, self.model)["conflicts"])

    def test_different_platform(self):
        for os_name in ("Darwin", "Windows"):
            self.assertEqual(screen({"os": os_name}, self.model)["status"], "incompatible")

    def test_extension_and_invalid_rule(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "catalog.json"
            extra = dict(self.model, id="sample/demo", status="simulated", requirements={"ram_mib": 32})
            p.write_text(json.dumps(dict(schema=1, models=[self.model, extra])))
            self.assertEqual(screen({"ram_mib": 500}, catalog(p)[1])["status"], "research")
            extra["requirements"]["typo"] = 7
            p.write_text(json.dumps(dict(schema=1, models=[extra])))
            with self.assertRaises(ValueError):
                catalog(p)
