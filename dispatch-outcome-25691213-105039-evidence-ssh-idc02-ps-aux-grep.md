# Dispatch outcome — idc02-aide-dailyaidecheck-7h-98pct-cpu

Card: `idc02-aide-dailyaidecheck-7h-98pct-cpu` (OPS-2267, priority low)
Date: 2026-12-13, host: tony-dell (dispatch worktree)

## What was found

**The "~7h daily" premise is wrong — today's run is the FIRST successful aide run on idc02 in who-knows-how-long.**

- Every prior `dailyaidecheck.service` run was dying in <1s. `/etc/aide/aide.conf` on idc02 (and mn01) was a stale pre-0.19 conffile using `database=` which aide 0.19.x can't parse (rc=17). Fixed 2026-12-12 ~11:52 by the AUD-2191 sweep (`ansible/playbooks/audit-aide-converge.yml`), which also ran `aideinit` once — `/var/lib/aide/aide.db` had never existed before. Journal shows only 3 retained starts: Dec 12 02:28 fail, Dec 12 11:42 fail, Dec 13 02:30 (current, still running at 8.5h+ / ~554min CPU / 108% / ~21MB/s reads).
- Effective scope = stock Debian catch-all `/ 0 Full` with `Checksums = H` (all hashes) — the whole filesystem minus /proc /sys /dev /run. ~194G on idc02, of which `/home/tony` = 163G: mddb-backups-idc03 42G archives, .config/containers 19G (incl. a live 19.5G mddb-embed `mddb.db` rewritten constantly → fully rehashed every run), .local 26G, CascadeProjects 20G (13 dispatch worktrees), web-srv 17G, /tmp 10G. No custom exclusions exist in `aide.conf.d`.
- It's slower than it should be mostly due to small-file-dense trees (container overlays, worktrees, .git) plus ~25G of constantly-churning multi-GB files.

**Fleet comparison:** aide exists ONLY on idc02 and mn01. mn01 (same config family, ~100G scanned) finished today in **1h25m wall / 1h17m CPU** — the only peer baseline. idc03, tony-omen, tony-dell, con01 have no aide installed; idc01 SSH timed out (unchecked).

## Result / recommendation

- Watch the 2026-12-14 run before declaring a chronic problem — first-run-vs-baseline may normalize; the ~25G churn floor remains regardless.
- Real fix (needs Tony approval — prod /etc/aide change): rescope via a last-match-wins rules file after `99_aide_root` excluding container stores, backup archives, dispatch worktrees, yt-cache — or replace catch-all with explicit system paths; optionally `Checksums H→SHA256` or weekly cadence; consider `COPYNEWDB=ifnochange`.
- Cosmetic on both hosts: `_aide` unit lacks mail capability → end-of-run mail(1) WARN + fold broken pipe (mn01 still exits 0).

## Deliverables

- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-13-idc02-aide-dailyaidecheck-scope-audit.yml`
- Follow-up card filed via board-api for the rescope decision.
- Card comms posted with findings.

## How to verify

- `ssh idc02 'ps aux | grep aide; journalctl -u dailyaidecheck.service --since "2026-12-12"'` — confirm run end time + tomorrow's duration.
- `ssh mn01 'journalctl -u dailyaidecheck.service -n 10'` — 1h25m baseline.
- `ssh idc02 'du -x -d1 -h /home/tony | sort -rh | head'` — the 163G breakdown.

lessons:
- A "job runs for hours daily" report can be "job was broken for weeks and just got fixed" — check journal history and conffile/package drift before assuming chronic runtime.
- Debian aide's `/ 0 Full` catch-all + `Checksums = H` hashes ALL of /home — container stores and backup archives included; >100G /home makes the daily run a full-disk hash.
- mn01 is the only other aide host (~1.4h for ~100G); idc03/omen/dell/con01 have none — no wider exposure.
