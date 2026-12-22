"""Serve one synthetic case over loopback for the adapter integration test."""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

config = json.loads(Path(sys.argv[sys.argv.index("--config") + 1]).read_text())
key = Path(sys.argv[sys.argv.index("--api-key-file") + 1]).read_text()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer " + key:
            self.send_error(401)

            return

        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"loaded": True, "data": [{"id": "qwen4"}]}).encode())

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))

        if request["model"] != "qwen4" or self.headers.get("Authorization") != "Bearer " + key:
            self.send_error(400)

            return

        self.send_response(200)
        self.end_headers()
        case = request["messages"][-1]["content"].split()[1]
        tokens = 128000 if case == "ledger" else 232000
        path = Path(
            {"ledger": "answer.json", "checkout": "checkout.json", "deploy": "deploy.json"}[case]
        )
        answer = json.loads(path.read_text())

        for delta in [
            {"reasoning_content": "fixture"},
            {
                "tool_calls": [
                    {
                        "function": {
                            "name": "submit_patch",
                            "arguments": json.dumps(answer),
                        }
                    }
                ]
            },
        ]:
            event = {"choices": [{"delta": delta, "finish_reason": "tool_calls"}]}
            self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")

        usage = {
            "completion_tokens": 500,
            "prompt_tokens": tokens,
            "prompt_tokens_details": {"cached_tokens": 0},
        }
        self.wfile.write(
            b"data: " + json.dumps({"usage": usage}).encode() + b"\n\ndata: [DONE]\n\n"
        )


with HTTPServer(("127.0.0.1", config["server"]["port"]), Handler) as server:
    server.serve_forever()
