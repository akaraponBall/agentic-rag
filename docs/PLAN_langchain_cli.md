# Migrate the CLI to LangChain `create_agent`

`poc/langchain` | Research checked 9 December 2026

Replace the CLI's OpenAI Agents SDK loop with `langchain.agents.create_agent`
and call the compiled agent asynchronously with `ainvoke` once per question.
Keep the terminal as the owner of startup, commands, display, deadlines, and
shutdown. Keep the existing OpenAI-compatible endpoints, prompts, retrieval
and query implementations, and SQLite state locations. The OpenAI Python
package remains a transport dependency for embeddings and CSV enrichment,
and backs LangChain's `ChatOpenAI` integration. [LangChain agents](https://docs.langchain.com/oss/python/langchain/agents) · [ChatOpenAI integration](https://docs.langchain.com/oss/python/integrations/chat/openai)

Parity means the same CLI workflow, limits, tool availability, history,
and grounded results and citations for the same inputs. Live model responses
can vary in wording. The acceptance checks below use deterministic fixtures
for exact behavior and paired live runs for answer quality.

## 1. Capture the baseline and resolve dependencies

- Capture representative model requests for both APIs and CLI output from the
  existing tests. Save synthetic legacy SQLite histories produced through both
  model APIs, with user messages, a tool call and its result, and an answer.
  Include article-only and CSV-scoped sessions. Use temporary state throughout
  the comparison.
- Start with the verified stable releases `langchain[mcp]==1.5.2`,
  `langchain-openai==1.8.8`, and `langfuse==5.3.0`. Resolve these with `uv`
  against the project's Python range, current `openai` and `mcp` constraints,
  and `MCPAdapter`'s FastMCP dependency. Keep the provider route and embedding
  dependencies intact during resolution. Record the resolved versions in
  `uv.lock`. [LangChain release](https://pypi.org/project/langchain/1.5.2/) · [LangChain OpenAI release](https://pypi.org/project/langchain-openai/1.8.8/) · [Langfuse release](https://pypi.org/project/langfuse/5.3.0/) · [LangChain 1.5.2 dependency metadata](https://raw.githubusercontent.com/langchain-ai/langchain/langchain==1.5.2/libs/langchain_v1/pyproject.toml)

- [x] Run `uv run --locked python -m unittest discover -s tests -v` on the
  Agents SDK baseline. Record the results and confirm the synthetic baseline
  histories contain matching tool call IDs and results before changing the CLI.
  Baseline passed all 66 tests. The importer loaded six messages, including a
  linked call and result, from real SDK fixtures for each protocol.
- [x] After dependency resolution, run `uv sync --locked` and
  `uv run --locked python -c 'from langchain.agents import create_agent; from langchain.mcp import MCPAdapter; from langchain_openai import ChatOpenAI; from langfuse.langchain import CallbackHandler'`.
  Expect exit status 0 and working imports in the same locked environment.
  Locked sync and all four imports passed.

## 2. Build the async agent and preserve model behavior

- Create the agent once after tool discovery, using the existing system prompt
  and `context_schema=AgentContext`. Give each invocation the loaded transcript
  and a new `HumanMessage`, along with the per-turn context. Take the answer
  from the final `AIMessage`'s text and retain its full message representation
  for history. Keep terminal activity updates and final-answer rendering.
  [Agent factory](https://reference.langchain.com/python/langchain/agents/factory/create_agent) · [LangChain messages](https://docs.langchain.com/oss/python/langchain/messages)
- In [model.py](../agent_with_tools/model.py), use two explicit `ChatOpenAI`
  configurations over the existing `Settings` endpoint, model, and key. Start
  with `use_responses_api=True` and fall back to `use_responses_api=False`.
  Set `use_previous_response_id=False` and replay full message history. Use
  the OpenAI-compatible transport for both DGX and OpenRouter to keep the
  Responses-first contract. LangChain's OpenRouter-specific guide covers
  Chat Completions and provider-specific reasoning fields, so verify the
  existing standard message and tool-call contract against the actual routes.
  [ChatOpenAI API](https://reference.langchain.com/python/langchain-openai/chat_models/base/ChatOpenAI) · [ChatOpenRouter integration](https://docs.langchain.com/oss/python/integrations/chat/openrouter) · [OpenRouter Responses API](https://openrouter.ai/docs/api/api-reference/responses/create-responses)
- Reuse `responses_unsupported` in async `wrap_model_call` middleware. On a
  matching capability error, retry only that model request with its complete
  state, including any tool results from earlier in the turn. Cache the
  switch for the process and keep the `model_api_fallback` event. Preserve the
  60-second client timeout, one transport retry, optional reasoning effort,
  per-response output allowance, and `parallel_tool_calls=False`. Verify wire
  differences explicitly. `ChatOpenAI` maps `max_tokens` to
  `max_completion_tokens` on Chat Completions. The old adapter sends
  `max_tokens`, so use a route-specific compatibility option if the deployed
  endpoint requires the legacy field. Also check that each Responses endpoint
  honors the system prompt when LangChain sends it as an input message.
  [Custom middleware](https://docs.langchain.com/oss/python/langchain/middleware/custom) · [ChatOpenAI 1.8.8 request handling](https://raw.githubusercontent.com/langchain-ai/langchain/langchain-openai==1.8.8/libs/partners/openai/langchain_openai/chat_models/base.py)
- Count logical model calls outside the compatibility retry, including the
  final answer. Use `ModelCallLimitMiddleware` with `run_limit` and
  `exit_behavior="error"` if its boundary matches the existing loop. Retain
  the CLI's context estimate over the actual prompt, messages, and schemas
  plus the reserved output tokens. Translate output-length termination into
  the existing failure path before any incomplete answer or tool call is
  accepted. Keep overall `TURN_TIMEOUT` independent of request timeouts. Set
  the graph recursion ceiling high enough for the configured model budget
  and middleware steps. [Middleware limits](https://docs.langchain.com/oss/python/langchain/middleware/built-in#model-call-limit) · [LangGraph recursion limit](https://docs.langchain.com/oss/python/langgraph/graph-api#recursion-limit)

- [x] Port `tests.test_model` to the async LangChain agent and run
  `uv run --locked python -m unittest tests.test_model -v`. Expect Responses
  to be preferred, the fallback to be cached, and auth, rate-limit, network,
  model-not-found, and unrelated request errors to surface. Add a late-fallback
  fixture where a Responses request succeeds and a tool runs before a later
  request fails. Expect the Chat Completions retry to receive the prior result
  with the same call ID and the tool to have run exactly once. The protocol
  fixtures passed, including the late-fallback case.
- [x] In `tests.test_model` and `tests.test_diagnostics`, assert that a final
  answer on the last allowed model call succeeds, a further model call is
  blocked, and fallback uses one logical call. Capture each route's request
  to verify the prompt, tool linking, output cap, and reasoning fields. Expect
  context overflow to prevent the request, and both Responses output-limit
  termination and Chat Completions `length` to surface as turn failures. Both
  length fixtures, the final-call boundary, and context diagnostics passed.

## 3. Port the tool interfaces and MCP lifecycle

- In [article tools](../agent_with_tools/articles/tools.py) and
  [CSV tools](../agent_with_tools/structured/tools.py), use LangChain `@tool`
  and `ToolRuntime[AgentContext]`. Preserve the model-facing names,
  descriptions, validators, error payloads, and JSON evidence. Keep article
  document filters and defaults, CSV authorization and citations, and nested
  CSV queries provided either as an object or as a serialized object accepted
  by `Query`. Call `KnowledgeStore.ingest()` directly from startup, including
  `--ingest-only`. Register the CSV tools and instructions only under the
  existing catalog condition. [LangChain tools and runtime context](https://docs.langchain.com/oss/python/langchain/tools)
- In [mcp_connections.py](../agent_with_tools/mcp_connections.py), use the
  currently documented `MCPAdapter` with one configured FastMCP client per
  server under the existing `AsyncExitStack`. Preserve the JSON config,
  command, args, stdio environment behavior, Streamable HTTP, 60-second
  session timeout, startup discovery, allowlists, and unprefixed tool names.
  Detect duplicate exposed names before building the agent. Normalize
  successful structured MCP artifacts into the model-visible result when
  present, since the current connector prefers structured content and the
  LangChain adapter exposes it in `ToolMessage.artifact`. Keep MCP errors
  available to the model as before, decline server elicitation through the
  prebuilt client, and preserve session shutdown.
  [MCP connections](https://docs.langchain.com/oss/python/langchain/mcp/connections) · [MCP tool results](https://docs.langchain.com/oss/python/langchain/mcp/tools) · [FastMCP client transports](https://gofastmcp.com/docs/clients/transports)
- Put the combined local and MCP budget in async `wrap_tool_call` middleware.
  Check and reserve a slot before dispatch so a batch cannot overrun the
  limit. Exhaustion should raise a failed turn. Keep recoverable tool errors
  as tool results and retain call IDs for diagnostics and follow-ups.
  [Custom middleware](https://docs.langchain.com/oss/python/langchain/middleware/custom) · [Tool-limit behaviors](https://docs.langchain.com/oss/python/langchain/middleware/built-in#tool-call-limit)

- [x] Run `uv run --locked python -m unittest tests.test_structured tests.test_tool_logging tests.test_diagnostics -v`.
  Expect the CSV and article tools to return the same evidence, query
  validation, and citations. Verify the schema excludes runtime/context,
  distinguishes `document_ids=null` from `[]`, and keeps startup ingestion
  outside the model's tools. All targeted fixture tests passed.
- [x] Run the migrated `tests.test_local_rag.McpExtensionTests` with stdio
  and loopback Streamable HTTP fixtures. Expect only allowlisted tools,
  structured results visible to the next model call, and closed connections
  after exit and partial startup failures. With one tool slot remaining,
  request a batch spanning local and MCP tools and verify at most one handler
  runs, the turn fails on overflow, and the next turn has a fresh budget.
  Stdio and mixed-batch fixtures passed. A loopback Streamable HTTP fixture
  verified the allowlist, structured payloads, and client closure on normal
  exit and partial startup failure. Live Exa search and fetch also passed.

## 4. Preserve SQLite history and cut over the normal CLI

- Keep `conversations.sqlite3` and its existing location rules. Resolve the
  session ID from `--session-id`, the Qdrant fingerprint, and, for CSVs, the
  current authorization scope before reading any history. Give LangChain the
  scoped messages on each invocation. The CLI owns persistence and appends
  the successful turn in one SQLite transaction. LangGraph checkpointers
  save intermediate steps, which would need additional rollback handling
  to reproduce this CLI's commit-on-success behavior.
  [LangChain short-term memory](https://docs.langchain.com/oss/python/langchain/short-term-memory) · [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- Add a versioned history format in new tables in the same database. Import
  existing `agent_messages` for the selected scope in row order. Convert user
  and assistant items, tool arguments, tool results, and their call IDs into
  LangChain messages. Preserve supported provider metadata where needed for
  replay. Validate the conversion using both legacy fixtures. Make the import
  idempotent and preserve the original rows during migration. `/reset`
  explicitly clears the selected scope's legacy and new history together,
  so a restart cannot reimport a reset conversation. New turns use the new
  format and the old branch can resume only its legacy history.
  [Message serialization](https://reference.langchain.com/python/langchain-core/messages/base/messages_to_dict) · [Message deserialization](https://reference.langchain.com/python/langchain-core/messages/utils/messages_from_dict)
- In [cli.py](../agent_with_tools/cli.py), load history, run the agent under the
  existing timeout and cancellation boundary, and commit only a completed
  turn before displaying success. Keep the commit atomic and resolve its
  outcome before closing on cancellation. Preserve command handling, terminal
  input history, stdout and stderr routing, exit status, and cleanup order.

- [x] Add `tests.test_langchain_history` and run it with
  `tests.test_local_rag.CliIntegrationTests` and `tests.test_terminal` via
  `uv run --locked python -m unittest tests.test_langchain_history tests.test_local_rag.CliIntegrationTests tests.test_terminal -v`.
  Expect legacy and new follow-ups to survive restart, including tool
  references. Import twice without duplicates. Reset one scope and restart
  with an empty transcript. Change the session ID, corpus fingerprint,
  or CSV access scope and verify each new scope receives only its own history.
  The history, CLI restart, and terminal fixtures passed.
- [x] Through `uv run --locked -m agent_with_tools` with temporary state and
  fixture endpoints, force a model error, timeout, and interrupt during a
  turn. Expect the pre-turn transcript to be intact, the correct terminal
  error or exit, and a subsequent run to reopen the state directory. Verify
  `--ingest-only` still prepares data and exits before MCP discovery or a chat
  request. The subprocess fixture verified a model-limit failure, an injected
  model timeout, Ctrl+C during model execution, and reopening with
  `--ingest-only`. Each failed turn preserved the pre-turn history.

## 5. Preserve terminal diagnostics and Langfuse

- Move the existing `Diagnostics` hook logic to LangChain model and tool
  middleware. Use `AIMessage.usage_metadata` for per-response token usage and
  `ToolMessage` content for tool summaries. Keep the activity panel, unique
  chunk display, combined tool count, CSV result counts and timing, fallbacks,
  and per-turn duration. Keep article tool invocation logs in their existing
  functions and CSV/MCP invocation logs in middleware so every execution
  is logged once. Preserve bounded JSONL summaries and redaction.
- In [observability.py](../agent_with_tools/observability.py), pass
  `langfuse.langchain.CallbackHandler` in the invocation config inside the
  existing `rag-turn` observation. Bind it to the configured project, keep
  scoped session IDs, trace IDs, masking, optional enablement, and shutdown
  flushing, and remove the Agents SDK instrumentor. Keep Langfuse as the
  CLI's trace destination by disabling automatic LangSmith tracing in the
  invocation context. The internal span names can change with the integration.
  [Langfuse LangChain integration](https://langfuse.com/integrations/frameworks/langchain) · [LangSmith tracing context](https://reference.langchain.com/python/langsmith/run_helpers/tracing_context)

- [x] Run `uv run --locked python -m unittest tests.test_observability tests.test_diagnostics tests.test_tool_logging -v`.
  Expect one scoped `rag-turn` per question with generation and tool children,
  reported usage, masked credentials and private model ID, and error status
  on failure and cancellation. Cover both APIs, disabled and partial-key
  settings, long history, and no LangSmith export even if its environment flag
  is present. Confirm JSONL omits question/answer text and raw tool payloads.
  The in-memory exporter, live successful and failed traces, and LangSmith
  environment-override test passed.

## 6. Validate parity and remove the old runtime dependencies

- Update the [CSV pilot](../evaluations/structured/pilot.py), which imports
  the current agent and diagnostics directly, to exercise the same LangChain
  path and read evidence from tool messages. Move `openai-agents` out of the
  default dependencies into an optional notebook group so the earlier
  experiments can still run. Remove the Agents-specific OpenInference
  dependency from the CLI environment. Update the [specification](SPEC.md),
  [runbook](STATUS.md), [technology stack](TECH_STACK.md), and the SDK-specific
  runtime contracts in [code standards](CODE_STANDARDS.md).

- [ ] From a clean locked default environment, run `uv sync --locked`,
  `ruff check agent_with_tools tests evaluations`,
  `ruff format --check agent_with_tools tests evaluations`,
  `ty check --python .venv agent_with_tools tests evaluations`, and
  `uv run --locked python -m unittest discover -s tests -v`. Expect all checks
  to pass and `rg -n 'from agents|import agents|instrumentation\.openai_agents' agent_with_tools tests evaluations`
  to find no runtime or test imports. Run the CSV pilot's
  `--keyword-baseline-only` path and compare its rankings to the SDK baseline.
  Locked sync, Ruff lint, all 69 runtime tests, and the runtime import audit
  passed. Changed Python files pass Ruff format. The full format and type
  checks report two pre-existing lexical formatting files and 15 pre-existing
  type diagnostics. Keyword recall was identical on both branches.
- [ ] Run the normal CLI with isolated copies of the same inputs and
  settings on DGX and OpenRouter. Compare an article question and passage
  follow-up in English and Thai, a web search/fetch with `--mcp-config
  mcp.exa.json`, and a CSV query with citations. The sample September 2026
  rental totals should be Canal Market 134, Civic Plaza 125, and Riverside
  Park 110. Run the existing CSV pilot in both implementations where an
  endpoint is available and compare dataset selection, grounded values,
  citations, tool calls, and timing. When using a configured Langfuse project,
  confirm a successful retrieval turn and a failed turn by their trace IDs.
  OpenRouter passed article retrieval in both languages and returned all three
  sample CSV totals with citations. Exa used both allowlisted tools, and Langfuse
  returned the successful trace with usage and the failed trace with error
  status. Both OpenRouter pilots completed all 12 turns. DGX TCP and full CLI
  attempts timed out from this workspace. [Runbook and baseline results](STATUS.md#validation-record)
