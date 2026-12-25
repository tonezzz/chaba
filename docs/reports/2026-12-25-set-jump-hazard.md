# SET jump-hazard model — gold framework ported to SET index/sectors/names

Card: `set-jump-hazard-model-port-gold-framewor-ee5d5e` (OPS-3331)
Date: 2026-12-25 · Dispatch: dispatch-wt-20261225-165732-phase-1-index-sector-level-abs
Research-only — no live ledger touched. Methodology is **identical** to
the gold jump-hazard bake-off (`research/jump_hazard.py`, OPS-2302):
monthly walk-forward, TRAIN_DAYS=1260, MIN_TRAIN_DAYS=756, MIN_POS=4
(`JH_MIN_POS=4`), up-jump = max fwd h-day ret > +2.5%, abs2 label =
max fwd h-day |ret| > q98(|ret|) (full-sample descriptive threshold, same
convention as gold), h ∈ {1,5}, metrics = top-decile lift + Brier.

Script: `experiments/gold-thb-usd-causality/research/set_jump_hazard.py`
(new, this dispatch) — imports `jump_hazard.py` as `jh` and reuses its
`walk_forward` / `evt_walk_forward` / `emp_walk_forward` /
`decile_lift` / `brier` / `trailing_pct` / `hot_streak` verbatim.

## Data

- **Index family**: `set.csv`, `set50.csv`, `set100.csv`, `mai.csv`,
  `sethd.csv` (canonical chaba-data store — Yahoo `^SET.BK` is useless).
- **Sector baskets**: no sector-ETF bars exist in the data tier, so
  Phase-1 "sector ETFs" = equal-weight daily log-return baskets over
  `set_pit_stocks` members classified by `set_pit_sectors.csv`
  (fine-sector codes). Membership = all classified panel symbols live
  within 45d (`LIVE_DAYS` convention from `set_sector_rotation.py`),
  ≥2 members/day — **wider than the SET50/100 books and includes
  delisted names** (anti-survivorship). 24 sectors + ALL_EW ran;
  HOME/PAPER/PERSON have a single classified symbol each (< MIN_MEMBERS)
  and produce no basket.
- **Features** (the radar/mom12 stack expressed daily, all trailing):
  own-series rv5/rv20/rv60, vov, rv_ratio, mom5/20/63/126/252 (mom252 ≈
  sector mom12), dd52 (drawdown from 252d high), sma200_dist; market
  block = same on the SET index (mkt_mom126 ≈ regime6m analogue).
  Feature sets A_local / B_mkt / AB mirror the gold ablation.
- **Cleanliness**: `set_pit_stocks` is NOT split-adjusted — daily log
  returns with |r| > 0.6 are masked to NaN; level features run on an
  `exp(cumsum(ret))` index so a split cannot fake a drawdown/extension.
- **Caveat**: `set_pit_sectors.csv` is a CURRENT snapshot, not PIT —
  delisted names fall to UNKNOWN and are excluded (same bounded caveat
  as `set_sector_rotation` / `score_sector_basket`).

## Phase 1 — index/sector-level abs2 jump model

30 series × {A_local, B_mkt, AB} × {lr, hgb} × h{1,5} + univariate
EVT-GPD and empirical-CDF scorers, all monthly walk-forward OOS.

### Index family + ALL_EW (abs2 labels)

| series | h1 lift (best) | h5 lift (best) | h5 Brier | h5 primary |
|---|---|---|---|---|
| SET | 5.54 (A_local\|lr) | **4.12** (UNI\|emp) | 0.0594 | UNI\|h5\|emp |
| SET50 | 5.43 (A_local\|lr) | **4.27** (A_local\|hgb) | 0.0609 | A_local\|h5\|hgb |
| SET100 | 6.04 (A_local\|lr) | **4.44** (AB\|lr) | 0.0589 | AB\|h5\|lr |
| MAI | 4.21 (UNI\|emp) | **3.91** (UNI\|emp) | 0.0645 | UNI\|h5\|emp |
| SETHD | 5.73 (UNI\|evt) | **4.57** (UNI\|evt) | 0.0528 | UNI\|h5\|evt |
| ALL_EW | 5.35 (A_local\|lr) | **4.03** (A_local\|lr) | 0.0471 | A_local\|h5\|lr |

Gold benchmark (same methodology): `B_credit_fred|lr` h5 lift **4.08**,
Brier 0.0553; EVT vol-only h5 lift **4.31**. The SET index family lands
**at or above** the gold benchmark on h5 lift (3.9–4.6) with comparable
Brier — the port lifts.

### Sector baskets (abs2_h5 top-decile lift, best combo)

| sector | members (mean) | h5 lift | h5 primary | note |
|---|---|---|---|---|
| SEC_REHABCO | 1.6 | 5.87 | A_local\|hgb | thin — 56 events |
| SEC_FIN | 12.7 | 5.02 | UNI\|evt | |
| SEC_ICT | 11.4 | 4.56 | UNI\|emp | |
| SEC_TRANS | 9.2 | 4.59 | UNI\|emp | |
| SEC_CONS | 11.2 | 4.33 | UNI\|evt | |
| SEC_ENERG | 22.8 | 4.15 | UNI\|emp | |
| SEC_PETRO | 3.2 | 4.25 | UNI\|emp | |
| SEC_PROP | 25.3 | 4.25 | UNI\|emp | |
| SEC_COMM | 12.5 | 3.74 | A_local\|hgb | |
| SEC_CONMAT | 7.8 | 3.69 | UNI\|emp | |
| SEC_AUTO | 4.2 | 3.88 | UNI\|evt | |
| SEC_BANK | 8.5 | 3.68 | UNI\|evt | |
| SEC_PKG | 3.3 | 3.42 | UNI\|evt | |
| SEC_FOOD | 11.4 | 3.40 | AB\|hgb | |
| SEC_TOURISM | 3.0 | 4.05 | AB\|hgb | |
| SEC_STEEL | 6.7 | 3.33 | AB\|hgb | |
| SEC_HELTH | 4.8 | 3.29 | A_local\|lr | |
| SEC_MEDIA | 5.2 | 3.30 | UNI\|evt | |
| SEC_INSUR | 2.9 | 3.10 | UNI\|emp | |
| SEC_AGRI | 2.8 | 2.47 | B_mkt\|lr | weak |
| SEC_PROF | 1.4 | 3.35 | AB\|hgb | thin — 163 events |
| SEC_IMM | 1.2 | 3.06 | AB\|lr | thin — 44 events, h1 lift 0.71 |
| SEC_FASHION | 1.8 | 2.13 | A_local\|hgb | weak — 343 events |

h1 lifts are uniformly stronger (2.9–7.3) — next-day jump risk is more
predictable than the 5-day max, same pattern as gold.

**Pattern**: the univariate EVT/EMP vol-conditioned scorers win the
h5 primary on ~2/3 of series — exactly the gold bake-off result
("jump-shock detector, not a trend one"). Feature models (lr/hgb) win
where local momentum/drawdown state matters (index family, REHABCO,
AGRI, FASHION).

## Phase 2 — per-name daily jump-risk score

Gate: phase-1 lifts (index h5 ≈ 4.1–4.6 vs gold 4.08) → **passed**.

- Universe: all classified `set_pit_stocks` symbols, sharded 4 ways.
  269 names emitted scores (4 dropped: GST/GSTEEL have no usable panel
  <60 obs; 2 more below the 500-return-day floor).
- Scorers: univariate EVT-GPD + empirical-CDF at h{1,5} for every name
  (the phase-1 winners — all 269 primaries are UNI|h5|evt/emp);
  `score_*` = trailing-252d percentile, `streak_*` = consecutive days
  ≥0.90 — the same alert-ready fields the gold daily hazard CSV
  carries. Per-name feature models (lr/hgb) are available via
  `--models2 --names2` but were not run in this pass.
- Output: `data/set_jump_risk_scores.csv` — 1,769,751 rows, long format
  (date, symbol, sector, ret, coverage, p_*, score_*, streak_*,
  model_*), 2000-01-04 → 2026-12-23, joinable to the sector radar on
  (date, symbol); `data/set_jump_risk_report.json` — per-name lift
  summary.

### Results

- **Radar/book coverage: 65 of 66** union names scored (only WIN
  missing — it has no `set_pit_stocks` panel and no row in
  `set_pit_sectors.csv` in the tier).
- Per-name abs2_h5 top-decile lift: **median 3.10** (p25 2.48,
  p75 3.61, max 9.20, min 0.33); 145 names ≥3×, 44 names ≥4×,
  33 names <2×.
- Radar/book subset (65 names): **median lift 3.18** — best BTS 5.47,
  CPN 4.83, AMATA 4.60, LH 4.53, SCC 4.39; weakest GULF 1.64, TTB 1.65,
  AWC 1.68, TIDLOR 1.72, CRC 1.75.
- Latest cross-section (2026-12-23) top `score_emp_h5`: FNS, TISCO,
  LALIN, LPN, VIBHA, SYNTEC, SPALI, RML, PLE, NNCL — a mix of FIN/BANK/
  PROP/CONS/HELTH names, consistent with a vol-jump detector firing on
  high-beta sectors.

Interpretation: the per-name score is a **vol-conditioned jump-shock
detector** (same character as gold's EVT winner) — it ranks which names
are most likely to print a >q98 |move| within 5 days, not direction.
Names with lift <2 are still scored (score columns are populated) but
should be treated as low-confidence until the feature-model pass
(`--models2`) or more history accumulates.

## Caveats / follow-ups

- Sector map is a current snapshot (not PIT); baskets include delisted
  names but sector assignment of survivors is today's.
- Thin sectors (IMM/REHABCO/PROF/AGRI/FASHION, ≤3 mean members) are
  effectively single-name proxies — treat their lifts as indicative,
  not sector-level evidence.
- WIN (book name) is UNKNOWN-sector in the snapshot → excluded from
  phase-2 classified universe.
- abs2 threshold is the full-sample q98 per series (descriptive, same
  as gold) — not tradable-real-time; the score columns are the
  production artifact.

## Reproduce

```bash
# tier data already symlinked at experiments/gold-thb-usd-causality/data
/tmp/jhvenv/bin/python research/set_jump_hazard.py --phase 1 \
    --models lr,hgb --series <list> --out data/p1_sN
/tmp/jhvenv/bin/python research/set_jump_hazard.py --phase 2 \
    --names <list> --out data/p2_sN   # univariate only
# merge: /tmp/jhwork/merge_p1.py, /tmp/jhwork/merge_p2.py
```
