# System architecture

The terminal app gathers evidence from indexed articles, optional CSV datasets,
and optional web tools. The configured DGX or OpenRouter model decides which
tools to call and writes the answer.

## Components

```mermaid
flowchart LR
    user["Terminal user"] <--> cli["CLI and Agents SDK"]
    cli <--> llm["DGX or OpenRouter LLM"]
    cli <--> history["SQLite conversation history"]
    cli --> tools["Article search and chunk reads"]
    articles["UTF-8 articles"] --> ingest["Application-controlled ingestion"]
    ingest --> qdrant["Embedded Qdrant"]
    tools --> qdrant
    ingest --> embeddings["Configured embedding endpoint"]
    tools --> embeddings
    cli --> exa["Optional Exa MCP web search and fetch"]
    files["CSV files in structured_data/"] --> catalog["Embedded SQLite CSV catalog"]
    cli --> csv["CSV search, inspection and query tools"]
    csv --> catalog
    cli --> traces["Langfuse when configured"]
```

## Startup

The CLI loads settings, opens embedded Qdrant, and checks the corpus and index
fingerprint. An unchanged index is reused. A changed index is built in a separate
collection and verified before `index.json` is atomically replaced. A failed
build leaves the published snapshot usable.

Startup imports new or changed CSVs from `structured_data/` beside the article
directory, with an optional `RAG_CSV_DIR` override. SQLite stores the CSV catalog
and versioned tables in `RAG_STATE_DIR/structured/uid-<uid>/catalog.sqlite3`.
The CLI enables CSV tools when it finds accessible datasets, opens configured MCP
connections, and restores conversation history. `--ingest-only` exits after
article and CSV ingestion.

## Question to answer

```mermaid
sequenceDiagram
    actor User
    participant Agent as Agents SDK
    participant Model as Configured LLM
    participant Tools as Article, CSV or web tools
    User->>Agent: Submit a question
    loop Within the turn limits
        Agent->>Model: Question, history and available tools
        Model-->>Agent: Tool request or final answer
        opt Tool requested
            Agent->>Tools: Execute request
            Tools-->>Agent: Evidence and source metadata
        end
    end
    Agent-->>User: Answer with citations
```

Article search uses reciprocal rank fusion over dense semantic and English–Thai
BM25 rankings. A query embedding connection error or timeout falls back to BM25.
Article evidence carries filenames and line ranges. Web evidence uses source URLs.
For a CSV question, `search_csv` ranks filenames, headers, units, and any enabled
aliases by keyword match. `inspect_csv` returns metadata for the chosen version.
`query_csv` compiles a structured request to read-only SQL and returns rows
or aggregates with dataset citations.

Langfuse in `auto` mode traces each chat turn when both project keys are set.
The trace can contain model and tool activity, including CSV query results.

The conversation key includes the Qdrant fingerprint and, in CSV sessions, a
hash of the authorized dataset versions. Failed or interrupted
turns roll back to the last completed history. The CLI owns Qdrant and closes
its clients on exit. Only one process can open a given embedded Qdrant state
directory.
