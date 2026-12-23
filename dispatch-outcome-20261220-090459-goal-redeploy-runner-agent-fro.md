# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt, mn01)

## What was done

- Re-ran the spec'd redeploy: `scp scripts/board/runner-agent.py
  idc02:~/.local/bin/runner-agent`. md5
  `b44d3959ef9975516ff61c1d54d5b522` matches the worktree repo file
  (repo file changed since attempt-3's 58c46f53 — now current, no drift).
- Re-investigated `journalctl --user -u ada-ocb-eval.service` on idc02:
  latest scheduled run 2026-12-20 06:22 +07 scored **9/10**, sole FAIL
  `card-context-pack` at exactly 20.056s — the ada-voice
  `ada_mcp._board_get` 20s client timeout firing while idc03
  `/board/context` was slow. Tool returned ok:false
  (`answer missing 'pack_markdown'; 'ADA-1837'; mutations_performed`),
  service exited rc=1. The job-runner's own mddb publish also logged
  `TimeoutError: timed out` at 06:23 — transient, same window.
- Live probes at investigation time: idc03 `GET /board/context` →
  200 in 0.68s; mddb-cms `:11027 /v1/search` → 200 in ~10ms. Both
  dependencies healthy; next timer run 2026-12-20 12:24 +07.
- Root cause unchanged from attempt-2 (merged 29ad2b72): the defect is
  in ada-voice (different repo), not chaba. Real fix already carded:
  `ada-ocb-eval-boardapi-timeout-flake` (review, board-api client
  timeout → retry/degrade) and `ada-voice-stranded-dispatch-branch-5055f33`
  (backlog — ada-voice resilience commit 5055f33 still unmerged on
  `origin/dispatch/20261219-131111-...`).

## Result

DONE — spec satisfied: runner-agent.py copied to idc02 (md5 verified)
and the ada-ocb-eval journal investigated. No chaba-side change needed;
the recurring FAIL is a transient board-api latency flake owned by the
ada-voice timeout fix already in flight.

Deliverable trail:
`docs/ssot/jobs/infrastructure/2026-12-20-ada-ocb-eval-boardapi-timeout-flake.yml`
(committed on this dispatch branch).

## How to verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → b44d3959… == repo.
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since "2026-12-20 06:20"'`
  → 06:22 run 9/10, FAIL card-context-pack 20.056s.
- `curl 'https://idc03.taila0626a.ts.net:10000/board/context?ref=<card>&max_files=6'`
  → 200 in <1s now (was the slow path at 06:22).
- Watch next scheduled run 12:24 +07 — expect 10/10 if idc03 stays fast.

spec_coverage:
  - item: "Redeploy runner-agent from repository to idc02 via scp"
    status: done
    note: "scp re-run; md5 b44d3959ef9975516ff61c1d54d5b522 == worktree repo file"
  - item: "Resume timer investigation for ada-ocb-eval.service"
    status: done
    note: "journal re-read; 06:22 run 9/10 FAIL card-context-pack = 20s board-api client timeout; deps healthy now; fix carded in ada-voice lane"

Residual follow-ups already carded elsewhere:
`ada-ocb-eval-boardapi-timeout-flake` (review) and
`ada-voice-stranded-dispatch-branch-5055f33` (backlog).

lessons:
- timer-alert cards keep re-queueing this same stale runner-agent redeploy spec; the real defect is ada-voice's 20s board-api client timeout — check the journal FAIL line's duration (~20.0s = client timeout, not server error) before redoing the deploy.
- idc03 mddb-cms listens on the tailnet IP (100.102.134.91:11027) over plain http, NOT localhost and NOT https — localhost probes fail with conn-refused and https gets SSL errors; probe http://100.102.134.91:11027/v1/search.
- card-context-pack FAIL at exactly ~20s means ada_mcp._board_get timed out on a slow /board/context — a dependency-latency flake, not an eval-logic regression.
