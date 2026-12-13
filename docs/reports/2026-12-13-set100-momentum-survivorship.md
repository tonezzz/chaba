# SET momentum basket — SET50 vs SET100 universe (survivorship-bias bound)

Card: `set-momentum-survivorship-bound` (OPS-2277, parent OPS-2222 set-trading-strategy)
Date: 2026-12-13 · Dispatch: dispatch-wt-20261213-104457
Research-only — live OOS paper ledgers (`~/set-eval/paper/*_oos_*`) untouched.

## Question

The +183%/sharpe-0.58 top-10-by-mom6 monthly basket ran on **today's**
SET50 constituents — winners that survived are overrepresented, so the
result is an upper bound. Bound the bias: same rules on the wider
SET100 universe, same window; the delta is the survivorship estimate.

## Data

- `data/set50_stocks/` — 51 names, fetched 2026-12-12 by
  `live/fetch_set50_stocks.py` (siamchart EOD archive).
- `data/set100_stocks/` — **NEW**, 100 constituents + 5 index rows,
  fetched 2026-12-13 by `live/fetch_set100_stocks.py` (same siamchart
  zips already on tony-dell `/tmp`, full archive reused).
- SET100 member source: **official SET semi-annual review PDF** —
  "SET50/SET100 Index Constituents, H2 2026 (Jul 1–Dec 31 2026,
  update Jun 17 2026)", `media.set.or.th/set/Documents/2026/Jun/
  SET50-SET100-H2-2026.pdf`, 100 numbered names AAV…WHAUP.
  (Not "SET50 + next 50 by mcap" — the PDF is authoritative and
  point-in-time.) Same survivorship caveat as SET50: **current
  constituents only; delisted names unobservable in our price data.**
- Coverage notes: `MRDIYT` only 266 rows from 2025-11-05 (recent
  coverage — it was a SET100 "Inclusion" this review);
  `THCOM` series ends 2026-09-25 in the archive.
- Benchmarks: `data/set50.csv` (SET50 index) vs `data/set100.csv`
  (SET100 index).

## Rules (identical both universes)

`live/set_factor_paper.py` — the lookahead-fixed version that produced
the reported +183%: mom6 = close.pct_change(126); monthly (month-end)
rebalance, top-10 equal weight; weights drift between rebalances;
cost 0.15% × portfolio turnover; window **2016-01-04 → 2026-12-11**
(132 monthly rebalances). `research/factor_test.py` (older
lookahead variant) run for cross-check — same ordering of results.

## Results — set_factor_paper.py, mom6, top10, 2016→2026-12-11

| universe | n | total ret | CAGR | Sharpe | maxDD | bench ret |
|---|---|---|---|---|---|---|
| SET50 stocks | 51 | **+183.3%** | +10.0% | 0.58 | −39.4% | SET50 +23.2% |
| SET100 stocks | 100 | **+371.6%** | +15.2% | 0.74 | −43.0% | SET100 +18.3% |
| SET50, full-hist turnover ≥50M THB/day | 45 | +56.4% | +4.2% | 0.32 | −39.8% | +23.2% |
| SET100, full-hist turnover ≥50M | 70 | +93.9% | +6.2% | 0.40 | −44.4% | +18.3% |
| SET50, recent(2024+) turnover ≥50M | 51 | +183.3% | +10.0% | 0.58 | −39.4% | +23.2% |
| SET100, recent(2024+) turnover ≥50M | 81 | +272.7% | +12.8% | 0.65 | −42.1% | +18.3% |

factor_test.py cross-check (mom6): SET50 +206.0%/0.61, SET100
+457.9%/0.80, liq floors +73.4%/+116.3% — same ordering.

Summary JSONs: `docs/reports/set100-momentum-survivorship-2026-12-13/`
(ledgers stayed in `/tmp/set100run/out/` on tony-dell).

## Reading

1. **The delta is not survivorship inflation — it is negative.**
   Widening 51→100 names *doubles* the backtest return (+183%→+372%).
   The SET50 number is not an artifact of the narrow universe; if
   anything the narrow-universe backtest *understates* what a
   SET100-mandate momentum basket would have done. More candidates →
   higher max momentum each month (selection breadth), plus a
   mid-cap momentum premium.

2. **But most of that extra return is illiquidity, not edge.**
   SET100 adds 49 names with median turnover ~77M THB/day vs SET50's
   ~227M. A full-history ≥50M THB/day floor collapses both results
   (SET50 +183%→+56%, SET100 +372%→+94%) — the momentum picks lean
   hard on historically thin names: JTS sat in top-10 **31.8%** of
   months at ~5M THB/day median turnover, KCE 31.8% at 18.5M, DELTA
   34.1% at 44M, HANA 27.3% at 32M, TFG 25% at 26M, STA 23.5% at 13M.
   Even the *SET50* +183% depends on names that were thin early in
   the window (full-hist floor drops BJC/CCET/KCE/BH/DELTA/MINT →
   +56%).

3. **Recent-liquidity view is kinder**: every SET50 name is >50M
   THB/day over 2024→ (min RATCH 76.6M); SET100 keeps 81 names ≥50M
   and still returns +273%. So part of the SET100 gain survives a
   "liquid today" gate — but the backtest traded those names *through*
   history when they may have been thinner. Neither floor is in the
   code; both are post-hoc sensitivity, not strategy rules.

4. **Residual survivorship remains unbounded.** Both universes are
   *current* constituents. Names delisted 2016→2026 (the actual
   losers momentum would have held through crashes) are absent from
   both runs — the true bias could still be large and is
   unobservable in this price data. The SET100 run narrows but does
   not close the bound. Point-in-time index membership history (SET
   publishes semi-annual review PDFs back years) plus a delisting-
   aware source (e.g. set.or.th delisted list) would be needed to
   truly bound it — flagged as follow-up, not done here.

## Verdict for OPS-2222

- The +183% SET50 momentum result is **not** explained away by
  narrow-universe survivorship — the wider universe does *better*.
- It IS substantially explained by **illiquid-name momentum**: with a
  full-history liquidity floor the same strategy returns ~+56–94%.
  Any live/paper interpretation should carry a liquidity gate and a
  capacity assumption before the edge is treated as real.
- SET100 momentum basket (+372% raw / +273% recent-liq) is the
  stronger *research* candidate but needs the same liquidity gate and
  an honest delisting-bias caveat before OOS promotion.

## Reproduce

```bash
# on tony-dell exec checkout (data lives there; data/ is gitignored)
cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
python3 live/fetch_set100_stocks.py            # -> data/set100_stocks/
.venv/bin/python live/set_factor_paper.py --from 2016-01-01 \
    --tag surv --score mom6 --stocks set50_stocks --bench set50.csv \
    --out /tmp/out
.venv/bin/python live/set_factor_paper.py --from 2016-01-01 \
    --tag surv --score mom6 --stocks set100_stocks --bench set100.csv \
    --out /tmp/out
.venv/bin/python research/universe_liquidity.py --data data \
    --stocks set100_stocks --start 2016-01-01
```
