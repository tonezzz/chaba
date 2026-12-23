# timer-catalog batch-2 follow-up — codify remaining UNKNOWN user timers (2026-12-05)

Card: timer-catalog-batch-2-codify-remaining-5-153127 (dispatch
20261205-152811, host con01). Follow-up to batch-1/2/3 same day (~100
timers). Audit dry-run showed 53 UNKNOWN user timers fleet-wide; this
run codified 48 as ssot.jobs.yml jobs and classified the rest.

## Result

- **48 new ssot.jobs.yml entries** — tony_omen 31, tony_dell 13,
  idc02 3, mn01 1. All rendered + installed on the target hosts via
  `render-jobs.py --host <h> --ids <ids> --install` (payload shipped to
  /tmp/rjr-b2 on each host — dispatch worktree is not pulled there).
- Post-install `timer-catalog-audit.py --dry-run`: **UNKNOWN 53 -> 1**.
  Sole remainder: `devin-cli-summaries-prune.timer` (tony-omen) — a
  known orphan rendered from an unmerged branch; deletion is owned by
  card `jobs-render-live-unit-drift-remediation` (backlog), NOT
  re-codified here.
- Non-job classifications (audit script updates):
  - `ANSIBLE_MANAGED` (new bucket): `jevos-swap-reclaim.timer` +
    `mddb-embed-probe.timer` (idc03) — batch-1 exclusions confirmed;
    ansible-owned / render-inexpressible (Requires, RandomizedDelaySec,
    AccuracySec, Restart=on-failure).
  - `SCRIPT_INSTALLED` += `ada-scenario-smoke.timer` +
    `ada-bench-casting.timer` (idc03) — installed by
    `stacks/services/ada-scenario-runner/install.sh`; smoke's .service is
    podman-quadlet generated so it can never be a rendered unit.
  - `MASKED` (new bucket): `wp-backup-pull.timer` (idc02) — unit state
    masked, deliberately dead.
- `.path`/`.socket` extras codified: `line-chat-timeline.path` ->
  `ansible/files/idc03/user-units/` (triggers the declared
  line-chat-timeline job; no idc03 user-unit deploy playbook exists yet —
  file is catalog-only), `weaviate-embed-proxy.{socket,service}` ->
  `ansible/files/tony-omen/user-units/` + wired into
  `tony-omen-user-services.yml` (socket enabled, service socket-activated).

## render-jobs.py change

`timeout: infinity` now renders `TimeoutStartSec=infinity`. Live user
units without TimeoutStartSec have effective infinity (user-manager
default, NOT the 90s system default — verified via
`systemctl --user show`). Batches 1-3 capped these at catalog standards;
this batch codifies verbatim per card spec.

## Verbatim-preservation techniques used

- `ExecStartPost=` folded into `exec:` list item 2 — for Type=oneshot a
  later ExecStart runs only on predecessor success, same contract
  (chaba-cms-reflect, chaba-route-health on tony-dell).
- `StandardOutput=/StandardError=append:<log>` preserved via systemd
  ExecStart `>> <log> 2>&1` redirection (chaba-kb-audit,
  chaba-mn01-sync on omen; chaba-system-report on dell).
- `ConditionPathExists=!<path>` via `condition_path:` (devin-cleanup).
- `OnFailure=` via `on_failure:` (ada-review-refresh `%p` specifier,
  chaba-services-regen-fail.service).
- `env:`/`env_file:`/`cwd:`/`after:`/`wants:` for Environment,
  EnvironmentFile, WorkingDirectory, After/Wants.
- `User=tony` dropped (no-op in user units); `StandardOutput=journal`
  dropped (user-manager default); redundant `Unit=` same-name lines
  dropped.

## Known expressiveness gaps (documented in job notes)

- `every:` timers always render `OnBootSec=1min`; live OnBootSec values
  of 2-10min collapse to it (first post-boot fire up to ~9min earlier).
- `OnActiveSec`/`AccuracySec` (cast-ha-panel, update-cam-frame) and
  `RandomizedDelaySec` (devin-dispatch-prune) have no renderer
  equivalent — steady-state cadence preserved, first-fire jitter/boot
  delay differs slightly.
- update-cam-frame: live OnBootSec=5s -> rendered 1min.
- Drop-ins left in place and still apply: weaviate-index
  (.d/99-cpu-priority.conf ansible + .d/timeout.conf),
  focus-dispatcher-overnight (.d/20m-timeout.conf — codified
  timeout:20m makes it a no-op).

## Incidental finding (NOT installed — needs decision)

`opencode-models-verify` `on_calendar: '*:*:MM:00'` is unparseable by
systemd (`Failed to parse calendar specification`). Live units on
idc02 (`*:20`) and idc03 (`*:28`) carry the same broken value — those
timers are DEAD (no next elapse; last fired ~13:20/13:28). tony-dell and
tony-omen live units carry the intended `*-*-* *:MM:00` form. Manifest
fixed to the valid form for all 5 host entries + generated units
regenerated; idc02/idc03 were NOT re-installed (reviving a dead
verify/probe-all-routes job is a behavior change — it can auto-toggle
models). Next full `render-jobs --install` on those hosts revives it;
flagged on the card for a decision.

## Possible dual-run flagged (not changed)

`focus-dispatcher` + `focus-dispatcher-overnight` run on tony-omen while
ssot.focus-dispatcher.yml names tony_dell canonical and
focus-dispatcher-overnight is also a declared idc03 job. Both omen units
are live + monitored (timer-alert cards exist) — codified verbatim,
dual-run question left for Tony.

## Verify

- `python3 scripts/render-jobs.py --check` -> OK 331 jobs, 8 hosts.
- `python3 scripts/ops/timer-catalog-audit.py --dry-run` -> UNKNOWN=1
  (orphan only), per-host job counts omen=62 dell=60 idc02=33 mn01=11.
- On-host: `systemctl --user list-timers` shows all new timers active
  with sane next elapse; `systemctl --user cat <unit>` shows rendered
  units; `systemctl --user show <svc> -p ExecStart` confirms `>>`
  redirect parsed.
