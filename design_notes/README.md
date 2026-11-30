# Agentic RAG design notes

Use the [runtime architecture](<runtime-architecture (text based document only).svg>)
to introduce the shared CLI and agent, then show how each tool path turns local
data into a cited answer. Open the architecture SVG directly in a browser to
play the article or CSV turn.

| Process | Walkthrough | Design notes |
| --- | --- | --- |
| Text articles | [From article to cited answer](articles/article_workflow.svg) | [Indexing and retrieval](articles/README.md) |
| Structured data | [From CSV to cited answer](structured_data/csv_workflow.svg) | [Import, discovery, and query](structured_data/README.md) |
