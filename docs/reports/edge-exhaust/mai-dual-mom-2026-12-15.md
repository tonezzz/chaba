# MAI dual-momentum — edge-exhaust deep eval

Card: `edge-exhaust-mai-dual-mom` (OPS-2536) · Date: 2026-12-15
Machine-readable artifact: `mai-dual-mom-2026-12-15.json` (+ `-grid.csv`, 96 cells)
Code: `experiments/gold-thb-usd-causality/research/mai_dual_mom_edge_exhaust.py`
Data: `data/mai.csv` (MAI index EOD, 2002-09→2026-12-14) + `data/usd_thb.csv`
(2014-11→2026-12-14), both gitignored/local. Sim window **2015-06-02→2026-12-14**,
same `--from 2015-06-01` fresh-FLAT convention as the live ledger.

## Headline verdict: **needs-more-OOS**

The canonical rule reproduces **exactly** and its edge is real *relative*
performance — but it is **crisis-alpha / defense, not steady alpha**:

- **100% of net profit comes from one era (2020-23, +93%)**; 2015-19 flat
  (-0.5%), 2024-now **negative** (-8.8%) while MAI buy-hold lost -50%.
- Sharpe 0.63 **fails the deflated-Sharpe bar at every plausible trial
  count** — needs ~1.51 ann. at N=1,000, ~1.21 even at N=50 (has 0.63).
  PSR vs zero is 0.98: real, but not distinguishable from the best of
  ~1,000 scored variants.
- Purged walk-forward **destroys value**: trailing-5y parameter selection
  stitches to +53%/Sharpe 0.80 vs fixed canonical +62%/0.92 over the same
  OOS window, and the selected params went **flat (zero trades) for all of
  2023→2026** — the "edge" is one 2021-22 position, not a repeatable signal.
- What keeps it alive: it beat buy-hold in **every era** (BH: -52.8% /
  +32.9% / -50.0%), the THB filter is genuinely additive (+0.23 Sharpe),
  results survive 0.30%/side cost, and the live OOS book (`tag=oos`,
  started 2026-12-12) is the honest arbiter — revisit after ~6-12 months
  of forward data. Not promotable on in-sample evidence; not retirable
  while it keeps dodging a -50% tape.

## 1. Reproduction — EXACT, delta found

Faithful port of `live/set_paper_trade.py` run in-memory reproduces
`~/set-eval/paper/summary_insample.json` **field-for-field** (window,
54 BUY + 54 SELL events, +75.09%, Sharpe 0.63, maxDD -20.9%, BH -67.94%,
final FLAT/-0.89%) and `trades_insample.json` **event-for-event** (all
108 rows identical). No writes to `~/set-eval/paper/*`.

**The external re-implementation delta is the entry SMA gate.** Adding
`px >= sma200` to the entry condition yields **5 round-trips = 10 trade
events, +97.32%, Sharpe 0.76** — the reported "+97%/10 trades". Root cause:
the live rule (and the original `research/set_backtest.py` `D_dual_mom`,
line ~214) has **no entry-vs-trend filter** — it buys momentum whenever
`mom6m>0 & thb_mom6m<0` even below the 200dma. **50 of 54 canonical
entries occurred below sma200.** Exit/enter ordering is *not* the delta
(both use the same `if FLAT / elif LONG-exit` semantics; re-entry
happens the day after an exit in both).

Caution: the gated variant *looks* better in-sample (+97%/0.76) but it
is a **different, unregistered strategy** — 5 round-trips is even less
statistically meaningful. If pursued it needs its own registry entry and
OOS book, not a silent "fix" to the live rule.

## 2. Parameter surface (96 cells)

Grid: mom {63,126,189,252} × exit-SMA {100,150,200,none} × THB {on,off}
× cost {0.05,0.15,0.30}%/side. Sharpe range **-0.89 → +0.77**; canonical
(126/200/on/0.15) sits at the **95.8th percentile** — near the top *at
its cost tier*, not a spike:

| dimension | neighbors of canonical (Sharpe) | read |
|---|---|---|
| mom lookback | 63→0.03 · **126→0.63** · 189→0.50 · 252→0.30 | 126 is the local peak; 63 collapses — lookback-sensitive |
| exit SMA | 100→0.17 · 150→0.68 · **200→0.63** · none→-0.45 | small plateau 150-200; *no exit = buy-and-hold disaster* |
| THB filter | on→0.63 (+75.1%) · off→0.40 (+43.3%, 77 RT) | filter adds +0.23 Sharpe, halves trade count — real value |
| cost | 0.05→0.74 · **0.15→0.63** · 0.30→0.45 (+48.9%) | monotone, survives double cost |

Top cells are all `mom126 / thb on / low cost`; best Sharpe overall is
(126,150,on,0.05)=0.77. The edge needs the *structure* (6m momentum +
THB weak filter + trend exit) — removing any leg degrades it — but the
exact lookback is not magic (189 holds 0.50).

## 3. Era & regime splits (canonical params)

| era | strategy | MAI buy-hold | closed RT | win | Σ trade pnl |
|---|---|---|---|---|---|
| 2015-19 | **-0.53%** | -52.8% | 31 | 45% | -0.2% |
| 2020-23 | **+93.0%** | +32.9% | 11 | 64% | +93.4% |
| 2024-now | **-8.8%** | -50.0% | 12 | 17% | -9.2% |

Log-P&L shares: 2015-19 **-0.9%**, 2020-23 **+117%**, 2024-now **-16.5%**
(>100%/-ve because eras chain multiplicatively). Exposure: LONG 682/2806
days (~24%).

Regimes (share of total log equity P&L):
- **THB weak** (usd_thb > own sma200): 1,256d → **74.2%** of P&L,
  +3.31bp/day mean — the mechanism works as designed.
- THB strong: 1,484d → 25.8%, +0.97bp/day.
- Vol: high-regime 47.5% vs low-regime 52.5% of P&L — no vol dependence.

Read: this is a **defensive crisis-alpha** profile — flat-to-slightly-
negative equity while the index compounds -50% drawdowns, with one
speculative bull-era payout (2020-23). 2024+ is *not* flat-defensive —
it is mildly negative (12 RT, 17% win, whipsaw bleed) though still
vastly better than holding.

## 4. Purged walk-forward (trailing 5y → next 1y, roll)

Selection: argmax train-Sharpe over (mom × sma × thb) = 24 cells,
cost fixed at canonical 0.15%/side (cost is friction, not a choice —
including it degenerately picks the cheapest cell every year).
Stitched OOS 2021-01-01→2026-12-14, params switch each Jan 1, position
carries:

| year | selected (mom,sma,thb) | train SR | OOS ret |
|---|---|---|---|
| 2021 | 126,200,**off** | 0.25 | +72.2% |
| 2022 | 126,200,**off** | 1.20 | -11.0% |
| 2023 | 189,150,on | 1.37 | 0.0% |
| 2024 | 189,150,on | 1.37 | 0.0% |
| 2025 | 189,150,on | 1.37 | 0.0% |
| 2026 | 189,150,on | 1.30 | 0.0% |

- Stitched OOS: **+53.25%, Sharpe 0.80, maxDD -24.9%, 9 RT, win 11%**
- Fixed canonical, same window: **+62.18%, Sharpe 0.92, maxDD -20.9%**
- Canonical params **never selected** in 6 tries; selections churn
  (thb filter dropped 2021-22, re-added 2023+; mom drifted 126→189).
- Post-2022 selected params produced **zero trades through 2026** — the
  stitched +53% is essentially the single 2021-01→2022-06 position
  (+77% RT). Selection overfit is demonstrated, not just suspected.

## 5. Deflated-Sharpe context

Census (`multiple-testing-2026-12-15.{md,json}`, card BEN-2540): **N ≈
1,005 scored variants / ~2,124 runs** across all families. Recomputed
here on this session's equity: SR_ann 0.626, T=2,805d, skew -1.32,
kurt(Pearson) 24.1 — identical to the census row.

| N trials | E[max SR] | required SR (DSR≥0.95) | this strategy DSR |
|---|---|---|---|
| 50 | 0.68 | 1.21 | 0.43 |
| 500 | 0.92 | 1.45 | 0.17 |
| 1,000 | 0.98 | **1.51** | **0.13** |
| 2,000 | 1.03 | 1.57 | 0.09 |

**Sharpe 0.63 does not clear the bar at any plausible N** — even the
most charitable N=5 gives DSR≈0.81 (<0.95). MAI's fat tails (exkurt
~21) push its required bar *above* the generic table.

## 6. Verdict & recommendation

**needs-more-OOS** — do not promote on this evidence, do not retire yet.

For promotion: in-sample +75%/0.63 is the best survivor of the Wave-1
census, it is cost-robust, THB-filter-validated, and structurally
sensible (weak-THB regime carries 74% of P&L). Against: fails DSR at
any N, all profit from one era, 2024+ negative, walk-forward selection
finds nothing repeatable, and MAI is an index — not directly tradable
(execution mapping is a separate unresolved decision).

Concrete next steps (for the board, not this dispatch):
1. Let the live OOS book (`tag=oos`, running since 2026-12-12) accumulate
   ~6-12 months; pre-register the review date rather than eyeballing.
2. If the px≥sma200 entry-gated variant (+97%/0.76 IS) is ever
   considered, it is a **new candidate** — register it, give it its own
   OOS tag; do not patch the live rule silently.
3. The strategy's honest framing is "Thai-equity crash hedge with a
   bull-era kicker" — evaluate it as such (tail-risk overlay metrics:
   down-market capture, time-underwater) alongside the return metrics.

## Reproduce

```bash
cd experiments/gold-thb-usd-causality
# needs data/mai.csv + data/usd_thb.csv (gitignored; copy from the
# exec checkout ~/CascadeProjects/chaba/.../data/ on tony-dell)
<exec-checkout>/.venv/bin/python research/mai_dual_mom_edge_exhaust.py \
    --out ../../docs/reports/edge-exhaust/mai-dual-mom-2026-12-15.json
```

Read-only on `~/set-eval/paper/*` — the script imports the live module's
logic via a faithful in-memory port; it never writes ledgers.
