# Dispatch outcome — job-runs growth policy (retention 30d->21d + skipEmbeddings)

Card: `job-runs-growth-policy-retention-30d-21d-6a2e6e`
Branch: `dispatch/20261220-031634-context-2026-12-18-idc03-disk-`
Prior attempts: 6+ failures, all `exit=1` at ~5s wall clock — launcher/infra
failures on tony-omen, zero work produced (merge-sweep zero_commit x2). This
run is the first to reach the work itself.

## What changed

- `docs/ssot/infrastructure/ssot.mddb-retention.yml` — job-runs sweep
  `max_age_days: 30 -> 21` (spec option a). Comment updated with the window
  history and steady-state math (~315k vs ~450k docs at ~15k/day).
- `scripts/ops/job-emit.py` — `/v1/add` body gains
  `"options": {"skipEmbeddings": True}` (spec option b). All job-runs MDDB
  writes funnel through `_mirror_mddb` (systemd ExecStopPost for every
  `emit_run` job + the ansible-ledger bridge), so one edit covers the fleet.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `emit_run` doc records the
  skipEmbeddings contract.
- `docs/ssot/jobs/mddb/2026-12-20-job-runs-growth-policy.yml` — trail doc
  (findings, verification, rollout notes, first-sweep catch-up warning).

## Key findings

- **No consumer vector-searches job-runs** — verified across scripts/,
  apps/, tools/, mcp*/, stacks/: every reader uses `/v1/search` with
  `query=""` + meta filters only.
- **Option (b) was already half-done server-side**: the cms quadlet sets
  `MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs` (embedstorm image,
  applied+verified 2026-12-18). The per-request flag is now
  defense-in-depth producer-side intent.
- **No other high-volume ledger collection qualifies**: ada-ha-bank-
  devin-handoff ledger prefixes already have scoped sweeps;
  devin-lesson-bank is small/bounded; host-logs at 3d; infrastructure-ssot
  ~20k docs. ada-*-bank memory collections untouched per spec.

## Verification

- `py_compile` job-emit.py OK; both SSOT YAMLs parse; `render-jobs.py
  --check` OK (557 jobs).
- Stubbed-`urlopen` check confirms the `/v1/add` body now carries
  `options.skipEmbeddings=true`.
- NOT verified live: mddb-cms :11027 did not answer `/health` or `/v1/stats`
  within 60s from mn01 (consistent with the 2026-12-19 wedge record) — first
  real skipEmbeddings write and first 21d sweep unproven until the bank
  recovers.

## Rollout

- Retention applies on the next daily 09:30 +07 prune-old-docs run after the
  idc03 served checkout syncs. First sweep is a catch-up: ~135k docs aged
  21–30d become eligible at once (~9x normal daily drain); chunked commits
  make a mid-sweep stop lossless.
- skipEmbeddings applies per-host as exec checkouts sync; no unit reinstall
  needed (job-emit.py runs by path).

spec_coverage:
  - item: "(a) tighten ssot.mddb-retention.yml job-runs max_age_days 30->21"
    status: done
    note: ssot.mddb-retention.yml sweeps[job-runs].max_age_days=21; comment documents margin vs distill 14d window.
  - item: "(b) options.skipEmbeddings=true on job-run /v1/add writes (job-emit path); verify no consumer vector-searches job-runs first"
    status: done
    note: consumer audit clean (all query="" + meta filters); job-emit _mirror_mddb now sends options.skipEmbeddings — the single write path for systemd emit_run + ansible-ledger.
  - item: "(c) both / whichever option"
    status: done
    note: both (a) and (b) landed.
  - item: "consider same treatment for other high-volume ledger collections if any emerge"
    status: done
    note: assessed — none qualify; documented in trail doc + outcome.
  - item: "Do NOT touch ada-*-bank memory collections"
    status: done
    note: untouched; devin-lesson-bank and ada-ha-bank-devin-handoff entries unchanged.

lessons:
  - "mddb-cms :11027 embed-side skip for job-runs already existed server-side (MDDB_EMBEDDING_SKIP_COLLECTIONS on the quadlet) before this card — always check stacks/*/mddb-*.container env before assuming a producer-side flag is the only lever."
  - "All job-runs MDDB writes funnel through scripts/ops/job-emit.py::_mirror_mddb — single edit point; ansible-ledger imports the same module."
  - "Tightening a retention window causes a one-time catch-up delete of the newly-expired band (~9x daily volume at 30->21d) — chunked commits make it safe but the first sweep runs long."
  - "Prior dispatch attempts on this card all died at ~5s wall clock (launcher exit=1) with zero commits — a retry on a healthy host was the actual fix."
