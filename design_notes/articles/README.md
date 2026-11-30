# Article indexing and retrieval

At startup, the CLI indexes local articles in embedded Qdrant. During a turn,
the model can search the active index and read nearby passages. The answer cites
the source path and line range supplied by the retrieval tools.

[Open the presentation SVG](article_workflow.svg)

![Article workflow from startup indexing to a cited answer](article_workflow.svg)

## Startup indexing

1. The CLI invokes `ingest_articles` before registering conversational tools.
   The store recursively reads nonempty UTF-8 `.md`, `.markdown`, and `.txt`
   files from `RAG_ARTICLES_DIR`, which normally points to `articles/`.
2. The store splits the original text into overlapping character windows. The
   defaults are 1,000 characters and 200 characters of overlap. Each chunk
   retains its path, line range, character offsets, document ID, and revision.
3. The embedding endpoint encodes the original chunk text as a dense vector.
   The local English–Thai BM25 encoder builds a sparse vector for the same
   chunk. Qdrant stores both vectors with the chunk metadata and text.
4. The store reuses an unchanged, valid snapshot. For a rebuild, it verifies
   the point count in the new collection before atomically publishing
   `index.json`. A failed rebuild leaves the previous snapshot available.

[CLI startup](../../agent_with_tools/cli.py) · [Article store](../../agent_with_tools/articles/store.py) · [BM25 encoder](../../agent_with_tools/articles/lexical.py)

## From question to evidence

1. Based on the question and tool guidance, the model may call
   `search_articles` with a focused query. The tool searches the full corpus
   when `document_ids` is `null`. A list of known document IDs scopes both
   branches, and an empty list selects no documents.
2. The store embeds the query and builds a local BM25 query vector. Qdrant
   retrieves dense and sparse candidates and combines their rankings with
   reciprocal rank fusion (RRF). A query embedding timeout or connection
   failure returns local BM25 results with a degradation warning.
3. Each hit includes passage text and citation metadata. The agent can pass a
   returned `chunk_id` to `read_article_chunk` for adjacent passages from the
   same document. This read uses the active index without an embedding call.
4. The model uses the evidence to answer and cites it as
   `[source filename, lines X-Y]`.

[Article tools](../../agent_with_tools/articles/tools.py) · [Agent and tool instructions](../../agent_with_tools/prompts.py)

## Example turn

**Question** · What does the Contextual Retrieval write-up add to each chunk,
and which indexes use it?

**Possible tool call** · `search_articles(query="Contextual Retrieval chunk situating context dense BM25 before indexing", limit=4, document_ids=null)`

**Supporting passage** · With the default chunking settings, lines 37–45
contain the explanation. Lines 41–42 explain that the technique adds
LLM-generated context to situate each chunk before indexing and applies that
context to both dense embeddings and sparse BM25. The agent cites the chunk
range reported by the tool.
[Repository article](../../articles/contextual-retrieval-2024.md#key-contributions)

**Example answer** · Contextual Retrieval adds a short LLM-generated
description that situates each chunk in its document. Both the dense embedding
index and the sparse BM25 index use that context.
[contextual-retrieval-2024.md, lines 37–45]

Agentic RAG itself indexes the original passage text. The example answer
describes the technique in the article.

[Runtime architecture](../runtime-architecture%20%28text%20based%20document%20only%29.svg) · [CSV workflow](../structured_data/README.md)
