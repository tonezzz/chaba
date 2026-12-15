# Dispatch outcome — god-mean-reversion (attempt 2)

## Result

**Mean-Reversion God evaluated under the full standard contract → verdict: REJECT (registry status `dead`).**

All five variants of the card-spec z-score fade lose money over
2016-01-04 → 2026-12-14 on the true PIT universe, net of ~30bp RT cost —
and lose even *gross* (mean episode return -0.90% before costs). SET100
buy-hold made +19.5% over the same window.

| variant | total_ret% | CAGR% | Sharpe | maxDD% | episodes |
|---|---|---|---|---|---|
| mr-z-sym (spec) | -77.64 | -12.79 | -0.63 | -81.32 | 922 |
| mr-z-sym-h (+Hurst<0.45) | -48.76 | -5.93 | -0.42 | -56.80 | 606 |
| mr-z-long | -63.67 | -8.84 | -0.41 | -76.32 | 790 |
| mr-z-long-h | -32.56 | -3.54 | -0.27 | -45.61 | 325 |
| mr-z-sym-w63 | -75.39 | -12.03 | -0.60 | -77.92 | 918 |

FX/XAU sensitivity also negative (USD/THB -3.7%, XAU -4.8% total).

## What was delivered

- `experiments/trading-strategy-eval/mean_reversion_eval.py` — new eval
  engine: PIT membership masks (members_on + 45d liveness), per-series
  ADF/OU-half-life trust gate (281/290 series trusted, median HL 30.8d),
  adaptive-window z panels, minimal R/S Hurst gate, daily portfolio sim
  at 0.15%/side, per-episode + canonical basket-position Oracle capture,
  volume-climax/side overlays, FX/XAU sensitivity.
- `docs/reports/trading-strategy-eval/mean-reversion/` — scorecard.json
  (schema-conformant, def hash e4570000fa315ece), scorecard.md,
  mean-reversion-eval.json, series-diagnostics.csv (290 rows), 5 ledger
  CSVs, episodes-detail.csv (3,561 rows), oracle-episodes.csv,
  canonical basket-position lots/paths/episodes (790 long-only episodes).
- `experiments/trading-strategy-eval/strategy-registry.json` —
  mean-reversion moved from `deferred_or_reference` to `strategies` with
  status `dead` + full evidence/execution_notes.
- Wiki `Reports:Trading-Strategy-Evaluation-Program` — Gate 6 section
  added (revid 1755); this edit also restored page content from revid
  1660 over the blank-page incident at head (revid 1664).

## Key findings

- Trust diagnostics pass cleanly (283/290 ADF-dev pass@5%, 287 κ>0) — the
  rejection is economic, not a data/trust artifact.
- Win rate ~55% but negative skew: stop-loss tails (|z|>3.5) overwhelm
  median +1.5% target exits. Costs deepen but do not cause the loss.
- Variant (b) Engle-Granger pairs not triggered — universe (a) produced
  3,561 episodes, far from thin.
- Volume-climax≥3x bucket least-bad (-0.76% mean net) — only directional
  hint worth carrying forward.
- Hurst gate (minimal R/S on 126d **log-returns**) blocks ~98% of signals;
  gated variants still lose. Note: R/S must run on returns — on price
  levels it double-integrates and saturates ~1.0 (bug found + fixed).

## How to verify

- `docs/reports/trading-strategy-eval/mean-reversion/scorecard.md` —
  full writeup; `scorecard.json` validates against scorecard-schema
  required fields.
- Registry: `experiments/trading-strategy-eval/strategy-registry.json`
  → strategies["mean-reversion"].status == "dead".
- Wiki page shows Gate 6 section.
- Reproduce on tony-dell: `~/set-eval/mean-reversion/` —
  `mean_reversion_eval.py --data <gold data> --out <out> --jobs 6
  --reuse-stats out/full/series-diagnostics.csv` (~4 min with stats
  reuse; ~40 min cold).

## Notes for next time

- tony-dell was at load ~55; the 6-worker ADF pool still completed
  Phase A in ~35 min. `--reuse-stats` makes reruns ~4 min.
- First full run crashed at the final overlay step (pandas join column
  overlap on vol_ratio_entry + None→NaN poisoning in oracle aggregates);
  fixed, hardened with early artifact dumps + best-effort post-processing.

lessons:
- R/S Hurst must be computed on log-returns, not price levels — levels double-integrate and the estimator saturates near H~1.0, silently blocking every trade under an H<0.45 gate.
- pandas DataFrame→to_dict("records") round-trips turn None into NaN; `e.get(k) is not None` filters stop working — use pd.notna or group raw dicts for oracle aggregates.
- `df.join(m, on=key)` raises "columns overlap" when both frames share a non-key column — check before joining redundant lookup columns.
- tony-dell exec checkout runs survived load ~55 fine, but a crashed-at-the-end run loses in-memory results — dump per-episode/per-variant CSVs immediately after each sim, before post-processing.
- MediaWiki page head can be a blank-page incident revision — always verify fetched wikitext is non-empty and find the last good revid before editing (board-api /wiki/page does full-page writes, no baserevid guard).
