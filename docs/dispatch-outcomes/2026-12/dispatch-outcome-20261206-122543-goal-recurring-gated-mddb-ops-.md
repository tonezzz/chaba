# Dispatch outcome — mddb-ops-compaction-cadence (MEM-1868)

## Result: DONE — job declared in SSOT, deployed, verified with a green live run

Recurring gated weekly compaction for the mddb-ops bank (:11026, idc03)
is live: `mddb-ops-compact.timer` enabled on tony-dell, next run
Sun 2026-12-13 06:30:00 +07. The job reuses the existing ansible compact
lane (`playbooks/mddb-ops-maintenance.yml --tags compact`) — no new
compaction path was written.

## What changed

- `ansible/playbooks/mddb-ops-maintenance.yml` — compact lane gained a
  gates block (skip-with-reason via `mddb_ops_compact_skip_reason`),
  post-checks (stats warmup wait, doc-count assert with 2% tolerance,
  write probe on throwaway `compact-probe` collection <10s, df delta,
  rollback prune keeping newest 1 `precompact-*`), and two bug fixes
  found during verification (uid resolution, int coercion).
- `docs/ssot/infrastructure/ssot.jobs.yml` — job `mddb-ops-compact`,
  host tony_dell, weekly Sunday 06:30 +07, timeout 3h.
- `docs/ssot/infrastructure/ssot.mddb-retention.yml` — mechanism note:
  cadence, gates, rollback retention; leader :11023 / cms :11027 noted
  as NOT on cadence.
- `systemd/generated/tony_dell/mddb-ops-compact.{service,timer}` —
  rendered units; deployed to tony-dell `~/.config/systemd/user/`,
  timer enabled (verified via `systemctl --user list-timers`).
- `docs/ssot/jobs/infrastructure/2026-12-06-mddb-ops-compaction-cadence.yml`
  — trail doc (schedule rationale, gates, post-checks, retention,
  verified runs, ansible gotchas).

## Verified evidence (card comms posted)

- Skip path: drain running → `SKIP compaction: host-logs-drain running`,
  exit 0.
- Live run 1 (~12:33): mddb.db 3.77G→3.28G; surfaced the warmup and
  string-coercion false-fails (fixed).
- Live run 2 (~13:02, drain SIGSTOPped then resumed): full green rc=0 —
  DB 3,137,204,224→3,087,179,776 B; docs 294,936→289,608 (-1.8%, TTL/
  drain deletes in window, stable on re-poll); write probe <10s; df
  avail 52.8G→49.8G during compaction, 87.9G after rollback prune
  reclaimed ~35G (incl. the 31G emergency leftover — the separate
  delete-rollback card is now moot).
- Losslessness proven at file level: precompact DB served `-mode read`
  reported 307,911 docs vs live 307,890 (delta = post-swap drain
  deletes).

## Merge state

Commits e5283cc + 3044e08 (gates/post-checks/SSOT) are on origin/master.
Fix commits bf91761 (user-bus uid via `id -u`) and d268f3a (assert int
coercion) + trail doc 906d441 are pushed on
`dispatch/20261206-122543-goal-recurring-gated-mddb-ops-` awaiting
merge-sweep — Sunday 06:30 run needs them on master (dell exec checkout
syncs from master). Flagged in card comms.

## How to verify

- `ssh tony-dell 'systemctl --user list-timers mddb-ops-compact.timer'`
- `ssh idc03 'ls -la ~/.config/containers/mddb-ops/data/mddb.db*'` —
  one `precompact-*` rollback retained.
- Card comms on `mddb-ops-compaction-cadence` have full evidence.

lessons:
- ansible-core 2.22 does not inject ansible_user_uid and ansible_facts dot-access is unreliable in environment: templates — resolve remote uid with an `id -u` task.
- set_fact `'{{ ... }}'` values are strings; string * float in an assert silently mis-evaluates — coerce `| int` at the use site.
- mddb /v1/stats totalDocuments reads 0 for ~1-2min after restart (warmup) — until-conditions must require >0, not just defined/collections non-empty.
- systemctl --user over non-interactive ssh needs XDG_RUNTIME_DIR=/run/user/<uid> in environment: on every call.
- host-logs-drain.py is a nohup process, not a systemd unit — gate via pgrep/ps excluding T/Z states so a SIGSTOPped drain doesn't block.
