# Experimental temporal retrieval

Temporal mode is **off by default**. This is an experimental implementation of
the [plan](temporal_retrieval_implementation_plan.md), with incomplete acceptance
and model-quality gates. Read [measured compatibility and failures](temporal_compatibility.md)
before enabling it. It can be expensive: a changed corpus rebuilds a whole graph
sequentially, including application metadata/event matching and Graphiti extraction.

## Install and run

Keep the user's `.env` and `.rag` intact. Ordinary mode needs neither Docker nor
the optional package:

```bash
uv sync --locked
uv run python -m agent_with_tools
```

Opt in using exported settings or your existing configuration:

```bash
uv sync --locked --extra temporal
docker compose -f compose.temporal.yaml up -d
RAG_TEMPORAL_MODE=optional uv run --extra temporal python -m agent_with_tools
```

`optional` tolerates graph/model unavailability and publishes current Qdrant
evidence with temporal status `unavailable`. Temporal calls disclose the outage;
unfiltered fallback leads do not establish historical conclusions. `required`
fails startup without publishing a replacement if the graph cannot be prepared.
Malformed sidecars are fatal in both enabled modes. `off` neither imports Graphiti
nor connects to FalkorDB, extracts metadata, or registers temporal tools.

The CLI never starts Docker. Compose pins the tested image and digest, binds
Redis and Browser to loopback, and uses a named volume mounted at
`/var/lib/falkordb/data`. This image's entrypoint ignores command arguments;
`REDIS_ARGS=--appendonly yes` enables AOF persistence. Browser is at
`http://127.0.0.1:3000`. Stop services with `docker compose -f compose.temporal.yaml stop`;
do not use `down -v` when retaining graph data. A custom host port uses
`FALKORDB_PORT`; Browser uses `FALKORDB_BROWSER_PORT`.

Client authentication supports `FALKORDB_USERNAME` and `FALKORDB_PASSWORD`.
Compose is a loopback-only unauthenticated development service; server-side ACL
configuration must match any client credentials you choose to configure. Do not
expose this development service on a public interface.

## Configuration

| Setting | Default | Meaning |
|---|---|---|
| `RAG_TEMPORAL_MODE` | `off` | `off`, `optional`, `required` |
| `FALKORDB_HOST` / `FALKORDB_PORT` | `127.0.0.1` / `6379` | Graph service; port 1–65535 |
| `FALKORDB_USERNAME` / `FALKORDB_PASSWORD` | unset | Optional client authentication; masked in application logs/traces |
| `RAG_GRAPH_NAMESPACE` | `agentic_rag` | Letter followed by up to 47 letters, digits or underscores |
| `RAG_GRAPH_STRUCTURED_OUTPUT` | `json_schema` | Also supports explicit `json_object`; both validated |
| `RAG_GRAPH_LLM_MAX_TOKENS` | `4096` | Extraction output budget, below model context limit |
| `RAG_GRAPH_LLM_TIMEOUT` | `60` | Positive finite seconds per model/embedding request |
| `RAG_GRAPH_BUILD_TIMEOUT` | `1800` | Whole graph preparation deadline |
| `RAG_GRAPH_QUERY_TIMEOUT` | `5` | All graph work per retrieval, including query embeddings |
| `RAG_GRAPH_SOURCE_TIMEZONE` | `Asia/Bangkok` | Valid IANA timezone for local calendar days |
| `RAG_GRAPH_DEPLOYMENT_REVISION` | empty | Version model weights that change under the same name |
| `GRAPHITI_TELEMETRY_ENABLED` | forced `false` | Set before lazy import; upstream analytics disabled |

All graph LLM roles use `LLM_SERVER`, `LLM_API_KEY`, `RAG_LLM_MODEL`, and any explicit
`REASONING_EFFORT`. Embeddings use the existing embedding endpoint/model/key and
the actual indexed dimension. There is no independent graph model or hosted
default. No LLM reranking occurs. There is one graph LLM HTTP request at a time,
zero transport retries, and at most one JSON/schema repair (two HTTP attempts
total). Incomplete responses, context overflow and oversized graph embedding
inputs fail preparation; evidence is never truncated or silently averaged.
Change the deployment revision to force rebuilding when weights change; if you
cannot version them, set a fresh nonsecret revision string explicitly.

The tested local reasoning model required explicit reasoning configuration for
the application schema. Compatibility smoke success is insufficient to select
settings: inspect the model reports and run the command below on your deployment.

### Diagnose an ingestion failure

`TemporalModelError` indicates a rejected model response, not necessarily a
FalkorDB connection problem. The startup error identifies the build stage and
the generation journal under `RAG_STATE_DIR/generations/<id>/journal.json`.
Check `error_code` and `model_diagnostics`: finish reason, requested output limit,
completion/reasoning token counts when supplied by the server, and content length.
Response text and credentials are excluded. Older journals recorded only
`incomplete_output`, so their exact finish reason cannot be recovered afterward.

If `finish_reason` is `length`, the response exhausted the output budget and is
rejected even if the partial JSON looks valid. Reasoning tokens can consume most
of that allowance. For example, try a larger graph output budget and request
deadline, without changing `.env`:

```bash
RAG_GRAPH_LLM_MAX_TOKENS=8192 RAG_GRAPH_LLM_TIMEOUT=120 uv run --extra temporal python -m agent_with_tools --ingest-only
```

Keep input plus reserved output within the actual model context limit. Lowering
`REASONING_EFFORT` is another option when reasoning dominates the budget; it also
affects the main agent when used for chat. Use the same chosen graph output and
reasoning settings on later startup because they participate in graph identity.
A larger allowance is not proof that extraction or event matching will succeed.
Filtered output, empty responses and context-budget failures have different
remedies; inspect the reported code before changing budgets. Required failures
leave the active manifest intact and do not publish an incomplete graph.

## Source metadata and citations

Optional sidecars are named exactly `report.md.meta.json`. Supported fields:

```json
{
  "title": "River District flood update",
  "published_time": "2026-09-02",
  "updated_time": "2026-09-02T14:30:00+07:00",
  "timezone": "Asia/Bangkok",
  "source_url": "https://example.org/report",
  "document_kind": "update",
  "event_hints": ["September River District incident"]
}
```

Unknown fields and impossible dates are errors. Dates accept ISO year/month/day
precision, offset timestamps, and explicit Thai Buddhist Era dates such as
`๑ กันยายน พ.ศ. ๒๕๖๙`. Ambiguous slash dates and unanchored relative dates stay
unknown when extracted. Sidecars take precedence over extracted metadata, do not
change article text or line numbers, and are not fetched as web content.
Document kinds: `report`, `update`, `retrospective`, `release_note`, `policy`, `other`.

The catalog preserves exact loaded text, revisions, final Qdrant chunk IDs and
both episode-map directions. Application extraction selects precomputed evidence
span IDs; Python resolves them to exact zero-based half-open offsets and matching
quotes. Invented references fail the build. Matching returns validated mention
IDs rather than recalculating offsets. This proves structural provenance, not
semantic truth. Duplicate content stays separate and is not independent corroboration.

Explicit document links support a narrow syntax on its own line:

```markdown
Corrects: [initial estimate](01-initial.md)
Updates: [earlier report](01-initial.md)
Summarizes: [incident coverage](01-initial.md)
```

These create `APP_CORRECTS`, `APP_UPDATES`, and `APP_SUMMARIZES` only for existing
relative sources with validated evidence spans. Other correction/update prose
remains original evidence; sequence alone never creates such edges.

## Queries and limitations

Ordinary search ranking stays dense/BM25 RRF. With a ready temporal catalog it
adds bounded event handles without a graph round trip. The model can then call:

```text
search_temporal_documents("River District flood", seed_chunk_id="<returned UUID>", limit=8)
get_event_timeline(event_id="<returned event ID>")
get_event_timeline(event_id="<returned event ID>", known_by="2026-09-03")
search_temporal_documents("road state", event_id="<returned event ID>", valid_at="2026-09-04T12:00:00+07:00")
```

`event_start`/`event_end` select incident-time overlap in `[start,end)`.
`valid_at` requires an explicitly grounded state start and obeys half-open ends;
unknown/partial state intervals remain uncertain. Proposed actions are excluded
from established states. An undocumented end does not prove continued validity.
`known_by` restricts source availability: an instant is inclusive, while a date
means the exclusive start of the next local day. Partial publication periods must
be definitely before the cutoff; unknown publication dates are excluded and
counted. A later known update excludes the current revision when earlier wording
is unavailable. This is not a retained history of past database states.

Reports about later observations are not automatically corrections. Latest
orders observation time rather than promoting a newly published retrospective
to a current development. Unknown dates retain their unknown precision. Current
Graphiti fact wording is discovery-only and is not returned as a historical fact.
Descriptions come from visible source mentions. Cite original passages using
`[source filename, lines X-Y]`. Scores are not confidence probabilities.

Timelines return at most eight passages. Larger timelines sample first/last and
intermediate stages on page one, then return remaining entries via `next_cursor`.
Keep the same event, filters, ordering and limit. Rebuilds invalidate IDs/cursors.
Returned passage text is capped at 16,000 characters, other metadata at 8,000.
Budgets and unknown dates are disclosed; no complete-timeline claim is made.

Matching is deliberately conservative about scope and dates. Bilingual aliases,
ambiguous incident identity, multi-incident windows, contradictions, and extraction
quality still require evaluation. Broad graph hubs never authorize expansion;
only application memberships do. `facts` remains empty because Graphiti's current
wording is not adequate proof of semantic/historical source support. The full
D/R/L matrix, actual-model quality targets and final-answer audits are outstanding.

## State, recovery and cleanup

`.rag/index.json` is the publication point, selecting one Qdrant/graph/catalog
generation. Sources and catalogs are immutable during chat. Builds journal under
`.rag/generations/<id>/journal.json`; checksummed catalogs live beside them.
Enabled publication retains `.rag/previous-index.json` and its coherent pair.
There is no distributed transaction. Interrupted builds remain unselected and
cannot be attached to a different Qdrant corpus.

After a graph outage, restore service and rerun startup. Health/ownership/episode
checks precede reuse; unhealthy or missing graphs are rebuilt according to mode.
An unchanged healthy graph performs zero extraction. To recover a previous
generation, stop the CLI, back up state, restore the previous manifest and its
matching articles/configuration, and restart. The startup input check still
applies; restoration is not permission to serve stale evidence as current.
Never remove Qdrant's lock. Do not run copied state directories concurrently;
the persisted workspace identity binds the state root. For independent clones,
use a fresh state directory and rebuild.

Orphan graphs/generation files are retained for explicit review rather than
automatically deleting uncertain ownership. To remove one owned orphan, replace
the placeholder below with its exact 32-character hexadecimal build-journal ID:

```bash
uv run --extra temporal python -m agent_with_tools.temporal_admin --generation 'REPLACE_WITH_32_HEX_BUILD_ID'
uv run --extra temporal python -m agent_with_tools.temporal_admin --generation 'REPLACE_WITH_32_HEX_BUILD_ID' --apply
```

The command acquires the embedded lock, rejects active/retained generations,
checks the exact namespace/workspace/build name and graph ownership marker, then
deletes only that graph and generation directory. Missing ownership markers are
refused for manual investigation. It does not globally clear Redis or reclaim
unreferenced Qdrant collections; retained/orphan storage growth remains an
operational limitation. Back up both `.rag` and the named volume while the CLI
and service are stopped; check restoration in an isolated volume before relying
on a backup. Never use global graph deletion or `FLUSHALL`.

## Browser inspection

Select the exact `temporal.graph_name` in the active manifest; never guess a graph
from a source filename or event ID. These read-only queries were checked on the
synthetic application graph:

```cypher
MATCH (g:AppGeneration) RETURN g.workspace, g.generation, g.status, g.episodes
```

```cypher
MATCH (d:AppDocument)-[r:APP_DESCRIBES]->(e:AppEvent)
RETURN d.source, e.id, r.certainty, r.support LIMIT 20
```

```cypher
MATCH (d:AppDocument)-[r:APP_HAS_EPISODE]->(e:Episodic)
RETURN d.source, e.uuid, r.chunk_id LIMIT 20
```

Application event anchors are separate from Graphiti `Entity` nodes. Browser
shows relationships and evidence mappings; it is not a timeline UI.

For the interactive graph canvas, return nodes and relationships instead of only
the scalar columns above:

```cypher
MATCH (d:AppDocument)-[r:APP_DESCRIBES]->(e:AppEvent)
RETURN d, r, e LIMIT 50
```

```cypher
MATCH (d:AppDocument)-[r:APP_HAS_EPISODE]->(p:Episodic)
RETURN d, r, p LIMIT 50
```

Inspect node/edge properties for source revisions, evidence spans and chunk IDs.
The [Browser UI guide](https://docs.falkordb.com/browser/ui) describes the canvas
and property panels. Raw Browser queries inspect the current graph and do not
apply the application's historical publication filters. Use the temporal tools
and source catalog to examine dates and filtered timelines.

## Validation and model evaluation

```bash
uv sync --locked
uv run python -m unittest discover -s tests -v
uv run python -m evaluations.compare_lexical --output /tmp/lexical-results.json
uv sync --locked --extra temporal
ruff check agent_with_tools evaluations/temporal tests/test_temporal*.py
ty check agent_with_tools evaluations/temporal tests/test_temporal*.py
RAG_RUN_FALKORDB_TESTS=1 FALKORDB_PORT=6379 uv run --extra temporal python -m unittest tests.test_temporal_integration -v
uv run --extra temporal python -m evaluations.temporal.smoke --documents 4 --output /tmp/temporal-smoke.json
uv run --extra temporal python -m evaluations.temporal.evaluate --output /tmp/temporal-evaluation.json
```

Ruff and ty must be installed as development tools. Install the temporal extra
before type checking so ty can resolve the pinned Graphiti interfaces. These
static checks do not require a running graph service or model. Their scope covers
all application modules and the temporal evaluation/test code. Credential-safe
cross-provider exception boundaries retain narrowly documented `BLE001`
exemptions; no project-wide lint or type rules are disabled.

Both model runners require real local endpoints and an already running FalkorDB;
`--host`/`--port` select it. They use temporary sources/state and unique graphs,
retain test graphs for inspection, and never touch the user's corpus or upload
Langfuse datasets. The evaluation contains 24 author-created documents and 36
frozen cases; human review is required before claiming quality. Retrieval-only
metrics do not measure agent-selected tool use or final-answer semantic support.
Default tests use fake graph/model adapters; real database tests are explicit opt-in.
