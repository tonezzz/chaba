# Dispatch outcome — idc02-unit-drift-converge-4-emit-jobs-un

Date: 2026-12-13 · Card: idc02-unit-drift-converge-4-emit-jobs-un (OPS-2232) · Branch: dispatch/20261213-105228-evidence-ansible-run-sh-playbo

## What the card asked

Evidence run `jobs-units-converge --check --diff -e jobs_units_apply=true --limit idc02`
showed drift: 4 tool-events-emit-* units in the committed manifest but never
installed on idc02, plus ~60 mode-bit deltas. Decide: converge if the emit jobs
are legit, else review `ssot.jobs.yml` host assignments.

## Verdict: emit jobs are legit — converged idc02

- `ssot.jobs.yml` deliberately declares `tool-events-emit-devin`,
  `tool-events-emit-ada-ocb`, `tool-events-emit-opencode` on idc02 (fleet-wide
  NestTools telemetry rollout, card nesttools-telemetry-schedule-emit-devin-00af50).
- Committed `systemd/generated/idc02/` manifest == fresh render
  (`jobs-render-drift --repo-only` clean for idc02 generated-units).
- Pre-flight on idc02: emitter scripts (`tool-events.py`, `job-emit.py`,
  `fleet-restic-backup.sh`) and ALL THREE condition_paths
  (`sessions.db`, `calls.jsonl`, `opencode.db`) exist — the jobs will actually
  run, not stay inert.

## Applied

`scripts/ansible-run.sh playbooks/jobs-units-converge.yml --limit idc02 -e jobs_units_apply=true -e card_id=idc02-unit-drift-converge-4-emit-jobs-un`

- Run 1: copy succeeded (66 files: 6 new emit units + ~60 mode fixes +
  fleet-restic-backup content update), then daemon-reload hit a transient
  user-bus timeout under load ~6.7 — unit files were in place.
- Run 2 (idempotent): all copies ok, enable+start fired on exactly the 3 emit
  timers, verify: **"idc02: 50 rendered timer(s); 0 problem(s)"**, rc=0.
- Consumer proof: `tool-events-emit-{devin,ada-ocb,opencode}.service`
  ExecMainStatus=0 on first fire; timers active waiting, next elapse ~hourly;
  `~/var/chaba/reports/tool-calls.jsonl` on idc02 now carries `host:"idc02"`
  events (52k lines).

## Root cause found + fixed (the reason this needed a dispatch at all)

`jobs-units-converge.yml --check --diff` exits rc=2 whenever the manifest has
units not yet installed: copy doesn't write files in check mode, so the
enable/start systemd task fails "Could not find the requested service".
converge-check maps rc!=0 -> status=error -> auto-apply permanently blocked.
Every host that gained rendered units after 2026-12-08 (the emit rollout)
sits with the same latent drift — verified con01 and idc03 have ZERO
emit unit files installed.

Fix committed: probe which rendered `.timer` files exist on the host
(`stat`) and enable only those — absent files are already flagged by the
copy task; apply runs have already copied everything. Drift-detection
coverage unchanged.

## Other repo-side drift cleared (same branch)

- `docs/ssot/generated/jobs.{idc02,tony_dell,tony_omen}.yml` catalogs
  regenerated (missing ansible-disk-remediate + dell twin,
  portfolio-morning-digest).
- Removed two MERGE-RESURRECTED `host: tony_omen` entries for
  `ada-tg-webhook-watch` + `devin-dispatch-tg-watch` — both jobs are
  idc03-only by two prior decisions (loopback-only relay :8911 + idc03 MDDB
  leader). Stale merges keep re-adding the declarations while generated
  units stay deleted -> permanent jobs-render-drift FAIL + a loaded gun.
  `jobs-render-drift --repo-only` now reports **0 fail** (was 6).
- Follow-up card OPS-2283 created then resolved-by-branch (comment posted).

## Commits on this branch

- `aa54a3b1827` — playbook check-mode fix + regen idc02/tony_dell catalogs
- `13901c8a73b` — drop resurrected tony_omen tg-watch entries + regen catalog
- `758484087d6` — jobs trail doc `docs/ssot/jobs/ops/2026-12-13-jobs-units-converge-checkmode-fix.yml`

## How to verify

- idc02: `ssh idc02 'systemctl --user list-timers "tool-events-emit-*"'` —
  3 timers active waiting; `systemctl --user show tool-events-emit-devin.service
  -p ExecMainStatus` = 0.
- `python3 scripts/ops/jobs-render-drift.py --repo-only` -> 0 fail.
- Playbook fix verified live: `--check --diff -e jobs_units_apply=true
  --limit mn01` (mn01 has the same 3 pending emit units, small manifest)
  exited **rc=0** — enable task looped only the 13 installed timers,
  skipped the 3 absent ones, verify probe reports them "not active"
  (informational). Pre-fix this scenario exited rc=2. An idc03 --check
  (316-file manifest) was started for extra coverage and killed after
  ~70min still inside the copy loop — mn01 already proved the path.
- Next daily converge-check: `jobs-units-converge.yml@<host>` should report
  clean on idc02 and auto-apply the emit units on the remaining hosts
  (con01/idc03/mn01/tony_dell/tony_omen/tony-macbook) once this branch merges
  and tony-dell's checkout pulls it.

## Notes / risks

- First apply's daemon-reload timeout was transient (load ~6.7); retry
  succeeded. If it recurs fleet-wide it may deserve its own look.
- The playbook fix changes check-mode behavior for ALL hosts — verified
  live on mn01 (rc=0 with pending new units) and syntax-checked; the
  enable loop now covers only installed timers, which is exactly the set
  a real apply can act on anyway.

lessons:
- jobs-units-converge --check fails rc=2 on not-yet-installed manifest units (systemd can't see un-copied files) — converge-check reads that as error and NEVER auto-applies new-unit drift; probe file existence before the enable task.
- ssot.jobs.yml job moves/retirements need BOTH the declaration edit AND generated-manifest regen — and re-verification after merges; stale dispatch branches resurrected the same two tony_omen entries twice in 2 days.
- ansible ad-hoc on this fleet defaults become=True (root) — user-systemd checks need the playbook's become:false path or explicit /home/tony paths; `su - user -c 'systemctl --user'` lacks the user bus.
- jobs-render-drift --repo-only is the fast bisect for manifest/catalog drift before touching hosts; --hosts only filters the SSH probe lane.
