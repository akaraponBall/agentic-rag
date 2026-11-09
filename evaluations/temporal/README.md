# Temporal evaluation fixtures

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
