# Session/Intraday God baseline — SET H0 intraday research

2026-12-14 · card `trading-session-intraday-god-baseline` · program
`trading-strategy-evaluation-program` · script
`experiments/trading-strategy-eval/session_intraday_baseline.py` ·
machine output `session-intraday-baseline.json` · day panel
`session-intraday-day-panel.csv` (49,890 symbol-days).

**First honest intraday lane.** Data: `data/set_intraday` 1h archive
(Yahoo append-only collector on tony_dell), 106 symbols = ^SET/^SET50/
^SET100/^MAI/TDEX + 101 stocks, 2024-12-16 → 2026-12-14 (~480 trading
days). 15m (~2 months) and 5m (~1 month) exist but are too short for
standalone verdicts; used only as window-boundary sensitivity.

## Session model (explicit, set.or.th verified 2026-12-14)

ICT = UTC+7. Open auction ~09:55–10:00 → Trading I 10:00–12:30 →
intermission → pre-open II 13:30→T2 (~14:25–14:30) → Trading II
~14:30–16:30 → closing auction 16:30→T3 (16:35–16:40). Yahoo 1h bars
label by ICT period start; day features use bars 10/12/14/15/16 + the
16:30 auction print (full window definitions in the script docstring).
The `pm_open` proxy (open of the 14:00 bar) is conservative: a 15m
check shows prices drift ~−6bp into 14:30 on average, so honest
≥14:30 entry captures *more* than the 1h proxy, not less.

Costs: 0.15%/side registry convention → ~30bp same-day round trip.
This single number decides most verdicts below.

## Verdicts per hypothesis

| # | hypothesis | verdict | evidence |
|---|---|---|---|
| 1 | first-hour/session strength predicts afternoon | **REJECT** | am→pm daily-mean corr spearman 0.22 (index level) but per-symbol median r≈0.05; am-tercile→pm spread ≈9bp gross << 30bp cost. first1h even weaker (r≈0.14). |
| 2 | on strong-breadth days, buying morning weakness beats strength | **REJECT (direction inverted)** | morning *strong* names beat weak by +21bp/day (t=−2.8 day-level, 31 days). Weakness-buying earns +21bp gross but only ~breakeven net; strength-tilt is the surviving variant — see CAND-1. |
| 3 | after large morning jumps, continuation or fade? | **continuation, but REJECT as trade** | \|am_ret\|≥3%: pm continues sign(am) at +26bp/day gross (t=5.3, n=470d, both halves same sign). Fade loses −26bp. Net of 30bp RT ≈ −4bp — real effect, sub-cost at retail fees. |
| 4 | close strength predicts next open/day | **REJECT** | all close-time predictors ≈0 for next-day intraday (oc→next_oc r≈0.00). last1h→next_on spearman −0.22 (mild overnight fade hint), far sub-cost. |
| 5 | liquid SET100 vs neglect-liquidity names | **context, no flip** | neglect-tier (bottom turnover tercile, med ~46M THB/day vs ~892M liquid): worse intraday drift (oc −12.5bp vs −4.9bp/day) and stronger jump continuation (+22.6 vs +15.7bp gross) — but effective costs are also worse; no verdict changes. |
| 6 | global overnight direction (SPX/FTSE/Bovespa/MSCI EM) | **REJECT as intraday signal** | global composite tercile strongly orders the *overnight gap* (g_up +37bp vs g_down −24bp on_ret) — already priced at the open. am/pm conditioning inconsistent, |effects| ≤ ~10bp. Useful as regime covariate only. |
| 7 | same-day Oracle best case vs executable rules | **huge gap, no capture** | hindsight oracle (best of 6 long/short legs, flat allowed, net of cost): **+140bp/day mean, +102bp median, 95% hit**. Best simple rule: −2.7bp/day. Every executable rule tested loses to the 30bp RT cost. |

## What actually survived

**CAND-1 — breadth-conditioned afternoon momentum tilt** (the only
net-positive candidate): on days where ≥60–65% of covered stocks have
positive morning returns (knowable ~12:35 ICT, before the afternoon
session), buy the top-tercile morning winners at ~14:30, exit at
close.

- Evidence (1h, 2024-12→2026-12): strong-breadth days = 31 @0.65 /
  50 @0.60 / 74 @0.55. Top-tercile pm_ret +42bp gross (t=3.2 day-level,
  hit 74%), IS +53bp / OOS +30bp same sign; net of 30bp RT ≈ **+12bp
  per traded day** on ~16 days/year.
- Threshold sensitivity is smooth-positive 0.55–0.70, decays ≥0.75.
  Year split positive both years but decaying (2025 +57bp t=2.7,
  2026 +30bp t=1.9).
- 15m honest-entry check (38 days, 5 strong days): direction
  consistent (+26bp strong vs +14bp EW) — too short to confirm.
- Honest caveats: ~31–74 event days in 2 years; threshold and tercile
  cutoffs chosen on the same window (in-sample selection); edge is
  ~40% of gross consumed by cost; breadth uses the collector's
  101-name universe, not full-market breadth.
- **Verdict: INCUBATE for forward paper test** — needs 6–12 months of
  accumulated 15m/5m plus the forward `_market_summary.csv` breadth
  history (started 2026-12-14) before any promotion talk.

**CAND-2 (watch-list, not a candidate yet) — jump continuation**:
pm-session continuation after |morning move| ≥3% is statistically
solid (+26bp gross, t=5.3) but needs ≤~20bp round-trip execution to
survive — only plausible on liquid names with limit orders. Revisit
if a cheaper execution vehicle (SET50 futures/ETF, block) is assessed.

## Oracle vs rules (Q7 detail)

Per symbol-day the hindsight menu {long/short × open→close,
open→am_close, pm_open→close} nets +140bp/day mean — the theoretical
ceiling for single-day intraday trading in this universe. No tested
rule comes close: `long_oc_always` −38.7bp/day (confirms the known
negative intraday drift from the overnight-decomp study), pm momentum
−21bp, pm fade −38.9bp, jump-fade −2.7bp, close-momentum-next-day
−7.9bp (all day-level t significant *negative*). The Oracle's edge is
concentrated in picking the right leg per name per day — exactly the
part no simple rule replicates. Treat +140bp as a teacher bound, not a
forecast.

## Multiple-testing honesty

7 questions × ~4–8 variants ≈ 40 cells. Headline claims require
split-half sign agreement AND day-level |t|≥2 (symbol-days on one
date are cross-correlated; pooled t-stats are anti-conservative and
are reported only as secondary). CAND-1 is the single survivor;
everything else is reject-or-context. The whole 2-year window is
itself post-hoc research — "incubate" means forward paper evidence,
not deployment.

## Caveats

- **Survivorship**: universe = latest-known SET100 PIT members + JTS;
  delisted names absent → levels approximate, selection effects
  optimistic.
- **pm_open proxy**: open of the 14:00 ICT 1h bar approximates the
  ~14:30 afternoon open; 15m check shows the proxy is conservative
  (~6bp understatement), not flattering.
- **Cost model**: flat 30bp RT. Neglect-tier names realistically pay
  more (spread+impact); liquid names with limit orders possibly less.
  Verdicts near the boundary (Q3, CAND-1) are cost-sensitive.
- **Volume**: index series have volume=0; stock volume used only for
  turnover classification, not signal.
- **15m/5m depth**: 2mo/1mo — forward accumulation continues daily;
  treat fine-granularity conclusions as provisional.

## What additional forward intraday history is needed

1. **6–12 months of 15m/5m bars** (accumulating now) to re-test CAND-1
   and CAND-2 at honest 14:30 entries with adequate event counts.
2. **Full-market breadth** — `_market_summary.csv` history (started
   2026-12-14) or a proper advance/decline series; current breadth is
   the 101-name collector universe.
3. **Real cost data** — bid/ask spreads or at least quote snapshots
   (`_quote_snapshots.csv` accumulating) to replace the flat 30bp RT
   assumption per liquidity tier.
4. **Survivorship-free prices** for delisted/suspended names if a
   PIT-native liquidity basket is ever revived.
5. **Execution-vehicle study** — SET50 futures/ETF intraday cost vs
   stock-level trading, decisive for whether sub-30bp RT strategies
   (Q3 continuation, CAND-1) are harvestable at all.

## Reproduce

```bash
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/session_intraday_baseline.py \
  --data experiments/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval \
  --panel-csv docs/reports/trading-strategy-eval/session-intraday-day-panel.csv
```

First run without `--panel-csv` rebuilds the day panel from the 1h
bars (~5 min); afterwards the panel CSV makes reruns ~30 s. Global
overnight inputs (`us_spx/ftse/bovespa/msci_em/msci_world.csv`) are
gitignored data artifacts fetched by
`live/fetch_global_indexes_wave2.py`.
