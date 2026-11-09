# Temporal compatibility record — 9 November 2026

Status: narrow compatibility demonstrated; application quality/release gates incomplete.
The implementation remains experimental and default off. See
[operations](temporal_retrieval.md) and the
[mandatory acceptance plan](temporal_retrieval_implementation_plan.md).

## Tested components

| Component | Observed value |
|---|---|
| Compatibility interpreter | CPython 3.12.3 |
| Existing application/test interpreter | CPython 3.14.8 |
| uv | 0.12.23 |
| Graphiti | `graphiti-core[falkordb]==0.31.2` |
| FalkorDB image | `falkordb/falkordb:v4.22.2` |
| Resolved image digest | `sha256:03f53c46223ac2c0aab05ede7c6a8d9299255b7fd228909424f2c453f7a8cfcd` |
| FalkorDB module | 42202 |
| Python FalkorDB / Redis | 1.8.1 / 8.1.0 |
| Application OpenAI / Pydantic / Qdrant | 3.42.0 / 2.13.0 / 1.20.0 |
| Local chat deployment | `qwen3.6-35B`; weights revision not supplied |
| Local embedding deployment / dimension | `bge-m3` / 1024 |
| Structured modes | Both `json_schema` and `json_object` validated on a small schema |
| Additional transitive backend/analytics packages | `neo4j==6.4.1`, `posthog==7.86.0`; unused backend and disabled analytics |

The minimal isolated Python 3.12 install additionally needed HTTPX (already a
dependency of the application). Combined resolution with the existing project
lock succeeds on Python 3.12; the extra changes only the recorded optional
dependencies plus the resolved certifi certificate bundle. No deliberate second
graph backend was installed. Configured local endpoints were used explicitly;
no hosted-model defaults or cross-encoder were constructed. No Cloud delivery
claim is made. Graphiti telemetry is disabled before import.

## Compatibility checks actually run

An isolated Graphiti probe on loopback port 16379 created indexes, ingested two
synthetic related flood episodes sequentially, searched with an explicit copied
`EDGE_HYBRID_SEARCH_RRF`, resolved sources using `get_nodes_and_edges_by_episode`,
and excluded edges with a date filter. It reopened the graph, verified a second
graph name was empty, and verified both episode UUIDs after container restart.
Read-only search caused zero extraction/reranker calls. This is compatibility
evidence, not accurate incident-membership or answer-quality evidence.

The image startup script ignores command arguments. Initial `/data` volume and
command-line AOF assumptions were incorrect; inspection found the supported
`REDIS_ARGS` environment setting and `/var/lib/falkordb/data` path. Compose uses
the corrected configuration. A separate isolated AOF-volume container on 16380
confirmed `appendonly=yes`, the mounted data directory, persisted an application
ownership marker across restart, and served Browser HTTP 200 on loopback 13000.
The implemented adapter's opt-in real database test additionally passed named
generation isolation, readiness checks, close/reopen, ownership rejection and
ownership-checked teardown without model/embedding requests.

Verified signatures and behavior:

```text
FalkorDriver(host, port, username=None, password=None, database=<explicit graph name>)
Graphiti(graph_driver=..., llm_client=..., embedder=..., cross_encoder=..., max_coroutines=1)
OpenAIGenericClient(config=..., client=..., max_tokens=..., structured_output_mode=...)
add_episode(..., group_id=<same graph name>, previous_episode_uuids=[...], update_communities=False)
search_(query, config=<explicit RRF>, group_ids=[<same graph name>], search_filter=...)
get_nodes_and_edges_by_episode(episode_uuids)
```

Fresh episode ingestion omits `uuid`; returned UUIDs are persisted. The protected
`_generate_response` interface receives positional `max_tokens` and `model_size`;
the retry adapter preserves this signature. `EmbedderClient.create` call sites use
one-element text lists and expect a single vector; `create_batch` preserves order.
Token arrays and multi-text `create` inputs are explicitly rejected. Query work
uses no extraction or LLM reranking. Every endpoint omits `encoding_format` using
the existing OpenAI SDK compatibility override.

## Application model failures and limitations

Small-schema structured-output success did not establish application-schema
compatibility. Real runs recorded truncation at a 4096-token output budget,
a timeout with an 8192-token budget, and invalid quote offsets/mention references.
Those runs failed before publication. Supplying exact evidence choices and
validated mention IDs addressed copying/counting failures without accepting
fabricated offsets. An end-to-end two-document run subsequently built a ready
generation in 11.90 seconds (8 extraction calls), reused it with zero extraction,
and queried with zero extraction calls. It retrieved only one of two required
documents (recall@8 **0.50**) with zero forbidden-future sources. This fails the
plan's recall target. A four-document follow-up also rejected invalid metadata
provenance before publication. These results must not be described as passing
the four-report/application-quality gate.

After switching application extraction to exact source-span IDs, the four-report
run rejected an incomplete event-match response. The frozen 24-document,
36-question retrieval evaluation was then run with reasoning `none`, an
8192-token graph output budget and 120-second request deadlines. Preparation
failed in event matching after 115.13 seconds with `incomplete_output`, before
publication. Therefore it produced **no held-out recall or precision score**.
The failed run is recorded in `reports/frozen-evaluation.json`; future runs must
not substitute baseline/mock metrics for the missing actual-model results.

Detailed actual-model reports are retained under `evaluations/temporal/reports/`.
These use unreviewed author-created fixtures. No final-answer semantic support,
held-out production accuracy, membership precision, p50/p95 benchmark, peak
container/process memory, full matrix pass, or Cloud dataset delivery is claimed.

Default baseline tests and the lexical evaluation passed before implementation.
The deterministic temporal suite covers four-report expansion, publication cutoff
leak prevention, separate incidents, immutable text, sidecar changes, reuse,
required/optional failure, stale handles, corruption, pagination, cancellation,
publication crash boundaries, and both agent model APIs. The full D/R/L matrix
is larger than these tests and remains a release requirement.

Final checks: all **67** tests passed with the temporal extra and real database
switch enabled. After `uv sync --locked` removed Graphiti and its extra, the
default suite ran **67** tests with **66 passing and one explicit real-database
skip**. The pre/post lexical evaluation's rankings, scores, reciprocal ranks and
recall values match exactly; only indexing/query timings differ. Local document
links, `git diff --check`, Python compilation, Ruff F/I checks and formatting
checks passed. Initial sandbox runs stalled or could not download BM25 resources;
the reported successful test runs used approved local socket/download access.

Static-analysis follow-up: the full Ruff ruleset and ty now pass over
`agent_with_tools`, `evaluations/temporal` and `tests/test_temporal*.py`, with
the pinned temporal extra installed. Fixes include initialized-state guards,
explicit date-bound narrowing, loop callback binding and a test HTTP client
matching the installed OpenAI SDK. The full suite again ran 67 tests, with
66 passing and the real-database check explicitly skipped. These checks do not
establish the outstanding model-quality gates.
