# Roadmap

## Candidate improvements

These are options to prioritize from evidence, not accepted requirements.

| Candidate | Evidence that would justify it | Suggested next step |
| --- | --- | --- |
| Retrieval diagnostics | Answers miss evidence but the failed stage is unclear. | Record branch ranks and retrieval-stage timings in optional diagnostics; keep JSONL concise. |
| Passage boundaries and embedding setup | Relevant evidence is split or cross-language retrieval fails. | Compare section/Thai-aware token-bounded chunks and verify deployed embedding formatting. |
| English–Thai reranking and evidence sufficiency | Candidates contain the answer but ranking or unsupported answering remains weak. | Evaluate a suitable reranker and reviewed abstention rules; avoid treating RRF as confidence. |
| History compaction | Long conversations exhaust context. | Define a source-aware summary/retrieval policy that preserves provenance and rollback. |
| Server-backed Qdrant experiment | A measured workload needs multiple clients or service operation. | Add an optional server URL and compare persistence, filters, ranking, concurrency and latency. |
| Operational hardening | The intended deployment needs recovery or capacity guarantees. | Specify corpus/update/hardware targets; measure p50/p95, disk growth, GPU contention and restore behavior. |

The current embedded-Qdrant path remains the baseline. No server migration,
reranker, answer validator or new ingestion format is implemented by this roadmap.
