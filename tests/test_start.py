import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import product
from pathlib import Path
from unittest.mock import patch

from lab import start
from lab.planner import catalog
from lab.recommend import load_simulated_host, recommend

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples/hardware"


class FirstRun(unittest.TestCase):
    def invoke(self, *args: str) -> dict:
        output = io.StringIO()
        with (
            patch("sys.argv", ["lab.start", *args]),
            patch.object(start, "discover", side_effect=AssertionError),
            redirect_stdout(output),
        ):
            start.main()

        return json.loads(output.getvalue())

    def test_questions_and_client_skip_discovery(self) -> None:
        self.assertIn("questions", self.invoke())
        report = self.invoke("--profile", "client", "--existing")
        self.assertEqual(report["path"], "verify-endpoint")
        self.assertEqual(report["assessment"]["recommendations"], [])

    def test_require_explicit_discovery(self) -> None:
        for args in (["--profile", "single"], ["--profile", "client", "--inspect"], ["--inspect"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                self.invoke(*args)
            self.assertEqual(error.exception.code, 2)

    def test_existing_service_precedes_recommendation(self) -> None:
        args = ["--profile", "server", "--simulate", str(FIXTURES / "reference.json")]
        self.assertEqual(self.invoke(*args)["path"], "review-candidates")
        self.assertEqual(self.invoke(*args, "--existing")["path"], "inspect-existing")

        args[-1] = str(FIXTURES / "low-vram.json")
        self.assertEqual(self.invoke(*args)["path"], "review-constraints")

    def test_every_shipped_profile_role_and_host(self) -> None:
        models = catalog()
        fixtures = sorted(FIXTURES.glob("*.json"))
        self.assertTrue(fixtures and models)

        for model in models:
            for role, fixture, profile in product(
                model["roles"], fixtures, ("single", "server", "client")
            ):
                with self.subTest(model=model["id"], role=role, host=fixture.name, profile=profile):
                    host = load_simulated_host(fixture)
                    report = recommend(host, models, profile, role, simulated=True)
                    guidance = start.guide(report, False)

                    self.assertTrue(guidance["simulated"])
                    self.assertTrue((ROOT / guidance["guide"]).is_file())
                    entries = report["recommendations"] + report["not_recommended"]
                    ids = [entry["id"] for entry in entries]
                    self.assertEqual(ids.count(model["id"]), int(profile != "client"))

    def test_reference_client_examples_and_server_agree_with_catalog(self) -> None:
        def config(name: str) -> dict:
            return json.loads((ROOT / "configs" / name).read_text(encoding="utf-8"))

        profiles = {model["id"]: model for model in catalog()}
        for server in config("basalt.json")["models"]:
            alias = server["alias"]
            context = profiles[f"basalt/{alias}"]["context"]
            self.assertEqual(server["max-context"], context)

            for version, key in ((1, "provider"), (2, "providers")):
                models = config(f"opencode-v{version}.json")[key]["basalt"]["models"]
                self.assertEqual(models[alias]["limit"]["context"], context)
