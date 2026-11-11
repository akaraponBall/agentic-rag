---
id: alphaevolve-2025
title: "AlphaEvolve: A Gemini-powered coding agent for designing advanced algorithms"
type: article
authors: ["Matej Balog", "Alexander Novikov", "Ngân Vũ", "Marvin Eisenberger", "Emilien Dupont", "Po-Sen Huang", "Adam Zsolt Wagner", "Sergey Shirobokov", "Borislav Kozlovskii", "Francisco J. R. Ruiz", "Abbas Mehrabian", "M. Pawan Kumar", "Abigail See", "Swarat Chaudhuri", "George Holland", "Alex Davies", "Sebastian Nowozin", "Pushmeet Kohli"]
organizations: ["Google DeepMind", "Google"]
published: 2025-05-14
venue: "Google DeepMind Blog (deepmind.google)"
url: "https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/"
pdf_url: "https://storage.googleapis.com/deepmind-media/DeepMind.com/Blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/AlphaEvolve.pdf"
arxiv_id: "2506.13131"
topics: [ai-agents, code-generation, algorithm-discovery, evolutionary-computation, ai-for-mathematics, systems-optimization, test-time-compute]
key_concepts: [evolutionary-coding-agent, automated-evaluation, program-database, prompt-sampler, llm-ensemble, diff-based-code-mutation, evaluation-cascade, meta-prompt-evolution, tensor-decomposition, map-elites-island-model]
models: [AlphaEvolve, Gemini 2.0 Flash, Gemini 2.0 Pro, FunSearch, AlphaTensor]
datasets: ["Matrix multiplication tensor decomposition targets", "50+ open mathematical construction problems", "Kissing number problem (11 dimensions)", "Borg data center workload snapshots (simulator)"]
relations:
  - type: applies
    target: flashattention-2022
    note: "AlphaEvolve was used to optimize the compiler-generated FlashAttention kernel, reporting up to a 32.5% speedup (stated in the source)."
  - type: related_to
    target: why-we-think-2025
    note: "The white paper frames AlphaEvolve as a test-time compute agent whose evolutionary search amplifies a base LLM; thematic link to test-time reasoning compute."
  - type: related_to
    target: bitter-lesson-2019
    note: "Thematic: AlphaEvolve scales general methods (LLM-guided search plus machine evaluation) rather than hand-engineered domain knowledge."
  - type: related_to
    target: llm-powered-autonomous-agents-2023
    note: "Thematic: AlphaEvolve is an LLM-driven agent loop (propose, execute, get feedback, retain memory of past attempts) specialized for code."
  - type: related_to
    target: deepseek-r1-2025
    note: "Thematic: both rely on automatically verifiable feedback (code execution and scoring) as the signal that makes LLM outputs reliable."
retrieved: 2026-11-10
---

# AlphaEvolve: A Gemini-powered coding agent for designing advanced algorithms

## Summary

In May 2025 Google DeepMind announced AlphaEvolve, an evolutionary coding agent that uses large language models to discover and optimize general-purpose algorithms. The system pairs an ensemble of Gemini models, which propose code changes, with automated evaluators that run and score every candidate program, and an evolutionary database that decides which programs inspire the next round. It extends DeepMind's 2023 FunSearch work by evolving entire codebases, in any language, rather than a single short Python function. Inside Google, AlphaEvolve-discovered code has recovered on average 0.7% of worldwide compute through a Borg scheduling heuristic, sped up a Gemini training kernel by 23% (cutting Gemini training time by 1%), simplified a TPU arithmetic circuit, and sped up a FlashAttention kernel by up to 32.5%. In mathematics it found a 48-multiplication algorithm for 4x4 complex-valued matrices, the first improvement over Strassen's 1969 approach in that setting, and improved the best known constructions on about 20% of more than 50 open problems, including a new kissing-number lower bound in 11 dimensions.

## Problem & Motivation

Getting LLM pipelines all the way to genuinely new scientific or practical discoveries remains hard, partly because models make incorrect suggestions. AlphaEvolve targets problems where a candidate solution can be checked automatically by a program, which covers much of mathematics, computer science and systems optimization. Grounding LLM proposals in code execution and objective metrics lets it filter out wrong ideas and hill-climb on measurable quality. Its predecessor FunSearch (2023) showed that LLM-guided evolution of functions can produce provably correct new knowledge. But, per the white paper's comparison, FunSearch evolved only 10-20 lines of Python, needed fast evaluations (about 20 minutes on one CPU) and millions of LLM samples, and optimized a single metric. AlphaEvolve evolves hundreds of lines in any language, tolerates hours-long parallel evaluations, needs only thousands of samples, and optimizes multiple metrics.

## Key Contributions

- **A general evolutionary coding agent** that orchestrates LLM code proposals, automatic evaluation and an evolutionary program database in an autonomous loop.
- **Whole-codebase evolution** across several functions in any language, using an LLM ensemble of Gemini Flash (breadth) and Gemini Pro (depth).
- **Production impact at Google**: data center scheduling (Borg), Gemini kernel tiling, TPU circuit design (Verilog), and compiler-level FlashAttention optimization.
- **New mathematical results**: improved tensor-decomposition algorithms for 14 matrix multiplication targets, including rank 48 for 4x4 complex matrices, plus new constructions on roughly 20% of 50+ open problems.
- **Ablation evidence** (white paper) that evolution, rich prompt context, meta-prompt evolution, full-file evolution and strong LLMs each contribute materially.

## Method / Approach

**The loop (blog and white paper).** A human defines the "what": a problem, an evaluation function, and an initial program. AlphaEvolve figures out the "how". A distributed controller loop repeatedly (1) samples a parent program and some "inspiration" programs from the program database, (2) has the prompt sampler build a prompt from them, (3) asks the LLM ensemble for code modifications, (4) applies the resulting diff to create a child program, (5) runs the evaluators on it, and (6) adds the child and its scores back to the database.

**Details from the white paper (not the blog post):**

- **Task specification.** The user supplies an `evaluate` function that maps a solution to a dictionary of scalar metrics, all to be maximized. Code regions to evolve are marked with `# EVOLVE-BLOCK-START` / `# EVOLVE-BLOCK-END` comments, and the surrounding code acts as a fixed skeleton. The initial implementation can be rudimentary, for instance functions that return constants.
- **Choice of abstraction.** One can evolve the raw solution, a constructor function (the FunSearch approach), a bespoke search algorithm, or both together. Constructor functions are hypothesized to suit symmetric solutions, custom search non-symmetric ones.
- **Prompt sampling.** Prompts contain previously discovered programs and their scores, plus optional explicit context (instructions, equations, code, literature such as PDFs), stochastic formatting for diversity, rendered evaluation results, and *meta prompt evolution*, where LLM-suggested instructions are co-evolved in their own database.
- **Output format.** LLMs return changes as SEARCH/REPLACE diff blocks for targeted edits, or full rewrites for short code.
- **Models.** An ensemble of Gemini 2.0 Flash, for high throughput of candidates, and Gemini 2.0 Pro, for occasional breakthrough-quality suggestions. The system is model-agnostic but improves as the base LLM improves.
- **Evaluation.** Options include an *evaluation cascade*, where candidates must pass progressively harder test stages and faulty programs are pruned early; LLM-generated feedback for hard-to-formalize qualities such as simplicity; and parallelized evaluation, which makes it feasible to spend on the order of 100 compute-hours per candidate. Optimizing several metrics at once often improved even a single target metric, plausibly by diversifying the programs shown in prompts.
- **Evolution.** The program database balances exploration and exploitation with an algorithm inspired by MAP-Elites and island-based population models.
- **Infrastructure.** An asynchronous pipeline (Python asyncio) of controller, LLM samplers and evaluation nodes, optimized for throughput of ideas under a compute budget.

**Math via evolved search heuristics (white paper).** For most math problems AlphaEvolve evolved search heuristics, not constructions. Each generation's heuristic got a fixed time budget (e.g., 1,000 seconds) and the best construction so far, and was selected for improving it. Final constructions often came from a sequence of specialized heuristics. For matrix multiplication it started from a standard gradient-based tensor decomposition setup (initializer, reconstruction loss, Adam optimizer) and evolved changes to the optimizer, initialization, loss and hyperparameter sweep. The blog notes one such improvement took 15 mutations.

## Results & Findings

**Computing infrastructure (blog, with white-paper detail):**
- **Borg scheduling**: a simple heuristic that scores machines for pending jobs, framed as two-dimensional vector bin packing over CPU and memory, has been in production for over a year and recovers on average 0.7% of Google's fleet-wide compute that would otherwise be stranded. It was chosen over a deep RL approach because readable code is interpretable, debuggable, predictable and easy to deploy.
- **Gemini kernel engineering**: a tiling heuristic for a Pallas matrix-multiplication kernel gave an average 23% kernel speedup over the expert-designed heuristic and a 1% reduction in Gemini's overall training time. Optimization time dropped from weeks (blog) or several months (white paper) of expert effort to days of automated experiments. The authors note this is Gemini helping optimize its own training.
- **TPU hardware**: a Verilog rewrite removed unnecessary bits from a highly optimized matrix-multiplication arithmetic circuit. It passed verification and was integrated into an upcoming TPU. The white paper notes downstream synthesis tools also independently caught this improvement.
- **FlashAttention**: optimizing XLA-generated intermediate representations gave up to 32.5% speedup (blog). The white paper reports a 32% kernel speedup plus a 15% speedup in pre- and postprocessing.

**Mathematics:**
- Matrix multiplication: state-of-the-art improvements on 14 targets. For 4x4 complex-valued matrices, rank 48 beats the 49 from applying Strassen recursively, an open problem for 56 years over characteristic-0 fields. AlphaTensor had only reached 47 over binary (GF(2)) arithmetic.
- Over 50 open problems in analysis, geometry, combinatorics and number theory: matched the best known constructions in about 75% of cases and improved them in about 20%, starting from simple or random constructions. Examples in the white paper include autocorrelation inequalities, an uncertainty principle, Erdős's minimum overlap problem, hexagon and circle packings, and Heilbronn-type problems.
- Kissing number in 11 dimensions: a configuration of 593 spheres, beating the previous record of 592.
- Ablations on tensor decomposition and kissing numbers (white paper): removing evolution, prompt context, meta-prompt evolution or full-file evolution, or using only a small base LLM, each significantly degraded results.

## Key Concepts

- **Evolutionary coding agent**: an LLM-driven system that iteratively mutates programs and keeps the best by measured fitness.
- **Automated evaluator**: user-provided code (`evaluate`) that runs a candidate and returns scalar scores. It is AlphaEvolve's grounding against LLM errors.
- **Prompt sampler**: the component that assembles prompts from past programs, scores, context and instructions.
- **Program database**: an evolutionary store of scored programs that resurfaces promising ideas while preserving diversity.
- **MAP-Elites / island models**: quality-diversity and subpopulation strategies that inspired the database's exploration-exploitation balance.
- **LLM ensemble (Flash + Pro)**: mixing a fast model for breadth with a stronger model for depth.
- **EVOLVE-BLOCK markers**: comment annotations that mark which code regions may be evolved.
- **SEARCH/REPLACE diffs**: the edit format LLMs use to propose targeted code changes.
- **Evaluation cascade**: staged tests of increasing difficulty that prune weak candidates cheaply.
- **Meta prompt evolution**: co-evolving the prompt instructions themselves alongside solutions.
- **Tensor decomposition / tensor rank**: representing matrix multiplication as a 3D tensor. A rank-r decomposition gives an algorithm with r scalar multiplications.
- **Kissing number**: the maximum number of non-overlapping unit spheres that can touch a central unit sphere in a given dimension.
- **Stranded resources**: machine capacity left unusable because one resource (e.g., memory) is exhausted while another (e.g., CPU) is free.
- **Tiling heuristic**: a rule choosing how to split a large matrix multiplication into sub-blocks for an accelerator kernel.
- **Test-time compute agent**: the white paper's framing of AlphaEvolve as a way to turn extra inference-time computation and machine feedback into capability.

## Limitations & Open Questions

- The main limitation is needing an automated evaluator. Problems requiring manual or physical experimentation, as in much of the natural sciences, fall outside its scope, and LLM-provided evaluation is supported but not optimized.
- Gains on infrastructure are described as moderate, and the feedback loop to improve the next AlphaEvolve (via better Gemini models) takes months.
- Some contributions were modest or also findable by other tools (the TPU bit-removal was independently caught by synthesis tools).
- Many math improvements are small margins (e.g., 593 versus 592 spheres), and many matched constructions may already be optimal.
- The white paper raises distilling AlphaEvolve-augmented performance back into base models as an open next step.
- At announcement the system was internal, with only a planned Early Access Program for selected academics.

## Impact & Legacy

AlphaEvolve is an example of LLMs producing verifiable new mathematical results and of an LLM agent improving the infrastructure, kernels and hardware used to train its own base models. It brings two lines of DeepMind work, AlphaTensor (matrix multiplication) and FunSearch (LLM-guided program search), into one general agent. It supports the case that LLM generation plus automatic verification and search is a practical discovery method wherever a good evaluator exists, and the announcement names material science, drug discovery and sustainability as candidate domains. The white paper was later posted on arXiv (2506.13131, June 2025).

## Entities

- **People**: Matej Balog, Alexander Novikov, Ngân Vũ, Marvin Eisenberger, Emilien Dupont, Po-Sen Huang, Adam Zsolt Wagner, Sergey Shirobokov, Borislav Kozlovskii, Francisco J. R. Ruiz, Abbas Mehrabian, M. Pawan Kumar, Abigail See, Swarat Chaudhuri, George Holland, Alex Davies, Sebastian Nowozin, Pushmeet Kohli (developers); Terence Tao, Javier Gomez Serrano, Jordan Ellenberg (mathematicians who suggested problems); Strassen (1969 matrix multiplication algorithm, referenced); Erdős (minimum overlap problem, referenced)
- **Organizations**: Google DeepMind, Google, People + AI Research (PAIR) team
- **Models**: AlphaEvolve, Gemini 2.0 Flash, Gemini 2.0 Pro, Gemini (models being trained), FunSearch, AlphaTensor
- **Datasets/Benchmarks**: matrix multiplication tensor targets (e.g., 4x4x4), 50+ open math problems (autocorrelation inequalities, uncertainty principle, Erdős minimum overlap, kissing numbers, hexagon/circle packing, Heilbronn problems), Borg workload snapshots for simulation, Gemini kernel input shapes
- **Tools/Frameworks**: Borg, TPU, Verilog / RTL, JAX, Pallas, XLA, FlashAttention, Python asyncio, MAP-Elites, island models, Google Colab (results notebook)

## Source

AlphaEvolve team (Google DeepMind). "AlphaEvolve: A Gemini-powered coding agent for designing advanced algorithms." Google DeepMind Blog, 14 May 2025. https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/ (redirected from the /discover/blog/ URL). Method, ablation and per-problem details are from the accompanying white paper: Novikov, Vũ, Eisenberger, Dupont, Huang, Wagner, Shirobokov, Kozlovskii, Ruiz, Mehrabian, Kumar, See, Chaudhuri, Holland, Davies, Nowozin, Kohli and Balog, "AlphaEvolve: A coding agent for scientific and algorithmic discovery," https://storage.googleapis.com/deepmind-media/DeepMind.com/Blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/AlphaEvolve.pdf (also arXiv:2506.13131, submitted 16 June 2025).
