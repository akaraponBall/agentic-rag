# Experimental temporal retrieval

Graph mode remains **off by default** under `RAG_TEMPORAL_MODE`. The approved
[document graph redesign](temporal_retrieval_implementation_plan.md) uses the graph
as a book index alongside unchanged Qdrant dense/BM25 passage retrieval. Graphiti
supplies the structured LLM client for full-document extraction and bounded
relationship assessment; the application owns FalkorDB `AppDocument` nodes and
supported document edges. It does not use Graphiti automatic entity/episode
extraction or create `Entity`/`Episodic` nodes.

This guide describes the implemented document graph redesign. Existing
[compatibility measurements](temporal_compatibility.md) predate it and do not
validate the new path. Documentation checks do not establish live service compatibility or model quality. Legacy event search and
timeline tools are retained; their existence does not require the old graph schema.

## Install and run

Keep the user's `.env`, `.rag` and articles intact. Ordinary mode needs neither
Docker nor the optional package:

```bash
uv sync --locked
uv run python -m agent_with_tools
```

Opt in with the existing settings:

```bash
uv sync --locked --extra temporal
docker compose -f compose.temporal.yaml up -d
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools --ingest-only
RAG_TEMPORAL_MODE=required uv run --extra temporal python -m agent_with_tools --verbose
```

`required` fails startup without publishing a replacement on graph preparation
failure. `optional` permits a verified current Qdrant/catalog generation with
graph status `unavailable`; tools disclose that status. An older graph must never
be attached to different current sources. Malformed sidecars fail startup in both
enabled modes. `off` neither imports Graphiti nor connects to FalkorDB, extracts
metadata or registers document/legacy temporal tools. Stable document identity
and document-filtered Qdrant search also work with mode off. `read_document` is
registered only in enabled modes and can read graph-unprocessed sources.

An explicitly `context_exceeded`/unprocessed source is a disclosed coverage gap,
not a silently successful extraction or an interrupted graph build. A ready
published generation can include such sources while Qdrant remains available.
Other graph/model failures follow the mode policy above.

The CLI never starts Docker. Compose pins FalkorDB 4.22.2 and its digest, binds
Redis/Browser to loopback and mounts its named AOF volume at
`/var/lib/falkordb/data`. The image uses `REDIS_ARGS=--appendonly yes`. Browser is
at `http://127.0.0.1:3000`. Stop with
`docker compose -f compose.temporal.yaml stop`; retain the volume for indexed data.
Custom ports use `FALKORDB_PORT` and `FALKORDB_BROWSER_PORT`. Client username/password
must match any separately configured server ACL; the supplied service is an
unauthenticated local development service.

## Configuration

| Setting | Default | Meaning |
| --- | --- | --- |
| `RAG_TEMPORAL_MODE` | `off` | `off`, `optional`, `required`; existing switch also controls the document graph. |
| `FALKORDB_HOST` / `FALKORDB_PORT` | `127.0.0.1` / `6379` | Graph service; port 1–65535. |
| `FALKORDB_USERNAME` / `FALKORDB_PASSWORD` | unset | Optional client authentication, masked in logs/traces. |
| `RAG_GRAPH_NAMESPACE` | `agentic_rag` | Letter followed by up to 47 letters, digits or underscores. |
| `RAG_GRAPH_STRUCTURED_OUTPUT` | `json_schema` | Also permits explicit `json_object`; application validation in either mode. |
| `RAG_GRAPH_LLM_MAX_TOKENS` | `4096` | Graph extraction/matching output allowance, below model context limit. |
| `RAG_GRAPH_LLM_TIMEOUT` | `60` | Positive finite seconds per graph model request. |
| `RAG_GRAPH_BUILD_TIMEOUT` | `1800` | Whole graph preparation deadline. |
| `RAG_GRAPH_QUERY_TIMEOUT` | `5` | Per-retrieval graph deadline; discovery uses no query embeddings. |
| `RAG_GRAPH_SOURCE_TIMEZONE` | `Asia/Bangkok` | IANA timezone for local dates/cutoffs. |
| `RAG_GRAPH_DEPLOYMENT_REVISION` | empty | Version weights changed behind an unchanged deployment name. |
| `GRAPHITI_TELEMETRY_ENABLED` | forced `false` | Upstream analytics disabled before lazy import. |

The structured client uses `LLM_SERVER`, `LLM_API_KEY`, `RAG_LLM_MODEL` and explicit
`REASONING_EFFORT`. It uses Chat Completions separately from the conversational
Responses fallback. Document discovery uses metadata plus Qdrant BM25; legacy
graph discovery is lexical too. Neither makes graph query embedding calls.
Ordinary dense Qdrant search retains its configured embeddings. No hosted default
or LLM reranker.
Graphiti is a client dependency, not an automatic graph builder in this design.

The graph call budget is one LLM HTTP request at a time, zero transport retries
and at most one JSON/schema repair (two HTTP attempts total), within request/build
deadlines. Input, schema/instructions and reserved output must fit
`TOTAL_CONTEXT_LENGTH` as actually configured on the server. Full-document
extraction uses the original text, not BM25-normalized text or Qdrant windows.
No graph query embedding or LLM reranking is performed.

### Diagnose an ingestion failure

Safe startup errors identify the stage and generation journal under
`RAG_STATE_DIR/generations/<id>/journal.json`. Inspect the error code and bounded
finish-reason/token/content-length diagnostics; raw response text and credentials
stay out of JSONL/journals. `TemporalModelError` is not necessarily a database
connection problem.

`finish_reason=length` means output was incomplete and must be rejected even if
partial JSON parses. Reasoning tokens can consume the output allowance. For an
output-budget failure, a larger allowance/deadline can be tried with exported
settings, keeping the local `.env` intact:

```bash
RAG_GRAPH_LLM_MAX_TOKENS=8192 RAG_GRAPH_LLM_TIMEOUT=120 uv run --extra temporal python -m agent_with_tools --ingest-only
```

Keep input plus output within the actual window. Lower reasoning effort may help
output exhaustion, but changes the extraction configuration/cache identity and
also affects chat. This command is not a remedy for a complete document that
cannot fit: record `context_exceeded`, leave graph extraction unprocessed and
retain Qdrant/search/read access. Never truncate, split extraction into windows
or summarize the document to make it appear processed. Long-document extraction
is deferred. Empty/filtered output, invalid support, context overflow and service
failure need distinct diagnoses. Failed required builds preserve the active pair.

## Source metadata and citations

Optional sidecars are named exactly `report.md.meta.json`:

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

Unknown fields and impossible configured dates are errors. Existing date forms
include ISO year/month/day precision, offset timestamps and explicit Thai Buddhist
Era dates such as `๑ กันยายน พ.ศ. ๒๕๖๙`. Ambiguous slash dates and unanchored relative
dates remain unknown when extracted. Sidecars take precedence, do not change
article text or line numbers and are not fetched as web content. Document kinds
remain `report`, `update`, `retrospective`, `release_note`, `policy`, `other`.

Every Qdrant chunk carries stable `document_id` and `document_revision`, regardless
of graph mode. Tool arguments refer to that same document identity.
Content edits change revision; path identity survives chunk splitting. The
immutable catalog preserves exact original text, revisions, final chunks and
validated source spans. Legacy internal `episodes`/`chunk_episodes` keys map one
ready document handle to its final `chunk_ids` and back for temporal-tool
compatibility; these are not Graphiti nodes or per-chunk extraction. Whole-document
reads use the published snapshot rather than changed files.

Spans use zero-based half-open character offsets and exact matching quotes;
Python validates text and computes citation lines. This establishes structural
provenance, not semantic truth. Cite `[source filename, lines X-Y]`, and label
sidecar metadata as such. Duplicate content stays separate and does not count as
independent corroboration.

Dates attach to scoped incident/observation/state mentions. A report may cover
several events or versions; do not assign every assertion its first date.
Publication describes source availability and remains distinct from incident,
observation, validity and ingestion time.

## Queries and limitations

The additional document tools and filtered search signature are:

```text
search_document_graph(query, limit=4, offset=0, known_by=None)
get_document_relationships(document_id, limit=8, offset=0, known_by=None)
read_document(document_id, offset=0, max_chars=12000)
search_articles(query, limit=4, document_ids=None)
```

Start with document discovery, inspect a returned document's relationships, then
read original text or search chunks restricted to selected `document_ids`.
Ordinary corpus-wide dense/BM25 RRF remains available with no filter. The optional
list of at most 100 IDs applies to both retrieval branches before ranking/limiting; unknown/stale IDs must
not silently broaden search. Search still returns 1–8 chunks for a 1–4,000
character query; `read_article_chunk` retains neighbors 0–2 on each side.

Graph discovery accepts limits 1–8 (default four documents); relationship pages
accept 1–8 (default eight edges). Their nonnegative offsets count results. Both
have a 16,000-character serialized metadata budget, so pages may be shorter.
Document reads accept 1–12,000 characters (default 12,000) and a nonnegative
character offset. Follow `next_offset` with the same query/filters. Metadata and
support excerpts can be explicitly shortened; original source reads stay exact.
This response shortening is separate from the prohibition on truncating extraction
input. Pagination cannot recover candidate pairs never examined.

Discovery uses lexical document cards plus up to eight Qdrant BM25 chunks, then
one-hop saved relationships from up to eight seeds. Expansion examines at most
64 edges and adds at most 32 documents, with truncation disclosed. It performs no
query embedding or extraction/matching LLM call. Passage `search_articles` retains
its independent dense/BM25 RRF.

The stored relationships are `APP_RELATED_SUBJECT`, `SAME_INCIDENT`, `ELABORATES`,
`UPDATES`, `CORRECTS` and `CONTRADICTS`. They carry source support and certainty.
Subject overlap is weaker than incident identity. Elaboration/update/correction
edges point from the elaborating/updating/correcting source to its target;
subject/incident/contradiction links are symmetric in meaning. Certainty is an
application assessment, not a calibrated probability. Inspect support before
using a derived relationship in an answer.

Matching uses an inverted metadata index over topics, entity labels, title and
description, **not exhaustive document pairs**. Each document shortlists at most
12 neighbors; postings are sorted/capped once per term at 200 documents before
scoring. Deduplication
across endpoints means a document can participate in more than 12 comparisons.
Oversized complete pair payloads are skipped and counted. `relationship_coverage`
reports `candidate_pairs`, `evaluated_pairs`, `context_exceeded_pairs`,
`non_exhaustive` and `candidate_limit_reached`. Coverage remains nonexhaustive even
when no cap was reached; `known_by` withholds generation-wide counts.

Whole-document extraction is cached at `settings.state/document_cache/<key>.json`.
The key includes source/text/sidecar, local model/endpoints/deployment revision,
embedding settings, structured format, timezone, output/context/reasoning settings,
schema/policy, namespace and implementation hashes. Compatible cached extraction
does not eliminate relationship matching calls. Code changes, including candidate
policy changes in the ingestion module, can invalidate extraction cache. Cache
reuse does not make coverage exhaustive or establish graph readiness.

An absent edge does not prove unrelatedness; stored edges do not establish
complete incident coverage. Chronology
alone does not establish updates, corrections or contradictions; different counts
observed on different dates may both be accurate. The graph is a discovery index,
not a truth adjudicator.

### Publication cutoffs and retained event tools

`known_by` on discovery/relationships restricts source availability. An offset
instant is inclusive; a date includes the whole configured local day via an
exclusive next-day bound. Partial publication periods must be definitely before
the cutoff. Unknown publication dates are excluded and counted. A known later
update excludes the current revision if earlier wording is unavailable. This is
not a retained history of all source or database revisions.

Both endpoints, support and derived descriptions must be visible. Withhold future
summaries, titles, corrected values and relationship explanations, even if one
support span predates the cutoff. Raw `read_document` has no `known_by` parameter:
use admissible discovery results/revisions and maintain the cutoff when reading.
Likewise an ordinary chunk search alone does not establish historical visibility.

Legacy `search_temporal_documents` and `get_event_timeline` remain available in
enabled modes with returned event/chunk handles:

```text
search_temporal_documents("River District flood", seed_chunk_id="<returned UUID>", limit=8)
get_event_timeline(event_id="<returned event ID>", known_by="2026-09-03")
search_temporal_documents("road state", event_id="<returned event ID>", valid_at="2026-09-04T12:00:00+07:00")
```

They retain scoped `[event_start,event_end)` incident windows, explicitly grounded
`valid_at` state applicability and independent publication cutoffs. Proposals do
not establish completed states; absent validity bounds remain uncertain. Latest
observation order does not promote a newly published retrospective to a current
development. Catalog mentions/event handles retain compatibility without automatic
Graphiti entities or episodic provenance. Each mention supports a primary
`evidence_id` plus up to eight additional `evidence_ids` for separate date/header
text. Catalog `evidence` retains the primary anchor, `evidences` the exact validated
spans, and `support_chunk_ids` all supporting final chunks. Legacy retrieval/ranking
uses all those chunks rather than just the first.

Legacy incident matching compares at most 20 representative incidents per mention,
sending scoped metadata/support without repeated nested temporal evidence. An
oversized comparison (`context_budget`) leaves identity uncertain/unresolved and
adds a warning/count instead of aborting graph preparation. At most 20 uncertain
links are retained. Whole-document extraction caps mentions, topics and entity
labels at 20 each; relationship extraction caps relations at six per candidate
pair. These limits are another reason complete input is not exhaustive coverage.

Legacy timelines return at most eight passages, 16,000 passage characters and
8,000 metadata characters per response. Entry `event_time`, `observation_time`
and `published_time` retain their values, bounds, precision, timezone and origin
without nested evidence quotes, keeping full-document quotes from consuming the
metadata budget and displacing entries. Exact character `support_offsets`,
`document_id` and `document_revision` locate the original support for
`read_document`. Returned `support_chunk_ids` lists are capped at eight, with
`support_chunk_ids_total` and `support_chunk_ids_truncated` disclosing the full
count and any omission; this does not cap the catalog support used for retrieval.
Follow `next_cursor` with the same event,
filters, ordering and limit; rebuilds invalidate generation-scoped IDs/cursors.
All tools share existing turn/context limits. No query-time extraction/matching
LLM calls or graph writes. Optional unavailable fallback leads are explicitly
unfiltered unless validated catalog metadata can satisfy the requested filter.

## State, recovery and cleanup

`.rag/index.json` selects one coherent Qdrant/graph/catalog generation. Source
snapshots/catalogs are immutable during chat. Journals and checksummed catalogs
live under `.rag/generations/<id>/`; enabled publication retains the previous
coherent manifest/artifacts. There is no distributed database transaction.

The redesign bumps graph/catalog schema to **2**: rebuild old entity/episode
generations in a new owned graph, never relabel or mutate the active old graph.
Old Qdrant collections missing `document_id`/revision require one staged rebuild,
including mode off. After that payload migration, graph-only changes may reuse
compatible Qdrant chunks. Publication verifies statuses, identities/revisions,
edge support, counts, checksums and ownership before replacing the manifest.
Explicit unprocessed statuses are coverage, not permission to publish unfinished
artifacts. A ready graph does not promise every document/pair was processed.

Extraction cache entries are keyed by full content/configuration and revalidated
before reuse. Changes to source/metadata, schema/prompt, model/deployment revision,
output/context/reasoning policy invalidate affected entries. A healthy unchanged
generation reuses state without extraction; a graph rebuild may reuse extraction
while still performing matching. Do not attach cached or old graph records to
incompatible current revisions.

After an outage, restore service and rerun startup; validate health, ownership,
schema and catalog support before reuse. To restore a previous generation, stop
the CLI, back up state and restore the matching manifest, artifacts and inputs.
Startup validation still applies. Never remove Qdrant's lock or run copied state
roots concurrently. Independent clones need fresh state/workspace identity.

Owned orphans remain for explicit review. Existing scoped cleanup uses the exact
32-character hexadecimal generation journal ID:

```bash
uv run --extra temporal python -m agent_with_tools.temporal_admin --generation 'REPLACE_WITH_32_HEX_BUILD_ID'
uv run --extra temporal python -m agent_with_tools.temporal_admin --generation 'REPLACE_WITH_32_HEX_BUILD_ID' --apply
```

Cleanup must reject active/retained generations and uncertain ownership. It
removes only the selected owned graph/artifacts, not global Redis data. Retained
artifacts/cache and unreferenced Qdrant collections can grow; account for storage.
Back up `.rag` and the named volume with CLI/service stopped, and verify restores
in isolation. Do not use global graph deletion or `FLUSHALL`.

## Browser inspection

Select the exact ready `temporal.graph_name` in the active manifest, using the
[README readiness command](../README.md#visualize-the-published-graph). Never use
an old graph as a substitute for unavailable current evidence. These read-only
queries describe the redesigned schema; they have not been live-validated by this
documentation change.

The six relationship meanings use stored labels `APP_RELATED_SUBJECT`,
`APP_SAME_INCIDENT`, `APP_ELABORATES`, `APP_UPDATES`, `APP_CORRECTS` and
`APP_CONTRADICTS`. Legacy explicit summary references retain `APP_SUMMARIZES`;
include that label when inspecting those compatibility links. Edge `evidence`
and nested document metadata are JSON properties; certainty is `accepted` or
`uncertain`. Entity label strings on document cards are not Graphiti entity nodes.

For documents including those with no stored edges:

```cypher
MATCH (d:AppDocument) RETURN d LIMIT 50
```

For the graph canvas, return document nodes and relationships:

```cypher
MATCH (d:AppDocument)-[r]->(other:AppDocument)
WHERE type(r) IN ['APP_RELATED_SUBJECT', 'APP_SAME_INCIDENT', 'APP_ELABORATES',
                 'APP_UPDATES', 'APP_CORRECTS', 'APP_CONTRADICTS']
RETURN d, r, other LIMIT 50
```

For a table of relationship support and certainty:

```cypher
MATCH (d:AppDocument)-[r]->(other:AppDocument)
WHERE type(r) IN ['APP_RELATED_SUBJECT', 'APP_SAME_INCIDENT', 'APP_ELABORATES',
                 'APP_UPDATES', 'APP_CORRECTS', 'APP_CONTRADICTS']
RETURN d.source, type(r), other.source, r.certainty, r.evidence LIMIT 50
```

Inspect document revisions/extraction status and relationship support in property
panels/catalogs. This is a document relationship view, not a timeline. Sorting by
publication does not create semantic edges, and raw Browser queries do not apply
`known_by`. Use application tools for historical visibility. No Graphiti
entity/episodic nodes or old episode queries are part of the redesigned view.

## Validation and model evaluation

Commands below are validation entry points, not a record of checks run for this
documentation update. Interpret results against the implemented schema and inspect report status;
earlier stored reports do not validate this redesign.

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

Ruff/ty are separate development tools. Default tests use deterministic graph/model
fixtures; loopback fixtures need sockets and first-use BM25 may need downloads.
Real database/model checks are opt-in, require the corresponding service/endpoints
and use temporary articles/state and unique owned graphs. Model runners accept
explicit `--host`/`--port`, retain graphs for inspection and do not upload Cloud
datasets or touch the user's corpus/state.

The frozen evaluation has 24 synthetic documents and 36 cases with unreviewed
labels. Report failures before retrieval scores. Extend evaluation for all six
relationships, support/certainty, scoped dates, candidate coverage, oversized
documents, cache reuse and migration. Compare baseline and graph-assisted retrieval
at equal context budgets. Retrieval metrics do not prove agent routing or final
answer support. See the [evaluation notes](../evaluations/temporal/README.md) and
[acceptance gates](temporal_retrieval_implementation_plan.md#9-implementation-sequence-and-acceptance-gates).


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
