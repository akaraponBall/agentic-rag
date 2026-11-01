# Local Agentic RAG: implementation details

This document describes the current terminal application in [local_rag/](../local_rag/), based on its source code and dependency lockfile. It separates implemented behavior from the planned work in the final section. For installation, commands, and environment settings, see the [README](../README.md).

The application lets a local language model gather evidence from local articles before answering. The OpenAI Agents SDK controls the model/tool loop; Qdrant supplies semantic and keyword retrieval. Ingestion runs automatically at startup, while the model decides which searches and reads to perform during conversation.

## Technology stack

Versions below are the resolved versions in [uv.lock](../uv.lock), rather than a claim about the latest available releases.

### Application runtime

| Technology | Version or configuration | Purpose |
| --- | --- | --- |
| Python | Project requires 3.12+ | Runs the terminal interface, ingestion, retrieval, agent orchestration, and logging. |
| uv | Development/package-management tool | Installs dependencies, runs the app, and reproduces the environment with `uv sync --locked`. |
| OpenAI Agents SDK (`openai-agents`) | 0.24.0 | Supplies `Agent`, `Runner`, `@function_tool`, lifecycle hooks, run context, and `SQLiteSession`. It executes the bounded model/tool loop. |
| OpenAI Python SDK (`openai`) | 3.42.0 | Supplies `AsyncOpenAI` clients for the local Chat Completions and embeddings endpoints. The SDK name does not require using a hosted OpenAI model. |
| Local chat model | Default deployment name: `gemma4` | Interprets questions and history, selects tools, refines searches, and writes answers. Connected through `OpenAIChatCompletionsModel`; the serving engine is configured outside this application. |
| Local embedding model | Default deployment name: `embeddinggemma` | Converts article chunks and search queries into dense vectors. Query and document vectors must use the same configured model. |
| Qdrant Python client (`qdrant-client`) | 1.20.0; embedded persistent mode | Stores dense/sparse vectors and source payloads locally; runs searches, RRF fusion, chunk reads, and counts. No Qdrant container or HTTP service runs by default. |
| FastEmbed (`fastembed`) | 0.9.1; `Qdrant/bm25` | Encodes article/query text into BM25 sparse vectors. Qdrant's IDF modifier supplies inverse document frequency. First use may download small language resources. |
| SQLite | Python/SDK-managed local persistence | `SQLiteSession` stores conversation messages. Embedded Qdrant also uses its own SQLite persistence internally; these are separate databases. |
| MCP Python SDK (`mcp`) and Agents SDK MCP adapters | 2.3.0 | Support optional future tool servers over stdio or Streamable HTTP. Local article tools use direct functions, and no MCP server connects unless configured. |
| python-dotenv | 1.2.2 | Loads `.env` settings while preserving values already exported in the environment. |
| Python `asyncio` | Standard library | Coordinates asynchronous model requests, terminal input, timeouts, and cancellation. Some synchronous BM25 work is moved to a worker thread. |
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

All three are defined with `@function_tool` in [tools.py](../local_rag/tools.py). Their implementation delegates to [KnowledgeStore](../local_rag/store.py), supplied as the SDK's local run context. Search/read results are serialized as JSON for the model.

Chunking, embedding, BM25 encoding, and rank fusion are internal operations, not additional model-selectable tools. This keeps the model focused on finding evidence rather than coordinating low-level indexing steps.

The application also provides these supporting capabilities:

- **Conversation memory:** `SQLiteSession` loads and saves history across turns and restarts. The effective session key combines the selected conversation ID with the corpus fingerprint.
- **Adaptive evidence gathering:** the model can rephrase/decompose searches and read surrounding passages after inspecting a result. It can also answer, ask for clarification, or acknowledge missing evidence.
- **Bounded execution:** defaults allow eight model invocations, ten tool executions, and a 180-second deadline per terminal turn. A model invocation is not the same as a tool call.
- **Inspectability:** terminal output shows selected tools, arguments, retrieved chunks, context estimates, and reported token usage. The log records model inputs/outputs and operational events.
- **Optional MCP extensions:** `--mcp-config` can attach allowlisted external tools. With no configuration, the agent has only its two local conversational tools. Web search and unrestricted filesystem tools are not currently implemented.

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
    end

    agent -->|"Search as needed"| search
    search -->|"Return chunks"| agent
    agent -->|"Read as needed"| read
    read -->|"Return context"| agent
```

The program prepares the article index at startup, then accepts a user question. The agent can call either tool repeatedly, use both tools, and refine its searches based on their results before producing an answer, within the configured execution limits. The next question starts another turn with conversation history retained.

Ingestion is startup work, not a tool the model chooses during chat. Future MCP capabilities can be added alongside the two tools shown here.

## Execution and data flow

### 1. Start and prepare the index

[cli.py](../local_rag/cli.py) loads settings, configures logging, creates `KnowledgeStore`, and invokes the decorated ingestion tool through its SDK invocation interface. This invocation is deterministic application control: the model does not decide whether indexing happens. It does not imply that model outputs are deterministic.

The ingestor reads the corpus and checks its fingerprint against the manifest and stored point count. An unchanged corpus skips re-embedding. Otherwise it builds a new complete snapshot. Default chunks are 1,000 characters with 200 characters of overlap, and embedding batches contain 16 initial chunks. These are character/batch settings, not token guarantees.

Explicit embedding-input size errors trigger smaller overlapping chunks with preserved source locations. Other failures abort startup. The old published snapshot survives a failed rebuild; an incomplete new snapshot is not selected for chat. After successful indexing and count verification, an atomic manifest-file replacement publishes the new collection. This is publication coordination in application code, not a shared database transaction.

### 2. Prepare conversation state and tools

After indexing, optional MCP connections are established and the SQLite session is created. The agent receives the two conversational function tools, the local chat model adapter, and any configured MCP tools. `--ingest-only` exits before this chat setup.

The SDK receives `KnowledgeStore` through `context=store`; this local Python object lets direct tools access retrieval services without exposing the object itself as model input. SQLite history supplies earlier messages and tool results. User preferences in history can help interpret follow-ups, but the prompt requests fresh retrieval for article facts.

### 3. Gather evidence and answer

For a normal article question, the model selects `search_articles`. The service embeds the query with the local embedding model and encodes it with BM25. Qdrant searches both named vector fields, fuses rankings with RRF, and returns chunk payloads. There is no additional cross-encoder reranker in this iteration.

The model sees the actual returned text, filenames, line ranges, and chunk IDs. It can search differently, inspect neighboring chunks, or write an answer. For example, a question asking for a definition and an implementation tradeoff may require separate searches; there is no hardcoded plan forcing one retrieval pass.

The prompt requests citations and explicit uncertainty when evidence is weak. There is no deterministic semantic validator proving that every claim is supported; source-grounding quality and citation formatting must be assessed during testing.

### 4. Save, inspect, and recover

Successful turns remain in SQLite history and are displayed in the terminal. A failed or interrupted turn restores history to its pre-turn state and records the error. This restores conversation messages, not arbitrary side effects of future external tools.

The default state layout is:

| Location | Contents |
| --- | --- |
| `articles/` | Source documents; ingestion does not rewrite them. |
| `.rag/qdrant/` | Embedded Qdrant collection persistence, including its internal SQLite storage. |
| `.rag/index.json` | Published snapshot identity, fingerprint, article/chunk counts, and indexing configuration. |
| `.rag/conversations.sqlite3` | Agents SDK conversation history, separate from the Qdrant database. |
| `.rag/models/` | Cached FastEmbed BM25 resources. |
| `.rag/logs/conversation-<safe-session-id>-<id-hash>.jsonl` | Combined ingestion, retrieval, model/tool, answer, and error records for one conversation ID. |

`RAG_STATE_DIR` changes the state directory. Embedded Qdrant allows only one process to open a particular database directory at a time. Reusing the selected conversation ID appends to the same log file across restarts, even if a changed corpus creates a different effective SQLite session. `/reset` clears current conversation history but retains its log.

Python logging adds levels, structured metadata, and exception tracebacks. Terminal diagnostics show new tool results in full. Before each model call, context size is estimated from serialized input bytes; after the call, provider-reported input/output tokens are shown when available. Cumulative processed tokens count repeated history again and are not the amount simultaneously occupying the model window. Configured API keys are redacted from application logs, and SDK tracing export to OpenAI is disabled.

## Improvement plans

The following work is planned and is **not part of the current implementation**.

### 1. Connect a web-search MCP server

Attach a selected web-search MCP service through the existing optional connector so the agent can gather information outside the local corpus. Define its authentication and tool allowlist, preserve result URLs/titles, and distinguish web evidence from local-article evidence in answers and logs. Specify when web search is appropriate, and apply request/time limits so it participates in the bounded agent loop.

Validate that the model can select the web tool, combine useful web and article evidence, cite each source correctly, and handle empty results or service failures. Connecting a server will add its allowlisted tools to the current two conversational tools; the final count depends on that server's interface.

### 2. Test Qdrant as a container

Run a standalone Qdrant container with persistent storage and introduce a configurable server URL alongside embedded mode. Rebuild or migrate the dense/BM25 collection into the server and compare retrieval results with the embedded baseline. Keep the same direct agent-tool interfaces so the experiment isolates database deployment changes.

Check collection/chunk counts, hybrid ranking, startup/index publication, persistence after restart, concurrent access, and latency. Evaluate the HTTP API and dashboard for easier database inspection. This requires implementing and testing a server-backed client path; the current store always opens a local directory.

### 3. Colorize terminal conversation labels and logs

Give `[Assistant]` and `[You]` distinct, consistent colors and make ingestion progress, tool actions, context/usage diagnostics, warnings, and errors easier to scan. The current labels are plain `Assistant>` and `You>`; this plan includes changing their presentation.

Keep color formatting in the terminal output layer. JSONL records should remain plain structured data, without ANSI escape sequences. Support terminals without color, respect `NO_COLOR`, and avoid color escapes in redirected output. Verify multiline answers, full chunk displays, error messages, and Ctrl+C behavior after the presentation changes.
