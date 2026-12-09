"""Human-facing diagnostics omit model payloads and repeated retrieval content."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx2 as httpx
from agents.exceptions import ModelBehaviorError
from agents.items import ModelResponse
from agents.usage import Usage
from openai import APITimeoutError

from agent_with_tools.harness.config import ROOT
from agent_with_tools.harness.diagnostics import Diagnostics
from agent_with_tools.harness.logging_config import close_logging, configure_logging
from agent_with_tools.harness.mcp_connections import activity_labels as mcp_activity
from agent_with_tools.harness.plugins import activity_labels as plugin_activity
from agent_with_tools.harness.turn import log_turn_error
from agent_with_tools.plugins.articles.tools import (
    read_article_chunk,
    search_articles,
)

SELF_LOGGED = {"search_articles", "read_article_chunk"}


class TurnErrorTests(unittest.TestCase):
    def test_error_reasons_visible_without_verbose_and_tracebacks_preserved(self):
        settings = SimpleNamespace(timeout=300.0, output_tokens=5000)
        cases = (
            (TimeoutError(), True, "TURN_TIMEOUT=300 seconds"),
            (TimeoutError("tool deadline"), False, "An operation timed out"),
            (
                APITimeoutError(request=httpx.Request("POST", "http://fixture/v1")),
                False,
                "Model API request timed out",
            ),
            (
                ModelBehaviorError(
                    "response.incomplete; incomplete_details=IncompleteDetails(reason='max_output_tokens')"
                ),
                False,
                "OUTPUT_TOKENS_PER_TURN=5000, per response",
            ),
            (ModelBehaviorError("Unknown tool: private-key"), False, "Unknown tool"),
            (ValueError("Invalid configuration"), False, "Invalid configuration"),
            (RuntimeError(), False, "No additional error details were provided"),
        )
        for error, timed_out, expected in cases:
            with (
                self.subTest(error=type(error).__name__, timed_out=timed_out),
                tempfile.TemporaryDirectory() as tmp,
                redirect_stderr(io.StringIO()) as console,
            ):
                logger, path = configure_logging(Path(tmp), "errors", ["private-key"])
                try:
                    try:
                        raise error
                    except type(error) as caught:
                        log_turn_error(
                            logger, caught, settings, path, turn_timed_out=timed_out
                        )
                    record = json.loads(path.read_text())
                    self.assertIn(expected, console.getvalue())
                    self.assertIn(expected, record["data"]["reason"])
                    self.assertEqual(record["data"]["turn_timed_out"], timed_out)
                    self.assertEqual(record["data"]["error_type"], type(error).__name__)
                    self.assertIn("Traceback", record["traceback"])
                    self.assertNotIn("Traceback", console.getvalue())
                    self.assertNotIn(
                        "private-key", console.getvalue() + path.read_text()
                    )
                    if "private-key" in str(error):
                        self.assertIn("[REDACTED]", console.getvalue())
                finally:
                    close_logging(logger)


class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_activity_follows_local_and_exa_tool_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger, _ = configure_logging(Path(tmp), "activity")
            messages = []
            # Labels come from the plugin manifests and the shipped Exa config.
            diagnostics = Diagnostics(
                logger,
                SimpleNamespace(output_tokens=100, context_tokens=32768),
                [],
                messages.append,
                self_logged=SELF_LOGGED,
                labels=plugin_activity() | mcp_activity(ROOT / "mcp.exa.json"),
            )
            try:
                await diagnostics.on_llm_start(None, None, "instructions", [])
                for tool, expected in (
                    (search_articles, "Searching internal articles"),
                    (read_article_chunk, "Reading an article passage"),
                    (
                        SimpleNamespace(name="web_search_exa"),
                        "Searching the web with Exa",
                    ),
                    (
                        SimpleNamespace(name="web_fetch_exa"),
                        "Fetching web page content with Exa",
                    ),
                ):
                    await diagnostics.on_tool_start(None, None, tool)
                    self.assertIn(expected, messages[-1])
                    await diagnostics.on_tool_end(
                        None,
                        None,
                        tool,
                        '{"status":"error","message":"private payload"}',
                    )
                    self.assertIn("Tool returned", messages[-1])
                self.assertEqual(diagnostics.tool_calls, 4)
                self.assertIn("Model request 1", messages[0])
                self.assertNotIn("private payload", "\n".join(messages))
            finally:
                close_logging(logger)

    async def test_token_usage_logged_per_response_and_shown_only_when_verbose(self):
        for verbose in (False, True):
            with (
                self.subTest(verbose=verbose),
                tempfile.TemporaryDirectory() as tmp,
                redirect_stderr(io.StringIO()) as console,
            ):
                logger, path = configure_logging(Path(tmp), "usage", verbose=verbose)
                diagnostics = Diagnostics(logger, None, [], self_logged=SELF_LOGGED)
                try:
                    for input_tokens, output_tokens in ((100, 20), (150, 30)):
                        await diagnostics.on_llm_end(
                            None,
                            None,
                            ModelResponse(
                                output=[],
                                usage=Usage(
                                    requests=1,
                                    input_tokens=input_tokens,
                                    output_tokens=output_tokens,
                                    total_tokens=input_tokens + output_tokens,
                                ),
                                response_id=None,
                            ),
                        )
                    records = [
                        json.loads(line) for line in path.read_text().splitlines()
                    ]
                    self.assertEqual([r["event"] for r in records], ["token_usage"] * 2)
                    self.assertEqual(
                        [r["data"] for r in records],
                        [
                            {
                                "input_tokens": 100,
                                "output_tokens": 20,
                                "total_tokens": 120,
                            },
                            {
                                "input_tokens": 150,
                                "output_tokens": 30,
                                "total_tokens": 180,
                            },
                        ],
                    )
                    self.assertEqual(
                        console.getvalue().count("[usage]"), 2 if verbose else 0
                    )
                    if verbose:
                        self.assertIn(
                            "100 input tokens, 20 output tokens, 120 total tokens",
                            console.getvalue(),
                        )
                finally:
                    close_logging(logger)

    async def test_chunks_once_per_turn(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            redirect_stderr(io.StringIO()) as console,
        ):
            logger, path = configure_logging(Path(tmp), "readable", verbose=True)
            settings = SimpleNamespace(output_tokens=100, context_tokens=32768)
            diagnostics = Diagnostics(logger, settings, [], self_logged=SELF_LOGGED)
            first = {
                "chunk_id": "83eb4c3e-5b88-4349-9050-101b7ef261bb",
                "source": "forecast.md",
                "line_start": 1,
                "line_end": 5,
                "text": "UNIQUE_FIRST_CHUNK_TEXT",
                "rrf_score": 0.8,
            }
            second = first | {
                "chunk_id": "fe7802d3-a33d-425e-b529-f94fd60f9b51",
                "line_start": 6,
                "line_end": 10,
                "text": "UNIQUE_SECOND_CHUNK_TEXT",
            }
            search = search_articles
            read = read_article_chunk

            try:
                await diagnostics.on_llm_start(
                    None, None, "PRIVATE_INSTRUCTIONS", ["PRIVATE_HISTORY"]
                )
                await diagnostics.on_tool_start(None, None, search)
                await diagnostics.on_tool_end(
                    None,
                    None,
                    search,
                    json.dumps(
                        {
                            "status": "ok",
                            "chunks": [first],
                        }
                    ),
                )
                await diagnostics.on_tool_start(None, None, read)
                await diagnostics.on_tool_end(
                    None,
                    None,
                    read,
                    {
                        "status": "ok",
                        "chunks": [first, second],
                    },
                )
                await diagnostics.on_tool_end(
                    None, None, search, {"status": "empty", "chunks": []}
                )
                diagnostics.summary()
                raw = path.read_text()
                records = [json.loads(line) for line in raw.splitlines()]
                self.assertEqual(
                    [r["event"] for r in records],
                    [
                        "context_chunks",
                        "context_chunks",
                        "context_chunks",
                        "turn_summary",
                    ],
                )
                for text in (first["text"], second["text"]):
                    self.assertEqual(raw.count(text), 0)
                    self.assertEqual(console.getvalue().count(text), 1)
                for text in (
                    first["chunk_id"],
                    second["chunk_id"],
                    "PRIVATE_INSTRUCTIONS",
                    "PRIVATE_HISTORY",
                    "rrf_score",
                ):
                    self.assertNotIn(text, raw + console.getvalue())
                self.assertIn("1 already listed", records[1]["message"])
                self.assertIn("0 returned", records[2]["message"])
                self.assertEqual(
                    records[-1]["data"], {"tool_calls": 2, "unique_chunks": 2}
                )
                # A new user turn should display the same evidence again.
                new_turn = Diagnostics(logger, settings, [], self_logged=SELF_LOGGED)
                await new_turn.on_tool_end(None, None, search, {"chunks": [first]})
                self.assertEqual(path.read_text().count(first["text"]), 0)
            finally:
                close_logging(logger)

    async def test_context_and_tool_limits_still_apply(self):
        diagnostics = Diagnostics(
            None,
            SimpleNamespace(output_tokens=100, context_tokens=200),
            [],
            self_logged=SELF_LOGGED,
        )
        with self.assertRaisesRegex(RuntimeError, "Estimated context"):
            await diagnostics.on_llm_start(
                None, None, "instructions", ["large input" * 100]
            )
        for _ in range(10):
            await diagnostics.on_tool_start(None, None, read_article_chunk)
        with self.assertRaisesRegex(RuntimeError, "10 tool calls"):
            await diagnostics.on_tool_start(None, None, search_articles)

    async def test_configured_tool_budget_applies_to_local_and_external_tools(self):
        for maximum in (2, 24):
            with self.subTest(maximum=maximum):
                diagnostics = Diagnostics(
                    Mock(),
                    SimpleNamespace(max_tool_calls=maximum),
                    [],
                    self_logged=SELF_LOGGED,
                )
                external = SimpleNamespace(name="external_search")
                for index in range(maximum):
                    tool = read_article_chunk if index % 2 == 0 else external
                    await diagnostics.on_tool_start(None, None, tool)
                with self.assertRaisesRegex(
                    RuntimeError, f"MAX_TOOL_CALLS_PER_TURN={maximum}"
                ):
                    await diagnostics.on_tool_start(None, None, search_articles)
