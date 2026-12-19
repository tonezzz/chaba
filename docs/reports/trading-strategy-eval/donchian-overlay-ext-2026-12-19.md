# Donchian Flat-Gate Overlay — Book Extensions Score + Verdict (2026-12-19)

Card: `trading-donchian-overlay-book-extensions` · Program:
`trading-strategy-evaluation-program` · Dispatch:
`dispatch-wt-20261219-204348-variants-register-in-strategy-`

Freeze record: `strategy-registry.json` entry `donchian-overlay-ext`
registered 2026-12-19 BEFORE first score (register-before-score rule).
Scorer: `experiments/trading-strategy-eval/donchian_overlay_ext_eval.py`
(reuses frozen `trendline_eval.donchian_position`, the real
`set_sector_ls_v2.simulate` engine, `vi-th-pit-book.simulate`
accounting, and `paper_trade.run(ext_flat=…)`).
Machine roll-up: `donchian-overlay-ext-2026-12-19.json`
Per-cell gated-vs-base ledgers: `donchian-overlay-ext-2026-12-19/ledger_*.csv` (10)

**Hypothesis under test:** the idx-set100 Donchian flat-gate that was
the only winning overlay on the long-only sector-mom12 books
(donchian-overlay, OPS-2708) transfers to the remaining incubate
books — the dollar-neutral `sector-mom12-ls` expression, the VI-TH
quality-value quarterly book, and the gold `xau_thb` strategy — in
both directions where the book has its own signals.

**Answer: it does not transfer. All 10 cells reject.** The gate's edge
was specific to the long-only equity expression it was found on.

## 1. Trials accounting

| | |
|---|---|
| `cumulative_scored_variants` before | 1159 |
| scored this run | **+10** (ordinals 1160–1169, per-cell counter_rule) |
| after | **1169** |
| cells | X1 ×2 + X2 ×2 + X3 ×6 — all declared in the frozen registry entry |

DSR per cell vs `trials.cumulative` at its own ordinal; NW-t lag 5 on
overlay-minus-base return diff; split-half sign at 2021-01-01 where
the window spans it (X2 starts 2022 — N/A); scored window hard-capped
**2026-12-18** (holdout 2026-12-19 → 2027-06-30 untouched).

## 2. Headline results

**X1 — sector-mom12-ls (dollar-neutral, monthly, real engine).** The
Donchian veto ANDed with the incumbent regime6m gate keeps 66–72% of
the +205.3% base return and cuts invested months from ~137 to 67–75.
Drawdown response is weak and asymmetric: n120 improves maxDD only
+5.7pp (−28.3% → −22.6%) while n55 *worsens* it (−32.0%). Split-half
is the interesting part — the base LS book itself bleeds post-2021
(h1 +282.5% / h2 **−20.2%**), and the n120 gate roughly halves that
bleed (h2 −4.9%). The gate is doing real regime work on this book, but
the frozen bar (keep ≥90% of return AND cut maxDD ≥10pp) is not met —
the h1 give-up (−134pp) costs more than the h2 protection is worth at
this expression's scale. Reject both cells; noted as the closest miss.

**X2 — vi-quality-value pit:v1abs (quarterly).** Degenerate on two
axes. First, the gate states are *identical* for n120 and n55 at all 18
quarterly decision dates (verified directly — the index was in
unambiguous regimes at every quarter-end), so the two cells are one
gate expression scored twice; both counted per counter_rule. Second,
the book itself is weak (control −1.3% to −1.7% over 4.3y vs −10.6%
bench) and flat-skip makes it worse: 13/18 quarters flat, gated −16.0%
vs base −1.3%, Sharpe 0.08 → −0.40. The flat/re-entry churn (~0.4% per
side at COST_RT) plus missing the book's best quarters overwhelms any
regime protection (maxDD does improve +14.9pp, −47.2% → −32.3%, but on
a book with no return to protect). Reject; quarterly frequency means
this is regime-conditioning evidence, not timing alpha — and even as
conditioning it fails.

**X3 — gold, both directions.** The strongest falsification of the
set. Gate-long-only on `xau_thb_bg`: +47%/+66% vs buy-and-hold +213.7%
— the Donchian book is in-market only 30–37% of days and misses the
2024–26 melt-up; Sharpe 0.37/0.45 vs 0.70. Gate-as-overlay via
`ext_flat`: catastrophic. The idx-set100 gate forces the book flat
exactly when its counter-trend entries would have paid — base book
+28.9k THB realized (ungated) becomes **−1.0k THB** under n120 and
+7.9k under n55 (which also *increases* round-trips 16→22 via
force-exit/re-enter churn); on the sm2-t15-mh730 variant +40.3k →
+2.8k/+16.0k. NW-t on the return diff is −2.2 to −2.9 — significantly
*worse*, not just insignificantly different. This is the regime-map
finding (edge concentrates counter-trend at extremes) confirmed from
the overlay side: a trend gate on a counter-trend book is anti-signal.
Reject all six cells.

**Verdicts: 0 candidate, 0 incubate-forward, 10 reject.** No gate
survives on any book → per the card spec no combined-book
next-experiment is noted (the ord100+dual-mom precedent required a
surviving leg; there is none here).

## 3. Full cell table (all 10 scored variants — no cherry-picking)

| cell | window | freq | base ret% | gated ret% | keep% | base maxDD% | gated maxDD% | ΔDD pp | base SR | gated SR | tim% base→gated | NWt diff | bench ret% | DSR@N | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `x1-ls/idx-set100-n120-low20` | 2007-01→2026-12 | M | 205.26 | 136.01 | 66 | -28.32 | -22.63 | +5.69 | 0.528 | 0.516 | 57.3→28.0 | -0.89 | 120.36 | 0.127@1160 | reject |
| `x1-ls/idx-set100-n55-low20` | 2007-01→2026-12 | M | 205.26 | 148.48 | 72 | -28.32 | -32.02 | -3.70 | 0.528 | 0.518 | 57.3→31.4 | -0.88 | 120.36 | 0.137@1161 | reject |
| `x2-vi/idx-set100-n120-flat-skip` | 2022-06→2026-12 | D | -1.28 | -15.97 | n/a | -47.24 | -32.31 | +14.93 | 0.077 | -0.395 | 100→27.8q | -0.65 | — | 0.000@1162 | reject |
| `x2-vi/idx-set100-n55-flat-skip` | 2022-06→2026-12 | D | -1.28 | -15.97 | n/a | -47.24 | -32.31 | +14.93 | 0.077 | -0.395 | 100→27.8q | -0.65 | — | 0.000@1163 | reject |
| `x3-longonly/xau-thb-bg-n120-low20` | 2015-06→2026-12 | D | 213.67 | 47.17 | 22 | -28.39 | -20.26 | +8.13 | 0.700 | 0.367 | 100→30.5 | -2.31 | 213.67 | 0.023@1164 | reject |
| `x3-longonly/xau-thb-bg-n55-low20` | 2015-06→2026-12 | D | 213.67 | 65.90 | 31 | -28.39 | -22.17 | +6.22 | 0.700 | 0.446 | 100→37.2 | -2.09 | 213.67 | 0.042@1165 | reject |
| `x3-overlay/base/idx-set100-n120-low20` | 2015-06→2026-12 | D | 161.06 | 1.24 | 1 | -32.41 | -19.81 | +12.60 | 0.683 | 0.049 | 89.7→17.4 | -2.87 | 213.67 | 0.001@1166 | reject |
| `x3-overlay/sm2-t15-mh730/idx-set100-n120-low20` | 2015-06→2026-12 | D | 200.25 | 7.87 | 4 | -25.00 | -20.00 | +5.00 | 0.695 | 0.126 | 94.9→19.6 | -2.76 | 213.67 | 0.002@1167 | reject |
| `x3-overlay/base/idx-set100-n55-low20` | 2015-06→2026-12 | D | 161.06 | 21.39 | 13 | -32.41 | -19.81 | +12.60 | 0.683 | 0.260 | 89.7→23.4 | -2.45 | 213.67 | 0.009@1168 | reject |
| `x3-overlay/sm2-t15-mh730/idx-set100-n55-low20` | 2015-06→2026-12 | D | 200.25 | 38.58 | 19 | -25.00 | -20.00 | +5.00 | 0.695 | 0.387 | 94.9→25.9 | -2.19 | 213.67 | 0.027@1169 | reject |

`ret%`/`maxDD%`/`SR` are on each book's native periodic return series
(monthly X1, daily X2/X3). X2/X3-overlay returns are the daily
return-proxy series documented in §5. Gold THB truth (summarize +
add_wealth): base ungated **+28,923 THB** realized (16 RT, 73% win) →
gated n120 **−1,011 THB** / n55 **+7,934 THB** (22 RT — churn); sm2
ungated **+40,286 THB** (8 RT) → gated **+2,797 / +16,012 THB**.

Base reproduction sanity (scorer-emitted): X1 LS **exact** —
+205.26%/Sharpe_mo 0.53/maxDD −28.32%/239 months = canonical
`v2_realborrow` (set-sector-ls-v2-2026-12-18). X2 VI control nav-end
−1.68% vs artifact −0.20% (window extended to the 12-18 cap and the
return series is cumprod-normalized vs the artifact's nav-end
convention; the gated-vs-base comparison runs on the identical window
and convention, which is the scored quantity). X3 buy-hold +213.67%
/ Sharpe 0.70 sanity.

## 4. Verdicts per variant

- **reject ×10** — no cell satisfies the frozen hypothesis bar
  (keep ≥90% of base return AND cut maxDD ≥10pp). X1-n120 is the
  closest (66% keep, +5.7pp DD, and it halves the base book's
  post-2021 bleed) but fails both prongs. X3 cells fail catastrophically
  with significantly *negative* NW-t — the overlay destroys return,
  it does not trade it for safety.

Honesty note on NW-t: unlike the parent overlay (where negative diffs
were the expected return-for-DD trade), here the diffs are negative
*and* the DD improvement is insufficient or absent — there is no
defensible reading where these gates help their books.

## 5. Caveats / methodology notes

- **X1** re-simulates through the real `set_sector_ls_v2.simulate`
  engine (extra_gate veto ANDed with regime_gate) — unwind/re-entry
  turnover, borrow accrual, cover-on-demotion and CA-exclusion all
  priced natively; no ledger patching.
- **X2** declared gate = idx-set100 (registry `universe` note:
  book-NAV rejected — 18 quarterly obs cannot warm an n120 Donchian;
  index gate keeps the expression identical across all three books).
  Selections reused verbatim from the scored artifact
  `pit:v1abs` (no re-scoring); daily re-mark replicates
  `vi-th-pit-book.simulate` accounting exactly (EW drift, delist
  freeze, flat COST_RT=0.004 one-side-turnover). `time_in_market` is
  quarter-share invested (flat-skip is all-or-nothing per rebalance).
  n120/n55 gate-state identity at all 18 entries is a verified
  coincidence of quarterly sampling, reported as a degeneracy — the
  two trials are still counted.
- **X3** gate-long-only trades `xau_thb_bg` (the book's own THB
  instrument — declared over GC=F since P&L is THB-denominated);
  transition cost 0.0006/unit |Δw| = the measured 0.12% YLG RT split
  half-per-side. Gate-as-overlay uses `paper_trade.run(ext_flat=…)`
  verbatim — blocks buys, forces LONG→USD_LEG→convert. Gold books
  carry no equity curve, so stats run on the daily return proxy
  `d_wealth / lagged xau_thb_bg` (THB pnl per unit gold exposure) —
  consistent across gated/ungated; THB wealth ends reported alongside.
- Scored windows: X1 2007-01→2026-12 (239 months), X2 2022-06→2026-12
  (1084 days), X3 2015-06-01→2026-12-18 (3014 days). Index legs are
  price-return series (carried caveat).
- Observation for the program (not this card's scope): the base
  sector-mom12-ls book's edge is entirely pre-2021 (h2 −20.2%) —
  worth a look on its own card if not already tracked.

## 6. Artifacts / how to verify

- `donchian-overlay-ext-2026-12-19.json` — machine roll-up (cells,
  deltas, NW-t, split, DSR, verdicts, trials, sanity reproductions,
  per-cell extras incl. THB wealth and LS monthly ledgers).
- `donchian-overlay-ext-2026-12-19/ledger_*.csv` — per-cell
  gated-vs-base equity curves (10 files).
- `experiments/trading-strategy-eval/donchian_overlay_ext_eval.py` —
  scorer; `experiments/gold-thb-usd-causality/research/
  set_sector_ls_v2.py` gained the `extra_gate` cfg hook (v2 behavior
  unchanged when unset). Rerun:
  `/tmp/eval-venv/bin/python experiments/trading-strategy-eval/donchian_overlay_ext_eval.py --data $DATA_DIR/gold-thb-usd-causality/data --out docs/reports/trading-strategy-eval`
  (needs pandas/numpy; data = shared read-only tier).
- `strategy-registry.json` — `donchian-overlay-ext` entry (frozen
  rules + scored verdicts, status `reject`),
  `trials.cumulative_scored_variants` 1159→1169.
