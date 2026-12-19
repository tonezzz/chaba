# dispatch outcome — fleet-vitals-mddb-collection-growth (attempt 2)

## What changed

`scripts/chaba/fleet-status.py` now collects per-store mddb sizes on
idc03 and renders them under host-vitals, per card
`fleet-vitals-mddb-collection-growth` (SYS-0066). Prior attempts died
as executor crashes (exit=1 in ~4s, zero commits — verified via card
comms), not code problems; this run implemented cleanly.

- **`collect_mddb()`** — parallel fail-soft GET of `/v1/stats`
  `databaseSize` for the three idc03 mddb instances
  (`MDDB_STORES`: mddb:11023, ops:11026, cms:11027 on
  `http://100.102.134.91`, tailnet; `MDDB_FLEET_BASE` env override).
  ~60–110ms per call, 12s timeout, per-store err never crashes.
- **Granularity decision** — mddbd exposes per-*instance* size only;
  each container is one bbolt file so per-collection bytes are not
  measurable. The card's render example (`cms 74G ops 42G mddb 17G`)
  matches instance names, so store=instance is the accurate ceiling.
  Chose mddbd-reported size over `ssh du ~/.config/containers/mddb*/data`:
  cheaper, live, and it excludes stale residue (mddb-ops has a 36G
  `mddb.db.precompact-*` file — real disk, not store growth).
- **Snapshots** — `record_vitals_snapshot()` writes an `"m"` map
  ({store: bytes}) into the existing `~/.local/state/fleet-vitals.jsonl`
  (30d retention kept). `mddb_growth()` reuses the disk_forecast
  least-squares bytes/day→week extrapolation over 14d; needs ≥2
  points spanning ≥18h.
- **Render** — `- mddb: cms 24G ops 7.9G mddb 7.5G` under the
  host-vitals table (size desc); `(+/-NG/wk)` when |week|≥0.5G;
  `!` + `! mddb growth warn: <store> +XG/wk (Y%/wk) exceeds 5G/wk /
  20%/wk` when over either threshold (positive growth only — shrink
  renders `(-NG/wk)` and never trips). All-down renders
  `- mddb: unreachable (<err>)`.
- **Docs** — `ssot.jobs.yml` chaba-fleet-status note declares the
  third live probe; units/render-jobs unchanged (exec path same,
  code lands via chaba-repo-sync). Job trail:
  `docs/ssot/jobs/monitoring/2026-12-19-fleet-vitals-mddb-collection-growth.yml`.
- **Tests** — 9 new cases in `tests/ops/test_fleet_status.py`
  (collect fail-soft, growth math, render sort/annotate/warn/
  shrink/unreachable). 19/19 pass.

## Result / verification

- `python3 scripts/chaba/fleet-status.py --check` on mn01 renders
  `- mddb: cms 24G ops 7.9G mddb 7.5G` — sizes match live
  `/v1/stats databaseSize` exactly.
- Synthetic 8-day snapshot: +2G/day cms → `week_gib=14.0,
  week_pct=58.3` → `cms 24G (+14G/wk!)` + warn line. Shrink case
  renders `(-14G/wk)` with no warn.
- Commit `7d4520cf021` on `dispatch/20261219-103029-extend-the-host-vitals-probe-a`
  (not pushed — merge-sweep owns that).

## Caveats for done-when

- "Next digest shows mddb collection sizes" → yes, first 07:35 run
  after repo-sync lands sizes.
- "with growth deltas" → deltas need ≥2 daily snapshots by design;
  `(+/-NG/wk)` appears from the *second* digest after deploy
  (~Dec 21). Cannot be accelerated without fabricating history.
- "a >threshold collection produces a warn finding" → verified
  synthetically + unit-tested; will fire on real data once history
  accumulates and a store actually trips.

## Side finding (posted to card)

mddb-ops on idc03 carries a stale 36G `mddb.db.precompact-1797575962`
residue file (2026-12-18) — real disk pressure, not store growth;
cleanup belongs to the mddb-ops-maintenance playbook.

lessons:
- mddbd /v1/stats databaseSize == live mddb.db file size, per-INSTANCE only; no per-collection byte size exists (one bbolt file per container)
- prior dispatch fails were executor crashes (exit=1 ~4s, zero commits) — read card comms before assuming a code problem
- growth-rate features need ≥2 snapshots before any delta renders — done-when should budget an extra digest day
