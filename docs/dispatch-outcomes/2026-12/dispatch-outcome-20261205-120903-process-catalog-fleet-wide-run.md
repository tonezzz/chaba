# Dispatch outcome — process-catalog fleet process census

Card: `process-catalog-fleet-process-census-via-c05e70`
Date: 2026-12-05 · Host: mn01 (worktree) · Controller used for live run: tony-dell
Commit: `0a43e607bb2` on `dispatch/20261205-120903-process-catalog-fleet-wide-run` — NOT pushed (per dispatch rails)

## What changed

- `scripts/ops/process-catalog.py` — read-only per-host collector (stdlib
  only). Reads /proc directly: every visible process emits
  `{pid,ppid,unit,user,uid,etimes,etime,cpu_pct,mem_pct,rss_mb,cgroup,
  comm,cmdline_hash,args_redacted}`; cpu_pct is a real interval sample
  over `--sample-s` (two /proc stat reads), not ps's lifetime average.
  Listeners from `ss -H -tlnp/-ulnp`. Host-local anomalies:
  ORPHAN (uid!=0, PPID=1, no managed .service/.scope anywhere in cgroup),
  NO-UNIT (under user@UID.service/app.slice with no unit leaf),
  LONG-RUNNING (>30d, unmanaged only; session scopes collapse to one
  anomaly per scope), RESOURCE-OUTLIER (cpu>50% or rss>4G). Raw cmdlines
  never leave the host — sha256 + redacted args only. darwin falls back
  to ps/lsof (kk-mac is ssh-disabled and outside the play anyway).
- `scripts/ops/process-catalog-report.py` — controller-side
  consolidation run once per playbook execution: builds the declared-port
  set by scanning repo text (docs/ssot, ansible, stacks, scripts,
  compose/Caddyfiles → 388 ports + baseline {22,53,123,5353,631}),
  adds UNDECLARED-LISTENER anomalies, computes per-host stats + deltas
  vs previous latest.json (new/resolved anomaly keys, port drift,
  unit-count drift), writes latest.json + <host>-<date>.json +
  digest-<date>.md, appends stats.jsonl, and `--board` upserts the
  ada-cms-pages report `process-catalog` via board-api /report.
- `ansible/playbooks/process-catalog.yml` — `hosts: all:!macos:!disabled`
  (the 7 managed hosts), become:false, controller self-detect copied
  from home-catalog.yml. Stages collector to /tmp, gathers
  raw/<host>.json, runs the report script once via
  delegate_to:localhost. `--check` runs collectors + shows diffs but
  skips consolidation (verified).
- `docs/ssot/infrastructure/ssot.jobs.yml` — daily job `process-catalog`
  on idc02, `*-*-* 06:30 Asia/Bangkok`, board_notify=true, timeout 15m.
  Rendered units committed at `systemd/generated/idc02/process-catalog.{service,timer}`;
  `render-jobs.py --host idc02 --check` clean.
- `docs/ssot/jobs/ops/2026-12-05-process-catalog.yml` — job trail with
  rules, verified state, findings, follow-ups, lessons.

## Result / verification

- Live run from tony-dell (`/tmp/pc-tree` rsync of the worktree):
  **7/7 hosts ok, 0 failed, 0 unreachable, ~90s**. Per-host:
  con01 223p/9a, idc02 360p/12a, idc03 307p/16a, mn01 444p/8a,
  tony-dell 657p/33a, tony-macbook 432p/22a, tony-omen 677p/26a.
- Board report `process-catalog` filed via /report (upserts by slug).
- `reports/process-catalog/` artifacts pulled back to the worktree
  (gitignored — canonical copies live on the controller).
- stats.jsonl seeded with the clean run (1 line).
- `--check --diff --limit mn01` verified: collector runs, consolidation
  skipped.

## First-census findings (proof of value)

- ORPHAN `opencode.exe` PPID=1: idc02 pid 3517051 (~5h) and tony-dell
  pid 3943125 (~4d, session-24830) — exactly the class the manual audit
  found. idc03's original `opencode serve --service` orphan appears
  gone; opencode-serve is now a proper `.service` on idc02/idc03/tony-dell.
- ORPHAN bash PPID=1 in session scopes: idc02 10d, idc03 16h,
  tony-omen 18h; chrome_crashpad orphans on dell/omen; transient ssh
  ControlMaster orphans on dell (~15s — likely noise).
- NO-UNIT: zero hits fleet-wide.
- UNDECLARED-LISTENER ~95 fleet-wide: mostly recurring infra noise
  (OTel :4317, :19938, chrony udp/323, ephemeral tailnet ports,
  dev-tool localhost ports, SSDP/WSD/mDNS) plus candidates
  (idc03 python:8198, query-engine-de:34343, mn01 node:3939).
  Delta-vs-previous is the intended consumption path.

## How to verify

1. `python3 scripts/ops/process-catalog.py` on any host → JSON census.
2. `python3 scripts/ops/process-catalog-report.py --dir /tmp/pc-test
   --repo .` against raw/<host>.json files → consolidated outputs.
3. On a controller checkout: `cd ansible && ansible-playbook
   playbooks/process-catalog.yml --check --diff --limit <host>`.
4. `reports/process-catalog/latest.json` + `stats.jsonl` on the
   controller; report page `process-catalog` in ada-cms-pages.
5. `python3 scripts/render-jobs.py --check` → OK.

## Install pending (after merge + repo-sync)

`python3 scripts/render-jobs.py --host idc02 --ids process-catalog --install`

## Follow-ups (separate cards per spec)

Alert thresholds on delta anomalies; auto-remediation of orphans;
per-unit history / structured declared-port registry (ssot.services.yml
is the natural SSOT home); UNDECLARED-LISTENER noise tuning for
flapping ephemeral dev ports.

lessons:
- rsync multi-source without trailing structure flattens nested paths —
  `rsync docs/ssot dest/` lands as dest/ssot; first live run scanned a
  partial repo (216 vs 388 declared ports). Verify artifact counts.
- cgroup unit attribution must scan ALL path components, not the leaf —
  container sub-cgroups (unit.service/libpod-*) have no suffix.
- systemd escapes '-' as \x2d in cgroup paths; template instances nest
  under app-*.slice between app.slice and the unit leaf.
- ss prints scoped v6 binds as [addr%iface]:port AND [addr]%iface:port
  — strip brackets then split on %, don't regex-anchor.
- argparse help strings can't contain bare '%' — 'cpu%' crashed
  argparse's % formatting.
