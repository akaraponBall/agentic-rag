# Roadmap

See the [status and runbook](STATUS.md) for the current implementation and
recorded baselines.

## Future semantic search for CSV metadata

- [ ] Prototype and evaluate semantic matching for `search_csv`.

`search_csv` currently ranks datasets by keyword matches in filenames, headers,
units, and optional aliases. Keyword matching will remain the primary signal.
Future semantic matching can supplement it for paraphrases and cross-language
queries, while exact filename matches keep priority and keyword search stays
available when embeddings are missing or the provider is unavailable.

For the proof of concept, start with metadata embeddings stored in the existing
SQLite catalog. Embed filenames, headers, units, and optional aliases using the
configured embedding model. Keep CSV rows out of embedding requests and refresh
cached vectors when the metadata or embedding model changes. Use
`inspect_csv` to verify the candidate's schema before querying it.

Compare against keyword-only search on English, Thai, and mixed-language
questions. Measure whether the correct dataset appears in the top five,
whether the agent queries the correct table, and how much latency is added.

## Candidate improvements

Use the evidence under each candidate to decide when to prioritize it.

- [ ] **Retrieval diagnostics.** If answers miss evidence and the failed
  stage is unclear, add branch ranks and stage timings to optional
  diagnostics and keep JSONL concise.
- [ ] **Passage boundaries and embedding setup.** If chunking splits relevant
  evidence or cross-language retrieval fails, compare token-bounded chunks
  that respect section and Thai word boundaries and verify the deployed
  embedding format.
- [ ] **English–Thai reranking and evidence sufficiency.** If the retrieved
  candidates contain the answer but ranking is weak or answers remain
  unsupported, evaluate a suitable reranker and reviewed abstention rules.
  Use RRF scores for ranking.
- [ ] **History compaction.** If long conversations exhaust context, define
  a source-aware summary and retrieval policy that preserves provenance and
  rollback.
- [ ] **Server-backed Qdrant experiment.** If a measured workload needs
  multiple clients or service operation, add an optional server URL and
  compare persistence, filters, ranking, concurrency, and latency.
- [ ] **Operational hardening.** If the intended deployment needs recovery
  or capacity guarantees, specify corpus size, update, and hardware targets.
  Measure p50 and p95 latency, disk growth, GPU contention, and restore
  behavior.
