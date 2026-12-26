# Dispatch outcome — timer-alert-idc02-jev-retrain (attempt 2)

## What was done

Executed Tony's answered request on the card ("Fix PR #29 CI, merge, pull idc02"):

1. **Root cause (confirmed, matches prior session):** `jev-retrain.service` on
   idc02 runs `~/CascadeProjects/ada-voice/scripts/jev-retrain.sh`, which still
   targeted retired host **idc01** (retired 2026-11-14, OPS-0096). Every weekly
   run burned ~40 min on corpus harvest + CPU training, then died at
   `[4/5] deploy to idc01` with ssh/scp exit 255. Service state on idc02:
   `Active: failed (Result: exit-code)`, `ExecMainStatus=255`, last run
   2026-12-13 05:00→05:40 +07; next timer Sun 2026-12-20 05:00 +07. User
   journal for the 11-29 window is rotated out (journal only has current boot
   since 12-17); the 12-13 `~/jev-student/ckpt` timestamp (05:38) confirms
   training completed before the deploy step failed.

2. **Fix landed:** ada-voice PR #29 (`fix(jev-retrain): harvest from idc03,
   deploy to tony-omen`) had been open since 12-06 with red CI — the failure
   was an unrelated `test_tool_runner.py` assertion already fixed on main.
   Merged `origin/main` into the PR branch (no force-push), CI went green,
   squash-merged as `435ef40`, `git pull --ff-only` on idc02's staging
   checkout (deployed script now shows `CORPUS_HOST=idc03`,
   `SERVE_HOST=tony-omen`, `SERVE_URL=...:8780`; `bash -n` clean). tony-dell
   edit checkout also fast-forwarded.

3. **Verification:**
   - ssh paths from idc02 → idc03 / tony-omen / idc02-self: all OK.
   - idc03 corpus present (`jev-corpus.jsonl`, 4,636 lines); mined/reviewed
     absent — script tolerates (creates empty files).
   - tony-omen `jev-student.service` active; `http://tony-omen.taila0626a.ts.net:8780/health`
     → `{"ok":true,...}` (bound to tailscale IP only — FQDN required, PR uses it).
   - **Smoke run** `scripts/jev-retrain.sh --no-deploy` on idc02 (13:46→15:39
     +07): corpus merge OK (582 live → 1,877 train rows), training completed
     (~113 min wall — host at load ~11 with `aide --update` + `mddbd`
     competing; the ~20 min estimate assumes idle), checkpoint pulled
     (502 MB). Deploy+bench steps verified component-wise but not executed —
     they restart prod `jev-student` on tony-omen; left for the scheduled
     Sun 2026-12-20 05:00 +07 timer (the sanctioned path).

## Deliverables

- chaba worktree commit `e09b3d2`: `docs/reports/triage/2026-12-19-idc02-jev-retrain.md`
  (full root-cause + verification trail).
- ada-voice `435ef40` on main (merged PR #29); idc02 checkout updated.
- Card comms updated throughout; final entry posted at end.

## How to verify

- `ssh idc02 'systemctl --user status jev-retrain.service; grep -nE "CORPUS_HOST|SERVE_HOST" ~/CascadeProjects/ada-voice/scripts/jev-retrain.sh'`
- Next real run: Sun 2026-12-20 05:00 +07 — check `journalctl --user -u
  jev-retrain.service` on idc02 afterwards; deploy target health:
  `curl http://tony-omen.taila0626a.ts.net:8780/health`.

lessons:
- jev-retrain trains on idc02's 4-core box under whatever load exists — ~113 min wall when load ~11 (aide --update + mddbd), vs the ~20 min comment estimate; don't mistake a long step-2 for a hang (check `ps` %CPU, output is tail-buffered).
- tony-omen services bind to the tailscale IP only — `curl localhost` refuses; always use the `*.taila0626a.ts.net` FQDN for health checks there.
- PR CI failures can be stale-base artifacts: check whether the failing test is already fixed on main before touching the PR — merging origin/main into the branch (no force-push) is enough.
- `journalctl --user` on idc02 only retains the current boot — for rotated-out windows, corroborate with file timestamps (e.g. `~/jev-student/ckpt` mtime) and CMS timer-timeline.
