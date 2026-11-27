# Agentic RAG with local models

A terminal knowledge assistant built with the **OpenAI Agents SDK**, local OpenAI-compatible chat/embedding models, and **Qdrant semantic + BM25 retrieval**. The agent chooses when to search, rephrase a query, or read neighboring chunks before answering. SQLite sessions preserve conversation history. Concise JSONL logs provide local diagnostics, and optional Langfuse Cloud tracing visualizes model and tool activity.

Local ingestion and retrieval use direct `@function_tool` tools. Optional Exa MCP provides web search and page fetching using the supplied `mcp.exa.json` configuration. Local article chat also works without web access.

The document graph adds an optional **book index** alongside unchanged Qdrant
dense/BM25 chunks. Graphiti supplies structured LLM extraction from bounded
source sections; the application owns FalkorDB document nodes and source-supported
relationships. It does not use automatic Graphiti entities or episodic nodes.
The feature defaults to **off**. See the [technical reference](docs/technical_reference.md)
for its current behavior, operating procedures and recorded evaluation limits.

## Documentation

- [Technical reference](docs/technical_reference.md): comprehensive current implementation, tools, state, configuration and validation records for developers and AI agents.
- [System architecture](docs/system_architecture.md): component connections, startup and the main agent's question-to-answer workflow.
- [Roadmap](docs/roadmap.md): proposed work, starting with an answer comparison with and without graph capability.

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

## Document graph enrichment

The graph adds document relationships alongside the existing **PyThaiNLP tokenizer,
Qdrant semantic search, BM25, passage chunking and RRF ranking**, which remain
unchanged. Relationships are discovery leads: the agent follows them, retrieves
original passages using existing tools, and answers with source citations.

Graph tools are `search_document_graph`, `get_document_relationships` and
`read_document`. Use returned IDs with `search_articles(document_ids=[...])` to
retrieve evidence from connected documents. The graph stores `AppDocument` nodes
and supported `APP_RELATED_SUBJECT`, `APP_SAME_INCIDENT`, `APP_ELABORATES`,
`APP_UPDATES`, `APP_CORRECTS` and `APP_CONTRADICTS` edges, with exact source spans
and certainty. Graphiti supplies structured model calls, without automatic entity
or episodic ingestion. Chronology alone never establishes a semantic relationship.

### Run and check readiness

Keep your existing `.env` and articles. The model must support structured Chat
Completions (`json_schema` by default, or `json_object`). Start Docker first; on
WSL enable Docker Desktop integration.

To enable both retrieval methods, set these in `.env` alongside your existing
model and embedding settings:

```dotenv
RAG_TEMPORAL_MODE=required
RAG_BM25_MODE=bilingual
RAG_BM25_LANGUAGE=english
FALKORDB_HOST=127.0.0.1
FALKORDB_PORT=6379
RAG_GRAPH_EVENT_ENRICHMENT=false
```

Keep both BM25 variables: `bilingual` enables English–Thai processing, while
`english` configures the English analyzer; PyThaiNLP handles Thai separately.
Document relationships work with incident enrichment disabled.

```bash
uv sync --locked --extra temporal
docker compose -f compose.temporal.yaml up -d

# Blocking prebuild; required failures preserve the published snapshot.
uv run --extra temporal python -m agent_with_tools --ingest-only

# See which retrieval tools the model chooses.
uv run --extra temporal python -m agent_with_tools --verbose
```

The commands use `RAG_TEMPORAL_MODE` from `.env`; an inline override is unnecessary
when it is already set there. Keep the model/embedding servers running and close
any other process using the same state directory before ingestion.

Inside chat, test both methods with:

> Use passage search and document relationships to explain MCP and how code
> execution changes its use. Follow relevant document links, inspect supporting
> passages, and cite the original sources.

Look for `search_articles`, `search_document_graph`, `get_document_relationships`,
and source reads in verbose diagnostics. Both methods are available, but the agent
selects tools according to the question; enabling the graph does not force every
answer to use it.

An unchanged ready graph reuses state without extraction/matching. Otherwise chat
publishes current passages with graph status `pending`, then enriches through the
same store owner. Graph failures leave ordinary search usable. Closing chat
cancels in-flight work safely; next startup resumes from completed request jobs.
Use `--ingest-only` to finish a build independently of a conversation. Never run
two processes against the same embedded state directory or bypass its lock.

`off` (default) makes no graph connections. During blocking ingestion, `required`
fails on graph errors and retains the prior snapshot; `optional` can publish current
passages with graph unavailability. Chat in either enabled mode enriches in the
background and reports pending/failed availability. The previous coherent snapshot
is retained for recovery and never silently substituted as current evidence.

### Updating articles and selecting the active snapshot

The optional [connected temporal source corpus](docs/evaluation/connected-temporal-v1/README.md)
adds 24 clearly fictional, linked reports under `articles/connected_temporal/`,
with publication sidecars, corrections, version branches and effective-date histories.
These are development sources for a later graph comparison, not measured graph-benefit
results. Its guide records source validation and main-state ingestion readiness.

After adding, editing or removing articles, close chat and rerun `--ingest-only`,
or restart chat to prepare passages and enrich the graph in the background.
Ingestion is application-controlled; asking the conversational agent does not
invoke a rebuild, and the running process does not automatically watch file edits.

A corpus change creates a new complete graph generation. Existing selected
sections and pair decisions reuse valid cached results; new or changed sections
and newly shortlisted pairs require model calls. Recomputed shortlists can add
previously unevaluated pairs between existing documents. The builder writes all
current nodes and selected relationships to the replacement graph rather than
appending directly to the active one. Ordinary Qdrant ingestion retains its
existing complete passage-index rebuild when the corpus changes.

After validation, the application atomically publishes the graph name and source
catalog reference in `RAG_STATE_DIR/index.json`. Graph tools use that active
generation; the model does not select database snapshots. The previous coherent
snapshot is referenced by `previous-index.json` for recovery. Creation time alone
does not make a graph active, and failed/unpublished graphs are not used as current
evidence. Chat history uses the Qdrant fingerprint, so background graph completion
does not switch the conversation's history key.

### Bounded graph processing

These graph-only defaults favor speed and selective coverage:

| Setting | Default | Purpose |
|---|---:|---|
| `RAG_GRAPH_SECTION_BYTES` | `12000` | Maximum UTF-8 bytes per extraction section. |
| `RAG_GRAPH_MAX_SECTIONS` | `4` | Selected sections per article, always retaining the first. |
| `RAG_GRAPH_CANDIDATE_LIMIT` | `4` | Neighbor shortlist and optional incident candidate limit. |
| `RAG_GRAPH_EVIDENCE_LIMIT` | `3` | Evidence passages per comparison side; each at most 2,000 UTF-8 bytes. |
| `RAG_GRAPH_CONCURRENCY` | `1` | Concurrent section requests; raise after measuring model capacity. |
| `RAG_GRAPH_REASONING_EFFORT` | `low` | Graph reasoning, independent of chat `REASONING_EFFORT`. |
| `RAG_GRAPH_EVENT_ENRICHMENT` | `false` | Opt-in incident/timeline extraction and reconciliation. |

The builder extracts selected sections, sending text once, aggregates metadata
without another model call, and compares candidate documents using relevant
original passages. It never rewrites source articles or ordinary passage chunks.
`graph_coverage` reports total/selected/processed sections. Sampling deliberately
accepts missed relationships; an absent edge does not prove unrelatedness.

Validated section extractions, empty/nonempty pair decisions and optional incident
comparisons persist in `RAG_STATE_DIR/graph_jobs.sqlite3`. Keys include actual input,
schema, instructions and model/deployment/output/reasoning identity. Unchanged
selected sections survive edits elsewhere; unrelated pair decisions survive corpus
updates. Invalid cached evidence is revalidated/recomputed. Failed requests have
bounded repairs and resume on restart. Old `document_cache` files are not used by
this pipeline and may remain on disk.

Every graph request reserves at most `min(RAG_GRAPH_LLM_MAX_TOKENS, 4096)` output
tokens. The former whole-document 32,768-token recipe is historical, not needed by
this design. Context must still fit schema/input plus reserved output. Timeouts
limit waiting, not inference speed. See [.env.example](.env.example) and the
[operations guide](docs/technical_reference.md#graph-configuration).

Graph build journals under `RAG_STATE_DIR/generations/<id>/journal.json` record
stage, status, safe failure diagnostics and job/model timing statistics. Evidence
selectors are application-defined IDs rather than character offsets, and an invalid
selector receives one repair before the job fails. Cached selectors are validated
again before reuse. Structured calls include the JSON schema in the prompt as well
as the API response format; incomplete or truncated output is rejected. Preserve
working state and correct the reported model/service issue before rerunning
ingestion; deleting the index or graph volume is unnecessary. See
[failure diagnosis](docs/technical_reference.md#diagnose-an-ingestion-failure).

`RAG_GRAPH_BUILD_TIMEOUT` bounds the entire build, including all section and pair
requests. The default 1,800 seconds can be too short for larger corpora on local
models. If the journal shows a build timeout while requests are making progress,
resume with a larger total budget, for example:

```bash
RAG_GRAPH_BUILD_TIMEOUT=7200 uv run --extra temporal python -m agent_with_tools --ingest-only
```

Completed validated jobs are reused. This override leaves `.env` unchanged;
`RAG_GRAPH_LLM_TIMEOUT` controls individual requests and `TURN_TIMEOUT` controls chat.

### Metadata and historical questions

An optional `article.md.meta.json` supplies source metadata without altering text:

```json
{"published_time": "2026-09-02", "timezone": "Asia/Bangkok", "document_kind": "update"}
```

`known_by` restricts graph discovery/relationships by publication availability;
unknown dates are excluded. Reads and ordinary passage searches do not apply that
cutoff: the agent must use admitted document IDs. Original sources and Qdrant
passages remain available during partial/failed graph enrichment. Legacy event
search/timeline tools remain available in enabled modes, but require explicit
`RAG_GRAPH_EVENT_ENRICHMENT=true` for populated incident metadata. See
[query semantics](docs/technical_reference.md#historical-query-semantics).

Optional tool filters use JSON `null` when unused. For example, unrestricted
`search_articles` uses `document_ids: null`; `[]` intentionally selects no documents.
Scoped IDs must come from active retrieval results, never placeholders or filenames.
Unused date filters (`known_by`, `event_start`, `event_end`, `valid_at`) accept JSON
`null`, empty/whitespace strings, and strings `"None"` or `"null"` (case-insensitive).
They all mean no date constraint; prefer JSON `null`. Actual requested cutoffs must
be supplied as dates or offset timestamps. Other malformed dates still fail.
Invalid arguments return recovery guidance; retries must retain any requested scope or
publication cutoff. The configured per-question tool-call budget still applies.
The model-facing tool guidance includes a complete graph-search JSON example and
explains that strict schemas require nullable fields explicitly. Document IDs come
from `documents[].document_id`; filenames, chunk IDs and event IDs are not substitutes.
Graph search already expands saved one-hop links; use relationship lookup when
additional links are needed, then retrieve original passages for answer evidence.

### Test and evaluate

```bash
RAG_TEMPORAL_MODE=off uv run --extra temporal python -m unittest discover -s tests -v
ruff check agent_with_tools evaluations/temporal tests/test_graph_pipeline.py tests/test_temporal*.py
ty check agent_with_tools evaluations/temporal tests/test_graph_pipeline.py tests/test_temporal*.py

# Running FalkorDB; isolated ownership/reopen checks, no model requests.
RAG_RUN_FALKORDB_TESTS=1 uv run --extra temporal python -m unittest tests.test_temporal_integration -v

# Actual models and copied articles; isolated retained state alongside the report.
uv run --extra temporal python -m evaluations.temporal.graph_benchmark --output /tmp/graph-benchmark.json
```

The benchmark measures cold/reused ingestion, job/model counts and timings,
section/pair coverage, zero query-time extraction and ordinary result stability.
It retains isolated state and its uniquely owned graph for inspection. Tests also
cover background isolation, recovery, incremental edits and source-backed correction
discovery. These checks do not establish held-out answer accuracy or production
capacity on unspecified hardware/workloads. Historical temporal runners explicitly
enable incident enrichment and retain their separate quality limitations.
See the [measured redesign validation](docs/technical_reference.md#bounded-graph-validation) for the
test results and four-article live benchmark.

For the 20-question end-to-end comparison of the main agent with and without graph
tools, see the [results and recommendation](docs/evaluation/report.md),
[evaluation protocol](docs/evaluation/protocol.md), and
[frozen Q&A dataset](docs/evaluation/main_agent_dataset.json). The runner uses the
existing ready index, copies Qdrant under its owner lock, and never rebuilds it:

```bash
uv run --locked --extra temporal python -m evaluations.main_agent_comparison --dataset docs/evaluation/main_agent_dataset.json --output docs/evaluation/run
```

Use a new output directory for a new experiment; `--resume` continues only missing
turns in a compatible run. Results retain complete answers, tool evidence and
request-to-answer timings. Answer judgments are separate from automatic metrics.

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
See the
[inspection queries](docs/technical_reference.md#browser-inspection) for support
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
  -> publish ordinary retrieval; reuse a ready graph or mark enrichment pending
  -> bounded graph sections/checkpoints and matching in the background
  -> verify and publish the new app-owned FalkorDB document graph/catalog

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
Chunking and embedding are internal ingestion steps. Enabled graph preparation
also calls the local model internally for bounded section extraction and selected
relationship comparisons. Its sampling and caches do not change passage chunking.

Articles are split into overlapping character windows, preferring paragraph/line/word boundaries. Defaults: 1,000 characters with 200 characters of overlap. Source offsets and line ranges are preserved. Local dense embeddings are requested in batches; The bilingual BM25 adapter segments Thai with PyThaiNLP `newmm`, preserves identifiers, and retains English Snowball stemming, with Qdrant computing IDF. Original text goes unchanged to the embedding model.

Embedding requests omit `encoding_format` for compatibility with LiteLLM's Ollama route, which can reject this parameter for both `float` and `base64`. Simply leaving the SDK argument unset is insufficient: the OpenAI Python SDK adds `base64` automatically. The application removes the field using `extra_body={"encoding_format": omit}` and accepts the server's default float vectors.

If the embedding endpoint explicitly rejects an oversized input, ingestion isolates that input and splits it further without truncating its evidence. This handles the supplied server's 512-token physical batch limit. Other endpoint errors fail startup and are logged rather than being misclassified as input-size problems.

A fingerprint covers article contents and relevant indexing settings. If unchanged, the saved index is reused. A change rebuilds a complete snapshot, which is published only after indexing/count verification; failed rebuilds preserve the working snapshot. Removed files disappear from the new snapshot. If an embedding deployment changes behind the same name, use a versioned model name or a fresh state directory to force rebuilding.

### Retrieval and agent loop

`search_articles(query, limit=4, document_ids=None)` performs both dense and BM25 searches, with 40 candidates per branch and Qdrant reciprocal rank fusion (RRF). It returns 1–8 full chunks. `read_article_chunk(chunk_id, neighbors=1)` reads a known chunk with up to two adjacent chunks on each side. Keyword-only matches remain eligible even when dense search finds other documents.
An optional list of at most 100 `document_ids` restricts both branches before
ranking/limiting; JSON `null` means corpus-wide search and `[]` selects no documents.
Results identify document ID
and revision. In enabled modes, `read_document` pages up to 12,000 original source
characters with citation locations and `next_offset`.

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
combined local/MCP tool calls. Restart the CLI after changing `.env`; a graph
rebuild is unnecessary. `TURN_TIMEOUT` still bounds the whole question, including
model requests and tools, and the context/output limits remain independent.
Graph ingestion model calls use graph-specific settings and are outside these
conversational budgets. A failed or interrupted turn is removed from persisted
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
| `MAX_MODEL_CALLS_PER_TURN` | `8` | Maximum model invocations per question, including the final answer. |
| `MAX_TOOL_CALLS_PER_TURN` | `10` | Maximum combined local/MCP tool calls per question; independent of model invocations. |
| `TURN_TIMEOUT` | `180` | Turn deadline in seconds |
| `RAG_TEMPORAL_MODE` | `off` | `off`, `optional`, `required`; see [temporal setup](#document-graph-enrichment) |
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
  temporal_ingestion.py graph generations, bounded matching and publication
  graph_sections.py    graph-only sectioning, sampling and metadata aggregation
  graph_jobs.py        validated SQLite checkpoints, caching and bounded repairs
  temporal_retrieval.py retained source-backed event search and timelines
  document_retrieval.py document cards, one-hop relationships, original source pages
  temporal_admin.py    explicit ownership-checked orphan cleanup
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
evaluations/temporal/   synthetic temporal corpus, model runners, measured reports
compose.temporal.yaml  opt-in FalkorDB/Browser service and persistent volume
docs/                  technical reference, system architecture and roadmap
```

Local state: `.rag/qdrant/` contains embedded Qdrant persistence; `.rag/index.json` identifies the published snapshot; `.rag/conversations.sqlite3` contains conversation history. Only one CLI can open a given embedded Qdrant directory at a time. Use another state directory for independent experiments. A standalone Qdrant server would require a future store integration; the current CLI always uses embedded mode. Do not delete a lock file to bypass a running instance.

Enabled temporal state also includes `.rag/workspace.json`, checksummed source
catalogs/build journals under `.rag/generations/`, and `.rag/previous-index.json`.
Graph data lives in the Compose volume. Graph policy 3 rebuilds earlier graph
generations in a new owned graph without changing the Qdrant index identity.
Old Qdrant payloads missing document identities still require their existing one-time
migration. Graph-only rebuilds reuse compatible passages and validated request jobs
under `.rag/graph_jobs.sqlite3`. Old whole-document cache files are unused. Failed
blocking required rebuilds preserve the published snapshot; background failures
leave current passages usable and retain the prior coherent snapshot for recovery.
Validation uses isolated state and never migrates the user's live `.rag`.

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

The [temporal relationship evaluation v1](docs/evaluation/temporal-relationships-v1/report.md) adds 12 temporal cases to 20 original relationship questions and records a paired comparison on the expanded 40-document corpus. This exploratory run did not demonstrate a useful graph advantage; see the report for audited scores, token use, failures and graph-use attribution.

## Query CSV files

Place CSVs in `structured_data/` beside the article directory. Startup scans nested directories and imports changed files before chat. An empty or missing directory keeps article-only startup independent of PostgreSQL. For the local pilot, set `PGPASSWORD` in your shell to a private database password, then run

```bash
uv sync --locked --extra structured
docker compose -f compose.structured.yaml up -d
uv run --extra structured python -m agent_with_tools
```

To try the proposal's example without adding files to your corpus, set `RAG_CSV_DIR=evaluations/structured/fixtures`. Ask “Which Bangkok station recorded the highest 24-hour rainfall on 1 November 2026?” The expected citation points to data record 2 in the imported version of `export_11.csv`. Use `--ingest-only` to publish the tables and exit. Configuration, permissions, and recovery are in the [structured CSV reference](docs/technical_reference.md#structured-csv-pilot).
