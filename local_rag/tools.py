"""Direct Agents SDK tools; the application owns their KnowledgeStore context."""

import json

from agents import RunContextWrapper, function_tool

from .store import KnowledgeStore


def tool_error(context, error):
    context.context.logger.error(
        "Tool failed: %s",
        error,
        exc_info=(type(error), error, error.__traceback__),
        extra={"event": "tool_error", "console": True},
    )
    return json.dumps({"status": "error", "message": str(error), "chunks": []})


@function_tool(failure_error_function=None)
async def ingest_articles(context: RunContextWrapper[KnowledgeStore]) -> dict:
    """Index the configured article directory. Called by startup administration."""
    return await context.context.ingest()


@function_tool(failure_error_function=tool_error)
async def search_articles(
    context: RunContextWrapper[KnowledgeStore], query: str, limit: int = 4
) -> str:
    """Search articles using semantic AND BM25 retrieval fused by Qdrant RRF.

    Rephrase/decompose queries when evidence is missing. Returns source chunks,
    line ranges and IDs. Limit must be 1..8.
    """
    return json.dumps(await context.context.search(query, limit), ensure_ascii=False)


@function_tool(failure_error_function=tool_error)
async def read_article_chunk(
    context: RunContextWrapper[KnowledgeStore], chunk_id: str, neighbors: int = 1
) -> str:
    """Read a returned chunk plus 0..2 adjacent chunks on each side.

    Use returned chunk IDs to inspect surrounding evidence, never file paths.
    """
    return json.dumps(context.context.read_chunk(chunk_id, neighbors), ensure_ascii=False)
