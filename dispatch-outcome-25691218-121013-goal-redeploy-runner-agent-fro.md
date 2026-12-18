# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 3)

## What was done

- Re-ran the spec'd redeploy: `scp scripts/board/runner-agent.py
  idc02:~/.local/bin/runner-agent`. md5
  `58c46f53f0122f4ac966fe448c90b743` matches the worktree repo file
  (file was already current from attempt 1's 09:45 deploy — no drift).
- Re-investigated `journalctl --user -u ada-ocb-eval.service` on idc02:
  runs through 06:20 still scored 9/10, sole FAIL
  `ssot-host-spec-tony-macbook`, with MDDB publish
  `URLError Connection refused` — the mddb-cms :11027 outage documented
  earlier today.
- Verified recovery: mddb-cms.service on idc03 active since 11:20 +07,
  `/v1/search` returns 200. Waited for the next scheduled run —
  12:23:03 fired, finished 12:23:28 with **score=10/10, all PASS,
  rc=0, mddb publish "mddb 200"**. The alert condition is resolved.

## Result

DONE — spec satisfied (runner-agent copied, journal investigated) and
the underlying timer failure is confirmed fixed by the mddb-cms
recovery, not by any chaba change. No code changes needed.

Deliverable trail:
`docs/ssot/jobs/infrastructure/2026-12-18-ada-ocb-eval-recovered-verify.yml`
(committed on this dispatch branch).

## How to verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → 58c46f53…
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since "2026-12-18 12:00"'`
  → 12:23 run score=10/10, Finished successfully.

Residual follow-ups already carded elsewhere:
`ada-ocb-eval-flake-ssot-cases-fail-while-b7b456` (eval should
degrade-not-fail on transient CMS refusal) and `ops-mddb-watchdog-write-probe`
(/health blind spot while write path dead).

lessons:
- timer-alert cards keep re-queueing this same stale runner-agent redeploy spec; the real defect was mddb-cms on idc03 — check the dependency named in the journal error before redoing the redeploy.
- Waiting ~12 min for the next scheduled timer run gave definitive consumer proof (10/10, rc=0) instead of inferring recovery from /health, which was a known blind spot during the CMS wedge.
