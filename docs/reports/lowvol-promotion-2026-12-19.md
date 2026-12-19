# Low-vol anomaly — implementability + forward paper (promotion gate)

**Date:** 2026-12-19 · **Card:** `lab-lowvol-paper-promotion` (OPS-1743)
**Parent:** `lab-set-microstructure-study` (OPS-1734) —
`docs/reports/set-microstructure-study-2026-12-19.md`
**Scripts:** `experiments/fdi-sector-impact/research/lowvol_implementability.py`
(Leg A — imports `microstructure_factor_study.py` verbatim),
`experiments/gold-thb-usd-causality/live/set_lowvol_paper.py` (Leg B —
same import; forward paper ledger).
**Artifacts:** `docs/reports/lowvol-promotion-2026-12-19/`
(`implementability_summary.json`, `pick_stats.csv`,
`concentration_curve.csv`, `cost_sensitivity.csv`);
ledgers `~/set-eval/paper/ledger_{oos,oos-liq50m,oos-liq100m}_lowvolq.csv`.

## TL;DR — DECISION GATE: NOT MET → stays research finding

Pre-registered gate (card spec): promote to advisory/book-tilt ONLY IF
(a) premium survives 1.5% RT, (b) top-20 retains >50% of quintile
excess, (c) forward paper tracks backtest sign after 3–6 months.

| gate | result | evidence |
|---|---|---|
| (a) 1.5% RT | **PASS** | +253.6pp excess vs SET50 (full window); +510.8pp at 1.0% RT |
| (b) top-20 >50% | **FAIL** | top-20 retains **32.1%** (225.7pp of 702.7pp); ~30 names needed for >50% |
| (c) forward sign | **PENDING** | paper live since 2026-12-19; first 12 sessions +2.6pp vs bench |

**Verdict: no promotion, no advisory, no book tilt.** The anomaly is
real but it is a *basket* factor — it needs ~30–50 names of breadth and
has no listed vehicle. Forward paper keeps accumulating as the
arbiter; register entry `set-lowvol-anomaly` carries the gate.

## Leg A — implementability

Baseline reproduces exactly: cost_side 0.0035 → **+702.74pp** vs SET50
(study reported +702.7 — identical engine, identical data).

### A.1 What the basket holds

288 monthly rebalances, **mean 41.2 picks** (min 24, max 49), **242
distinct names** over 25 years. Per-pick stats (63d median turnover,
THB/day):

| p10 | p25 | p50 | p75 | p90 | mean |
|---:|---:|---:|---:|---:|---:|
| 0.36M | 1.44M | **8.59M** | 76.9M | 711M | 176.6M |

- **Not 58 illiquid microcaps** — the median pick trades ~8.6M
  THB/day (~US$250k). But there is a real thin/stale tail: p10 ≈
  0.36M THB/day, and the current basket literally holds **TWZ at
  pvol=0.0 / ~0 turnover** (frozen-name pick — the stale-price
  failure mode the liquidity floors were built to bound).
- Index membership (BoP, pick-weighted): **28.2% SET50, 40.6%
  SET100** → ~59% of picks sit outside SET100. The effect lives
  outside index membership, as the parent report suspected.
- Sector: diversified, no dominant skew — Energy&Utils 15.5%,
  Property 10.2%, Banking 9.3%, Finance 7.5%, F&B 7.1%; long tail of
  ~28 sectors; "Companies Under Rehabilitation" 0.07%.
- Market cap is **not computable** — the CSV panels carry no
  shares-outstanding column; turnover + index membership are the
  honest size/liquidity proxies (stated, not guessed).
- Current book (2026-11-30 rebalance = live paper holdings): **46
  names**, turnover p10 0.27M / median 4.1M THB/day; 9 SET50 + 15
  SET100 members. Full list in `pick_stats.csv`.

### A.2 Cost sensitivity + turnover

Monthly rebalance turnover Σ|Δw|: mean **0.384**, median 0.368,
p90 0.555, max 1.06 (of NAV, both sides counted). Annualized drag:

| cost/side | RT on traded | ann. drag | full excess vs SET50 | E1/E2/E3 excess |
|---:|---:|---:|---:|---|
| 0.25% | 0.5% | ~1.15%/yr | +849.6pp | +281/+32/+22 |
| 0.35% | 0.7% (study) | ~1.61%/yr | +702.7pp | +253/+25/+19 |
| 0.50% | 1.0% | ~2.30%/yr | +510.8pp | +213/+16/+13 |
| 0.75% | **1.5%** | ~3.45%/yr | **+253.6pp** | +152/+2/+5 |

Gate (a) **passes** — even at 1.5% RT the full-window excess is
+253.6pp. Caveat: at 1.5% the E2 era (2011–18) thins to +2.3pp — the
premium is era-resilient at base cost but the safety margin at
stressed costs is mostly E1+E3.

### A.3 Vehicle check

- **No SET low-volatility ETF exists** (verified 2026-12-19): the Thai
  ETF shelf is TDEX (SET50), 1DIV (high-dividend 30), BSET100, BMSCG,
  BMSCITH, sector ETFs, L&I, gold, bond, foreign — no factor/low-vol
  product. SET itself published a "SET Low Volatility" *research
  theme* (top-40 lowest-vol, inverse-vol weights, investability
  screens: free-float ≥20%, mcap ≥50 THB, ~1y history) — external
  validation of the anomaly, not a tradable vehicle. Closest listed
  proxies (1DIV dividend, TDEX = the benchmark itself) do not express
  the factor.
- **Concentration curve** (fixed top-K of the same score, base cost;
  decile/quintile frac variants for reference):

| variant | n | excess vs SET50 | Sharpe | E1/E2/E3 |
|---|---:|---:|---:|---|
| top5 | 5 | **−284.8pp** | 0.40 | −89/−42/−10 |
| top10 | 10 | +34.9pp | 0.78 | +89/−11/−5 |
| top15 | 15 | +223.7pp | 0.90 | +98/+2/+12 |
| **top20** | 20 | **+225.7pp (32.1% of quintile)** | 0.89 | +133/−7/+12 |
| top25 | 25 | +321.5pp (45.7%) | 0.88 | +208/−10/+12 |
| top30 | 30 | +463.9pp (66.0%) | 0.92 | +247/+3/+12 |
| top40 | 40 | +815.0pp (116%) | 0.99 | +326/+27/+15 |
| top50 | 50 | +1024.0pp (146%) | 0.99 | +371/+33/+21 |
| decile (frac .10) | ~21 | +190.2pp | 0.86 | +123/−11/+12 |
| quintile (frac .20) | ~41 | +702.7pp | 0.97 | +253/+25/+19 |

  **The curve is non-monotone and the extreme tail is toxic**: the 5
  lowest-vol names *lose* 285pp to SET50 — adverse selection (frozen,
  suspended, distressed, pending-delisting names have mechanically
  ~0 vol). The premium lives in the low-but-not-lowest band and needs
  breadth: top-20 retains only 32%, top-30 66%, top-50 146% (fixed-50
  beats the variable-count quintile because it stays at 50 names in
  large-eligible eras where the quintile dilutes to ~55+).
- **Floored variants are thinner than they look**: liq50m/liq100m
  quintiles average only **~15/~10 names** (min 2/1) — the floor
  shrinks the eligible pool, so "quintile of liquid names" is a
  ~10–15-name basket. Their +532/+293pp survived the placebo but sit
  in the concentration zone the curve says retains a minority of the
  premium — flagged, not resolved (a floored-variant concentration
  check is the honest next step if this ever advances).

### A.4 Capacity

Book context, stated honestly: the declared book scale in this program
is the ~**1M THB** vi-paper book (US shadow $100k); no larger real-book
size is declared anywhere in SSOT — treat anything bigger as
hypothetical.

At NAV=1M THB across ~41 names → ~24K THB/position vs p10 pick
turnover 0.36M THB/day → **6.8% participation at the thinnest decile,
~0.3% at the median** — no capacity bind at actual book scale.
Sensitivity: 5M THB → 34% at p10 (watch); 10M → 68%; 50M → 340%
(broken). **Capacity binds for the unfloored basket around
single-digit-M THB via the thin tail** — the liq-floored variants are
the capacity-safe expression but reintroduce the concentration
problem. For paper/advisory at ~1M THB: capacity does not bind.

## Leg B — forward paper test (LIVE)

- **Script:** `experiments/gold-thb-usd-causality/live/set_lowvol_paper.py`
  — imports `microstructure_factor_study.py` verbatim (identical
  factor, eligibility, share-count sim, scrub, cost conventions);
  adds `true_month_ends()` so the still-open month can never trigger a
  rebalance (the study's `month_end_dates` would treat the latest bar
  as a month-end — correct for a finished backtest, daily-churn bug
  for a forward job).
- **Entry:** `--from 2026-11-30` — the last completed month-end before
  activation; the pick uses only ≤Nov-30 data (PIT-clean) and is
  **verified identical to the backtest's last rebalance: 46/46 names
  match** `picks_pit_lowvol_quintile.json@2026-11-30`. Forward marking
  accrues from 2026-12-01.
- **Three ledgers** (whole-history recompute daily, same convention as
  the other set_*_paper jobs):
  - `oos` — unfloored bottom-quintile (the pre-registered claim)
  - `oos-liq50m` / `oos-liq100m` — liquidity-floored variants
    (~16/~13 names currently)
  - Bench: SET50 buy-and-hold. First 12 sessions (→2026-12-18):
    unfloored **+0.21% vs bench −2.39% (+2.6pp)**; floored ≈ flat
    (+0.15/+0.18pp). Too early to mean anything — this is the
    accumulation start, gate (c) reads at 3–6 months.
- **Job:** `set-lowvol-paper` in `ssot.jobs.yml` — tony_dell, daily
  08:10, 15m timeout, `condition_path` on the script (pre-merge
  pattern: timer active now, service skips until merge →
  chaba-repo-sync lands the script). Step 1 rebuilds
  `set_pit_stocks_tr` via `build_total_return.py` (same invocation as
  set-ord100-paper — the _tr panel must be fresh or marks go stale).
  **Install evidence:** `render-jobs.py --host tony_dell --ids
  set-lowvol-paper --install` → `set-lowvol-paper.timer` active,
  next fire 2026-12-20 08:12; units committed under
  `systemd/generated/tony_dell/`. Manual seed run rc=0 produced all
  three ledgers (the job's first real fire is post-merge by design).
- Paper/advisory only — no promotion, no Telegram, no real trades.

## Decision gate — written to `docs/ssot/idea-register.yml`

Entry `set-lowvol-anomaly` (stage `ledger`) carries the verbatim
pre-registered gate with per-clause verdicts, the findings chain
(parent study → this implementability pass → live paper), and
`revisit_after: 2026-03-19` (3-month forward read; earlier kill if the
forward sign decisively contradicts). `experiment_counts.set-lowvol`
= 21 scored cells disclosed.

## Caveats

- Concentration/top-K cells are deterministic re-sims of the same
  engine (no new placebo) — they answer "does the premium survive
  concentration", not "is top-K significant vs random". The parent
  study's p_beat=0/500 covers the quintile claim; sub-variants are
  descriptive.
- Cost mapping: study "0.70% RT" = 0.35%/side × Σ|Δw|; the 1.0%/1.5%
  RT sensitivities use cost_side 0.50%/0.75% (2×side = RT on traded
  notional). Disclosed, not hidden.
- The stale tail (TWZ-class picks) is a known contaminant: the
  unfloored quintile holds frozen names at ~0 measured vol. They earn
  ~0 while held (small weight, dropped at next rebalance if still
  dead) but they are exactly the names a real execution desk cannot
  buy — another reason the floored variants matter, and another
  reason ~40-name breadth is the honest expression.
- `set_pit_sectors.csv` is a current-snapshot sector map (no PIT
  sector history) — sector shares are descriptive of today's map
  applied to historical picks, not point-in-time sectors.
- Paper ledger `holdings` column stores the full comma list (the
  200-char convention truncates at ~25 names; ~46-name baskets need
  the full string).

## Bottom line

The low-vol anomaly survives its first implementability audit on
cost and capacity at book scale, **fails the concentration gate**
(32% at top-20; needs ~30–50 names), and has **no listed vehicle** —
the only expression is a ~40-name direct basket, operationally heavy
for a ~1M THB book but not impossible. It stays a research finding
with a live forward paper arbiter; revisit at 2027-03-19 or on a
decisive forward-sign contradiction.
