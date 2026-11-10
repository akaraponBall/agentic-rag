# Document graph redesign implementation plan (historical)

This plan records the earlier whole-document redesign and its proposed acceptance
gates. It is retained as design history, not as the current runtime specification.
The bounded graph pipeline supersedes its whole-document extraction, JSON cache,
12-neighbor shortlist, startup-only enrichment and session-capability identity:

- Graph-only sections are sampled and aggregated with explicit partial coverage.
- Validated section, relationship and incident jobs use `graph_jobs.sqlite3`.
- The default candidate shortlist is four neighbors per document.
- Chat enriches in the background; `--ingest-only` performs a blocking build.
- Conversation history uses the Qdrant fingerprint across graph completion.

Use the [implementation details](implementation_details.md#document-graph-enrichment)
and [operations guide](temporal_retrieval.md) for current behavior and configuration.
The [redesign validation report](graph_redesign_validation.md) records measured
checks and remaining quality/capacity decisions. Earlier
[compatibility reports](temporal_compatibility.md) describe the per-chunk design.
Neither this plan nor those reports establishes current model answer quality.

## 1. Decision and invariants

Keep embedded Qdrant dense/BM25 chunks as the passage index. Add a document graph
as a **book index** alongside it: discover documents, inspect their relationships,
then read original text or search passages within selected documents. The graph
does not replace passage retrieval or constitute verified world knowledge.

Use Graphiti's structured LLM client with the configured local model to extract
metadata from each **complete document** and assess bounded candidate document
relationships. The application owns schemas, validation, candidate selection,
catalogs and FalkorDB writes. Do not use Graphiti automatic episode/entity
ingestion, entity resolution or fact invalidation. No Graphiti `Entity` or
`Episodic` nodes or per-chunk graph extraction are used. Legacy internal catalog
keys `episodes` and `chunk_episodes` remain for temporal-tool compatibility: one
handle per ready document maps to its final `chunk_ids`, with reverse chunk lookup.
These handles are not Graphiti episodes or graph nodes.

Do not add FalkorDB GraphRAG SDK, a graph MCP server or another retrieval framework.

Preserve these repository invariants:

- Ingestion remains startup-only and outside the conversational tool list. No
  extraction, matching or graph writes occur during conversation.
- Keep chunking, dense embeddings, bilingual BM25, RRF, neighbor reads and source
  citations. Every final chunk carries stable `document_id` and
  `document_revision`, including mode off and after adaptive embedding splitting.
- Preserve execution/context limits, failed-turn rollback, session capability
  identity, Responses-to-Chat-Completions fallback, credential masking, disabled
  OpenAI export and high-level JSONL. Detailed payloads belong in optional tracing
  or verbose diagnostics.
- Treat articles, sidecars, cache entries and tool content as untrusted evidence.
  Validate identifiers, source spans, dates and relationship types.
- Preserve source articles, local `.env`, `.rag` and the previous working snapshot
  on failed rebuilds. Never bypass embedded Qdrant's single-process lock.

| Module | Redesign responsibility |
| --- | --- |
| `documents.py` | Stable identity, strict sidecars, immutable source revisions, final chunk mappings and checksummed catalogs. |
| `temporal_models.py` | Whole-document extraction, scoped mentions/dates, supported relationships and coverage contracts. |
| `temporal.py` | Lazy Graphiti structured client and app-owned FalkorDB operations; no automatic graph ingestion. |
| `temporal_ingestion.py` | Extraction cache, bounded candidate matching, coverage, staged generation and verification. |
| `document_retrieval.py` | Lexical document cards, bounded one-hop relationships, historical visibility and original source pages. |
| `temporal_retrieval.py` | Retained event search/timeline, scoped support and historical visibility. |
| `store.py` / `tools.py` | Document IDs/revisions on all chunks, filtered hybrid search, paged document reads and SDK tools. |
| `cli.py` / `prompts.py` | Registration/routing, shared limits, session identity, lifecycle and evidence instructions. |
| `evaluations/temporal/` | Isolated runners, reviewed source-span labels, coverage and quality reports. |

## 2. Source identity and evidence

Use a workspace-scoped stable document ID derived from its relative POSIX source
path, independent of chunk boundaries and content revision. A rename initially
creates a new identity. Duplicate content does not merge sources or establish
independent corroboration. `document_id` is consistent across tool arguments,
catalogs and chunk payloads. `document_revision` hashes exact loaded text;
metadata changes additionally participate in graph/cache identity.

Every chunk payload/result identifies its document and revision. Validate these
against the generation's immutable source text, final chunk IDs, hashes,
character offsets and line ranges. Adaptive embedding splitting changes chunks,
not document identity. Whole-document reads use the published source snapshot,
not mutable files or concatenated overlapping chunks. Catalog paths must resolve
beneath the state root.

Support includes document ID, revision, zero-based half-open character range and
exact quote. Python checks `text[start:end] == quote` and computes line numbers.
Repeated quotes require unambiguous offsets. Structural validity does not prove
semantic correctness. Relationship support must establish the claimed connection;
two unrelated mentions are insufficient.

Retain optional `<source>.meta.json` sidecars for title, publication/update dates,
timezone, URL, document kind and event hints. They are not article text and do not
change line numbering. Label sidecar origin rather than inventing article spans.
Malformed operator metadata fails enabled startup in both modes; uncertain prose
dates remain unknown. URLs provide citation context and are not fetched implicitly.

## 3. Whole-document extraction and cache

1. Read sources once for the staged generation; establish identities, exact
   revisions, metadata and final chunk mappings.
2. Look up validated whole-document extraction at
   `settings.state/document_cache/<key>.json` by source/text/sidecar and effective
   configuration/implementation identity. Include normalized metadata,
   schema/prompt/time-policy versions,
   Graphiti client version, model/endpoint/deployment revision, structured-output
   mode, reasoning configuration and output/context budgets. Exclude credentials.
   Rebind reusable content to the current document/revision and revalidate support.
3. On a miss, send the **complete original document** through Graphiti's structured
   LLM client with an application schema and clear untrusted-input boundary.
   Extract bounded subjects, scoped incident/observation/state mentions,
   publication evidence, relation cues and original source support.
4. Validate response completion, schema, spans, dates and scope. Cache successful
   validated extraction, never partial JSON or failed responses. A cache hit does
   not bypass generation/catalog validation.
5. Generate bounded candidates, assess supported relationships, verify staged
   artifacts and publish through the manifest.

Extraction permits at most 20 mentions, 20 topic labels and 20 entity labels per
document; relationship extraction permits at most six relations per candidate
pair. Complete input does not guarantee exhaustive metadata or event extraction.

A graph-only rebuild can reuse compatible extraction. The key also includes
embedding configuration, namespace and hashes of the adapter/model/ingestion/catalog
implementation modules. Content, metadata, model, configuration or implementation
changes invalidate affected entries; a candidate-policy code edit can therefore
invalidate extraction too. Relationship comparisons are not covered by this
whole-document extraction cache. Track extraction separately from matching and
graph writes; cached extraction does not imply zero total model calls.

### Oversized complete documents

Count the complete document, instructions/schema and reserved output against the
actual configured model window. If it cannot fit, record `context_exceeded` and
mark graph extraction **unprocessed** for that document. Keep its original text,
stable ID and Qdrant chunks available. Do not truncate, split into extraction
windows, summarize first or represent a partial document as fully processed.
Do not fabricate links or a negative relationship finding for skipped documents.
Expose this status in catalogs, coverage/tool results and build diagnostics.

A verified generation may be ready with explicitly unprocessed documents:
readiness describes publication integrity, not exhaustive coverage. This expected
coverage gap differs from invalid extraction or an interrupted build. Other
failures follow the mode policy below. Increasing output allowance does not solve
input overflow and reserves more context. Long-document extraction/aggregation
is deferred. Qdrant's existing adaptive embedding splitter remains unchanged.

## 4. Application-owned graph

The graph data model is:

```text
AppDocument --APP_RELATED_SUBJECT--> AppDocument
AppDocument --SAME_INCIDENT-------> AppDocument
AppDocument --ELABORATES---------> AppDocument
AppDocument --UPDATES------------> AppDocument
AppDocument --CORRECTS-----------> AppDocument
AppDocument --CONTRADICTS--------> AppDocument
```

FalkorDB stores the five unprefixed semantic labels above as `APP_SAME_INCIDENT`,
`APP_ELABORATES`, `APP_UPDATES`, `APP_CORRECTS` and `APP_CONTRADICTS`;
`APP_RELATED_SUBJECT` already has its prefix. Legacy explicit summary links use
`APP_SUMMARIZES` for compatibility. Edge support is the JSON property `evidence`.
An application generation ownership marker is operational metadata. There are no
Graphiti entity/episode or application event-anchor nodes. Legacy document/chunk
handle mappings remain inside the catalog for retained temporal tools.

Nodes identify source, document ID/revision, generation and extraction status.
Edges retain type, endpoints/revisions, generation, certainty (`accepted` or
`uncertain`), bounded explanation and supporting source spans; corresponding structured records live in the
catalog. Missing/cross-generation support is an integrity error. Allowlist labels
in Cypher and bind source/model strings as parameters.

| Relationship | Meaning and distinction |
| --- | --- |
| `APP_RELATED_SUBJECT` | Broad subject connection; does not establish the same incident. |
| `SAME_INCIDENT` | Supported identity of a scoped incident; names, subject or publication order alone are insufficient. |
| `ELABORATES` | Source supplies further explanation/detail about the target's subject/assertion. |
| `UPDATES` | Source supplies a supported development relative to the target; newer publication alone does not qualify. |
| `CORRECTS` | Source explicitly or demonstrably revises a target assertion with matching scope. |
| `CONTRADICTS` | Incompatible assertions about the same scope/time; neither source automatically wins. |

`ELABORATES`, `UPDATES` and `CORRECTS` point from the elaborating/updating/correcting
document to its target. Subject, incident and contradiction relationships have
symmetric meaning; avoid duplicate logical pairs and inspect either endpoint.
Do not infer incident identity transitively through broad subject links.
Certainty is an application assessment, not a calibrated probability or a search
ranking score. Uncertain candidates cannot authorize definite legacy event
membership or historical claims.

### Bounded candidate matching

The implemented inverted shortlist uses extracted topics, entity labels, title
and description. Each document selects at most **12 neighbors**; postings above
**200 documents** are sorted/capped once per term before scoring. Pairs are deduplicated across both
endpoints, so incoming selections can make a document participate in more than
12 comparisons. No exhaustive document-pair LLM pass is performed. Preserve
multi-incident/version/jurisdiction scope and uncertainty; changing observations
are not inherently corrections or contradictions.

`relationship_coverage` reports `candidate_pairs`, `evaluated_pairs`,
`context_exceeded_pairs`, `non_exhaustive` and `candidate_limit_reached`. Pair
requests whose complete source/evidence payload exceeds context are skipped and
counted, not truncated. Coverage is nonexhaustive even when no cap was reached.
Generation-wide counts are withheld under `known_by` to avoid leaking future
coverage. Pagination traverses stored results and cannot recover unexamined
pairs. No edge means **no supported stored relationship found**, not proof of
no relationship. Chronology never creates semantic edges.

## 5. Dates and historical visibility

Dates belong to scoped mentions/assertions, not a single document-wide event
date. One document may cover several incidents, observations, versions or policy
scopes. Preserve original spans, scope, precision, timezone, origin and uncertainty.
Publication/update dates describe availability of the report revision; build and
ingestion time describe operations. None substitutes for incident, observation
or state-validity time. Retrospectives may be published after their incidents.

Retain validated temporal bounds and original values. Normalize Thai Buddhist
Era dates only when explicit; ambiguous slash dates and unanchored relative
dates remain unknown. Legacy document handles retain `reference_time` and
`synthetic_reference` compatibility fields; a synthetic build reference is never
publication/incident evidence. Graph creation time is not historical truth.

`known_by` filters source publication, not database history. Offset timestamps
are inclusive; a date includes its configured local day, using the exclusive
start of the next day. Partial publication periods must be definitely before the
cutoff. Exclude/count unknown publication dates. If a later update makes current
wording unavailable at the cutoff and no older revision exists, exclude it.

Apply visibility to candidate documents, both relationship endpoints, supporting
spans and derived descriptions before ranking/limiting, and verify on hydration.
Do not leak future titles, summaries, corrected values, certainty or relation
explanations. If derivation visibility cannot be established, withhold the claim
and return admissible original evidence. Bounded scans disclose incompleteness.

Legacy tools retain independent `[event_start,event_end)` incident windows,
explicitly grounded `valid_at` state applicability and `known_by` publication
visibility. Unknown starts do not mean always valid; absent ends do not prove
indefinite validity. Proposals do not establish completed states. Latest
observations and publication order remain different views.

Each mention selects a primary `evidence_id` and up to eight additional
`evidence_ids`, allowing date headers and incident text to be supported separately.
Catalog `evidence` is the primary anchor; `evidences` holds all exact validated
spans. `support_chunk_ids` covers all intersecting final chunks, used by legacy
search/ranking rather than only its first chunk.

Legacy incident matching sends scoped metadata/source support once, without
repeating nested temporal evidence, and compares at most 20 representative
incidents per mention. `context_budget` leaves identity uncertain/unresolved,
records a warning/count and does not abort graph preparation. At most 20 uncertain
links are retained; these are not definite memberships.

## 6. Conversational tool contract

| Tool | Contract |
| --- | --- |
| `search_articles(query, limit=4, document_ids=None)` | Existing dense/BM25 RRF, 1–8 chunks, query 1–4,000 characters. Optional at most 100 IDs filter both branches before ranking/limiting. Omitted filter preserves corpus-wide search; invalid/stale IDs must not silently broaden it. |
| `read_article_chunk(chunk_id, neighbors=1)` | Existing known chunk read; neighbors 0–2 on each side, up to five chunks. |
| `search_document_graph(query, limit=4, offset=0, known_by=None)` | Discover documents in the published index, with identity/revision, support, dates, status and coverage. Limit 1–8; offset pages a stable generation/order. |
| `get_document_relationships(document_id, limit=8, offset=0, known_by=None)` | Page stored relationships touching a document, including direction, certainty and source support. Limit 1–8; subject links remain distinguishable from incident links. |
| `read_document(document_id, offset=0, max_chars=12000)` | Page exact immutable source text by returned ID, with revision, source offsets/lines and continuation. Offset counts characters, not results; no arbitrary paths. |
| `search_temporal_documents(query, ...)` | Retain legacy event-oriented search/time filters, using catalog mentions and original Qdrant passages. |
| `get_event_timeline(event_id, ...)` | Retain supported event developments, ordering/filters, bounded passages and stable continuation cursors. |

Graph query limits are 1–8, with nonnegative result offsets; `max_chars` is
1–12,000 with a nonnegative source character offset. Graph search/relationship
responses have a 16,000-character serialized metadata budget. Search uses lexical
cards plus up to eight Qdrant BM25 chunks, then one-hop saved relationships from
up to eight seeds, examining at most 64 edges and adding at most 32 documents. No
query embedding or extraction LLM call occurs. Results disclose metadata/evidence
shortening, truncation, coverage and `next_offset`. These bounds do not promise
exhaustive graph coverage; pagination cannot remove build omissions.

Legacy timelines retain at most eight passages, 16,000 passage characters and
8,000 metadata characters per response. Rebuilds invalidate generation-scoped
event IDs/cursors; stable document IDs still require revision validation.

Graph discovery/relationship, whole-document reading and legacy temporal tools
are registered only in enabled modes. Document-filtered Qdrant search remains
available with mode off. Unprocessed sources can still be read in enabled modes.
Enabled-but-unavailable tools disclose unavailability. Ordinary
fallback leads must not claim successful historical filtering. `read_document`
has no `known_by` argument and performs no historical filtering itself; callers
must maintain admissible discovery IDs/revisions and the cutoff.

Route document questions through discovery, relationships and original reads or
`search_articles` restricted to selected IDs. Direct hybrid search remains
appropriate for passage questions. Cite original filename/line ranges, distinguish
derived relations from quotations, and follow continuations within existing turn
limits. No query-time extraction/matching LLM calls or graph writes.

## 7. Migration, publication and failure policy

Graph/catalog schema is bumped to **2**, with a new graph fingerprint. Never reuse
or relabel old
entity/episode generations as document graphs. Stage a new owned physical graph,
validate its catalog and select the coherent Qdrant/graph/catalog generation by
atomically replacing `.rag/index.json`. Retain the previous coherent manifest
and artifacts. No in-place active graph rewrite, global deletion or early cleanup.

Bump the Qdrant payload/index fingerprint for `document_id` and revision on **all
chunks**, including mode off. Old collections missing these fields require one
safely staged rebuild. Do not attach a new catalog to incompatible old payloads.
Later graph-only changes reuse compatible Qdrant without altering dense/BM25
ranking. Revalidate final chunk mappings and support.

Separate identities for Qdrant content/chunking/embedding/lexical/payload schema,
extraction content/configuration, matching/schema/policy and effective session
capability. Model names alone cannot detect weight changes; use
`RAG_GRAPH_DEPLOYMENT_REVISION`. Exclude credentials from public fingerprints.

Graph names combine namespace, persisted workspace identity and random build ID.
Use ownership markers, journals and immutable checksummed catalogs. Before
publication verify processed/unprocessed status for every document, resolving
edge support, counts/checksums, graph health/ownership and Qdrant compatibility.
Ready can mean declared incomplete coverage; interrupted builds are never ready.
Zero edges is valid when coverage/statuses are reported honestly.

| Situation | Required behavior |
| --- | --- |
| `off` | No Graphiti import, FalkorDB connection or extraction; ordinary Qdrant search/chunk reads work. |
| Invalid sidecar or Qdrant staging failure | Fail startup before replacement; preserve active state. |
| Complete document exceeds context | Explicit `context_exceeded`/unprocessed coverage; retain source text and Qdrant evidence. |
| Other graph/extraction failure, `required` | Publish nothing; fail startup and preserve the working generation. |
| Other graph/extraction failure, `optional` | May publish verified current Qdrant/catalog with graph unavailable; never attach an old graph to new sources. |
| Query outage/timeout/integrity failure | Withhold invalid graph evidence; disclose failure/degradation. Ordinary tools remain usable. |
| Cancellation/crash | Stop work, close clients, retain active manifest and journal unselected artifacts for scoped recovery. |

Unchanged healthy startup reuses validated state; extraction cache validity alone
does not establish graph readiness. Recovery/cleanup protect active and retained
previous generations, reject uncertain ownership and honor Qdrant's lock.

## 8. Client budgets and diagnostics

Keep the optional pinned dependency and Compose service. Use Graphiti's structured
client with an explicitly injected local Chat Completions client, configured
output mode and application schema validation. This path is separate from the
conversation model's Responses fallback. No hosted default, automatic entity
ingestion or LLM reranker. Document discovery uses metadata plus Qdrant BM25;
legacy graph discovery is lexical too. Neither makes graph query embedding calls.
Ordinary dense Qdrant search retains its configured embeddings and existing
`encoding_format` compatibility.

Retain [existing settings](temporal_retrieval.md#configuration). Enforce one graph
LLM HTTP request at a time, zero transport retries and at most one JSON/schema
repair (two HTTP attempts total), bounded by request/build deadlines. Reject
empty, incomplete and filtered responses distinctly from context overflow.
Reserve graph output separately from chat output.

JSONL/journals retain safe finish reason/token/count diagnostics without response
bodies or credentials. Include processed/unprocessed counts, cache hits/misses,
compared/skipped candidates, accepted/uncertain relationships and timeouts.
Disable Graphiti analytics and OpenAI trace export. Graphiti internal calls are
not automatically covered by Agents SDK payload instrumentation.

## 9. Implementation sequence and acceptance gates

The code integrates the stages below; acceptance still requires the evidence
listed afterward, including reviewed model quality.

1. Version identity/evidence/extraction/coverage schemas and stage the Qdrant
   payload migration. Verify mode off and unchanged ranking.
2. Replace episode ingestion with whole-document structured extraction, validated
   cache reuse and oversized-document status.
3. Implement bounded candidate matching and the six app-owned relationship types.
4. Add document discovery, relationship inspection, document reads and filtered
   hybrid search while retaining legacy event-tool semantics and shared limits.
5. Verify schema migration, publication, recovery, mode changes and session identity.
6. Update isolated evaluation, review labels and report measured quality/limits
   before any release claim. Future long-document processing is deferred.

Required verification covers:

- Stable IDs/revisions on every chunk, including adaptive splits and mode off;
  content edits change revision, old payloads rebuild once, failed migration
  preserves the previous working index.
- Complete-document input with no extraction-window fallback; oversized sources
  remain readable/searchable and explicitly unprocessed. Partial output is not
  cached. Cache hits avoid extraction; content/config/schema changes invalidate.
- App-owned nodes/edges only, with no automatic Graphiti entity/episode calls.
  All six relationship meanings, directions, certainty and exact support persist.
- Shared subject versus same incident; chronology versus semantic updates;
  multi-incident/scoped dates; changing observations versus corrections;
  version/jurisdiction distinctions and conservative uncertainty.
- Bounded candidates as the corpus grows, explicit skipped/unprocessed coverage,
  and no false claim that empty relationships prove unrelatedness.
- Both hybrid branches apply document filters; invalid IDs never broaden search.
  Document pages reconstruct exact text without overlap or changed-file reads.
- Cutoffs exclude future endpoints/support/derived text and unknown dates;
  current revisions never masquerade as unavailable historical wording. Legacy
  event windows, applicability, timeline budgets and cursors retain their behavior.
  Separate date/header evidence survives multi-span retrieval; oversized incident
  matching remains unresolved with a warning rather than failing publication.
- Every publication crash boundary, wrong ownership/schema/checksum, dangling
  support, optional old-graph/new-Qdrant mismatch, required rollback, cancellation
  cleanup, lock enforcement and capability/session changes.
- No hidden query-time model calls; limits, failed-turn rollback, both conversational
  API paths, concise logs and credential masking remain intact.

For implementation changes, run relevant deterministic tests and the full suite
for retrieval/agent/lifecycle changes. Use temporary articles/state and unique owned graphs. Real database
checks establish persistence/query behavior; model checks establish measured
behavior for their tested setup only. Compare baseline and graph-assisted
retrieval at equal evidence budgets. Report recall, forbidden-future sources,
relationship support, uncertainty, coverage gaps, cache/model counts, latency and
storage growth. Human review and final-answer audits remain necessary. Earlier
reports and screenshots do not satisfy redesign gates.

Commands and isolation requirements are in
[validation and model evaluation](temporal_retrieval.md#validation-and-model-evaluation).
Documentation work does not run the user's corpus or establish live validation.
Exhaustive pair comparison, automatic source trust scoring, production multi-tenancy
and a custom timeline UI remain outside scope.
