# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt re-arm)

## Task
Redeploy `runner-agent` from chaba repo to idc02 via scp and resume timer
investigation for `ada-ocb-eval.service`.

## What was done
- Read card comms: this is a stale-spec re-queue. The same spec was verified
  and closed ~5 minutes before this run (merge 0c71fcac, 2026-12-14 19:38);
  Tony re-armed it at 19:40 via `/action retry`.
- Re-ran the deploy literally: `scp scripts/board/runner-agent.py
  idc02:~/.local/bin/runner-agent` — completed, remote md5
  `69d3f5aef10235447d839aa974ca2403` matches repo file exactly
  (290,487 bytes).
- Investigated the journal on idc02 (`journalctl --user -u
  ada-ocb-eval.service`): last two scheduled runs — 13:33 and 18:20 +07 —
  both scored **10/10**, `service_result=success`, `rc=0`, mddb 200.
  Next timer elapse: 2026-12-15 00:20:11 +07. Service is healthy.

## Result
No-op verification. The spec's done-condition is satisfied: runner-agent is
on idc02 matching the repo, and the journal shows the timer is green. The
historical failures (exit-code, 7/10 evals) were fixture/preflight rot in
the ada-voice eval fixtures — already fixed; nothing in this card's scope
remains.

Note: `~/.local/bin/runner-agent.py` (205 KB, dated Nov 19) is a stale
second copy that does NOT match the repo; the live unit uses
`~/.local/bin/runner-agent` (no `.py`), which does match. Left in place —
worth a hygiene look someday, not part of this spec.

## How to verify
- `ssh idc02 md5sum ~/.local/bin/runner-agent` → 69d3f5aef10235447d839aa974ca2403
- `ssh idc02 journalctl --user -u ada-ocb-eval.service -n 30` → last runs
  10/10 success.

lessons:
- timer-alert cards keep re-queueing an already-satisfied scp+verify spec;
  a cheap live re-check (md5 + journal tail) is enough — do not re-derive
  the fix.
- idc02 has BOTH `~/.local/bin/runner-agent` (live, matches repo) and a
  stale `runner-agent.py` copy from Nov 19 — check which path the unit
  actually execs before declaring drift.
