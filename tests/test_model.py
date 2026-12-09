"""Protocol-level tests for Responses preference and safe compatibility fallback."""

import json
import logging
import unittest
from unittest.mock import Mock

import httpx
from agents import Agent, ModelSettings, RunConfig, Runner, SQLiteSession, function_tool
from openai import APIConnectionError, APIStatusError, AsyncOpenAI, NotFoundError
from openai.types.shared import Reasoning

from agent_with_tools.harness.model import ModelCaller


def response_output(output):
    return {
        "id": "resp_test",
        "object": "response",
        "created_at": 1,
        "model": "fixture",
        "status": "completed",
        "output": output,
        "usage": {"input_tokens": 10, "output_tokens": 2, "total_tokens": 12},
    }


def response_message(text):
    return {
        "type": "message",
        "id": "msg_test",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }


class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def check_tool_loop(self, fallback, effort=None):
        requests, executed = [], []

        @function_tool
        def lookup() -> str:
            """Read a fixture fact."""
            executed.append(True)
            return "violet lantern"

        def handle(request):
            body = json.loads(request.content)
            path = request.url.path
            requests.append((path, body))
            if path.endswith("/responses"):
                if fallback:
                    return httpx.Response(404, json={"error": {"message": "Not Found"}})
                output = (
                    [response_message("violet lantern")]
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
                return httpx.Response(200, json=response_output(output))
            message = (
                {"role": "assistant", "content": "violet lantern"}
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
                    "model": "fixture",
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

        logger = Mock(spec=logging.Logger)
        session = SQLiteSession("protocol-test")
        try:
            async with AsyncOpenAI(
                base_url="http://fixture/v1",
                api_key="test",
                max_retries=0,
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle)),
            ) as client:
                model = ModelCaller("fixture", client, logger)
                agent = Agent(
                    name="fixture",
                    model=model,
                    tools=[lookup],
                    model_settings=ModelSettings(
                        max_tokens=100,
                        parallel_tool_calls=False,
                        reasoning=Reasoning(effort=effort)
                        if effort is not None
                        else None,
                    ),
                )
                for question in (
                    "Remember Ada. Look up the code.",
                    "What was the answer?",
                ):
                    result = await Runner.run(
                        agent,
                        question,
                        session=session,
                        run_config=RunConfig(tracing_disabled=True),
                    )
                    self.assertEqual(result.final_output, "violet lantern")
                self.assertEqual(len(executed), 1)
                self.assertIn("Remember Ada", json.dumps(requests[-1][1]))
                self.assertTrue(await session.get_items())
                self.assertEqual(requests[0][0], "/v1/responses")
                for path, body in requests:
                    key = (
                        "reasoning"
                        if path.endswith("/responses")
                        else "reasoning_effort"
                    )
                    if effort is None:
                        self.assertNotIn(key, body)
                    else:
                        self.assertEqual(
                            body[key],
                            {"effort": effort} if key == "reasoning" else effort,
                        )
                if fallback:
                    self.assertEqual(
                        [path for path, _ in requests],
                        [
                            "/v1/responses",
                            "/v1/chat/completions",
                            "/v1/chat/completions",
                            "/v1/chat/completions",
                        ],
                    )
                    logger.warning.assert_called_once()
                else:
                    self.assertTrue(
                        all(path == "/v1/responses" for path, _ in requests)
                    )
                    logger.warning.assert_not_called()
        finally:
            session.close()

    async def test_responses_preferred_with_tools_and_history(self):
        await self.check_tool_loop(False)

    async def test_chat_fallback_cached_with_tools_and_history(self):
        await self.check_tool_loop(True)

    async def test_reasoning_effort_sent_to_both_apis(self):
        for fallback in (False, True):
            for effort in ("none", "high"):
                with self.subTest(fallback=fallback, effort=effort):
                    await self.check_tool_loop(fallback, effort)

    async def test_only_capability_errors_trigger_fallback(self):
        cases = [
            (405, "Method Not Allowed", None, True),
            (501, "Not Implemented", None, True),
            (400, "Responses API is not supported", None, True),
            (422, "This provider does not support the Responses API", None, True),
            (404, "Model not found", "model_not_found", False),
            (400, "temperature is not supported by the Responses API", None, False),
            (400, "Input exceeds context limit", None, False),
            (401, "Unauthorized", None, False),
            (403, "Forbidden", None, False),
            (429, "Rate limit exceeded", None, False),
            (500, "Internal server error", None, False),
            (503, "Responses API unavailable", None, False),
        ]
        for status, message, code, fallback in cases:
            with self.subTest(status=status, message=message):
                paths = []

                def handle(
                    request, paths=paths, status=status, message=message, code=code
                ):
                    paths.append(request.url.path)
                    return httpx.Response(
                        status, json={"error": {"message": message, "code": code}}
                    )

                async with AsyncOpenAI(
                    base_url="http://fixture/v1",
                    api_key="test",
                    max_retries=0,
                    http_client=httpx.AsyncClient(
                        transport=httpx.MockTransport(handle)
                    ),
                ) as client:
                    model = ModelCaller("fixture", client, Mock(spec=logging.Logger))
                    with self.assertRaises(APIStatusError):
                        await Runner.run(
                            Agent(name="test", model=model),
                            "hello",
                            run_config=RunConfig(tracing_disabled=True),
                        )
                    self.assertEqual(
                        paths,
                        ["/v1/responses"]
                        + (["/v1/chat/completions"] if fallback else []),
                    )

    async def test_connection_error_does_not_fallback(self):
        paths = []

        def handle(request):
            paths.append(request.url.path)
            raise httpx.ConnectError("fixture unavailable", request=request)

        async with AsyncOpenAI(
            base_url="http://fixture/v1",
            api_key="test",
            max_retries=0,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle)),
        ) as client:
            with self.assertRaises(APIConnectionError):
                await Runner.run(
                    Agent(
                        name="test",
                        model=ModelCaller("fixture", client, Mock(spec=logging.Logger)),
                    ),
                    "hello",
                    run_config=RunConfig(tracing_disabled=True),
                )
        self.assertEqual(paths, ["/v1/responses"])

    async def test_stream_fallback_only_before_output(self):
        for emitted in (False, True):
            with self.subTest(emitted=emitted):
                error = NotFoundError(
                    "Not Found",
                    body={"message": "Not Found"},
                    response=httpx.Response(
                        404,
                        request=httpx.Request("POST", "http://fixture/v1/responses"),
                    ),
                )

                async def responses(emitted=emitted, error=error):
                    if emitted:
                        yield "first event"
                    raise error

                async def chat():
                    yield "chat event"

                model = ModelCaller("fixture", Mock(), Mock(spec=logging.Logger))
                model.responses.stream_response = Mock(side_effect=lambda: responses())
                model.chat.stream_response = Mock(side_effect=lambda: chat())
                events = []
                if emitted:
                    with self.assertRaises(NotFoundError):
                        async for event in model.stream_response():
                            events.append(event)
                    self.assertEqual(events, ["first event"])
                    model.chat.stream_response.assert_not_called()
                else:
                    events = [event async for event in model.stream_response()]
                    self.assertEqual(events, ["chat event"])
                    model.chat.stream_response.assert_called_once()
