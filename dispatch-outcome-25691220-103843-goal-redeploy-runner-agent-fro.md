# dispatch-outcome-25691220-103843-goal-redeploy-runner-agent-fro

Card: timer-alert-idc02-ada-ocb-eval — Goal: redeploy runner-agent to idc02 via scp and resume timer investigation for ada-ocb-eval.service.

## What was done

- `scp scripts/board/runner-agent.py idc02:~/.local/bin/runner-agent` — ran this session (not just inherited from prior attempts).
- Verified checksum both sides: md5 `b44d3959ef9975516ff61c1d54d5b522` == repo file == deployed file on idc02.
- Investigated `ada-ocb-eval.service` journal on idc02.

## Journal findings (idc02, user journal)

Latest run 2026-12-20 06:21:53 +07 → 06:23:29:

- 9/10 PASS; sole FAIL `card-context-pack` at **20.056s** — answer missing `pack_markdown`, `ADA-1837`, mutation keywords.
- The 20.056s is the ada-voice `ada_mcp._board_get` **20s client timeout** hitting idc03 `/board/context` when it is slow. Tool returns ok:false → eval scores 9/10 → service exits 1 → `Result=exit-code`.
- Same run also shows `job-runner` mddb publish `TimeoutError: timed out` (transient, mddb=null).
- Timer is healthy: `ada-ocb-eval.timer` next fires **Sun 2026-12-20 12:24:18 +07** (~1h45m after this session).
- This is a recurring flap all week (12-17 x3, 12-18 x2, 12-20 x2 so far), self-recovering; live probes earlier today showed `/board/context` 200 in 0.68s and mddb-cms healthy.

Root cause is in the **ada-voice** repo (eval fixture/tool timeout handling), NOT runner-agent — consistent with the KNOWN_PITFALLS note that this card's spec is stale relative to the real defect. Prior dispatches already filed the fix card (`ada-ocb-eval-boardapi` / ADA-2826: ada-voice timeout/retry or degraded-on-timeout). Tony stamped `auto_done_when: job_green:ada-ocb-eval@idc02` at 09:52 — the card will auto-close when the next green run lands.

## spec_coverage

```yaml
spec_coverage:
  - item: "runner-agent.py successfully copied to idc02"
    status: done
    note: "scp run this session; md5 b44d3959ef9975516ff61c1d54d5b522 matches repo scripts/board/runner-agent.py on both sides"
  - item: "system journal for ada-ocb-eval.service investigated"
    status: done
    note: "journalctl --user -u ada-ocb-eval.service reviewed; 06:22 run 9/10, sole FAIL card-context-pack at 20.056s = ada-voice 20s board-api timeout; root cause carded in ada-voice repo"
```

## Verify

```
ssh idc02 'md5sum ~/.local/bin/runner-agent'   # b44d3959ef9975516ff61c1d54d5b522
ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today --no-pager | tail -40'
ssh idc02 'systemctl --user list-timers ada-ocb-eval.timer'
```

## lessons:

- This card re-queues the same stale spec (runner-agent redeploy) while the real defect is eval tool timeout in ada-voice — the deploy half is a no-op verify, the journal half keeps confirming the same root cause.
- idc02 user journal only retains the current boot; for older timer failures use `systemctl show` timestamps and CMS `timer-timeline-<host>`.
- A 20.056s FAIL duration on card-context-pack is the tell for the ada-voice 20s `_board_get` client timeout — check that first before suspecting runner-agent.
