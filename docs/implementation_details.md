# Local Agentic RAG: implementation details

This document describes the current terminal application in [agent_with_tools/](../agent_with_tools/), based on its source code and dependency lockfile. It separates implemented behavior from the planned work in the final section. For installation, commands, and environment settings, see the [README](../README.md).

The application lets a local language model gather evidence from local articles and, optionally, the web before answering. The OpenAI Agents SDK controls the model/tool loop; Qdrant supplies semantic and keyword retrieval, while Exa MCP supplies external web search and page fetching. Ingestion runs automatically at startup, while the model decides which searches and reads to perform during conversation. The agent is named `local assistant`, and its SDK workflow is named `AI assistant workflow`. Optional Langfuse Cloud tracing visualizes runs; concise JSONL files retain local summaries.

Experimental temporal mode additionally uses Graphiti/FalkorDB to connect source
documents through application-owned incident memberships. It is implemented behind
`RAG_TEMPORAL_MODE=off` by default; complete acceptance and reviewed model-quality
gates remain outstanding. The [README walkthrough](../README.md#experimental-temporal-retrieval)
explains running, testing and visualizing it; the
[operations guide](temporal_retrieval.md) covers configuration and recovery.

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
| Graphiti (`graphiti-core[falkordb]`) | 0.31.2, optional `temporal` extra | Extracts entities/relationships from final indexed windows using explicitly configured local clients; graph results are discovery leads. |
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

There are **five implemented local function tools**: one startup administration
tool, two always-available conversational tools, and two conversational tools
registered only when temporal mode is enabled. With temporal mode off, the model
still receives only the original two local tools.

| Tool | Who invokes it? | Purpose and bounds |
| --- | --- | --- |
| `ingest_articles` | Startup code | Stages and verifies Qdrant, optionally extracts/prepares the graph and catalog, then publishes or reuses a coherent snapshot. Invoked directly under application control; enabled extraction internally calls the local model. Never registered as a conversational tool. |
| `search_articles(query, limit=4)` | The agent | Runs semantic and BM25 searches, then combines their rankings with Qdrant RRF. The requested result limit is 1–8; fewer chunks may exist. Queries must be nonempty and at most 4,000 characters. |
| `read_article_chunk(chunk_id, neighbors=1)` | The agent | Fetches a previously discovered chunk and nearby chunks from the same source. `neighbors` accepts 0–2 on each side, returning at most five chunks. It uses chunk IDs rather than arbitrary filesystem paths. |
| `search_temporal_documents(query, ...)` | The agent, enabled temporal mode | Uses returned chunk/event handles, accepted memberships and graph discovery to retrieve original Qdrant evidence. Supports incident-time windows, `valid_at`, `known_by`, relevance/latest views, and limits 1–8. |
| `get_event_timeline(event_id, ...)` | The agent, enabled temporal mode | Returns supported developments for a generation-scoped event, ordered by observation/event time or publication, with date filters, up to eight passages and a stable continuation cursor. |

All five are defined with `@function_tool` in [tools.py](../agent_with_tools/tools.py).
They use [KnowledgeStore](../agent_with_tools/store.py) as the SDK run context;
temporal tools additionally delegate to `TemporalRetrieval`. Conversational
results are serialized as JSON. Enabled-but-unavailable optional mode still
registers the temporal tools, whose results disclose unavailability.

The supplied [mcp.exa.json](../mcp.exa.json) adds **one external MCP server** with
**two allowlisted tools**: four total conversational tools with temporal off,
or six with temporal enabled.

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
- **Optional MCP connections:** `--mcp-config` attaches allowlisted external tools, including Exa web search/fetch through the supplied configuration. Without MCP, the agent has two local tools with temporal off or four with temporal enabled. No unrestricted filesystem or graph-administration tool is supplied.

## High-level architecture

```mermaid
flowchart TD
    start["Program start: ingest or reuse articles"] --> question["User question"]
    question --> agent["Agent: local LLM chooses the next action"]
    agent -->|"Ready to respond"| answer["Answer"]
    answer -->|"Next turn"| question

    subgraph tools["Tools available to the agent"]
        search["search_articles: semantic + BM25 search"]
        read["read_article_chunk: read surrounding context"]
        temporal["Optional temporal search / event timeline"]
        web["Optional Exa MCP: web_search_exa / web_fetch_exa"]
    end

    agent -->|"Search as needed"| search
    search -->|"Return chunks"| agent
    agent -->|"Read as needed"| read
    read -->|"Return context"| agent
    agent -->|"Developments / historical questions"| temporal
    temporal -->|"Accepted event links"| falkordb["Optional FalkorDB generation"]
    falkordb -->|"Source episode mappings"| temporal
    temporal -->|"Hydrate original passages"| qdrant["Active embedded Qdrant snapshot"]
    qdrant -->|"Citable source text"| temporal
    temporal -->|"Bounded evidence, dates and warnings"| agent
    agent -->|"Search or fetch web sources"| web
    web -->|"Return web content and URLs"| agent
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
and verification as well. Episode provenance uses the final Qdrant windows after
adaptive splitting. An unchanged Qdrant collection can be reused for a graph-only
change, but the graph is never attached after publishing a different corpus.

### 2. Prepare conversation state and tools

After indexing, optional MCP connections are established and the SQLite session
is created. The agent, named `local assistant`, receives the two ordinary local
tools, the two temporal tools when enabled, `ModelCaller`, and configured MCP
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
| `.rag/generations/<id>/sources.json` | Checksummed immutable source text, revisions, final chunks, episode maps, event memberships and temporal metadata. |
| `.rag/generations/<id>/journal.json` | Build ownership, readiness/failure status and bounded failure classification. |
| `.rag/previous-index.json` | Retained coherent prior manifest for recovery after enabled publication. |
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

The experimental, default-off implementation retains embedded Qdrant and the
existing bilingual BM25 pipeline, adding Graphiti with FalkorDB. The same local
chat model performs structured extraction. Application-owned event anchors remain
separate from Graphiti entities, and graph provenance resolves to final indexed
passages. See the [operations guide](temporal_retrieval.md) and
[measured compatibility record](temporal_compatibility.md). Full acceptance and
reviewed model quality remain outstanding.

The [detailed implementation plan](temporal_retrieval_implementation_plan.md)
specifies event identity, publication and event dates, historical visibility,
source mappings, coherent snapshot publication, optional-service failure behavior,
bounded retrieval tools, implementation stages, and acceptance criteria. Coding
agents should follow its compatibility gate and staged validation before enabling
the feature. FalkorDB GraphRAG SDK and migration of bilingual retrieval to
FalkorDB are outside the selected scope.

`documents.py` validates sidecars and immutable catalogs. `temporal_models.py`
defines source/time contracts. `temporal.py` alone imports Graphiti lazily and
injects explicit local LLM/embedding clients and a rejecting reranker.
`temporal_ingestion.py` prepares an owned generation and verifies final episode
coverage before `KnowledgeStore.publish_snapshot()` atomically replaces the
manifest. Enabled builds retain the previous coherent manifest. Graph-only input
changes reuse Qdrant IDs; source, sidecar, implementation/schema, model revision,
dimension, and time-policy identities invalidate graph reuse. `temporal_retrieval.py`
filters source visibility before expansion/ranking, hydrates Qdrant evidence and
returns bounded entries/cursors. Current graph fact wording is discovery-only.
Temporal graph/model operations have separate deadlines. Graphiti internal calls
are not automatically covered by the existing Agents instrumentation; the adapter
does not add payload spans or upstream analytics. JSONL records status/counts/time.

The conversational tools additionally include `search_temporal_documents` and
`get_event_timeline` only in enabled modes. Their schemas participate in the same
context estimator and their executions share the existing ten-tool/eight-model
limits, session history, rollback and API fallback. Optional unavailable mode
publishes a current Qdrant-only generation with a clean catalog; temporal calls
label ordinary fallback leads as unfiltered. Required failures preserve the
published pair and fail startup. No conversation-time graph writes occur.

### Temporal contracts and the latest validation changes

Sidecars named `<article>.meta.json` supply optional publication/update dates,
timezone, title, URL, document kind and event hints. They are excluded from source
line numbering. Malformed operator input fails enabled startup before publication;
uncertain prose dates stay unknown. Extraction selects precomputed span IDs and
matching references validated mention IDs. Python verifies the exact original
characters and offsets, including final adaptively split windows.

`event_start`/`event_end` select a half-open incident-time window. `valid_at`
requires explicitly grounded state applicability; proposals do not establish
completed states. `known_by` restricts evidence to definitely available source
revisions. Date-only cutoffs include that local day; unknown publication dates
and revisions updated after the cutoff are excluded. Incident/observation dates
remain separate from publication dates, so a retrospective is not a new incident.
Current Graphiti fact wording is withheld as a historical assertion; `facts` is
currently empty and original passages remain the evidence.

The recent Ruff/ty fixes make opened/initialized state explicit: adapter graph
access requires `open()`, store retrieval uses `active_manifest()`, date bounds
are narrowed before comparisons, and test callbacks bind their loop-local state.
The OpenAI SDK test uses its matching HTTP client. The English lexical path also
checks for an initialized stemmer. Cross-provider failure boundaries preserve
credential-safe reporting with narrowly documented `BLE001` exemptions. These
implementation changes invalidate graph fingerprints; enabled startup may rebuild
the graph while reusing the unchanged Qdrant collection.

Model-response validation rejects missing choices, non-completed responses and
empty output before JSON/schema handling. Errors retain only allowlisted finish
reasons, token counts and content length in `model_diagnostics`; raw responses
and arbitrary provider strings are withheld. Required-mode errors identify the
build stage and generation journal. A `length` finish reason gets a specific
output-budget recommendation instead of a generic service error. Regression
tests verify truncation rejection, redaction and preservation of the active
snapshot. Baseline CLI fixtures explicitly disable real temporal/tracing services
so operator `.env` settings do not turn deterministic tests into live requests.

### Run and verify readiness

Use existing local model settings and UTF-8 articles. The chat endpoint must
support structured Chat Completions output as well as conversational tool calls.
With Docker running (and WSL integration enabled when applicable):

```bash
uv sync --locked --extra temporal
docker compose -f compose.temporal.yaml up -d
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools --ingest-only
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools --verbose
```

`required` makes a failed extraction visible instead of proceeding without a
graph. `optional` permits ordinary Qdrant retrieval with temporal unavailability
disclosed. A ready generation has `temporal.status="ready"` and a nonempty
`temporal.graph_name` in the manifest. The [README readiness command](../README.md#visualize-the-published-graph)
reads it using the configured state directory without acquiring a second Qdrant
lock. A model build failure leaves the prior required-mode manifest intact.
See [configuration and recovery](temporal_retrieval.md) for custom ports, mode
changes, backup and explicit ownership-checked orphan cleanup.

### Test each layer separately

Install the temporal extra before type checking; Ruff and ty are separate
development tools. Static checks and the deterministic suite need no real graph
or model, although the existing loopback fixtures need socket access and BM25
may download resources on first use.

```bash
ruff check agent_with_tools evaluations/temporal tests/test_temporal*.py
ty check agent_with_tools evaluations/temporal tests/test_temporal*.py
RAG_TEMPORAL_MODE=off uv run --extra temporal python -m unittest discover -s tests -v
```

The opt-in database check requires the Compose service and uses unique owned
graphs with no extraction/embedding requests. The model runners additionally
require the configured chat/embedding endpoints:

```bash
RAG_RUN_FALKORDB_TESTS=1 FALKORDB_PORT=6379 uv run --extra temporal python -m unittest tests.test_temporal_integration -v
uv run --extra temporal python -m evaluations.temporal.smoke --documents 4 --output /tmp/temporal-smoke.json
uv run --extra temporal python -m evaluations.temporal.evaluate --output /tmp/temporal-evaluation.json
```

Both model runners use temporary article/state directories and separate graph
names, retaining graphs for inspection. Check report `status` before interpreting
metrics. A successful smoke can report document recall, forbidden-future sources,
and extraction counts; failed preparation does not produce held-out retrieval
scores. The frozen evaluation has 24 synthetic documents and 36 questions, with
human label review and final-answer audits still outstanding. Latest validation:
full Ruff and ty checks pass; the default suite ran 67 tests with 66 passing and
one explicit database skip. An earlier opt-in real-database suite also passed.
The [compatibility record](temporal_compatibility.md) retains the measured model
failures, including low recall and rejected event matching. These quality gates
remain incomplete despite passing deterministic/static checks.

### Visualize links and inspect provenance

Compose exposes Browser at `http://127.0.0.1:3000` and Redis at
`127.0.0.1:6379`. It uses the pinned image's supported `REDIS_ARGS` setting and
AOF volume mounted at `/var/lib/falkordb/data`; the CLI never launches Docker.
Open Browser and select the exact ready graph named in the active manifest.
Returning nodes and relationships allows inspection on its graph canvas:

```cypher
MATCH (d:AppDocument)-[r:APP_DESCRIBES]->(e:AppEvent)
RETURN d, r, e LIMIT 50
```

```cypher
MATCH (d:AppDocument)-[r:APP_HAS_EPISODE]->(p:Episodic)
RETURN d, r, p LIMIT 50
```

For a table of membership support, project scalar properties instead:

```cypher
MATCH (d:AppDocument)-[r:APP_DESCRIBES]->(e:AppEvent)
RETURN d.source, e.id, r.certainty, r.support LIMIT 50
```

`AppDocument` nodes identify source revisions, `AppEvent` nodes identify accepted
incident anchors, and `Episodic` nodes identify Graphiti source windows. Inspect
`APP_DESCRIBES.support` for original spans and `APP_HAS_EPISODE.chunk_id` for the
Qdrant citation handle. Graphiti `Entity` nodes are separate from these application
anchors; an entity merge does not authorize document expansion. See the
[Browser UI guide](https://docs.falkordb.com/browser/ui) for its canvas and property
panels. This graph view is not a chronological timeline. Publication/observation
metadata lives in the source catalog/tool results, and a raw Browser query does
not apply application `known_by` filtering. Use the temporal conversational tools
for filtered historical evidence.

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
