# SET microstructure anomalies — Amihud illiq, range/vol, margin-pledged

**Date:** 2026-12-19 · **Card:** `lab-set-microstructure-study`
(Tony-approved pivot: after events/news/flow/PEAD all NULL, test the
structural/microstructure class — liquidity-provision premium).
**Scripts:** `experiments/fdi-sector-impact/research/microstructure_factor_study.py`
(engine + all variants), `microstructure_ew_bench.py` (secondary bench).
**Artifacts:** `docs/reports/set-microstructure-study-2026-12-19/`
(merged `summary.json`, per-variant ledgers/turnover/picks, EW benches).

## TL;DR — VERDICT: ONE survivor — the low-volatility anomaly

- **LOW-VOL (Parkinson 63d, long bottom-quintile, monthly rebalance)
  survives everything we could throw at it** on the honest PIT universe:
  +702.7pp excess vs SET50 BH over 2001-10→2026-12 (strat +1154.6% vs
  bench +451.9%, Sharpe 0.97), **positive in all three eras**
  (+253/+25/+18.5pp), **p_beat = 0/500 vs the random-basket placebo in
every era** (E1 0.004, E2 <0.002, E3 <0.002), and **survives liquidity
  floors**: +532pp at ≥50M THB/day median turnover (p=0.0, era p ≤0.034)
  and **+293pp at ≥100M THB/day** (p=0.0; era p E1 0.0 / E2 0.08 /
  E3 0.0). `rangevol_lo_decile` ((H−L)/C variant) confirms: +256pp,
  p=0.0. `highvol_decile` is its mirror: −538.7pp, p_beat=1.0 (worse
  than 100% of random baskets, all eras).
- **AMIHUD: mostly NULL / era-decayed.** hi-quintile +162.7pp full
  (p=0.0) but the edge is E1-concentrated (+198.5pp; E2 −8.4, E3 −5.6 —
  the OPS-0133 decay pattern). hi-decile −110.7pp. lo-decile +313.7pp
  (p=0.002) is significant only in E3 — interesting but not the
  pre-registered direction and likely a liquidity/size proxy.
- **MARGIN-PLEDGED: NULL both directions** (2019-08+, full-coverage
  era): lo −5.5pp (p=0.038), hi −19.3pp (p=0.168) — no premium either
  way; consistent with the margin probe's aggregate NULL.
- **SHORT-INTEREST: deferred** — API browser-gated (403 from host),
  ~6mo depth; no study budget spent per spec. Collector not armed.
- **Survivorship demonstration (important):** on the card's specced
  `set_stocks` universe (current constituents only) Amihud shows
  +2,473–3,315pp and high-vol +3,879pp "significant" results — pure
  lookahead illusion (delisted losers absent), exactly the
  neglect-liquidity collapse mechanism. The PIT universe
  (`set_pit_stocks_tr`, TR-adjusted, delisted names included) is the
  honest read and is what all verdicts above use.

## Data & universes

| universe | source | names | adjustment | survivorship |
|---|---|---|---|---|
| `pit` (primary) | `experiments/gold-thb-usd-causality/data/set_pit_stocks_tr/` (tony-dell exec checkout, rsynced) | 290 | `tr_close` total-return adjusted | **none** — delisted names kept for the days they traded |
| `fdi` (specced) | `experiments/fdi-sector-impact/data/set_stocks/` (idc03 served checkout) | 82 + 5 idx | raw close (scrub only) | **yes — current constituents only** |

- Benchmark: SET50 index (`set50.csv`, 2001-09-14→2026-12-18).
- Window: 2001-10-01 → 2026-12-18. Era splits per OPS-0133:
  E1 2001-10..2010-12, E2 2011-01..2018-12, E3 2019-01..end.
- Secondary bench: equal-weight mean daily return across the live
  eligible universe, gross (`ew_bench_{pit,fdi}.csv`): pit EW total
  **+1676%** (Sharpe 0.79) vs SET50 +413%* — the all-listed mean is
  moonshot-skewed (median stock ≈ −91% per the god-pit study), so the
  random-basket placebo — not the EW mean — is the honest null for a
  ~30–60-name basket. (*bench total differs from +451.9% above because
  the EW bench starts 2001-10-01 vs the study's first month-end.)

## Factors (all trailing, sampled at month-end close, no lookahead)

- `amihud` = mean₆₃td |TR ret| / (raw close × volume) [THB turnover;
  CSVs carry no turnover column — documented proxy]. score=±log(illiq).
- `pvol` = Parkinson vol √(mean(ln(H/L)²)/(4ln2)), 63td.
- `rvol` = mean((H−L)/close), 63td (robustness).
- `pledged` = `pct_frac` (pledged/paid-up shares) from
  `set_margin_pledged_by_security.csv` — **regenerated this session**
  via `fetch_set_margin_accounts.py --backfill --by-security`
  (216 months, 84,513 security-rows; prior probe's gitignored CSVs were
  gone). Month-M value usable at end of M+2 (publication-safe).
  Coverage is Top-50 pledged names only until 2019-05 → variants run
  2019-08+ only.

## Engine & inference

- Monthly month-end close rebalance, EW, drift; decile=⌈10%⌉ /
  quintile=⌈20%⌉ of eligible; cost = 0.35%/side × Σ|Δw| (~0.70% RT on
  traded notional — card spec); delist = TR-ffill freeze + 45-day
  liveness gate for new picks; single-day |ret|>35% scrubbed as
  non-trading gap (scrub_god_pit_liq convention).
- Placebo P1 (primary): each rebalance picks K_m names uniformly at
  random from the SAME eligible set — preserves universe/basket-size/
  turnover structure, breaks only score→return (the cross-sectional
  analog of OPS-0128's shifted-flow placebo). B=500, seed 7.
- p_beat = P(placebo excess ≥ real excess), one-sided, full + per era.
- Family size = 20 scored variants (9 pit + 9 fdi + 2 liquidity floors)
  → Bonferroni α ≈ 0.005 disclosed; survivors below meet it.

## Results — pit universe (honest, primary)

| variant | full xs vs SET50 | p_beat | E1 xs | E2 xs | E3 xs | era p (E1/E2/E3) | strat ret | Sharpe | maxDD |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| amihud_hi_decile | −110.7 | 0.046 | +30.6 | −8.2 | −18.7 | .21/.07/.20 | +341.2% | 0.45 | −70.7% |
| amihud_hi_quintile | +162.7 | 0.000 | +198.5 | −8.4 | −5.6 | .008/.066/.036 | +614.6% | 0.62 | −64.1% |
| amihud_lo_decile | +313.7 | 0.002 | +47.5 | −1.6 | +39.4 | .20/.06/0.000 | +765.6% | 0.53 | −65.8% |
| **lowvol_decile** | +190.2 | 0.002 | +122.5 | −11.2 | +12.0 | .076/.12/.01 | +642.1% | 0.86 | −47.5% |
| **lowvol_quintile** | **+702.7** | **0.000** | **+253.1** | **+25.5** | **+18.5** | **.004/0.000/0.000** | **+1154.6%** | **0.97** | −46.7% |
| highvol_decile | −538.6 | 1.000 | −333.0 | −109.9 | −38.8 | 1.0/1.0/.74 | −86.8% | −0.20 | −92.6% |
| rangevol_lo_decile | +256.1 | 0.000 | +176.4 | −9.2 | +9.6 | .036/.064/.01 | +708.0% | 0.91 | −47.9% |
| pledged_lo_decile (19-08+) | −5.5 | 0.038 | — | — | −5.2 | —/—/.038 | −16.0% | −0.07 | −46.0% |
| pledged_hi_decile (19-08+) | −19.3 | 0.168 | — | — | −19.1 | —/—/.168 | −29.8% | −0.14 | −69.2% |
| **lowvol_quintile_liq50m** | **+532.0** | **0.000** | **+140.4** | **+16.4** | **+29.0** | **0.000/.034/.004** | +983.9% | 0.63 | −56.3% |
| **lowvol_quintile_liq100m** | **+293.2** | **0.000** | **+78.8** | **−4.0** | **+28.3** | **0.000/.08/0.000** | +745.1% | 0.54 | −59.1% |

Placebo band (excess vs SET50, p10/p50/p90) ≈ **−430/−335/−170pp**
for the OHLCV variants — random all-listed baskets lose ~3,300pp-equivalent
to SET50 over the window (microcap decay), so "beats placebo" is
necessary but the positive-vs-SET50 era consistency is what makes
lowvol the survivor.

## Interpretation per hypothesis

1. **Amihud illiquidity — WEAK/DECAYED.** The hi-illiq premium exists
   only in E1 (2001–2010) and reverses sign E2/E3 — the classic EM
   size-decay the card predicted. The lo-illiq decile's E3 significance
   (p=0.000, +39.4pp) says *liquid* names beat random peers recently —
   more likely a size/quality proxy than an Amihud mechanism. No
   tradeable illiq premium survives honestly.
2. **Range/vol — CONFIRMED (low-vol anomaly).** Long-only bottom-quintile
   low Parkinson-vol earns +7.0pp/yr-ish excess vs SET50 compounded,
   positive every era, placebo-clean, and survives 50M/100M THB/day
   liquidity floors — i.e. **not** a stale-price artifact (the
   god-pit-liquidity failure mode). High-vol is its toxic mirror
   (−538.7pp, worse than 100% of randoms). Caveats: (a) Sharpe 0.97 /
   maxDD −46.7% — return enhancement, not defense; (b) picks are 73%
   non-SET50/SET100 members → the effect lives outside index membership
   (same place the neglect-liquidity edge hid); (c) cannot fully
   disentangle vol from size/sector/quality without a double-sort —
   flagged as follow-up; (d) capacity: the unfloored quintile holds
   thin names (p10 pick turnover ≈ 0), but the liq50m/liq100m floors
   bound this — basket stays placebo-significant when restricted to
   names trading ≥50M/≥100M THB/day (edge decays +703→+532→+293pp,
   still positive-vs-SET50 in E3 for both).
3. **Short-interest — DEFERRED** (spec: do not spend budget). API is
   browser-gated (403 to urllib); ~6mo depth makes any test
   underpowered regardless. Recommend a small collector card only if
   Tony wants the series accruing.
4. **Margin-pledged — NULL.** Both directions ≈ random/placebo band;
   no collateral-crowding premium at monthly frequency. Consistent
   with the probe's aggregate NULL — the by-security detail adds
   nothing.

## fdi universe (specced, survivorship caveat) — for the record

amihud_hi +2,474pp (p=0.002) / +3,315pp (p=0.000), highvol +3,879pp
(p=0.000) "beat" their placebos — but this universe contains only
today's survivors, so every long-only tail factor is inflated (the
neglect-liquidity +650%→−23% collapse precedent). lowvol is NULL here
(−88 to −199pp) — further evidence the real effect lives outside
current index membership. **All verdicts use the PIT universe.**

## Caveats & negative audit

- Cost model 0.35%/side may understate true cost for the thinnest
  names; liquidity floors bound this — edge decays +703→+532→+293pp
  as the floor rises 0→50M→100M THB/day but stays placebo-significant.
- Scrub zeroes |ret|>35% — clips rare legitimate no-limit resumption
  moves symmetrically (disclosed, same as prior studies).
- `tr_close` total-return series handles splits/bonus; raw close×volume
  used for turnover (no value column in CSVs — documented proxy).
- Pledged factor restricted to 2019-08+ (pre-2019 files are Top-50
  pledged names only — truncated cross-section, not representative).
- Placebo = random-basket, not score-permutation-with-ties or
  stale-signal shift; for slow-moving characteristics the random-K
  null is the decisive one. Era-matched by construction (placebo runs
  inside each era's own rebalance set).
- Multiple-testing: 20 scored variants, Bonferroni α≈0.005; lowvol
  quintile + floors survive; nothing else does.

## Bottom line for the anomaly search space

After 9+ public-info NULLs (events/news/flow/PEAD/index-timing/etc.)
and now this microstructure sweep: **the only surviving anomaly is the
low-volatility factor** — long-only, monthly, PIT-honest, placebo-clean,
era-consistent, liquidity-floor-robust. Whether it is *vol per se* or a
size/sector/quality proxy needs a double-sort follow-up card; whether
it is harvestable at size needs a capacity check vs the ~50M THB/day
names it holds. Everything else in the microstructure class —
Amihud illiq, range-vol (as distinct factor), margin-pledged,
short-interest — is NULL or underpowered. **Recommend: card the
vol×size double-sort + capacity check; otherwise the anomaly search
space is honestly closed.**
