---
title: NCM code-block composer — external research ideas (Google/GitHub)
description: Sourced precedents and concrete improvement ideas for the NCM code-block exploration after P2′ Phase B
tags: [ncm, code-generation, hierarchical, research, precedent]
category: kb
status: proposed
created: "2026-11-25"
card: OPS-1325
related:
  - docs/kb/ncm-code-blocks-session-recovery.md
  - experiments/ncm-code-blocks-p2/packet-b/
---

# NCM code-block composer — external research ideas

Searched 2026-11-25 via `info-find` (intent `explore`; local sources returned
no relevant matches) plus web/GitHub precedent fetched directly. Every idea
below carries its source. These are options, not commitments.

## 1. What the NCM authors themselves suggest next

Source: Hazy Research blog, <https://hazyresearch.stanford.edu/blog/2026-10-12-ncm>

- **Jointly learn representations with generation.** Training the tokenizer
  and generator together can produce representations better suited to the
  generation task. This is the single most relevant idea for us: our L0–L3
  encoding is hand-built (block role → need keys → artifact kinds → schema),
  and P1′ showed the level mapping is the crux. A jointly learned tokenizer
  would replace that hand-built mapping. **Cost: needs torch + GPU — blocked.**
- **Adapt computation to difficulty.** A fixed hierarchy for every example is
  wasteful; learn when to stop or allocate more computation. For our packs,
  allow early accept at L1 for simple single-block cases and refine to L3 only
  when the deterministic verifier rejects. **Cost: cheap, CPU-only.**
- **Test-time scaling / MBR.** NCM's fast sampling permits many candidates in
  the same budget; minimum Bayes risk decoding improved BLEU/ROUGE. For us:
  sample k skeletons and pick by our existing deterministic verifier instead
  of a single greedy pass. **Cost: cheap, CPU-only, no retraining.**

## 2. Structure/content tokenization — ChainCoder (ICML 2023)

Source: <https://github.com/VITA-Group/ChainCoder> (MIT, 43 stars, official)

"Outline, Then Details: Syntactically Guided Coarse-To-Fine Code Generation"
tokenizes code from its AST into a **syntax-only** component (S3) and a
**content-only** component (S4), generates shorter summaries of each to form a
hierarchical coarse-to-fine regime, and fills details afterwards.

Mapping to us: our pack skeletons have an obvious syntax/content split.
- **structure:** which blocks, which `needs` keys, whether `fetch`/`artifacts`/`venv`/`prep`/`run` exist;
- **content:** the actual artifact paths, timeout numbers, model names.

Generate and verify structure first, then content. Also adopt their "sweep the
corpus for a vocabulary" step instead of our hand-picked token lists — we now
have 71 real pack.yml files to sweep. Caveat: their tokenizer is tied to
Python 3.8 AST; our YAML structure is simpler.

## 3. Per-level error compounding — hcr-core (2026 negative result)

Source: <https://github.com/risingpower/hcr-core> (MIT, 1 star, research code)

"Per-Level Routing Error Compounds Exponentially" measured hierarchical
retrieval: nDCG@10 0.580 at depth 3 but 0.094 at depth 5, versus 0.749 for
**flat retrieval with cross-encoder reranking**. It introduces a per-level
routing error metric and finds "summary blindness": coarse summaries lose the
specific facts needed by detail queries.

Directly explains our P1′ sequential failure and cautions against simply
adding more detail layers. Concrete implications:
- keep the hierarchy **shallow** (our 4 levels may already be too deep for unreliable routing);
- instrument **per-level accuracy**, which we already do (F1 by L1/L2/L3), and report it as a first-class metric;
- prefer a **flat shortlist + deterministic reranker** (consistent with our earlier composer probe: compat gates should be deterministic);
- beware "role summary blindness": replacing a unique pack name with a coarse role (our v2) discards specific facts and may cap fidelity.

## 4. Next-detail prediction — DetailFlow (2025, ByteDance)

Source: <https://github.com/ByteVisionLab/DetailFlow> (Apache-2.0, 181 stars, official)

Coarse-to-fine 1D AR image generation with **resolution-aware tokens**: each
subsequent token contributes additional high-resolution information; 128
tokens beat VAR's 680 and run ~2× faster. Idea: instead of fixed *categories*
per level, learn an ordering of detail decisions by information gain, so
generation starts global and refines locally. Could replace our fixed
L0→L1→L2→L3 ordering with a data-driven "next detail" order.

## 5. Scaffold + structure-preserving refinement — CoFi (NeurIPS 2026)

Source: <https://github.com/bw-park/CoFi> (MIT, 5 stars, GPU-heavy)

Two stages: (1) denoise local plans in parallel toward a shared global
scaffold (globally coherent, locally blurred); (2) **re-noise the scaffold to
an intermediate timestep and denoise again** with the local prior, restoring
local detail while preserving global arrangement. 2–8× fewer denoiser evals.

Idea for us: freeze the L0/L1 scaffold, then run a second localized refinement
pass on L2/L3 rather than predicting all levels in one pass. This targets our
weak detail levels without reintroducing the P1′ sequential cascade.

## 6. Ranked shortlist of next experiments (cheap first)

1. **MBR / verifier-best-of-k** — sample k skeletons from the existing
   denoiser, pick by deterministic verifier; compare pass rate at k=1,4,8.
   CPU-only, no retraining. (source 1)
2. **Adaptive depth** — accept at L1 when the verifier passes, refine to L3
   only on rejection; measure saved detail steps vs fidelity. (source 1)
3. **Per-level error report + shallow ablation** — report L1/L2/L3 F1 as a
   first-class metric; compare 4-level vs 2-level hierarchies. (source 3)
4. **Structure/content split** — sweep 71 pack.yml files for a structural
   vocabulary; generate structure then content. (source 2)
5. **Two-pass scaffold refinement** — CPU toy version of CoFi. (source 5)
6. **Joint tokenizer training** — only after torch/GPU approval. (source 1)
7. **Next-detail ordering** — data-driven level order. (source 4)

## 7. Honest caveats

- Sources are precedents from other domains (images, molecules, retrieval,
  competitive programming); none is a validated recipe for pack skeletons.
- hcr-core is a negative result with 1 star; its value here is the diagnostic
  (per-level error), not an architecture to copy.
- ChainCoder and DetailFlow ship runnable code but require torch and (for
  DetailFlow/CoFi) GPUs we do not have. No adoption or spend follows from
  this note.
