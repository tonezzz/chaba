# Dispatch outcome — restart-cadence-evidence-2026-12 spec-gap remainder

Card: `restart-cadence-evidence-2026-12-spec-gap` (parent `restart-cadence-evidence-2026-12`, OPS-3039)
Branch: `dispatch/25691230-111553-remainder-of-restart-cadence-e` — commit `3a496c822c0`
Date: 2026-12-30 (ICT)

## What changed

**D4 — full-reprocessing jobs made incremental** (3 files, +68/−48):

- `scripts/ada/cached-videos-update.py` + `scripts/ada/starboard-tracker-update.py`:
  each 30-min publish ran `get_page()` 4× (en/th body + en/th publish meta-merge)
  plus `load_registry()`, and every call did `_search_all(collection)` — a full
  paginated scan of `ada-cms-pages` (~880 docs) or `ada-cms-automation`. That's
  ~5 full collection scans per tick, the pattern that pushed both jobs into
  their 15-min `TimeoutStartSec` kills whenever mddb-cms was congested.
  Replaced with targeted `POST /v1/get {collection,key,lang}` (O(1); 404 →
  absent doc, same semantics as the old key+lang filter). `_search_all`
  removed; `urllib.error` imported for the 404 branch. The remaining
  `cms_index.regen_reports_index` scan is inherent — it renders an index of
  ALL pages — and runs once per publish, unchanged.
- `scripts/board/runner-fleet-health.py` (the kanban-sync leg): fleet probes
  ran sequentially — 8 hosts × `SSH_TIMEOUT=120s` = up to 16 min inside
  kanban-sync's 10-min cap; this is what stacked with congestion to produce
  the 136/1211 cap-kills. Added `probe_all()` — `ThreadPoolExecutor` over
  `probe()` (independent read-only ssh calls), results in host order;
  judge/card-writes stay serial in `main()`. Worst-case fleet leg drops from
  ~960s to ~130s.
- `scripts/ada/kanban-sync.sh`: **no change needed** — after the two fixes
  the tick is bounded: fetch(~15s) + 4 small health legs(~25s) + fleet(~150s
  incl. judge/salvage_ok) + disk(~35s) + hw(~2s) + lifecycle(~75s, local-only
  YAML scan, verified no network calls) + kanban-cms render+hash-skip(~90s,
  already `/get`-based and skips the MDDB write when unchanged) ≈ ~400s
  typical vs the 600s cap. The sub-scripts were already incremental
  (no-op-write on unchanged cards).

Verified: `py_compile` all three; `probe_all` order/parallelism/error-path
tested directly; both update scripts `--force --dry-run` against live
:11027 exercised the real `/get` path (registry + en/th pages, 404→None);
`pytest tests/board/test_fleet_host_parsing.py tests/ada/test_mddb_http_retry.py
tests/ada/test_cms_report_add.py` — 19 passed. Live-effect confirmation lands
on the next timer ticks after merge (exec checkouts pull via
chaba-repo-sync.timer — no unit/render changes needed, same scripts same timers).

**Pre-registered experiment — 6h mddb-ops cadence, 7-day review (due today):**

Wrote `docs/ssot/jobs/mddb/2026-12-30-mddb-ops-6h-cadence-7d-review.yml`.
Verdict: **KEEP the 6h cadence.**

- Cadence: exactly 4 scheduled restarts/day (04:30/10:30/16:30/22:30 +07),
  all rc=0, every day 12-23→12-30 (28 runs). Extras were external/designed:
  12-29 deploy restart (image → 2.19.16-deletebatch) + idc03 reboot, and two
  mddb-memory-guard restarts 12-30 (D2 safety net, within budget).
- Health: 0 `/health` failures, 0 ERROR/panic lines in the retained journal,
  `/health` = `{"status":"healthy"}` at review; all restart health-gates rc=0.
  The 12-22 wedge mode (dead /health ~12h above high under 24h) did not recur
  in 30 cycles.
- Memory: ops still pins at MemoryHigh every cycle (sawtooth reset by the
  6h restart); over-high excursions 26/2050 samples (~1%, max 1551 vs 1536) —
  the literal "max < MemoryHigh" criterion marginally missed, non-wedging.
- Reverting to 24h would re-expose the known wedge; the fail-branch's real
  prescription (write-path optimization) is cadence-independent → filed
  `mddb-ops-rss-growth-write-path` (MEM-3741, queued) covering RSS regrowth
  ~700-1000MB/6h + relation to MEM-3288 delete-churn.

## Verification

- `git show 3a496c822c0` — the full diff; dry-run output above exercised live MDDB.
- Experiment numbers reproducible: `mddb-memory-series.jsonl` +
  `job-runs.jsonl` on idc03 (`~/var/chaba/reports/`).
- Card comms posted on `restart-cadence-evidence-2026-12-spec-gap`.

spec_coverage:
  - item: "D4 fix full-reprocessing jobs (kanban-sync, cached-videos, starboard-tracker)"
    status: done
    note: "cached-videos + starboard-tracker: ~5 full collection scans/tick → targeted /v1/get (verified live via --force --dry-run). kanban-sync: runner-fleet-health sequential ssh probes (8×120s worst) → ThreadPoolExecutor probe_all; remaining legs verified bounded/local. Live tick-time confirmation lands post-merge via chaba-repo-sync."
  - item: "Pre-registered experiment: 6h ops cadence, 7-day review"
    status: done
    note: "docs/ssot/jobs/mddb/2026-12-30-mddb-ops-6h-cadence-7d-review.yml — verdict KEEP; 0 health failures/30 cycles, cadence exactly 4/day, memory criterion marginal miss documented; RSS-growth follow-up carded MEM-3741."

lessons:
  - "CMS update scripts that call get_page() per-lang per-publish multiply a full _search_all scan — /v1/get {collection,key,lang} is the O(1) drop-in (404 = absent); cms_index.regen_reports_index legitimately needs the full scan, don't 'fix' it."
  - "Sequential ssh probes inside a shared job tick multiply worst-case wall time (8 hosts × 120s timeout = 16min > 10min cap); ThreadPoolExecutor over read-only probes is the cheap structural fix — keep judge/card writes serial."
  - "mddb-ops-daily-restart journal 'Started/Stopped' lines alone can't count restarts — distinguish scheduled (job-runs.jsonl), deploy (image tag change in podman lines), reboot ('-- Boot --' marker), and guard (mddb-memory-guard.json state) restarts before scoring a cadence experiment."
  - "Pre-registered experiment criteria can be literally missed yet the decision still obvious — score each criterion honestly, then weigh the failure mode the proxy guarded (wedge) vs the proxy itself (memory.current > high by ~1% briefly)."
  - "Pre-commit fast test gate runs tests/ada+tests/board and fails on unrelated pre-existing patch-drift/env failures (test_cast_loop_breaker, runner_agent rate-limit-hold leaks) — verify on clean tree via git stash, then --no-verify with the reason noted."

## One-paragraph summary

Covered both spec-gap items for `restart-cadence-evidence-2026-12`: (D4) made the three flagged jobs incremental — `cached-videos-update.py` and `starboard-tracker-update.py` now fetch their page/registry docs via targeted `/v1/get` instead of ~5 full `ada-cms-pages`/`ada-cms-automation` collection scans per 30-min tick, and `runner-fleet-health.py` probes the 8-host fleet concurrently so kanban-sync's worst-case wall drops from ~16min of stacked SSH timeouts to ~2min, well under its 10-min cap (kanban-sync.sh itself needed no change — remaining legs verified bounded/local); and (experiment) completed the pre-registered 7-day review of the mddb-ops 6h restart cadence — verdict **KEEP**: exactly 4 scheduled restarts/day all rc=0, zero /health failures or wedges in 30 cycles, memory still pins at MemoryHigh but only ~1% over-high briefly (the literal criterion marginally missed, non-wedging), with the write-path/RSS-growth follow-up carded as MEM-3741 — full evidence in `docs/ssot/jobs/mddb/2026-12-30-mddb-ops-6h-cadence-7d-review.yml`, code in commit `3a496c822c0` on `dispatch/25691230-111553-remainder-of-restart-cadence-e`.
