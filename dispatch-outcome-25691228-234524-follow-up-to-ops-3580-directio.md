# Dispatch outcome — set-pos-range-conditioned-backtest-b74800 (OPS-3582)

## What happened

The core backtest was already merged via PR #479 (squash `9960a4b7cd4`,
includes `research/set_posrange_backtest.py` + report). This dispatch
closed the remaining spec gaps: the report lacked net
CAGR/Sharpe/excess-vs-SET/turnover, the literal `vol_z>=3` variant, the
absolute `pos_range>=0.9/<=0.1` thresholds, and the illiquid-name kill
check; the header also mislabeled cost as "0bp RT" (net numbers were
already correctly 30bp).

Extended `set_posrange_backtest.py` (+318 lines) and regenerated
`experiments/gold-thb-usd-causality/docs/reports/trading-strategy-eval/pos-range-backtest-2026-12-28.md`
+ local `set_posrange_backtest.json` (untracked, same convention as the
other experiment-root JSON artifacts). Commit `92ae58f1738` on
`dispatch/25691228-234524-follow-up-to-ops-3580-directio`.

## Result — kill criteria FIRED (honest NULL, now fully documented)

- Universe: 146 liquid names (top-half median $vol, cut 21.1M THB);
  entry next open, exit open+5d (vol fade +10d), 30bp RT.
- Event study: every variant net-negative. Best = long_mom20_rev
  -11.7bp/trade; long_hi_posrange -24.3bp (gross +5.7 vs +20.2bp
  unconditional baseline); short_lo -55bp; LS decile spread -55.7bp;
  fade_volz_ge3 -175bp (high-volume names OUTPERFORM — fade loses).
- Portfolio overlay (daily equal-weight book, open-to-open marks,
  cash earns 0, cost amortized): all CAGRs negative — long_hi -12.3%,
  short_lo -29.2%, LS deciles -19.3%/yr (Sharpe -5.59, steady bleed),
  fade_volz_ge3 -30.9%. SET buy-and-hold same window: +4.3% CAGR,
  Sharpe 0.31. Excess vs SET -9.6% to -46.3%/yr across variants.
- Turnover: e.g. long_hi ~3,886 trades/yr, ~77 avg concurrent positions,
  100% active days — cost drag ~6bp/day while invested.
- Illiquid-half check: long_hi gross +38.5bp/net +8.5bp (t=+0.75) —
  edge is *larger* in less-liquid names but still statistically zero
  and below real illiquid spreads → 'confined to illiquid' criterion
  also applies.
- Conclusion unchanged: OPS-3580 scan ICs were overnight/bid-ask-bounce
  microstructure, not harvestable daily alpha. Advisory only.

## Verification

- Re-run: `experiments/gold-thb-usd-causality/.venv` python
  (`~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python`
  — system python3 lacks sklearn, which `set_jump_hazard` imports via
  `jump_hazard`):
  `python research/set_posrange_backtest.py --data $DATA_DIR/gold-thb-usd-causality/data --out-json set_posrange_backtest.json --out-md docs/reports/trading-strategy-eval/pos-range-backtest-2026-12-28.md`
- Report tables: event study, portfolio overlay, per-year (trade bp +
  portfolio %), illiquid check, verdict — all in the .md.

## spec_coverage

- item: "universe = liquid half by median dollar volume"
  status: done
  note: 146 names, top-half median $vol (21.1M THB cut); illiquid half also tested
- item: "signal = pos_range >= 0.9 LONG and/or <= 0.1 SHORT"
  status: done
  note: per-day cross-sectional deciles + literal absolute >=0.9/<=0.1 variants, both directions + LS spread
- item: "enter NEXT OPEN, hold 5 trading days"
  status: done
  note: open[t+1] entry, open[t+1+5] exit; vol fade uses +10d per scan spec
- item: "30bp RT cost"
  status: done
  note: applied per-trade in event study and amortized daily in book; header bug fixed
- item: "report net CAGR/Sharpe/excess vs SET, per-year breakdown, turnover"
  status: done
  note: portfolio overlay table (CAGR/Sharpe/vol/maxDD/excess-ann/exSharpe/trades-yr/avg-pos/active%) + per-year portfolio returns + SET benchmark row
- item: "vol_z>=3 fade-short variant"
  status: done
  note: fade_volz_ge3 added (literal >=3, H=10): gross -145bp, net -175bp/trade
- item: "kill criteria: net edge < cost or confined to illiquid names"
  status: done
  note: fired on both prongs — all variants net-negative; illiquid check shows edge not tradable there either
- item: "deliverable docs/reports/trading-strategy-eval/pos-range-backtest-2026-12-XX.md"
  status: done
  note: landed at experiments/gold-thb-usd-causality/docs/reports/trading-strategy-eval/pos-range-backtest-2026-12-28.md (experiment-relative convention, same as sibling set-direction-features report)
- item: "advisory only — no live wiring"
  status: done
  note: research script + report only; no units/config touched

## lessons

- Experiment-root `*.json` result artifacts in gold-thb-usd-causality are untracked local files — don't commit them; only .py + .md reports are tracked.
- `set_posrange_backtest.py` needs the experiment venv (sklearn via jump_hazard import); system python3 fails at import.
- `$DATA_DIR/gold-thb-usd-causality/data` has set.csv + set_pit_stocks (295 panels) but NOT set50_factsheets — fine for price-only studies.
- bp formatting bug class: `COST_RT * 100` prints "0bp" for 30bp — use `* 1e4` for bp.
