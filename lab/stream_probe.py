"""Measure one streaming chat completion in a deadline-limited child process."""

import http.client
import json
import sys
import time

MAX_BYTES = 1024 * 1024


def read_stream(response: http.client.HTTPResponse, request: dict, start: float) -> dict:
    """Require a complete stream, matching identity and server token counts."""

    remaining = MAX_BYTES
    text = []
    first = None
    usage = {}
    finished = False
    identified = False

    while remaining > 0:
        line = response.readline(remaining + 1)
        remaining -= len(line)
        if not line or remaining < 0:
            break
        if not line.strip() or line.startswith(b":"):
            continue
        if not line.startswith(b"data:"):
            raise ValueError

        data = line[5:].strip()
        if data == b"[DONE]":
            if finished and first and identified:
                return measure(request, usage, start, first, "".join(text))
            break

        event = json.loads(data)
        if "error" in event:
            raise ValueError
        if "model" in event:
            if event["model"] != request["model"]:
                return {"error": "model_mismatch"}
            identified = True

        usage = event.get("usage") or usage
        for choice in event.get("choices", []):
            if choice.get("index", 0) != 0 or finished:
                raise ValueError
            fragment = choice["delta"].get("content")
            if fragment is not None and not isinstance(fragment, str):
                raise ValueError
            if fragment:
                first = first or time.perf_counter()
                text.append(fragment)
            reason = choice.get("finish_reason")
            if reason is not None:
                if reason != "stop":
                    return {"error": "incomplete_answer"}
                finished = True

    return {"error": "incomplete_stream"}


def measure(request: dict, usage: dict, start: float, first: float, answer: str) -> dict:
    """Score exact answers and measure end-to-end output rate."""

    elapsed = time.perf_counter() - start
    if elapsed <= 0 or first <= start:
        return {"error": "timer_resolution"}

    prompt = usage.get("prompt_tokens")
    output = usage.get("completion_tokens")

    if any(type(n) is not int or n <= 0 for n in (prompt, output)):
        return {"error": "missing_usage"}
    if prompt > request["context"] or output > request["max_tokens"]:
        return {"error": "token_limit"}

    return {
        "correct": answer.strip() == request["expected"].strip(),
        "tokens_per_second": output / elapsed,
        "ttft_ms": (first - start) * 1000,
        "elapsed_ms": elapsed * 1000,
        "prompt_tokens": prompt,
        "completion_tokens": output,
    }


def probe(request: dict) -> dict:
    """Send one prompt to a fixed loopback route without proxies or redirects."""

    payload = {
        "model": request["model"],
        "messages": [{"role": "user", "content": request["prompt"]}],
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": 0,
        "max_tokens": request["max_tokens"],
    }

    connection = http.client.HTTPConnection("127.0.0.1", request["port"], timeout=15)
    try:
        start = time.perf_counter()
        connection.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(payload),
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            return {"error": "http_status"}

        return read_stream(response, request, start)
    finally:
        connection.close()


if __name__ == "__main__":
    try:
        print(json.dumps(probe(json.load(sys.stdin))))
    except (OSError, http.client.HTTPException):
        print('{"error":"transport"}')
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        print('{"error":"invalid_response"}')
