"""Loopback OpenAI-compatible model server and CLI runner for subprocess tests.

Responses are chosen from request content by a `route(body)` callback, never by
arrival order, because concurrent requests arrive in an order tests cannot control.
"""

import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class ToolCall:
    name: str
    arguments: dict


def default_route(body):
    return {} if "response_format" in body else "ok"


class FakeModel:
    """`route(body)` returns a str (final text), a ToolCall, or any other value,
    which is sent as JSON text for structured-output requests."""

    def __init__(self, route=default_route):
        self.route = route
        self.requests: list[tuple[str, dict]] = []
        self.in_flight = 0
        self.max_in_flight = 0
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with fake.lock:
                    fake.requests.append((self.path, body))
                    fake.in_flight += 1
                    fake.max_in_flight = max(fake.max_in_flight, fake.in_flight)
                try:
                    status, response = fake.respond(self.path, body)
                finally:
                    with fake.lock:
                        fake.in_flight -= 1
                data = json.dumps(response).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def chats(self):
        with self.lock:
            return [b for p, b in self.requests if p.endswith("/chat/completions")]

    def respond(self, path, body):
        if path.endswith("/responses"):
            # Like the local server: force the Chat Completions fallback.
            return 404, {"error": {"message": "Responses API not supported"}}
        if path.endswith("/embeddings"):
            return 200, {
                "object": "list",
                "model": "embeddinggemma",
                "data": [
                    {"object": "embedding", "index": i, "embedding": [1.0, 0.0, 0.0]}
                    for i in range(len(body["input"]))
                ],
                "usage": {"prompt_tokens": 10, "total_tokens": 10},
            }
        reply = self.route(body)
        if isinstance(reply, ToolCall):
            with self.lock:
                call_id = f"call_{len(self.requests)}"
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": reply.name,
                            "arguments": json.dumps(reply.arguments),
                        },
                    }
                ],
            }
            finish = "tool_calls"
        else:
            content = reply if isinstance(reply, str) else json.dumps(reply)
            message, finish = {"role": "assistant", "content": content}, "stop"
        return 200, {
            "id": "chat-test",
            "object": "chat.completion",
            "created": 1,
            "model": "gemma4",
            "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": {
                "prompt_tokens": 300,
                "completion_tokens": 30,
                "total_tokens": 330,
            },
        }


def cli_env(model_url, root, **overrides):
    """Environment for a CLI child using `root`/articles, /state and /structured_data."""
    env = dict(
        os.environ,
        PYTHON_DOTENV_DISABLED="1",
        LLM_SERVER=model_url,
        LLM_API_KEY="fixture-key",
        EMBEDDING_SERVER=model_url,
        EMBEDDING_API_KEY="fixture-key",
        RAG_STATE_DIR=str(root / "state"),
        RAG_ARTICLES_DIR=str(root / "articles"),
        RAG_CSV_DIR=str(root / "structured_data"),
        RAG_CSV_ALIASES="false",
        RAG_LLM_MODEL="gemma4",
        RAG_EMBEDDING_MODEL="embeddinggemma",
        LANGFUSE_ENABLED="false",
        RAG_BM25_LANGUAGE="english",
        TURN_TIMEOUT="30",
    )
    # The child must speak UTF-8 on its own, as it does when a user pipes into it.
    for name in ("DGX_MODEL_CALL", "PYTHONUTF8", "PYTHONIOENCODING"):
        env.pop(name, None)
    return env | overrides


def cli_command(session_id, *args):
    return [sys.executable, "-m", "agent_with_tools", "--session-id", session_id, *args]


def start_cli(env, *args, session_id="test-user"):
    """A CLI child whose stdin stays open; finish it with `communicate`."""
    return subprocess.Popen(
        cli_command(session_id, *args),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
        cwd=ROOT,
    )


class Drain:
    """Read a child's stream in a thread, so a long-lived child never blocks on a
    full pipe, and let the test wait for text to appear."""

    def __init__(self, stream):
        self.lines: list[str] = []

        def read():
            for line in stream:
                self.lines.append(line)

        self.thread = threading.Thread(target=read, daemon=True)
        self.thread.start()

    @property
    def text(self):
        return "".join(self.lines)

    def wait_for(self, text, timeout=60):
        deadline = time.monotonic() + timeout
        while text not in self.text:
            if time.monotonic() > deadline:
                raise AssertionError(f"{text!r} not printed:\n{self.text}")
            time.sleep(0.1)


def run_cli(env, stdin="", *args, session_id="test-user"):
    return subprocess.run(
        cli_command(session_id, *args),
        check=False,
        input=stdin,
        text=True,
        encoding="utf-8",
        capture_output=True,
        env=env,
        cwd=ROOT,
        timeout=120,
    )
