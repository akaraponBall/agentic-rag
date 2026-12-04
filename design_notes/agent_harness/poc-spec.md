Status: ready-for-agent

# Agent harness POC on agentic-rag

This spec turns the agent-harness research into a runnable proof of concept
inside this repository. The long-term design lives in the
[Decisions section of research.md](research.md#decisions-2026-12-04) and in
[memory-research.md](memory-research.md). The POC proves four of those ideas
on the self-hosted Qwen endpoint and leaves the SaaS concerns out.

## Problem Statement

The research settled how a pluggable harness should work, but nothing proves
the ideas run on our model and our code. The assistant today has a fixed tool
list wired into the CLI. Every tool runs without confirmation, including any
future tool that writes. A large request must finish inside one turn and its
timeout. Old tool outputs stay in the model input for the whole conversation.
We cannot tell whether the harness design is sound until it works end to end
on the self-hosted Qwen model.

## Solution

The existing terminal assistant becomes a small harness with four new
behaviours:

1. **Plugins.** Article search, CSV tools and a new note tool each come from a
   plugin with a manifest. A plugin owns its startup, its resources, its
   prompt fragment and its shutdown. The CLI no longer knows about articles or
   CSV.
2. **Approval gate.** A tool declared as writing pauses the turn. The user sees
   the tool name and arguments and answers yes or no. The turn then continues.
3. **Background jobs.** The model can hand a large request to a background job.
   An orchestrator plans up to three subtasks, read-only sub-agents run them in
   parallel, and the results are combined. The user keeps chatting and is told
   when the job is done.
4. **Context trimming.** Bulky tool outputs from older turns are shortened in
   the model input, while the stored conversation keeps them in full.

## User Stories

1. As a user, I want the assistant to answer article and CSV questions exactly as before, so that the refactor costs me nothing.
2. As a user, I want the same model instructions as before when the same data is present, so that answer quality does not drift.
3. As a user, I want CSV tools and CSV instructions to disappear when there are no CSV files, so that the model is not offered tools that cannot work.
4. As a user, I want my conversation to keep its history across restarts as before, so that plugins do not reset my session.
5. As a user, I want a new conversation scope when the article index or my CSV access changes, so that I never see results computed from data I can no longer read.
6. As a user, I want `--ingest-only` to prepare every plugin's data and exit, so that I can warm the indexes before chatting.
7. As a user, I want start-up progress messages from each plugin, so that I know what the assistant is preparing.
8. As a user, I want every plugin's resources closed when I quit, so that no index or worker is left running.
9. As a user, I want to ask the assistant to save a note, so that I can keep findings from a conversation.
10. As a user, I want to see the tool name and arguments before any write happens, so that I know exactly what will change.
11. As a user, I want to answer `y` or `n` to a pending write, so that nothing is written without my consent.
12. As a user, I want a rejected write to leave the notes file untouched, so that "no" really means no.
13. As a user, I want the model to learn that I rejected the write, so that it can answer without pretending the note was saved.
14. As a user, I want an approved note appended to my notes file in my state directory, so that notes stay with my other local state.
15. As a user, I want the turn to continue after I answer, so that I get a final reply in the same conversation.
16. As a user, I want time spent deciding on an approval excluded from the turn timeout, so that a slow answer does not fail the turn.
17. As a user, I want a failed or cancelled turn to restore my conversation to its state before the turn, including turns that paused for approval, so that a half-finished turn never pollutes history.
18. As a user, I want the stored conversation to contain each item once after an approval resume, so that the next turn does not replay duplicates.
19. As a user, I want the assistant to start a background job for a large multi-part request, so that it can finish work that does not fit one turn.
20. As a user, I want to keep asking questions while a job runs, so that a long job does not block me.
21. As a user, I want a `✓ job <id> done` line when a job finishes, printed without breaking the line I am typing, so that I know when to look.
22. As a user, I want `/job <id>` to show the job's combined result, so that I can read it when I am ready.
23. As a user, I want `/jobs` to list jobs with their state, so that I can see what ran.
24. As a user, I want a second job request to be refused while a job is running, so that the local GPU is not overloaded.
25. As a user, I want a job to stop after its time limit, so that a stuck job does not run forever.
26. As a user, I want sub-agents never to call writing tools, so that background work cannot change anything without me.
27. As a user, I want a job's subtasks to run in parallel, so that the job finishes sooner.
28. As a user, I want job results kept out of my conversation history unless I ask, so that my chat context stays small.
29. As a user, I want long conversations with many tool calls to keep working, so that old tool output does not crowd out the model's context.
30. As a user, I want recent tool output kept in full, so that the model still sees the evidence for the current question.
31. As an operator, I want job and sub-agent runs in the same Langfuse session as the conversation, so that I can trace a job back to the turn that started it.
32. As an operator, I want job activity kept out of the live console activity view, so that it does not interleave with the turn I am watching.
33. As a plugin author, I want to add a plugin by adding a folder with a manifest and an entry point, so that I do not edit the CLI.
34. As a plugin author, I want my plugin to receive settings, the logger, the shared model client, a progress helper and the state directory, so that I can set up resources without globals.
35. As a plugin author, I want to disable my plugin at start-up by yielding nothing, so that it can turn itself off when its data is missing.
36. As a plugin author, I want to mark a tool as writing in the manifest, so that the harness gates it with approval without code in my tool.
37. As a plugin author, I want to contribute a prompt fragment and a session scope, so that my plugin's instructions and data version reach the agent.
38. As a plugin author, I want my resource reachable from tools under my plugin's name on the run context, so that tools written for the old context keep working.
39. As a developer, I want one test seam, the real CLI process against a fake model server, so that tests prove wiring and not internals.
40. As a developer, I want the live Qwen runs and the known gaps written down, so that the next step after the POC starts from facts.

## Implementation Decisions

**Scope and base**

- Built on the existing `agent_with_tools` package, on the integration branch `poc/agent-harness` cut from `research`.
- Keep OpenAI Agents SDK 0.24.0. It already has tool approval, run-state resume, `call_model_input_filter` and `ToolOutputTrimmer`.
- Single user, CLI only, SQLite and in-memory state.

**Plugin seam**

- New harness package inside `agent_with_tools` holds the plugin loader, approval handling and jobs.
- Each plugin is a folder holding a TOML manifest. The manifest gives the plugin `name`, `kind = "tool"`, an `entry` of the form `module:attribute`, and per-tool flags such as `writes = true`. Unlisted tools default to `writes = false`.
- Three plugins: `articles` (`search_articles`, `read_article_chunk`), `csv` (`search_csv`, `inspect_csv`, `query_csv`) and `notes` (`save_note`).
- Tool functions stay in their current modules. Tests and the activity labels in `Diagnostics` refer to tool objects by identity and must keep working.
- `entry` names an async context manager called with an `app` object and yielding either `None` (plugin disabled) or a loaded record:

  ```python
  # Shape decided in design review; not final code.
  @dataclass
  class Loaded:
      resource: Any                 # set on the run context under the plugin name
      tools: list[Tool]
      instructions: str = ""        # appended to the base instructions
      scope: Callable[[], Awaitable[str]] | None = None  # session-key part
  ```

- `app` carries `settings`, `logger`, `client` (the shared `AsyncOpenAI` client), `busy` (the terminal progress context manager) and `state_dir`. The CLI creates the model client before plugin setup.
- Article ingestion, CSV preparation, the CSV enrichment worker and closing the knowledge store move into their plugins. The CLI enters every plugin through one `AsyncExitStack`, so plugins close in reverse order.
- The loader loads every plugin it finds. No per-plugin enable switch.
- `AgentContext` becomes a `SimpleNamespace` subclass. Each plugin's resource is an attribute named after the plugin, so `ctx.context.articles` and `ctx.context.csv` keep working, and `AgentContext(articles=store)` still constructs.
- Identity and the state directory stay in the core CLI. `local_principal()` and the principal-scoped state directory decide where logs, the conversation database and plugin state live. Existing paths must not move.
- Session key: before each turn the CLI awaits every plugin `scope()` and joins the parts with the session id. When the key changes, it opens a new SQLite session. This replaces the article fingerprint and the CSV-scope logic in the turn loop.
- Instructions: the base `INSTRUCTIONS` text stays byte-for-byte. The `csv` plugin contributes `CSV_INSTRUCTIONS`. The `notes` plugin contributes one line. With CSV data present the prompt equals today's prompt plus the notes line.
- `--ingest-only` runs every plugin setup, then exits before building the agent.
- MCP servers stay as they are, outside the plugin system.

**Approval gate**

- The loader sets `needs_approval=True` on every tool the manifest marks `writes = true`.
- When a turn result carries interruptions, the CLI prints each pending tool name and its arguments and asks `y/n` through `terminal.ask`, so piped stdin works in tests. It calls `approve` or `reject` on the run state, then resumes with the same session.
- `Observability.run_turn` accepts either a question string or a run state. The Langfuse observation keeps the original question text as its input.
- An interrupted result has no final output. Do not log it as an answer.
- Waiting for the user's decision is outside the turn timeout. Model work before and after the pause is inside it.
- History rollback on failure or cancel covers the whole turn, from before the first model call to after the last resume.
- Run state lives in memory only. A restart while an approval is pending drops it.
- `save_note(text)` appends to `notes.md` in the state directory.

**Background jobs**

- Jobs are core harness code, not a plugin. The CLI registers a `start_background_job(goal)` tool on the main agent, and the model decides when a request is large enough.
- Flow: an orchestrator agent returns a structured plan of one to three subtasks. One read-only sub-agent per subtask runs concurrently via `asyncio.gather`. A final synthesis step combines the sub-agent outputs into one result.
- Sub-agents receive only plugin tools with `writes = false`. They have no session and no nested jobs.
- One job at a time. A second `start_background_job` call while one runs returns `busy: job <id> running` to the model.
- Each job has its own timeout, default 10 minutes (placeholder). The turn timeout does not apply.
- A job runs as an asyncio task in the CLI process. On completion the CLI prints `✓ job <id> done` using prompt_toolkit's `patch_stdout`, so the line does not break the prompt.
- `/job <id>` prints the job result or its state. `/jobs` lists jobs. Job results are not written to the conversation session.
- Job runs use the observability wrapper with the conversation's session id as the trace group. `Diagnostics` hooks are not attached, so job activity stays out of the console. The log file records job start, finish and failure.
- On Windows the piped-stdin fallback in `terminal_input` blocks the event loop on `readline`. Move that blocking read to a thread so background jobs make progress while the CLI waits for piped input.

**Context trimming**

- `Observability.run_turn` always adds `call_model_input_filter=ToolOutputTrimmer(recent_turns=2)` to the run config it already builds. The trimmer changes only the model input. The SQLite session keeps full items.
- A trigger based on token usage (clear at 70% down to 40%, per the Decisions) is deferred until after the POC.

**Live model settings**

- Qwen spends many tokens on reasoning. Every agent in the POC, including the orchestrator and sub-agents, uses an output budget of at least 3000 tokens. A budget of 400 returned empty content in testing.

## Testing Decisions

- **One seam.** Run the real CLI as a subprocess against a fake OpenAI-compatible model server on loopback, with `LLM_SERVER` pointed at it and input fed through stdin. This is the existing pattern in `CliIntegrationTests` with `ModelHandler` in the local RAG tests. Do not unit-test the loader, the `Loaded` record or run-state internals directly.
- **Good tests check external behaviour only.** Check what the model server received (tool lists, instructions, tool outputs in later requests), what the CLI printed, and files on disk such as the notes file and the SQLite conversation rows.
- **Fake model server.** It records every request body and keeps a running count of requests in flight. It chooses each response from the request content, such as the presence of `response_format`, the system prompt, or the last message. It must not choose by arrival order, because sub-agent requests arrive concurrently in an order the test cannot control. It must answer structured-output requests with valid JSON. Put it in a shared test helper so later tickets extend it.
- **Tests per concept**, in a new harness test module:
  - Plugins: with CSV files, the first model request lists all five read tools plus `save_note` and includes the CSV instructions. Without CSV files, no CSV tools and no CSV instructions. `--ingest-only` exits without calling the model.
  - Approval: the model calls `save_note`. Answering `n` leaves the notes file absent or unchanged, and the next model request contains the rejection. Answering `y` appends the text. After a resume, the conversation table holds no duplicate items.
  - Jobs: the model calls `start_background_job` and the server returns a three-subtask plan. The server observes three sub-agent requests in flight at once. No sub-agent request offers `save_note`. Stdout contains `✓ job <id> done`. `/job <id>` prints the synthesis. A second start while running gets the busy reply. Keep stdin open with `Popen`, as the restart part of the existing CLI test does. `subprocess.run(input=...)` reaches end of input and ends the CLI before the job finishes.
  - Trimming: after several turns with long tool outputs, the latest request carries a shortened preview for outputs older than two user turns and the full text for recent ones.
- **Environment.** Temporary state directories only. No real network. On Windows run with `PYTHONUTF8=1`.
- **Baseline on Windows, measured before any change** (`PYTHONUTF8=1`, 67 tests): five tests already fail for Windows reasons: Qdrant file locks on temp cleanup, `select` on a pipe, and a CRLF expectation. `ruff check` is clean. `ruff format --check` already reports two files. `ty` already reports 29 diagnostics, all in tests. Each ticket must not add failures or diagnostics beyond this baseline. New code must be Ruff-clean and ty-clean.
- **Commands**: `uv run python -m unittest discover -s tests`, `uvx ruff check agent_with_tools tests`, `uvx ruff format --check agent_with_tools tests`, `uvx ty check --python .venv agent_with_tools tests`.

## Out of Scope

- Multi-tenancy, IdP and per-department ACL, PDPA crypto-shredding and erasure, label routing and cloud fallback, PII handling.
- Postgres job queue, persistent run state, job restart after a crash, admin UI, metering, channels other than the CLI.
- Long-term memory store, a "remember this" feature, and a token-usage trigger for trimming.
- MCP-over-HTTP plugins, plugin evals, `harness plugin test`, entry-point packaging, and turning sub-agents into `kind: agent` plugins.
- Moving `Diagnostics` activity labels into manifests.
- Updating the project docs (SPEC, STATUS, ROADMAP). POC results go in the POC notes only.
- GitHub issues, labels and pushing. Nothing is published.

## Further Notes

- Known gaps to record in the POC notes: jobs are core rather than plugins; identity and the state directory stay in core; approval state does not survive a restart; trimming is turn-based rather than token-based; concurrent Qdrant embedded reads under three sub-agents are not yet verified.
- Live verification on Qwen writes `poc.md` next to this spec. It records one run per concept with the observed outcome.

## Tickets

Each ticket is resolved by merging into `poc/agent-harness` and ticking its box here.

- [ ] **T1: Plugin seam.** Loader, manifests, `Loaded`/`app`, the `SimpleNamespace` `AgentContext`, the `articles` and `csv` plugins owning their startup and shutdown, plugin scopes as the session key, `--ingest-only`, and the `writes` flag applied as `needs_approval`. Also the shared fake model server and the plugin test. Update the two existing tests that patch `cli.ingest_articles`. Blocked by: none.
- [ ] **T2: Run state and trimming in `run_turn`.** Accept a question string or a run state. Add the trimmer to the run config. Add the trimming test. Blocked by: T1, which owns the shared fake server.
- [ ] **T3: Approval gate and `notes` plugin.** The `notes` plugin, the interruption loop in the CLI, the timeout and rollback rules, no duplicate session items, and the approval test. Blocked by: T1, T2.
- [ ] **T4: Background jobs.** The jobs module, `start_background_job`, `/job` and `/jobs`, `patch_stdout` notification, the Windows stdin thread fallback, and the job test. Blocked by: T3, because both edit the CLI turn loop.
- [ ] **T5: Live run and POC notes.** Four scenarios against the Qwen endpoint and `poc.md` with outcomes and gaps. Blocked by: T4.
