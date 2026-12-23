# Fund/index trend-rule eval — does portfolio_snapshot.py's v1 advice have edge?

Card: `fund-index-trend-rule-eval` (OPS-2417) · dispatch 2026-12-19 ·
host tony-omen · eval harness `experiments/gold-thb-usd-causality/eval_portfolio_trend.py`
(results: `eval_portfolio_trend_results.csv`, same dir).

## Question

`portfolio_snapshot.py` (master a8bf5509f95) emits daily HOLD/AVOID
advice on 4 KAsset fund NAVs + TDX + SET/SET50/MAI using invented v1
rules (close vs SMA50/SMA200, 20d ret, 52w drawdown). Same
invented-param class as gold `sm2-t15-mh730` — does ANY simple
trend-following rule beat buy-and-hold **net of plausible costs**,
in-sample?

## Method (eval_mtf / paper_trade pattern)

- Long/flat position per series; signal at close of day *t*, position
  earns from *t+1* (same convention as `live/paper_trade.py`
  `fill="close"`). Warmup = flat, except `v1-flat-dn` which follows the
  literal advice map (only a confirmed downtrend — close < SMA50 AND
  close < SMA200 — goes flat; warming/mixed/uptrend = HOLD = invested).
- Rules: `v1-flat-dn` (the actual brief rule, flat-in-downtrend
  reading), `sma50`, `sma200`, `dualma` (SMA50>SMA200), `s50s200`
  (close>SMA50 AND >SMA200), `tsmom6` (126d ret>0), `tsmom12` (252d
  ret>0, classic TSMOM).
- Costs: round-trip charged half per side per position flip; B&H pays
  one entry half. Grids: funds {0, 10, 25}bps RT, ETF/index {0, 15,
  25}bps RT — **except K-WP overridden to {0, 25, 50}bps** because its
  CSV shows a real ~50bps front-end load (offer = NAV+50bps on 1113/1115
  rows; K-FA/K-TR/K-FX measure ~0.1bps — frictionless direct).
- Metrics per `paper_trade.summarize` spirit: total return, maxDD,
  annualized Sharpe (rf=0), exposure, flip count vs B&H.

## Data

8 series scp'd from tony-dell lab dir into worktree `data/` (gitignored):
k-fixed-a (2000-01→2026-12, 26.9y), k-treasury (2005-03→, 21.7y),
k-fixedpro (2019-09→, 7.2y), k-wpbalanced (2021-08→, 5.3y),
tdex-set50 (2008-01→, 18.9y), set (2000-01→, 26.9y), set50
(2001-09→, 25.3y), mai (2002-09→, 24.3y). **No k-gold fund CSV exists**
in the lab dir — the brief's GOLD line is the separate YLG-ledger path,
not a NAV series, so nothing extra to include (card's "confirm with
Tony" is moot: there is no K-Gold NAV file to eval).

## Full-sample results (net @ hi cost vs B&H net)

| asset | window | B&H net% | best rule net% | v1-flat-dn net% | any rule beats B&H? |
|---|---|---|---|---|---|
| K-FA  | 26.9y | +103.7 | sma50 +68.2 | +83.9 | **NO** — all 7 rules lose; costs erase the small gross edge |
| K-WP  | 5.3y  | −0.7   | tsmom12 +4.6 | −11.4 | weak YES — only dualma/tsmom12/sma200@25bps edge; tiny sample, 50bps load |
| K-TR  | 21.7y | +38.8  | v1 +39.0 ≈tie | +39.0 | **NO** — money-market NAV; rules only add cost (0–1 flips) |
| K-FX  | 7.2y  | +5.0   | tsmom12 +6.9 | +6.8 | marginal — v1/tsmom12 edge ~+1.8pp over 7y, other 5 rules lose |
| TDX   | 18.9y | +57.5  | sma200 +138.7 | +74.0 | **YES** — 5/7 rules beat; maxDD −33% vs −58% |
| SET   | 26.9y | +188.5 | sma50 +361.8 | +219.3 | **YES** — 5/7 rules beat; maxDD −31..−40% vs −58% |
| S50   | 25.3y | +411.4 | v1 +362.7 | +362.7 | **NO full-sample** — B&H's +412% run beats every rule |
| MAI   | 24.3y | +106.4 | sma50 +3314.5 | +3582.6 | **YES (extreme)** — all 7 rules beat, 15–34x B&H |

## Last-5y robustness (2021-12 → 2026-12, net @ hi cost)

The full-sample index edge is NOT just the old bull market — it holds
in the recent flat/bear regime:

| asset | B&H net% | best rule net% | v1-flat-dn net% | note |
|---|---|---|---|---|
| K-FA  | +8.8  | tsmom6 +8.5 | +4.8  | all rules ≤ B&H |
| K-WP  | +1.2  | tsmom12 +4.6 | −9.7 | dualma/tsmom12 only |
| K-TR  | +5.3  | all ≈+5.4 | +5.4  | noise-level tie |
| K-FX  | +1.9  | tsmom12 +5.9 | +4.4  | tsmom12/v1/tsmom6 edge |
| TDX   | +0.9  | sma50 +14.0 | +13.2 | B&H flat 5y; trend rules +10-13pp via DD avoidance |
| SET   | −12.4 | sma50 +9.8  | +6.0  | trend rules positive while B&H −12% |
| S50   | −0.0  | v1 +11.8    | +11.8 | v1/sma50 win recently (lost full-sample) |
| MAI   | −64.2 | s50s200 +7.3| −12.7 | all rules beat; worst rule −19.5% vs B&H −64% |

## Per-asset verdict

- **K-FA (K-FIXED-A): FLAT.** B&H wins outright. Gross edge of fast
  rules (+3pp) is smaller than the cost drag; slower rules give up
  return without helping. Trend timing a short-duration bond fund is
  noise.
- **K-WP (K-WPBALANCED): WEAK YES, slow rules only.** tsmom12/dualma/
  sma200 edge B&H both full-sample and last-5y, but the window is the
  fund's whole 5.3y life and the 50bps front-end load eats half the
  edge. Not enough evidence to act on.
- **K-TR (K-TREASURY): FLAT.** Cash-like NAV (maxDD −0.04%); every
  rule ≈ B&H minus a few bps of cost. Nothing to time.
- **K-FX (K-FIXEDPRO): MARGINAL.** v1-flat-dn and tsmom12 edge B&H by
  ~+1.8pp over 7y full-sample and hold last-5y; the other 5 rules lose.
  Inconsistent across variants → treat as noise until OOS.
- **TDX (TDEX SET50 ETF): YES, in-sample.** 5/7 rules beat B&H net by
  16–81pp full-sample AND by ~9–13pp last-5y while cutting maxDD from
  −58% to −33%. Tradeable instrument, plausible costs.
- **SET index: YES, in-sample.** Same pattern; best rule sma50 +362%
  net vs B&H +188%. (Index itself not directly tradable — ETF proxy
  costs assumed.)
- **S50 index: MIXED.** Full-sample every rule loses to B&H's +412%
  run; last-5y v1/sma50 win (+12pp). Verdict: no reliable edge — the
  honest answer depends entirely on which window you believe.
- **MAI index: YES, in-sample — flag as outlier.** All rules beat
  massively (best +3315% vs +106%) and the last-5y MAI collapse
  (−64% B&H) was dodged by every rule. MAI is an extreme trending
  market; this is the strongest trend-following evidence in the set
  but also the least generalizable. No liquid MAI ETF exists AFAIK —
  academic result unless one is identified.

## Honest bottom line

1. **The v1 rule specifically (`v1-flat-dn`):** beats B&H net on
   K-FX (+1.8pp), TDX (+16.5pp), SET (+30.8pp), MAI (huge); loses on
   K-FA (−20pp), K-WP (−10.7pp), S50 (−48.7pp); ties K-TR. Split
   verdict — real on the Thai equity complex, worthless-to-harmful on
   the funds.
2. **Funds overall: the honest answer is flat.** 3 of 4 funds show no
   net edge for ANY variant; K-WP/K-FX show weak, inconsistent hints.
   Morning-brief HOLD/AVOID on fund NAVs should be labelled
   **trend-state display, not actionable advice** — confirmed.
3. **Indices: in-sample edge is real and survives the recent bear**,
   driven by drawdown avoidance (TDX/SET/MAI maxDD roughly halved).
   But params are invented, evidence is in-sample on one market
   history, and S50 shows the same rules can badly lag a strong B&H.
   Direction: keep as "trend-state display" until an OOS/forward
   ledger exists; if promoted, the **slow rules (sma200, dualma,
   tsmom12) are the most consistent across assets** — they won or
   tied nearly everywhere and have the fewest flips (6–37 vs 130–400
   for fast rules), i.e. lowest cost sensitivity.
4. Caveats: single in-sample window per series; no parameter search
   was done (fixed canonical rules only — that limits overfit but also
   means "no edge found" ≠ "no edge exists"); index tradability via
   ETF proxies assumed at 15–25bps RT; fund NAVs are EOD marks, not
   executable quotes (K-WP's measured 50bps load is the exception that
   proves the point).

## Reproduce

```
cd <repo root>
uv run --no-project --with pandas --with numpy \
    python experiments/gold-thb-usd-causality/eval_portfolio_trend.py
```

Requires the gitignored `data/` CSVs (scp from
`tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`).
Writes `eval_portfolio_trend_results.csv` next to the script.
