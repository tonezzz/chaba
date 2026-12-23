# Geopolitical-risk event study — Phase 3 results

Card: `geopolitical-risk-phase3-event-study` · Date: 2026-12-19 · Phase: **3 of 4**
Pre-registered battery: `experiments/geopolitical-risk-events/HYPOTHESES.md`
(frozen 2026-12-19 before any run — no post-hoc window/type/sector changes).

## TL;DR — verdicts

| # | Hypothesis | Verdict | Headline |
|---|---|---|---|
| H1 | Exposure map predicts sensitivity | **supported (weak)** | beta≥2 \|CAR\| 5.8% vs beta≤1 3.9% (event-paired p<0.001); ρ=0.12. Ranks *volatility*, not sign. |
| H2 | Sanctions transmit to targeted firms | **refuted** | exposed−peer diff flips **positive** (+1.2%) after artifact screen; raw −8% was a split artifact. |
| H3 | Trade war hits import-dependent sectors | **inconclusive (low effective n)** | import-dep −1.3% (p=0.55), export-dep +2.3% (p=0.11 sign) — direction as predicted, underpowered. |
| H4 | Conflict: defense up, tourism down | **refuted** | defense mean CAR **negative** (−0.7%); tourism −0.6%; both sign tests ~coin-flip. |
| H5 | Accident is company-specific | **inconclusive-by-construction** | catalog has no announcer/firm field; 0 paired obs. |
| H6 | Thailand transmission weak | **supported** | SET \|CAR\| ~25% smaller than matched US (median ratio 0.87, p≈1e-7) — the expected-null candidate confirmed. |
| H7 | Regulatory shocks re-rate with lag | **refuted** | mean CAR ≈ 0 in every window; m5p60 "peak" is mechanical window-length variance, not re-rating. |

**Battery-level result: zero of the 42 type×window cells survives the
Bonferroni deflated bar (p_bonf < 0.05 needs nominal p < 0.0012; best cell
p ≈ 0.028).** Geopolitical events move the measured names more than random
dates (placebo percentiles ≈ 0 for several cells), but no single
hypothesis×window cell is defensible as standalone alpha after multiplicity.

## Method (as pre-registered)

- Engine: `experiments/geopolitical-risk-events/event_study.py` machinery —
  market-model CAR, estimation window [-60,-11], windows
  pre10/day0/m1p1/m5p1/m5p5/m5p20/m5p60. SET names vs `^SET.BK` on the SET
  calendar; US names vs SPY on the US calendar.
- Pairing: `exposure_channels` TYPE:SCOPE matching (`--pairing exposure`),
  plus the political_tension/sovereign_stress country fallback — identical
  to the shipped engine.
- Data: 38 matrix firms (20 SET + 18 US; 36 produced CARs), 138 catalog
  events, 2015–2026. SET prices from the local `set_pit_stocks` PIT store
  (`chaba-data/gold-thb-usd-causality/data`), US from Yahoo adjclose.
- **Factor-beta control:** every CAR recomputed with an extended regression
  `stock ~ market + Brent + fx` over the same estimation window (fx =
  USD/THB for SET names, DXY for US names; factors from the same chaba-data
  tier). `car_ctl` = residual CAR. Reported as "ctl" below.
- **Placebo:** 8 random event-free dates per ticker per exchange calendar
  (±40 trading days excluded around every catalog event), same pipeline →
  1,008 placebo obs. Placebo percentile = bootstrap share of placebo cell
  means as extreme as the real cell mean.
- **Deflation:** 6 event types × 7 windows = 42 cells; Bonferroni bar
  p < 0.0012 (|t| ≈ 3.24). Per-cell p_bonf = p × 42 reported in the tables.
- **Artifact screen (disclosed robustness cut, NOT a hypothesis change):**
  the SET PIT store is **unadjusted for splits/bonus issues** — e.g. PTT
  2018-04-24 prints 572→58 (10:1 split) as a −2.29 log "return". Any
  (event,ticker) pair whose estimation+event span contains a |daily log
  return| > 0.6 (~1.8× price ratio — impossible for these large caps;
  COVID-era airline moves top out ≈0.5) is dropped: **45 of 4,914 pairs
  (~0.9%)**. Raw and clean results are both reported; clean is primary.
  Full flag list: `experiments/geopolitical-risk-events/data/car_artifact_flags.csv`.

## Coverage

- Catalog: 138 events → 137 measured (1 event entirely outside price coverage).
- CAR layer: 34,398 obs all-pairs (34,083 clean); **5,768 exposure-paired
  obs** raw / 5,677 clean across 116 events × 36 firms.
- Misses: 40 in the exposure run — mostly `window-edge` for early-2015
  events (need 60 est. days + 60 post days inside Yahoo's 2015+ history)
  and CPAXT (see gaps).
- accident_disaster: **0 exposure-paired obs** (see H5).

## Battery cells — exposure-paired, market-model CAR (clean run; ctl = +oil+fx)

`plcp` = placebo percentile (0 = real mean more extreme than ~all placebo
means); `pb` = Bonferroni-adjusted p. **No cell has pb < 1.0.**

| type | win | n | ev | fm | mean% | med% | t | p | plcp | ctl mean% | ctl t |
|---|---|---|---|---|---|---|---|---|---|---|---|
| hot_conflict | pre10 | 268 | 25 | 19 | +0.34 | −0.00 | 0.95 | .343 | .191 | +0.33 | 0.98 |
| hot_conflict | day0 | 264 | 25 | 19 | +0.26 | +0.07 | 1.88 | .061 | .032 | +0.15 | 1.08 |
| hot_conflict | m1p1 | 268 | 25 | 19 | +0.12 | +0.01 | 0.56 | .578 | .215 | −0.00 | −0.02 |
| hot_conflict | m5p1 | 268 | 25 | 19 | −0.45 | −0.35 | −1.40 | .161 | .550 | −0.46 | −1.50 |
| hot_conflict | m5p5 | 268 | 25 | 19 | +0.17 | −0.04 | 0.39 | .697 | .051 | −0.08 | −0.20 |
| hot_conflict | m5p20 | 268 | 25 | 19 | +0.15 | +0.18 | 0.21 | .836 | 1.000 | −0.24 | −0.32 |
| hot_conflict | m5p60 | 268 | 25 | 19 | −1.93 | −2.38 | −1.30 | .196 | .069 | −2.36 | −1.62 |
| political_tension | pre10 | 311 | 24 | 36 | −0.25 | −0.07 | −0.71 | .481 | .843 | −0.32 | −0.86 |
| political_tension | day0 | 305 | 24 | 36 | +0.42 | +0.00 | 2.20 | .029 | .001 | +0.41 | 2.12 |
| political_tension | m1p1 | 311 | 24 | 36 | +0.44 | +0.27 | 1.75 | .081 | .004 | +0.43 | 1.69 |
| political_tension | m5p1 | 311 | 24 | 36 | +0.50 | +0.70 | 1.50 | .134 | .007 | +0.39 | 1.09 |
| political_tension | m5p5 | 311 | 24 | 36 | +0.21 | +0.50 | 0.51 | .609 | .034 | +0.14 | 0.31 |
| political_tension | m5p20 | 311 | 24 | 36 | +1.01 | +0.68 | 1.56 | .120 | 1.000 | +0.74 | 1.12 |
| political_tension | m5p60 | 311 | 24 | 36 | +0.73 | +0.37 | 0.58 | .562 | .727 | +0.17 | 0.13 |
| sanctions_export_controls | pre10 | 44 | 24 | 5 | −0.69 | −0.03 | −0.94 | .351 | .184 | −0.95 | −1.39 |
| sanctions_export_controls | day0 | 44 | 24 | 5 | +0.31 | +0.44 | 1.11 | .274 | .008 | +0.31 | 1.05 |
| sanctions_export_controls | m1p1 | 44 | 24 | 5 | −0.03 | −0.19 | −0.06 | .955 | 1.000 | +0.18 | 0.41 |
| sanctions_export_controls | m5p1 | 44 | 24 | 5 | −0.37 | +0.62 | −0.54 | .589 | .718 | −0.46 | −0.64 |
| sanctions_export_controls | m5p5 | 44 | 24 | 5 | −0.38 | −0.04 | −0.50 | .619 | 1.000 | −0.54 | −0.72 |
| sanctions_export_controls | m5p20 | 44 | 24 | 5 | +0.06 | +0.79 | 0.04 | .966 | 1.000 | +0.09 | 0.06 |
| sanctions_export_controls | m5p60 | 44 | 24 | 5 | +0.11 | −0.38 | 0.04 | .967 | 1.000 | +1.05 | 0.41 |
| sovereign_stress | pre10 | 58 | 9 | 17 | +0.89 | −1.45 | 0.87 | .387 | .006 | +1.33 | 1.51 |
| sovereign_stress | day0 | 58 | 9 | 17 | +0.23 | +0.26 | 0.88 | .384 | .055 | +0.07 | 0.26 |
| sovereign_stress | m1p1 | 58 | 9 | 17 | +0.25 | −0.13 | 0.54 | .595 | .053 | +0.13 | 0.27 |
| sovereign_stress | m5p1 | 58 | 9 | 17 | +1.14 | +0.05 | 1.56 | .124 | .000 | +1.19 | 1.73 |
| sovereign_stress | m5p5 | 58 | 9 | 17 | +1.75 | +0.09 | 2.11 | .039 | .000 | +1.95 | 2.48 |
| sovereign_stress | m5p20 | 58 | 9 | 17 | +2.99 | +2.16 | 2.02 | .048 | .017 | +2.99 | 2.16 |
| sovereign_stress | m5p60 | 58 | 9 | 17 | +4.99 | +5.23 | 1.64 | .106 | .000 | +5.07 | 1.77 |
| trade_tax_wall | pre10 | 130 | 34 | 8 | +0.93 | +0.31 | 1.55 | .125 | .005 | +0.94 | 1.52 |
| trade_tax_wall | day0 | 130 | 34 | 8 | −0.06 | +0.11 | −0.34 | .734 | .507 | −0.07 | −0.41 |
| trade_tax_wall | m1p1 | 130 | 34 | 8 | +0.08 | −0.04 | 0.28 | .778 | .305 | +0.08 | 0.26 |
| trade_tax_wall | m5p1 | 130 | 34 | 8 | +0.34 | +0.03 | 0.73 | .464 | .040 | +0.35 | 0.68 |
| trade_tax_wall | m5p5 | 130 | 34 | 8 | −0.11 | −0.49 | −0.17 | .864 | 1.000 | +0.07 | 0.10 |
| trade_tax_wall | m5p20 | 130 | 34 | 8 | +0.62 | +0.58 | 0.57 | .567 | 1.000 | +0.85 | 0.75 |
| trade_tax_wall | m5p60 | 130 | 34 | 8 | +1.33 | +2.57 | 0.67 | .501 | .404 | +1.53 | 0.71 |

Raw (unscreened) run differed mainly in sanctions cells — e.g.
sanctions pre10 −5.62%/m5p20 −5.07% raw → −0.69%/+0.06% clean — entirely
the PTT 2018-04-24 split artifact (GEO-0020 cluster). Full 42-cell × both
CAR variants in `experiments/geopolitical-risk-events/data/battery_results.json`.

## Per-hypothesis blocks

### H1 — mapping validity — **SUPPORTED (weak)**

- n_events 116 measured (paired), n_firms 36 (≥30 → formally evaluable),
  n_obs 811 (sev≥2, m5p5).
- Spearman β vs |CAR_m5p5|: **ρ=0.119, p=0.0007** (ctl: ρ=0.135, p=0.0001).
- |CAR| sev≥2, m5p5: beta≥2 **5.25%** vs beta≤1 **3.97%** — Welch t=3.41,
  p=0.0008; **event-paired** (57 events with both groups): 5.81% vs 3.87%,
  t=4.70, **p=1.7e-5**. Survives the deflated bar easily.
- Placebo percentile for exposed mean |CAR|: **1.00** — but beta≤1 names
  also sit at percentile ≈0.999 vs placebo, i.e. *both* groups move more
  than random dates; the map ranks sensitivity, it does not isolate
  event-specific alpha.
- Signed CAR: no directional edge (exposed −0.09% vs unexposed +0.72%,
  p=0.28) — correct: the claim is about |CAR|, not sign.
- **Reading:** the exposure matrix has real but modest predictive validity
  for *volatility around geopolitical dates*. It justifies Parts 2-4 as
  run, but a per-name trade signal should not be expected from it.

### H2 — sanctions transmit — **REFUTED**

- 24 catalog sanctions events → **13 usable** (exposed + ≥1 matched global
  peer with CARs), 25 exposed-firm obs total (PTT, XOM, LMT, NVDA, F, …).
- Clean: mean exposed−peer diff **+1.24%** (median +1.28%), 6/13 negative,
  sign-test p=0.71, t p=0.72. Controlled: +0.5%, p=0.88.
- Raw looked like −8.1% mean / p=0.37 — **entirely the PTT split artifact**
  (GEO-0020 "Rusal sanctions" day sits inside PTT's 10:1 split window).
- Direction is opposite the claim; n is thin but the sign flip after
  cleaning is the finding. Verdict: refuted at this matrix scale.

### H3 — trade war hurts import-dependent — **INCONCLUSIVE (low effective n)**

- 35 catalog trade_tax_wall events; import-dependent∩target-sector obs in
  17 events, export-dependent∩target-country in 34.
- m5p20 CAR: import-dep **−1.32%** (t=−0.61, p=0.55, sign p=0.50);
  export-dep **+2.32%** clean / +3.16% raw (sign p=0.11–0.20).
- Both legs point the predicted direction (imports down, exports up) but
  neither is significant; effective independent n is small because tariff
  events cluster (301/232 rounds weeks apart — the catalog flags
  `clustered-with`). Not rescuable without violating the freeze.

### H4 — conflict proximity by sector — **REFUTED**

- 25 hot_conflict events; m5p20 mean CAR by pre-registered sector groups:
  - defense (LMT/RTX/NOC/BA): predicted **positive** CAR; observed event-mean
    CAR **−0.75%**, only 12/24 events positive (binomial p=0.58 vs the
    predicted direction) → claim fails on sign.
  - tourism/leisure/air (AOT/BH/MINT/CPN/CCL/MAR/UAL/AAL): predicted
    **negative**; observed **−0.62%**, 14/25 negative as predicted,
    p=0.35 — right direction, no significance.
- Controlled CARs identical story (defense −1.09%, tourism −0.95%).

### H5 — accident is company-specific — **INCONCLUSIVE-BY-CONSTRUCTION**

- 15 accident_disaster catalog events, **0 exposure-paired observations**.
  The catalog schema has no announcer/firm field, and no matrix company's
  `exposure_channels` match disaster types — the paired announcer-vs-peer
  test cannot be formed. Reported, not rescued.

### H6 — Thailand transmission weak — **SUPPORTED**

- 136 events with both SET and US paired obs; m5p20 mean |CAR|:
  SET **7.53%** vs US **9.19%**; median per-event ratio SET/US **0.87**;
  mean log-ratio −0.186, **t=−5.97, p=2e-8**, bootstrap CI
  [−0.247, −0.125]; SET smaller in **68%** of events.
- Controlled (oil+fx): ratio 0.85, p=1e-7 — **not factor beta**.
- Consistent with the tech-shock precedent: global geopolitical news
  transmits to SET at roughly 3/4 the US magnitude. The honest-null
  candidate returned its expected answer — geopolitical signals belong
  in the US book, not the SET book.

### H7 — regulatory shocks re-rate with a lag — **REFUTED**

- political_tension (24 ev) and sanctions_export_controls (24 ev)
  term structures: mean CAR ≈ 0 in **every** window, both types, both CAR
  variants. pre10 clean: −0.25% / −0.69% (raw sanctions pre10 −5.6% was
  the PTT artifact).
- mean|CAR| grows monotonically with window length (m5p60 peak for both)
  — that is mechanical variance accumulation, identical for placebo
  dates; there is no nonzero "digestive re-rating" component to find.

## WHAT DID NOT WORK

- **No battery cell survives deflation.** Best nominal p ≈ 0.028
  (political_tension day0, clean) → p_bonf ≈ 1.0. The pre-registered
  42-cell bar was the right call; nominally "significant" cells
  (sovereign_stress m5p5/m5p20, hot_conflict day0) are exactly the
  data-mining flukes the bar exists to kill.
- **Sanctions "signal" was a data artifact.** Raw sanctions cells looked
  dramatic (−5.6% pre10, −5.1% m5p20, placebo_p=0.000) — 100% the PTT
  10:1 split on 2018-04-24 sitting inside the GEO-0020 event window.
  H2's raw −8% exposed-vs-peer gap evaporated to +1%. Lesson: event-study
  pipelines on unadjusted price stores need a split screen *before* any
  inference; we got lucky the artifact was this loud.
- **H5 cannot run** — schema lacks company attribution (Phase-2.1 item).
- **H3 is underpowered by construction** — clustered tariff events are not
  independent observations; 35 catalog events ≈ far fewer effective trials.
- **H4 defense leg is simply wrong-signed** — no amount of n fixes a
  negative mean where the claim required positive.
- Placebo draws for SET are effectively post-2014 only: factor series
  (Brent/USDTHB) and usable PIT history constrain the controlled-CAR
  placebo to the same span; early-SET placebo coverage is thinner.

## Factor-beta check (deliverable 2)

Every headline test rerun with `car ~ market + Brent + USD/THB (SET) /
DXY (US)`:

| test | market CAR | controlled CAR | survives? |
|---|---|---|---|
| H1 absCAR event-paired | p=1.7e-5 | p=2.0e-4 | **yes** |
| H1 Spearman | p=0.0007 | p=0.0001 | **yes** |
| H6 SET-vs-US | p=2e-8 | p=1e-7 | **yes** |
| H2 exposed−peer | p=0.72 | p=0.88 | n/a (null both) |
| H3 import leg | p=0.55 | p=0.40 | n/a |
| H4 both sectors | p>0.6 | p>0.45 | n/a |
| sovereign_stress m5p5 cell | p_bonf=1.0 | p_bonf=0.68 | no |

Nothing that was null becomes significant under controls, and nothing
significant was pure oil/USD factor beta — the two surviving results (H1
volatility ranking, H6 weak transmission) are robust to the factor set.

## Catalog/data gaps → Phase-2.1 repair card (noted, not patched)

1. **`set_pit_stocks` prices are split-unadjusted** — 10:1-style splits
   print as −2.3 log returns (PTT 2018-04-24, AOT 2017-02-09, WHA
   2015-05-06, DELTA 2023-04-28, BANPU 2013-09-26, BH 2003-10-29 +2.44).
   Either back-adjust the PIT store or make the |ret|>0.6 screen part of
   `fetch_prices.py`/`battery_cars.py` permanently.
2. **CPAXT absent from the PIT store** — fell back to Yahoo `.BK` with
   only 533 rows from 2024-10 → unmeasurable before that (window-edge
   misses). Needs PIT coverage or matrix removal.
3. **accident_disaster events lack firm attribution** — add an
   `affected_firm`/`announcer` field (or a ticker column) to the catalog
   schema or H5 stays un-runnable forever.
4. **exposure_channels vocabulary doesn't cover disaster/accident types** —
   zero pairings even where a sector channel exists.
5. **Clustered events** (301/232 tariff rounds, JCPOA exit/reimposition)
   are cataloged with `clustered-with` notes but counted as independent
   events in every test — Phase-2.1 should add a cluster-id so effective
   n is computable.

## Reproduce

```
cd experiments/geopolitical-risk-events
python3 fetch_prices.py --set-pit-dir $DATA_DIR/gold-thb-usd-causality/data/set_pit_stocks \
    --set-index $DATA_DIR/gold-thb-usd-causality/data/set.csv
python3 event_study.py --pairing exposure          # headline exposure run
python3 battery_cars.py                            # all-pairs CAR + ctl + placebo
python3 analyze_battery.py                         # battery + H1-H7 (screened run)
```

Artifacts (gitignored `data/`): `car_all.csv`, `placebo.csv`,
`battery_results.json`, `car_artifact_flags.csv`, `event_study.csv`,
`summary.json`. (Phase-2.1: the screen is permanent inside
`battery_cars.py`/`event_study.py` — there is no longer a separate
`*_clean.csv`; `car_artifact_flags.csv` lists every screened window.)

## Phase-2.1 repair — card `geopolitical-risk-phase21-catalog-repair`

All five gaps above were repaired and the pipeline re-run end-to-end
(2026-12-19, this worktree):

1. **Split adjustment** — `fetch_prices.py` now writes TR-adjusted
   `adjclose` for SET names from the sibling `set_pit_stocks_tr/` total-
   return panel (split+dividend+rights adjusted; 0 TR gaps on all 20
   matrix names), with a `split_adjust()` detector as fallback for names
   lacking TR coverage. Verified: PTT 2018-04-24 10:1 split no longer
   prints −2.3. The |log ret|>0.6 screen is ALSO baked in permanently —
   and upgraded to **per-window** screening: an artifact in the
   estimation span drops the pair (beta poisoned); an artifact inside a
   post-event window NaNs only the windows containing it. Re-run flags:
   9 hits total — BANPU's 2026-08-04 post-halt repricing (+0.97, an
   unrecorded corporate action across a 13-day trading halt) and PCG's
   real −0.74 bankruptcy crash (2019-01-14). PCG keeps every clean
   window; only m5p60 (which contains the crash) is dropped, plus one
   pair whose estimation span contains it.
2. **CPAXT** — resolved by lineage splice, not PIT-store mutation:
   `PREDECESSORS = {"CPAXT": "MAKRO"}` joins MAKRO PIT history (through
   2023-06) with the Yahoo `.BK` tail (from 2024-10-03 listing). The
   ~15-month CPAXTT-era hole stays empty — `ffill_capped()` (90-day cap)
   refuses to bridge it, so pre-2024 events measure MAKRO's actual
   history and hole-era events miss honestly (`:sparse`/`:window-edge`).
3. **accident attribution** — `affected_firm` (required) +
   `affected_ticker` (Yahoo-style; empty allowed for multi-firm/private
   disasters) added to `RUBRIC-GEO.md` schema and backfilled on all 15
   accident events. `paired()` admits `affected_ticker ∩ matrix` directly
   (announcer leg) alongside `accident_disaster:*` channel peers.
4. **Channel vocabulary** — `accident_disaster:{energy,commodities,
   tourism,airlines,retail,logistics,autos,tech_hardware,financials}`
   added to 25 matrix companies + new PCG/HE announcer entries (40
   companies total: 20 SET + 20 US).
5. **Cluster ids** — `cluster_id` on 70 events forming 24 clusters
   (e.g. `CL-TARIFF-2018`, `CL-CN-FX-2015`); effective n =
   `n_events − Σ(len(cluster)−1)` now computable — `n_clusters` is
   reported per battery cell (e.g. trade_tax_wall m5p20: 34 events →
   17 clusters).

**Re-run deltas:** accident_disaster exposure-paired obs went from ~0
to 165 (15 events, 26 firms). **H5 is now testable**: 2 events have both
announcer and peer CARs (GEO-0027 Camp Fire→PCG, GEO-0077 Lahaina→HE);
announcer-minus-peer m5p20 CAR diff = **−0.90** (both announers negative,
peers ~flat) — direction supports the claim, binomial p=0.25 at n=2 →
still low-n but formed, not inconclusive-by-construction. All other
verdicts unchanged (H1 weak+, H2/H4 refuted, H6 supported, H7 refuted).
