# Dispatch outcome — hurst-regime-detector (OPS-2476)

Attempt 3 (prior two died on provider rate-limit exits, not code). Built
the rolling Hurst regime detector and ran the full gate evaluation.

## What changed (commit 7a3067031f4 on dispatch branch)

- `experiments/trading-strategy-eval/hurst.py` — rolling Hurst exponent
  on log returns, R/S + DFA estimators, 0.45/0.55 regime labels,
  CLI emitting per-date H CSVs.
- `experiments/trading-strategy-eval/hurst_eval.py` — descriptive stats,
  ex-post gate reconstruction, label-persistence/latency metrics.
- `experiments/trading-strategy-eval/README.md` — file list updated.
- `docs/reports/trading-strategy-eval/hurst-regime-2026-12-15.md` +
  `hurst-regime-w{126,252}-2026-12-15.json` — full report + data.

## Result — verdict: useful-descriptor-only (NOT adopted as gate)

- sector-mom12: every pure H gate loses to the existing regime6m gate
  at both windows (best H cell +176%/0.37 vs regime6m +358%/0.55 @w252);
  the w126 OR-combo improvement flips sign at w252 → rejected.
- MAI dual-mom: all W=126 overlays lose; the single positive cell
  `h_dfa(mai,w252)>=0.45` veto gives +102.8%/Sharpe 0.91/maxDD -13.2%
  vs base +75.1%/0.63/-20.9% and wins both half-splits — but the same
  gate at W=126 reverses (-7.8% H1), so it is window-fragile and
  in-sample-selected (~18 cells). Flagged in the report as a holdout
  candidate; no registry/wiki promotion.
- Descriptive: H labels are noisy — median regime spell 2-6d, 20-74
  transitions/yr, label matches its 21d-ago self only ~50-63%.
- Calibration finding: R/S-on-returns is upward-biased ~+0.08-0.12 at
  W<=252 (reads ~0.58-0.61 on pure noise); DFA is calibrated (~0.49).
  Handed off to god-mean-reversion card (still in-flight): use DFA.
- Latency: extra-lag decay on the one positive cell is flat-to-better
  out to +63d — the signal is a slow tilt, not timing; label noise
  (short spells) is the real limitation.

## Verification

- Ex-post gate reconstruction validated: regime6m replay matches the
  live gated sector ledger eq to 5e-6; MAI rebuild matches scorecard
  (+75.1%/4.98%/0.63/-20.9%, max rel err 9e-5).
- Reproduce: commands in the report MD; needs gitignored index CSVs
  (copied from tony-dell) + `set_pit_stocks` for the ungated ledger.

## Notes for merge-sweep

- Data inputs (index CSVs, set_pit_stocks, H series, ungated ledger)
  live in gitignored `data/` dirs — only code + report committed.
- No card YAML edited; final comms posted to the card.

lessons:
- Dispatch worktrees lack gitignored lab data (set50/set100/mai index CSVs, set_pit_stocks); copy from tony-dell `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/` via scp/tar — works fine over tailscale.
- sector-mom12 ungated monthly ledger regenerates via `live/set_sector_paper.py` without `--regime6m` (needs set_pit_stocks + set_pit_sectors.csv + set_constituents_pit.csv + set.csv); ex-post gating on `port_ret_mo`+`turnover` reproduces the gated ledger to ~1e-6.
- ledger_mai-dual-momentum.csv convention: `pos` at date t is entered at close t and earns t→t+1; costs booked on the action date; rebuild eq as `earn=(pos_{t-1}?mkt:0) - 0.0015*(pos_t!=pos_{t-1})`.
- R/S Hurst on daily returns is badly upward-biased (~+0.1) at windows <=252; DFA is calibrated — don't trust R/S regime labels at these sizes.
- perf_stats on equity slices must re-base (eq/eq[0]) before computing sub-period returns.
