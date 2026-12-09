"""Real Qdrant/BM25 + LangChain tool integration, with a deterministic fake model API.

No proprietary model calls. Run: python -m unittest discover -s tests -v
"""

import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2 as httpx
from fastembed import SparseTextEmbedding
from langchain.messages import AIMessage
from langchain.tools import ToolRuntime
from langchain_core.utils.function_calling import convert_to_openai_tool
from openai import APITimeoutError, AuthenticationError, BadRequestError

from agent_with_tools import cli
from agent_with_tools.articles.store import KnowledgeStore, chunk_text
from agent_with_tools.articles.tools import read_article_chunk, search_articles
from agent_with_tools.cli import tool_payload
from agent_with_tools.config import ROOT, Settings
from agent_with_tools.context import AgentContext
from agent_with_tools.history import ConversationHistory
from agent_with_tools.logging_config import close_logging, configure_logging
from agent_with_tools.mcp_connections import connect_mcp_servers

CACHE = Path(tempfile.gettempdir()) / "agentic-rag-bm25-test-cache"


class CliToolRegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_passage_tools_are_registered_for_articles(self):
        expected = {"search_articles", "read_article_chunk"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings(
                "http://unused/v1",
                "local",
                "fake",
                "fake",
                "http://unused/v1",
                "local",
                root / "articles",
                root / "state",
                max_turns=6,
                max_tool_calls=24,
            )
            store = SimpleNamespace(
                close=AsyncMock(),
                ingest=AsyncMock(return_value={"fingerprint": "fixture-fingerprint"}),
            )
            terminal = MagicMock()
            terminal.ask = AsyncMock(side_effect=["Find related reports", "/quit"])
            session = MagicMock()
            session.load.return_value = []
            observability = SimpleNamespace(
                run_turn=AsyncMock(
                    return_value={"messages": [AIMessage(content="answer")]}
                ),
                close=AsyncMock(),
            )
            servers = MagicMock()
            servers.__aenter__.return_value = []
            args = SimpleNamespace(
                session_id="registration",
                verbose=False,
                ingest_only=False,
                mcp_config=None,
            )
            with (
                patch.object(cli.Settings, "load", return_value=settings),
                patch.object(cli, "KnowledgeStore", return_value=store),
                patch.object(cli, "Terminal", return_value=terminal),
                patch.object(cli, "Observability", return_value=observability),
                patch.object(cli, "connect_mcp_servers", return_value=servers),
                patch.object(cli, "ConversationHistory", return_value=session),
                patch.object(cli, "AsyncOpenAI"),
                patch.object(cli, "build_agent") as agent_factory,
            ):
                await cli.run(args)

            agent_args = agent_factory.call_args.kwargs
            self.assertEqual({tool.name for tool in agent_args["tools"]}, expected)
            schemas = [
                convert_to_openai_tool(tool)["function"] for tool in agent_args["tools"]
            ]
            self.assertEqual({schema["name"] for schema in schemas}, expected)
            self.assertTrue(all(schema["parameters"] for schema in schemas))
            self.assertTrue(
                all(
                    "runtime" not in schema["parameters"]["properties"]
                    for schema in schemas
                )
            )
            context = observability.run_turn.call_args.kwargs["context"]
            self.assertEqual(
                context.diagnostics.max_tool_calls, settings.max_tool_calls
            )
            store.ingest.assert_awaited_once()
            store.close.assert_awaited_once()
            observability.close.assert_awaited_once()


class FakeEmbeddings:
    def __init__(self):
        self.embeddings = self
        self.fail = False
        self.calls = 0
        self.max_chars = None

    async def create(self, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("Injected embedding outage")
        if self.max_chars is not None and any(
            len(text) > self.max_chars for text in kwargs["input"]
        ):
            raise BadRequestError(
                "input is too large to process: token limit",
                body={},
                response=httpx.Response(
                    400, request=httpx.Request("POST", "http://fixture/embeddings")
                ),
            )
        # Identical dense vectors intentionally force BM25 to recover rare terms.
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=i, embedding=[1.0, 0.0, 0.0])
                for i, _ in enumerate(kwargs["input"])
            ]
        )

    async def close(self):
        pass


class StoreTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.sparse = SparseTextEmbedding(model_name="Qdrant/bm25", cache_dir=str(CACHE))

    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        articles = self.root / "articles"
        articles.mkdir()
        (articles / "alpha.md").write_text(
            "# Launch\n\nThe rare launch code ZXQ9917 means violet lantern.\n" * 8
        )
        (articles / "beta.txt").write_text(
            "General garden observations and ordinary plants.\n" * 12
        )
        self.settings = Settings(
            "http://unused/v1",
            "local",
            "fake",
            "fake",
            "http://unused/v1",
            "local",
            articles,
            self.root / "state",
            chunk_chars=160,
            overlap_chars=20,
        )
        self.dense = FakeEmbeddings()
        self.logger, self.log_path = configure_logging(self.settings.state, "test")
        self.store = KnowledgeStore(
            self.settings,
            self.logger,
            dense_client=self.dense,
            sparse_model=self.sparse,
        )

    async def asyncTearDown(self):
        await self.store.close()
        close_logging(self.logger)
        self.temp.cleanup()

    async def test_hybrid_read_reuse_and_reindex(self):
        first = await self.store.ingest()
        result = await self.store.search("ZXQ9917", 2)
        self.assertEqual(result["chunks"][0]["source"], "alpha.md")
        read = self.store.read_chunk(result["chunks"][0]["chunk_id"], 1)
        self.assertGreaterEqual(len(read["chunks"]), 2)
        before = self.dense.calls
        legacy_manifest = first | {
            "qdrant_fingerprint": first["fingerprint"],
            "fingerprint": "legacy-publication-fingerprint",
        }
        self.store.manifest_path.write_text(json.dumps(legacy_manifest))
        reused = await self.store.ingest()
        self.assertEqual(reused["fingerprint"], first["fingerprint"])
        self.assertTrue(reused["reused"])
        self.assertEqual(self.dense.calls, before)
        (self.settings.articles / "beta.txt").unlink()
        second = await self.store.ingest()
        self.assertNotEqual(first["collection"], second["collection"])
        self.assertEqual(second["articles"], 1)
        self.assertFalse(self.store.qdrant.collection_exists(first["collection"]))
        self.assertEqual(
            self.store.read_chunk(result["chunks"][0]["chunk_id"])["status"], "empty"
        )

    async def test_failed_rebuild_preserves_published_snapshot(self):
        first = await self.store.ingest()
        (self.settings.articles / "alpha.md").write_text("changed article")
        self.dense.fail = True
        with self.assertRaisesRegex(RuntimeError, "outage"):
            await self.store.ingest()
        saved = json.loads(self.store.manifest_path.read_text())
        self.assertEqual(saved["collection"], first["collection"])
        self.assertEqual(len(self.store.qdrant.get_collections().collections), 1)

    async def test_search_timeout_falls_back_and_read_tool_needs_no_embeddings(self):
        await self.store.ingest()
        request = httpx.Request("POST", "http://fixture/embeddings")
        args = {"query": "ZXQ9917", "limit": 2}
        context = ToolRuntime(
            state={},
            config={},
            stream_writer=lambda _: None,
            store=None,
            context=AgentContext(articles=self.store),
            tool_call_id="search",
        )
        with patch.object(
            self.dense, "create", side_effect=APITimeoutError(request=request)
        ) as embed:
            result = json.loads(
                await search_articles.ainvoke({**args, "runtime": context})
            )
            self.assertEqual(result["status"], "degraded")
            self.assertEqual(result["retrieval"], "BM25 only")
            self.assertEqual(result["chunks"][0]["source"], "alpha.md")
            self.assertIn("bm25_score", result["chunks"][0])
            self.assertNotIn("rrf_score", result["chunks"][0])
            self.assertIn("Semantic", result["warning"])
            self.assertEqual(embed.call_count, 1)
            args = {"chunk_id": result["chunks"][0]["chunk_id"], "neighbors": 1}
            context = ToolRuntime(
                state={},
                config={},
                stream_writer=lambda _: None,
                store=None,
                context=AgentContext(articles=self.store),
                tool_call_id="read",
            )
            read = json.loads(
                await read_article_chunk.ainvoke({**args, "runtime": context})
            )
            self.assertEqual(read["status"], "ok")
            self.assertIn("ZXQ9917", read["chunks"][0]["text"])
            self.assertEqual(embed.call_count, 1)  # Chunk reads never embed.
            empty = await self.store.search("absentrareterm")
            self.assertEqual(empty["status"], "degraded")
            self.assertEqual(empty["chunks"], [])
        # A transient outage does not disable semantic search for subsequent calls.
        self.assertEqual(
            (await self.store.search("ZXQ9917"))["retrieval"],
            "dense + BM25, Qdrant RRF",
        )

    async def test_search_does_not_hide_authentication_or_index_errors(self):
        await self.store.ingest()
        error = AuthenticationError(
            "bad credentials",
            body={},
            response=httpx.Response(
                401, request=httpx.Request("POST", "http://fixture/embeddings")
            ),
        )
        with (
            patch.object(self.dense, "create", side_effect=error),
            self.assertRaises(AuthenticationError),
        ):
            await self.store.search("ZXQ9917")
        with (
            patch.object(self.dense, "create", side_effect=ValueError("bad vector")),
            self.assertRaisesRegex(ValueError, "bad vector"),
        ):
            await self.store.search("ZXQ9917")

    async def test_reopen_and_configuration_change(self):
        first = await self.store.ingest()
        await self.store.close()
        self.store = KnowledgeStore(
            self.settings,
            self.logger,
            dense_client=FakeEmbeddings(),
            sparse_model=self.sparse,
        )
        self.assertTrue((await self.store.ingest())["reused"])
        self.store.settings = replace(self.settings, embedding_model="other-revision")
        self.assertNotEqual(
            (await self.store.ingest())["collection"], first["collection"]
        )

    async def test_input_limits_and_empty_corpus(self):
        with self.assertRaises(ValueError):
            await self.store.search("x", 99)
        for p in self.settings.articles.iterdir():
            p.unlink()
        with self.assertRaisesRegex(ValueError, "No nonempty"):
            await self.store.ingest()

    async def test_embedding_limit_splits_without_losing_source_spans(self):
        self.dense.max_chars = 100
        manifest = await self.store.ingest()
        records, _ = self.store.qdrant.scroll(
            manifest["collection"], limit=1000, with_payload=True
        )
        self.assertEqual(len(records), manifest["chunks"])
        for point in records:
            chunk = point.payload
            original = (self.settings.articles / chunk["source"]).read_text()
            self.assertLessEqual(len(chunk["text"]), 100)
            self.assertEqual(
                chunk["text"], original[chunk["char_start"] : chunk["char_end"]]
            )
        for source in {p.payload["source"] for p in records}:
            original = (self.settings.articles / source).read_text()
            covered = set()
            positions = []
            for p in records:
                if p.payload["source"] == source:
                    covered.update(
                        range(p.payload["char_start"], p.payload["char_end"])
                    )
                    positions.append(p.payload["chunk_index"])
            self.assertEqual(covered, set(range(len(original))))
            self.assertEqual(sorted(positions), list(range(len(positions))))

    def test_chunk_coverage_and_sizes(self):
        text = ("Paragraph words\n\n" * 100) + "X" * 1000
        pieces = list(chunk_text(text, 160, 20))
        covered = set()
        for start, end, content in pieces:
            self.assertEqual(text[start:end], content)
            self.assertLessEqual(len(content), 160)
            covered.update(range(start, end))
        self.assertEqual(covered, set(range(len(text))))


class ModelHandler(BaseHTTPRequestHandler):
    """Protocol fixture, not an answer-quality benchmark."""

    requests: ClassVar[list] = []
    held_request = threading.Event()
    release_request = threading.Event()

    def log_message(self, format, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append((self.path, request))
        if self.path.endswith("/responses"):
            data = json.dumps(
                {"error": {"message": "Responses API not supported"}}
            ).encode()
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path.endswith("/embeddings"):
            texts = request["input"]
            response = {
                "object": "list",
                "model": "embeddinggemma",
                "data": [
                    {"object": "embedding", "index": i, "embedding": [1.0, 0.0, 0.0]}
                    for i in range(len(texts))
                ],
                "usage": {"prompt_tokens": 10, "total_tokens": 10},
            }
        else:
            messages = request["messages"]
            if messages[-1]["content"] == "Hold the model request":
                self.held_request.set()
                self.release_request.wait(10)
                self.close_connection = True
                return
            if messages[-1]["role"] != "tool":
                message = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_" + str(len(self.requests)),
                            "type": "function",
                            "function": {
                                "name": "search_articles",
                                "arguments": '{"query":"ZXQ9917","limit":2}',
                            },
                        }
                    ],
                }
                finish = "tool_calls"
            else:
                evidence = tool_payload(messages[-1]["content"])["chunks"][0]
                remembered = (
                    " My name is Ada."
                    if any("Ada" in str(m.get("content")) for m in messages)
                    else ""
                )
                message = {
                    "role": "assistant",
                    "content": f"The code means violet lantern. [{evidence['source']}, lines {evidence['line_start']}-{evidence['line_end']}]"
                    + remembered,
                }
                finish = "stop"
            response = {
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
        data = json.dumps(response).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class CliIntegrationTests(unittest.TestCase):
    def test_direct_tools_agent_history_diagnostics_and_restart(self):
        # Bind before starting the child, so startup races do not affect the test.
        server = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        ModelHandler.requests = []
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                articles = root / "articles"
                articles.mkdir()
                (articles / "launch.md").write_text(
                    "ZXQ9917 means violet lantern. This is a source article."
                )
                env = dict(
                    os.environ,
                    PYTHON_DOTENV_DISABLED="1",
                    LLM_SERVER=f"http://127.0.0.1:{server.server_port}/v1",
                    LLM_API_KEY="fixture-key",
                    RAG_STATE_DIR=str(root / "state"),
                    RAG_ARTICLES_DIR=str(articles),
                    RAG_CSV_DIR=str(root / "structured_data"),
                    RAG_LLM_MODEL="gemma4",
                    RAG_EMBEDDING_MODEL="embeddinggemma",
                    # Keep the fixture independent of tracing services.
                    LANGFUSE_ENABLED="false",
                    REASONING_EFFORT="low",
                    TOTAL_CONTEXT_LENGTH="32768",
                    OUTPUT_TOKENS_PER_TURN="2000",
                    MAX_MODEL_CALLS_PER_TURN="8",
                    MAX_TOOL_CALLS_PER_TURN="10",
                    RAG_CHUNK_CHARS="1000",
                    RAG_OVERLAP_CHARS="200",
                    RAG_BATCH_SIZE="16",
                    RAG_BM25_LANGUAGE="english",
                    TURN_TIMEOUT="30",
                )
                # Force chat and embeddings through the local fixture.
                env.pop("DGX_MODEL_CALL", None)
                env["EMBEDDING_SERVER"] = env["LLM_SERVER"]
                env["EMBEDDING_API_KEY"] = env["LLM_API_KEY"]
                command = [
                    sys.executable,
                    "-m",
                    "agent_with_tools",
                    "--session-id",
                    "test-user",
                    "--verbose",
                ]
                first = subprocess.run(
                    command,
                    check=False,
                    input="My name is Ada. What is ZXQ9917?\n/exit\n",
                    text=True,
                    capture_output=True,
                    env=env,
                    cwd=ROOT,
                    timeout=120,
                )
                self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
                self.assertIn(
                    "[Assistant]\nThe code", first.stdout, first.stdout + first.stderr
                )
                self.assertIn("[agent chose] search_articles", first.stderr)
                self.assertIn("launch.md | lines", first.stderr)
                self.assertIn("switching to Chat Completions", first.stderr)
                self.assertEqual(
                    sum(
                        path.endswith("/responses") for path, _ in ModelHandler.requests
                    ),
                    1,
                )
                self.assertNotIn("[usage]", first.stdout)
                self.assertIn("Response time:", first.stdout)
                self.assertIn("[Activity] Searching internal articles", first.stdout)
                self.assertNotIn("Response time:", first.stderr)
                self.assertIn(
                    "[usage] 300 input tokens, 30 output tokens, 330 total tokens",
                    first.stderr,
                )
                second = subprocess.run(
                    command[:-1] + ["--hide-activity"],
                    check=False,
                    input="What is my name?\n/exit\n",
                    text=True,
                    capture_output=True,
                    env=env,
                    cwd=ROOT,
                    timeout=120,
                )
                self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
                self.assertIn("My name is Ada", second.stdout)
                self.assertIn("Response time:", second.stdout)
                self.assertNotIn("[Activity]", second.stdout)
                self.assertNotIn("[developer · context_chunks]", second.stderr)
                chats = [
                    request
                    for path, request in ModelHandler.requests
                    if path.endswith("/chat/completions")
                ]
                self.assertTrue(
                    any(
                        "Ada" in str(message.get("content"))
                        for message in chats[-1]["messages"]
                    )
                )
                tool_names = [t["function"]["name"] for t in chats[0]["tools"]]
                self.assertEqual(chats[0]["reasoning_effort"], "low")
                responses = [
                    body
                    for path, body in ModelHandler.requests
                    if path.endswith("/responses")
                ]
                self.assertTrue(
                    all(body["reasoning"] == {"effort": "low"} for body in responses)
                )
                self.assertEqual(
                    set(tool_names), {"search_articles", "read_article_chunk"}
                )
                manifest = json.loads((root / "state/index.json").read_text())
                session_key = "test-user:" + manifest["fingerprint"][:16]
                history = ConversationHistory(root / "state/conversations.sqlite3")
                history_size = len(history.load(session_key))
                self.assertGreater(history_size, 4)

                limited = subprocess.run(
                    command,
                    check=False,
                    input="Test the step limit\n/exit\n",
                    text=True,
                    capture_output=True,
                    env=env | {"MAX_MODEL_CALLS_PER_TURN": "1"},
                    cwd=ROOT,
                    timeout=120,
                )
                self.assertIn("ModelCallLimitExceededError", limited.stderr)
                self.assertIn("Elapsed time (failed):", limited.stdout)
                self.assertEqual(len(history.load(session_key)), history_size)

                ModelHandler.held_request.clear()
                ModelHandler.release_request.clear()
                try:
                    timed_out = subprocess.run(
                        command,
                        check=False,
                        input="Hold the model request\n/exit\n",
                        text=True,
                        capture_output=True,
                        env=env | {"TURN_TIMEOUT": "1"},
                        cwd=ROOT,
                        timeout=30,
                    )
                    self.assertTrue(ModelHandler.held_request.is_set())
                    self.assertIn(
                        "Turn exceeded TURN_TIMEOUT=1 seconds", timed_out.stderr
                    )
                    self.assertEqual(len(history.load(session_key)), history_size)
                finally:
                    ModelHandler.release_request.set()

                ModelHandler.held_request.clear()
                ModelHandler.release_request.clear()
                with subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    cwd=ROOT,
                ) as interrupted:
                    assert interrupted.stdin is not None
                    try:
                        interrupted.stdin.write(b"Hold the model request\n")
                        interrupted.stdin.flush()
                        self.assertTrue(ModelHandler.held_request.wait(20))
                        interrupted.send_signal(signal.SIGINT)
                        output, errors = interrupted.communicate(timeout=10)
                        self.assertEqual(
                            interrupted.returncode, 0, (output + errors).decode()
                        )
                        self.assertIn(b"Elapsed time (cancelled):", output)
                        self.assertEqual(len(history.load(session_key)), history_size)
                    finally:
                        ModelHandler.release_request.set()
                        if interrupted.poll() is None:
                            interrupted.kill()
                            interrupted.communicate()

                # SIGINT at the input prompt must exit and release embedded Qdrant.
                child = subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    cwd=ROOT,
                )
                captured = b""
                assert child.stdout is not None
                try:
                    deadline = time.monotonic() + 30
                    while b"Question>" not in captured and time.monotonic() < deadline:
                        if select.select([child.stdout], [], [], 1)[0]:
                            block = os.read(child.stdout.fileno(), 65536)
                            if not block:
                                break
                            captured += block
                    self.assertIn(b"Question>", captured)
                    child.send_signal(signal.SIGINT)
                    output, errors = child.communicate(timeout=10)
                    self.assertEqual(
                        child.returncode, 0, (captured + output + errors).decode()
                    )
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.communicate()
                reopened = subprocess.run(
                    command + ["--ingest-only"],
                    check=False,
                    capture_output=True,
                    text=True,
                    env=env,
                    cwd=ROOT,
                    timeout=120,
                )
                self.assertEqual(
                    reopened.returncode, 0, reopened.stdout + reopened.stderr
                )
                logs = list((root / "state/logs").glob("*.jsonl"))
                self.assertEqual(len(logs), 1)
                records = [
                    json.loads(line) for line in logs[0].read_text().splitlines()
                ]
                self.assertTrue(
                    {
                        "ingestion",
                        "context_chunks",
                        "tool_selected",
                        "answer",
                        "turn_error",
                        "turn_duration",
                    }
                    <= {r["event"] for r in records}
                )
                self.assertFalse(
                    {
                        "model_input",
                        "model_output",
                        "hybrid_search",
                        "read_chunk",
                        "tool_start",
                        "tool_end",
                        "context_chunk",
                    }
                    & {r["event"] for r in records}
                )
                self.assertTrue(all(r["time"].endswith("+07:00") for r in records))
                durations = [
                    r["data"] for r in records if r["event"] == "turn_duration"
                ]
                self.assertEqual(
                    [r["status"] for r in durations],
                    ["completed", "completed", "failed", "failed", "cancelled"],
                )
                self.assertTrue(all(r["duration_seconds"] > 0 for r in durations))
                self.assertTrue(
                    all(r["conversation_id"] == "test-user" for r in records)
                )
                for path in logs:
                    self.assertNotIn("fixture-key", path.read_text())
                    for line in path.read_text().splitlines():
                        json.loads(line)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


class LoggingTests(unittest.TestCase):
    def test_append_redaction_timezone_and_handler_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            secret = 'key-with-"quotes"-and-\\slashes'
            logger, path = configure_logging(state, "alice/../chat", [secret])
            try:
                logger.info(
                    "First %s",
                    secret,
                    extra={"event": "first", "data": {"nested": [secret]}},
                )
                try:
                    raise ValueError(secret)
                except ValueError:
                    logger.exception("Failure", extra={"event": "error"})
            finally:
                close_logging(logger)
            logger, same_path = configure_logging(state, "alice/../chat", [secret])
            logger.info("Resumed", extra={"event": "resumed"})
            close_logging(logger)
            self.assertEqual(path, same_path)
            self.assertEqual(path.parent, state / "logs")
            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(
                [r["event"] for r in records], ["first", "error", "resumed"]
            )
            self.assertEqual(records[0]["data"]["nested"], ["[REDACTED]"])
            self.assertNotIn(secret, str(records))
            self.assertIn("traceback", records[1])
            self.assertTrue(all(r["time"].endswith("+07:00") for r in records))
            self.assertEqual(logger.handlers, [])


class McpExtensionTests(unittest.IsolatedAsyncioTestCase):
    async def test_optional_stdio_connection_and_shared_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "server.py"
            fixture.write_text(
                "import os\n"
                'assert "AGENTIC_RAG_FIXTURE_SECRET" not in os.environ\n'
                "from mcp.server.mcpserver import MCPServer\n"
                'server = MCPServer("fixture", log_level="WARNING")\n'
                '@server.tool()\ndef ping() -> str:\n    return "pong"\n'
                '@server.tool()\ndef hidden() -> str:\n    return "hidden"\n'
                'server.run(transport="stdio")\n'
            )
            config = root / "mcp.json"
            config.write_text(
                json.dumps(
                    {
                        "servers": [
                            {
                                "name": "fixture",
                                "transport": "stdio",
                                "command": sys.executable,
                                "args": [str(fixture)],
                                "allowed_tools": ["ping"],
                            }
                        ]
                    }
                )
            )
            logger, path = configure_logging(root, "mcp-extension")
            try:
                async with connect_mcp_servers(None, logger) as servers:
                    self.assertEqual(servers, [])
                with patch.dict(
                    os.environ, {"AGENTIC_RAG_FIXTURE_SECRET": "fixture-only"}
                ):
                    async with connect_mcp_servers(config, logger) as servers:
                        self.assertEqual([t.name for t in servers], ["ping"])
                        result = await servers[0].ainvoke(
                            {
                                "type": "tool_call",
                                "name": "ping",
                                "id": "call_ping",
                                "args": {},
                            }
                        )
                        self.assertEqual(result.status, "success")
                        self.assertEqual(result.text, "pong")
            finally:
                close_logging(logger)
            self.assertEqual(len(list((root / "logs").glob("*.jsonl"))), 1)
            self.assertIn('"event": "mcp_connect"', path.read_text())


if __name__ == "__main__":
    unittest.main()
