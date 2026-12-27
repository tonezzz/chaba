# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 1, 2026-12-20 09:31)

## Result: no-op — spec already satisfied by attempt on mn01 (2026-12-20 09:05)

The done-condition was already met ~26 minutes before this dispatch started;
this session re-verified the claimed state on idc02 rather than redoing it.

## Verification evidence (this session, tony-dell → idc02 over SSH)

- `md5sum ~/.local/bin/runner-agent` on idc02 = `b44d3959ef9975516ff61c1d54d5b522` — identical to
  repo `scripts/board/runner-agent.py` in this worktree (`b44d3959...`).
- Installed file timestamp `Dec 20 09:05` — matches the mn01 dispatch redeploy
  reported in card comms at 09:06.
- `systemctl --user list-timers ada-ocb-eval.timer`: last run Sun 2026-12-20
  06:21:53 +07, next run 12:24:18 +07.
- Journal for `ada-ocb-eval.service` (2026-12-20 06:22): score 9/10; sole FAIL
  `card-context-pack` at exactly 20.056s — answer missing pack_markdown /
  ADA-1837 markers. Consistent with prior diagnosis: ada-voice `ada_mcp._board_get`
  20s client timeout against slow idc03 `/board/context`, not a runner-agent defect.
- job-runner mddb publish leg also `TimeoutError` (transient, self-reported in
  `job-runs.jsonl` entry).

## Root cause (unchanged across attempts)

The timer failure is an ada-voice eval fixture/tooling defect —
`card-context-pack` scenario times out on the board-api fetch — in the
**ada-voice** repo, not chaba. Re-deploying runner-agent does not fix it.
Follow-up fix is already carded as `ada-ocb-eval-boardapi` (per 09:06 comms).

## What this session changed

Nothing in the repo — outcome doc only. No commits to default branch, no push,
no deploy.

spec_coverage:
  - item: "runner-agent.py successfully copied to idc02 via scp"
    status: done
    note: "verified by md5 match b44d3959ef9975516ff61c1d54d5b522 (installed 09:05 by prior dispatch; this session confirmed)"
  - item: "system journal for ada-ocb-eval.service investigated"
    status: done
    note: "journalctl on idc02: 06:22 run 9/10, sole FAIL card-context-pack 20.056s = ada-voice 20s board-api timeout; timer next fires 12:24 +07"

lessons:
- [timer-alert-idc02-ada-ocb-eval] This card's spec is stale: the redeploy half is a no-op once md5 matches — the durable fix lives in ada-voice (`ada-ocb-eval-boardapi` card). Timer-sentinel keeps re-queuing the same spec; consider deduping by root-cause card.
- idc02 user journal retains only the current boot; combine `journalctl --since`, `systemctl show`, and job-runs.jsonl for history.
- `card-context-pack` eval fails at exactly 20.056s — a client-side timeout signature (ada_mcp._board_get), not a flaky scenario.
