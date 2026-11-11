# Validation record

## Frozen inputs and execution

The dataset was written and exact support quotations were checked before live
responses were generated. Its raw file SHA256 is
`528114f6903066346ee7c6c59496347cee09c15c6aae72cd95907c8f2967cb45`.
The runner separately validates every raw article hash, normalized indexed text,
the catalog checksum and graph/vector consistency. The CRLF Bitter Lesson file
has different raw-byte and normalized-text hashes; both checks pass by design.
The source/lockfile hashes in [runtime_provenance.json](runtime_provenance.json)
supplement [metadata.json](run/metadata.json) for the existing dirty checkout.

The actual run command was:

```bash
uv run --locked --extra temporal python -m evaluations.main_agent_comparison \
  --dataset docs/evaluation/main_agent_dataset.json \
  --output docs/evaluation/run
```

Network access to the configured local model, embedding and FalkorDB services
required running outside the filesystem/network sandbox. A connectivity check
passed before execution. No ingestion or graph regeneration was performed.

## Runtime tests and static checks

Before the live run, the full existing suite completed:

```text
RAG_TEMPORAL_MODE=off uv run --locked --extra temporal python -m unittest discover -s tests -v
Ran 140 tests in 25.017s
OK (skipped=1)
```

The skipped test is the opt-in FalkorDB ownership/integration test. This suite
uses deterministic model fixtures and local loopback endpoints; its success is
separate from the actual live answer evaluation. The live comparison verifies and
queries the existing graph rather than creating a test graph.

Ruff lint and ty passed for the repository-documented scope (`agent_with_tools`,
`evaluations/temporal`, graph-pipeline and temporal tests). The repository-wide
formatting check in that scope found pre-existing formatting differences in
`agent_with_tools/lexical.py`; that unrelated file was preserved. New evaluation
modules/tests are checked separately and must pass lint, formatting and typing.

The first 10 new runner/metrics tests passed. They check owner-lock refusal,
SQLite snapshot isolation, stale-corpus rejection, raw newline-sensitive dataset
hashes, tool limits and retained evidence, strict evidence boundaries, duplicate
source equivalence, citation provenance and latency/failure summaries. Blinding
tests additionally check stable A/B labels and exclusion of operational metadata.

## Final checks

After all helper changes, the same full-suite command completed:

```text
Ran 156 tests in 21.112s
OK (skipped=1)
```

The skipped test remained the opt-in FalkorDB ownership/integration test. All 40
live evaluation turns completed, all using Responses (no compatibility fallback).
Two invalid-neighbor tool calls occurred in baseline and one in graph; these
returned recoverable tool errors and remain in the traces. One graph-discovery
response was marked degraded with selective-coverage warnings and a ready graph;
no direct hybrid search was degraded. There were no invalid original-text spans.

Final Ruff lint and ty passed across the union of the README/technical-reference
scope and all four new modules/four new test files. The commands were:

```bash
ruff check agent_with_tools evaluations/temporal evaluations/main_agent_comparison.py evaluations/comparison_metrics.py evaluations/blind_comparison.py evaluations/report_comparison.py tests/test_graph_pipeline.py tests/test_temporal*.py tests/test_document_graph_adapter.py tests/test_config.py tests/test_main_agent_comparison.py tests/test_comparison_metrics.py tests/test_blind_comparison.py tests/test_report_comparison.py
ruff format --check agent_with_tools evaluations/temporal evaluations/main_agent_comparison.py evaluations/comparison_metrics.py evaluations/blind_comparison.py evaluations/report_comparison.py tests/test_graph_pipeline.py tests/test_temporal*.py tests/test_document_graph_adapter.py tests/test_config.py tests/test_main_agent_comparison.py tests/test_comparison_metrics.py tests/test_blind_comparison.py tests/test_report_comparison.py
ty check agent_with_tools evaluations/temporal evaluations/main_agent_comparison.py evaluations/comparison_metrics.py evaluations/blind_comparison.py evaluations/report_comparison.py tests/test_graph_pipeline.py tests/test_temporal*.py tests/test_document_graph_adapter.py tests/test_config.py tests/test_main_agent_comparison.py tests/test_comparison_metrics.py tests/test_blind_comparison.py tests/test_report_comparison.py
```

The formatting result is **39 formatted files, one pre-existing unformatted
file** (`agent_with_tools/lexical.py`). All eight new Python files passed
formatting. The unrelated existing file was not changed, and no lint/type
suppressions were added.

## Artifact construction and review

The post-run commands were:

```bash
uv run --locked --extra temporal python -m evaluations.blind_comparison --dataset docs/evaluation/main_agent_dataset.json --run docs/evaluation/run/results.jsonl --output docs/evaluation/blinded --mapping docs/evaluation/judge_mapping.json
uv run --locked --extra temporal python -m evaluations.comparison_metrics --dataset docs/evaluation/main_agent_dataset.json --run docs/evaluation/run/results.jsonl --output docs/evaluation/metrics.json
uv run --locked --extra temporal python -m evaluations.report_comparison --dataset docs/evaluation/main_agent_dataset.json --run docs/evaluation/run/results.jsonl --metrics docs/evaluation/metrics.json --judgments docs/evaluation/blinded_judgments.json --mapping docs/evaluation/judge_mapping.json --output docs/evaluation/report.md
```

Packets were prepared incrementally for completed pairs while the sequential run
continued. The final dataset still has its original hash. The judge reviewed
packets in batches; the primary assistant audited all decisions and incorporated
the two documented [scoring clarifications](judgment_audit.md). The report builder
validates all 20 paired IDs, the A/B mapping, four score dimensions, score ranges,
totals, fact coverage and winner calculations before producing tables/appendices.
The final report adds reviewed interpretation and recommendations to this
mechanical draft; rerunning the builder overwrites that narrative, so use a
separate output directory to reconstruct a draft without replacing the review.

The structural citation checker was repaired for the application’s terminal-blank
line convention and compound/single-line references. Regression tests cover
these cases. All 35 recognized baseline references and 39 recognized graph
references have resolvable file/line bounds; this does not mean their claims are
entailed. Both graphs were rendered locally in headless Chrome and visually
inspected: all values/labels and all 20 latency pairs are visible and readable.
Their exact plotted data are in [chart_data.json](chart_data.json).

The graph-build journal for the exact recorded generation is copied to
[graph_build_journal.json](graph_build_journal.json) as the source for the earlier
27-minute ingestion-cost observation. It is not included in question-response
latency. Production state, source articles, runtime source hashes, artifact
identities, local links, score/metric arithmetic and credential redaction are
checked before handoff. The existing user edits remain preserved.

Final artifact verification passed: the dataset/source hashes and support quotes,
40 unique successful turns, 20 complete judgment/mapping/score/packet sets,
independently recomputed wins and latency means/medians, unchanged runtime source
hashes and published generation/fingerprint, both SVG documents, credential
redaction, and 85 local Markdown links. `git diff --check` passed. Artifact file
checksums are retained in [SHA256SUMS](SHA256SUMS).
