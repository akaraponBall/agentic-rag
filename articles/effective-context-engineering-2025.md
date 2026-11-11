---
id: effective-context-engineering-2025
title: "Effective context engineering for AI agents"
type: article
authors: ["Prithvi Rajasekaran", "Ethan Dixon", "Carly Ryan", "Jeremy Hadfield"]
organizations: ["Anthropic"]
published: 2025-09-29
venue: "Anthropic Engineering blog (anthropic.com)"
url: "https://www.anthropic.com/research/effective-context-engineering-for-ai-agents"
pdf_url: ""
arxiv_id: ""
topics: [context-engineering, llm-agents, prompt-engineering, tool-use, long-horizon-tasks, agent-memory, multi-agent-systems]
key_concepts: [context-engineering, context-rot, attention-budget, right-altitude-prompting, just-in-time-context, progressive-disclosure, hybrid-retrieval, compaction, tool-result-clearing, structured-note-taking, sub-agent-architecture]
models: [Claude, Claude Sonnet 4.5, Claude Code]
datasets: []
relations:
  - type: builds_on
    target: building-effective-agents-2024
    note: "The post cites 'Building effective agents' and narrows its agent definition to 'LLMs autonomously using tools in a loop'."
  - type: related_to
    target: model-context-protocol-2024
    note: "MCP is listed as one of the components of the context state (alongside system instructions, tools, external data and message history) that context engineering must manage."
  - type: applies
    target: attention-is-all-you-need-2017
    note: "The post links the Transformer paper to explain the 'attention budget': every token attends to every other, giving n-squared pairwise relationships that are stretched thin as context grows."
  - type: related_to
    target: lost-in-the-middle-2023
    note: "Thematic (not cited): both document degraded use of information in long contexts; the post calls this 'context rot' and cites needle-in-a-haystack studies."
  - type: related_to
    target: contextual-retrieval-2024
    note: "Thematic: the post contrasts embedding-based pre-inference retrieval, the approach Contextual Retrieval improves, with agentic just-in-time retrieval and hybrids of the two."
retrieved: 2026-11-10
---

# Effective context engineering for AI agents

## Summary

This September 2025 post from Anthropic's Applied AI team argues that building with LLMs is moving from prompt engineering, finding the right words, to context engineering: choosing the configuration of tokens most likely to produce the desired behavior at every step of an agent's loop. Because of "context rot", context is a finite "attention budget" with diminishing returns, so the goal is "the smallest possible set of high-signal tokens" that maximize the chance of the desired outcome. The post applies this to system prompts, tools, examples and just-in-time retrieval. For tasks that exceed the context window it describes compaction, structured note-taking and sub-agent architectures, with examples from Claude Code and Claude playing Pokémon.

## Problem & Motivation

Early LLM work was mostly about crafting prompts for one-shot classification or generation. Agents, by contrast, run over many turns and long horizons, and they keep generating data that could be relevant to the next inference step. The whole context state must therefore be managed, not just the system prompt: instructions, tools, MCP, external data and message history. The post grounds the problem in model behavior and architecture:
- **Context rot.** Needle-in-a-haystack-style studies show that recall accuracy falls as token count rises, more gently for some models than others but present in all.
- **Attention scarcity.** In a transformer every token attends to every other, giving $n^2$ pairwise relationships for $n$ tokens. Longer contexts stretch the model's ability to capture them.
- **Training distribution.** Shorter sequences dominate training data, so models have less experience with context-wide dependencies.
- **Position interpolation.** Techniques that extend context length do so with some loss in the model's sense of token position.

The result is "a performance gradient rather than a hard cliff". Models remain capable at long contexts but lose precision in retrieval and long-range reasoning.

## Key Contributions

- A definition of **context engineering** as the natural successor to prompt engineering.
- The **attention budget** framing: every added token depletes a finite budget.
- Guidance for each **component of context**: system prompts, tools, examples and message history.
- The shift from up-front embedding retrieval to **just-in-time** and **hybrid** retrieval.
- Three techniques for **long-horizon tasks**, with guidance on when each fits.
- Product tie-ins: tool result clearing and a memory tool (public beta, launched with Claude Sonnet 4.5) on the Claude Developer Platform.

## Method / Approach

**System prompts at the right altitude.** Prompts should use clear, direct language at a "Goldilocks" level of specificity. At one extreme is brittle, hard-coded if-else logic that is costly to maintain. At the other is vague guidance that gives no concrete signals or wrongly assumes shared context. Organize prompts into sections such as `<background_information>` and `<instructions>`, delimited with XML tags or Markdown headers, though formatting matters less as models improve. Aim for the minimal information that fully specifies behavior (minimal is not the same as short). Test a minimal prompt on the best model first, then add instructions and examples for observed failure modes.

**Tools.** Tools define the contract between an agent and its information and action space. They should be self-contained, robust to error, clear in purpose, token-efficient in what they return, and should have descriptive, unambiguous parameters. A common failure is a bloated tool set with overlapping functions. If a human engineer cannot say definitively which tool applies in a situation, an agent cannot be expected to do better. A minimal viable tool set also makes context easier to maintain over long interactions.

**Examples.** The post recommends few-shot examples, but as a curated set of diverse, canonical examples rather than a laundry list of edge cases. For an LLM, it says, examples are the "pictures" worth a thousand words.

**Just-in-time retrieval.** Instead of pre-loading everything, an agent keeps lightweight identifiers such as file paths, stored queries and web links, and loads data with tools at runtime. Claude Code, for example, writes targeted queries and uses `head` and `tail` to analyze large data without loading whole objects into context. Reference metadata (folder hierarchy, file names, timestamps, file sizes) gives the agent useful signals. This enables **progressive disclosure**, where the agent builds understanding layer by layer and keeps only what it needs in working memory. The trade-off is that runtime exploration is slower than retrieving pre-computed data, and an agent needs good tools and heuristics to avoid dead ends.

**Hybrid strategy.** Claude Code loads CLAUDE.md files into context up front and uses glob and grep to fetch files just in time, avoiding stale indexes and complex syntax trees. Hybrids may suit less dynamic domains such as legal or finance work. The post's general advice remains "do the simplest thing that works".

**Long-horizon techniques.**
- **Compaction.** When a conversation nears the context limit, summarize it and restart with the summary. In Claude Code, the model compresses the message history, keeping architectural decisions, unresolved bugs and implementation details and discarding redundant tool output. It then continues with that summary plus the five most recently accessed files. Tune compaction prompts on complex traces: maximize recall first, then improve precision. Tool result clearing is described as one of the safest, lightest-touch forms of compaction.
- **Structured note-taking (agentic memory).** The agent writes notes to storage outside the context window, such as a to-do list or a NOTES.md file, and reads them back later.
- **Sub-agent architectures.** A lead agent holds the high-level plan while sub-agents with clean context windows do focused deep work. Each sub-agent may use tens of thousands of tokens but returns a condensed summary, often 1,000-2,000 tokens.

## Results & Findings

This is practitioner guidance, not a benchmark study. Observations include:
- Context rot appears across all models, though some degrade more gently than others.
- Claude playing Pokémon kept accurate tallies across thousands of game steps through notes alone, for example tracking 1,234 steps of training in Route 1 and Pikachu's progress of 8 of 10 target levels. Without being prompted on memory structure, it built maps of explored regions, recorded achievements and kept combat-strategy notes, then resumed multi-hour sequences after context resets.
- Anthropic's multi-agent research system showed a substantial improvement over single-agent systems on complex research tasks.
- When to use which technique: compaction for tasks needing extensive back-and-forth, note-taking for iterative development with clear milestones, and multi-agent architectures for complex research where parallel exploration pays off.
- Smarter models need less prescriptive engineering, so agent design is trending toward giving models more autonomy and less human curation.

## Key Concepts

- **Context**: the set of tokens included when sampling from an LLM.
- **Context engineering**: strategies for curating and maintaining the optimal set of tokens during inference, repeated at every step an agent runs. Prompt engineering (writing and organizing instructions) is its precursor.
- **Context rot**: declining recall and reasoning accuracy as the number of tokens in context grows.
- **Attention budget**: the finite capacity a model has for attending over its context, depleted by every added token.
- **Right altitude**: system-prompt specificity between brittle hard-coded logic and vague, assumption-laden guidance.
- **Minimal viable tool set**: a small, non-overlapping set of tools in which the right choice is always unambiguous.
- **Canonical examples**: a diverse, curated set of few-shot examples that portray expected behavior, in place of exhaustive edge-case rules.
- **Agent (working definition)**: LLMs autonomously using tools in a loop.
- **Just-in-time context**: keeping references and loading data into context through tools only when needed.
- **Progressive disclosure**: incrementally discovering relevant context through exploration, with each step informing the next.
- **Hybrid retrieval strategy**: some context loaded up front for speed, the rest explored autonomously.
- **Compaction**: summarizing a near-full context and restarting with the summary.
- **Tool result clearing**: removing raw outputs of old tool calls from the message history.
- **Structured note-taking / agentic memory**: persisting notes outside the context window and pulling them back in later.
- **Sub-agent architecture**: delegating focused work to sub-agents with clean contexts that return distilled summaries.
- **Context pollution**: irrelevant or stale information accumulating in context, which the authors expect to matter at any window size.

## Limitations & Open Questions

- Just-in-time exploration is slower than pre-computed retrieval and depends on careful tool and heuristic design. Without guidance, agents may misuse tools or chase dead ends.
- Compaction can be too aggressive and drop subtle context whose importance only appears later.
- The right level of autonomy depends on the task, and the post offers heuristics rather than a decision procedure.
- Claims such as the multi-agent improvement come from other Anthropic posts. No new quantitative evaluation is reported here.
- The authors expect the techniques to keep changing as models improve. Even so, they believe keeping long interactions coherent will remain central, and that bigger context windows will not remove pollution and relevance problems.

## Impact & Legacy

The post is Anthropic's main statement on "context engineering" as the discipline that succeeds prompt engineering for agent building, and it extends the earlier "Building effective agents" guidance. Its vocabulary (attention budget, right altitude, just-in-time context, compaction, agentic memory, sub-agents) maps directly onto features of Claude Code and the Claude Developer Platform, namely tool result clearing, the memory tool and a memory and context-management cookbook. Anthropic's follow-up "Code execution with MCP: Building more efficient agents" (November 2025) appears on the page as a related article.

## Entities

- **People**: Prithvi Rajasekaran, Ethan Dixon, Carly Ryan, Jeremy Hadfield (authors, Applied AI team); contributors Rafi Ayub, Hannah Moran, Cal Rueb, Connor Jennings; thanked: Molly Vorwerck, Stuart Ritchie, Maggie Vo
- **Organizations**: Anthropic (Applied AI team); Chroma (its "context rot" research is linked)
- **Models**: Claude, Claude Sonnet 4.5
- **Datasets/Benchmarks**: none (needle-in-a-haystack-style benchmarking is referenced generically)
- **Tools/Frameworks**: Claude Code, Claude Developer Platform, memory tool (public beta), tool result clearing, Model Context Protocol, CLAUDE.md, NOTES.md, glob, grep, head, tail, Bash, XML tags and Markdown headers for prompts, Claude Plays Pokémon, Anthropic's multi-agent research system, memory and context management cookbook

## Source

Rajasekaran, Prithvi; Dixon, Ethan; Ryan, Carly; Hadfield, Jeremy (Anthropic Applied AI team). "Effective context engineering for AI agents." Anthropic, 29 September 2025. Originally published at https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents, which now permanently redirects (HTTP 308) to https://www.anthropic.com/research/effective-context-engineering-for-ai-agents.
