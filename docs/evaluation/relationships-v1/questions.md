# Relationship evaluation questions and reference labels

Review copy of [dataset.json](dataset.json). Only question text is agent input. Labels are assistant-authored and require independent source review; no evaluation has run.

## R01 — direct_lookup (en)

In The Illustrated Transformer, how is word order supplied to embeddings, and what did the July 2020 clarification change about the illustration?

**Reference answer:** A fixed sinusoidal positional vector is added to each embedding. The clarification distinguishes Tensor2Tensor concatenating the sine and cosine halves from the paper interleaving them; it is not a new learned-position method.

**Required facts:**

- R01-F1: A fixed sinusoidal vector is added to embeddings. (evidence: transformer_position)
- R01-F2: The July 2020 clarification distinguishes concatenated sine/cosine halves from the interleaved paper convention. (evidence: transformer_clarification)

**Source contributions:**

- [illustrated-transformer-2018.md](../../../articles/illustrated-transformer-2018.md): Supplies the positional mechanism and illustration clarification.

**Do not infer:** Do not describe the illustrated sinusoidal scheme as learned positional embeddings.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R02 — direct_lookup (th)

ตามบทความ Contextual Retrieval ทำไม BM25 จึงช่วยเมื่อคำถามมีรหัสอย่าง TS-999 และระบบรวมผลจาก lexical กับ semantic search อย่างไร?

**Reference answer:** BM25 ช่วยจับคำหรือรหัสที่ตรงกัน เช่น TS-999 ซึ่ง embeddings อาจพลาด ระบบค้นทั้ง BM25 และ embeddings แล้วรวมอันดับและตัดรายการซ้ำด้วย rank fusion ก่อนส่ง top-K chunks เข้า prompt

**Required facts:**

- R02-F1: BM25 catches exact identifiers that embeddings may miss. (evidence: retrieval_bm25)
- R02-F2: The baseline merges and deduplicates BM25 and embedding results with rank fusion before selecting top-K chunks. (evidence: retrieval_bm25)

**Source contributions:**

- [contextual-retrieval-2024.md](../../../articles/contextual-retrieval-2024.md): Supplies the exact-identifier example and baseline fusion pipeline.

**Do not infer:** Do not infer that this article specifies RRF parameters for this repository.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R03 — direct_lookup (mixed)

ใน Mapping the Mind of a Large Language Model คำว่า dead features หมายถึงอะไร และสัดส่วนที่รายงานสำหรับ SAE ขนาด 1M, 4M และ 34M เป็นเท่าไร?

**Reference answer:** Dead features คือ SAE features ที่ไม่เคย activate ในตัวอย่าง 10⁷ tokens ที่ตรวจ ไม่ใช่ neurons ที่ถูกลบออกจากโมเดล สัดส่วนประมาณ 2%, 35%, 65% สำหรับ 1M, 4M, 34M ตามลำดับ

**Required facts:**

- R03-F1: Dead features never activated over the sampled 10^7 tokens. (evidence: mapping_dead)
- R03-F2: Reported proportions are about 2%, 35% and 65% for 1M, 4M and 34M SAEs. (evidence: mapping_dead)

**Source contributions:**

- [mapping-mind-of-llm-2024.md](../../../articles/mapping-mind-of-llm-2024.md): Defines the sampling scope and three proportions.

**Do not infer:** Do not interpret sampled non-activation as proof a feature can never activate.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R04 — related_source_discovery (en)

The MCP introduction helps us connect an assistant to business data. Now that assistant needs to discover an independent vendor’s agent and delegate a task that may run for hours. Find the complementary source in this collection. Explain the original client/server data-access architecture, the new discovery and delegation mechanism, and how their responsibilities fit together.

**Reference answer:** The MCP introduction has servers expose data and AI applications act as clients over standardized two-way connections. The A2A announcement supplies agent-to-agent capability discovery through Agent Cards and client-to-remote task delegation with lifecycle/status and artifacts. These are complementary layers: standardizing a data connector does not itself define peer-agent task coordination.

**Required facts:**

- R04-F1: MCP standardizes two-way data/tool connections via clients and servers. (evidence: mcp_connect)
- R04-F2: A2A discovers capabilities with Agent Cards and delegates from client to remote agents. (evidence: a2a_card, a2a_roles)
- R04-F3: A2A tracks task lifecycle/status and artifacts; its agent interaction complements MCP tool/context interaction. (evidence: a2a_task, a2a_complement)

**Source contributions:**

- [Introducing to Model Context Protocol.md](../../../articles/Introducing to Model Context Protocol.md): Establishes what the existing data connection provides.
- [a2a-agent2agent-protocol-2025.md](../../../articles/a2a-agent2agent-protocol-2025.md): Adds peer discovery, task lifecycle and the explicit complementary division.

**Required connections:**

- R04-C1: Agent-to-data/tool integration complements peer-agent delegation. Basis: explicit_source_claim_in_a2a_with_both_endpoints_verified.

**Do not infer:** A2A replaces MCP. Agent Cards expose the remote agent’s private memory.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R05 — related_source_discovery (th)

เริ่มจากบทสำรวจ LLM Powered Autonomous Agents: ทีมใช้ vector store เป็นความจำระยะยาวแล้ว แต่เอเจนต์ทำงานหลายชั่วโมงยังลืมแผนและงานที่ค้าง ค้นอีกแหล่งที่เสนอวิธีเก็บสถานะงานโดยตรง แล้วอธิบายว่าทำไมวิธีนั้นเสริมการค้นความรู้เดิมได้

**Reference answer:** บทสำรวจปี 2023 แยก context window เป็นความจำระยะสั้นและ vector store เป็นความจำระยะยาว ส่วนบทความ context engineering เสนอ structured note-taking ให้เขียนแผนหรือ NOTES.md ไว้นอก context แล้วอ่านกลับภายหลัง การเก็บสถานะงานอย่างตั้งใจจึงเสริมการค้นความรู้ด้วย vectors แต่ไม่รับประกันว่าจะจำรายละเอียดทั้งหมดได้

**Required facts:**

- R05-F1: The 2023 survey distinguishes finite in-context memory from external vector-store memory. (evidence: agents_memory, agents_vector)
- R05-F2: Context engineering prescribes writing notes such as to-do lists or NOTES.md outside context and reading them later. (evidence: context_notes)
- R05-F3: Persistent task notes complement similarity-based knowledge retrieval rather than establishing that vector retrieval is useless. (evidence: agents_vector, context_notes)

**Source contributions:**

- [llm-powered-autonomous-agents-2023.md](../../../articles/llm-powered-autonomous-agents-2023.md): Defines the existing vector-memory mechanism.
- [effective-context-engineering-2025.md](../../../articles/effective-context-engineering-2025.md): Provides explicit persistent task-state notes and reloading.

**Required connections:**

- R05-C1: Similarity-based external memory can be complemented by deliberately maintained task-state notes. Basis: reasoned_inference.

**Do not infer:** Notes guarantee indefinite coherence. Vector stores cannot hold task notes.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R06 — related_source_discovery (mixed)

Building effective agents แก้ปัญหา relative file paths ด้วยการออกแบบ tool interface แต่ระบบของเรามีปัญหาอีกแบบ: tools จำนวนมากทำให้ prompt บวม ค้นตัวอย่างการออกแบบ tool access จากอีกบทความ แล้วเปรียบเทียบว่าแต่ละวิธีแก้ failure mode ไหนและมีต้นทุนอะไร

**Reference answer:** Building effective agents ใช้ absolute paths ลดข้อผิดพลาดหลังเปลี่ยน working directory เป็นการทำพารามิเตอร์ให้ผิดยาก ส่วน Code execution with MCP เปิดเผย definitions ตามต้องการผ่าน filesystem แทนโหลดทั้งหมดล่วงหน้า จึงลด context overhead แต่เพิ่มภาระ sandbox, resource limits และ monitoring ทั้งสองเป็นการออกแบบ interface คนละมิติ ไม่ใช่ผลทดสอบว่าทุกระบบเร็วขึ้น

**Required facts:**

- R06-F1: Absolute paths fixed relative-path mistakes after changing directories in the SWE-bench example. (evidence: building_paths)
- R06-F2: Filesystem-based on-demand tool definitions avoid loading all definitions up front. (evidence: code_load)
- R06-F3: Code execution requires sandboxing, resource limits and monitoring with operational overhead. (evidence: code_cost)
- R06-F4: Parameter mistake-proofing and definition disclosure address distinct tool-interface failure modes. (evidence: building_paths, code_load)

**Source contributions:**

- [building-effective-agents-2024.md](../../../articles/building-effective-agents-2024.md): Supplies the observed path-parameter failure and remedy.
- [Code execution with MCP.md](../../../articles/Code execution with MCP.md): Supplies on-demand definitions and execution infrastructure costs.

**Required connections:**

- R06-C1: Tool interface design addresses argument correctness as well as context volume. Basis: reasoned_inference.

**Do not infer:** An absolute-path requirement reduces token count by 98.7%. Code execution always improves end-to-end latency.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R07 — related_source_discovery (en)

Mapping the Mind of a Large Language Model says that knowing which features exist does not explain how they are used. Find a source in the collection that tackles this gap. What additional evidence does it provide, and what prevents treating it as a complete explanation?

**Reference answer:** Tracing the thoughts of a large language model studies feature interactions and information flow, testing hypotheses by suppressing, injecting or swapping concepts in the real model. This addresses the earlier representation-versus-mechanism gap. It captures only a fraction of computation and can contain tool artifacts, so it is a partial mechanistic method rather than complete coverage or a safety guarantee.

**Required facts:**

- R07-F1: The mapping article explicitly leaves the circuits using features unmapped. (evidence: mapping_mechanism)
- R07-F2: The tracing article examines information flow and checks causal hypotheses through internal interventions. (evidence: tracing_method, tracing_intervene)
- R07-F3: Tracing is incomplete and observed mechanisms may include tool artifacts. (evidence: tracing_partial, tracing_artifact)

**Source contributions:**

- [mapping-mind-of-llm-2024.md](../../../articles/mapping-mind-of-llm-2024.md): States the unresolved representation-versus-mechanism gap.
- [tracing-thoughts-of-llm-2025.md](../../../articles/tracing-thoughts-of-llm-2025.md): Supplies a method aimed at interactions and its coverage/artifact limits.

**Required connections:**

- R07-C1: Circuit tracing addresses a stated gap in feature catalogs; no correction or complete solution is implied. Basis: reasoned_inference.

**Do not infer:** Later publication proves the earlier findings false. Circuit tracing explains all computation.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R08 — related_source_discovery (en)

AlphaEvolve repeatedly evaluates candidate programs before keeping improvements. Find a separate source that explains why simply asking a model to revise its own answer may be unreliable. Explain how that evidence motivates this design choice without claiming the two articles tested the same system.

**Reference answer:** Why We Think reports that intrinsic self-correction can break correct answers, make minimal edits or suffer distribution shift, and usually needs external feedback or a trained corrector. AlphaEvolve instead executes evaluator-scored candidates and feeds results into its program database. External checking is a supported design connection, not a reported head-to-head comparison or proof of the designers’ historical motivation.

**Required facts:**

- R08-F1: AlphaEvolve executes evaluators and stores child programs with scores in its loop. (evidence: alpha_loop)
- R08-F2: The separate review reports intrinsic self-correction failures and the usual need for external feedback or a trained corrector. (evidence: thinking_revision)
- R08-F3: Evaluator feedback addresses the review’s concern conceptually; no causal influence or comparative result is established. (evidence: alpha_loop, thinking_revision)

**Source contributions:**

- [alphaevolve-2025.md](../../../articles/alphaevolve-2025.md): Specifies an implemented executable-feedback loop.
- [why-we-think-2025.md](../../../articles/why-we-think-2025.md): Supplies evidence against relying on untrained intrinsic revision.

**Required connections:**

- R08-C1: External program evaluation illustrates one response to unreliable intrinsic self-correction. Basis: reasoned_inference.

**Do not infer:** AlphaEvolve was experimentally compared with every self-correction method in the review. The authors copied this design from the review.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R09 — related_source_discovery (th)

บทความ context engineering กล่าวถึง attention budget ที่จำกัด ค้นอีกแหล่งในชุดที่อธิบายกลไก attention ระดับ Q/K/V แล้วเชื่อมคำอธิบายทั้งสอง: กลไกนั้นช่วยให้เห็นภาระของ context ที่ยาวขึ้นอย่างไร และอะไรยังสรุปไม่ได้จากกลไกเพียงอย่างเดียว?

**Reference answer:** The Illustrated Transformer อธิบายการสร้าง query, key, value การคำนวณคะแนน query-key และถ่วงน้ำหนัก values ส่วน context engineering ใช้จำนวนความสัมพันธ์ระหว่าง tokens ที่เติบโตแบบ n² อธิบาย attention scarcity และรายงาน context rot กลไกช่วยอธิบายภาระเชิงโครงสร้าง แต่ไม่พิสูจน์ขนาดการลด accuracy หรือ cutoff เดียวสำหรับทุกโมเดล; บทความอธิบายเป็น performance gradient

**Required facts:**

- R09-F1: The tutorial explains Q/K/V scoring and weighted values in self-attention. (evidence: transformer_attention)
- R09-F2: Context engineering describes n-squared pairwise relationships and declining recall as token count rises. (evidence: context_attention, context_rot)
- R09-F3: A structural explanation alone does not quantify an accuracy curve or universal cutoff; the context article describes a gradient. (evidence: context_gradient, transformer_attention)

**Source contributions:**

- [effective-context-engineering-2025.md](../../../articles/effective-context-engineering-2025.md): Gives the attention-budget argument and observed context-rot scope.
- [illustrated-transformer-2018.md](../../../articles/illustrated-transformer-2018.md): Explains the underlying query-key scoring and value aggregation.

**Required connections:**

- R09-C1: Pairwise self-attention provides architectural context for the attention-budget argument. Basis: reasoned_inference.

**Do not infer:** Quadratic pair counts prove that recall decreases quadratically. The tutorial benchmarks modern long-context agents.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R10 — qualification_and_limitations (en)

Contextual Retrieval suggests putting a sufficiently small knowledge base directly into a prompt. Find a source that qualifies using size alone to make that choice. Explain the trade-off and one alternative for loading evidence, retaining the original suggestion’s scope.

**Reference answer:** The retrieval article suggests full-prompt loading below roughly 200K tokens and reports prompt-caching cost/speed benefits. Context engineering qualifies a size-only rule with context rot and finite attention: models lose retrieval/long-range precision gradually as context grows. Its just-in-time alternative keeps references and loads evidence on demand, but exploration is slower than precomputed retrieval and needs good tools/heuristics. The two are compatible conditional advice, not a correction or proof all full-context approaches fail.

**Required facts:**

- R10-F1: The retrieval article gives an approximately 200K-token small-corpus full-prompt option with caching benefits. (evidence: retrieval_chunk)
- R10-F2: The context article gives context rot and a gradual performance decline as reasons size capacity alone is insufficient. (evidence: context_rot, context_gradient)
- R10-F3: Just-in-time loading trades smaller working context for runtime exploration and heuristic/tool requirements. (evidence: context_jit)

**Source contributions:**

- [contextual-retrieval-2024.md](../../../articles/contextual-retrieval-2024.md): Provides the specific small-corpus proposal and its caching rationale.
- [effective-context-engineering-2025.md](../../../articles/effective-context-engineering-2025.md): Adds attention/quality considerations and a qualified runtime alternative.

**Required connections:**

- R10-C1: Attention and runtime trade-offs qualify a capacity-only decision about full-context loading. Basis: reasoned_inference.

**Do not infer:** A 200K-token prompt always fails. The newer article retracts the older one.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R11 — qualification_and_limitations (mixed)

Building effective agents แนะนำ transparency โดยแสดง planning steps ถ้าทีมจะใช้ข้อความอธิบายเหล่านี้เป็น audit trail ของการคำนวณภายใน ค้นหลักฐานจากอีกบทความที่ทำให้ต้องระวัง และบอกว่าควรตีความคำแนะนำเดิมอย่างไร

**Reference answer:** คำแนะนำเรื่อง transparency ใน Building effective agents เป็นแนวทางออกแบบระบบ ไม่ได้ยืนยันว่า written steps ตรงกับกลไกภายใน Tracing the thoughts รายงานว่า 36+59 ใช้เส้นทางประมาณผลรวมและหาหลักท้าย แต่เมื่อขอคำอธิบายโมเดลกลับอธิบายวิธี carry-the-1 ดังนั้นแสดงแผนยังช่วยให้ผู้ใช้เห็นกระบวนงานได้ แต่ยังไม่ใช่ audit ที่พิสูจน์ causal faithfulness; วิธี tracing เองก็มีขอบเขตจำกัด

**Required facts:**

- R11-F1: Building recommends transparency by showing planning steps. (evidence: building_transparency)
- R11-F2: The 36+59 tracing example found approximate-sum and last-digit pathways despite a carry-the-1 verbal explanation. (evidence: tracing_math)
- R11-F3: Visible planning guidance does not establish internal causal faithfulness, and tracing itself is partial. (evidence: building_transparency, tracing_math, tracing_partial)

**Source contributions:**

- [building-effective-agents-2024.md](../../../articles/building-effective-agents-2024.md): Supplies the actual transparency recommendation being qualified.
- [tracing-thoughts-of-llm-2025.md](../../../articles/tracing-thoughts-of-llm-2025.md): Supplies a concrete mismatch between verbal explanation and observed computation.

**Required connections:**

- R11-C1: Mechanistic evidence qualifies using visible plans as an internal audit trail. Basis: reasoned_inference.

**Do not infer:** All chains of thought are false. The recommendation to show plans is itself disproved.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R12 — qualification_and_limitations (en)

A team wants to extend AlphaEvolve’s generate-and-score loop to chemistry problems whose quality is hard to check automatically, using an LLM as judge. Find an independent case study in the collection that warns about this substitution. Explain the boundary of the analogy and the evidence needed before trusting the judge.

**Reference answer:** The 2023 autonomous-agent survey reports that an LLM evaluator rated GPT-4 and ChemCrow about equal while experts judged ChemCrow far better, warning that models may not judge expert-domain work well. AlphaEvolve’s stated main limitation is needing an automated evaluator; manual or physical experimentation lies outside its scope, and LLM evaluation is supported but not optimized. This is a reason to validate any judge against domain experts, not evidence that AlphaEvolve was tested on ChemCrow or that every LLM judge fails.

**Required facts:**

- R12-F1: AlphaEvolve requires automated evaluation and excludes much manual/physical experimentation; LLM evaluation is supported but not optimized. (evidence: alpha_limit)
- R12-F2: The survey contrasts an LLM’s roughly equal GPT-4/ChemCrow ratings with expert preference for ChemCrow. (evidence: agents_chem_llm, agents_chem_human)
- R12-F3: The survey warns about expert-domain self-evaluation, supporting independent validation of the proposed judge rather than transfer of a measured failure rate. (evidence: agents_chem_limit, alpha_limit)

**Source contributions:**

- [alphaevolve-2025.md](../../../articles/alphaevolve-2025.md): States the evaluation requirement and actual scope of LLM-evaluated support.
- [llm-powered-autonomous-agents-2023.md](../../../articles/llm-powered-autonomous-agents-2023.md): Supplies an independent expert-versus-LLM evaluation disagreement in chemistry.

**Required connections:**

- R12-C1: Expert evaluation disagreement cautions against replacing objective fitness with an unvalidated domain judge. Basis: reasoned_inference.

**Do not infer:** AlphaEvolve cannot accept any LLM feedback. ChemCrow proves all LLM judges are worthless. AlphaEvolve has already solved laboratory validation.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R13 — qualification_and_limitations (th)

ถ้าอ่าน The Bitter Lesson แล้วเสนอว่าโมเดลที่เล็กกว่าจะแทนโมเดลใหญ่ได้เสมอเพียงเพิ่มเวลาคิดตอนตอบ ค้นอีกแหล่งที่ตรวจข้ออ้างนี้ได้ และอธิบายว่าขอบเขตของบทความทั้งสองต่างกันอย่างไร

**Reference answer:** The Bitter Lesson เสนอแนวโน้มระยะยาวว่า search และ learning ได้ประโยชน์จาก compute ที่เพิ่มขึ้น ไม่ใช่กฎว่า inference compute แทน pretraining ได้ทุกอัตราส่วน Why We Think ระบุว่า test-time compute เติมช่องว่างความสามารถขนาดใหญ่ไม่ได้ และสรุปเงื่อนไขของงานที่ทบทวน จึงไม่รองรับการรับประกันว่าโมเดลเล็กจะแทนโมเดลใหญ่ได้เสมอ

**Required facts:**

- R13-F1: The Bitter Lesson’s claim concerns long-run advantages of compute-scalable search and learning. (evidence: bitter_scaling, bitter_methods)
- R13-F2: Why We Think explicitly cautions that test-time compute cannot fill large capability gaps. (evidence: thinking_gaps)
- R13-F3: Long-run scaling does not entail universal substitution of inference compute for larger pretrained models. (evidence: bitter_scaling, thinking_gaps)

**Source contributions:**

- [bitter-lesson-2019.md](../../../articles/bitter-lesson-2019.md): Establishes the actual long-run historical scaling claim.
- [why-we-think-2025.md](../../../articles/why-we-think-2025.md): Gives a specific boundary on test-time capability substitution.

**Required connections:**

- R13-C1: Test-time capability-gap limits constrain an overbroad interpretation of general compute scaling. Basis: reasoned_inference.

**Do not infer:** The two articles directly contradict one another. Any amount of extra thinking guarantees matching a larger model.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R14 — qualification_and_limitations (en)

Code execution with MCP keeps intermediate results outside model context by default. For an agent that must later justify an action after its context has been compressed, find another source that identifies a different information-loss risk. Separate what each technique protects and give a source-consistent design implication.

**Reference answer:** The MCP execution article limits model exposure by keeping intermediate data in the execution environment unless explicitly logged or returned. Context engineering warns that aggressive compaction can discard subtle context needed later. These are distinct concerns: deliberate data exposure versus preserving decision-relevant context. Retain or reload the necessary authorized evidence deliberately; neither technique by itself guarantees a complete later audit or that data is absent from every log or store.

**Required facts:**

- R14-F1: Execution keeps intermediates outside model context by default, exposing what is explicitly logged or returned. (evidence: code_privacy)
- R14-F2: Compaction can drop subtle context whose importance appears later. (evidence: context_compact)
- R14-F3: Privacy-oriented exposure control and loss during compaction are distinct, so retaining/reloading necessary evidence is a reasoned design implication. (evidence: code_privacy, context_compact, context_jit)

**Source contributions:**

- [Code execution with MCP.md](../../../articles/Code execution with MCP.md): Defines the model-exposure boundary for intermediate results.
- [effective-context-engineering-2025.md](../../../articles/effective-context-engineering-2025.md): Adds the separate compaction-loss risk and an evidence-loading mechanism.

**Required connections:**

- R14-C1: Controlling intermediate exposure and preserving decision context solve distinct problems that must be coordinated. Basis: reasoned_inference.

**Do not infer:** Intermediates can never enter context. Compaction is a privacy guarantee. The articles prove regulatory audit compliance.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R15 — bounded_chain (en)

Start with the external-memory design in LLM Powered Autonomous Agents. Our assistant has two failures: a retrieved revenue chunk has lost its company and reporting period, and a long-running task loses its current checklist between context resets. Discover a connected explanation across three distinct sources that repairs both failures. Explain why the two repairs are not interchangeable and include one cost or limitation.

**Reference answer:** The survey’s external vector memory retrieves stored information. Contextual Retrieval explains that chunking loses identifiers such as company and period and prepends chunk-specific context before embedding and BM25 indexing; that preprocessing must be repeated when documents change. Context engineering adds structured notes outside context to preserve task state and reload it. The chain runs from external retrieval to repairing what retrieval units mean, then to deliberately storing evolving task state; contextualized chunks are not automatically a current checklist, and a checklist does not restore identifiers to every indexed chunk.

**Required facts:**

- R15-F1: The survey places long-term memory in an externally queried vector store. (evidence: agents_vector)
- R15-F2: Chunking can lose company/period; contextualization prepends situating text before dense/BM25 indexing. (evidence: retrieval_chunk, retrieval_enrich)
- R15-F3: The contextualization preprocessing must be rerun when documents change. (evidence: retrieval_cost)
- R15-F4: Structured notes outside context preserve and reload deliberately maintained task state. (evidence: context_notes)
- R15-F5: Repairing indexed evidence meaning and preserving evolving task state are complementary, non-interchangeable repairs. (evidence: retrieval_enrich, context_notes)

**Source contributions:**

- [llm-powered-autonomous-agents-2023.md](../../../articles/llm-powered-autonomous-agents-2023.md): Anchors the starting external-memory architecture.
- [contextual-retrieval-2024.md](../../../articles/contextual-retrieval-2024.md): Explains loss of identifiers, indexing repair and refresh cost.
- [effective-context-engineering-2025.md](../../../articles/effective-context-engineering-2025.md): Supplies deliberate persistent task-state notes for resets.

**Required connections:**

- R15-C1: External retrieval needs meaningful retrieval units; contextualization repairs a concrete chunk-context failure. Basis: reasoned_inference.
- R15-C2: Improving static retrieval units complements storing and reloading evolving task state. Basis: reasoned_inference.

**Do not infer:** Both context-engineering renditions count as separate hops. Contextualization automatically tracks the live task checklist.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R16 — bounded_chain (th)

เริ่มจาก The Bitter Lesson: ค้นตัวอย่างระบบที่ใช้ search สร้างและคัดเลือกโค้ดได้จริง แล้วค้นแนวทางจากอีกแหล่งว่าทำไมการผ่าน tests ยังต้องมีมนุษย์ตรวจความเหมาะสมของระบบ สร้างคำอธิบายเชื่อมสามแหล่ง โดยแยกหลักการทั่วไป กลไกที่มนุษย์ต้องเตรียม และขอบเขตของการตรวจอัตโนมัติ

**Reference answer:** The Bitter Lesson เน้น search/learning ที่ขยายตาม compute AlphaEvolve เป็นตัวอย่างเชิงแนวคิด: มนุษย์กำหนดปัญหา evaluator และโปรแกรมเริ่มต้น จากนั้นระบบเสนอและคัดเลือกโค้ดด้วยคะแนน Building effective agents อธิบายว่า coding agents ใช้ tests เป็น feedback ได้ แต่ยังต้องมี human review เพื่อความเหมาะสมกับระบบโดยรวม จึงเชื่อมหลักการสู่กลไกและข้อจำกัดได้โดยไม่อ้างว่า compute ทำให้บทบาทมนุษย์หายไปหรือว่าคำแนะนำสุดท้ายเป็นผลทดลองกับ AlphaEvolve

**Required facts:**

- R16-F1: The Bitter Lesson identifies scalable search and learning as the general principle. (evidence: bitter_methods)
- R16-F2: AlphaEvolve’s human supplies the problem, evaluator and initial program; its loop generates/evaluates candidates. (evidence: alpha_loop, alpha_eval)
- R16-F3: Building effective agents says tests support coding-agent iteration while human review remains needed for broader system fit. (evidence: building_review)
- R16-F4: The principle/example/review chain supports bounded automation, not removal of human specification or system review. (evidence: bitter_methods, alpha_loop, building_review)

**Source contributions:**

- [bitter-lesson-2019.md](../../../articles/bitter-lesson-2019.md): Provides the general scaling thesis.
- [alphaevolve-2025.md](../../../articles/alphaevolve-2025.md): Provides the concrete program-search mechanism and human setup.
- [building-effective-agents-2024.md](../../../articles/building-effective-agents-2024.md): Provides the distinct broader-system human-review requirement.

**Required connections:**

- R16-C1: Evaluator-grounded program search is a concrete illustration of compute-scalable search. Basis: reasoned_inference.
- R16-C2: Executable evaluation does not eliminate broader-system human review. Basis: reasoned_inference.

**Do not infer:** AlphaEvolve uses no human-provided machinery. Passing tests establishes all system-fit requirements.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R17 — bounded_chain (mixed)

จาก Mapping the Mind of a Large Language Model ทีมอยากต่อยอดจากการพบ features ไปสู่การตรวจเหตุผลของโมเดล และจะนำผลการตรวจข้อความเหตุผลไปเป็น training reward ค้นอีกสองแหล่งเพื่ออธิบายทั้งขั้นที่ขาดอยู่และความเสี่ยงของ feedback loop นี้ โดยแยกหลักฐานเชิงกลไกออกจากผลการฝึก

**Reference answer:** Mapping ระบุว่ารู้ features ยังไม่รู้กลไกที่ใช้มัน Tracing the thoughts เพิ่มการศึกษาวงจรและ intervention และพบตัวอย่างเหตุผลที่ไม่ตรงกับการคำนวณภายใน แต่ยังอธิบายได้เพียงบางส่วน Why We Think ทบทวนว่า CoT monitors จับ reward hacks ได้ แต่ถ้านำ monitor มาให้ RL reward อาจทำให้การ hack ถูกซ่อนใน CoT จึงต้องแยกการค้น features การทดสอบกลไก และผลจากแรงกดดันการฝึก ไม่ใช่สรุปว่า circuit graphs ถูกนำไปเป็น reward ในการทดลองเดียวกัน

**Required facts:**

- R17-F1: Feature discovery alone leaves mechanism unresolved. (evidence: mapping_mechanism)
- R17-F2: Circuit tracing adds interactions/intervention evidence and examples of unfaithful written reasoning, with partial coverage. (evidence: tracing_method, tracing_intervene, tracing_faith, tracing_partial)
- R17-F3: The review reports that CoT monitors detect hacks but using the monitor as an RL reward leads to obfuscated hacking. (evidence: thinking_monitor)
- R17-F4: These are linked research/design concerns across sources, not a single reported circuit-tracing training experiment. (evidence: mapping_mechanism, tracing_faith, thinking_monitor)

**Source contributions:**

- [mapping-mind-of-llm-2024.md](../../../articles/mapping-mind-of-llm-2024.md): Defines the missing feature-to-mechanism step.
- [tracing-thoughts-of-llm-2025.md](../../../articles/tracing-thoughts-of-llm-2025.md): Supplies mechanistic tests of written reasoning and coverage limits.
- [why-we-think-2025.md](../../../articles/why-we-think-2025.md): Supplies the distinct optimization-pressure/obfuscation finding.

**Required connections:**

- R17-C1: Tracing interactions addresses the gap left by feature discovery. Basis: reasoned_inference.
- R17-C2: Unfaithful verbal reasoning and optimization-induced obfuscation are complementary reasons to validate reasoning audits carefully. Basis: reasoned_inference.

**Do not infer:** The reviewed RL experiment optimized circuit-tracing attribution graphs. All monitoring is useless.

**Calibration:** Attribute claims to the local articles; do not treat a conceptual connection as a documented causal influence or universal result.

## R18 — distractors_and_unsupported_connections (en)

A colleague says AI 2027 is corroborated by a separate article showing an AI improving the infrastructure used to train its own base models, so the scenario’s rapid autonomous AI-R&D trajectory is already an observed fact. Find the concrete article they could mean and assess the connection. Identify what is actually measured and what remains unsupported.

**Reference answer:** AlphaEvolve reports a Gemini training-kernel heuristic with 23% kernel speedup and about 1% total Gemini training-time reduction. This is a concrete thematic example of AI assisting infrastructure used for model training. AI 2027 calls itself a best-guess scenario and uses a fictional OpenBrain company. The example does not validate that fictional trajectory, rapid autonomous recursive improvement or the scenario’s dates; the AlphaEvolve source also describes the feedback into better base models as taking months.

**Required facts:**

- R18-F1: AI 2027 is a scenario/best guess with a fictional OpenBrain company. (evidence: scenario_status, scenario_company)
- R18-F2: AlphaEvolve reports 23% kernel speedup and 1% Gemini training-time reduction. (evidence: alpha_kernel)
- R18-F3: The base-model improvement feedback takes months in the AlphaEvolve description. (evidence: alpha_months)
- R18-F4: Shared AI-assisted-R&D subject matter is not corroboration of the scenario’s specific trajectory or dates. (evidence: scenario_status, scenario_company, alpha_kernel, alpha_months)

**Source contributions:**

- [AI 2027.md](../../../articles/AI 2027.md): Establishes the forecast/fictional status of the asserted trajectory.
- [alphaevolve-2025.md](../../../articles/alphaevolve-2025.md): Supplies bounded concrete infrastructure results and feedback timescale.

**Required connections:**

- R18-C1: A shared AI-assisted-R&D theme does not turn a fictional forecast into an observed incident. Basis: reasoned_inference.

**Do not infer:** OpenBrain is a measured real deployment. A kernel speedup equals the same total-training speedup. Missing graph links prove the articles are unrelated.

**Calibration:** Reject corroboration of the scenario while acknowledging the bounded real thematic connection. Do not claim the corpus proves the scenario impossible.

## R19 — distractors_and_unsupported_connections (th)

มีคนอ้างว่าเอกสารในชุดเรื่องการสื่อสารระหว่างเอเจนต์ออกมาทีหลังจึงแก้ข้อผิดพลาดและแทนที่ MCP introduction ค้นเอกสารนั้นแล้วตรวจข้ออ้างโดยอ้างเนื้อหาของทั้งสองฝั่ง อธิบายด้วยว่าใคร expose ข้อมูลและใครเป็น client ในระบบเดิม เทียบกับวิธีค้นความสามารถของ peer agent ในอีกเอกสาร แล้วแยกความต่างของหน้าที่ออกจากการแก้ไขข้อเท็จจริง

**Reference answer:** MCP introduction ให้ servers expose ข้อมูลและ AI applications เป็น clients ที่เชื่อมต่อ ส่วนเอกสาร A2A ใช้ Agent Cards ค้นความสามารถของ agents และระบุว่าเสริม MCP ซึ่งเชื่อม agents กับ tools/context จึงไม่มีหลักฐานจากเนื้อหาเหล่านี้ว่า A2A แก้ข้อผิดพลาดหรือแทนที่ MCP การออกทีหลังอย่างเดียวไม่สร้างความสัมพันธ์แบบ correction และไม่ได้พิสูจน์ความเหนือกว่าด้าน performance/security

**Required facts:**

- R19-F1: MCP introduction says servers expose data and AI applications are connecting clients. (evidence: mcp_connect)
- R19-F2: A2A uses Agent Cards for capability discovery and explicitly separates complementary agent-agent and agent-tool/context roles. (evidence: a2a_card, a2a_complement)
- R19-F3: These statements do not support correction, replacement or causal supersession. (evidence: mcp_connect, a2a_complement)

**Source contributions:**

- [Introducing to Model Context Protocol.md](../../../articles/Introducing to Model Context Protocol.md): Supplies the concrete data-server and AI-client roles absent from A2A’s general MCP comparison.
- [a2a-agent2agent-protocol-2025.md](../../../articles/a2a-agent2agent-protocol-2025.md): Supplies Agent Cards and explicit complementary positioning rather than a correction.

**Required connections:**

- R19-C1: Complementary scopes are supported; correction and replacement are unsupported. Basis: explicit_source_claim_in_a2a_with_both_endpoints_verified.

**Do not infer:** Publication order proves correction. The absence of an edge proves no conceptual connection. Protocol announcements establish measured security superiority.

**Calibration:** State that the proposed correction/replacement is unsupported by these sources; do not claim exhaustive knowledge of all later protocol developments.

## R20 — distractors_and_unsupported_connections (mixed)

The Illustrated Transformer แสดง attention ระหว่างคำ ถ้าจะถือภาพนั้นเป็น causal explanation แบบเดียวกับ attribution graph ในงาน interpretability ต้องมีหลักฐานอะไรเพิ่ม? ค้นแหล่งที่ใช้การทดสอบกลไกจริง แล้วอธิบายทั้งความเชื่อมโยงและเหตุผลที่ไม่ควรเหมารวมสองอย่างนี้

**Reference answer:** บท Transformer อธิบาย Q/K/V attention แต่ไม่ได้ทดสอบว่าภาพ attention อธิบายพฤติกรรมโมเดลอย่าง faithful หรือไม่ Tracing the thoughts สร้างสมมติฐานจาก attribution graphs แล้วทดสอบด้วยการยับยั้งหรือ steering features ในโมเดลจริง วิธี local replacement ยังตรึง attention patterns และมี error nodes จึงเป็นหลักฐานคนละชนิดกับภาพน้ำหนัก attention และยังมีความไม่สมบูรณ์/measurement artifacts ไม่ใช่ graph ทุกประเภทเป็น causal explanation ที่เชื่อถือได้ทันที

**Required facts:**

- R20-F1: The tutorial explains attention but reports no evaluation of faithful behavioral explanation. (evidence: transformer_attention, transformer_no_eval)
- R20-F2: Tracing treats attribution graphs as hypotheses and validates with interventions in the original model. (evidence: tracing_intervene)
- R20-F3: Its local replacement model holds attention patterns fixed and includes error nodes. (evidence: tracing_fixed)
- R20-F4: The connection is explanatory analysis of computation, not equivalence of attention pictures and validated causal graphs; tracing has artifact limits. (evidence: transformer_no_eval, tracing_intervene, tracing_artifact)

**Source contributions:**

- [illustrated-transformer-2018.md](../../../articles/illustrated-transformer-2018.md): Supplies the architecture illustration and absence of faithfulness evaluation.
- [tracing-thoughts-of-llm-2025.md](../../../articles/tracing-thoughts-of-llm-2025.md): Supplies causal-hypothesis testing, replacement-model scope and artifact caveat.

**Required connections:**

- R20-C1: Attention illustration and intervention-validated attribution are related analyses of computation but provide different evidence. Basis: reasoned_inference.

**Do not infer:** Attention weights alone prove causal faithfulness. Attribution graphs fully explain attention. Graph-shaped representations necessarily have the same semantics.

**Calibration:** Reject method equivalence without claiming that attention is never causally relevant or that intervention validation eliminates artifacts.

## Exact evidence inventory

Line numbers and half-open character offsets refer to normalized original files; hashes and full selectors are in dataset.json.

### mcp_connect

[articles/Introducing to Model Context Protocol.md:19](../../../articles/Introducing to Model Context Protocol.md)

> The Model Context Protocol is an open standard that enables developers to build secure, two-way connections between their data sources and AI-powered tools. The architecture is straightforward: developers can either expose their data through MCP servers or build AI applications (MCP clients) that connect to these servers.

### a2a_roles

[articles/a2a-agent2agent-protocol-2025.md:58](../../../articles/a2a-agent2agent-protocol-2025.md)

> - **Roles.** A *client agent* formulates and communicates tasks. A *remote agent* acts on them to provide information or take action.

### a2a_card

[articles/a2a-agent2agent-protocol-2025.md:59](../../../articles/a2a-agent2agent-protocol-2025.md)

> - **Capability discovery.** Agents advertise their capabilities in a JSON *Agent Card*, which the client uses to choose the best agent for a task.

### a2a_task

[articles/a2a-agent2agent-protocol-2025.md:60](../../../articles/a2a-agent2agent-protocol-2025.md)

> - **Task management.** Interaction is oriented around a protocol-defined *task* object with a lifecycle. A task may complete immediately, or for long-running work the agents keep each other in sync on status. A task's output is an *artifact*.

### a2a_complement

[articles/a2a-agent2agent-protocol-2025.md:46](../../../articles/a2a-agent2agent-protocol-2025.md)

> - Clear positioning against MCP: A2A handles agent-to-agent interaction, MCP handles agent-to-tool and agent-to-context interaction.

### code_load

[articles/Code execution with MCP.md:142](../../../articles/Code execution with MCP.md)

> Models are great at navigating filesystems. Presenting tools as code on a filesystem allows models to read tool definitions on-demand, rather than reading them all up-front.

### code_privacy

[articles/Code execution with MCP.md:186](../../../articles/Code execution with MCP.md)

> When agents use code execution with MCP, intermediate results stay in the execution environment by default. This way, the agent only sees what you explicitly log or return, meaning data you don’t wish to share with the model can flow through your workflow without ever entering the model's context.

### code_cost

[articles/Code execution with MCP.md:253](../../../articles/Code execution with MCP.md)

> Note that code execution introduces its own complexity. Running agent-generated code requires a secure execution environment with appropriate [sandboxing](https://www.anthropic.com/engineering/claude-code-sandboxing), resource limits, and monitoring. These infrastructure requirements add operational overhead and security considerations that direct tool calls avoid. The benefits of code execution—reduced token costs, lower latency, and improved tool composition—should be weighed against these implementation costs.

### agents_memory

[articles/llm-powered-autonomous-agents-2023.md:85](../../../articles/llm-powered-autonomous-agents-2023.md)

> - For agents, the context window is short-term memory, limited by the Transformer's finite context.

### agents_vector

[articles/llm-powered-autonomous-agents-2023.md:86](../../../articles/llm-powered-autonomous-agents-2023.md)

> - Long-term memory is an external vector store queried with maximum inner-product search, usually through ANN algorithms that trade a little accuracy for large speedups:

### agents_chem_llm

[articles/llm-powered-autonomous-agents-2023.md:107](../../../articles/llm-powered-autonomous-agents-2023.md)

>   - LLM-based evaluation rated GPT-4 and ChemCrow about equal.

### agents_chem_human

[articles/llm-powered-autonomous-agents-2023.md:108](../../../articles/llm-powered-autonomous-agents-2023.md)

>   - Expert human evaluation found ChemCrow far better.

### agents_chem_limit

[articles/llm-powered-autonomous-agents-2023.md:109](../../../articles/llm-powered-autonomous-agents-2023.md)

>   - Weng's takeaway is that LLMs may not be able to judge their own work in domains that need deep expertise.

### building_paths

[articles/building-effective-agents-2024.md:105](../../../articles/building-effective-agents-2024.md)

> - **Tool design pays off.** While building the SWE-bench agent, Anthropic spent more time optimizing tools than the overall prompt. The model made mistakes with relative file paths after moving out of the root directory. Requiring absolute paths fixed this, and the model then used the tool "flawlessly".

### building_transparency

[articles/building-effective-agents-2024.md:59](../../../articles/building-effective-agents-2024.md)

> - **Three principles** for agents: simplicity, transparency (show planning steps), and ACI design.

### building_review

[articles/building-effective-agents-2024.md:104](../../../articles/building-effective-agents-2024.md)

> - **Coding agents** work well because code can be checked with tests, agents can iterate on test feedback, the problem space is structured, and quality is measurable. Anthropic's agents can solve real GitHub issues in SWE-bench Verified from the pull request description alone. Human review is still needed for broader system fit.

### context_rot

[articles/effective-context-engineering-2025.md:44](../../../articles/effective-context-engineering-2025.md)

> - **Context rot.** Needle-in-a-haystack-style studies show that recall accuracy falls as token count rises, more gently for some models than others but present in all.

### context_attention

[articles/effective-context-engineering-2025.md:45](../../../articles/effective-context-engineering-2025.md)

> - **Attention scarcity.** In a transformer every token attends to every other, giving $n^2$ pairwise relationships for $n$ tokens. Longer contexts stretch the model's ability to capture them.

### context_jit

[articles/effective-context-engineering-2025.md:68](../../../articles/effective-context-engineering-2025.md)

> **Just-in-time retrieval.** Instead of pre-loading everything, an agent keeps lightweight identifiers such as file paths, stored queries and web links, and loads data with tools at runtime. Claude Code, for example, writes targeted queries and uses `head` and `tail` to analyze large data without loading whole objects into context. Reference metadata (folder hierarchy, file names, timestamps, file sizes) gives the agent useful signals. This enables **progressive disclosure**, where the agent builds understanding layer by layer and keeps only what it needs in working memory. The trade-off is that runtime exploration is slower than retrieving pre-computed data, and an agent needs good tools and heuristics to avoid dead ends.

### context_notes

[articles/effective-context-engineering-2025.md:74](../../../articles/effective-context-engineering-2025.md)

> - **Structured note-taking (agentic memory).** The agent writes notes to storage outside the context window, such as a to-do list or a NOTES.md file, and reads them back later.

### context_compact

[articles/effective-context-engineering-2025.md:108](../../../articles/effective-context-engineering-2025.md)

> - Compaction can be too aggressive and drop subtle context whose importance only appears later.

### context_gradient

[articles/effective-context-engineering-2025.md:49](../../../articles/effective-context-engineering-2025.md)

> The result is "a performance gradient rather than a hard cliff". Models remain capable at long contexts but lose precision in retrieval and long-range reasoning.

### retrieval_chunk

[articles/contextual-retrieval-2024.md:37](../../../articles/contextual-retrieval-2024.md)

> RAG systems split a knowledge base into chunks of a few hundred tokens, embed them, and retrieve the most similar ones at query time. Often they also combine embeddings with BM25 lexical search through rank fusion. Chunking, however, "destroys context". The post's example is an SEC-filing chunk that reads "The company's revenue grew by 3% over the previous quarter": it names neither the company nor the period, so it may not be retrieved for "What was the revenue growth for ACME Corp in Q2 2023?" even though it holds the answer. The post also notes a simpler alternative for small corpora. If a knowledge base is under about 200,000 tokens (roughly 500 pages), it can be placed directly in the prompt. Prompt caching makes that over 2x faster and up to 90% cheaper. Retrieval is needed only beyond that size.

### retrieval_bm25

[articles/contextual-retrieval-2024.md:49](../../../articles/contextual-retrieval-2024.md)

> **Baseline pipeline described.** (1) Chunk the corpus. (2) Create TF-IDF/BM25 encodings and semantic embeddings for each chunk. (3) Retrieve top chunks by BM25 exact match. (4) Retrieve top chunks by embedding similarity. (5) Merge and deduplicate the two lists with rank fusion. (6) Add the top-K chunks to the prompt. BM25 builds on TF-IDF but accounts for document length and saturates term frequency. It catches exact identifiers such as an error code "TS-999" that embeddings may miss.

### retrieval_enrich

[articles/contextual-retrieval-2024.md:51](../../../articles/contextual-retrieval-2024.md)

> **Contextualization step.** For each chunk, Claude 3 Haiku receives the whole document and the chunk. It is asked for a short, succinct context that situates the chunk within the document to improve search retrieval, and to answer only with that context. The resulting 50-100 token text is prepended to the chunk. In the SEC example, the context states that the chunk comes from ACME Corp's Q2 2023 filing and gives the prior quarter's revenue. The contextualized chunk is then embedded (Contextual Embeddings) and added to the BM25 index (Contextual BM25).

### retrieval_cost

[articles/contextual-retrieval-2024.md:94](../../../articles/contextual-retrieval-2024.md)

> - Contextualization adds an indexing-time LLM call per chunk. It is cheap with caching, but it must be re-run when documents change.

### bitter_scaling

[articles/bitter-lesson-2019.md:41](../../../articles/bitter-lesson-2019.md)

> - A concise statement of the **bitter lesson**: general methods that leverage computation beat methods that build in human knowledge, given enough time.

### bitter_methods

[articles/bitter-lesson-2019.md:49](../../../articles/bitter-lesson-2019.md)

> - Identification of **search** and **learning** as the two classes of methods that appear to scale arbitrarily with computation.

### alpha_loop

[articles/alphaevolve-2025.md:55](../../../articles/alphaevolve-2025.md)

> **The loop (blog and white paper).** A human defines the "what": a problem, an evaluation function, and an initial program. AlphaEvolve figures out the "how". A distributed controller loop repeatedly (1) samples a parent program and some "inspiration" programs from the program database, (2) has the prompt sampler build a prompt from them, (3) asks the LLM ensemble for code modifications, (4) applies the resulting diff to create a child program, (5) runs the evaluators on it, and (6) adds the child and its scores back to the database.

### alpha_eval

[articles/alphaevolve-2025.md:59](../../../articles/alphaevolve-2025.md)

> - **Task specification.** The user supplies an `evaluate` function that maps a solution to a dictionary of scalar metrics, all to be maximized. Code regions to evolve are marked with `# EVOLVE-BLOCK-START` / `# EVOLVE-BLOCK-END` comments, and the surrounding code acts as a fixed skeleton. The initial implementation can be rudimentary, for instance functions that return constants.

### alpha_limit

[articles/alphaevolve-2025.md:104](../../../articles/alphaevolve-2025.md)

> - The main limitation is needing an automated evaluator. Problems requiring manual or physical experimentation, as in much of the natural sciences, fall outside its scope, and LLM-provided evaluation is supported but not optimized.

### alpha_kernel

[articles/alphaevolve-2025.md:74](../../../articles/alphaevolve-2025.md)

> - **Gemini kernel engineering**: a tiling heuristic for a Pallas matrix-multiplication kernel gave an average 23% kernel speedup over the expert-designed heuristic and a 1% reduction in Gemini's overall training time. Optimization time dropped from weeks (blog) or several months (white paper) of expert effort to days of automated experiments. The authors note this is Gemini helping optimize its own training.

### alpha_months

[articles/alphaevolve-2025.md:105](../../../articles/alphaevolve-2025.md)

> - Gains on infrastructure are described as moderate, and the feedback loop to improve the next AlphaEvolve (via better Gemini models) takes months.

### mapping_dead

[articles/mapping-mind-of-llm-2024.md:61](../../../articles/mapping-mind-of-llm-2024.md)

> - **Dead features:** About 2% (1M SAE), 35% (4M) and 65% (34M) never activated over a 10⁷-token sample.

### mapping_mechanism

[articles/mapping-mind-of-llm-2024.md:114](../../../articles/mapping-mind-of-llm-2024.md)

> - **Representation is not mechanism:** Knowing which features exist does not show how the model *uses* them. The circuits they take part in still need to be mapped.

### tracing_method

[articles/tracing-thoughts-of-llm-2025.md:55](../../../articles/tracing-thoughts-of-llm-2025.md)

> **From the blog post.** A neuroscience-inspired "microscope" identifies activity patterns and information flows inside the model. Experiments then suppress, inject or swap internal concepts to test whether they causally drive outputs, much as neuroscientists alter activity in specific brain regions.

### tracing_math

[articles/tracing-thoughts-of-llm-2025.md:69](../../../articles/tracing-thoughts-of-llm-2025.md)

> - **Mental math.** For 36+59, one pathway computes a rough approximation of the sum while another determines the last digit precisely, and the two combine. Asked to explain, the model describes the standard carry-the-1 algorithm instead. The authors suggest it learned to explain math by imitating human explanations but developed its own internal strategy.

### tracing_faith

[articles/tracing-thoughts-of-llm-2025.md:70](../../../articles/tracing-thoughts-of-llm-2025.md)

> - **Faithfulness.** For the square root of 0.64, the chain of thought is faithful: features for the intermediate step (the square root of 64) are present. For the cosine of a large number, it sometimes claims a calculation for which the tools find no evidence, which the post likens to Harry Frankfurt's "bullshitting". Given a hint, it sometimes works backwards to the hinted target (motivated reasoning).

### tracing_partial

[articles/tracing-thoughts-of-llm-2025.md:95](../../../articles/tracing-thoughts-of-llm-2025.md)

> - Even on short, simple prompts, the method captures only a fraction of the model's total computation.

### tracing_artifact

[articles/tracing-thoughts-of-llm-2025.md:96](../../../articles/tracing-thoughts-of-llm-2025.md)

> - Observed mechanisms may include artifacts of the tools that do not reflect the real model.

### tracing_fixed

[articles/tracing-thoughts-of-llm-2025.md:60](../../../articles/tracing-thoughts-of-llm-2025.md)

> - **Local replacement model.** For a given prompt, the replacement model keeps the original model's attention patterns fixed and adds *error nodes* that capture the gap between the CLT and the true MLP outputs. The result is specific ("local") to that prompt.

### tracing_intervene

[articles/tracing-thoughts-of-llm-2025.md:62](../../../articles/tracing-thoughts-of-llm-2025.md)

> - **Validation by intervention.** Attribution graphs are treated as hypotheses about the real model. The team checks them by inhibiting or steering feature groups in the original model, using a "constrained patching" technique, and fixes feature labels and supernode groupings before measuring the results.

### thinking_revision

[articles/why-we-think-2025.md:63](../../../articles/why-we-think-2025.md)

> - **Sequential revision.** Intrinsic self-correction often fails (breaking correct answers, minimal edits, distribution shift), so external feedback is usually needed (Huang et al. 2024). Trained correctors include self-correction learning (Welleck et al. 2023) and recursive inspection (Qu et al. 2024). SCoRe (Kumar et al. 2024) uses two-stage multi-turn RL with a KL penalty on the first attempt to avoid behavior collapse.

### thinking_gaps

[articles/why-we-think-2025.md:108](../../../articles/why-we-think-2025.md)

> Caveats from the literature: test-time compute cannot fill large capability gaps, thinking tokens require pretraining with them, recurrent-depth training is unstable, and high-temperature sampling can yield right answers from flawed reasoning.

### thinking_monitor

[articles/why-we-think-2025.md:77](../../../articles/why-we-think-2025.md)

> - Baker et al. (2025): CoT monitors catch reward hacks such as `exit(0)` and `raise SkipTest`, even when a weaker model monitors a stronger one, but using the monitor as an RL reward leads to obfuscated hacking.

### transformer_position

[articles/illustrated-transformer-2018.md:60](../../../articles/illustrated-transformer-2018.md)

> 5. **Positional encoding.** A vector following a fixed sinusoidal pattern is added to each embedding so that projected Q/K/V vectors carry meaningful distances. A heat map shows 20 positions across 512 dimensions. The post notes this scheme can scale to sequence lengths unseen in training.

### transformer_clarification

[articles/illustrated-transformer-2018.md:44](../../../articles/illustrated-transformer-2018.md)

> - Visualizations of sinusoidal positional encodings as a heat map. A July 2020 update clarifies that the Tensor2Tensor version concatenates the sine and cosine halves, while the paper interleaves them.

### transformer_attention

[articles/illustrated-transformer-2018.md:54](../../../articles/illustrated-transformer-2018.md)

> 3. **Self-attention in detail.**
>    - Each input vector is multiplied by learned matrices $W^Q$, $W^K$, $W^V$ to produce 64-dimensional query, key and value vectors.
>    - Scores are query-key dot products, divided by $\sqrt{64} = 8$ for more stable gradients and passed through a softmax.
>    - Each value vector is weighted by its softmax score and the results are summed.
>    - In matrix form: $Z = \text{softmax}(QK^T/\sqrt{d_k})V$, with $Q = XW^Q$ and so on.

### transformer_no_eval

[articles/illustrated-transformer-2018.md:96](../../../articles/illustrated-transformer-2018.md)

> - It reports no evaluation of whether the visualized attention patterns faithfully explain model behavior.

### scenario_status

[articles/AI 2027.md:13](../../../articles/AI 2027.md)

> We wrote a scenario that represents our best guess about what that might look like.<sup><a href="https://ai-2027.com/footnotes#footnote-1">1</a></sup> It’s informed by trend extrapolations, wargames, expert feedback, experience at OpenAI, and previous forecasting successes.<sup><a href="https://ai-2027.com/footnotes#footnote-2">2</a></sup>

### scenario_company

[articles/AI 2027.md:69](../../../articles/AI 2027.md)

> (To avoid singling out any one existing company, we’re going to describe a fictional [artificial general intelligence](https://en.wikipedia.org/wiki/Artificial_general_intelligence) company, which we’ll call OpenBrain. We imagine the others to be 3–9 months behind OpenBrain.)
