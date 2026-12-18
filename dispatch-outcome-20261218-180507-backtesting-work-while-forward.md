# Dispatch outcome — god-survivor-stress-test-batch (2026-12-18)

## What changed

- `docs/reports/god-survivor-stress-2026-12-18.md` — the report (new).
- `docs/reports/god-survivor-stress-2026-12-18/` — 13 JSON/CSV
  artifacts (a1 gate honesty + monthly, a2 borrow realism + 5 replay
  ledgers, a3 VI sensitivity + quarterly returns, a4 correlation +
  quarterly panel, summary).
- `experiments/gold-thb-usd-causality/research/god_survivor_stress.py`
  — the eval script (new; reuses set_sector_rotation /
  set_ls_short_coverage / set_sector_ls conventions).
- `experiments/gold-thb-usd-causality/research/set_ssf_kasikorn_2026-12-18.txt`
  — TFEX SSF underlying list snapshot (committed earlier this session).
- Commit `1ba493b9aaf` on `dispatch/20261218-180507-backtesting-work-while-forward`.
  No push, no registry edits, no card-file edits (board-api comms only).

## Result

All four stress analyses completed; each ends in a one-line verdict:

- **A1 sector-mom12 gate honesty — fragile (gate) / robust (signal).**
  regime6m gate uplift inconsistent under fold-wise evaluation: 3/6
  folds positive, mean +0.03 Sharpe, worst fold −0.83 (2020-05→2023-08);
  mean monthly uplift −0.083% (t=−0.28, ns). Full-sample gate "win"
  (+358.7%/0.55 vs ungated +329.4%/0.44) is regime luck, not skill.
  The momentum signal itself is robust: ungated Sharpe 0.37–0.59 across
  all 9 lookback(9/12/18m)×bucket(tercile/quintile) cells, all beat
  SET-BH/EW baselines. Matches registry's existing "ungated is the
  cleaner claim" note — no status change.
- **A2 sector-mom12-ls borrow realism — fragile → parity.** Breakeven
  on the committed v2 ledger: Sharpe 0 at ~14.5%/yr borrow, LO-parity
  0.55 at ~3.0%/yr — actual 3.5% quote already gives 0.53. Constrained
  replay (SBL 186 ∪ SSF 124 = 191 borrowable names, same-sector EW
  substitution per DECIDED expression): net Sharpe 0.50 (drop) /
  0.36–0.37 (redistribute) vs unconstrained 0.53 — inventory mask costs
  ~0.03 Sharpe. SSF fill-ins add only 5 net-new names (decorative for
  this basket). Confirms v2's "Sharpe wash vs LO, better DD" verdict;
  registry stays candidate — forward ledger is the arbiter.
- **A3 vi-quality-value — insufficient-data.** 18 quarterly obs (last
  stub); PIT-leg Sharpe 0.09 vs rank-scorer 0.48 and current80 0.70 —
  universe/scorer sensitivity exceeds the effect. All profit is 2026
  YTD; no single-period dependence (LOO range −18.7%→+25.8%) but the
  edge is thin everywhere. Sector concentration is the real risk:
  ENERG+PROP+TRANS = 65% of selection slots.
- **A4 survivor correlation — directional.** Monthly (n=138):
  sm↔LS 0.47, sm↔MAI 0.19, LS↔MAI −0.16. Quarterly (n=18): sm↔LS
  0.75, sm↔VI 0.53, MAI↔VI −0.43. mom12 and mom12-ls are the same bet
  in two packages; MAI is the only true diversifier. Naive 4-way EW
  Sharpe ~0.06 on the common window — diversification halves DD but
  there was little return to diversify.

Registry `status_reason` fields: **unchanged** — every verdict
confirms an existing field; the LS borrow-constraint result is
confirmatory, flagged on the card instead of edited (per card spec).

## How to verify

```
cd experiments/gold-thb-usd-causality
.venv/bin/python research/god_survivor_stress.py \
    --data data --out ../../docs/reports/god-survivor-stress-2026-12-18
```

~12s end-to-end. Gated mom12 tercile reproduces the live ledger exactly
(+358.72%/Sharpe 0.55/maxDD −44.1%). Caveat: lab `data/` is gitignored
and lives only on tony-dell — rsync it in first (see
`docs/reports/set-sector-ls-v2-2026-12-18.md` §Reproduce). Panels run
through 2026-12-17 (3 days past canonical evals).

## lessons:

- `ledger_sector_*.csv` `port_ret_mo` is GROSS — net returns live in
  the `eq` column; use `eq.pct_change()` for correlation/return work
  (+57pp cumulative difference over 239 months otherwise).
- Borrowable-name lists in `research/set_*_*.txt` carry `#` comment
  headers — `set_daily_gainer_v2.load_sbl_symbols()` strips them;
  naive line parsing inflates counts (135 vs real 124).
- Snapshot borrow lists are NOT PIT: treating them as always-borrowable
  is an optimistic bound — say so in the artifact meta.
- VI book `to` stamps can be first-trading-day-of-quarter; label the
  PRIOR quarter when day<=7 or you get duplicate/mislabeled quarter
  ends.
- pandas `Series.to_period` fails on a DatetimeIndex in this env —
  wrap with `pd.PeriodIndex(np.asarray(idx), freq="Q")`.
