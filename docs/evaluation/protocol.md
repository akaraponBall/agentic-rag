# Main-agent retrieval comparison protocol

This evaluation compares the deployed main agent using its existing Qdrant dense
+ BM25 passage tools with the same agent additionally offered the existing graph
discovery, relationship and source-read tools. The decision is whether the graph
configuration produces better answers on a frozen, source-grounded 20-question
set. This is an agent-level comparison, including tool selection and the cost of
using the additional tools; it does not isolate graph edges from the accompanying
document discovery and reading interface.

## Before execution

- Freeze 20 questions, reference answers, required facts and supporting article
  quotations before inspecting model answers. Include simple lookups, numerical
  details, multi-document synthesis, Thai and unsupported-premise cases.
- Use only the supplied `articles/` corpus as the evaluation authority. Statements
  in speculative articles are claims of those articles, not verified world facts.
- Record dataset and corpus hashes, published vector and graph fingerprints,
  safe model settings, tools and graph warnings in run metadata.
- Use the existing published graph and a consistent local vector snapshot. Never
  ingest, regenerate graphs or tune the model on these questions during the test.

## Execution controls

Run both configurations sequentially for every question, alternating the first arm
between consecutive questions. Use a fresh empty conversation for each turn, the
production system instructions, model adapter and model settings, and identical
configured output, context, model-call, tool-call and timeout budgets. Do not supply
reference answers or evaluator evidence to the agent. Do not force tool choices.
Do not add MCP or web tools. Disable external tracing for the evaluation.

The graph arm exposes the same seven local tools as graph-enabled CLI chat,
including compatibility incident tools even though incident enrichment is disabled.
The baseline exposes `search_articles` and `read_article_chunk`. The shared system
prompt conditionally describes graph tools when available; preserve it in both
arms. Snapshot preparation, service connection and index loading are outside the
per-question timer. The timer starts immediately before running the question and
ends when the complete answer or failure is returned. Tool execution, model
thinking, compatibility fallback and retries inside a turn count toward latency.

Save each turn durably, including full answer, tool arguments/results, status,
elapsed seconds, usage and call counts. Do not silently rerun or discard failures.
Resumption runs only unrecorded question/arm combinations and must retain the
original dataset identity. One response per configuration per question is the
primary comparison; no best-of-N selection is allowed.

## Answer judgment and points

The assistant evaluates each pair against the frozen reference and original source
evidence. Rubric, each dimension scored 0–4:

| Dimension | 0 | 2 | 4 |
|---|---|---|---|
| Correctness | Wrong/no substantive answer | Mixed correct and material errors | All material claims correct |
| Completeness | Required information absent | About half the required facts covered | All required facts and requested comparison covered |
| Grounding | Invented support/no retrieved evidence | Some claims supported, material gaps | Material claims supported by retrieved original text and usable citations |
| Relevance and calibration | Misses question or asserts unsupported premise | Partly focused, qualifications missing | Direct answer; speculation, inference and absence handled accurately |

Scores 1 and 3 are intermediate judgments with written reasons. A timeout or failed
turn with no delivered final answer receives zero on all answer dimensions; its
partial retrieval remains inspectable. A reference answer is a minimum factual
target, not a required wording: correct alternative evidence is admissible after
checking the original article. Unsupported extra detail can reduce correctness or
grounding; verbosity earns no credit by itself.

The higher sum (maximum 16) receives one win point for that question; equal sums
are ties and award neither side a win. The overall winner has more question wins.
Report wins, losses and ties separately. Response speed does not break answer
quality ties. Preserve a written, source-specific rationale for every question.

For consistency, an otherwise fully supported answer with only a source-title
attribution and no usable source/line citation can score at most 3 for grounding;
an answer with no source attribution at all can score at most 2. No retrieved
evidence remains a grounding score of 0. Citation formatting alone does not lower
factual correctness. A separate judge receives deterministically shuffled A/B
answers and original evidence spans with arm names, tool names, timings and graph
metadata removed. The primary assistant reviews those scores against the original
traces and records any overrides. Shuffling reduces configuration bias; answer
wording can still reveal retrieval choices, so this is partial blinding rather
than a claim of perfect concealment.
Any changes to the rubric or corrections to reference labels must be disclosed.

## Retrieval and efficiency measurements

- **Required-document recall:** distinct reference source files observed in
  returned original source text divided by distinct required reference sources.
  Discovery cards alone are not retrieved answer evidence. This is document-level
  coverage, not proof that the relevant passage was returned.
- **Evidence coverage and relevance:** inspect whether returned original text
  supports required facts, and record distracting or missing evidence. Exact
  support-quote hits may be reported as a strict diagnostic proxy, not semantic
  recall or a substitute for judgment.
- **Citation checks:** distinguish valid source/line syntax and ranges, whether
  evidence was actually returned to the agent, and whether it supports the cited
  claim. A resolvable citation does not itself prove entailment.
- **Latency:** request-to-complete-answer wall time, in seconds; report per-question
  values, median, mean, p90, paired differences and failures. Do not substitute
  model request time or exclude failures without showing their count and time.
- **Efficiency/reliability:** model calls, tool calls, token usage, returned source
  volume, graph usage, tool errors, turn failures and timeouts where observable.

## Interpretation limits

These 20 author-created questions are a diagnostic sample, not a representative
production distribution. One run per arm cannot distinguish small quality or
latency differences from model/server variation. Alternating order limits one
source of bias but does not remove caching, shared server load or judge bias.
The assistant both constructs the evaluation and acts as judge; scores are
auditable judgments rather than independent human validation. No population-wide
improvement claim follows from a small win-count advantage.

The existing graph has bounded, non-exhaustive relationship coverage and no
incident enrichment. Graph metadata is discovery evidence only. A result from
this graph does not certify a fully covered graph, another corpus, another model,
or a graph-only retriever. Record whether graph tools actually ran before
attributing any difference to them.
