---
key: pagedattention-vllm
title: Efficient Memory Management for Large Language Model Serving with PagedAttention
icon: ⚡
authors:
- Woosuk Kwon
- Zhuohan Li
- Siyuan Zhuang
- Ying Sheng
- Lianmin Zheng
- Cody Hao Yu
- Joseph E. Gonzalez
- Hao Zhang
- Ion Stoica
date: '2023'
url: https://arxiv.org/abs/2309.06180
code: https://github.com/vllm-project/vllm
topics:
- LLM Serving
- KV Cache
- Memory Management
- Transformers
---
## Overview

PagedAttention is an attention algorithm implemented in vLLM that adapts operating-system virtual memory paging to KV caching in large language model (LLM) serving. By partitioning KV caches into fixed-size blocks stored in non-contiguous GPU memory, it reduces memory fragmentation, increases serving throughput, and enables efficient prefix sharing via copy-on-write.

## KV Cache Fundamentals & Attention Math

- **Role of Q, K, and V:** During autoregressive decoding, each token produces a query vector ($q$), key vector ($k$), and value vector ($v$). Caching prior $K$ and $V$ tensors avoids recomputing projections for earlier positions at every decode step.
- **Dot-product attention mechanics:** Current-token attention scores are computed against cached keys using scaled dot products ($\text{softmax}\left(\frac{q_t K^\top}{\sqrt{d_k}}\right) \cdot V$), making KV cache memory growth linear in both sequence length and batch size.
- **Serving bottleneck:** Even when compute is underutilized at small-to-medium batch sizes, KV cache footprint often dictates maximum concurrent batch size and throughput.

## Why Contiguous KV Caches Waste GPU Memory?

- **Internal fragmentation:** Pre-allocating contiguous buffers for `max_seq_len` leaves large unused tails for shorter generations.
  - **Bookshelf analogy:** Buying a whole bookshelf just to fit one 10-page picture book.
- **External fragmentation:** Variable-length requests allocate and free contiguous slots at different times, leaving free capacity stranded across non-adjacent regions.
  - **Bookshelf analogy:** A bookshelf where a long set of books leaves unused gaps, yet a big book still can't fit in any of them, forcing it onto another row.
- **Over-reservation:** Because output lengths are unknown up front, conservative reservations cap concurrency well below what physical VRAM could otherwise support.

## PagedAttention: Virtual Memory Paging for KV Tensors

- **Logical-to-physical blocks:** Inspired by OS virtual memory paging, the KV cache is partitioned into fixed-size **KV blocks** (holding a fixed number of tokens' K/V entries).
- **Non-contiguous storage:** Physical GPU blocks do not need to be adjacent in memory, eliminating most external fragmentation and allowing near-demand-driven allocation as sequences grow. Each request sees its KV cache as a continuous logical shelf that grows on demand, with a block table mapping each logical block to any free physical block in GPU memory.
- **Attention kernel adaptation:** The attention operator reads across mapped physical blocks rather than assuming a single flat contiguous K/V slice.

## vLLM Architecture & Sharing Mechanics

- **Block tables:** Each sequence maintains a block table mapping logical block indices to physical GPU block IDs (per layer/head layout as configured by the engine).
- **Stored tensor payloads:** Blocks hold the actual cached K/V tensors alongside metadata needed for block-aware attention execution.
- **Reference counting:** Physical blocks track how many logical sequences reference them so shared memory is only reclaimed when the count reaches zero.
- **Copy-on-write (CoW) for shared prefixes:** Parallel sampling, beam search, or shared system prompts/few-shot prefixes can initially point to the same physical blocks; when a sequence diverges (writes a new token to a shared boundary block), only the affected block is copied.
  - **Example:** When Sample A1 diverges on its last logical block, copy-on-write kicks in: vLLM allocates a new physical block (3), copies block 1's contents over to it, and drops block 1's reference count from 2 to 1.
- **Client disconnections & preemption:** Handling aborted or disconnected streams promptly—via reference-count decrements, swap/recompute preemption policies, and block-table cleanup—prevents silent VRAM leaks under load.

## Practical Takeaways for Routing & Caching Workloads

- **Prefix reuse vs. invalidation:** Shared prefixes pay off most when KV blocks stay resident without churn; partial prompt edits near the front invalidate downstream prefix matches and force recomputation or re-allocation.
- **Serving trade-offs:** Block size balances internal tail waste against page-table/kernel overhead, while eviction and routing policies directly shape tail latency and cache hit rates.
