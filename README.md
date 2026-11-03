# Agentic RAG with local models

A terminal knowledge assistant built with the **OpenAI Agents SDK**, local OpenAI-compatible chat/embedding models, and **Qdrant semantic + BM25 retrieval**. The agent chooses when to search, rephrase a query, or read neighboring chunks before answering. SQLite sessions preserve conversation history, and one JSONL log per conversation makes its actions inspectable.

Local ingestion and retrieval use direct `@function_tool` tools. Optional Exa MCP provides web search and page fetching using the supplied `mcp.exa.json` configuration. Local article chat also works without web access.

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

LLM calls prefer the **Responses API** (`OpenAIResponsesModel`). If the server returns a missing/unsupported route (HTTP 404, 405, or 501) or an explicit Responses-not-supported error (HTTP 400 or 422), the CLI retries that model call with **Chat Completions** (`OpenAIChatCompletionsModel`) and uses it for the rest of the process. Each restart tries Responses first again. Model-not-found, authentication, rate-limit, network, and other server/request errors remain visible; they do not trigger fallback. API fallback appears in the conversation log and in `--verbose` diagnostics. SQLite continues to supply conversation history for both APIs; fallback does not restart the turn or repeat completed tool actions.

Put UTF-8 `.md`, `.markdown`, or `.txt` files in `articles/`, including subdirectories. Then run:

```bash
uv run python -m agent_with_tools
```

Startup shows an index-preparation spinner before opening the chat prompt. Unchanged articles reuse the saved index. No Docker, Qdrant HTTP service, hosted OpenAI model, or GUI is needed. FastEmbed downloads small BM25 language resources on first use; subsequent runs use its local cache.

## Chat and conversation history

```bash
uv run python -m agent_with_tools --session-id alice
uv run python -m agent_with_tools --ingest-only
RAG_ARTICLES_DIR=/path/to/articles uv run python -m agent_with_tools
```

- `--session-id` defaults to your operating-system username. Reusing it resumes completed conversation turns across restarts; a different ID starts a separate conversation and log file.
- Questions and answers use distinct `[You]` and `[Assistant]` labels. Terminal answers render Markdown, including code blocks; redirected output stays plain with no ANSI escapes. `NO_COLOR` disables output styling.
- Enter sends your message; Esc then Enter inserts a newline. Multiline paste is supported. Up/Down recalls input, and Tab completes slash commands. Input history is saved per conversation beside its JSONL log (`.history`); it contains plaintext prompts.
- `/help` shows shortcuts. `/clear` clears the screen without changing model memory.
- `/reset` clears the current SQLite history. Its audit log remains in the same file; use a new session ID for a separate log.
- Ctrl+C exits, including during a model turn. Ctrl+D/EOF, `/exit`, and `/quit` also exit.
- Failed/interrupted turns are removed from persisted history; earlier successful turns remain.
- Every answer ends with `Response time: 1.23 s` in both normal and verbose modes. A monotonic timer measures from question submission until the final answer is ready, including history loading, model requests, and tool execution; startup ingestion and time spent typing are excluded. Failed/cancelled turns show elapsed time with their status. JSONL `turn_duration` events retain numeric `duration_seconds` and `status` for comparisons.
- A cyan, dimmed activity panel shows model requests, local searches/reads, and Exa searches/fetches as they happen. These are execution updates, not private model reasoning. The panel disappears before the final answer. Ctrl+T hides/shows it during an interactive turn; `/activity`, `/activity show`, or `/activity hide` controls subsequent turns. Start with `--hide-activity` to hide it initially. `/activity last` replays the last turn's activity, including updates collected while hidden, for the current process. Redirected output uses plain `[Activity]` lines instead of a live panel; hidden activity stays out of that output. Activity visibility is independent of `--verbose` developer diagnostics.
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

Optional web research
  Agents SDK -> Exa MCP -> web search / page fetching -> URL-cited answer
```

### Ingestion

The program always invokes the ingestion tool before creating the chat agent. The LLM receives the local search/read tools and any configured MCP tools; it cannot rebuild the corpus during a conversation. Chunking and embedding are internal ingestion steps, rather than extra tools the model must coordinate.

Articles are split into overlapping character windows, preferring paragraph/line/word boundaries. Defaults: 1,000 characters with 200 characters of overlap. Source offsets and line ranges are preserved. Local dense embeddings are requested in batches; FastEmbed `Qdrant/bm25` generates sparse vectors, with Qdrant computing IDF.

Embedding requests omit `encoding_format` for compatibility with LiteLLM's Ollama route, which can reject this parameter for both `float` and `base64`. Simply leaving the SDK argument unset is insufficient: the OpenAI Python SDK adds `base64` automatically. The application removes the field using `extra_body={"encoding_format": omit}` and accepts the server's default float vectors.

If the embedding endpoint explicitly rejects an oversized input, ingestion isolates that input and splits it further without truncating its evidence. This handles the supplied server's 512-token physical batch limit. Other endpoint errors fail startup and are logged rather than being misclassified as input-size problems.

A fingerprint covers article contents and relevant indexing settings. If unchanged, the saved index is reused. A change rebuilds a complete snapshot, which is published only after indexing/count verification; failed rebuilds preserve the working snapshot. Removed files disappear from the new snapshot. If an embedding deployment changes behind the same name, use a versioned model name or a fresh state directory to force rebuilding.

### Retrieval and agent loop

`search_articles(query, limit=4)` performs both dense and BM25 searches, with 40 candidates per branch and Qdrant reciprocal rank fusion (RRF). It returns 1–8 full chunks. `read_article_chunk(chunk_id, neighbors=1)` reads a known chunk with up to two adjacent chunks on each side. Keyword-only matches remain eligible even when dense search finds other documents.

The model may search again or inspect surrounding evidence. Defaults cap each terminal turn at eight model invocations, ten tool executions, and 180 seconds. Results contain source metadata for citations; RRF scores are rankings, not confidence probabilities. Answer grounding and citation formatting still depend on the model and require evaluation.

The prompt requests fresh local retrieval for internal-document and organization-specific questions, including follow-ups. Stable general facts may use training knowledge with that basis disclosed. Changing facts require verification with available web tools; when web access is unavailable or fails, the agent is instructed to disclose that it cannot verify current information. These are model instructions, not deterministic citation checks.

### Diagnostics and Python logging

The default view shows questions, Markdown answers, progress spinners, and actionable errors. Developer diagnostics are written to the conversation JSONL log. Use `--verbose` to also display ingestion events, selected tools and arguments, full retrieved chunks, per-response token usage (input, output, and total), and turn summaries on **stderr**, separate from the conversation on **stdout**:

```bash
uv run python -m agent_with_tools --verbose
uv run python -m agent_with_tools --verbose 2>developer.log
```

Each unique chunk is listed once per user turn with its filename, line range, and full text. Repeated retrievals report how many chunks were already listed. Local tools log actual execution arguments in `tool_selected` events; structured `data.arguments` preserves exact chunk UUIDs. Answers are instructed to cite filenames and line ranges.

Model input/output payloads and reasoning are omitted. Each completed model response records a `token_usage` event with SDK-reported input, output, and total tokens. The context-size check still runs internally using a byte-based estimate of instructions, messages, and tool schemas.

Standard Python `logging` supplies logger levels, a `FileHandler`, JSON formatting, console output, and exception tracebacks. One append-only file per conversation is stored at:

```text
.rag/logs/conversation-<safe-session-id>-<id-hash>.jsonl
```

Reusing a conversation ID appends to that same file across restarts. Ingestion, questions, tool selections, retrieved chunks, answers, errors, and optional MCP connection events go into it. Retrieval content is recorded in `context_chunks` events, without duplicate `hybrid_search`, `read_chunk`, `tool_start`, or `tool_end` events. Chunk text and final answers appear only in their event's `message`, rather than being repeated in `data`. Each record includes `time`, `level`, `logger`, `conversation_id`, `event`, `message`, and `data`. Times use **Asia/Bangkok**, with an explicit `+07:00` offset. Existing log entries remain unchanged.

SDK tracing export to OpenAI is disabled. Application log formatters redact configured API keys, but logs and SQLite history still contain article/conversation text. Local state is gitignored. Retention and automatic log rotation are not implemented.

## Configuration

| Setting | Default | Purpose |
|---|---|---|
| `LLM_SERVER` | Required | OpenAI-compatible base URL, normally ending in `/v1` |
| `LLM_API_KEY` | `local` | Chat endpoint credential |
| `RAG_LLM_MODEL` | `gemma4` | Chat deployment name |
| `REASONING_EFFORT` | Unset | Optional reasoning effort: `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, or `max`; supported values depend on the model/server |
| `RAG_EMBEDDING_MODEL` | `embeddinggemma` | Embedding deployment name |
| `EMBEDDING_SERVER` / `EMBEDDING_API_KEY` | Chat endpoint/credential | Optional separate embedding service |
| `RAG_ARTICLES_DIR` | `articles/` | Article directory; legacy `online_articles/` is used if the default is absent |
| `RAG_STATE_DIR` | `.rag/` | Index, history, logs, and BM25 cache |
| `RAG_CHUNK_CHARS` / `RAG_OVERLAP_CHARS` | `1000` / `200` | Character-based chunking |
| `RAG_BATCH_SIZE` | `16` | Embedding/indexing batch size |
| `RAG_BM25_LANGUAGE` | `english` | Supported FastEmbed analyzer language |
| `TOTAL_CONTEXT_LENGTH` | `32768` | Set to the actual model-server context limit |
| `OUTPUT_TOKENS_PER_TURN` | `2000` | Per-call completion limit |
| `TOOL_RETRIES_PER_TURN` | `8` | Maximum model invocations per terminal turn |
| `TURN_TIMEOUT` | `180` | Turn deadline in seconds |

Set `REASONING_EFFORT=medium` in `.env` to request a reasoning effort on each model call, then restart the CLI. Blank or absent leaves the parameter unset; the literal `none` explicitly requests no reasoning where supported. The SDK sends `reasoning: {"effort": "medium"}` to Responses and `reasoning_effort: "medium"` to Chat Completions, including after API fallback. Your model/server must support the requested value; unsupported-setting errors remain visible rather than silently dropping your preference.

## Optional MCP connections

To enable Exa web search and page fetching, run from the project directory:

```bash
uv run python -m agent_with_tools --mcp-config mcp.exa.json
# Include --verbose to see tool calls and results.
```

The supplied configuration connects to Exa's hosted Streamable HTTP server and exposes only `web_search_exa` and `web_fetch_exa`. Both the endpoint's `tools` parameter and the client's tool allowlist restrict the available Exa tools. Existing local search/read tools remain available.

No API key, account, new dependency, or `.env` change is required for this keyless connection. Exa provides free, rate-limited search and fetch access; it is not unlimited. See [Exa MCP documentation](https://exa.ai/docs/get-started/exa-mcp) for current access terms. If a request fails or hits a limit, the agent should disclose that it could not verify current information. Connection failures fail startup. An authenticated connection can be added separately if higher limits become necessary.

Try asking `Search the web for recent Qdrant releases and cite the official sources`, or `Fetch https://example.com and summarize the page`. The agent chooses when to search or fetch and cites original URLs. Web evidence is used in the conversation; it is not automatically added to the local article index. Queries and fetched URLs are sent to Exa; tool results are included in the conversation diagnostics.

Omit `--mcp-config` to run without external tools. To attach another MCP server, supply a trusted configuration file:

```bash
uv run python -m agent_with_tools --mcp-config /path/to/mcp.json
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
agent_with_tools/
  cli.py               terminal, SDK loop, history, diagnostics, lifecycle
  tools.py             direct @function_tool definitions
  store.py             chunking, embedding, ingestion, Qdrant retrieval
  logging_config.py    conversation/developer routing and JSON/Bangkok formatting
  terminal.py          Rich rendering and prompt_toolkit input/history
  mcp_connections.py   optional external MCP connections
  config.py            environment settings
  model.py             ModelCaller: Responses preference and API fallback
  prompts.py           evidence selection, citations, and uncertainty instructions
articles/              source articles
mcp.exa.json           keyless Exa web search/fetch configuration
notebooks/             earlier RAG experiments
tests/                 retrieval, logging, SDK, lifecycle, and MCP-extension tests
docs/                  implementation and professional-project design notes
```

Local state: `.rag/qdrant/` contains embedded Qdrant persistence; `.rag/index.json` identifies the published snapshot; `.rag/conversations.sqlite3` contains conversation history. Only one CLI can open a given embedded Qdrant directory at a time. Use another state directory for independent experiments or a standalone Qdrant server for shared concurrency. Do not delete a lock file to bypass a running instance.

## Tests and current limits

```bash
uv run python -m unittest discover -s tests -v
```

Tests use real embedded Qdrant and BM25 with deterministic embedding, Responses, and Chat Completions fixtures. They cover retrieval, neighbor reads, source-span preservation, adaptive splitting, snapshot reuse/rebuild failures, direct tool execution, SQLite restart memory, failed-turn rollback, Ctrl+C cleanup, unified JSON logs, secret redaction, Bangkok timestamps, optional MCP connectivity, API fallback, reasoning-effort configuration, and deduplicated tool/chunk logs. The loopback fixture needs permission to bind a local socket; first-time BM25 setup needs network access. These checks verify implementation behavior, not local-model answer accuracy.

This is a local experiment: no PDF/OCR/HTML ingestion, production authorization layer, reranker, automatic history compaction, exhaustive database aggregation, or deterministic semantic citation verifier is implemented. English BM25 is the default; evaluate tokenization before using other languages, particularly Thai. The splitter can cut tables/code blocks. Model capability, source quality, and retrieval settings all affect answer quality.

Earlier notebooks originated from Ed Donner's Agentic RAG example. The original MIT copyright/license notice is retained in [LICENSE](LICENSE).
