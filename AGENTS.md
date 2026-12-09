# Working in Agentic RAG

Agentic RAG is a terminal knowledge assistant. The OpenAI Agents SDK drives
a DGX or OpenRouter chat model. Embedded Qdrant combines dense and English–Thai
BM25 search over articles. Separate SQLite databases handle CSV queries and
conversation history. Exa MCP adds optional web search, and Langfuse traces
CLI turns when configured. Start with the [README](README.md) to run the app.

## Repository map

| Path | What to look for |
| --- | --- |
| [`agent_with_tools/`](agent_with_tools/) | Shared application code and [model instructions](agent_with_tools/harness/prompts.py). Start at [`cli.py`](agent_with_tools/cli.py) for the agent loop, [`articles/`](agent_with_tools/plugins/articles/) for article ingestion and retrieval, or [`structured/`](agent_with_tools/plugins/csv/) for CSV handling. |
| [`articles/`](articles/) | Source documents indexed for article search. |
| [`structured_data/`](structured_data/) | CSV inputs imported at startup by default. |
| [`tests/`](tests/) | Automated tests for application behavior and integrations. |
| [`evaluations/`](evaluations/) | Benchmark runners, fixtures, and recorded results for lexical retrieval and CSV discovery. |
| [`notebooks/`](notebooks/) | Earlier RAG experiments. |
| [`docs/`](docs/) | Project documentation. Use the links below to find the relevant detail. |
| [`design_notes/`](design_notes/) | In-depth design notes for teammates. Use a subdirectory per module or component to keep implementation walkthroughs, design rationale, diagrams, and production proposals together. |
| `.rag/` | Default local state for indexes, databases, logs, and caches. |

## Where to read next

- [Specification](docs/SPEC.md) for architecture, runtime behavior, and the full source map.
- [Technology stack](docs/TECH_STACK.md) for dependencies and deployment choices.
- [Code standards](docs/CODE_STANDARDS.md) for implementation rules and runtime contracts.
- [Development process](docs/PROCESS.md) for planning changes and required checks.
- [Status and runbook](docs/STATUS.md) for setup, configuration, and recorded validation.
- [Roadmap](docs/ROADMAP.md) for planned work and candidate improvements.

Use `uv` and temporary state for tests. After Python changes, run Ruff lint,
Ruff format checks, ty, and relevant runtime tests as described in the
[development process](docs/PROCESS.md#validate-changes).
