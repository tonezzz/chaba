# dispatch-outcome — lab-data-assets-db-ops (2026-12-30)

Card: `lab-data-assets-db-ops` — follow-ups from lab-database-catalog
(docs/kb/data-assets-db-catalog.md). Branch
`dispatch/20261230-050456-follow-ups-from-lab-database-c`, commit
`a9441b52ead` (9 files, +213/-21). NOT pushed — dispatcher merges.

## What changed

### 1. Weekly regen job for docs/ssot/generated/data-assets-db.yml

- `docs/ssot/infrastructure/ssot.jobs.yml`: new job
  `data-assets-db-regen` — host `tony_dell`, systemd, `on_calendar:
  'Tue *-*-* 06:20:00 Asia/Bangkok'`, Persistent, TimeoutStartSec=20m,
  emit_run, condition_path on both scripts (inert until chaba-repo-sync
  lands them post-merge).
- Host choice is forced, not preferred: `probe_postgres()` runs
  `podman exec chaba-postgres-16 psql` **locally** and the "local"
  FILE_STORES (bank-harvest, gold-eval, HA sqlite, authelia) are
  tony-dell paths — a con01/idc03 run marks ~10 stores missing (verified
  live: my con01 probe run reported 15 unreachable/missing vs the
  committed file's 5). tony_dell exec checkout is also the only place a
  job-side commit+push is precedented.
- NEW `scripts/data-assets-db-commit.sh` — twin of
  set-anomaly-scan-commit.sh: pathspec-scoped commit of ONLY
  `docs/ssot/generated/data-assets-db.yml`, `CHABA_ROLE_COMMIT_OK=1`
  exec escape, push via `git-safe-push.sh`; exit 0 on no-change.
- Rendered `systemd/generated/tony_dell/data-assets-db-regen.{service,timer}`
  via `render-jobs.py`; `docs/ssot/generated/jobs.tony_dell.yml`
  regenerated via `render-jobs-catalog.py` (the KNOWN_PITFALLS rule).
  `render-jobs.py --check` → OK 597 jobs, 7 hosts.
- Runbook: `docs/ssot/jobs/lab/2026-12-30-data-assets-db-regen.yml`
  (problem/change/why_tony_dell/schedule/deployment/verify/rollback).
- KB `docs/kb/data-assets-db-catalog.md` regeneration section updated.

**Install evidence (job-card rules):**
- `file_exists:systemd/generated/tony_dell/data-assets-db-regen.timer` — committed.
- `service_active:data-assets-db-regen.timer@tony-dell` — installed the
  two rendered units to `~/.config/systemd/user/` on tony-dell,
  daemon-reload + `enable --now`: `is-active` = **active**,
  next elapse Tue 2027-01-05 06:24:19 +07 (OnCalendar + 5min
  RandomizedDelaySec). Units are byte-identical to the committed render.
- First-run rc=0: hasn't fired — documented reason: on_calendar window
  not elapsed AND condition_path keeps the service inert until
  merge + chaba-repo-sync lands `data-asset-catalog-db.py` +
  `data-assets-db-commit.sh` in the tony-dell exec checkout. Manual
  first run possible post-merge: `systemctl --user start
  data-assets-db-regen.service`.
- The card itself has NO `auto_done_when`/`done_when` block — noted on
  card comms; kanban-act holds it in review per the job-card rule until
  the timer check is evaluated (timer is already active).

### 2. postgres MCP pg_connect fix — applied live + verified

Root cause confirmed live: env `DATABASE_URL` host `tony-dell` resolves
to **127.0.1.1** in tony-dell's own `/etc/hosts` (Debian hostname
alias), while `chaba-postgres-16` binds only `127.0.0.1:5432` +
`100.68.142.13:5432` (verified via `podman ps` + python socket probe:
127.0.1.1 refused, 127.0.0.1/100.68.142.13 OK). Reproduced the MCP
failure first: `pg_connect` → `pg_connection_status` returned
`connected: false` on tony-dell.

Fix applied (host-local secrets, backups at `/tmp/postgres-mcp*.env.bak-20261230`
on each host):
- tony-dell `postgres-mcp-ro.env` + `postgres-mcp.env`:
  `@tony-dell:5432` → `@127.0.0.1:5432`
- tony-omen `postgres-mcp-ro.env` + `postgres-mcp.env`:
  `@tony-dell:5432` → `@100.68.142.13:5432`
- tony-macbook `postgres-mcp-ro.env` + `postgres-mcp.env`: same →
  `100.68.142.13`
- idc03/idc02/con01/mn01: no local env files — idc03/idc02 reach
  postgres through ssh-relay allowlists that exec `run-postgres-mcp.sh`
  on tony-dell(-m2m), so they inherit the tony-dell fix.

Verification (real MCP stdio handshake against
`~/.config/devin/mcp-scripts/run-postgres-mcp.sh`, tools `pg_connect` +
`pg_connection_status`):
- tony-dell: `Connected to profile 'default' successfully` →
  `connected: true, totalCount: 1, idleCount: 1` ✅
- tony-omen: same → `connected: true` ✅
- tony-macbook: env repointed + TCP to 100.68.142.13:5432 OK, but
  `~/.local/mcp-postgres-itunified/` is NOT installed there — the
  wrapper cannot spawn the server at all (pre-existing gap, unrelated
  to this fix; flagged in card comms).

Repo-side updates for item 2:
- `scripts/data-asset-catalog-db.py`: `postgres-mcp-profile` FILE_STORES
  entry → `status: ok` with the fix narrative; the static-status branch
  in `build_file_dbs()` now accepts `"ok"` (declared endpoints are not
  probed — previously only missing/unreachable were static, so an "ok"
  preset would have been routed into remote probing and emitted
  "missing" — caught by `--no-probe` test).
- `docs/ssot/generated/data-assets-db.yml`: postgres-mcp-profile entry
  patched to ok + summary reachable 27→28 / unreachable 5→4 (surgical;
  a con01-side full regen would falsely mark tony-dell-local stores
  missing — the Tuesday job regenerates properly).
- `docs/kb/data-assets-db-catalog.md`: gap entry marked FIXED with the
  root cause + per-host repoint.

## spec_coverage

```yaml
spec_coverage:
  - item: "1. Wire a weekly regen job for docs/ssot/generated/data-assets-db.yml (scripts/data-asset-catalog-db.py) so the DB-tier catalog does not go stale — job card, needs install evidence per job-card rules."
    status: done
    note: "data-assets-db-regen declared+rendered+committed; timer installed+active on tony-dell; commit+push path via data-assets-db-commit.sh; runbook written. First fire pending merge+repo-sync (condition_path) — documented."
  - item: "2. postgres MCP pg_connect fails: repoint postgres-mcp-ro.env DATABASE_URL on hosts running run-postgres-mcp.sh; verify pg_connection_status connected=true."
    status: done
    note: "Root cause was host 'tony-dell'->127.0.1.1 in tony-dell /etc/hosts. ro+RW envs repointed on tony-dell/omen/macbook; connected=true verified via real MCP handshake on tony-dell+tony-omen; relays inherit. Macbook MCP server pkg absent (pre-existing, noted)."
```

## How to verify

- Repo: `git show a9441b52ead` — ssot.jobs.yml entry, rendered units,
  commit script, runbook, KB updates.
- Job: `ssh tony-dell 'systemctl --user list-timers
  data-assets-db-regen.timer'` → active, next Tue 06:24 +07. Post-merge
  first run: `systemctl --user start data-assets-db-regen.service` then
  check `journalctl --user -u data-assets-db-regen` + fresh
  `generated_at` in the catalog.
- MCP: on tony-dell or tony-omen run the stdio probe (initialize →
  pg_connect → pg_connection_status) against
  `~/.config/devin/mcp-scripts/run-postgres-mcp.sh` → `connected: true`.
  Note pg_connection_status reflects pool state — call pg_connect first.

## Notes / leftovers

- tony-macbook lacks the mcp-postgres node install — its env is fixed
  and TCP-verified but the wrapper can't spawn there. Pre-existing;
  worth a card only if macbook devin lanes actually use the postgres
  MCP.
- backups of edited env files: `/tmp/postgres-mcp{,-ro}.env.bak-20261230`
  on tony-dell/tony-omen/tony-macbook (tmp — ephemeral; revert = sed
  host back).
- jobs-render-drift may flag the installed units as "orphan" if it runs
  in the gap before merge+repo-sync lands the manifest on tony-dell —
  self-heals; installed bytes are identical to the committed render.

lessons:
- "localhost/hostname aliases bite: 'tony-dell' resolves to 127.0.1.1 in tony-dell's own /etc/hosts — any DATABASE_URL/service URL using the bare hostname breaks locally while working remotely. Prefer 127.0.0.1 (local) or the tailnet IP (remote) in env files."
- "pg_connection_status reports pool state, not connectivity — it shows connected:false until pg_connect is called first; probe MCP servers with an explicit connect-then-status sequence."
- "data-asset-catalog-db.py's 'local' FILE_STORES are tony-dell-local paths and postgres probe is a local podman exec — the catalog MUST run on tony-dell; running it elsewhere silently marks ~10 stores missing."
- "Static-status FILE_STORES entries are only skipped for status in (missing,unreachable) — adding a new preset status requires extending that tuple or the entry gets remote-probed and emits 'missing'."
- "Job-card install evidence CAN be satisfied pre-merge: scp the rendered unit pair to ~/.config/systemd/user + enable --now — timer goes active while condition_path keeps the service inert until repo-sync lands the scripts."
