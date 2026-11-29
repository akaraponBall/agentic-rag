# Development process

## Planning

When asked to plan a change, write a named plan at `docs/PLAN_<name>.md`.
For example, use `docs/PLAN_search_csv_semantic_search.md` for a plan to add
semantic search to `search_csv`. Limit edits to the plan file, then pause
until asked to implement it.

1. Use the [repository map](../AGENTS.md#repository-map) to find the code,
   tests, and docs that own the behavior. Consult the
   [specification](SPEC.md) for affected runtime contracts. Identify normal
   entry points, callers, and failure paths.
2. Split the work into ordered phases, each building on the last. Use five
   or six phases for substantial changes and fewer for smaller changes.
3. Write each success criterion as an unchecked Markdown checkbox. For each
   criterion, specify what the implementing agent can run or inspect and
   what result to expect. Use concrete test names, commands and expected
   output, or API requests and expected responses where appropriate.

## Implementing

When asked to implement a plan, use the same named plan file. Complete every
phase in order and continue to the next phase as soon as its prerequisites
are verified. Repeat these steps for each phase.

1. Build the change and its tests. Follow the [code standards](CODE_STANDARDS.md)
   and use temporary state for local experiments.
2. Verify every criterion and fix failures. Follow the
   [validation requirements](#validate-changes). If a check is blocked,
   leave its box unchecked, record the reason, and hold dependent work
   until the check can be completed.
3. Record the actual result beside each criterion and check off the ones
   that pass. Keep phase-by-phase verification evidence in the plan.
4. Update the project docs to reflect the verified work.

   - Update [`SPEC.md`](SPEC.md) when architecture, tool behavior, data flow,
     or a runtime contract changes.
   - Keep [`STATUS.md`](STATUS.md) current with what is available, how to run
     it, and what has been verified.
   - Update the [README](../README.md) when behavior or configuration
     changes and [`.env.example`](../.env.example) when environment settings change.

### Worked phase example

A phase called **Preserve CSV parsing of identifiers and multiline fields**
could start with this criterion. Run the command from the repository root.

- [ ] Verify that UTF-16 input with a quoted multiline field preserves record
  positions and identifiers with leading zeros. Run
  `uv run --locked python -m unittest tests.test_structured.ParsingTests.test_records_and_types -v`.
  Expect one test to pass and the command to exit with status 0.

Once the check passes, mark that same criterion complete and append the
observed result, for example, “Ran 1 test, OK, exit status 0.”

## Roadmap tracking

Use a checkbox for each item in [`ROADMAP.md`](ROADMAP.md). When planning a
roadmap item, link to it from the plan. During implementation, link the
roadmap item back to the named plan. Check off the item when its full scope is
implemented and verified. For partial delivery, leave it unchecked and note
what shipped and what remains.

## Verification rules

Never lower a threshold, disable a rule, or exclude a file to get a passing
run. If a rule or success criterion appears wrong, pause the affected phase
and ask before changing it.

## Validate changes

Set up the repository environment with `uv sync --locked`. After changing
Python, run Ruff lint, Ruff format checks, and ty using the repository's
configured scope and environment. If there is no configured scope, check the
affected first-party packages and changed tests. For example, for a runtime
change with edits under `tests/`, run the installed development tools from
the repository root.

```bash
ruff check agent_with_tools tests
ruff format --check agent_with_tools tests
ty check --python .venv agent_with_tools tests
```

Include `evaluations/` in the scope when modifying its Python code. Fix
diagnostics introduced by the changes and rerun the checks. Keep rules, types,
and diagnostics intact.

Run the relevant runtime tests as well. For a focused change, select the
corresponding test module. For changes spanning the agent loop, retrieval, or
lifecycle, run the full suite.

```bash
uv run python -m unittest discover -s tests -v
```

Loopback tests need permission to bind a local socket. First-use BM25 resources
may need a download. Tests use deterministic model fixtures and an in-memory
trace exporter. Use the [evaluation and verification commands](STATUS.md#validation-record)
when assessing model answer quality or live Langfuse delivery.

For documentation-only changes, check relative links, heading anchors, and
`git diff --check`. Python checks are required when Python code changes.

Report the checks that passed and explain any checks that could not run or
existing diagnostics that remain.
