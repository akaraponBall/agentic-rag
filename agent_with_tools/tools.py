"""Direct Agents SDK tools; the application owns their KnowledgeStore context."""

import json

from agents import RunContextWrapper, function_tool

from .store import KnowledgeStore


def log_tool_call(logger, name, arguments, chunk=None):
    """Keep exact execution arguments in data and a readable reference in the message."""
    displayed = arguments
    if chunk is not None:
        displayed = {
            **arguments,
            "chunk_id": f"{chunk['source']}, lines {chunk['line_start']}-{chunk['line_end']}",
        }
    logger.info(
        f"[agent chose] {name}({json.dumps(displayed, ensure_ascii=False)})",
        extra={
            "event": "tool_selected",
            "data": {"name": name, "arguments": arguments},
            "console": True,
        },
    )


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
    log_tool_call(
        context.context.logger, "search_articles", {"query": query, "limit": limit}
    )
    return json.dumps(await context.context.search(query, limit), ensure_ascii=False)


@function_tool(failure_error_function=tool_error)
async def read_article_chunk(
    context: RunContextWrapper[KnowledgeStore], chunk_id: str, neighbors: int = 1
) -> str:
    """Read a returned chunk plus 0..2 adjacent chunks on each side.

    Use returned chunk IDs to inspect surrounding evidence, never file paths.
    """
    result = None
    try:
        result = context.context.read_chunk(chunk_id, neighbors)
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
            context.context.logger,
            "read_article_chunk",
            {"chunk_id": chunk_id, "neighbors": neighbors},
            chunk,
        )
    return json.dumps(result, ensure_ascii=False)
