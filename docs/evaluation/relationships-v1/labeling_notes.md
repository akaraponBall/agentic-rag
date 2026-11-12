# Source labeling notes

The [plan](../../graph_relationship_evaluation_plan.md) specifies the distribution and labels used in [dataset.json](dataset.json). User authorization in this session is limited to producing another dataset; the plan's historical “no new dataset authorized by this document” status does not override that request. The plan and old pilot remain unchanged.

## Source-first inventory and authority

The author inspected local originals and the old pilot's findings before composing these questions. New answers from either arm and saved graph edges were not inspected. The corpus contains 16 Markdown files representing 15 intellectual sources. Fourteen distinct files supply primary evidence here; `state-of-llms-2025.md` supplies no required fact, and the full context-engineering rendition is an acceptable equivalent rather than an additional source.

| Connection family | Necessary contributions | Cases |
| --- | --- | --- |
| Tool access and peer delegation | MCP client/server data roles; A2A Agent Cards, tasks and complementary scope | R04, R19 |
| Memory and retrieval | External vector memory; chunk-identity repair; deliberate task-state notes | R05, R15 |
| Tool interface design | Absolute-path mistake-proofing; on-demand schema loading and execution overhead | R06 |
| Feature representation and mechanism | Unmapped feature interactions; circuit hypotheses and interventions | R07, R17 |
| Feedback and verification | Intrinsic revision failures; evaluator-scored program search | R08 |
| Attention and long context | Q/K/V aggregation; attention scarcity and gradual context rot | R09 |
| Full-context loading | Small-corpus/caching proposal; relevance and runtime exploration trade-offs | R10 |
| Visible plans and faithful computation | Transparency recommendation; specific arithmetic explanation mismatch | R11 |
| Evaluator validity | AlphaEvolve's automatic-checking boundary; expert/LLM disagreement on ChemCrow | R12 |
| Scaling scope | Long-run search/learning thesis; limits on test-time capability substitution | R13 |
| Exposure and retention | Execution intermediates outside context; compaction losing subtle context | R14 |
| Program search and deployment | Scaling principle; human-specified evaluator/program; broader-system human review | R16 |
| Forecast versus measurement | Fictional AI-R&D scenario; measured kernel improvement and months-long feedback | R18 |
| Explanatory evidence types | Attention illustration without faithfulness evaluation; intervention-validated causal hypotheses | R20 |

Every required fact refers to exact body evidence, and each connection carries source-pair, direction/meaning, epistemic basis and endpoint evidence IDs. The shared evidence inventory contains full literal spans with source path, normalized character offsets and line numbers. A shared span may support multiple cases; that reuse is visible rather than independent corroboration. Some long lines include more context than the particular required fact. They are source text, not a prescribed quantity of retrieval output.

For each case, `source_contributions` identifies why one source alone is incomplete. The reference must distinguish complementary advice from contradiction, illustration from causal influence, and a scenario from an observed event. R04/R19 deliberately require the original MCP client/server roles as well as A2A-specific evidence: the latter article's general MCP comparison alone must not satisfy every required fact. Likewise R11 requires the actual practitioner recommendation, not only the mechanistic counterexample. In R12 the survey supplies the expert/LLM disagreement while AlphaEvolve supplies its own evaluator boundary.

Most cross-source connections are **reasoned inferences by the dataset author**, not edges explicitly claimed by either article. R04 and R19 include A2A's explicit complementary positioning, verified against the original MCP description. Direction strings describe the interpretive relationship, not stored edge kinds or a claim about historical influence. Negative cases still label a real thematic/complementary relationship; their forbidden correction, causation and equivalence claims are not positive gold edges.

Alternative wording and other original passages supporting the same required facts receive equal credit. Sources listed as distractors are task-specific explanations, not globally irrelevant documents. The lists of alternatives are not exhaustive; a reviewer must assess unexpected evidence before marking it wrong. Substitution cannot erase a unique required contribution. The two context-engineering renditions are interchangeable where body evidence is equivalent, never two independent sources or an extra hop.

## Revisions, dates and selectors

`corpus` freezes all 16 file hashes using raw bytes and also records `document_revision` as SHA256 of `utf-8-sig` decoded text with universal newline normalization. This matches the source loading in `store.py` and `documents.digest`; CRLF/LF differences explain why raw and revision hashes can differ. Character intervals are zero-based, half-open Python Unicode offsets into that normalized text. Line numbers are one-based and inclusive. These are not raw-byte offsets or graph section selectors. `corpus_manifest_sha256` hashes compact sorted JSON of the complete corpus mapping. Workspace-specific document UUIDs are deliberately omitted: source filenames and revision hashes are portable, whereas document IDs depend on workspace identity.

Frontmatter is visible shared source text in a future experiment, but no gold endpoint support is taken from frontmatter relation lists or links. Local article bodies, including their documented summaries of companion papers, are the authority. External linked pages were not consulted to update facts or fill source gaps. Dataset-design guidance was read separately; it supplies no answer evidence.

No case requests a historical publication cutoff. MCP files have blank publication metadata; their created date is not a publication date. Other local summaries can contain later additions, so a filename's year does not imply all contents were available that year. R04/R19 explicitly use the A2A announcement model and exclude its separately labeled current-spec section. R18 keeps AI 2027 scenario chronology separate from observed event time and publication time. The other cases use the complete frozen local snapshot, not a reconstructed historical edition.

## Difficulty, overlap and splits

The exact 3/6/5/3/3 mix is supported at the level of necessary source contributions. Each non-control has at least two distinct source families. Every chain contains three intellectual sources and two connected steps; a duplicate rendition never adds a step. The chains test semantic completeness across the steps, not proven storage topology. They do **not** establish that the currently published graph has the expected edges or that discovering the sources requires two traversal calls: a direct or shortcut edge and hybrid search could retrieve all sources. That is for later graph-coverage and execution diagnostics, after source review.

This is a compact, densely connected educational corpus, so no claim is made that graph use is necessary or that the new set is a difficult benchmark at production scale. R06/R09/R12–R14/R18/R20 explore additional connections, while R04/R05/R07/R10/R11/R15–R17/R19 share themes or patterns with prior development material. Per-case `development_lineage` identifies known close overlaps. No question is a literal duplicate of an old question, but literal novelty does not imply semantic independence.

All cases have `split=review_candidate_unassigned` and the same broad source cluster. A random case split would leak source families: MCP cases share endpoints, interpretability cases share endpoints, and chains join the memory, verification and agent-design families. Review the set as a versioned diagnostic candidate. Choose separate pilot questions from already declared development material and freeze an evaluation split before running. If it is necessary to claim independent source-family generalization, the present corpus cannot supply a convincing split; a separate corpus extension needs separate authorization. Do not silently rename these assistant-authored candidates as untouched held-out evidence.

The original pilot and plan examples remain development material. Human review should assess answer correctness, atomic fact necessity, relationship meaning/direction, alternatives, Thai phrasing and discovery difficulty before looking at edge presence or model outcomes. Record reviewer, date, decisions and any label changes. The automatic check cannot establish entailment or independence.

## Scope of this handoff

The frozen artifact includes questions, references, facts, source contributions, exact endpoint evidence, alternative-answer policies, distractor explanations, forbidden inferences, calibrated uncertainty, revision/date constraints and diagnostic placeholders. Graph presence and extractive coverage are `null` with `not_audited`, never `false`. No covered-edge positive-control subset is claimed. Keep source-answerable missing-edge cases in the set if a later audit finds gaps.

No tools were registered, schemas changed, experimental adapters implemented, snapshots copied or rebuilt, graph generation selected, Cloud dataset created, or evaluation executed. An experiment manifest, retrieval diagnostic, paired runs and judgments are later deliverables under the plan, outside this dataset-only request. Application settings, `.env` and `.rag` were not read or modified for this task.
