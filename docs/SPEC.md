# Agentic RAG specification

Agentic RAG is a terminal knowledge assistant for a local collection of
English and Thai articles and optional CSV datasets. The chat model chooses
which evidence to gather and writes the answer. The application owns ingestion,
storage, tool limits, and conversation history. It can also connect to Exa
for web evidence and Langfuse for turn traces.

See the [technology stack](TECH_STACK.md) for dependencies, the
[status and runbook](STATUS.md) for configuration and commands, and the
[roadmap](ROADMAP.md) for proposed work.

## Architecture

```mermaid
flowchart LR
    user["Terminal user"] <--> cli["CLI and Agents SDK"]
    cli <--> llm["DGX or OpenRouter chat model"]
    cli <--> history["SQLite conversation history"]
    cli --> articles["Article search and chunk reads"]
    sources["UTF-8 source articles"] --> ingest["Startup article ingestion"]
    ingest --> qdrant["Embedded Qdrant"]
    articles --> qdrant
    ingest --> embeddings["Configured embedding endpoint"]
    articles --> embeddings
    files["Source CSVs"] --> catalog["Embedded SQLite CSV catalog"]
    cli --> csv["CSV search, inspection, and query"]
    csv --> catalog
    cli --> exa["Optional Exa MCP"]
    cli --> traces["Optional Langfuse tracing"]
```

At startup the CLI loads settings, configures logging and tracing, opens
embedded Qdrant, and indexes articles through the SDK tool interface under
application control. It imports changed CSVs, then enables CSV tools if the
catalog has accessible datasets. `--ingest-only` exits after ingestion. For
chat, the CLI opens configured MCP connections and sets up the SDK agent
`local assistant` with the local tools, external tools, and conversation history.
Conversational tools use the SDK run context to access the article store and
the optional CSV catalog. Startup ingestion receives the article store directly.

## Source map

| Entry point | Responsibility |
| --- | --- |
| [`cli.py`](../agent_with_tools/cli.py), [`terminal.py`](../agent_with_tools/terminal.py) | The terminal channel: startup, input, local commands, the approval prompt, and shutdown. |
| [`harness/turn.py`](../agent_with_tools/harness/turn.py), [`harness/diagnostics.py`](../agent_with_tools/harness/diagnostics.py) | Agent construction, the turn loop, approvals, rollback, limits, and per-turn diagnostics. |
| [`harness/plugins.py`](../agent_with_tools/harness/plugins.py), [`harness/jobs.py`](../agent_with_tools/harness/jobs.py), [`harness/limits.py`](../agent_with_tools/harness/limits.py) | Plugin manifests and loading, background jobs, and tool-call limits. |
| [`harness/model.py`](../agent_with_tools/harness/model.py), [`harness/config.py`](../agent_with_tools/harness/config.py), [`harness/context.py`](../agent_with_tools/harness/context.py) | Model API compatibility, validated settings, and shared tool context. |
| [`harness/prompts.py`](../agent_with_tools/harness/prompts.py) | Base agent instructions, the rejection message, and job prompts. |
| [`harness/mcp_connections.py`](../agent_with_tools/harness/mcp_connections.py), [`harness/logging_config.py`](../agent_with_tools/harness/logging_config.py), [`harness/observability.py`](../agent_with_tools/harness/observability.py) | External tools, local diagnostics, and trace export. |
| [`plugins/articles/`](../agent_with_tools/plugins/articles/) | Article ingestion, stable document IDs, index metadata, English–Thai BM25, SDK retrieval tools, and their prompts. |
| [`plugins/csv/`](../agent_with_tools/plugins/csv/) | CSV parsing, versioned SQLite catalog, lexical discovery, enrichment, SQL compilation, SDK query tools, and their prompts. |
| [`plugins/notes/`](../agent_with_tools/plugins/notes/) | The `save_note` write tool. |

## Tool surface

| Tool | Caller | Purpose and bounds |
| --- | --- | --- |
| `ingest_articles` | Startup code | Build and verify a Qdrant snapshot or reuse an unchanged index. |
| `search_articles(query, limit=4, document_ids=None)` | Agent | Search dense and BM25 branches. Accepts a 1–4,000-character query, a result limit of 1–8, and up to 100 document IDs. |
| `read_article_chunk(chunk_id, neighbors=1)` | Agent | Read a known chunk and up to two neighbors on each side. |
| `search_csv(keywords, filename)` | Agent with accessible CSVs | Rank up to five authorized current dataset versions by metadata. JSON `null` leaves the filename filter unset. |
| `inspect_csv(version)` | Agent with accessible CSVs | Read a dataset version's headers, types, units, date ranges, and row count. |
| `query_csv(version, query)` | Agent with accessible CSVs | Compile selected columns, aggregates, and optional conditions to read-only SQL and return cited results. |
| `web_search_exa`, `web_fetch_exa` | Agent with Exa configured | Discover sources and read known URLs. |

## Article ingestion and retrieval

Startup loads nonempty source articles recursively from the configured
directory and requires at least one article. The ingestor splits UTF-8
text into overlapping character windows, preferring
paragraph, line, and word boundaries. Defaults are 1,000 characters with
200 characters of overlap and batches of 16 initial chunks. Chunks retain
their source path, character offsets, line range, stable document ID,
and document revision.

Embedding requests send original text. The SDK request uses
`extra_body={"encoding_format": omit}` to remove its default encoding field
for LiteLLM/Ollama compatibility. An explicit embedding input size error
splits the batch to isolate the failing chunk and then splits that chunk
into smaller overlapping pieces with preserved source ranges. Other embedding
errors surface at startup.

The application checks corpus and indexing fingerprints, the manifest, and
the stored point count before reusing a snapshot. A changed corpus or indexing
configuration builds a separate collection. After count verification, an
atomic replacement of `index.json` publishes it. A failed rebuild preserves the
working snapshot. Removed articles disappear from the next published snapshot.

### English–Thai BM25

The bilingual encoder normalizes lexical text to NFC, segments Thai spans
with PyThaiNLP `newmm`, and preserves Thai marks and ASCII identifiers.
English uses Snowball stemming and FastEmbed stopwords with negation retained.
Thai stopwords and long terms are retained. Both document and query term IDs
use a stable SHA-256-derived 32-bit mapping. Document weights use BM25 term
frequency normalization with `k=1.2`, `b=0.75`, and fixed `avg_len=256`. Query
terms have unit weights, and Qdrant applies inverse document frequency.

The fingerprint includes lexical mode, language, policy version, Unicode
version, FastEmbed and applicable PyThaiNLP versions, and the normalized custom
dictionary hash. The PyThaiNLP package version identifies its bundled dictionary.
A tokenizer change requires a rebuilt snapshot before search. Ranking-only
settings are independent. The `legacy` mode uses the previous FastEmbed encoder.

### Query behavior

Search applies document filters before ranking both branches. JSON `null`
searches the full corpus, and `[]` selects no documents. Invalid filters
surface as errors. Hybrid search asks each branch for up to 40 candidates
and uses Qdrant reciprocal rank fusion (RRF). Results contain full chunk text
with citation metadata in addition to rank scores. RRF scores express relative
rank, and answer confidence is uncalibrated. A chunk read uses the indexed
chunk identity and returns neighboring evidence in source order.

When query embedding times out or fails to connect, search falls back to local
BM25 and returns a degraded status, warning, and `bm25_score`. The HTTP timeout
defaults to 10 seconds with zero retries. The fallback uses a small positive
BM25 score cutoff to omit nonmatches. Authentication, malformed vectors, and
index errors surface to the caller. Ingestion still requires working embeddings.

## Structured CSV pilot

The CLI scans `RAG_CSV_DIR` recursively. The default is `structured_data/` beside
the article directory. It stores the catalog in the per-UID state directory
described in the [runbook](STATUS.md#local-state).

- **Parsing.** The importer reads each file into memory. It accepts UTF-8 and
  detects UTF-16/32 byte-order marks. Encoding and delimiter can be overridden.
  A column widens to text if any nonempty record disagrees with the inferred
  type. Identifier headers, zero-padded values, and ambiguous dates retain
  their spelling. Empty fields become SQL NULL. Generated column IDs map to
  header positions. A quoted multiline field counts as part of one data record.
- **Versioning and recovery.** UID, source root, and relative path identify a
  logical file. Its SHA-256 checksum determines the immutable version ID within
  that file. The original bytes, typed table, column metadata, enrichment job,
  and current version publish in one SQLite transaction. Interrupted imports
  roll back. Removed paths leave discovery, and authorized retained versions
  can be recovered with the [catalog commands](STATUS.md#inspect-and-recover-csv-data).
- **Access.** The operating system UID supplies the principal. Windows has
  no UID, so the account login name supplies it as `user-<login>`. Search,
  inspection, query execution, and original download require catalog access.
  Re-importing an existing path preserves revocation. These application checks
  assume a private state directory and a trusted local operator. Windows
  ignores the `0o700` directory mode, so keep the state directory private there.
- **Query execution.** A structured request resolves to one authorized version.
  The only required query field is `select`. For example, `["c2", "AVG(c4)"]`
  groups the average of `c4` by `c2`. The compiler accepts column IDs, `COUNT`,
  `SUM`, `AVG`, `MIN`, and `MAX`, plus one arithmetic operation between two
  aggregates. Aggregate outputs are named `m1`, `m2`, and so on. Optional
  `where` conditions combine with AND. Comparison values are bound as SQL
  parameters. Presence tests use `is null` or `is not null` and omit the value.
  Optional `sort` takes a selected output ID and a mode. Modes `highest` and
  `lowest` keep non-null ties before the result limit, while `asc` and `desc`
  order the results. Without `sort`, results follow source-record or group-key
  order. Aggregates follow SQL NULL semantics and division by zero yields NULL.
  Read-only queries have a four-second deadline and a 24,000-byte result budget.
  The row limit defaults to 100 and can be set between 1 and 100.
  Citations carry the version, checksum, filters, and grouping, or data-record
  numbers for raw projections. SQLite integers and floating-point values can
  lose precision for large integers and high-precision decimals. Integer sums
  can overflow. The original CSV bytes retain the source values.

### CSV discovery ranking

The import code derives metadata from the path and headers and infers column
types, date ranges, and recognized units. Search ranks exact matches to a
path, filename, stem, or header first. A keyword scores three points for a
whole-word metadata match or for a substring match of at least three characters.
If built-in metadata misses the keyword, an alias match scores one point.
PyThaiNLP segments Thai keywords. The top five can include zero-score entries,
so the agent uses `inspect_csv` to verify a candidate before querying rows.
Keyword matching is the current discovery method and will remain the primary
ranking signal. Semantic matching is planned as a supplement. See the
[CSV search roadmap](ROADMAP.md#future-semantic-search-for-csv-metadata).

Optional aliases use the filename, headers, IDs, and types. Each CLI runs one
worker that issues one request at a time with a 30-second deadline. The worker
validates Thai and English terms and their supporting column IDs and stores
them separately from source metadata. A conditional update protects published
results and attempt counts. Failed jobs stop after three committed attempts
per revision. Core metadata stays available for search throughout.

## Question to answer

```mermaid
sequenceDiagram
    actor User
    participant Agent as Agents SDK
    participant Model as Configured chat model
    participant Tools as Article, CSV, or web tools
    User->>Agent: Submit a question
    loop Within the turn limits
        Agent->>Model: Question, history, and available tools
        Model-->>Agent: Tool request or final answer
        opt Tool requested
            Agent->>Tools: Execute request
            Tools-->>Agent: Evidence and source metadata
        end
    end
    Agent-->>User: Answer with citations
```

`ModelCaller` starts with Responses. A missing or unsupported route
(HTTP 404, 405, or 501), or an explicit unsupported Responses error with
HTTP 400 or 422, triggers a retry through Chat Completions. That model
adapter stays active for the process. Both APIs receive SQLite-backed
history, so completed tools need no replay. Model-not-found, authentication,
rate-limit, network, and unrelated request errors surface as errors.

Per question, the CLI defaults to eight model invocations including the
final answer, ten combined local and MCP tool calls, and a 180-second deadline.
The model budget maps to SDK `max_turns`. The CLI separately accounts for tool
calls, context usage, and per-response output allowance. See
[runtime settings](STATUS.md#runtime-settings).

The prompt requests fresh retrieval for internal and organization-specific
claims, including follow-ups. Stable general facts can use training knowledge
with that basis disclosed. Changing facts require verification when web tools
are available, with original URLs near supported claims. If current facts
cannot be verified, the answer should say so. For local evidence, the model
cites filenames and line ranges or the dataset and source records. The prompt
treats retrieved content as untrusted evidence, asks for uncertainty when
evidence is weak or conflicting, and leaves answer grounding and citation
quality to evaluation.

### Optional web connections

The MCP connector manages configured stdio and Streamable HTTP server lifetimes,
caches tool lists, enables structured content, applies allowlists, and uses a
60-second client-session timeout. Connection or tool-list failures abort startup.
MCP tool schemas count toward the context estimate and calls share the local
tool budget and turn deadline. The connector lacks remote OAuth, token
refresh, and configurable HTTP authentication headers.

The [Exa configuration](../mcp.exa.json) lets the agent find sources and fetch
known URLs. It sends queries and fetched URLs to Exa. Web evidence can enter
conversation history and tracing. The article index is built from the local corpus.

### Conversation lifecycle

The session key combines the selected conversation ID and the first 16
characters of the Qdrant fingerprint. CSV sessions also hash the current
authorized dataset versions before each turn loads history. Successful turns
persist in SQLite. Failed or cancelled turns restore the pre-turn history.
This rollback covers messages in the conversation database. On exit, the CLI
closes its clients and releases embedded Qdrant's single-process lock.

## Diagnostics and tracing

The timer starts at question submission and ends when the final answer is ready
or the turn fails or is cancelled. History loading, model calls, and tool work
count toward it. Typing, startup, rollback, and answer rendering are outside the
measurement. JSONL records `turn_duration` with seconds and status. Errors
distinguish a turn deadline, a model request timeout, an output-token limit,
and cancellation. The live panel uses model and tool hooks to display public
execution updates. Verbose diagnostics add tool arguments, usage, and unique
retrieved text once per turn.

Local JSONL retains high-level event summaries, timing, counts, token usage,
trace IDs, and bounded errors. Conversation text and full tool payloads stay
out of the JSONL files. State locations and console controls are in the
[runbook](STATUS.md#terminal-controls).

With tracing enabled, `Observability.run_turn()` wraps the SDK run in a
`rag-turn` observation carrying question input and final-answer output. An
isolated OpenTelemetry provider exports SDK spans through OpenInference
and Langfuse. The default OpenAI exporter is disabled. The corpus-scoped
session ID groups observations and a `langfuse_trace` event records the trace ID.
Failed and cancelled turns mark the wrapper as an error before history rollback.

| Observation | Payload |
| --- | --- |
| `rag-turn` | Question and final answer. |
| `AI assistant workflow`, `local assistant`, `turn` | SDK grouping and timing. Input/output may be undefined. |
| `response` or `generation` | Model request and response, model identity, and reported usage. |
| Tool name | Tool arguments and results. |

The exporter masks configured credentials and the OpenRouter chat model ID.
Traces can include conversation history, article passages, and CSV results.
Reasoning text depends on the model, server, and instrumentation. Startup
ingestion, embedding internals, and database operations are outside the
Agents instrumentation. Export happens in the background and flushes at
shutdown. Delivery can fail while the conversation still succeeds.
