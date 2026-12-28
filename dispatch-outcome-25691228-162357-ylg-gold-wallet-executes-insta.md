# Dispatch outcome — gold-limit-order-tranche-timing (OPS-3537)

## What changed / found

Built a reproducible gold tranche-timing study and wrote the advisory report.

- New script: `experiments/gold-thb-usd-causality/research/gold_tranche_timing.py`
  - Daily THB/BG mark = `xau_usd_ohlc × usd_thb × 0.4729`, 2015-01-02 → 2026-12-24, n=3,013.
  - Hourly mark = `gc_f_1h × thb_x_1h × 0.4729` on a complete hourly grid, 2024-12-09 → 2026-12-24 18:00 UTC, n=17,899.
  - Wait rule: buy at first later bar low ≤ ref×(1−d) within h bars, else buy at end-of-window close; `edge_bp` = expected acquisition saving vs buy-now.
  - Regimes: DXY 20d trend, `eval_steps.py` ACCUMULATE/HOLD/DISTRIBUTE bias, and `gold_dip_signal.jsonl` THB-leg dn_h5 trailing-score bins.
- Report: `docs/reports/gold-tranche-timing-2026-12-28.md`
- Machine-readable full grids: `docs/reports/gold-tranche-timing-2026-12-28.json` (182K, valid JSON)

Headline findings:

- Daily frontier: -0.5%/-1% waits fill often and show modest positive acquisition edge on the primary same-day-low proxy (5d: -0.5% 89% fill / +21bp; -1% 70% / +21bp). Deeper -2%/-3% are unattractive at 10-20d (edge ≈0 or negative).
- Hourly recent window agrees for short waits: 24h -0.5% 75%/+17bp, -1% 45%/+14bp; 120h≈5d still positive but weaker.
- Important caveat: edge is fragile to FX timing. If USDTHB does not dip with gold, daily 5d shallow edges drop to roughly breakeven/negative under FX-at-close or one-factor-min low proxies; hourly same-hour lows remain modestly positive through ~5d. Treat shallow staggering as discipline/risk management, not large alpha.
- Regime splits: DISTRIBUTE and dn_h5 top-decile are the only regimes where deeper -2% rungs look materially better; current read is ACCUMULATE/DXY-up with live dn_h5 score 0.43 (not fired), so the pilot should stay shallow.
- 5BG advisory in report: 2.0 BG now, 1.5 BG at -0.5% within 3d else buy, 1.5 BG at -1.0% within 5d else buy; trigger marks on ~58,631 THB/BG are ≈58,338 / 58,045 / 57,458 for -0.5%/-1%/-2%.

Spread treatment: measured YLG round-trip ≈0.12% (12bp). Because the same spread is paid whenever a tranche is eventually bought and sold, it cancels in the buy-now-vs-wait timing comparison; the report states this explicitly and uses ~12bp only as a materiality hurdle for unmeasured Paotang/app-vs-board friction.

Data note: the card pointed at `~/gold-eval/data`, but that folder lacks `xau_usd.csv`/`usd_thb.csv` and its `dxy_1d.csv` ends 2026-12-07. I used the shared lab tier `$DATA_DIR/gold-thb-usd-causality/data` for daily XAU/USDTHB OHLC and fresher DXY, plus `~/gold-eval/forecast/gold_dip_signal.jsonl` for dn_h5 regimes.

## How to verify

- Regenerate report + JSON:
  `python3 experiments/gold-thb-usd-causality/research/gold_tranche_timing.py`
  (uses `$DATA_DIR/gold-thb-usd-causality/data` and `~/gold-eval/forecast/gold_dip_signal.jsonl`)
- Validate JSON: `python3 -m json.tool docs/reports/gold-tranche-timing-2026-12-28.json >/dev/null`
- Sanity check: report tables show daily n=3013, hourly n=17899; JSON contains full horizon/offset/regime grids and FX-sensitivity variants.

## Spec coverage

spec_coverage:
  - item: "Adapt OPS-3339 limit-order study to gold using XAU/USDTHB/DXY + THB gold marks"
    status: done
    note: "Daily and hourly THB/BG marks built with 0.4729 purity factor; method section documents sources and the ~/gold-eval vs shared-tier mismatch."
  - item: "Compute fill-vs-wait frontier for staggered buys: P(price dips x% within h hours/days) by regime (DXY trend, bias state, dn_h5 score)"
    status: done
    note: "Frontier tables for daily trading-day and hourly clock-hour horizons; marginal regime splits for DXY trend, bias, dn_h5 bins; full grids in JSON."
  - item: "Deliverable: simple tranche-timing table for 5BG pilot/future buys — buy-now vs wait -0.5%/-1%/-2% expected-value comparison net of ~0.12%RT"
    status: done
    note: "Report has fill/edge/wait tables, candidate plan EV table, current-regime read, concrete 5BG tranche suggestion, and explicit spread-cancellation treatment."
  - item: "Output: docs/reports/ report + summary comms; advisory only"
    status: done
    note: "docs/reports/gold-tranche-timing-2026-12-28.{md,json} written; final card comms posted by this dispatch."

lessons:
  - "~/gold-eval/data is not the full gold-lab dataset: it lacks xau_usd/usd_thb and its dxy_1d cache ends 2026-12-07; use $DATA_DIR/gold-thb-usd-causality/data for daily OHLC/fresher DXY."
  - "THB-per-BG must use XAU × USDTHB × 0.4729 for YLGBGUSD 96.5% purity; 0.49/1.0 overstates spot-equivalent."
  - "XAU×USDTHB low is sensitive to FX timing: same-day-low proxies can overstate shallow dip-fill edge; always report an FX-at-close/one-factor-min sensitivity before recommending tranche rungs."
  - "When mapping daily regime features onto tz-aware hourly bars, tz_localize(None) the feature date or every regime split silently comes back empty."
