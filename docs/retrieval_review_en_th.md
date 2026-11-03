# Ingestion and retrieval review: English and Thai documents

Reviewed: 3 November 2026. Audience: the project team discussing retrieval accuracy.

This review describes the current working tree based on commit `17c072a`, including the subsequent activity-display and response-timing changes. It distinguishes verified implementation behavior from proposed improvements. No tokenizer, ranking, or relevance-filter changes are implemented by this document.

## 1. Findings for discussion

The application uses a reasonable hybrid retrieval baseline: semantic search plus BM25 keyword search, combined with reciprocal rank fusion (RRF). Using library defaults is not inherently a mistake. However, the present pipeline has no relevance threshold or reranker, and its lexical preprocessing is unsuitable for reliable Thai word matching.

The team reported an incident in which the agent retrieved unrelated document chunks and confidently answered from them. The original question, retrieved chunks, and answer have not been reviewed here; the specific cause remains unconfirmed. This incident illustrates two distinct risks: retrieving inadequate evidence, and generating an answer that overstates what that evidence supports.

| Question | Current finding |
| --- | --- |
| Does every local tool run hybrid search? | No. Only `search_articles` searches. `read_article_chunk` retrieves a known chunk and its neighbors by identity. |
| Are low-scoring chunks automatically rejected? | No score threshold is configured, either in the dense/BM25 candidate searches or after fusion. |
| Is there a confidence percentage? | No. The returned `rrf_score` measures fused ranking, not the probability that a chunk answers the question. |
| Is the score visible? | The model receives `rrf_score` in the search tool result. The current human-readable chunk diagnostics do not print it or preserve per-chunk scores in structured `context_chunks` data. |
| Must English text be manually split into words? | No. The installed BM25 encoder already tokenizes and applies English preprocessing. |
| Can a configuration switch enable Thai? | Not with the current integration. `RAG_BM25_LANGUAGE=thai` is unsupported by the installed encoder's default language setup. |
| Can the agent safely decline to answer? | The prompt requests uncertainty and acknowledgment of missing evidence, but there is no deterministic evidence-sufficiency validator. |

## 2. Current ingestion: preparing the searchable corpus

Ingestion means converting source documents into a derived search index. It runs automatically at startup through `ingest_articles`, before the conversational agent is created. The model cannot call ingestion during chat.

```mermaid
flowchart TD
    A["Startup: ingest_articles"] --> B["Discover nonempty UTF-8 articles recursively"]
    B --> C["Fingerprint source contents and indexing settings"]
    C --> D{"Saved fingerprint and index count valid?"}
    D -->|"Yes"| E["Reuse published snapshot"]
    D -->|"No"| F["Split original text into overlapping chunks"]
    F --> G["Preserve source paths, offsets and line ranges"]
    G --> H["Request dense document embeddings"]
    H --> I["Split further if an explicit input-size error occurs"]
    I --> J["Encode final chunk text with FastEmbed BM25"]
    J --> K["Store dense and sparse vectors plus original text in new Qdrant collection"]
    K --> L{"All batches and point-count verification succeed?"}
    L -->|"Yes"| M["Atomically publish index manifest"]
    L -->|"No"| N["Discard incomplete collection; preserve previous snapshot; fail startup"]
    E --> O["Prepare conversation and tools"]
    M --> O
```

The dense embedding model performs the actual vector generation; Qdrant stores and searches those vectors. FastEmbed produces the BM25 sparse representation; Qdrant supplies its inverse-document-frequency weighting. These are separate responsibilities.

| Stage | Current behavior and implications |
| --- | --- |
| Source discovery | Reads `.md`, `.markdown`, and `.txt` files recursively from `articles/` or `RAG_ARTICLES_DIR`, using UTF-8 with optional BOM. Empty files and unsupported types are skipped. PDF/OCR/HTML parsing is absent. |
| Chunking | Defaults to 1,000 Python string characters with 200 characters of overlap. Prefers paragraph, newline, then space boundaries when available. These are not word or model-token limits. |
| Source metadata | Stores relative source path, chunk order, original text, character offsets, and line ranges. Source files are not rewritten. |
| Dense encoding | Uses the configured embedding endpoint and model, default deployment name `embeddinggemma`. Initial batches contain 16 chunks. Explicit oversized-input failures trigger smaller overlapping chunks; unrelated failures propagate. |
| Sparse encoding | Uses FastEmbed `Qdrant/bm25`, with English as the default language. Current parameters are `k=1.2`, `b=0.75`, and assumed average document length `avg_len=256`; the average is not calculated from this corpus. |
| Storage | Embedded persistent Qdrant stores named `dense` vectors with cosine distance, named `bm25` sparse vectors with the IDF modifier, and source payloads. |
| Publication | A changed corpus/settings fingerprint triggers a whole-corpus rebuild. The new snapshot is published only after successful indexing and count verification. Failed rebuilds preserve the previous published snapshot, but startup still fails. |

A chunk is a passage containing multiple words. **Chunking** chooses passages to retrieve; **word tokenization** breaks a passage into lexical units for BM25. They solve different problems.

Documents added or changed while chat is running are not automatically indexed. Restart the application or run ingestion separately. An unchanged valid snapshot is reused; a changed one is rebuilt. Embedded Qdrant permits only one process per state directory.

## 3. Current retrieval and answer generation

```mermaid
flowchart TD
    A["Question plus conversation history"] --> B["Agent selects next action"]
    B -->|"Internal-document evidence needed"| C["search_articles: focused query"]
    C --> D["Dense query embedding"]
    C --> E["BM25 query encoding"]
    D --> F["Cosine search: up to 40 candidates"]
    E --> G["Sparse search: up to 40 candidates"]
    F --> H["RRF combines candidate ranks"]
    G --> H
    H --> I["Return top 4 chunks by default; allowed limit 1 to 8"]
    I --> J["Full text, metadata and rrf_score"]
    J --> B
    B -->|"Need surrounding context"| K["read_article_chunk: ID plus neighbors"]
    K --> L["Same-document passages; no relevance scoring"]
    L --> B
    B -->|"Evidence judged sufficient by model"| M["Answer with source citations"]
    B -->|"Evidence inadequate"| N["Search again, clarify or acknowledge missing support"]
```

The last two branches express available model behavior, not an enforced relevance gate. The prompt asks the model to avoid unsupported claims, but the application does not independently prove that an answer is supported.

### The two local conversational tools

| Tool | What it does | Bounds |
| --- | --- | --- |
| `search_articles(query, limit=4)` | Encodes the query using both dense and BM25 encoders, searches the active index, fuses rankings, and returns full chunks. The model may rephrase or decompose its query and search again. | Nonempty query up to 4,000 characters; result limit 1–8. Fewer results may exist. No document/language filter is exposed. |
| `read_article_chunk(chunk_id, neighbors=1)` | Retrieves the identified chunk, then selects surrounding chunks by source path and chunk order. It does not search for another relevant document. | Neighbors 0–2 per side, at most five chunks, fewer at article boundaries. Returned chunks have no newly calculated relevance scores. |

Search results already contain the passage text, so reading neighbors is optional. Neighbors may improve understanding of a definition, qualification, table, or truncated passage; they are not independently ranked evidence.

The default turn allows eight model invocations, ten tool executions, and 180 seconds. Conversation history is stored in SQLite; it helps interpret follow-ups but is not fresh source evidence. Optional Exa web search/fetch is a separate evidence path, and its results are not automatically added to the local article index.

### What a ranking score does and does not mean

RRF rewards high positions in one or more component result lists. It does not retain the original score magnitudes as a confidence measure. A chunk can rank first among poor candidates and still fail to answer the question. A hypothetical RRF value of `0.4` does not mean “40% relevant,” and an arbitrary cutoff at `0.4` is not an evidence-quality guarantee. See [Qdrant's RRF explanation](https://qdrant.tech/documentation/search/hybrid-queries/).

| Signal | Present behavior | Interpretation |
| --- | --- | --- |
| Dense similarity | Used internally in the dense candidate search; not returned separately | Semantic proximity under the configured embedding model, not factual truth. |
| BM25 score | Used internally in the sparse candidate search; not returned separately | Lexical matching under the tokenizer and corpus statistics, not answer correctness. |
| `rrf_score` | Returned per search chunk to the model | Fused rank signal; not a calibrated probability. |
| Chunk diagnostics | Show source path, line range and text; deduplicate chunks per turn | Useful for inspecting evidence, but currently omit score/rank details. |
| Answer confidence | No calibrated value is implemented | Confident language from the model is not a measured confidence score. |

No threshold currently prevents a nonempty corpus from supplying weak dense candidates. Empty search results and tool failures are also distinct: neither establishes that an answer is absent from all documents.

## 4. English and Thai preprocessing findings

The installed FastEmbed 0.9.1 implementation was inspected alongside Qdrant client 1.20.0. English processing already includes lowercasing, tokenization, stopword filtering, and stemming. It also filters tokens longer than 40 characters by default. Document and query preprocessing are aligned. The application enables Qdrant IDF, reducing the weight of terms common across indexed chunks. Manually splitting English input into words would not itself add stopword filtering. See the [FastEmbed BM25 source](https://github.com/qdrant/fastembed/blob/main/fastembed/sparse/bm25.py); the repository's current branch may evolve beyond the installed version.

Thai is absent from the installed default language list. Merely changing `RAG_BM25_LANGUAGE` cannot provide Thai word segmentation. The inspected tokenizer lowercases, replaces characters matching `[^\w]` with spaces, and splits on whitespace. This is not Thai word segmentation and can separate combining marks from letters. Long unsegmented spans can also encounter the length filter. These findings establish a preprocessing risk, not a measured failure rate on this corpus.

Mixed passages such as `การตั้งค่า Qdrant สำหรับ Project-A` need Thai segmentation while retaining English names and identifiers. Segmentation alone does not resolve synonyms, abbreviations, translations, or ambiguous organization names.

## 5. Proposed English–Thai processing design

**Everything in this section is proposed work.** Preserve hybrid retrieval while improving the lexical path, observability, and evidence checks.

```mermaid
flowchart TD
    A["Original source passages and search queries"] --> B["Shared lexical preprocessing policy"]
    B --> C["Normalize carefully; preserve Thai marks and identifiers"]
    C --> D["Segment Thai spans; tokenize English and mixed spans"]
    D --> E["Conservative stopword policy; optional English stemming"]
    E --> F["BM25 sparse vectors with consistent term IDs"]
    A --> G["Original natural text to multilingual embedding model"]
    F --> H["Sparse candidates"]
    G --> I["Dense candidates"]
    H --> J["Fusion plus diagnostic ranks and scores"]
    I --> J
    J --> K["Evaluate optional reranker and calibrated rejection rules"]
    K --> L{"Enough supporting evidence?"}
    L -->|"Yes"| M["Answer with original source citations"]
    L -->|"No"| N["Refine retrieval, ask for context or decline unsupported claim"]
```

### A. Make retrieval decisions inspectable

Expose result rank and `rrf_score` beside each retrieved chunk in verbose output and structured logs. For diagnosis, also capture each candidate's dense/BM25 rank and original score, with a missing value when absent from a branch. Label every score by method; do not present any as a confidence percentage. Include query and chunk IDs so repeated retrievals remain traceable despite text deduplication.

Keep normal answers readable. Store richer diagnostics separately, with the same credential redaction and retention considerations as existing logs. Current `turn_duration` events can compare end-to-end response time; add retrieval-stage timing to isolate preprocessing, encoding, search, and reranking costs.

### B. Add an explicit bilingual lexical pipeline

Evaluate PyThaiNLP `word_tokenize` with `engine="newmm"` as a starting point for Thai segmentation. Its API supports custom dictionaries, useful for domain terms and organization names. This is a candidate for evaluation, not a claim that it is the best tokenizer for this corpus. See [PyThaiNLP word-tokenization documentation](https://pythainlp.org/docs/5.1/api/tokenize.html).

Handle Thai and English within the same passage rather than forcing every document into one language. Preserve Thai combining marks, meaningful numbers, product identifiers, and technical terms. Apply English stemming only where appropriate. Evaluate stopword removal conservatively, preserving negation and domain-significant words.

Implement this through a controlled BM25 encoder adapter or an explicitly supported tokenizer integration. Simply joining Thai words with spaces and feeding them into the current regex tokenizer may damage them again. A tokenizer option documented for another Qdrant deployment or inference path is not automatically available in this application's FastEmbed path.

Use the same normalization, segmentation, dictionaries, stopword policy, and term-ID mapping for indexed passages and queries. Keep original text for dense embeddings, display, and citations. If normalization affects chunk boundaries, retain a mapping back to original source offsets.

### C. Improve passage boundaries and model usage

Evaluate paragraph/section-aware chunks with Thai-aware boundaries and model-token budgets. Character windows can split Thai words, code, tables, or related explanations. Compare alternatives before changing defaults; larger chunks can add noise and cost, while smaller chunks can lose context.

Verify the deployed embedding model's English, Thai, and cross-language retrieval quality and its required query/document formatting. The deployment name `embeddinggemma` alone does not prove which weights, version, or preprocessing the server uses. BM25 does not translate Thai terms into English equivalents; multilingual dense retrieval or evaluated query expansion must address that gap. Avoid automatically filtering out the other document language when cross-language answers are needed.

### D. Evaluate reranking and evidence sufficiency

After the baseline is measured, compare an English–Thai-capable reranker that scores query–passage pairs. It may improve candidate ordering but adds latency and cannot recover evidence missing from the candidate set.

Tune any dense or reranker threshold against labeled relevant and irrelevant passages, including questions without answers. Thresholds can reject useful evidence as well as noise; do not copy values across models or treat RRF as calibrated relevance. Separately evaluate whether each final claim is supported by its cited text. A retrieved citation alone is not proof of support.

### E. Make configuration and index migration explicit

The following are proposed configuration concepts, not existing environment variables:

| Area | Configuration to consider |
| --- | --- |
| Lexical processing | Bilingual mode, Thai segmentation engine, custom dictionary, normalization policy, per-language stopword/stemming behavior, token-length handling. |
| Chunking | Boundary strategy, model-token budget, overlap strategy. |
| Ranking | Candidate counts, optional reranker, separately calibrated rejection settings. |
| Diagnostics | Score/rank detail level and retrieval-stage timing. |
| Reproducibility | Tokenizer/library versions, dictionary and stopword hashes, normalization version, embedding model identity. |

Include representation-changing settings in the corpus fingerprint and rebuild the index when they change. The current fingerprint includes corpus text and selected indexing settings, but not tokenizer implementation/library versions or future dictionary contents. Keep the existing build-verify-publish approach so a failed migration does not replace a valid snapshot. Changes affecting only ranking need not regenerate document vectors.

## 6. Evaluation and rollout proposal

Start by reproducing the reported wrong-document answer. Save the question, model-generated search query, expected supporting passage, actual returned chunks, final answer, and configuration. Inspect whether relevant text was indexed, whether it became a candidate, whether fusion ranked it well, and whether the final answer used it correctly.

Build a team-reviewed evaluation set with separate tuning and held-out examples:

| Question group | What it checks |
| --- | --- |
| English question and English evidence | Preserve English quality while adding Thai support. |
| Thai question and Thai evidence | Segmentation, marks, Thai phrasing and domain vocabulary. |
| Mixed Thai/English terms | Product names, acronyms, numeric identifiers and mixed passages. |
| Thai question with English evidence, and the reverse | Cross-language retrieval and accurate citation/translation. |
| Similar documents with different entities or versions | Avoid plausible but wrong-document answers. |
| Answer absent, conflicting, or only partly supported | Appropriate uncertainty, clarification and rejection behavior. |
| Updated/deleted documents and index rebuilds | Freshness, snapshot publication and source-location preservation. |

Measure the fraction of known supporting passages found in the candidate pool and final top results, the rank of the first supporting result, irrelevant-result frequency, citation support, correct abstention, incorrect rejection, and latency. Report English, Thai, mixed, and cross-language results separately so improvements in one group do not conceal regressions in another. Existing deterministic tests verify implementation behavior, not these language/answer-quality outcomes.

Recommended order:

1. Add score/rank diagnostics and capture a reproducible baseline.
2. Implement and test bilingual lexical processing with index-version tracking.
3. Rebuild a separate evaluation snapshot and compare it with the baseline.
4. Test chunking and embedding configuration changes independently.
5. Evaluate reranking and rejection rules if remaining failures justify them.
6. Agree on quality and latency acceptance criteria before adopting new defaults.

No numerical accuracy target or universal score cutoff is proposed without labeled examples. The team should decide the acceptable tradeoff between returning unsupported answers and declining answerable questions.

## 7. Implementation references

| Reference | What to inspect |
| --- | --- |
| [store.py](../agent_with_tools/store.py) | `chunk_text`, `sparse_encoder`, `ingest`, `search`, and `read_chunk`. |
| [tools.py](../agent_with_tools/tools.py) | Tool contracts, argument bounds, result serialization, and error handling. |
| [cli.py](../agent_with_tools/cli.py) | Startup ingestion, tool assembly, chunk diagnostics, response timing and execution limits. |
| [config.py](../agent_with_tools/config.py) | Current environment settings and defaults. |
| [prompts.py](../agent_with_tools/prompts.py) | Evidence selection, uncertainty and citation instructions. |
| [uv.lock](../uv.lock) | Locked dependency versions; inspect installed FastEmbed code when verifying tokenizer behavior. |
| [README](../README.md) and [implementation details](implementation_details.md) | Setup, runtime behavior, storage layout and broader architecture. |

The external documentation linked above explains library concepts and proposed tools. Current application behavior is grounded in the repository and installed dependency versions, rather than assuming that every feature in newer upstream documentation is available here.
