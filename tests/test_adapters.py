"""Offline contract tests for the v1 adapter API, registry and references."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from lab.adapters import Basalt, OpenCode, Qwen4, Registry, builtin_registry
from lab.evaluate import extract


class FakeResponse:
    """Minimal HTTP response double with a fixed status and body."""

    def __init__(self, status: int, body: bytes = b"{}") -> None:
        self.status = status
        self.body = body

    def read(self) -> bytes:
        return self.body


class FakeModel:
    """Replacement model adapter for registry routing tests."""

    api_version = 1

    def __init__(
        self, id: str = "basalt/fake", engine: str = "basalt", alias: str = "fake"
    ) -> None:
        self.id = id
        self.engine = engine
        self.alias = alias

    def prepare(self, request: dict) -> dict:
        return dict(request, model=self.alias)

    def validate(self, response: dict) -> dict:
        if response.get("model", self.alias) != self.alias:
            raise ValueError("identity mismatch")

        return response


class FakeEngine:
    """Replacement engine answering locally without network access."""

    api_version = 1

    def __init__(self, id: str = "basalt") -> None:
        self.id = id
        self.payloads: list[dict] = []

    def complete(self, payload: dict) -> dict:
        self.payloads.append(payload)
        return {"model": payload["model"], "choices": [{"message": {"content": "ok"}}]}


class FakeClient:
    """Replacement client returning a deterministic answer."""

    api_version = 1
    id = "opencode"

    def run(self, prompt: str, folder: Path) -> str:
        return "fake:" + prompt


def fake_registry() -> tuple[Registry, FakeEngine]:
    """Build a registry wired with replacement adapters only."""
    engine = FakeEngine()
    registry = Registry()
    registry.register_model(FakeModel())
    registry.register_engine(engine)
    registry.register_client(FakeClient())

    return registry, engine


def private_key(home: Path, text: str = "test-key") -> Path:
    """Create the default managed key location with safe permissions."""
    key = home / ".local/share/basalt-local/api.key"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(text)
    key.chmod(0o600)

    return key


class ReferenceAdapterTests(unittest.TestCase):
    def test_reference_adapters_declare_version_one(self) -> None:
        for adapter in (Qwen4(), Basalt(), OpenCode()):
            self.assertEqual(adapter.api_version, 1)

    def test_prepare_adds_alias_without_mutating_input(self) -> None:
        request = {"messages": [{"role": "user", "content": "hi"}]}
        prepared = Qwen4().prepare(request)

        self.assertEqual(prepared, dict(request, model="qwen4"))
        self.assertNotIn("model", request)

        with self.assertRaises(ValueError):
            Qwen4().prepare({"model": "other"})

    def test_validate_checks_identity_and_choices(self) -> None:
        adapter = Qwen4()
        response = {"model": "qwen4", "choices": [{"message": {}}]}

        self.assertEqual(adapter.validate(response), response)
        self.assertEqual(
            adapter.validate({"choices": [{"message": {}}]}), {"choices": [{"message": {}}]}
        )

        for bad in (
            {"model": "other", "choices": [{"message": {}}]},
            {"model": "qwen4", "choices": []},
            {"model": "qwen4"},
        ):
            with self.assertRaises(ValueError):
                adapter.validate(bad)


class RegistryTests(unittest.TestCase):
    def test_duplicate_registrations_fail_closed(self) -> None:
        registry = Registry()
        registry.register_model(Qwen4())
        registry.register_engine(Basalt())
        registry.register_client(OpenCode())

        for add in (
            lambda: registry.register_model(Qwen4()),
            lambda: registry.register_engine(Basalt()),
            lambda: registry.register_client(OpenCode()),
        ):
            with self.assertRaises(ValueError):
                add()

    def test_unsupported_version_or_incomplete_adapter_rejected(self) -> None:
        class Stale:
            api_version = 2
            id = "basalt/stale"
            engine = "basalt"
            alias = "stale"

            def prepare(self, request: dict) -> dict:
                return request

            def validate(self, response: dict) -> dict:
                return response

        class Incomplete:
            api_version = 1
            id = "basalt/incomplete"

        registry = Registry()

        invalid_version = FakeModel()
        invalid_version.api_version = True

        for adapter in (Stale(), invalid_version, FakeModel(id=""), Incomplete()):
            with self.assertRaises(ValueError):
                registry.register_model(adapter)

        with self.assertRaises(ValueError):
            registry.register_engine(Incomplete())

    def test_complete_routes_through_registered_adapters(self) -> None:
        registry, engine = fake_registry()
        profile = {"id": "basalt/fake", "engine": "basalt", "status": "reference"}

        result = registry.complete(profile, {"messages": []})

        self.assertEqual(engine.payloads, [{"messages": [], "model": "fake"}])
        self.assertEqual(result["choices"][0]["message"]["content"], "ok")
        self.assertEqual(registry.client("opencode").run("q", Path(".")), "fake:q")

        with self.assertRaises(ValueError):
            registry.client("unknown")

    def test_simulated_and_planned_never_execute(self) -> None:
        registry, engine = fake_registry()

        for status in ("simulated", "planned", "unknown"):
            profile = {"id": "basalt/fake", "engine": "basalt", "status": status}

            with self.assertRaises(ValueError):
                registry.complete(profile, {"messages": []})

        self.assertEqual(engine.payloads, [])

    def test_missing_or_inconsistent_bindings_fail_closed(self) -> None:
        registry, engine = fake_registry()
        profiles = [
            {"id": "basalt/unknown", "engine": "basalt", "status": "reference"},
            {"id": "basalt/fake", "engine": "other", "status": "reference"},
            {"id": "basalt/fake", "engine": "basalt"},
            {"id": "basalt/fake", "status": "reference"},
            "not-a-profile",
        ]

        for profile in profiles:
            with self.assertRaises(ValueError):
                registry.complete(profile, {"messages": []})

        with self.assertRaises(ValueError):
            registry.complete({"id": "basalt/fake", "engine": "basalt", "status": "reference"}, [])

        self.assertEqual(engine.payloads, [])

        registry.register_model(FakeModel(id="basalt/twin", engine="alpha", alias="twin"))
        registry.register_engine(FakeEngine(id="beta"))
        twin = {"id": "basalt/twin", "engine": "beta", "status": "experimental"}

        with self.assertRaises(ValueError):
            registry.complete(twin, {})

    def test_describe_reports_safe_capabilities(self) -> None:
        registry = builtin_registry()
        profile = {
            "id": "basalt/qwen4",
            "engine": "basalt",
            "status": "reference",
            "roles": ["coding", "chat"],
            "context": 262144,
        }
        info = registry.describe(profile)

        self.assertEqual(info["alias"], "qwen4")
        self.assertTrue(info["executable"])
        self.assertEqual(info["roles"], ["coding", "chat"])
        self.assertEqual(info["context"], 262144)

        text = json.dumps(info)

        for forbidden in ("key", "127.0.0.1", str(Path.home())):
            self.assertNotIn(forbidden, text)

    def test_describe_flags_unregistered_and_non_executable(self) -> None:
        registry = builtin_registry()
        ghost = registry.describe({"id": "basalt/ghost", "engine": "basalt", "status": "planned"})

        self.assertFalse(ghost["executable"])
        self.assertIsNone(ghost["alias"])

        simulated = {
            "id": "basalt/qwen4",
            "engine": "basalt",
            "status": "simulated",
        }
        self.assertFalse(registry.describe(simulated)["executable"])

        with self.assertRaises(ValueError):
            registry.describe({"id": "basalt/qwen4", "engine": "basalt"})

    def test_factory_returns_independent_registries(self) -> None:
        first = builtin_registry()
        second = builtin_registry()

        self.assertIsInstance(first.client("opencode"), OpenCode)

        with self.assertRaises(ValueError):
            second.register_model(Qwen4())


class BasaltKeyTests(unittest.TestCase):
    def test_default_and_profile_locations(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            key = private_key(home)

            self.assertEqual(Basalt.key_path(home), key)

            custom = home / "private/service.key"
            custom.parent.mkdir()
            custom.write_text("test-key")
            custom.chmod(0o600)
            profile = home / ".config/local-llm-lab"
            profile.mkdir(parents=True)
            (profile / "server.json").write_text(json.dumps({"key_file": str(custom)}))

            self.assertEqual(Basalt.key_path(home), custom)

    def test_rejects_relative_missing_or_public_keys(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            key = private_key(home)
            profile = home / ".config/local-llm-lab"
            profile.mkdir(parents=True)
            settings = profile / "server.json"

            settings.write_text(json.dumps({"key_file": "relative.key"}))

            with self.assertRaises(ValueError):
                Basalt.key_path(home)

            settings.write_text(json.dumps({"key_file": str(key)}))
            key.chmod(0o644)

            with self.assertRaises(ValueError) as caught:
                Basalt.key_path(home)

            self.assertNotIn(str(key), str(caught.exception))

            key.chmod(0o600)
            key.unlink()

            with self.assertRaises(ValueError) as missing:
                Basalt.key_path(home)

            self.assertNotIn("test-key", str(missing.exception))


class BasaltHttpTests(unittest.TestCase):
    def test_complete_posts_loopback_with_managed_key(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            private_key(home)
            body = json.dumps({"model": "qwen4", "choices": [{"message": {}}]}).encode()
            connection = MagicMock()
            connection.getresponse.return_value = FakeResponse(200, body)

            with patch("http.client.HTTPConnection", return_value=connection) as factory:
                result = Basalt(home).complete({"model": "qwen4", "messages": []})

            factory.assert_called_once_with("127.0.0.1", 18730, timeout=120)
            method, path, payload = connection.request.call_args.args
            headers = connection.request.call_args.kwargs["headers"]
            connection.close.assert_called_once_with()

        self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
        self.assertEqual(json.loads(payload), {"model": "qwen4", "messages": []})
        self.assertEqual(headers["Authorization"], "Bearer test-key")
        self.assertEqual(result["model"], "qwen4")

    def test_failure_status_never_leaks_the_key(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            private_key(home)
            connection = MagicMock()
            connection.getresponse.return_value = FakeResponse(500)

            with patch("http.client.HTTPConnection", return_value=connection):
                with self.assertRaises(ValueError) as caught:
                    Basalt(home).complete({"model": "qwen4"})

            connection.close.assert_called_once()

        self.assertIn("500", str(caught.exception))
        self.assertNotIn("test-key", str(caught.exception))

    def test_empty_key_is_rejected_before_contact(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            private_key(home, "")

            with patch("http.client.HTTPConnection") as factory:
                with self.assertRaises(ValueError):
                    Basalt(home).complete({"model": "qwen4"})

            factory.assert_not_called()


class OpenCodeTests(unittest.TestCase):
    def test_archived_run_preserves_evidence_for_the_evaluator(self) -> None:
        events = [
            {"type": "text", "part": {"text": "draft", "messageID": "a"}},
            {"type": "tool_use"},
            {"type": "text", "part": {"text": "final", "messageID": "b"}},
        ]
        completed = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="\n".join(map(json.dumps, events)), stderr=""
        )

        with tempfile.TemporaryDirectory() as folder:
            with patch("subprocess.run", return_value=completed) as run:
                answer = OpenCode().run("Solve it.", Path(folder))

            command = run.call_args.args[0]
            options = run.call_args.kwargs

        self.assertEqual(answer, completed.stdout)
        self.assertEqual(extract(answer), "final")
        self.assertEqual(
            command[:6], ["opencode", "--standalone", "run", "--archived", "--format", "json"]
        )
        self.assertEqual(command[6:8], ["--title", "Synthetic coding evaluation"])
        self.assertEqual(command[8], "Solve it.")
        self.assertEqual(options["cwd"], Path(folder))
        self.assertEqual(options["timeout"], 240)
        self.assertTrue(options["check"])
        self.assertTrue(options["capture_output"])
        self.assertTrue(options["text"])

    def test_error_events_and_failed_runs_propagate(self) -> None:
        failed = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps({"type": "error"}), stderr=""
        )

        with patch("subprocess.run", return_value=failed):
            with self.assertRaises(ValueError):
                extract(OpenCode().run("x", Path(".")))

        with patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "opencode")):
            with self.assertRaises(subprocess.CalledProcessError):
                extract(OpenCode().run("x", Path(".")))


if __name__ == "__main__":
    unittest.main()
