# Dispatch outcome — jump_hazard --leg thb Thai-side macro features (OPS-2684)

Card: `gold-thb-usd-thb-leg-hazard-model-lacks-ee74b8`
Branch: `dispatch/20261219-171126-jump-hazard-leg-thb-feature-se`

## What changed

- `experiments/gold-thb-usd-causality/live/fetch_bot_macro.py` — new
  `policy` leg: scrapes the hash-suffixed .xlsx link off BOT's
  policy-interest-rate page, parses the MPC decision table with
  stdlib zipfile+regex (job runs system python3 — no openpyxl) →
  `data/bot_policy_rate.csv` (205 decisions 2000-05-23→2026-10-28,
  verified cell-for-cell vs the committed reference CSV) +
  `bot_policy_rate_mpc.xlsx` raw. Runs inside the existing daily
  `set-market-expansion` job — no unit change; `ssot.jobs.yml` note
  updated.
- `experiments/gold-thb-usd-causality/research/jump_hazard.py` —
  `--thai-macro` flag (thb leg only) + 4 PIT-lagged loaders +
  variant sets `AB_thb_combined_thaim` (all) /
  `AB_thb_combined_thaim_rate` (ablation): bot_rate step,
  bot_rate_d126, us_th_diff (EFFR−BOT), us_th_diff_d20, th10y +
  th10y_d63 (BTWS rid223 monthly, +4mo lag), setflow net_int/mom3/
  fz12/fz24 (+2mo pub lag, flow_study defs). `FEATURE_SETS` untouched;
  same `--tag` isolation as `--macro`.
- `docs/reports/usd-thb-deep-legs-2026-12-19.md` — full report.
- `docs/ssot/jobs/lab/2026-12-19-thb-macro-hazard-features.yml` —
  decision trail.
- Tracked data appends: `usd_thb.csv`, `usd_eur.csv`, `xau_usd.csv`
  +6 rows through 2026-12-18 (tier copies; xau_usd.csv normalized
  CRLF→LF so the diff is a clean append).

## Result

Leg decomposition verified: EFFR 3.63→4.14 vs BOT 3× Hold @1.00%
(2026-06-24/08-26/10-28), US–TH policy gap 2.63→3.14, SET net
−66.5B THB Aug–Nov (card said >17B — actual larger), XAUUSD −21.5%.

Eval (`--leg thb --label up --thai-macro --tag thaim`, LR+HGB,
same-run controls): top-decile lift h1/h5 — LR control
3.262/3.111 vs +thaim_rate 3.313/2.982 vs +thaim 3.058/2.818;
HGB control 3.874/3.310 vs +thaim_rate 3.721/3.122 vs +thaim
3.619/3.029. Brier worse for both variants in all four cells.
Same honest-negative shape as the DXY verdict — univariate
EVT/EMP (4.76/4.00) dominate every feature set; daily jump labels
are vol-saturated. Thai macro does NOT improve pooled-OOS lift;
recommend NOT promoting `*_thaim*` into production FEATURE_SETS.
Durable win = the collector infra + re-runnable variant path.
Report JSON `jump_hazard_report_thb_up_thaim.json` carries all 16
models (lr+hgb+evt+emp) after a manual merge — the script
overwrites the report per run (only primary_choice is sticky).

## How to verify

```
cd experiments/gold-thb-usd-causality
.venv/bin/python live/fetch_bot_macro.py --only policy --dry-run
.venv/bin/python research/jump_hazard.py --leg thb --label up \
    --thai-macro --tag thaim --sets AB_thb_combined,AB_thb_combined_thaim
```
Report: `docs/reports/usd-thb-deep-legs-2026-12-19.md`

lessons:
- jump_hazard report JSON is fully overwritten per run (only
  primary_choice is sticky) — back up the report between --models
  passes or results are lost.
- BOT policy-interest-rate XLSX URL is hash-suffixed and changes on
  every BOT update — scrape the page HTML for the live href; stdlib
  zipfile+regex parses it fine (no openpyxl on system python3).
- BTWS rid223 is ~17 months stale (ends 2025-07), not ~4 — Thai 10y
  ffill is flat since ~2025-11; fresher source still open.
- Data-tier xau_usd.csv is CRLF — normalize before committing or the
  diff is a whole-file rewrite.
- FRED fredgraph.csv times out (~3min/series) for stale-cache series
  (DTWEXBGS, STLFSI4) on idc02 — expect a ~7min stall per run start.
