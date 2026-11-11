# Future experiment: relationship discovery and reasoning with graph retrieval

**Status: proposed; no new dataset, model runs, tool registration changes or
database rebuilds are authorized or performed by this document.** Prepared after
the 11 November 2026 pilot. This plan preserves the existing evaluation as an
audit record and proposes a separate experiment for a later session.

The question is whether saved document relationships help the main agent discover
necessary sources and explain their connections accurately, within a fixed
evidence, tool and time budget. Finding a better answer after exposing additional
tools is a different question from establishing a benefit from graph edges.

## What the current questions established—and what they did not

The [current dataset](evaluation/main_agent_dataset.json) contains six simple
questions, eight synthesis questions, three precise complex questions and three
robustness questions. See the [questions and reference answers](evaluation/questions.md)
and [measured results](evaluation/report.md).

1. **Reasoning complexity was confused with discovery difficulty.** A question
   can require calculations, careful explanation or several sources without
   requiring the agent to discover a relationship between previously unknown
   sources. The existing set tests general article Q&A more strongly than graph
   relationship discovery.
2. **Many questions disclose the relevant source pair.** Q07 names MCP and A2A;
   Q09 names both interpretability articles; Q10 names both chain-of-thought
   sources. The agent can search those names separately and compare passages.
   This supplies much of the discovery work that a graph might otherwise help
   perform. It remains useful synthesis testing, but weak relationship-discovery
   testing.
3. **Several hard questions need only one document.** Q15 tests numerical
   interpretation of Contextual Retrieval, Q16 orders events inside *AI 2027*,
   and Q17 distinguishes arithmetic settings within AlphaEvolve. Chronology
   inside one article is not evidence of cross-document event discovery.
4. **Conceptual relationships are not the same as saved graph edges.** The
   synthesis cases ask the agent to explain connections between already supplied
   sources. Direct passage retrieval can support that explanation. None of the
   pilot questions established that following a stored edge was necessary or
   beneficial under the available budget.
5. **The small corpus makes direct search competitive.** There were 16 article
   files and 221 passages, with overlapping topics and recognizable titles.
   Baseline retrieved original text from every required reference document.
   This is 100% document recall, not proof that it retrieved every needed fact:
   Q13 still lacked important method/limitation passages in both configurations.
6. **Duplicate renditions are not independent corroboration.** The two
   context-engineering files can support equivalent facts, but should not count
   as two independent sources or an additional reasoning hop. Preserve the
   existing equivalent-source treatment in future labels.
7. **Actual graph use was almost absent.** Across the graph-enabled arm's 20
   questions, `search_document_graph` ran once, on Q02, which it lost.
   `get_document_relationships` never ran. The discovery response returned no
   relationship payloads. `read_document` ran once, on Q12, which tied. Both
   incident tools were unused. All nine graph-enabled wins used only the two
   tools also available to baseline.
8. **The 9–6 result does not establish graph retrieval improvement.** Five
   questions tied; mean answer scores were 13.90 versus 13.75. Five of the nine
   graph-enabled wins differed only in grounding/citation scores; four differed
   in substantive content dimensions. In the secondary comparison excluding
   grounding, the counts were four graph-enabled wins, two baseline wins and
   fourteen ties. These are observed answer differences, not demonstrated edge
   benefits. Graph-enabled required-document recall was 92.5%, versus 100% for
   baseline; strict reference-quote coverage was 77.9%, versus 80.8%. Neither
   proxy alone measures semantic evidence sufficiency.
9. **The configurations had different model inputs even when extra tools were
   unused.** They shared current application code, model, instructions and turn
   limits, but exposed seven tools versus two. Additional schemas can change
   generation; sampling was not pinned and each question had only one response
   per arm. No old baseline checkout was used. The graph-enabled arm reported
   58.8% more input tokens. Its lower mean latency was largely influenced by the
   Thai question and cannot be credited to graph traversal.
10. **Coverage and answer faithfulness also need measurement.** The published
    graph had 42 relationships, partial section coverage and an exhausted
    relationship-candidate budget. Incident enrichment was disabled. Missing
    edges are not evidence of unrelatedness. Both configurations sometimes added
    unsupported explanations or incorrect pinpoint citations, even after finding
    the right document. More text, more tool calls and a valid citation range do
    not by themselves establish a better answer.

The pilot should remain a general-Q&A development benchmark. It should not be
relabeled as a successful test of graph relationship value or discarded because
it exposed insufficient graph use. Preserve its [protocol](evaluation/protocol.md),
[tool traces](evaluation/run/results.jsonl), [judgments](evaluation/blinded_judgments.json)
and [runtime provenance](evaluation/runtime_provenance.json).

## Why the graph-enabled configuration could score higher without using the graph

**My conclusion: the pilot observed a small answer-score advantage for the
seven-tool configuration, but did not measure an advantage caused by graph
relationships.** “Graph-enabled” describes which tools were available; it does
not establish how a particular answer was produced. All nine wins occurred
without graph discovery or any other graph-exclusive tool call. The one graph
discovery call lost, and the one additional document read tied. There is no
observed relationship-retrieval evidence path explaining those nine wins.

The following mechanisms explain how this outcome is possible. Their relative
contributions were not isolated by this experiment.

### Extra tool definitions can change generation before any tool is called

The model sees available tool names, descriptions and argument schemas while
deciding what to do. Seven tools versus two therefore produces different model
inputs even with identical system instructions, model and turn limits. This can
change query wording, decisions to search again, selected passage reads, answer
organization and citation behavior. A changed query or read sequence can expose
different original evidence using only the two shared tools.

This is a plausible **tool-description/context effect**, not evidence of graph
knowledge entering the answer. It could help, hurt or make no consistent
difference; the pilot does not determine its direction. A fixed seed would not
make two different inputs equivalent. The higher reported input-token total also
does not isolate schema overhead: it includes accumulated conversation and tool
results across different execution paths.

### Separate generations can differ with the same model and nominal settings

Neither a sampling seed nor temperature was explicitly pinned by the runner;
server defaults applied. Only one response per arm/question was collected.
Different generations can choose different queries, evidence and phrasing, then
take different subsequent paths through the same tools. The serving system's
actual sampling behavior and repeat variability were not measured, so randomness
is a plausible contributor rather than a proven explanation for a particular
win. Cache state and server load are additional timing confounds; they do not
themselves establish better factual reasoning.

The main agent can also understand connections by reasoning over passages from
multiple articles. It does not need a saved edge to make every source-supported
comparison, especially when the question supplies the article names. The graph's
existence in the backend does not automatically improve the model: useful graph
information must reach it through a recorded evidence path.

### The win count is sensitive to small answer and citation differences

Five graph-enabled wins were decided only by grounding/citation scores. Both
candidates could give the same substantive answer, but one included a usable
filename/line citation. That is a legitimate quality difference under the
declared rubric, but is not a retrieval-algorithm improvement. Four other wins
involved substantive explanation or completeness differences, again without
graph use.

The [final scores](evaluation/scores.json) total **278 versus 275 out of a
possible 320 points** across the 20 answers: mean 13.90 versus 13.75. The requested
question-win rule counts a one-point victory and a larger victory equally, so
9–6 sounds stronger than the small aggregate score difference. Excluding
grounding in the secondary diagnostic leaves fourteen ties. Neither this
sensitivity analysis nor the original win count measures whether the advantage
would persist across repetitions. Assistant judgment is another source of
uncertainty, despite blinding and source review.

### What to conclude and how to distinguish the explanations

The defensible working explanation is a combination of changed tool context,
unmeasured generation variation, different passage-search paths and sensitivity
to scoring details. These are hypotheses about the cause of the observed margin;
the traces establish tool use and scores, not their relative causal weights.
An old baseline code version is excluded by the recorded runtime hashes. There
is no basis to describe the nine wins as evidence that graph relationships
improved retrieval, and insufficient evidence to claim a stable advantage from
the extra tool definitions themselves. Conversely, this does not show that a
properly used graph would be ineffective.

In addition to the edge-on/off experiment below, useful future controls are:

- **Identical-configuration repetitions:** run the same baseline configuration
  under two shuffled evaluator labels, with fresh sessions and the same repeat
  protocol. This estimates ordinary execution/judgment variation without a graph
  or tool-set intervention. Retain all outcomes rather than choosing the closest
  pair or best answer.
- **Fixed-evidence generation comparison:** give the answer stage the same
  verified original passages while varying only the tool-definition context.
  Hold tool execution fixed so neither condition can obtain additional evidence.
  This separate diagnostic can test a schema-context effect; it is not an
  end-to-end retrieval benchmark.
- **Matched-interface edge comparison:** hold schemas, shared metadata and source
  readers constant and vary only access to saved relationships. Require traces
  showing which edge-derived sources were read and supported answer claims.

The next report should separately answer whether the extra reading interface
helps, whether tool descriptions alter behavior, whether useful relationships
are actually used, and whether enabling those relationships reliably improves
answers. A single “graph won” label cannot answer all four questions.

## Tool availability: separate reading access from relationship knowledge

The CLI currently registers all five additional tools together when temporal mode
is enabled; this is a configuration bundle, not a statement that each tool
performs graph traversal. Relevant implementation:
[tool definitions](../agent_with_tools/tools.py),
[document reader](../agent_with_tools/document_retrieval.py), and
[incident retrieval](../agent_with_tools/temporal_retrieval.py).

| Tool | Actual dependency and behavior | Future comparison treatment |
|---|---|---|
| `search_articles` | Dense + BM25 passage search; returns source and document IDs. | Shared by both arms. |
| `read_article_chunk` | Original passage/neighbors by returned chunk ID. | Shared by both arms with identical bounds. |
| `read_document` | Reads a bounded page of immutable original text by document ID; does not traverse saved edges or call the graph provider in its read path. Currently obtains text through the validated temporal source catalog. | Strong candidate for both arms after making graph-off source-catalog access work safely. Measure its benefit separately from edges. |
| `search_document_graph` | Ranks document cards and BM25 hits, then automatically expands saved one-hop relationships. A call alone does not prove an edge supplied a useful result. | In an edge-isolation experiment, expose the same schema in both arms and vary only edge expansion behind it. |
| `get_document_relationships` | Returns saved document links and metadata, not sufficient original answer evidence. | Shared schema for the edge-isolation experiment; edge access is the declared treatment. |
| `search_temporal_documents` | Uses optional enriched incident memberships and supports temporal constraints. | Omit from the initial document-relationship experiment; assess incident enrichment separately. |
| `get_event_timeline` | Returns original passages organized around a previously discovered event ID. Depends on enriched incident memberships, a ready temporal generation and graph adapter verification. | Not a generic graph-independent reader. Only share it in a separately defined incident-capable comparison, with equivalent event discovery and enrichment in both arms. |

### `read_document`: a real context-access confound

A broader original-source read could improve an answer even if no relationship is
ever followed. It can expose methods, caveats and qualifiers that passage search
misses. Therefore, do not give only the graph arm this reading advantage when
claiming to measure edges.

For a future graph-off baseline, merely adding the function to its tool list is
not enough. `DocumentRetrieval.read()` currently accesses the temporal catalog;
without one, its fallback raises “Temporal retrieval is disabled.” A later
implementation should make validated original-source snapshots available
independently of relationship enrichment, preserving document/revision IDs,
source integrity, paging and citations. It must not require building an LLM graph
just to read an article or leak graph summaries into a passage-only condition.
IDs returned by ordinary passage search should remain usable for reading.

The pilot harness already loaded the same validated source catalog behind both
arms while restricting their exposed tools. Sharing `read_document` in that
harness would therefore be simpler than supporting it in a genuinely graph-off
CLI. Keep those two situations distinct: a shared catalog can support a fair
edge-isolation test, but does not establish that the production graph-off mode
already has a standalone document reader.

Give both arms the same page size and cumulative source-text budget. A tool's
12,000-character page maximum is not a per-question evidence budget: repeated
pages can otherwise give one arm much more context. Historical source admission
also matters: `read_document` itself applies no publication cutoff. Enforce the
same validated source eligibility before either arm reads historical evidence.

### `get_event_timeline`: useful context, but derived relationship information

The earlier grouping of this tool with general context readers needs correction.
It is not a document-relationship traversal API, but it is **not independent of
graph/incident enrichment in the current implementation**. Event membership,
date interpretation and source grouping are already enriched relational
information. A timeline view can improve context without a model explicitly
calling a relationship-lookup tool, but that would still use enriched knowledge.

It requires a real event ID returned by incident retrieval; adding only the
timeline tool to a baseline with no event discovery is not an equivalent
capability. In the pilot, enrichment was off and neither incident tool ran, so
there is no measured timeline benefit. Sorting dates from *AI 2027* inside one
article does not validate this incident timeline capability.

If timelines are later shared by both arms, label the condition an
**incident-enriched baseline**, not a plain Qdrant/BM25 baseline. Hold event
memberships, selectors, publication filters, ordering and evidence budgets
constant, and ask only about the additional value of document relationship
expansion. Alternatively, retain incident tools as the treatment in their own
experiment. Enabling enrichment may require a separate isolated build; do not
silently change the existing graph during the document-relationship comparison.

## Construct a new dataset from original source relationships

Author new questions from the original article bodies before seeing new agent
answers. Start with a source-first inventory of genuine connections and exact
support on both sides: shared subject, complementary mechanism, qualification,
limitation, or a supported development. A newer publication is not automatically
an update or correction; a shared topic is not agreement, causation or the same
incident. Do not invent contradictions or incident histories absent from this
corpus.

For each proposed relationship case, check that at least two distinct sources
contribute necessary facts. If one article already contains the entire answer,
classify it as a direct-lookup control or replace it. Do not count duplicate
renditions or frontmatter links as independent support. Existing frontmatter is
part of the shared source text and must not be hidden from only one arm.

Suggested first version: **20 new questions**, with this target mix. Adjust the
mix honestly if the corpus cannot support it; do not manufacture links to fill
quotas.

| Category | Count | What the agent must do |
|---|---:|---|
| Direct-lookup controls | 3 | Answer ordinary single-source questions; detect regression or needless graph overhead. |
| Related-source discovery | 6 | Start from one article or a concept, discover another necessary source, and explain the supported connection. |
| Qualification and limitations | 5 | Find a source that limits, refines or complements a starting claim, then distinguish agreement from tension using both originals. |
| Bounded relationship chains | 3 | Discover and support two connected steps across at least three distinct sources; test explicit repeated relationship browsing, since automatic expansion is one hop. |
| Distractors and unsupported connections | 3 | Distinguish a real source-supported connection from a shared-keyword distraction or an unsupported causal/correction claim. |

Include Thai and mixed-language questions across these categories rather than
treating language as a separate relationship type. Group paraphrases and duplicate
source families together when creating development and held-out splits.

Question-writing rules:

- Reveal at most one seed source for relationship cases; usually use a user need
  or concept instead of article names. Do not name every required document or
  put the answer's relationship chain in the question.
- Ask for a useful explanation, comparison or qualification, not for a specific
  tool invocation. A graph call is not itself the desired answer.
- Prefer “find a supporting example and a limitation” over an unbounded demand
  for “all related articles.” Current retrieval is bounded and non-exhaustive.
- Do not deliberately sabotage direct retrieval through opaque riddles or removal
  of essential search terms. The aim is to measure whether relationships help
  under realistic limits, not to make graph use logically mandatory.
- Freeze source-supported labels before auditing whether the current graph
  contains those links. Retain source-answerable cases whose edges are missing;
  report graph coverage separately. A small explicitly labeled covered-edge
  positive-control subset can test traversal mechanics, but must not be the
  entire benchmark.
- Review difficulty before observing either arm's scores. Use separate pilot
  questions to refine instructions/tools, then freeze the held-out set. The old
  20 questions and the examples below are development material, not untouched
  held-out evidence.

### Illustrative prompts to refine later

These are question patterns, not a completed or validated evaluation dataset.
Verify that each requires multiple originals and genuinely tests discovery before
accepting it:

- “An agent writes a convincing explanation after reaching an answer. Find two
  different kinds of evidence in the collection that challenge using that
  explanation as an audit trail. Compare what each kind establishes and leaves
  uncertain.”
- “Starting from the article about evolving executable algorithms, find an older
  general principle that it illustrates. Explain the connection and identify the
  human-provided machinery that limits the analogy.”
- “An enterprise assistant can access business tools, but must now delegate work
  to an independent agent. Which other source addresses that missing capability,
  and why does it complement rather than replace the first approach?”
- “A technique reduces prompt overhead. Find a related source explaining why
  context size matters, then identify a condition under which the technique
  cannot guarantee better end-to-end performance.”

These examples are not automatically harder than the old questions. Source
discovery, unique evidence contributions and realistic distractors must still be
reviewed. If the existing 16 files cannot support enough distinct relationship
chains, report that limitation and plan a separately approved corpus extension
rather than claim the current corpus is a demanding graph benchmark.

### Required labels for every case

Record an ID, category, language, question, permitted seed information, reference
answer, atomic required facts and acceptable alternative answers. For each
required connection, record the source pair, direction when meaningful, intended
relationship meaning, exact original supporting spans from each side, and whether
the connection is an explicit source claim or a reasoned inference. State each
source's unique contribution and why a single-source answer would be incomplete.

Also record relevant alternative evidence, distractor explanations, forbidden
inferences, appropriate abstention/uncertainty, and any validated version/date
constraints. Keep publication time, event time and fictional scenario chronology
distinct. Use exact corpus/revision hashes and equivalent-source groups. Annotate
graph presence and extractive coverage only as a diagnostic after source labels
are frozen; neither graph labels nor generated summaries are the gold authority.

## Run separate experiments for separate questions

| Experiment | Control | Treatment | Interpretation |
|---|---|---|---|
| A: original-text reading | Current two passage tools | Same passage tools + graph-independent `read_document` | Measures the added reading capability, including schema effects; no edge-effect claim. |
| B: saved document relationships | Identical passage, document-read, document-discovery and relationship-tool schemas; shared document metadata; edge expansion/access explicitly withheld | Same interface, metadata, original-text access and budgets; saved edges available | Measures the incremental effect of document relationships over the shared discovery/reading interface. This is an edge-disabled control, not a wholly graph-free system. |
| C: incident enrichment, later | Shared passage/reading capabilities without incident enrichment | Add enriched incident search and timeline access | Measures the incident capability bundle; separate from ordinary document relationships. |

Experiment B is the priority for the unanswered relationship question. Suggested
shared tools are `search_articles`, `read_article_chunk`, `read_document`,
`search_document_graph`, and `get_document_relationships`. Omit the two incident
tools from both arms initially. Keep metadata identical in B: otherwise better
LLM-generated descriptions or a larger read surface could be mistaken for an
edge benefit. Shared enriched metadata means B measures edges beyond metadata,
not the total value or build cost of all graph enrichment.

This requires future implementation work, not merely changing
`RAG_TEMPORAL_MODE`. Suppress relationship expansion and lookup at the retrieval
boundary **after validating the unchanged catalog/provider**. Do not delete edges,
rewrite the checksummed catalog, disable integrity checks or return a fabricated
“no relationships exist” claim. An edge-disabled response must honestly identify
the experimental restriction. In the treatment, count the actual expansion
performed inside `search_document_graph`; absence of a separate relationship
lookup call does not prove absence of traversal.

Run two separately reported phases:

1. **Controlled retrieval diagnostic:** apply predeclared discovery/expansion and
   source-hydration steps with edges off/on and equal cumulative evidence budgets.
   This checks whether edges can supply useful additional source evidence before
   asking whether the agent chooses to use them. It is retrieval-only, not the
   main-agent answer benchmark.
2. **End-to-end agent comparison:** let the main agent select tools naturally.
   If it does not use available relationships, report a routing/adoption finding;
   do not interpret answer variation as a traversal benefit or silently force
   tool use and relabel it the same experiment.

Use the same current code, frozen corpus and published snapshots, model and
embedding deployments, initial system instructions, shared tool schemas,
reasoning/output settings, and per-turn limits. Bound cumulative source text and
graph metadata separately, including repeated pages. Any adaptive search-query
differences after different evidence arrives are part of the treatment, not a
reason to replay the better answer in the other arm.

Use isolated, lock-respecting vector snapshots and read-only graph access; never
run two embedded Qdrant owners on the same state directory. Finish and verify the
selected graph generation before testing. Keep optional incident augmentation
out of baseline passage results in the document-relationship experiment. Do not
rebuild or tune on held-out failures. Preserve publication filters, revisions,
timeouts and failed-turn handling; do not widen filters to obtain results.

Start with a separate small pilot, then budget at least three counterbalanced
paired repetitions per held-out question: 20 questions × 2 arms × 3 repetitions
is 120 turns for experiment B alone. Run sequentially on shared hardware. Pin
sampling settings/seed if the server supports them, record unsupported controls
and deployment changes, and repeat even if nominally deterministic. Randomize or
counterbalance order across repetitions, use fresh conversations, and retain all
failures without best-of-N selection. Exclude startup/build from answer latency
and report their costs separately.

## Measure discovery, relationship understanding, answers and cost separately

| Area | Proposed evidence/metric |
|---|---|
| Source discovery | Required and acceptable source recall within the declared evidence/call budget, plus human-reviewed relevance. A document hit is not a sufficient supporting passage. |
| Relationship evidence | Fraction of required connections for which supporting original spans from both endpoints were retrieved; record missing sides and wrong scope/version. |
| Relationship understanding | Correct relation meaning, direction, qualifier and scope; distinguishes shared subject from support, correction, contradiction and causation. Score unsupported links explicitly. |
| Chain completion | Both supported steps and all necessary distinct sources for a multi-step case; duplicate renditions do not add a hop. |
| Actual graph contribution | Returned discovery reasons, edge IDs/kinds and seed/target IDs; whether an edge introduced a source, that source was read, and its evidence supported a material answer claim. A tool call or an unread graph card earns no answer-quality credit. |
| Final answers | Blind source-grounded correctness, completeness, grounding/citations and calibration, with equal credit for correct alternative evidence and wording. Relationship facts are explicit required facts. |
| Efficiency/reliability | Request-to-complete-answer latency distributions, reported tokens, tool/model calls, source characters, metadata volume, invalid calls, outages and budget failures. Preserve failed attempts in the accounting. |
| Coverage/cost | Existing graph's coverage of independently labeled source relationships; build/reuse cost, partial sampling and candidate-budget gaps. Absence of an edge is not a negative label. |

Use literal-quote hits and citation-range checks only as transparent diagnostics,
not semantic recall or entailment scores. Judge relevant alternative sources
before calling them retrieval errors; gold source lists are not exhaustive
relevance labels. Keep graph labels out of the judge's answer evidence unless
accompanied by the original text supporting the claim.

Keep the user's question-win criterion as the primary answer outcome. Predeclare
the score rubric, tie policy and repeat aggregation before execution. One
practical policy is to score each paired repetition blindly, then award one
question point to the arm with more repetition wins; equal wins produce a tied
question. Retain all dimension scores and disagreements. Relationship-specific
metrics, content-only sensitivity and latency remain separate outcomes rather
than post-hoc tie breakers.

Have a reviewer check source labels before running and judge shuffled answers
without arm names, tool names or timings. Perform a separate unblinded trace
audit for attribution. With a small, source-clustered sample, a narrow win margin
is exploratory evidence rather than a population-wide causal claim. Report all
held-out questions, including covered-edge, missing-edge and negative cases.

## Deliverables for the next session

Produce a new versioned dataset and labeling notes; a frozen experiment manifest
covering tools, edge access, evidence budgets and repeat policy; full run/tool
traces; blinded judgments; per-question and per-repeat answer/relationship
results; and a report separating reader benefit, document-edge benefit, incident
benefit, routing behavior and operating cost. Link them to this plan and retain
the original pilot unchanged.

Before spending time on new model runs, check four gates: source relationships
are independently supported; both arms have equivalent reading/discovery
interfaces for the edge test; edge-on/off behavior is verified without weakening
integrity; and traces can distinguish metadata hits from useful edge-derived
evidence. No new experiment is conducted as part of writing this plan.
