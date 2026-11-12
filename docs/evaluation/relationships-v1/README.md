# Document relationship dataset v1

[20 questions and reference answers](questions.md) · [Machine-readable dataset](dataset.json) · [Labeling notes](labeling_notes.md) · [Validation record](validation.md)

**Temporal evaluation readiness: not ready.** These cases test conceptual document relationships; they do not require cross-document histories with publication cutoffs. They cannot force graph use or guarantee a graph advantage. The [temporal source assessment](temporal_source_assessment.md) identifies real dated sources needed for a separate temporal set and specifies a controlled traversal diagnostic separately from natural agent tool choice. The existing 20 questions and gold facts are retained.

This is the dataset-only deliverable from the [relationship evaluation plan](../../graph_relationship_evaluation_plan.md). It uses the existing article corpus to test discovery of additional sources, supported relationship meanings, qualifications and bounded chains. The earlier [20-question pilot](../dataset_notes.md) and its results are unchanged. No agent answers, model calls, retrieval experiment, graph audit, ingestion or database rebuild were performed while creating this dataset.

| Category | Count | Cases |
| --- | ---: | --- |
| Direct lookup controls | 3 | R01–R03 |
| Related-source discovery | 6 | R04–R09 |
| Qualification and limitations | 5 | R10–R14 |
| Bounded relationship chains | 3 | R15–R17 |
| Distractors and unsupported connections | 3 | R18–R20 |

The set contains 9 English, 6 Thai and 5 mixed-language questions. Each relationship question reveals at most one named starting article. R15–R17 require three distinct intellectual sources and two labeled connections. Two renditions of the context-engineering article count as one source.

Only `cases[].question` belongs in the answering agent's input. Reference answers, source lists, facts, endpoint evidence, forbidden inferences and lineage are evaluator metadata. Reference wording is not an exact-match target. Thai and mixed-language prompts should receive an appropriate Thai or mixed-language explanation; citing English originals is legitimate.

The labels are frozen before any new agent runs or saved-edge inspection, but are **assistant-authored review candidates**, not independently approved ground truth. Review [the source contributions, connections and evidence](questions.md), especially whether every requested source supplies a necessary fact. Record corrections as a new dataset version and refresh checksums before running. No held-out split has been assigned: the old questions and plan examples influenced this version, and source families overlap heavily. See [labeling notes](labeling_notes.md) before claiming held-out results.

This schema deliberately includes relationship annotations the old pilot runner does not understand. It is not ready for a fair edge-isolation experiment merely by passing its path to that runner. Shared read/discovery access, edge-on/off isolation, evidence budgets and trace attribution remain the separate implementation gates in the plan. This deliverable does not set or authorize execution budgets or repetitions.

Run the offline artifact check from the repository root:

```bash
uv run --no-sync python docs/evaluation/relationships-v1/validate.py
```

The validator reads local files and checks dataset structure, quotes, hashes and links. It does not load the application, contact model/services, inspect saved edges or run the benchmark.
