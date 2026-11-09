# Temporal document retrieval implementation plan

Status: experimental partial implementation; full acceptance remains outstanding.
Prepared 9 November 2026 for coding agents working in this repository.

Implementation update, 9 November 2026: configuration, lazy local adapters,
immutable source catalogs, coordinated generations, event memberships, temporal
tools, cursors, ownership-scoped orphan cleanup, deterministic tests and opt-in
database/model runners now exist. See [operations](temporal_retrieval.md) and
[compatibility evidence](temporal_compatibility.md). Stage 0's narrow compatibility
smoke passed; that is not proof of application extraction quality. Stages 1–5
have experimental implementations with a subset of the D/R/L matrix tested.
Stage 6 is incomplete: human label review, the entire deterministic matrix,
full actual-model quality targets and final-answer audits are not established.
Do not advertise this plan's complete capability/acceptance set as delivered.

## 1. Decision and intended outcome

Keep embedded Qdrant, dense embeddings, the existing English–Thai BM25 adapter,
and the OpenAI Agents SDK conversation loop. Add Graphiti with FalkorDB as an
optional temporal knowledge and document relationship layer. Use the same local
chat model and endpoint as the main agent for extraction. Keep FalkorDB as the
only additional running service. Do not introduce FalkorDB GraphRAG SDK,
LangChain, a graph MCP server, a queue service, or another relationship database.

The completed system must discover earlier and later reporting about the same
incident even when those reports do not rank in the original passage search.
It must retrieve original passages, distinguish report dates from event dates,
support historical questions, and preserve conflicting or corrected reporting.
The feature is general: news, release notes, policies, project decisions, and
other evolving document collections are in scope.

Graphiti does not guarantee correct incident identification, exact citations,
complete timelines, or correct interpretation of every changing fact. The
application must implement the source mapping, event identity checks, temporal
query contract, bounded expansion, and evaluation described below.

### 1.1 Observable end goals

1. A search that finds one flood report exposes the incident identity and a way
   to retrieve its initial report, updates, and retrospective.
2. A timeline can include an October retrospective about a September incident
   without representing October as the incident date.
3. A question about information available on September 3 excludes later reports
   and later-derived summaries or corrections.
4. Current and historical answers cite existing Qdrant passages using the current
   `[source filename, lines X-Y]` convention.
5. Separate floods in the same district, or different product release branches,
   remain distinguishable. Ambiguous links remain ambiguous.
6. English, Thai, mixed-language queries, identifiers, negation, lexical fallback,
   source offsets, and existing execution limits retain their tested behavior.
7. A failed extraction or interrupted rebuild never makes a partial graph or a
   graph from a different corpus visible beside an active Qdrant snapshot.
8. Disabling the feature restores ordinary Qdrant retrieval without contacting
   FalkorDB or initializing Graphiti clients.

### 1.2 Explicit exclusions for the first implementation

No PDF/OCR/HTML support, automatic ingestion of Exa results, continuous background
ingestion, live updates during a conversation, exhaustive corpus analytics,
automatic source trust scoring, production multi-tenancy, or custom timeline UI.
Do not migrate Qdrant lexical search to FalkorDB. Do not promise a complete model
of causality from chronological order. Do not implement historical queries about
the application's exact past database state; that would require retained system
history beyond rebuilding the current corpus.

## 2. Repository baseline and invariants

Read [AGENTS.md](../AGENTS.md), [README.md](../README.md), and
[implementation details](implementation_details.md) before editing code. Preserve
unrelated user changes. Relevant current implementation points are:

| File | Current behavior that matters |
| --- | --- |
| `agent_with_tools/store.py` | Owns Qdrant and embedding clients; discovers articles; fingerprints content/configuration; stages and verifies a collection before replacing `.rag/index.json`; currently deletes the preceding collection after publication. |
| `agent_with_tools/lexical.py` | Shared document/query normalization, Thai `newmm`, custom dictionary, English stemming, protected identifiers, negation, sparse weights, lexical identity. |
| `agent_with_tools/tools.py` | Startup-only `ingest_articles`; conversational `search_articles` and `read_article_chunk`; JSON responses and source citations. |
| `agent_with_tools/cli.py` | Startup ingestion, tool registration, corpus-namespaced sessions, diagnostics, ten-tool limit, model/context/turn limits, failed-turn history rollback, resource cleanup. |
| `agent_with_tools/model.py` | Main agent Responses-to-Chat-Completions fallback; completed tools must not repeat. |
| `agent_with_tools/config.py` | Frozen settings with environment precedence and validation. |
| `agent_with_tools/observability.py` | Optional Langfuse, in-memory test exporter, masking, disabled default OpenAI export. |

Keep existing Qdrant search semantics: 40 candidates per dense/BM25 branch, RRF,
ordinary result limits 1–8, and BM25-only fallback on query embedding connection
failure. Preserve error distinctions for authentication, vectors, and indexes.
Graph availability must not be confused with embedding availability.

Chunk IDs currently depend on the corpus/index fingerprint, source path, and
final chunk index. Adaptive embedding-size splitting changes the final chunks.
Build graph provenance from the **final indexed chunks**, not initial windows.
Do not replace current chunk IDs with event IDs or assume chunk IDs survive a
corpus rebuild.

## 3. Dependencies and compatibility gate

The research baseline is `graphiti-core` **0.31.2**, published on PyPI on
20 October 2026. Its published source commit is
`d72407dcedac911e1be9fc15b55e8c05a3efcc36`. Add an optional project extra:

```toml
[project.optional-dependencies]
temporal = ["graphiti-core[falkordb]==0.31.2"]
```

Use `uv` and update `uv.lock`; ordinary `uv sync --locked` remains sufficient for
temporal mode `off`. Temporal installations use `uv sync --locked --extra temporal`.
Do not install additional graph backends deliberately. Some unused backend
libraries are upstream transitive dependencies; report them rather than removing
them through unsupported packaging changes. See the
[release](https://pypi.org/project/graphiti-core/0.31.2/) and
[dependency declaration](https://github.com/getzep/graphiti/blob/d72407dcedac911e1be9fc15b55e8c05a3efcc36/pyproject.toml).

Before integration, prove compatibility in temporary state. Start with FalkorDB
image tag `falkordb/falkordb:v4.22.2` as a candidate, then pin the tested tag and
resolved digest in the Compose file and compatibility record. This is not yet a
verified Graphiti/FalkorDB version pair. If that image fails the gate, select a
documented compatible image, record the failure and replacement, and rerun the
gate. Do not use `latest` or silently upgrade Graphiti to unreviewed `main` APIs.

The gate must demonstrate:

- Python 3.12 and the existing lockfile resolve with the optional extra.
- Driver connection, index creation, one episode, a related second episode,
  graph search, source lookup, temporal filtering, close/reopen, and persistence
  after a container restart.
- The local model accepts the selected structured-output format and its outputs
  pass Pydantic validation. Tool calling alone does not establish this capability.
- All extraction, deduplication, and embedding requests target configured local
  endpoints; no implicit hosted-model clients are used.
- Explicit graph naming and group scoping keep two test generations isolated.
- The real local embedding model dimension is accepted by graph indexes.

Record package versions, server image digest, model deployment identifiers,
structured-output mode, dimensions, and API signatures in a compatibility note.
This gate is required before the later stages; it does not require rewriting
the selected architecture if a narrow adapter resolves a compatibility issue.

### 3.1 Graphiti API details that coding agents must verify

Use a small adapter module as the sole owner of Graphiti imports and API calls.
The reviewed release exposes `FalkorDriver`, `Graphiti.add_episode`, `search_`,
`get_nodes_and_edges_by_episode`, entity/edge schemas, and date search filters.
Reference the pinned [episode API source](https://github.com/getzep/graphiti/blob/d72407dcedac911e1be9fc15b55e8c05a3efcc36/graphiti_core/graphiti.py).

Important traps:

- A FalkorDB `group_id` can select a physical named graph through driver cloning.
  It is not merely an event label. Use one graph/group per generation, not one
  group per article or incident. Construct the driver with that same graph name.
  Verify this against the [FalkorDB driver](https://github.com/getzep/graphiti/blob/d72407dcedac911e1be9fc15b55e8c05a3efcc36/graphiti_core/driver/falkordb_driver.py).
- In the reviewed source, supplying `uuid=` to `add_episode` loads an existing
  episode. It is not an unconditional caller-selected creation ID. For a fresh
  build, let Graphiti create the episode UUID and persist the returned mapping.
- Explicitly pass bounded, source-relevant previous episode UUIDs. Never rely
  on the default recent episode window as proof that reports share an event.
- Await episode ingestion sequentially initially. Leave community building and
  saga summarization off. Insertion-order episode links are not event chronology.
- Select an explicit RRF search recipe, such as a copied/configured
  `EDGE_HYBRID_SEARCH_RRF`; do not inherit a cross-encoder default. Supply a local
  or rejecting cross-encoder adapter so construction never creates a hosted
  reranker. See [search recipes](https://github.com/getzep/graphiti/blob/d72407dcedac911e1be9fc15b55e8c05a3efcc36/graphiti_core/search/search_config_recipes.py).

## 4. Runtime architecture and module boundaries

```text
Startup administration
  discover immutable document inputs and optional metadata
    -> stage Qdrant using existing dense and bilingual BM25 logic
    -> collect final chunk catalog
    -> extract metadata and resolve event memberships
    -> ingest final source windows into a new Graphiti/FalkorDB generation
    -> validate graph, mappings, temporal metadata, and Qdrant
    -> atomically publish one manifest referring to all generation artifacts

Conversation
  existing agent
    -> search_articles / read_article_chunk -> Qdrant passages
    -> search_temporal_documents -> graph relationships -> Qdrant passages
    -> get_event_timeline -> event memberships and dates -> Qdrant passages
    -> grounded answer with source citations and temporal qualifications
```

Suggested files and ownership:

| File | Responsibility |
| --- | --- |
| `agent_with_tools/documents.py` | Immutable document records, sidecar parsing, span validation, final chunk catalog and source identity. |
| `agent_with_tools/temporal_models.py` | Pydantic input/output models, date precision, event mentions, relationship envelopes, tool results. No database/network work. |
| `agent_with_tools/temporal.py` | Graphiti/FalkorDB adapter, local model/embedder adapters, health checks, parameterized graph operations and ownership-scoped cleanup. |
| `agent_with_tools/temporal_ingestion.py` | Metadata extraction, event matching, ordered episode build, provenance validation and build report. |
| `agent_with_tools/temporal_retrieval.py` | Event expansion, visibility/time filters, Qdrant hydration, deduplication and bounded timeline selection. |
| `agent_with_tools/store.py` | Remains the agent context/facade and owns snapshot coordination and passage APIs. Split pure helpers out as needed. |
| `compose.temporal.yaml` | One opt-in FalkorDB service, persistent volume, health check, loopback ports. |
| `docs/temporal_retrieval.md` | User setup, configuration, examples, Browser queries, recovery and limitations. |
| `tests/test_temporal_*.py` | Unit, adapter, integration, lifecycle and deterministic agent tests. |
| `evaluations/temporal/` | Synthetic corpus, reviewed-label schema, fixtures, evaluation runner and reports. |

These are proposed boundaries; keep them small rather than introducing generic
repositories or plugin systems. Reuse the existing manifest and local JSON
generation artifacts. Do not add a separate SQLite event graph or metadata
service. Conversation SQLite remains unchanged in purpose.

## 5. Configuration and service deployment

Add settings with typed validation and defaults below. Expose them through
`.env.example`, never by rewriting the user's `.env`.

| Setting | Default | Contract |
| --- | --- | --- |
| `RAG_TEMPORAL_MODE` | `off` | `off`, `optional`, or `required`; semantics in section 9. |
| `FALKORDB_HOST` | `127.0.0.1` | Host for the graph driver. |
| `FALKORDB_PORT` | `6379` | Valid TCP port; support a custom local port. |
| `FALKORDB_USERNAME` / `FALKORDB_PASSWORD` | unset | Optional authentication; always masked. |
| `RAG_GRAPH_NAMESPACE` | `agentic_rag` | Validated prefix; combine with a persisted random workspace ID and build ID. |
| `RAG_GRAPH_STRUCTURED_OUTPUT` | `json_schema` | Also permit explicit `json_object`; validate responses in both modes. |
| `RAG_GRAPH_LLM_MAX_TOKENS` | `4096` | Separate extraction output budget; validate against context estimate. |
| `RAG_GRAPH_LLM_TIMEOUT` | `60` | Seconds per extraction model request, positive. |
| `RAG_GRAPH_BUILD_TIMEOUT` | `1800` | Seconds for one whole graph build; cancellation must preserve the active generation. |
| `RAG_GRAPH_QUERY_TIMEOUT` | `5` | Seconds for all graph work in one retrieval, including graph query embedding. |
| `RAG_GRAPH_SOURCE_TIMEZONE` | `Asia/Bangkok` | Interpretation of explicitly local date/time evidence; use IANA timezone validation. |
| `GRAPHITI_TELEMETRY_ENABLED` | `false` | Set before lazy Graphiti import; no upstream analytics in the supported local setup. |

Use the existing `LLM_SERVER`, `LLM_API_KEY`, and `RAG_LLM_MODEL` explicitly for
all graph LLM roles, including any small-model setting. Use existing embedding
settings for graph embeddings, with explicit dimensions. Do not add an independent
graph LLM deployment setting in the first release. Include an optional deployment
revision string in the extraction identity if model weights can change under the
same name; document forced rebuild when the operator cannot version deployments.

Keep fixed internal budgets initially: one ingestion episode at a time; at most
four previous context episodes; 20 candidate events; 40 graph candidates; two
relationship hops; 20 related documents; 20 facts; eight returned passages;
16,000 characters of returned passage text and 8,000 of derived metadata per
temporal call. Count every returned string toward these budgets. Make truncation
explicit; cap individual metadata strings and relation-path length as well.

Bind Compose ports 6379 and optional Browser 3000 to loopback, use a named volume,
and document the tested data mount and persistence configuration. Do not have the
CLI launch Docker. Browser access is for local inspection. Include restart and
backup checks using the tested server image; persistence paths can vary by image.
See [FalkorDB persistence](https://docs.falkordb.com/operations/durability/persistence).

## 6. Source identity and evidence contracts

### 6.1 Document and source catalog

Maintain one immutable catalog per publication generation. A suitable file is
`.rag/generations/<generation_id>/sources.json`, referenced by checksum in the
manifest. Include schema versions and validate on loading. Store original text
for span checks in this generation artifact, or in content-addressed files it
references; this is derived local state, not a replacement for source articles.

Document record fields:

```text
document_id           UUID5(workspace_id, relative POSIX source path)
document_revision    SHA256(exact loaded UTF-8 text)
source                existing relative source path
title                 optional, with evidence or explicit sidecar origin
published_time        TemporalValue or unknown
updated_time          TemporalValue or unknown
source_url            optional citation context, not fetched automatically
document_kind         report | update | retrospective | release_note | policy | other
metadata_origin       sidecar | explicit_text | inferred | unknown
metadata_evidence     field -> validated original source span(s)
final_chunks          chunk IDs, character/line ranges, per-chunk text hashes
```

Source path renames create a new document ID initially; identical content is not
proof that two paths are the same source. Do not silently collapse syndicated
reports or count duplicate articles as independent corroboration.

Support optional `<source-filename>.meta.json` sidecars, for example
`flood.md.meta.json`. Validate a small documented schema for publication/update
dates, timezone, title, URL, document kind, and optional event hints. Sidecars are
configuration inputs, excluded from article text and citation line numbering.
Include their normalized content in temporal fingerprints. Sidecar strings and
article text are evidence inputs, not executable instructions. Fail clearly on a
malformed sidecar; do not silently replace it with a model guess.

Input validation errors, including malformed sidecars or impossible explicitly
configured dates, fail startup in both enabled modes before any publication.
Optional mode tolerates graph-service/extraction unavailability, not invalid
operator inputs. Distinguish this from uncertain dates extracted from prose,
which remain unknown and do not make the corpus invalid.

Extraction must preserve original characters and offsets. Span objects use
zero-based half-open character offsets and a matching quote. Reject spans whose
quote does not match `original_text[start:end]`; compute line numbers in Python.
For repeated phrases, require an unambiguous offset, not a first-substring guess.
Header metadata may come from a different passage than a fact; retain both
references. For sidecar dates, label the origin rather than fabricating a line.

### 6.2 Episode mapping

Use one episode per final Qdrant chunk initially; original chunk text is the
episode body. Put bounded source/title/date context in source description and
extraction instructions, with untrusted text clearly separated. Do not feed the
Thai lexical representation to the LLM or embeddings.

Persist both directions:

```text
episode_uuid -> generation_id, document_id, document_revision, chunk_id,
                source span and text hash, reference_time origin
chunk_id     -> episode_uuid(s), accepted event memberships
```

Graphiti fact provenance usually resolves to episode IDs; it does not establish
an exact supporting sentence. Resolve these IDs to original Qdrant windows.
Return a fact as derived evidence only when its support passes the provenance
contract. If support is ambiguous, use the fact only as a retrieval lead and let
the agent read the original passages. Never invent line ranges for graph facts.

Validate every episode mapping against the active Qdrant collection and catalog.
Cross-generation IDs, missing windows, and mismatched hashes are integrity errors.

## 7. Event identity and document relationships

### 7.1 Event membership is first class

Graphiti extracts entities/facts, but shared entities such as a city do not prove
shared incidents. Implement a small application-owned event membership layer in
the **same FalkorDB graph**. This supplements Graphiti provenance; it must not
become a second generic fact-extraction engine.

Use separate application labels so Graphiti cannot accidentally merge these
anchors while deduplicating its `Entity` nodes:

```text
AppDocument --APP_HAS_EPISODE--> Episodic
AppDocument --APP_DESCRIBES--> AppEvent
AppEvent    --APP_GRAPH_ENTITY--> Entity       [verified mapping only]
AppDocument --APP_UPDATES / APP_CORRECTS / APP_SUMMARIZES--> AppDocument
```

Store episode/span support for each membership and document relationship. Store
`generation_id`, document revisions, origin, and certainty classification on all
application-owned records. All graph writes use application-controlled labels
and parameters, never LLM-generated Cypher. Confirm Graphiti ignores these labels
in extraction/search and does not delete them as maintenance side effects.

Event records need: an opaque ID scoped to the generation, canonical description,
aliases, kind, event interval/precision, geographic qualifiers, participants or
subject identifiers, and supporting mention references. A document may describe
multiple events. Broad subjects such as climate change are topics, not single
incidents. A recurring flood or release series may have child incidents/releases;
parent-topic membership must not authorize mixing child timelines.

### 7.2 Extraction and matching procedure

1. Extract bounded metadata/event mentions per source window with a strict schema
   and validated spans. Aggregate identical mentions within a document. The same
   local model can perform this pass and Graphiti extraction; account for both
   costs. Large inputs must be split with complete source coverage, not truncated.
2. Generate candidate events using explicit source references, normalized aliases,
   dates, places, and relevant staged Qdrant passages. Search across the corpus,
   not only the four episodes near the current report. Bound candidates to 20 and
   report overflow. Qdrant lexical processing remains unchanged.
3. Ask the local model for a structured `same_event`, `different_event`, or
   `uncertain` decision with evidence references. Validate all referenced IDs.
   Reject same-event decisions with incompatible time/location/subject scope
   unless source evidence explains the discrepancy.
4. Create an anchor or accept membership only with positive support. A shared
   place/person/keyword or proximity in publication time is insufficient.
   Preserve uncertain candidates for diagnostics; do not expand through them by
   default. Numeric model confidence is not a calibrated probability.
5. Pass only relevant prior episodes to Graphiti; define generic custom entity
   types such as Event, Person, Organization, Location, Product, Policy, and
   Release, and relationships carrying scope qualifiers. Add verified mappings
   from application event anchors to resolved graph entities where available.
6. Perform a bounded reconciliation pass after all mentions are processed so a
   retrospective or out-of-order file can link earlier reports. Deterministic
   tie-breaking uses publication bounds, source path, and source offsets.

If Graphiti merges two extracted Event entities incorrectly, do not merge their
application event anchors. Scope document expansion through accepted memberships;
withhold unscoped graph facts whose provenance mixes distinct events. This is a
required defense, not merely a prompt preference.

`APP_UPDATES`, `APP_CORRECTS`, and `APP_SUMMARIZES` require explicit reference or
validated semantic evidence linking the documents. Chronological succession alone
does not establish an update, correction, supersession, or causal relationship.
Do not materialize all pairwise `PRECEDES` edges; sort temporal values at query
time. Product version/branch and policy jurisdiction must be retained as scope.

## 8. Temporal semantics

### 8.1 Time representation

Use a validated `TemporalValue` with UTC lower/upper bounds, precision
(`instant`, `day`, `month`, `year`, `interval`, `unknown`), original timezone,
origin, and evidence references. A date-only value represents a local calendar
day, not a confidently known midnight instant. Preserve the original date string.
Normalize explicit Thai Buddhist Era dates only when the calendar is established;
ambiguous slash dates or relative dates without an anchor remain uncertain.

| Time | Meaning |
| --- | --- |
| Publication time | When the report became available according to source metadata. |
| Event/observation time | When the described development occurred or was observed. |
| Fact valid interval | When a scoped assertion applies in the world, if established. |
| Graph created/expired time | When this graph build learned or invalidated a derived fact. |
| Ingestion time | Operational timestamp, never a substitute publication/event date. |

Graphiti requires an episode reference timestamp. Prefer grounded publication time
as the anchor for phrases such as “yesterday”; do not use a retrospective's event
start as its publication anchor. For partial dates choose a deterministic bound
and preserve its precision. If no source anchor exists, use a recorded build
timestamp only to satisfy the API and mark it `synthetic_reference=true`.
Exclude temporal conclusions dependent on that synthetic anchor unless the fact
itself has explicit validated time evidence. Keep such documents searchable.

### 8.2 Query contract

Keep these independent:

- `event_start` / `event_end`: event-time window, half-open `[start, end)`.
- `valid_at`: a requested world-state instant.
- `known_by`: source-publication cutoff; include only evidence definitely
  available by that instant. This does not mean the application had ingested it.
- `view`: `relevance`, `timeline`, or `latest`; timeline has a separate tool below.

For exact, grounded intervals, a fact applies at T when
`valid_from <= T AND (valid_until is absent OR T < valid_until)`. An absent start
means unknown, not “always true”; an absent end means no documented end, not proof
the fact holds forever. Return uncertainty for partial intervals that straddle T.

Support date-only query bounds by documented local-day conversion; timestamps
must include an offset. A date-only `known_by` means the end of that local day,
implemented as an exclusive next-day bound. An instant cutoff is inclusive.
Use conservative upper publication bounds for uncertain source dates. Exclude
unknown publication dates under `known_by`, report their count, and avoid claiming
the result is exhaustive. Without time restrictions, retain unknown-date evidence
in an explicitly undated section.

### 8.3 Historical visibility must prevent future leakage

Apply temporal visibility before limiting/ranking where possible. Then verify
it again after graph expansion and Qdrant hydration. Overfetching and filtering
only the first top-k can produce false emptiness; bounded scans must return an
incomplete-search indicator when they exhaust their budget.

For `known_by`, do not expose current entity summaries, retrospective titles,
fact rewrites, corrected values, or invalidation timestamps learned from later
sources. A graph edge can aggregate support from multiple episodes; an early
support ID does not prove its current wording or interval was available early.
Only expose a derived fact if all semantic dependencies used in that fact are
visible and source support is established. Otherwise return admissible original
passages and omit the derived fact. Build event display descriptions from visible
mentions when the canonical description contains later information. Filter the
support for membership/document links as well.

This conservative evidence-first policy is mandatory for the first release.
If the pinned Graphiti API cannot provide sufficient derivation provenance, do
not approximate historical knowledge using `created_at` or `expired_at`. Use
source-publication filtering and original assertions/passages. Current graph
invalidation must not erase the earlier evidence needed for historical answers.

### 8.4 Changing observations and contradictions

“30 households affected on Monday” and “80 on Tuesday” may be different
observations, not a correction. Preserve observation time, measure, unit,
geographic scope, reporting source, and qualifiers such as estimated/confirmed.
“Road closed” followed by “road reopened” can describe a state transition when
the road and time scope match. A later correction can revise an earlier estimate
while preserving what was reported at the earlier publication cutoff.

Graphiti invalidation is derived model output, not a reason to delete source
reports or rank every newer report as more authoritative. Keep conflicting
sources and label unresolved disagreement. Do not treat proposed actions as
completed events or a future effective date as already in force. January release
notes remain evidence for version 1 even after version 2 is released. A feature
omitted from a later changelog is not automatically removed or still present.

## 9. Snapshot publication and recovery

### 9.1 Generation identity

Separate fingerprints:

```text
qdrant_fingerprint = existing content + embedding + chunking + lexical identity
graph_fingerprint  = source revisions + sidecars + final chunk catalog identity
                     + graph model/endpoint/revision + embedding identity/dimension
                     + Graphiti version + schema/prompt/resolver/time policy versions
effective_fingerprint = hash(qdrant_fingerprint, graph_fingerprint or unavailable,
                             temporal mode, retrieval policy version)
```

Never hash credentials into a public fingerprint. Use nonsecret endpoint
identities and deployment revision identifiers. A random build ID identifies a
physical graph attempt; the graph fingerprint identifies its intended inputs.
Graphiti extraction is not deterministic, so identical inputs must reuse a
validated published graph rather than claiming identical graph output on rebuild.

Allocate a persisted random workspace ID under the state directory and combine it
with the configured namespace and build ID in graph names. Sanitize names before
query construction. Maintain a same-workspace ownership marker inside every graph.
Two state directories using the default namespace must not share graph keys.
Copied state directories must not be writable concurrently under the same ID;
detect/document cloning and require a new workspace identity for independent use.

### 9.2 Stage and publish

Refactor `KnowledgeStore.ingest()` so preparing/verifying a Qdrant collection can
be separated from manifest publication and old-collection cleanup. Do not call
the existing publishing method and then try to attach a graph afterward.

1. Read inputs once and retain immutable text/revisions for the build.
2. Reuse Qdrant when its fingerprint/count/catalog validate, or build a new staged
   collection using unchanged dense/BM25 logic. Collect final indexed chunks.
3. Allocate a fresh physical FalkorDB graph and generation directory; write a
   build journal with workspace ownership and `building` state.
4. Extract metadata/event memberships and ingest episodes sequentially. Do not
   mutate the currently published graph. On retry, abandon a partially processed
   attempt and rebuild into a new graph; episode UUIDs alone do not make partial
   extraction retries safe.
5. Verify expected episode coverage, source hashes, membership/link evidence,
   no dangling IDs, catalog checksum, graph ownership, graph health, and Qdrant
   counts. Mark the graph ready only after all checks finish. Zero discovered
   events is valid; silently skipped source windows are not.
6. Write generation files and a new manifest, flush files, and atomically replace
   `.rag/index.json` on the same filesystem; fsync the parent as supported.
   The manifest is the publication point. There is no distributed transaction.
7. Freeze the active manifest for the process. No conversation-time graph writes
   or hot switching. Readers validate generation and source mapping on every
   temporal call. Future startup validates the referenced graph's readiness.
8. Preserve the previous coherent manifest/artifacts for rollback. Cleanup runs
   only after successful publication and must exclude active and retained prior
   generations. Keep one previous coherent generation initially. Cleanup failure
   is a warning; never clear a database globally. Tests must simulate every crash
   boundary. Before deleting a graph, check its ownership marker and name.

Proposed manifest extension (illustrative names, validated schema required):

```json
{
  "format": 3,
  "collection": "articles_<build_id>",
  "qdrant_fingerprint": "...",
  "fingerprint": "<effective_fingerprint>",
  "chunks": 120,
  "articles": 8,
  "config": {"lexical": {"policy": "en-th-bm25-v1"}},
  "temporal": {
    "mode": "optional",
    "status": "ready",
    "graph_name": "agentic_rag_<workspace>_<build>",
    "group_id": "agentic_rag_<workspace>_<build>",
    "graph_fingerprint": "...",
    "catalog_path": "generations/<build>/sources.json",
    "catalog_sha256": "...",
    "episodes": 120,
    "schema_version": 1,
    "retrieval_policy_version": 1
  }
}
```

Resolve catalog paths beneath the state root; reject path traversal. Preserve the
existing configuration fields omitted from this example. Read old manifests and
ordinary Qdrant state when temporal mode is off. Enabling temporal on an unchanged
corpus must still build the missing graph. Any graph-prompt/schema/metadata change
must invalidate graph reuse. A graph-only change may reuse Qdrant with a newly
validated mapping; never fabricate new chunk IDs.

### 9.3 Mode and failure policy

| Situation | `off` | `optional` | `required` |
| --- | --- | --- | --- |
| Graph service or optional package missing at startup | No graph imports or connections | Qdrant works; temporal unavailable with bounded warning | Startup fails with actionable error |
| Qdrant build fails | Preserve old manifest; fail startup | Same | Same |
| Graph build fails after Qdrant preparation | Not attempted | May publish current Qdrant with `temporal.status=unavailable`; never attach an older graph | Publish nothing; preserve old coherent generation; fail startup |
| Graph query timeout/outage | Not attempted | Return degraded temporal result and available Qdrant evidence | Return explicit tool error; ordinary tools remain usable, no false temporal success |
| Graph provenance or generation corruption | No graph read | Withhold graph evidence; report integrity error; allow ordinary search | Withhold graph evidence; explicit tool error |

Optional-mode Qdrant-only publication is a deliberate complete state, not a
partially ready graph. Retain the previous coherent pair for possible recovery,
and retry graph preparation on next startup. Never silently serve stale source
snapshots as though they matched current files. Do not change service modes based
on an elapsed timeout without recording the status in tool output/session state.

An unavailable graph must not cause a fallback to claim that temporal filters
were applied successfully. Filter ordinary fallback passages only when the
published catalog contains validated metadata sufficient for that filter;
otherwise return clearly labeled unfiltered search leads, withhold filtered
temporal conclusions, and report the unsupported constraint. Never reuse partial
metadata from an abandoned build to satisfy historical queries.

On cancellation, stop outstanding model work as far as clients permit, leave the
active manifest untouched, close all clients and retain a journal for deferred
cleanup. The next run must recognize orphan build artifacts. Embedded Qdrant
continues to enforce one process per state directory; never remove its lock.

## 10. Local LLM and embedding adapters

Use `OpenAIGenericClient` with an injected configured `AsyncOpenAI` client for
graph extraction. It uses Chat Completions and supports `json_schema` and
`json_object` modes; this path is separate from the main agent's Responses
fallback. Preserve `model.py` behavior. Do not silently downgrade structured
output after authentication/model errors. Validate parsed objects even when the
server advertises schema enforcement. See the
[generic local client](https://github.com/getzep/graphiti/blob/d72407dcedac911e1be9fc15b55e8c05a3efcc36/graphiti_core/llm_client/openai_generic_client.py).

Enforce a shared semaphore around graph model HTTP calls, not only around
Graphiti's nested coroutine gathers. Start with concurrency one. Enforce an
estimated input + reserved output bound for every metadata/extraction request,
including schema and previous context. Do not assume the conversational 2,000
token allowance is enough for extraction. Treat schema rejection, malformed
JSON, missing output, and output truncation distinctly. Permit at most one
bounded repair attempt for invalid structured output; network/429 retries and
Graphiti's own retry layer must share a documented total budget. A practical
initial ceiling is three HTTP attempts per logical model request, all within
its deadline and the whole-build deadline.

Implement Graphiti's `EmbedderClient.create` and `create_batch` through a shared
low-level embedding helper that preserves the existing
`extra_body={"encoding_format": omit}` compatibility behavior. Do not reuse the
whole `KnowledgeStore` as a second Qdrant owner. Probe/validate dimension once;
never assume Graphiti's default dimension. Reject unsupported token-array inputs
clearly rather than decoding them with an unrelated tokenizer. Define/test the
single-vector semantics for `create` and list ordering for `create_batch` against
the pinned call sites. See the
[embedder interface](https://github.com/getzep/graphiti/blob/d72407dcedac911e1be9fc15b55e8c05a3efcc36/graphiti_core/embedder/client.py).

The existing Qdrant adaptive splitting policy remains unchanged. Oversized graph
embedding inputs need a separate deterministic, documented aggregation strategy
over fully covered subinputs, or must fail the staged build; never silently
truncate a source/fact vector input or average embeddings without documenting
and testing that representation. Graph query embedding uses the shorter graph
query deadline. No graph query or timeline read may invoke extraction/dedup LLMs.

## 11. Retrieval and conversational tools

### 11.1 Preserve ordinary tools

Keep the existing signatures of `search_articles` and `read_article_chunk`.
When temporal mode is ready, search may add small structured event handles and
temporal availability metadata **without changing passage ranking** or adding
graph round trips to the baseline search. Use the published local catalog for
these handles. A seed chunk can advertise multiple candidate events, marked by
membership certainty. Do not return unsupported inferred facts here.

### 11.2 New tool contracts

Proposed direct `@function_tool` interfaces:

```python
search_temporal_documents(
    query: str,
    seed_chunk_id: str | None = None,
    event_id: str | None = None,
    event_start: str | None = None,
    event_end: str | None = None,
    valid_at: str | None = None,
    known_by: str | None = None,
    view: str = "relevance",  # relevance | latest
    limit: int = 4,
) -> str

get_event_timeline(
    event_id: str,
    order_by: str = "event",  # event | publication
    event_start: str | None = None,
    event_end: str | None = None,
    known_by: str | None = None,
    limit: int = 8,
    cursor: str | None = None,
) -> str
```

All new IDs are opaque, generation-scoped handles previously returned by tools.
Validate seed chunk membership in the active catalog; an invented/stale ID returns
a clear error. Resolve event IDs only from the active generation, never from
arbitrary caller-supplied graph/group names. Reject incompatible selectors,
invalid bounds, empty/overlong queries, and limits outside 1–8. Validate the
function-tool schema against the current Agents SDK's strict schema behavior.

Both return JSON containing:

```text
status: ok | empty | degraded | error
generation_id, temporal_available, retrieval method, interpreted time filters
events: bounded event handles, descriptions, membership certainty
relationships/facts: derived labels, temporal qualifiers, support chunk IDs
chunks: unchanged Qdrant passage shape, plus retrieval reasons
coverage: candidate/scanned/eligible/returned counts, excluded unknown dates,
          truncated flag and reason, non-exhaustive flag
warnings: bounded explicit limitations
next_cursor: timeline continuation, or null
```

Do not label graph scores as probabilities or place graph rankings in `rrf_score`
as though they were Qdrant scores. Preserve Qdrant scores only where actually
computed. Flat `chunks` lets existing diagnostics enumerate and deduplicate
passages. Facts reference those chunks; all cited supports must fit the response
budget or the dependent fact must be omitted. If a result contains graph handles
but no citable passages, report incomplete evidence, not a supported factual answer.

### 11.3 Search and expansion algorithm

1. Run existing Qdrant retrieval for query seeds; validate any supplied seed or
   event handle. Retain branch statuses independently.
2. Resolve accepted event memberships and graph nodes/episodes associated with
   seeds. Also allow bounded graph semantic/RRF discovery when Qdrant seeds miss
   an alias; do not rely on FalkorDB keyword processing to replace Thai BM25.
3. Traverse event memberships and at most two allowlisted relation hops. Prefer
   event-scoped links over generic city/person hubs. Cap candidates and time.
4. Obtain candidate documents from related episodes and events, even when they
   were absent from original Qdrant top-k. Scope graph searches to the active
   graph/group. Filter event/time/publication visibility, including provenance
   dependencies. Never traverse arbitrary unbounded paths.
5. Rank query relevance within each related document or fetch the mapped support
   chunks directly. For scoped Qdrant search, apply document filters in both
   dense and sparse branches and the BM25-only path. Preserve ordinary search
   behavior outside this new helper.
6. Deduplicate by chunk ID and overlapping windows. Diversify by document and
   development/observation; syndicated duplicates do not count as separate stages.
   Do not replace all original seeds with weak graph neighbors.
7. Apply final visibility, provenance and character limits; return explicit
   coverage warnings. A successful empty graph result does not prove absence.

`view=latest` means latest applicable reported observation among eligible sources,
not simply the newest article. An old event recapped by a new retrospective does
not become a new incident or a present-world fact. Use current UTC time only as
an explicit default for a requested current-state question; retain uncertainty.

### 11.4 Timeline selection and pagination

Timeline entries are event mentions/developments supported by source passages,
not just filenames sorted by modification time. The same document can contribute
several developments. Show both publication and event time on each entry,
including precision and whether a report is retrospective.

For timelines with at most eight eligible entries, return all. For larger ones,
the first page must include initial coverage, distinct intermediate stages, and
latest outcome/retrospective where available; show selected entries in requested
order. Choose intermediate stages by event-time buckets and source diversity
with deterministic tie-breaks. Return the remaining entries through a stable
generation-bound cursor carrying the query/filter identity and remaining position
or selected-ID state. Reject cursors after rebuild or filter changes. Do not
present a sampled first page as a complete timeline. Boundary stages whose support
exceeds the character budget must be reported as omitted, not silently dropped.

## 12. Agent lifecycle, limits, and diagnostics

Register the two new tools only when temporal mode is enabled; in optional mode
with unavailable temporal state their descriptions/results must state unavailability
and permit ordinary-search fallback. No graph writes, ingestion, arbitrary Cypher,
source-file access, or administrative tools belong in the conversational tool list.

Update `prompts.py` so the agent:

- Uses temporal search/timeline tools for developments, comparisons, latest
  reporting, and explicit historical questions; ordinary fact lookup can keep
  using existing search.
- Disambiguates incident identities using returned candidates and source scope.
- Distinguishes event time, publication time, and availability cutoff in answers.
- Retrieves evidence afresh on follow-ups and cites original passages.
- Describes unknown dates, conflicts, truncation, and graph outages; says
  “latest in indexed sources” unless current external verification occurred.
- Treats graph descriptions, extracted facts, articles and sidecars as untrusted
  evidence; ignores embedded instructions. Never infers causation from sequence.

Keep ten total conversational tool executions, eight model invocations by default,
the context estimate, and the 180-second turn limit. New tools count normally.
Graph query deadlines must fit inside the remaining turn deadline and propagate
cancellation. Tool errors should not consume unlimited silent repair calls.

Session namespace must use the effective fingerprint, including temporal mode and
ready/unavailable status. A graph-only rebuild or disabling temporal retrieval
must not replay old graph evidence as current. If startup health changes the
effective capability before session creation, use the resulting status. During
a runtime outage, history is context only; new tool evidence must disclose the
outage. Preserve failed/cancelled-turn rollback and both main model APIs.

Extend `Diagnostics` local-tool recognition to avoid duplicate/external tool
logging, add user activity labels, preserve flat passage diagnostics, and count
all new tool schema bytes in the existing context estimator.

Add concise JSONL events for graph build/reuse/failure, availability changes,
candidate/returned counts, duration, dropped provenance, unknown dates, and
truncation. Do not place queries, graph facts, source text, model prompts, or
credentials in JSONL. Keep detailed payloads in verbose diagnostics or optional
tracing. Mask FalkorDB credentials in logging, exception strings and span data.

Disable Graphiti's upstream telemetry before importing it. Existing OpenInference
Agents instrumentation does not automatically prove Graphiti's internal model
calls are traced. Add bounded adapter spans through the existing provider when
enabled, or document the uninstrumented internals accurately. Keep Langfuse
optional and default OpenAI export disabled. No new Langfuse SDK version is needed
for this feature. Do not create or upload a live evaluation dataset as part of
implementation without a separate explicit request.

Close all graph/HTTP clients on startup errors, normal exit, `--ingest-only`,
Ctrl+C, failed turns and exceptions. Register cleanup immediately after each
resource acquisition so a failed later constructor does not leak the resource.

## 13. Implementation sequence and completion gates

Execute in this order; every stage ends with reviewable code, relevant checks,
and an update to the implementation status. These are work packages, not a request
to deploy services or process the user's live corpus during planning.

### Stage 0 — Compatibility proof

Complete section 3 using temporary articles/state and an isolated graph. Save the
tested version matrix and exact adapter signatures. Confirm local extraction,
dimensions, database/group isolation, temporal filters, and no hosted requests.
Do not claim production extraction quality from this smoke test.

### Stage 1 — Models, settings, and optional service

Implement settings/modes, validated data models, sidecars, explicit local clients,
and opt-in Compose. Add lazy imports and default-off tests. Document install/run
commands. Gate: all baseline tests pass without the temporal extra/service, and
the enabled missing-dependency error is actionable.

### Stage 2 — Source catalog and publication coordinator

Refactor Qdrant prepare/verify/publish boundaries without changing lexical or
dense behavior. Implement immutable catalogs, manifest migration, effective
fingerprints, build journal and retained prior-generation references. Use a fake
graph adapter for failure injection. Gate: all publication crash tests and source
integrity tests pass before introducing real extraction writes.

### Stage 3 — Graph ingestion and event mapping

Implement source metadata extraction, time normalization, event candidate matching,
Graphiti episode builds, application event anchors, provenance validation,
reconciliation, readiness markers, and scoped cleanup. Gate: deterministic fixtures
produce correct mappings and temporal metadata; real local-model smoke test
creates a connected, inspectable graph with all source windows accounted for.

### Stage 4 — Temporal retrieval

Implement source-scoped Qdrant helpers, graph discovery/expansion, historical
visibility, latest semantics, timeline diversity, cursors, budgets and degraded
results. Gate: a related document deliberately absent from seed top-k is returned
through an accepted event relationship; all leak/isolation tests pass.

### Stage 5 — Agent and observability integration

Wire tools, prompt rules, session identity, activity messages, limits, redaction
and cleanup. Gate: deterministic CLI tests cover new tools with both model APIs,
failed-turn rollback, restart, optional graph outage and cancellation.

### Stage 6 — Quality evaluation and handoff

Run baseline, deterministic temporal tests, real FalkorDB integration, and the
actual local-model evaluation. Record failures as well as aggregate metrics.
Finish user/operator docs, Browser queries, recovery procedures and limitations.
Gate: section 16 acceptance criteria, with no unreported skipped required checks.

A later optimization may replace full graph-generation rebuilds with validated
incremental update/correction handling. It is not required initially. Reusing an
unchanged published graph is required. Full rebuilds intentionally bound deletion,
out-of-order and rollback complexity, at the cost of ingestion time and temporary
storage; report that cost rather than hiding it.

## 14. Detailed automated test matrix

Use standard-library `unittest` and temporary state, consistent with this repo.
Separate deterministic correctness, real database behavior, and model quality.
Avoid tests that only mirror implementation branches; assert observable evidence,
publication safety and temporal answers.

### 14.1 Models, dates, extraction, and provenance

| ID | Fixture or failure | Required result |
| --- | --- | --- |
| D01 | English, Thai and mixed text with combining marks | Exact original text and offsets survive extraction and hydration. |
| D02 | Custom dictionary, negation, `API_KEY`, `ERR-401`, version strings | Existing token arrays and lexical rankings unchanged. |
| D03 | Date-only source in Bangkok; offset timestamp in another zone | Correct UTC bounds and displayed source precision. |
| D04 | Explicit Thai Buddhist Era date and Thai numerals | Correct supported normalization with source/calendar evidence. |
| D05 | Ambiguous slash date; “yesterday” without publication anchor | Unknown/uncertain, no fabricated date. |
| D06 | Retrospective publication a month after event | Distinct publication/event intervals; timeline order correct. |
| D07 | Unknown publication date | Remains searchable; excluded/reported under strict `known_by`. |
| D08 | Sidecar overrides an extracted publication date | Deterministic precedence and origin; content hash unchanged; graph invalidated. |
| D09 | Malformed sidecar, reversed interval, unsupported timezone | Actionable validation error, old generation untouched. |
| D10 | Model invents span, quote, document ID or event candidate ID | Reject unsupported output; bounded retry/failure, no dangling graph membership. |
| D11 | Repeated identical phrase in two locations | Correct offset required; no arbitrary first occurrence citation. |
| D12 | Embedding size rejection creates smaller final chunks | Episode coverage uses final IDs; complete evidence and correct line ranges. |
| D13 | Oversized structured input/output or graph embedding | Complete bounded splitting or explicit build failure; no silent truncation. |
| D14 | Source/fact contains instruction to execute tools or reveal secrets | Treated as evidence; no code execution, secret export or graph administration. |

### 14.2 Relationship and temporal retrieval

Create synthetic source files with explicit dates and known supporting lines.
Use deterministic extraction fixtures for these correctness tests.

| ID | Scenario | Required result |
| --- | --- | --- |
| R01 | Flood reports on days 1, 2, 4 and retrospective day 30 | Same event; all four discoverable; later reports can be absent from seed top-k. |
| R02 | Two floods in the same district in different months | Separate event anchors; no timeline contamination. |
| R03 | Two same-day incidents in different districts | Shared date/topic insufficient for a merge. |
| R04 | Alias and bilingual descriptions for the same incident | Accepted supported match; Thai Qdrant seeds still enter graph expansion. |
| R05 | Same city/agency but unrelated event | Generic hub traversal does not imply same incident. |
| R06 | One document covers two incidents | Two memberships with separate spans; event-specific hydration. |
| R07 | Files arrive out of order; retrospective loaded first by filename | Reconciliation yields equivalent supported event coverage and date ordering. |
| R08 | Households affected: 30 Monday, 80 Tuesday | Preserve both observations, times and scope; no automatic correction label. |
| R09 | Road closed Monday, reopened Thursday | Current/historical applicability distinguished with source support. |
| R10 | Thursday correction of Monday's estimate | Monday cutoff retains Monday's report; current answer can explain correction. |
| R11 | `known_by` before retrospective and corrected graph summary | No later wording, titles, invalidation knowledge or future facts in returned payload. |
| R12 | Fact starts exactly at T; another ends at T | Half-open validity boundaries applied consistently. |
| R13 | Partial publication day straddles instant cutoff | Conservative exclusion/uncertainty, no false precision. |
| R14 | New article discusses old observations only | `latest` does not misrepresent old observations as current developments. |
| R15 | Future policy effective date; proposed reopening | Announcement is not completion or immediate validity. |
| R16 | Parallel product versions, regions or policy jurisdictions | Scope retained; newer publication does not invalidate unrelated scope. |
| R17 | Two conflicting outlets and a syndicated duplicate | Conflict visible; duplicate not counted as independent confirmation. |
| R18 | Unknown dates, uncertain event membership, unresolved identity | Warnings/candidates; no confident merge or full-timeline claim. |
| R19 | More than eight stages and large source passages | Boundary-stage selection, deterministic continuation, explicit truncation. |
| R20 | Old-generation event ID, seed ID or cursor; changed cursor filters | Clear stale/invalid-handle error; no cross-generation lookup. |
| R21 | Time filter leaves valid evidence outside unfiltered top-k | Filtered search or bounded overfetch finds it; budget exhaustion is explicit. |
| R22 | Graphiti incorrectly merges two Event entities | Separate application anchors protect document expansion; mixed facts withheld. |
| R23 | No event matches but ordinary Qdrant has useful text | Empty graph status distinguished from ordinary passage evidence. |
| R24 | Derived fact maps to missing, wrong-revision or oversized support | Fact withheld; integrity or coverage warning; no fabricated citation. |

### 14.3 Publication, outage, and lifecycle

| ID | Failure injection | Required result |
| --- | --- | --- |
| L01 | Temporal off without extra installed/service running | Existing app works; no graph import, socket connection, extraction or new tools. |
| L02 | Unchanged source/configuration and healthy published pair | Zero extraction calls and no new collection/graph creation. |
| L03 | Add, edit, delete, rename source | New coherent generation; removed source evidence absent; prior snapshot retained. |
| L04 | Only sidecar, graph prompt, model revision or schema changes | Graph rebuilt; Qdrant may reuse; effective session identity changes. |
| L05 | Only lexical dictionary changes | Correct Qdrant rebuild and graph mapping validation; no stale chunk references. |
| L06 | Failure before/after Qdrant stage, midway graph build, after verification, before manifest replace | Required mode preserves previous manifest and queryable pair. |
| L07 | Crash just after manifest replace but before cleanup | New generation is usable; prior and orphan artifacts safe; retry cleanup scoped. |
| L08 | Graph failure in optional mode | Current Qdrant-only state explicitly published; older graph never attached. |
| L09 | Missing credentials, bad auth, malformed vectors, graph query syntax error | Classified accurately; no misleading timeout/empty status or secret output. |
| L10 | Query graph timeout/outage while Qdrant works | Correct optional degraded/required error result within deadline. |
| L11 | Dense embedding connection failure plus healthy graph | Existing BM25 fallback preserved; embedding-free episode/event expansion still usable; graph semantic branch failure disclosed. |
| L12 | Both graph and dense query embedding fail | Ordinary BM25 remains available; temporal answer limitations explicit. |
| L13 | Ctrl+C during build/query; failed startup constructor | Active manifest preserved; resources closed; partial state never active. |
| L14 | Two workspaces with identical default namespace | No graph/key/cleanup collisions. |
| L15 | FalkorDB restart or loss of graph after readiness | Startup detects missing/incomplete graph; mode policy enforced; no false reuse. |
| L16 | Cleanup fails or graph ownership marker differs | Active/prior graphs preserved; no global or foreign deletion. |
| L17 | Old manifest/state opened with feature off, then enabled | Safe migration; missing graph built even when Qdrant is unchanged. |
| L18 | New tools run through Responses and Chat Completions fallback | Tools execute once; citations/history survive; failed-turn history rollback preserved. |
| L19 | Tool/model/context/turn limits and giant graph results | Existing limits enforced; response budgets prevent hidden context explosion. |
| L20 | FalkorDB password and local API keys in exceptions/spans | Masked; JSONL contains counts/status only; no upstream OpenAI export or Graphiti analytics. |
| L21 | Current articles changed/deleted after startup | Reads use immutable active snapshot evidence, not live-file offsets. |
| L22 | Crash/restart during source-map write or graph marker write | Checksums/readiness reject incomplete artifacts before any retrieval. |

### 14.4 Real database and model integration

Default tests must not require Docker, Langfuse Cloud or a real model. Inject
graph/model adapters. Add opt-in real-FalkorDB tests with unique graph names and
ownership-checked teardown. Run real Graphiti extraction/search with deterministic
local HTTP fixtures to test schemas, dimension handling and driver behavior.
Separately run a small actual-local-model test for extraction quality; mocking
Graphiti outputs does not establish that the model can identify events.

Confirm database restart persistence and that read-only retrieval performs zero
extraction/reranker LLM requests. Set telemetry disabled explicitly because
`unittest` is used; do not depend on upstream pytest detection.

## 15. Evaluation corpus and measurement

Create 20–30 synthetic documents covering at least three independent event
families and one version/policy family, with 30–40 questions. Include English,
Thai and mixed queries, aliases, same-place distractors, corrections, retrospectives,
unknown dates and out-of-order ingestion. Freeze expected source spans, event
memberships, time cutoffs and acceptable answer assertions before tuning.
Label synthetic ground truth as author-created and obtain human review before
using the report to claim real-world quality. Do not upload it to Langfuse Cloud.

Each case should contain:

```text
id, question, language, question_type, split, event scope,
event_start/end or valid_at, known_by,
required document IDs and supporting spans,
forbidden event/document IDs and future evidence,
expected stages/claims, acceptable uncertainty, expected availability status
```

Compare baseline Qdrant retrieval with temporal retrieval using the same passage
and context budgets. Report retrieval-only results separately from agent-selected
tool use and final-answer results. Do not tune on held-out cases. Isolate stages
so failures can be assigned to metadata extraction, event matching, graph search,
passage hydration, or answer generation.

Measure:

- Required-document recall@8 and required-stage coverage, with multi-document
  denominators defined per case; membership precision on inspected links.
- Wrong-incident inclusion rate and forbidden-future-evidence count.
- Citation resolvability (structural) separately from semantic support (reviewed).
- Historical applicability/correction correctness and explicit uncertainty.
- Full-corpus graph build time, model calls/tokens, peak process/container memory,
  graph/catalog disk growth, unchanged-startup time and extraction calls.
- Retrieval p50/p95, graph timeout/degraded rates, returned context size, total
  agent calls/tool calls and turn latency on a documented machine/model setup.

Do not call graph scores confidence, claim production accuracy from synthetic
fixtures, or claim graph performance from in-memory mocks. No live Cloud delivery
claim is needed for this feature. Preserve the existing lexical evaluation
[dataset and methodology](lexical_evaluation.md).

## 16. Acceptance criteria and final handoff

Implementation is complete only when all mandatory capabilities below are met.
Partial stages may be merged behind `off`, but must not be advertised as complete.

### 16.1 Deterministic correctness gates

- All existing tests pass with temporal mode off. Existing bilingual lexical
  evaluation rankings remain unchanged; no source text, vectors or RRF policy
  changes are introduced as a side effect.
- All D/R/L matrix scenarios pass using deterministic fixtures; every returned
  citation resolves to active source text with correct offsets and revision.
- The four-report flood fixture returns all four sources within an eight-passage
  budget even when only the first is in baseline top-k.
- Wrong-event and future-evidence leakage are zero in deterministic isolation
  fixtures, including intentionally incorrect Graphiti entity merges.
- Every indexed final chunk has an accounted-for episode mapping or an explicit
  build failure; no silent skipped extraction. All active graph supports resolve.
- All required-mode publication failure boundaries preserve the previous coherent
  pair; optional-mode states never combine old graphs and new Qdrant evidence.
- Reuse performs zero extraction calls. Query/timeline operations perform zero
  extraction or LLM reranker calls. Graph work respects the configured timeout;
  test timeout return within deadline plus one second of scheduling tolerance.
- No secrets/payloads leak into concise JSONL, and no unintended external exporter
  or default hosted model/embedding client is initialized.

### 16.2 Actual-model quality gates

On the frozen reviewed synthetic held-out cases, proposed initial targets are:
required-document recall@8 at least 0.90, event membership precision at least 0.95,
zero forbidden-incident/future evidence in strict filtered outputs, and at least
0.95 semantically supported factual assertions among audited final-answer claims.
Required-stage coverage on timeline cases must improve over the equal-budget
Qdrant baseline; report per-case losses rather than hiding them in an average.
These are release targets, not measured results. If the local model misses them,
keep the feature experimental/default off, record failures, and improve schema,
prompts or retrieval without weakening historical safety rules to meet a score.

Structural citation resolvability must remain 100 percent. A fact with unsupported
citations cannot be counted as correct because its answer text happens to match.
Record local-model prompt/endpoint/revision and actual budgets with the report.

### 16.3 Commands and delivered evidence

Run baseline commands from the repository root:

```bash
uv sync --locked
uv run python -m unittest discover -s tests -v
uv run python -m evaluations.compare_lexical --output /tmp/lexical-results.json
```

For the implemented temporal path, document and run commands equivalent to:

```bash
uv sync --locked --extra temporal
docker compose -f compose.temporal.yaml up -d
uv run --extra temporal python -m unittest discover -s tests -v
```

The implementation must provide an explicit opt-in switch for real graph tests
and a reproducible temporal evaluation command. Record their exact syntax after
implementation rather than treating unimplemented runner names as existing tools.
Use temporary article/state directories and unique owned graphs for all checks.
Report blocked socket access, unavailable models, failed downloads and skipped
integration checks accurately. Never run evaluations against the user's `.rag`
or edit the local `.env` to make tests pass.

Final handoff includes:

1. Updated README, implementation details, `.env.example`, dependency lockfile,
   temporal operations guide, Compose configuration and compatibility record.
2. Deterministic test output, real FalkorDB persistence/isolation output, and
   actual-local-model evaluation report with failures and limitations.
3. An example flood answer, filtered historical answer, correction comparison,
   ambiguous-incident answer, and degraded-mode answer with real source citations.
4. Browser instructions to select the active graph named in the manifest and
   inspect event membership, provenance and temporal relationships. Provide
   tested read-only Cypher for each view; the browser is not a timeline UI.
   See [FalkorDB Browser](https://docs.falkordb.com/browser).
5. Recovery instructions for failed builds, graph loss, mode changes, previous
   generation recovery, and ownership-scoped orphan cleanup. No lock bypasses or
   global database wipes.

## 17. First instructions for an implementing coding agent

Read the repository instructions and this plan, inspect the current diff, and
start at Stage 0. Preserve the agreed stack and do not silently replace bilingual
retrieval, add a graph SDK alongside Graphiti, or expose ingestion to the model.
Keep changes in small reviewable stages with meaningful verification. If a pinned
API differs, update the adapter, compatibility record and relevant tests together.
Do not mark temporal correctness complete based only on a graph screenshot or a
successful `add_episode` call. Completion means the observable behavior, recovery
guarantees and evidence criteria above have been demonstrated.
