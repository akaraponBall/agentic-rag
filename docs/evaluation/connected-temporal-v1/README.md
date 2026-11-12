# Connected temporal source corpus v1

This corpus adds **24 explicitly synthetic source documents** under [articles/connected_temporal](../../../articles/connected_temporal), with one validated publication sidecar per document. It supplements the original 16 articles; it does not replace or rewrite them. These sources are fictional examples, not reports about actual organizations or events.

| History | Documents | Relationships and distinctions |
| --- | ---: | --- |
| Northstar Transit | 6 | Continuing outage → restoration → corrected impact → permanent remediation; separate later hardware incident. |
| HarborSync | 6 | Stable release → advisory → shipped fix; separate preview interface and rollback; branch-specific support. |
| Lotus City | 6 | Proposal → adoption → scope correction → prospective amendment → bounded suspension; separate county jurisdiction. |
| Meridian Archives | 6 | Readiness claim → conflicting inspection → correction → partial gate completion → approved migration; separate hub postponement. |

Documents use explicit publication timestamps with UTC+07:00 offsets, event times, version/branch or jurisdiction scope, and qualified statements about what remains unknown. Publication and event times belong to the fictional scenario, not actual historical availability or file-creation times. The Lotus suspension uses a half-open effective interval. Later retrospective reports describe earlier events without pretending they were available at the earlier scenario time. English originals support English, Thai and mixed-language questions in a later dataset.

Each source carries its fiction notice and factual narrative in the article body. Sidecars contain title, publication time, timezone, source identifier and document kind; they contain no graph edges. Source identifiers use `urn:synthetic:...`, not fabricated publisher URLs. The manifest's evidence labels remain outside `articles/` and are not ingestion inputs. No existing evaluation question or reference answer was copied into the indexed corpus.

[corpus_manifest.json](corpus_manifest.json) freezes article and sidecar hashes, 16 intended source-supported relationships with exact evidence on both sides, and four pairs for which specific relation kinds are invalid. These are assistant-authored source labels requiring review, not a claim that the graph extracted every edge. A distractor may still have a legitimate broad related-subject edge. Missing graph edges must not be treated as negative source facts.

The manifest separates narrow incident/branch/jurisdiction `family` labels from four broader `split_group` labels. Keep all six records in each split group together when assigning future questions; a separate incident or preview branch is not independent held-out material when the same product's other records are used for development.

## Ingestion and existing state

The ingestion targets the configured main state, `.rag`, and the complete expanded 40-document `articles/` corpus. [ingestion.json](ingestion.json) records its latest status; a building or failed status is not a ready graph. It uses the configured models and graph limits, with incident enrichment unchanged/off. Optional Langfuse export is disabled for ingestion only; `.env` is unchanged.

The completed main-state ingestion published a ready graph for 40 documents and 245 passages, with 92 saved relationships. It evaluated 99 candidate pairs; the candidate limit was reached, so relationship coverage is non-exhaustive. The previous ready 16-document snapshot was retained. These counts describe ingestion and do not establish relationship accuracy or an answer-quality benefit.

The main state was initially locked by another Qdrant owner. Its lock was respected. An [isolated attempt](isolated_attempt.json) under `.rag/connected-temporal-v1` reached the configured whole-build deadline and retained its completed checkpoints. After the other owner was closed, 24 completed source-extraction checkpoints were imported into the main cache, where normal schema/span validation is applied on reuse. Existing main-state relationship checkpoints remain available too. No expected relationship label was inserted into a cache or graph.

Use ordinary chat after ingestion has completed and released the main state lock:

```bash
uv run --no-sync python -m agent_with_tools
```

To finish or resume its blocking ingestion without opening chat:

```bash
LANGFUSE_ENABLED=false uv run --no-sync python -m agent_with_tools --ingest-only
```

These commands inherit the configured `RAG_TEMPORAL_MODE`; use `required` explicitly if your local mode is off and a completed graph is needed. Do not open two owners on the same state directory. Main-state ingestion retains the prior coherent snapshot until its validated replacement is atomically published. Failed or interrupted builds keep completed request checkpoints for a later run. The isolated attempt did not replace the main snapshot and its state directory is not the main chat index.

The original pilot and relationship-v1 hashes describe the old 16-file corpus. Do not run them against this changed corpus and claim the old frozen protocol was reproduced. The old relationship validator correctly flags the changed root corpus inventory. Retain its source snapshot for an old-corpus comparison; freeze a separate corpus/question manifest for a new experiment.

## What this enables, and what remains untested

The source histories deliberately include multi-document corrections, staged remedies, publication-versus-event time, effective time, misleading newer records and branch/jurisdiction distinctions. They provide stronger material for graph discovery than unrelated educational summaries. They do not guarantee that graph search wins: hybrid search can still find the same originals, and explicit cross-references are shared evidence available to both arms.

Do not use the 16 manifest relationships as injected graph edges. Build the graph through the normal extractor. Review separate questions before seeing either arm's answers, preserve missing-edge cases, and use matched reading access, publication eligibility and cumulative evidence budgets. Trace a useful edge to an introduced source, read its original evidence, and identify the supported claim. Keep an enforced traversal diagnostic separate from natural tool choice. Incident timelines require a separately declared incident-enabled experiment; ordinary document links do not require incident enrichment.

No main-agent comparison, retrieval benchmark, judged answer run or prompt tuning is part of adding these sources. Ingestion's own validation/build statistics are readiness evidence, not proof of answer quality or benefit. This is a development fixture, not independent held-out real-world evidence.

Run local source/sidecar/evidence checks without model calls:

```bash
uv run --no-sync python docs/evaluation/connected-temporal-v1/validate_sources.py
```
