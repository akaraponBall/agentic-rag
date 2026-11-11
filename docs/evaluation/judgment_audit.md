# Answer judgment audit

The delegated assistant judge received only the shuffled A/B packets in
`blinded/`, the frozen reference facts, and original article text. It did not read
raw run records, the arm mapping, timings, or automatic metrics. Candidate
packets contain only validated original source spans actually returned to that
candidate; discovery descriptions and relationship labels are excluded. The
primary assistant then reviewed all 20 answer pairs and their rationales against
the references and original traces. This is assistant judgment with partial
blinding, not independent human validation.

No model answers were rerun, selected from multiple attempts, edited, or excluded.
The dataset and source evidence remained frozen. The primary assistant accepted
all final per-question decisions. Two scoring clarifications were incorporated
during review, without changing either question's winner:

- **Q09:** The frozen facts identify Claude 3 Sonnet and Claude 3.5 Haiku. Both
  candidates omitted the latter, and one omitted both model names. Completeness
  changed from 4 to 3 for both; the model-specific fact coverage is marked partial.
- **Q15:** Correctly identifying the retrieval failure metric and its top-20
  retrieval/generator setting sufficiently distinguishes it from answer accuracy.
  An explicit “not final-answer accuracy” sentence is unnecessary. Completeness
  changed from 3 to 4 for both; equivalent concise wording earns full credit.

Grounding scores accept readable filename/line attribution even when its Markdown
format differs from the automatic checker's recognized square-bracket syntax.
Title-only attribution can earn at most 3, and no retrieved original evidence
earns 0. Incorrect pinpoint ranges, unsupported extra claims, overconfident
generalizations, and missing required facts are assessed in the individual
rationales. A terminal blank line is a valid line under the application's
newline-count convention; the structural citation checker was corrected to use
the same convention. Compound bracket references are also parsed separately.

The main winner uses all four predefined dimensions, equally weighted. The
content-only comparison excluding grounding was added after early reviews to
show sensitivity to evidence/citation scoring. It is explicitly secondary and
does not replace the primary winner. Category and actual-tool-use subgroups are
also descriptive analyses, not randomized independent comparisons.

The machine-readable [blinded judgments](blinded_judgments.json),
[A/B mapping](judge_mapping.json), [final scores](scores.json), and
[full answers](answers.md) allow readers to inspect and disagree with individual
judgments without rerunning the model.
