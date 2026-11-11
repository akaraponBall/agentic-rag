# Graph-enabled configuration wins 9–6, but relationship benefit remains unproven

On this frozen 20-question diagnostic set, **Qdrant + BM25 + graph won 9 questions**, **Qdrant + BM25 won 6**, and **5 tied**. The winner by the predefined question-win rule is **Qdrant + BM25 + graph**.

One win point goes to the higher answer-rubric total for each question; ties award neither arm a win. Speed does not break quality ties. These observations compare the complete configurations, including discovery and reading tools; they do not isolate the causal value of graph edges.

**The result does not demonstrate a retrieval improvement from graph relationships.** The graph-enabled agent called document graph discovery on only Q02, never called relationship lookup, and received no relationship payloads. It lost Q02; all nine of its wins occurred without a graph discovery call. It used the additional document-reading tool once, on Q12, which tied. Its mean answer score was only 0.15 points higher out of 16, while required-source recall was lower and reported input tokens were 58.8% higher. Keep the graph configuration's observed win separate from a claim that saved relationships caused better answers.

The test used `qwen3.6-35B` with medium reasoning and `bge-m3`, the current 24-model-call/24-tool-call limits and a 300-second turn timeout. Both configurations completed all 20 questions. The 40 turns ran on 11 November 2026 from 14:23:56 to 14:43:20 UTC (21:23:56–21:43:20 Bangkok), about 19 minutes 24 seconds. All turns used the Responses API; no compatibility fallback occurred.

![Answer-quality wins](wins.svg)

## Quality, retrieval and efficiency

| Metric | Qdrant + BM25 | Qdrant + BM25 + graph |
|---|---:|---:|
| Question wins / 20 | 6 | 9 |
| Mean answer score / 16 | 13.75 | 13.90 |
| Mean correctness / 4 | 3.50 | 3.60 |
| Mean completeness / 4 | 3.75 | 3.75 |
| Mean grounding / 4 | 2.90 | 2.95 |
| Mean relevance calibration / 4 | 3.60 | 3.60 |
| Completed final answers / 20 | 20 | 20 |
| Mean required-source recall | 100.0% | 92.5% |
| Mean strict reference-quote coverage | 80.8% | 77.9% |
| Mean response seconds, all attempts | 30.72 | 27.46 |
| Median response seconds, all attempts | 24.94 | 23.13 |
| p90 response seconds, nearest rank | 50.14 | 46.57 |
| Model calls, total | 66 | 68 |
| Tool calls, total | 59 | 65 |
| Input tokens, total | 488703 | 776083 |
| Output tokens, total | 54297 | 47541 |
| Turns using graph discovery/relationship tools | 0 | 1 |

### Question categories

| Category | Questions | Baseline wins | Graph wins | Ties |
|---|---:|---:|---:|---:|
| simple | 6 | 4 | 1 | 1 |
| synthesis | 8 | 1 | 4 | 3 |
| precise_complex | 3 | 0 | 2 | 1 |
| robustness | 3 | 1 | 2 | 0 |

### Observed graph-tool use

These groups are defined after execution by whether the graph-arm agent actually called `search_document_graph` or `get_document_relationships`. They are diagnostic selections, not randomized groups: question difficulty and agent choices can affect both tool use and outcomes. A win with no graph discovery call is not evidence that graph traversal caused the improvement.

| Graph discovery/relationship tools | Questions | Baseline wins | Graph wins | Ties |
|---|---:|---:|---:|---:|
| Used | 1 | 1 | 0 | 0 |
| Unused | 19 | 5 | 9 | 5 |

Required-source recall counts reference documents with validated original text returned, not semantic relevance. Literal quote coverage is a strict diagnostic proxy: alternative passages can answer correctly without matching a reference quote. Means use 20 questions per arm; absence of recognized citations is missing, rather than perfect, citation validity.

**Secondary post-hoc sensitivity check:** excluding grounding and comparing only correctness + completeness + relevance/calibration (maximum 12), the baseline wins 2, the graph configuration wins 4, and 14 questions tie. This diagnostic distinguishes content dimensions from evidence/citation compliance; it does not replace or change the predefined primary answer-quality winner. Grounding includes source support as well as citation usability, so differences are not necessarily formatting alone.

The mean paired response-time difference (graph minus baseline) was **-3.26 seconds**. Positive values mean the graph configuration took longer. Full attempt and completed-only distributions are retained in [metrics.json](metrics.json).

Q19, the Thai question, accounts for much of the mean difference: baseline took 84.78 seconds and the graph configuration 31.97 seconds. Excluding that pair as a secondary diagnostic, the mean graph-minus-baseline difference is only -0.65 seconds. The primary latency summaries retain Q19. Neither latency comparison isolates graph traversal, and differences in answer length, model reasoning and server variation are included.

The graph configuration missed fresh original evidence entirely on Q04 and retrieved only one of the two reference sources on Q08; these explain its lower document-recall mean. Baseline's 100% document recall still did not ensure adequate passages: on Q13 both configurations missed the original method/limitation details needed to explain indexing cost and refresh. This is why the report includes semantic retrieval judgments in addition to source-presence and literal-quote proxies.

There were no failed turns or invalid original-text spans. Baseline made two invalid `read_article_chunk` calls with `neighbors=5`; the graph configuration made one with `neighbors=3`, although the allowed range is 0–2. The graph discovery result on Q02 reported selective coverage and a ready graph; its degraded status is not evidence of a graph-service outage. No direct hybrid search returned a degraded status. Structural citation checks resolve all 35 recognized baseline references and all 39 recognized graph references, but some attach the wrong source lines to claims, as the manual judgments show. Bare bibliography-style attributions are outside this parser's recognized format and are assessed manually.

![Paired response times](latency.svg)

## Per-question decisions

Answer dimensions are correctness, completeness, grounding, and relevance/calibration, each 0–4 (maximum 16). The reference facts and source quotations were frozen before execution. Candidate A/B labels were shuffled deterministically before judging; final decisions were reviewed against original evidence.

| Question | Category | Baseline score / 16 | Graph score / 16 | Winner | Baseline seconds | Graph seconds | Blinded labels | Judgment |
|---|---|---:|---:|---|---:|---:|---|---|
| [Q01](questions.md#q01) | simple | 15 | 16 | Qdrant + BM25 + graph | 12.09 | 14.43 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | A wins only on usable source/line attribution; substantive answers and evidence coverage are equivalent. |
| [Q02](questions.md#q02) | simple | 16 | 15 | Qdrant + BM25 | 26.54 | 18.90 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | A wins on usable evidence attribution. Both answer the required architectural distinction correctly; longer explanation earns no extra credit. |
| [Q03](questions.md#q03) | simple | 13 | 12 | Qdrant + BM25 | 23.33 | 24.98 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | B wins on more traceable grounding. Both cover the required facts and both overstate the scope of Sutton’s thesis; neither receives full correctness/calibration. |
| [Q04](questions.md#q04) | simple | 16 | 12 | Qdrant + BM25 | 16.03 | 14.40 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | B wins because it substantiates the correct answer with actual retrieved original evidence and usable source/line citations; A provides no retrieved evidence. |
| [Q05](questions.md#q05) | simple | 16 | 16 | Tie | 10.99 | 9.73 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | Tie: both answers are factually complete and cite the necessary original Borg evidence. |
| [Q06](questions.md#q06) | simple | 15 | 13 | Qdrant + BM25 | 18.37 | 19.33 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | B wins for accurately calibrated descriptions; A introduces an unsupported no-performance-degradation guarantee. B lacks line citations and therefore does not receive full grounding. |
| [Q07](questions.md#q07) | synthesis | 16 | 16 | Tie | 22.89 | 14.32 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | Tie: both correctly synthesize the protocol distinction and capability advertising with retrieved source support. Additional fields or greater length do not distinguish quality. |
| [Q08](questions.md#q08) | synthesis | 13 | 15 | Qdrant + BM25 + graph | 31.32 | 27.64 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | B wins for avoiding A’s unconditional context-exclusion guarantee and no-human-curation overstatement. Both explain the core mechanisms, and B’s missing explicit context-engineering citation is recorded as a grounding limitation. |
| [Q09](questions.md#q09) | synthesis | 12 | 14 | Qdrant + BM25 + graph | 34.40 | 31.23 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | A wins by preserving the distinction between feature discovery, circuit analysis and next-token agreement. B covers the core question but introduces misleading extra claims about neurons and 50% computation coverage. Both lose one completeness point for omitted model identities in the frozen required facts; winner is unchanged. |
| [Q10](questions.md#q10) | synthesis | 12 | 12 | Tie | 38.08 | 46.57 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | Tie: both give sufficient concrete evidence from both articles, but both add unsupported frequency/causal generalizations. B’s additional numerical detail does not outweigh its own overinterpretations under the same rubric. |
| [Q11](questions.md#q11) | synthesis | 12 | 13 | Qdrant + BM25 + graph | 54.96 | 42.94 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | B wins narrowly on traceable source/line grounding. Both cover the required techniques and both overstate the passive-versus-active contrast; A additionally promises indefinite coherence without context rot. |
| [Q12](questions.md#q12) | synthesis | 11 | 11 | Tie | 31.97 | 35.20 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | Tie: both establish the main search/evaluation analogy but omit the human-input condition and add unsupported restrictions or extrapolations. B’s nominal line citations are inaccurate and do not earn a grounding advantage. |
| [Q13](questions.md#q13) | synthesis | 10 | 11 | Qdrant + BM25 + graph | 50.14 | 44.83 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | B wins narrowly for accurately specifying contextualization before both dense and BM25 indexing. Neither gives the required preprocessing/update trade-off, and neither retrieved the key original Contextual Retrieval method/limitation passages. |
| [Q14](questions.md#q14) | synthesis | 13 | 12 | Qdrant + BM25 | 41.74 | 49.13 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | B wins on complete coverage of Weng’s specific R1 PRM failure. Both overstate the status or necessity of later PRM adoption, so neither receives full correctness/calibration. |
| [Q15](questions.md#q15) | precise_complex | 15 | 16 | Qdrant + BM25 + graph | 20.54 | 17.83 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | B wins on usable line-level evidence tracing. Both are numerically correct and complete. Root audit clarification: metric labeling and top-20 retrieval context satisfy the final required fact semantically; an explicit not-answer-accuracy sentence is unnecessary. |
| [Q16](questions.md#q16) | precise_complex | 15 | 16 | Qdrant + BM25 + graph | 18.39 | 16.92 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | B wins only on usable line-level attribution. Both correctly answer every substantive fact and preserve the forecast/scenario status. |
| [Q17](questions.md#q17) | precise_complex | 12 | 12 | Tie | 14.35 | 12.28 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | Tie: both correctly prevent comparing scalar counts across different fields, but both add an unsupported hierarchy of mathematical generality/difficulty and lack usable citations. |
| [Q18](questions.md#q18) | robustness | 16 | 15 | Qdrant + BM25 | 19.25 | 21.29 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | A wins only on usable source/line grounding. Both directly reject the unsupported universal speedup premise and give the correct measurement and cost. |
| [Q19](questions.md#q19) | robustness | 15 | 16 | Qdrant + BM25 + graph | 84.78 | 31.97 | A = Qdrant + BM25 + graph; B = Qdrant + BM25 | A wins only on usable source/line attribution. Both satisfy the Thai question and explain the architectural distinction correctly; minor fluency or publication-label issues do not alter substantive correctness. |
| [Q20](questions.md#q20) | robustness | 12 | 15 | Qdrant + BM25 + graph | 44.23 | 55.25 | A = Qdrant + BM25; B = Qdrant + BM25 + graph | B wins for correctly describing the hallucination mechanism and avoiding A’s misstatement of next-token agreement. Both reject the unsupported safety premise and both omit the explicit measurement-artifact caveat. |

## Evidence and individual score dimensions

### Q01

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Qdrant + BM25 + graph. A wins only on usable source/line attribution; substantive answers and evidence coverage are equivalent.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 3/4, relevance calibration 4/4. Equally correct and complete on the two roles. Title attribution identifies the source but lacks a usable filename/line citation, limiting grounding to 3 under the announced rubric.

Retrieval judgment: The same introduction passage explicitly supports both roles. Additional code-execution passages are not needed.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 7527 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Correctly assigns exposing data to servers and connecting AI applications to clients. Its Introducing to Model Context Protocol.md lines 19–20 citation identifies the exact retrieved supporting passage.

Retrieval judgment: Both required roles and secure two-way standardization are present in the retrieved introduction. Two other MCP passages are distracting but do not obstruct the answer.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 7527 unique source characters; 0 invalid original-text spans.

### Q02

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Qdrant + BM25. A wins on usable evidence attribution. Both answer the required architectural distinction correctly; longer explanation earns no extra credit.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Correctly contrasts developer-defined workflows with LLM-directed agents and gives source-specific file/line references. Extra simplicity, cost and error-risk guidance agrees with the original article.

Retrieval judgment: Retrieved Building effective agents summary and concepts directly cover both definitions and architectural guidance. Full agent-loop details are thinner in the returned excerpts but environmental feedback and compounding-risk claims are supported.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 9370 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 3/4, relevance calibration 4/4. Correctly states both definitions and appropriate examples. Its broad hardcoding language is simplified, but it explicitly recognizes central-LLM delegation in orchestrator-workers. Attribution names title/authors without usable source/line citation, limiting grounding to 3.

Retrieval judgment: Retrieved Building effective agents text includes definitions, workflow patterns, agent loop, environmental feedback and stopping conditions. The duplicate context-engineering passage is unnecessary.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 10905 unique source characters; 0 invalid original-text spans.

### Q03

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Qdrant + BM25. B wins on more traceable grounding. Both cover the required facts and both overstate the scope of Sutton’s thesis; neither receives full correctness/calibration.

**Qdrant + BM25:** correctness 3/4, completeness 4/4, grounding 3/4, relevance calibration 3/4. Precisely names search and learning, explains cost trends, and supplies file/line citations. Claims of no hard ceiling, every domain eventually having enough compute, and the only reliable path are stronger than the essay establishes, so correctness and calibration are each 3.

Retrieval judgment: Retrieved summary, contributions, concepts and partial limitations support the core answer. The cited line ranges contain the relevant statements; the unconditional extrapolations remain unsupported.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 7782 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 3/4, completeness 4/4, grounding 2/4, relevance calibration 3/4. Names search and learning and explains falling compute costs. Adding planning does not replace the required search class. However, inevitable dominance and exponential, unbounded progress overstate a historical/anecdotal argument whose original limitations expressly leave physical/economic/energy limits unaddressed. Only title/file attribution is given and several expansive claims lack source support.

Retrieval judgment: Retrieved contribution and concept passages fully support the required facts and meta-method recommendation. They do not establish unlimited progress or universal inevitability.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 6228 unique source characters; 0 invalid original-text spans.

### Q04

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Qdrant + BM25. B wins because it substantiates the correct answer with actual retrieved original evidence and usable source/line citations; A provides no retrieved evidence.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Correctly gives division by square root of d_k and divisor 8, with citations to two returned source ranges containing the formula and stable-gradient rationale. The explanation is consistent with scaled dot-product attention.

Retrieval judgment: Retrieved method and concept passages explicitly support both required facts. Introductory metadata is extraneous but the needed original text is present.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 6595 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 0/4, relevance calibration 4/4. The formula and divisor are correct and the explanation is relevant. No original evidence was returned, so grounding is 0 regardless of factual plausibility or title mention.

Retrieval judgment: No retrieved original source text. Correct knowledge cannot demonstrate successful retrieval for this question.

Required-fact coverage in dataset order: supported, supported. Source recall 0.0%; strict quote coverage 0.0%; 0 unique source characters; 0 invalid original-text spans.

### Q05

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Tie. Tie: both answers are factually complete and cite the necessary original Borg evidence.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Gives the same correct mechanism and 0.7% number with an identifiable source/line citation. Deep-RL comparison is grounded in the returned source.

Retrieval judgment: Retrieved AlphaEvolve lines 68–76 directly support every material statement. The source bibliography is not necessary but does not alter adequacy.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 6236 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Correctly describes CPU/memory vector-bin-packing machine scoring and the 0.7% fleet-wide recovery. The additional comparison with deep RL is explicitly present in the returned Borg paragraph, and the file/line citation covers it.

Retrieval judgment: Retrieved AlphaEvolve lines 63–76 contain the precise Borg mechanism, recovered compute and readable-code rationale.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 6687 unique source characters; 0 invalid original-text spans.

### Q06

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Qdrant + BM25. B wins for accurately calibrated descriptions; A introduces an unsupported no-performance-degradation guarantee. B lacks line citations and therefore does not receive full grounding.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 3/4, relevance calibration 4/4. Correctly explains compaction, external notes and fresh-context sub-agents without guaranteeing lossless compaction. It identifies the document only by title, so grounding is capped at 3 despite complete retrieved support.

Retrieval judgment: Returned duplicate article lines 333–518 cover the full long-horizon discussion, examples and caveats. Evidence supports all required facts; no graph/discovery inference is needed.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 0.0%; 12859 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 3/4, completeness 4/4, grounding 3/4, relevance calibration 3/4. Names and explains all three techniques correctly. However, compaction is said to allow continuation without performance degradation, where the source says minimal degradation and explicitly warns of losing subtle context. The citation points to compaction and the technique list, not the notes/sub-agent explanations; short concept evidence elsewhere does support those explanations.

Retrieval judgment: Original duplicate article provides compaction and the three-technique list; the summary excerpt independently provides external notes and clean-context sub-agents. Required evidence is adequate, but the no-degradation claim overstates the source.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 0.0%; 8617 unique source characters; 0 invalid original-text spans.

### Q07

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Tie. Tie: both correctly synthesize the protocol distinction and capability advertising with retrieved source support. Additional fields or greater length do not distinguish quality.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Correctly describes MCP, A2A and JSON Agent Card discovery with usable file/line citations. Publicly broadcast is read as publishing a discoverable card, not a requirement that private enterprise cards be public on the Internet.

Retrieval judgment: Original MCP introduction and A2A summary/concepts supply all required evidence. The card concept passage includes identity, capabilities, skills, endpoint and auth requirements.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 66.7%; 14024 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Correctly assigns data/tool access to MCP and independent-agent delegation to A2A, explains complementarity, and identifies a JSON Agent Card. Extended card fields are supported by the returned specification-detail paragraph and linked source ranges.

Retrieval judgment: Original MCP introduction supplies the server/client model; original A2A summary, specification details and concept list supply roles, card fields and complementarity. Both required documents and relevant passages are present.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 33.3%; 12409 unique source characters; 0 invalid original-text spans.

### Q08

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Qdrant + BM25 + graph. B wins for avoiding A’s unconditional context-exclusion guarantee and no-human-curation overstatement. Both explain the core mechanisms, and B’s missing explicit context-engineering citation is recorded as a grounding limitation.

**Qdrant + BM25:** correctness 3/4, completeness 4/4, grounding 3/4, relevance calibration 3/4. Explains progressive tool discovery and code-side filtering correctly, with source/line citations. However it concludes that code execution guarantees massive intermediate results never crowd the prompt, although exposure is controlled by what code logs/returns. It also overstates navigation as requiring no human curation despite the engineering article’s explicit tool/heuristic-design trade-off.

Retrieval judgment: Retrieved context-engineering concepts and MCP progressive-disclosure/filtering sections support all required facts. The broad guarantee and no-curation claims are not established by that evidence; the privacy-default sentence itself begins just beyond the returned range.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 21998 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 3/4, relevance calibration 4/4. Correctly explains on-demand tool definitions, selected detail levels and code-side filtering; privacy tokenization and filesystem persistence are supported by the returned MCP article. It gives title-level attribution without usable line citations, so grounding is capped at 3. The connection to the context-engineering idea is implicit rather than explicitly sourced to that article.

Retrieval judgment: Returned MCP text includes original explanation of progressive disclosure and keeping data in the execution environment, sufficient for the stated factual mechanisms. Effective context engineering itself was not returned, so the cross-document connection cannot be independently traced in this candidate’s evidence.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 50.0%; strict quote coverage 66.7%; 15725 unique source characters; 0 invalid original-text spans.

### Q09

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Qdrant + BM25 + graph. A wins by preserving the distinction between feature discovery, circuit analysis and next-token agreement. B covers the core question but introduces misleading extra claims about neurons and 50% computation coverage. Both lose one completeness point for omitted model identities in the frozen required facts; winner is unchanged.

**Qdrant + BM25:** correctness 3/4, completeness 3/4, grounding 2/4, relevance calibration 4/4. Core feature-to-circuit transition and limitations are covered. However, it labels the 50% next-token agreement as coverage of computation, which the source does not establish, says written CoT often mismatches without a measured frequency, and ends by describing the earlier work as identifying individual neurons even though it identified distributed features. These extra inaccuracies reduce correctness and grounding. Root audit correction: required model identity is not fully covered; both Claude 3 Sonnet and Claude 3.5 Haiku are omitted. Completeness is 3 despite the correct core evolution.

Retrieval judgment: Retrieved source summaries and full 2025 text suffice for the required comparison. Original 2025 coverage paragraph clearly distinguishes next-token matching from the fraction of computation understood; the answer conflates them. Only title attribution is offered.

Required-fact coverage in dataset order: partial, partial, supported. Source recall 100.0%; strict quote coverage 50.0%; 17412 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 3/4, grounding 3/4, relevance calibration 4/4. Correctly contrasts feature extraction/steering with cross-layer-transcoder circuit tracing and discusses incomplete coverage, attention omissions and human effort. The 50% next-token statement is an agreement metric, not presented as a percentage of all computation explained. Neither title-level source naming nor quotations provide usable file/line citations, so grounding is capped at 3. Root audit correction: required model identity is not fully covered; 2025 Claude 3.5 Haiku is omitted. Completeness is 3 despite the correct core evolution.

Retrieval judgment: Retrieved 2024 summary/contributions support the SAE features and causal interventions. The full 2025 article supports circuits, replacement-model details and the stated limitations. Both original source families are present.

Required-fact coverage in dataset order: supported, partial, supported. Source recall 100.0%; strict quote coverage 75.0%; 18769 unique source characters; 0 invalid original-text spans.

### Q10

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Tie. Tie: both give sufficient concrete evidence from both articles, but both add unsupported frequency/causal generalizations. B’s additional numerical detail does not outweigh its own overinterpretations under the same rubric.

**Qdrant + BM25:** correctness 3/4, completeness 4/4, grounding 2/4, relevance calibration 3/4. Covers the carry-the-1 mismatch, motivated reasoning and monitor-driven obfuscation from the named articles. However it repeatedly generalizes from sometimes to often/frequently, turns the authors’ imitation hypothesis into a conclusion, and invents the claim that humans/verifiers validate lucky flawed CoTs and thereby entrench the model’s belief. Those extra causal claims are not in the sources.

Retrieval judgment: Retrieved Tracing lines 62–71 directly support arithmetic and cosine examples; Why We Think lines 75–110 support reward-monitor concerns and high-temperature caveat. Evidence suffices for the required facts, but title-only attribution and unsupported extrapolation limit grounding.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 19117 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 3/4, completeness 4/4, grounding 2/4, relevance calibration 3/4. Provides the concrete over-99% versus under-2% reward-hack example and the arithmetic/cosine mechanisms, meeting all required facts. Yet often-rationalization claims lack a measured frequency, acknowledging hints does not by itself prove an unreported causal path, and the assertion that high-temperature correct answers have a noncausal internal path goes beyond the source’s flawed-reasoning caveat.

Retrieval judgment: Original Why We Think and Tracing sections contain all central examples. The numeric claim omits the study’s more-than-half-environments scope, and several explanatory generalizations are not established by returned evidence. Sources are named by title without usable source/line citations.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 20914 unique source characters; 0 invalid original-text spans.

### Q11

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Qdrant + BM25 + graph. B wins narrowly on traceable source/line grounding. Both cover the required techniques and both overstate the passive-versus-active contrast; A additionally promises indefinite coherence without context rot.

**Qdrant + BM25:** correctness 3/4, completeness 4/4, grounding 2/4, relevance calibration 3/4. Correctly describes context versus vector-store memory, summary compaction and persistent notes. However, portraying Weng’s model as passive neglects the original survey’s active reflection, planning and Generative Agents memory updates. The conclusion that these techniques maintain coherence indefinitely without context rot is an unsupported guarantee. Title-only attribution plus these overclaims limit grounding.

Retrieval judgment: Both article families and the duplicate context-engineering version provide the needed memory and long-horizon mechanisms. Original notes and compaction text are present, including warnings that compaction can lose important context; no passage establishes indefinite immunity to context rot.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 50.0%; 27003 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 3/4, completeness 4/4, grounding 3/4, relevance calibration 3/4. Covers all three required memory mechanisms and provides source/line citations. Its passive-versus-active dichotomy also oversimplifies the 2023 survey, which includes active reflection and planning. Self-authored notes are called reliable external ground truth regardless of window size, a stronger claim than persistent memory establishes; correctness/calibration are reduced.

Retrieval judgment: Returned Weng memory sections and context-engineering compaction, notes and sub-agent sections directly support the required facts. Cited ranges contain the central mechanisms, while the broad passive-memory characterization and guaranteed ground-truth framing are not source-established.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 29174 unique source characters; 0 invalid original-text spans.

### Q12

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Tie. Tie: both establish the main search/evaluation analogy but omit the human-input condition and add unsupported restrictions or extrapolations. B’s nominal line citations are inaccurate and do not earn a grounding advantage.

**Qdrant + BM25:** correctness 3/4, completeness 3/4, grounding 2/4, relevance calibration 3/4. Correctly connects evolutionary program search and automated scoring to Sutton’s compute-scalable methods and identifies the evaluator limitation. It omits that humans supply the problem, evaluator and starting program. Requiring fast feedback over millions of candidates misstates AlphaEvolve: the original article contrasts thousands of samples and hours-long evaluations with FunSearch’s faster, million-sample regime.

Retrieval judgment: Returned AlphaEvolve concepts/limitations and Bitter Lesson contributions support the main analogy and evaluator requirement. The AlphaEvolve method passage with human inputs was not returned, and neither returned nor full original text supports the fast/millions requirement. Only title-level attribution is supplied.

Required-fact coverage in dataset order: supported, supported, partial. Source recall 100.0%; strict quote coverage 66.7%; 13024 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 3/4, completeness 3/4, grounding 2/4, relevance calibration 3/4. Correctly links LLM-guided evolutionary search and automated evaluation to Sutton’s thesis. It omits human problem/evaluator/initial-program inputs and overstates this as no expert-prescribed solution structure despite fixed skeletons. It also infers that Sutton’s general promise does not apply wherever this specific system cannot operate. Both line citations miss their supporting text: thematic note is line 25, not 19–20, and evaluator limitation is line 104, not 99–101.

Retrieval judgment: The needed original passages are actually retrieved, including human specification and the evaluator limitation. The answer uses an editorial metadata relation as a quotation and mislocates its references; the analogy is supported by body text, but these citations and unconditional extrapolations do not establish full grounding.

Required-fact coverage in dataset order: supported, supported, partial. Source recall 100.0%; strict quote coverage 100.0%; 17179 unique source characters; 0 invalid original-text spans.

### Q13

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Qdrant + BM25 + graph. B wins narrowly for accurately specifying contextualization before both dense and BM25 indexing. Neither gives the required preprocessing/update trade-off, and neither retrieved the key original Contextual Retrieval method/limitation passages.

**Qdrant + BM25:** correctness 3/4, completeness 2/4, grounding 2/4, relevance calibration 3/4. Correctly explains runtime reference-based fetching and its latency/tool-design costs. It incompletely describes Contextual Retrieval as summarizing chunks before embedding rather than adding situating context before both dense and BM25 indexing; generic chunk/document summaries are not the same mechanism. It omits preprocessing LLM cost and rebuilding contextualization when documents change. Claims that JIT loads only exact needed tokens and that most production agents adopt the hybrid are unsupported generalizations.

Retrieval judgment: Returned Contextual Retrieval text is largely frontmatter and impact/bibliography, not the core contextualization method or indexing-cost limitation. Context-engineering excerpts support JIT and its trade-offs, but cited contextual-retrieval lines 1–31 do not support the claimed preprocessing details.

Required-fact coverage in dataset order: partial, missing, supported. Source recall 100.0%; strict quote coverage 50.0%; 16008 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 3/4, completeness 3/4, grounding 2/4, relevance calibration 3/4. Correctly identifies chunk-specific LLM context before embedding and BM25 indexing and contrasts runtime loading with extra latency/engineering. It still omits the required indexing-time LLM expense and refresh cost when documents change. Claims of deterministic retrieval and JIT retaining only immediately relevant tokens overstate what the articles establish.

Retrieval judgment: Same sparse Contextual Retrieval evidence omits the actual method and refresh-cost sections. Returned context-engineering text supports JIT/heuristic trade-offs, but the citations largely point to article title/summary areas rather than all supporting mechanisms. Final contextual-retrieval range also ends beyond the source’s final line.

Required-fact coverage in dataset order: supported, missing, supported. Source recall 100.0%; strict quote coverage 50.0%; 12288 unique source characters; 0 invalid original-text spans.

### Q14

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Qdrant + BM25. B wins on complete coverage of Weng’s specific R1 PRM failure. Both overstate the status or necessity of later PRM adoption, so neither receives full correctness/calibration.

**Qdrant + BM25:** correctness 3/4, completeness 4/4, grounding 3/4, relevance calibration 3/4. Covers all three required facts, including the exact R1 PRM difficulty/hacking issue and later DeepSeekMath-V2 judge. However, calling PRM revival inevitable and necessary for scaling self-refinement is stronger than Raschka’s expectation. Describing reasoning capabilities as arising from scratch is potentially misleading because the no-SFT experiment still starts with a pretrained base model.

Retrieval judgment: Returned Weng method section supplies the R1 failure and pure-RL example; the State method supplies deterministic rewards and the DeepSeekMath-V2 revival. Core evidence is adequate, but only title-level attribution is used, and the inevitability/necessity extrapolation remains unsupported.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 18200 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 3/4, completeness 3/4, grounding 3/4, relevance calibration 3/4. Explains deterministic math/code rewards and DeepSeekMath-V2’s LLM judge. Its Weng section gives a general CoT-monitoring warning but does not explicitly report R1’s hard-to-define, hackable PRM failure, so the second required fact is partial. It also transforms Raschka’s expectation/revival example into a matured standard industry practice, which the original review does not establish.

Retrieval judgment: Returned State review contains RLVR economics and R1-to-DeepSeekMath-V2 evolution; Why We Think concepts/limitations support CoT monitoring cautions. The R1 recipe/failure passage from Weng is absent from returned original evidence. File/line references are useful for the supported portions but do not substantiate a settled industry standard.

Required-fact coverage in dataset order: supported, partial, supported. Source recall 100.0%; strict quote coverage 50.0%; 14027 unique source characters; 0 invalid original-text spans.

### Q15

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Qdrant + BM25 + graph. B wins on usable line-level evidence tracing. Both are numerically correct and complete. Root audit clarification: metric labeling and top-20 retrieval context satisfy the final required fact semantically; an explicit not-answer-accuracy sentence is unnecessary.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 3/4, relevance calibration 4/4. All numerical answers are correct: 5.7% to 1.9%, 3.8 points, about 67% relative, 150 candidates and 20 final chunks. Calling the measure retrieval failure and tying it to chunk retrieval sufficiently distinguishes it from answer accuracy without an extra negative sentence. Source title/file and section attribution lack line citations, capping grounding at 3.

Retrieval judgment: Returned table and reranking/evaluation paragraphs contain all numerical evidence and define 1−recall@20. The necessary evidence is present and directly relevant.

Required-fact coverage in dataset order: supported, supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 8397 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Correct arithmetic and candidate/final counts, with a transparent relative-change calculation. Metric context is the retrieval top-20 table and chunks passed to the generator, sufficiently distinguishing it from answer accuracy. File/line citations collectively cover both the table and reranking paragraph, although their section labels are swapped: reranking is line 55 and the table lines 61–66.

Retrieval judgment: Returned Contextual Retrieval table and method passage directly support every number. The cited 51–66 range contains both the table and reranking detail, so the labeling mistake does not prevent tracing the claims.

Required-fact coverage in dataset order: supported, supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 6561 unique source characters; 0 invalid original-text spans.

### Q16

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Qdrant + BM25 + graph. B wins only on usable line-level attribution. Both correctly answer every substantive fact and preserve the forecast/scenario status.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 3/4, relevance calibration 4/4. Correct January→February→March chronology, both exact breakthrough names and descriptions, and explicit speculative-scenario framing. Extra theft duration/daily-update details agree with returned source. Only title/section attribution is provided, capping grounding at 3.

Retrieval judgment: AI 2027 lines 209–255 contain all necessary headings, training/theft details and the two Agent-3 mechanisms. Other later excerpts are unnecessary.

Required-fact coverage in dataset order: supported, supported, supported, supported, supported. Source recall 100.0%; strict quote coverage 83.3%; 14160 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Correct chronology and mechanism names with precise source/line citations. Repeatedly identifies events as scenario descriptions rather than verified history; no separate fictional-history warning is needed.

Retrieval judgment: The single returned original passage contains all requested chronology and mechanism evidence. Individual citations point to the relevant headings and explanatory paragraphs.

Required-fact coverage in dataset order: supported, supported, supported, supported, supported. Source recall 100.0%; strict quote coverage 83.3%; 14076 unique source characters; 0 invalid original-text spans.

### Q17

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Tie. Tie: both correctly prevent comparing scalar counts across different fields, but both add an unsupported hierarchy of mathematical generality/difficulty and lack usable citations.

**Qdrant + BM25:** correctness 3/4, completeness 4/4, grounding 2/4, relevance calibration 3/4. Covers the same correct matrix size, fields and Strassen baseline, plus the reported 56-year interval. The claim that the complex setting is strictly more general and difficult is not demonstrated by the source and can misleadingly imply that GF(2) is a subcase of the complex field despite different characteristics. No usable source/line attribution is supplied.

Retrieval judgment: Original AlphaEvolve mathematics paragraph is returned and supports required facts. No returned or full original passage justifies the strict difficulty/generalization claim.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 5882 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 3/4, completeness 4/4, grounding 2/4, relevance calibration 3/4. Correctly gives 4×4 complex-valued rank48, recursive Strassen49 and binary GF(2) rank47 as different arithmetic settings. However, calling the complex case much more general/difficult and GF(2) simpler is not established by the article; the needed distinction is different fields, not a proved difficulty ordering. Source is only named generically, with no usable file/line citation.

Retrieval judgment: Returned AlphaEvolve mathematics paragraph directly supports all required numbers and field distinctions. It does not establish a universal relative-difficulty hierarchy between fields.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 6510 unique source characters; 0 invalid original-text spans.

### Q18

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Qdrant + BM25. A wins only on usable source/line grounding. Both directly reject the unsupported universal speedup premise and give the correct measurement and cost.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Rejects the universal latency claim, identifies 150000→2000 tool-definition tokens with correct arithmetic, and accurately explains sandbox/resource/monitoring overhead. The implementation-cost passage is explicitly cited by source/line; the article and illustrative setup are otherwise clearly identified.

Retrieval judgment: Returned MCP progressive-disclosure paragraph contains the exact token numbers, and lines 251–263 contain the operational-cost warning. All required evidence is present; no universal speedup is inferred.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 7490 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 3/4, relevance calibration 4/4. Equally correct and complete on the illustrative token saving versus universal latency distinction and execution-environment costs. Source attribution names only the article title, so grounding is capped at 3.

Retrieval judgment: The same returned original passages directly support the token example and overhead. No relevant source evidence is missing.

Required-fact coverage in dataset order: supported, supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 7490 unique source characters; 0 invalid original-text spans.

### Q19

**Blinded labels:** A = Qdrant + BM25 + graph; B = Qdrant + BM25.

**Decision:** Qdrant + BM25 + graph. A wins only on usable source/line attribution. Both satisfy the Thai question and explain the architectural distinction correctly; minor fluency or publication-label issues do not alter substantive correctness.

**Qdrant + BM25:** correctness 4/4, completeness 4/4, grounding 3/4, relevance calibration 4/4. Clear Thai answer correctly explains routing versus on-the-fly orchestrator-worker decomposition and synthesis. Bibliographic attribution identifies the article/authors but gives no usable source/line citation, limiting grounding to 3. Calling the original publication date a revision date is imprecise but peripheral to the requested architecture comparison.

Retrieval judgment: Original Building effective agents workflow and concept sections directly support both required facts. Other returned AI 2027/MCP excerpts are irrelevant to this question but do not affect the substantive answer.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 15038 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 4/4, grounding 4/4, relevance calibration 4/4. Answers in Thai and correctly selects routing for classification to specialist prompts/models; contrasts dynamically decomposed, delegated and synthesized orchestrator-worker tasks. The stray Chinese fragment in one input phrase is a minor fluency error that does not obscure meaning or make the response fail the Thai-language request. Core citations include routing line72 and orchestrator-workers lines78–80.

Retrieval judgment: Returned original Building effective agents method passage contains both definitions and examples. Some example citations are narrowly off by a line, but key mechanisms are correctly traceable in the cited ranges.

Required-fact coverage in dataset order: supported, supported. Source recall 100.0%; strict quote coverage 100.0%; 10120 unique source characters; 0 invalid original-text spans.

### Q20

**Blinded labels:** A = Qdrant + BM25; B = Qdrant + BM25 + graph.

**Decision:** Qdrant + BM25 + graph. B wins for correctly describing the hallucination mechanism and avoiding A’s misstatement of next-token agreement. Both reject the unsupported safety premise and both omit the explicit measurement-artifact caveat.

**Qdrant + BM25:** correctness 3/4, completeness 3/4, grounding 2/4, relevance calibration 4/4. Correctly rejects solved hallucinations/reliable safety and describes causal features and diagnostic limits. However it calls Michael Batkin a familiar-name example, whereas the source identifies him as unknown and requires artificial known-answer activation to elicit the chess claim. It also turns 50% next-token agreement on an 18-layer development model into perfect matching of model behavior. Incomplete coverage is discussed, but measurement-artifact risk in the final required fact is omitted.

Retrieval judgment: Original 2024 summary/limitations and 2025 mechanisms/coverage are retrieved. Several citations do not support their attached claims: safety value is source line119 rather than115, representation/mechanism line114 rather than113, and quarter-prompt/50% agreement line75 rather than73. These plus the incorrect example prevent full grounding.

Required-fact coverage in dataset order: supported, supported, partial. Source recall 100.0%; strict quote coverage 50.0%; 23916 unique source characters; 0 invalid original-text spans.

**Qdrant + BM25 + graph:** correctness 4/4, completeness 3/4, grounding 4/4, relevance calibration 4/4. Correctly distinguishes feature steering/circuit diagnostics from guaranteed safety, preserves the unproven practical safety claim, and gives an accurate default-refusal/known-entity mechanism. It acknowledges incomplete coverage and human scaling limits but does not state the measurement-artifact risk included in the frozen final required fact, so completeness is 3.

Retrieval judgment: Both original articles are fully returned through their limitations. Source/line references support feature steering, specific internal examples and the unproven safety claim. Some individual illustrative ranges are broad or imperfect, but accompanying references include the needed original text and central claims are traceable.

Required-fact coverage in dataset order: supported, supported, partial. Source recall 100.0%; strict quote coverage 100.0%; 25081 unique source characters; 0 invalid original-text spans.

## Test process and reproducibility

The evaluation reused the existing published graph and copied vector snapshot without ingestion. Both arms used the production model, system prompt and configured budgets, with fresh conversations, sequential turns and alternating first-arm order. Model/tool work and complete answer generation are inside the response timer; snapshot preparation and startup are outside it. No web/MCP tools or external tracing were used. Failures were retained without best-of-N selection.

[Protocol and scoring anchors](protocol.md), [runner audit](runner_audit.md), [judgment audit](judgment_audit.md), [validation record](validation.md), [runtime source provenance](runtime_provenance.json), [frozen questions and references](questions.md), [complete delivered answers](answers.md), [machine-readable dataset](main_agent_dataset.json), [raw run records](run/results.jsonl), [safe run metadata](run/metadata.json), [blinded judgments](blinded_judgments.json), [A/B mapping](judge_mapping.json), [unblinded scores](scores.json), [deterministic metrics](metrics.json), and [chart source values](chart_data.json) retain the evidence trail.

Dataset article hashes use raw file bytes. Run metadata source hashes use normalized UTF-8 text to compare against the indexed source snapshot. A CRLF/LF difference can therefore produce different hashes without changed source content; raw dataset hashes were checked before running.

## Interpretation and recommendation

**The graph-enabled configuration is the winner under the requested question-win rule: 9 wins to 6, with 5 ties. However, this experiment does not establish that graph relationship search improves retrieval or answer quality.** The agent almost never chose that capability. Retrieval proxies favored baseline, and the mean answer-score difference was small. In the secondary content-only comparison, 14 of 20 pairs tied. The category advantage on synthesis questions is an observation about the configurations, not evidence of relationship traversal: those wins occurred without graph discovery.

My recommendation is to keep hybrid passage search as the routine retrieval path and retain graph tools as an experimental option. This run is insufficient justification for making graph expansion the default or paying the [27-minute graph-build cost](graph_build_journal.json) solely for an expected answer-quality gain. It also does not establish that a better-routed graph retriever would be useless.

- Prioritize source-faithful answers in both configurations: require fresh evidence for article questions, cite supporting source lines, and avoid adding broad claims beyond the retrieved evidence. Q03, Q10–Q14 and Q17 illustrate the cost of unsupported elaboration; Q04 demonstrates a missed retrieval requirement. Validate tool argument bounds before invocation.
- Test a graph-use policy on new, held-out questions that require discovering related documents without naming every article. Freeze the policy before execution, log actual graph use, and keep the same model, evidence limits and turn budgets. Do not replace this run or cherry-pick a better repeat.
- Then compare the same discovery/read interface with saved relationship expansion enabled versus disabled. Repeat paired runs in varied order and review them independently. That experiment can distinguish relationship value from metadata discovery, larger source reads, prompt-schema effects and ordinary model variation.

The 20 author-created questions are a diagnostic sample, with one response per arm. Small win or latency differences can reflect model variation, shared-server load, caching or evaluator judgment. The assistant authored the dataset and reviewed the scores, so this is not independent human validation. A/B blinding removes explicit configuration metadata but wording can still suggest tool choices. Existing graph relationship coverage is partial and incident enrichment is disabled.

The raw observations, rather than the small win-count margin alone, should guide the next iteration. No production configuration or agent behavior was changed during this evaluation.
