# USD/THB deep legs — Thai-side macro features for `jump_hazard --leg thb` (OPS-2684)

Card: `gold-thb-usd-thb-leg-hazard-model-lacks-ee74b8`
Date: 2026-12-19 · Dispatch: dispatch-wt-20261219-171126-jump-hazard-leg-thb-feature-se
Research-only — production series (`jump_hazard_thb_*`) untouched;
variant outputs live under the `thb_up_thaim` tag on the dispatch
worktree (idc02). Same eval will reproduce on tony-dell once the data
files below exist there (the daily `set-market-expansion` job writes
them after merge).

## The leg that exposed the gap

2026-08-21 → 2026-12-18 USD/THB +4.65% (32.67 → 34.19, verified on
`data/usd_thb.csv`). Decomposition, all verified against local series:

| driver | evidence |
|---|---|
| Fed hiking | EFFR 3.63 → 4.14 (`fred_EFFR.csv`) |
| BOT pinned | 3 consecutive MPC Holds at 1.00% — 2026-06-24, 08-26, 10-28 (`bot_policy_rate.csv`) |
| US–TH policy gap | widened 2.63 → 3.14 through the leg |
| SET foreign exodus | net sell −66.5B THB Aug–Nov (Aug −24.6B, Sep −26.3B, Oct −6.6B, Nov −9.0B; `set-foreign-trade.csv`) — larger than the card's ">17B" |
| Risk-off | MSCI EM −14.6% (card figure; no local series) |
| Gold itself | XAUUSD −21.5% same window (4680.6 → 3675.1) — XAU/THB fell ~−17% because the USD gold crash dwarfed the baht depreciation |

None of these were features: the thb leg had USDTHB price/vol only.
The hazard label is on XAU/THB, so baht-side macro is a legitimate
feature family — this card adds it.

## What was added

### Collector — `live/fetch_bot_macro.py` third leg (`--only policy`)

BOT publishes the MPC decision table as a hash-suffixed `.xlsx` on the
policy-interest-rate page (link changes on every BOT update, so the
page HTML is scraped for the live href). Stdlib-only parse
(`zipfile`+regex — the job runs under system `python3`, no openpyxl):
`xl/sharedStrings.xml` + `xl/worksheets/sheet1.xml`, Excel serial +
`D-Mon-YYYY` string dates, decision rows keyed by date.

Outputs (gitignored `data/`):
- `bot_policy_rate_mpc.xlsx` — raw workbook, provenance
- `bot_policy_rate.csv` — `date,meeting,decision,policy_rate_pct`,
  **205 decision rows 2000-05-23 → 2026-10-28**, verified cell-for-cell
  against the independently built
  `docs/reports/set-flat-regime-defensive-2026-12-18/inputs/bot_policy_rate.csv`
  (identical dates, meetings, rates).

Runs inside the existing daily `set-market-expansion` job (tony_dell
07:20) — no job-unit change needed; `ssot.jobs.yml` note updated.
This is the **fresh** policy-rate record: BTWS rid223 currently ends
2025-07 (~17 months stale — the "~4mo lag" in the collector docstring
was optimistic; range-posting later periods returns the silent
fallback view).

### Features — `research/jump_hazard.py --thai-macro` (thb leg only)

Variant sets injected by flag only; `FEATURE_SETS` untouched, same
discipline as `--macro` (OPS-2426):

- `AB_thb_combined_thaim` = AB baseline + all 10 Thai features
- `AB_thb_combined_thaim_rate` = baseline + 6 rate/yield features
  (SET-flow ablation)

| feature | source | PIT convention |
|---|---|---|
| `bot_rate` | `bot_policy_rate.csv` decision-date step, ffilled | decision announced ~14:00 ICT, knowable at that day's close → no lag |
| `bot_rate_d126` | 126d change of `bot_rate` | trailing |
| `us_th_diff` | `fred_effr_raw` (EFFR, +1d FRED lag already applied) − `bot_rate` | level of the policy gap |
| `us_th_diff_d20` | 20d change of the gap | relative policy momentum |
| `th10y`, `th10y_d63` | BTWS rid223 `row_label='10 years'` monthly (`bot_interest_rates_monthly.csv`) | +4-month availability lag; **table stale at 2025-07 → flat 1.54 since ~2025-11** |
| `setflow_net_int`, `setflow_mom3`, `setflow_fz12`, `setflow_fz24` | `set-foreign-trade.csv` monthly, flow_study.py defs verbatim | month-t usable from month t+2 (pub-lag convention of `set_foreign_flow_index.py`) |

Coverage on the 9,037-day thb-leg index: `bot_rate`/`us_th_diff` from
2000-05, `th10y` from ~2005-05, `setflow_*` from ~1995-03.

## Results — top-decile lift / Brier (monthly walk-forward OOS, label=up)

Run: `--leg thb --label up --thai-macro --tag thaim`, idc02 worktree,
data through 2026-12-18 (n_days=9,037). Same-run controls on both
model classes (LR + HGB, all three sets each).

| set | h | model | lift@d10 | Brier |
|---|---|---|---|---|
| AB_thb_combined *(control)* | 1 | lr | **3.262** | **0.029977** |
| +thaim_rate | 1 | lr | 3.313 | 0.032036 |
| +thaim (all) | 1 | lr | 3.058 | 0.035089 |
| AB_thb_combined *(control)* | 5 | lr | **3.111** | **0.097626** |
| +thaim_rate | 5 | lr | 2.982 | 0.102643 |
| +thaim (all) | 5 | lr | 2.818 | 0.110174 |
| AB_thb_combined *(control)* | 1 | hgb | **3.874** | **0.025139** |
| +thaim_rate | 1 | hgb | 3.721 | 0.025143 |
| +thaim (all) | 1 | hgb | 3.619 | 0.025182 |
| AB_thb_combined *(control)* | 5 | hgb | **3.310** | **0.091003** |
| +thaim_rate | 5 | hgb | 3.122 | 0.092625 |
| +thaim (all) | 5 | hgb | 3.029 | 0.092593 |

Univariate references (tag-run, same data): EVT h1 3.412 / h5 3.193;
EMP h1 **4.757** / h5 **4.000** — still far above every feature-set
combo. Primary selection inside the variant run picked `EMP` on both
horizons (fresh tag → no sticky primary; the production `thb_up`
report's sticky `A_thb_local|lr` is a different series).

### Leg-window behavior (2026-08-01 → 12-18, h5 lr preds)

- `thaim` vs control preds correlate **0.983** — the slow monthly/step
  features barely move daily scores; vol features dominate.
- Mean predicted hazard in-window: 0.344 (thaim) vs 0.323 (control);
  the variant's top-scoring days shift ~1–2 weeks earlier
  (Nov-20/23 vs Dec-1).

## Verdict — honest negative on lift, positive on coverage

The Thai macro features **do not improve** pooled-OOS hazard metrics —
confirmed on **both** model classes: baseline wins or ties on all four
(horizon × model) cells for lift, and Brier is worse for both variants
everywhere (LR control itself is already worse than base-rate Brier —
pre-existing miscalibration, variants make it worse). HGB degrades
least (−0.26/−0.28 lift) but same direction. Same shape as the DXY
verdict (`2026-12-15-gold-jump-hazard-dxy-macro.md`): real economic
drivers, but the daily jump-hazard label is already saturated by
vol-regime information — univariate EVT/EMP beat every feature set
by ~1.5–2× lift. Macro features are collinear context, not new signal,
at this horizon.

What the card actually needed is now durable:

1. **BOT policy rate is collectible and fresh** — the MPC XLSX leg
   runs daily inside `set-market-expansion`; `bot_policy_rate.csv`
   covers 2000→present at decision granularity.
2. **US–TH differential + Thai 10y + SET flow are wired** as
   `--thai-macro` variant features with documented PIT lags —
   re-runnable any time (`--tag` isolation); HGB confirms the LR
   verdict above.
3. **Known data gaps disclosed**: BTWS rid223 is ~17 months stale
   (th10y flat since 2025-11 — a fresher Thai yield source is still
   open: ThaiBMA is Cloudflare-gated for this fleet, probed
   2026-12-19; FRED `IRLTLT01THM` OECD long-term yield is a viable
   monthly candidate — FRED is unreachable from idc02 but the
   tony-dell collector path reaches it); SET flow is monthly
   with a 2-month pub lag; MSCI EM has no local series.

Recommendation: **do not promote** `*_thaim*` into production feature
sets (same call as `_dxy`). The value is interpretability — LR
coefficients/`top_pos`/`top_neg` contributions now name the policy gap
when it matters — plus the collector infrastructure for any future
monthly-horizon study where these features belong.

## Artifacts

- `experiments/gold-thb-usd-causality/live/fetch_bot_macro.py` —
  `policy` leg (page-scrape → XLSX → `bot_policy_rate.csv`)
- `experiments/gold-thb-usd-causality/research/jump_hazard.py` —
  `--thai-macro`, `thai_macro_feature_sets()`, four loaders
- `data/bot_policy_rate.csv`, `bot_policy_rate_mpc.xlsx`,
  `bot_interest_rates_monthly.csv`, `jump_hazard_report_thb_up_thaim.json`,
  `jump_hazard_preds_thb_up_thaim_*.csv` (gitignored runtime data)
- `docs/ssot/infrastructure/ssot.jobs.yml` — set-market-expansion note
