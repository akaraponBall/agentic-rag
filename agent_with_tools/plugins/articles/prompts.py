"""Model-facing text for this plugin."""

INGEST_ARTICLES_DESCRIPTION = """Prepare the internal document index before retrieval begins.

Called by application startup administration, not exposed to the chat agent.
Recursively indexes nonempty UTF-8 .md, .markdown, and .txt files from the
configured articles directory; unsupported files, including PDFs, are skipped.
Reuses an unchanged valid index or builds and publishes a replacement snapshot.
This updates the derived search index, not the source documents.

Returns a manifest with collection name, fingerprint, article and chunk counts,
index configuration, and a reused flag. Failures propagate to startup;
a failed rebuild preserves the previously published snapshot."""

SEARCH_ARTICLES_DESCRIPTION = """Find evidence in indexed internal documents using hybrid search.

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
distinguish this from a successful search with no hits."""

SEARCH_ARTICLES_QUERY_DESCRIPTION = """Nonempty search text, at most 4000 characters. Include relevant
context rather than the entire conversation."""

SEARCH_ARTICLES_LIMIT_DESCRIPTION = (
    """Maximum number of ranked chunks to return, from 1 to 8; default 4."""
)

SEARCH_ARTICLES_DOCUMENT_IDS_DESCRIPTION = """Optional list of at most 100 exact document IDs returned by
passage search or read results. Use JSON null for unrestricted corpus search.
Do not invent IDs or use placeholders. [] selects no documents."""

READ_ARTICLE_CHUNK_DESCRIPTION = """Read an identified internal document chunk and nearby context.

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
error, a message, and an empty chunks list."""

READ_ARTICLE_CHUNK_CHUNK_ID_DESCRIPTION = """Exact UUID returned in a retrieval result. Never supply a
filename, path, line number, or invented ID. IDs from an older index
may no longer exist; search again if a previously valid ID is missing."""

READ_ARTICLE_CHUNK_NEIGHBORS_DESCRIPTION = """Number of adjacent chunks on each side, from 0 to 2; default 1.
Use 0 for just the selected chunk, 1 for nearby context, or 2 for a
wider passage. Fewer neighbors may exist at document boundaries."""
