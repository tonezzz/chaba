# Trendline God Family — Phase 2 Score + Verdict (2026-12-19)

Card: `trading-trendline-phase2-t3-sensitivities` (OPS-2723) · Program:
`trading-strategy-evaluation-program` · Dispatch:
`devin-task-20261219-204155-scope-all-pre-registered-in-st` (idc02 worktree)

Freeze record (the contract):
`docs/reports/trading-strategy-eval/trendline-god-family-phase0-2026-12-19.md`
Phase-1 report: `trendline-god-family-phase1-2026-12-19.md`
Scorer: `experiments/trading-strategy-eval/trendline_eval.py`
(+ `pivot_trendline_position` — frozen T3 canonical) driven by
`experiments/trading-strategy-eval/trendline_eval_phase2.py`
Machine roll-up: `trendline-god-family-phase2-2026-12-19.json`
Per-cell scorecards + ledgers: `trendline-phase2/trendline-scorecards.{json,md}`,
`trendline-phase2/ledger_*.csv` (35)

## 0. Phase-2 gate assessment — GATE MET (recorded before scoring)

Per the card spec, T3's phase gate was evaluated before any T3 number
was computed:

1. **Phase-1 T1 verdict = INCUBATE-FORWARD (not falsified).** The
   mechanism verifiably engages — every tradeable cell cut maxDD
   ~40–60% vs benchmark, MAI legs made +8–51% while MAI B&H lost 60%.
   No demonstrated excess on tradeable expressions, but the contract
   survivor bar for *falsification* was not met.
2. **OPS-2708 donchian-overlay produced incubate-forward cells on the
   SAME frozen T1 machinery** — 4 idx-set100-gated sector-mom12
   expressions with real drawdown benefit (maxDD −14…−17pp, Sharpe
   +0.05–0.07) carried as risk-overlay candidates
   (`donchian-overlay-2026-12-19.md`).

Both legs satisfied → **T3 `trend-pivot-trendline` canonical unblocked**
and scored under its phase-0 frozen definition (5-bar fractal pivots,
2-pivot anchor, break entry, pivot-low exit; index legs only; retest
entry NOT scored — declared variant, not canonical).

## 1. Trials accounting

| | |
|---|---|
| `cumulative_scored_variants` before | 1159 |
| scored this run | **+35** (ordinals 1160–1194, per-cell counter_rule) |
| after | **1194** |
| `pending_pre_registrations` | reconciled — T3 canonical +3 and all declared sensitivities +32 consumed; none remain for this family |

DSR per cell vs `trials.cumulative` at its own ordinal; NW *t* lag 5 on
daily active return; split-half sign at 2021-01-01. Scored window
hard-capped **2026-12-18**; holdout **2026-12-19 → 2027-06-30**
untouched (data end = cap).

## 2. Headline results

**T3 pivot-trendline — scored, verdict INCUBATE-FORWARD (weak).**
Canonical cell × 3 index expressions. Tradeable legs are positive but
below buy-and-hold with negative daily-active NW-t — the same signature
class as T1 at lower magnitude:

- idx-set50: +11.45% / Sharpe 0.15 / maxDD −37.0% (bench +23.44% /
  0.20 / −43.6%), NWt −0.47, DSR 0.0025
- idx-set100: +12.72% / 0.16 / −34.2% (bench +18.65% / 0.18 / −45.0%),
  NWt −0.34, DSR 0.0028
- idx-mai: **+101.83% / 0.73 / −18.5%** (bench −60.08% / −0.45 /
  −70.3%), **NWt +3.25**, DSR 0.183 — the strongest MAI signal in the
  family (T1's best was NWt +2.18 / Sharpe 0.58), but MAI has no
  tradable proxy → signal-quality evidence only.

Split-half: set50/set100 flip sign (h1 +16.1/+19.8 → h2 −4.0/−5.9);
MAI positive both halves (+34.0/+50.0). Not falsified — positive net
on all legs, systematic DD reduction — but no demonstrated excess on
any tradeable expression. Same verdict class as T1, weaker.

**Decile-cohort sensitivity (8 basket cells) — verdicts unchanged.**
T1 basket on the top-decile funnel: best cell n120-low20 +24.45% /
Sharpe 0.27 / NWt −0.10 / DSR 0.009 — statistically indistinguishable
from the quintile canonical (+23.01% / 0.31 / −0.16 / 0.012); 3 of 6
cells negative. The narrower cohort does not rescue T1. T2 basket:
L20 still falsified (−30.48%); **L60 prints +42.03% / Sharpe 0.39 /
NWt +0.17 / DSR 0.023** — the only non-falsified T2 cell anywhere, but
a single post-hoc sensitivity cell with NWt≈0 and DSR 0.02, far below
every bar. Recorded honestly; does not change REJECT.

**Pre-2016 index sensitivity (24 cells) — mechanism confirmed, edge
still absent on tradeable indexes.** Over full history (set50 from
2001, set100 from 2005, mai from 2002 → 2026-12-18):

- T1 idx-set50/idx-set100: ALL 12 cells NWt negative (−1.89…−0.29),
  DSR ≤0.15 — the longer window *confirms* no timing excess vs B&H.
- T1 idx-mai: all 6 cells strongly positive (Sharpe 0.90–1.07, NWt
  +0.92…+1.70); **two cells clear DSR ≥0.95** — n55-atr-trail-3
  0.9522 and n120-atr-trail-3 0.9689 (`clears_5pct: true`). MAI is
  untradable (no proxy — documented caveat), so this is signal-quality
  evidence that the Donchian mechanism engages across 24 years, NOT a
  promotion.
- T2 idx legs: set50/set100 remain falsified (NWt −2.11…−0.59; set100
  L60 −33.7%); idx-mai L20 +355.8%/DSR 0.457, L60 +162.4%/0.164 —
  positive but untradable and below the DSR bar.

**DSR.** Only the two untradable idx-mai pre-2016 cells clear 0.95.
Max on any tradeable expression: 0.1517 (idx-set50 n55-low10
pre-2016). Nothing tradeable is near the promotion bar.

## 3. Full cell table (all 35 scored variants — no cherry-picking)

| cell | sensitivity | window | ret% | CAGR% | Sharpe | maxDD% | benchRet% | benchSR | benchDD% | excesspp | NWt | h1/h2 | DSR@N | expo% |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `trend-pivot-trendline/idx-set50/canonical` | canonical | 2016-01-04→2026-12-18 | 11.45 | 0.99 | 0.15 | -36.95 | 23.44 | 0.2 | -43.62 | -11.99 | -0.47 | 16.07/-3.98 | 0.0025@1160 | 47.92 |
| `trend-pivot-trendline/idx-set100/canonical` | canonical | 2016-01-04→2026-12-18 | 12.72 | 1.1 | 0.16 | -34.22 | 18.65 | 0.18 | -45.02 | -5.93 | -0.34 | 19.81/-5.92 | 0.0028@1161 | 45.87 |
| `trend-pivot-trendline/idx-mai/canonical` | canonical | 2016-01-04→2026-12-18 | 101.83 | 6.62 | 0.73 | -18.46 | -60.08 | -0.45 | -70.34 | 161.92 | 3.25 | 34.01/50.02 | 0.1827@1162 | 39.35 |
| `trend-donchian/basket-ew/n55-donchian-low-10@decile-cohort` | decile-cohort | 2016-01-04→2026-12-18 | -22.9 | -2.35 | -0.26 | -40.32 | 18.65 | 0.18 | -45.02 | -41.55 | -1.05 | -20.65/-2.83 | 0.0@1163 | 27.72 |
| `trend-donchian/basket-ew/n55-donchian-low-20@decile-cohort` | decile-cohort | 2016-01-04→2026-12-18 | 8.72 | 0.77 | 0.13 | -32.52 | 18.65 | 0.18 | -45.02 | -9.93 | -0.33 | -16.52/27.52 | 0.0021@1164 | 37.9 |
| `trend-donchian/basket-ew/n55-atr-trail-3@decile-cohort` | decile-cohort | 2016-01-04→2026-12-18 | -17.46 | -1.74 | -0.2 | -37.53 | 18.65 | 0.18 | -45.02 | -36.12 | -0.91 | -16.98/-0.58 | 0.0@1165 | 23.4 |
| `trend-donchian/basket-ew/n120-donchian-low-10@decile-cohort` | decile-cohort | 2016-01-04→2026-12-18 | -1.44 | -0.13 | 0.02 | -28.07 | 18.65 | 0.18 | -45.02 | -20.09 | -0.57 | -4.46/3.16 | 0.0006@1166 | 23.1 |
| `trend-donchian/basket-ew/n120-donchian-low-20@decile-cohort` | decile-cohort | 2016-01-04→2026-12-18 | 24.45 | 2.02 | 0.27 | -22.92 | 18.65 | 0.18 | -45.02 | 5.8 | -0.1 | -11.66/37.94 | 0.0089@1167 | 30.95 |
| `trend-donchian/basket-ew/n120-atr-trail-3@decile-cohort` | decile-cohort | 2016-01-04→2026-12-18 | 0.59 | 0.05 | 0.04 | -25.48 | 18.65 | 0.18 | -45.02 | -18.06 | -0.53 | -6.78/7.91 | 0.0008@1168 | 19.38 |
| `trend-regression-channel/basket-ew/L20@decile-cohort` | decile-cohort | 2016-01-04→2026-12-18 | -30.48 | -3.26 | -0.34 | -49.24 | 18.65 | 0.18 | -45.02 | -49.13 | -1.24 | -25.48/-8.53 | 0.0@1169 | 32.08 |
| `trend-regression-channel/basket-ew/L60@decile-cohort` | decile-cohort | 2016-01-04→2026-12-18 | 42.03 | 3.26 | 0.39 | -19.49 | 18.65 | 0.18 | -45.02 | 23.38 | 0.17 | 13.06/23.0 | 0.0233@1170 | 35.05 |
| `trend-donchian/idx-set50/n55-donchian-low-10@pre2016-index-window` | pre2016 | 2001-09-14→2026-12-18 | 149.47 | 3.69 | 0.47 | -23.88 | 413.22 | 0.44 | -61.68 | -263.75 | -1.24 | 162.28/-4.88 | 0.1517@1171 | 25.73 |
| `trend-donchian/idx-set50/n55-donchian-low-20@pre2016-index-window` | pre2016 | 2001-09-14→2026-12-18 | 174.61 | 4.08 | 0.44 | -29.53 | 413.22 | 0.44 | -61.68 | -238.61 | -1.13 | 157.34/5.1 | 0.1272@1172 | 36.16 |
| `trend-donchian/idx-set50/n55-atr-trail-3@pre2016-index-window` | pre2016 | 2001-09-14→2026-12-18 | 107.57 | 2.93 | 0.35 | -30.41 | 413.22 | 0.44 | -61.68 | -305.65 | -1.44 | 113.48/-2.77 | 0.0608@1173 | 32.26 |
| `trend-donchian/idx-set50/n120-donchian-low-10@pre2016-index-window` | pre2016 | 2001-09-14→2026-12-18 | 77.83 | 2.31 | 0.35 | -22.39 | 413.22 | 0.44 | -61.68 | -335.38 | -1.59 | 90.86/-6.83 | 0.0539@1174 | 18.34 |
| `trend-donchian/idx-set50/n120-donchian-low-20@pre2016-index-window` | pre2016 | 2001-09-14→2026-12-18 | 72.9 | 2.19 | 0.29 | -29.5 | 413.22 | 0.44 | -61.68 | -340.32 | -1.62 | 60.03/6.42 | 0.031@1175 | 26.97 |
| `trend-donchian/idx-set50/n120-atr-trail-3@pre2016-index-window` | pre2016 | 2001-09-14→2026-12-18 | 33.64 | 1.15 | 0.18 | -30.47 | 413.22 | 0.44 | -61.68 | -379.58 | -1.89 | 42.34/-6.11 | 0.009@1176 | 23.27 |
| `trend-regression-channel/idx-set50/L20@pre2016-index-window` | pre2016 | 2001-09-14→2026-12-18 | 65.48 | 2.01 | 0.25 | -50.95 | 413.22 | 0.44 | -61.68 | -347.74 | -1.71 | 117.4/-23.89 | 0.0173@1177 | 32.37 |
| `trend-regression-channel/idx-set50/L60@pre2016-index-window` | pre2016 | 2001-09-14→2026-12-18 | 9.81 | 0.37 | 0.09 | -50.72 | 413.22 | 0.44 | -61.68 | -403.41 | -2.11 | 30.71/-17.25 | 0.0023@1178 | 28.57 |
| `trend-donchian/idx-set100/n55-donchian-low-10@pre2016-index-window` | pre2016 | 2005-10-12→2026-12-18 | 69.3 | 2.52 | 0.36 | -23.61 | 94.5 | 0.26 | -61.78 | -25.2 | -0.59 | 82.78/-7.38 | 0.048@1179 | 24.81 |
| `trend-donchian/idx-set100/n55-donchian-low-20@pre2016-index-window` | pre2016 | 2005-10-12→2026-12-18 | 93.8 | 3.17 | 0.37 | -20.59 | 94.5 | 0.26 | -61.78 | -0.7 | -0.39 | 62.99/17.1 | 0.0586@1180 | 35.61 |
| `trend-donchian/idx-set100/n55-atr-trail-3@pre2016-index-window` | pre2016 | 2005-10-12→2026-12-18 | 50.42 | 1.95 | 0.26 | -28.8 | 94.5 | 0.26 | -61.78 | -44.09 | -0.71 | 56.22/-3.72 | 0.0208@1181 | 31.74 |
| `trend-donchian/idx-set100/n120-donchian-low-10@pre2016-index-window` | pre2016 | 2005-10-12→2026-12-18 | 22.29 | 0.95 | 0.17 | -25.77 | 94.5 | 0.26 | -61.78 | -72.21 | -0.97 | 35.9/-10.02 | 0.0063@1182 | 18.17 |
| `trend-donchian/idx-set100/n120-donchian-low-20@pre2016-index-window` | pre2016 | 2005-10-12→2026-12-18 | 37.33 | 1.51 | 0.21 | -21.36 | 94.5 | 0.26 | -61.78 | -57.17 | -0.81 | 19.35/13.32 | 0.0119@1183 | 27.31 |
| `trend-donchian/idx-set100/n120-atr-trail-3@pre2016-index-window` | pre2016 | 2005-10-12→2026-12-18 | 4.71 | 0.22 | 0.07 | -30.18 | 94.5 | 0.26 | -61.78 | -89.79 | -1.13 | 13.47/-7.72 | 0.0016@1184 | 23.75 |
| `trend-regression-channel/idx-set100/L20@pre2016-index-window` | pre2016 | 2005-10-12→2026-12-18 | 14.37 | 0.64 | 0.12 | -49.8 | 94.5 | 0.26 | -61.78 | -80.13 | -1.04 | 41.37/-19.1 | 0.003@1185 | 30.79 |
| `trend-regression-channel/idx-set100/L60@pre2016-index-window` | pre2016 | 2005-10-12→2026-12-18 | -33.7 | -1.92 | -0.19 | -41.01 | 94.5 | 0.26 | -61.78 | -128.2 | -1.67 | -22.22/-16.06 | 0.0@1186 | 26.67 |
| `trend-donchian/idx-mai/n55-donchian-low-10@pre2016-index-window` | pre2016 | 2002-09-03→2026-12-18 | 794.35 | 9.44 | 0.95 | -24.26 | 107.11 | 0.26 | -74.48 | 687.24 | 1.25 | 707.76/10.28 | 0.9005@1187 | 25.91 |
| `trend-donchian/idx-mai/n55-donchian-low-20@pre2016-index-window` | pre2016 | 2002-09-03→2026-12-18 | 891.85 | 9.91 | 0.9 | -31.95 | 107.11 | 0.26 | -74.48 | 784.74 | 1.46 | 735.11/18.3 | 0.8516@1188 | 33.15 |
| `trend-donchian/idx-mai/n55-atr-trail-3@pre2016-index-window` | pre2016 | 2002-09-03→2026-12-18 | 1165.47 | 11.01 | 1.03 | -27.53 | 107.11 | 0.26 | -74.48 | 1058.37 | 1.7 | 981.67/16.53 | 0.9522@1189 | 32.35 |
| `trend-donchian/idx-mai/n120-donchian-low-10@pre2016-index-window` | pre2016 | 2002-09-03→2026-12-18 | 598.36 | 8.33 | 0.94 | -16.49 | 107.11 | 0.26 | -74.48 | 491.26 | 0.92 | 447.04/27.16 | 0.8906@1190 | 18.28 |
| `trend-donchian/idx-mai/n120-donchian-low-20@pre2016-index-window` | pre2016 | 2002-09-03→2026-12-18 | 829.56 | 9.61 | 0.97 | -18.47 | 107.11 | 0.26 | -74.48 | 722.45 | 1.28 | 574.12/37.35 | 0.9157@1191 | 23.03 |
| `trend-donchian/idx-mai/n120-atr-trail-3@pre2016-index-window` | pre2016 | 2002-09-03→2026-12-18 | 973.1 | 10.26 | 1.07 | -13.98 | 107.11 | 0.26 | -74.48 | 866.0 | 1.42 | 676.74/37.61 | 0.9689@1192 | 22.31 |
| `trend-regression-channel/idx-mai/L20@pre2016-index-window` | pre2016 | 2002-09-03→2026-12-18 | 355.81 | 6.44 | 0.66 | -38.92 | 107.11 | 0.26 | -74.48 | 248.7 | 0.52 | 487.52/-22.42 | 0.4571@1193 | 28.83 |
| `trend-regression-channel/idx-mai/L60@pre2016-index-window` | pre2016 | 2002-09-03→2026-12-18 | 162.4 | 4.05 | 0.48 | -33.03 | 107.11 | 0.26 | -74.48 | 55.3 | -0.11 | 147.35/5.67 | 0.1637@1194 | 22.86 |

## 4. Verdicts (wave-2 seven-point contract)

| candidate | rules-frozen | cost | PIT | oracle | OOS-sep | mult-test | paper-plan | verdict |
|---|---|---|---|---|---|---|---|---|
| trend-pivot-trendline (T3) | ✅ phase-0 frozen | ✅ | ✅ | N/A (index legs) | ✅ cap+holdout+split | ✅ +3 counted | n/a | **incubate-forward (weak)** |
| trend-donchian (T1) | ✅ | ✅ | ✅ | ✅ phase-1 | ✅ | ✅ +24 sens counted | n/a | **incubate-forward (weak, unchanged)** |
| trend-donchian-index (T4) | ✅ shared | ✅ | ✅ | N/A | ✅ | ✅ +0 dedup / +24 sens shared | n/a | **incubate-forward (inherits T1)** |
| trend-regression-channel (T2) | ✅ | ✅ | ✅ | ✅ phase-1 | ✅ | ✅ +8 sens counted | n/a (reject) | **reject (unchanged)** |

### trend-pivot-trendline — incubate-forward (weak)

Keep `status=candidate`. Same reasoning class as T1: not falsified
(positive net on all 3 legs, DD −7…−11pp better than bench on tradeable
legs, strongest MAI engagement in the family) but zero demonstrated
excess on tradeable expressions (NWt −0.47/−0.34, Sharpe 0.15–0.16,
DSR ≤0.003). The declared forward holdout 2026-12-19 → 2027-06-30
accrues by retrospective re-score. The retest entry remains a declared
variant — scoring it would be +3 more variants and requires it to be
treated as a new registration before any run (not done here: card scope
was canonical only).

Honesty note: T3 is the family's highest-overfit-risk member (anchor
choice, confirmation lag are researcher degrees of freedom). Its
canonical result being *weaker* than T1 on tradeable legs is itself
informative — the simplest robust trend definition (Donchian channel)
beat the pivot-structure variant where it matters.

### trend-donchian — incubate-forward (weak, unchanged)

Sensitivities resolved, verdict unchanged:

- **Decile cohort** does not improve the basket expression — best cell
  statistically identical to quintile canonical; cohort narrowing is
  not the binding constraint.
- **Pre-2016 window** confirms the mechanism over 20–25 years: all 6
  idx-mai cells strongly positive (two clearing DSR 0.95 — untradable)
  while every set50/set100 cell keeps negative daily-active NWt. The
  edge lives in crash-regime avoidance on MAI-like series; it does not
  transfer to a daily timing edge on the tradable indexes.

### trend-donchian-index — incubate-forward (inherits T1)

Unchanged; the pre-2016 sensitivity is the shared index evidence.

### trend-regression-channel — reject (unchanged)

Sensitivities run for completeness (Tony's "all candidates"): the only
non-falsified print is `basket-ew/L60@decile-cohort` +42.03% / NWt
+0.17 / DSR 0.023 — one cell of eight, post-hoc, noise-level
statistics. Canonical falsification (negative net on every tradeable
expression) stands. Do not re-test without a new edge hypothesis.

## 5. Caveats / honesty notes

- Index legs are price-return (no TR index exists) — understates index
  trend returns slightly; conservative direction, carried from freeze.
- MAI legs are signal-quality only — no tradable proxy. The two
  DSR≥0.95 idx-mai pre-2016 cells are the strongest statistical
  evidence the family has produced, and they cannot be traded. If a
  MAI-executable proxy ever emerges (Mai-Executable-Proxy page says
  none adequate as of 2026-12-15), these cells are the reason to
  revisit.
- T3 break-entry interpretation: registry `exact_rules` states the
  entry condition literally as `close_t > trendline_value_t` while
  flat — implemented verbatim (no additional cross-over requirement).
  Recorded here so a future re-freeze can tighten it deliberately.
- Pre-2016 cells use each index's full history (set50 2001, set100
  2005, mai 2002); split-half still cuts at 2021-01-01. Benchmarks are
  the same price-return indexes over the longer window — the huge
  bench totals (+413% set50) reflect 2001→2026, not a scoring error.
- Decile sensitivity affects basket legs only by construction (the
  funnel is basket-only); index legs were not re-scored under decile —
  they would be identical re-scores, not new variants.
- Oracle replay not re-run: phase-1 oracle covered basket cells; no
  new basket *canonical* cells exist (decile cells are sensitivities —
  oracle machinery is registered for canonical basket expressions).
  T3 is index-only per freeze.
- All 35 cells reported, not just the best. Scored window ends
  2026-12-18 = last trading day before the declared holdout; nothing
  post-2026-12-18 was touched.

## 6. Artifacts / how to verify

- `trendline-phase2/trendline-scorecards.json` — 35 scorecard-schema
  scorecards (schema `trading-strategy-scorecard/v1`, wave 2, phase 2,
  verification=verified)
- `trendline-phase2/trendline-scorecards.md` — human summary
- `trendline-phase2/ledger_*.csv` — 35 daily equity ledgers
- `trendline-god-family-phase2-2026-12-19.json` — machine roll-up
- `experiments/trading-strategy-eval/trendline_eval.py` —
  `pivot_trendline_position` (frozen T3 canonical)
- `experiments/trading-strategy-eval/trendline_eval_phase2.py` —
  phase-2 driver; rerun:
  `.venv/bin/python experiments/trading-strategy-eval/trendline_eval_phase2.py --data $DATA_DIR/gold-thb-usd-causality/data --out docs/reports/trading-strategy-eval`
- `strategy-registry.json` — `multiple_testing.trials` 1159→1194,
  `pending_pre_registrations` reconciled, T3 status/verdict notes
- Wiki: per-God family pages under `Reports:Trading-Gods/` regenerated
  by `god_wiki_pages.py`
