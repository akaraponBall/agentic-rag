# Temporal source assessment and graph-use requirements

## Finding for v1

The existing [v1 dataset](dataset.json) cannot establish whether graph retrieval benefits temporal reasoning. Its 17 non-control cases require source relationships, but none requires reconstructing a cross-document history while enforcing a publication cutoff. All 20 cases have no historical cutoff. R01 mentions an illustration revision within one article; R18 distinguishes a speculative future from measured results. Neither is a multi-document temporal history. R15–R17 specify semantic chains, not verified saved graph paths. The real article corpus and the existing questions/reference facts remain unchanged.

A question can require understanding relationships without requiring a particular retrieval implementation. Hybrid search can return the originals containing those relationships, and the model can reason from them. Forcing a graph call changes the agent policy; it cannot guarantee a better answer. If hybrid search obtains sufficient evidence within the same budget, a tie is a valid finding. The useful claim to test is whether saved relationships improve discovery, supported temporal conclusions or cost under declared constraints.

The user selected **real documents only**, retaining v1 and identifying additional dated sources. Existing synthetic temporal fixtures are excluded from this proposed extension. No source below has been added to `articles/`, indexed, or used to create frozen temporal gold answers. This is a source shortlist and evaluation requirement document, not an executed experiment or a completed temporal dataset.

## Real primary sources to capture

The links below were checked against the publishers' pages during this follow-up. Dates are displayed publication dates unless labeled protocol revision. A version identifier is not proof that every word on a currently served page was published on that date. Capture immutable revisions and validate publication metadata before authoring as-of labels.

### 1. MCP specification evolution

| Source | Date type | Necessary evidence to capture |
| --- | --- | --- |
| [Original transports](https://modelcontextprotocol.io/specification/2024-11-05/basic/transports) | Protocol revision 2024-11-05 | Original stdio and HTTP+SSE transport definitions. |
| [March key changes](https://modelcontextprotocol.io/specification/2025-03-26/changelog) | Protocol revision 2025-03-26 | Streamable HTTP replaces HTTP+SSE; batching is added. |
| [June key changes](https://modelcontextprotocol.io/specification/2025-06-18/changelog) | Protocol revision 2025-06-18 | Batching is removed; authorization roles and discovery are refined. |

Candidate task: starting with a client designed for the original transport, discover later migration changes and explain which behavior was introduced and then removed across revisions. Require the before/after source versions and migration consequences; naming the latest version alone is incomplete. Candidate negative: an implementation pinned to March must not inherit June rules merely because June is newer. These are version-scoped normative changes, not incidents or evidence that every SDK changed simultaneously.

Before freezing: pin publisher repository commits or release artifacts for the cited sections, record actual release/publication availability separately from revision IDs, and capture the corresponding normative transport/batching sections. A current changelog may summarize earlier behavior; reject questions whose entire required answer is already in one page. Do not count multiple pages of the same revision as independent corroboration.

### 2. Service incident, later diagnosis and remediation

| Source | Displayed publication/update date | Necessary evidence to capture |
| --- | --- | --- |
| [Google Cloud incident history](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW) | Separate updates on 2025-06-12; incident report on 2025-06-13 at 16:45 PDT | Evolving impact and recovery statements; later Service Control diagnosis. |
| [Cloudflare June outage report](https://blog.cloudflare.com/cloudflare-service-outage-june-12-2025/) | 2025-06-12 | Workers KV dependency failure and affected downstream services. |
| [Workers KV redesign](https://blog.cloudflare.com/rearchitecting-workers-kv-for-redundancy/) | 2025-08-08 | Explicit follow-up on the June failure and subsequent architecture changes. |
| [Cloudflare March incident](https://blog.cloudflare.com/cloudflare-incident-march-21-2025/) | 2025-03-25, describing an incident on 2025-03-21 | A separate R2 credential-rotation incident with overlapping service names; realistic distractor. |

Candidate task: starting with the June Cloudflare report, discover its later remediation report, distinguish outage recovery from longer-term redesign, and separate it from the March incident. Candidate historical task: explain what an incident responder could know from timestamped updates at a specified point, excluding the next day's diagnosis. The question must request facts uniquely contributed by multiple originals; reconstructing a timeline already printed in one postmortem is a single-source control.

The Google Cloud page contains a full update history and a later report on one URL. Its June 13 text must not be admitted wholesale under a June 12 cutoff. Preserve each timestamped publisher update as a linked version of the same incident record, not independent corroboration. Normalize US/Pacific/PDT to offset timestamps; distinguish update publication from the event time described. Capture a publisher status export or revision history if available. A mutable page's retrieval date is not its historical publication date.

The Cloudflare report identifies a third-party dependency without naming it in that passage. Do not label a specific cross-vendor causal edge solely because the outages happened together. Any such edge needs an explicit publisher attribution. The same-vendor June incident-to-August-remediation connection is directly supported by the follow-up source and does not depend on that unresolved attribution.

### 3. Changing product policy and announced intent

| Source | Displayed publication date | Necessary evidence to capture |
| --- | --- | --- |
| [Chromium's original cookie plan](https://blog.chromium.org/2020/01/building-more-private-web-path-towards.html) | 2020-01-14 | Conditional intention to phase out third-party cookies within two years. |
| [A new path for Privacy Sandbox](https://privacysandbox.google.com/blog/privacy-sandbox-update) | 2024-07-22 | Proposed user-choice approach in place of deprecation. |
| [Next steps for Privacy Sandbox](https://privacysandbox.google.com/blog/privacy-sandbox-next-steps) | 2025-04-22 | Existing cookie-choice approach retained; a new standalone prompt will not roll out. |

Candidate task: reconstruct how the proposed approach changed, locating the decision relevant to a dated planning question and distinguishing an announced intention, a replacement proposal and a later decision. A useful answer must preserve what each original said at its own time; it must not turn an announced target into proof of deployment. Add same-period publisher implementation/release evidence if a question asks what users actually experienced, rather than what was announced. These three sources alone do not establish every intermediate change or current browser behavior.

## Dataset admission requirements

For a separate real-document temporal set, admit a case only after source review establishes all of the following:

- At least two source revisions supply necessary facts. Chain cases need at least three revisions and two supported steps. A retrospective source containing the complete answer makes the question a lookup control unless another original adds a necessary fact.
- The question gives at most one seed and requests a useful conclusion, not a named tool call. Dates and essential search terms remain visible equally to both arms.
- Labels record publication/availability time, described event time, effective/valid time where actually supported, version/branch scope, exact original spans, source hashes and version lineage. Unknown times remain unknown.
- Every correction/update relationship has evidence of what changed and what it applies to. Later publication or shared terms alone do not establish correction, causation or the same incident.
- A cutoff changes at least one admitted source or conclusion in the historical subset. Future-only supporting text is explicitly forbidden there; a correct later retrospective answer must not receive historical-answer credit.
- Distractors include repeated events, other versions/branches, future reports or announced-but-unimplemented changes. Preserve correct abstention where the source does not establish an implementation date or causal attribution.
- Labels and splits are frozen before inspecting graph coverage or either arm's answers. Group source revisions and paraphrases in one family; don't claim independent held-out performance from a random split of shared histories.

The three families are a starting inventory, not a promise of 20 hard independent cases. Prefer fewer valid cases to single-source or fabricated multi-hop questions. They do not yet constitute a full branch/valid-interval benchmark; add verified real version-branch and effective-date histories if those are required.

## How to require graph use without prejudging benefit

Use two separately reported phases. The future runner, not question wording, enforces the controlled phase. No such enforcement has been implemented or executed in this handoff.

1. **Controlled traversal diagnostic.** Predeclare a discovery and expansion workflow from the seed. In the graph-enabled treatment, require real returned edge IDs/endpoints, hydrate the introduced source text, and associate original evidence with a required fact before completing the diagnostic answer. For a two-step traversal control, verify two actual connected saved edges and perform the declared second expansion; semantic source chains alone are insufficient. An unavailable or irrelevant edge is recorded as a coverage/workflow failure, never replaced with a fabricated successful traversal. The matched control gets the same interfaces, metadata, source access and cumulative budgets, with edge access honestly withheld and the same declared search opportunities. This tests the enforced workflow; it does not measure natural adoption.
2. **Natural end-to-end comparison.** Keep the same interface and budgets and let the agent select tools. Score answers independently of tool use. Separately report source introductions caused by edges, source reads and claim support. If the agent does not use edges, report an adoption result and do not attribute answer differences to graph traversal. Do not merge these outcomes with the controlled phase or discard unused-edge cases.

A credited graph contribution needs an observed chain: seed → returned saved edge → source not previously seen in that attempt → original evidence read → material answer claim supported. Count expansion inside `search_document_graph`, not just explicit relationship-lookup calls. Returning an unread card, repeating a document already found by passage search or issuing an empty graph call does not satisfy this attribution criterion. Later temporal evidence must change or complete the chronology/version/correction conclusion to support a temporal-benefit claim.

Before either phase can run, freeze the corpus and validated graph generation; implement and verify edge-on/off behavior without weakening integrity; give both arms equal readers and metadata; enforce publication admission on **all** search/read paths; freeze cumulative original-text/metadata, call and time budgets, sampling/repeat policy and blind scoring. `search_articles` and `read_document` do not apply publication cutoffs themselves, so tool exposure alone is not an adequate historical guard. Never let the graph arm's cutoff filtering compete against an unfiltered baseline and call that an edge-only benefit. Keep failed attempts and missing-edge cases in accounting.

Use document relationships first for version changes and explicit incident-to-remediation links. If testing incident membership or timelines, declare that as a separate capability bundle: incident enrichment defaults off, and its results must not be credited as isolated document-edge value. No service configuration is changed here.

## Meaning of success

Traversal completion, natural adoption, source/relationship evidence coverage, answer quality and cost are separate outcomes. A forced graph call guarantees only compliance with the prescribed workflow. Better supported answers or lower evidence/search cost under matched constraints would support a useful graph contribution. Equal answers at greater cost would not. A small corpus may let hybrid search recover the same originals quickly; that is a legitimate result rather than a reason to hide evidence from baseline or tune the dataset on its failures.

No new test was run. The next dataset step is capturing and reviewing the real dated sources above; v1 remains the general relationship diagnostic.
