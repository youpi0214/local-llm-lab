"""Score small synthetic OpenCode tasks without running answers on the host."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from .deploy import Client, checked_json
from .fixtures import CASES, Exercise


def score(case: Exercise, answer: str) -> str:
    """Compare actual program output to fixed examples inside a disposable Linux sandbox."""

    if not answer.strip() or len(answer.encode()) > 16000:
        return "invalid-answer"

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        (path / "answer").write_text(answer)
        (path / case.filename).write_text(case.harness.replace("@", answer))
        command = [
            "/usr/bin/prlimit",
            "--cpu=5",
            *(["--data=536870912"] if case.command[0] == "/usr/bin/python3" else []),
            "--fsize=65536",
            "--core=0",
            "--nofile=128",
            "--",
            "/usr/bin/bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--setenv",
            "PATH",
            "/usr/bin",
            "--setenv",
            "HOME",
            "/tmp",
            "--ro-bind",
            "/usr",
            "/usr",
            "--symlink",
            "usr/lib",
            "/lib",
            "--symlink",
            "usr/lib",
            "/lib64",
            "--symlink",
            "usr/bin",
            "/bin",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--size",
            "67108864",
            "--tmpfs",
            "/tmp",
            "--ro-bind",
            folder,
            "/case",
            "--chdir",
            "/tmp",
            "--",
            *case.command,
        ]

        with tempfile.TemporaryFile() as out:
            result = subprocess.run(
                command,
                stdout=out,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=12,
                check=False,
            )
            out.seek(0)
            output = out.read().decode(errors="replace")

    if result.returncode:
        return "execution-error"

    return "pass" if output.split() == case.expected.split() else "wrong-output"


def extract(transcript: str) -> str:
    """Accept a single fenced solution or plain source."""

    chunks = []
    message = None

    for line in transcript.splitlines():
        event = json.loads(line)

        if event["type"] == "error":
            raise ValueError("OpenCode error")

        if event["type"] == "tool_use":
            chunks.clear()

        if event["type"] == "text":
            part = event["part"]

            if part.get("messageID") != message:
                message = part.get("messageID")
                chunks.clear()

            chunks.append(part["text"])

    text = "\n".join(chunks)
    blocks = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)

    if len(blocks) > 1:
        return ""

    return (blocks[0] if blocks else text).strip()


def routing(events: list[dict], session: str) -> dict:
    """Do not attribute concurrent or incomplete turns to the exercise."""

    identity = hashlib.sha256(session.encode()).hexdigest()[:16]
    events = [event for event in events if event.get("session") == identity]

    starts = [e for e in events if e["event"] == "start"]
    ends = [e for e in events if e["event"] == "finish"]

    if len(starts) != 1 or len(ends) != 1 or len({e["task"] for e in events}) != 1:
        return {"route": "unverified"}

    attempts = [e for e in events if e["event"] == "attempt"]
    replies = [e for e in events if e["event"] == "returned" and e.get("status") == "ok"]
    end = ends[0]

    if len(attempts) != end["calls"]:
        return {"route": "unverified"}

    route = "assisted" if replies else "local"

    if end["pending"] or (attempts and not replies):
        route = "incomplete"

    return dict(
        route=route,
        primary=starts[0]["model"],
        effective_mode=starts[0]["mode"],
        attempts=[e["agent"] for e in attempts],
        advice=[e["agent"] for e in replies],
        blocked=sum(e["event"] == "blocked" for e in events),
        deferred=sum(e["event"] == "deferred" for e in events),
    )


def check_primary(config: dict, policy: dict) -> None:
    """Refuse a live evaluation if the selected agent has changed since setup."""

    agent = config["default_agent"]
    primary = policy["primary"]
    model = primary["providerID"] + "/" + primary["id"]

    if agent != primary["agent"] or config["model"] != model:
        raise ValueError("Primary selection differs from hybrid policy")

    if config["agents"][agent]["model"] != model:
        raise ValueError("Agent model differs from hybrid policy")


def request(case: Exercise, hybrid: bool) -> tuple[str, dict]:
    """Run a single archived turn with the user's configured OpenCode client."""

    client = Client(Path.home())
    check_primary(checked_json(client.paths["config"]), checked_json(client.paths["policy"]))

    log = Path.home() / ".local/state/oc-hybrid/events.jsonl"
    offset = log.stat().st_size if log.exists() else 0
    prompt = ("" if hybrid else "[local] ") + case.request
    prompt += " Public synthetic exercise. Return one fenced solution. Do not access files or run commands."

    with tempfile.TemporaryDirectory() as folder:
        if not hybrid:
            (Path(folder) / ".opencode-local-only").touch()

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
            timeout=240,
            capture_output=True,
            text=True,
            check=True,
        )

    with log.open("rb") as handle:
        handle.seek(offset)
        events = [json.loads(line) for line in handle]

    session = next(
        (
            event["sessionID"]
            for event in map(json.loads, result.stdout.splitlines())
            if event.get("sessionID")
        ),
        "",
    )

    return extract(result.stdout), routing(events, session)


def evaluate(name: str, mode: str) -> dict:
    """Preflight the validator before spending inference capacity."""

    case = CASES[name]
    report = {"case": name, "mode": mode}

    try:
        if score(case, case.reference) != "pass":
            return dict(report, result="validator-unavailable")
    except (OSError, subprocess.TimeoutExpired):
        return dict(report, result="validator-unavailable")

    if mode == "offline":
        return dict(report, result="control-passed")

    started = time.monotonic()

    try:
        answer, trace = request(case, mode == "hybrid")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return dict(report, result="client-error")

    try:
        result = score(case, answer)
    except subprocess.TimeoutExpired:
        result = "timeout"
    except OSError:
        result = "validator-unavailable"

    return dict(report, **trace, result=result, seconds=round(time.monotonic() - started, 2))


def main() -> None:
    """Print one JSON record per exercise without storing answers."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["offline", "local", "hybrid"], default="offline")
    parser.add_argument("--case", choices=list(CASES))
    args = parser.parse_args()

    if args.mode == "hybrid" and not args.case:
        parser.error("Choose one --case per hybrid invocation")

    for name in [args.case] if args.case else CASES:
        report = evaluate(name, args.mode)
        print(json.dumps(report), flush=True)

        if report["result"] == "client-error":
            break

        if args.mode == "local" and report.get("route", "local") != "local":
            break


if __name__ == "__main__":
    main()
