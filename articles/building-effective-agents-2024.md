---
id: building-effective-agents-2024
title: "Building effective agents"
type: article
authors: ["Erik Schluntz", "Barry Zhang"]
organizations: ["Anthropic"]
published: 2024-12-19
venue: "Anthropic Engineering blog (anthropic.com)"
url: "https://www.anthropic.com/research/building-effective-agents"
pdf_url: ""
arxiv_id: ""
topics: [llm-agents, agentic-systems, workflows, tool-use, prompt-engineering, software-engineering]
key_concepts: [agentic-systems, workflows-vs-agents, augmented-llm, prompt-chaining, routing, parallelization, orchestrator-workers, evaluator-optimizer, agent-computer-interface, poka-yoke-tools]
models: [Claude, Claude 3.5 Haiku, Claude 3.5 Sonnet]
datasets: [SWE-bench, SWE-bench Verified]
relations:
  - type: related_to
    target: model-context-protocol-2024
    note: "Recommends the newly released Model Context Protocol as one way to implement the augmented LLM's retrieval, tool and memory integrations."
  - type: related_to
    target: llm-powered-autonomous-agents-2023
    note: "Uses the same LLM + retrieval/tools/memory decomposition as Weng's survey, but from a production, simplicity-first perspective."
  - type: related_to
    target: react-reasoning-acting-2022
    note: "Its definition of an agent as an LLM using tools based on environmental feedback in a loop is the closed-loop reason-act pattern that ReAct introduced."
  - type: related_to
    target: rag-retrieval-augmented-generation-2020
    note: "Treats retrieval as a core augmentation of the base LLM building block and notes that a single LLM call with retrieval is often enough."
retrieved: 2026-11-10
---

# Building effective agents

## Summary

This Anthropic engineering post (December 19, 2024) gives practical guidance from working with dozens of teams building LLM agents and from building agents in-house. Its main message is that the most successful implementations used simple, composable patterns, not complex frameworks. The post separates two kinds of *agentic systems*. **Workflows** orchestrate LLMs and tools through predefined code paths. **Agents** are systems in which the LLM dynamically directs its own process and tool use. Starting from a basic building block, the *augmented LLM*, the post describes five workflow patterns (prompt chaining, routing, parallelization, orchestrator-workers, evaluator-optimizer) and then autonomous agents, with guidance on when each fits. It closes with three principles: simplicity, transparency, and a carefully designed agent-computer interface (ACI). Two appendices cover customer support and coding agents, and prompt engineering for tools.

## Problem & Motivation

"Agent" was being used for everything from fully autonomous long-running systems to fixed multi-step pipelines. Developers also tended to reach for heavy frameworks that obscure the underlying prompts and responses. The authors want to:

- give a clear vocabulary for agentic architectures
- warn against adding complexity too early, since agentic systems trade latency and cost for task performance
- describe the concrete patterns they have seen work in production

## Key Contributions

- A **definition split between workflows and agents**, both counted as "agentic systems".
- A **simplicity-first decision guide**: often you should not build an agentic system at all. Optimizing single LLM calls with retrieval and in-context examples is usually enough. Use workflows for predictable, well-defined tasks and agents when flexibility and model-driven decisions are needed at scale.
- **Advice on frameworks**: start with LLM APIs directly, and if you use a framework, understand what it does underneath.
- A **catalog of patterns**, each with when-to-use guidance and examples:
  - augmented LLM
  - prompt chaining
  - routing
  - parallelization (sectioning and voting)
  - orchestrator-workers
  - evaluator-optimizer
  - autonomous agents
- **Three principles** for agents: simplicity, transparency (show planning steps), and ACI design.
- **Tool prompt-engineering guidance**, including the HCI-to-ACI analogy and "poka-yoke" (mistake-proof) tool design, illustrated by Anthropic's SWE-bench agent.

## Method / Approach

The article is practitioner guidance organized as patterns of increasing complexity.

**Building block: the augmented LLM.** An LLM enhanced with retrieval, tools and memory, which current models can use actively by writing their own search queries, choosing tools and deciding what to retain. The recommendations are to tailor these capabilities to the use case and to give them easy, well-documented interfaces. The Model Context Protocol is offered as one way to integrate third-party tools.

**Workflows:**
- **Prompt chaining.** Break a task into sequential LLM calls, each processing the previous output. Programmatic "gates" can check intermediate steps. It suits tasks that split cleanly into fixed subtasks, trading latency for accuracy. Examples:
  - write marketing copy, then translate it
  - write an outline, check it against criteria, then write the document
- **Routing.** Classify an input and send it to a specialized prompt, tool or process. It separates concerns, so optimizing for one input type does not hurt others. Examples:
  - triaging customer-service queries
  - sending easy questions to smaller, cheaper models and hard ones to more capable models
- **Parallelization.** Run LLM calls at the same time and combine the results in code, in two forms:
  - *Sectioning* splits the work into independent subtasks. Examples are having one model screen for guardrails while another answers, and automated evals where each call scores a different aspect.
  - *Voting* runs the same task several times. Examples are multiple prompts reviewing code for vulnerabilities, and content-appropriateness checks with vote thresholds.
- **Orchestrator-workers.** A central LLM breaks down the task on the fly, delegates to worker LLMs and synthesizes the results. It differs from parallelization in that subtasks are not predefined. Examples:
  - coding changes spanning many files
  - multi-source search and analysis
- **Evaluator-optimizer.** One LLM generates and another evaluates and gives feedback in a loop. It fits when evaluation criteria are clear, when human feedback would measurably improve outputs, and when an LLM can give that feedback. Examples:
  - literary translation
  - multi-round search where the evaluator decides whether more searching is needed

**Agents.**
- An agent starts from a user command or discussion, then plans and operates independently, possibly checking back with the human.
- At each step it needs "ground truth" from the environment, such as tool results or code execution, to assess progress.
- It may pause at checkpoints or blockers, and it should have stopping conditions such as a maximum number of iterations.
- Implementation is often simple, typically "just LLMs using tools based on environmental feedback in a loop", so the toolset and its documentation matter most.
- Agents are for open-ended problems where the number of steps cannot be predicted or hardcoded, and they need some trust in the model's decisions.
- They cost more and errors can compound, so the authors recommend extensive testing in sandboxes and appropriate guardrails.
- Anthropic's own examples are a coding agent for SWE-bench tasks and the "computer use" reference implementation.

**Combining patterns.** The patterns are not prescriptive. Teams should measure performance, iterate, and add complexity only when it demonstrably improves outcomes.

## Results & Findings

The post is experience-based and reports qualitative findings, not benchmark tables:

- The most successful customer implementations used simple, composable patterns instead of complex frameworks or specialized libraries.
- Frameworks speed up getting started, but their abstraction layers can hide prompts and responses, make debugging harder and invite unnecessary complexity. Wrong assumptions about what a framework does internally are a common source of customer errors.
- With complex tasks, LLMs generally do better when each consideration gets its own LLM call. A guardrail check run as a separate call tends to beat a single call that handles both guardrails and the response.
- **Customer support** suits agents because it combines conversation with actions such as refunds and ticket updates, uses tools to pull data, and has measurable resolutions. Some companies use usage-based pricing that charges only for successful resolutions.
- **Coding agents** work well because code can be checked with tests, agents can iterate on test feedback, the problem space is structured, and quality is measurable. Anthropic's agents can solve real GitHub issues in SWE-bench Verified from the pull request description alone. Human review is still needed for broader system fit.
- **Tool design pays off.** While building the SWE-bench agent, Anthropic spent more time optimizing tools than the overall prompt. The model made mistakes with relative file paths after moving out of the root directory. Requiring absolute paths fixed this, and the model then used the tool "flawlessly".

## Key Concepts

- **Agentic system**: Any system that orchestrates LLMs and tools for multi-step work. It covers both workflows and agents.
- **Workflow**: LLMs and tools orchestrated through predefined code paths. It is predictable and consistent.
- **Agent**: An LLM that dynamically directs its own process and tool use and keeps control over how it accomplishes the task.
- **Augmented LLM**: The basic building block, an LLM with retrieval, tools and memory exposed through well-documented interfaces.
- **Prompt chaining**: Sequential LLM calls, each taking the previous output, optionally with programmatic gates.
- **Gate**: A programmatic check on an intermediate step that keeps a chain on track.
- **Routing**: Classifying an input and sending it to a specialized downstream prompt, tool or model.
- **Parallelization (sectioning / voting)**: Running independent subtasks at the same time, or the same task several times, and combining outputs in code.
- **Orchestrator-workers**: A central LLM that breaks down the task on the fly and delegates to worker LLMs.
- **Evaluator-optimizer**: A generate-then-critique loop between two LLM roles.
- **Environmental ground truth**: Feedback from tools or code execution that an agent uses at each step to assess progress.
- **Stopping conditions / checkpoints**: Iteration caps and human-feedback pauses that keep an agent under control.
- **Agent-computer interface (ACI)**: The design of tools, their parameters and their documentation for an LLM, which deserves as much effort as human-computer interface (HCI) design.
- **Poka-yoke tools**: Designing tool arguments so mistakes are harder to make, for example requiring absolute file paths.
- **Tool format guidance**: Give the model room to "think" first, keep formats close to text that occurs naturally on the internet, and avoid overhead such as line counting or string escaping. For example, code inside JSON is harder to write than code inside markdown, and diffs require knowing line counts up front.

## Limitations & Open Questions

- The guidance is qualitative and based on experience. It reports no controlled comparisons between patterns.
- Agents mean higher costs, compounding errors and reliance on trust in model decisions, and the article offers sandboxing and guardrails as mitigations, not solutions.
- Even in domains where agents verify their own work, such as code, human review remains necessary.
- The tooling landscape moves quickly. The live page now carries a note that much of the tooling it describes has changed since December 2024 and links to Anthropic's newer Managed Agents material. The framework list has been revised: the original named LangGraph, Amazon Bedrock's AI Agent framework, Rivet and Vellum, while the current page lists the Claude Agent SDK, AWS's Strands Agents SDK, Rivet and Vellum. The routing example's model names have also been updated, from Claude 3.5 Haiku and Sonnet to Claude Haiku 4.5 and Sonnet 4.5.

## Impact & Legacy

The post became a widely cited reference for practitioners building with LLMs. Its workflows-versus-agents distinction and its named patterns (prompt chaining, routing, parallelization, orchestrator-workers, evaluator-optimizer) became shared vocabulary for agent architecture. Its insistence on simplicity, measurement and incremental complexity, and the idea that tools are an agent-computer interface deserving careful design, shaped later thinking about agent tooling. It also connects directly to the Model Context Protocol as a way of standardizing the augmented LLM's tool integrations.

## Entities

- **People**: Erik Schluntz, Barry Zhang (authors)
- **Organizations**: Anthropic; AWS / Amazon (Bedrock AI Agent framework in the original, Strands Agents SDK in the revised page); LangChain (LangGraph, in the original); Rivet; Vellum
- **Models**: Claude; Claude 3.5 Haiku and Claude 3.5 Sonnet (original routing example); Claude Haiku 4.5 and Claude Sonnet 4.5 (revised example)
- **Datasets/Benchmarks**: SWE-bench, SWE-bench Verified
- **Tools/Frameworks**: Model Context Protocol (MCP), Claude Agent SDK, Strands Agents SDK, LangGraph, Amazon Bedrock AI Agent framework, Rivet, Vellum, Anthropic cookbook, Anthropic Workbench, "computer use" reference implementation

## Source

Schluntz, E., & Zhang, B. (2024, December 19). *Building effective agents*. Anthropic. https://www.anthropic.com/research/building-effective-agents (original version cross-checked via the Internet Archive snapshot of 2024-12-20)
