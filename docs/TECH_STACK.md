# Technology stack

[`pyproject.toml`](../pyproject.toml) declares supported versions and direct
dependencies. [`uv.lock`](../uv.lock) records the exact environment, including
transitive dependencies. Versions below refer to that lockfile.

## Application runtime

| Area | Technology | Role in the application |
| --- | --- | --- |
| Runtime and packaging | Python 3.12+, uv | The CLI runs in Python. `uv sync --locked` reproduces the project environment. |
| Agent orchestration | OpenAI Agents SDK 0.24.0 | Runs the bounded tool loop, exposes direct `@function_tool` functions and lifecycle hooks, and provides `SQLiteSession`. |
| Model transport | OpenAI Python SDK 3.42.0 | Uses `AsyncOpenAI` for chat and embeddings. The chat adapter prefers Responses and falls back to Chat Completions for unsupported endpoints. |
| Chat and embeddings | DGX or OpenRouter | Local model defaults are `gemma4` for chat and `embeddinggemma` for embeddings. Local chat and embeddings can use separate OpenAI-compatible endpoints. OpenRouter uses configured model IDs and supplies both endpoints. |
| Article index | Qdrant client 1.20.0 in embedded persistent mode | Stores dense and sparse vectors with source metadata, queries both branches, and runs reciprocal rank fusion. The CLI owns the embedded database and its lock. |
| Lexical retrieval | FastEmbed 0.9.1 and PyThaiNLP 5.4.0 | FastEmbed supplies English BM25 resources and the legacy encoder. The bilingual adapter uses PyThaiNLP for Thai segmentation and Qdrant for inverse document frequency. |
| Structured data and history | SQLite via Python `sqlite3` and SDK `SQLiteSession` | The app maintains separate databases for versioned CSV tables and conversation history. |
| External tools | MCP Python SDK 2.3.0 and Agents SDK adapters | Connect optional allowlisted stdio or Streamable HTTP tools. The supplied Exa configuration enables web search and page fetching. |
| Terminal and configuration | Rich 15.0.0, prompt_toolkit 3.0.52, python-dotenv 1.2.2 | Render Markdown and activity, collect async user input, and load `.env` while preserving exported values. |
| Concurrency and local logs | Python `asyncio`, `logging`, `json`, and `zoneinfo` | Coordinate model requests and cancellation, move some BM25 work to a worker thread, and write JSONL with Asia/Bangkok timestamps. |
| Optional tracing | Langfuse 5.1.0, OpenInference Agents instrumentation 2.7.0, OpenTelemetry SDK 1.45.2 | Capture SDK activity with an isolated tracer provider and export turn observations to Cloud or a self-hosted endpoint. |

Chat deployments need OpenAI-compatible model APIs and tool calling. The
configured embedding model is shared by document and query embeddings. See
the [runbook](STATUS.md#run-the-cli) for provider selection.

## Experiments and tests

| Technology | Locked version | Role |
| --- | --- | --- |
| ChromaDB | 1.5.7 | Vector store for earlier notebooks. |
| ipykernel and nbformat | 7.2.0 and 5.10.4 | Run kernels and support notebook documents. |
| Plotly | 6.7.0 | Notebook visualizations. |
| Requests | 2.33.1 | HTTP-based experiments. |
| scikit-learn | 1.8.0 | Numerical and similarity experiments. |
| Python unittest, HTTP server, subprocess, temporary-file utilities, and HTTPX | Standard library and locked dependency | Exercise embedded retrieval and the CLI with temporary state and deterministic local model fixtures. |
