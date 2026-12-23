# dispatch outcome — ops-event-research-framework (OPS-2705)

Card: `ops-event-research-framework` — Tony-approved design (chat
2026-12-19): build the 4-layer framework that makes event-class
exploration systematic, parallelizable, and asset-agnostic.

Commit: `10f50acfe63` on `dispatch/25691219-173543-tony-approved-design-chat-2026`
(22 files, +10,907). NOT pushed — dispatch close-out merges it.

## What was built

**L1 — Taxonomy** `docs/ssot/event-taxonomy.yml` (title/version per
SSOT convention): 28 event-class rows with `class, label, market,
status (untested|harvested|cataloged|studied|verdict), verdict
(NULL|MONITOR|KILL|PROMOTE|n/a), n_events, sources[], cards[],
store_class, last_studied, notes`. All seed rows from the spec are
present plus 8 more discovered classes (shareholder_meeting,
political_protest, political_event, health_event, tech_shock,
geopolitical_risk, news_pool, index_review...). Verdicts seeded from
docs/reports/ findings (11 NULL, 2 MONITOR so far).

**L2 — Canonical store** `experiments/event-store/`:
`store.py` (append/query/dedupe/stats; PIT rule — `ann_date` and
`effective_date` are separate fields, dedupe key
`(class, entity, ann_date, source-hash)`), `import_catalogs.py`
(idempotent migration), `events/<class>.jsonl` shards (committed,
6.5MB — same convention as fdi-sector-impact/catalog). Import result:
**12,076 added / 6,013 dedupe-skipped → 7,876 canonical rows** across
11 shards (dividend_declaration 5805, shareholder_meeting 1582,
geopolitical_risk 138, tech_shock 96, rights_issue 93, macro_moc_trade
57, health_event 28, political_event 24, political_protest 15, fdi
33, news_event 5) + `data/news_pool.jsonl` 10,158-row pool snapshot
(gitignored). Store is read-mostly; harvesters are the only writers.

**L3 — Pipeline** `research/event_pipeline.py` (~740 lines) +
`research/event_pipeline.classes.yml` (9 class configs) +
`research/prereg/macro_moc_trade.yml`. Stages: prereg (refuses to
score without it) → store slice → CAR → era-split → placebo →
verdict. Imports, doesn't fork: `event_study.py` (es.car market-model
CARs), `news_event_study.py` (panel augment), `scheduled_events_lib.py`
(pit_th loaders), `anomaly_sweep.py` (era_halves/pval). Asset presets
`fdi_th|fdi_us|pit_th|series` + `extra_assets:` for classes spanning
universes. Placebo kinds `anchor_shift` (sparse) and `all_days`
(dense classes — exclusion zones blanket the span; contamination
biases toward NULL, same convention as event_calendar.py).

**Regression check (done-when):** `macro_moc_trade` ran end-to-end
and reproduced its known verdict — **NULL**: 57 events, 2,220 obs,
42 cells across fdi_th baskets + SET50 + USDTHB series asset, every
cell p>0.2 vs all-days placebo, consistent with
`docs/reports/moc-trade-release-events-2026-12-16.md`.

**L4 — Coverage** `scripts/event-coverage.py` →
`docs/ssot/generated/event-coverage.yml`: 28 classes, stage heatmap
(untested 9 / harvested 2 / cataloged 4 / studied 0 / verdict 13),
verdict counts (NULL 11, MONITOR 2), cataloged-not-studied backlog
(6 classes: news_pool 10162, shareholder_meeting 1582, rights_issue
93, political_event 24, political_protest 15, set_filing_catchall),
thin-n flags (election 6, news_event 5, political_* 15/24, health 28),
count-drift + store-orphan detection, per-class pipeline state
(config/prereg/last-run verdict). On-demand; read-only, seconds.

**Runbook** `docs/kb/event-research-framework.md`: layer map, verdict
vocabulary, "add class #21 in <1h" checklist, store PIT/dedupe rules,
pipeline internals, parallelization model, coverage flags, regression
record.

## How to verify

- `python3 scripts/event-coverage.py` → regenerates the matrix.
- `python3 experiments/event-store/store.py stats` → per-shard counts.
- `cd research && python3 event_pipeline.py --class macro_moc_trade`
  → reproduces NULL (full run ~4 min; `--quick` ~1 min).
- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/event-taxonomy.yml'))"`.

## Notes / follow-ups (not done, by design)

- `earnings_surprise` and `index_review` have pipeline config rows but
  their store shards aren't populated yet (pead_build_events.py →
  pead_events.csv import; rosters.jsonl diffs) — noted in config
  `harvest:` fields.
- Coverage is on-demand per spec ("nightly job OR on-demand"); wiring
  it into a nightly job is a job-card decision (install evidence
  required) — flagged in the runbook.
- `experiments/fdi-sector-impact/data` is a host-local symlink to
  `$DATA_DIR` (OPS-1742 tier); added to .gitignore so the symlink
  itself isn't committed.

lessons:
- YAML 1.1 parses bare `NULL`/`Yes`/`No` as non-strings — quote enum values like `verdict: "NULL"` in SSOT registries or safe_load silently eats them.
- Dense scheduled event classes (monthly/quarterly/clustered) leave zero clean placebo anchors under a ±60td exclusion — use an all-days pool (contamination biases toward NULL) like research/event_calendar.py does.
- Placebo candidate anchors must be filtered by panel viability (es.car's ≥30-obs est-window rule) BEFORE sampling, or sparse/short-history panels yield n_cand≈0 and every cell degrades to placebo-unavailable.
- A class can span asset universes (MOC prints → Thai baskets + USDTHB); `extra_assets:` config rows beat per-class code forks.
- SSOT pre-commit gate needs `title:`/`version:` on new registry files and flags >350-line files as bloat — refresh baseline via `node scripts/ssot-optimize.mjs` for legit growth.
