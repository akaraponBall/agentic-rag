# Dataset-only validation

The static validation command is:

```bash
uv run --no-sync python docs/evaluation/relationships-v1/validate.py
```

The check validates these properties without loading application code:

- Exactly 20 distinct IDs/questions, with the planned category counts and recorded language counts; no literal duplicate of an old pilot question.
- All 16 source files have matching raw SHA256 and application-compatible normalized revision hashes; the corpus manifest hash matches.
- Every evidence span exactly matches its original body, character bounds and one-based line bounds; no frontmatter endpoint evidence.
- Every fact resolves to evidence, every required source contributes fact evidence, and every relationship has evidence from both distinct source families.
- R15–R17 each have three distinct source families and two connected links; duplicate renditions cannot count as hops.
- Each case declares at most one seed source, remains unassigned for splitting, and has unaudited/null graph diagnostics.
- Local Markdown links and the artifact checksums resolve and match.

Recorded result: **PASS — 20 cases, 51 exact body spans, 16 source hashes/revisions, three connected three-source chains, local links and artifact checksums.** Whitespace/diff checks also passed for the new artifacts. No pre-existing tracked file was changed.

Author review checked the question text for disclosure of multiple article names, the requested unique source contributions, scope of inferred connections and distinctions between measured claims, advice and speculation. This is not independent label approval. In particular, a static span match proves literal provenance, not entailment or evidence sufficiency.

No benchmark/model/retrieval run, graph coverage audit or runtime application test was performed. Runtime tests are unnecessary for these data/documentation artifacts and the standalone offline validator; no application behavior changed. The old pilot, source corpus and plan were preserved. The checksum file freezes this dataset handoff, not human approval or experiment readiness.

## Temporal-readiness follow-up

The [temporal assessment](temporal_source_assessment.md) records the dataset's limitation: no current case requires a cross-document history with publication admission. The user selected real sources only and retention of v1. Ten linked primary source pages were inspected to identify candidate version, incident/remediation and policy histories. These are not frozen corpus additions or gold temporal labels. The 20 existing questions, answers, evidence and source hashes are unchanged.

The README now links this assessment and explicitly marks temporal evaluation as not ready. The controlled traversal and natural-selection phases are requirements for later implementation, not implemented test enforcement. Static validation and whitespace checks were repeated after these documentation changes and checksum refresh. No experiment was run.
