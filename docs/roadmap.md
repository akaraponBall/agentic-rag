# Roadmap

This is a working backlog, not a committed implementation schedule. The immediate
goal is to compare the agent's answers with and without graph capability before
choosing the next feature. Implemented behavior and recorded evaluations belong
in the [technical reference](technical_reference.md); diagrams belong in
[system architecture](system_architecture.md).

## First priority: compare answers with and without the graph

The main question is whether graph discovery improves source selection and final
answers enough to justify its build cost and response-time impact. Existing tests
and benchmarks establish implementation properties; they do not answer this
question. A paired final-answer evaluation harness is proposed work.

### Comparison conditions

Start with two conditions, using the same frozen articles, metadata, questions,
chat/embedding deployments and chat settings:

| Condition | Settings | Purpose |
| --- | --- | --- |
| Baseline | `RAG_TEMPORAL_MODE=off` | Ordinary dense/BM25 passage retrieval and chunk reads. |
| Document graph | `RAG_TEMPORAL_MODE=required`, `RAG_GRAPH_EVENT_ENRICHMENT=false` | Add related-document discovery and original document reads. |
| Optional later experiment | Graph enabled, `RAG_GRAPH_EVENT_ENRICHMENT=true` | Isolate the additional value/cost of incident search and timelines. |

The first two conditions measure the capability bundle exposed by each mode,
including additional source-reading tools. They do not isolate graph edges alone;
a narrower ablation can follow if the bundle helps. Keep MCP disabled initially
so external web results do not obscure the local-retrieval comparison.

Use separate article copies and state directories for each condition, fresh
conversation IDs, equal model/tool/time limits and a declared evidence budget.
Keep independent questions out of shared history; test follow-up conversations
as separate sequences. Retain model/deployment revisions and configuration with
each result. Run sequentially on shared hardware and repeat questions to measure
model variation. Never open two processes on the same embedded Qdrant state.

Finish enabled-mode ingestion before scoring answers, and verify a ready graph
for the current corpus. Pending or failed graph runs should be recorded as such
and excluded from the ready-graph comparison. Measure cold build, ready reuse and
background-chat contention separately from steady-state answer quality.

### Question set and review

Start with a small, human-reviewed set from the actual corpus, then keep a separate
held-out set for later decisions. Include:

- Direct facts and definitions answered by one passage.
- Explanations requiring evidence from multiple related documents.
- Updates, corrections and contradictions about the same scope/version.
- Shared-topic distractors that do not describe the same incident.
- English, Thai, mixed-language and cross-language questions.
- Missing-answer and wrong-company/version questions where uncertainty matters.
- Historical publication cutoffs with explicit expected admissible sources.

For each question, record expected facts, required/acceptable evidence spans,
forbidden sources and any cutoff. If a condition lacks historical discovery,
score honest uncertainty separately from an unsupported historical answer. Have
a human review the final answers and citations, ideally without knowing which
condition produced them. Retain tool traces to explain differences afterward.
Author-created synthetic labels can supplement this set but need review.

### What to measure

| Area | Record |
| --- | --- |
| Answer quality | Correctness, completeness, unsupported claims, contradictions and appropriate uncertainty. |
| Citation quality | Whether each material claim is supported by its cited original span. |
| Retrieval | Required-source recall, relevant evidence, wrong-scope sources and forbidden-future leakage. |
| Tool use | Tools actually used, graph leads followed, invalid arguments, retries and budget exhaustion. |
| Response cost | End-to-end duration, model/tool calls and reported tokens; distinguish failures/cancellations. |
| Graph cost | Cold/reused ingestion, section/pair coverage, cached jobs, storage and graph availability. |

Use existing `turn_duration` JSONL events for response timing. Optional traces
provide detailed model/tool activity; high-level JSONL does not contain full
answers or evidence, so the comparison must separately retain those outputs in
isolated evaluation artifacts. Choose a consistent tracing policy for all runs.
Inspect whether graph tools were used before attributing an answer difference to
graph discovery. Report per-question wins, losses and unchanged outcomes along
with aggregates; a few examples do not establish a reliable average improvement.

Agree on acceptable correctness, citation support, future-source leakage and
latency/cost targets after the pilot defines the workload. Keep the held-out
set untouched while tuning. Use results to decide whether to improve graph
coverage/tool guidance, improve baseline retrieval, or leave graph mode optional.

### Existing evaluation starting points

The [temporal fixture guide](../evaluations/temporal/README.md) describes current
synthetic runners. `evaluations.temporal.graph_benchmark` measures isolated
ingestion/reuse, coverage and ordinary-result stability.
`evaluations.temporal.evaluate` measures retrieval with incident enrichment.
`evaluations.compare_lexical` compares BM25 preprocessing. None of these is a
paired final-answer comparison harness. Reuse their isolation and provenance
patterns when adding one; do not present their scores as answer accuracy.

## Candidate improvements after the comparison

These are options to prioritize from evidence, not accepted requirements.

| Candidate | Evidence that would justify it | Suggested next step |
| --- | --- | --- |
| Retrieval diagnostics | Answers miss evidence but the failed stage is unclear. | Record branch ranks and retrieval-stage timings in optional diagnostics; keep JSONL concise. |
| Passage boundaries and embedding setup | Relevant evidence is split or cross-language retrieval fails. | Compare section/Thai-aware token-bounded chunks and verify deployed embedding formatting. |
| English–Thai reranking and evidence sufficiency | Candidates contain the answer but ranking or unsupported answering remains weak. | Evaluate a suitable reranker and reviewed abstention rules; avoid treating RRF as confidence. |
| Graph sampling and candidate selection | Useful relationships are missed by selected sections or shortlists. | Audit coverage gaps, then compare budgets against measured inference cost. |
| History compaction | Long conversations exhaust context. | Define a source-aware summary/retrieval policy that preserves provenance and rollback. |
| Server-backed Qdrant experiment | A measured workload needs multiple clients or service operation. | Add an optional server URL and compare persistence, filters, ranking, concurrency and latency. |
| Operational hardening | The intended deployment needs recovery or capacity guarantees. | Specify corpus/update/hardware targets; measure p50/p95, disk growth, GPU contention and restore behavior. |

The current embedded-Qdrant path remains the baseline. No server migration,
reranker, answer validator or new ingestion format is implemented by this roadmap.
