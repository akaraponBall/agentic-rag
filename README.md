# Agentic RAG

A terminal knowledge assistant built with the **OpenAI Agents SDK**, a choice of DGX or OpenRouter for model calls, and **Qdrant semantic + BM25 retrieval**. It can also discover and query CSV datasets in embedded SQLite. SQLite sessions preserve conversation history, and Langfuse traces model and tool activity when configured.

Local ingestion and retrieval use direct `@function_tool` tools. Optional Exa MCP provides web search and page fetching using the supplied `mcp.exa.json` configuration. Local article chat also works without web access.

## Documentation

- [Technical reference](docs/technical_reference.md): comprehensive current implementation, tools, state, configuration and validation records for developers and AI agents.
- [System architecture](docs/system_architecture.md): component connections, startup and the main agent's question-to-answer workflow.
- [Roadmap](docs/roadmap.md): proposed improvements.

## Quick start

Requirements include Python 3.12+, [uv](https://docs.astral.sh/uv/), a tool-capable chat model, and an OpenAI-compatible embedding service. The CLI terminal reader supports Linux, macOS, and WSL.

```bash
uv sync --locked
```

Use the grouped, commented settings in [.env.example](.env.example) as a guide for your local `.env`. The example selects DGX, which uses `LLM_API_KEY` and `RAG_LLM_MODEL`.

```dotenv
DGX_MODEL_CALL=true
LLM_API_KEY=local
RAG_LLM_MODEL=gemma4
RAG_EMBEDDING_MODEL=embeddinggemma
```

Set `DGX_MODEL_CALL=false` and supply `OPENROUTER_API_KEY`, `MODEL_NAME`, and `EMBEDDING_MODEL` in `.env` to use OpenRouter for both LLM calls and embeddings. Use OpenRouter model IDs for both models. This route sends article text and search queries to the embedding endpoint, and sends prompts, history, and evidence supplied to the LLM to OpenRouter. The CLI masks the configured OpenRouter LLM model name and API key in its logs and optional Langfuse traces. [OpenRouter embedding API](https://openrouter.ai/docs/api/api-reference/embeddings/create-embeddings)

With `DGX_MODEL_CALL` unset, LLM calls use `LLM_SERVER`, which defaults to the DGX URL. For DGX and existing local configurations, embeddings use `EMBEDDING_SERVER` and `EMBEDDING_API_KEY` when supplied and otherwise use `LLM_SERVER` and `LLM_API_KEY`. Changing the embedding endpoint or model rebuilds the index on startup. Exported environment variables take precedence over `.env`.

LLM calls prefer the **Responses API** (`OpenAIResponsesModel`). If the server returns a missing/unsupported route (HTTP 404, 405, or 501) or an explicit Responses-not-supported error (HTTP 400 or 422), the CLI retries that model call with **Chat Completions** (`OpenAIChatCompletionsModel`) and uses it for the rest of the process. Each restart tries Responses first again. Model-not-found, authentication, rate-limit, network, and other server/request errors remain visible; they do not trigger fallback. API fallback appears in the conversation log and in `--verbose` diagnostics. SQLite continues to supply conversation history for both APIs; fallback does not restart the turn or repeat completed tool actions.

Put UTF-8 `.md`, `.markdown`, or `.txt` files in `articles/`, including subdirectories. Then run:

```bash
uv run -m agent_with_tools
```

Startup prepares semantic and BM25 article retrieval and automatically imports any CSVs it finds. Both stores run inside the CLI process. If your Langfuse keys are configured, the same command traces article and CSV questions. Unchanged articles reuse the saved index. FastEmbed may download BM25 language resources on first use.

## Chat and conversation history

```bash
uv run python -m agent_with_tools --session-id alice
uv run python -m agent_with_tools --ingest-only
RAG_ARTICLES_DIR=/path/to/articles uv run python -m agent_with_tools
```

- `--session-id` defaults to your operating-system username. Reusing it resumes completed conversation turns across restarts; a different ID starts a separate conversation and log file.
- The terminal welcome identifies the agent as `local assistant`. Questions and answers use distinct `[You]` and `[Assistant]` labels. Terminal answers render Markdown, including code blocks; redirected output stays plain with no ANSI escapes. `NO_COLOR` disables output styling.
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
  -> invoke ingest_articles @function_tool directly, under application control
  -> discover, chunk, embed, and stage Qdrant
  -> verify and atomically publish the Qdrant snapshot

Conversation
  question + SQLiteSession history
    -> Agents SDK loop + local chat model
    -> search_articles (optional document_ids) / read_article_chunk tools
    -> Qdrant evidence with filenames, line ranges, and chunk IDs
    -> further searches/reads or a source-referenced answer

Optional web research
  Agents SDK -> Exa MCP -> web search / page fetching -> URL-cited answer
```

### Ingestion

The program always invokes the ingestion tool before creating the chat agent.
The agent receives article search and read tools, plus any available CSV and
configured MCP tools. The application controls corpus ingestion.

Articles are split into overlapping character windows, preferring paragraph/line/word boundaries. Defaults: 1,000 characters with 200 characters of overlap. Source offsets and line ranges are preserved. Local dense embeddings are requested in batches; The bilingual BM25 adapter segments Thai with PyThaiNLP `newmm`, preserves identifiers, and retains English Snowball stemming, with Qdrant computing IDF. Original text goes unchanged to the embedding model.

Embedding requests omit `encoding_format` for compatibility with LiteLLM's Ollama route, which can reject this parameter for both `float` and `base64`. Simply leaving the SDK argument unset is insufficient: the OpenAI Python SDK adds `base64` automatically. The application removes the field using `extra_body={"encoding_format": omit}` and accepts the server's default float vectors.

If the embedding endpoint explicitly rejects an oversized input, ingestion isolates that input and splits it further without truncating its evidence. This handles the supplied server's 512-token physical batch limit. Other endpoint errors fail startup and are logged rather than being misclassified as input-size problems.

A fingerprint covers article contents and relevant indexing settings. If unchanged, the saved index is reused. A change rebuilds a complete snapshot, which is published only after indexing/count verification; failed rebuilds preserve the working snapshot. Removed files disappear from the new snapshot. If an embedding deployment changes behind the same name, use a versioned model name or a fresh state directory to force rebuilding.

### Retrieval and agent loop

`search_articles(query, limit=4, document_ids=None)` performs both dense and BM25 searches, with 40 candidates per branch and Qdrant reciprocal rank fusion (RRF). It returns 1–8 full chunks. `read_article_chunk(chunk_id, neighbors=1)` reads a known chunk with up to two adjacent chunks on each side. Keyword-only matches remain eligible even when dense search finds other documents.
An optional list of at most 100 `document_ids` restricts both branches before
ranking/limiting; JSON `null` means corpus-wide search and `[]` selects no documents.
Results identify document ID and revision.

The model may search again or inspect surrounding evidence. Defaults cap each terminal turn at eight model invocations (`MAX_MODEL_CALLS_PER_TURN`), ten tool executions (`MAX_TOOL_CALLS_PER_TURN`), and 180 seconds (`TURN_TIMEOUT`). These are independent limits; one model invocation can request multiple tools. Results contain source metadata for citations; RRF scores are rankings, not confidence probabilities. Answer grounding and citation formatting still depend on the model and require evaluation.

The prompt requests fresh local retrieval for internal-document and organization-specific questions, including follow-ups. Stable general facts may use training knowledge with that basis disclosed. Changing facts require verification with available web tools; when web access is unavailable or fails, the agent is instructed to disclose that it cannot verify current information. These are model instructions, not deterministic citation checks.

### Model invocations and tool calls

A model invocation asks the LLM to decide its next action or produce an answer.
A tool call executes a requested operation such as passage search or relationship
discovery. For example, one question can involve:

1. Model invocation 1 requests `search_articles`; the application executes tool call 1.
2. Model invocation 2 reviews those results and requests `get_document_relationships`;
   the application executes tool call 2 using a returned document ID.
3. Model invocation 3 reviews the evidence and writes the final answer.

That uses three model invocations and two tool calls. An invocation may request
multiple tools, while a final answer can use no tool. The budgets are independent
and reset for each submitted question; unused capacity does not force more work.

For example, to allow up to 24 of each, set:

```dotenv
MAX_MODEL_CALLS_PER_TURN=24
MAX_TOOL_CALLS_PER_TURN=24
```

These are the only supported environment names for the two budgets, and both
require positive integers. Defaults remain eight model invocations and ten
combined local/MCP tool calls. Restart the CLI after changing `.env`. `TURN_TIMEOUT` still bounds the whole question, including
model requests and tools, and the context/output limits remain independent.
A failed or interrupted turn is removed from persisted
history while earlier completed turns remain.

### Diagnostics and Python logging

The default view shows questions, Markdown answers, progress spinners, and actionable errors. High-level diagnostics are written to the conversation JSONL log. Use `--verbose` to also display ingestion events, selected tools and arguments, full retrieved chunks, per-response token usage (input, output, and total), and turn summaries on **stderr**, separate from the conversation on **stdout**:

```bash
uv run python -m agent_with_tools --verbose
uv run python -m agent_with_tools --verbose 2>developer.log
```

Verbose console diagnostics list retrieved text once per turn, tool arguments, and per-response token usage. JSONL files instead store concise event summaries: question/answer character counts, selected tool names, retrieval counts, token usage, duration/status, and Langfuse trace IDs. Prompts, answers, tool arguments/results, and retrieved passage bodies are omitted from these records. Error fields and traceback tails are bounded. Existing log entries remain unchanged.

One append-only file per conversation is stored at `.rag/logs/conversation-<safe-session-id>-<id-hash>.jsonl`, with Asia/Bangkok timestamps. Retention and automatic rotation are not implemented. SQLite and terminal input history still preserve conversation text.

### Langfuse Cloud observability

The CLI uses Langfuse 5.1.0 and OpenInference Agents instrumentation 2.7.0 (resolved versions in `uv.lock`). After `uv sync`, create a Langfuse Cloud project and put its credentials in your local `.env`:

```dotenv
LANGFUSE_ENABLED=auto
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

Use your project's region: EU `https://cloud.langfuse.com`, US `https://us.cloud.langfuse.com`, or Japan `https://jp.cloud.langfuse.com`. Do not commit or share secret keys. `auto` enables tracing when both keys are present; neither key keeps it off. Partial credentials fail with a configuration error. `true` requires both keys; `false` disables tracing even with keys configured.

Run the CLI normally. Each question creates a `rag-turn` trace with the question and final answer, nested agent/model/tool observations, available token usage, model inputs/outputs, and tool arguments/results. Turns share the corpus-namespaced SQLite session ID. A `langfuse_trace` JSONL event contains the trace ID for correlation. The default OpenAI tracing exporter is removed; traces go only through the Langfuse integration. Configured model, embedding, and Langfuse credentials are redacted from exported span attributes. Traces can include conversation text, article passages, and CSV query results.

OpenTelemetry span attributes default to a 4096-item budget in this application because OpenInference expands messages and tool schemas into individual attributes. Set `OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT` to override it. Smaller budgets can drop payloads and trigger "Attributes dict is full" warnings. The trace graph contains these observations:

| Node | Source and purpose | Input/output |
|---|---|---|
| `rag-turn` | Application wrapper around one user question | Question and final answer |
| `AI assistant workflow` | Our SDK workflow name; may appear as workflow/task grouping observations | Usually undefined |
| `local assistant` | Our configured SDK agent name | Usually undefined |
| `turn` | SDK-created iteration of the model/tool loop | Usually undefined |
| `response` / `generation` | Model invocation, depending on the API path | Model request/response, model name, and available usage |
| Tool name, when invoked | Local or MCP tool execution | Arguments and results |

The workflow, agent, and turn nodes come from the Agents SDK/OpenInference integration. Langfuse renders the exported observations; undefined input/output on grouping nodes is expected. Use `rag-turn`, generation nodes, and tool nodes to inspect payloads. Restart the CLI after a naming or configuration change; existing traces keep their original names and data.

Reasoning is captured only if the server returns it and instrumentation preserves it; `REASONING_EFFORT` alone does not guarantee visible thinking. Custom model costs may require custom pricing in Langfuse. Startup ingestion, embedding internals, and database operations are not automatically traced by this Agents integration. Export runs in the background and is flushed on CLI shutdown; failed export can lose traces without failing the conversation. Enabled tracing does not imply that authentication or cloud delivery has been verified.

To verify cloud delivery, ask a question that invokes local retrieval, inspect the corresponding trace in Langfuse, and confirm generations, tool results, tokens, model name, hierarchy, and session grouping. Also test a failed turn and your model's reasoning output. Cloud delivery has been verified with a live greeting: the generation observation contained model input/output, model name, usage, and reasoning-token counts. Live retrieval/tool and failure-path inspection should also be performed for your workflow. The local automated audit uses an in-memory exporter and deterministic model/tool fixtures for both Responses and Chat Completions fallback.

To move to self-hosting later, change `LANGFUSE_BASE_URL` and the project keys. The instrumentation stays the same. See the [Langfuse Agents integration](https://langfuse.com/integrations/frameworks/openai-agents).

## Configuration

See [.env.example](.env.example) for a comment above each setting. The table lists runtime defaults when a setting is absent. The example explicitly sets `DGX_MODEL_CALL=true`.

| Setting | Default | Purpose |
|---|---|---|
| `DGX_MODEL_CALL` | Unset | `true` selects DGX at `http://10.10.10.187:4000/v1`, `false` selects OpenRouter at `https://openrouter.ai/api/v1`, and unset uses `LLM_SERVER` |
| `LLM_SERVER` | `http://10.10.10.187:4000/v1` | Default embedding base URL and LLM base URL when the selector is unset |
| `LLM_API_KEY` | `local` | Local LLM credential and the default embedding credential |
| `RAG_LLM_MODEL` | `gemma4` | Local LLM deployment name |
| `OPENROUTER_API_KEY` / `MODEL_NAME` / `EMBEDDING_MODEL` | Required with `DGX_MODEL_CALL=false` | OpenRouter credential, LLM model ID, and embedding model ID |
| `REASONING_EFFORT` | Unset | Optional reasoning effort: `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, or `max`; supported values depend on the model/server |
| `RAG_EMBEDDING_MODEL` | `embeddinggemma` | Embedding deployment name |
| `EMBEDDING_SERVER` / `EMBEDDING_API_KEY` | `LLM_SERVER` / `LLM_API_KEY` | Optional overrides for local embeddings |
| `RAG_ARTICLES_DIR` | `articles/` | Article directory; legacy `online_articles/` is used if the default is absent |
| `RAG_STATE_DIR` | `.rag/` | Index, history, logs, and BM25 cache |
| `RAG_CHUNK_CHARS` / `RAG_OVERLAP_CHARS` | `1000` / `200` | Character-based chunking |
| `RAG_BATCH_SIZE` | `16` | Embedding/indexing batch size |
| `RAG_BM25_MODE` | `bilingual` | English–Thai adapter; `legacy` restores FastEmbed preprocessing |
| `RAG_THAI_DICTIONARY` | unset | Optional UTF-8 dictionary, one additional Thai term per line |
| `RAG_BM25_LANGUAGE` | `english` | FastEmbed analyzer language in legacy mode; keep `english` in bilingual mode |
| `RAG_SEARCH_EMBEDDING_TIMEOUT` | `10` | Query embedding HTTP timeout in seconds; no HTTP retries before local BM25 fallback |
| `RAG_CSV_DIR` | `structured_data/` beside the article directory | Folder scanned for CSVs at startup |
| `RAG_CSV_ENCODING` / `RAG_CSV_DELIMITER` | Unset | Optional encoding and delimiter overrides |
| `RAG_CSV_ALIASES` | `false` | Enable LLM-generated English and Thai search aliases |
| `TOTAL_CONTEXT_LENGTH` | `32768` | Set to the actual model-server context limit |
| `OUTPUT_TOKENS_PER_TURN` | `2000` | Per-call completion limit |
| `MAX_MODEL_CALLS_PER_TURN` | `8` | Maximum model invocations per question, including the final answer. |
| `MAX_TOOL_CALLS_PER_TURN` | `10` | Maximum combined local/MCP tool calls per question; independent of model invocations. |
| `TURN_TIMEOUT` | `180` | Turn deadline in seconds |
| `LANGFUSE_ENABLED` | `auto` | Enable with both keys present; `true` requires keys, `false` disables tracing |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | Unset | Langfuse project credentials, separate from model credentials |
| `LANGFUSE_BASE_URL` | `https://cloud.langfuse.com` | Langfuse project region or self-hosted endpoint |
| `OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT` | `4096` | Span attribute budget; uses `OTEL_ATTRIBUTE_COUNT_LIMIT` when the span-specific setting is absent |

Set `REASONING_EFFORT=medium` in `.env` to request a reasoning effort on each model call, then restart the CLI. Blank or absent leaves the parameter unset; the literal `none` explicitly requests no reasoning where supported. The SDK sends `reasoning: {"effort": "medium"}` to Responses and `reasoning_effort: "medium"` to Chat Completions, including after API fallback. Your model/server must support the requested value; unsupported-setting errors remain visible rather than silently dropping your preference.

`search_articles` is an internal tool, but hybrid search embeds each query through
the configured embedding API before searching the local index. A connection error
or timeout now falls back to local BM25 keyword search, returning `status: degraded`,
`retrieval: BM25 only`, and a warning, also logged as `search_degraded`. These results
use `bm25_score` rather than `rrf_score`. Keyword retrieval can miss paraphrases and
cross-language matches; disclose this limitation, including when no chunks match.
Authentication, malformed-vector, and index errors still fail visibly. Ingestion
still requires embeddings and keeps its existing timeout/retry policy.
`read_article_chunk` reads the local index directly and makes no embedding request.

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
  documents.py         stable document IDs and atomic index metadata
  structured/          SQLite catalog, CSV ingestion, queries and citations
  logging_config.py    concise JSONL summaries and console/Bangkok formatting
  observability.py     optional Langfuse tracing, masking, and export lifecycle
  terminal.py          Rich rendering and prompt_toolkit input/history
  mcp_connections.py   optional external MCP connections
  config.py            environment settings
  lexical.py           unchanged English–Thai BM25 representation and identity
  model.py             ModelCaller: Responses preference and API fallback
  prompts.py           evidence selection, citations, and uncertainty instructions
articles/              source articles
mcp.exa.json           keyless Exa web search/fetch configuration
notebooks/             earlier RAG experiments
tests/                 retrieval, logging, SDK, lifecycle, and MCP-extension tests
docs/                  technical reference, system architecture and roadmap
```

Local state: `.rag/qdrant/` contains embedded Qdrant persistence; `.rag/index.json` identifies the published snapshot; `.rag/conversations.sqlite3` contains conversation history. Only one CLI can open a given embedded Qdrant directory at a time. Use another state directory for independent experiments. A standalone Qdrant server would require a future store integration; the current CLI always uses embedded mode. Do not delete a lock file to bypass a running instance.

## Tests and current limits

```bash
uv run python -m unittest discover -s tests -v
```

Tests use real embedded Qdrant and BM25 with deterministic embedding, Responses, and Chat Completions fixtures. They cover retrieval, neighbor reads, source-span preservation, adaptive splitting, snapshot reuse/rebuild failures, direct tool execution, SQLite restart memory, failed-turn rollback, Ctrl+C cleanup, unified JSON logs, secret redaction, Bangkok timestamps, optional MCP connectivity, API fallback, reasoning-effort configuration, and deduplicated console tool/chunk diagnostics. Langfuse tests audit real SDK spans with an in-memory exporter for both model APIs, credential masking, session grouping, failure/cancellation marking, and a 180-message history exceeding the old 128-attribute budget. They also check that JSONL omits conversation and tool payloads while console rendering remains intact. The loopback fixture needs permission to bind a local socket; first-time BM25 setup needs network access. These checks verify implementation behavior, not local-model answer accuracy.

This is a local experiment: no PDF/OCR/HTML ingestion, production authorization layer, reranker, automatic history compaction, exhaustive database aggregation, or deterministic semantic citation verifier is implemented. English–Thai BM25 is the default. Synthetic lexical evaluation improves Thai ranking, but does not establish production answer quality or reliable abstention. The splitter can cut tables/code blocks. Model capability, source quality, and retrieval settings all affect answer quality.

Earlier notebooks originated from Ed Donner's Agentic RAG example. The original MIT copyright/license notice is retained in [LICENSE](LICENSE).

### English–Thai lexical evaluation

Run `uv run python -m evaluations.compare_lexical --output /tmp/lexical-results.json`.
The checked-in dataset contains 30 synthetic passages and 41 labeled queries;
[results and limitations](docs/technical_reference.md#english-thai-lexical-evaluation) describe the comparison.
Only BM25 is measured: embeddings, hybrid fusion, and answer generation are outside
this benchmark. Language resources are cached under the temporary test directory.

Changing lexical mode, tokenizer versions, or custom dictionary contents triggers
an index rebuild on startup. The new default therefore rebuilds an existing legacy
index on the next start. Failed rebuilds preserve the published snapshot. To retain
the previous analyzer, set `RAG_BM25_MODE=legacy`. The local `.env` is not modified.
PyThaiNLP data defaults to the model cache (or respects `PYTHAINLP_DATA` if set).

## Query CSV files

Place CSVs in `structured_data/` beside the article directory, or set
`RAG_CSV_DIR` explicitly. With the default article directory, the sample is
already in the right place. The CLI imports new or changed CSVs into embedded SQLite
at startup. It needs no database password or separate service.

```bash
uv run -m agent_with_tools
```

Try these questions with the [sample CSV](structured_data/sample_bike_rentals.csv).

| Question | Expected answer |
| --- | --- |
| How many bikes were rented at each station in September 2026? | Canal Market 134, Civic Plaza 125, Riverside Park 110 |
| Which stations tied for the most rentals on September 2, 2026? | Canal Market and Civic Plaza, 55 each, data records 4 and 5 |

`search_csv` matches keywords against filenames, headers, units, and optional aliases.
`inspect_csv` reads the chosen dataset's metadata. `query_csv` runs read-only SQL
against its rows. Core metadata is generated during import. Set
`RAG_CSV_ALIASES=true` to add LLM-generated aliases.

Use `--ingest-only` to import articles and CSVs and then exit. The SQLite catalog is
rebuilt from the source CSVs on first use after upgrading from PostgreSQL.
See [how to inspect the catalog directly](docs/technical_reference.md#inspect-csv-metadata-in-sqlite).
