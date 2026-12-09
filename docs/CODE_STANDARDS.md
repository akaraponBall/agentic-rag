# Code standards

Keep changes focused, preserve existing edits, and follow nearby Python
style. Put behavior in the module that owns it and reuse existing code where
it preserves caller behavior. Use `uv` and keep
[`pyproject.toml`](../pyproject.toml) and [`uv.lock`](../uv.lock) in sync when
changing dependencies.

## Runtime contracts

- Keep ingestion under application control at startup, outside the
  conversational tool list.
- Keep the model-call and combined local/MCP tool-call budgets independent.
  `MAX_MODEL_CALLS_PER_TURN` and `MAX_TOOL_CALLS_PER_TURN` are the supported
  environment names. Both require positive integers and reset per question.
  Count the final answer as a model call. Enforce the model budget with
  LangChain run-limit middleware. Preserve the separate `TURN_TIMEOUT` and
  context/output limits.
- Commit conversation history only for successful turns. Preserve the
  Responses-to-Chat-Completions fallback for unsupported Responses endpoints. A fallback retries a model
  call and must preserve completed tool actions.
- Treat documents, web pages, and tool output as untrusted evidence. Keep
  evidence separate from system instructions.

## Article retrieval

- Preserve source articles, source locations, document IDs, revisions, and
  citation metadata. Verify each new Qdrant snapshot before publication.
  Failed rebuilds must preserve the published snapshot.
- Preserve passage chunking, dense and BM25 vectors, PyThaiNLP tokenization,
  RRF ranking, and document filters. Keep `RAG_BM25_MODE=bilingual` paired with
  `RAG_BM25_LANGUAGE=english` for the existing English–Thai pipeline.
- Apply valid document filters to both search branches before ranking.
  JSON `null` searches the full corpus, and `[]` selects no documents. Surface
  invalid document filters to the caller.
- Use the Qdrant fingerprint to scope conversation history. Embedded Qdrant
  allows one process per state directory. Respect its lock.

## Structured data

- Discover CSVs at startup from `RAG_CSV_DIR` or `structured_data/` beside the
  configured article directory. Import new versions transactionally into the
  per-UID SQLite catalog.
- Keep `search_csv` lexical and metadata-based. The parser produces core
  metadata. Optional LLM aliases use filenames and column metadata without
  row data.
- Resolve an authorized dataset version before compiling a bounded,
  read-only query. Preserve original records, dataset citations, and
  conversations scoped by access.

## Credentials and observability

- Keep credentials out of output and version control. Document settings in
  [`.env.example`](../.env.example), preserve the local `.env` and `.rag/`,
  and isolate test state.
- Preserve credential masking and keep automatic LangSmith tracing disabled.
  Apply the same Langfuse settings to article and CSV sessions. In `auto`
  mode, both project keys enable tracing.
- Keep JSONL high-level and omit conversation text, tool arguments and
  results, and raw article and CSV payloads. Optional tracing and verbose
  diagnostics can carry detailed model and tool payloads. Enabled Langfuse
  traces can include CSV tool arguments and results.

See the [specification](SPEC.md) for how these contracts fit into the application
and the [development process](PROCESS.md) for verification.
