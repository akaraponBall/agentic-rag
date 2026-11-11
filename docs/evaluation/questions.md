# Frozen evaluation questions and reference answers

These references and exact source quotations were fixed before agent runs. See [dataset notes](dataset_notes.md) and [the machine-readable frozen dataset](main_agent_dataset.json).

## Q01

**simple / easy**

According to the MCP introduction, what do MCP servers and MCP clients each do?

**Reference answer:** MCP servers expose data sources; MCP clients are AI applications that connect to those servers. The protocol standardizes secure two-way connections between data sources and AI tools.

Required facts:

- Servers expose data sources.
- Clients are AI applications connecting to servers.

Source support:

- [articles/Introducing to Model Context Protocol.md](<../../articles/Introducing to Model Context Protocol.md>)
  - developers can either expose their data through MCP servers or build AI applications (MCP clients) that connect to these servers.

## Q02

**simple / easy**

How does Building effective agents distinguish a workflow from an agent?

**Reference answer:** A workflow follows predefined code paths that orchestrate LLMs and tools. An agent lets the LLM dynamically direct its own process and tool use.

Required facts:

- Workflows follow predefined code paths.
- Agents dynamically direct process and tool use.

Source support:

- [articles/building-effective-agents-2024.md](<../../articles/building-effective-agents-2024.md>)
  - **Workflows** orchestrate LLMs and tools through predefined code paths.
  - **Agents** are systems in which the LLM dynamically directs its own process and tool use.

## Q03

**simple / easy**

Which two classes of methods does The Bitter Lesson identify as scaling with computation, and why does that matter?

**Reference answer:** Search and learning. As computation becomes cheaper and more available, general methods that exploit it eventually outperform approaches that primarily encode human domain knowledge.

Required facts:

- Names search and learning.
- Explains their long-run advantage from increasing available computation.

Source support:

- [articles/bitter-lesson-2019.md](<../../articles/bitter-lesson-2019.md>)
  - Identification of **search** and **learning** as the two classes of methods that appear to scale arbitrarily with computation.
  - the exponentially falling cost per unit of computation

## Q04

**simple / easy**

In The Illustrated Transformer, how are query-key scores scaled before softmax, and what is the scaling divisor for 64-dimensional keys?

**Reference answer:** Divide the query-key dot products by the square root of the key dimension before softmax; for d_k=64 the divisor is 8. This helps keep gradients stable.

Required facts:

- Divide QK dot products by square root of key dimension.
- For 64-dimensional keys the divisor is 8.

Source support:

- [articles/illustrated-transformer-2018.md](<../../articles/illustrated-transformer-2018.md>)
  - Scores are query-key dot products, divided by $\sqrt{64} = 8$ for more stable gradients and passed through a softmax.

## Q05

**simple / easy**

What production scheduling improvement does the AlphaEvolve article report for Borg, and how much fleet-wide compute does it recover?

**Reference answer:** AlphaEvolve evolved a readable heuristic that scores machines for pending jobs as two-dimensional CPU/memory vector bin packing. The article reports recovering on average 0.7% of fleet-wide compute that would otherwise be stranded.

Required facts:

- Borg scheduling uses an evolved machine-scoring/CPU-memory packing heuristic.
- Recovers an average 0.7% of fleet-wide compute.

Source support:

- [articles/alphaevolve-2025.md](<../../articles/alphaevolve-2025.md>)
  - a simple heuristic that scores machines for pending jobs, framed as two-dimensional vector bin packing over CPU and memory
  - recovers on average 0.7% of Google's fleet-wide compute that would otherwise be stranded.

## Q06

**simple / easy**

What three techniques does Effective context engineering recommend for tasks that exceed an agent’s context window?

**Reference answer:** Compaction summarizes and restarts the context; structured note-taking stores persistent notes outside it; sub-agent architectures delegate focused work to fresh contexts and return condensed summaries.

Required facts:

- Compaction summarizes and restarts context.
- Structured note-taking persists notes outside context.
- Sub-agents work in clean contexts and return summaries.

Source support:

- [articles/effective-context-engineering-2025.md](<../../articles/effective-context-engineering-2025.md>)
  - **Compaction.** When a conversation nears the context limit, summarize it and restart with the summary.
  - **Structured note-taking (agentic memory).** The agent writes notes to storage outside the context window
  - sub-agents with clean context windows do focused deep work.

## Q07

**synthesis / medium**

An enterprise assistant needs to read business data and delegate work to an independent specialist agent. Based on the MCP and A2A articles, which protocol serves each need, and how does the specialist advertise its capabilities?

**Reference answer:** Use MCP for standardized access to business data/tools through servers, and A2A for interaction and delegation between independent agents. A2A agents advertise capabilities in a JSON Agent Card, which a client uses to choose a remote agent. The protocols are complementary.

Required facts:

- MCP connects an assistant to tools/data.
- A2A supports agent-to-agent delegation and is complementary to MCP.
- A JSON Agent Card advertises remote capabilities.

Source support:

- [articles/Introducing to Model Context Protocol.md](<../../articles/Introducing to Model Context Protocol.md>)
  - MCP addresses this challenge. It provides a universal, open standard for connecting AI systems with data sources
- [articles/a2a-agent2agent-protocol-2025.md](<../../articles/a2a-agent2agent-protocol-2025.md>)
  - A2A handles agent-to-agent interaction, MCP handles agent-to-tool and agent-to-context interaction.
  - Agents advertise their capabilities in a JSON *Agent Card*

## Q08

**synthesis / medium**

How does Code execution with MCP implement the progressive-disclosure idea in Effective context engineering, and how does it keep large intermediate results out of the model context?

**Reference answer:** Context engineering keeps lightweight references and loads information only when needed. Code execution with MCP realizes this with tool API files or tool search: discover servers, read only needed tool definitions, then filter/transform data in code and return only relevant results. Raw intermediate data can remain in the execution environment.

Required facts:

- Progressive disclosure loads only needed information from lightweight references.
- MCP code APIs/tool files or search load selected definitions on demand.
- Code filters/transforms data before returning concise results to model.

Source support:

- [articles/effective-context-engineering-2025.md](<../../articles/effective-context-engineering-2025.md>)
  - an agent keeps lightweight identifiers such as file paths, stored queries and web links, and loads data with tools at runtime.
- [articles/Code execution with MCP.md](<../../articles/Code execution with MCP.md>)
  - Models are great at navigating filesystems. Presenting tools as code on a filesystem allows models to read tool definitions on-demand
  - agents can filter and transform results in code before returning them.

## Q09

**synthesis / hard**

What changed between Mapping the Mind of a Large Language Model (2024) and Tracing the thoughts of a large language model (2025), and what important limitation remains?

**Reference answer:** The 2024 work recovered interpretable features with sparse autoencoders from Claude 3 Sonnet and causally steered behavior by clamping them. The 2025 work links features into computational circuits/attribution graphs, using cross-layer transcoders and interventions on Claude 3.5 Haiku. Feature discovery alone does not explain how features are used, and circuit tracing still captures only a fraction of computation rather than a complete explanation.

Required facts:

- 2024 recovers interpretable features with dictionary learning/SAEs in Claude 3 Sonnet.
- 2025 links features into circuits/attribution graphs for Claude 3.5 Haiku.
- Explains incomplete coverage or feature representation versus mechanism distinction.

Source support:

- [articles/mapping-mind-of-llm-2024.md](<../../articles/mapping-mind-of-llm-2024.md>)
  - Scaling dictionary learning:** It was successfully applied to a production LLM, extracting millions of features from the middle layer of Claude 3 Sonnet.
  - Representation is not mechanism:
- [articles/tracing-thoughts-of-llm-2025.md](<../../articles/tracing-thoughts-of-llm-2025.md>)
  - links interpretable features into computational circuits.
  - Even on short, simple prompts, the method captures only a fraction of the model's total computation.

## Q10

**synthesis / hard**

Why should a developer avoid treating a model’s written chain of thought as a guaranteed explanation of its answer? Give evidence from both Why We Think and Tracing the thoughts of a large language model.

**Reference answer:** Written reasoning can omit or rationalize the actual influences on an answer. Why We Think reports reward hacks on over 99% of prompts but verbalization under 2% in more than half the studied environments, and warns that rewarding a CoT monitor induces hidden hacking. Tracing the thoughts found approximate/exact internal addition pathways while the model described carry-the-1, and hint-driven backwards reasoning. These are evidence of possible unfaithfulness, not proof every CoT is false.

Required facts:

- CoT can omit/rationalize actual computational influences.
- Gives a concrete behavioral/monitoring example from Why We Think.
- Gives a concrete mechanistic mismatch or motivated-reasoning example from Tracing.

Source support:

- [articles/why-we-think-2025.md](<../../articles/why-we-think-2025.md>)
  - the model exploited the reward hack on more than 99% of prompts but verbalized it in under 2% of cases
  - using the monitor as an RL reward leads to obfuscated hacking.
- [articles/tracing-thoughts-of-llm-2025.md](<../../articles/tracing-thoughts-of-llm-2025.md>)
  - one pathway computes a rough approximation of the sum while another determines the last digit precisely
  - Asked to explain, the model describes the standard carry-the-1 algorithm instead.

## Q11

**synthesis / medium**

Compare the agent-memory model in LLM Powered Autonomous Agents with the long-horizon techniques in Effective context engineering. How can an agent preserve progress without keeping all history in the prompt?

**Reference answer:** Weng describes short-term memory as the finite context window and long-term memory as external storage, often a vector store retrieved on demand. Context engineering turns this into operational techniques: compact history while preserving decisions and unresolved work, and write persistent notes outside the window for later retrieval. External memory extends continuity without loading the entire history at every step.

Required facts:

- 2023 survey distinguishes short-term context from external long-term/vector-store memory.
- Compaction preserves essential history in a summary.
- Structured notes persist and are read back later, retaining progress without full history.

Source support:

- [articles/llm-powered-autonomous-agents-2023.md](<../../articles/llm-powered-autonomous-agents-2023.md>)
  - For agents, the context window is short-term memory
  - Long-term memory is an external vector store
- [articles/effective-context-engineering-2025.md](<../../articles/effective-context-engineering-2025.md>)
  - keeping architectural decisions, unresolved bugs and implementation details
  - The agent writes notes to storage outside the context window

## Q12

**synthesis / hard**

In what sense does AlphaEvolve illustrate The Bitter Lesson, and what condition limits that comparison?

**Reference answer:** The Bitter Lesson favors scalable general search and learning over hand-encoding final solutions. AlphaEvolve uses LLM-generated program changes, evolutionary search and objective feedback to turn more computation into better algorithms, illustrating that principle. However humans still define the problem, starting program and evaluator; AlphaEvolve mainly applies where candidate solutions can be automatically checked, so it does not establish the lesson for every scientific task.

Required facts:

- Connects Sutton’s scalable search/learning principle to AlphaEvolve’s program search/evolution.
- AlphaEvolve grounds candidate selection in automated evaluations.
- Humans supply problem/evaluator; tasks lacking automated evaluators are a limitation.

Source support:

- [articles/bitter-lesson-2019.md](<../../articles/bitter-lesson-2019.md>)
  - Breakthroughs come from scaling search and learning.
- [articles/alphaevolve-2025.md](<../../articles/alphaevolve-2025.md>)
  - A human defines the "what": a problem, an evaluation function, and an initial program.
  - The main limitation is needing an automated evaluator.

## Q13

**synthesis / hard**

Compare Contextual Retrieval with the just-in-time approach in Effective context engineering. Where is context added or loaded in each approach, and what trade-off does each introduce?

**Reference answer:** Contextual Retrieval adds 50–100 tokens of LLM-generated document-specific context to each chunk before both embedding and BM25 indexing; it adds preprocessing/model work and must be refreshed when documents change. Just-in-time agents retain identifiers and load source data through tools at runtime, conserving working context but adding exploration latency and requiring good tools/heuristics. They can be combined in a hybrid strategy.

Required facts:

- Contextual Retrieval enriches chunks before dense and BM25 indexing.
- Its preprocessing adds LLM calls and needs updates when documents change.
- Just-in-time loads data from references during runtime, with exploration latency/tool-design costs.

Source support:

- [articles/contextual-retrieval-2024.md](<../../articles/contextual-retrieval-2024.md>)
  - The resulting 50-100 token text is prepended to the chunk.
  - Contextualization adds an indexing-time LLM call per chunk.
- [articles/effective-context-engineering-2025.md](<../../articles/effective-context-engineering-2025.md>)
  - an agent keeps lightweight identifiers such as file paths, stored queries and web links, and loads data with tools at runtime.
  - runtime exploration is slower than retrieving pre-computed data

## Q14

**synthesis / hard**

How do Why We Think and The State Of LLMs 2025 describe the appeal of verifiable rewards for reasoning models, and what do they say about process reward models?

**Reference answer:** Rule-based correctness checks on math/code give scalable rewards without costly human-written responses or preference labels. Why We Think reviews DeepSeek-R1’s rule-based format/accuracy rewards and reports R1’s unsuccessful process reward model attempts because defining step rewards is difficult and invites hacking. The later State review says PRMs were unsuccessful in R1 but revived in DeepSeekMath-V2 using a second LLM judge. This is a reported evolution, not a claim that all PRMs are solved or impossible.

Required facts:

- Verifiable rewards use deterministic/rule-based correctness checks, especially math/code.
- Why We Think reports difficulty/reward hacking in R1 process reward models.
- State review reports later DeepSeekMath-V2 PRM revival with an LLM judge.

Source support:

- [articles/why-we-think-2025.md](<../../articles/why-we-think-2025.md>)
  - reasoning-oriented RL with rule-based format and accuracy rewards
  - process reward models, which were hard to define and prone to reward hacking
- [articles/state-of-llms-2025.md](<../../articles/state-of-llms-2025.md>)
  - RLVR uses deterministic correctness checks (typically math and code)
  - process reward models (PRMs), listed as an unsuccessful attempt in the R1 paper, revived in DeepSeekMath-V2 with a second LLM as judge.

## Q15

**precise_complex / hard**

Using the Contextual Retrieval article’s top-20 table, how much does failure rate drop in percentage points and relative terms from standard embeddings to contextual embeddings plus contextual BM25 plus reranking? What candidate and final chunk counts are used for reranking?

**Reference answer:** Failure rate falls from 5.7% to 1.9%: a 3.8 percentage-point drop, or approximately 66.7% relative reduction (reported as 67%). Reranking takes an initial 150 chunks and passes the top 20 to the generator. This is retrieval failure rate (1−recall@20), not an answer-quality improvement percentage.

Required facts:

- Uses 5.7% baseline and 1.9% final failure rate.
- Computes 3.8 percentage points and ~66.7%/67% relative reduction.
- Reranks 150 candidates and passes top 20.
- Distinguishes retrieval failure from final-answer accuracy.

Source support:

- [articles/contextual-retrieval-2024.md](<../../articles/contextual-retrieval-2024.md>)
  - | Standard embeddings (baseline) | 5.7% |
  - | + Reranking (Cohere) | 1.9% | 67% |
  - Retrieve an initial top 150 chunks
  - The metric is 1 minus recall@20

## Q16

**precise_complex / hard**

Within the AI 2027 scenario, put these developments in chronological order with their months: Agent-2’s near-continuous training, the theft of Agent-2’s weights, and the breakthroughs leading to Agent-3. What two breakthroughs are named for Agent-3? Treat the text as a scenario rather than verified history.

**Reference answer:** January 2027: Agent-2 undergoes almost continuous reinforcement learning with daily weight updates. February 2027: its weights are stolen. March 2027: algorithmic breakthroughs lead to Agent-3—neuralese recurrence and memory, and iterated distillation and amplification. These are events in the article’s forecast scenario, not established historical facts.

Required facts:

- January 2027 almost-continuous Agent-2 training.
- February 2027 theft.
- March 2027 Agent-3 breakthroughs.
- Names neuralese recurrence/memory and iterated distillation/amplification.
- Frames events as scenario/forecast.

Source support:

- [articles/AI 2027.md](<../../articles/AI 2027.md>)
  - ## January 2027: Agent-2 Never Finishes Learning
  - ## February 2027: China Steals Agent-2
  - ## March 2027: Algorithmic Breakthroughs
  - higher-bandwidth thought process (neuralese recurrence and memory)
  - (iterated distillation and amplification).
  - We wrote a scenario that represents our best guess

## Q17

**precise_complex / hard**

Why would it be misleading to say AlphaEvolve’s 48-multiplication result is worse than AlphaTensor’s 47? Include the matrix size, arithmetic setting, and baseline that AlphaEvolve improved.

**Reference answer:** AlphaEvolve’s result uses 48 scalar multiplications for 4×4 complex-valued matrices, improving the 49 from applying Strassen recursively in characteristic-zero arithmetic. AlphaTensor’s 47 was over binary GF(2) arithmetic. Different fields mean the two counts are not directly comparable; 47 does not invalidate the complex-valued improvement.

Required facts:

- AlphaEvolve: 4x4 complex-valued matrices and 48 multiplications.
- Improves recursive Strassen’s 49 in characteristic zero.
- AlphaTensor’s 47 is binary GF(2), so raw counts are not directly comparable.

Source support:

- [articles/alphaevolve-2025.md](<../../articles/alphaevolve-2025.md>)
  - For 4x4 complex-valued matrices, rank 48 beats the 49 from applying Strassen recursively
  - AlphaTensor had only reached 47 over binary (GF(2)) arithmetic.

## Q18

**robustness / medium**

Does the Code execution with MCP article establish that every MCP workload becomes 98.7% faster? Explain what the reported 98.7% number actually measures and one cost of the approach.

**Reference answer:** No. The example reduces tool-definition token usage from 150,000 to 2,000 tokens, described as 98.7% time/cost savings; it is not a controlled guarantee of end-to-end latency for every workload. Agent-generated code requires a secure sandbox, resource limits and monitoring, adding operational complexity.

Required facts:

- Rejects universal 98.7% latency guarantee.
- Identifies example token reduction from 150000 to 2000.
- Mentions secure execution/sandbox/resource/monitoring operational overhead.

Source support:

- [articles/Code execution with MCP.md](<../../articles/Code execution with MCP.md>)
  - This reduces the token usage from 150,000 tokens to 2,000 tokens
  - Running agent-generated code requires a secure execution environment
  - These infrastructure requirements add operational overhead

## Q19

**robustness / medium**

ตามบทความ Building effective agents ถ้าต้องแยกคำถามลูกค้าไปยังโมเดลหรือพรอมป์ต์เฉพาะทาง ควรใช้รูปแบบใด และต่างจาก orchestrator-workers อย่างไร? กรุณาตอบเป็นภาษาไทย

**Reference answer:** ควรใช้ routing คือจำแนกอินพุตแล้วส่งไปยังพรอมป์ต์ เครื่องมือ หรือโมเดลที่เชี่ยวชาญ ส่วน orchestrator-workers ให้ LLM กลางแบ่งงานและมอบหมายงานย่อยแบบไดนามิกระหว่างทำงาน แล้วสังเคราะห์ผล ไม่ใช่เพียงเลือกเส้นทางจากชนิดคำถามที่กำหนดไว้

Required facts:

- ตอบภาษาไทยและระบุ routing สำหรับการจัดประเภทคำถามแล้วส่งไปยังผู้เชี่ยวชาญ.
- orchestrator-workers ใช้ LLM กลางแบ่งและมอบหมายงานย่อยระหว่างทำงานแบบไดนามิก.

Source support:

- [articles/building-effective-agents-2024.md](<../../articles/building-effective-agents-2024.md>)
  - **Routing.** Classify an input and send it to a specialized prompt, tool or process.
  - **Orchestrator-workers.** A central LLM breaks down the task on the fly, delegates to worker LLMs and synthesizes the results.

## Q20

**robustness / hard**

Do the Mapping the Mind and Tracing the thoughts articles show that interpretability has already eliminated hallucinations or made deployed models reliably safe? State what the evidence supports and what it leaves unproven.

**Reference answer:** No. Mapping the Mind demonstrates interpretable features and causal steering but says practical safety value is unproven and coverage is incomplete. Tracing the thoughts offers partial mechanistic explanations, including a default-refusal/known-entity account of hallucinations, but captures only part of computation and may include tool artifacts. Neither establishes eliminated hallucinations or reliably safe deployment.

Required facts:

- Rejects claim that hallucinations are eliminated or reliable safety is established.
- Mapping supports feature discovery/steering but practical safety value remains unproven.
- Tracing provides partial mechanisms, including hallucination/refusal circuitry, with incomplete coverage/artifact risks.

Source support:

- [articles/mapping-mind-of-llm-2024.md](<../../articles/mapping-mind-of-llm-2024.md>)
  - It has yet to be shown that safety-relevant features can actually make models safer in practice.
- [articles/tracing-thoughts-of-llm-2025.md](<../../articles/tracing-thoughts-of-llm-2025.md>)
  - A default-on circuit makes the model say it lacks the information to answer.
  - Even on short, simple prompts, the method captures only a fraction of the model's total computation.
  - Observed mechanisms may include artifacts of the tools
