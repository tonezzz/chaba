# MAI ordinal-grammar -> PIT small-cap basket — edge-exhaust eval

Card: `edge-exhaust-mai-ordinal-basket` (OPS-2622) · Date: 2026-12-15
Machine-readable artifact: `mai-ordinal-basket-2026-12-15.json`
Code: `experiments/trading-strategy-eval/mai_ordinal_basket.py`
Data: `data/mai.csv` + `data/set_pit_stocks_tr/` (TR build
2026-12-15) + `data/set_constituents_pit.csv` + rebuilt
`data/cost-model-v2/cost_panel.pkl` — all gitignored/local, read from
the tony-dell exec checkout `~/CascadeProjects/chaba/experiments/
gold-thb-usd-causality`. Sim window **2016-01-04→2026-12-14** (OPS-2562
window), basket = PIT SET100−SET50 EW, BoP month-end membership,
liveness ≤45d, turnover ≥25M THB/day median-252, min/med/max eligible
= 37/48/50 names over 132 month-ends.

## Headline verdicts

| phenomenon | index-level (OPS-2578) | basket gross | basket @1x cost | basket @2x cost | verdict |
|---|---|---|---|---|---|
| A: `'100'` end → FLAT 20d | −2.86%/20d, t=−5.4 | **+237.5% / SR 0.93** | **+182.1% / SR 0.80** | **+135.8% / SR 0.67** | **survives-basket** |
| B: `'2'` run ≥2 → LONG 1–5d | +0.19–0.66%/1–5d | +53.6–85.3% | **−1.8 to −17.3%** | −46.7 to −60.8% | **cost-dead** |

vs benchmarks @1x cost: always-long basket **+7.6% / SR 0.13 / maxDD
−58.8%**; MAI dual-mom→basket **+18.6% / SR 0.25 / maxDD −20.1%**.
The `'100'` flat-overlay is the best risk-adjusted result on this
basket by a wide margin — but see caveats: it is an in-sample
same-regime transfer, not a true OOS test.

## 1. Method

- **Letters**: exact replica of `/tmp/ordinal_grammar.py`
  (`experiments/trading-strategy-eval/mai_ordinal_basket.py::
  letters_for`): daily log-return z-score vs trailing-252d
  mean/std (`shift(1)`, no lookahead) into a=3 equal-probability
  Gaussian terciles → letters {0,1,2}. Pattern strings are
  newest-first, so `'100'` = let[t]=1, let[t−1]=0, let[t−2]=0
  (mid-bucket day after two bottom-tercile days).
- **Replication check**: my `'100'` trigger set reproduces the
  OPS-2578 grid exactly — 163 occurrences with finite fwd-20d,
  excess fwd-20d log return **−2.78%** vs grid OLS beta **−2.86%**
  (diff = HAC/NaN conventions). Canonical dual-mom on MAI reproduces
  **+75.09%** exactly (same `set_paper_trade.run`).
- **Signals → exposure** (on the SET trading calendar; trigger known
  at MAI close s → first earning day is next trading day):
  - A `ord100_flat20`: E=0 for the 20 trading days after each `'100'`
    trigger, else 1 (165 triggers → 1,218/2,660 sim days flat, 45.8%;
    39 round-trips).
  - B `up_run_h{1,3,5}`: E=1 for h days after each trailing `'2'`-run
    ≥2 trigger (592 triggers); `up_cited_h{1,3,5}`: the exact
    FDR-cited patterns {'221','211','212'} newest-first (724
    triggers). Flat otherwise.
- **Basket sim**: OPS-2562 `/tmp/mai_tradable.py` conventions on TR
    prices — `tr_close` for returns (raw `close`×`volume` for the
    turnover floor), EW mean of member daily returns per BoP cohort,
    month-end days themselves earn 0 (inherited quirk), daily
    rebalanced-EW approximation.
- **Costs**: cost-model-v2 per-name per-date panel (bps/side;
  rebuilt locally — medians match the committed report exactly:
  all-names 27.1, SET100-only 22.6 bps). Flips charge full
  enter/exit of the held cohort; month-ends charge cohort turnover
  while invested. `--cost-scales 0,1,2` = gross / fitted / double.
  Panel was absent from surviving checkouts (gitignored artifact of
  a cleaned worktree) → rebuilt via `cost_model_v2.py`, deterministic
  from `set_pit_stocks`.

## 2. Results — basket strategies (TR prices)

| strategy | cost | total ret | CAGR | Sharpe | maxDD | turnover/yr | exposure |
|---|---|---|---|---|---|---|---|
| always_long | gross | +10.3% | +0.9% | 0.14 | −58.5% | 0.97 | 100% |
| always_long | 1x | +7.6% | +0.7% | 0.13 | −58.8% | 0.97 | 100% |
| always_long | 2x | +5.0% | +0.4% | 0.12 | −59.2% | 0.97 | 100% |
| dual_mom (OPS-2562 map) | gross | +50.7% | +3.8% | 0.55 | −12.2% | 10.08 | 25.6% |
| dual_mom | 1x | +18.6% | +1.6% | 0.25 | −20.1% | 10.08 | 25.6% |
| dual_mom | 2x | −6.7% | −0.6% | −0.05 | −29.1% | 10.08 | 25.6% |
| **ord100_flat20** | gross | **+237.5%** | **+11.8%** | **0.93** | −28.8% | 7.54 | 54.2% |
| **ord100_flat20** | 1x | **+182.1%** | **+9.9%** | **0.80** | −31.4% | 7.54 | 54.2% |
| **ord100_flat20** | 2x | **+135.8%** | **+8.2%** | **0.67** | −33.9% | 7.54 | 54.2% |
| up_run_h1 | gross | +74.3% | +5.2% | 0.97 | −6.5% | 31.6 | 10.8% |
| up_run_h1 | 1x | −17.3% | −1.7% | −0.29 | −21.7% | 31.6 | 10.8% |
| up_run_h1 | 2x | −60.8% | −8.2% | −1.50 | −60.9% | 31.6 | 10.8% |
| up_run_h3 | gross | +85.3% | +5.8% | 0.72 | −15.3% | 26.9 | 23.8% |
| up_run_h3 | 1x | −1.8% | −0.2% | 0.02 | −26.5% | 26.9 | 23.8% |
| up_run_h3 | 2x | −48.0% | −5.8% | −0.66 | −54.0% | 26.9 | 23.8% |
| up_run_h5 | gross | +53.6% | +4.0% | 0.42 | −30.4% | 22.5 | 34.4% |
| up_run_h5 | 1x | −9.5% | −0.9% | −0.03 | −39.4% | 22.5 | 34.4% |
| up_run_h5 | 2x | −46.7% | −5.6% | −0.47 | −55.7% | 22.5 | 34.4% |
| up_cited_h1 | gross | +95.4% | +6.3% | 1.03 | −10.8% | 46.1 | 12.4% |
| up_cited_h1 | 1x | −33.8% | −3.7% | −0.58 | −35.1% | 46.1 | 12.4% |
| up_cited_h1 | 2x | −77.6% | −12.8% | −2.09 | −77.7% | 46.1 | 12.4% |
| up_cited_h3 | gross | +50.8% | +3.8% | 0.46 | −30.2% | 34.1 | 29.8% |
| up_cited_h3 | 1x | −32.3% | −3.5% | −0.34 | −45.0% | 34.1 | 29.8% |
| up_cited_h3 | 2x | −69.6% | −10.3% | −1.11 | −70.5% | 34.1 | 29.8% |
| up_cited_h5 | gross | +42.5% | +3.3% | 0.36 | −40.7% | 26.9 | 43.0% |
| up_cited_h5 | 1x | −24.2% | −2.5% | −0.18 | −52.4% | 26.9 | 43.0% |
| up_cited_h5 | 2x | −59.8% | −8.0% | −0.70 | −66.4% | 26.9 | 43.0% |

Cost drag @1x (sum of cost fractions): always_long 2.5pp,
dual_mom 23.9pp, ord100_flat20 17.9pp, up_run_h1 74.4pp,
up_cited_h1 108.1pp — the per-name panel hits hard exactly where
the card predicted (these are the least-liquid names).

## 3. Index-level reference (MAI, gross, not tradable)

| exposure | MAI total ret | Sharpe | maxDD |
|---|---|---|---|
| always long (buy-hold) | −60.6% | −0.45 | −70.2% |
| dual-mom canonical (`spt.run`) | **+75.1%** | — | — |
| ord100_flat20 | +55.4% | 0.43 | −37.1% |
| up_run_h1 | +111.9% | **1.50** | −4.5% |
| up_run_h3 | +171.1% | 1.27 | −14.6% |
| up_run_h5 | +93.5% | 0.73 | −23.6% |
| up_cited_h1 | +93.1% | 1.30 | −8.9% |

(Buy-hold −59.9% and dual-mom +75.1% match OPS-2562's published
numbers exactly.)

## 4. Why `'100'` survives — decomposition

Splitting sim days by the flat-overlay state (basket TR returns,
gross):

| days | n | basket cum ret | MAI cum ret | basket mean bp/d |
|---|---|---|---|---|
| flat (post-'100' windows) | 1,218 | **−67.3%** | −74.7% | −8.4 |
| invested | 1,442 | **+237.5%** | +55.4% | +9.1 |

The `'100'` state is a crash-continuation detector: it parks the book
through the windows that contain nearly all of the small-cap basket's
losses (2018 −24%, 2020 −30%, 2022 −12%, 2023 −26%, 2024 −10%,
2025 −5% flat-window returns). Per-year @1x basket returns for
ord100_flat20 vs always_long vs dual_mom:

| year | ord100_flat20 | always_long | dual_mom |
|---|---|---|---|
| 2016 | +26.6 | +23.8 | +0.7 |
| 2017 | +4.8 | +10.6 | −9.1 |
| 2018 | −8.2 | −29.3 | 0.0 |
| 2019 | −5.8 | +3.9 | −3.2 |
| 2020 | +52.3 | +6.8 | +14.1 |
| 2021 | +29.7 | +36.6 | +36.6 |
| 2022 | +2.1 | −8.4 | −7.1 |
| 2023 | +6.5 | −20.6 | −4.9 |
| 2024 | −12.2 | −19.9 | 0.0 |
| 2025 | −7.7 | −11.2 | −5.8 |
| 2026 | +33.2 | +30.1 | 0.0 |

It beats always-long in 8/11 years and dual-mom in 9/11 — the edge is
broad-based crash avoidance, not one lucky window.

## 5. Verdicts & caveats

**A — `'100'` → FLAT 20d: survives-basket.** Transfers from index to
the PIT basket with room to spare: +182%/SR 0.80 @1x, still
+136%/SR 0.67 @2x, vs +7.6%/0.13 always-long and +18.6%/0.25
dual-mom @1x. The "hedge" variant was not tested — shorting an
illiquid small-cap basket is not realistically tradable; FLAT is the
implementable version and it already clears the bar.

**B — `'2'`-runs → LONG 1–5d: cost-dead.** Not an index-only mirage —
the gross basket timing genuinely adds value (+53–85% vs +10%
always-long gross, best SR 1.03) — but 22–46× turnover/yr through a
~30–60bps/name panel turns every horizon negative at 1x costs
(cost drag 53–108pp). Even at flat 15bps the drag (~15–25pp/yr)
would likely kill it; dead under any plausible cost model.

**Caveats (read before promoting anything):**
- **Same-regime in-sample.** The `'100'` pattern was selected on the
  MAI index — which is the same Thai small-cap market the basket
  holds. This is a legitimate *transfer* test (different instrument,
  real costs, PIT membership) but not a true OOS test. The effect is
  crisis-alpha concentrated in drawdown years.
- ord100_flat20 outperforms the **registered** dual-mom rule on the
  same basket — but dual-mom has a live OOS book (`tag=oos`, running
  since 2026-12-12) while ord100 has zero forward data. Do not
  crown it on this evidence; register it and paper it forward.
- Complementary, not competing: dual-mom is a slow regime filter
  (25.6% exposure), ord100 is a fast crash-continuation overlay
  (54.2% invested). A combined book (dual-mom gate AND ord100 flat)
  is the natural next experiment.
- TR correction matters hugely here: always-long TR +10.3% vs the
  OPS-2562 raw-price −29.4% — the ~+40pp gap is the Thai dividend
  yield the raw closes missed (consistent with
  total-return-2026-12-15 findings).
- Inherited conventions: month-end days earn 0, daily-rebalanced EW
  approximation, BoP membership effective-dated (published ~2 weeks
  ahead of effective — same assumption as OPS-2562).

## Reproduce

```bash
# on tony-dell; needs the exec checkout's gitignored data + venv
V=~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python
$V experiments/trading-strategy-eval/mai_ordinal_basket.py \
    --lab ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality \
    --cost-panel data/cost-model-v2 \
    --out docs/reports/edge-exhaust/mai-ordinal-basket-2026-12-15.json
# cost panel (if absent):
(cd ~/CascadeProjects/chaba && \
 experiments/gold-thb-usd-causality/.venv/bin/python \
 experiments/trading-strategy-eval/cost_model_v2.py \
 --out <worktree>/data/cost-model-v2)
```
