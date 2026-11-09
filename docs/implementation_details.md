# Local Agentic RAG: implementation details

This document describes the current terminal application in [agent_with_tools/](../agent_with_tools/), based on its source code and dependency lockfile. It separates implemented behavior from the planned work in the final section. For installation, commands, and environment settings, see the [README](../README.md).

The application lets a local language model gather evidence from local articles and, optionally, the web before answering. The OpenAI Agents SDK controls the model/tool loop; Qdrant supplies semantic and keyword retrieval, while Exa MCP supplies external web search and page fetching. Ingestion runs automatically at startup, while the model decides which searches and reads to perform during conversation. The agent is named `local assistant`, and its SDK workflow is named `AI assistant workflow`. Optional Langfuse Cloud tracing visualizes runs; concise JSONL files retain local summaries.

Experimental temporal mode adds a document graph as a book index alongside
Qdrant. Graphiti provides the structured LLM client for full-document extraction;
the application owns FalkorDB document nodes, supported edges and source catalogs.
Automatic Graphiti entities/episodic nodes are excluded. The feature defaults to
`RAG_TEMPORAL_MODE=off`; reviewed model-quality and full acceptance gates remain
outstanding. See the [README](../README.md#experimental-temporal-retrieval),
[operations guide](temporal_retrieval.md) and
[redesign plan](temporal_retrieval_implementation_plan.md).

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
| Graphiti (`graphiti-core[falkordb]`) | 0.31.2, optional `temporal` extra | Structured LLM client for complete-document metadata and bounded relationship assessment; no automatic entity/episode ingestion. |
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
    start --> extract["Optional whole-document extraction/cache: Graphiti structured client"]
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

[mcp_connections.py](../agent_with_tools/mcp_connections.py) manages server lifetimes with an async exit stack, caches tool lists, enables structured content, applies each server's tool allowlist, and sets a 60-second client-session timeout. Connection or tool-list failures abort startup. MCP tool schemas join the local schemas in the context-size estimate, and MCP calls share the ten-tool limit and overall turn deadline. The connector supports stdio and Streamable HTTP but has no remote OAuth/token-refresh or configurable HTTP authentication-header setup.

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
| `.rag/document_cache/<key>.json` | Whole-document extraction keyed by source/text/sidecar and model/configuration/implementation identity. |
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

`TOTAL_CONTEXT_LENGTH` sets the assumed context window, and `OUTPUT_TOKENS_PER_TURN` is the per-model-call output allowance. The internal input estimate plus that allowance must fit the configured window. `TOOL_RETRIES_PER_TURN` controls model iterations, including the final answer, rather than individual tool retries; it is enforced through `Runner.run(max_turns=...)`. `TURN_TIMEOUT` bounds the whole agent run for one user message, including tools, and excludes startup ingestion and terminal input.

`REASONING_EFFORT` is optional. Blank or absent uses the server default, while the string `none` is an explicit request. Configured effort is passed as `reasoning.effort` to Responses and `reasoning_effort` to Chat Completions. Accepted values are validated locally, while actual support depends on the model/server. Unsupported settings are not silently dropped. Exported environment variables take precedence over `.env`.


## Experimental temporal retrieval

The graph is a book index alongside Qdrant dense/BM25 chunks. The application
uses Graphiti's structured client to understand complete original documents and
assess bounded candidate links, then writes app-owned `AppDocument` nodes and
relationships to FalkorDB. No automatic Graphiti episode/entity extraction,
entity resolution, episodic nodes or fact invalidation is used. Metadata entity
labels are strings on a document card, not Graphiti entity nodes.

### Extraction, caching and coverage

`documents.py` validates source identities/revisions, sidecars and immutable
catalogs. `temporal_models.py` defines full-document metadata, scoped event/date
mentions, source evidence and relationship schemas. `temporal.py` lazily owns the
Graphiti client and FalkorDB adapter. `temporal_ingestion.py` coordinates cached
extraction, relationships, retained event metadata and generation publication.

Successful extraction is cached at `settings.state/document_cache/<key>.json`.
The key includes source path, exact text, sidecar, model/endpoint/deployment
revision, embedding identity, output/context/reasoning configuration, structured
format, timezone, schema/policy and implementation identity. Compatible unchanged
sources avoid extraction on rebuild; matching can still make model calls. Cache
reuse is not graph readiness. Configuration/implementation changes can invalidate
cache even when the prose is unchanged.

The context estimator includes the complete source, evidence-selection metadata,
schema/instructions and reserved output. `context_budget` for a complete source
marks its `extraction_status` as `context_exceeded` (unprocessed); Qdrant chunks
and immutable original text remain available. Do not truncate, summarize first
or split the source into extraction requests. Evidence spans used to select
quotes within one complete-document request are not separate extraction windows.
Future long-document processing is deferred.

Candidates come from an inverted index over extracted topics, entity labels,
title and description. Postings are sorted/capped once per term at 200 documents; each document
shortlists at most 12 neighbors before pair deduplication. Incoming selections
mean a document can participate in more than 12 distinct comparisons. This is
nonexhaustive even when the shortlist cap is not reached. Complete pair payloads
that exceed context are skipped and counted, not truncated. Coverage reports
`candidate_pairs`, `evaluated_pairs`, `context_exceeded_pairs`, `non_exhaustive`
and `candidate_limit_reached`; historical requests withhold generation-wide counts
to avoid leaking future coverage. An absent link does not prove unrelatedness,
and existing links do not establish complete incident coverage.

### Relationships and dates

The approved meanings are `APP_RELATED_SUBJECT`, `SAME_INCIDENT`, `ELABORATES`,
`UPDATES`, `CORRECTS` and `CONTRADICTS`. FalkorDB stores the latter five with an
`APP_` prefix; retained explicit summary compatibility uses `APP_SUMMARIZES`.
Each edge retains generation/revision, `certainty` (`accepted` or `uncertain`),
explanation and `evidence` containing validated original spans. Nested metadata
and evidence are JSON properties in FalkorDB. An `AppGeneration` ownership marker
is operational metadata. There are no application event-anchor or Graphiti
entity/episodic nodes in the redesigned graph; legacy event handles live in the
catalog. Legacy internal `episodes`/`chunk_episodes` keys map one ready document
handle to its final `chunk_ids` and back; they are compatibility selectors, not
Graphiti episodes or per-chunk graph extraction. Legacy synthetic reference-time
fields are operational context and never publication/incident evidence.

Broad subjects do not establish incident identity. Elaborating/updating/correcting
sources point to their targets. Subject/incident/contradiction links have symmetric
meaning and inspection considers either endpoint. Uncertain links are not definite
facts. Chronological ordering alone never establishes updates/corrections or
contradictions, and later observations can differ without either being wrong.

Dates belong to scoped incident/observation/state mentions and may differ within
one source. Publication/update metadata describes source availability, independently
of incident/observation/validity dates. Sidecars do not affect article lines;
invalid operator metadata fails enabled startup, while uncertain prose stays unknown.
Support uses exact original half-open character spans and Python-computed lines.
Structural provenance does not prove the model's semantic judgment. Each mention
has a primary `evidence_id` plus up to eight additional `evidence_ids` for separate
headers/date text. Catalog `evidence` retains the primary anchor and `evidences`
retains all exact validated spans. Legacy search/ranking uses every
`support_chunk_ids` entry, not only the first chunk.

`known_by` filters publication availability: offset instants are inclusive;
date-only cutoffs include the local day. Unknown publication periods and current
revisions updated after the cutoff are excluded when earlier wording is unavailable.
Filter both endpoints, support and derived descriptions before expansion/ranking.
Raw `read_document` and ordinary chunk search do not apply `known_by`; callers
must maintain the cutoff and admissible source revisions.

Retained event search/timeline preserve incident windows `[event_start,event_end)`,
explicit `valid_at` state applicability and independent publication cutoffs.
Proposals do not establish completed states. Missing validity ends do not prove
continued truth. Latest observation order is distinct from publication order.
Legacy incident matching sends scoped metadata/support once rather than duplicating
nested date evidence, comparing at most 20 representative incidents per mention.
An oversized incident comparison (`context_budget`) remains uncertain/unresolved
with a warning and count; it does not abort the graph build. The catalog retains
at most 20 uncertain links. Extraction itself caps mentions/topics/entity labels
at 20 each per document and relations at six per candidate pair, so even complete
input does not mean exhaustive extraction.

### Retrieval bounds and lifecycle

`document_retrieval.py` scores lexical document cards, adds Qdrant BM25 seeds
(up to eight chunks) without query embeddings, and expands saved relationships
one hop from up to eight seed documents. It examines at most 64 expansion edges
and adds at most 32 documents. Search and relationship pages accept limits 1–8
and have a 16,000-character serialized metadata budget, so pages may be shorter.
Offsets count returned results; follow `next_offset` with the same query/filter.
Source support excerpts/metadata may be explicitly shortened; original document
reads retain exact source text, at most 12,000 characters per page. Metadata
shortening is independent of the prohibition on truncating extraction input.

Legacy timelines keep eight passages, 16,000 passage characters and 8,000 metadata
characters per response, with stable cursors for the same generation/filter/order.
Entry `event_time`, `observation_time` and `published_time` omit nested evidence
quotes while retaining values, bounds, precision, timezone and origin. This keeps
full-document support quotes from exhausting metadata space and evicting entries.
Exact character `support_offsets` plus `document_id`/`document_revision` locate
original support through `read_document`. Returned `support_chunk_ids` is capped
at eight, with `support_chunk_ids_total` and `support_chunk_ids_truncated`; the
catalog's full support list still drives retrieval/ranking.
Pagination cannot recover document pairs never compared. No query-time extraction,
matching, reranking or graph writes occur. `search_articles` keeps dense/BM25 RRF
with optional document filters on both branches; the graph never replaces it.

The CLI registers the five additional document/temporal tools only in enabled
modes. Their schemas/calls share context estimates, eight-model/ten-tool limits,
session history, rollback and API fallback. Optional unavailable mode publishes
verified current Qdrant with explicit graph unavailability; unfiltered leads cannot
establish historical answers. Required failures preserve the working generation
and fail startup. Explicit unprocessed sources are disclosed coverage rather than
an unfinished graph. Graphiti calls use separate deadlines and are outside the
Agents SDK's automatic payload instrumentation; JSONL stays status/count/timing only.

Graph/catalog schema 2 invalidates old entity/episode generations. Build a new
owned graph and publish only after health/ownership/support/catalog verification.
Old Qdrant payloads missing `document_id`/`document_revision` rebuild once via staged
publication, including mode off. Later graph-only changes can reuse compatible
Qdrant and extraction cache. Retain the prior coherent manifest/artifacts and
never mutate or delete the active old generation during migration. Embedded
Qdrant still permits one owner per state directory.

### Operations, inspection and validation

See [setup/recovery](temporal_retrieval.md), the
[readiness command](../README.md#visualize-the-published-graph), and
[validation commands](temporal_retrieval.md#validation-and-model-evaluation).
Browser returns document links with source support and certainty:

```cypher
MATCH (d:AppDocument)-[r]->(other:AppDocument)
WHERE type(r) IN ['APP_RELATED_SUBJECT', 'APP_SAME_INCIDENT', 'APP_ELABORATES',
                 'APP_UPDATES', 'APP_CORRECTS', 'APP_CONTRADICTS']
RETURN d, r, other LIMIT 50
```

```cypher
MATCH (d:AppDocument)-[r]->(other:AppDocument)
WHERE type(r) IN ['APP_RELATED_SUBJECT', 'APP_SAME_INCIDENT', 'APP_ELABORATES',
                 'APP_UPDATES', 'APP_CORRECTS', 'APP_CONTRADICTS']
RETURN d.source, type(r), other.source, r.certainty, r.evidence LIMIT 50
```

These are read-only schema examples, not live tests performed for this documentation
change. Select the active manifest's ready graph. Browser is not a timeline and
raw queries do not apply historical filters. No older graph is a substitute for
current unavailable evidence. Earlier [compatibility reports](temporal_compatibility.md)
predate the redesign; reviewed model-quality/final-answer gates in the
[plan](temporal_retrieval_implementation_plan.md) remain outstanding. Deterministic
fixtures do not establish live model quality, service behavior or Cloud delivery.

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

Complete the temporal acceptance matrix, reviewed model-quality targets,
final-answer audits and operational measurements in the
[implementation plan](temporal_retrieval_implementation_plan.md). The existing
experimental path is distinct from these outstanding release gates.

### Test Qdrant as a container

Run a standalone Qdrant container with persistent storage and introduce a
configurable server URL alongside embedded mode. Rebuild or migrate dense/BM25
collections and compare retrieval, persistence, concurrency and latency against
the embedded baseline. This is future work: the current store always opens a
local Qdrant directory, including when temporal mode is enabled.


Relationship evidence IDs are explicit zero-based selectors, separate from source
character offsets. An invalid selector triggers one relationship-pair retry; the
pair is added only after all its spans validate. Repeated invalid selectors fail
with `error_code: invalid_evidence_id`; journal `model_diagnostics` identifies the
document pair, selected ID, available span count and attempt, without source text.
Keep the existing state and rerun ingestion after correcting the model/application;
no index or graph-volume deletion is needed.


Document metadata extraction also supplies explicit bounded evidence IDs and
retries invalid publication, mention or additional support selectors once.
All selectors, including cached extraction, validate before document metadata or
mentions are applied or cached. Persistent failures identify `metadata_provenance`
and include `document_id`, `evidence_field`, selected ID, span count and attempt
in safe journal diagnostics. IDs must never be interpreted as character offsets.

The LLM evidence list contains only explicit selector IDs and quotes. Source
character offsets remain application-owned and are never presented as candidate
selector values.


Local structured extraction includes the JSON schema explicitly in the system
prompt as well as the API response format, because native schema hints alone may
not reliably guide every local server. Incident identity decisions reserve at
most 4,096 output tokens; document extraction retains the configured graph budget.
The HTTP boundary respects this per-call cap. Truncated output remains rejected.
