"""Protocol-level tests for Responses preference and safe compatibility fallback."""

import json
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import httpx2 as httpx
from langchain.agents import create_agent
from langchain.messages import HumanMessage
from langchain.tools import tool
from openai import APIConnectionError, APIStatusError, AsyncOpenAI

from agent_with_tools.model import ModelCaller, OutputTokenLimitError, build_agent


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
    async def check_tool_loop(self, fallback, effort=None, *, late=False):
        requests, executed = [], []

        @tool
        def lookup() -> str:
            """Read a fixture fact."""
            executed.append(True)
            return "violet lantern"

        def handle(request):
            body = json.loads(request.content)
            path = request.url.path
            requests.append((path, body))
            if path.endswith("/responses"):
                if fallback and (not late or executed):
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
        async with AsyncOpenAI(
            base_url="http://fixture/v1",
            api_key="test",
            max_retries=0,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle)),
        ) as client:
            agent = build_agent(
                SimpleNamespace(
                    model="fixture",
                    max_turns=2,
                    output_tokens=100,
                    reasoning_effort=effort,
                ),
                client,
                logger,
                instructions="Use the fixture tool when requested.",
                tools=[lookup],
                middleware=[],
            )
            messages = []
            for question in ("Remember Ada. Look up the code.", "What was the answer?"):
                result = await agent.ainvoke(
                    {"messages": [*messages, HumanMessage(content=question)]}
                )
                messages = result["messages"]
                self.assertEqual(messages[-1].text, "violet lantern")
            self.assertEqual(len(executed), 1)
            self.assertIn("Remember Ada", json.dumps(requests[-1][1]))
            self.assertEqual(requests[0][0], "/v1/responses")
            for path, body in requests:
                is_responses = path.endswith("/responses")
                key = "reasoning" if is_responses else "reasoning_effort"
                self.assertEqual(
                    body["max_output_tokens" if is_responses else "max_tokens"], 100
                )
                self.assertFalse(body["parallel_tool_calls"])
                if effort is None:
                    self.assertNotIn(key, body)
                else:
                    self.assertEqual(
                        body[key], {"effort": effort} if is_responses else effort
                    )
            routes = [path for path, _ in requests]
            if fallback:
                self.assertEqual(
                    routes,
                    [
                        "/v1/responses",
                        "/v1/responses" if late else "/v1/chat/completions",
                        "/v1/chat/completions",
                        "/v1/chat/completions",
                    ],
                )
                logger.warning.assert_called_once()
                if late:
                    tool_messages = [
                        item
                        for item in requests[2][1]["messages"]
                        if item["role"] == "tool"
                    ]
                    self.assertEqual(
                        [
                            (item["tool_call_id"], item["content"])
                            for item in tool_messages
                        ],
                        [("call_test", "violet lantern")],
                    )
            else:
                self.assertTrue(all(path == "/v1/responses" for path in routes))
                logger.warning.assert_not_called()

    async def test_late_fallback_preserves_completed_tools(self):
        await self.check_tool_loop(True, late=True)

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
                    model = ModelCaller(
                        "fixture", client, Mock(spec=logging.Logger), output_tokens=100
                    )
                    agent = create_agent(model.responses, middleware=[model])
                    with self.assertRaises(APIStatusError):
                        await agent.ainvoke(
                            {"messages": [HumanMessage(content="hello")]}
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
            model = ModelCaller(
                "fixture", client, Mock(spec=logging.Logger), output_tokens=100
            )
            agent = create_agent(model.responses, middleware=[model])
            with self.assertRaises(APIConnectionError):
                await agent.ainvoke({"messages": [HumanMessage(content="hello")]})
        self.assertEqual(paths, ["/v1/responses"])

    async def test_output_length_termination_fails_the_turn(self):
        for fallback in (False, True):
            with self.subTest(fallback=fallback):

                def handle(request, fallback=fallback):
                    if request.url.path.endswith("/responses"):
                        if fallback:
                            return httpx.Response(
                                404, json={"error": {"message": "Not Found"}}
                            )
                        payload = response_output([response_message("partial")])
                        payload.update(
                            status="incomplete",
                            incomplete_details={"reason": "max_output_tokens"},
                        )
                        return httpx.Response(200, json=payload)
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
                                    "message": {
                                        "role": "assistant",
                                        "content": "partial",
                                    },
                                    "finish_reason": "length",
                                }
                            ],
                        },
                    )

                async with AsyncOpenAI(
                    base_url="http://fixture/v1",
                    api_key="test",
                    max_retries=0,
                    http_client=httpx.AsyncClient(
                        transport=httpx.MockTransport(handle)
                    ),
                ) as client:
                    model = ModelCaller(
                        "fixture", client, Mock(spec=logging.Logger), output_tokens=100
                    )
                    agent = create_agent(model.responses, middleware=[model])
                    with self.assertRaises(OutputTokenLimitError):
                        await agent.ainvoke(
                            {"messages": [HumanMessage(content="hello")]}
                        )
