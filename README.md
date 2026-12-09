# Agentic RAG

A terminal assistant that answers questions about local articles and CSVs.

## Quick start

From the repository root, use Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --locked
```

If you need a local `.env`, run `cp .env.example .env`. The
[template](.env.example) selects DGX. To use another model provider, see the
[provider setup](docs/STATUS.md#run-the-cli).

```bash
uv run -m agent_with_tools
```

Startup indexes the included articles and imports the sample CSV. Try asking
“How many bikes were rented at each station in September 2026?” Use `/exit`
to quit. The agent inspects CSV columns before querying and can omit filtering
and sorting for simple lookups. See the [CSV query format](docs/SPEC.md#structured-csv-pilot).

## Further reading

- [Runbook](docs/STATUS.md) for configuration, CLI options, and troubleshooting.
- [Specification](docs/SPEC.md) for how the agent works.
- [Development process](docs/PROCESS.md) for contributing and validating changes.
- [All project docs](docs/) and the [repository map](AGENTS.md).

The earlier notebooks build on Ed Donner's Agentic RAG example and still use
the Agents SDK. Install their extra dependencies with `uv sync --extra notebooks`. See [LICENSE](LICENSE).
