# Runner reproducibility and fairness audit

Audit performed against the frozen [protocol](protocol.md),
[run metadata](run/metadata.json), and implementation before final answer scoring.
This audit did not invoke the model, inspect answers to alter execution, change the
running harness, or rebuild either database.

## Overall assessment

The runner implements the intended comparison of two **agent configurations**.
No material implementation error was identified that invalidates this run. The
test can establish which configuration answered these 20 questions better under
the recorded settings. It cannot isolate the effect of saved graph edges or
establish a population-wide quality improvement from a single sample.

## Controls verified

| Control | Code evidence and assessment |
|---|---|
| Main agent construction | Both arms use the production `Agent` name, `INSTRUCTIONS`, `ModelCaller`, and `ModelSettings`: configured output budget and reasoning effort, `parallel_tool_calls=False`. No references or evaluator labels are passed to the agent. |
| Tool availability | Baseline exposes exactly `search_articles` and `read_article_chunk`. Graph exposes those plus the same five document/compatibility tools as graph-enabled CLI. No MCP or web tools are provided. The production prompt is identical; its graph-specific paragraphs are conditional on tool availability. |
| Limits | `EvaluationDiagnostics` subclasses production `Diagnostics`, preserving context estimation and model/tool-call limits. `Runner.run(max_turns=...)` and `asyncio.timeout(...)` use the same configured limits as CLI. Metadata records 24 model calls, 24 tools, 300 seconds, 262144 context tokens and 16384 output tokens. These are this deployment's settings, not repository defaults. |
| Fresh history | Each arm/question receives its own `SQLiteSession` with the SDK's default `:memory:` database. This represents independent initial questions, without conversation contamination. The production CLI's persistent multi-turn conversation is deliberately excluded. |
| Failure history | CLI rolls failed turns back to their prior session history. The harness instead closes and discards the question's isolated session. With empty initial history and no subsequent session reuse, these are equivalent for the evaluated questions. |
| Runner wrapper | Production `Observability.run_turn` calls `Runner.run`; it adds trace/group metadata and optional observations, not retries or answer transformations. Calling `Runner.run` directly with tracing disabled preserves conversational execution while excluding tracing overhead. |
| Retries and API behavior | Both use `AsyncOpenAI(timeout=60, max_retries=1)` and production `ModelCaller` with Responses-to-Chat-Completions fallback. Failed turns are retained and not selectively rerun. `--resume` skips all recorded combinations, including failures. |
| Existing vector index | Snapshot copying acquires the normal exclusive embedded-Qdrant lock, uses SQLite backup for database files, copies published metadata and opens a distinct temporary state directory. It never calls ingestion. Both arms search the same collection, vectors and BM25 representation. |
| Existing graph | The published catalog checksum, source revisions, Qdrant chunks and live graph records are verified. The existing graph is only opened/verified/queried; no graph extraction or graph write path is called. Metadata records the selected generation and 42 saved relationships. |
| Source identity | Frozen raw article hashes are checked separately from the normalized source hashes that identify index text. This distinction accommodates newline normalization without silently accepting changed raw files. Article inventory and indexed source text must match. |
| Order | Arms run sequentially and alternate first position on consecutive questions: ten baseline-first and ten graph-first pairs. No parallel evaluation model work is scheduled by the harness. |
| Durable evidence | Each arm records answer/status, start/end times, wall duration, complete tool arguments/results, token usage and counts. Each JSONL row is flushed and fsynced before the next arm. Credentials are redacted; provider exception bodies are not copied into the artifact. |
| External tracing | `set_tracing_disabled(True)` and an empty trace-processor list remove the SDK exporter. Graphiti telemetry is disabled. The harness never instantiates the optional Langfuse integration. |

The baseline uses a shared `KnowledgeStore` whose internal catalog and adapter
are present, but its two exposed tools do not read document relationship records.
`search_articles` has an optional incident-metadata augmentation path; the recorded
`graph_event_enrichment=false` disables it for this run. Thus this run's baseline
does not receive graph descriptions, relationship labels or incident candidates
through ordinary passage search. Document UUIDs and source revisions in Qdrant
payloads are shared baseline citation/filter metadata, not relationship evidence.
For a future run with incident enrichment enabled, the harness would need an
explicit baseline configuration boundary to prevent incident-metadata leakage.

## Differences and interpretation limits

1. **This compares tool packages, not edges alone.** The graph arm additionally
   offers metadata/BM25 discovery, saved one-hop expansion, relationship browsing,
   and bounded original-document reads of up to 12000 characters. A better answer
   can result from easier discovery, broader source reads or a different tool
   strategy. A graph win does not by itself prove that an edge caused the gain.
   Conversely, extra schemas and discovery calls impose real agent-level cost.
   An edge-disabled ablation with the same discovery/read tools would be needed
   to isolate the incremental contribution of relationships.
2. **First-call compatibility overhead is asymmetric.** One `ModelCaller` is
   shared across arms, just as a CLI process remembers a fallback. If Responses
   is unsupported, the first baseline turn pays the capability-probe/fallback
   cost and subsequent turns reuse Chat Completions. This is included in its
   wall time and `model_api` records the adapter after each turn. A latency
   conclusion should not depend on one question's first-call difference. No
   capability probe is added after the fact.
3. **The measured clock is answer latency after preparation.** It starts
   immediately before the timeout/`Runner.run` and includes model thinking,
   tool work, request retries/fallback, hook processing and answer finalization.
   It excludes snapshotting, graph startup verification, local lexical warmup,
   schema construction, creation/closure of the in-memory session, terminal
   rendering and post-turn artifact serialization. CLI starts its clock slightly
   earlier, before history lookup/diagnostic construction. These small local
   differences mean the recorded measurement is not literal keyboard-to-render
   timing, and it excludes the earlier 27-minute graph build.
4. **Timeouts are outcomes, not missing observations.** Both arms have the same
   300-second turn deadline; a configured API request can time out sooner. Failed
   turns retain partial tool evidence but no delivered final answer. Their total
   elapsed time must remain in primary latency/reliability summaries. The
   `model_seconds` accumulator includes only requests whose LLM-end hook fired,
   so it is not a complete model-time estimate for an interrupted request. Use
   `duration_seconds` for response-time conclusions.
5. **Sampling is unseeded and unrepeated.** Neither production CLI nor harness
   sets temperature or a random seed; the model/server defaults apply. Identical
   limits and alternating order do not remove sampling variation, prompt-cache
   effects, shared server load, connection warming or model deployment changes.
   There is one observed answer per arm per question, without best-of-N
   selection. Small quality or latency differences require repeated runs.
6. **The graph is intentionally incomplete.** Recorded warnings disclose partial
   section coverage, exhausted relationship candidate budget, non-exhaustive
   coverage and disabled incident enrichment. An absent edge cannot establish
   unrelatedness; conclusions apply to this published generation.
7. **Reproducibility is bounded.** The dataset, source text, prompt and published
   index identities are recorded. The model is identified by its deployment
   name, not a cryptographically pinned weight revision; its serving hardware,
   sampling defaults and concurrent load are not captured. Resume validates
   dataset/configuration/corpus/generation identity but does not currently
   compare the stored prompt hash or tool implementation hashes. Exact
   stochastic replay is therefore not promised. Retain the source checkout and
   lockfile alongside the artifacts when repeating the study.
8. **This is a cold-conversation test.** It excludes follow-ups, cross-turn memory,
   live graph enrichment, service outages injected on purpose, and web/MCP use.
   It measures the production SDK loop and retrieval tools without the terminal
   frontend or optional trace delivery.

## Suggested next experimental controls

If the paired results justify further investment, repeat the same frozen cases
several times with reversed pair order and report distributions rather than only
means. Add a discovery/read-tool arm with saved edge expansion disabled to test
whether relationships themselves improve evidence coverage. Retain separate
single-document and synthesis results, actual graph-tool usage, and failed-turn
counts when deciding whether any added answer quality warrants added latency.
