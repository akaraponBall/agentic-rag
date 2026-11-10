# Graph redesign validation — 2026-11-10

The redesign preserves ordinary passage retrieval and adds bounded, incremental
document-relationship enrichment. This report distinguishes tested properties
from production capacity and final-answer accuracy that remain unestablished.

## Functional and recovery gates

Final result: **134 tests passed**, including the live FalkorDB test, in 34.609
seconds. Ruff, ty, local Markdown link/anchor checks and `git diff --check` passed.

The acceptance suite covers:

| Criterion | Evidence |
|---|---|
| Preserve baseline retrieval | Exact ordinary search results before, during and after graph enrichment; existing lexical, filtering, citations and RRF regression tests. `lexical.py` is unchanged. |
| Bounded large-document work | UTF-8 section byte limits, deterministic sampling/coverage, per-side passage limits and output caps. |
| Bound candidate comparisons | A 1,000-document deterministic candidate test verifies at most N times the configured neighbor limit pairs. This is not an end-to-end 1,000-document load test. |
| Reuse unchanged work | Ready-generation reuse makes no extraction/matching calls; edits reprocess changed selected sections and affected pairs only. |
| Handle deletion | Removed sources and their edges disappear; surviving section/pair jobs reuse validated results. |
| Recover after interruption | Store close cancels the worker; a reopened store reuses completed SQLite jobs without reextracting completed sections. |
| Isolate graph failures | Pending/failed background enrichment leaves ordinary retrieval available; blocking required failures retain the published snapshot. |
| Preserve provenance | Source selectors and cached outputs validate before publication; Unicode offsets, malformed selectors/cache, current revisions and historical filters are checked. |
| Add useful graph discovery | A deterministic correction fixture discovers a connected amendment beyond the original top passage and retrieves its source text. This is a mechanism test, not model-quality proof. |
| Keep query execution bounded | Existing tool/context/turn limits, failed-turn rollback, SDK fallback and source paging regressions pass. |
| Validate live graph storage | Isolated FalkorDB ownership, generation isolation and reopen tests pass. |

Commands:

```bash
RAG_RUN_FALKORDB_TESTS=1 RAG_TEMPORAL_MODE=off uv run --extra temporal python -m unittest discover -s tests -v
ruff check agent_with_tools evaluations/temporal tests/test_graph_pipeline.py tests/test_temporal*.py tests/test_document_graph_adapter.py tests/test_config.py
ty check agent_with_tools evaluations/temporal tests/test_graph_pipeline.py tests/test_temporal*.py tests/test_document_graph_adapter.py tests/test_config.py
```

The suite requires local socket and language-resource access. The sandboxed run
could not finish cleanup; the complete run uses those permissions. Third-party
PyThaiNLP SQLite resource warnings and Graphiti deprecation warnings remain visible.

## Live four-article benchmark

The configured `qwen3.6-35B` model processed copies of the repository's four
articles with default graph selection/concurrency and graph reasoning `low`.
The benchmark used a 180-second request timeout and 3,600-second build deadline;
these limit waiting and do not improve inference speed. Sources, `.env` and the
production `.rag` were not modified. FalkorDB was started through the existing
Compose configuration without deleting its volume.

| Measurement | Observed |
|---|---:|
| Initial ingestion, including passage indexing | 364.841 seconds |
| Reused ingestion | 0.027 seconds |
| Document nodes / relationship leads | 4 / 3 |
| Section model jobs | 11 |
| Relationship model jobs | 6 |
| Selector repair calls | 0 |
| Section / relationship job time | 256.847 / 95.929 seconds |
| Maximum serialized model request | 21,082 bytes |
| Provider-reported prompt / completion tokens | 59,155 / 39,586 |
| Model calls on graph queries / ready reuse | 0 / 0 |
| Ordinary results identical after reuse | Yes |

Section coverage was 4/12 for `AI 2027.md`, 2/2 for `Code execution with MCP.md`,
1/1 for `Introducing to Model Context Protocol.md`, and 4/23 for
`pv_forecasting.md`. All six shortlisted pairs were evaluated with no context
overflow. The three returned leads were shared-subject relationships; they are
unreviewed model judgments, not verified improvements in answer accuracy.

The report is `/tmp/graph-redesign-live.json`; retained isolated state is
`/tmp/graph-benchmark-0yjkboz7/state`. These local artifacts may be removed by system
temporary-file cleanup. Reproduce with:

```bash
RAG_GRAPH_LLM_TIMEOUT=180 RAG_GRAPH_BUILD_TIMEOUT=3600 uv run --extra temporal python -m evaluations.temporal.graph_benchmark --output /tmp/graph-benchmark.json
```

There is no comparable timed successful old-pipeline run, so this report does not
claim a measured before/after speedup. The cold build still spends minutes on
model inference. Request size and selected work are bounded; initial inference
cost is not eliminated. Background inference may also compete with chat on a
shared GPU, which needs deployment-specific measurement.

## Remaining release decisions

Production throughput/freshness certification needs document counts, size
distribution, update rate, hardware and latency targets. Final-answer accuracy
needs reviewed query/evidence labels and comparisons against the unchanged
retrieval baseline. No arbitrary-scale, multi-process, backup-restoration or
held-out answer-quality claim follows from these checks. Embedded Qdrant remains
single-owner, as requested; no Qdrant server migration is included.

Ordinary ingestion retains its existing full snapshot rebuild on corpus changes.
Incremental reuse in this redesign concerns graph model work; baseline indexing
was deliberately preserved.
