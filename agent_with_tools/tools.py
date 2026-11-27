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
    """Prepare the internal document index before retrieval begins.

    Called by application startup administration, not exposed to the chat agent.
    Recursively indexes nonempty UTF-8 .md, .markdown, and .txt files from the
    configured articles directory; unsupported files, including PDFs, are skipped.
    Reuses an unchanged valid index or builds and publishes a replacement snapshot.
    This updates the derived search index, not the source documents.

    Returns a manifest with collection name, fingerprint, article and chunk counts,
    index configuration, and a reused flag. Failures propagate to startup;
    a failed rebuild preserves the previously published snapshot.
    """
    return await context.context.ingest()


@function_tool(failure_error_function=tool_error)
async def search_articles(
    context: RunContextWrapper[KnowledgeStore],
    query: str,
    limit: int = 4,
    document_ids: list[str] | None = None,
) -> str:
    """Find evidence in indexed internal documents using hybrid search.

    Use for document-specific or organization-specific questions. Searches the
    active article index, not the web or live files. Combines semantic similarity
    and BM25 keyword retrieval using reciprocal rank fusion (RRF).

    Write a focused query containing the topic and relevant names, terms, or exact
    identifiers. Make follow-up queries self-contained. Start with the default
    limit; increase it for broader coverage, or rephrase/decompose the query if
    results do not answer the question. Use read_article_chunk only when a hit
    needs surrounding context; search results already contain the chunk text.
    Use document IDs from passage results to scope the search. Set document_ids
    to JSON null for corpus search. An empty list selects no documents.

    Returns JSON with status (ok, empty, or degraded), query, retrieval method, and chunks.
    Degraded results use local BM25 only because query embedding is unavailable;
    disclose that limitation. Rephrasing cannot repair an embedding outage. Empty
    degraded results do not establish absence, especially for cross-language queries.
    Each chunk includes text, source filename, line_start, line_end, chunk_id,
    chunk_index, character offsets, and rrf_score (bm25_score when degraded). Cite supporting text as
    [source filename, lines X-Y]; pass chunk_id to read_article_chunk.
    RRF scores rank relevance, not factual confidence. Results are a selected
    subset, not an exhaustive inventory. Empty results do not prove absence.
    On failure, returns status error, a message, and an empty chunks list;
    distinguish this from a successful search with no hits.

    Args:
        query: Nonempty search text, at most 4000 characters. Include relevant
            context rather than the entire conversation.
        limit: Maximum number of ranked chunks to return, from 1 to 8; default 4.
        document_ids: Optional list of at most 100 exact document IDs returned by
            passage search or read results. Use JSON null for unrestricted corpus search.
            Do not invent IDs or use placeholders. [] selects no documents.
    """
    arguments: dict = {"query": query, "limit": limit}
    if document_ids is not None:
        arguments["document_ids"] = document_ids
    log_tool_call(context.context.logger, "search_articles", arguments)
    result = (
        await context.context.search(query, limit)
        if document_ids is None
        else await context.context.search(query, limit, document_ids=document_ids)
    )
    return json.dumps(result, ensure_ascii=False)


@function_tool(failure_error_function=tool_error)
async def read_article_chunk(
    context: RunContextWrapper[KnowledgeStore], chunk_id: str, neighbors: int = 1
) -> str:
    """Read an identified internal document chunk and nearby context.

    Use after search_articles when a passage is cut off, ambiguous, or needs
    surrounding definitions or qualifications. Reads from the active index;
    it does not search, browse the web, or open arbitrary files. Avoid calling
    when the search result already provides enough evidence.

    Returns JSON with status and chunks in document order, all from the same source.
    Returns at most 1, 3, or 5 chunks for neighbors 0, 1, or 2 respectively.
    Chunks include text, source filename, line_start, line_end, chunk_id,
    chunk_index, and character offsets; no relevance scores are added.
    Cite supporting text as [source filename, lines X-Y] using returned metadata.
    Status empty means the ID was not found in the active index, not that the
    document or requested information does not exist. On failure, returns status
    error, a message, and an empty chunks list.

    Args:
        chunk_id: Exact UUID returned in a retrieval result. Never supply a
            filename, path, line number, or invented ID. IDs from an older index
            may no longer exist; search again if a previously valid ID is missing.
        neighbors: Number of adjacent chunks on each side, from 0 to 2; default 1.
            Use 0 for just the selected chunk, 1 for nearby context, or 2 for a
            wider passage. Fewer neighbors may exist at document boundaries.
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
