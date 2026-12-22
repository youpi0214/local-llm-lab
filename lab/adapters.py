"""Versioned model, engine and client contracts with explicit local bindings."""

import http.client
import json
import subprocess
from pathlib import Path
from typing import Protocol

API_VERSION = 1
HOST = "127.0.0.1"
PORT = 18730
TIMEOUT_SECONDS = 120
CLIENT_TIMEOUT_SECONDS = 240
EXECUTABLE_STATUSES = frozenset({"reference", "experimental"})


class ModelAdapter(Protocol):
    """Contract for one catalog model bound to a single engine."""

    api_version: int
    id: str
    engine: str
    alias: str

    def prepare(self, request: dict) -> dict:
        """Return the request with this model selected."""

        ...

    def validate(self, response: dict) -> dict:
        """Check identity and choice structure, then return the response."""

        ...


class EngineAdapter(Protocol):
    """Contract for one inference engine transport."""

    api_version: int
    id: str

    def complete(self, payload: dict) -> dict:
        """Send one completion request and return the parsed response."""

        ...


class ClientAdapter(Protocol):
    """Contract for one agent client run inside a disposable folder."""

    api_version: int
    id: str

    def run(self, prompt: str, folder: Path) -> str:
        """Return the JSON-lines transcript including the session ID."""

        ...


class Qwen4:
    """Model adapter for the pinned Qwen4 alias behind the Basalt engine."""

    api_version = API_VERSION
    id = "basalt/qwen4"
    engine = "basalt"
    alias = "qwen4"

    def prepare(self, request: dict) -> dict:
        """Add the stable alias without overriding a different selection."""

        selected = request.get("model")

        if selected not in (None, self.alias):
            raise ValueError("Request selects a different model")

        return dict(request, model=self.alias)

    def validate(self, response: dict) -> dict:
        """Require matching model identity when present and usable choices."""

        if response.get("model", self.alias) != self.alias:
            raise ValueError("Response model differs from the pinned alias")

        choices = response.get("choices")

        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ValueError("Response has no choices")

        if not isinstance(choices[0].get("message"), dict):
            raise ValueError("Response has no message")

        return response


class Basalt:
    """Engine adapter for the loopback Basalt service and its managed key."""

    api_version = API_VERSION
    id = "basalt"

    def __init__(self, home: Path | None = None) -> None:
        self.home = Path.home() if home is None else home

    @staticmethod
    def key_path(home: Path) -> Path:
        """Resolve the managed service key without exposing its location."""

        profile = home / ".config/local-llm-lab/server.json"
        key = home / ".local/share/basalt-local/api.key"

        if profile.exists():
            key = Path(json.loads(profile.read_text())["key_file"]).expanduser()

            if not key.is_absolute():
                raise ValueError("Use an absolute service key path")

        if not key.is_file() or key.stat().st_mode & 0o077:
            raise ValueError("Missing or insufficiently private key")

        return key

    def complete(self, payload: dict) -> dict:
        """POST one chat completion over loopback with the managed key."""

        key = self.key_path(self.home).read_text().strip()

        if not key:
            raise ValueError("Service key is empty")

        headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
        connection = http.client.HTTPConnection(HOST, PORT, timeout=TIMEOUT_SECONDS)

        try:
            connection.request("POST", "/v1/chat/completions", json.dumps(payload), headers=headers)
            response = connection.getresponse()

            if response.status != 200:
                # Report the status only; a response body may echo request details.
                raise ValueError(f"Basalt service returned status {response.status}")

            return json.load(response)
        finally:
            connection.close()


class OpenCode:
    """Client adapter preserving the archived standalone OpenCode run."""

    api_version = API_VERSION
    id = "opencode"

    def run(self, prompt: str, folder: Path) -> str:
        """Run one archived turn and preserve its routing evidence."""

        result = subprocess.run(
            [
                "opencode",
                "--standalone",
                "run",
                "--archived",
                "--format",
                "json",
                "--title",
                "Synthetic coding evaluation",
                prompt,
            ],
            cwd=folder,
            timeout=CLIENT_TIMEOUT_SECONDS,
            capture_output=True,
            text=True,
            check=True,
        )

        return result.stdout


def _require_version(adapter: object, kind: str) -> None:
    """Accept only adapters declaring the current public API version."""

    version = getattr(adapter, "api_version", None)

    if type(version) is not int or version != API_VERSION:
        raise ValueError(f"Unsupported {kind} API version")


def _require_text(adapter: object, names: tuple[str, ...], kind: str) -> None:
    """Reject adapters whose identity fields are missing or empty."""

    for name in names:
        value = getattr(adapter, name, None)

        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Invalid {kind} binding: missing {name}")


def _require_methods(adapter: object, names: tuple[str, ...], kind: str) -> None:
    """Reject adapters whose required behavior is missing before binding."""

    for name in names:
        if not callable(getattr(adapter, name, None)):
            raise ValueError(f"Invalid {kind} binding: missing {name}")


def _require_profile(profile: object) -> None:
    """Require the catalog identity fields used for every binding."""

    if not isinstance(profile, dict):
        raise ValueError("Expected a catalog profile object")

    for field in ("id", "engine", "status"):
        value = profile.get(field)

        if not isinstance(value, str) or not value.strip():
            raise ValueError("Profile is missing " + field)


class Registry:
    """Explicit binding of catalog profiles to reviewed adapters."""

    def __init__(self) -> None:
        self._models: dict[str, ModelAdapter] = {}
        self._engines: dict[str, EngineAdapter] = {}
        self._clients: dict[str, ClientAdapter] = {}

    def register_model(self, adapter: ModelAdapter) -> None:
        """Add one model adapter and reject duplicates or bad bindings."""

        _require_version(adapter, "model")
        _require_text(adapter, ("id", "engine", "alias"), "model")
        _require_methods(adapter, ("prepare", "validate"), "model")

        if adapter.id in self._models:
            raise ValueError("Duplicate model registration: " + adapter.id)

        self._models[adapter.id] = adapter

    def register_engine(self, adapter: EngineAdapter) -> None:
        """Add one engine adapter and reject duplicates or bad bindings."""

        _require_version(adapter, "engine")
        _require_text(adapter, ("id",), "engine")
        _require_methods(adapter, ("complete",), "engine")

        if adapter.id in self._engines:
            raise ValueError("Duplicate engine registration: " + adapter.id)

        self._engines[adapter.id] = adapter

    def register_client(self, adapter: ClientAdapter) -> None:
        """Add one client adapter and reject duplicates or bad bindings."""

        _require_version(adapter, "client")
        _require_text(adapter, ("id",), "client")
        _require_methods(adapter, ("run",), "client")

        if adapter.id in self._clients:
            raise ValueError("Duplicate client registration: " + adapter.id)

        self._clients[adapter.id] = adapter

    def _binding(self, profile: dict) -> tuple[ModelAdapter, EngineAdapter]:
        """Resolve a consistent executable model/engine pair or fail closed."""

        _require_profile(profile)
        status = profile["status"]

        if status not in EXECUTABLE_STATUSES:
            raise ValueError("Status cannot execute: " + status)

        model = self._models.get(profile["id"])

        if model is None:
            raise ValueError("No registered model: " + profile["id"])

        engine = self._engines.get(profile["engine"])

        if engine is None:
            raise ValueError("No registered engine: " + profile["engine"])

        if model.engine != profile["engine"]:
            raise ValueError("Model and profile engines differ")

        return model, engine

    def complete(self, profile: dict, request: dict) -> dict:
        """Execute one catalog profile through its bound engine adapters."""

        if not isinstance(request, dict):
            raise ValueError("Expected a request object")

        model, engine = self._binding(profile)
        payload = model.prepare(request)

        if not isinstance(payload, dict) or payload.get("model") != model.alias:
            raise ValueError("Adapter must select its registered alias")

        response = engine.complete(payload)
        if not isinstance(response, dict):
            raise ValueError("Expected an engine response object")

        validated = model.validate(response)
        if not isinstance(validated, dict):
            raise ValueError("Expected a validated response object")

        return validated

    def client_ids(self) -> list[str]:
        """List registered client identifiers without launching them."""

        return sorted(self._clients)

    def client(self, name: str) -> ClientAdapter:
        """Return the registered client with this id."""

        adapter = self._clients.get(name)

        if adapter is None:
            raise ValueError("No registered client: " + str(name))

        return adapter

    def describe(self, profile: dict) -> dict:
        """Report safe capability metadata without secrets or endpoints."""

        _require_profile(profile)
        model = self._models.get(profile["id"])
        engine = self._engines.get(profile["engine"])
        bound = model is not None and engine is not None and model.engine == profile["engine"]
        roles = profile.get("roles")
        context = profile.get("context")

        return dict(
            id=profile["id"],
            engine=profile["engine"],
            status=profile["status"],
            alias=model.alias if bound else None,
            context=context if type(context) is int else None,
            roles=roles if isinstance(roles, list) else [],
            executable=bound and profile["status"] in EXECUTABLE_STATUSES,
        )


def builtin_registry() -> Registry:
    """Build the reviewed registry with the reference adapters only."""

    registry = Registry()
    registry.register_engine(Basalt())
    registry.register_model(Qwen4())
    registry.register_client(OpenCode())

    return registry
