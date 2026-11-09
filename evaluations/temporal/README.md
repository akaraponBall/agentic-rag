# Temporal and document graph evaluation fixtures

`corpus.json` freezes 24 author-created source documents and 36 labeled questions
across three incident families, two release branches and one policy family.
Labels include exact supporting source spans, required/forbidden sources,
publication cutoffs and incident-time filters. The split is recorded per case.
These are **unreviewed synthetic labels**. Human review and broader fixtures
(including the full D/R/L matrix) remain required before release quality claims.
Do not tune on held-out cases. Smoke fixtures are separate from this corpus.

Run `python -m evaluations.temporal.evaluate --output /tmp/temporal-evaluation.json`
using the temporal extra and configured local models/service. The runner always
uses temporary articles/state and a uniquely owned graph, never the user's
`.rag`. It reports failures before attempting retrieval when preparation fails.
It measures required-document recall@8 per case with denominator equal to that
case's required sources, forbidden-source counts and structural citation
resolvability. Baseline/temporal context budgets are eight passages and 16,000
text characters. No membership-precision, semantic-support or final-answer score
is inferred from these retrieval-only metrics. No Cloud dataset is created.

`reports/` contains actual measured smoke failures, an earlier successful but
low-recall two-report run, the failed frozen evaluation and the unchanged lexical
baseline. They intentionally do not claim the acceptance targets passed. Graph
names in reports identify synthetic test graphs; credentials/endpoints are not
included. Test graph volumes may be retained for inspection after stopping the
isolated containers. Use [the operations guide](../../docs/temporal_retrieval.md)
for setup, provenance inspection and ownership-scoped cleanup.

The document graph redesign keeps these legacy event cases, but historical reports
predate full-document extraction and app-owned document relationships. They do not
validate the new design. The extraction cache is
`settings.state/document_cache/<key>.json`, keyed by source/text/sidecar and
model/configuration/implementation; runners must isolate that state too.

Redesign acceptance additionally requires cases for:

- Stable `document_id`/`document_revision` on all chunks, optional `document_ids`
  filtering of both hybrid branches, exact document paging and schema migration.
- Complete-document extraction/cache reuse and invalidation, explicit
  `context_exceeded` unprocessed sources, and oversized relationship pair skips
  while Qdrant remains available. Oversized incident matching stays unresolved
  with a warning. No truncation/split extraction fallback.
- `APP_RELATED_SUBJECT`, `SAME_INCIDENT`, `ELABORATES`, `UPDATES`, `CORRECTS` and
  `CONTRADICTS`, including certainty, direction, exact source support and scoped
  dates distinct from publication. Test a primary incident anchor plus additional
  date/header evidence and retrieval through all `support_chunk_ids`. Chronology
  alone is not a semantic relation.
- The 12-neighbor metadata shortlist and 200-document posting cap, reported
  nonexhaustive coverage, and one-hop discovery limits (eight seeds, 64 edges,
  32 added documents). Pagination cannot recover unexamined pairs.
- `known_by` filtering of both endpoints, support and descriptions, no future
  metadata leakage, and retention of legacy event-tool behavior. Internal
  `episodes`/`chunk_episodes` are document-to-final-chunk compatibility handles,
  not actual Graphiti nodes.

Measure relationship semantic support/precision, uncertainty, coverage, cache/model
calls, time and storage separately from passage recall. Compare retrieval with
equal context budgets; final-answer support still needs review. Database mocks,
a passing deterministic suite or old reports cannot establish live model quality
or Cloud delivery. No live runs were performed for this documentation update.
