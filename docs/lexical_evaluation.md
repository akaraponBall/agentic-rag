# English–Thai lexical retrieval evaluation

Implemented and evaluated 6 November 2026. This is a synthetic, author-labeled
engineering benchmark, not a production accuracy claim. Team review of the Thai
phrasing and relevance labels is still needed.

## Change

The default `RAG_BM25_MODE=bilingual` uses a shared lexical pipeline for documents
and queries: NFC normalization, Thai `newmm` segmentation, English case handling
and stemming, and protected identifiers such as `Project-A`, `ERR-401`, `API_KEY`,
and `bge-m3`. Thai combining marks and negation are preserved. Thai stopwords are
retained; existing English stopwords remain except `no`, `not`, `nor`, `never`.
No token-length cutoff applies. Optional custom dictionary entries extend the
bundled Thai dictionary. No translation, synonym expansion, entity filter, or
relevance threshold is added.

A controlled BM25 adapter consumes tokens directly, avoiding a second regex pass
that would damage Thai marks. It computes document TF weights and unit query
weights with stable shared term IDs. Qdrant computes corpus IDF. BM25 parameters
remain `k=1.2`, `b=0.75`, fixed `avg_len=256`, isolating preprocessing changes.
The fixed average remains a possible future tuning target.

Original text, dense embedding requests, chunk boundaries, candidate counts, and
RRF are unchanged. `RAG_BM25_MODE=legacy` selects the previous FastEmbed behavior.
The next startup rebuilds an existing legacy index using safe snapshot publication.
No local `.env`, source articles, or existing `.rag` index was changed by this work.

## Method

[Dataset](../evaluations/lexical_en_th.json): 30 short passages, 41 queries:
36 answerable lexical cases (17 Thai, 8 mixed, 3 identifiers, 8 English),
3 absent-answer cases, and 2 cross-language cases. Cases cover employee policies,
company names, leave types, marks, whitespace, negation, Thai numerals, versions,
error codes, long unspaced text, tables, and English morphology.

Each encoder indexes the same complete passage corpus into its own in-memory
Qdrant collection, with the same IDF modifier. Neither embedding service nor LLM
is called. All query results, scores, labels, timing, and encoder identities are
saved in [raw results](../evaluations/lexical_results.json).

The 36 answerable cases were assigned 10 tuning and 26 held-out labels before
running. Both splits were evaluated in the first comparison; no parameter search
or tuning against held-out labels was performed. Some query variants share source
documents across splits, so this is not an independent blind generalization test.
The first candidate already improved the answerable benchmark; no ranking tuning
iterations were necessary. A mislabeled English-to-English control was corrected
to an actual English-query/Thai-evidence case before the final results were saved.

Reproduce from the repository root:

```bash
uv sync --locked
uv run python -m evaluations.compare_lexical --output /tmp/lexical-results.json
```

First use may download FastEmbed language resources. The benchmark caches these
under `/tmp/agentic-rag-bm25-test-cache` and never opens application state.

## Results

Top-1 means the expected passage ranked first. Recall@4 measures whether it
appeared in the first four results (each case has one labeled relevant passage).
MRR@8 averages reciprocal rank, assigning zero when absent from the first eight.
Absent and cross-language cases are reported separately, excluded from the main
answerable aggregate.

| Query group | Queries | Legacy top-1 | Bilingual top-1 |
| --- | ---: | ---: | ---: |
| Thai | 17 | 14/17 (82.4%) | 17/17 (100%) |
| Mixed Thai–English | 8 | 8/8 | 8/8 |
| Identifiers | 3 | 3/3 | 3/3 |
| English | 8 | 8/8 | 8/8 |
| All answerable lexical cases | 36 | 33/36 (91.7%) | 36/36 (100%) |
| Tuning subset | 10 | 8/10 | 10/10 |
| Held-out subset | 26 | 25/26 | 26/26 |

Overall Recall@4 improved from 35/36 (97.2%) to 36/36 (100%); MRR@8 improved
from 0.9444 to 1.0000. No answerable case had worse reciprocal rank.

Concrete improvements:

- `ขออนุมัติทำงานล่วงเวลาอย่างไร`: overtime policy moved from rank 2 to rank 1.
- `ประเมินผลพนักงานทดลองงานเมื่อใด`: probation policy changed from no result to rank 1.
- `ลาบวชได้กี่วัน`: ordination-leave table moved from rank 2 to rank 1.

The measured mean query encoding plus in-memory search time was approximately
0.33 ms legacy and 0.44 ms bilingual on this tiny corpus. These are single-run
local measurements, exclude encoder initialization/downloads and dense retrieval,
and are not production latency estimates. Exact timings vary between runs.

## Remaining failures and practical limits

Both modes returned results for the absent-company question even though its
supporting document was absent. Both returned no results for two other absent
questions. Empty results therefore are not a reliable answer-sufficiency rule.

Neither mode retrieved the expected passages for the two true cross-language
controls. The bilingual mode returned unrelated lexical matches for both; the
legacy mode returned no results for both. More lexical matches can mean more noise.
This is a reason to retain validated multilingual dense retrieval and evaluate
hybrid behavior separately, not evidence that segmentation provides translation.

This benchmark measures passage retrieval, not final answers, citation support,
wrong-company abstention, typos, synonym resolution, OCR, or all Thai language
phenomena. It does not establish that production accuracy is 100%. The next
quality check should use team-reviewed questions against the real corpus,
especially close company/version distractors and the original reported incident.
