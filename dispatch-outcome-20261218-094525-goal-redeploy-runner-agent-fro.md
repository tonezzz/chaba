# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 1, 2026-12-18)

## What was done

1. **runner-agent redeploy (done-condition 1):** `scp scripts/board/runner-agent.py idc02:~/.local/bin/runner-agent` — md5 `58c46f53f0122f4ac966fe448c90b743` identical on repo worktree and idc02 install. Note the repo file has changed since the last attempt (previous md5 was `69d3f5ae`), so this was a real redeploy, not a no-op verify.
2. **Journal investigation (done-condition 2):** `journalctl --user -u ada-ocb-eval.service` on idc02 shows every 6-hourly run since at least 2026-12-17 fails `exit-code` with score 9/10. The single failing case is always `ssot-host-spec-tony-macbook` (elapsed ~0.03s — instant failure, i.e. the tool returned an error, not a slow timeout). All other 9 cases PASS. The result-write to MDDB ops (`:11025`) also logged `URLError Connection refused` at run time.

## Root cause found

- The case calls bridge tool `ada_ssot_get(collection=infrastructure-ssot, key=host-roles, selector=host=tony-macbook)`, which reads MDDB CMS `http://100.102.134.91:11027` (idc03).
- Direct MDDB get + a manual `ada_ssot_get` call + a full `ocb-eval.py --dry-run` at 09:48 all PASS — the SSOT doc content is correct (`100.77.76.112`, `Ubuntu`, `MacBookPro13,3` all present).
- Board card `mddb-cms-wedge-alert` shows mddb-cms.service on idc03 wedged repeatedly on 2026-12-18 (watchdog auto-restarted it at 08:58 and 09:19, restart #2 and #3 of the day, cap 6). During a wedge the :11027 accept queue fills → connections refused/time out → `ada_ssot_get` returns `ok:false` error JSON in ~30ms → `answer_contains` assertions fail → exit 1.
- So: **the timer failure is collateral of the known mddb-cms wedge on idc03 (MEM-2364 / card mddb-cms-wedge-healthcheck), not runner-agent drift and not eval fixture rot.** The eval has no retry/tolerance for transient CMS unavailability, so every wedge overlapping a scheduled run produces a false-positive timer alert that re-queues this stale card.

## Follow-up filed

- New backlog card **ADA-0064** `ada-ocb-eval-flake-ssot-cases-fail-while-b7b456`: make ocb-eval resilient to transient :11027 wedges (retry in `_ssot_get_doc`/`_mddb_post`, or mark infra-error cases degraded per the existing degraded-not-failed contract). Repo: ada-voice.

## How to verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → `58c46f53f0122f4ac966fe448c90b743` (matches `scripts/board/runner-agent.py` in this worktree).
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today'` → next scheduled run (12:23 +07) will still exit 1 if a wedge overlaps; check `https://idc03.taila0626a.ts.net:10000` card `mddb-cms-wedge-alert` for wedge/restart comms correlating with failures.
- Manual healthy-run proof: `ssh idc02 'cd ~/CascadeProjects/ada-voice && .venv/bin/python scripts/ocb-eval.py --dry-run'` → score 10/10 (verified 2026-12-18 09:48).

## Commits

- This worktree: outcome doc only (no repo code changes — deploy was scp to idc02, fix belongs to ada-voice per ADA-0064).

lessons:
- timer-alert cards for ada-ocb-eval re-queue a stale runner-agent spec; the real recurring defect is mddb-cms :11027 wedge episodes on idc03 — check card `mddb-cms-wedge-alert` comms for restart timestamps before investigating.
- A ~0.03s case failure in ocb-eval means connection-refused, not a content/assertion problem — compare elapsed_s against healthy runs (~0.1-5s) to distinguish infra flake from fixture rot.
- runner-agent.py in chaba changes often; re-run the scp every dispatch rather than trusting the drift flag — md5 differed from the previous attempt's recorded value.
