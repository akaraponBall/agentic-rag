---
id: bitter-lesson-2019
title: "The Bitter Lesson"
type: article
authors: ["Rich Sutton"]
organizations: []
published: 2019-03-13
venue: "Incomplete Ideas (Rich Sutton's website)"
url: "http://www.incompleteideas.net/IncIdeas/BitterLesson.html"
pdf_url: ""
arxiv_id: ""
topics: [ai-history, scaling, compute, research-methodology, search, machine-learning]
key_concepts: [bitter-lesson, general-methods, leveraging-computation, moores-law, search, learning, self-play, meta-methods, human-knowledge-engineering]
models: [Hidden Markov Models, Convolutional Neural Networks]
datasets: []
relations:
  - type: related_to
    target: scaling-laws-neural-language-models-2020
    note: "Scaling laws later quantified the essay's thesis that performance improves predictably as more computation is applied to general learning methods."
  - type: related_to
    target: t5-2019
    note: "T5 explicitly cites the bitter lesson to motivate its study of scaling, and found scale to be its most important ingredient."
  - type: related_to
    target: word2vec-2013
    note: "word2vec's choice of simpler models trained on vastly more data illustrates the compute-and-data-over-structure pattern the essay describes."
retrieved: 2026-11-10
---

# The Bitter Lesson

## Summary

In this short essay, posted on his personal site on March 13, 2019, Rich Sutton argues that the biggest lesson of 70 years of AI research is that general methods which leverage computation end up the most effective, by a large margin. He traces this to the continued exponential fall in the cost of computation, a generalization of Moore's law. Researchers usually act as if available compute were fixed, so they build human domain knowledge into their systems. That helps in the short term but is overtaken once more compute arrives. Sutton illustrates the pattern with computer chess, computer Go, speech recognition and computer vision. In each case, knowledge-based approaches were eventually beaten by search- and learning-based methods that scale. He concludes that we should build in only the "meta-methods" that can discover the world's complexity, not the content of what we ourselves have discovered.

## Problem & Motivation

Sutton is responding to a recurring pattern in AI research. Researchers want short-term improvements, so they encode their understanding of a domain into their agents. The approach is attractive because it works quickly and is personally satisfying. Over a timescale only slightly longer than a typical research project, though, far more computation becomes available. Methods that can use that computation then win decisively. Sutton notes that the two strategies need not conflict in principle but tend to in practice. Researchers' time and psychological commitment go to one or the other, and knowledge-heavy methods tend to become complicated in ways that make them harder to scale. He argues that the field "still [has] not thoroughly learned" this lesson and keeps repeating the mistake.

## Key Contributions

- A concise statement of the **bitter lesson**: general methods that leverage computation beat methods that build in human knowledge, given enough time.
- An economic explanation: the exponentially falling cost per unit of computation (Moore's law and its generalization) means compute-scalable methods eventually dominate.
- Four historical case studies (chess, Go, speech recognition, computer vision) that show the same pattern.
- A four-part account of the lesson:
  1. Researchers try to build knowledge into agents.
  2. This helps in the short term and is satisfying.
  3. It plateaus and can even inhibit progress.
  4. Breakthroughs come from scaling search and learning.
- Identification of **search** and **learning** as the two classes of methods that appear to scale arbitrarily with computation.
- The prescription to build in **meta-methods** that find and capture complexity, rather than the complex contents of minds.

## Method / Approach

The essay argues from historical analogy rather than from experiment. Sutton reviews prominent episodes where AI researchers learned the bitter lesson belatedly:

- **Computer chess**: the system that defeated world champion Kasparov in 1997 relied on massive, deep search with special-purpose hardware and software. Most computer-chess researchers had pursued methods that exploited human understanding of chess's structure. They reacted with dismay, saying "brute force" search was not a general strategy and not how people play.
- **Computer Go**: the same pattern, delayed about 20 years. Large efforts to avoid search through human knowledge or game-specific features proved irrelevant, or worse, once search was applied effectively at scale. Learning a value function by **self-play** was also important.
- **Speech recognition**: in a DARPA-sponsored competition in the 1970s, knowledge-based entries (using knowledge of words, phonemes and the human vocal tract) lost to statistical, compute-heavy methods based on **hidden Markov models**. Over decades this shifted all of NLP toward statistics and computation. Deep learning is the latest step, using even less human knowledge, more compute and huge training sets.
- **Computer vision**: early approaches modeled vision as finding edges or generalized cylinders, or used SIFT features. Modern deep networks use only the notions of convolution and certain invariances, and perform much better.

From these cases Sutton draws two general points. The first is the power of general-purpose methods that keep scaling with computation, namely search and learning. The second is that the actual contents of minds are "tremendously, irredeemably complex". Rather than build in simple models of space, objects, multiple agents or symmetries, we should build methods that can find good approximations themselves.

## Results & Findings

- Across games, speech and vision, scalable search and learning methods eventually and decisively beat human-knowledge-based methods.
- Search and learning are the two most important ways of putting massive computation to use in AI.
- Learning by self-play, like search, is a way to bring large amounts of computation to bear.
- Building in human knowledge reliably gives short-term gains but plateaus and can inhibit long-run progress.
- Success through scaling is "tinged with bitterness" because it defeats a favored, human-centric approach, and is therefore often incompletely absorbed by the field.

## Key Concepts

- **The bitter lesson**: the historical observation that methods which leverage computation outperform those that encode human knowledge, in the long run and by a large margin.
- **General methods**: domain-agnostic techniques whose performance keeps improving as available computation grows.
- **Leveraging computation**: designing methods so that more compute directly turns into better performance.
- **Moore's law (generalized)**: the continued exponential decrease in the cost per unit of computation, the driver behind the lesson.
- **Search**: methods such as deep game-tree search that explore possibilities at scale. One of the two methods that scale arbitrarily.
- **Learning**: methods that extract structure from data or experience, such as self-play, statistical models and deep learning. The other arbitrarily scalable method.
- **Self-play**: learning a value function by having an agent play against itself, as in computer Go.
- **Human-knowledge approach**: hand-encoding domain understanding (game features, phonemes, edge detectors) into an agent.
- **Meta-methods**: methods for discovering and capturing arbitrary complexity, which Sutton says should be the only thing built in. In his words, "We want AI agents that can discover like we can, not which contain what we have discovered."

## Limitations & Open Questions

- The argument is historical and anecdotal. It gives no quantitative evidence, formal definition of "general method", or criteria for when the lesson applies.
- It acknowledges but does not resolve the short-term value of domain knowledge, for example when compute or data are genuinely limited.
- Convolution and invariances, which Sutton credits to modern vision, are themselves built-in inductive biases. This leaves open where the line between acceptable meta-methods and harmful built-in knowledge lies.
- The essay assumes continued exponential growth in available computation. It does not address physical, economic or energy limits on that trend.
- It does not discuss data availability, which later work on large models found to be a co-equal constraint alongside compute.

## Impact & Legacy

"The Bitter Lesson" became one of the most widely cited informal texts in modern AI and a common justification for scaling-centric research. T5 (t5-2019) cites it directly to motivate its scaling experiments and concludes that scaling to 11B parameters was its most important ingredient. The thesis anticipates empirical scaling laws (scaling-laws-neural-language-models-2020), large general-purpose models such as GPT-3 (gpt-3-few-shot-learners-2020), and later debates over the balance of compute and data (chinchilla-compute-optimal-2022). It also anticipates the use of large-scale reinforcement learning to elicit reasoning (deepseek-r1-2025). The essay is often invoked when weighing hand-engineered pipelines against simpler, more general approaches, including in agent design.

## Entities

- **People**: Rich Sutton (author), Garry Kasparov (world chess champion defeated in 1997).
- **Organizations**: DARPA (sponsor of the 1970s speech recognition competition).
- **Models**: the 1997 chess program that defeated Kasparov (IBM's Deep Blue, though the essay does not name it), hidden Markov models (HMMs), deep learning / convolutional neural networks, SIFT features, generalized cylinders (as discarded vision approaches).
- **Datasets/Benchmarks**: none (historical essay).
- **Tools/Frameworks**: search (game-tree search), self-play learning, value functions, Moore's law (as a trend).

## Source

Sutton, R. (2019, March 13). *The Bitter Lesson*. Incomplete Ideas (blog). http://www.incompleteideas.net/IncIdeas/BitterLesson.html
