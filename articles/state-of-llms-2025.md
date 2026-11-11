---
id: state-of-llms-2025
title: "The State Of LLMs 2025: Progress, Problems, and Predictions"
type: article
authors: ["Sebastian Raschka"]
organizations: ["Raschka AI Research (RAIR) Lab LLC"]
published: 2025-12-30
venue: "Ahead of AI (Substack newsletter, magazine.sebastianraschka.com)"
url: "https://magazine.sebastianraschka.com/p/state-of-llms-2025"
pdf_url: ""
arxiv_id: ""
topics: [llm-year-in-review, reasoning-models, post-training, reinforcement-learning, llm-architectures, inference-scaling, llm-evaluation, open-weight-models]
key_concepts: [rlvr, grpo, reasoning-models, mid-training, inference-time-scaling, process-reward-models, benchmaxxing, continual-learning, efficient-attention, text-diffusion-models]
models: [DeepSeek R1, DeepSeek V3, DeepSeek V3.2, DeepSeekMath-V2, OpenAI o1, GPT-4, GPT-4.5, GPT-5, gpt-oss, ChatGPT, Llama 4, Qwen3, Qwen3-Next, Kimi K2, Kimi Linear, NVIDIA Nemotron 3, Olmo 3, GLM 4.7, Mistral 3, Gemini Deep Think, Gemini Diffusion, LLaDA 2.0]
datasets: [ImageNet]
relations:
  - type: builds_on
    target: deepseek-r1-2025
    note: "The review treats DeepSeek R1 and its RLVR-with-GRPO recipe as the defining development of 2025 (stated)."
  - type: related_to
    target: lora-2021
    note: "Cited as an academic breakthrough and as 2023's focus point (LoRA SFT) in the year-by-year summary (stated)."
  - type: related_to
    target: dpo-direct-preference-optimization-2023
    note: "Cited as an example of influential, affordable academic research on reward-model-free alignment (stated)."
  - type: related_to
    target: model-context-protocol-2024
    note: "Named as a 2025 surprise: MCP became the standard for tool and data access in agent-style systems and joined the Linux Foundation (stated)."
  - type: critiques
    target: rag-retrieval-augmented-generation-2020
    note: "Predicts classical RAG will fade as the default for document queries in favor of long-context handling; the RAG paper itself is not cited, so the link is thematic."
retrieved: 2026-11-10
---

# The State Of LLMs 2025: Progress, Problems, and Predictions

## Summary

Sebastian Raschka's end-of-year review in his Ahead of AI newsletter, published 30 December 2025, surveys the main developments in large language models during 2025. He names the year's central theme as reasoning models trained with Reinforcement Learning with Verifiable Rewards (RLVR) and the GRPO algorithm, triggered by DeepSeek R1 in January. Other themes are GRPO's popularity as a research topic, the convergence of open-weight architectures on mixture-of-experts plus efficient attention, inference-time scaling and tool use as key drivers of progress, and "benchmaxxing" as the word of the year. He also covers LLMs in coding and research, and private data as a competitive edge. The piece closes with seven surprises from 2025 and five predictions for 2026. Its meta-lesson is that progress now comes from many independent levers rather than a single breakthrough.

## Problem & Motivation

This is a retrospective and opinion piece, not a research paper. Raschka looks back at the year's key LLM developments, reflects on open problems, and predicts what comes next. He sees no sign of progress slowing in 2025, but pure pre-training scaling stopped being the only, or the most sensible, recipe. Evaluation also got harder because public benchmarks are optimized for directly, so his stated hope for 2026 is to understand *where* improvements come from (training, inference, tooling).

## Key Contributions

- A **year-by-year framing** of LLM development focus beyond pre-training scaling: 2022 RLHF + PPO, 2023 LoRA SFT, 2024 mid-training, 2025 RLVR + GRPO, with forecasts of 2026 RLVR extensions and inference-time scaling, and 2027 continual learning.
- A **catalog of GRPO modifications** adopted in Olmo 3 and DeepSeek V3.2, plus the author's report that they stabilize his own training runs.
- A **snapshot of the 2025 architecture landscape**: decoder-only transformers with MoE and efficient attention, linear-attention hybrids, and text diffusion models.
- **"Benchmaxxing"** picked as the word of the year for the evaluation problem.
- **Practitioner guidance** on when to use LLMs for coding, writing and research.
- **Seven surprises of 2025 and five predictions for 2026.**

## Method / Approach

The article is organized by theme. Its content, theme by theme:

**1. Reasoning, RLVR and GRPO.** Going into 2025, scaling still worked but did not change how LLMs felt in practice, OpenAI's o1 with reasoning traces being the exception. DeepSeek R1 (January 2025) showed that reasoning-like behavior can be developed with reinforcement learning. It mattered for three reasons. It was an open-weight model comparable to the best proprietary ones. It prompted a re-reading of the DeepSeek V3 paper (December 2024), whose cost table suggested frontier training might cost around 5 million dollars rather than 50 or 500 million. R1's supplementary materials put R1-on-top-of-V3 training at about $294,000. Raschka cautions that these figures cover only final-run compute, not salaries or experimentation. Third, R1 presented RLVR with GRPO. SFT and RLHF are bottlenecked by expensive written responses or preference labels, while RLVR uses deterministic correctness checks (typically math and code), so post-training can scale. Nearly every major developer then shipped a reasoning ("thinking") variant. Next, he expects explanation scoring: process reward models (PRMs), listed as an unsuccessful attempt in the R1 paper, revived in DeepSeekMath-V2 with a second LLM as judge. He also expects RLVR beyond math and code, and more inference-time scaling, such as DeepSeekMath-V2's self-consistency plus self-refinement. Continual learning is much discussed, but catastrophic forgetting remains unsolved.

**2. GRPO as research darling.** Academia has produced lasting advances despite small budgets, for example LoRA (2021) for parameter-efficient fine-tuning and DPO for reward-model-free alignment. In 2025 GRPO took that role, since it is conceptually interesting and affordable to experiment with at small scale. Modifications adopted in production:
- *Olmo 3*: zero-gradient-signal filtering, active sampling, token-level loss and clip-higher (all from DAPO); no KL loss (DAPO and Dr. GRPO); truncated importance sampling (Yao et al.); and no standard-deviation normalization (Dr. GRPO).
- *DeepSeek V3.2*: domain-specific KL strengths (zero for math), reweighted KL, off-policy sequence masking, keeping the sampling mask for top-p/top-k, and keeping the original GRPO advantage normalization.

**3. Architectures: a fork in the road?** The state of the art still uses the decoder-style transformer. Open-weight models converged on MoE layers plus at least one efficiency-tweaked attention variant: grouped-query, sliding-window or multi-head latent attention. More drastic linear-scaling designs appeared: Gated DeltaNet in Qwen3-Next and Kimi Linear, and Mamba-2 layers in NVIDIA Nemotron 3. He predicts transformers stay dominant for a few more years, with more efficiency tweaks adopted for serving-cost reasons. On alternatives, he covers text diffusion models: Google announced Gemini Diffusion for low-latency tasks like code completion, and the open-weight LLaDA 2.0 (100B parameters, the largest text diffusion model to date) is on par with Qwen3 30B.

**4. Inference scaling and tool use.** GPT-4.5 (February 2025), rumored to be much larger than GPT-4, was seen as "bad bang for the buck". Better mid- and post-training pipelines and inference scaling drove more of the year's progress. Examples include DeepSeekMath-V2 reaching gold-level math, and "Heavy Thinking"/Pro modes for hard problems. Training with tool use in mind (search engines, calculators) is, he argues, a main reason hallucination rates keep improving. gpt-oss was an early open-weight model built for tool use, but most local tooling still defaults to non-tool mode, partly for security reasons. His test: would you give a new intern this much access?

**5. Benchmaxxing.** Leaderboard numbers became goals in themselves. Llama 4 scored very well on benchmarks but disappointed in real use. Test data leaks into training and is directly optimized for. Unlike the ImageNet era, where inflated scores still preserved rankings (per the 2019 "Do ImageNet Classifiers Generalize to ImageNet?" paper), LLM benchmark numbers are no longer trustworthy rankings. They remain useful only as minimum thresholds.

**6. AI for coding, writing and research.** LLMs give experts "superpowers", but he still writes the code he cares about (e.g., training logic) himself. He holds that expert-crafted codebases, books and research still beat purely LLM-generated ones, warns that over-delegation can lead to burnout, and uses chess as a model of AI as partner rather than replacement.

**7. Private data as the edge.** Companies reportedly decline to sell proprietary domain data to LLM labs. He expects them to build in-house LLMs by adapting open-weight models such as DeepSeek V3.2, Kimi K2 and GLM 4.7.

**8. Books.** *Build A Large Language Model (From Scratch)* is in at least nine languages. Its sequel, *Build A Reasoning Model (From Scratch)*, is in early access, and its chapter 6 implements RLVR with GRPO.

## Results & Findings

As a review, its "findings" are observations and forecasts (figures such as the DeepSeek cost estimates appear under Method):
- Surprises of 2025: (1) gold-level math competition performance in 2025 rather than 2026 (an unnamed OpenAI model, Gemini Deep Think, DeepSeekMath-V2); (2) Llama falling out of favor while Qwen overtook it in downloads and derivatives, per Nathan Lambert's ATOM project; (3) Mistral 3 (December 2025) using the DeepSeek V3 architecture; (4) new open-weight contenders Kimi, GLM, MiniMax and Yi; (5) leading labs themselves prioritizing hybrid efficient architectures; (6) OpenAI releasing open weights (gpt-oss); (7) MCP, now under the Linux Foundation, becoming the standard for agent tool and data access sooner than expected.
- Predictions for 2026: (1) a consumer-scale diffusion LLM for cheap, low-latency inference, probably Gemini Diffusion first; (2) open-weight models adopting local tool use and agentic capabilities; (3) RLVR spreading to domains such as chemistry and biology; (4) classical RAG fading as the default for document queries, in favor of long-context handling with better small open-weight models; (5) much apparent progress coming from tooling and inference-time scaling, alongside efforts to cut latency and unnecessary reasoning tokens.

## Key Concepts

- **RLVR (Reinforcement Learning with Verifiable Rewards)**: RL post-training where rewards come from deterministic correctness checks, such as math answers or code tests, instead of human labels.
- **GRPO**: the RL algorithm popularized by DeepSeek R1 and used with RLVR, plus the many 2025 variants of it.
- **Reasoning ("thinking") models**: LLMs that produce explanations or intermediate steps before answering, which often improves accuracy.
- **Mid-training**: specialized stages after general pre-training (synthetic data, tuned data mixes, domain data, long-context training) that use the pre-training objective.
- **Process reward models (PRMs)**: rewarding intermediate reasoning steps or explanations, not only final answers.
- **Inference-time scaling**: spending more compute at generation time (e.g., self-consistency, self-refinement) and trading latency and cost for accuracy.
- **Self-consistency / self-refinement**: sampling several answers and aggregating them / iteratively critiquing and revising an answer.
- **Continual learning / catastrophic forgetting**: updating a model with new knowledge without retraining from scratch / the loss of old knowledge when doing so.
- **GRPO modifications**: DAPO and Dr. GRPO tricks (token-level loss, clip-higher, no KL loss, no standard-deviation normalization, zero-gradient filtering, active sampling) plus truncated importance sampling.
- **Mixture-of-experts (MoE)**: sparse expert layers, now standard in open-weight LLMs.
- **Efficient attention**: grouped-query, sliding-window and multi-head latent attention.
- **Linear-scaling hybrids**: Gated DeltaNet and Mamba-2 layers mixed into transformers.
- **Text diffusion models**: LLMs that generate text by diffusion rather than autoregression, valued for speed.
- **Benchmaxxing**: optimizing for leaderboard scores until benchmarks stop reflecting real capability.
- **Tool use**: models calling search, calculators and other APIs, credited with reducing hallucinations.

## Limitations & Open Questions

- The piece is an opinion piece from one practitioner. Several claims are explicitly rumors or second-hand, such as GPT-4.5's size and companies refusing data deals.
- Benchmark distrust leaves no evaluation remedy beyond hands-on testing and new benchmarks.
- Open questions: whether RLVR generalizes beyond verifiable domains, whether PRM-style explanation scoring scales, how to overcome catastrophic forgetting, how to make local tool use safe, and what follows once scaling plateaus.

## Impact & Legacy

As a year-end synthesis, the article gives a compact vocabulary for 2025: RLVR + GRPO as the post-training paradigm, mid-training as a named stage, MoE plus efficient attention as the open-weight default, and benchmaxxing as the evaluation problem. Its timeline connects RLHF/PPO, LoRA and DPO to DeepSeek R1's RL recipe, and its 2026 predictions give a reference point to check later developments against.

## Entities

- **People**: Sebastian Raschka (author); Nathan Lambert (ATOM project); Yu et al. (DAPO), Liu et al. (Dr. GRPO), Yao et al. (truncated importance sampling), Snell et al. (2024, cited in the R1 quote); Kasparov (*Deep Thinking*), Magnus Carlsen (chess analogy)
- **Organizations**: DeepSeek, OpenAI, Google, Anthropic, NVIDIA, Mistral AI, Linux Foundation, The Information (cited report), Raschka AI Research (RAIR) Lab LLC, Substack
- **Models**: DeepSeek R1, DeepSeek V3 (671B), DeepSeek V3.2, DeepSeekMath-V2, OpenAI o1, ChatGPT, GPT-4, GPT-4.5, GPT-5, gpt-oss, Llama 4, Qwen3, Qwen3 30B, Qwen3-Next, Kimi K2, Kimi Linear, NVIDIA Nemotron 3, Olmo 3, GLM 4.7, Mistral 3, Gemini Deep Think, Gemini Diffusion, LLaDA 2.0; model families Kimi, GLM, MiniMax, Yi
- **Datasets/Benchmarks**: ImageNet (via the 2019 generalization paper); unnamed major math competitions (gold-level results)
- **Tools/Frameworks**: RLVR, GRPO, PPO, RLHF, SFT, LoRA, DPO, DAPO, Dr. GRPO, PRMs, MoE, grouped-query / sliding-window / multi-head latent attention, Gated DeltaNet, Mamba-2, MCP, RAG; books *Build A Large Language Model (From Scratch)* and *Build A Reasoning Model (From Scratch)*

## Source

Raschka, Sebastian. "The State Of LLMs 2025: Progress, Problems, and Predictions." Ahead of AI (Substack), 30 December 2025. https://magazine.sebastianraschka.com/p/state-of-llms-2025. The main body is publicly readable. The linked bonus research-paper list (July-December 2025) is a separate paid-subscriber post and was not used. Figures are images and were not consulted beyond their captions. The page's HTML title reads "Progress, Progress, and Predictions", but the article headline reads "Progress, Problems, and Predictions".
