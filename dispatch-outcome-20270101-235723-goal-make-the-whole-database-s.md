# Dispatch outcome — mddb-fork-stats-walk-scheduling

## What changed

The whole-database stats walk (`walkStats`, O(all docs+revisions+meta)
CRC32 — ~6.5 min / ~300 MB/s on the 61 GB mddb-cms) is now schedulable
instead of purely demand-driven. All changes are in the mddb-fork
nested clone at `mddb-fork/` (untracked submodule checkout inside this
worktree), committed as `610733e2` on branch
`feat/stats-walk-scheduling`, based on `5bd0ade1`
(`fork/fix/delete-batch-benchmem3288` tip = the lineage deployed as
`localhost/mddb:2.19.16-deletebatch` on idc03 mddb-cms).

Deliverables (durable, inside this worktree):

- `docs/ssot/jobs/mddb/2027-01-01-stats-walk-scheduling.patch` —
  `git format-patch` of the commit; apply with
  `git -C <mddb-fork checkout> am <patch>`.
- `docs/ssot/jobs/mddb/2027-01-01-stats-walk-scheduling.yml` — jobs
  trail with summary, deploy gate, and suggested prod env.

## Implementation

Gate evaluated inside `startWalk` (`services/mddbd/db_stats.go`), so
both demand walks (`cachedWalk`) and invalidation walks
(`refreshWalk`) are covered. A walk is held while ANY of these is
true:

- **Post-boot warmup** — `MDDB_STATS_WARMUP_S` (default 900 s) after
  `newServer` (`Server.startedAt`), AND the tracked vector-index load
  is still running (`vectorLoadState.isDone()`), whichever finishes
  later. Zero `startedAt` (tests / hand-built Servers) holds nothing.
- **Time window** — `MDDB_STATS_WINDOW=HH:MM-HH:MM` in the server's
  local zone (existing `TZ` env). Wraps midnight; malformed or
  zero-length values disable the gate with one WARN.

A held walk is deferred, not dropped: the walkEntry keeps the compute
func and arms a `time.Timer` for the gate's next opening (window open,
warmup deadline, or a 30 s vector-load recheck). `fireDeferredWalk`
re-checks the gate and the walk's reason (cheap / TTL-expired / forced)
and starts it without new demand. `loadVectorIndex` calls
`wakeDeferredWalks()` after `load.finish()` so a held walk starts the
moment the index is ready. `walkCache.reset()` (restore / replication
snapshot) stops deferred timers.

Stats endpoints are unchanged for callers: pending/stale snapshots are
served exactly as before (`statsPending`, `statsAgeSeconds`), and demand
outside the window does not start a walk.

`runWalk`'s `nextAfter` log field now reports the TTL pushed through
the still-closed gate (`statsNextWalkIn`), so the journal reflects the
window — this is the card's "nextAfter reflects the window" hook for
deploy verification.

Config: `MDDB_STATS_WARMUP_S` and `MDDB_STATS_WINDOW` added as
`cfgPublic` in `config_allowlist.go`; documented in `docs/config.md`
and `docs/API.md`.

## Verification

- `go build ./services/mddbd`: OK (golang:1.27.4-alpine container —
  no Go toolchain on con01).
- `go vet ./services/mddbd`: clean.
- `go test ./services/mddbd -run 'TestStats'`: PASS — new
  `db_stats_schedule_test.go` covers warmup suppression + deferred
  fire, vector-load gating, window gate table (day window, wrap
  midnight, malformed values), stale-serving outside the window,
  demand-doesn't-walk outside the window, and `nextAfter`.
- `go test ./services/mddbd -count=1`: `ok mddb 470.5s` — full package
  green.

## Not done (deploy is a separate step per the card)

- Fork commit is **not pushed/merged** — dispatch rules forbid pushing;
  the patch file above is the durable artifact.
- **No image built, no quadlet bump, no restart** — explicitly out of
  scope. Suggested follow-up: rebuild `localhost/mddb` from
  `feat/stats-walk-scheduling` (or merged fork branch), bump the
  mddb-cms quadlet, restart in a quiet window with e.g.
  `MDDB_STATS_WARMUP_S=900` (default) and
  `MDDB_STATS_WINDOW=02:00-05:00` (confirm actual low-traffic hours),
  then verify per done-when: journal silent on stats walks until
  warmup elapses and `nextAfter` reflects the window.

spec_coverage:
  - item: "MDDB_STATS_WARMUP_S (default ~900): suppress stats-walk start until uptime exceeds it OR vector index ready — whichever later; endpoints keep serving pending/stale"
    status: done
    note: "db_stats.go statsWarmupUntil + vectorLoadSettled gate in startWalk; deferred walk fires on its own; TestStatsWalkWaitsOutTheBootWarmup/TestStatsWalkWaitsForTheVectorLoad pass"
  - item: "Optional MDDB_STATS_WINDOW=HH:MM-HH:MM (TZ-aware): defer due walks until inside window; serve stale outside; demand outside does NOT trigger"
    status: done
    note: "statsWindowGate/Bounds + deferred timer re-arm; TestStatsWindowGate/ServesStaleAndDefersOutside/ReopeningDoesNotWalkOnDemandOutside pass; TZ = server local zone via existing TZ env"
  - item: "Keep it env-driven; unit tests for warmup suppression + window gating; go test ./services/mddbd stays green"
    status: done
    note: "both knobs envconf-driven + cfgPublic allowlist; db_stats_schedule_test.go; full package ok 470.5s"
  - item: "Deploy is a SEPARATE step — do not deploy from the coding dispatch"
    status: done
    note: "nothing deployed; patch + trail yml only"
  - item: "Done-when: fork commit merged; image built; mddb-cms restart shows NO stats walk during warmup and nextAfter reflects the window"
    status: partial
    note: "code side done incl. nextAfter window-awareness; merge/push, image build, and live restart verification remain — deploy is the separate step the spec carves out"

lessons:
  - "mddb-fork is a git SUBMODULE of chaba (gitlink), not a plain dir — the worktree's nested clone must be committed on its own branch; deliver via format-patch into docs/ssot/jobs/mddb/ per the 2026-01-01 quantized-checkpoint precedent."
  - "Deployed mddb lineage ≠ submodule pin: submodule sits at da187959 but idc03 runs fork/fix/delete-batch-benchmem3288 tip 5bd0ade1 — base fork work on the deployed branch, not the gitlink."
  - "con01 has no Go toolchain; podman golang:1.27.4-alpine with -v /tmp/gomodcache:/go/pkg/mod avoids re-downloading modules each run (fresh containers otherwise re-fetch the world)."
  - "Gating walk START inside startWalk (not at call sites) covers both cachedWalk demand and refreshWalk invalidation paths with one change — check every startWalk caller when adding walk preconditions."
