# SET investor-flow direction dig — per-stock flow history does not exist; feasible partials are nil-to-weak

**Date:** 2026-12-29 · **Card:** `set-investor-flow-direction-dig-072c65` (ref OPS-3580)
**Script:** `experiments/trading-strategy-eval/set_investor_flow_dig.py`
**JSON:** `docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json`
**Mode:** advisory research dig — no trading action.

## Verdict up front

**The specced study cannot run as written: there is no daily per-stock
investor-flow history anywhere in the data tier.** Every flow surface is
either market-level aggregates or forward-only accrual that started
2026-12-18 (6 sessions at dig time). What could be tested:

| Series | Result |
|---|---|
| Monthly foreign flow → index fwd 1/5/10d (n=383, the only powered test) | Weak positive pooled IC at realistic publication lag, but per-year sign ~coin-flip; consistent with prior OPS-2625 NULL (forward corr = return autocorrelation) |
| Wayback daily investor-type (n=27 days, ~5 clusters) | Large ICs (+0.5..+0.7) — anecdotal, cluster-confounded |
| NVDR per-stock flow, 6 sessions × ~490 syms | fwd1 IC ≈ 0.00–0.05 (nil); fwd5 negative; **does not resolve jump direction** |
| Short-sales daily, same 6 sessions | noise |
| settrade biglot/shortsales jsonl | 2 sessions only — noise |

**Direction-signal candidate: UNPROVEN.** The honest answer to "do
investor-flow features predict direction" today is *unknown* — the data
to answer it is still being accrued. The pivot direction-feature scan
(pos_range etc., PR #479 / `feat/set-direction-features`) remains the
only validated directional signal family.

## 1. Data inventory (re-verified 2026-12-29, shared tier)

| File | Granularity | Coverage | Usable for spec? |
|---|---|---|---|
| `set-foreign-trade.csv` | monthly, market-level (SET buy/sell M฿; MAI recent) | 1995-01 → 2026-11, 383 obs | market-level only |
| `set-investor-type-wayback-net.csv` + `-summary.csv` + `set-investor-type-wayback/*.json` | daily, market-level, 4 investor types | 27 SET days in 4 clusters (2022-05, 2022-12, 2023-02, 2023-03); chart5d rows lack turnover denominators | anecdote only |
| `set-investor-type-monthly-trs.csv` (canonical checkout only, NOT in tier) | monthly, 4 types, dual classification | 22 months 2025-01 → 2026-11, 88 rows (OPS-2752 harvest) | too few obs |
| `set_nvdr_stock_daily.csv` | **per-symbol** daily NVDR buy/sell vol+value | **6 sessions 2026-12-18 → 12-25**, ~490 syms/day | window too short |
| `set_nvdr_{overview,comparative,method,sector}_daily.csv`, `set_nvdr_outstanding.csv` | market/sector/symbol NVDR aggregates | same 6 sessions | same |
| `set_short_sales_daily.csv` | per-symbol short-sale vol/value/position | same 6 sessions, ~240 syms | window too short |
| `settrade_flow/{biglot,shortsales}_*.jsonl` | per-symbol block-trade + short-sale | 2 sessions (12-24/25) | collector accruing daily 17:45 (`settrade-flow-collect`) |
| `set_flow_daily.csv` / `set_flow_monthly_api.csv` (canonical `experiments/fdi-sector-impact/data/`, NOT in tier) | daily+monthly market-level investor-type | accruing since ~2026-12-19 via `set-flow-daily` job (trailing-5d API) | ~1 week accrued; not mirrored to tier |
| `set_jump_risk_scores{,_up,_dn}.csv` | per-symbol daily jump-hazard scores | 2000-01 → 2026-12-25, ~29 classified names/day | covers NVDR window |
| `set_pit_stocks/*.csv` | per-symbol daily OHLCV | 1975 → 2026-12-25, 295 names | the return panel |

Prior recon (OPS-2752, `investor-type-harvest-2026-12-19.md`) already
proved daily investor-type **history** does not exist free — every public
surface is trailing-window; deep daily history is a paid SET product.
Forward accrual is the only free path, and three collectors are armed.

## 2. Monthly foreign flow vs fwd 1d/5d/10d index returns (n=383 months)

Equal-weight basket fwd returns off the `set_pit_stocks` panel. Features:
`net_int = (buy−sell)/(buy+sell)`, `chg1` (1m change), `mom3`,
`fz12`/`fz24` (z vs trailing 12/24m, incl. current month). Three signal
timings: `mom_end` (look-ahead reference), `pub15` (first trading day
≥ 15th of next month ≈ realistic ~2wk publication lag — **primary**),
`lag1` (last td of next month, conservative bound).

Headline cells (Spearman IC / top−bot decile spread):

| feature | timing | fwd1 | fwd5 | fwd10 |
|---|---|---|---|---|
| net_int | pub15 | +0.100 / +40bp | +0.069 / +98bp | +0.071 / +109bp |
| fz12 | pub15 | +0.134 / +74bp | +0.087 / +105bp | +0.080 / +123bp |
| fz24 | pub15 | **+0.158 / +92bp** | **+0.104 / +110bp** | +0.091 / **+243bp** |
| net_int | lag1 | +0.044 / +78bp | −0.012 / +84bp | −0.068 / −80bp |
| fz24 | lag1 | +0.082 / +89bp | +0.024 / +128bp | −0.007 / +96bp |

- Pooled ICs are weakly positive at the realistic lag and decays toward
  zero by `lag1` — the information half-life is ~2–4 weeks.
- **But per-year IC sign is ~coin-flip**: fz24|pub15 positive in only
  14–19 of 31–32 years depending on horizon (full table in JSON
  `ic_by_year`). Pooled IC is carried by era-level co-movement
  (strong 2024/2026, negative 2020–2022), i.e. serially-correlated
  monthly flow acting as a slow regime variable.
- This is exactly what the prior rigorous studies found:
  `set-foreign-flow-index-timing-2026-12-18.md` (OPS-2625) showed the
  monthly forward correlation is fully explained by return
  autocorrelation (incremental OLS flow coef insignificant, |t|≤1.5),
  and `flow_study.py` (lab-set-foreign-flow-signal) collapsed
  contiguous signal runs into episodes + circular-shift placebos.
  My daily-horizon cells are the same phenomenon at finer grain —
  **no standalone directional edge survives the autocorrelation
  control already on file.**
- Jump-activity conditioning (months split by cross-sectional mean
  |ret| tercile, net_int|lag1|fwd5): low-jump IC +0.101 (n=61) vs
  high-jump +0.009 (n=159) — if anything flow is *less* informative
  in volatile months. Thin n, directional hint only.
- `chg1`/`mom3` add nothing over level/z features at any timing.

## 3. Wayback daily investor-type (n=27 days)

Foreign-net ICs vs basket fwd returns look large — fwd5 +0.48, fwd10
+0.71 (foreign_share similar); institution-net negative (−0.17/−0.27);
sign-hit vs fwd1 = 0.63. **Do not read into this**: 27 obs in ~5
contiguous clusters across 3 eras, no turnover denominators for the
chart5d rows (feature = net share of gross type-imbalance), and the
same era-confounding as §2. Recorded for completeness; effective
independent n ≈ 5.

**Update 2026-12-29 (spec-gap remainder, idc02):** the wayback panel
was extended to all four investor types — the "local" class had never
been tested. `individual_net_b` (domestic investors) ICs are the exact
mirror of foreign: **−0.18 fwd1 / −0.45 fwd5 / −0.66 fwd10**;
proprietary-net_z is noise (+0.18/−0.07/−0.13); institution raw
identical to its z (−0.15/−0.17/−0.27 — Spearman is rank-invariant to
the z transform).
Local retail net-buying predicting *negative* forward returns is the
same imbalance seen from the other side (locals sell what foreigners
buy) — still n=27 anecdote, but now every named investor class
(foreign/institutional/local/proprietary) has a measured cell in the
JSON.

## 4. Per-stock NVDR flow — the first per-stock flow data ever accrued

`set_nvdr_stock_daily` covers 6 sessions (12-18 → 12-25), ~490 syms/day.
Panel ends 12-25 → fwd1 observable for 5 signal days (n≈1011
symbol-days with valid closes), fwd5 only for 12-18 (n=202), fwd10
impossible. Features: `feat_int = net_value/total_value` (NVDR net
intensity), `feat_lvl = net_value`, `feat_chg` = 1d change in intensity.
Trailing-year z-score is impossible — 6 days of history exist; that is
the data gap, not a choice.

| feature | fwd1 IC/day (mean of 5 daily cross-sectional Spearmans) | decile spread | fwd5 IC/day |
|---|---|---|---|
| NVDR net intensity | +0.010 (daily: −0.011..+0.096) | −2.8bp | −0.049 |
| NVDR net value (level) | +0.050 (−0.056..+0.158) | +9.1bp | −0.066 |
| NVDR intensity change | +0.009 | −7.2bp | n/a |

- fwd1: nil. `feat_lvl`'s +0.05 is mostly a size/turnover proxy
  (large absolute nets = large caps), not flow information.
- fwd5: negative across the board (−0.05..−0.07) — NVDR net buying
  coincided with *worse* 5-day returns this week. One week, n=202 —
  flag as a watch-item, not a finding.

### Conditioned on jump scores — does flow resolve jump direction?

Two conditionings:

**(a) Jump-score subset** (the ~29 names covered by
`set_jump_risk_scores*`, n=145 symbol-days → ~50/tercile):

| subset | IC(int→fwd1) | sign-agree | P(fwd1>0 \| netbuy) vs netsell |
|---|---|---|---|
| all | +0.020 | 0.43 | 0.46 / 0.44 |
| high jump-magnitude (score_h5 top tercile) | **−0.267** | **0.28** | 0.33 / 0.57 |
| low jump-magnitude | +0.205 | 0.58 | 0.58 / 0.35 |
| high directional-risk (\|up−dn\| top tercile) | +0.043 | 0.40 | 0.48 / 0.48 |

In high-jump names NVDR net-buying was followed by *worse* next-day
returns (mean +7bp vs +67bp for net-sold names) — the opposite of
"flow resolves direction". n≈50/subset → noise-level evidence, but the
sign is not encouraging.

**(b) Big-move days, full cross-section** (|same-day ret| top tercile,
n≈338 vs 337 calm): IC ≈ −0.03 big-move / +0.02 calm — nil both ways.
`flow_agrees_with_daymove` = 0.65 on big-move days is mechanical
(NVDR trades are part of the day's volume) and says nothing about the
*next* day.

## 5. Short sales + settrade_flow

`set_short_sales_daily` (same 6 sessions): short-volume-share fwd1
IC/day +0.030, fwd5 −0.109 — noise. `settrade_flow` biglot (n=43
symbol-days, IC −0.21) and shortsales jsonl (n=106, IC +0.03) — 2
sessions, no inference possible. Collectors (`set-market-expansion`
07:20 daily NVDR+shortsales via `--backfill`-capable
`fetch_set_market_live.py`; `set-flow-daily` 08:45 investor-type;
`settrade-flow-collect` 17:45 biglot/shortsales) are armed and accruing.

## 6. Path forward

1. **Backfill what the APIs allow** (flags already exist in
   `fetch_set_market_live.py`): `--backfill-nvdr` reaches ~1 month of
   NVDR stock/outstanding history; `--backfill-short` ~6 months of
   short sales. Carded as follow-up — this turns the 6-day window
   into ~20/~120 sessions respectively.
2. **Tier gap**: `set_flow_daily.csv` (investor-type daily, accruing
   since ~12-19) and `set-investor-type-monthly-trs.csv` live only in
   the canonical exec checkout — not mirrored to the shared tier.
   Include in the same follow-up.
3. **Retest trigger**: once NVDR stock daily ≥ ~3 months (~60
   sessions), rerun `set_investor_flow_dig.py` unchanged — the
   per-stock cells become powered and the jump-conditioned cuts get
   real n. Trailing-year z-scores still need ~12 months; level/change
   are testable sooner.
4. **Paid option on file**: SET Historical Data Request service sells
   daily investor-type flow since 1995 (OPS-2752) — spend decision is
   Tony's; only worth it if the accrued series still looks promising
   in ~Q1 2027.

## Reproduce

```bash
python3 experiments/trading-strategy-eval/set_investor_flow_dig.py \
  --data "$DATA_DIR/gold-thb-usd-causality/data" \
  --out docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json
```

stdlib+pandas+scipy only; ~20s on tony-dell. All joins are
publication-honest where timing matters (pub15/lag1 vs look-ahead
mom_end shown for reference only). Satellite-host caveat (hit on
idc02 2026-12-29): `set_jump_risk_scores*.csv` are not in the shared
tier — the full script needs them for the NVDR/short-sales jump
conditioning; `wayback_daily`, `monthly_foreign_flow` and
`settrade_flow` run without them via module imports.
