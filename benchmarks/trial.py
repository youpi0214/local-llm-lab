"""Run one cold Basalt trial using a temporary, owned loopback server."""

import argparse
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import replay

DATA = Path.home() / ".local/share/basalt-local"
CONFIG = Path(__file__).resolve().parents[1] / "configs/basalt.json"

OUT_OF_MEMORY = 42
TRANSIENT_ERROR = 75


def prepare_config(folder: Path, kv: str, drafter: str) -> int:
    """Use an independent port and leave the installed service config untouched."""
    config = json.loads(CONFIG.read_text())
    model = config["models"][0]
    model.update(model=str(DATA / model["model"]), vision="off", kv=kv, drafter=drafter)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    config["server"].update(port=port, host="127.0.0.1")
    (folder / "trial.json").write_text(json.dumps(config, indent=2))

    return port


def shutdown(process):
    if process.poll() is not None:
        return

    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


@contextmanager
def server(folder, key):
    keyfile = folder / "trial.key"
    keyfile.write_text(key)

    command = [
        "bin/basalt",
        "serve",
        "--config",
        str(folder / "trial.json"),
        "--api-key-file",
        str(keyfile),
        "--image-remote-only",
        "--min-free-vram-mib",
        "12000",
    ]

    try:
        with (folder / "server.log").open("wb") as log:
            process = subprocess.Popen(
                command, cwd=DATA / "runtime", stdout=log, stderr=log
            )
            try:
                yield process
            finally:
                shutdown(process)
    finally:
        keyfile.unlink(missing_ok=True)


class Client:
    def __init__(self, port, key):
        self.port = port
        self.headers = {
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        }

    @contextmanager
    def request(self, path, body=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=600 if body else 3
        )
        try:
            method = "POST" if body else "GET"
            connection.request(method, path, body, self.headers)
            with connection.getresponse() as response:
                yield response
        finally:
            connection.close()

    def ready(self):
        with self.request("/health") as response:
            if response.status != 200 or not json.load(response).get("loaded"):
                return False

        with self.request("/v1/models") as response:
            return response.status == 200 and any(
                model["id"] == "qwen4" for model in json.load(response)["data"]
            )


def wait_for_model(client, process, folder):
    deadline = time.monotonic() + 160

    while time.monotonic() < deadline:
        if process.poll() is not None:
            log = (folder / "server.log").read_text(errors="replace").lower()
            signs = (
                "out of memory",
                "cuda_error_out_of_memory",
                "cudaerrormemoryallocation",
            )
            return (
                OUT_OF_MEMORY if any(sign in log for sign in signs) else TRANSIENT_ERROR
            )

        try:
            if client.ready():
                return 0
        except (OSError, http.client.HTTPException):
            # The socket may not exist while the engine initializes.
            pass

        time.sleep(1)

    return TRANSIENT_ERROR


def track_progress(stream, marker):
    """Signal actual stream activity to the stall watchdog."""
    last_update = 0

    for line in stream:
        if time.monotonic() - last_update > 2:
            marker.touch()
            last_update = time.monotonic()
        yield line


def run(case, kv, drafter):
    folder = Path(os.environ["JOB_DIR"])
    port = prepare_config(folder, kv, drafter)
    key = secrets.token_urlsafe(40)
    client = Client(port, key)

    payload = json.dumps(replay.payload(case)).encode()
    started = time.monotonic()

    with server(folder, key) as process:
        failure = wait_for_model(client, process, folder)
        if failure:
            return failure

        ready = time.monotonic()
        with client.request("/v1/chat/completions", payload) as stream:
            if stream.status != 200:
                if b"out of memory" in stream.read().lower():
                    return OUT_OF_MEMORY
                return TRANSIENT_ERROR if stream.status >= 500 else 1

            lines = track_progress(stream, folder / "progress")
            report = replay.score(case, lines, ready)

        report.update(
            kv=kv,
            drafter=drafter,
            case=case,
            load_s=ready - started,
            elapsed_s=time.monotonic() - started,
        )

    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=int, choices=[0, 1, 2])
    parser.add_argument("kv", choices=["int8", "nvfp4"])
    parser.add_argument("drafter", choices=["mtp", "dflash2"])
    options = parser.parse_args()

    try:
        sys.exit(run(**vars(options)))
    except (ConnectionError, TimeoutError, http.client.HTTPException):
        sys.exit(TRANSIENT_ERROR)
