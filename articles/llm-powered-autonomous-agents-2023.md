---
id: llm-powered-autonomous-agents-2023
title: "LLM Powered Autonomous Agents"
type: article
authors: ["Lilian Weng"]
organizations: []
published: 2023-06-23
venue: "Lil'Log (lilianweng.github.io)"
url: "https://lilianweng.github.io/posts/2023-06-23-agent/"
pdf_url: ""
arxiv_id: ""
topics: [llm-agents, planning, memory, tool-use, survey, autonomous-agents]
key_concepts: [agent-system-overview, task-decomposition, self-reflection, short-term-memory, long-term-memory, maximum-inner-product-search, approximate-nearest-neighbors, tool-use, natural-language-interface]
models: [ReAct, Reflexion, Tree of Thoughts, Toolformer, TALM, MRKL, HuggingGPT, ChemCrow, Generative Agents, AutoGPT, GPT-Engineer, BabyAGI, Chain of Hindsight, Algorithm Distillation, LLM+P, GPT-4, ChatGPT]
datasets: [HotpotQA, FEVER, ALFWorld, WebShop, API-Bank]
relations:
  - type: related_to
    target: chain-of-thought-prompting-2022
    note: "Presents chain of thought as the standard prompting technique for task decomposition in an agent's planning component."
  - type: related_to
    target: tree-of-thoughts-2023
    note: "Covers Tree of Thoughts as the extension of CoT to multi-path, BFS/DFS-searched task decomposition."
  - type: related_to
    target: react-reasoning-acting-2022
    note: "Uses ReAct's Thought/Action/Observation loop as a core example of reasoning-guided acting and the basis for Reflexion."
  - type: related_to
    target: toolformer-2023
    note: "Cites Toolformer (with TALM) as the main example of finetuning an LM to use external tool APIs."
  - type: related_to
    target: rag-retrieval-augmented-generation-2020
    note: "Its long-term memory component, an external vector store queried with fast MIPS retrieval, is the retrieval-augmentation pattern applied to agent memory."
retrieved: 2026-11-10
---

# LLM Powered Autonomous Agents

## Summary

Lilian Weng's long-form blog post (June 2023) surveys how to build autonomous agents with a large language model as the core controller, or "brain". It was prompted by proof-of-concept demos such as AutoGPT, GPT-Engineer and BabyAGI. The post organizes the design space into three components that work alongside the LLM. **Planning** covers task decomposition and self-reflection. **Memory** covers short-term in-context memory and long-term external memory accessed by vector retrieval. **Tool use** covers calling external APIs for information and capabilities the model weights lack. Each component is illustrated with research methods, including Chain of Thought, Tree of Thoughts, ReAct, Reflexion, Chain of Hindsight, Algorithm Distillation, MRKL, Toolformer, HuggingGPT and API-Bank. The post then covers case studies (ChemCrow, an autonomous scientific-experiment agent, and Generative Agents), excerpts of AutoGPT and GPT-Engineer prompts, and three common challenges: finite context, long-horizon planning, and the unreliable natural-language interface.

## Problem & Motivation

By mid-2023, demos had shown that an LLM could be framed as a general problem solver, not just a text generator. Methods for making that work were scattered across papers on prompting, reflection, retrieval and tool use. The post gives a unified mental model of an agent system: an LLM controller plus planning, memory and tools. It maps each research thread onto that model so that practitioners and researchers can see how the pieces fit together and where the gaps are.

## Key Contributions

- A widely referenced **agent architecture**: an LLM as the brain, plus *Planning* (subgoal decomposition, reflection and refinement), *Memory* (short-term and long-term) and *Tool use*.
- A survey of **planning methods**:
  - *task decomposition*: CoT, ToT, simple prompting or task-specific instructions or human input, and LLM+P with external classical planners using PDDL
  - *self-reflection*: ReAct, Reflexion, Chain of Hindsight and Algorithm Distillation
- An **analogy between human memory and agent memory**:
  - sensory memory ↔ embeddings
  - short-term memory ↔ in-context learning
  - long-term memory ↔ an external vector store
- A primer on **MIPS / approximate nearest neighbor** algorithms: LSH, ANNOY, HNSW, FAISS and ScaNN.
- A survey of **tool use**: MRKL, TALM and Toolformer, ChatGPT Plugins and OpenAI function calling, HuggingGPT's four-stage pipeline, and the API-Bank benchmark's three levels of evaluation.
- **Case studies and prompt excerpts** from ChemCrow, Boiko et al.'s scientific-discovery agent, Generative Agents, AutoGPT and GPT-Engineer.
- A short list of **open challenges** for LLM-centered agents.

## Method / Approach

The post is a synthesis, not an experiment. It combines a component-based framework with descriptions of each method.

**Planning: task decomposition.**
- *Chain of thought* has the model "think step by step", using more test-time computation to break hard tasks into simpler steps.
- *Tree of Thoughts* generates multiple thoughts at each step, forming a tree. The tree is searched with BFS or DFS, and each state is evaluated by a classifier prompt or by majority vote.
- Decomposition can also come from simple prompts ("Steps for XYZ.\n1."), task-specific instructions, or human input.
- *LLM+P* translates a problem into PDDL, calls a classical planner, and translates the plan back into language. This assumes a domain PDDL and a planner are available.

**Planning: self-reflection.**
- *ReAct* extends the action space with language, giving a repeated loop of `Thought / Action / Observation` steps.
- *Reflexion* uses an RL-style setup with binary rewards and ReAct's action space.
  - A heuristic flags inefficient trajectories and hallucination, defined as consecutive identical actions that produce the same observation.
  - Two-shot (failed trajectory, ideal reflection) examples generate reflections.
  - Up to three reflections are kept in working memory.
- *Chain of Hindsight* finetunes on sequences of past outputs annotated with feedback and ranked by reward, so the model learns to produce progressively better outputs.
  - It adds a pretraining-likelihood regularizer.
  - It masks 0–5% of past tokens to prevent copying.
- *Algorithm Distillation* applies the same idea across RL episodes, using behavior cloning over learning histories so that the model learns the RL process itself, which gives in-context RL.
  - It needs multi-episode contexts of 2–4 episodes.
  - Its performance approaches RL² while using only offline RL.

**Memory.**
- The human memory types are sensory, short-term or working (about 7 items, 20–30 seconds), and long-term. Long-term memory is either explicit (episodic and semantic) or implicit (procedural).
- For agents, the context window is short-term memory, limited by the Transformer's finite context.
- Long-term memory is an external vector store queried with maximum inner-product search, usually through ANN algorithms that trade a little accuracy for large speedups:
  - LSH uses hashing into buckets.
  - ANNOY uses random-projection trees.
  - HNSW uses hierarchical small-world graphs.
  - FAISS uses clustering-based vector quantization.
  - ScaNN uses anisotropic vector quantization.

**Tool use.**
- *MRKL* routes queries from a general LLM to neural or symbolic expert modules. Its calculator experiments found that extracting arguments from verbal math problems was hard for a 7B Jurassic-1 model.
- *TALM* and *Toolformer* finetune LMs to call APIs, keeping annotations that improve outputs.
- *ChatGPT Plugins* and *function calling* are practical deployments of tool use.
- *HuggingGPT* uses ChatGPT as a planner over HuggingFace models in four stages: task planning, model selection, task execution and response generation.
- *API-Bank* contains 53 APIs and 264 annotated dialogues with 568 API calls. It evaluates agents at three levels: calling an API, retrieving the right API, and planning multiple calls.

## Results & Findings

The post mostly reports findings from the works it surveys:

- **ReAct** beats an Act-only baseline on both knowledge-intensive tasks (HotpotQA, FEVER) and decision-making tasks (ALFWorld, WebShop).
- **Reflexion**: on ALFWorld, hallucination is a more common failure than inefficient planning.
- **ChemCrow** gives an LLM 13 expert-designed chemistry tools in a LangChain ReAct-style loop.
  - LLM-based evaluation rated GPT-4 and ChemCrow about equal.
  - Expert human evaluation found ChemCrow far better.
  - Weng's takeaway is that LLMs may not be able to judge their own work in domains that need deep expertise.
- **Boiko et al. (2023)**: in a chemical-weapons risk test, the agent accepted 4 of 11 (36%) synthesis requests. Of the 7 it rejected, 5 were rejected after a web search and 2 from the prompt alone.
- **Generative Agents**: 25 LLM-driven characters in a sandbox inspired by The Sims.
  - Each agent has a memory stream.
  - Retrieval scores memories by recency, importance and relevance.
  - Reflection prompts the LM with the 100 most recent observations to generate the 3 most salient questions.
  - Planning and reacting turn these into actions.
  - The simulation produces emergent social behavior such as information diffusion, relationship memory, and coordinating a party.
- **AutoGPT** is a compelling demo but has reliability problems, and much of its code is output parsing. Its system prompt (goals, constraints, 20 commands, and a JSON response format with thoughts, reasoning, plan, criticism and speak) is reproduced in the post.

## Key Concepts

- **LLM-powered autonomous agent**: A system in which an LLM serves as the controller ("brain"), supported by planning, memory and tool use.
- **Task decomposition**: Breaking a large task into smaller subgoals, through CoT, ToT, prompting, task-specific instructions, human input or external planners.
- **Self-reflection**: An agent critiquing and refining its past actions to correct mistakes, as in ReAct, Reflexion, CoH and AD.
- **Short-term memory**: In-context learning within the model's finite context window.
- **Long-term memory**: An external store of embedded information, retrieved at query time.
- **Sensory memory (analogy)**: Learned embedding representations of raw inputs.
- **Maximum Inner Product Search (MIPS)**: Retrieving the stored vectors with the highest inner product with a query. It is usually approximated.
- **Approximate nearest neighbors (ANN)**: Fast retrieval algorithms (LSH, ANNOY, HNSW, FAISS, ScaNN) that give up a little recall for speed.
- **Tool use**: Calling external APIs for current information, code execution, proprietary data and similar capabilities missing from the weights.
- **MRKL routing**: A general LLM dispatching queries to specialized expert modules.
- **Memory stream / retrieval by recency, importance, relevance**: The memory architecture of Generative Agents.
- **Natural-language interface**: The text channel between the LLM and its memory and tools. Formatting errors and refusals make it unreliable.

## Limitations & Open Questions

The post lists three challenges:
- **Finite context length.** It limits history, instructions, API context and responses, and it constrains mechanisms such as self-reflection. Vector retrieval helps but is less expressive than full attention.
- **Long-term planning and task decomposition.** Planning over long histories and exploring the solution space remain hard, and LLMs struggle to adjust plans after unexpected errors.
- **Reliability of the natural-language interface.** Formatting errors and occasional refusals to follow instructions mean that much of agent demo code goes to parsing model output.

The case studies add two more caveats: LLM self-evaluation is unreliable in specialist domains, and agents with tool access pose dual-use risks in chemistry.

## Impact & Legacy

The post became one of the most widely shared references on LLM agents. Its "planning + memory + tool use" breakdown is a common way to describe agent architectures. It brings together the reasoning line of work (CoT, ToT, ReAct, Reflexion) and the tool and retrieval line (MRKL, Toolformer, HuggingGPT, vector-store memory) into one vocabulary. Later practitioner guidance on agents, which favors simple, composable patterns and an LLM augmented with retrieval, tools and memory, uses a very similar decomposition.

## Entities

- **People**: Lilian Weng (author); first authors of works discussed, as cited: Wei (CoT), Yao (ReAct, ToT), Shinn & Labash (Reflexion), Liu (Chain of Hindsight; LLM+P), Laskin (Algorithm Distillation), Karpas (MRKL), Parisi (TALM), Schick (Toolformer), Shen (HuggingGPT), Li (API-Bank), Bran (ChemCrow), Boiko (scientific-discovery agent), Joon Sung Park (Generative Agents), Miller (short-term memory capacity, 1956)
- **Organizations**: OpenAI (ChatGPT, ChatGPT Plugins, function calling), HuggingFace (model hub used by HuggingGPT), Google (ScaNN, via Google Blog), Facebook (FAISS)
- **Models**: ChatGPT, GPT-4, GPT-3.5 (AutoGPT delegation), Jurassic-1 (MRKL experiments); agent systems/methods: ReAct, Reflexion, Tree of Thoughts, Chain of Thought, Chain of Hindsight, Algorithm Distillation, LLM+P, MRKL, TALM, Toolformer, HuggingGPT, ChemCrow, Generative Agents, AutoGPT, GPT-Engineer, BabyAGI
- **Datasets/Benchmarks**: HotpotQA, FEVER, ALFWorld, WebShop, API-Bank, ann-benchmarks
- **Tools/Frameworks**: LangChain, vector stores, LSH, ANNOY, HNSW, FAISS, ScaNN, PDDL and classical planners, OpenAI ChatCompletion API

## Source

Weng, Lilian. (Jun 2023). "LLM Powered Autonomous Agents". Lil'Log. https://lilianweng.github.io/posts/2023-06-23-agent/
