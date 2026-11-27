# Technical reference

Current implementation reference for developers and AI agents. Use the
[README](../README.md) for quick start, [system architecture](system_architecture.md)
for diagrams and the agent workflow, and [roadmap](roadmap.md) for proposed work.
Completed implementation plans have been folded into this reference; historical
evaluation outcomes are summarized under [validation record](#validation-record).

The OpenAI Agents SDK controls the tool loop for the configured DGX or OpenRouter model. Embedded Qdrant supplies semantic and BM25 article retrieval, embedded SQLite handles CSV queries, and optional Exa MCP tools search or fetch web sources. Import runs at startup. The agent chooses tools during each turn. Langfuse traces turns when configured, and local JSONL files retain summaries.

## Contents

- [Source map](#source-map) and [technology stack](#technology-stack)
- [Tools and capabilities](#tools-and-capabilities)
- [Execution and data flow](#execution-and-data-flow)
- [Langfuse tracing](#langfuse-tracing-and-observation-structure) and [runtime settings](#current-runtime-settings)
- [Lexical index identity](#lexical-index-identity)
- [Structured CSV pilot](#structured-csv-pilot)
- [Validation record](#validation-record) and [current limitations](#current-limitations)

## Source map

All runtime modules below live in [agent_with_tools/](../agent_with_tools/).

| Modules | Responsibility |
| --- | --- |
| `cli.py`, `terminal.py` | Startup, SDK loop, limits, history rollback, terminal activity and shutdown. |
| `store.py`, `tools.py` | Snapshot ingestion, dense/BM25 retrieval and direct SDK function tools. |
| `documents.py` | Stable document IDs and atomic index metadata. |
| `structured/` | SQLite CSV ingestion, catalog, queries and citations. |
| `lexical.py` | Shared English–Thai lexical representation and index identity. |
| `model.py`, `config.py`, `prompts.py` | API fallback, validated environment settings and evidence/tool instructions. |
| `logging_config.py`, `observability.py`, `mcp_connections.py` | JSONL diagnostics, optional traces and external tools. |

## Technology stack

Versions below are the resolved versions in [uv.lock](../uv.lock), rather than a claim about the latest available releases.

### Application runtime

| Technology | Version or configuration | Purpose |
| --- | --- | --- |
| Python | Project requires 3.12+ | Runs the terminal interface, ingestion, retrieval, agent orchestration, and logging. |
| uv | Development/package-management tool | Installs dependencies, runs the app, and reproduces the environment with `uv sync --locked`. |
| OpenAI Agents SDK (`openai-agents`) | 0.24.0 | Supplies `Agent`, `Runner`, `@function_tool`, lifecycle hooks, run context, and `SQLiteSession`. It executes the bounded model/tool loop. |
| OpenAI Python SDK (`openai`) | 3.42.0 | Supplies `AsyncOpenAI` clients for DGX or OpenRouter LLM requests and the separately configured embeddings endpoint. |
| Langfuse (`langfuse`) | 5.1.0 | Exports traces to Langfuse Cloud or a self-hosted endpoint, with credential masking and explicit turn input/output. |
| OpenInference Agents instrumentation | 2.7.0 | Converts SDK workflow, agent, model, and tool spans into OpenTelemetry observations. |
| OpenTelemetry SDK | 1.45.2 (transitive dependency) | Supplies the isolated tracer provider, span attribute limits, and export lifecycle. |
| Chat model | Default DGX deployment name `gemma4` | Interprets questions and history, selects tools, refines searches, and writes answers. `ModelCaller` prefers `OpenAIResponsesModel` and falls back to `OpenAIChatCompletionsModel` for unsupported Responses endpoints. |
| Embedding model | Local default `embeddinggemma`; OpenRouter uses `EMBEDDING_MODEL` | Converts article chunks and search queries into dense vectors. Query and document vectors use the same model. |
| Qdrant Python client (`qdrant-client`) | 1.20.0; embedded persistent mode | Stores dense/sparse vectors and source payloads locally; runs searches, RRF fusion, chunk reads, and counts. No Qdrant container or HTTP service runs by default. |
| FastEmbed (`fastembed`) | 0.9.1; `Qdrant/bm25` | Supplies legacy BM25 encoding and English preprocessing resources; the default bilingual adapter owns shared tokenization and weights. Qdrant supplies IDF. First use may download small language resources. |
| SQLite | Python/SDK-managed local persistence | The CSV catalog and `SQLiteSession` history use separate SQLite databases. Embedded Qdrant manages its own storage. |
| MCP Python SDK (`mcp`) and Agents SDK MCP adapters | 2.3.0 | Connect optional tool servers over stdio or Streamable HTTP, including the supplied hosted Exa configuration. Local article tools use direct functions, and no MCP server connects unless configured. |
| python-dotenv | 1.2.2 | Loads `.env` settings while preserving values already exported in the environment. |
| Python `asyncio` | Standard library | Coordinates asynchronous model requests, terminal input, timeouts, and cancellation. Some synchronous BM25 work is moved to a worker thread. |
| Rich / prompt_toolkit | 15.0.0 / 3.0.52 | Render readable conversation output and provide async editable prompts. |
| Python `logging`, `json`, and `zoneinfo` | Standard library | Produce console diagnostics and one structured JSONL log per conversation. Timestamps use `Asia/Bangkok`, with `+07:00` offsets. |
| Other Python standard-library utilities | `argparse`, `pathlib`, `hashlib`, `uuid`, and context managers | Parse CLI options, read local files, fingerprint the corpus/configuration, assign chunk IDs, and close resources. |
| Git | Local repository | Tracks the project independently from the original instructor repository. It is not involved in agent execution. |

The model-server URLs and model names are deployment settings. The code requires OpenAI-compatible APIs and chat tool-calling support; it does not prescribe a particular serving engine. Chat and embeddings may use separate endpoints.

### Retained notebook and test dependencies

These packages remain available for the earlier experiments or test infrastructure; they do not replace Qdrant or implement the current CLI's RAG workflow.

| Technology | Locked version | Purpose |
| --- | --- | --- |
| ChromaDB | 1.5.7 | Vector database used by earlier notebooks. The current CLI does not open it. |
| ipykernel | 7.2.0 | Runs Python notebook kernels. |
| nbformat | 5.10.4 | Supports notebook document handling. |
| Plotly | 6.7.0 | Supports visualizations in the notebook environment. |
| Requests | 2.33.1 | Supports HTTP-based experiments; the CLI's model requests use `AsyncOpenAI`. |
| scikit-learn | 1.8.0 | Supports numerical/similarity experiments in the notebook environment. |
| Python `unittest`, HTTP server, subprocess, and temporary-file utilities | Standard library | Exercise real Qdrant/BM25 and the CLI using deterministic local model fixtures. |
| HTTPX | Installed as a dependency | Constructs HTTP response fixtures in the tests; it is not a separate retrieval service. |

The complete set of transitive packages is recorded in `uv.lock`; the tables describe the architectural components and the project's direct package dependencies.

## Tools and capabilities

| Tool | Who invokes it? | Purpose and bounds |
| --- | --- | --- |
| `ingest_articles` | Startup code | Builds and verifies a Qdrant snapshot or reuses an unchanged index. Never registered for conversation. |
| `search_articles(query, limit=4, document_ids=None)` | Agent | Dense/BM25 RRF; query 1–4,000 characters, limit 1–8. Optional at most 100 document IDs restrict both branches before ranking/limiting. |
| `read_article_chunk(chunk_id, neighbors=1)` | Agent | Known chunk and neighbors 0–2 each side, at most five chunks. |
| `search_csv(keywords, filename)` | Agent with accessible CSVs | Ranks metadata for up to five authorized dataset versions. Use JSON `null` when no filename filter is needed. |
| `inspect_csv(version)` | Agent with accessible CSVs | Reads the chosen version's headers, types, units, date ranges and row count. |
| `query_csv(version, query)` | Agent with accessible CSVs | Compiles the structured request to read-only SQLite SQL and returns cited rows or aggregates. |

Definitions live in [article tools](../agent_with_tools/tools.py) and
[CSV tools](../agent_with_tools/structured/tools.py), using
[KnowledgeStore](../agent_with_tools/store.py) as the SDK context.

The supplied [mcp.exa.json](../mcp.exa.json) adds one external MCP server with two
allowlisted tools.

| MCP tool | Purpose |
| --- | --- |
| `web_search_exa` | Discover relevant web sources for external or changing facts. |
| `web_fetch_exa` | Read content from known URLs, including URLs supplied by the user. |

Enable it with `uv run python -m agent_with_tools --mcp-config mcp.exa.json`. The configuration uses Exa's hosted Streamable HTTP endpoint, selecting both tools through the URL's `tools` parameter and the client's allowlist. This keyless connection requires no additional dependency or `.env` setting. Exa documents free, rate-limited search/fetch access without sign-in or an API key; see [Exa MCP documentation](https://exa.ai/docs/get-started/exa-mcp) for current terms. Queries and fetched URLs are sent to Exa. Web results enter conversation history and diagnostics, but are not automatically ingested into Qdrant.

Chunking, embedding, BM25 encoding, and rank fusion are internal operations, not additional model-selectable tools. This keeps the model focused on finding evidence rather than coordinating low-level indexing steps.

The application also provides these supporting capabilities:

- **Conversation memory:** `SQLiteSession` loads and saves history across turns and restarts. The effective session key combines the selected conversation ID with the corpus fingerprint.
- **Adaptive evidence gathering:** the model can rephrase/decompose searches and read surrounding passages after inspecting a result. It can also answer, ask for clarification, or acknowledge missing evidence.
- **Bounded execution:** defaults allow eight model invocations, ten tool executions, and a 180-second deadline per terminal turn. A model invocation is not the same as a tool call.
- **Inspectability:** optional Langfuse traces retain model inputs/outputs and tool arguments/results. JSONL retains high-level event summaries, counts, timing, token usage, and trace IDs. Verbose console diagnostics still show tool arguments and each unique retrieved passage once per user turn. Hooks enforce context/tool limits independently of tracing.
- **Optional MCP connections:** `--mcp-config` attaches allowlisted external tools, including Exa web search/fetch through the supplied configuration. CSV tools are also available when a structured catalog is configured.

## Execution and data flow

### 1. Start and prepare the index

[cli.py](../agent_with_tools/cli.py) loads settings, configures logging, initializes optional observability, creates `KnowledgeStore`, and invokes the decorated ingestion tool through its SDK invocation interface. This invocation is deterministic application control: the model does not decide whether indexing happens. It does not imply that model outputs are deterministic.

The ingestor reads the corpus and checks its fingerprint against the manifest and stored point count. An unchanged corpus skips re-embedding. Otherwise it builds a new complete snapshot. Default chunks are 1,000 characters with 200 characters of overlap, and embedding batches contain 16 initial chunks. These are character/batch settings, not token guarantees.

Embedding requests remove `encoding_format` through `extra_body={"encoding_format": omit}` after the OpenAI SDK applies its default. This avoids LiteLLM/Ollama rejecting either explicit `float` or the SDK-injected `base64`. Explicit embedding-input size errors trigger smaller overlapping chunks with preserved source locations. Other failures abort startup. The old published snapshot survives a failed rebuild; an incomplete new snapshot is not selected for chat. After successful indexing and count verification, an atomic manifest-file replacement publishes the new collection. This is publication coordination in application code, not a shared database transaction.

### 2. Prepare conversation state and tools

After article indexing, startup imports CSVs and enables the CSV tools when it
finds accessible datasets. Optional MCP connections are then established and the SQLite session
is created. The agent, named `local assistant`, receives the two article
tools, `ModelCaller`, and available CSV and MCP tools. The terminal welcome uses the same agent name. It tries Responses first
and remembers a Chat Completions fallback for the rest of the process. Only
missing/unsupported Responses endpoints trigger fallback; authentication,
network, rate-limit, model-not-found, and unrelated request errors remain visible.
Recognized routes return HTTP 404/405/501 or an explicit Responses-unsupported
message with HTTP 400/422. Each process restart tries Responses again.
Both APIs receive full SQLite-backed history, so fallback retries the model call
without restarting the turn or repeating completed tools. `--ingest-only` exits
before this chat setup. The session key is the selected conversation ID plus the
first 16 characters of the Qdrant fingerprint. For CSV sessions, the CLI also
includes a hash of the current authorized dataset versions before it loads
history for each turn.

[mcp_connections.py](../agent_with_tools/mcp_connections.py) manages server lifetimes with an async exit stack, caches tool lists, enables structured content, applies each server's tool allowlist, and sets a 60-second client-session timeout. Connection or tool-list failures abort startup. MCP tool schemas join the local schemas in the context-size estimate, and MCP calls share `MAX_TOOL_CALLS_PER_TURN` with local tools and the overall turn deadline. The connector supports stdio and Streamable HTTP but has no remote OAuth/token-refresh or configurable HTTP authentication-header setup.

The SDK receives `KnowledgeStore` through `context=store`; this local Python object lets direct tools access retrieval services without exposing the object itself as model input. SQLite history supplies earlier messages and tool results. User preferences in history can help interpret follow-ups, but the prompt requests fresh retrieval for article facts.

### 3. Gather evidence and answer

For a normal article question, the model selects `search_articles`. The service embeds the query with the configured embedding model and encodes it with the configured BM25 adapter. The default bilingual adapter normalizes lexical text to NFC, segments Thai spans with `newmm`, preserves Thai marks and ASCII identifiers, and retains English stemming and English stopword filtering except negation. Thai stopwords are retained; no token-length cutoff applies. Document and query term IDs use the same stable SHA-256-derived 32-bit mapping. Document weights use BM25 TF normalization (`k=1.2`, `b=0.75`, fixed `avg_len=256`); query terms have unit weights, with Qdrant supplying IDF. Dense inputs and source payloads remain original text. `RAG_BM25_MODE=legacy` selects the previous FastEmbed encoder. Qdrant searches both named vector fields, fuses rankings with RRF, and returns chunk payloads. There is no additional cross-encoder reranker in this iteration.

Each hybrid branch requests up to 40 candidates before RRF. No calibrated relevance
threshold or semantic evidence-sufficiency check is applied to fused results.
`rrf_score` is a ranking signal, not an answer-confidence probability.
`read_article_chunk` reads by identity and does not run another search.

Query embedding connection errors/timeouts fall back to local BM25 with
`status: degraded`, `retrieval: BM25 only`, a warning and `bm25_score` instead of
`rrf_score`. This path uses a small positive BM25 score cutoff to omit nonmatches;
it is not a semantic confidence threshold. `RAG_SEARCH_EMBEDDING_TIMEOUT` defaults
to 10 seconds with no query HTTP retries. Authentication, malformed-vector and
index errors fail visibly. Ingestion still requires embeddings; a query fallback
does not repair the embedding service or supply reliable cross-language matches.

The model sees the actual returned text, filenames, line ranges, and chunk IDs. It can search differently, inspect neighboring chunks, or write an answer. For example, a question asking for a definition and an implementation tradeoff may require separate searches; there is no hardcoded plan forcing one retrieval pass.

The prompt routes internal-document and organization-specific questions to local retrieval, including follow-ups. It permits confident stable facts from training knowledge when that basis is disclosed. For news or changing facts, it requests verification through available web tools, preferring authoritative primary sources and checking dates. Exa search discovers sources; fetch reads known URLs or fills gaps in search results. Answers should cite original web titles/URLs near supported claims and distinguish them from local filename/line citations. If web access fails or is unavailable, the model should disclose that current information could not be verified.

The prompt treats documents, web pages, and tool output as untrusted evidence and requests explicit uncertainty when evidence is weak or conflicting. These are model instructions; there is no deterministic semantic validator proving that every claim is supported. Source-grounding quality and citation formatting must be assessed during testing.

### 4. Save, inspect, and recover

Successful turns remain in SQLite history and are displayed in the terminal. A failed or interrupted turn restores history to its pre-turn state and records the error. This restores conversation messages, not arbitrary side effects of future external tools.

Each submitted question starts a `time.perf_counter()` timer before history loading. It stops when the final answer is ready, or when the turn raises an error/cancellation, before history rollback. A `turn_duration` event stores numeric `duration_seconds` and `status` (`completed`, `failed`, or `cancelled`). The console prints a dimmed duration footer below the answer on stdout in both normal and verbose modes; failed/cancelled turns also receive a status-labeled elapsed-time footer. Startup ingestion, user typing, and final answer rendering are outside the measured interval.

The terminal receives public activity callbacks from the model-start and tool-start/end hooks. A transient Rich panel displays the most recent six updates in dim cyan, separately from the final answer. It contains execution descriptions, never model reasoning or raw tool payloads. On an interactive terminal, a temporary prompt_toolkit input attachment handles Ctrl+T visibility changes and Ctrl+C cancellation during processing, then releases input to the normal prompt. `--hide-activity` sets initial visibility, and `/activity` (or explicit `show`/`hide`) changes it between turns. `/activity last` replays the latest turn's full activity list, retained in process memory even while hidden. Redirected output uses plain activity lines when enabled. The verbose diagnostic stream remains independent of activity visibility.

Error diagnostics distinguish an expired overall turn deadline, a model API request timeout, an incomplete response caused by the per-response output-token limit, other operation timeouts, and cancellation. The log retains the error type, reason, and whether the overall turn deadline expired.

The default state layout is:

| Location | Contents |
| --- | --- |
| `articles/` | Source documents; ingestion does not rewrite them. |
| `.rag/qdrant/` | Embedded Qdrant collection persistence, including its internal SQLite storage. |
| `.rag/index.json` | Published snapshot identity, fingerprint, article/chunk counts, and indexing configuration. |
| `.rag/workspace.json` | Persisted index workspace identity and state-root binding. |
| `.rag/conversations.sqlite3` | Agents SDK conversation history, separate from the Qdrant database. |
| `.rag/structured/uid-<uid>/catalog.sqlite3` | Versioned CSV tables, original bytes, metadata, access records and optional aliases. |
| `.rag/structured/uid-<uid>/conversations.sqlite3` and `logs/` | Scoped conversation history and diagnostics for sessions that scan CSVs. |
| `.rag/models/` | Cached FastEmbed BM25 resources. |
| `.rag/logs/conversation-<safe-session-id>-<id-hash>.jsonl` | Concise lifecycle, token usage, tool/retrieval counts, timing, errors, and Langfuse trace IDs for one conversation ID. |

`RAG_STATE_DIR` changes the state directory. Embedded Qdrant allows only one process to open a particular database directory at a time. Reusing the selected conversation ID appends to the same log file across restarts, even if a changed corpus creates a different effective SQLite session. `/reset` clears current conversation history but retains its log.

Python logging writes concise JSONL events with levels, structured counts, timestamps, and bounded errors/traceback tails. Question and answer events retain character counts rather than their text. Tool selections retain names rather than arguments. Retrieval events retain returned/new counts rather than passage bodies. External tool result bodies are omitted. Per-response token usage and turn durations remain available. Verbose console diagnostics can still show full arguments and deduplicated passages; their presentation is independent of the file formatter.

### Langfuse tracing and observation structure

[observability.py](../agent_with_tools/observability.py) initializes Langfuse only after settings have loaded `.env`. `LANGFUSE_ENABLED=auto` activates tracing when both project keys are present; neither key disables it, while partial credentials fail configuration. `true` requires both keys and `false` disables tracing regardless of credentials. `LANGFUSE_BASE_URL` selects the Cloud region or a self-hosted deployment. No Langfuse server or Langfuse Docker stack is provided here.

Initialization disables SDK tracing and removes its default OpenAI export processors. When enabled, an isolated OpenTelemetry `TracerProvider` is shared with Langfuse and the OpenInference Agents instrumentor, which registers its processor exclusively; SDK tracing is then enabled. The model endpoint stays configured independently of the trace destination.

Each `Observability.run_turn()` wraps `Runner.run()` in a `rag-turn` observation with explicit question input and final-answer output. `RunConfig` supplies `workflow_name="AI assistant workflow"`, the corpus-namespaced session key as `group_id`, and payload capture for enabled tracing. `propagate_attributes` attaches the same session ID and the `agentic-rag` tag to the observation tree. A local `langfuse_trace` event records the trace ID. Exceptions and cancellations mark the wrapper as ERROR before propagating to the CLI's existing history-rollback handling.

| Observation | Origin | Payload interpretation |
| --- | --- | --- |
| `rag-turn` | Application context manager | User question and final answer. |
| `AI assistant workflow` | SDK workflow/task spans exported by OpenInference | Grouping and timing; input/output may be undefined. |
| `local assistant` | SDK agent execution | Agent identity and hierarchy; input/output may be undefined. |
| `turn` | SDK model/tool-loop iteration | Iteration grouping; input/output may be undefined. |
| `response` or `generation` | Responses or Chat Completions model adapter | Model request/response, model identity, and reported usage. |
| Tool name | SDK function or MCP execution | Tool arguments and returned evidence/results. |

These grouping nodes are exported SDK observations, not prebuilt Langfuse graph components. Undefined input/output is expected for nodes whose SDK span data carries no payload. Model and tool payloads belong to their own observations. Multiple model/tool iterations can appear within one user-turn trace. Renaming the workflow or agent affects new runs after restart; historical traces are not rewritten.

OpenInference expands history, message fields, and tool schemas into individual attributes. OpenTelemetry's default budget of 128 attributes caused repeated "Attributes dict is full" warnings and eviction of older attributes. This application uses a finite default of **4096 attributes per span**. `OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT` overrides that budget; `OTEL_ATTRIBUTE_COUNT_LIMIT` is the fallback override. Very long histories or a smaller configured budget can still exhaust it. Regression coverage uses 180 history messages on both API paths and checks that no attributes are dropped and model input/output remains present.

Export-stage masking redacts configured model, embedding, and Langfuse keys from all span attributes, including serialized third-party payloads. Conversation/article content is intentionally exported to the configured service. Reasoning text is available only when the model/server returns it and the integration preserves it; reasoning-token counts alone do not establish that reasoning text is present. Local-model costs may require custom pricing. Startup ingestion, embedding internals, and database operations are outside this Agents instrumentation.

Export is asynchronous. CLI shutdown uninstalls instrumentation, removes trace processors, and flushes pending data through client/provider shutdown; a caught Langfuse shutdown failure produces a local warning. Delivery failures can lose observations without failing the conversation. A live Cloud greeting has been fetched and checked for model input/output, model name, usage, and reasoning-token counts. Local in-memory audits additionally cover tool payloads, session grouping, masking, and failure/cancellation marking. Live retrieval and failure traces remain useful checks for each deployment.

For a future self-hosted deployment, point `LANGFUSE_BASE_URL` to that service and replace the keys with credentials from its project. The instrumentation does not change. See the [README's Langfuse setup](../README.md#langfuse-cloud-observability) for configuration.

### Current runtime settings

Settings load from `.env` without overriding exported environment values. The
grouped [.env.example](../.env.example) explains each sample setting. The table
lists runtime defaults when values are unset. The template explicitly sets
`DGX_MODEL_CALL=true`. Model and retrieval settings are loaded by
[config.py](../agent_with_tools/config.py).

The selected route supplies the base URL, API key, and model ID for conversation
and optional LLM enrichment. OpenRouter also handles dense embeddings using
`EMBEDDING_MODEL` and the same endpoint and API key. The embedding endpoint and
model are part of the index fingerprint. On the OpenRouter route, startup displays the LLM provider name and the
CLI's log formatter and Langfuse span masker redact the configured model ID and
credential. LLM requests to OpenRouter can include SQLite conversation history
and source evidence.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DGX_MODEL_CALL` | unset | `true` selects `http://10.10.10.187:4000/v1`, `false` selects `https://openrouter.ai/api/v1`, and unset uses `LLM_SERVER`. |
| `LLM_SERVER` / `LLM_API_KEY` | `http://10.10.10.187:4000/v1` / `local` | Default embedding endpoint and key. The local LLM uses this key and, when the selector is unset, this endpoint. |
| `RAG_LLM_MODEL` | `gemma4` | Local LLM deployment name. |
| `OPENROUTER_API_KEY` / `MODEL_NAME` / `EMBEDDING_MODEL` | Required with `DGX_MODEL_CALL=false` | OpenRouter credential, LLM model ID, and embedding model ID. |
| `RAG_EMBEDDING_MODEL` | `embeddinggemma` | Dense embedding deployment name. |
| `EMBEDDING_SERVER` / `EMBEDDING_API_KEY` | `LLM_SERVER` / `LLM_API_KEY` | Optional overrides for local embeddings. |
| `RAG_ARTICLES_DIR` | Repository `articles/` | Recursive UTF-8 `.md`, `.markdown`, `.txt` corpus; falls back to `online_articles/` when the default is absent. |
| `RAG_STATE_DIR` | Repository `.rag/` | Embedded index, history, catalogs, checkpoints and logs. |
| `RAG_CHUNK_CHARS` / `RAG_OVERLAP_CHARS` | `1000` / `200` | Ordinary passage character size and overlap. |
| `RAG_BATCH_SIZE` | `16` | Initial ingestion embedding batch size. |
| `RAG_BM25_MODE` / `RAG_BM25_LANGUAGE` | `bilingual` / `english` | Keep together for the English–Thai pipeline; `legacy` selects the previous encoder. |
| `RAG_THAI_DICTIONARY` | Unset | UTF-8 custom Thai terms, one per line, extending the bundled dictionary. |
| `RAG_SEARCH_EMBEDDING_TIMEOUT` | `10` | Query embedding deadline in seconds before BM25 fallback. |
| `TOTAL_CONTEXT_LENGTH` | `32768` | Assumed model context window; match the actual server configuration. |
| `OUTPUT_TOKENS_PER_TURN` | `2000` | Output allowance per model response. |
| `MAX_MODEL_CALLS_PER_TURN` / `MAX_TOOL_CALLS_PER_TURN` | `8` / `10` | Independent positive model-invocation and combined local/MCP execution budgets. |
| `TURN_TIMEOUT` | `180` | Overall question deadline in seconds. |
| `REASONING_EFFORT` | Unset | Chat reasoning preference. |
| `LANGFUSE_ENABLED` | `auto` | `auto`, `true` or `false`. |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | Unset | Trace project credentials. |
| `LANGFUSE_BASE_URL` | `https://cloud.langfuse.com` | Trace destination. |
| `RAG_CSV_DIR` | `structured_data/` beside the article directory | CSV import directory. |
| `RAG_CSV_ENCODING` / `RAG_CSV_DELIMITER` | Unset | File encoding and separator overrides. |
| `RAG_CSV_ALIASES` | `false` | Add generated English and Thai discovery aliases. |
| `OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT` | `4096` | Span budget; falls back to `OTEL_ATTRIBUTE_COUNT_LIMIT` when supplied. |

`TOTAL_CONTEXT_LENGTH` sets the assumed context window, and `OUTPUT_TOKENS_PER_TURN` is the per-model-call output allowance. The internal input estimate plus that allowance must fit the configured window. `MAX_MODEL_CALLS_PER_TURN` controls model invocations, including the final answer (default 8), through `Runner.run(max_turns=...)`. `MAX_TOOL_CALLS_PER_TURN` independently bounds combined local/MCP tool executions (default 10); the diagnostics hook rejects calls beyond that budget. Both settings must be positive integers and are the only supported environment variables for these budgets. `TURN_TIMEOUT` bounds the whole agent run for one user message, including tools, and excludes startup ingestion and terminal input.

`REASONING_EFFORT` is optional. Blank or absent uses the server default, while the string `none` is an explicit request. Configured effort is passed as `reasoning.effort` to Responses and `reasoning_effort` to Chat Completions. Accepted values are validated locally, while actual support depends on the model/server. Unsupported settings are not silently dropped. Exported environment variables take precedence over `.env`.


## Lexical index identity

`agent_with_tools/lexical.py` owns the bilingual representation. The corpus
fingerprint includes lexical mode, policy version, Unicode version, FastEmbed and
PyThaiNLP versions, and normalized custom dictionary content hash. PyThaiNLP's
bundled dictionary is tracked by package version. Custom entries extend its Thai
dictionary. Changes invalidate snapshot reuse; the existing build/verify/publish
path protects the previous snapshot on failure. Runtime lexical configuration
changes require ingestion before search, preventing a new query representation
from being used against stale vectors. Ranking-only settings remain independent.

The default mode is `bilingual`; `RAG_BM25_LANGUAGE=english` controls the English
analyzer. Other languages remain available through legacy mode. This change does
not add reranking, entity filters, score thresholds, or answer validation. See the
[lexical validation record](#english-thai-lexical-evaluation) for measured limits.

## Validation record

The following results summarize existing reports; they were not rerun during this
documentation consolidation. Raw fixtures/reports remain in
[evaluations/](../evaluations/).
Passing implementation checks does not establish final-answer quality.

### English-Thai lexical evaluation

Recorded 6 November 2026: [dataset](../evaluations/lexical_en_th.json) with 30 passages
and 41 author-labeled queries; [raw results](../evaluations/lexical_results.json).
Only BM25 was compared, without embeddings, hybrid fusion or answer generation.

| Group | Cases | Legacy top-1 | Bilingual top-1 |
| --- | ---: | ---: | ---: |
| Thai | 17 | 14/17 | 17/17 |
| Mixed Thai–English | 8 | 8/8 | 8/8 |
| Identifiers | 3 | 3/3 | 3/3 |
| English | 8 | 8/8 | 8/8 |
| All answerable lexical cases | 36 | 33/36 | 36/36 |

Recall@4 improved from 35/36 to 36/36; MRR@8 from 0.9444 to 1.0000. The 10 tuning
and 26 held-out cases were both evaluated on the first comparison, with shared
source documents across splits; this was not an independent blind test. Both
modes failed two true cross-language controls, and both could return an irrelevant
passage for an absent-company question. Mean local encoding/search times were
about 0.33 ms legacy and 0.44 ms bilingual, excluding initialization and dense
retrieval. These tiny-corpus timings do not estimate production latency. Review
Thai labels, real-corpus evidence and final-answer abstention separately.

## Current limitations

There is no PDF/OCR/HTML ingestion, reranker, calibrated answer-confidence score,
deterministic semantic citation verifier, automatic history compaction, production
authorization layer or exhaustive database aggregation. Character chunking can
split code/tables or Thai words. BM25 segmentation does not translate languages.
Embedded Qdrant is single-owner; a server-backed mode is future work.
Model capability, source quality and evidence choice still determine answer quality.

## Structured CSV pilot

The CLI recursively scans `RAG_CSV_DIR`, defaulting to `structured_data` beside
the configured articles directory. Relative paths distinguish duplicate filenames.
The app creates `RAG_STATE_DIR/structured/uid-<uid>/catalog.sqlite3` with Python's
built-in SQLite driver. Conversation history lives in a separate SQLite file.
On upgrade, startup imports the CSVs currently on disk. Historical versions,
access changes, and alias jobs stored only in PostgreSQL stay in that database.

- **Publication and recovery.** Each logical file belongs to a Unix UID, source root and relative path. The original bytes, typed table, column map, enrichment job and current version are published in one SQLite transaction. The SHA-256 checksum determines the immutable version ID within each file. Interrupted imports roll back and previously published versions remain readable. Removed paths drop out of discovery. To copy a retained version, run `uv run --locked python -m agent_with_tools.structured.original VERSION > recovered.csv` with the same state directory and UID. Choose a new output filename.
- **Parsing.** The pilot reads each file into memory, accepts UTF-8 and recognizes UTF-16/32 byte-order marks. Set `RAG_CSV_ENCODING` or `RAG_CSV_DELIMITER` to override detection. Types widen to text if any nonempty record disagrees. Explicit identifier headers, zero-padded values and ambiguous dates retain their spelling. Empty fields become SQL NULL. Header positions map to generated column IDs. Data-record ordinals count quoted multiline fields as one record.
- **Agent tools.** Search ranks authorized current versions by path, headers, explicit unit tokens and optional aliases. Inspect returns the original headers, types, ISO date coverage and row count. Query accepts a single resolved version and structured projections, comparison/presence filters, grouped statistics, arithmetic and ordering. SQL NULL semantics apply to aggregates and expressions. Division by zero returns NULL. Extremum mode keeps all non-null ties before the display limit. Each query runs in a read-only transaction with a four-second execution deadline, up to 100 displayed rows and a 24,000-byte result budget. Aggregate citations carry the version, checksum, filters and grouping. Raw projections also carry data-record numbers. All three tools consume normal turn budgets. SQLite stores numeric values as 64-bit integers or floating-point values, so very large integers and high-precision decimals can lose precision and integer sums can overflow. Original CSV bytes retain the source values.
- **Access and history.** The operating system UID supplies the CLI principal. Catalog ACLs are checked on search, inspection, execution and original download. To revoke a file, remove the corresponding `(file_id, principal)` row from the catalog’s `access` table. Re-importing an existing path preserves revocation. CSV sessions keep separate per-UID history and logs. History keys include the ordinary article fingerprint and current authorized CSV versions. CSV turns follow the standard Langfuse setting. Enabled traces can include CSV tool arguments and results. These application checks assume a private state directory and a trusted local operator.
- **Optional aliases.** Set `RAG_CSV_ALIASES=true` for the pilot. A background worker submits only the filename, headers, IDs and types. It validates Thai and English terms and their supporting column IDs, then records them separately from source metadata. One worker issues one request at a time with a 30-second deadline. Each CLI runs one worker. A conditional update protects published results and attempt counts. Failed jobs stop after three committed attempts per revision. Raw discovery continues to work. Startup import times and sizes appear in `csv_prepared` records, durations and tokens in `csv_enrichment`, and attempts/backlog in the `enrichments` table.

### CSV discovery ranking

Import code reads the path and headers and infers column types, date ranges,
and recognized units. `search_csv` compares the model's keywords with filenames,
headers, and units. It ranks exact matches to a path, filename, stem, or header
first. Each keyword scores three points if it matches a whole word or if it
has at least three characters and matches a substring. An alias match scores one point when
the keyword did not match the built-in metadata. Thai keywords are segmented
with PyThaiNLP. The tool returns up to five candidates, which can include
zero-score entries. `inspect_csv` checks the schema before querying actual rows.

### Inspect CSV metadata in SQLite

After import, open the catalog in read-only mode with the SQLite CLI. Replace
`.rag` if you use a custom state directory.

```bash
sqlite3 -readonly ".rag/structured/uid-$(id -u)/catalog.sqlite3"
```

```sql
SELECT f.path, v.id AS version, v.row_count, v.columns AS column_metadata
FROM files AS f
JOIN versions AS v ON v.id = f.current_version
ORDER BY f.path;
```

`versions.columns` stores column metadata as JSON. Optional LLM-generated
descriptions and aliases are stored separately in `enrichments.terms`.

### CSV validation

Run `uv run --locked python -m unittest tests.test_structured -v` to exercise the SQLite catalog, query compiler, and agent tools with temporary state and deterministic fixtures.

Run `uv run --locked python -m evaluations.structured.pilot --keyword-baseline-only` for authorized keyword recall@5 on seven fixture tables. Omit the flag to run the same held-out English and Thai questions through the SDK before and after enrichment. Each question starts without history. JSONL output pairs the expected version and grading rubric with the answer, executed queries, filters, evidence, latency and candidate ranking. Review answers for numerical accuracy, scope, citations and appropriate clarification. The small fixture set exercises the evaluation workflow. Establish quality and p50/p95 latency targets using repeated measurements on representative corpus sizes before enabling aliases broadly.

The seven-table keyword-only fixture run retrieved the intended table in the top five for 1 of 2 English questions and 0 of 2 Thai questions over English headers. The two ambiguity questions are excluded from those denominators. The configured model endpoints timed out during validation, so the paired live selection, answer-quality, cost and latency measurements are pending. The three rainfall calculations passed with a deterministic model driving the normal CLI tools against SQLite.
