"""Tool logs report execution arguments without relying on a turn-local cache."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from langchain.tools import ToolRuntime

from agent_with_tools.articles.tools import (
    read_article_chunk,
    search_articles,
)
from agent_with_tools.cli import Diagnostics
from agent_with_tools.context import AgentContext


class ToolLoggingTests(unittest.IsolatedAsyncioTestCase):
    def context(self, store, tool, arguments):
        return ToolRuntime(
            state={},
            config={},
            stream_writer=lambda _: None,
            store=None,
            context=AgentContext(articles=store),
            tool_call_id="test-call",
        )

    async def test_read_from_prior_turn_keeps_exact_uuid_and_resolves_label(self):
        chunk_id = "83eb4c3e-5b88-4349-9050-101b7ef261bb"
        chunk = {
            "chunk_id": chunk_id,
            "source": "forecast.md",
            "line_start": 10,
            "line_end": 20,
            "text": "evidence",
        }
        store = SimpleNamespace(
            logger=Mock(),
            read_chunk=Mock(return_value={"status": "ok", "chunks": [chunk]}),
        )
        arguments = {"chunk_id": chunk_id, "neighbors": 1}
        context = self.context(store, read_article_chunk, arguments)
        diagnostics = Diagnostics(store.logger, None, [])
        self.assertEqual(diagnostics.chunks, set())  # The UUID is absent in this turn.
        await diagnostics.on_tool_start(context, None, read_article_chunk)
        result = await read_article_chunk.ainvoke({**arguments, "runtime": context})
        self.assertEqual(json.loads(result)["chunks"], [chunk])
        store.read_chunk.assert_called_once_with(chunk_id, 1)
        store.logger.info.assert_called_once()
        call = store.logger.info.call_args
        self.assertEqual(call.kwargs["extra"]["data"]["arguments"], arguments)
        self.assertIn("forecast.md, lines 10-20", call.args[0])
        self.assertNotIn("unrecognized", call.args[0])

    async def test_search_logs_once_at_execution(self):
        store = SimpleNamespace(
            logger=Mock(), search=AsyncMock(return_value={"chunks": []})
        )
        arguments = {"query": "AI", "limit": 4}
        context = self.context(store, search_articles, arguments)
        diagnostics = Diagnostics(store.logger, None, [])
        await diagnostics.on_tool_start(context, None, search_articles)
        await search_articles.ainvoke({**arguments, "runtime": context})
        store.search.assert_awaited_once_with("AI", 4)
        store.logger.info.assert_called_once()
        self.assertEqual(
            store.logger.info.call_args.kwargs["extra"]["data"],
            {
                "name": "search_articles",
                "arguments": arguments,
            },
        )

    async def test_search_document_scope_is_forwarded_and_logged(self):
        for document_ids in (["document-one", "document-two"], []):
            with self.subTest(document_ids=document_ids):
                store = SimpleNamespace(
                    logger=Mock(), search=AsyncMock(return_value={"chunks": []})
                )
                arguments = {
                    "query": "AI",
                    "limit": 2,
                    "document_ids": document_ids,
                }
                context = self.context(store, search_articles, arguments)
                await search_articles.ainvoke({**arguments, "runtime": context})
                store.search.assert_awaited_once_with(
                    "AI", 2, document_ids=document_ids
                )
                self.assertEqual(
                    store.logger.info.call_args.kwargs["extra"]["data"]["arguments"],
                    arguments,
                )

    async def test_full_hook_lifecycle_does_not_duplicate_tool_event(self):
        logger = Mock()
        store = SimpleNamespace(
            logger=logger,
            search=AsyncMock(return_value={"status": "empty", "chunks": []}),
        )
        arguments = {"query": "AI", "limit": 4}
        context = self.context(store, search_articles, arguments)
        diagnostics = Diagnostics(logger, None, [])
        await diagnostics.on_llm_end(
            context,
            None,
            SimpleNamespace(
                usage_metadata={
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "total_tokens": 15,
                },
                output=[
                    SimpleNamespace(
                        type="function_call",
                        name="search_articles",
                        arguments=json.dumps(arguments),
                    )
                ],
            ),
        )
        await diagnostics.on_tool_start(context, None, search_articles)
        result = await search_articles.ainvoke({**arguments, "runtime": context})
        await diagnostics.on_tool_end(context, None, search_articles, result)
        events = [call.kwargs["extra"]["event"] for call in logger.info.call_args_list]
        self.assertEqual(events, ["token_usage", "tool_selected", "context_chunks"])

    async def test_external_tool_hook_keeps_arguments(self):
        logger = Mock()
        diagnostics = Diagnostics(logger, None, [])
        await diagnostics.on_tool_start(
            SimpleNamespace(tool_arguments='{"query":"test"}'),
            None,
            SimpleNamespace(name="external_search"),
        )
        logger.info.assert_called_once()
        self.assertEqual(
            logger.info.call_args.kwargs["extra"]["data"],
            {
                "name": "external_search",
                "arguments": {"query": "test"},
            },
        )

    async def test_missing_and_invalid_references_preserve_supplied_argument(self):
        for supplied, error in (
            ("83eb4c3e-5b88-4349-9050-101b7ef261bb", None),
            ("invalid-id", ValueError("invalid UUID")),
        ):
            with self.subTest(supplied=supplied):
                store = SimpleNamespace(
                    logger=Mock(),
                    read_chunk=Mock(
                        return_value={"status": "empty", "chunks": []},
                        side_effect=error,
                    ),
                )
                arguments = {"chunk_id": supplied, "neighbors": 1}
                context = self.context(store, read_article_chunk, arguments)
                if error:
                    with self.assertRaisesRegex(ValueError, "invalid UUID"):
                        await read_article_chunk.ainvoke(
                            {**arguments, "runtime": context}
                        )
                else:
                    await read_article_chunk.ainvoke({**arguments, "runtime": context})
                store.logger.info.assert_called_once()
                call = store.logger.info.call_args
                self.assertIn(supplied, call.args[0])
                self.assertEqual(call.kwargs["extra"]["data"]["arguments"], arguments)
