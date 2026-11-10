# Document graph operations

Graph enrichment adds document relationships to the existing PyThaiNLP + Qdrant
semantic/BM25 retrieval. It changes neither passage chunking nor ranking. Source
passages remain the evidence for answers; graph metadata is a discovery aid.
The feature defaults off. Historical compatibility reports and the previous
whole-document implementation plan do not validate this redesign.

## Install and run

```bash
uv sync --locked --extra temporal
docker compose -f compose.temporal.yaml up -d
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools --ingest-only
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools
```

The endpoint must support structured Chat Completions (`json_schema` or
`json_object`). Chat's Responses fallback is separate and unchanged. Compose pins
FalkorDB 4.22.2 and its digest, binds Redis/Browser to loopback, and persists AOF
data. The CLI does not start Docker. Stop with `docker compose -f compose.temporal.yaml stop`;
retain the volume when keeping published graphs.

Chat opens once ordinary retrieval is ready, reusing an unchanged graph or
starting background enrichment. Graph failure leaves passage retrieval usable.
Closing cancels unfinished requests; completed jobs persist. Restarting resumes
from those checkpoints. A process must remain running to finish work; use
`--ingest-only` for a blocking build. There is no independent worker daemon.
The same store owns embedded Qdrant and graph work; do not start another process
against that state directory while chat is running.

## Configuration

Existing `.env`, chat settings, PyThaiNLP configuration and articles remain intact.
Exported variables override `.env`. See [the example](../.env.example).

| Variable | Default | Meaning |
|---|---|---|
| `RAG_TEMPORAL_MODE` | `off` | `off`, `optional` or `required`. |
| `FALKORDB_HOST` / `FALKORDB_PORT` | `127.0.0.1` / `6379` | Graph connection. |
| `FALKORDB_USERNAME` / `FALKORDB_PASSWORD` | unset | Optional credentials; never log. |
| `RAG_GRAPH_NAMESPACE` | `agentic_rag` | Owned graph prefix. |
| `RAG_GRAPH_STRUCTURED_OUTPUT` | `json_schema` | Or explicit `json_object`. |
| `RAG_GRAPH_LLM_MAX_TOKENS` | `4096` | Per-call ceiling, internally capped at 4096. |
| `RAG_GRAPH_LLM_TIMEOUT` | `60` | Model request timeout in seconds. |
| `RAG_GRAPH_BUILD_TIMEOUT` | `1800` | Build deadline in seconds. |
| `RAG_GRAPH_QUERY_TIMEOUT` | `5` | Graph query/reuse deadline. |
| `RAG_GRAPH_SOURCE_TIMEZONE` | `Asia/Bangkok` | Default publication/date timezone. |
| `RAG_GRAPH_DEPLOYMENT_REVISION` | empty | Change when model weights change behind the same name. |
| `RAG_GRAPH_SECTION_BYTES` | `12000` | Section UTF-8 byte limit, 512–16000. |
| `RAG_GRAPH_MAX_SECTIONS` | `4` | Selected sections per article, 1–128. |
| `RAG_GRAPH_CANDIDATE_LIMIT` | `4` | Neighbors per article/incident candidates, 1–32. |
| `RAG_GRAPH_EVIDENCE_LIMIT` | `3` | 2000-byte evidence passages per comparison side, 1–8. |
| `RAG_GRAPH_CONCURRENCY` | `1` | Concurrent section requests, 1–8. |
| `RAG_GRAPH_EVENT_ENRICHMENT` | `false` | Explicit additional incident/timeline work. |
| `RAG_GRAPH_REASONING_EFFORT` | `low` | Graph-only reasoning; blank omits it. |

Graph reasoning does not change chat `REASONING_EFFORT`. The model context must
fit actual input/schema plus reserved output. Raising timeouts does not accelerate
inference. The former whole-document 32768-token command is historical; the new
pipeline caps all graph outputs at 4096. Measure concurrency against available
model memory/throughput and competing chat traffic.

### Diagnose an ingestion failure

Read `RAG_STATE_DIR/generations/<id>/journal.json`. It records status, stage,
classified error, safe model finish/token diagnostics, build duration, job counts,
cache hits, stage timings and aggregate model request/token statistics. It never
contains prompts, credentials or arbitrary provider messages.

`finish_reason=length` means incomplete model output; lower graph reasoning or
simplify extraction rather than raising output beyond the internal cap. A
`context_budget` section remains unprocessed. If every selected section fails that
budget, the source is `context_exceeded`; ordinary search remains available.
Bad evidence IDs receive one repair, then fail without publishing invalid evidence.
Schema/JSON repair is separately bounded in the structured client; HTTP transport
retries remain disabled. Fix endpoint/service problems and restart ingestion;
completed validated jobs are reused. No index/volume deletion is necessary.

## Source metadata and citations

UTF-8 articles and their original text stay intact. Sidecars such as
`report.md.meta.json` can specify `published_time`, `updated_time`, `timezone`,
`title`, `source_url` and `document_kind`. Invalid operator metadata fails enabled
ingestion before staging an index. Dates are grounded in explicit source evidence;
unknown dates remain unknown. Sidecars do not affect article citation line numbers.

Graph evidence uses original zero-based half-open character spans and exact quotes.
Model selectors are explicit IDs, never character offsets. Cached evidence is
validated again before reuse. Every ordinary chunk retains stable document ID and
content revision. `read_document` pages immutable original text, not overlapping
chunk concatenations. `search_articles(document_ids=[...])` filters both dense and
BM25 branches without changing ranking.

## Queries and limitations

Use `search_document_graph` for related-document discovery, then
`get_document_relationships`, `read_document` or existing scoped passage search.
A relationship must improve the evidence for the question before inclusion in an
answer. It is not automatically a relevant or true answer claim.

Graph-only sectioning prefers paragraph/line/space boundaries. The first section
and content-ranked samples are extracted once; metadata aggregation is deterministic.
Cards report `graph_coverage` total/selected/processed sections and completeness.
Sampling deliberately trades missed links for speed. Complete section processing
still does not establish complete semantic coverage. Original text is always retained.

Metadata postings shortlist neighbors, capping common postings at 200. The union
has at most N times the configured neighbor limit comparisons. Each comparison
receives bounded relevant original passages from both sides. The graph supports
`APP_RELATED_SUBJECT`, `APP_SAME_INCIDENT`, `APP_ELABORATES`, `APP_UPDATES`,
`APP_CORRECTS`, `APP_CONTRADICTS` plus explicit-source `APP_SUMMARIZES` compatibility.
Edges carry certainty and source evidence. Chronology alone never proves semantic
links; shared location/topic does not prove incident identity. An absent edge is
not proof of unrelatedness. Coverage counts report candidate/evaluated/oversized
pairs and shortlist truncation.

Graph discovery retains metadata/BM25 seeds and bounded one-hop expansion (8 seeds,
64 examined edges, 32 added documents). Pages allow 1–8 results with 16000 metadata
characters; reads allow up to 12000 original characters. Follow returned cursors/
offsets with identical filters. No query-time model extraction or graph writes occur.
Pending/failed graph status is explicit; ordinary passage search continues.

### Publication cutoffs and retained event tools

`known_by` filters source availability on both relationship endpoints and supports.
Unknown publication dates are excluded. Date-only cutoffs include the local day;
instant cutoffs are inclusive. A revision updated after a cutoff cannot represent
its earlier wording. Reads and ordinary search do not apply publication cutoffs:
use document IDs admitted by graph discovery and maintain that constraint.
Generation-wide coverage counts are withheld from historical queries.
Unused query date filters accept JSON `null`, empty/whitespace strings, and
case-insensitive `"None"`/`"null"` strings as no constraint. Prefer JSON `null`;
requested historical cutoffs must still be supplied as actual dates or offset
timestamps. Other malformed dates fail instead of broadening retrieval. This
applies to `known_by`, `event_start`, `event_end` and `valid_at`, not IDs or cursors.

Incident enrichment defaults off; enable it explicitly when incident timelines
are needed. It adds scoped section mentions, attribute-indexed candidate blocking,
date/scope guards and bounded cached identity comparisons. `search_temporal_documents`
and `get_event_timeline` retain event/observation/validity/publication distinctions,
source support and conservative filters. Disabled/partial incident coverage never
means no incidents. Document relationships require no incident pass.

## State, recovery and cleanup

`off` exposes ordinary tools without graph dependencies. With blocking
`--ingest-only`, `required` preserves the active manifest on graph failure;
`optional` can publish current passages with explicit unavailability. Chat in both
enabled modes publishes current passages and enriches in the background, retaining
the previous coherent snapshot for recovery. Graph failures do not disable ordinary
retrieval. Old graphs are never substituted as current evidence.

Validated request jobs live in `graph_jobs.sqlite3` (SQLite WAL, FULL synchronous
writes). Their identity includes actual input, schema/instructions/stage/policy,
model endpoint/deployment and graph reasoning/output/context settings. Unrelated
corpus, embedding or candidate settings do not invalidate section results.
Changed source revisions invalidate affected pair decisions; unrelated pairs reuse
results. Completed jobs survive interrupted builds, in-flight jobs retry on restart,
and invalid cache data is recomputed. Old `document_cache` files are unused.

Graph policy 3 rebuilds old graph generations without changing the Qdrant index
identity. Each build uses an immutable owned graph; provenance, ownership and
catalog checks precede publication. Chat sessions use the Qdrant fingerprint so
background completion does not reset history. Keep `.env`, source articles, active
and previous manifests/catalogs and graph volume together when backing up. Stop
the application first; never copy a live embedded-Qdrant directory. Test restores
before relying on backups. State copied to a new location needs deliberate
workspace identity migration; do not bypass the existing state-root guard.

Owned orphan cleanup remains explicit:

```bash
uv run --extra temporal python -m agent_with_tools.temporal_admin --generation <exact-journal-id>
# After reviewing that candidate:
uv run --extra temporal python -m agent_with_tools.temporal_admin --generation <exact-journal-id> --apply
```

It refuses active/retained generations or ownership mismatches and respects the
embedded lock. Checkpoint/database/orphan artifacts can grow; retain sufficient
disk space and archive retired states during maintenance. Do not delete the
working index or graph volume as a rebuild shortcut.

## Browser inspection

Select the exact ready graph in the active manifest, as shown in
[README](../README.md#visualize-the-published-graph). Browser is at loopback port
3000; it does not enforce publication cutoffs.

```cypher
MATCH (d:AppDocument)-[r]->(other:AppDocument)
RETURN d, r, other LIMIT 50
```

```cypher
MATCH (d:AppDocument) RETURN d LIMIT 50
```

Inspect `extraction_status`, document metadata/coverage and relationship
`evidence`/`certainty`. A readiness marker means the published generation passed
structural checks, not that every possible relationship was extracted.

## Validation and model evaluation

Run the full suite, Ruff and ty using the [README commands](../README.md#test-and-evaluate).
Deterministic checks cover ordinary-result isolation, Unicode offsets, request
budgets, incremental section/pair reuse, corrupted cache, interruption/resume,
background failure/cancellation, source revisions, historical visibility and
source-backed correction discovery. Live FalkorDB tests validate ownership and
reopen behavior without a model.

`evaluations.temporal.graph_benchmark` copies configured articles into isolated
retained state next to its output report. It runs actual configured models, checks
cold/reused ingestion, coverage, zero query/reuse extraction and ordinary result
stability, and records per-stage/model metrics. It never writes production `.rag`
or articles. Its uniquely owned graph/state are retained for inspection. Legacy
smoke/evaluation runners explicitly enable incident enrichment. Their synthetic
labels still require review and do not prove answer quality.

Production capacity and answer accuracy require a specified workload/hardware,
latency/freshness targets and reviewed question/evidence labels. Passing deterministic
and live smoke tests establishes those tested properties, not arbitrary scale,
GPU isolation, backup restoration, multi-process service operation or final-answer
accuracy. Embedded Qdrant remains single-owner by design.
