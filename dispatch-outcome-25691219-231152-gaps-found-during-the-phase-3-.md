# Dispatch outcome — geopolitical-risk-phase21-catalog-repair

Card: `geopolitical-risk-phase21-catalog-repair` — repair the 5 gaps the
Phase-3 geopolitical event study found
(`docs/reports/geopolitical-risk-event-study-2026-12-19.md`).

## What changed

All work in `experiments/geopolitical-risk-events/`; pipeline re-run
end-to-end (fetch → battery_cars → event_study → analyze_battery).

1. **Split-unadjusted SET PIT prices** — fixed at the source AND kept the
   screen. `fetch_prices.py` now writes TR-adjusted `adjclose` for SET
   names from the sibling `set_pit_stocks_tr/` total-return panel (split+
   dividend+rights adjusted; verified 0 TR gaps on all 20 matrix names),
   with a `split_adjust()` corporate-action detector as fallback and the
   local `set.csv` index for `^SET.BK`. The |log ret|>0.6 screen is baked
   into `event_study.py`/`battery_cars.py` permanently and upgraded to
   **per-window** screening: an artifact in the estimation span drops the
   pair (beta poisoned); an artifact inside a post-event window NaNs only
   the windows containing it. `ffill_capped()` (90-day cap) stops ffills
   bridging calendar holes. Re-run flags: 9 rows — BANPU's 2026-08-04
   post-halt repricing (+0.97 across a 13-day trading halt, unrecorded
   corporate action) and PCG's real −0.74 bankruptcy crash (2019-01-14);
   PCG keeps every clean window.
2. **CPAXT** — resolved via `PREDECESSORS = {"CPAXT": "MAKRO"}` lineage
   splice in `fetch_prices.py`: MAKRO PIT history (1994→2023-06) + Yahoo
   `.BK` tail (CPAXT listed 2024-10-03). The ~15-month CPAXTT-era hole is
   left empty and `ffill_capped` refuses to bridge it — pre-2024 events
   measure MAKRO's actual history; hole-era events miss honestly.
3. **accident attribution** — `affected_firm` (required) +
   `affected_ticker` (empty allowed for private/multi-firm disasters)
   added to `catalog/RUBRIC-GEO.md` schema; backfilled on all 15
   accident_disaster events (7 with tickers: PCG, HE, 7203.T, 2222.SR,
   ENKAI.IS, SISE.IS, 4063.T, GOGL.OL). `paired()` now admits
   `affected_ticker ∩ matrix` directly (announcer leg) alongside
   `accident_disaster:*` channel peers.
4. **exposure_channels vocabulary** — `accident_disaster:{energy,
   commodities,tourism,airlines,retail,logistics,autos,tech_hardware,
   financials}` added to 25 companies; PCG + HE appended as announcer
   entries → matrix now 40 companies (20 SET + 20 US).
5. **cluster-id** — `cluster_id` on 70 events forming 24 clusters
   (CL-TARIFF-2018, CL-CN-FX-2015, CL-JCPOA-2018, CL-IRAN-WAR-2026, ...);
   `n_clusters` reported per battery cell (effective n =
   n_events − Σ(len(cluster)−1)).

## Result / verification

- `fetch_prices.py`: 43/43 ok, 0 fails — 20 SET pit+tr (0 tr gaps),
  CPAXT splice 7,533 rows + Yahoo tail, 20 US + benchmarks.
- `battery_cars.py`: car_all 37,100 rows / 137 events / 39 tickers;
  placebo 1,120; `car_artifact_flags.csv` = the 9 expected hits.
- `event_study.py`: 7,259 obs, 43 misses (window-edge on early US
  events, honest sparse/edge misses); accident_disaster now 175 obs.
- `analyze_battery.py`: `battery_results.json` written. **H5 is now
  testable** (was inconclusive-by-construction): 2 events with both
  announcer and peer CARs — GEO-0027 Camp Fire→PCG (m5p20 CAR −0.65) and
  GEO-0077 Lahaina→HE (−1.11); announcer-minus-peer diff −0.90, both
  announcers negative vs ~flat peers, binomial p=0.25 at n=2 — direction
  supports, still low-n. All other verdicts unchanged (H1 weak+,
  H2/H4 refuted, H6 supported, H7 refuted).
- Commits on `dispatch/25691219-231152-...`: catalog/code changes were
  captured in the session-compaction commit `f140ed1fbb7`; this session's
  per-window screen + H5 + report/jobs trail committed as `61e5525f7a5`.
- Report addendum: `docs/reports/geopolitical-risk-event-study-2026-12-19.md`
  §Phase-2.1 repair. Job trail:
  `docs/ssot/jobs/experiments/2026-12-19-geopolitical-risk-phase21-catalog-repair.yml`.

## How to verify

```
cd experiments/geopolitical-risk-events
python3 fetch_prices.py --set-pit-dir $DATA_DIR/gold-thb-usd-causality/data/set_pit_stocks \
    --set-index $DATA_DIR/gold-thb-usd-causality/data/set.csv
python3 event_study.py --pairing exposure
python3 battery_cars.py
python3 analyze_battery.py
```

Then inspect `data/car_artifact_flags.csv` (9 rows), `data/car_all.csv`
(`cluster_id` column populated), `data/battery_results.json`
(`screened.tests_market.H5.n_testable_events == 2`, `n_clusters` per
cell), `catalog/events.jsonl` (`affected_firm` on all accident events,
`cluster_id` on 70), `exposure-matrix.yaml` (40 companies).

spec_coverage:
  - item: "1. set_pit_stocks split-unadjusted — back-adjust store OR bake |log ret|>0.6 screen permanently"
    status: done
    note: "Both: TR-panel adjclose for SET (0 gaps) + permanent per-window 0.6 screen in event_study/battery_cars; 9 residual flags documented"
  - item: "2. CPAXT missing from set_pit_stocks — add PIT coverage or drop from matrix"
    status: done
    note: "PREDECESSORS MAKRO->CPAXT splice + Yahoo .BK tail; 15mo hole honestly empty via ffill_capped"
  - item: "3. accident_disaster lacks firm attribution — schema field + backfill 15 events"
    status: done
    note: "affected_firm/affected_ticker in RUBRIC-GEO.md; all 15 events carry affected_firm, 8 carry tickers (rest private/multi-firm per rubric)"
  - item: "4. exposure_channels lacks accident/disaster vocabulary"
    status: done
    note: "accident_disaster:* channels on 25 companies + PCG/HE announcer entries; accident obs ~0 -> 165"
  - item: "5. clustered events counted as independent — add cluster-id"
    status: done
    note: "cluster_id on 70 events / 24 clusters; n_clusters per battery cell"
  - item: "DONE WHEN: split screen merged or prices back-adjusted; CPAXT resolved; attribution field + backfill; cluster-id on clustered events"
    status: done
    note: "All four done-when clauses verified in regenerated data/ outputs"

lessons:
  - "Per-window artifact screening beats per-pair: real extreme moves (PCG -0.74 bankruptcy crash) only contaminate windows containing them — estimation-span hits still drop the pair."
  - "TR panel (set_pit_stocks_tr) is rebuilt nightly by paper jobs — fine as a fetch source but document the dependency; it also missed BANPU's 2026-08-04 post-halt repricing (+0.97), which the screen caught."
  - "Lineage splices need an explicitly uncapped hole: ffill_capped(90d) refuses to bridge the 15-month CPAXTT gap — correct, but expect :sparse/:window-edge misses for hole-era events."
  - "Matrix expansion changes screen exposure: adding PCG surfaced a real >0.6 crash the 38-name matrix never had — validate artifact flags after any matrix change."
  - "Dispatch compaction commits the worktree mid-session — check git log before assuming uncommitted work is lost."
