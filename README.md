# Agentic RAG with local models

A terminal knowledge assistant built with the **OpenAI Agents SDK**, local OpenAI-compatible chat/embedding models, and **Qdrant semantic + BM25 retrieval**. The agent chooses when to search, rephrase a query, or read neighboring chunks before answering. SQLite sessions preserve conversation history, and one JSONL log per conversation makes its actions inspectable.

Local ingestion and retrieval use direct `@function_tool` tools. Optional MCP connections are available for future external capabilities such as web search or filesystem access; neither capability is implemented or required for local article chat.

## Quick start

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), and a running OpenAI-compatible model server. The CLI terminal reader supports Linux, macOS, and WSL. Your chat model/server must support **tool calling**, not just text generation.

```bash
uv sync --locked
```

Create `.env` using [.env.example](.env.example) as a reference. Keep an existing working `.env`; do not overwrite its credentials. Minimal configuration:

```dotenv
LLM_SERVER=http://localhost:8000/v1
LLM_API_KEY=local
RAG_LLM_MODEL=gemma4
RAG_EMBEDDING_MODEL=embeddinggemma
```

The defaults match [the local-model notebook](notebooks/3_agentic_rag_with_local_model.ipynb). Model names must match your endpoint's deployment names. Set `EMBEDDING_SERVER` and optionally `EMBEDDING_API_KEY` if embeddings use a different endpoint. Exported environment variables take precedence over `.env`.

Put UTF-8 `.md`, `.markdown`, or `.txt` files in `articles/`, including subdirectories. Then run:

```bash
uv run python -m local_rag
```

Startup displays ingestion progress before opening the chat prompt. Unchanged articles reuse the saved index. No Docker, Qdrant HTTP service, hosted OpenAI model, or GUI is needed. FastEmbed downloads small BM25 language resources on first use; subsequent runs use its local cache.

## Chat and conversation history

```bash
uv run python -m local_rag --session-id alice
uv run python -m local_rag --ingest-only
RAG_ARTICLES_DIR=/path/to/articles uv run python -m local_rag
```

- `--session-id` defaults to your operating-system username. Reusing it resumes completed conversation turns across restarts; a different ID starts a separate conversation and log file.
- `/reset` clears the current SQLite history. Its audit log remains in the same file; use a new session ID for a separate log.
- Ctrl+C exits, including during a model turn. Ctrl+D/EOF, `/exit`, and `/quit` also exit.
- Failed/interrupted turns are removed from persisted history; earlier successful turns remain.
- Corpus/configuration fingerprints namespace SQLite history, so a changed corpus does not replay old source evidence. The log remains grouped by the user-selected conversation ID and records each effective session key.

Memory lives in `.rag/conversations.sqlite3`; it is application-managed `SQLiteSession` history, not model training. The current implementation replays history without automatic summarization. If the context grows too large, use `/reset` or another conversation ID.

## How it works

```text
Startup
  -> KnowledgeStore in the CLI process
  -> invoke ingest_articles @function_tool directly, without an LLM
  -> discover, chunk, embed, and publish a Qdrant snapshot

Conversation
  question + SQLiteSession history
    -> Agents SDK loop + local chat model
    -> direct search_articles / read_article_chunk tools
    -> Qdrant evidence with filenames, line ranges, and chunk IDs
    -> further searches/reads or a source-referenced answer

Optional future extensions
  Agents SDK -> configured MCP servers -> additional capabilities
```

### Ingestion

The program always invokes the ingestion tool before creating the chat agent. The LLM receives only the search/read tools; it cannot rebuild the corpus during a conversation. Chunking and embedding are internal ingestion steps, rather than extra tools the model must coordinate.

Articles are split into overlapping character windows, preferring paragraph/line/word boundaries. Defaults: 1,000 characters with 200 characters of overlap. Source offsets and line ranges are preserved. Local dense embeddings are requested in batches; FastEmbed `Qdrant/bm25` generates sparse vectors, with Qdrant computing IDF.

If the embedding endpoint explicitly rejects an oversized input, ingestion isolates that input and splits it further without truncating its evidence. This handles the supplied server's 512-token physical batch limit. Other endpoint errors fail startup and are logged rather than being misclassified as input-size problems.

A fingerprint covers article contents and relevant indexing settings. If unchanged, the saved index is reused. A change rebuilds a complete snapshot, which is published only after indexing/count verification; failed rebuilds preserve the working snapshot. Removed files disappear from the new snapshot. If an embedding deployment changes behind the same name, use a versioned model name or a fresh state directory to force rebuilding.

### Retrieval and agent loop

`search_articles(query, limit=4)` performs both dense and BM25 searches, with 40 candidates per branch and Qdrant reciprocal rank fusion (RRF). It returns 1–8 full chunks. `read_article_chunk(chunk_id, neighbors=1)` reads a known chunk with up to two adjacent chunks on each side. Keyword-only matches remain eligible even when dense search finds other documents.

The model may search again or inspect surrounding evidence. Defaults cap each terminal turn at eight model invocations, ten tool executions, and 180 seconds. Results contain source metadata for citations; RRF scores are rankings, not confidence probabilities. Answer grounding and citation formatting still depend on the model and require evaluation.

### Diagnostics and Python logging

Every turn displays selected tool names/arguments, full retrieved chunks, context estimates, and provider-reported token usage when available. Cumulative processed tokens count repeated history again; they do not represent simultaneous context occupancy. Context estimates include instructions, messages, and tool schemas, but are byte-based estimates rather than exact local-model tokenization.

Standard Python `logging` supplies logger levels, a `FileHandler`, JSON formatting, console output, and exception tracebacks. One append-only file per conversation is stored at:

```text
.rag/logs/conversation-<safe-session-id>-<id-hash>.jsonl
```

Reusing a conversation ID appends to that same file across restarts. Ingestion, searches, reads, model inputs/outputs, tool activity, answers, errors, and optional MCP connection events all go into it. Each record includes `time`, `level`, `logger`, `conversation_id`, `event`, `message`, and `data`. Times use **Asia/Bangkok**, with an explicit `+07:00` offset. There are no new `*-agent.jsonl` or `*-mcp.jsonl` files; old logs are retained as historical data.

SDK tracing export to OpenAI is disabled. Application log formatters redact configured API keys, but logs and SQLite history still contain article/conversation text. Local state is gitignored. Retention and automatic log rotation are not implemented.

## Configuration

| Setting | Default | Purpose |
|---|---|---|
| `LLM_SERVER` | Required | OpenAI-compatible base URL, normally ending in `/v1` |
| `LLM_API_KEY` | `local` | Chat endpoint credential |
| `RAG_LLM_MODEL` | `gemma4` | Chat deployment name |
| `RAG_EMBEDDING_MODEL` | `embeddinggemma` | Embedding deployment name |
| `EMBEDDING_SERVER` / `EMBEDDING_API_KEY` | Chat endpoint/credential | Optional separate embedding service |
| `RAG_ARTICLES_DIR` | `articles/` | Article directory; legacy `online_articles/` is used if the default is absent |
| `RAG_STATE_DIR` | `.rag/` | Index, history, logs, and BM25 cache |
| `RAG_CHUNK_CHARS` / `RAG_OVERLAP_CHARS` | `1000` / `200` | Character-based chunking |
| `RAG_BATCH_SIZE` | `16` | Embedding/indexing batch size |
| `RAG_BM25_LANGUAGE` | `english` | Supported FastEmbed analyzer language |
| `RAG_CONTEXT_TOKENS` | `32768` | Set to the actual model-server context limit |
| `RAG_OUTPUT_TOKENS` | `2000` | Per-call completion limit |
| `RAG_MAX_TURNS` | `8` | Maximum model invocations per terminal turn |
| `RAG_TURN_TIMEOUT` | `180` | Turn deadline in seconds |

## Optional MCP connections

Local article tools do not need MCP. To attach additional tools later, supply a trusted configuration file:

```bash
uv run python -m local_rag --mcp-config /path/to/mcp.json
```

Configuration shape (replace placeholders with a real server and its tool names):

```json
{
  "servers": [
    {
      "name": "additional-capabilities",
      "transport": "stdio",
      "command": "/path/to/server-executable",
      "args": [],
      "allowed_tools": ["actual_tool_name"]
    }
  ]
}
```

`streamable_http` is also supported: use `"transport": "streamable_http"` and `"url": "https://your-server/mcp"` in place of `command`/`args`. No servers connect by default. Connection failures fail startup; tool calls/results share the conversation diagnostics. Tool names must not collide with local tools. The current connector has no remote OAuth/token-refresh setup; add authentication before using servers that require it. Do not commit credentials in a configuration file. Stdio executables inherit the CLI environment, so configure only trusted servers.

## Project layout

```text
local_rag/
  cli.py               terminal, SDK loop, history, diagnostics, lifecycle
  tools.py             direct @function_tool definitions
  store.py             chunking, embedding, ingestion, Qdrant retrieval
  logging_config.py    standard logging handlers and JSON/Bangkok formatting
  mcp_connections.py   optional future MCP connections
  config.py            environment settings
articles/              source articles
notebooks/             earlier RAG experiments
tests/                 retrieval, logging, SDK, lifecycle, and MCP-extension tests
docs/                  implementation and professional-project design notes
```

Local state: `.rag/qdrant/` contains embedded Qdrant persistence; `.rag/index.json` identifies the published snapshot; `.rag/conversations.sqlite3` contains conversation history. Only one CLI can open a given embedded Qdrant directory at a time. Use another state directory for independent experiments or a standalone Qdrant server for shared concurrency. Do not delete a lock file to bypass a running instance.

## Tests and current limits

```bash
uv run python -m unittest discover -s tests -v
```

Tests use real embedded Qdrant and BM25 with deterministic embedding/chat fixtures. They cover retrieval, neighbor reads, source-span preservation, adaptive splitting, snapshot reuse/rebuild failures, direct tool execution, SQLite restart memory, failed-turn rollback, Ctrl+C cleanup, unified JSON logs, secret redaction, Bangkok timestamps, and optional MCP connectivity. The loopback fixture needs permission to bind a local socket; first-time BM25 setup needs network access. These checks verify implementation behavior, not local-model answer accuracy.

This is a local experiment: no PDF/OCR/HTML ingestion, production authorization layer, reranker, automatic history compaction, exhaustive database aggregation, or deterministic semantic citation verifier is implemented. English BM25 is the default; evaluate tokenization before using other languages, particularly Thai. The splitter can cut tables/code blocks. Model capability, source quality, and retrieval settings all affect answer quality.

Earlier notebooks originated from Ed Donner's Agentic RAG example. The original MIT copyright/license notice is retained in [LICENSE](LICENSE).
