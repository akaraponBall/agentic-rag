"""Audit real SDK traces without cloud credentials or network calls."""

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx2 as httpx
from langchain.agents import create_agent
from langchain.tools import tool
from langfuse import Langfuse
from openai import AsyncOpenAI
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from agent_with_tools.config import Settings
from agent_with_tools.logging_config import close_logging, configure_logging
from agent_with_tools.model import ModelCaller
from agent_with_tools.observability import Observability


class ObservabilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_and_incomplete_configuration(self):
        settings = SimpleNamespace(api_key="local", embedding_key="local")
        for env, enabled in (
            ({}, False),
            ({"LANGFUSE_ENABLED": "false", "LANGFUSE_PUBLIC_KEY": "test"}, False),
        ):
            with patch.dict(os.environ, env, clear=True):
                obs = Observability(Mock(), settings)
                self.assertEqual(obs.enabled, enabled)
                await obs.close()
        with (
            patch.dict(os.environ, {"LANGFUSE_ENABLED": "true"}, clear=True),
            self.assertRaisesRegex(ValueError, "both"),
        ):
            Observability(Mock(), settings)

    async def test_real_traces_for_both_model_apis_and_errors(self):
        for fallback in (False, True):
            with self.subTest(fallback=fallback):
                await self.audit(fallback)

    async def audit(self, fallback):
        exporter = InMemorySpanExporter()
        logger = Mock()
        executed = []
        model_name = "vendor/private-fixture-model"

        @tool
        async def lookup() -> str:
            """Retrieve a public fixture passage."""
            executed.append(True)
            return "public passage with model-secret"

        def handle(request):
            self.assertEqual(request.url.host, "openrouter.ai")
            self.assertTrue(request.url.path.startswith("/api/v1/"))
            self.assertEqual(request.headers["authorization"], "Bearer model-secret")
            self.assertEqual(json.loads(request.content)["model"], model_name)
            if request.url.path.endswith("/responses"):
                if fallback:
                    return httpx.Response(404, json={"error": {"message": "Not Found"}})
                output = (
                    [
                        {
                            "type": "message",
                            "id": "msg_test",
                            "role": "assistant",
                            "status": "completed",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": "fixture answer",
                                    "annotations": [],
                                }
                            ],
                        }
                    ]
                    if executed
                    else [
                        {
                            "type": "function_call",
                            "id": "fc_test",
                            "call_id": "call_test",
                            "name": "lookup",
                            "arguments": "{}",
                            "status": "completed",
                        }
                    ]
                )
                return httpx.Response(
                    200,
                    json={
                        "id": "resp_test",
                        "object": "response",
                        "created_at": 1,
                        "model": model_name,
                        "status": "completed",
                        "output": output,
                        "usage": {
                            "input_tokens": 10,
                            "output_tokens": 2,
                            "total_tokens": 12,
                        },
                    },
                )
            message = (
                {
                    "role": "assistant",
                    "content": "fixture answer",
                    "reasoning_content": "fixture thinking",
                }
                if executed
                else {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_test",
                            "type": "function",
                            "function": {"name": "lookup", "arguments": "{}"},
                        }
                    ],
                }
            )
            return httpx.Response(
                200,
                json={
                    "id": "chat_test",
                    "object": "chat.completion",
                    "created": 1,
                    "model": model_name,
                    "choices": [
                        {
                            "index": 0,
                            "message": message,
                            "finish_reason": "stop" if executed else "tool_calls",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 2,
                        "total_tokens": 12,
                    },
                },
            )

        # Exercise the production client/masking/processor, swapping only the wire exporter.
        def make_client(**kwargs):
            return Langfuse(**kwargs, span_exporter=exporter)

        env = {
            "DGX_MODEL_CALL": "false",
            "OPENROUTER_API_KEY": "model-secret",
            "MODEL_NAME": model_name,
            "EMBEDDING_MODEL": "vendor/embedding-fixture",
            "LANGFUSE_PUBLIC_KEY": f"pk-fixture-{fallback}",
            "LANGFUSE_SECRET_KEY": "sk-fixture",
            "LANGFUSE_BASE_URL": "http://unused",
            "LANGSMITH_TRACING": "true",
        }
        with (
            patch.dict(os.environ, env, clear=True),
            patch("agent_with_tools.config.load_dotenv"),
            patch("langfuse.Langfuse", side_effect=make_client),
            patch(
                "langchain_core.tracers.langchain.LangChainTracer.__init__",
                side_effect=AssertionError("Unexpected LangSmith tracer"),
            ) as langsmith_tracer,
        ):
            settings = Settings.load()
            obs = Observability(logger, settings)
            try:
                async with AsyncOpenAI(
                    max_retries=0,
                    api_key=settings.api_key,
                    base_url=settings.endpoint,
                    http_client=httpx.AsyncClient(
                        transport=httpx.MockTransport(handle)
                    ),
                ) as client:
                    model = ModelCaller(
                        settings.model, client, logger, output_tokens=100
                    )
                    agent = create_agent(
                        model.responses,
                        [lookup],
                        name="local assistant",
                        middleware=[model],
                    )
                    # Long history used to evict input.value/model attributes at
                    # the OTel default limit of 128, with repeated warnings.
                    question = [
                        {
                            "role": "user" if i % 2 == 0 else "assistant",
                            "content": f"history message {i}",
                        }
                        for i in range(180)
                    ]
                    question.append(
                        {"role": "user", "content": "question model-secret"}
                    )
                    result = await asyncio.wait_for(
                        obs.run_turn(
                            agent,
                            "question model-secret",
                            messages=question,
                            context=None,
                            session_id="conversation:corpus",
                            recursion_limit=100,
                        ),
                        timeout=10,
                    )
                    self.assertEqual(result["messages"][-1].text, "fixture answer")
                    langsmith_tracer.assert_not_called()
                    with (
                        self.assertRaises(asyncio.CancelledError),
                        obs.turn("cancel", "conversation:corpus", "fixture"),
                    ):
                        raise asyncio.CancelledError()
                    with (
                        self.assertRaisesRegex(RuntimeError, "injected"),
                        obs.turn("failure", "conversation:corpus", "fixture"),
                    ):
                        raise RuntimeError("injected")
                    assert obs.client is not None
                    obs.client.flush()
                    spans = exporter.get_finished_spans()
                    self.assertTrue(all(s.dropped_attributes == 0 for s in spans))
                    generations = [
                        s
                        for s in spans
                        if (s.attributes or {}).get("langfuse.observation.type")
                        == "generation"
                    ]
                    self.assertTrue(generations)
                    successful_generations = [
                        s
                        for s in generations
                        if (s.attributes or {}).get("langfuse.observation.output")
                    ]
                    self.assertTrue(successful_generations)
                    self.assertTrue(
                        all(
                            (s.attributes or {}).get("langfuse.observation.input")
                            for s in successful_generations
                        )
                    )
                    attrs = [dict(span.attributes or {}) for span in spans]
                    serialized = json.dumps(attrs, default=str)
                    self.assertNotIn("model-secret", serialized)
                    self.assertNotIn(model_name, serialized)
                    self.assertIn("[REDACTED]", serialized)
                    self.assertIn("fixture answer", serialized)
                    self.assertIn("public passage", serialized)
                    self.assertIn("conversation:corpus", serialized)
                    self.assertIn("fixture", serialized)
                    self.assertIn("langfuse.observation.usage_details", serialized)
                    self.assertIn("history message 179", serialized)
                    self.assertTrue(
                        any(
                            (s.attributes or {}).get("langfuse.observation.type")
                            == "tool"
                            for s in spans
                        )
                    )
                    roots = [s for s in spans if s.name == "rag-turn"]
                    self.assertEqual(len(roots), 3)
                    success = next(
                        s
                        for s in roots
                        if (s.attributes or {}).get("langfuse.observation.output")
                        == "fixture answer"
                    )
                    children = [
                        s
                        for s in spans
                        if s.context.trace_id == success.context.trace_id
                        and s.name != "rag-turn"
                    ]
                    self.assertTrue(children)
                    self.assertTrue(all(s.parent is not None for s in children))
            finally:
                await obs.close()


class ConciseLogTests(unittest.TestCase):
    def test_payloads_are_summarized_and_console_records_not_mutated(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger, path = configure_logging(Path(tmp), "concise")
            try:
                logger.info("LONG QUESTION", extra={"event": "user_question"})
                logger.info("LONG ANSWER", extra={"event": "answer"})
                logger.info(
                    "tool(query)",
                    extra={
                        "event": "tool_selected",
                        "data": {"name": "search", "arguments": {"query": "PAYLOAD"}},
                    },
                )
                logger.info(
                    "[retrieved chunks] 1 returned\nCHUNK PAYLOAD",
                    extra={"event": "context_chunks"},
                )
                logger.info("EXTERNAL PAYLOAD", extra={"event": "tool_result"})
                text = path.read_text()
                for payload in ("LONG QUESTION", "LONG ANSWER", "PAYLOAD"):
                    self.assertNotIn(payload, text)
                records = [json.loads(line) for line in text.splitlines()]
                self.assertEqual(records[0]["data"]["characters"], 13)
                self.assertEqual(records[2]["data"], {"name": "search"})
            finally:
                close_logging(logger)
