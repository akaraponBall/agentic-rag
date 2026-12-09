# Agent harness POC: results

This note records what the proof of concept in [poc-spec.md](poc-spec.md)
showed, both in automated tests and in live runs against the self-hosted
`qwen3.6-35B` endpoint on 2026-12-08. It ends with the gaps to close before
any of this becomes product code.

## Verdict

| Concept | Automated tests | Live on Qwen |
| --- | --- | --- |
| Plugin seam | Pass | Works |
| Approval gate | Pass | Works; after the fix the model reports a rejection correctly (run 5) |
| Background job (orchestrator + parallel sub-agents) | Pass | Works end to end with the default budget and with CSV subtasks (run 5) |
| Context trimming | Pass | Not observable from the console; covered by the test only |

All four ideas run on our code and our model. Runs 1–3 found three problems:
Qwen's output budget for jobs, CSV sub-agents that found nothing, and a
rejection the model reported as a success. All three are fixed, and run 5
shows each fix live. See [Findings](#findings).

## What was built

Branch `poc/agent-harness`, built on top of `agent_with_tools`:

- **Plugins.** Each plugin is a folder holding a `plugin.toml` manifest and a
  `plugin(app)` async context manager. The `articles` and `csv` plugins own
  their own ingestion, preparation, background worker and shutdown. The new
  `notes` plugin holds `save_note`. The CLI imports nothing from `articles/`
  or `structured/`. A manifest can name a `state_dir` hook that runs before
  logging starts; the CSV plugin uses it to keep its principal-scoped state
  path. A per-tool `logs_calls = true` flag marks tools that log their own
  calls, so `Diagnostics` does not log them twice.
- **Approval.** When a manifest marks a tool `writes = true`, the tool pauses
  the turn. The CLI prints the tool and its arguments, asks `y/n`, and
  resumes the same run state in the same session.
- **Jobs.** The main agent's `start_background_job` tool works in four steps:
  1. A planner returns up to three subtasks as structured output.
  2. Read-only sub-agents run those subtasks concurrently.
  3. A synthesis step combines their findings.
  4. The CLI prints `✓ job <id> done`; the user reads the result with
     `/job <id>` and lists jobs with `/jobs`.
- **Trimming.** Every turn uses `ToolOutputTrimmer(recent_turns=2)`. It
  shortens only what the model sees; the conversation is still stored in
  full.

## Restructure (2026-12-09)

The code was reorganized so a reader can find each piece from the folder name.
Each capability now lives in one place. Terms are fixed in
[GLOSSARY.md](../../GLOSSARY.md), and [ADR 0001](../../docs/adr/0001-first-party-plugins-in-process.md)
records why plugins load in process.

```
agent_with_tools/
  cli.py, terminal.py   the terminal channel: input, local commands, y/n prompt
  harness/              the core: turn loop, approvals, diagnostics, jobs,
                        plugin loader, config, model, logging, tracing, MCP
  plugins/articles/     article ingestion, search tools and their prompts
  plugins/csv/          CSV catalog, query tools and their prompts
  plugins/notes/        save_note
```

- `agent_with_tools/articles/` became `plugins/articles/`, and
  `agent_with_tools/structured/` became `plugins/csv/`. The on-disk state path
  `state/structured/<principal>` did not change.
- Each plugin's instructions and tool descriptions moved into its own
  `prompts.py`. A dump of all 22 prompt constants was byte-identical before
  and after the move.
- `cli.py` went from 653 to about 300 lines. The turn loop and approvals moved
  to `harness/turn.py`, and `Diagnostics` moved to `harness/diagnostics.py`.
  The harness imports nothing from the terminal or from any plugin. The
  channel passes in its activity view and a `confirm` callback.
- Progress lines come from a per-tool `activity` in the manifest. MCP servers
  supply theirs through an `activity` map in their JSON config. A per-tool
  `logs_results = true` flag lets the CSV tools log their own results, so
  `Diagnostics` names no plugin tool.

Proof that a new plugin needs only its own folder: a throwaway `echo` plugin
(`plugin.toml` + `__init__.py`) was added to `plugins/` and the real CLI ran
against the fake model. `git status` showed only the two new files. The model
was offered `echo` and received the plugin's instructions. The tool's result
reached the model, and the manifest's activity line was printed. The folder
was then deleted.

Every commit in the restructure was checked the same way. On Windows the full
suite ran 80 tests, and the same 7 failed as before the restructure, with the
same errors. ty reported the same 30 diagnostics. One of those 7 tests,
`test_direct_tools_agent_history_diagnostics_and_restart`, is flaky: it fails
with either a `None` concatenation or `WinError 10038`, both on the commit
before the restructure and after it.

## Automated tests

`tests/test_harness.py` has 12 tests. Each one starts the real CLI as a
subprocess and points it at a fake model server that speaks the OpenAI API.
Each test was shown to fail when the behaviour it checks was deliberately
broken.

On Windows with `PYTHONUTF8=1`, the full suite runs 80 tests. Five fail, and
all five failed before this work too: Qdrant file locks, `select` on a pipe,
and a CRLF expectation. Ruff and ty report nothing new: `ruff format` still
flags the same two untouched files, and ty reports the same 29 diagnostics in
untouched tests.

The tests confirmed one SDK behaviour worth knowing: with
`openai-agents` 0.24.0, resuming a run state with a SQLite session stores
each item once.

## Live runs

Setup for both runs:

- Real CLI with stdin piped in.
- A temporary state directory.
- Only the `sample_*.csv` files, so the training-system accounts CSV, which
  holds passwords, was never indexed or sent to the model.
- 17 articles. Ingestion at start-up took 45–49 s.

**Run 1, `OUTPUT_TOKENS_PER_TURN=3000`**

| Step | Result | Time |
| --- | --- | --- |
| Article question | Cited answer drawn from three articles | 25 s |
| CSV question | Correct: 12 rows, 3 typed columns | 9 s |
| `save_note`, answered `n` | Notes file not written. **The model then replied "Note saved."** | 8 s |
| `save_note`, answered `y` | Text appended to `notes.md` | 5 s |
| Background job | Started in 5 s. The planner and the article sub-agent ran. The job failed after 75 s with `ModelBehaviorError: ... reason='max_output_tokens'` from the Responses API | — |

**Run 2, job only, `OUTPUT_TOKENS_PER_TURN=8000`**

- The main turn started the job in 5 s and the chat stayed usable.
- The job finished in 70 s.
- `/jobs` and `/job 1` showed the synthesis.
- The article subtask found and summarised three agent articles.
- Both CSV subtasks failed:
  - Bike rentals reported "no results".
  - Library loans ran out of turns.
- The synthesis said honestly that both CSV sources were unavailable.

Runs 1 and 2 used commit `b37d1f3`, before the code-review fixes.

**Run 3, job only, `OUTPUT_TOKENS_PER_TURN=8000`, commit `278e438`**

This run re-checks jobs after the review fixes, which added a per-run
tool-call cap and a sub-agent tool filter driven by the manifest. The job
finished in 105 s with three subtasks. The JSONL log held only the job id
and the subtask count, not the goal text. The article subtask succeeded
again. Both CSV subtasks failed again:

- Bike rentals hit `MaxTurnsExceeded` (8 turns).
- Library loans found "no matching datasets".

This confirms finding 3. The planner also tied the CSV subtasks to
"agents", which was not in the request.

**Run 4, job only, `OUTPUT_TOKENS_PER_TURN=2000`, `--verbose`, diagnosis**

Job tool calls now reach the `--verbose` console; the JSONL log keeps only
their names. The run showed why CSV sub-agents found nothing:

```
[job 1 · job worker] search_csv({"keywords": "bike rentals", "filename": "None"})
[job 1 · search_csv returned] {"datasets": []}
```

The sub-agent wrote null as the string `"None"`. `Catalog.search` treated it
as a filename filter, and no path contains "none". (The driver script left
before the job finished, so this run proved nothing about the budget.)

**Run 5, full run, `OUTPUT_TOKENS_PER_TURN=2000`, `--verbose`, after all fixes**

With 2000 configured, the chat runs at its 3000 floor and jobs at their 8000
floor. Startup took 51 s.

| Step | Result |
| --- | --- |
| Article question | Cited answer |
| CSV question | Correct: 12 rows, 3 typed columns. The main agent passed `"filename": ""`, which already matched every path |
| `save_note`, answered `n` | Notes file not written. The model replied "The note was not saved because the action was declined." |
| `save_note`, answered `y` | Text appended to `notes.md` |
| Background job | `✓ job 1 done` 197 s after start. Both CSV subtasks found, inspected and queried their datasets; one sub-agent again sent `"filename": "None"` and now got both datasets. `/job 1` gave one paragraph per source with figures and article citations |

One live run per fix is a single observation of a nondeterministic model, not
proof that the model always behaves this way.

## Findings

1. **Qwen needs more than 3000 output tokens for job agents.** Synthesis over
   three sets of findings, plus Qwen's reasoning, exceeded 3000 tokens. 8000
   was enough. A minimum of 3000 is not enough for this model.
   **Fixed:** job agents now have their own 8000-token floor
   (`JOB_MIN_OUTPUT_TOKENS`); the chat keeps 3000. Capping reasoning effort
   for job agents instead was not measured.
2. **The rejection text from SDK 0.24.0 does not stop Qwen from claiming
   success.** The write was blocked, which is the safety property. But the
   user was told the note was saved. **Fixed:** the CLI passes
   `REJECTED_TOOL_MESSAGE`, which says the tool did not run and nothing
   changed. Run 5 reported the rejection correctly.
3. **CSV sub-agents fail where the main agent succeeds.** The same question
   about bike rentals worked in the main chat. It is not yet known whether
   sub-agents call `search_csv` with poor keywords, lack instructions that
   only the main agent's flow provides, or both. CSV tool calls inside jobs
   are not logged, because those log lines come from `Diagnostics`, which is
   not attached to jobs. **Fixed:** jobs now log tool calls (run 4), which
   showed the cause: the string `"None"` as `filename`. `search_csv` now reads
   `"None"`, `"null"` and an empty string as no filter.
4. **The endpoint serves the Responses API.** The model caller uses
   `/responses` and falls back to Chat Completions only when the endpoint
   reports that `/responses` is unsupported. A run that stops at its token
   limit raises `ModelBehaviorError` and does not return partial text.

## Gaps against the full design

These were accepted for the POC. Each one must be closed, or explicitly
re-decided, before this becomes product code.

- **Plugins:**
  - Identity (`local_principal`) is core. The CSV plugin keeps all local
    state under the principal's folder when CSV files exist, through its
    `state_dir` hook, so existing paths do not move. All state moving with
    one plugin is still odd and should be re-decided for product code.
  - `Diagnostics` no longer names plugin tools (fixed 2026-12-09). Other
    parts of the harness still name a data source:
    - `Settings` holds the articles folder and the CSV options.
    - Logging shows the `csv_startup` event on the console.
    - Observability turns off cloud tracing when CSV data is present.
    - The base `INSTRUCTIONS` mention the article and Exa tools. Their text
      must stay byte-identical, so it was not moved.
  - Every plugin found is loaded; there is no switch to turn one off.
  - MCP servers are not plugins.
  - There are no plugin evals.
- **Approval:**
  - Pending approvals live in memory and are lost on restart.
  - The `y/n` decision is not logged.
  - An approved turn shows up as two Langfuse traces.
  - Two pauses in one turn are untested.
  - The interactive (prompt_toolkit) approval path is untested.
- **Jobs:**
  - Jobs are core code, not `kind: agent` plugins.
  - One job runs at a time, inside the CLI process.
  - Nothing persists, so jobs do not survive a restart.
  - The 600 s timeout is fixed.
  - Job traces are separate from the turn that started the job.
  - With piped stdin, Ctrl+C cannot cancel a pending read.
  - The `✓ job` line printed through `patch_stdout` in a real terminal is
    untested. The tests only reach the piped-output branch.
  - The chat has a 3000-token output floor and jobs have 8000. However, the
    context-window estimate and the timeout error text still use the
    configured `OUTPUT_TOKENS_PER_TURN`. Config validation also accepts a
    context window between 2001 and 3000 tokens, which is smaller than the
    floor.
  - Concurrent embedded Qdrant reads were exercised in run 2 without error
    but not stress-tested.
- **Trimming:** It is turn-based (`recent_turns=2`), not the token-usage
  trigger in the Decisions (clear at 70% down to 40%). Its effect on answer
  quality was not measured on an eval.
- **Out of scope throughout:** tenants, ACL, label routing, PDPA erasure,
  long-term memory and channels.
