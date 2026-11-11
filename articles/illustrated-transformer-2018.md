---
id: illustrated-transformer-2018
title: "The Illustrated Transformer"
type: article
authors: ["Jay Alammar"]
organizations: []
published: 2018-06-27
venue: "Jay Alammar's blog (jalammar.github.io)"
url: "https://jalammar.github.io/illustrated-transformer/"
pdf_url: ""
arxiv_id: ""
topics: [transformer, attention, explainer, education, machine-translation, visualization]
key_concepts: [self-attention, query-key-value, multi-head-attention, positional-encoding, encoder-decoder-attention, masked-self-attention, residual-connection, layer-normalization, greedy-decoding, beam-search]
models: [Transformer]
datasets: []
relations:
  - type: builds_on
    target: attention-is-all-you-need-2017
    note: "A step-by-step visual explanation of the Transformer architecture introduced in 'Attention Is All You Need'."
  - type: related_to
    target: t5-2019
    note: "The T5 paper cites this post as a recommended tutorial on the Transformer architecture it builds on."
  - type: related_to
    target: bert-2018
    note: "Explains the encoder stack and self-attention mechanics that BERT reuses for bidirectional pre-training."
retrieved: 2026-11-10
---

# The Illustrated Transformer

## Summary

"The Illustrated Transformer" is a visual, step-by-step blog post by Jay Alammar, published June 27, 2018. It explains the Transformer architecture from "Attention Is All You Need" to readers without deep background in the subject. It starts from the model as a black-box translator, then opens the encoder and decoder stacks and walks through self-attention one vector at a time: query, key and value projections, dot-product scores, scaling, softmax and weighted sums. It then gives the equivalent matrix form. Later sections cover multi-head attention, positional encodings, residual connections with layer normalization, the decoder's masked self-attention and encoder-decoder attention, the final linear and softmax layer, and a sketch of training with cross-entropy loss and decoding by greedy or beam search. Translated into many languages and used in university courses, the post became one of the most widely read introductions to the Transformer. It was later expanded into a chapter of the book *Hands-On Large Language Models*.

## Problem & Motivation

The original Transformer paper is dense and assumes familiarity with attention-based sequence-to-sequence models. Alammar's earlier post covered attention in neural machine translation. This one aims to break the Transformer apart and "oversimplify things a bit", introducing concepts one at a time with diagrams. The post stresses that the Transformer's main practical advantage is parallelizability, not only accuracy. It notes that the model outperformed Google's Neural Machine Translation system on specific tasks, and that Google Cloud recommended it as a reference model for Cloud TPUs.

## Key Contributions

- A layered, visual decomposition of the Transformer: black box, then encoder and decoder stacks, then sub-layers, then individual vectors and matrices.
- An intuitive six-step walkthrough of self-attention, followed by its compact matrix form.
- A concrete coreference example ("The animal didn't cross the street because it was too tired") showing how attention lets "it" draw on "animal", and how different heads focus on different words ("animal" vs. "tired").
- Visualizations of sinusoidal positional encodings as a heat map. A July 2020 update clarifies that the Tensor2Tensor version concatenates the sine and cosine halves, while the paper interleaves them.
- An accessible explanation of training targets (one-hot vectors), loss as a comparison of probability distributions, and decoding with greedy vs. beam search.
- Pointers to the paper, Tensor2Tensor, Harvard NLP's annotated PyTorch implementation, Łukasz Kaiser's talk, and follow-up research.

## Method / Approach

The post explains the architecture in this order:

1. **High-level view.** An encoding component (a stack of six encoders in the paper, though "there's nothing magical about the number six") and a decoding component (a stack of the same number of decoders). The encoders share structure but not weights. Each has a self-attention sub-layer followed by a position-wise feed-forward network. Each decoder adds an encoder-decoder attention layer between the two.
2. **Tensors.** Words are embedded into 512-dimensional vectors, only at the bottom encoder. Each position follows its own path. Paths interact in self-attention but run independently, and can be parallelized, through the feed-forward layer.
3. **Self-attention in detail.**
   - Each input vector is multiplied by learned matrices $W^Q$, $W^K$, $W^V$ to produce 64-dimensional query, key and value vectors.
   - Scores are query-key dot products, divided by $\sqrt{64} = 8$ for more stable gradients and passed through a softmax.
   - Each value vector is weighted by its softmax score and the results are summed.
   - In matrix form: $Z = \text{softmax}(QK^T/\sqrt{d_k})V$, with $Q = XW^Q$ and so on.
4. **Multi-head attention ("The Beast With Many Heads").** Eight separate Q/K/V weight sets produce eight $Z$ matrices. These are concatenated and multiplied by $W^O$ to return a single matrix to the feed-forward layer. Multiple heads widen the model's ability to focus on different positions and give multiple "representation subspaces".
5. **Positional encoding.** A vector following a fixed sinusoidal pattern is added to each embedding so that projected Q/K/V vectors carry meaningful distances. A heat map shows 20 positions across 512 dimensions. The post notes this scheme can scale to sequence lengths unseen in training.
6. **Residuals.** Every sub-layer in both stacks has a residual connection followed by layer normalization.
7. **Decoder side.** The top encoder's output becomes the K and V for each decoder's encoder-decoder attention, whose queries come from the layer below. Decoder self-attention masks future positions by setting them to $-\infty$ before the softmax. Each step's output is fed back in until an end-of-sentence symbol is produced.
8. **Final linear and softmax.** A linear layer projects the decoder output to a logits vector the size of the vocabulary (a 10,000-word example), and a softmax turns it into probabilities.
9. **Training and loss.** A toy six-word vocabulary illustrates one-hot targets. Training compares predicted and target distributions, pointing to cross-entropy and KL divergence, and updates weights by backpropagation. The post closes with **greedy decoding** vs. **beam search** (beam_size and top_beams as hyperparameters).

## Results & Findings

This is an explanatory article, so it reports no new experimental results. Its main takeaways:

- Self-attention lets each position incorporate information from all other relevant positions, much as an RNN's hidden state carries history, but without sequential dependency.
- Using reduced 64-dimensional Q/K/V vectors with 8 heads keeps multi-head attention cost roughly constant relative to a single full-width head.
- Different attention heads can capture different relationships for the same token, though combining all heads makes the pattern harder to interpret.
- The post's popularity indicators include Hacker News and Reddit discussions, translations into more than a dozen languages, a reference in MIT's Deep Learning State of the Art lecture, and use in courses at Stanford, Harvard, MIT, Princeton and CMU.

## Key Concepts

- **Encoder / decoder stack**: stacks of identical layers (six each in the paper) that process the input and generate the output.
- **Self-attention**: a mechanism that lets each word's encoding draw on other words in the same sequence.
- **Query, Key, Value vectors**: per-word projections, described as abstractions "useful for calculating and thinking about attention". Queries are scored against keys to weight values.
- **Scaled dot-product score**: the query-key dot product divided by $\sqrt{d_k}$ (8 in the paper's configuration) before the softmax.
- **Multi-headed attention**: several independent Q/K/V projections whose outputs are concatenated and projected by $W^O$.
- **Representation subspaces**: the different projected spaces that each attention head operates in.
- **Positional encoding**: a sinusoidal vector added to each embedding to convey word order and relative distance.
- **Residual connection + layer normalization**: an add-and-normalize step wrapped around every sub-layer.
- **Encoder-decoder attention**: decoder attention whose queries come from the decoder and whose keys and values come from the encoder output.
- **Masked self-attention**: decoder self-attention restricted to earlier positions by masking future ones with $-\infty$.
- **Logits vector / softmax output**: the vocabulary-sized scores and resulting probabilities that select the output word.
- **Greedy decoding vs. beam search**: choosing the top word at each step vs. keeping the several best partial hypotheses.

## Limitations & Open Questions

- The post deliberately oversimplifies. For example, it describes the loss loosely as subtracting one distribution from another before pointing to cross-entropy and KL divergence.
- At one point it describes positional encodings as following "a specific pattern that the model learns", although the scheme it then visualizes is a fixed sinusoidal function. The July 2020 update also corrects how the sine and cosine signals are arranged.
- Training details from the paper, such as label smoothing, the learning-rate warmup schedule, dropout, byte-pair encoding and checkpoint averaging, are mostly omitted.
- It covers only the original 2017 encoder-decoder design. Later updates point readers to the author's book and a 2025 short course for newer developments such as multi-query attention and RoPE positional embeddings.
- It reports no evaluation of whether the visualized attention patterns faithfully explain model behavior.

## Impact & Legacy

The post became a de facto entry point for learning the Transformer (attention-is-all-you-need-2017). The T5 paper (t5-2019) cites it, alongside Harvard's Annotated Transformer, as a tutorial for readers wanting more background. It is widely used in university courses and was translated into many languages. Its explanation of the encoder stack, Q/K/V attention and multi-head attention transfers directly to later encoder-only (bert-2018) and decoder-only models. It was later expanded into Chapter 3 of the book *Hands-On Large Language Models* and into a 2025 animated short course, which cover how Transformers have evolved since 2017.

## Entities

- **People**: Jay Alammar (author). Illia Polosukhin, Jakob Uszkoreit, Llion Jones, Łukasz Kaiser, Niki Parmar and Noam Shazeer are thanked for feedback on earlier versions. Łukasz Kaiser's talk is recommended.
- **Organizations**: Google (Transformer, Google Neural Machine Translation, Google Cloud TPU), Harvard NLP group (annotated PyTorch implementation), MIT, Stanford, Harvard, Princeton, CMU (courses that feature the post).
- **Models**: Transformer, Google Neural Machine Translation (GNMT, as a comparison point), seq2seq models with attention.
- **Datasets/Benchmarks**: none used. Toy examples include "je suis étudiant" → "i am a student" and "merci" → "thanks".
- **Tools/Frameworks**: Tensor2Tensor (TensorFlow implementation, notebook and get_timing_signal_1d()), Cloud TPU, the Harvard Annotated Transformer (PyTorch), the book *Hands-On Large Language Models* (LLM-book.com).

## Source

Alammar, J. (2018, June 27). *The Illustrated Transformer* [Blog post]. Jay Alammar – Visualizing machine learning one concept at a time. https://jalammar.github.io/illustrated-transformer/
