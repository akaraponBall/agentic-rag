# Technical reference

Current implementation reference for developers and AI agents, checked against
[the application source](../agent_with_tools/) on 10 November 2026. Use the
[README](../README.md) for quick start, [system architecture](system_architecture.md)
for diagrams and the agent workflow, and [roadmap](roadmap.md) for proposed work.
Completed implementation plans have been folded into this reference; historical
evaluation outcomes are summarized under [validation record](#validation-record).

The application lets a local language model gather evidence from local articles and, optionally, the web before answering. The OpenAI Agents SDK controls the model/tool loop; Qdrant supplies semantic and keyword retrieval, while Exa MCP supplies external web search and page fetching. Ingestion runs automatically at startup, while the model decides which searches and reads to perform during conversation. The agent is named `local assistant`, and its SDK workflow is named `AI assistant workflow`. Optional Langfuse Cloud tracing visualizes runs; concise JSONL files retain local summaries.

Optional temporal mode adds a document graph as a book index alongside Qdrant.
Graphiti supplies a structured LLM client; application code owns FalkorDB document
nodes, supported relationships and immutable source catalogs. It does not ingest
Graphiti entities or episodes. The feature defaults to `RAG_TEMPORAL_MODE=off`.
Document relationships and opt-in incident timelines are separate capabilities;
final-answer quality with either capability still needs comparative evaluation.

## Contents

- [Source map](#source-map) and [technology stack](#technology-stack)
- [Tools and capabilities](#tools-and-capabilities)
- [Execution and data flow](#execution-and-data-flow)
- [Langfuse tracing](#langfuse-tracing-and-observation-structure) and [runtime settings](#current-runtime-settings)
- [Document graph enrichment](#document-graph-enrichment)
- [Lexical index identity](#lexical-index-identity) and [graph configuration](#graph-configuration)
- [Source metadata](#source-metadata-and-citations) and [historical queries](#historical-query-semantics)
- [Operations and recovery](#operations-and-recovery)
- [Validation record](#validation-record) and [current limitations](#current-limitations)

## Source map

All runtime modules below live in [agent_with_tools/](../agent_with_tools/).

| Modules | Responsibility |
| --- | --- |
| `cli.py`, `terminal.py` | Startup, SDK loop, limits, history rollback, terminal activity and shutdown. |
| `store.py`, `tools.py` | Snapshot ingestion, dense/BM25 retrieval and direct SDK function tools. |
| `lexical.py` | Shared English–Thai lexical representation and index identity. |
| `documents.py`, `temporal_models.py` | Immutable source catalogs, sidecars, dates, exact evidence and schema validation. |
| `graph_sections.py`, `graph_jobs.py` | Graph-only section sampling, aggregation, durable validated request jobs. |
| `temporal_ingestion.py`, `temporal.py` | Candidate matching, graph generations, structured client and FalkorDB persistence. |
| `document_retrieval.py`, `temporal_retrieval.py` | Document discovery, source reads and retained event-oriented tools. |
| `temporal_admin.py` | Explicit ownership-checked orphan cleanup. |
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
| OpenAI Python SDK (`openai`) | 3.42.0 | Supplies `AsyncOpenAI` clients for the local Responses, Chat Completions, and embeddings endpoints. The SDK name does not require using a hosted OpenAI model. |
| Langfuse (`langfuse`) | 5.1.0 | Exports traces to Langfuse Cloud or a self-hosted endpoint, with credential masking and explicit turn input/output. |
| OpenInference Agents instrumentation | 2.7.0 | Converts SDK workflow, agent, model, and tool spans into OpenTelemetry observations. |
| OpenTelemetry SDK | 1.45.2 (transitive dependency) | Supplies the isolated tracer provider, span attribute limits, and export lifecycle. |
| Local chat model | Default deployment name: `gemma4` | Interprets questions and history, selects tools, refines searches, and writes answers. Connected through `ModelCaller`, which prefers `OpenAIResponsesModel` and falls back to `OpenAIChatCompletionsModel` for unsupported Responses endpoints; the serving engine is configured outside this application. |
| Local embedding model | Default deployment name: `embeddinggemma` | Converts article chunks and search queries into dense vectors. Query and document vectors must use the same configured model. |
| Qdrant Python client (`qdrant-client`) | 1.20.0; embedded persistent mode | Stores dense/sparse vectors and source payloads locally; runs searches, RRF fusion, chunk reads, and counts. No Qdrant container or HTTP service runs by default. |
| FastEmbed (`fastembed`) | 0.9.1; `Qdrant/bm25` | Supplies legacy BM25 encoding and English preprocessing resources; the default bilingual adapter owns shared tokenization and weights. Qdrant supplies IDF. First use may download small language resources. |
| Graphiti (`graphiti-core[falkordb]`) | 0.31.2, optional `temporal` extra | Structured LLM client for bounded section metadata and relationship assessment; no automatic entity/episode ingestion. |
| FalkorDB / Browser | 4.22.2 image, digest pinned in [Compose](../compose.temporal.yaml) | Optional named graph per publication generation, persistent AOF volume, local graph inspection UI. Qdrant still owns passage retrieval. |
| SQLite | Python/SDK-managed local persistence | `SQLiteSession` stores conversation messages. Embedded Qdrant also uses its own SQLite persistence internally; these are separate databases. |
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

There are eight local function tools: one startup administration tool, two
ordinary conversational tools and five enabled-mode conversational tools. Mode
off exposes the original two. Enabled-but-unavailable mode retains the extra
tools with explicit status/degradation.

| Tool | Who invokes it? | Purpose and bounds |
| --- | --- | --- |
| `ingest_articles` | Startup code | Stages/verifies Qdrant and optionally graph/catalog, then publishes/reuses a coherent snapshot. Never registered for conversation. |
| `search_articles(query, limit=4, document_ids=None)` | Agent | Dense/BM25 RRF; query 1–4,000 characters, limit 1–8. Optional at most 100 document IDs restrict both branches before ranking/limiting. |
| `read_article_chunk(chunk_id, neighbors=1)` | Agent | Known chunk and neighbors 0–2 each side, at most five chunks. |
| `search_document_graph(query, limit=4, offset=0, known_by=None)` | Agent, enabled mode | Document cards via lexical metadata/Qdrant BM25 and bounded one-hop saved relationships. Query 1–4,000 characters, limit 1–8, nonnegative result offset. |
| `get_document_relationships(document_id, limit=8, offset=0, known_by=None)` | Agent, enabled mode | Stored links touching a document with direction, certainty and source support; limit 1–8, nonnegative result offset. |
| `read_document(document_id, offset=0, max_chars=12000)` | Agent, enabled mode | Exact immutable original source by ID, character offset, 1–12,000 characters, line locations and continuation. No arbitrary filesystem paths. |
| `search_temporal_documents(query, ...)` | Agent, enabled mode | Retained event-oriented search with incident windows, `valid_at`, `known_by`, relevance/latest views, limit 1–8 and original Qdrant evidence. |
| `get_event_timeline(event_id, ...)` | Agent, enabled mode | Retained supported developments by scoped event, observation/publication order, date filters, up to eight passages and continuation cursor. |

Definitions live in [tools.py](../agent_with_tools/tools.py), using
[KnowledgeStore](../agent_with_tools/store.py) as the SDK context. Document tools
delegate to [DocumentRetrieval](../agent_with_tools/document_retrieval.py); legacy
event tools delegate to `TemporalRetrieval`. Results are JSON. All schemas/calls
share the existing context estimator and execution limits; ingestion stays outside
that conversational list.

The supplied [mcp.exa.json](../mcp.exa.json) adds one external MCP server with two
allowlisted tools: four conversational tools with temporal off, nine when enabled.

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
- **Optional MCP connections:** `--mcp-config` attaches allowlisted external tools, including Exa web search/fetch through the supplied configuration. Without MCP, the agent has two local tools with temporal off or seven with temporal enabled. No unrestricted filesystem or graph-administration tool is supplied.

## Execution and data flow

### 1. Start and prepare the index

[cli.py](../agent_with_tools/cli.py) loads settings, configures logging, initializes optional observability, creates `KnowledgeStore`, and invokes the decorated ingestion tool through its SDK invocation interface. This invocation is deterministic application control: the model does not decide whether indexing happens. It does not imply that model outputs are deterministic.

The ingestor reads the corpus and checks its fingerprint against the manifest and stored point count. An unchanged corpus skips re-embedding. Otherwise it builds a new complete snapshot. Default chunks are 1,000 characters with 200 characters of overlap, and embedding batches contain 16 initial chunks. These are character/batch settings, not token guarantees.

Embedding requests remove `encoding_format` through `extra_body={"encoding_format": omit}` after the OpenAI SDK applies its default. This avoids LiteLLM/Ollama rejecting either explicit `float` or the SDK-injected `base64`. Explicit embedding-input size errors trigger smaller overlapping chunks with preserved source locations. Other failures abort startup. The old published snapshot survives a failed rebuild; an incomplete new snapshot is not selected for chat. After successful indexing and count verification, an atomic manifest-file replacement publishes the new collection. This is publication coordination in application code, not a shared database transaction.

All chunks carry `document_id` and `document_revision`, including mode off.
Old payloads missing these fields need a safely staged one-time rebuild. Compatible
Qdrant collections can then be reused for graph-only changes. Graph sections are
independent of passage chunks, and validated source spans map to final indexed
passages. Blocking required ingestion verifies graph/catalog before publication;
chat publishes current passages first and enriches in the background, as detailed
under [retrieval and lifecycle](#retrieval-and-lifecycle).

### 2. Prepare conversation state and tools

After indexing, optional MCP connections are established and the SQLite session
is created. The agent, named `local assistant`, receives the two ordinary local
tools, the five document/temporal tools when enabled, `ModelCaller`, and configured MCP
tools. The terminal welcome uses the same agent name. It tries Responses first
and remembers a Chat Completions fallback for the rest of the process. Only
missing/unsupported Responses endpoints trigger fallback; authentication,
network, rate-limit, model-not-found, and unrelated request errors remain visible.
Recognized routes return HTTP 404/405/501 or an explicit Responses-unsupported
message with HTTP 400/422. Each process restart tries Responses again.
Both APIs receive full SQLite-backed history, so fallback retries the model call
without restarting the turn or repeating completed tools. `--ingest-only` exits
before this chat setup. The session key is the selected conversation ID plus the
first 16 characters of the manifest's `qdrant_fingerprint` (falling back to
`fingerprint`). Graph readiness/completion does not change that key.

[mcp_connections.py](../agent_with_tools/mcp_connections.py) manages server lifetimes with an async exit stack, caches tool lists, enables structured content, applies each server's tool allowlist, and sets a 60-second client-session timeout. Connection or tool-list failures abort startup. MCP tool schemas join the local schemas in the context-size estimate, and MCP calls share `MAX_TOOL_CALLS_PER_TURN` with local tools and the overall turn deadline. The connector supports stdio and Streamable HTTP but has no remote OAuth/token-refresh or configurable HTTP authentication-header setup.

The SDK receives `KnowledgeStore` through `context=store`; this local Python object lets direct tools access retrieval services without exposing the object itself as model input. SQLite history supplies earlier messages and tool results. User preferences in history can help interpret follow-ups, but the prompt requests fresh retrieval for article facts.

### 3. Gather evidence and answer

For a normal article question, the model selects `search_articles`. The service embeds the query with the local embedding model and encodes it with the configured BM25 adapter. The default bilingual adapter normalizes lexical text to NFC, segments Thai spans with `newmm`, preserves Thai marks and ASCII identifiers, and retains English stemming and English stopword filtering except negation. Thai stopwords are retained; no token-length cutoff applies. Document and query term IDs use the same stable SHA-256-derived 32-bit mapping. Document weights use BM25 TF normalization (`k=1.2`, `b=0.75`, fixed `avg_len=256`); query terms have unit weights, with Qdrant supplying IDF. Dense inputs and source payloads remain original text. `RAG_BM25_MODE=legacy` selects the previous FastEmbed encoder. Qdrant searches both named vector fields, fuses rankings with RRF, and returns chunk payloads. There is no additional cross-encoder reranker in this iteration.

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
| `.rag/workspace.json` | Persisted temporal workspace identity and state-root binding. |
| `.rag/generations/<id>/sources.json` | Checksummed immutable source text/revisions, final chunks, document cards/relationships, scoped event mentions, dates and coverage. |
| `.rag/generations/<id>/journal.json` | Build ownership, readiness/failure status and bounded failure classification. |
| `.rag/previous-index.json` | Retained coherent prior manifest for recovery after enabled publication. |
| `.rag/graph_jobs.sqlite3` | Validated graph section, pair and optional incident request checkpoints. |
| Compose `temporal-data` volume | FalkorDB graph data at `/var/lib/falkordb/data`; separate from local Qdrant state. |
| `.rag/conversations.sqlite3` | Agents SDK conversation history, separate from the Qdrant database. |
| `.rag/models/` | Cached FastEmbed BM25 resources. |
| `.rag/logs/conversation-<safe-session-id>-<id-hash>.jsonl` | Concise lifecycle, token usage, tool/retrieval counts, timing, errors, and Langfuse trace IDs for one conversation ID. |

`RAG_STATE_DIR` changes the state directory. Embedded Qdrant allows only one process to open a particular database directory at a time. Reusing the selected conversation ID appends to the same log file across restarts, even if a changed corpus creates a different effective SQLite session. `/reset` clears current conversation history but retains its log.

Python logging writes concise JSONL events with levels, structured counts, timestamps, and bounded errors/traceback tails. Question and answer events retain character counts rather than their text. Tool selections retain names rather than arguments. Retrieval events retain returned/new counts rather than passage bodies. External tool result bodies are omitted. Per-response token usage and turn durations remain available. Verbose console diagnostics can still show full arguments and deduplicated passages; their presentation is independent of the file formatter.

### Langfuse tracing and observation structure

[observability.py](../agent_with_tools/observability.py) initializes Langfuse only after settings have loaded `.env`. `LANGFUSE_ENABLED=auto` activates tracing when both project keys are present; neither key disables it, while partial credentials fail configuration. `true` requires both keys and `false` disables tracing regardless of credentials. `LANGFUSE_BASE_URL` selects the Cloud region or a self-hosted deployment. No Langfuse server or Langfuse Docker stack is provided here; the optional FalkorDB service is separate.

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
complete commented example is [.env.example](../.env.example); parsing and
validation live in [config.py](../agent_with_tools/config.py).

| Variable | Default | Purpose |
| --- | --- | --- |
| `LLM_SERVER` / `LLM_API_KEY` | Required URL / `local` | OpenAI-compatible base URL including `/v1`, and chat credential. |
| `RAG_LLM_MODEL` | `gemma4` | Chat deployment name. |
| `RAG_EMBEDDING_MODEL` | `embeddinggemma` | Dense embedding deployment name. |
| `EMBEDDING_SERVER` / `EMBEDDING_API_KEY` | Chat endpoint/key | Optional separate embedding service. |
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
| `REASONING_EFFORT` | Unset | Chat reasoning preference, independent of graph reasoning. |
| `LANGFUSE_ENABLED` | `auto` | `auto`, `true` or `false`. |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | Unset | Trace project credentials. |
| `LANGFUSE_BASE_URL` | `https://cloud.langfuse.com` | Trace destination. |
| `OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT` | `4096` | Span budget; falls back to `OTEL_ATTRIBUTE_COUNT_LIMIT` when supplied. |

`TOTAL_CONTEXT_LENGTH` sets the assumed context window, and `OUTPUT_TOKENS_PER_TURN` is the per-model-call output allowance. The internal input estimate plus that allowance must fit the configured window. `MAX_MODEL_CALLS_PER_TURN` controls model invocations, including the final answer (default 8), through `Runner.run(max_turns=...)`. `MAX_TOOL_CALLS_PER_TURN` independently bounds combined local/MCP tool executions (default 10); the diagnostics hook rejects calls beyond that budget. Both settings must be positive integers and are the only supported environment variables for these budgets. `TURN_TIMEOUT` bounds the whole agent run for one user message, including tools, and excludes startup ingestion and terminal input.

`REASONING_EFFORT` is optional. Blank or absent uses the server default, while the string `none` is an explicit request. Configured effort is passed as `reasoning.effort` to Responses and `reasoning_effort` to Chat Completions. Accepted values are validated locally, while actual support depends on the model/server. Unsupported settings are not silently dropped. Exported environment variables take precedence over `.env`.


## Document graph enrichment

The graph adds independent relationship discovery, preserving the existing
PyThaiNLP tokenizer, dense/BM25 representations, passage chunks, filters, ranking
and citations. Graph labels and summaries are leads; the agent reads original
passages before using those leads in answers. Existing tool/context/turn limits,
failed-turn rollback and API fallback remain unchanged.

### Extraction, caching and coverage

`graph_sections.py` splits text along paragraph/line/space boundaries into sections
bounded by UTF-8 bytes (default 12,000). It deterministically selects the first
section plus up to three content-ranked sections. This graph-only sampling never
changes stored articles or retrieval chunks. `graph_coverage` reports total,
selected and processed sections and whether all sections were processed; it does
not assert exhaustive semantic coverage. Unsupported dates remain unknown.

Each section is sent once with an explicit application-owned evidence selector.
Metadata is aggregated deterministically without a model summary call. Returned
selectors validate before application/caching; all evidence maps to exact original
source spans. Sidecars retain publication precedence. Sections exceeding context
are unprocessed; a source with no processed selected section is `context_exceeded`.

`graph_jobs.py` persists jobs in SQLite WAL with FULL synchronous writes. Cache keys
include actual input, schema, instructions, stage, policy and model/endpoint/
deployment/output/context/graph-reasoning identity. They exclude unrelated corpus,
embedding and candidate-selection settings. Only validated results reach `done`;
interrupted/failed jobs retry on restart. Invalid cache entries are recomputed.
Concurrent identical requests share a key lock. Cache policy must be versioned
when validation semantics change. Old whole-document caches are not reused.

Section tasks have bounded concurrency. Failures cancel/join sibling tasks before
closing clients or SQLite. Repairs are bounded: one selector repair in jobs, one
JSON/schema repair in the structured client, zero HTTP transport retries. Completed
jobs survive failed graph publication. Journals record duration, job cache-hit/
call/retry/stage timings and safe aggregate model token usage, request timing and
maximum request bytes. Prompts/credentials never enter high-level diagnostics.

### Relationships and optional incidents

Metadata postings shortlist four neighbors per document by default, with common
postings capped at 200. The deduplicated union has at most N times the neighbor
limit pairs; that bounds model comparisons, not total database runtime. Each pair
receives up to three relevant original passages per side, each at most 2,000 UTF-8
bytes. Empty and nonempty decisions are cached independently. Source revisions
invalidate affected pairs. Partial pair results never publish before all evidence
validates. Missing edges do not imply unrelatedness.

Edges retain source/target direction, certainty and original evidence. Stored kinds
are `APP_RELATED_SUBJECT`, `APP_SAME_INCIDENT`, `APP_ELABORATES`, `APP_UPDATES`,
`APP_CORRECTS`, `APP_CONTRADICTS`, with explicit-source `APP_SUMMARIZES` compatibility.
Chronology and shared locations alone never establish semantic links. FalkorDB
stores app-owned `AppDocument` nodes and generation markers, without automatic
Graphiti entities or episodic nodes. Original source text remains in the catalog.

| Stored relationship | Meaning and direction |
| --- | --- |
| `APP_RELATED_SUBJECT` | Broad subject connection; does not establish incident identity. Symmetric meaning. |
| `APP_SAME_INCIDENT` | Same scoped incident supported by evidence. Symmetric meaning. |
| `APP_ELABORATES` | More explanation/detail; points from elaborating document to its target. |
| `APP_UPDATES` | Supported development; points from updating document to its target. Newer publication alone is insufficient. |
| `APP_CORRECTS` | Revises a matching-scope assertion; points from correcting document to its target. |
| `APP_CONTRADICTS` | Incompatible assertions with matching scope/time. Symmetric meaning; neither source automatically wins. |
| `APP_SUMMARIZES` | Retained compatibility for explicit source-summary links. |

Certainty (`accepted` or `uncertain`) is an assessment, not a calibrated probability
or ranking score. Querying either endpoint can reveal a directed link; inspect
the returned source and target. Do not infer incident identity transitively through
shared-subject links. Coverage reports candidate/evaluated/context-exceeded pairs,
shortlist limits and nonexhaustiveness; pagination cannot recover unexamined pairs.

Incident enrichment defaults off. Enabling `RAG_GRAPH_EVENT_ENRICHMENT` adds bounded
scoped mentions and subject postings/date/scope guards before limited comparisons.
Stable mention IDs allow decision reuse. Document relationships require no incident
pass. Publication, incident, observation and world-state validity remain separate;
empty incident results while disabled are not proof of no incidents.

### Retrieval and lifecycle

Chat sets `store.background_graph`: current passages publish first with a pending
source catalog, then an asyncio task enriches through that same store. Unchanged
ready graphs reuse state. A graph failure leaves ordinary retrieval usable. Closing
cancels/joins enrichment before graph/Qdrant/model clients close. The next start
reconstructs work from current sources and completed durable jobs. There is no queue
daemon or second embedded-Qdrant owner; a process must run to make progress.
`--ingest-only` is the blocking administration entry point.

Required blocking ingestion preserves the active snapshot on failure. Optional
blocking ingestion can publish passages with explicit graph unavailability.
Background chat in both modes serves current passages during graph work/failures,
retaining the prior coherent snapshot for recovery. Owned immutable graph generations
publish after source/catalog/provenance/ownership/health checks. Graph policy 3
invalidates old graph generations without changing the Qdrant index identity.
Chat sessions use the Qdrant fingerprint so background completion preserves the
history key. Ordinary search event annotations require explicit incident enrichment.

Graph retrieval keeps metadata/BM25 seeds and bounded one-hop expansion (8 seeds,
64 examined edges, 32 added documents). Pages allow 1–8 results within 16,000 metadata
characters; original reads allow 12,000 characters. No query-time model extraction,
matching or graph writes occur. Every relationship endpoint/support must satisfy
`known_by`; reads and ordinary search do not enforce that cutoff themselves. Pending,
failed and selective coverage are disclosed. See [operations and recovery](#operations-and-recovery).

Nullable tool arguments are explicitly documented as JSON `null` when unused,
because strict tool schemas can require those fields even when their values are
optional. Placeholder document IDs fail with scoped-search recovery guidance;
empty document lists remain empty rather than broadening retrieval. The shared
query-date parser treats empty/whitespace strings and case-insensitive `"None"` or
`"null"` as unused bounds, just like JSON `null`, for `known_by`, `event_start`,
`event_end` and `valid_at`. This accepts local models that serialize missing dates
as strings. Other malformed dates still fail; real cutoffs retain the same
publication and revision checks. This normalization does not apply to IDs, document
lists, source metadata, or cursors. Prompt instructions
require correcting arguments and preserving requested scope/cutoffs on retries;
the execution limits and rollback behavior remain unchanged.
The tool descriptions and system prompt include explicit nullable-field guidance,
an initial graph-search JSON example, and the result field to copy for document IDs.
They explain saved one-hop expansion, directed relationship endpoints, background
graph availability, and the separation between document links and optional incident
enrichment. These instructions guide model choices; they do not guarantee valid
arguments or change retrieval validation, ranking, or publication filtering.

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

## Graph configuration

Existing `.env`, chat settings, PyThaiNLP configuration and articles remain intact.
Exported variables override `.env`. See [the example](../.env.example).

| Variable | Default | Meaning |
|---|---|---|
| `RAG_TEMPORAL_MODE` | `off` | `off`, `optional` or `required`. |
| `FALKORDB_HOST` / `FALKORDB_PORT` | `127.0.0.1` / `6379` | Graph connection. |
| `FALKORDB_USERNAME` / `FALKORDB_PASSWORD` | unset | Optional credentials; never log. |
| `RAG_GRAPH_NAMESPACE` | `agentic_rag` | Owned graph prefix. |
| `RAG_GRAPH_STRUCTURED_OUTPUT` | `json_schema` | Or explicit `json_object`. |
| `RAG_GRAPH_LLM_MAX_TOKENS` | `4096` | Per-call ceiling, internally capped at 4096. |
| `RAG_GRAPH_LLM_TIMEOUT` | `60` | Model request timeout in seconds. |
| `RAG_GRAPH_BUILD_TIMEOUT` | `1800` | Build deadline in seconds. |
| `RAG_GRAPH_QUERY_TIMEOUT` | `5` | Graph query/reuse deadline. |
| `RAG_GRAPH_SOURCE_TIMEZONE` | `Asia/Bangkok` | Default publication/date timezone. |
| `RAG_GRAPH_DEPLOYMENT_REVISION` | empty | Change when model weights change behind the same name. |
| `RAG_GRAPH_SECTION_BYTES` | `12000` | Section UTF-8 byte limit, 512–16000. |
| `RAG_GRAPH_MAX_SECTIONS` | `4` | Selected sections per article, 1–128. |
| `RAG_GRAPH_CANDIDATE_LIMIT` | `4` | Neighbors per article/incident candidates, 1–32. |
| `RAG_GRAPH_EVIDENCE_LIMIT` | `3` | 2000-byte evidence passages per comparison side, 1–8. |
| `RAG_GRAPH_CONCURRENCY` | `1` | Concurrent section requests, 1–8. |
| `RAG_GRAPH_EVENT_ENRICHMENT` | `false` | Explicit additional incident/timeline work. |
| `RAG_GRAPH_REASONING_EFFORT` | `low` | Graph-only reasoning; blank omits it. |

Graph reasoning does not change chat `REASONING_EFFORT`. The model context must
fit actual input/schema plus reserved output. Raising timeouts does not accelerate
inference. The former whole-document 32768-token command is historical; the new
pipeline caps all graph outputs at 4096. Measure concurrency against available
model memory/throughput and competing chat traffic.

### Diagnose an ingestion failure

Read `RAG_STATE_DIR/generations/<id>/journal.json`. It records status, stage,
classified error, safe model finish/token diagnostics, build duration, job counts,
cache hits, stage timings and aggregate model request/token statistics. It never
contains prompts, credentials or arbitrary provider messages.

`finish_reason=length` means incomplete model output; lower graph reasoning or
simplify extraction rather than raising output beyond the internal cap. A
`context_budget` section remains unprocessed. If every selected section fails that
budget, the source is `context_exceeded`; ordinary search remains available.
Bad evidence IDs receive one repair, then fail without publishing invalid evidence.
Schema/JSON repair is separately bounded in the structured client; HTTP transport
retries remain disabled. Fix endpoint/service problems and restart ingestion;
completed validated jobs are reused. No index/volume deletion is necessary.

`error_code=build_timeout` identifies expiration of the entire
`RAG_GRAPH_BUILD_TIMEOUT` budget, with its configured seconds in
`model_diagnostics.timeout_seconds`. A provider timeout remains a separate failure;
model request timeouts identify `RAG_GRAPH_LLM_TIMEOUT` in the startup diagnostic.
The default build budget is 1,800 seconds for all sections, comparisons and graph
writes combined, even when every individual model request meets its own deadline.
For example, 30 sections averaging 82 seconds already need about 2,460 seconds,
before relationship matching. When requests are progressing, increase the total
budget and resume without changing sampling or clearing checkpoints:

```bash
RAG_GRAPH_BUILD_TIMEOUT=7200 uv run --extra temporal python -m agent_with_tools --ingest-only
```

Changing only a timeout preserves job cache identity. `TURN_TIMEOUT` does not
affect ingestion. Raising a deadline allows more waiting; it does not speed up
inference or guarantee completion within the new budget.

## Source metadata and citations

The [connected temporal fixture](evaluation/connected-temporal-v1/README.md) provides
24 fictional originals in `articles/connected_temporal/` with one strict publication
sidecar each. Source hashes and independently authored relationship evidence live
outside the ingestion directory. Its ingestion guide records an initial isolated
attempt and the subsequent main-state build, which respects the single-owner lock
and preserves the prior coherent snapshot until replacement publication.
These sources expand the corpus, so earlier frozen evaluation inventories remain
old-corpus records rather than a manifest of the expanded index.

UTF-8 articles and their original text stay intact. Sidecars such as
`report.md.meta.json` can specify `published_time`, `updated_time`, `timezone`,
`title`, `source_url` and `document_kind`. Invalid operator metadata fails enabled
ingestion before staging an index. Dates are grounded in explicit source evidence;
unknown dates remain unknown. Sidecars do not affect article citation line numbers.

For example, `report.md.meta.json` can contain:

```json
{"published_time": "2026-09-02", "timezone": "Asia/Bangkok", "document_kind": "update"}
```

Document IDs are UUID5 values derived from persisted workspace
identity and relative source path; content revisions are SHA-256 hashes of original
text. Metadata changes also affect snapshot validity, even when text is unchanged.
Mode off retains document identities on chunks for scoped search. Copy IDs from
active results (`documents[].document_id` for graph search), rather than guessing
them from filenames, chunk IDs or event IDs.

Graph evidence uses original zero-based half-open character spans and exact quotes.
Model selectors are explicit IDs, never character offsets. Cached evidence is
validated again before reuse. Every ordinary chunk retains stable document ID and
content revision. `read_document` pages immutable original text, not overlapping
chunk concatenations. `search_articles(document_ids=[...])` filters both dense and
BM25 branches without changing ranking.

## Historical query semantics

`known_by` constrains publication availability, including both relationship endpoints,
supporting spans and derived metadata before ranking/limiting. Unknown publication
dates are excluded. Date-only cutoffs include the configured local day; timestamp
cutoffs are inclusive. Partial publication periods must be definitely before the
cutoff. A revision updated after the cutoff cannot stand in for its older wording
when that older revision is unavailable. Generation-wide coverage counts are
withheld from historical queries. `read_document` and ordinary passage search do
not enforce cutoffs: use admitted document IDs/revisions and preserve the scope.

Incident, observation, publication/update and state-validity times have distinct
meanings. Legacy event tools retain `[event_start, event_end)` windows, grounded
`valid_at` applicability and `known_by` visibility. Unknown starts do not mean
always valid; missing ends do not prove indefinite validity. Explicit Thai Buddhist
Era dates can be normalized; ambiguous slash or unanchored relative dates stay
unknown. Synthetic reference/build times are operational fields, never event or
publication evidence. Event IDs/cursors are generation-scoped and stale after rebuilds.

## Operations and recovery

Install the optional graph dependency and start the service explicitly:

```bash
uv sync --locked --extra temporal
docker compose -f compose.temporal.yaml up -d
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools --ingest-only
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools
```

The graph endpoint needs structured Chat Completions (`json_schema` or `json_object`);
this is separate from conversational Responses fallback. Compose binds FalkorDB
and Browser to loopback and persists AOF at `/var/lib/falkordb/data`. The CLI does
not start Docker. Use `docker compose -f compose.temporal.yaml stop` to stop the
service while retaining its volume. Ordinary mode-off chat needs no graph service.

After article edits, restart chat or run blocking ingestion after closing chat.
There is no file watcher or conversational rebuild tool. Select the ready graph
only through `RAG_STATE_DIR/index.json`; creation time never selects a generation.
Failed/unpublished graphs and the retained previous snapshot are not current evidence.

Back up `.env`, sources, state manifests/catalogs and the graph volume together.
Stop the application before copying embedded Qdrant, and test restoration. Copied
state needs deliberate workspace identity migration because state-root binding
is checked. Never bypass a lock or delete working state as a rebuild shortcut.
Retired generations and checkpoints can grow and need explicit disk maintenance.

Owned orphan cleanup first previews one exact journal generation:

```bash
uv run --extra temporal python -m agent_with_tools.temporal_admin --generation <exact-journal-id>
```

After reviewing the candidate, apply it with:

```bash
uv run --extra temporal python -m agent_with_tools.temporal_admin --generation <exact-journal-id> --apply
```

Cleanup refuses active/retained generations and ownership mismatches and respects
the embedded lock. Ordinary index rebuilds retain their full-snapshot behavior;
incremental reuse concerns graph model jobs.

### Browser inspection

Get the exact ready graph name using the [README command](../README.md#visualize-the-published-graph).
Open `http://127.0.0.1:3000` and select that graph. Browser does not enforce
`known_by` and is a relationship inspector rather than a timeline UI.

```cypher
MATCH (d:AppDocument)-[r]->(other:AppDocument)
RETURN d, r, other LIMIT 50
```

```cypher
MATCH (d:AppDocument) RETURN d LIMIT 50
```

Inspect document revisions, `extraction_status`, coverage and edge
`evidence`/`certainty`. Ready means publication integrity passed, not exhaustive
coverage or verified semantic accuracy.

## Validation record

The following results summarize existing reports; they were not rerun during this
documentation consolidation. Raw fixtures/reports remain in
[evaluations/](../evaluations/) and [temporal reports](../evaluations/temporal/reports/).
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

### Earlier temporal compatibility

Recorded 9 November 2026: Graphiti 0.31.2 and FalkorDB 4.22.2 worked with explicitly
configured local `qwen3.6-35B` chat and `bge-m3` embeddings (1024 dimensions).
Small-schema `json_schema`/`json_object`, graph isolation/reopen, ownership and
AOF persistence checks passed. The supported Compose settings are `REDIS_ARGS`
and `/var/lib/falkordb/data`; image command arguments were not a reliable override.
Graphiti telemetry is disabled before import; the current app does not use the
legacy entity/episode pipeline exercised in early probes.

Historical application runs exposed truncation, timeouts and invalid evidence;
invalid results failed before publication. One two-document run retrieved only
one of two required sources (recall@8 0.50), with no forbidden-future sources.
The 24-document/36-question frozen evaluation failed preparation with
`incomplete_output` after 115.13 seconds, producing no held-out recall/precision.
Those runs predate the bounded section redesign. They are failure evidence,
not current answer-quality certification. Their old 8192-token experiments do
not describe the current 4096-token graph output cap.

### Bounded graph validation

Recorded 10 November 2026: 134 tests passed in 34.609 seconds, including live
FalkorDB. Ruff, ty, local Markdown links/anchors and `git diff --check` passed.
Coverage included unchanged ordinary results before/during/after enrichment,
source and historical integrity, section/candidate bounds, incremental edit/deletion
reuse, corrupted-cache repair, interruption/resume, background failure/cancellation,
required rollback, document paging, shared limits and graph ownership/reopen.
The 1,000-document candidate test checked the N-times-neighbor bound, not an
end-to-end load test. A correction fixture demonstrated connected-source discovery
with deterministic outputs, not actual-model answer accuracy.

A live `qwen3.6-35B` benchmark used copies of four repository articles, default
selection/concurrency, graph reasoning `low`, a 180-second request timeout and
3,600-second build deadline:

| Measurement | Recorded result |
| --- | ---: |
| Cold ingestion including passage indexing | 364.841 s |
| Ready reuse | 0.027 s |
| Document nodes / relationship leads | 4 / 3 |
| Section / relationship jobs | 11 / 6 |
| Section / relationship job time | 256.847 / 95.929 s |
| Selector repairs | 0 |
| Maximum serialized request | 21,082 bytes |
| Provider prompt / completion tokens | 59,155 / 39,586 |
| Model calls on graph queries / ready reuse | 0 / 0 |
| Ordinary results identical after reuse | Yes |

Selected/total sections were 4/12 for `AI 2027.md`, 2/2 for `Code execution with
MCP.md`, 1/1 for `Introducing to Model Context Protocol.md` and 4/23 for
`pv_forecasting.md`. All six candidate pairs were evaluated without context
overflow. The three shared-subject leads were unreviewed model judgments. There
was no comparable successful old-pipeline timing, so no measured speedup claim
is supported. Report `/tmp/graph-redesign-live.json` and state
`/tmp/graph-benchmark-0yjkboz7/state` were temporary local artifacts and may expire.
Cold inference cost, shared-GPU contention, capacity, restore behavior and final
answers still need deployment-specific checks.

### Reproduce checks

```bash
uv run python -m unittest discover -s tests -v
RAG_TEMPORAL_MODE=off uv run --extra temporal python -m unittest discover -s tests -v
RAG_RUN_FALKORDB_TESTS=1 uv run --extra temporal python -m unittest tests.test_temporal_integration -v
ruff check agent_with_tools evaluations/temporal tests/test_graph_pipeline.py tests/test_temporal*.py tests/test_document_graph_adapter.py tests/test_config.py
ty check agent_with_tools evaluations/temporal tests/test_graph_pipeline.py tests/test_temporal*.py tests/test_document_graph_adapter.py tests/test_config.py
uv run python -m evaluations.compare_lexical --output /tmp/lexical-results.json
uv run --extra temporal python -m evaluations.temporal.graph_benchmark --output /tmp/graph-benchmark.json
uv run --extra temporal python -m evaluations.temporal.evaluate --output /tmp/temporal-evaluation.json
```

Loopback fixtures need socket access; first-use BM25 resources may need downloads.
Live graph checks need the extra and service. The graph benchmark copies articles
and retains isolated state/owned graphs beside its report. The legacy evaluator
explicitly enables incident enrichment, uses synthetic labels and measures
retrieval at eight passages/16,000 characters, not generated answers. See its
[fixture guide](../evaluations/temporal/README.md) and the proposed
[answer comparison](roadmap.md#first-priority-compare-answers-with-and-without-the-graph).

### Main-agent answer comparison

For the completed end-to-end main-agent comparison on the current article corpus,
see the [results and recommendation](evaluation/report.md),
[20-question protocol](evaluation/protocol.md), and
[frozen dataset](evaluation/main_agent_dataset.json). Run
`uv run --locked --extra temporal python -m evaluations.main_agent_comparison --dataset docs/evaluation/main_agent_dataset.json --output docs/evaluation/run`
against an already published ready graph. The harness takes a lock-respecting
temporary Qdrant snapshot and verifies source revisions without ingestion. It
retains per-turn answers/tool evidence, failures and latency; `--resume` validates
dataset, settings and snapshot identities before continuing. Compute structural
retrieval and latency diagnostics with
`uv run --locked --extra temporal python -m evaluations.comparison_metrics --dataset docs/evaluation/main_agent_dataset.json --run docs/evaluation/run/results.jsonl --output docs/evaluation/metrics.json`.
Reference-source presence and literal-quote coverage are diagnostic proxies;
source-grounded answer judgments remain necessary.

## Current limitations

There is no PDF/OCR/HTML ingestion, reranker, calibrated answer-confidence score,
deterministic semantic citation verifier, automatic history compaction, production
authorization layer or exhaustive database aggregation. Character chunking can
split code/tables or Thai words. BM25 segmentation does not translate languages.
Graph sampling can miss relationships and does not make missing edges negative
facts. Embedded Qdrant is single-owner; a server-backed mode is future work.
Model capability, source quality and evidence choice still determine answer quality.

## Temporal relationship configuration evaluation v1

The [12 added temporal questions and 20 original relationship controls](evaluation/temporal-relationships-v1/questions.md) were evaluated against the published 40-document snapshot, with one fresh-session response per configuration and question. The [report](evaluation/temporal-relationships-v1/report.md) records audited wins of baseline 7, graph-enabled 4, and 21 ties; the temporal subset had baseline 2, graph 1, and 9 ties. One baseline provider timeout is retained. Graph-enabled used 70% more reported runtime tokens, with no demonstrated useful saved-edge contribution. These are exploratory bundle-comparison findings with assistant-authored labels and same-deployment model judging, not an isolated edge-effect or release-quality claim.

## Structured CSV pilot

The CLI recursively scans `RAG_CSV_DIR`, defaulting to `structured_data` beside the configured articles directory. Relative paths distinguish duplicate filenames. The optional `structured` extra provides psycopg. The supplied Compose service exposes PostgreSQL on loopback port 55432 and initializes the `rag_csv_reader` role. Set `PGPASSWORD` for Compose and the application. Override `RAG_CSV_DSN` for a dedicated installation. The importer needs schema/table creation rights and permission to grant reads and assume the reader role. Use a private database and state directory for this trusted-local-user pilot.

- **Publication and recovery.** Each logical file belongs to a Unix UID, source root and relative path. Its SHA-256 checksum determines the immutable version ID within that file. The importer stores original bytes and a pending reservation, then copies records into a new table and commits the table, row count, column map, enrichment job and current pointer together. A per-file database lock serializes retries. Failed imports leave earlier publications readable. Correct the named file or parsing settings and restart. Removed paths drop out of discovery. Previous versions remain available for citation downloads with `uv run --extra structured python -m agent_with_tools.structured.original VERSION > recovered.csv`. Choose a new output filename.
- **Parsing.** The pilot reads each file into memory, accepts UTF-8 and recognizes UTF-16/32 byte-order marks. Set `RAG_CSV_ENCODING` or `RAG_CSV_DELIMITER` to override detection. Types widen to text if any nonempty record disagrees. Explicit identifier headers, zero-padded values and ambiguous dates retain their spelling. Empty fields become SQL NULL. Header positions map to generated column IDs. Data-record ordinals count quoted multiline fields as one record.
- **Agent tools.** Search ranks authorized current versions by path, headers, explicit unit tokens and optional aliases. Inspect returns the original headers, types, ISO date coverage and row count. Query accepts a single resolved version and structured projections, comparison/presence filters, grouped statistics, arithmetic and ordering. SQL NULL semantics apply to aggregates and expressions. Division by zero returns NULL. Extremum mode keeps all non-null ties before the display limit. Each query runs in a read-only transaction under the reader role with a four-second statement timeout, up to 100 displayed rows and a 24,000-byte result budget. Aggregate citations carry the version, checksum, filters and grouping. Raw projections also carry data-record numbers. All three tools consume normal turn budgets.
- **Access and history.** The operating system UID supplies the CLI principal. Catalog ACLs are checked on search, inspection, execution and original download. To revoke a file, remove the corresponding `(file_id, principal)` row from `rag_csv.access`. Re-importing an existing path preserves revocation. CSV sessions keep separate per-UID history and logs. History keys include the ordinary article fingerprint and current authorized CSV versions. Cloud tracing is disabled for sessions scanning CSVs. These application checks assume trusted database operators and a trusted local model.
- **Optional aliases.** Set `RAG_CSV_ALIASES=true` for the pilot. A background worker submits only the filename, headers, IDs and types. It validates Thai and English terms and their supporting column IDs, then records them separately from source metadata. One worker issues one request at a time with a 30-second deadline. Job locks prevent duplicate publication across processes. Failed jobs stop after three committed attempts per revision. Raw discovery continues to work. Startup import times and sizes appear in `csv_prepared` records, durations and tokens in `csv_enrichment`, and attempts/backlog in `rag_csv.enrichments`.

### CSV validation

Run `RAG_RUN_POSTGRES_TESTS=1 uv run --locked --extra structured python -m unittest tests.test_structured -v` against a disposable instance initialized with the reader role. The tests create isolated dataset identities. For a live pilot use the two [fixture CSVs](../evaluations/structured/fixtures/) in an isolated article/state environment and compare English and Thai questions with alias search disabled and enabled. Selection quality and interactive latency depend on the configured model. Broader rollout requires measurements and pilot-team targets.

Run `uv run --extra structured python -m evaluations.structured.pilot --keyword-baseline-only` for authorized keyword recall@5 on seven fixture tables. Omit the flag to run the same held-out English and Thai questions through the SDK before and after enrichment. Each question starts without history. JSONL output pairs the expected version and grading rubric with the answer, executed queries, filters, evidence, latency and candidate ranking. Review answers for numerical accuracy, scope, citations and appropriate clarification. The small fixture set exercises the evaluation workflow. Establish quality and p50/p95 latency targets using repeated measurements on representative corpus sizes before enabling aliases broadly.

The seven-table keyword-only fixture run retrieved the intended table in the top five for 1 of 2 English questions and 0 of 2 Thai questions over English headers. The two ambiguity questions are excluded from those denominators. The configured model endpoints timed out during validation, so the paired live selection, answer-quality, cost and latency measurements are pending. The three rainfall calculations passed with a deterministic model driving the normal CLI tools against PostgreSQL.
