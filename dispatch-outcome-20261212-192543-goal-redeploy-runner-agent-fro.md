# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 3)

## Task
Redeploy runner-agent.py repo -> idc02 via scp; investigate
`journalctl --user -u ada-ocb-eval.service` for the 12-12 12:23
exit-code alert.

## What was done
1. **runner-agent redeploy (spec item):** scp'd
   `scripts/board/runner-agent.py` -> `idc02:~/.local/bin/runner-agent`.
   md5 `32476b76095872036f010c4cd043405c` verified identical on both
   sides — the remote was already current; the drift-guard flag was
   stale. Copy completed regardless (no-op rewrite).

2. **Journal investigation — real root cause found (NOT the stale
   fixture-rot spec):**
   - 00:24 and 06:22 runs: 10/10 PASS, Result=success.
   - 12:23 run: all 10 cases PASS but `MDDB write failed:
     <urlopen error [Errno 111] Connection refused>` -> exit 1.
   - 18:23 run: MDDB refused again + one `card-context-pack` FAIL
     (bridge flake).
   - `ocb-eval.py` (ada-voice repo, run from idc02
     `~/CascadeProjects/ada-voice`) writes its benchmark record to
     `DEFAULT_MDDB=http://100.123.163.11:11025/v1` — idc02's OWN
     `mddb-ops.service` quadlet — and returns 1 on write failure.
   - `mddb-ops.service` was SIGTERMed at 12:09:24 during a ~12:08-12:10
     mass user-service stop/restart churn (web, weaviate, caddy-edge,
     bserver, gev-cmd-relay, notebooklm-rest container all cycled). Most
     units came back; mddb-ops (`Restart=on-failure`, clean exit 0) and
     gev-cmd-relay (exit 137) did not. Down ~7h.
   - Same outage failed `ada-ocb-smoke.service` at 18:00/19:00
     (`ada_ssot_get` + context-pack ssot sources connection refused).

3. **Remediation (restored prior state, reversible):**
   - `systemctl --user start mddb-ops.service` -> active; `/v1/health`
     200 after ~45s bbolt init (779M data dir).
   - `systemctl --user reset-failed gev-cmd-relay.service && start` ->
     active.
   - Manual verification runs on idc02:
     - `ada-ocb-eval.service`: score=10/10,
       wrote `benchmark/ocb-eval-20261212-192829`, Result=success.
     - `ada-ocb-smoke.service`: all PASS, Result=success.

## Deliverables
- Trail doc: `docs/ssot/jobs/ops/2026-12-12-idc02-mddb-ops-down-eval-smoke-failures.yml`
- This outcome doc.
- Live fixes on idc02: mddb-ops.service + gev-cmd-relay.service active.

## How to verify
- `ssh idc02 'systemctl --user is-active mddb-ops.service gev-cmd-relay.service'` -> active/active
- `ssh idc02 'curl -s -o /dev/null -w "%{http_code}" http://100.123.163.11:11025/v1/health'` -> 200
- `ssh idc02 'systemctl --user show ada-ocb-eval.service -p Result'` -> success (manual 19:28 run, 10/10)
- Next scheduled eval ~00:23 +07 should pass; smoke hourly next :00.

## Open items (carded-worthy, reported on card)
- Unknown culprit for the 12:08-12:10 mass stop — worth correlating
  with converge/scheduler jobs if it recurs.
- mddb-ops `Restart=on-failure` leaves it dead on clean stops; no
  liveness watcher on :11025. Candidate for a health-check unit or
  Restart=always (host-hygiene gap).
- `ocb-eval.py` exits 1 on MDDB write failure even at 10/10 —
  transient MDDB blips page as eval failures (ada-voice repo).

lessons:
- timer-alert-idc02-ada-ocb-eval spec is stale AGAIN: real defect was
  mddb-ops.service down on idc02 (clean SIGTERM during mass service
  churn; Restart=on-failure doesn't cover exit-0 stops). Check
  `systemctl --user list-units --state=failed/inactive` + the unit the
  job writes to BEFORE assuming fixture rot.
- ocb-eval's MDDB write target is idc02's own mddb-ops (:11025), not
  the job-emit MDDB_CMS_URL (:11027 elsewhere) — "mddb 200" in
  job-emit output does NOT prove the eval's write path is up.
- After any mass service stop/start on a host, diff
  `systemctl --user list-units --state=inactive` against the running
  set — cleanly-stopped quadlets silently stay dead.
