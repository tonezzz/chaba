# Breadth & interaction sweep — 6 pre-registered hypotheses on the new breadth/turnover/BOT data

**Date:** 2026-12-19 · **Card:** `lab-breadth-factor-sweep`
**Pre-registration:** `research/breadth_sweep.yml` — committed
**before** any scoring (commit `389a5c190e3`); one mid-run bug fix
(numpy datetime64 median in the B6 era-split) documented below, no
spec changes.
**Script:** `experiments/fdi-sector-impact/research/breadth_sweep.py`
**Machine output:** `experiments/fdi-sector-impact/data/breadth_sweep_summary.json`
(gitignored lab data)
**Run:** `<worktree>/.venv/bin/python experiments/fdi-sector-impact/research/breadth_sweep.py`
(B=2000 placebo draws, seed=7, full run ~10 min incl. PIT panel load)

Tony's ask: sweep the three datasets OPS-2670 just landed
(`set_breadth_daily.csv`, `set_market_stats_monthly.csv`,
`bot_interest_rates_monthly.csv`) for breadth-thrust, A/D-divergence,
breadth-extreme, turnover-value, TOM-overlay and BOT-rate-regime
effects — same pre-registration + era-matched placebo + era-split
discipline as `anomaly_sweep.py`, all results reported including
NULLs.

## Data notes (derivation assumptions, per card constraints)

- **Breadth** (`set_breadth_daily.csv`, regenerated in this session by
  `live/derive_set_breadth.py`): equal-weight universe = the 291
  `set_pit_stocks` panels with a row that day; up = close > prev close
  on the stock's own trading days; unchanged in the pct_adv
  denominator; suspended names contribute no row. **Caveats:**
  SETHD/THAI pseudo-panels counted as stocks (2/~230, immaterial);
  universe is the lab PIT panel (~291 names incl. delisted), NOT the
  full ~870-name SET register — "breadth of the lab universe";
  coverage thin pre-1995 (median n_stocks ~59 in 1990, ~175 in 2005,
  ~230 in 2020+).
- **Validity gate:** n_stocks ≥ 100 → 6,395 breadth-valid days of
  12,653 SET-calendar days (1975-04-30 → 2026-12-18); all breadth
  tests restricted to valid days.
- **Turnover-value (B4):** `set_market_stats_monthly.csv` history is
  too thin (current-year rows + yearly totals only), so primary TV is
  panel-derived: monthly sum of volume×close across the same
  breadth-valid universe (305 months). Cross-check vs the official
  market-stats file on the 2026 overlap: **rank corr 0.997** — the
  derivation is sound (levels differ by universe definition, as
  expected).
- **BOT rates (B6):** BTWS rid223 monthly policy rate, 247 published
  months through 2025-07 (table lags ~4 months — regime labels are
  slow-moving so published periods are treated as effective;
  documented in pre-reg, not silently assumed). 256 of 432 H2 sort
  frames have BOT coverage (~2005→).
- **Forward excess:** sum of SET log returns over next F trading
  days minus unconditional mean of all valid same-F windows
  (anomaly_sweep h6 convention).

## Scorecard

| # | hypothesis | primary stat | n | p_placebo | era-stable? | verdict |
|---|-----------|--------------|---|-----------|-------------|---------|
| B1a | daily thrust pct_adv≥80 → F5 | +0.32%/5d exc | 101 d | 0.034 | **NO** (+0.68/−0.05%) | **NULL** — era flip |
| B1a | daily thrust → F21 | −0.50%/21d | 101 d | 0.70 | yes (neg/neg) | **NULL** |
| B1b | 5d cum-breadth z≥2 → F5 | +0.35%/5d | 89 d | 0.032 | **NO** (−0.14/+0.85%) | **NULL** — era flip |
| B1b | 5d cum-breadth z≥2 → F21 | +0.80%/21d | 89 d | 0.0085 | **NO** (−0.02/+1.66%) | **NULL** — effect lives entirely in era 2 |
| B2a | near52w & nb10<0 → F21 | **−0.74%/21d**, t=−5.27 | 1,115 d | **0.005** | yes (−0.68/−0.79%) | **SURVIVES w/ caveat** — see below |
| B2b | dist52<−10% & flat & nb10>0 → F21 | **+0.93%/21d** | 729 d | **0.0005** | yes (+1.46/+0.40%) | **SURVIVES w/ caveat** — see below |
| B3 | z21 A/D extremes → contrarian F21 | pooled −0.13%/21d | 320 d | 0.67 | no | **NULL**; tail_hi realized +1.44% (continuation, post-hoc) |
| B4 | TV z-score ≥1.5 → F1m | +0.88%/mo | 45 mo | 0.022 (2-sided) | **NO** (+2.06/−0.36%) | **NULL** — era flip; fwd21 +1.13% p=0.081 n.s. |
| B5 | TOM overlay on H2 52w-high sim | ΔSharpe **−1.70** net (tom3) / **−1.35** (tom4) | 285 win | — | — | **KILL** — all 6 variants negative ΔSharpe |
| B6 | BOT rate regime × d10 momentum | interaction +0.16pp | 256 mo | 0.81 | era flips | **NULL** (all 3 contrasts p>0.40) |

p_placebo = (1 + #{placebo ≥ real})/(B+1), one-sided in the
hypothesized direction; B=2000 throughout (portfolio cells use the
pre-registered variants-only discipline, no anchor placebo).
Bonferroni context (~10 primary cells, α≈0.005): B2a sits exactly at
the boundary (p=0.0049975), B2b passes (p=0.0005).

## B1 — Breadth thrust → continuation: NULL

Both variants show nominally significant F5 effects (daily thrust
p=0.034, cum5 p=0.032) but **both flip sign across the era split** —
the "thrust continuation" prior is an era-2 phenomenon, not a stable
law. At F21 nothing survives (B1a negative p=0.70; B1b +0.80%
p=0.0085 but e1 −0.02% vs e2 +1.66% — the entire effect post-2016).
Classic breadth thrusts on this universe do not reliably predict
next-month index returns.

## B2 — A/D divergence at 52w-high: two survivors (with an honesty caveat)

- **B2a divergence-top** (index within 5% of 52w high AND 10d mean
  net breadth < 0): forward-21d excess **−0.74%**, t=−5.27,
  p=0.005, era-consistent (−0.68% / −0.79%). Reads as a
  deterioration-early-warning at index highs.
- **B2b catch-up mirror** (index >10% below 52w high, |21d ret|≤10%,
  10d breadth improving): forward-21d excess **+0.93%**, p=0.0005,
  era-consistent (+1.46% / +0.40%).

**Overlap caveat (important):** signal days cluster into episodes.
The pre-registered episode-start robustness is much weaker — B2a
episodes n=110: −0.38%, p=0.38; B2b episodes n=77: +0.53%, p=0.068
(both eras still same-signed). The daily-state p-values are
downward-biased by within-episode autocorrelation (the placebo pool
of random days does not reproduce the clustering). Verdict: real
direction, plausible magnitude, but independent-sample significance
is marginal — **screening-stage survivors only**; next step before
any promotion talk is an episode-level or non-overlapping-days
re-test (and a check of whether the signal adds anything over the
index's own distance-from-high, which is mechanically correlated).

## B3 — Breadth extremes → contrarian: NULL

Pooled contrarian stat −0.13%/21d, p=0.67. Tail-lo (z21≤−2) +0.84%
p=0.37 era-inconsistent (−1.20/+2.92%). Tail-hi (z21≥+2) came out
**+1.44%/21d, t=3.36, era-consistent (+1.97/+0.90%)** — i.e. extreme
positive cumulative breadth marks *continuation*, not reversal; the
pre-registered contrarian direction is decisively rejected
(p=1.0). This continuation sign is a **post-hoc observation** (wrong
direction was registered) — it can only motivate a NEW pre-registration,
not count as a survivor here.

## B4 — Turnover-value regime: NULL

Panel-derived monthly traded value (validated vs official stats at
rank corr 0.997). zTV≥1.5 spike months (n=45): next-month excess
+0.88%, two-sided p=0.022 — nominally interesting but **era-flipped**
(+2.06% e1 / −0.36% e2), failing the survivor rule. Next-21td
secondary +1.13%, p=0.081 n.s. Top-tercile robustness unscoreable
(placebo pool too small — TV regime is persistent so ±1-month
exclusions consume the pool). Liquidity-cycle timing on SET index:
not supported.

## B5 — TOM overlay on the H2 52w-high paper sim: KILL (headline deliverable)

Baseline V0 reproduces the gauntlet exactly: Sharpe **1.308**,
+12,854pp excess vs SET, n_rebal=286 (gauntlet reported 1.31 /
+12,802pp — match within rounding).

| variant | window | Sharpe | ΔSharpe vs V0 | excess pp | ann % |
|---------|--------|--------|---------------|-----------|-------|
| V0 baseline | full month | 1.308 | — | +12,854 | +23.75 |
| tom3_net | 3 TOM days | −0.388 | **−1.696** | −470 | −2.77 |
| tom3_gross | 3 TOM days | 0.854 | −0.454 | −148 | +5.53 |
| tom3_stress (0.75%/side) | 3 TOM days | −1.649 | −2.957 | −515 | −11.49 |
| tom4_net | 4 TOM days | −0.041 | **−1.349** | −433 | −0.56 |
| tom4_gross | 4 TOM days | 1.098 | −0.210 | +123 | +7.93 |
| tom4_stress | 4 TOM days | −1.225 | −2.533 | −511 | −9.48 |

**Explicit answer to the card's question: the TOM overlay does NOT
improve the paper strategy's net — it destroys it.** Best-case gross
variant still trails V0 on Sharpe (−0.21); at the base 0.35%/side cost
every variant is deeply negative (ΔSharpe −1.35 to −1.70). Mechanism:
the 52w-high edge accrues across the whole holding month, so
compressing exposure to the ~3–4 TOM days keeps only ~15–20% of the
risk budget (gross ann drops 23.75%→5.5–7.9%), while the extra
monthly in/out roughly doubles turnover vs V0 (~0.7%/mo drag at base
costs). The index-level TOM effect (+0.44%/4d on SET, MONITOR
verdict) does **not** transfer to a stock-selection book — calendar
effects live at index level, not inside cross-sectional alpha.
Verdict: **do not adopt**; closes the "cheap add-on" question.

## B6 — BOT policy-rate regime × 52w-high momentum: NULL

Regime = sign of policy-rate 6-month change at each monthly rebalance
(rising n=65 / falling n=97 / steady n=94 covered months). Primary
contrast mean(d10_exc | rising) − mean(d10_exc | falling) = **+0.16pp**,
label-permutation p=0.81. Secondary spread contrast +0.93pp p=0.49;
all-deciles mean −0.34pp p=0.41. Era interaction flips sign (e1 +1.07pp
/ e2 −0.86pp on d10). No rate-regime conditioning of the momentum
book is supported — the regime-filter idea stays closed.

## Survivors → idea-register

Two screening-stage survivors appended to `docs/ssot/idea-register.yml`
as `set-breadth-divergence-timing` (B2a+B2b), plus findings recorded on
`set-index-calendar-timing` (B5 TOM-overlay KILL refines the prior
"execution-timing overlay" caveat) and `set-52w-high-momentum` (B6
NULL). Both breadth survivors are **index-level timing signals** —
they cannot enter the stock-selection gauntlet directly; the honest
next step is the episode-level re-test noted above, then possibly a
regime-overlay study on the 52w-high book (does divergence-top predict
bad months for the sim?).

## Deviations & caveats

- **Mid-run bug fix (documented, no spec change):** first full run
  crashed in B6 — `np.median` cannot reduce datetime64 in this numpy
  version. Patched the era-split to use pandas `.median()` on the date
  column and re-ran the whole sweep (B=2000, seed=7, deterministic).
- B4 `top_tercile` primary unscoreable (placebo pool < k after ±1-month
  exclusions around 226 persistent-regime months) — reported as such,
  not silently dropped.
- B5 `skipped=17` month-windows across variants (insufficient eligible
  names / missing TOM window at sample edges) — same skip logic both
  arms; V0 n_rebal=286 vs variant n_windows=285.
- Daily-state n's (B2) are overlapping observations — see the B2
  caveat; this is the dominant uncertainty in the sweep.
- All breadth stats are on the **lab PIT universe** (~291 panels), not
  the full SET register; pre-1995 coverage is thin (gate n_stocks≥100
  keeps effective sample ~2000→).

## Reproduce

```bash
cd <worktree>
.venv/bin/python experiments/fdi-sector-impact/research/breadth_sweep.py
# or scoped: ... --only B1,B2,B3 / B4 / B5,B6 ; --quick for B=400 smoke
```

Requires the gitignored data wiring used this session: breadth +
BOT + market-stats CSVs and `set_pit_stocks{,_tr}` panels under
`experiments/gold-thb-usd-causality/data/` (symlinked to
`$DATA_DIR/gold-thb-usd-causality/data/` on con01).
