# NestCode research corpus — Gemini 2026-12-27 export ingest

Status: catalogued 2026-12-28 (card `nestcode-research-corpus`, OPS-3521;
dispatch `20261228-120510-source-docs-google-drive-expor`). Feeds the eval
card `nestcode-pseudocode-rust-eval` (OPS-3522).

## Provenance and credibility floor

All seven sources are **Gemini Canvas "Output.md" exports** — generated
summary documents, not raw chat transcripts. They are written in Thai and
cite each other loosely. Treat every claim below as a *lead to verify*, not
a fact: model names, benchmark numbers, and version strings (e.g. "Jev
1.14", "Claude Sonnet 5.5", "Qwen3.5-27B", "BitRL") are 2026-era claims from
a summary layer and must be re-verified against primary sources before any
eval arm is built on them.

| # | Source doc (Google Drive) | Exported |
|---|---|---|
| S1 | `Chaba_AI_Async_Communication/01_Inbox_From_AI/2026-12-27_Pseudocode_to_Code_and_NCM_Output.md.docx` | 2026-12-27 20:53 ICT |
| S2 | `Chaba_AI_Async_Communication/01_Inbox_From_AI/2026-12-27_NCM_vs_Pseudocode_and_High_Level_Architecture_Output.md.docx` | 2026-12-27 ~20:5x ICT |
| S3 | `Chaba_AI_Async_Communication/01_Inbox_From_AI/2026-12-27_Rust_and_Refactoring_Specialized_Models_Output.md.docx` | 2026-12-27 20:47 ICT |
| S4 | `Chaba_AI_Async_Communication/01_Inbox_From_AI/2026-12-27_Jev_AI_vs_Open_Weight_Decision_Models_Output.md.docx` | 2026-12-27 21:14 ICT |
| S5 | `2026-12-27_CI_CD_Pseudocode_Chaba_Output.md.docx` (Drive root) | 2026-12-27 ~20:5x ICT |
| S6 | `สรุปประเด็นโมเดล AI ขนาดเล็ก 1-bit (BitNet, RLHF และการรันบนแรม 4GB).docx` (Drive root) | 2026-12-27 20:34 ICT |
| S7 | `Chaba_AI_Async_Communication/01_Inbox_From_AI/สรุปข้อมูลโมเดล Laya และการปรับจูนสำหรับงานตัดสินใจเฉพาะทางในทรัพยากรจำกัด.docx` | 2026-12-27 21:11 ICT |

Text extracts were re-produced 2026-12-28 via `rclone copyto` + docx unzip
(the `/tmp/gemini-exports/*.md` extracts from the sourcing session were
ephemeral and gone). The `.docx` files remain the canonical artifacts on
Drive; this doc is the durable index.

## Idea inventory

Statuses: `candidate` = sourced, unevaluated · `eval'd` = we have
in-house evidence · `rejected` = evidence says no · `reference` = process/
prior-art note, not an experiment arm.

Eval homes convention: the `nestcode` bench domain
(`docs/ssot/infrastructure/ssot.nest-bench.yml`) owns corpus + scorer;
per-experiment packets follow the `ncm-code-blocks/*-packet/` pattern
(manifest + results.json + report.md + verdict.json); suites follow the
`ssot.nest-training.yml` golden/hard/adversarial tier model; new bench
code lands under `scripts/bench/<domain>/` or `evals/<domain>/`.

### 1. Pseudocode→code tool inventory (S1)

**Claim:** a survey of open-source pseudocode→code converters exists and
splits cleanly into rule-based parsers vs LLM-assisted compilers:

- `asadsandhu/Pseudo2Code` — Transformer trained from scratch (PyTorch) on
  the Stanford SPoC dataset → C++; Gradio app on HF Spaces.
- `vytskalt/pseudoc` — LLM-backed pseudocode compiler (OpenAI-compatible or
  self-hosted), emits Go and compiles to native executable.
- `PseuToPy/PseuToPy` — Python package, fixed pseudocode grammar → Python.
- `conductiveIT/OCR-Pseudocode-to-Python` — OCR A-Level pseudocode →
  Python with simple IDE GUI.
- `Harsini15/Automatic-c-code-generator` — Lex/Yacc-based algorithm/
  pseudocode → C.

Selection guidance in the source: fixed-grammar pseudocode → rule-based
(Lex/Yacc, PseuToPy, OCR-Pseudocode-to-Python); free-form pseudocode →
LLM-assisted (pseudoc, Pseudo2Code-style).

**Credibility:** repo names are checkable on GitHub; "trained on SPoC" and
app claims are plausible but unverified here. Academic/student-grade tools —
none is a production dependency candidate; value is as *prior art* for what
a stage-1→stage-2 pipeline looks like.

**Status:** `reference` (inventory) — `pseudoc` is the only entry matching
our stack (OpenAI-compatible endpoint → we could point it at LiteLLM/ollama).

**Eval hook:** `evals/nestcode/tools/` — optional arm: run `pseudoc` against
the nestcode corpus pseudocode drafts as a stage-2 baseline comparator.
Low priority; only if the main eval shows stage-2 is the bottleneck.

### 2. NCM coarse-to-fine stage-1 hypothesis (S1, S2)

**Claim:** NCM (HazyResearch `ncm`, multiscale residual VQ tokenizer +
level-parallel transformer, ~9–31× faster than diffusion baselines) is well
suited to generating *high-level structure* (module outlines, data flow,
core logic) as pseudocode/concepts, which then hands off to a normal coding
LLM (Qwen-Coder, Claude) for real implementation with compiler/linter
checks. Direct spec→code on large projects suffers context drift,
architecture hallucination, and messy structure.

**Credibility:** the NCM framework exists and the coarse-to-fine premise is
the published design. But "9–31× faster than diffusion" is a text-generation
benchmark claim, not a code-structure claim. The workflow recommendation
(NCM drafts structure → coding LLM implements) is a hypothesis, not a
result.

**In-house evidence (decisive context):** `ncm-code-blocks/` (OPS-1325)
already ran this experiment family hard on 2026-11-25→30:

- NCM **proper is retired**: six+ pre-registered tokenizer attempts all hit
  codebook collapse (1 code per level); `packet-util-ext` made it worse;
  frozen decision 2026-11-30. Official `hazyresearch/ncm-checkpoints`
  tokenizers work (0.79 utilisation) — our *recipe*, not the concept, failed.
- The **composition lane** (JevOS block choice + role-conditioned detail
  generator + deterministic compat, explicitly *not* NCM) shows a bounded
  positive: +0.33 to +0.53 median advantage over glue baselines across
  12→36-task packets, verdict `watch`, in-sample confound partially
  controlled. See `ncm-code-blocks/LEARNING.md`.
- ChainCoder/DetailFlow/CoFi/hcr-core precedents already catalogued in
  `ncm-code-blocks/ncm-code-blocks-external-ideas.md`.

**Status:** `eval'd` for NCM-proper (`rejected` — recipe-level failure,
parked not refuted at concept level); the *stage-1 coarse-planner*
hypothesis survives reframed as the composition lane → `candidate`.

**Eval hook:** reuse `ncm-code-blocks/` packet pattern; the nestcode eval
(OPS-3522) stage-1 arm can test "pseudocode+tests intermediate artifact"
without any NCM component — the NCM question only reopens if a working
multiscale tokenizer appears.

### 3. SLM prompt strategies for pseudocode work (S5 §5)

**Claim:** small language models are strong at parsing/structuring
pseudocode syntax and weak at deep type systems and multi-layer algorithms.
Recommended prompt strategies: explicit role definition ("Expert Pseudocode
Translator & Algorithmic Designer"), 1–2 few-shot examples, chain-of-thought
step breakdown before final output, and hard constraints (no invented
functions, standard If/Else/Loop only, syntax check before emit).

**Credibility:** generic-but-sound prompt-engineering advice; nothing
novel. Consistent with what our lanes already do (flash-lite needs
write-then-fill ordering per `ssot.devnest-lanes.yml` free-opencode notes).

**Status:** `candidate` — cheap to fold into the stage-1 prompt template.

**Eval hook:** prompt-arm ablation inside the nestcode suite — same corpus,
stage-1 prompt with vs without role/few-shot/CoT/constraint blocks; measure
stage-2 compile-fix iterations (the metric that matters per OPS-3522).

### 4. Rust-specialized model picks + compiler-in-loop (S3)

**Claim:** Rust's ownership/borrowing/lifetimes/async make general models
produce non-compiling code; recommended picks (2026): self-hosted
**Qwen3-Coder 8B/30B** (local lane) and frontier **Claude Sonnet/Opus,
DeepSeek, GPT, GLM** for deep Rust; workflow = **compiler-in-the-loop**
(`cargo check` + `cargo clippy` errors fed back until green) and
Axum/Actix-style structured frameworks. For review/refactor: separate
bug-detection from patching, diff-scoped context + repo indexing, static
analysis (CodeRabbit-style) + tests before merge.

**Credibility:** direction is right and matches our own dispatch experience
(borrow-checker failures motivated the `board-invariants-rs` adversarial
slice in OPS-3522). Specific model version names are unverified 2026
vintage; Qwen3-Coder family is real and already our assumed stage-1/2
candidate. The compiler-in-loop claim is standard practice, not novel.

**Status:** `candidate` — this *is* the OPS-3522 eval design; the doc adds
model-size guidance (8B vs 30B local) and the clippy-in-loop detail.

**Eval hook:** `evals/nestcode/rust/` — arms: {direct spec→code,
pseudocode+tests→code} × {Qwen3-Coder-8B, BitNet-b1.58-2B, frontier
baseline}; metric = `cargo check` first-pass rate + fix iterations
(OPS-3522 metrics block). Corpus: kanban spec→merged-diff pairs +
`rust/` ports.

### 5. BitNet b1.58 — 1.58-bit ternary weights on 4 GB CPU (S6)

**Claim:** BitNet b1.58 uses ternary weights {-1,0,+1} (~log2(3)=1.58
bit/weight); a 2B model fits ~1.3 GB RAM (0.7B ~400 MB) and runs on a
4 GB CPU laptop via **bitnet.cpp** (Microsoft Research, llama.cpp-derived,
x86+ARM kernels). **BitRL** research: frozen 1-bit backbone + trainable
heads for continual/specialized learning (code, agent tasks) without
touching the base.

**Credibility:** BitNet b1.58 and bitnet.cpp are real (Microsoft
research, official repo + HF checkpoints exist). "2B ≈ 1.3 GB" is the
commonly cited figure. BitRL is plausible recent research — verify before
citing. Energy/speed claims ("many× faster") are vendor-directional.

**Status:** `candidate` — already named a stage-1 candidate in OPS-3522
("BitNet b1.58 2B, CPU ~1.3GB — fits mn01/idc03 via bitnet.cpp").

**Eval hook:** needs a bitnet.cpp serving unit first (ansible playbook —
`ansible-first` rule; likely a new unit on mn01 or idc03, ~1.3 GB model
pull). Then `evals/nestcode/` arm vs Qwen3-Coder-8B on the same corpus;
compare stage-1 pseudocode quality + stage-2 fix cycles + wall-time/cost.

### 6. Laya — 395M open-weight System-1 decision model (S7, also S4 §2 note)

**Claim:** Laya (Convai Innovations) is a non-autoregressive decision model
on a ModernBERT-large backbone (~395M–421M params, <1 GB RAM, ~33 ms,
100+ languages) emitting Choice/Score/Noul primitives with calibrated
probabilities — no free text, so no format hallucination or invented
enums. Zero-shot ~35%; fine-tuned (RLCD/synthetic+calibration) >76%.
Limits: keep Choice options <20; needs temperature calibration; best as
a System-1 pre-filter/escalation layer before a bigger model. License
Apache-2.0 per S4's note (322M–421M variants cited).

**Credibility:** specific enough to be a real product/research artifact —
but "Convai Innovations / Laya" should be verified (HF repo, license,
actual param count) before any adoption talk. The zero-shot→fine-tune
jump (35%→76%) is a vendor-style claim needing our own corpus to confirm.

**Status:** `candidate` — relevant beyond nestcode: it is a *decision-plane*
candidate for the jev-routing lane family, not a code model.

**Eval hook:** two options — (a) nestcode-adjacent: Laya as stage-0 router
("does this spec need pseudocode-first?") scored on the nestcode corpus;
(b) decision-plane: add Laya as a `scorer` entity in
`scripts/bench/card-judgment/score.py` (entities: rules|ollama|openai|ada
— a new `laya` entity fits the existing harness) and run the card-judgment
corpus. (b) is cheaper and reuses a live bench domain.

### 7. Jev vs open-weight decision models — Mammoth-1 / Elephant-1 (S4)

**Claim:** structured "System One" decision models (single parallel
forward pass → schema-bound Choice/Score/Noul + calibrated confidence)
compared: **Jev AI 1.14** (TypeSafe AI, proprietary hosted-only, 64K ctx,
$0.042–0.084/1M input, ~220 ms, 78.1% MS-102-bench avg) vs **Mammoth-1**
(27B, Base Labs/Baseten, MIT, Qwen3.5-27B-derived, 262K ctx,
~$0.05–0.10/1M or self-host, #1 on "Jev Decision Index 0.4" 71.24/208,
96.7% GraduallyBench) vs **Elephant-1** (9B, same family, 16K ctx,
~$0.02/1M or self-host, ~114 ms, 77.3% MS avg — 0.8 behind Jev). Also
named: Perplexity Decider V1.2, Nimble (Apache-2.0 9B), Joey-1 (2B
routing), Kev (Qwen3.5 0.8–9B local TypeSafe-SDK replacement). Recommended
pattern: System-1 decision model as router/classifier/guardrail +
System-2 LLM for reasoning; confidence thresholds from *our* labeled
data; always include an `other/unknown/human_review` abstention option.

**Credibility:** mixed. The *category* is real — our own `jevos
/v1/systemone` (idc03:8017) already serves Choice/Noul and the
`jev-routing` lane is live. Whether "Mammoth-1/Elephant-1/Jev 1.14/JDI"
exist under those names with those scores is unverified — these read like
2026 vendor/benchmark-index names a Gemini summary could have synthesized.
The System-1+System-2 pattern and abstention-option advice are sound and
match `ssot.nest-training.yml` promotion-gate philosophy.

**Status:** `eval'd` for the Jev side (jevos live, jev-student distilled,
card-judgment T3 gate passed 3×); `candidate` for every open-weight
alternative.

**Eval hook:** `scripts/bench/card-judgment/` — add open-weight decision
models as scorer entities (the harness already supports pluggable
entities); corpus = `corpus.jsonl` 115 cases. Hosted arms (Baseten/
OpenRouter Mammoth/Elephant) need a spend decision → board request first;
self-hostable arms (Kev/Qwen3.5-0.8B/9B, Laya) can run on existing ollama/
CPU lanes for $0.

### 8. CI/CD, static analysis, and test strategy for pseudocode conversion (S5 §1–4)

**Claim:** GitHub Actions pipeline (push/PR triggers → env setup →
deps+cache → lint → unit+integration tests); static analysis via
**Semgrep** and **SonarQube/SonarCloud** with quality gates; testing =
unit tests for the parser + end-to-end conversion tests (pseudocode vs
expected code + compiler check) + regression suite on model/parser
updates.

**Credibility:** standard CI/CD advice, accurate as far as it goes.
Written for a hypothetical standalone "pseudocode engine" repo — our
actual pipeline is kanban-dispatch + merge-sweep + pre-registered bench
gates, which already covers the intent.

**Status:** `reference` — maps onto existing practice: golden/hard/
adversarial tiers (`ssot.nest-training.yml`), pre-registered packets with
verdict.json (`ncm-code-blocks/`), merge gates (`ssot.devnest-lanes.yml`).
Nothing to adopt verbatim; Semgrep could be a cheap add to dispatch
close-out if wanted (separate card).

**Eval hook:** n/a — the eval *is* the test strategy; corpus gold diffs +
`cargo check`/`pytest` first-pass metrics per OPS-3522.

## Cross-asset map

| Asset | Relation |
|---|---|
| `ncm-code-blocks/` (OPS-1325, card `ncm-code-blocks-detail-composer`) | NCM stage-1 evidence + packet/verdict pattern; composition lane = reframed coarse-to-fine |
| `docs/ssot/infrastructure/ssot.nest-training.yml` | train→bench→promote loop; golden/hard/adversarial suites; `nest-train-loop.py` stage pattern the eval reuses |
| `docs/ssot/infrastructure/ssot.nest-bench.yml` | bench domain registry — `nestcode` domain added alongside this doc |
| `docs/ssot/infrastructure/ssot.devnest-lanes.yml` | lane costs/executors for eval arms (free-opencode, local-gpu-packs, paid_frontier, kk_mac_local) |
| `evals/` + `scripts/bench/` | eval home convention (`evals/nestcode/` proposed; `scripts/bench/card-judgment/` for decision-model arms) |
| `docs/kb/ncm-jev-nest-exploration-procedure.md` | P0–P5 experiment ladder + packet manifest the nestcode eval should follow |
| Card `nestcode-pseudocode-rust-eval` (OPS-3522) | the consuming eval card — corpus, arms, metrics already specced |

## Primary-source verification status (resolved 2026-12-30)

Primary-source checks (web / Hugging Face / GitHub / arXiv) resolved
existence for the Gemini-summary model names below. Use these verified
repo IDs and facts instead of the loose 2026-12-27 summary labels (matches
`verification_debt` in `docs/ssot/infrastructure/ssot.nest-bench.yml`).

| Item | Status | Verified primary-source details |
|---|---|---|
| **BitNet b1.58 2B** | Verified real | Microsoft official HF repos: `microsoft/bitnet-b1.58-2B-4T`, `microsoft/bitnet-b1.58-2B-4T-bf16`, `microsoft/bitnet-b1.58-2B-4T-gguf` (~2B params, 4T tokens, native ternary W1.58A8). Requires `microsoft/BitNet` (`bitnet.cpp`) for CPU kernel speedup. **Still open:** `bitnet.cpp` host build/perf test on `mn01` / `idc03`. |
| **BitRL** | Verified real | `arxiv 2604.24273`: frozen 2B BitNet b1.58 + ~50K-param heads on `bitnet.cpp`, claiming 10–16× memory reduction / 85–98% perf retention. |
| **Laya (Convai Innovations)** | Verified real | `convaiinnovations/laya`, Apache-2.0, ModernBERT-large **421M total / 395M encoder**, RLCD, `Choice` / `Score` / `Noul`, ~33 ms on T4. Independent audits note under-confident calibration (ECE `0.204 → 0.037` after temperature refit). |
| **Base Labs (Baseten) decision family** | Verified real | Open-weight, Qwen3.5-based, System One API compatible: `baselabs/mammoth-1` (27B), `baselabs/elephant-1` (9B), `baselabs/joey-1` (2B). |
| **Other System-1 models & benchmarks** | Verified real | `Jev 1.14` (`typesafe/jev-1.14`), `Perplexity Decider` (`pplx-decider-v1.2` / `v1.3` 27B), `Kev` (`jaredpalmer/kev-0.8b` / `4b` / `9b`, `/v1/systemone` drop-in), `Bespoke-Nimble-9B` / `Nimble v4 Max`, **Jev Decision Index**, and **GraduallyBench**. Broader ecosystem census recorded in `ssot.nest-bench.yml`. |

## Eval outcomes summary (2026-12-29 → 2026-12-30)

### Track A — NestCode (`OPS-3522` → `OPS-3636`, `BEN-3570`, `OPS-3745`)

- **Rust ablation at `reps=3`** (`evals/nestcode/reports/2026-12-30-p0-followup-reps-ref-tests.md`, `n=33/arm`, `fix-iters=3`, stage-1 = stage-2 = `gemini-3.5-flash-lite-free`): **pseudocode-only (`pc`) beat `direct` on every aggregate** —
  - 1st-pass: **64%** (21/33) vs 48% (16/33) (**+16 pp**)
  - Final: **82%** (27/33) vs 76% (25/33) (**+6 pp**)
  - `fix_mean`: **0.73** vs 1.06 (**−31%** fix-iters)
  - Total tokens: **105k+84k** vs 104k+95k (fewer total tokens)
  - Hidden held-out reference tests (`heldout_rust.py`): **70%** (23/33) vs 67% (22/33)
  - **`pct` (pseudocode+tests) was neutral-to-worse than `pc`** (52% 1st-pass, 1.03 `fix_mean`, 67% held-out, 130k+104k tokens) — generated tests did not help over pseudocode alone. *(Earlier single-rep `n=11` pilot had failed the gate on noise and `llama3.2:3b` / `hermes3:8b` parse failures.)*
- **Stage-1 format-adherence screen** (`250fb7b759a`, `evals/nestcode/reports/2026-12-30-qwen25coder-stage1-screen.md`): `qwen2.5-coder:7b` failed the 80% JSON parse gate (**59%**: `pc` 6/11, `pct` 7/11), trailing generalist `or-free-gemma31b` (86%) → next lever is JSON-mode / grammar constraint or BitNet-2B, not another coder base model.
- **Python subset (`BEN-3570`) & synthetic corpus (`OPS-3745`)**: self-grade inflated ~3.4× and `subset-coding` saturated at ~7/25 held-out testable; `evals/nestcode/gen_synth_corpus.py` landed to generate gold-verified synthetic Python tasks.

### Track B — Decision Plane (`KNB-3614`, `scripts/bench/card-judgment/packet-decision-models-20261229/report.md`, $0 spend)

- **`jaredpalmer/kev-0.8b`** (GTX 1650 CUDA bf16): **0.660 acc** on both `corpus` and `corpus-v4`, **0 parse fails**, **654–1035 ms p50**, `corr_rec` 0.967, ECE `0.188–0.206`.
- **`jevos`** (`idc03:8017` OpenVINO int8): `0.638` acc on `corpus` (5 parse fails, **16.7 s p50**, ECE `0.113`); `corpus-v4` partial.
- **`convaiinnovations/laya`** (English 421M, zero-shot CPU torch): `0.372` / `0.308` acc, `39–51 s` p50 (0 parse fails, ECE `0.0155`/`0.1357`).
- **`jev-student`**: `0.000` acc (`94` parse fails — unusable on this contract).
- **`baselabs/{joey-1,elephant-1,mammoth-1}` & `Bespoke-Nimble-9B`**: not run locally (VRAM/RAM limits on 4 GB GTX 1650 host; hosted arms spend-gated).
