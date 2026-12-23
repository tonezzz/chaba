# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt re-arm)

## Summary

No-op re-queue. The card's spec (redeploy `runner-agent.py` to idc02 via scp +
investigate `ada-ocb-eval.service` journal) was already fully satisfied by a
prior dispatch earlier today (2026-12-14 18:54, attempt 3) and auto-closed by
merge-sweep at 18:59 (merged `8c7a13b5` → origin/master, verified). The timer
sentinel re-queued the same stale spec at 19:34 despite the resolved state —
a known recurring pattern for timer-alert cards.

## Live verification (this run, on con01 → ssh idc02)

- `md5sum ~/.local/bin/runner-agent` on idc02 =
  `69d3f5aef10235447d839aa974ca2403` — identical to repo
  `scripts/board/runner-agent.py`. Deployment drift is gone.
- `systemctl --user list-timers ada-ocb-eval.timer`: last run
  Mon 2026-12-14 18:20:53 +07 PASSED; next run Tue 2026-12-15 00:20 +07.
- `journalctl --user -u ada-ocb-eval.service --since 2026-12-14`:
  - 18:20 scheduled run: all 10 cases PASS, score=10/10,
    `service_result=success`, rc=0, `mddb 200`. First fully-scheduled
    post-fix datapoint.
  - 13:33 manual run also 10/10 success.
- Done-condition met: runner-agent.py is on idc02 and the journal has been
  investigated — the service is healthy, 6-hourly cadence intact.

## Root cause of the original failure (for the record)

Not runner-agent drift — the eval fixtures referenced deleted kanban cards
(ADA-0172/ADA-0174). Fixed by repointing cases to live backlog card ADA-1110
and relaxing card-specific assertions (Tony, 2026-11-25 17:37 comms). The
scattered "runner-agent drifted" defer messages are a separate fleet-wide
noise source on many hosts, unrelated to the eval failures.

## Changes made

None. Zero commits — verification only.

## How to verify

```
ssh idc02 'md5sum ~/.local/bin/runner-agent; \
  journalctl --user -u ada-ocb-eval.service --since today --no-pager | tail -20'
# expect md5 69d3f5aef10235447d839aa974ca2403 and score=10/10, service_result=success
```

## Card comms

Posted `no-op:` line with evidence.

lessons:
- timer-alert cards re-queue stale specs even after merge-sweep verified-close (attempt-cap retry re-arms the same text); always check card comms tail for a prior verified close before doing work.
- The real ada-ocb-eval defect was eval fixture rot in ada-voice fixtures referencing deleted cards, not runner-agent drift — the defer messages are fleet noise.
