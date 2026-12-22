"""Exercise a disposable OpenCode client and ACP session with a mock loopback provider."""

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.deploy import Client, encoded

PROFILE = {
    "model": "fixture/demo",
    "default_agent": "lead",
    "update": "disable",
    "share": "disabled",
    "agents": {"lead": {"mode": "primary", "model": "fixture/demo"}},
    "providers": {
        "fixture": {
            "name": "Offline fixture",
            "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": "http://127.0.0.1:1/v1"},
            "models": {"demo": {"modelID": "demo", "name": "Demo"}},
        }
    },
}


class Fixture(BaseHTTPRequestHandler):
    """Answer a synthetic OpenAI-compatible stream using fixed data."""

    def log_message(self, format: str, *args: object) -> None:
        """Keep request data out of CI logs."""

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/v1/chat/completions" or request["model"] != "demo":
            self.send_error(400)
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        for delta, reason in [({"role": "assistant", "content": "LAB_OK"}, None), ({}, "stop")]:
            event = {
                "id": "fixture",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "demo",
                "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
            }
            self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")

        self.wfile.write(b"data: [DONE]\n\n")


def environment(home: Path) -> dict[str, str]:
    """Use temporary user directories and keep credentials out of the subprocess."""

    keep = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    for key in ("HOME", "USERPROFILE", "TMPDIR", "TEMP", "TMP"):
        env[key] = str(home)

    for key, directory in {
        "XDG_CONFIG_HOME": ".config",
        "XDG_CACHE_HOME": ".cache",
        "XDG_DATA_HOME": ".local/share",
        "XDG_STATE_HOME": ".local/state",
        "APPDATA": "Roaming",
        "LOCALAPPDATA": "Local",
    }.items():
        env[key] = str(home / directory)

    env.update(OPENCODE_DISABLE_AUTOUPDATE="1", PYTHONUTF8="1")
    return env


def read_messages(process: subprocess.Popen, messages: queue.Queue) -> None:
    """Read pipes on a thread because Windows select only accepts sockets."""

    try:
        for line in process.stdout:
            messages.put(json.loads(line))
    finally:
        messages.put(None)


def exchange(process: subprocess.Popen, messages: queue.Queue, method: str, params: dict) -> dict:
    """Send a request, ignoring unrelated notifications."""

    number = {"initialize": 1, "session/new": 2, "session/prompt": 3}[method]
    delivered = False
    request = {"jsonrpc": "2.0", "method": method, "params": params, "id": number}
    process.stdin.write(json.dumps(request) + "\n")
    process.stdin.flush()

    for _ in range(32):
        reply = messages.get(timeout=45)
        if reply is None:
            raise RuntimeError("ACP closed before " + method)
        if reply.get("method") == "session/update":
            update = reply["params"]["update"]
            if update.get("sessionUpdate") == "agent_message_chunk":
                delivered |= "LAB_OK" in update["content"].get("text", "")

        if reply.get("id") == number:
            if method == "session/prompt" and not delivered:
                raise RuntimeError("No ACP response from the fixture")
            if not isinstance(reply.get("result"), dict):
                raise RuntimeError("ACP rejected " + method)
            return reply["result"]

    raise RuntimeError("Too many unrelated ACP messages")


def check_acp(executable: str, folder: Path, env: dict[str, str]) -> None:
    """Verify ACP v1 negotiation and session creation, then send a fixture prompt."""

    with subprocess.Popen(
        [executable, "acp"],
        cwd=folder,
        env=env,
        text=True,
        encoding="utf-8",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        messages = queue.Queue()
        reader = threading.Thread(target=read_messages, args=(process, messages), daemon=True)
        reader.start()

        try:
            info = exchange(
                process, messages, "initialize", {"protocolVersion": 1, "clientCapabilities": {}}
            )
            if info.get("protocolVersion") != 1:
                raise RuntimeError("Unexpected ACP version")

            session = exchange(
                process, messages, "session/new", {"cwd": str(folder), "mcpServers": []}
            )
            if not session.get("sessionId"):
                raise RuntimeError("Expected an ACP session")

            options = {option["id"]: option["currentValue"] for option in session["configOptions"]}
            if options.get("model") != "fixture/demo" or options.get("mode") != "lead":
                raise RuntimeError("ACP did not select the isolated model and agent")

            result = exchange(
                process,
                messages,
                "session/prompt",
                {
                    "sessionId": session["sessionId"],
                    "prompt": [{"type": "text", "text": "[local] Say LAB_OK."}],
                },
            )
            if result.get("stopReason") != "end_turn":
                raise RuntimeError("Unexpected ACP finish")
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            reader.join(timeout=3)


def check_client(executable: str, home: Path) -> None:
    """Install and restore only a newly created synthetic configuration."""

    env = environment(home)
    project = home / "project space"
    project.mkdir()
    client = Client(home)
    client.cfg.mkdir(parents=True)
    config = client.paths["config"]
    original = encoded(PROFILE)
    config.write_bytes(original)

    client.deploy()
    client.deploy(True)
    client.check()
    client.deploy(True)

    try:
        for argv in (
            [sys.executable, str(client.paths["cli"]), "status"],
            [executable, "--version"],
        ):
            subprocess.run(argv, cwd=project, env=env, check=True, capture_output=True, timeout=20)
        reply = subprocess.run(
            [
                executable,
                "--standalone",
                "run",
                "--archived",
                "--model",
                "fixture/demo",
                "--format",
                "json",
                "[local] Say LAB_OK.",
            ],
            cwd=project,
            env=env,
            capture_output=True,
            timeout=45,
            check=True,
        )
        if not any(
            json.loads(line).get("part", {}).get("text") == "LAB_OK"
            for line in reply.stdout.splitlines()
        ):
            raise RuntimeError("No CLI reply from the fixture")

        check_acp(executable, project, env)
        events = home / ".local/state/oc-hybrid/events.jsonl"
        rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
        finishes = [row for row in rows if row["event"] == "finish"]
        if len(finishes) != 2 or any(
            row["calls"] or row["model"] != "fixture/demo" for row in finishes
        ):
            raise RuntimeError("Expected two completed local routing traces")
    finally:
        client.check(rollback=True)

    if config.read_bytes() != original or client.plugin.exists():
        raise RuntimeError("Rollback did not restore the original client")


def cleanup(profile: tempfile.TemporaryDirectory) -> None:
    """Allow Windows to release native libraries after OpenCode exits."""

    for attempt in range(11):
        try:
            profile.cleanup()
            return
        except PermissionError:
            if os.name != "nt" or attempt == 10:
                raise
            time.sleep(0.5)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path)
    args = parser.parse_args()
    binary = str(args.binary.resolve()) if args.binary else shutil.which("opencode")
    if not binary:
        sys.exit("Install the supported OpenCode CLI or add it to PATH.")

    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        PROFILE["providers"]["fixture"]["settings"]["baseURL"] = (
            f"http://127.0.0.1:{server.server_port}/v1"
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            profile = tempfile.TemporaryDirectory(prefix="lab-client-")
            try:
                check_client(binary, Path(profile.name).resolve())
            finally:
                cleanup(profile)

            print("OpenCode terminal, ACP prompt, rollback and cleanup passed.")
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
