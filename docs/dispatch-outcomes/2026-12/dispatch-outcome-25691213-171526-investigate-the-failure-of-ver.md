# Dispatch outcome — timer-alert-tony-omen-verify-docs

## Root cause

`verify-docs.service` on tony-omen failed its 2026-12-13 02:00 run with
exit 1 in ~1.9s. `scripts/verify-docs.sh` hard-fails on any zero-byte file
under `docs/` (only `.gitkeep` exempt). The checkout
`~/CascadeProjects/chaba` on tony-omen contained **26 committed empty
`*.yml.tmp` files** under `docs/ssot/focus-inbox/` (dated 2026-11-11 and
2026-11-19 — stale temp leftovers that were accidentally committed to
master). Journal showed only `status=1/FAILURE`; the real error was in
`docs/backups/verify.log` ("Found 26 empty files").

## Fix applied

1. **Repo (durable):** `git rm`'d all 26 empty
   `docs/ssot/focus-inbox/*.yml.tmp` files on this dispatch branch —
   commit `c7e6df5246c` ("fix(verify-docs): remove 26 committed empty
   .yml.tmp focus-inbox files"). After merge, every checkout self-heals
   on the next `chaba-repo-sync` pull.
2. **tony-omen (immediate):** deleted the same 26 files in
   `~/CascadeProjects/chaba` (unstaged deletions — `git-safe-pull`'s
   autostash covers them; once the upstream deletion lands both sides
   agree and the stash pops clean). No unit/config changes were made.

## Verification

- `systemctl --user start verify-docs.service` on tony-omen →
  `status=0/SUCCESS`, `service_result: "success"`, rc=0 (run at
  2026-12-13 17:17 +07).
- `verify.log` tail: "Verification completed successfully", 12,353 doc
  files, all critical checks OK.
- `systemctl --user status verify-docs.service` shows
  `code=exited, status=0/SUCCESS` for both ExecStart and ExecStopPost.
- Done-condition met: latest run exit code 0.

## Notes / residual

- tony-omen's exec checkout now has 26 unstaged deletions in
  `docs/ssot/focus-inbox/` plus ~15 pre-existing untracked inbox files.
  The hourly `chaba-repo-sync.timer` (next 18:01) autostashes these;
  after the dispatch branch merges, upstream deletes the same paths so
  the stash pop is a clean both-deleted merge.
- `ssot.runbooks.yml` already noted "verify-docs (Sun 02:00 — currently
  FAILS on missing ...)" — worth re-checking that note is now stale.
- The `.tmp` files were committed ~2026-11-11; whatever writer produced
  them (focus-inbox temp files) may recur — the empty-file check in
  verify-docs.sh is doing its job; no script change needed.

## How to verify

```
ssh tony-omen 'systemctl --user status verify-docs.service --no-pager | head -12'
ssh tony-omen 'tail -15 ~/CascadeProjects/chaba/docs/backups/verify.log'
```

## Card comms

Final summary posted to `timer-alert-tony-omen-verify-docs` via board-api.

lessons:
- verify-docs.service "exit-code" failures are only visible in
  `~/CascadeProjects/chaba/docs/backups/verify.log` on the host — the
  journal just shows status=1; always tail verify.log first.
- Empty `*.yml.tmp` files DO get committed under docs/ssot/focus-inbox —
  git rm them repo-side; host-side `git rm`+`git reset` leaves
  autostash-safe unstaged deletions that converge once upstream lands.
