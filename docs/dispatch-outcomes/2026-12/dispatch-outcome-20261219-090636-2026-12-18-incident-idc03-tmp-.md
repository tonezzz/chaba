# Dispatch outcome — idc03-tmp-has-no-reaper-disk-backed-but-669183

## What changed

Implemented option (a) from the card spec — tmp-reaper on idc03 —
commit `1a77ee073b8` on `dispatch/20261219-090636-2026-12-18-incident-idc03-tmp-`:

- `docs/ssot/infrastructure/ssot.jobs.yml` — new fleet-shared
  `tmp-reaper` job entry `host: idc03` (same id as tony_dell, same
  6-hourly Asia/Bangkok calendar, 30m timeout, condition_path + cwd
  under `%h/CascadeProjects/chaba`, emit_metrics for
  totals.deleted/failed/bytes_freed/skipped_live/skipped_fresh).
  Corrected the stale "tony_dell only for now; other hosts have
  disk-backed /tmp" note on the tony_dell entry.
- `scripts/render-jobs.py` — `tmp-reaper` added to
  `FLEET_SHARED_IDS` so the two-host declaration passes validate().
- `scripts/ops/tmp-reaper.py` — `JOB_PATTERNS` gained `opencode*`
  (the 1.2G stale `/tmp/opencode` CLI scratch) and `merge-sweep-*`
  (the actual 35G leak class — mkdtemp prefix confirmed at
  `scripts/board/merge-sweep.py:1439`; 24h pattern TTL is ~70x the
  20m merge unit cap and live-proc gating still applies). Docstring
  updated.
- `systemd/generated/idc03/tmp-reaper.{service,timer}` — rendered via
  `python3 scripts/render-jobs.py --host idc03` (committed; the
  jobs-render-drift gate expects them).
- `docs/ssot/jobs/infrastructure/2026-12-19-idc03-tmp-reaper.yml` —
  trail doc: decision rationale, changes, verification, install
  steps, follow-ups.

## Verification

- `python3 scripts/render-jobs.py --check` → OK, 533 jobs, 8 hosts.
- `pytest tests/ops/test_jobs_render_drift.py` → 4 passed;
  `pytest tests/ops/test_tmp_reaper.py` → 5 passed.
- Dry-run of tmp-reaper against a fake root confirmed `opencode*`
  matches `opencode`/`opencode-*` as pattern-tier while unmatched
  dirs stay generic-tier.
- YAML manifest parses cleanly.

## Not done / needs follow-up

- **Units are declared+rendered but NOT installed on idc03** — this
  dispatch is repo-only (no push, no deploy). After merge, install
  via the normal path: ansible `jobs-units-converge.yml`
  (jobs_units group) or `render-jobs.py --host idc03 --install` on
  idc03; `chaba-repo-sync` then delivers the updated tmp-reaper.py.
  First timer fire within 6h of install; reports land in
  `reports/tmp-reaper/latest.json` on idc03. Card has no
  auto_done_when install checks, so review should confirm the timer
  is active post-merge (jobs-render-drift.py will also flag
  declared-but-uninstalled).

lessons:
- Fleet-shared jobs reuse the same `id` across hosts — a second
  host entry requires adding the id to FLEET_SHARED_IDS in
  scripts/render-jobs.py or validate() fails as a dup singleton.
- tmp-reaper JOB_PATTERNS had no merge-sweep-* even though that was
  the dominant /tmp leak class; generic 7d tier alone is too slow
  for 700M-per-run leaks.
- Job cards: committing generated systemd units is required but not
  sufficient — install evidence (active timer on the host) is the
  real done gate; say so explicitly in the outcome.
