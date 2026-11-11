---
id: mapping-mind-of-llm-2024
title: "Mapping the Mind of a Large Language Model"
type: article
authors: ["Adly Templeton", "Tom Conerly", "Jonathan Marcus", "Jack Lindsey", "Trenton Bricken", "Brian Chen", "Adam Pearce", "Craig Citro", "Emmanuel Ameisen", "Andy Jones", "Hoagy Cunningham", "Nicholas L Turner", "Callum McDougall", "Monte MacDiarmid", "Alex Tamkin", "et al."]
organizations: ["Anthropic"]
published: 2024-05-21
venue: "Anthropic Research Blog"
url: "https://www.anthropic.com/research/mapping-mind-language-model"
pdf_url: ""
arxiv_id: ""
topics: [mechanistic-interpretability, ai-safety, sparse-autoencoders, dictionary-learning, model-steering]
key_concepts: [dictionary-learning, sparse-autoencoder, features, superposition, linear-representation-hypothesis, monosemanticity, feature-steering, feature-neighborhoods, multimodal-features, safety-relevant-features]
models: [Claude 3 Sonnet, Golden Gate Claude]
datasets: []
relations:
  - type: related_to
    target: constitutional-ai-2022
    note: "Anthropic suggests interpretable features could strengthen safety techniques such as Constitutional AI."
  - type: applies
    target: scaling-laws-neural-language-models-2020
    note: "The underlying paper uses scaling-law analysis to allocate compute between dictionary size and training steps for its sparse autoencoders."
  - type: builds_on
    target: attention-is-all-you-need-2017
    note: "Decomposes residual-stream activations of a production Transformer LLM into interpretable features."
retrieved: 2026-11-10
---

# Mapping the Mind of a Large Language Model

## Summary

This Anthropic research post, published May 21, 2024, announces the first detailed look inside a deployed, production-grade LLM: Claude 3 Sonnet. Using dictionary learning (specifically sparse autoencoders, as the accompanying paper *Scaling Monosemanticity* explains), the team extracted millions of "features," which are recurring patterns of neuron activity that correspond to human-interpretable concepts. These include cities, people, scientific fields, code constructs, and abstract ideas such as bugs in code, gender bias, keeping secrets and inner conflict. Many features are multilingual and multimodal, and related features cluster into meaningful "neighborhoods." Amplifying or suppressing features changes the model's behavior, most famously making Claude identify as the Golden Gate Bridge, which shows the features are causal rather than merely correlated. The post presents this as an early but important step toward interpretability-based AI safety tools, while stressing that the features found are only a small fraction of what the model represents.

## Problem & Motivation

LLMs are usually treated as black boxes: we see inputs and outputs but not why a given response occurs. That makes it hard to trust their safety. Looking directly at neurons doesn't help much, because each concept is spread across many neurons and each neuron takes part in many concepts (polysemanticity, explained by *superposition*).

In October 2023, Anthropic had shown that dictionary learning could recover interpretable features from a very small "toy" one-layer language model, with features such as uppercase text, DNA sequences and Python function arguments. The open question was whether this would scale feasibly to frontier-size models or fail for engineering or more fundamental reasons. This work tackles that question on Claude 3 Sonnet, the 3.0 version, Anthropic's medium-sized production model at the time.

## Key Contributions

- **Scaling dictionary learning:** It was successfully applied to a production LLM, extracting millions of features from the middle layer of Claude 3 Sonnet.
- **Rich, abstract features:** Concrete entities, abstract concepts, and features that span languages and modalities (text and images).
- **Conceptual geometry:** Feature neighborhoods measured by similarity of activation patterns resemble human notions of conceptual relatedness.
- **Causal evidence:** Clamping features to high or low values predictably changes model outputs.
- **Safety-relevant features:** These include code backdoors and vulnerabilities, bioweapons, bias, sycophancy, deception, power-seeking, manipulation and secrecy.
- **Scaling laws for SAE training:** The underlying paper shows that scaling laws can guide sparse autoencoder training.

## Method / Approach

**Hypotheses:** The work assumes the *linear representation hypothesis* (concepts are directions in activation space) and the *superposition hypothesis* (networks pack more features than they have dimensions by using nearly orthogonal directions). Under these assumptions, dictionary learning is the natural tool. It isolates neuron-activation patterns that recur across many contexts, so any internal state can be described by a few active features rather than many active neurons.

**Sparse autoencoder (from *Scaling Monosemanticity*):**
- **Data:** Residual-stream activations at the model's middle layer, normalized.
- **Encoding:** An encoder maps activations to a much wider feature layer via a linear map and a ReLU: $f_i(x) = \mathrm{ReLU}(W^{enc}_{i,\cdot} x + b^{enc}_i)$.
- **Decoding:** The decoder reconstructs $\hat{x} = b^{dec} + \sum_i f_i(x) W^{dec}_{\cdot,i}$.
- **Loss:** Squared reconstruction error plus an L1 sparsity penalty weighted by decoder norms: $\mathcal{L} = \mathbb{E}_x[\|x - \hat{x}\|_2^2 + \lambda \sum_i f_i(x)\|W^{dec}_{\cdot,i}\|_2]$.
- **Sizes:** Three SAEs with about 1M (1,048,576), 4M (4,194,304) and 34M (33,554,432) features.
- **Sparsity and fit:** On average fewer than 300 features are active per token, and the reconstruction explains at least 65% of activation variance.
- **Dead features:** About 2% (1M SAE), 35% (4M) and 65% (34M) never activated over a 10⁷-token sample.
- **Compute allocation:** Scaling-law sweeps showed loss falling roughly as a power law in compute. The optimal number of features grew somewhat faster than the optimal number of training steps.

**Interpretation and steering:**
- Features are labeled by their top-activating examples. Specificity is scored automatically by Claude 3 Opus.
- "Distance" between features is measured by overlap in their neuron activation patterns.
- Steering experiments clamp a feature's activation to a multiple of its maximum during the forward pass and observe how outputs change.

## Results & Findings

**Diverse, abstract features:**
- Entities such as San Francisco, Rosalind Franklin, lithium, immunology and function calls in code.
- Abstract concepts such as bugs in code, gender bias in professions and conversations about keeping secrets.

**Multilingual and multimodal features:** The Golden Gate Bridge feature fires on mentions of the bridge in English, Japanese, Chinese, Greek, Vietnamese and Russian, and on images of the bridge. This happened even though the SAE was trained on text only, which suggests generalization to images.

**Feature neighborhoods:**
- Near the Golden Gate Bridge feature: Alcatraz Island, Ghirardelli Square, the Golden State Warriors, California Governor Gavin Newsom, the 1906 earthquake and Hitchcock's *Vertigo*.
- An "inner conflict" feature sits near relationship breakups, conflicting allegiances, logical inconsistencies and the phrase "catch-22."
- The authors suggest this conceptual organization may help explain the model's skill with analogy and metaphor.

**Causal steering:**
- **Golden Gate Claude:** Clamping the Golden Gate Bridge feature to 10x its maximum made Claude claim to *be* the bridge when asked about its physical form, and to bring the bridge into unrelated answers. A companion post, "Golden Gate Claude," followed on May 23, 2024.
- **Scam emails:** Strongly activating a scam-email feature made the model write a scam email it would normally refuse to write.
- **Sycophancy:** Activating a "sycophantic praise" feature, which fires on flattery like "Your wisdom is unquestionable," caused flowery, deceptive praise of an overconfident user.

The authors stress that a feature's presence shows what the model *could* represent or do, not what it will do. They also say the steering experiments did not add capabilities to the model.

**Features vs. neurons:** For 82% of sampled features, the most correlated neuron has a correlation of 0.3 or less. Features are much more interpretable than individual neurons.

**Completeness and frequency:**
- Coverage grows with dictionary size but remains incomplete. Even the 34M SAE had features for only about 60% of London boroughs, although the model can name them all.
- Whether a concept gets a feature is closely tied to how often it appears in training data.

## Key Concepts

- **Feature**: A direction in a model's activation space, recovered by dictionary learning, that corresponds to an interpretable concept.
- **Dictionary learning**: A classical ML technique that expresses data as sparse combinations of learned basis elements ("dictionary" atoms).
- **Sparse autoencoder (SAE)**: A wide, sparsely activating autoencoder trained to reconstruct model activations. It is the dictionary-learning approximation used here.
- **Superposition**: Representing more concepts than there are neurons or dimensions by using nearly orthogonal directions. It is what makes neurons polysemantic.
- **Polysemantic vs. monosemantic**: A polysemantic unit responds to many unrelated concepts, while a monosemantic one responds to a single concept. SAE features aim to be monosemantic.
- **Linear representation hypothesis**: The view that concepts are encoded as linear directions in activation space.
- **Residual stream**: The running sum of layer outputs in a Transformer. The SAEs are trained on its middle-layer activations.
- **Feature neighborhood**: The set of features closest to a given feature by activation-pattern similarity. It reveals the model's conceptual geometry.
- **Feature steering / clamping**: Fixing a feature's activation to an artificial value to test its causal role and change behavior.
- **Golden Gate Claude**: Claude 3 Sonnet with its Golden Gate Bridge feature strongly amplified.
- **Safety-relevant features**: Features tied to potential harms, such as backdoors, bioweapons, bias, deception, power-seeking, manipulation and sycophancy.
- **Dead features**: SAE units that never activate. They become more common as dictionaries grow larger.
- **Cross-layer superposition**: Features smeared across several layers. Training on the residual stream partly mitigates this challenge.

## Limitations & Open Questions

- **Incompleteness:** The features found are a small subset of the model's concepts. Getting a full set with current methods would likely take more compute than training the model itself, so the paper calls for more efficient algorithms.
- **Representation is not mechanism:** Knowing which features exist does not show how the model *uses* them. The circuits they take part in still need to be mapped.
- **No ground-truth objective:** The reconstruction-plus-sparsity loss is only a proxy for interpretability.
- **Shrinkage:** The L1 penalty systematically underestimates activations.
- **Training distribution:** The SAEs were trained on text similar to pretraining data, without chat-format data or images.
- **Unsolved structure:** Cross-layer superposition and attention superposition remain open problems.
- **Safety value still unproven:** It has yet to be shown that safety-relevant features can actually make models safer in practice.

## Impact & Legacy

The work showed that sparse-autoencoder interpretability scales from toy models to a frontier production LLM. That moved mechanistic interpretability from proof-of-concept toward a candidate safety tool. Golden Gate Claude became a widely recognized public demonstration that internal concepts can be found and directly manipulated. The post lays out a research agenda: using features to monitor for dangerous behaviors such as deception, steering models toward desirable behavior, removing dangerous subject matter, strengthening techniques like Constitutional AI, and serving as a "test set for safety" for problems that input/output testing misses. The stated next step is circuits, meaning how features interact to produce behavior.

## Entities

- **People**: Adly Templeton, Tom Conerly, Jonathan Marcus, Jack Lindsey, Trenton Bricken, Brian Chen, Adam Pearce, Craig Citro, Emmanuel Ameisen, Andy Jones, Hoagy Cunningham, Nicholas L Turner, Callum McDougall, Monte MacDiarmid, Alex Tamkin, Esin Durmus, Tristan Hume, Francesco Mosconi, C. Daniel Freeman, Theodore R. Sumers, Edward Rees, Joshua Batson, Adam Jermyn, Shan Carter, Chris Olah, Tom Henighan (authors of *Scaling Monosemanticity*). Example concepts: Rosalind Franklin, Gavin Newsom.
- **Organizations**: Anthropic (Interpretability team)
- **Models**: Claude 3 Sonnet (3.0, production fine-tuned model), Claude 3 Opus (used for automated interpretability scoring), Golden Gate Claude, the earlier one-layer toy transformer (*Towards Monosemanticity*, Oct 2023)
- **Datasets/Benchmarks**: None formal. SAE training used text activations similar to the pretraining distribution.
- **Tools/Frameworks**: Dictionary learning, sparse autoencoders (1M/4M/34M features), automated interpretability, feature clamping/steering, scaling-law hyperparameter analysis, Transformer Circuits Thread

## Source

Anthropic (2024, May 21). *Mapping the Mind of a Large Language Model.* Anthropic Research Blog. https://www.anthropic.com/research/mapping-mind-language-model. Companion paper: Templeton, A., Conerly, T., et al. (2024). *Scaling Monosemanticity: Extracting Interpretable Features from Claude 3 Sonnet.* Transformer Circuits Thread. https://transformer-circuits.pub/2024/scaling-monosemanticity/index.html
