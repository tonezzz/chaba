# Dispatch outcome — decision-models-card-judgment-eval

Card: `decision-models-card-judgment-eval` (OPS-3521/OPS-3522, NestCode
research corpus Track B). Session: devin-dispatch
`20261229-233436-decoupled-track-b-from-nestcod`, host mn01 — **attempt 2**.

## What happened this attempt

The prior devin dispatch (`20261229-213345`, tony-omen) did the real work
but merge-sweep declared its session gone while it was still alive — the
host hit load ~160 and went unreachable. This attempt **harvested its
uncommitted worktree over ssh** (score.py entities, compare.py,
packet skeleton, 5 completed arm JSONs, drafted outcome/jobs docs), then
completed the missing arms from healthier hosts:

- `laya` checkpoints: mn01 ran multilingual both corpora (321M fits its
  ~2.4GB avail; the 421M english/typed-decisions checkpoints kept dying
  to **earlyoom** — no swap, ~580MB avail floor at ~1.97GB RSS, 8/8
  retries killed). english + typed-decisions ran on **idc02** (9.3GB
  avail) — all 6 laya arm×corpus combos now complete.
- `jevos corpus-v4`: tony-omen's run wedged at 39/94 — idc03 is saturated
  (4 cores, load ~18, llama-server at 168% CPU; even a trivial probe
  timed out at 300s). A duplicate run from mn01 also starved; both
  abandoned. The 39 completed cases were reconstructed from the run log
  into `arms/jevos-partial-corpus-v4.json` + a fair 39-case subset table
  (`partial-v4-subset.md`, candidates recomputed on same case_ids).

## What changed (committed on this branch)

- `scripts/bench/card-judgment/score.py` — new scorer entities (from
  prior session, reviewed + kept): `--entity systemone` (any
  `/v1/systemone` backend: jevos, jev-student, Kev — one choice question
  over act|defer|correct|observe) and `--entity laya` (in-process
  `laya` pip pkg, english|multilingual|typed-decisions checkpoints).
  Per-case `details` (wall_ms, backend ms, confidence, probs, raw) in
  `--out-json`; new `latency_stats()` + `ece()` in metrics and report.md.
- `scripts/bench/card-judgment/compare.py` — NEW arm-comparison helper.
- `scripts/bench/card-judgment/packet-decision-models-20261229/` — NEW
  standard bench packet: `manifest.json`, `results.json`, `report.md`,
  `verdict.json`, `partial-v4-subset.md`, `build_packet.py` (regenerates
  the packet), `arms/` raw per-arm JSON/MD/log evidence,
  `crosscheck-*.json` duplicate-host runs.
- `docs/ssot/jobs/bench/2026-12-29-decision-models-card-judgment.yml` —
  jobs trail doc (spec coverage, license precheck, infra notes).

## Results (see packet report.md for the full table)

corpus.jsonl (94 cases, prose snapshots):

| arm | acc | deference | corr_prec | ECE | p50 ms |
|---|---|---|---|---|---|
| jevos (live baseline) | 0.638 | 0.787 | 1.000 | 0.113 | 16731* |
| **kev-0.8b** | **0.660** | 0.808 | 0.604 | 0.188 | 1035 |
| laya-en | 0.372 | 0.713 | 0.367 | 0.016 | 16416 |
| laya-td | 0.362 | 0.692 | 0.591 | 0.065 | 19520 |
| laya-ml | 0.340 | 0.638 | 0.350 | 0.267 | 1414 |
| jev-student | 0.000 (degenerate) | — | — | — | 183 |

*contended hosts everywhere tonight; latencies are directional only.

corpus-v4 (94 cases, distilled briefs): kev-0.8b acc 0.660 again;
laya family 0.28–0.31; jev-student degenerate; **jevos incomplete**
(39/94 — on that fair subset kev 0.692 vs jevos 0.333, see
`partial-v4-subset.md`).

Headline: **kev-0.8b (jaredpalmer, Apache-2.0, frozen Qwen3.5-0.8B +
pointer head) is genuinely competitive with production jevos on
card-judgment** — equal-or-better accuracy on both corpora at ~16-25×
lower latency, 0 parse-fails, but worse calibration (ECE ~0.19-0.21 vs
0.113) and correction precision. The whole laya family is weak
zero-shot (acc ~0.28-0.37, extreme `correct` bias — consistent with the
vendor's own honest-limits note that checkpoints need per-domain
temperature refit; laya itself warns its shipped temperatures are
invalid). jev-student's choice head is formally unusable (returns
'answer'@0.0 on 100% of cases).

## Pre-pull check (verified on HF 2026-12-29)

- convaiinnovations/laya (+multilingual, +typed-decisions): Apache-2.0,
  safetensors ~842MB/644MB/842MB (bf16).
- baselabs/joey-1|elephant-1|mammoth-1: MIT-on-Apache-2.0 (Qwen3.5 base);
  safetensors + custom OneJev/qev engine, **CUDA-only**.
- bespokelabs/Bespoke-Nimble-9B: v1 Apache-2.0 LoRA (v3 = CC-BY-NC —
  excluded). No public merged GGUF for v1 (only v3-GGUF exists);
  `jermalk/...-decision-int8-ov` is Apache OpenVINO int8 but needs an
  OpenVINO serving stack + /v1/systemone adapter — out of scope.
- jaredpalmer/kev-0.8b|4b|9b: Apache-2.0 (LoRA + head.pt);
  `taigrr/kev-9b-gguf` f16 exists (~18GB, too large).

## How to verify

```
cd scripts/bench/card-judgment/packet-decision-models-20261229
python3 build_packet.py   # regenerates manifest/results/report/verdict
cat report.md verdict.json partial-v4-subset.md
```

Per-case evidence: `arms/*.json` (score.py --out-json: metrics +
details with wall_ms/backend_ms/confidence/probs/raw per case).
Cross-host determinism check: `crosscheck-laya-en-corpus{,-v4}-tony-omen.json`
vs `arms/laya-en-corpus{,-v4}.json` — **94/94 identical predictions on
both corpora** (idc02 vs tony-omen), confirming laya accuracy/calibration
is host-independent; only latency differs.

## Infra notes for the board

- **idc03 jevos was un-serviceable for ~2h tonight**: host rebooted
  ~22:12 (+07), load ~18-20 on 4 cores with llama-server at 168% —
  `/v1/systemone` could not complete even a trivial probe in 300s while
  `/health` stayed "ready". The corpus-v4 bench died at 39/94. If jevos
  is expected to serve live card-judgment traffic, idc03 needs CPU
  headroom or jev thread priority — worth a card.
- tony-omen hit load ~160 and went ssh-unreachable ~22:39-23:30; its
  dispatch session survived but merge-sweep already reaped the card.
  Worktree artifacts were recoverable via ssh — dispatch sessions should
  commit early/often on long bench runs.
- mn01 has **no swap + earlyoom @10%**: any ~2GB RSS job is a coin-flip
  (killed 12/12 times for 421M laya; 322M multilingual survived). Batch
  evals needing >~1.5GB should target idc02 (9GB avail) not mn01.
- jevos.service on idc03: prior session found it dead ~14h (clean TERM)
  and restarted it; it restarted again at 23:34 (post-reboot?) — the
  unit's restart provenance is worth a look.

spec_coverage:
  - item: "Verified HF repos & candidates (laya, joey-1, elephant-1, mammoth-1, Bespoke-Nimble-9B, Kev)"
    status: done
    note: "all repos re-verified on HF API 2026-12-29; see manifest.license_precheck + jobs doc"
  - item: "Pre-pull check: exact license & quantization on baselabs/*, Bespoke-Nimble-9B, Kev"
    status: done
    note: "licenses + formats verified without pulling weights; v3-Nimble CC-BY-NC excluded; no v1 GGUF exists"
  - item: "Plug candidates as scorer entities into scripts/bench/card-judgment/score.py"
    status: done
    note: "systemone + laya entities added; latency_ms + ECE captured per case"
  - item: "Execution order (zero-spend local-first): 1. laya via ONNX/CPU"
    status: done
    note: "laya 0.7.1 pip, in-process torch CPU on idc02+mn01, all 3 checkpoints × both corpora; ONNX extra exists but no shipped .onnx graph (export_onnx.py not in package/repo) — torch path used"
  - item: "Execution order: 2. joey-1 / Kev / Bespoke-Nimble-9B local"
    status: partial
    note: "kev-0.8b RAN (CUDA, tony-omen GTX1650); kev-4b/9b too big for host RAM; joey-1 CUDA-only engine can't fit 4GB shared GPU; Nimble-9B no license-clean runnable artifact (v1 LoRA-only, v3 GGUF is CC-BY-NC) — all documented in manifest.not_run"
  - item: "Execution order: 3. Hosted Baseten/OpenRouter arms ONLY after explicit spend approval"
    status: not-done
    note: "board request hosted-arms-baseten-joey-1-elephant-1-ma-3c8427 still OPEN (no answer in-session); arms marked not-run per gate — zero spend maintained"
  - item: "Run on corpus.jsonl / corpus-v4.jsonl (115 cases)"
    status: partial
    note: "in-tree corpora are 94 cases each (spec's 115 stale — corpus has been 94 since before HEAD~20). All arms ran both corpora EXCEPT jevos corpus-v4 (wedged at 39/94 — reconstructed as jevos-partial + subset table)"
  - item: "Compare accuracy, calibration, and latency against live jevos (idc03:8017) and jev-student"
    status: done
    note: "packet report.md table + verdict.json + partial-v4-subset.md; accuracy+calibration(ECE)+latency(p50/p95) per arm per corpus"
  - item: "Done when: standard bench packet emitted (manifest.json, results.json, report.md, verdict.json)"
    status: done
    note: "scripts/bench/card-judgment/packet-decision-models-20261229/ — all four files + arms/ evidence; build_packet.py regenerates"

lessons:
  - "Dispatch worktrees on flaky hosts: commit artifacts EARLY — the tony-omen session's whole bench lived uncommitted for ~2h and nearly vanished when the host hit load ~160; ssh-harvest worked only because the worktree survived."
  - "mn01: no swap + earlyoom kills any ~2GB RSS proc at ~580MB avail — 421M-param CPU inference does NOT fit; 322M barely does. Route >1.5GB batch jobs to idc02 (9GB avail) or accept contended-host numbers."
  - "laya (convaiinnovations) is deterministic across hosts — idc02 vs tony-omen runs agreed 94/94 predictions on both corpora; cross-host result harvesting is safe for accuracy, only latency differs."
  - "jevos /v1/systemone can go un-serviceable while /health stays 'ready' — idc03 saturation (llama-server 168%/4c) starved inference to >300s/probe; health endpoint is not a serving proof, probe the actual endpoint."
  - "systemone choice-question eval: jev-student-distilmulti's choice head is degenerate (always 'answer'@0.0) — never use it as a scorer baseline; jevos is the only live baseline and kev-0.8b already beats it on this corpus."
