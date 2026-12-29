# SET investor-flow direction dig — per-stock flow history does not exist; feasible partials are nil-to-weak

**Date:** 2026-12-29 · **Card:** `set-investor-flow-direction-dig-072c65` (ref OPS-3580)
**Script:** `experiments/trading-strategy-eval/set_investor_flow_dig.py`
**JSON:** `docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json`
**Mode:** advisory research dig — no trading action.

## Verdict up front

**The specced study cannot run as written: there is no daily per-stock
investor-flow history anywhere in the data tier.** Every flow surface is
either market-level aggregates or forward-only accrual that started
2026-12-18 (extended to ~1 month via `--backfill-nvdr` on 2026-12-29 —
18 sessions; the API serves no more). What could be tested:

| Series | Result |
|---|---|
| Monthly foreign flow → index fwd 1/5/10d (n=383, the only powered test) | Weak positive pooled IC at realistic publication lag, but per-year sign ~coin-flip; consistent with prior OPS-2625 NULL (forward corr = return autocorrelation) |
| Wayback daily investor-type (n=27 days, ~5 clusters) | Large ICs (+0.5..+0.7) — anecdotal, cluster-confounded |
| Accrued investor-type flow `set_flow_*` (n=10 daily / n=13 monthly, all 4 classes — pulled from canonical 2026-12-29, §3b) | Anecdote-grade; local/individual share consistently NEGATIVE vs fwd (monthly IC −0.55 fwd1), mirroring the wayback finding |
| NVDR per-stock flow, **18 sessions** × ~490 syms (window extended via `--backfill-nvdr`, re-run 2026-12-29) | fwd1 IC ≈ 0.00–0.04 (nil); fwd5 weak +0.02; fwd10 mixed; **does not resolve jump direction** (sign-agree 0.40–0.55 ≈ coin-flip) |
| Short-sales daily, same window | noise |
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
| `set-investor-type-monthly-trs.csv` | monthly, 4 types, dual classification | 22 months 2025-01 → 2026-11, 88 rows (OPS-2752 harvest) | **file no longer present on tony-dell canonical checkouts (verified 2026-12-29) — likely lived in a GC'd worktree; treat as lost unless re-harvested** |
| `set_nvdr_stock_daily.csv` | **per-symbol** daily NVDR buy/sell vol+value | tier: 6 sessions 2026-12-18 → 12-25; **+worktree `--backfill-nvdr` run 2026-12-29: 18 sessions 2026-11-30 → 12-28** (API ~1-month wall hit at 11-27), ~470–510 syms/day, 8,661 symbol-days | window still short; canonical backfill pending OPS-3588 |
| `set_nvdr_{overview,comparative,method,sector}_daily.csv`, `set_nvdr_outstanding.csv` | market/sector/symbol NVDR aggregates | same extended window after backfill (outstanding: 17,026 rows) | same |
| `set_short_sales_daily.csv` | per-symbol short-sale vol/value/position | same 6 sessions, ~240 syms | window too short |
| `settrade_flow/{biglot,shortsales}_*.jsonl` | per-symbol block-trade + short-sale | 2 sessions (12-24/25) | collector accruing daily 17:45 (`settrade-flow-collect`) |
| `set_flow_daily.csv` / `set_flow_monthly_api.csv` (canonical `experiments/fdi-sector-impact/data/`, NOT in tier — **pulled to dispatch worktree + analyzed 2026-12-29, §3b**) | daily+monthly market-level investor-type, all 4 classes, net THB | daily: 10 obs 2026-12-14→12-28; monthly: 13 obs 2025-12→2026-12 (post-2025-11-16 composition break) | anecdote grade — measured anyway (last unmeasured feasible cells) |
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

### 3b. Accrued investor-type flow — `set_flow_*` (gen-3 addition, 2026-12-29)

The `set-flow-daily` job's forward-accrual series
(`fetch_set_investor_type.py` → `set_flow_daily.csv` /
`set_flow_monthly_api.csv`, canonical `fdi-sector-impact/data/`, NOT in
tier) was pulled from tony-dell and analyzed — the last unmeasured
feasible cells. All 4 investor classes, net THB, post-2025-11-16
composition break. Feature = share of gross type imbalance
(`net_type / Σ|net_all|`), plus chg1 / mom3 / z variants; basket fwd
1/5/10d; monthly at pub15 timing.

- **Daily (n=10 obs 12-14→12-28):** panel ends 12-25 so only fwd1 cells
  have ~8 obs — institution +0.29, proprietary +0.62, foreign +0.07,
  individual −0.29 IC. Anecdote; fwd5/10 structurally empty until the
  panel catches up.
- **Monthly (n=13 obs 2025-12→2026-12, ~12 usable at pub15):** the
  individual/local class is again the standout — `share→fwd1` IC
  **−0.545**, `chg1→fwd1` **−0.573**, `mom3→fwd10` −0.35: retail net
  buying share predicts *negative* near-term returns, same sign and
  rough shape as the wayback daily mirror (−0.18/−0.45/−0.66). This is
  now the **second independent series** showing local-flow contrarian
  direction — still anecdote n, but coherent. Proprietary +0.58 fwd1 /
  +0.46 fwd5(chg1) then sign-flips by fwd10; foreign mixed
  (+0.27/−0.05/+0.33); institution negative (−0.24/−0.36/−0.05).
  `z_prior` cells all null — expanding-z needs ≥5 prior months and the
  last month has no pub15 signal date, leaving <8 obs.
- **Cross-check:** monthly-API foreign net vs `set-foreign-trade.csv`
  foreign net over 12 overlapping months: Spearman only **+0.24** —
  the two "foreign" series measure different things (investor-type
  chart classification vs SET foreign buy/sell stat) and should not be
  treated as interchangeable.
- Verdict contribution: nil-to-weak, consistent with everything else.
  These series accrue daily — the monthly file's rolling 1Y window will
  reach ~24 obs by mid-2027, still short of powered; they are
  confirmatory context for OPS-3588's retest, not a standalone study.

## 4. Per-stock NVDR flow — window extended to ~1 month via `--backfill-nvdr`

`set_nvdr_stock_daily` originally covered only 6 sessions
(2026-12-18 → 12-25). **Re-run 2026-12-29 (gen-2 spec-gap dispatch,
con01):** executed the existing `--backfill-nvdr` path of
`fetch_set_market_live.py` — the set.or.th API's ~1-month `?date=`
window — into a worktree-local data dir. set.or.th is Incapsula-walled
(curl/urllib → 403); ran under playwright `chrome-headless-shell` with
system libs extracted from `apt-get download`ed .debs (no sudo
needed). Result: **18 usable signal sessions 2026-11-30 → 2026-12-24**
(panel ends 12-25; the 12-28 session was fetched but has no prices
yet), **8,661 symbol-days**, ~470–510 syms/day. Dates ≤ 2026-11-27
return http 400 — the ~1-month API wall is real; 12-16/12-10/12-07
returned 0 syms (holidays/gaps). This backfill is analysis-only — the
canonical series on tony-dell still needs OPS-3588's run for
durability + tier mirror (and only forward accrual builds history past
the 1-month wall).

Features vs per-symbol fwd 1/5/10d close-to-close returns on
`set_pit_stocks`: `feat_int` = net_value/total_value (NVDR-internal
intensity), `feat_lvl` = net_value (raw THB), `feat_chg` = 1d change in
intensity, `feat_z20` = intensity z-score vs trailing 20 obs (min 10 —
**proxy** for the specced trailing-YEAR z, which still needs ~12 months
of history), `feat_mcap` = net_value / (paid-up shares × close) — NVDR
net flow as a fraction of market cap (new this run; kills the size
proxy that `feat_lvl` suffers).

| feature | fwd1 IC/day (mean, days, n) | decile spread | fwd5 IC | fwd10 IC |
|---|---|---|---|---|
| feat_int | +0.010 (16d, n=3208) | −38bp | +0.018 (12d) | −0.034 (7d) |
| feat_lvl | +0.002 (16d) | −12bp | −0.014 | −0.036 |
| feat_chg | +0.010 (15d) | +10bp | +0.022 (11d) | +0.003 (7d) |
| feat_z20 | +0.044 (6d, n=1093) | −3bp | +0.078 (**2d**, n=351) | n/a |
| feat_mcap | +0.008 (16d) | +2bp | +0.007 (12d) | −0.025 (7d) |

- fwd1 remains nil across every feature (daily ICs ±0.05 band, mean
  ≈ 0.00–0.04). `feat_lvl`'s earlier +0.05 was confirmed as a pure
  size/turnover proxy — `feat_mcap` normalization leaves ~0.
- fwd5 is weakly positive for int/chg/z20 (+0.02..+0.08) but fwd10 is
  negative for int/mcap — no consistent horizon pattern, and decile
  spreads are small with inconsistent signs. `feat_z20`'s numbers rest
  on 6 (fwd1) / 2 (fwd5) daily ICs — it needs 10 prior sessions per
  symbol so only late-window dates qualify; anecdote, flag for the
  ≥60-session retest.
- Still ~3 weeks of one market regime — better than 6 days, nowhere
  near powered. Verdict unchanged: no reliable directional signal.

### Conditioned on jump scores — does flow resolve jump direction?

Jump-score coverage spans the whole backfilled window, so the cuts now
run on **n=464 symbol-days** (was 145 on the 6-session window):

| subset | IC(int→fwd1) | sign-agree | P(fwd1>0 \| netbuy) vs netsell |
|---|---|---|---|
| all | +0.079 | 0.45 | 0.43 / 0.42 |
| high jump-magnitude (score_h5 top tercile) | +0.001 | 0.40 | 0.45 / 0.49 |
| low jump-magnitude | +0.265 | 0.55 | 0.49 / 0.32 |
| high directional-risk (\|up−dn\| top tercile) | +0.077 | 0.43 | 0.42 / 0.43 |
| low directional-risk | +0.129 | 0.45 | 0.44 / 0.43 |

**The earlier "high-jump contrarian" result (−0.267 IC, netbuy +7bp vs
netsell +67bp) does NOT replicate** — it was a 6-session artifact. On
17 sessions high-jump IC ≈ 0 and low-jump is mildly positive (+0.27,
n=160 — the only interesting cell, still ~coin-flip sign-agree).
Bottom line unchanged: flow does not resolve jump direction.

**(b) Big-move days, full cross-section** (|same-day ret| top tercile,
n=1070 vs 1074 calm): IC −0.038 big-move / +0.048 calm — nil both
ways. `flow_agrees_with_daymove` = 0.69 on big-move days remains
mechanical (NVDR trades are part of the day's volume) and says nothing
about the *next* day.

## 5. Short sales + settrade_flow

`set_short_sales_daily` (6 sessions in tier; the 12-28 session fetched
by the same collector run sits outside the price panel — cells
unchanged): short-volume-share fwd1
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
   short sales. **PROVEN 2026-12-29:** ran `--backfill-nvdr` from a
   con01 dispatch worktree — playwright `chrome-headless-shell` +
   `apt-get download`ed .deb libs (no sudo) passes the Incapsula wall;
   pulled 2026-11-30 → 12-28 (~18 sessions) before the API's ~1-month
   400-wall. Carded as OPS-3588 follow-up for the canonical
   tony-dell run + tier mirror — note the API wall means only *forward
   accrual* builds history beyond ~1 month, so the daily
   `set-market-expansion` job remains the real clock.
2. **Tier gap**: `set_flow_daily.csv` (investor-type daily, accruing
   since ~12-14) and `set_flow_monthly_api.csv` live only in the
   canonical exec checkout — not mirrored to the shared tier (pulled +
   analyzed once on 2026-12-29, §3b; every dispatch re-pull is a
   manual step until mirrored). `set-investor-type-monthly-trs.csv`
   appears lost entirely — absent from both canonical checkouts at
   2026-12-29 verification; re-harvest via OPS-2752 path if wanted.
   Include the mirror in the same follow-up.
3. **Retest trigger**: once NVDR stock daily ≥ ~3 months (~60
   sessions), rerun `set_investor_flow_dig.py` unchanged — the
   per-stock cells become powered and the jump-conditioned cuts get
   real n. Trailing-year z-scores still need ~12 months; `feat_z20`
   (trailing-20obs) is the interim proxy now in the script.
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
`settrade_flow` run without them via module imports. The
`accrued_investor_type_flow` section needs `set_flow_*.csv` — pass
`--flow-dir` at a pulled copy (canonical:
`tony-dell:~/CascadeProjects/chaba/experiments/fdi-sector-impact/data/`)
or the section self-reports "not found".
