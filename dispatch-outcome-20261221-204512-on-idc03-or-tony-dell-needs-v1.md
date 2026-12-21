# Dispatch outcome — jev-promotion-gate-dryrun (2026-12-21)

## What was done

Re-ran the Jev promotion-gate dry run that a 2026-12-15 free-lane session
executed but never wrote up (card comm truncated at "respo…", no report,
no artifacts — verdict then: NOT VALIDATED). This run used the spec'd
method on idc03:

- Built **9 evidence dossiers** of known trading verdicts from
  `docs/reports/` + card comms + `strategy-registry.json` (mechanism,
  universe, PIT verdict, cost stress, DSR/PSR, clustered-edge/perturbation
  stats, regime splits), in two variants: `full` (verdict language kept)
  and `blind` (verdict statements stripped — reasoning-vs-echo ablation).
- Asked `/v1/systemone` two structured questions per dossier: noul
  P(promote to forward paper book) + choice {promote, hold-incubate,
  kill-retire} + confidence, on 5 backends.
- Ground truth: PROMOTE={sector-mom12, dividend-owner}, HOLD={vi-th-rank},
  KILL={gold-regime, mai-dual-mom-tradable, mom6, candlestick, vi-us-rank,
  news-sentiment}.

## Result

**Recommendation: advisory-only** (report:
`docs/reports/edge-exhaust/jev-gate-dryrun-2026-12-21.md`).

- **jevos-v5** (the production typed-decision service, idc03:8017 —
  released 2026-12-20, after the prior run): **perfect noul separation**
  on both variants — promote-truth mean p 0.83/0.78 vs kill-truth 0.05/
  0.19, zero overlap, zero false/missed promotes at p=0.5. sector-mom12
  ranks #1 (full) / #2 (blind, behind dividend-owner). mom6 (0.02–0.12)
  and candlestick (0.02–0.04) are the two lowest scores — killed
  emphatically at ~0.95 choice confidence. Choice-head confidence tracks
  correctness (only miss = gold-regime argmax noise at conf 0.075).
- **student-distilmulti**: total collapse (p≈0.003 everywhere) —
  domain-locked, useless.
- **gemma-1b/4b lanes**: ~300s+/call, HTTP 429 under mild concurrency,
  choice heads produce confident wrong answers (1b: promote@0.99 on a
  marginal; and a false KILL on sector-mom12, noul 0.035) — impractical
  and unreliable for gate duty.

Why not gate: n=9 known-verdict dossiers is a smoke test, not validation;
dossiers are agent-written; single phrasing; gate must be pinned to
jevos-v5 (other lanes disqualified). Why not reject: the production
model's discrimination is real and ablation-robust. Advisory path:
log Jev verdicts on TRL gate-4/5 promotion cards, re-calibrate after
~20–30 prospective dossiers.

## Files

- `docs/reports/edge-exhaust/jev-gate-dryrun-2026-12-21.md` — report
  (promote/kill table, metrics, recommendation).
- `docs/reports/edge-exhaust/jev-gate-dryrun-2026-12-21/run_dryrun.py` —
  dossiers + runner (full/blind variants, 5 backends).
- `docs/reports/edge-exhaust/jev-gate-dryrun-2026-12-21/results-*.json` —
  raw `/v1/systemone` answers (jevos full+blind complete; student
  complete; gemma lanes partial/429).

## How to verify

`cd docs/reports/edge-exhaust/jev-gate-dryrun-2026-12-21 && python3
run_dryrun.py --backends jevos --variant full --out /tmp/r.json` —
reproduces the jevos table (~10–70s/dossier, tailnet required).

spec_coverage:
  - item: "Build dossiers (mechanism, universe, PIT verdict, cost stress, DSR/PSR, clustered-edge stats, regime splits) from card comms/reports"
    status: done
    note: "9 dossiers x2 variants in run_dryrun.py, sourced from edge-exhaust reports + registry + vi/gold/news reports"
  - item: "Ask Jev structured question per dossier"
    status: done
    note: "noul promote? + choice promote/hold/kill per dossier; 5 backends probed"
  - item: "Metrics: rank sector-mom12 top? kill mom6/candlestick? calibration"
    status: done
    note: "report §Metrics — sector-mom12 #1 full/#2 blind; mom6+candlestick lowest p; confidence tracks correctness"
  - item: "Report docs/reports/edge-exhaust/jev-gate-dryrun-<date>.md with promote/kill table + recommendation"
    status: done
    note: "jev-gate-dryrun-2026-12-21.md — recommendation: advisory-only"

lessons:
  - jevos-v5 (idc03:8017) is the production /v1/systemone decision layer and the ONLY lane that discriminates on long evidence dossiers; student-distilmulti collapses to ~0.003 on everything and gemma-1b/4b heads take ~300s+/call + 429 under concurrency with unreliable choice heads — pin any Jev gate to jevos.
  - A verdict-stripping ablation (blind dossiers) is cheap (~2min on jevos) and separates real evidence-reading from verdict-echo; always run it before trusting a gate dry run.
  - The choice head's argmax is noisy at low confidence (gold-regime 'promote' @0.075); use noul p as primary signal and treat conf<~0.3 choice answers as escalate-to-human.
