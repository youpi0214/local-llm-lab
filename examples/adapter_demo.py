"""Run adapter API v1 end to end in memory without contacting a provider."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.adapters import Registry


class DemoModel:
    """Translate an input into the wire alias required by the demo engine."""

    api_version = 1
    id = "example/tiny"
    engine = "example"
    alias = "tiny"

    def prepare(self, request: dict) -> dict:
        """Reject alternate model selections before any transport runs."""

        if request.get("model", self.alias) != self.alias:
            raise ValueError("Unexpected model")

        return dict(request, model=self.alias)

    def validate(self, response: dict) -> dict:
        """Validate the returned alias before exposing model output."""

        if response.get("model") != self.alias:
            raise ValueError("Unexpected response model")

        return response


class DemoEngine:
    """Return one constant reply in memory instead of doing inference."""

    api_version = 1
    id = "example"

    def complete(self, payload: dict) -> dict:
        """Demonstrate the model-to-engine boundary without echoing user input."""

        return {"model": payload["model"], "choices": [{"message": {"content": "demo"}}]}


def main() -> None:
    """Register a pair only for this process and run a synthetic contract test."""

    registry = Registry()
    registry.register_model(DemoModel())
    registry.register_engine(DemoEngine())

    profile = {"id": "example/tiny", "engine": "example", "status": "experimental"}
    request = {"messages": [{"role": "user", "content": "Hello"}]}
    reply = registry.complete(profile, request)

    print(
        json.dumps({"simulated": True, "alias": reply["model"], "choices": len(reply["choices"])})
    )


if __name__ == "__main__":
    main()
