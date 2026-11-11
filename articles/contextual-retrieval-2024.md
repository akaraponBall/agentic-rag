---
id: contextual-retrieval-2024
title: "Introducing Contextual Retrieval"
type: article
authors: ["Daniel Ford"]
organizations: ["Anthropic"]
published: 2024-09-19
venue: "Anthropic Engineering blog (anthropic.com)"
url: "https://www.anthropic.com/research/contextual-retrieval"
pdf_url: ""
arxiv_id: ""
topics: [retrieval-augmented-generation, information-retrieval, embeddings, hybrid-search, reranking, prompt-caching]
key_concepts: [contextual-retrieval, contextual-embeddings, contextual-bm25, chunk-context-loss, bm25, rank-fusion, reranking, prompt-caching, recall-at-k, long-context-prompting]
models: [Claude 3 Haiku, Gemini Text 004 (embeddings), Voyage embeddings, Cohere reranker]
datasets: [Codebases, Fiction, ArXiv papers, Science papers]
relations:
  - type: improves_on
    target: rag-retrieval-augmented-generation-2020
    note: "It improves the retrieval step of RAG by adding LLM-generated, chunk-specific context before embedding and BM25 indexing."
  - type: related_to
    target: graphrag-local-to-global-2024
    note: "Both target weaknesses of naive chunk-embedding RAG, here lost local context and in GraphRAG global corpus-level questions."
  - type: related_to
    target: lost-in-the-middle-2023
    note: "It notes that extra chunks can distract the model and tunes how many chunks to pass, the context-use trade-off Lost in the Middle measures."
retrieved: 2026-11-10
---

# Introducing Contextual Retrieval

## Summary

This Anthropic post presents Contextual Retrieval, a preprocessing technique for the retrieval step of RAG. It addresses a common failure: individual chunks lose the document context needed to match a query. Before indexing, an LLM (Claude 3 Haiku) writes a short, chunk-specific context of usually 50-100 tokens that situates each chunk within its source document. That context is prepended to the chunk for both the embedding index ("Contextual Embeddings") and the BM25 lexical index ("Contextual BM25"). Averaged across several knowledge domains, contextual embeddings cut the top-20 retrieval failure rate by 35%. Adding contextual BM25 brought the reduction to 49%, and adding a reranking step brought it to 67%. Prompt caching keeps the one-time contextualization cost to about $1.02 per million document tokens.

## Problem & Motivation

RAG systems split a knowledge base into chunks of a few hundred tokens, embed them, and retrieve the most similar ones at query time. Often they also combine embeddings with BM25 lexical search through rank fusion. Chunking, however, "destroys context". The post's example is an SEC-filing chunk that reads "The company's revenue grew by 3% over the previous quarter": it names neither the company nor the period, so it may not be retrieved for "What was the revenue growth for ACME Corp in Q2 2023?" even though it holds the answer. The post also notes a simpler alternative for small corpora. If a knowledge base is under about 200,000 tokens (roughly 500 pages), it can be placed directly in the prompt. Prompt caching makes that over 2x faster and up to 90% cheaper. Retrieval is needed only beyond that size.

## Key Contributions

- A simple, model-agnostic preprocessing method that adds LLM-generated situating context to every chunk before indexing.
- Application of that context to both dense (embedding) and sparse (BM25) indexes, so the hybrid search stack benefits on both sides.
- Quantified gains across domains and embedding providers, with contextualization helping in every embedding and dataset combination tested.
- A cost argument: prompt caching makes per-chunk contextualization cheap, because the full document is cached once and reused for each chunk.
- Practical guidance on chunking, embedding models, contextualizer prompts, number of retrieved chunks and reranking, plus a public cookbook implementation.

## Method / Approach

**Baseline pipeline described.** (1) Chunk the corpus. (2) Create TF-IDF/BM25 encodings and semantic embeddings for each chunk. (3) Retrieve top chunks by BM25 exact match. (4) Retrieve top chunks by embedding similarity. (5) Merge and deduplicate the two lists with rank fusion. (6) Add the top-K chunks to the prompt. BM25 builds on TF-IDF but accounts for document length and saturates term frequency. It catches exact identifiers such as an error code "TS-999" that embeddings may miss.

**Contextualization step.** For each chunk, Claude 3 Haiku receives the whole document and the chunk. It is asked for a short, succinct context that situates the chunk within the document to improve search retrieval, and to answer only with that context. The resulting 50-100 token text is prepended to the chunk. In the SEC example, the context states that the chunk comes from ACME Corp's Q2 2023 filing and gives the prior quarter's revenue. The contextualized chunk is then embedded (Contextual Embeddings) and added to the BM25 index (Contextual BM25).

**Cost via prompt caching.** The document is loaded into the prompt cache once and referenced for each of its chunks, so the full document is not re-sent at full price every time. Under stated assumptions (800-token chunks, 8k-token documents, 50-token instructions, 100 tokens of context per chunk), generating contextualized chunks costs a one-time $1.02 per million document tokens.

**Reranking stage.** Retrieve an initial top 150 chunks, score each against the query with a reranking model (Cohere's reranker was used; Voyage's was not tested), and pass the top 20 to the generator. Reranking adds a little latency even though chunks are scored in parallel, so the number of chunks reranked trades accuracy against cost and latency.

**Evaluation.** The test domains were codebases, fiction, ArXiv papers and science papers. The metric is 1 minus recall@20, the share of relevant documents not found in the top 20 retrieved chunks, where lower is better. Headline numbers average across domains using the best embedding configuration (Gemini Text 004). The appendices break results down by dataset and embedding provider, and at @10 and @5.

## Results & Findings

| Configuration (top-20, Gemini Text 004, averaged across domains) | Retrieval failure rate | Reduction |
|---|---|---|
| Standard embeddings (baseline) | 5.7% | — |
| Contextual Embeddings | 3.7% | 35% |
| Contextual Embeddings + Contextual BM25 | 2.9% | 49% |
| + Reranking (Cohere) | 1.9% | 67% |

Other findings:
- Embeddings plus BM25 outperform embeddings alone.
- Gemini and Voyage embeddings were the most effective of those tested.
- Passing 20 chunks beat passing 10 or 5, though more chunks can also distract the model.
- Reranking beats no reranking.
- The gains stack: the best setup combined contextual embeddings (Voyage or Gemini), contextual BM25, reranking and 20 chunks.
- Alternatives the team tried did less well: adding generic document summaries to chunks gave very limited gains, and summary-based indexing performed poorly. Hypothetical document embedding is also mentioned as a different prior approach.

## Key Concepts

- **Contextual Retrieval**: the overall technique of prepending LLM-generated, chunk-specific context to chunks before building retrieval indexes.
- **Contextual Embeddings**: embedding the context-plus-chunk text rather than the bare chunk.
- **Contextual BM25**: building the BM25 lexical index over context-plus-chunk text.
- **Chunk context loss**: the problem that chunks stripped from their document lack the entities, dates or subjects needed to match queries.
- **BM25 (Best Matching 25)**: a lexical ranking function that refines TF-IDF with document-length normalization and term-frequency saturation.
- **TF-IDF**: term frequency-inverse document frequency, a measure of a word's importance to a document within a collection.
- **Hybrid retrieval / rank fusion**: combining and deduplicating ranked results from lexical and semantic retrievers.
- **Reranking**: a second-stage model that scores a broad candidate set (top 150) for relevance and keeps the best (top 20).
- **Prompt caching**: caching a reused prompt prefix (here, the full document) across API calls to cut latency and cost.
- **1 minus recall@20 (retrieval failure rate)**: the fraction of relevant documents missing from the top 20 retrieved chunks.
- **Long-context prompting alternative**: placing an entire small knowledge base (under about 200K tokens) in the prompt instead of using RAG.
- **Contextualizer prompt**: the instruction used to generate the situating context. It can be tailored, for example with a glossary of terms defined elsewhere in the corpus.

## Limitations & Open Questions

- The results come from Anthropic's internal evaluation sets, reported as averages and appendix charts. They are not a public benchmark with released data.
- Contextualization adds an indexing-time LLM call per chunk. It is cheap with caching, but it must be re-run when documents change.
- Reranking adds runtime latency and cost, and the ideal candidate and output sizes are use-case specific.
- The best chunk size, boundaries, overlap and number of retrieved chunks depend on the corpus, and the post repeatedly advises running your own evals.
- The method improves retrieval recall. The post does not measure end-to-end answer quality in detail, though it suggests separating context from chunk content in the generation prompt.
- Only some rerankers and embedding models were tested (for example, Voyage's reranker was not).

## Impact & Legacy

Contextual Retrieval became a widely cited, easy-to-adopt recipe for improving production RAG. It reframed chunk enrichment as an LLM preprocessing step made affordable by prompt caching. It reinforced the industry default of hybrid search (dense plus BM25) followed by reranking, and the post's guidance that small corpora can simply go into a long-context prompt shaped how practitioners decide between long-context prompting and RAG. It sits beside GraphRAG as an alternative way to put corpus-level context back into retrieval units. Anthropic's site currently tags the post under the "Context engineering" topic.

## Entities

- **People**: Daniel Ford (research and writing); acknowledged: Orowa Sikder, Gautam Mittal, Kenneth Lien, Samuel Flamini (cookbooks), Lauren Polansky, Alex Albert, Susan Payne, Stuart Ritchie, Brad Abrams
- **Organizations**: Anthropic, Google (Gemini embeddings), Voyage AI, Cohere
- **Models**: Claude 3 Haiku (contextualizer), Gemini Text 004 embeddings, Voyage embeddings, Cohere reranker
- **Datasets/Benchmarks**: internal evaluation sets over codebases, fiction, ArXiv papers and science papers; metric recall@20 (also @10 and @5)
- **Tools/Frameworks**: BM25, TF-IDF, vector databases, rank fusion, prompt caching (Claude API), Anthropic cookbook (contextual embeddings guide)

## Source

Ford, D. (Anthropic). "Introducing Contextual Retrieval." Anthropic, 19 September 2024. https://www.anthropic.com/news/contextual-retrieval (now redirects to https://www.anthropic.com/research/contextual-retrieval). Cookbook: https://platform.claude.com/cookbook/capabilities-contextual-embeddings-guide
