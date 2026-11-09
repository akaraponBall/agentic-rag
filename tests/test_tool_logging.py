"""Tool logs report execution arguments without relying on a turn-local cache."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from agents.tool_context import ToolContext

from agent_with_tools.cli import Diagnostics
from agent_with_tools.tools import (
    get_document_relationships,
    read_article_chunk,
    read_document,
    search_articles,
    search_document_graph,
)


class ToolLoggingTests(unittest.IsolatedAsyncioTestCase):
    def context(self, store, tool, arguments):
        return ToolContext(
            context=store,
            tool_name=tool.name,
            tool_call_id="test-call",
            tool_arguments=json.dumps(arguments),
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
        result = await read_article_chunk.on_invoke_tool(context, json.dumps(arguments))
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
        await search_articles.on_invoke_tool(context, json.dumps(arguments))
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
                await search_articles.on_invoke_tool(context, json.dumps(arguments))
                store.search.assert_awaited_once_with(
                    "AI", 2, document_ids=document_ids
                )
                self.assertEqual(
                    store.logger.info.call_args.kwargs["extra"]["data"]["arguments"],
                    arguments,
                )

    async def test_document_tools_delegate_paging_and_log_once(self):
        cases = (
            (
                search_document_graph,
                "search",
                {"query": "น้ำท่วม", "limit": 2, "offset": 4, "known_by": "2026-09-03"},
                {"documents": [{"document_id": "doc-one"}], "next_offset": 6},
            ),
            (
                get_document_relationships,
                "relationships",
                {
                    "document_id": "doc-one",
                    "limit": 3,
                    "offset": 6,
                    "known_by": "2026-09-03",
                },
                {"relationships": [{"document_id": "doc-two"}], "next_offset": 9},
            ),
            (
                read_document,
                "read",
                {"document_id": "doc-one", "offset": 100, "max_chars": 200},
                {
                    "document": {"document_id": "doc-one"},
                    "text": "หลักฐาน",
                    "next_offset": 300,
                },
            ),
        )
        for tool, method, arguments, payload in cases:
            with self.subTest(tool=tool.name):
                store = SimpleNamespace(logger=Mock())
                retrieval = SimpleNamespace(**{method: AsyncMock(return_value=payload)})
                context = self.context(store, tool, arguments)
                diagnostics = Diagnostics(store.logger, None, [])
                with patch(
                    "agent_with_tools.document_retrieval.DocumentRetrieval",
                    return_value=retrieval,
                ) as factory:
                    await diagnostics.on_tool_start(context, None, tool)
                    result = await tool.on_invoke_tool(context, json.dumps(arguments))
                    await diagnostics.on_tool_end(context, None, tool, result)
                factory.assert_called_once_with(store)
                getattr(retrieval, method).assert_awaited_once_with(**arguments)
                self.assertEqual(json.loads(result), payload)
                selected = [
                    call
                    for call in store.logger.info.call_args_list
                    if call.kwargs["extra"]["event"] == "tool_selected"
                ]
                self.assertEqual(len(selected), 1)
                self.assertEqual(
                    selected[0].kwargs["extra"]["data"],
                    {
                        "name": tool.name,
                        "arguments": arguments,
                    },
                )

    async def test_document_tool_failure_uses_existing_error_contract(self):
        store = SimpleNamespace(logger=Mock())
        retrieval = SimpleNamespace(
            read=AsyncMock(side_effect=ValueError("Stale document ID"))
        )
        arguments = {"document_id": "stale-id"}
        context = self.context(store, read_document, arguments)
        with patch(
            "agent_with_tools.document_retrieval.DocumentRetrieval",
            return_value=retrieval,
        ):
            result = json.loads(
                await read_document.on_invoke_tool(context, json.dumps(arguments))
            )
        self.assertEqual(
            result,
            {
                "status": "error",
                "message": "Stale document ID",
                "chunks": [],
            },
        )
        retrieval.read.assert_awaited_once_with(
            document_id="stale-id", offset=0, max_chars=12000
        )
        store.logger.error.assert_called_once()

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
                usage=SimpleNamespace(
                    input_tokens=10, output_tokens=5, total_tokens=15
                ),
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
        result = await search_articles.on_invoke_tool(context, json.dumps(arguments))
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
                await read_article_chunk.on_invoke_tool(context, json.dumps(arguments))
                store.logger.info.assert_called_once()
                call = store.logger.info.call_args
                self.assertIn(supplied, call.args[0])
                self.assertEqual(call.kwargs["extra"]["data"]["arguments"], arguments)
