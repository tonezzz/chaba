# Dispatch outcome — edge-exhaust-candlestick-screen (MED-2551)

Card: `edge-exhaust-candlestick-screen` · Host: tony-dell · Date: 2026-12-15
Commit: `9119d7a2077` on `dispatch/25691215-170211-repo-chaba-tony-dell-data-tool`

## What I found

This card was already ~80% done by an earlier session today (comms at
14:46/15:50/16:51): the daily PIT screen ran twice (v1 pooled-Welch →
`~/set-eval/paper/candle_screen_2026-12-15.json`; v2 clustered_edge →
`candle_screen_clustered_2026-12-15.json`, code committed as
`experiments/trading-strategy-eval/clustered_edge.py`). **Gaps:** the
`set_intraday` 1h leg was never run, no IS/OOS under clustered
inference, and no report/registry record existed.

## What I did

1. **Tool inventory (task 1):** `scripts/candle-backtest.py` has 14
   simplified Nison patterns, reversal-only by construction (10-bar
   counter-trend momentum gate), and **no cost/fill model** — raw
   close[i]→close[i+h] returns. Screen applied the registry convention
   (0.15%/side ≈ 30bp RT, same as `session_intraday_baseline.py` and the
   live paper traders); close-to-close fills consistent with other
   evals.
2. **Wrote `experiments/trading-strategy-eval/candle_screen.py`** —
   consolidated two-leg screen reproducing the prior daily numbers
   exactly (validated cell-for-cell vs the v2 artifact) plus the new
   1h leg: top-30 liquid names by trailing median daily turnover,
   ~2y of 1h bars, momentum lookback scaled to ~10 sessions, entry at
   signal-bar close / exit at day-h close. Same inference stack:
   daily-collapsed edge + Newey-West h−1, IS/OOS split-half on per-day
   edge series, BH-FDR q=0.05 per leg.
3. **Ran both legs** (data from the tony-dell exec checkout — gitignored
   lab data): daily 287 symbols/42 cells; intraday 30 symbols/36 cells
   (piercing + dark_cloud_cover <30 signals on 1h).
4. **Verdict: screened-negative.** 0/78 cells direction-consistent
   after FDR+cost+IS/OOS. All 8 mechanical survivors are bearish labels
   with positive drift (anti-predictive continuation); best
   direction-consistent cells (`inverted_hammer` h1/h5) are significant
   but net-negative after 30bp. `evening_star|h20` — the 2026-12-08
   fact-check's sole positive — fails BH-FDR and flips IS→OOS.
5. **Recorded the negative result:** registry entry
   `candlestick-pattern-reversals` → `status: reject` with do-not-retest
   notes; trials counter 1005→1083 variants / 2124→2286 runs
   (`multiple_testing_census.py` signal-screens row + regenerated JSON +
   patched the census .md); report at
   `docs/reports/edge-exhaust/candlestick-screen-2026-12-15.{md,json}`;
   jobs trail `docs/ssot/jobs/experiments/2026-12-15-candlestick-pattern-screen.yml`;
   `tests/test_candle_screen.py` (14 tests, all pass).

## How to verify

- `python3 -m pytest tests/test_candle_screen.py` → 14 pass
- Report tables vs `docs/reports/edge-exhaust/candlestick-screen-2026-12-15.json`
- Reproduce: `python3 experiments/trading-strategy-eval/candle_screen.py --data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data --legs daily,intraday --out out.json` (needs the exec checkout's gitignored data dirs)
- Card comms carry the same summary; dispatcher moves card to review.

## Notes for the operator

- No survivors → no candidate registry entries or paper-book proposal
  (task 4 not triggered). The only directional hint — *inverted*
  bearish-label shapes = continuation — is momentum-family territory
  (stock-mom* already `dead`/`p-it-artifact`); noted in the registry
  entry rather than carded as new work since it's a different
  hypothesis from what this card scoped.
- Prior session's /tmp scripts (`/tmp/candle_screen*.py`) are superseded
  by the committed `candle_screen.py`; artifacts copied to
  `~/set-eval/paper/candle_screen_combined_2026-12-15.json` for lab
  consistency.

lessons:
- Dispatch cards can be re-queued after a partial session: always diff card comms vs deliverables first — here the screen ran but the intraday leg, report, and registry record were missing.
- candle-backtest.py detectors are reversal-only (10-bar counter-trend gate) and carry no cost model — cost/fill conventions live in the consumer, not the tool.
- clustered_edge.daily_collapsed_edge + Newey-West h-1 is the honest-inference standard for event screens; pooled Welch t-stats inflate ~sqrt(cluster) on overlapping signals (|t|>8 artifacts).
- Mechanical screen survivors need a direction check: bearish labels with positive drift are anti-predictive continuation, not alpha — check edge×label-direction before proposing registry candidates.
- strategy-registry.json mixes raw UTF-8 and \uXXXX escapes — surgical text edits beat json.dump round-trips (ensure_ascii reformats the whole file).
