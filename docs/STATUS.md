# Status and runbook

## Current capabilities

The CLI indexes local articles in embedded Qdrant, supports English–Thai hybrid
retrieval with source citations, and resumes SQLite-backed conversations. It
imports CSVs into a separate, versioned SQLite catalog and gives the agent
metadata discovery, schema inspection, and bounded read-only queries. Optional
Exa MCP adds web search and fetching. Optional Langfuse tracing and local JSONL
diagnostics cover article and CSV turns.

The current build targets local, single-process use of each Qdrant directory.
It supports UTF-8 Markdown and plain text for articles. PDF, OCR, and HTML
ingestion are outside the current scope. Character chunking can split tables,
code, or Thai words. BM25 can miss cross-language matches. The app has no
reranker, calibrated confidence score, deterministic semantic citation
verifier, or automatic history compaction. CSV ACLs assume a trusted local
operator, and CSV tools have bounded query and result budgets. See the
[specification](SPEC.md) for behavior and the [roadmap](ROADMAP.md) for proposed
improvements.

## Run the CLI

From the repository root, use Python 3.12+ and install the locked environment.
Create a local `.env` using [`.env.example`](../.env.example) as a guide.

```bash
uv sync --locked
uv run -m agent_with_tools
```

The template sets `DGX_MODEL_CALL=true` for DGX chat. When the selector is
unset, chat uses `LLM_SERVER`, which defaults to the DGX endpoint. For local
configurations, embeddings use `EMBEDDING_SERVER` and `EMBEDDING_API_KEY`
when supplied and otherwise use the local server and key. To use OpenRouter
for both chat and embeddings, set `DGX_MODEL_CALL=false` and supply
`OPENROUTER_API_KEY`, `MODEL_NAME`, and `EMBEDDING_MODEL` with OpenRouter
model IDs. Exported environment variables take precedence over `.env` values.
The OpenRouter route sends article text and search queries to its embedding
endpoint. Chat requests can include conversation history and source evidence.

Place UTF-8 `.md`, `.markdown`, or `.txt` sources in `articles/`. Put CSVs in
`structured_data/` beside the article directory or set `RAG_CSV_DIR`. A change
to the article corpus or embedding configuration rebuilds the index. If the
embedding deployment changes behind the same endpoint and name, use a
versioned model name or a fresh state directory to rebuild. FastEmbed may
download BM25 language resources on first use.

```bash
uv run -m agent_with_tools --ingest-only
uv run -m agent_with_tools --session-id alice
uv run -m agent_with_tools --hide-activity
uv run -m agent_with_tools --verbose 2>developer.log
```

On upgrade from the earlier PostgreSQL CSV pilot, startup imports the CSVs
currently on disk. Historical versions, ACL changes, and alias jobs stored
only in PostgreSQL stay in that database.

For a CSV smoke test, ask for the September 2026 rental total at each station.
The [sample CSV](../structured_data/sample_bike_rentals.csv) gives Canal Market
134, Civic Plaza 125, and Riverside Park 110.

Existing conversations resume from the same SQLite file and scope. The first
successful LangChain turn imports the old transcript into versioned tables.
The previous branch can read its original transcript. New LangChain turns
use the new format. `/reset` clears both formats for the active scope.

### Enable Exa web tools

```bash
uv run -m agent_with_tools --mcp-config mcp.exa.json
```

The supplied [configuration](../mcp.exa.json) selects `web_search_exa` and
`web_fetch_exa` in both the hosted endpoint URL and the client allowlist.
The supplied URL uses the hosted endpoint without an API key. See the
[Exa MCP documentation](https://exa.ai/docs/get-started/exa-mcp) for access terms.

For another trusted MCP server, pass its JSON file to `--mcp-config`. Each
entry in `servers` includes `name`, `transport`, and `allowed_tools`. For
`stdio`, provide `command` and optional `args`. The executable inherits the MCP client’s standard environment allowlist. For `streamable_http`, provide `url`. Tool names must be
unique across configured and local tools.

### Enable Langfuse tracing

Set the project keys and region or self-hosted endpoint in local `.env`.
`auto` enables tracing when both keys are set, disables it when both are absent,
and reports a configuration error for partial credentials.

```dotenv
LANGFUSE_ENABLED=auto
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

Run the CLI normally and use the `langfuse_trace` event in JSONL to find the
turn. Inspect the `rag-turn`, model generation, and tool observations for
payloads and session grouping. Trace payloads can include user prompts,
article text, and CSV results. The LangChain callback records model and tool
observations under the app's turn.
See the [Langfuse LangChain integration](https://langfuse.com/integrations/frameworks/langchain).

## Terminal controls

- Enter submits. Esc then Enter inserts a newline. Multiline paste works,
  Up and Down recall inputs, and Tab completes slash commands.
- `/help` lists shortcuts. `/clear` clears the screen. `/reset` clears the
  current SQLite conversation history and retains its audit log.
- Ctrl+C exits, including during a turn. Ctrl+D, `/exit`, and `/quit` also exit.
- Ctrl+T toggles the live activity panel during a turn. `/activity`,
  `/activity show`, and `/activity hide` control later turns. `/activity last`
  replays the most recent turn's updates, including updates collected while the
  panel was hidden. `--hide-activity` starts with the panel hidden.
- Answers render Markdown and an elapsed-time footer. Redirected output is
  plain, with activity lines when enabled. `NO_COLOR` disables styling.
  `--verbose` sends detailed diagnostics to stderr separately from answers.

### Local state

Change `RAG_STATE_DIR` to use a separate state directory. The default is
`.rag/`. Only one process can open a given embedded Qdrant directory.

| Path under the state directory | Contents |
| --- | --- |
| `qdrant/` | Embedded persistent Qdrant collections. |
| `index.json`, `workspace.json` | Published collection, corpus fingerprint, counts, indexing configuration, and workspace identity. |
| `conversations.sqlite3` | Article-only SQLite conversation history. |
| `logs/` | Article-only conversation JSONL and terminal input history. |
| `structured/uid-<uid>/catalog.sqlite3` | CSV tables, original bytes, metadata, ACL records, and optional aliases. |
| `structured/uid-<uid>/conversations.sqlite3` and `structured/uid-<uid>/logs/` | History and logs for sessions that scan CSVs. |
| `models/` | Cached BM25 resources. |

The conversation ID defaults to the OS username, and `--session-id` selects a
different ID. JSONL appends to
`conversation-<safe-session-id>-<id-hash>.jsonl` across restarts even when the
corpus fingerprint changes. Terminal input history lives next to it with a
`.history` suffix and contains plaintext prompts. JSONL uses Asia/Bangkok
timestamps and has no automatic rotation. If session context grows too long,
use `/reset` or start a new session ID.

### Inspect and recover CSV data

After import, open the catalog with the SQLite CLI. Substitute your own
state directory if it differs from `.rag/`.

```bash
sqlite3 -readonly ".rag/structured/uid-$(id -u)/catalog.sqlite3"
```

```sql
SELECT f.path, v.id AS version, v.row_count, v.columns AS column_metadata
FROM files AS f
JOIN versions AS v ON v.id = f.current_version
ORDER BY f.path;
```

`versions.columns` stores column metadata as JSON and `enrichments.terms`
stores any generated descriptions and aliases. Import sizes and timings appear
in `csv_prepared` events. Alias durations and token usage appear in
`csv_enrichment`. Check the `enrichments` table for attempts and backlog.

Use the same UID and state directory to recover a retained, authorized version.
Substitute its version ID and pick a new output filename.

```bash
uv run --locked python -m agent_with_tools.structured.original VERSION > recovered.csv
```

A local operator can revoke a file by removing the corresponding
`(file_id, principal)` row from the catalog's `access` table. Re-importing the
same path preserves revocation.

## Runtime settings

The table gives runtime defaults. The [environment template](../.env.example)
provides sample settings. Restart the CLI after changing them.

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

`TOTAL_CONTEXT_LENGTH` must exceed `OUTPUT_TOKENS_PER_TURN`. The estimated
input plus the output allowance must fit the context limit. Model and tool
budgets reset for each question. For example, a call that requests article
search, a call that requests a neighboring chunk, and a call that answers
consume three model calls and two tool calls.

Blank `REASONING_EFFORT` uses the server default. Accepted values are `none`,
`minimal`, `low`, `medium`, `high`, `xhigh`, and `max`. The adapter passes
the value as `reasoning.effort` to Responses and `reasoning_effort` to Chat
Completions. Unsupported values at the server surface as request errors.

## Troubleshooting

| Symptom | First checks |
| --- | --- |
| Startup reports a locked Qdrant directory | Check whether another CLI is using the same `RAG_STATE_DIR`. Exit that CLI normally before reopening its state, or use a separate directory for an independent run. See [local state](#local-state). |
| Article results say `BM25 only` | Look for `search_degraded` in JSONL. Check whether the configured embedding endpoint is reachable and responds within `RAG_SEARCH_EMBEDDING_TIMEOUT`. See [query behavior](SPEC.md#query-behavior). |
| CSV tools are missing | Confirm the files are under `RAG_CSV_DIR` or the default `structured_data/` beside the configured article directory. Check the startup import summary for failures and verify that the current OS user has access to a current dataset version. See [CSV catalog inspection](#inspect-and-recover-csv-data). |
| Langfuse has no trace for a question | Check the startup log for tracing status and the turn log for a `langfuse_trace` event. In `auto` mode, both project keys are required. If a trace ID exists, confirm that you are viewing the project at the configured base URL. Exit the CLI normally to flush pending export. See [Langfuse setup](#enable-langfuse-tracing). |

## Validation record

These are previously recorded results. See the [development process](PROCESS.md#validate-changes)
for automated checks and the commands below to reproduce individual evaluations.

### LangChain CLI migration

On 9 December 2026 the original SDK passed 66 fixture tests and the migrated
CLI passed 69. OpenRouter returned the expected article fact in English and
Thai and the three sample CSV totals. Exa search and fetch both ran over
Streamable HTTP. Langfuse returned generation usage and tool observations for
the successful trace and marked the synthetic failed turn as an error.
DGX verification remains pending because the configured endpoint timed out
from this workspace. See the [migration plan](PLAN_langchain_cli.md) for the
remaining checks.

In the paired OpenRouter CSV pilot, both implementations completed all 12
turns. Dataset selection for the four answerable English trials was 2/4 with
the SDK and 4/4 with LangChain. Both selected the expected dataset in 1/4
answerable Thai trials. The query evidence and wording varied across this
single paired run.

### English–Thai lexical evaluation

```bash
uv run --locked python -m evaluations.compare_lexical --output /tmp/lexical-results.json
```

The 6 November 2026 comparison used 30 passages and 41 author-labeled queries.
It measured BM25 alone. See the [dataset](../evaluations/lexical_en_th.json)
and [raw results](../evaluations/lexical_results.json).

| Group | Cases | Legacy top-1 | Bilingual top-1 |
| --- | ---: | ---: | ---: |
| Thai | 17 | 14/17 | 17/17 |
| Mixed Thai–English | 8 | 8/8 | 8/8 |
| Identifiers | 3 | 3/3 | 3/3 |
| English | 8 | 8/8 | 8/8 |
| All answerable lexical cases | 36 | 33/36 | 36/36 |

Recall@4 improved from 35/36 to 36/36, and MRR@8 improved from 0.9444 to
1.0000. The first comparison covered 10 tuning and 26 held-out cases with
shared source documents across splits. Both modes failed two true
cross-language controls and could return irrelevant passages for an
absent-company question. Mean local encoding and search times were 0.33 ms
for legacy and 0.44 ms for bilingual, excluding initialization and dense
retrieval. The fixture is too small to estimate production latency.

### CSV pilot validation

```bash
uv run --locked python -m unittest tests.test_structured -v
uv run --locked python -m evaluations.structured.pilot --keyword-baseline-only
```

The keyword baseline measures authorized recall@5 against seven fixture
tables. It found the intended table for 1 of 2 English questions and 0 of 2
Thai questions over English headers. Two ambiguity questions were excluded.
Three rainfall calculations passed with deterministic model fixtures driving
the CLI tools. The configured model endpoints timed out during validation,
so paired live selection, answer quality, cost, and latency are pending.

Omit `--keyword-baseline-only` to run the same English and Thai questions
through the CLI agent before and after optional enrichment. Each starts without
history. JSONL records include the expected version, grading rubric, answer,
executed queries, filters, evidence, latency, and ranking. Review numerical
accuracy, scope, citations, and whether ambiguous questions prompted
clarification.

### CSV query format comparison

On 30 November 2026, the configured OpenRouter model and GPT-4o mini each ran
eight paired questions with the same inspected rainfall fixture. This isolated
the query step. The scorer checked the first tool result against expected rows
and aggregate values.

| OpenRouter model | Correct first query, existing → simplified | Extra query calls, existing → simplified |
| --- | ---: | ---: |
| Configured model | 3/8 → 7/8 | 16 → 0 |
| GPT-4o mini | 4/8 → 6/8 | 1 → 0 |

The configured model sometimes serialized the nested query as a JSON string.
The simplified tool decodes that form and applies the same validation. Both
models still missed the exact tied-extrema result on the first query. The
fixture and single run per question limit what these results say about
general model accuracy.

### Langfuse verification

A prior Langfuse Cloud greeting confirmed model input and output, name, usage,
and reasoning-token counts. The in-memory exporter audits both chat APIs,
including masking, tool payloads, session grouping, and failure/cancellation
marking. A regression test uses 180 history messages to exercise the span
attribute budget. To verify a deployment, run a retrieval turn and a failed turn
and inspect the generation and tool observations, usage, hierarchy, and session
grouping in Langfuse.
