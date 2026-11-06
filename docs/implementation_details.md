# Local Agentic RAG: implementation details

This document describes the current terminal application in [agent_with_tools/](../agent_with_tools/), based on its source code and dependency lockfile. It separates implemented behavior from the planned work in the final section. For installation, commands, and environment settings, see the [README](../README.md).

The application lets a local language model gather evidence from local articles and, optionally, the web before answering. The OpenAI Agents SDK controls the model/tool loop; Qdrant supplies semantic and keyword retrieval, while Exa MCP supplies external web search and page fetching. Ingestion runs automatically at startup, while the model decides which searches and reads to perform during conversation. The agent is named `local assistant`, and its SDK workflow is named `AI assistant workflow`. Optional Langfuse Cloud tracing visualizes runs; concise JSONL files retain local summaries.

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

There are **three implemented local function tools**. Of these, **two are exposed to the conversational model**. The third is invoked by application startup without an LLM decision.

| Tool | Who invokes it? | Purpose and bounds |
| --- | --- | --- |
| `ingest_articles` | Startup code | Discovers articles, chunks text, generates dense/BM25 vectors, and publishes or reuses the Qdrant snapshot. It runs before chat and is not included in the model's conversational tool list. |
| `search_articles(query, limit=4)` | The agent | Runs semantic and BM25 searches, then combines their rankings with Qdrant RRF. The requested result limit is 1–8; fewer chunks may exist. Queries must be nonempty and at most 4,000 characters. |
| `read_article_chunk(chunk_id, neighbors=1)` | The agent | Fetches a previously discovered chunk and nearby chunks from the same source. `neighbors` accepts 0–2 on each side, returning at most five chunks. It uses chunk IDs rather than arbitrary filesystem paths. |

All three are defined with `@function_tool` in [tools.py](../agent_with_tools/tools.py). Their implementation delegates to [KnowledgeStore](../agent_with_tools/store.py), supplied as the SDK's local run context. Search/read results are serialized as JSON for the model.

The supplied [mcp.exa.json](../mcp.exa.json) adds **one external MCP server** with **two allowlisted tools**, giving the conversational model four tools when Exa is enabled:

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
- **Optional MCP connections:** `--mcp-config` attaches allowlisted external tools, including Exa web search/fetch through the supplied configuration. With no configuration, the agent has only its two local conversational tools. No unrestricted filesystem tool is supplied.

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
        web["Optional Exa MCP: web_search_exa / web_fetch_exa"]
    end

    agent -->|"Search as needed"| search
    search -->|"Return chunks"| agent
    agent -->|"Read as needed"| read
    read -->|"Return context"| agent
    agent -->|"Search or fetch web sources"| web
    web -->|"Return web content and URLs"| agent
```

The program prepares the article index at startup, then accepts a user question. The agent can call the available local and web tools repeatedly and refine its searches based on their results before producing an answer, within the configured execution limits. The next question starts another turn with conversation history retained.

Ingestion is startup work, not a tool the model chooses during chat. Exa is optional; omitting `--mcp-config` leaves the two local conversational tools available.

## Execution and data flow

### 1. Start and prepare the index

[cli.py](../agent_with_tools/cli.py) loads settings, configures logging, initializes optional observability, creates `KnowledgeStore`, and invokes the decorated ingestion tool through its SDK invocation interface. This invocation is deterministic application control: the model does not decide whether indexing happens. It does not imply that model outputs are deterministic.

The ingestor reads the corpus and checks its fingerprint against the manifest and stored point count. An unchanged corpus skips re-embedding. Otherwise it builds a new complete snapshot. Default chunks are 1,000 characters with 200 characters of overlap, and embedding batches contain 16 initial chunks. These are character/batch settings, not token guarantees.

Embedding requests remove `encoding_format` through `extra_body={"encoding_format": omit}` after the OpenAI SDK applies its default. This avoids LiteLLM/Ollama rejecting either explicit `float` or the SDK-injected `base64`. Explicit embedding-input size errors trigger smaller overlapping chunks with preserved source locations. Other failures abort startup. The old published snapshot survives a failed rebuild; an incomplete new snapshot is not selected for chat. After successful indexing and count verification, an atomic manifest-file replacement publishes the new collection. This is publication coordination in application code, not a shared database transaction.

### 2. Prepare conversation state and tools

After indexing, optional MCP connections are established and the SQLite session is created. The agent, named `local assistant`, receives the two conversational function tools, `ModelCaller`, and any configured MCP tools. The terminal welcome uses the same agent name. It tries Responses first and remembers a Chat Completions fallback for the rest of the process. Only missing/unsupported Responses endpoints trigger fallback; authentication, network, rate-limit, model-not-found, and unrelated request errors remain visible. Both APIs receive full SQLite-backed history, so fallback retries the model call without restarting the turn or repeating completed tools. `--ingest-only` exits before this chat setup.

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
| `.rag/conversations.sqlite3` | Agents SDK conversation history, separate from the Qdrant database. |
| `.rag/models/` | Cached FastEmbed BM25 resources. |
| `.rag/logs/conversation-<safe-session-id>-<id-hash>.jsonl` | Concise lifecycle, token usage, tool/retrieval counts, timing, errors, and Langfuse trace IDs for one conversation ID. |

`RAG_STATE_DIR` changes the state directory. Embedded Qdrant allows only one process to open a particular database directory at a time. Reusing the selected conversation ID appends to the same log file across restarts, even if a changed corpus creates a different effective SQLite session. `/reset` clears current conversation history but retains its log.

Python logging writes concise JSONL events with levels, structured counts, timestamps, and bounded errors/traceback tails. Question and answer events retain character counts rather than their text. Tool selections retain names rather than arguments. Retrieval events retain returned/new counts rather than passage bodies. External tool result bodies are omitted. Per-response token usage and turn durations remain available. Verbose console diagnostics can still show full arguments and deduplicated passages; their presentation is independent of the file formatter.

### Langfuse tracing and observation structure

[observability.py](../agent_with_tools/observability.py) initializes Langfuse only after settings have loaded `.env`. `LANGFUSE_ENABLED=auto` activates tracing when both project keys are present; neither key disables it, while partial credentials fail configuration. `true` requires both keys and `false` disables tracing regardless of credentials. `LANGFUSE_BASE_URL` selects the Cloud region or a self-hosted deployment. No Langfuse server or Docker stack runs in this repository.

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


## Improvement plans

The following items are future work and are not part of the current implementation.

### 1. Test Qdrant as a container

Run a standalone Qdrant container with persistent storage and introduce a configurable server URL alongside embedded mode. Rebuild or migrate the dense/BM25 collection into the server and compare retrieval results with the embedded baseline. Keep the same direct agent-tool interfaces so the experiment isolates database deployment changes.

Check collection/chunk counts, hybrid ranking, startup/index publication, persistence after restart, concurrent access, and latency. Evaluate the HTTP API and dashboard for easier database inspection. This requires implementing and testing a server-backed client path; the current store always opens a local directory.

### 2. Explore a graph database and Graph RAG

Study and prototype a knowledge graph alongside the current agentic RAG. The proposed graph would represent entities mentioned in the articles and their relationships, with links back to the source chunks. Explore whether following those relationships helps answer questions that require connecting evidence across multiple articles. Keep the existing Qdrant semantic + BM25 retrieval as the baseline and a complementary retrieval path.

Before implementation, investigate entity and relationship extraction, resolving different names for the same entity, graph schema design, and suitable graph databases. Decide how the agent would select graph lookup or traversal tools and combine their results with article search. Database choice, extraction approach, and integration design remain open until this research is complete.

For an initial prototype, preserve source filenames, line ranges, and chunk references for each extracted relationship so answers can cite the original evidence. Plan for changed or deleted articles, conflicting relationships, extraction errors, and bounded traversal. Compare the prototype with the current retrieval baseline on a small set of relationship-focused questions, assessing answer quality, citation support, ingestion cost, latency, and maintenance complexity before expanding the implementation.

### Lexical index identity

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
