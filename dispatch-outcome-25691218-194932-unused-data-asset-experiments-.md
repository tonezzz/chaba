# Dispatch outcome — foreign-flow-signal-on-set (OPS-2625)

## What was done

Ran the deferred index-level/monthly-alignment piece of the SET
foreign-flow study. Two sibling cards already covered the
cross-sectional sector-basket angle earlier today
(`docs/reports/set-foreign-flow-2026-12-18.md`,
`set-foreign-flow-rotation-2026-12-18.md`); this card's distinct asks
were absolute index returns, lead-lag direction, decile thresholds,
regime6m-gate interaction, and a veto-overlay spec on sector-mom12.

Copied needed gitignored lab data into the worktree
(`set-foreign-trade.csv`, `set-investor-type-wayback*`, `set.csv`,
`set50.csv`, `set100.csv`, and the sector-mom12 paper ledger from
`~/set-eval/paper/`). Wrote
`experiments/gold-thb-usd-causality/research/set_foreign_flow_index.py`
(bootstrap B=300 circular flow-shift placebos) and ran it.

## Findings

- **Index-level timing: NULL, confirmed harder.** corr(flow, index
  return) = 0.51–0.58 contemporaneous, ≤0.42 chasing at k<0; forward
  k=+1..+3 correlations (≤0.12) are fully explained by return
  autocorrelation — incremental OLS `ret~ret_lags+flow` leaves
  |t|≤1.5 on SET/SET50/SET100. Flow does NOT lead returns.
- **Thresholds/deciles: NULL.** 24 cells; best pub-lag cell
  (SET100×mom3) is non-monotone → discounted; rest p_beat 0.09–0.50.
- **regime6m×flow:** SET-only interaction (flow helps in down regimes)
  that does not replicate on SET50/SET100 → suggestive, and unusable by
  the gated book anyway (already flat in down regimes).
- **Veto overlay on the real sector-mom12 ledger: candidate YES.**
  Flat when knowable month M−1 `net_int ≤ 0`: total 3.58→3.98×,
  Sharpe 0.548→0.711, maxDD −44%→−25%, shifted-flow placebo p<0.003,
  holds pre/post-2017, incremental to price momentum (2×2 within
  trail3 states). Spec'd as **paper variant** `--flow-veto netint`,
  not live — in-sample on the regime6m-selected window.
- **Investor-type wayback:** confirmed unusable (28 daily rows + 5
  summary dates, 2022-05→2023-03); consistent with sibling audit.

## Deliverables

- `docs/reports/set-foreign-flow-index-timing-2026-12-18.{md,json}`
- `experiments/gold-thb-usd-causality/research/set_foreign_flow_index.py`
- `docs/ssot/jobs/lab/2026-12-18-set-foreign-flow-index-timing.yml`
- `docs/ssot/idea-register.yml` — second finding on `set-foreign-flow`
- Follow-up card filed: **OPS-0145** `set-sector-mom12-flow-veto-paper-variant-ac91dd`
  (implement `--flow-veto` + monthly flow data feed decision)
- Committed on `dispatch/25691218-194932-unused-data-asset-experiments-`
  (ea067864485); not pushed.

## Verify

`cd experiments/gold-thb-usd-causality && python3
research/set_foreign_flow_index.py --boot 300 --seed 11` — requires the
gitignored data files copied from the live checkout (see script
docstring). Outputs land in `data/set_flow_*.csv|json`.

lessons:
- Sibling dispatches may already cover part of an "unused data asset" card — check `docs/reports/` + idea-register `cards:` lists first; the remaining gap (here: index-level timing + ledger overlay) is often smaller than the card text suggests.
- `~/set-eval/paper/ledger_sector_*.csv` on tony-dell is readable from dispatch worktrees and gives the real regime6m-gated monthly ledger — counterfactual overlays can be scored without rerunning the PIT sector machinery.
- Publication-lag alignment matters twice: flow month t is knowable at end of t+1 (earns t+2), and the ledger's knowable flow at month-end M is month M-1 — getting this wrong flatters every flow signal.
- Univariate forward correlations of persistent monthly flows can be entirely return-autocorrelation artifacts — always run the incremental OLS controlling recent returns before claiming lead.
