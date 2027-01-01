---
key: efficient-attention-transformers
title: "Efficient Attention Mechanisms in Large-Scale Transformers"
icon: "⚡"
authors:
  - "Jane Doe"
  - "John Smith"
venue: "NeurIPS 2024"
dates: "2024-12"
abstract: "We introduce a novel sparse attention mechanism that reduces the computational complexity of Transformers from quadratic to linear while maintaining state-of-the-art performance on long-context benchmarks."
pdf_url: "https://arxiv.org/pdf/2401.00000.lorem"
code_url: "https://github.com/example/efficient-attention"
topics:
  - "Machine Learning"
  - "Transformers"
  - "NLP"
---

## Overview

This paper explores optimizations for multi-head attention blocks in deep transformer models. By approximating the softmax kernel through random feature maps, we achieve significant speedups on sequence lengths exceeding 32k tokens.

### Key Contributions
1. **Linearized Attention Kernel**: Reduces memory footprint during training.
2. **Empirical Validation**: Tested across multiple standard benchmarks including LongBench and SCROLLS.
