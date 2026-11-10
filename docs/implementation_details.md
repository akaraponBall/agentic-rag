# Local Agentic RAG: implementation details

This document describes the current terminal application in [agent_with_tools/](../agent_with_tools/), based on its source code and dependency lockfile. It separates implemented behavior from the planned work in the final section. For installation, commands, and environment settings, see the [README](../README.md).

The application lets a local language model gather evidence from local articles and, optionally, the web before answering. The OpenAI Agents SDK controls the model/tool loop; Qdrant supplies semantic and keyword retrieval, while Exa MCP supplies external web search and page fetching. Ingestion runs automatically at startup, while the model decides which searches and reads to perform during conversation. The agent is named `local assistant`, and its SDK workflow is named `AI assistant workflow`. Optional Langfuse Cloud tracing visualizes runs; concise JSONL files retain local summaries.

Experimental temporal mode adds a document graph as a book index alongside
Qdrant. Graphiti provides the structured LLM client for bounded section extraction;
the application owns FalkorDB document nodes, supported edges and source catalogs.
Automatic Graphiti entities/episodic nodes are excluded. The feature defaults to
`RAG_TEMPORAL_MODE=off`; reviewed model-quality and full acceptance gates remain
outstanding. See the [README](../README.md#document-graph-enrichment),
[operations guide](temporal_retrieval.md) and
[historical redesign plan](temporal_retrieval_implementation_plan.md).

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
| FastEmbed (`fastembed`) | 0.9.1; `Qdrant/bm25` | Encodes article/query text into BM25 sparse vectors. Qdrant's IDF modifier supplies inverse document frequency. First use may download small language resources. |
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

## High-level architecture

```mermaid
flowchart TD
    start["Startup: read immutable source revisions"] --> qbuild["Chunk and embed: unchanged dense/BM25"]
    start --> extract["Optional bounded graph sections/checkpoints: Graphiti structured client"]
    extract --> match["Bounded candidate matching: support and certainty"]
    qbuild --> publish["Verify and publish coherent generation"]
    match --> publish
    publish --> agent["Question and SQLite history: bounded Agents SDK loop"]
    agent --> search["search_articles: optional document_ids / read_article_chunk"]
    search <--> qdrant["Embedded Qdrant: chunks with document_id and revision"]
    search --> agent
    agent --> discovery["Optional document discovery / relationships"]
    discovery <--> graph["App-owned FalkorDB document graph and validated catalog"]
    discovery --> agent
    discovery -->|"BM25 seeds"| qdrant
    agent --> read["Optional read_document: original source pages"]
    read <--> catalog["Immutable source catalog: text and scoped mentions"]
    read --> agent
    agent --> legacy["Retained event search / timeline"]
    legacy <--> catalog
    legacy <--> qdrant
    legacy --> agent
    agent --> web["Optional Exa MCP search / fetch"]
    web --> agent
    agent --> answer["Answer with original source citations"]
```

The program prepares the article index at startup, then accepts a user question. The agent can call the available local and web tools repeatedly and refine its searches based on their results before producing an answer, within the configured execution limits. The next question starts another turn with conversation history retained.

Ingestion is startup work, not a tool the model chooses during chat. Exa and
temporal mode are independent options; ordinary local search remains available
with both disabled. Graph writes and extraction occur only during startup.

## Execution and data flow

### 1. Start and prepare the index

[cli.py](../agent_with_tools/cli.py) loads settings, configures logging, initializes optional observability, creates `KnowledgeStore`, and invokes the decorated ingestion tool through its SDK invocation interface. This invocation is deterministic application control: the model does not decide whether indexing happens. It does not imply that model outputs are deterministic.

The ingestor reads the corpus and checks its fingerprint against the manifest and stored point count. An unchanged corpus skips re-embedding. Otherwise it builds a new complete snapshot. Default chunks are 1,000 characters with 200 characters of overlap, and embedding batches contain 16 initial chunks. These are character/batch settings, not token guarantees.

Embedding requests remove `encoding_format` through `extra_body={"encoding_format": omit}` after the OpenAI SDK applies its default. This avoids LiteLLM/Ollama rejecting either explicit `float` or the SDK-injected `base64`. Explicit embedding-input size errors trigger smaller overlapping chunks with preserved source locations. Other failures abort startup. The old published snapshot survives a failed rebuild; an incomplete new snapshot is not selected for chat. After successful indexing and count verification, an atomic manifest-file replacement publishes the new collection. This is publication coordination in application code, not a shared database transaction.

When temporal mode is enabled, publication waits for graph/catalog preparation
and verification as well. Complete-document extraction is independent of final
Qdrant chunking, while source spans still map to the final indexed passages.
All chunks carry `document_id` and `document_revision`, including mode off. After
the one-time payload migration, compatible Qdrant collections can be reused for
graph-only changes; graphs never attach to different source revisions.

### 2. Prepare conversation state and tools

After indexing, optional MCP connections are established and the SQLite session
is created. The agent, named `local assistant`, receives the two ordinary local
tools, the five document/temporal tools when enabled, `ModelCaller`, and configured MCP
tools. The terminal welcome uses the same agent name. It tries Responses first
and remembers a Chat Completions fallback for the rest of the process. Only
missing/unsupported Responses endpoints trigger fallback; authentication,
network, rate-limit, model-not-found, and unrelated request errors remain visible.
Both APIs receive full SQLite-backed history, so fallback retries the model call
without restarting the turn or repeating completed tools. `--ingest-only` exits
before this chat setup. Session identity includes effective temporal mode and
ready/unavailable status so graph evidence is not replayed after a capability change.

[mcp_connections.py](../agent_with_tools/mcp_connections.py) manages server lifetimes with an async exit stack, caches tool lists, enables structured content, applies each server's tool allowlist, and sets a 60-second client-session timeout. Connection or tool-list failures abort startup. MCP tool schemas join the local schemas in the context-size estimate, and MCP calls share `MAX_TOOL_CALLS_PER_TURN` with local tools and the overall turn deadline. The connector supports stdio and Streamable HTTP but has no remote OAuth/token-refresh or configurable HTTP authentication-header setup.

The SDK receives `KnowledgeStore` through `context=store`; this local Python object lets direct tools access retrieval services without exposing the object itself as model input. SQLite history supplies earlier messages and tool results. User preferences in history can help interpret follow-ups, but the prompt requests fresh retrieval for article facts.

### 3. Gather evidence and answer

For a normal article question, the model selects `search_articles`. The service embeds the query with the local embedding model and encodes it with the configured BM25 adapter. The default bilingual adapter normalizes lexical text to NFC, segments Thai spans with `newmm`, preserves Thai marks and ASCII identifiers, and retains English stemming and English stopword filtering except negation. Thai stopwords are retained; no token-length cutoff applies. Document and query term IDs use the same stable SHA-256-derived 32-bit mapping. Document weights use BM25 TF normalization (`k=1.2`, `b=0.75`, fixed `avg_len=256`); query terms have unit weights, with Qdrant supplying IDF. Dense inputs and source payloads remain original text. `RAG_BM25_MODE=legacy` selects the previous FastEmbed encoder. Qdrant searches both named vector fields, fuses rankings with RRF, and returns chunk payloads. There is no additional cross-encoder reranker in this iteration.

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
failed and selective coverage are disclosed. See the [operations guide](temporal_retrieval.md).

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
not add reranking, entity filters, score thresholds, or answer validation. See
[lexical evaluation](lexical_evaluation.md) for reproducible results and limits.

## Improvement plans

Complete reviewed model-quality targets, final-answer audits and operational
measurements described in the
[redesign validation report](graph_redesign_validation.md#remaining-release-decisions).
The [historical implementation plan](temporal_retrieval_implementation_plan.md)
retains the earlier acceptance matrix; its superseded runtime requirements do not
describe the current bounded pipeline.

### Test Qdrant as a container

Run a standalone Qdrant container with persistent storage and introduce a
configurable server URL alongside embedded mode. Rebuild or migrate dense/BM25
collections and compare retrieval, persistence, concurrency and latency against
the embedded baseline. This is future work: the current store always opens a
local Qdrant directory, including when temporal mode is enabled.
