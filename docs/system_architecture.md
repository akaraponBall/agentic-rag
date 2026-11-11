# System architecture

This is the high-level view of the terminal assistant: what connects to what,
how a question becomes an answer, and where optional graph enrichment fits.
For source modules, settings, tool bounds and recovery procedures, see the
[technical reference](technical_reference.md). Setup is in the [README](../README.md);
proposed improvements are in the [roadmap](roadmap.md).

## Components and connections

```mermaid
flowchart TB
    user["User in terminal"] <--> cli["CLI and OpenAI Agents SDK"]
    cli <--> model["Local OpenAI-compatible chat model"]
    cli <--> history["SQLite conversation history"]
    cli <--> tools["Local search and read tools"]
    tools <--> qdrant["Embedded Qdrant: passages, dense and BM25 vectors"]
    tools --> embed["Local embedding model: search query vectors"]
    tools <--> catalog["Immutable source catalog: original text and provenance"]
    tools <--> documentGraph["Optional FalkorDB: document relationships"]
    cli <--> mcp["Optional MCP: Exa web search and fetch"]
    cli --> logs["Concise local JSONL logs"]
    cli -.-> traces["Optional Langfuse: model and tool traces"]

    articles["Local UTF-8 articles and optional metadata sidecars"] --> store["Application-controlled ingestion"]
    store --> embed
    store --> qdrant
    store --> catalog
    store --> worker["Optional background graph builder"]
    worker <--> jobs["SQLite validated graph checkpoints"]
    worker --> structured["Graphiti structured client to local chat endpoint"]
    worker --> documentGraph
    worker --> catalog
    store --> manifest["index.json: published snapshot"]
    worker --> manifest
    manifest --> tools
```

The chat model chooses tools; application code controls indexing and publication.
Qdrant owns passage retrieval. FalkorDB adds a document index for finding related
sources, while the immutable catalog preserves the exact source text used by the
graph. Graphiti supplies structured model calls during enrichment; the application
owns graph nodes and edges.

The embedding model serves document ingestion and ordinary semantic search. BM25
is a separate local keyword representation with English–Thai processing. Ordinary
search combines both rankings using reciprocal rank fusion (RRF). Graph discovery
uses metadata, BM25 seeds and stored links without query-time extraction calls.
Qdrant and FalkorDB have separate persistence; `index.json` selects compatible
artifacts rather than providing a transaction across both databases.

## Startup and graph preparation

```mermaid
flowchart TD
    start["Start CLI and load settings"] --> inspect["Read articles and validate saved snapshot"]
    inspect --> reuse{"Passage index unchanged and valid?"}
    reuse -->|"Yes"| ready["Reuse passages"]
    reuse -->|"No"| rebuild["Chunk original text, embed, encode BM25, verify replacement"]
    rebuild --> ready
    ready --> mode{"Graph mode enabled?"}
    mode -->|"No"| chat["Open chat with ordinary search and chunk reads"]
    mode -->|"Yes"| graphready{"Compatible ready graph available?"}
    graphready -->|"Yes"| graphchat["Open chat with graph discovery tools"]
    graphready -->|"No"| blocking{"Blocking ingest-only run?"}
    blocking -->|"No"| pending["Publish current passages with pending graph; open chat"]
    pending --> background["Enrich through the same store in background"]
    blocking -->|"Yes"| build["Wait for graph build"]
    background --> validate["Validate catalog, graph ownership and source evidence"]
    build --> validate
    validate --> publish["Atomically publish ready graph manifest; retain prior snapshot"]
```

A failed passage rebuild preserves the published index and fails startup.
Background graph failures leave current passage retrieval usable and expose graph
unavailability. In blocking mode, `required` preserves the active snapshot on graph
failure; `optional` can publish current passages with graph unavailability.
`--ingest-only` exits after preparation instead of opening chat.

Graph work splits original text into bounded sections, samples sections, validates
structured metadata, shortlists document pairs, and compares bounded original
passages. Completed validated jobs persist so restarts reuse work. This sectioning
does not change ordinary passage chunks. Relationships can lead to updates,
corrections or additional context, but selective coverage can miss useful links.

## How the main agent answers

```mermaid
sequenceDiagram
    actor User
    participant CLI
    participant Session as SQLite history
    participant Agent as SDK loop and chat model
    participant Tools as Search and read tools
    participant Sources as Qdrant, source catalog, graph or MCP
    User->>CLI: Submit question
    CLI->>Session: Load completed history and retain rollback copy
    CLI->>Agent: Question, history, instructions and available tools
    loop Within model, tool, context and time limits
        Agent->>Tools: Search or read when evidence is needed
        Tools->>Sources: Retrieve bounded evidence or discovery leads
        Sources-->>Tools: Passages, source locations, status and coverage
        Tools-->>Agent: Tool result
        Note over Agent: Refine query, follow links, read sources or finish
    end
    Agent-->>CLI: Final answer with source citations
    CLI->>Session: Retain successful turn
    CLI-->>User: Render answer and response time
```

There is one conversational agent with an adaptive tool loop, rather than a fixed
search sequence. It can answer directly when appropriate, search repeatedly,
ask for clarification or acknowledge missing evidence. With the graph enabled,
it can discover documents, inspect relationships, then read original text or
search passages restricted to returned document IDs. Graph summaries and links
are discovery leads; answer evidence comes from original sources.

Temporal mode off exposes two local conversational tools. Enabled modes add five
document/event tools, though incident enrichment is off by default. Optional MCP
tools are independent of graph mode. Enabling a tool does not force its use.
Neither graph queries nor conversation tools rebuild the corpus or write the graph.

Defaults allow eight model invocations, ten combined local/MCP tool executions
and 180 seconds per question, with separate context/output limits. Limits reset
for each question. Failed or cancelled turns restore the pre-turn history.
Successful turns persist across restarts under the selected conversation ID and
Qdrant fingerprint; graph completion does not reset history. Ctrl+C exits and
cancels work, including an active turn. Shutdown cancels and joins the background
graph worker before closing its clients and embedded Qdrant.

## Boundaries that matter

Original article text and citation locations are preserved. Documents, web pages
and tool results are untrusted evidence. Publication cutoffs constrain graph
discovery and relationships; ordinary reads/searches must retain the admitted
document scope. A missing link does not establish that sources are unrelated.

Only one process may own an embedded Qdrant state directory. The graph worker
runs inside that owner; there is no independent daemon. A model server can be
shared by chat and graph extraction, so background work may affect response time.
Responses-to-Chat-Completions fallback handles unsupported conversational API
routes; graph extraction uses its own structured Chat Completions path.
