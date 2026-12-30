# SET investor-flow direction dig — per-stock flow history does not exist; feasible partials are nil-to-weak

**Date:** 2026-12-29, updated 2026-12-31 (gen-3 spec-gap remainder) · **Card:** `set-investor-flow-direction-dig-072c65` (ref OPS-3580)
**Script:** `experiments/trading-strategy-eval/set_investor_flow_dig.py`
**JSON:** `docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json`
**Mode:** advisory research dig — no trading action.

**2026-12-31 update:** re-ran `--backfill-nvdr` from a tony-macbook
dispatch worktree (real `/usr/bin/google-chrome` — no .deb dance needed,
Incapsula still passes headless). Window grew 18 → **19 sessions**
(2026-11-30 → 12-29, 9,113 symbol-days) and — unlike the gen-2 run —
the backfilled `set_nvdr_stock_daily.csv` / `set_nvdr_outstanding.csv`
(+ sector/overview/comparative/method/short-sales) are now **committed
into the tracked `experiments/gold-thb-usd-causality/data/` dir**, so
the daily `gold-thb-usd-data-commit.sh` path keeps them fresh and the
tier mirror distributes them — the gen-2 backfill was lost with its
worktree; this one cannot be. Also probed and **ruled out** the last
uncovered angle: no per-stock investor-type endpoint exists on
set.or.th (§4a). Results below are the 19-session re-run; conclusions
unchanged.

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
| NVDR per-stock flow, **19 sessions** × ~490 syms (re-run 2026-12-31 on committed backfill) | fwd1 IC ≈ 0.00–0.03 (nil); fwd5 weak +0.02..+0.11; fwd10 negative; **does not resolve jump direction** (sign-agree 0.41–0.52 ≈ coin-flip) |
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
| `set-investor-type-monthly-trs.csv` (canonical checkout only, NOT in tier) | monthly, 4 types, dual classification | 22 months 2025-01 → 2026-11, 88 rows (OPS-2752 harvest) | too few obs |
| `set_nvdr_stock_daily.csv` | **per-symbol** daily NVDR buy/sell vol+value | **19 sessions 2026-11-30 → 12-29** (~470–510 syms/day, 9,113 symbol-days) — forward accrual since 12-18 + `--backfill-nvdr` to the API ~1-month wall; **committed to the tracked data dir 2026-12-31** (OPS-3588 residual: canonical tony-dell verification) | window still short; now durable + self-refreshing via lab-data-commit |
| `set_nvdr_{overview,comparative,method,sector}_daily.csv`, `set_nvdr_outstanding.csv` | market/sector/symbol NVDR aggregates | same 19-session window (outstanding: 17,970 rows) — also committed 2026-12-31 | same |
| `set_short_sales_daily.csv` | per-symbol short-sale vol/value/position | 8 sessions 2026-12-18 → 12-29 in tier (+ committed copy); `--backfill-short` ~6mo still unrun (OPS-3588) | window too short |
| `settrade_flow/{biglot,shortsales}_*.jsonl` | per-symbol block-trade + short-sale | 3 sessions (12-24/25/28) | collector accruing daily 17:45 (`settrade-flow-collect`) |
| `set_flow_daily.csv` / `set_flow_monthly_api.csv` (canonical `experiments/fdi-sector-impact/data/`, NOT in tier) | daily+monthly market-level investor-type | accruing since ~2026-12-19 via `set-flow-daily` job (trailing-5d API) | ~1 week accrued; not mirrored to tier |
| `set_jump_risk_scores{,_up,_dn}.csv` | per-symbol daily jump-hazard scores | 2000-01 → 2026-12-25, ~29 classified names/day | covers NVDR window |
| `set_pit_stocks/*.csv` | per-symbol daily OHLCV | 1975 → 2026-12-28, 295 names | the return panel |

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

## 4. Per-stock NVDR flow — 19-session window, now committed + durable

`set_nvdr_stock_daily` originally covered only 6 sessions
(2026-12-18 → 12-25). **Re-run 2026-12-31 (gen-3 spec-gap dispatch,
tony-macbook):** re-executed `--backfill-nvdr` — this host has a real
`/usr/bin/google-chrome`, so playwright drives it directly (no
chrome-headless-shell/.deb extraction needed; Incapsula still passes
headless from a fresh datacenter-adjacent IP). Pulled
**2026-11-30 → 2026-12-29** — 19 usable signal sessions, **9,113
symbol-days**, ~450–510 syms/day (12-16/12-10/12-07 return 0 syms =
holidays/gaps; ≤2026-11-27 → http 400, the ~1-month API wall holds).
The 12-29 session is new vs gen-2 (its worktree-local backfill was GC'd
with the worktree — this run's CSVs are committed, see below).

**Durability fix (the actual gen-3 deliverable):** the gen-2 backfill
died with its worktree. This run `git add -f`ed the fetcher's CSVs into
`experiments/gold-thb-usd-causality/data/` — the dir whose *tracked*
files are refreshed daily by `set-market-expansion` (07:20) and
committed by `gold-thb-usd-data-commit.sh` (ExecStart[1] of
gold-thb-usd-lab.service, `git add -u` scoped to that path). Once
merged, the exec checkout's untracked copies resolve upstream-wins via
git-safe-pull (local side kept as `.local-*` sidecar — verified
superset: all tier keys ⊂ committed file), and every subsequent daily
refresh auto-commits + tier-mirrors. OPS-3588's NVDR leg is therefore
**done by construction**; its residual is `--backfill-short`, the
fdi-sector `set_flow_*` tier mirror, and job verification.

Features vs per-symbol fwd 1/5/10d close-to-close returns on
`set_pit_stocks` (panel now through 2026-12-28): `feat_int` =
net_value/total_value (NVDR-internal intensity), `feat_lvl` =
net_value (raw THB), `feat_chg` = 1d change in intensity, `feat_z20` =
intensity z-score vs trailing 20 obs (min 10 — **proxy** for the
specced trailing-YEAR z, which still needs ~12 months of history),
`feat_mcap` = net_value / (paid-up shares × close) — NVDR net flow as a
fraction of market cap (kills the size proxy that `feat_lvl` suffers).

| feature | fwd1 IC/day (mean, days, n) | decile spread | fwd5 IC | fwd10 IC |
|---|---|---|---|---|
| feat_int | +0.012 (17d, n=3403) | −36bp | +0.028 (13d) | −0.044 (8d) |
| feat_lvl | +0.001 (17d) | −9bp | −0.002 (13d) | −0.059 (8d) |
| feat_chg | +0.009 (16d) | +5bp | +0.031 (12d) | −0.007 (7d) |
| feat_z20 | +0.033 (7d, n=1279) | −9bp | +0.112 (**3d**, n=535) | n/a |
| feat_mcap | +0.007 (17d) | −1bp | +0.017 (13d) | −0.049 (8d) |

- fwd1 remains nil across every feature (daily ICs ±0.05 band, mean
  ≈ 0.00–0.03). `feat_lvl`'s earlier +0.05 was confirmed as a pure
  size/turnover proxy — `feat_mcap` normalization leaves ~0.
- fwd5 is weakly positive for int/chg/z20/mcap (+0.02..+0.11) but fwd10
  is negative for every feature (−0.007..−0.059) — no consistent
  horizon pattern, decile spreads small with inconsistent signs.
  `feat_z20`'s +0.112 fwd5 rests on **3 daily ICs** — it needs 10 prior
  sessions per symbol so only late-window dates qualify; anecdote,
  flag for the ≥60-session retest.
- Still ~3 weeks of one market regime — better than 6 days, nowhere
  near powered. Verdict unchanged: no reliable directional signal.

### 4a. Per-stock investor-type endpoint — probed and ruled out (2026-12-31)

The spec names foreign/institutional/local pressure; NVDR flow is only
a proxy. Last unchecked angle: does set.or.th expose per-symbol
investor-type trading? **No.** Verified three ways from a warmed
playwright session: (1) XHR-sniffed every `/api/*` call the PTT stock
quote page makes — quote/financial/news/related-product only, no
investor-type; (2) probed 10 candidate paths
(`/api/set/stock/{sym}/investor-type`, `trading-by-investor-type`,
`investor-types`, `foreign-trading`, `statistics/investor-type`,
`trade-by-investor`, `/api/set/investor-type[/{sym}|/stock/{sym}]`,
`/api/set/stock/{sym}/nvdr`) — all 404; (3) the market-level
`/api/set/market/{SET,mai}/investor-type` returns the latest day only
and ignores `date`/`period`/`fromDate`/`toDate` params. settrade.com
`/api/set/*` probes 403 (Incapsula) and its investor-type surface was
already recon'd as trailing-window-only (OPS-2752). **NVDR flow is the
only per-stock pressure series that exists free** — the spec's
foreign/institutional/local per-stock breakdown is a paid-SET-product
or multi-year-accrual problem, full stop.

### Conditioned on jump scores — does flow resolve jump direction?

Jump-score coverage spans the whole backfilled window, so the cuts now
run on **n=493 symbol-days** (was 464 on the 18-session run, 145 on the
original 6-session window):

| subset | IC(int→fwd1) | sign-agree | P(fwd1>0 \| netbuy) vs netsell |
|---|---|---|---|
| all | +0.057 | 0.43 | 0.42 / 0.43 |
| high jump-magnitude (score_h5 top tercile) | +0.033 | 0.41 | 0.44 / 0.48 |
| low jump-magnitude | +0.208 | 0.52 | 0.46 / 0.34 |
| high directional-risk (\|up−dn\| top tercile) | +0.066 | 0.42 | 0.41 / 0.43 |
| low directional-risk | +0.114 | 0.44 | 0.44 / 0.43 |

**The earlier "high-jump contrarian" result (−0.267 IC, netbuy +7bp vs
netsell +67bp) does NOT replicate** — it was a 6-session artifact. On
19 sessions high-jump IC ≈ +0.03 and low-jump is mildly positive
(+0.21, n=170 — the only interesting cell, still ~coin-flip
sign-agree). Bottom line unchanged: flow does not resolve jump
direction.

**(b) Big-move days, full cross-section** (|same-day ret| top tercile,
n=1135 vs 1139 calm): IC −0.033 big-move / +0.048 calm — nil both
ways. `flow_agrees_with_daymove` = 0.68 on big-move days remains
mechanical (NVDR trades are part of the day's volume) and says nothing
about the *next* day.

## 5. Short sales + settrade_flow

`set_short_sales_daily` grew to **8 sessions** (2026-12-18 → 12-29 —
the same fetch run added 12-28/12-29 and the CSV is now committed too):
short-volume-share / position fwd1 ICs −0.031..+0.019 over 5–6 daily
ICs, fwd5 −0.05..+0.07 on ≤2 days — noise. `settrade_flow` now has 3
sessions (12-24/25/28): biglot n=60 fwd1 IC −0.07, shortsales n=628
IC +0.015 — still no inference possible. Collectors
(`set-market-expansion` 07:20 daily NVDR+shortsales via
`--backfill`-capable `fetch_set_market_live.py`; `set-flow-daily` 08:45
investor-type; `settrade-flow-collect` 17:45 biglot/shortsales) are
armed and accruing.

## 6. Path forward

1. **NVDR backfill: DONE + durable (2026-12-31).** `--backfill-nvdr`
   re-run from tony-macbook hit the same ~1-month API wall
   (2026-11-30 → 12-29, 19 sessions) and — critically — the CSVs are
   now **git-tracked** in `experiments/gold-thb-usd-causality/data/`,
   so `gold-thb-usd-data-commit.sh` keeps them committed daily and the
   tier mirror distributes them. The gen-2 run proved the fetch but
   lost its data with the worktree; this run fixed that. Remaining
   OPS-3588 scope: `--backfill-short` (~6mo short sales), the
   fdi-sector `set_flow_daily*`/`set-investor-type-monthly-trs.csv`
   tier mirror, and verifying the three accrual jobs fire — the API
   wall means only *forward accrual* builds history beyond ~1 month,
   so `set-market-expansion` remains the real clock.
2. **Tier gap**: `set_flow_daily.csv` (investor-type daily, accruing
   since ~12-19) and `set-investor-type-monthly-trs.csv` live only in
   the canonical exec checkout — not mirrored to the shared tier.
   Include in the same follow-up.
3. **Retest trigger**: once NVDR stock daily ≥ ~3 months (~60
   sessions), rerun `set_investor_flow_dig.py` unchanged — the
   per-stock cells become powered and the jump-conditioned cuts get
   real n. Trailing-year z-scores still need ~12 months; `feat_z20`
   (trailing-20obs) is the interim proxy now in the script.
4. **Paid option on file**: SET Historical Data Request service sells
   daily investor-type flow since 1995 (OPS-2752) — spend decision is
   Tony's; only worth it if the accrued series still looks promising
   in ~Q1 2027. §4a confirmed no free per-stock investor-type surface
   exists, so this is the *only* path to the literal spec item.

## Reproduce

```bash
python3 experiments/trading-strategy-eval/set_investor_flow_dig.py \
  --data "$DATA_DIR/gold-thb-usd-causality/data" \
  --out docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json
```

stdlib+pandas+scipy only; ~20s. All joins are
publication-honest where timing matters (pub15/lag1 vs look-ahead
mom_end shown for reference only). Satellite-host caveat (hit on
idc02 2026-12-29): `set_jump_risk_scores*.csv` are not in the shared
tier — the full script needs them for the NVDR/short-sales jump
conditioning; `wayback_daily`, `monthly_foreign_flow` and
`settrade_flow` run without them via module imports. After the
2026-12-31 commit, the NVDR/short-sales CSVs themselves ARE tracked
repo files — once merged + pulled they exist in every checkout's
`experiments/gold-thb-usd-causality/data/` even without the tier.
