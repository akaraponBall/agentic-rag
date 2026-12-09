"""Direct Agents SDK tools for local articles."""

import json
from typing import Annotated

from agents import RunContextWrapper, function_tool

from ...harness.context import AgentContext
from ...harness.logging_config import log_tool_call
from .prompts import (
    INGEST_ARTICLES_DESCRIPTION,
    READ_ARTICLE_CHUNK_CHUNK_ID_DESCRIPTION,
    READ_ARTICLE_CHUNK_DESCRIPTION,
    READ_ARTICLE_CHUNK_NEIGHBORS_DESCRIPTION,
    SEARCH_ARTICLES_DESCRIPTION,
    SEARCH_ARTICLES_DOCUMENT_IDS_DESCRIPTION,
    SEARCH_ARTICLES_LIMIT_DESCRIPTION,
    SEARCH_ARTICLES_QUERY_DESCRIPTION,
)
from .store import KnowledgeStore


def tool_error(context, error):
    context.context.articles.logger.error(
        "Tool failed: %s",
        error,
        exc_info=(type(error), error, error.__traceback__),
        extra={"event": "tool_error", "console": True},
    )
    return json.dumps({"status": "error", "message": str(error), "chunks": []})


@function_tool(
    description_override=INGEST_ARTICLES_DESCRIPTION,
    failure_error_function=None,
)
async def ingest_articles(context: RunContextWrapper[KnowledgeStore]) -> dict:
    return await context.context.ingest()


@function_tool(
    description_override=SEARCH_ARTICLES_DESCRIPTION,
    failure_error_function=tool_error,
)
async def search_articles(
    context: RunContextWrapper[AgentContext],
    query: Annotated[str, SEARCH_ARTICLES_QUERY_DESCRIPTION],
    limit: Annotated[int, SEARCH_ARTICLES_LIMIT_DESCRIPTION] = 4,
    document_ids: Annotated[
        list[str] | None, SEARCH_ARTICLES_DOCUMENT_IDS_DESCRIPTION
    ] = None,
) -> str:
    store = context.context.articles
    arguments: dict = {"query": query, "limit": limit}
    if document_ids is not None:
        arguments["document_ids"] = document_ids
    log_tool_call(store.logger, "search_articles", arguments)
    result = (
        await store.search(query, limit)
        if document_ids is None
        else await store.search(query, limit, document_ids=document_ids)
    )
    return json.dumps(result, ensure_ascii=False)


@function_tool(
    description_override=READ_ARTICLE_CHUNK_DESCRIPTION,
    failure_error_function=tool_error,
)
async def read_article_chunk(
    context: RunContextWrapper[AgentContext],
    chunk_id: Annotated[str, READ_ARTICLE_CHUNK_CHUNK_ID_DESCRIPTION],
    neighbors: Annotated[int, READ_ARTICLE_CHUNK_NEIGHBORS_DESCRIPTION] = 1,
) -> str:
    store = context.context.articles
    result = None
    try:
        result = store.read_chunk(chunk_id, neighbors)
    finally:
        # Resolve the label from this read, even when the UUID came from prior history.
        chunk = next(
            (
                item
                for item in (result or {}).get("chunks", [])
                if item["chunk_id"] == chunk_id
            ),
            None,
        )
        log_tool_call(
            store.logger,
            "read_article_chunk",
            {"chunk_id": chunk_id, "neighbors": neighbors},
            chunk,
        )
    return json.dumps(result, ensure_ascii=False)
