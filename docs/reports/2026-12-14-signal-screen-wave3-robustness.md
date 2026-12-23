# Signal screen wave 3 — robustness, gates, conversion leg, gold intraday

2026-12-14 · follow-on to signal-horizon-screen + regime_calendar_screen
+ overnight decomposition · scripts `research/screen_robust.py`,
`research/signal_screen_intraday.py --series`, eval_mtf trade dumps.
Grids: `2026-12-14-screen-robust-{costs,stability,ensemble}.csv`,
`2026-12-14-gold-intraday-grid.csv`.

## 1. Costs-adjusted survivors — SET trend survives, modestly

Each surviving signal run as a daily position strategy
(pos = signal_{t-1}), per-side costs: index 15bp, fx 8bp, gold 8bp,
fund 50bp.

| asset | best cells (net) | verdict |
|---|---|---|
| SET | px>sma20 net-sharpe 0.58, CAGR +6.4%, maxDD −31%; t50&m20 0.57/+5.9%; rsi14>50 0.54/+5.9% | **real, modest** — beats buy-hold risk-adjusted |
| S50 | px>sma20 0.49/+5.9%; mom5>0 0.46/+5.5% | real, weaker |
| SET100 | max 0.39/+3.1% | marginal |
| MAI | sharpe ~1.2, CAGR +16% | **excluded** — parabolic-history artifact |
| K-FA/K-FX | net sharpe −1.1 to −2.5 | fund costs (50bp) kill everything — display-only confirmed |
| XAU/XAUTHB/USDTHB | no survivors reached this stage | nothing to cost |

The SET px>sma20 daily trend filter is the cleanest harvestable cell
found all week: +6.4%/yr net of 15bp/side with −31% maxDD vs SET
buy-hold ~+5%/yr with deeper drawdowns. Consistent with the index
OOS A/B — the edge is trend-timing, not alpha.

## 2. Walk-forward stability (5-chunk edge consistency)

52/75 survivor cells positive-edge in ≥80% of chronological chunks.
SET cells stable: t50&m20@5d (min edge +11bp, all 5 chunks positive),
rsi14>50@5d (+8.8bp min). MAI again dominates the table (artifact).
K-FA cells stable but stale-mark caveat stands.

## 3. predictions.csv conditional gates — no interaction edge

3,008 days of gate outcomes conditioned on XAU bull/bear regime and
thb_trend sign:

- Regime split ~zero: threshold signal 0.522 bull vs 0.519 bear.
- thb_trend split ~4%: signals 0.50 accurate when thb_up, 0.54 when
  thb_dn — real but small; everything stays ~52% coin-flip territory.
- Best variant (cotgate/flowgate, n=1,256) = 0.528 vs threshold 0.521
  — the extra selectivity buys ~0.7% for 30% fewer calls.
- `signal_sentsolo` dead (n=0 fires).

**Verdict: gates remain context/risk inputs, not directional edge.
No conditional interaction worth exploiting.**

## 4. XAU×THB conversion-leg timing — oracle bound is tiny

Counterfactual replay of all 6 roundtrips in v2 (sm2-t15-mh730,
next-open): for each USD_LEG window, P&L if converted on any day.

- Actual rule (thb>med20 or 21d deadline): **45,211 THB**
- Perfect oracle (best day in each window): 45,737 THB → max gain **+526**
- Immediate-at-sell: −103; SMA50-first: +4; SMA200-first: +50

The existing conversion rule captures **98.9% of the oracle bound**.
USD_LEG windows are short (median ~2d); the THB leg is noise-level.
**Question closed — no work needed here.**

## 5. Gold GC=F 1h intraday screen — clean negative

Fetched 11,106 hourly bars (2025-01→2026-12, Yahoo 1h limit) and ran
the intraday screen: 32 cells, **0 survivors**. Best near-miss
px>sma20@~1d (edge +6.9bp/bar, t=1.6, fails hit-rate replication).
The asset we actually trade has no borrowable intraday edge either —
consistent with SET intraday and daily-gold nulls.

## 6. SET signal ensemble — composite adds little

Majority-vote composites of surviving signals: MAI ens>=3 looks
spectacular (ann edge +26.5%/yr, t=4.1) — artifact-excluded. On real
indexes: SET ens>=3@1d ann edge +11.6%/yr, t=2.1, net sharpe 0.55,
net CAGR +6.3% — statistically real but essentially the same trade
as px>sma20 alone (ensemble ≈ trend filter with extra steps).
S50 ens>=2 +17.1%/yr ann but net sharpe 0.45.

## Wave-3 verdict

The screen is now exhausted at daily+intraday horizons on available
data:

- **Harvestable**: SET trend filter (~+6%/yr net, sharpe ~0.55) —
  already represented by the running OOS ledgers; ensemble adds no
  incremental edge.
- **Closed questions**: conversion timing (98.9% of oracle already),
  gate conditioning (no interaction), gold intraday (0 survivors),
  calendar (prior wave), overnight harvesting (OPS-2442).
- **Remaining frontier**: only things needing NEW data — cross-asset
  lead-lag (global-index ingest), longer intraday history, fund NAV
  premium/discount dynamics.
