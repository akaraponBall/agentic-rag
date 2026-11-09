# Agentic RAG with local models

A terminal knowledge assistant built with the **OpenAI Agents SDK**, local OpenAI-compatible chat/embedding models, and **Qdrant semantic + BM25 retrieval**. The agent chooses when to search, rephrase a query, or read neighboring chunks before answering. SQLite sessions preserve conversation history. Concise JSONL logs provide local diagnostics, and optional Langfuse Cloud tracing visualizes model and tool activity.

Local ingestion and retrieval use direct `@function_tool` tools. Optional Exa MCP provides web search and page fetching using the supplied `mcp.exa.json` configuration. Local article chat also works without web access.

The document graph adds an optional **book index** alongside unchanged Qdrant
dense/BM25 chunks. Graphiti supplies structured LLM extraction from complete
documents; the application owns FalkorDB document nodes and source-supported
relationships. It does not use automatic Graphiti entities or episodic nodes.
The feature defaults to **off**. See the [operations guide](docs/temporal_retrieval.md),
[redesign plan](docs/temporal_retrieval_implementation_plan.md) and
[earlier compatibility reports](docs/temporal_compatibility.md). Those historical
reports do not validate the redesigned path or establish model answer quality.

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

Startup shows an index-preparation spinner before opening the chat prompt. Unchanged articles reuse the saved index. With temporal mode off, no Docker, Qdrant HTTP service, hosted OpenAI model, or GUI is needed. FastEmbed downloads small BM25 language resources on first use; subsequent runs use its local cache.

## Experimental temporal retrieval

The graph discovers whole documents and explains their relationships; Qdrant
continues to retrieve passages with the existing dense/BM25 ranking. Graphiti's
structured client extracts each complete source with the configured local model.
The application writes `AppDocument` nodes and supported relationships:
`APP_RELATED_SUBJECT`, `SAME_INCIDENT`, `ELABORATES`, `UPDATES`, `CORRECTS` and
`CONTRADICTS`. Edges carry source spans and certainty. There is no automatic
Graphiti episode/entity ingestion. Chronology alone never creates semantic edges.
See the [stored edge labels](docs/temporal_retrieval.md#browser-inspection) for the
application prefixes used in FalkorDB.

The new conversational tools are:

```text
search_document_graph(query, limit=4, offset=0, known_by=None)
get_document_relationships(document_id, limit=8, offset=0, known_by=None)
read_document(document_id, offset=0, max_chars=12000)
```

Use returned document IDs to inspect relationships, read original text or call
`search_articles(query, limit=4, document_ids=[...])` within selected documents.
Every chunk carries stable `document_id` and `document_revision`, including mode
off. Reads page the immutable original source, not concatenated overlapping
chunks. Legacy `search_temporal_documents` and `get_event_timeline` remain in
enabled modes. All tools share existing execution/context limits and citations.

Whole-document extraction is cached under `RAG_STATE_DIR/document_cache/` by
source/text/sidecar and model/configuration/implementation identity. Matching uses
metadata candidates: at most 12 shortlisted neighbors per document, with postings
above 200 documents capped before scoring. Deduplicated pair coverage is
nonexhaustive; an absent edge does not prove unrelatedness. Oversized pair comparisons
are skipped and counted. See [actual limits](docs/temporal_retrieval.md#queries-and-limitations).

A complete document exceeding the context estimator's budget (`context_budget`)
is marked `context_exceeded` / unprocessed, with Qdrant chunks and original text
still available. Oversized legacy incident matching instead stays unresolved with
a warning, while oversized document relationship pairs are skipped/countable.
Extraction never truncates or splits a complete source; long-document work is
deferred. Graph pages allow 1–8 results (defaults: four documents/eight relations);
reads allow 1–12,000 characters. These bounds do not imply exhaustive coverage.

The feature remains experimental under `RAG_TEMPORAL_MODE=off` by default.
Installation, deterministic tests or database readiness do not establish semantic
extraction/relationship quality on your model and corpus.

### Run and check readiness

Keep your existing model endpoint settings and source articles. In addition to
tool calling, the chat endpoint must support the configured structured-output
format (`json_schema` by default, or explicitly `json_object`). Docker must be
running; on WSL, enable Docker Desktop integration for the distro.

```bash
uv sync --locked --extra temporal
docker compose -f compose.temporal.yaml up -d
docker compose -f compose.temporal.yaml ps

# Prepare the corpus first; fail visibly if temporal preparation fails.
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools --ingest-only

# Start chat using the same temporal mode and state directory.
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools --verbose
```

The CLI does not start Docker. Compose pins FalkorDB 4.22.2 and its image digest,
uses a persistent AOF volume, and binds Redis to `127.0.0.1:6379` and Browser to
`127.0.0.1:3000`. Stop it with `docker compose -f compose.temporal.yaml stop`;
retain its volume when keeping indexed graph data.

`required` preserves the published snapshot and fails startup on graph/extraction
failure. `optional` lets ordinary Qdrant search continue with explicit temporal
unavailability; unfiltered fallback leads cannot support a historical answer.
`off` makes no Graphiti/FalkorDB connection and exposes only the ordinary local
tools. A ready generation may include explicit `context_exceeded`/unprocessed
sources; readiness does not mean exhaustive graph coverage. See [.env.example](.env.example) and the [full configuration table](docs/temporal_retrieval.md#configuration).

If startup reports `TemporalModelError`, inspect the stage and generation journal
named by the error. New journals include safe finish-reason and token-count
diagnostics. `finish_reason=length` means model output truncation; reasoning
tokens can consume the graph output allowance before JSON is complete. See
[ingestion troubleshooting](docs/temporal_retrieval.md#diagnose-an-ingestion-failure)
before treating it as a graph-service problem. Failed required builds preserve
the active manifest.

### Known-working ingestion settings

The following command completed a full ingestion of this repository's four
articles with `qwen3.6-35B`, a configured `TOTAL_CONTEXT_LENGTH` of `262144`,
and the local FalkorDB service. It produced four document nodes and two accepted
relationships. Keep your existing `LLM_SERVER`, `LLM_API_KEY`, model and graph
service settings; these command-scoped overrides do not change `.env`:

```bash
RAG_TEMPORAL_MODE=required \
RAG_GRAPH_LLM_MAX_TOKENS=32768 \
REASONING_EFFORT=low \
RAG_GRAPH_LLM_TIMEOUT=600 \
RAG_GRAPH_BUILD_TIMEOUT=7200 \
uv run --extra temporal python -m agent_with_tools --ingest-only
```

`RAG_GRAPH_LLM_MAX_TOKENS=32768` reserves a larger response budget for full
document extraction and metadata. Relationship matching uses a concise,
schema-guided prompt and is internally capped at `4096` output tokens, even with
the larger global setting. `REASONING_EFFORT=low` leaves more of the response
budget available for valid structured output. The model server's context window
must still fit each request's input plus its reserved output; this run used
`TOTAL_CONTEXT_LENGTH=262144`. The `600` second request timeout and `7200`
second build deadline allow time for local model inference across the corpus.

These settings worked for that model and corpus; they are not a guarantee for a
different model server, context configuration or larger article set. On a new
machine, verify the model endpoint and context window, start FalkorDB, then run
this command. If a stage fails, the startup error identifies the build journal
to inspect. A successful graph can be visualized using the instructions below.

Publication dates are important for historical queries. You can add an optional
`articles/report.md.meta.json` beside `articles/report.md`:

```json
{
  "published_time": "2026-09-02",
  "timezone": "Asia/Bangkok",
  "document_kind": "update"
}
```

Sidecars do not change article text or citation line numbers. Invalid sidecars
fail enabled startup; unknown publication dates are excluded by `known_by`.
Date-only cutoffs include the whole configured local day. Event-time windows,
state applicability (`valid_at`) and publication availability (`known_by`) are
separate constraints. Dates attach to scoped mentions rather than one date for
an entire document; see [query semantics](docs/temporal_retrieval.md#queries-and-limitations).

In chat, try questions grounded in your indexed corpus:

- “Find the September River District flood and show its reporting timeline.”
- “For that same incident, use only reports available by September 3, 2026.”
- “Compare the original estimate with the later correction and cite both.”
- “What is the latest development in indexed sources? Distinguish event and publication dates.”

These are chat prompts, not terminal commands. With `--verbose`, check which
temporal tool actually ran, its warnings and returned citations. The model must
use returned document/event/chunk IDs, inspect support/certainty, disambiguate
separate incidents and follow document pages or timeline cursors. `known_by`
filters discovery/relationships and retained temporal tools; `read_document` and
ordinary chunk search do not apply the cutoff themselves. “Latest” refers to indexed
observations, not verified current external reality.

### Test and evaluate

After installing the temporal extra, run these from the repository root. Ruff
and ty must be installed as development tools; neither needs a model or service.

```bash
ruff check agent_with_tools evaluations/temporal tests/test_temporal*.py
ty check agent_with_tools evaluations/temporal tests/test_temporal*.py
RAG_TEMPORAL_MODE=off uv run --extra temporal python -m unittest discover -s tests -v

# Requires the running Compose service; makes no model requests.
RAG_RUN_FALKORDB_TESTS=1 FALKORDB_PORT=6379 uv run --extra temporal python -m unittest tests.test_temporal_integration -v

# Requires both FalkorDB and your configured local models.
uv run --extra temporal python -m evaluations.temporal.smoke --documents 4 --output /tmp/temporal-smoke.json
uv run --extra temporal python -m evaluations.temporal.evaluate --output /tmp/temporal-evaluation.json
```

These are validation entry points, not checks run for this documentation update.
The default suite uses deterministic graph/model fixtures and skips the live
database check unless opted in. Model runners use temporary articles/state and
unique graphs, retain graphs for inspection and record failures in JSON reports.
The frozen evaluation has 24 synthetic documents and 36 questions with labels
still requiring human review. Earlier reports predate this redesign; the runners
must cover its tools/schema, cache, coverage and migration to validate it.
Retrieval metrics do not prove final-answer accuracy or Cloud delivery. Custom
runner ports require `--host`/`--port`; see
[validation details](docs/temporal_retrieval.md#validation-and-model-evaluation).

### Visualize the published graph

After a successful enabled ingestion, print the active graph name without opening
another embedded Qdrant client. This respects a custom `RAG_STATE_DIR` in `.env`:

```bash
uv run --extra temporal python - <<'PY'
import json
from agent_with_tools.config import Settings

state = Settings.load().state
temporal = json.loads((state / "index.json").read_text()).get("temporal", {})
if temporal.get("status") != "ready":
    raise SystemExit("No ready temporal graph is published; inspect startup diagnostics.")
print(temporal["graph_name"])
PY
```

Open `http://127.0.0.1:3000`, connect Browser to the local FalkorDB service if
prompted, and select that exact graph name. Display document relationships on
the canvas with this read-only query (stored application labels):

```cypher
MATCH (d:AppDocument)-[r]->(other:AppDocument)
WHERE type(r) IN ['APP_RELATED_SUBJECT', 'APP_SAME_INCIDENT', 'APP_ELABORATES',
                 'APP_UPDATES', 'APP_CORRECTS', 'APP_CONTRADICTS']
RETURN d, r, other LIMIT 50
```

Include isolated/unprocessed documents by querying nodes directly:

```cypher
MATCH (d:AppDocument) RETURN d LIMIT 50
```

Inspect source/revision/extraction status and relationship `evidence`/`certainty`.
These queries have not been live-tested by this documentation change. See the
[inspection queries](docs/temporal_retrieval.md#browser-inspection) for support
fields and legacy compatibility edges. Browser is a relationship view, not a
timeline UI; it does not apply `known_by`. Publication sorting does not establish
updates, corrections or contradictions. Never select an old graph as a substitute
when the active manifest is unavailable.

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
  -> when enabled, reuse/extract complete documents via Graphiti structured client
  -> bounded matching -> app-owned FalkorDB document graph/catalog
  -> verify and atomically publish the coherent snapshot

Conversation
  question + SQLiteSession history
    -> Agents SDK loop + local chat model
    -> search_articles (optional document_ids) / read_article_chunk tools
    -> Qdrant evidence with filenames, line ranges, and chunk IDs
    -> further searches/reads or a source-referenced answer
    -> optional document discovery / relationships -> original document reads
    -> filtered Qdrant passages or retained event search/timeline evidence

Optional web research
  Agents SDK -> Exa MCP -> web search / page fetching -> URL-cited answer
```

### Ingestion

The program always invokes the ingestion tool before creating the chat agent.
The LLM receives the local search/read tools, temporal tools when enabled, and
configured MCP tools; it cannot rebuild the corpus during a conversation.
Chunking and embedding are internal ingestion steps. Enabled temporal preparation
also calls the local model internally for complete-document extraction and bounded
relationship matching. Its cache does not change passage chunking.

Articles are split into overlapping character windows, preferring paragraph/line/word boundaries. Defaults: 1,000 characters with 200 characters of overlap. Source offsets and line ranges are preserved. Local dense embeddings are requested in batches; The bilingual BM25 adapter segments Thai with PyThaiNLP `newmm`, preserves identifiers, and retains English Snowball stemming, with Qdrant computing IDF. Original text goes unchanged to the embedding model.

Embedding requests omit `encoding_format` for compatibility with LiteLLM's Ollama route, which can reject this parameter for both `float` and `base64`. Simply leaving the SDK argument unset is insufficient: the OpenAI Python SDK adds `base64` automatically. The application removes the field using `extra_body={"encoding_format": omit}` and accepts the server's default float vectors.

If the embedding endpoint explicitly rejects an oversized input, ingestion isolates that input and splits it further without truncating its evidence. This handles the supplied server's 512-token physical batch limit. Other endpoint errors fail startup and are logged rather than being misclassified as input-size problems.

A fingerprint covers article contents and relevant indexing settings. If unchanged, the saved index is reused. A change rebuilds a complete snapshot, which is published only after indexing/count verification; failed rebuilds preserve the working snapshot. Removed files disappear from the new snapshot. If an embedding deployment changes behind the same name, use a versioned model name or a fresh state directory to force rebuilding.

### Retrieval and agent loop

`search_articles(query, limit=4, document_ids=None)` performs both dense and BM25 searches, with 40 candidates per branch and Qdrant reciprocal rank fusion (RRF). It returns 1–8 full chunks. `read_article_chunk(chunk_id, neighbors=1)` reads a known chunk with up to two adjacent chunks on each side. Keyword-only matches remain eligible even when dense search finds other documents.
An optional list of at most 100 `document_ids` restricts both branches before
ranking/limiting; omitted means corpus-wide search. Results identify document ID
and revision. In enabled modes, `read_document` pages up to 12,000 original source
characters with citation locations and `next_offset`.

The model may search again or inspect surrounding evidence. Defaults cap each terminal turn at eight model invocations, ten tool executions, and 180 seconds. Results contain source metadata for citations; RRF scores are rankings, not confidence probabilities. Answer grounding and citation formatting still depend on the model and require evaluation.

The prompt requests fresh local retrieval for internal-document and organization-specific questions, including follow-ups. Stable general facts may use training knowledge with that basis disclosed. Changing facts require verification with available web tools; when web access is unavailable or fails, the agent is instructed to disclose that it cannot verify current information. These are model instructions, not deterministic citation checks.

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

Run the CLI normally. Each question creates a `rag-turn` trace with the question and final answer, nested agent/model/tool observations, available token usage, model inputs/outputs, and tool arguments/results. Turns share the corpus-namespaced SQLite session ID. A `langfuse_trace` JSONL event contains the trace ID for correlation. The default OpenAI tracing exporter is removed; traces go only through the Langfuse integration. Configured model, embedding, and Langfuse credentials are redacted from exported span attributes. Public article and conversation text are sent to the configured Langfuse service.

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
| `RAG_BM25_MODE` | `bilingual` | English–Thai adapter; `legacy` restores FastEmbed preprocessing |
| `RAG_THAI_DICTIONARY` | unset | Optional UTF-8 dictionary, one additional Thai term per line |
| `RAG_BM25_LANGUAGE` | `english` | FastEmbed analyzer language in legacy mode; keep `english` in bilingual mode |
| `RAG_SEARCH_EMBEDDING_TIMEOUT` | `10` | Query embedding HTTP timeout in seconds; no HTTP retries before local BM25 fallback |
| `TOTAL_CONTEXT_LENGTH` | `32768` | Set to the actual model-server context limit |
| `OUTPUT_TOKENS_PER_TURN` | `2000` | Per-call completion limit |
| `TOOL_RETRIES_PER_TURN` | `8` | Maximum model invocations per terminal turn |
| `TURN_TIMEOUT` | `180` | Turn deadline in seconds |
| `RAG_TEMPORAL_MODE` | `off` | `off`, `optional`, `required`; see [temporal setup](#experimental-temporal-retrieval) |
| `FALKORDB_HOST` / `FALKORDB_PORT` | `127.0.0.1` / `6379` | Optional temporal graph service |
| `RAG_GRAPH_STRUCTURED_OUTPUT` | `json_schema` | Graph extraction format; explicit `json_object` also supported |
| `RAG_GRAPH_LLM_MAX_TOKENS` / `RAG_GRAPH_LLM_TIMEOUT` | `4096` / `60` | Separate graph output budget and per-request timeout |
| `RAG_GRAPH_BUILD_TIMEOUT` / `RAG_GRAPH_QUERY_TIMEOUT` | `1800` / `5` | Whole graph build / per-retrieval graph deadline, seconds |
| `RAG_GRAPH_SOURCE_TIMEZONE` | `Asia/Bangkok` | Local calendar-day interpretation |
| `RAG_GRAPH_DEPLOYMENT_REVISION` | unset | Force graph rebuilding when weights change under a model name |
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
  documents.py         immutable source catalogs, sidecars, provenance validation
  temporal_models.py   validated source spans, dates, extraction contracts
  temporal.py          lazy Graphiti/FalkorDB adapter and explicit local clients
  temporal_ingestion.py full-document extraction/cache, bounded matching, generations
  temporal_retrieval.py retained source-backed event search and timelines
  document_retrieval.py document cards, one-hop relationships, original source pages
  temporal_admin.py    explicit ownership-checked orphan cleanup
  logging_config.py    concise JSONL summaries and console/Bangkok formatting
  observability.py     optional Langfuse tracing, masking, and export lifecycle
  terminal.py          Rich rendering and prompt_toolkit input/history
  mcp_connections.py   optional external MCP connections
  config.py            environment settings
  model.py             ModelCaller: Responses preference and API fallback
  prompts.py           evidence selection, citations, and uncertainty instructions
articles/              source articles
mcp.exa.json           keyless Exa web search/fetch configuration
notebooks/             earlier RAG experiments
tests/                 retrieval, logging, SDK, lifecycle, and MCP-extension tests
evaluations/temporal/   synthetic temporal corpus, model runners, measured reports
compose.temporal.yaml  opt-in FalkorDB/Browser service and persistent volume
docs/                  implementation and professional-project design notes
```

Local state: `.rag/qdrant/` contains embedded Qdrant persistence; `.rag/index.json` identifies the published snapshot; `.rag/conversations.sqlite3` contains conversation history. Only one CLI can open a given embedded Qdrant directory at a time. Use another state directory for independent experiments or a standalone Qdrant server for shared concurrency. Do not delete a lock file to bypass a running instance.

Enabled temporal state also includes `.rag/workspace.json`, checksummed source
catalogs/build journals under `.rag/generations/`, and `.rag/previous-index.json`.
Graph data lives in the Compose volume. The redesign bumps graph/catalog schema to 2 and rebuilds old entity/episode
generations in a new owned graph before publication. Old Qdrant payloads without
`document_id`/`document_revision` require one staged rebuild, including mode off.
Later graph-only changes can reuse compatible Qdrant and valid extraction cache
entries under `.rag/document_cache/`. Failed rebuilds preserve working snapshots.
This documentation work did not migrate the user's live state.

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
[results and limitations](docs/lexical_evaluation.md) describe the comparison.
Only BM25 is measured: embeddings, hybrid fusion, and answer generation are outside
this benchmark. Language resources are cached under the temporary test directory.

Changing lexical mode, tokenizer versions, or custom dictionary contents triggers
an index rebuild on startup. The new default therefore rebuilds an existing legacy
index on the next start. Failed rebuilds preserve the published snapshot. To retain
the previous analyzer, set `RAG_BM25_MODE=legacy`. The local `.env` is not modified.
PyThaiNLP data defaults to the model cache (or respects `PYTHAINLP_DATA` if set).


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
