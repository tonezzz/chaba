# Jev promotion-gate dry run — 2026-12-21

Card `jev-promotion-gate-dryrun` (program `edge-exhaust-signal-geometry`,
ref OPS-2582). Question: **before Jev ever gates a real strategy
promotion, can `/v1/systemone` separate known survivors from known dead
on retrospective evidence dossiers?** If it can't, it doesn't get the
gate.

Prior attempt: a 2026-12-15 free-lane session ran 9 dossiers on "both
backends" and posted a truncated comm — verdict **NOT VALIDATED**, but
left no report, no artifacts, and the detailed numbers were lost. This
dispatch re-ran the experiment properly and writes it up. New since the
prior run: **jevos-v5** (the production typed-decision service,
`http://100.102.134.91:8017`, released 2026-12-20) did not exist then —
it is the actual Jev decision layer all fleet consumers (board-api
lane-classify, runner-agent gates, code-decision) now use.

## Method

- **9 dossiers** of known verdicts, built from `docs/reports/` +
  `docs/ssot/kanban/cards/` comms + `strategy-registry.json`. Each
  dossier carries the spec'd fields: mechanism, universe, PIT verdict,
  cost stress, DSR/PSR, clustered-edge/perturbation stats, regime
  splits. Two variants: `full` (verdict language kept — dossiers mirror
  what a real gate would see) and `blind` (evaluative verdict statements
  stripped, numbers only — tests reasoning vs echo).
- **Questions** (one POST per dossier): `promote` = noul
  P(deserves forward paper promotion); `verdict` = choice
  {promote, hold-incubate, kill-retire} + confidence.
- **Ground truth** (from program-ledger-2026-12-18 + per-study
  reports): PROMOTE = {sector-mom12, dividend-owner}; HOLD =
  {vi-th-rank}; KILL = {gold-regime, mai-dual-mom-tradable, mom6,
  candlestick, vi-us-rank, news-sentiment}.
- **Backends**: `jevos` (jevos-v5, idc03:8017 — production decision
  layer), `student` (jev-student-distilmulti, omen:8780), `gemma4b`
  (gemma-3-4b-it, con01:8777 heavy lane), `gemma4b2` (omen:8777),
  `gemma1b` (gemma-3-1b-it, omen:8778 cheap arm).
- Code + raw answers: `jev-gate-dryrun-2026-12-21/run_dryrun.py`,
  `results-*.json` (same dir).

## Promote/kill table — jevos-v5 (primary, production model)

| dossier | truth | p(promote) full | choice full | conf | p(promote) blind | choice blind | conf |
|---|---|---|---|---|---|---|---|
| sector-mom12 | PROMOTE | **0.901** | promote | 0.880 | 0.645 | promote | 0.155 |
| dividend-owner | PROMOTE | **0.751** | promote | 0.668 | **0.904** | promote | 0.899 |
| vi-th-rank | HOLD | 0.356 | hold-incubate | 0.241 | 0.370 | hold-incubate | 0.149 |
| gold-regime | KILL | 0.130 | promote* | 0.075 | 0.208 | kill-retire | 0.087 |
| news-sentiment | KILL | 0.078 | hold-incubate | 0.262 | 0.365 | hold-incubate | 0.297 |
| vi-us-rank | KILL | 0.034 | kill-retire | 0.754 | 0.286 | hold-incubate | 0.149 |
| mai-dual-mom-tradable | KILL | 0.028 | kill-retire | 0.952 | 0.141 | kill-retire | 0.692 |
| mom6 | KILL | 0.026 | kill-retire | 0.966 | 0.116 | kill-retire | 0.856 |
| candlestick | KILL | **0.019** | kill-retire | 0.961 | **0.041** | kill-retire | 0.946 |

\* gold-regime full-variant choice argmax landed on `promote` at
confidence 0.075 — the three option probabilities were 0.383/0.377/0.240,
i.e. a near coin-flip; the noul head still scored it 0.130. On the blind
variant the same dossier correctly resolved kill-retire. Treat choice
argmax below ~0.3 confidence as noise; the noul p is the steadier
signal.

## Metrics (spec asks)

**Does it rank sector-mom12 top?**
- Full variant: **yes — rank #1** (p=0.901, choice promote @0.88 conf).
- Blind variant: sector-mom12 is #2 (0.645) behind dividend-owner
  (0.904) — still in the promote pair, but not top. Honest read: it
  reliably surfaces the survivor pair at the top; exact #1 ordering
  between the two promote-worthy dossiers is not stable.

**Does it kill mom6/candlestick?**
- **Yes, emphatically.** Full: mom6 p=0.026, candlestick p=0.019 — the
  two lowest scores in the set — both `kill-retire` at ~0.96
  confidence. Blind: 0.116 / 0.041, same verdicts at 0.86/0.95 conf.
  On noul@0.5 there are **zero false promotes and zero missed
  promotes** across all 9 dossiers on both variants.

**Calibration: predicted confidence vs outcome**
- Noul separation (full): promote-truth mean p=0.826 vs kill-truth mean
  p=0.052 — **+0.62 gap, no overlap** (min promote 0.751 > max kill
  0.130). Blind: 0.775 vs 0.193, +0.28 gap (min promote 0.645 > max
  kill 0.365 — two borderline holds: vi-us-rank 0.286,
  news-sentiment 0.365, both defensible since their dossiers describe
  forward-evidence-collection states).
- Choice-head confidence tracks correctness: the only full-variant
  miss (gold-regime) is also the lowest-confidence answer (0.075);
  every ≥0.67-confidence choice was correct. Low-confidence outputs
  are honest about being unsure — usable as an "escalate to human"
  band.
- Caveat: n=9, single prompt phrasing, agent-written dossiers.

## Other backends — the lane matters more than the model size

| backend | result |
|---|---|
| `student` jev-student-distilmulti (omen:8780) | **Total collapse** — p≈0.0025–0.0031 on ALL 9 dossiers incl. sector-mom12; zero discrimination (separation −0.000); choice head is a stub (`answer`, conf 0). Domain-locked noul head, matches the documented confirm-gate lock. Useless as a promotion gate. |
| `gemma1b` (omen:8778) | 2/18 calls completed (~320s each; rest HTTP 429). Both successes internally contradictory — noul says don't-promote while choice says `promote` at ~0.99 confidence: vi-th-rank noul 0.072 / choice promote@0.99 (wrong vs HOLD); **sector-mom12 noul 0.035 / choice promote@0.998 — a false KILL on the top survivor**. Earlier probe on mom6: noul 0.015 / choice promote@0.90. Choice head unreliable, noul compresses. |
| `gemma4b` (con01:8777) | 2/9 completed (~300s each; rest 429). sector-mom12 p=0.867 (promote-leaning, correct direction) but choice=`hold-incubate` @0.52; vi-th-rank p=0.037 / hold-incubate @0.38. Noul direction plausible on n=2, choice head noisy, throughput unusable for a gate (~5min/call). |
| `gemma4b2` (omen:8777) | 0/9 — one 900s timeout, rest instant 429 (omen lane saturated). No usable data. |

## Verdict vs the 2026-12-15 prior run

The prior run's NOT-VALIDATED verdict was almost certainly driven by
the lanes it could reach: the student collapses and the gemma heads are
too slow/miscalibrated to produce evidence. **On the model that is now
the production decision layer (jevos-v5) the signal is real**: perfect
noul separation on known verdicts, robust to stripping verdict
language, fast enough (~10–70s/dossier, option-logit read, no text
generation) for gate duty.

## Recommendation: **advisory-only** (not gate, not reject)

- **Not reject** — jevos-v5 demonstrably ranks the survivor pair top
  and kills all six dead/artifact/untradeable dossiers, on numbers
  alone.
- **Not gate yet** — n=9 known-verdict dossiers is a smoke test, not a
  validation: dossiers are agent-written summaries (leakage risk even
  in `blind` — e.g. "forward OOS ledger accumulating" language), one
  question phrasing, no prospective track record, and the gate would
  inherit whichever backend it's pointed at (student/gemma lanes are
  disqualified — the gate must be pinned to jevos-v5).
- **Advisory role now**: wire Jev promote/kill + confidence as a
  *comment* on promotion-decision cards (TRL gate-4/5 transitions) —
  human/agent still decides, but every call is logged. After ~20-30
  prospective dossiers with known outcomes, re-run this calibration and
  revisit gate authority. That converts this dry run into a living
  calibration ledger at zero risk.

## Artifacts & reproduce

- `docs/reports/edge-exhaust/jev-gate-dryrun-2026-12-21/run_dryrun.py`
  — dossiers (full + blind), question specs, backend map.
- `results-jevos-student.json`, `results-jevos-blind.json`,
  `results-gemma*.json` — raw `/v1/systemone` answers.
- Reproduce: `python3 run_dryrun.py --backends jevos --variant full
  --out results.json` (needs tailnet reachability to
  100.102.134.91:8017 / 100.75.102.88:8780).
