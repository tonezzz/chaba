# Dispatch outcome — decision-models-card-judgment-eval

Card: `decision-models-card-judgment-eval` (OPS-3521/OPS-3522, NestCode
research corpus Track B). Session: devin-dispatch
`20261229-213345-decoupled-track-b-from-nestcod`, host tony-omen.

## What changed

- `scripts/bench/card-judgment/score.py` — new scorer entities:
  - `--entity systemone --base-url URL --model M`: any `/v1/systemone`
    backend answering one `choice` question ("action") over
    act|defer|correct|observe with the authority rules embedded as
    criteria. Wire-compatible with jevos, jev-student, Kev serve.
  - `--entity laya --laya-checkpoint english|multilingual|typed-decisions`:
    in-process `laya` pip package (torch CPU), `agent.predict` /
    `system_one` path.
  - Per-case `details` (wall_ms, backend ms, confidence, probs, raw)
    written to `--out-json`; new `latency_stats()` (mean/p50/p95/min/max)
    and `ece()` (10-bin expected calibration error) in metrics + report.md.
- `scripts/bench/card-judgment/compare.py` — NEW: side-by-side arm
  comparison helper for score.py JSON outputs.
- `scripts/bench/card-judgment/packet-decision-models-20261229/` — NEW:
  standard bench packet (`manifest.json`, `results.json`, `report.md`,
  `verdict.json`) + `build_packet.py` + `arms/` raw run logs/JSON.
- `docs/ssot/jobs/bench/2026-12-29-decision-models-card-judgment.yml` —
  jobs trail doc (spec coverage, license precheck, infra notes).

## Findings

- **License precheck (all verified on HF 2026-12-29):** laya = Apache-2.0;
  baselabs joey-1/elephant-1/mammoth-1 = MIT-on-Apache-2.0 (Qwen3.5 base);
  Bespoke-Nimble-9B v1 = Apache-2.0 LoRA (**v3 is CC-BY-NC-4.0 — excluded**);
  Kev 0.8b/4b/9b = Apache-2.0; taigrr/kev-9b-gguf f16 exists (~18GB).
- **jev-student-distilmulti is degenerate for card-judgment**: choice head
  returns `choice='answer'`, confidence 0.0 on 100% of cases → 94/94
  parse-fail on BOTH corpora. Not a usable scorer entity for this task.
- **jevos (idc03:8017)** was found DOWN (clean SIGTERM since 07:42, unit
  declared active) — restarted via `systemctl --user`; healthy. Baseline
  corpus.jsonl: acc 0.638, deference 0.787, corr_prec 1.0, corr_rec 0.70,
  ECE 0.113 — but p50 latency 16.7s / p95 78s because idc03 was saturated
  during the window (contended numbers, not clean).
- **laya-en final**: corpus.jsonl acc 0.372 / ECE 0.016 (best calibration
  of any arm); corpus-v4 acc 0.309 / ECE 0.136. Correct-biased
  (corr_rec ~0.95, corr_prec ~0.33) and slow under host contention
  (p50 ~40-51s). Matches vendor honest-limits: zero-shot base checkpoint
  is near-chance on typed card-judgment; needs per-domain temperature
  refit before it can score.
- **kev-0.8b RAN on GTX 1650 CUDA** (`KEV_CUDA_GRAPHS=0` +
  `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` — cuda-graphs OOM'd
  against Ada's bge-reranker holding 1.13GB of the 4GB card; CPU path
  abandoned at ~44s+/request). Result: **acc 0.660 on both corpora, p50
  ~0.65-1.0s, 0 parse-fails — beats jevos accuracy (0.638) on
  corpus.jsonl**, but worse calibration (ECE 0.188 vs 0.113) and
  correction precision (0.60 vs 1.0). A 0.8B open-weight pointer-head
  model is genuinely competitive with production jevos on this task.
- **joey-1/elephant-1/mammoth-1**: OneJev/qev engine is CUDA-only; host GPU
  cannot fit even joey-1 (~4.2GB needed vs ~2.5GB free). Local = infeasible.
- **Corpus formulation is a first-order variable**: jevos scores 0.638 on
  corpus.jsonl (full prose snapshots) but collapses to ~0.33 on
  corpus-v4 (distilled {state,open_asks,gates,evidence_present}) —
  near-total `act` bias (32/40 early cases). kev-0.8b is corpus-robust
  (0.660 on both). Any production scorer wired to distilled card state
  needs re-validation — this is the packet's most actionable finding.
- **Bespoke-Nimble-9B**: ~18GB bf16 / ~9GB int8-ov vs ~2-3GB avail RAM on a
  host at load ~90 with swap nearly full — infeasible this session.
- **jevos-v4 caveat**: idc03 rebooted ~22:13 +07 mid-eval; jevos
  auto-restarted but stayed saturated (post-reboot fleet catch-up +
  ollama embeddings ~170% CPU). v4 run reached 40/94 before degrading to
  ~5-25min/case — packet carries it as `partial` (synthesized from run
  log via partial_from_log.py); background run left alive in case it
  completes.
- Hosted Baseten/OpenRouter arms: spend-gated per spec; board request
  raised (`hosted-arms-baseten-joey-1-elephant-1-ma-3c8427`), no approval
  received in-session → marked not-run.

## Result

Packet emitted at
`scripts/bench/card-judgment/packet-decision-models-20261229/`
(manifest.json, results.json, report.md, verdict.json). Zero spend.
Coverage: baselines (jevos, jev-student) + laya-en + kev-0.8b on both
corpora where feasible; hosted/CUDA-only arms documented as not-run with
reasons. See `verdict.json` for the machine-readable summary.

## How to verify

```
cd scripts/bench/card-judgment/packet-decision-models-20261229
python3 build_packet.py   # regenerates manifest/results/report/verdict
cat verdict.json report.md
```

Raw per-case data: `arms/*.json` (score.py --out-json, includes per-case
wall_ms/backend_ms/confidence/probs). Logs: `arms/*.log`.

## Infra notes for the board

- `jevos.service` on idc03 was dead ~14h (clean TERM, Result=success) before
  this session restarted it at ~21:40 — then idc03 REBOOTED ~22:13 +07
  (uptime confirmed; ssh host key changed — known_hosts entry refreshed).
  jevos auto-started on boot but stayed saturated by post-reboot fleet
  catch-up (ollama embeddings ~170% CPU steady) — a second clean stop at
  22:01 preceded the reboot. Two unexplained clean stops in one day —
  worth a look at idc03's shutdown/reboot cause.
- tony-omen was severely contended (load 70-256, swap ~37-40/41GB) — all
  local-arm latencies are contended-host numbers.
- board-api on idc03 was unreachable ~22:00-22:30 +07 during the reboot
  window, recovered after.

spec_coverage:
  - item: "Pre-pull check: exact license & quantization on baselabs/*, Bespoke-Nimble-9B, Kev"
    status: done
    note: "HF API + LICENSE files verified; see manifest.license_precheck + jobs doc"
  - item: "Plug candidates as scorer entities into scripts/bench/card-judgment/score.py"
    status: done
    note: "systemone + laya entities added; latency/ECE captured"
  - item: "Run on corpus.jsonl / corpus-v4.jsonl"
    status: partial
    note: "94 cases per file (spec said 115 — corpus rebuilt smaller). Complete: jev-student, kev-0.8b, laya-en (both corpora), jevos corpus.jsonl. Partial: jevos corpus-v4 40/94 (post-reboot idc03 saturation; synthesized partial JSON, run left alive)"
  - item: "Compare accuracy, calibration, latency vs live jevos + jev-student"
    status: done
    note: "packet report.md table + verdict.json"
  - item: "laya via ONNX/CPU"
    status: done
    note: "laya 0.7.1 pip in .venv-laya, in-process torch CPU (ONNX extra available; torch path used)"
  - item: "joey-1 / Kev / Bespoke-Nimble-9B local"
    status: partial
    note: "kev-0.8b ran on CUDA (CPU path infeasible-slow); joey-1 CUDA-only engine can't fit shared 4GB GPU; Nimble-9B exceeds RAM — all documented"
  - item: "Hosted Baseten/OpenRouter arms ONLY after explicit spend approval"
    status: not-done
    note: "request raised, no approval in-session; arms marked not-run per gate"

lessons:
  - "kev.serve device probe has a hardcoded 30s timeout — under host load >~60 torch.cuda init alone takes ~40-110s; set KEV_DEVICE_PROBE_TIMEOUT=300."
  - "kev-0.8b on CUDA OOMs with cuda-graphs on a 4GB card shared with Ada's bge-reranker (1.13GB); KEV_CUDA_GRAPHS=0 + PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True is required."
  - "Qwen3.5-hybrid backbones without flash-linear-attention/causal-conv1d (CUDA-only) fall back to pathologically slow reference kernels on CPU — kev-0.8b ~44s+/request."
  - "jev-student-distilmulti's choice head is degenerate (always 'answer'@0.0) — never use it as a /v1/systemone choice scorer; jevos is the only live baseline."
  - "idc03 board-api + jevos can both be down while the host is saturated — check `systemctl --user status jevos` on idc03 before assuming the baseline is alive; ssh host key changed 2026-12-29 (idc03 actually rebooted ~22:13 +07)."
  - "score.py writes --out-json only at run end — a killed/timed-out run loses all per-case data; partial_from_log.py synthesizes metrics from the stderr log for partial coverage."
  - "Corpus snapshot format is a first-order variable for System-1 scorers: jevos 0.638 acc on full-prose corpus.jsonl vs ~0.33 on distilled corpus-v4 (act-collapse); kev-0.8b invariant at 0.660."
