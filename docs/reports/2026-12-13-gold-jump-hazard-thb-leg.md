# Gold jump-hazard THB leg — XAU/THB labels + baht-stress features

Card: `gold-jump-hazard-thb-leg` (OPS-2340)
Date: 2026-12-13/14 · Dispatch: dispatch-wt-20261213-173652 (con01, impl+data)
+ dispatch-wt-20261214-093841 (con01, runs+report — attempt-1 worktree was
reaped-dirty, salvaged wholesale)
Research-only — NOT wired into live jobs; daily-job wiring is a separate
later decision. Builds on merged `--label{up,dn,abs2}` machinery (OPS-2309).

## Question

Tony's YLG position is THB-settled — the USD-leg hazard score misses
baht-driven jumps. Recon (devin session 2026-12-13, card comms): on the
2003-12→2026 XAU/THB window, h5 up-jumps 660 vs USD-leg 551 (+20%);
253 THB-only up-jump days vs 144 USD-only; amplification era-dependent
(THB/USD jump ratio 1.86 in 2009-15, ~1.11 in 2003-08, 0.90 post-2016).
This card: extend `research/jump_hazard.py` with a THB-leg label set +
baht features and test whether the credit-complex precursor transfers.

## Implementation — `--leg {usd,thb}`

`research/jump_hazard.py` gained `--leg` (default `usd`, unchanged
behavior/filenames for the OPS-2309 daily chain):

- `--leg thb` builds the master frame as the inner join of
  `data/xau_usd_spliced.csv` (1991+, GC=F after 2000-08-30) and
  `data/usd_thb_x_full.csv` (Yahoo THB=X, 2003-12-01→2026-12-11) →
  **5,083 return days, 2003-12-02→2026-12-11** (recon's "5,084-day
  overlap" counts the first price row; the first return needs one diff).
  Label target = `xaut_ret` = log returns of XAU·USDTHB (THB per oz).
- Labels: same three families (`up`/`dn`/`abs2`, ±2.5% / top-2%|r|)
  computed on `xaut_ret`; `--label` selects as before.
- THB-leg feature set `A_thb_local` (20 cols): `xaut_*` engineered
  (rv5/20/60, vov, rv_ratio, mom5/20) + USD-gold component
  (`xau_rv20`, `xau_mom5`) + baht leg (`thb_rv5/20/60`, `thb_rv_ratio`,
  `thb_mom5/20`, **`thb_dd52`** = USDTHB drawdown from trailing-52w
  high — 0 = baht at cyclical weakness) + shared aux (cot, sentiment,
  GLD basis, kNN on `(thb_ret, xaut_ret)`).
- `B_credit_fred` is **identical** across legs — that is the transfer
  test. `AB_thb_combined` = A+B.
- Outputs suffixed `thb_`: `jump_hazard_thb_{label}.csv`,
  `jump_hazard_report_thb_{label}.json`,
  `jump_hazard_preds_thb_{label}_*.csv` — the accumulating
  `jump_hazard_{up,dn,abs2}.*` USD-leg series is untouched.
- Same PIT discipline, monthly walk-forward, incremental ckpts, sticky
  primary. Ran with `JH_MIN_POS=4` (same as OPS-2300 analysis).

### Same-window USD-leg baseline

To remove the window confound (published USD-leg results are on the
2011+/2014+ window), a baseline run used `--leg usd` against a scratch
`--data data/usd_ext_baseline/` whose `xau_usd.csv`/`usd_thb.csv` are
the spliced/X_FULL series restricted to the identical 5,084 dates —
same features (`A_gold_local`), same labels on `xau_ret`, same window.

## Base rates (5,083-day THB-leg window)

| label | h=1 | h=5 |
|---|---|---|
| THB-leg up-jump r > +2.5% | 2.87% (146) | **12.58% (639)** |
| USD-leg up-jump (same window) | 2.42% (123) | 10.69% (543) |
| THB-leg down-jump | 3.01% (153) | 13.37% (679) |
| THB-leg abs2 (top-2% \|r\|) | 2.01% (102) | 8.53% (433) |

USD→THB up-jump event ratio: **1.19× (h1), 1.18× (h5)** — reproduces
the recon's ~+20% (their 660/551 vs my 639/543; residual delta is the
5,084-vs-5,083 edge + THB=X fetch timing). THB-only vs USD-only h5
up-events: **246 vs 150** (recon: 253 vs 144) — baht adds real,
non-duplicate jump days.

## Results

All runs `JH_MIN_POS=4`, monthly walk-forward, pooled OOS n=4,311 (h1) /
4,307 (h5) days (~2007-06→2026-12; first ~3.4y is train burn-in). 235
monthly LR refits per primary combo. THB-leg artifacts:
`data/jump_hazard_report_thb_{up,dn,abs2}.json` + `jump_hazard_thb_*.csv`;
USD same-window baseline: `data/usd_ext_baseline/jump_hazard_report_*.json`
+ `jump_hazard_*.csv` (gitignored runtime dirs, same pattern as OPS-2300).

### Headline — does the credit precursor transfer to the THB leg?

h5 up-jump (the horizon that carried OPS-2300), identical 5,083-day window:

| leg | feature set | model | top-dec lift | top-dec rate | base | Brier vs base |
|---|---|---|---|---|---|---|
| USD (baseline) | B_credit_fred | lr | **3.32** | 37.6% | 11.3% | 0.0935 / 0.1003 ✓ |
| THB | B_credit_fred | lr | 2.67 | 35.5% | 13.3% | 0.1114 / 0.1152 ✓ |
| THB | A_thb_local | lr | **2.90** | 38.5% | 13.3% | **0.1112** / 0.1152 ✓ |
| THB | AB_thb_combined | lr | 2.60 | 34.6% | 13.3% | 0.1207 / 0.1152 ✗ |

**Yes, it transfers — but it no longer dominates.** The identical
`B_credit_fred` set still beats climatology on the THB-settled label
(Brier ✓, 2.67× top-decile lift) — credit stress precedes baht-priced
gold jumps just as it precedes USD-priced ones. But the baht-augmented
local set is stronger on this leg (2.90 lift, best Brier) and takes both
`up` primary slots; `AB_thb_combined` dilutes exactly as `AB_combined`
did in OPS-2300 (over-confident tail, Brier ✗).

dn/abs2 h5 tell the same story — THB dn primary = `A_thb_local|h5|hgb`
(2.66 lift); THB abs2 primary = `AB_thb_combined|h5|hgb` (3.39). The
credit-only legs stay mid-pack (dn `B|lr` 2.34; abs2 `B|lr` 3.19).
Full 3-set × 2-model × 2-horizon tables are in the report JSONs.

### Era stability (up h5, top-decile lift)

| era (OOS days) | THB B_credit lr | THB A_thb lr | USD B_credit lr | USD A_gold lr |
|---|---|---|---|---|
| 2007–08 (n=332) | 2.06 | 1.11 | 2.10 | 1.46 |
| 2009–15 (n=1,556) | 1.86 | 2.73 | 2.53 | 3.22 |
| 2016+ (n=2,419) | 3.07 | 2.85 | 3.52 | 2.60 |

Credit-leg lift is era-stable on both legs (~1.9–3.5 everywhere); the
local leg is era-dependent and flips between legs/eras — consistent
with recon's era-dependent THB amplification (1.86× in 2009–15). The
03-08 cells are thin (~100 events) — directional only.

### Event study — share of top-15 jumps with ≥0.90 score in prior 5d

| leg / label | h5 share | baseline any-prev5-≥90 | enrichment |
|---|---|---|---|
| THB up | 0.40 (6/15) | 0.170 | ~2.4× |
| USD up, same window | 0.60 (9/15) | 0.190 | ~3.2× |
| THB dn | 0.40 | 0.194 | ~2.1× |
| USD dn | 0.53 | 0.170 | ~3.1× |
| THB abs2 | 0.47 | 0.178 | ~2.6× |
| USD abs2 | 0.27 | 0.150 | ~1.8× |

(THB and USD event studies rank different jump sets — xaut_ret vs
xau_ret top-15 — so cross-leg shares are not apples-to-apples.)

### Feature importance — THB up h5 primary (`A_thb_local|lr`, 235 refits)

Top |mean coef|: `xaut_rv60` 0.52, `thb_rv5` 0.45, `xaut_rv20` 0.43,
`thb_rv_ratio` 0.39, `thb_rv60` 0.36, **`thb_dd52` 0.28**,
`xaut_rv_ratio` 0.28, `cot_mm_pctile` 0.26 — four of the top eight are
baht-leg features; `thb_dd52` (USDTHB drawdown from trailing-52w high)
is a channel the credit leg cannot see.

### Current state (last scored day 2026-12-11)

- `jump_hazard_thb_up.csv`: score_h1 **0.825**, score_h5 **0.881**
  (`A_thb_local|lr`); top contributors `thb_rv60,xaut_rv20,xaut_vov` vs
  `thb_dd52,knn_dist_pct,xau_rv20`.
- `jump_hazard_thb_dn.csv`: score_h1 **0.976**, score_h5 0.726.
- `jump_hazard_thb_abs2.csv`: score_h1 0.897, score_h5 **0.972**
  (`AB_thb_combined|hgb`, credit-led: fred_vix/dfii10/hy_oas_d20).
- USD-leg same-window up baseline: score_h1 0.817, score_h5 0.683.

THB-leg gauges run hotter than the USD leg right now — baht vol
(`thb_ret` +0.68% on 12-11, baht weakening → XAU/THB bid) is feeding the
local features. Informational only; no alert wiring per card spec.

### Verdict

- **Credit precursor transfers** — `B_credit_fred` still beats
  climatology on the THB-settled label with era-stable lift; the
  safe-haven bid shows up in THB terms too.
- **But the THB leg's edge is local** — baht-stress features (rv,
  drawdown) carry the `up`/`dn` primaries; adding credit on top dilutes
  (same pattern as OPS-2300).
- **Coverage gain is real** — +19% more h5 up-jump events (639 vs 543)
  and 246 THB-only vs 150 USD-only h5 days; for a THB-settled book the
  THB score sees jump days the USD score cannot.
- Recommendation unchanged in kind: informational/paper tier. If a
  later card wires it, run `--leg thb --label {up,dn,abs2}` alongside
  the USD chain — outputs are `thb_`-namespaced and do not disturb the
  accumulating USD series.

## Caveats

- Window extends OOS back to ~2007 — includes 2008 GFC, 2013 taper,
  2020 COVID, 2022 tightening. Longer OOS = more regimes but also more
  selection surface; primaries are argmax-lift on the same OOS data
  (disclosed, same as OPS-2300).
- `xau_usd_spliced.csv` is GC=F after 2000-08-30 + Perth-gold splice
  before (meta: overlap_basis_median −0.34%); pre-2000 splice noise is
  outside this window anyway (THB=X starts 2003-12).
- FRED coverage on the extended window: BAA10Y/VIX/STLFSI from start;
  DFII10 2003+; DTWEXBGS 2006+; SOFR/EFFR 2018+; HY OAS 2023-12+ —
  early windows lean on the long-history backbone, same as before.
- Aux features degrade gracefully pre-coverage (COT 2006-06+, GLD
  2004-11+, sentiment ~2026-12 → effectively unevaluated).
- h1 remains the weak horizon (single-day headline surprises); the
  h5 credit signature is the one that mattered in OPS-2300.
- FRED `DTWEXBGS` + `STLFSI4` fetches timed out from con01 at run time
  (fredgraph.csv stream resets); both fell back to the staged cache
  (last obs 2026-12-04) — only the final ~7 sessions of those two
  features are stale-ffilled; OOS eval impact nil, disclosed for
  reproducibility. All other FRED series came from fresh cache.
- dn/abs2 h5 primaries include HGB combos whose Brier ≥ climatology —
  primaries are argmax-lift by design (disclosed selection, same as
  OPS-2300); read lift and Brier separately.
- `usd_thb_x_full.csv` is Yahoo THB=X; the lab's `usd_thb.csv` is a
  different source (~0.1% close diffs) — THB leg uses THB=X
  consistently across the whole window.

## Reproduce

```bash
cd experiments/gold-thb-usd-causality
python3 -m venv .venv && .venv/bin/pip install pandas numpy scikit-learn
# data/ needs: xau_usd_spliced.csv, usd_thb_x_full.csv, cot_gc.csv,
# gld_flows.csv, news_sentiment_{xau,thb}.csv, fred_*.csv (auto-fetch)
JH_MIN_POS=4 .venv/bin/python research/jump_hazard.py --leg thb --label up
JH_MIN_POS=4 .venv/bin/python research/jump_hazard.py --leg thb --label dn
JH_MIN_POS=4 .venv/bin/python research/jump_hazard.py --leg thb --label abs2
# same-window USD baseline (scratch dir, gitignored):
.venv/bin/python research/jump_hazard.py --leg usd --label up \
    --data data/usd_ext_baseline
```
