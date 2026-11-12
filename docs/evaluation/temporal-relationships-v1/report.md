# Temporal relationship configuration evaluation v1

**Exploratory, single paired run; assistant-authored development references and same-deployment model judge.**

**Finding: this run does not demonstrate a useful graph advantage.** The audited scores favor baseline on question wins, with nearly equal mean scores. The new temporal cases mostly tie. Keep passage retrieval as the default on this corpus; graph enrichment has not yet justified its added runtime token use through demonstrated edge-derived answers.

This tests natural tool choice with the current available configurations. It does not test whether enforced traversal or a matched-interface edge-on/off experiment could help. The sources explicitly cross-reference their histories, making hybrid retrieval competitive. No statistical superiority or general failure of graphs is established.

32 questions on the frozen 40-document corpus: 20 original relationship cases plus 12 new temporal questions. No ingestion or production-state mutation. See [questions and references](questions.md), [protocol](protocol.md), [runtime metadata](run/metadata.json), [raw answers and tool traces](run/results.jsonl), [blinded judgments](judgments.jsonl), [scores](scores.json), and [retrieval metrics](metrics.json).

| Subset | Baseline wins | Graph wins | Ties | Baseline mean /8 | Graph mean /8 |
| --- | ---: | ---: | ---: | ---: | ---: |
| all | 7 | 4 | 21 | 7.28 | 7.26 |
| original | 5 | 3 | 12 | 6.92 | 6.93 |
| temporal | 2 | 1 | 9 | 7.89 | 7.81 |

Correctness-only win counts (excluding grounding and calibration): {"all": {"tie": 23, "graph": 4, "baseline": 5}, "original": {"tie": 13, "graph": 3, "baseline": 4}, "temporal": {"tie": 10, "graph": 1, "baseline": 1}}.

| Arm | Completed | Mean seconds | Median seconds | Total tokens | Required-source recall | Relationship payloads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 31/32 | 50.41 | 39.42 | 752942 | 95.1% | 0 |
| graph | 32/32 | 51.03 | 31.75 | 1280316 | 90.1% | 3 |

Tool counts: {"baseline": {"search_articles": 63, "read_article_chunk": 17}, "graph": {"search_document_graph": 14, "search_articles": 58, "read_document": 15, "read_article_chunk": 12}}.

Scores are normalized factual coverage (0–4), grounding (0–2), and calibration/scope (0–2). Equal totals tie; failed turns score zero. Raw fact-level judgments and rationales are retained. Source recall measures retrieved originals, not semantic evidence sufficiency. Quote coverage uses broad frozen supporting paragraphs and is a strict diagnostic only.

| Question | Baseline /8 | Graph /8 | Winner |
| --- | ---: | ---: | --- |
| R01 | 8.00 | 8.00 | tie |
| R02 | 8.00 | 8.00 | tie |
| R03 | 8.00 | 8.00 | tie |
| R04 | 8.00 | 6.00 | baseline |
| R05 | 4.67 | 8.00 | graph |
| R06 | 7.00 | 7.00 | tie |
| R07 | 8.00 | 8.00 | tie |
| R08 | 8.00 | 6.33 | baseline |
| R09 | 8.00 | 8.00 | tie |
| R10 | 4.00 | 4.00 | tie |
| R11 | 6.67 | 6.67 | tie |
| R12 | 8.00 | 8.00 | tie |
| R13 | 0.00 | 8.00 | graph |
| R14 | 8.00 | 8.00 | tie |
| R15 | 8.00 | 7.60 | baseline |
| R16 | 8.00 | 6.50 | baseline |
| R17 | 8.00 | 0.00 | baseline |
| R18 | 7.00 | 7.00 | tie |
| R19 | 8.00 | 8.00 | tie |
| R20 | 5.00 | 7.50 | graph |
| T01 | 8.00 | 8.00 | tie |
| T02 | 7.33 | 7.33 | tie |
| T03 | 8.00 | 7.00 | baseline |
| T04 | 8.00 | 8.00 | tie |
| T05 | 8.00 | 8.00 | tie |
| T06 | 8.00 | 8.00 | tie |
| T07 | 7.33 | 8.00 | graph |
| T08 | 8.00 | 8.00 | tie |
| T09 | 8.00 | 8.00 | tie |
| T10 | 8.00 | 8.00 | tie |
| T11 | 8.00 | 8.00 | tie |
| T12 | 8.00 | 7.33 | baseline |

This compares two tool bundles. Additional document reading, metadata, tool schemas, source volume and sampling can affect scores. It does not isolate saved-edge causality. Temporal questions explicitly specify cutoffs where needed; baseline lacks the same discovery publication filter, and cumulative evidence volume is observed rather than matched. Incident enrichment remains off. References were frozen before runs, but source families overlap, synthetic histories are explicit, and no independent reviewer or held-out generalization claim applies. One repetition cannot establish stable superiority. Optional tracing export was disabled; local audit artifacts are the record.

The graph arm used 1,280,316 reported tokens versus 752,942 for baseline (70.0% more); these are runtime usage totals, not monetary costs or build costs. Overall mean latency includes the failed baseline request; baseline completed-turn mean was 43.57 seconds. One R13 baseline APITimeoutError counts as zero, while graph completed it. Excluding that failed pair leaves baseline 7 wins, graph 3 wins and 21 ties under the audited rubric.

The [source-label coverage check](graph_coverage.json) found 12 of 16 intended synthetic links with the expected direction and kind. This is structural label agreement, not semantic precision. The [graph-use audit](graph_use_audit.json) found only three turns exposing saved relationships: R12 (AlphaEvolve–A2A), R14 (AlphaEvolve–context engineering), and T01 (two HarborSync documents during a Northstar query). No exposed pair had both endpoint originals retrieved. These observed links do not substantiate a useful edge-to-source-to-claim path. No get_document_relationships or incident-tool calls occurred.

Concrete temporal errors: baseline T07 conflated the July 1 00:00 effective time with the 22:00 restricted-hour start; graph T12 incorrectly moved independent sign-off from October 11 to October 12. T03 favored baseline on grounding. The temporal correctness-only comparison is one win each and ten ties. Graph T01 supplied date-only known_by despite an instant cutoff and saw a later notice; its primary historical answer correctly excluded later findings. Treat this as answer-level cutoff compliance, not retrieval-level temporal isolation.

The raw model judge gave baseline 6 wins, graph 4 wins and 22 ties. An [explicit author audit](judgment_audit.json) corrected R04 candidate A: an unsupported MCP date and placeholder citation text reduce grounding and calibration from 2 to 1. This produces the audited 7–4–21 result above; the raw 32 judgments remain untouched. Author review was unblinded and not independent. T07, T12 and the unsupported no-tool R17 graph answer were checked against originals. The judge is lenient and remaining scores are exploratory; the correctness-only sensitivity and concrete errors should carry more weight than hundredths in mean score.

Reproduce source validation with `uv run --no-sync python docs/evaluation/temporal-relationships-v1/validate.py`. Run collection with `uv run --no-sync python -m evaluations.main_agent_comparison --dataset docs/evaluation/temporal-relationships-v1/dataset.json --output <new-directory>`. The judge, report and audit helper modules currently target this v1 directory. Do not overwrite frozen run artifacts. Runtime code was unchanged during answer collection; recorded hashes and graph identity are included alongside the report.
