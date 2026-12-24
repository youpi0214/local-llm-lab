"""Guide tests: strict facts, private writes and personalized, honest content."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab import aftercare, guide

REAL_FACTS = {
    "engine": "ollama",
    "model": "qwen3:8b",
    "os": "linux",
    "service_manager": "systemd",
    "ui": "web",
    "remote": "tailscale",
    "devices": ["computer", "phone"],
    "tools": ["terminal", "code-editor"],
    "declined": [],
}


def facts_json(**overrides: object) -> str:
    """Return one realistic synthetic facts document with overrides applied."""

    document = dict(REAL_FACTS)
    document.update(overrides)

    return json.dumps(document)


class FactsValidation(unittest.TestCase):
    """Only strict, allowlisted facts pass; rejections never echo values."""

    def test_full_facts_parse(self) -> None:
        facts = guide.parse_facts(facts_json())

        self.assertEqual(facts["engine"], "ollama")
        self.assertEqual(facts["model"], "qwen3:8b")
        self.assertEqual(facts["remote"], "tailscale")
        self.assertEqual(facts["devices"], ("computer", "phone"))

    def test_minimal_facts_receive_documented_defaults(self) -> None:
        facts = guide.parse_facts(
            json.dumps({"engine": "ollama", "os": "linux", "service_manager": "systemd"})
        )

        self.assertIsNone(facts["model"])
        self.assertEqual(facts["ui"], "unknown")
        self.assertEqual(facts["remote"], "unknown")
        self.assertEqual(facts["devices"], ("computer",))
        self.assertEqual(facts["tools"], ())
        self.assertEqual(facts["declined"], ())

    def test_empty_devices_are_rejected(self) -> None:
        with self.assertRaises(guide.GuideError):
            guide.parse_facts(facts_json(devices=[]))

    def test_unknown_fields_are_rejected_without_echoing(self) -> None:
        with self.assertRaises(guide.GuideError) as caught:
            guide.parse_facts(facts_json(host="tower-1"))

        self.assertNotIn("tower-1", str(caught.exception))
        self.assertIn("Unknown facts fields", str(caught.exception))

    def test_duplicate_keys_do_not_silently_change_choices(self) -> None:
        with self.assertRaises(guide.GuideError):
            guide.parse_facts(facts_json()[:-1] + ', "remote":"none"}')

    def test_missing_required_fields_are_named(self) -> None:
        with self.assertRaises(guide.GuideError) as caught:
            guide.parse_facts(json.dumps({"engine": "ollama"}))

        self.assertIn("os", str(caught.exception))
        self.assertIn("service_manager", str(caught.exception))

    def test_bad_enums_and_shapes_are_rejected(self) -> None:
        cases = [
            facts_json(os="plan9"),
            facts_json(service_manager="cron"),
            facts_json(ui="smart-fridge"),
            facts_json(remote="http"),
            facts_json(devices="phone"),
            facts_json(tools=[{"name": "terminal"}]),
            facts_json(declined=["everything"]),
            facts_json(model=17),
            "[1, 2, 3]",
            "{not json",
            '{"engine": "ollama", "os": NaN, "service_manager": "systemd"}',
        ]

        for payload in cases:
            with self.subTest(payload=payload[:40]), self.assertRaises(guide.GuideError):
                guide.parse_facts(payload)

    def test_unsafe_identifiers_are_rejected_without_echoing(self) -> None:
        cases = [
            "sk-abcdefgh12345678",
            "https://evil.example/model",
            "../secrets",
            "C:\\models\\x",
            "model#tag",
            "evil`cmd`",
            "a\nb",
            "a//b",
            "e" * 65,
        ]

        for value in cases:
            with self.subTest(value=value[:20]), self.assertRaises(guide.GuideError) as caught:
                guide.parse_facts(facts_json(engine=value))

            self.assertNotIn(value[:8], str(caught.exception))

    def test_safe_identifiers_stay_allowed(self) -> None:
        for model in ("qwen3:8b", "org/model-name", "llama-3.1:70b-instruct_q4"):
            with self.subTest(model=model):
                facts = guide.parse_facts(facts_json(model=model))
                self.assertEqual(facts["model"], model)

    def test_error_messages_never_echo_private_values(self) -> None:
        cases = [
            facts_json(engine="sk-abcdefgh12345678"),
            facts_json(os="plan9"),
            facts_json(host="tower-1"),
            facts_json(model="https://evil.example/model"),
        ]

        for payload in cases:
            with self.subTest(payload=payload[:40]), self.assertRaises(guide.GuideError) as caught:
                guide.parse_facts(payload)

            message = str(caught.exception)

            self.assertNotIn("sk-", message)
            self.assertNotIn("plan9", message)
            self.assertNotIn("tower-1", message)
            self.assertNotIn("evil.example", message)


class GuideRendering(unittest.TestCase):
    """Content personalizes the setup, honors declines and never claims success."""

    def setUp(self) -> None:
        self.text = guide.render_guide(guide.parse_facts(facts_json()))

    def test_realistic_facts_render_personalized_sections(self) -> None:
        for expected in (
            "# My LLM Guide",
            "Engine: `ollama`",
            "Model: `qwen3:8b`",
            "Service management: systemd",
            "systemctl status UNIT",
            "connect through tailscale",
            "ollama pull MODEL_ID",
            "- terminal:",
            "docs/updates.md",
            "python3 -B -m lab.aftercare --symptom NAME",
            "restore the previous checkout",
            "confirm a real reply",
            "It is not proof that the",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, self.text)

        self.assertNotIn("://", self.text)
        self.assertNotIn("sk-", self.text)

    def test_every_service_manager_renders_directions(self) -> None:
        keywords = {
            "systemd": "systemctl",
            "launchd": "launchctl",
            "windows-service": "Restart-Service",
            "docker": "docker restart",
            "manual": "private setup notes",
            "unknown": "not recorded",
        }

        for manager, keyword in keywords.items():
            with self.subTest(manager=manager):
                facts = guide.parse_facts(facts_json(service_manager=manager))
                text = guide.render_guide(facts)

                self.assertIn("## Starting, stopping and restarting", text)
                self.assertIn(keyword, text)

    def test_every_known_engine_renders_model_steps(self) -> None:
        keywords = {
            "ollama": "ollama pull",
            "llama.cpp": "GGUF",
            "vllm": "launch command",
            "lmstudio": "model library",
            "text-generation-webui": "loader tab",
            "some-other-engine": "Consult the engine's documentation",
        }

        for engine, keyword in keywords.items():
            with self.subTest(engine=engine):
                facts = guide.parse_facts(facts_json(engine=engine))

                self.assertIn(keyword, guide.render_guide(facts))

    def test_declines_are_respected_independently(self) -> None:
        cases = [
            (
                ["remote-access"],
                "Away access is not part of this setup",
                "connect through tailscale",
            ),
            (["phone"], "Phone use was declined", "From your phone off the home network"),
            (["tools"], "Tool suggestions were declined", "- terminal:"),
            (["updates"], "Update guidance was declined", "Follow docs/updates.md"),
            (["service-management"], "Service management was declined", "systemctl"),
        ]

        for declined, expected, absent in cases:
            with self.subTest(declined=declined):
                text = guide.render_guide(guide.parse_facts(facts_json(declined=declined)))

                self.assertIn(expected, text)
                self.assertNotIn(absent, text)

    def test_interface_decline_is_independent(self) -> None:
        text = guide.render_guide(guide.parse_facts(facts_json(declined=["interface"])))
        self.assertNotIn("Open your chat interface", text)
        self.assertIn("connect through tailscale", text)

    def test_missing_setup_facts_stay_honest(self) -> None:
        facts = guide.parse_facts(
            facts_json(model=None, ui="unknown", remote="unknown", devices=["computer"])
        )
        text = guide.render_guide(facts)

        self.assertIn("Model: not recorded", text)
        self.assertIn("Confirm your preferred client before connecting", text)
        self.assertNotIn("phone", text)


class PrivateWriting(unittest.TestCase):
    """Writes stay outside Git, private by mode, and never overwrite."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.facts = self.root / "facts.json"
        self.out = self.root / "guide-out"
        self.facts.write_text(facts_json(), encoding="utf-8")

    def test_guide_is_private_by_mode_and_matches_render(self) -> None:
        guide.write_guide(self.facts, self.out)
        target = self.out / guide.GUIDE_FILENAME
        expected = guide.render_guide(guide.parse_facts(facts_json()))

        self.assertEqual(target.read_text(encoding="utf-8"), expected)
        if os.name != "nt":
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_existing_loose_folder_is_preserved(self) -> None:
        self.out.mkdir()
        self.out.chmod(0o755)
        with self.assertRaises(guide.GuideError):
            guide.write_guide(self.facts, self.out)
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o755)
        self.assertFalse((self.out / guide.GUIDE_FILENAME).exists())

    def test_never_overwrites_an_existing_guide(self) -> None:
        guide.write_guide(self.facts, self.out)
        target = self.out / guide.GUIDE_FILENAME
        first = target.read_text(encoding="utf-8")
        self.facts.write_text(facts_json(model="other-model"), encoding="utf-8")

        with self.assertRaises(guide.GuideError):
            guide.write_guide(self.facts, self.out)

        self.assertEqual(target.read_text(encoding="utf-8"), first)

    def test_git_checkout_locations_are_refused(self) -> None:
        repo = self.root / "repo"
        (repo / ".git").mkdir(parents=True)

        with self.assertRaises(guide.GuideError) as caught:
            guide.write_guide(self.facts, repo / "guide-out")

        self.assertIn("outside a Git checkout", str(caught.exception))
        self.assertFalse((repo / "guide-out").exists())

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlinked_locations_and_facts_are_refused(self) -> None:
        real = self.root / "real"
        real.mkdir()
        link = self.root / "link"
        os.symlink(real, link)

        with self.assertRaises(guide.GuideError):
            guide.write_guide(self.facts, link / "guide-out")

        self.assertFalse((real / "guide-out").exists())

        facts_link = self.root / "facts-link.json"
        os.symlink(self.facts, facts_link)

        with self.assertRaises(guide.GuideError):
            guide.write_guide(facts_link, self.out)

        self.assertFalse(self.out.exists())

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlinked_guide_file_is_not_replaced(self) -> None:
        self.out.mkdir()
        keep = self.root / "keep.txt"
        keep.write_text("keep me", encoding="utf-8")
        os.symlink(keep, self.out / guide.GUIDE_FILENAME)

        with self.assertRaises(guide.GuideError):
            guide.write_guide(self.facts, self.out)

        self.assertEqual(keep.read_text(encoding="utf-8"), "keep me")

    def test_oversized_facts_are_refused(self) -> None:
        big = self.root / "big.json"
        big.write_text("{" + " " * (guide.MAX_FACTS_BYTES + 1) + "}", encoding="utf-8")

        with self.assertRaises(guide.GuideError):
            guide.write_guide(big, self.out)

        self.assertFalse(self.out.exists())


class GuideCli(unittest.TestCase):
    """The CLI writes the guide only with both flags and prints no private values."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.facts = self.root / "facts.json"
        self.out = self.root / "guide-out"
        self.facts.write_text(facts_json(), encoding="utf-8")

    def run_cli(self, *args: str) -> str:
        """Run one aftercare invocation in-process and return its stdout."""

        argv = [
            "lab.aftercare",
            "--state",
            str(self.root / "state"),
            "--home",
            str(self.root / "home"),
            *args,
        ]
        output = io.StringIO()
        errors = io.StringIO()

        with (
            patch("sys.argv", argv),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            aftercare.main()

        return output.getvalue()

    def test_default_report_stays_read_only(self) -> None:
        report = json.loads(self.run_cli())

        self.assertEqual(report["mode"], "read-only")
        self.assertNotIn("guide", report)
        self.assertFalse(self.out.exists())

    def test_flags_require_each_other(self) -> None:
        with self.assertRaises(SystemExit) as exit_request:
            self.run_cli("--facts", str(self.facts))

        self.assertEqual(exit_request.exception.code, 2)

        with self.assertRaises(SystemExit):
            self.run_cli("--write-guide", str(self.out))

        self.assertFalse(self.out.exists())

    def test_guide_written_and_reported_without_private_values(self) -> None:
        stdout = self.run_cli("--facts", str(self.facts), "--write-guide", str(self.out))
        report = json.loads(stdout)

        self.assertTrue((self.out / guide.GUIDE_FILENAME).is_file())
        self.assertEqual(report["guide"], {"written": True, "file": guide.GUIDE_FILENAME})
        self.assertEqual(report["mode"], "write-guide")

        for private in (str(self.facts), str(self.out), "qwen3:8b", "tailscale"):
            self.assertNotIn(private, stdout)

    def test_invalid_facts_abort_before_writing(self) -> None:
        self.facts.write_text('{"engine": "ollama"}', encoding="utf-8")

        with self.assertRaises(SystemExit) as exit_request:
            self.run_cli("--facts", str(self.facts), "--write-guide", str(self.out))

        self.assertEqual(exit_request.exception.code, 2)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
