# Event research framework — runbook

Card `ops-event-research-framework` (OPS-2705), Tony-approved design
chat 2026-12-19. Makes event-class exploration systematic,
parallelizable, and asset-agnostic: every event class is an independent
card, classes run in PARALLEL (the framework never serializes them),
and the same machinery scores SET stocks, XAUUSD, USDTHB, and sector
baskets.

## The four layers

| Layer | Artifact | Role |
|---|---|---|
| 1 Taxonomy | `docs/ssot/event-taxonomy.yml` | master registry — one row per event class (status, verdict, n, sources, cards, last_studied) |
| 2 Store | `experiments/event-store/` | canonical `events/<class>.jsonl` shards + `store.py` (append/query/dedupe) + `import_catalogs.py` |
| 3 Pipeline | `research/event_pipeline.py` + `research/event_pipeline.classes.yml` + `research/prereg/<class>.yml` | class-parameterized CAR study: prereg → CAR → era-split → placebo → verdict |
| 4 Coverage | `scripts/event-coverage.py` → `docs/ssot/generated/event-coverage.yml` | classes × stages heatmap + cataloged-not-studied backlog + thin-n flags |

## Verdict vocabulary

| Verdict | Meaning | Action |
|---|---|---|
| `NULL` | adequately powered, no reliable effect | close the class; keep harvesting only if a new source changes n qualitatively |
| `MONITOR` | weak/underpowered signal, thin margin, or era-unstable survivor | keep harvesting; revisit at larger n or with a refined spec |
| `KILL` | powered evidence AGAINST the hypothesis (reliable opposite-sign effect) | do not pursue this direction; record so nobody re-tests it blind |
| `PROMOTE` | survives placebo + era-split + cost bar | candidate for strategy promotion — file the follow-on card |
| `n/a` | no verdict attempted yet | — |

Verdicts are per-cell first (entity × window), then the class verdict
is the BEST cell (PROMOTE > MONITOR > KILL > NULL). A single
opposite-sign cell does not sink a class that has a live candidate
elsewhere; KILL surfaces only when nothing better survives.

## Adding event class #21 (<1 hour)

1. **Taxonomy row** — add a row to `docs/ssot/event-taxonomy.yml`
   (`status: untested`, `verdict: n/a`, sources/cards as known).
2. **Harvest** — get events flowing into the store. Either:
   - write/adapt a harvester that calls `experiments/event-store/store.py`
     `append()` (harvesters are the ONLY writers — one writer per
     class), or
   - drop a catalog file somewhere and add an entry to
     `experiments/event-store/import_catalogs.py` `CATALOGS`, then run
     `python3 experiments/event-store/import_catalogs.py`.
   New sources drop into the harvest stage only — the store schema
   never changes for them.
3. **Pipeline config row** — add a row to
   `research/event_pipeline.classes.yml`: `store_class`, `anchor`
   (`ann_date` OR `effective_date` — never conflate, PIT rule),
   `asset` (`fdi_th|fdi_us|pit_th|series`), `resolver`, `windows`,
   `placebo`, `verdict`. See the header comment in that file for all
   fields. `extra_assets:` covers classes spanning universes (e.g. a
   macro print hitting Thai sectors AND USDTHB).
4. **Prereg** — write `research/prereg/<class>.yml` BEFORE scoring:
   hypothesis, events, entities, stat, windows, era split, placebo,
   verdict rule. The pipeline refuses to score without it
   (`--no-prereg` is smoke-test-only).
5. **Run** — `python3 research/event_pipeline.py --class <class>`
   (add `--quick` for a fast smoke). Outputs land in
   `experiments/fdi-sector-impact/data/event_pipeline_<class>.{csv,json}`
   (gitignored).
6. **Close the loop** — update the taxonomy row (`status`, `verdict`,
   `n_events`, `last_studied`, `cards`), regenerate coverage
   (`python3 scripts/event-coverage.py`), write the report under
   `docs/reports/` if the study deserves one.

## Store rules (PIT + dedupe)

- Schema: `{class, ann_date, effective_date, entity, entities,
  direction, source, confidence, card_ref, first_seen, market,
  title, subtype, meta}`.
- **`ann_date` and `effective_date` are separate fields, never
  conflated** — learned the hard way (MOC print was ~25d stale;
  NVDR filings were latest-day-only). Corporate-action rows have
  `ann_date=null` by design; the pipeline anchors on whichever the
  config declares.
- Dedupe key: `(class, entity, ann_date, source-hash)` —
  `import_catalogs.py` and `store.append()` are both idempotent;
  re-running imports is safe.
- Store is READ-mostly for studies; harvesters are the only writers
  (single-writer per class).
- `data/news_pool.jsonl` is a gitignored snapshot of the live
  candidate pool (10k rows) — refresh from the board-api
  `/news-candidates` endpoint or the `$DATA_DIR` mirror, don't commit it.

## Pipeline internals (what it reuses — nothing is forked)

- CAR engine: `experiments/fdi-sector-impact/event_study.py`
  (`es.car` market-model CARs, est window [-60,-11] min 30 obs,
  WINDOWS dict) + `news_event_study.py` panel augmentation.
- Stock panels: `research/scheduled_events_lib.py` (`L.bench_frame`,
  `L.load_px` on `set_pit_stocks_tr`).
- Stats: `research/anomaly_sweep.py` (`era_halves`, `pval`, `tstat`)
  + `L.ols_t`.
- Placebo: `anchor_shift` (era-matched random anchors minus
  ±`exclusion_td` around real events — sparse classes) or `all_days`
  (every valid trading day — dense monthly/quarterly/clustered
  classes where exclusion zones blanket the span; event-adjacent
  contamination biases toward NULL = conservative, same convention as
  `research/event_calendar.py`). Placebo runs once per panel covering
  all its windows, then resamples per cell.
- Series assets (`asset: series`, e.g. `xau_usd.csv`, `usd_thb.csv`)
  use a degenerate bench: CAR = window log-return vs unconditional
  mean (h11 convention). Price CSVs resolve under `$DATA_DIR` first,
  then the worktree `experiments/<data_dir>`.

## Parallelization

Each class is an independent card. The spec template generates from
the taxonomy row; the fleet drains classes in parallel. There is no
shared mutable state between class runs — the store is read-only
during studies and each class writes only its own
`event_pipeline_<class>.{csv,json}` outputs.

## Coverage

`python3 scripts/event-coverage.py` regenerates
`docs/ssot/generated/event-coverage.yml` (on-demand; wire into a
nightly job if wanted — it is read-only and takes seconds). It flags:

- `cataloged-not-studied` — events exist, nobody scored them (the
  backlog/parallel queue)
- `thin-n` — n below threshold (default 30); verdicts on these are
  MONITOR-grade at best
- `count-drift` — store count vs taxonomy `n_events` diverge >20%
- `store_orphans_no_taxonomy_row` — shards the taxonomy doesn't know

## Regression check (2026-12-19)

`macro_moc_trade` run end-to-end through the pipeline reproduced its
known verdict: **NULL** — 57 events, 2,220 obs, 42 cells
(fdi_th baskets + SET50 + USDTHB series), all cells p>0.2 vs
all-days placebo, matching `docs/reports/moc-trade-release-events-2026-12-16.md`.
Prereg: `research/prereg/macro_moc_trade.yml`.
