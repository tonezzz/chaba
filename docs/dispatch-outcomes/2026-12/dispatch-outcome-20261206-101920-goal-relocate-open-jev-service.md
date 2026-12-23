# Dispatch outcome — openjev-relocate-to-con01 (attempt 2)

## What this attempt actually did

Attempt 1 (2026-12-05, tony-dell) completed the entire relocation: con01
provisioned (rsync 9.3G incl .venv, torch CPU), unit converged via new
`ansible/playbooks/con01-jev-services.yml`, ~4.3h clean soak, all live
consumers flipped to `http://100.72.146.39:8777`, idc02 open-jev stopped.
Its only failure was the merge-sweep: `scripts/ops/converge-check.py`
conflicted with master (master had added the `jevos-service.yml` CONVERGES
entry in the same block).

This attempt (on con01) resolved exactly that:

1. Merged `origin/dispatch/25691205-161620-goal-relocate-open-jev-service`
   into a fresh worktree branch off master tip. Single conflict in
   `converge-check.py` — resolved by keeping BOTH entries (master's
   jevos-service.yml + the branch's con01-jev-services.yml).
2. Re-merged `origin/master` (kanban-commit had moved it) — clean.
3. Pushed `HEAD:master` — landed as `0a7b7265a9d`. Dispatch branch
   `dispatch/20261206-101920-goal-relocate-open-jev-service` also pushed.

## Live-state verification (2026-12-06 ~10:25 +07)

- con01 `open-jev.service` active; `GET http://100.72.146.39:8777/health`
  → `{"ok":true,"model":"models/gemma-3-4b-it","backend":"torch","device":"cpu"}`.
- idc02 `open-jev.service`: inactive; was still `enabled` (would have
  restarted on next login/boot) — ran `systemctl --user disable`, now
  `disabled`+`inactive`. Unit file, checkout, and gemma-3-4b-it weights
  remain on-host as warm rollback through ~2026-12-12 per card spec.
- Consumer env files all point at con01: idc03 `ada-chaba.env`,
  `ada-ha-tony.env`, `tony-ha/backend.env`, `kk-ha/backend.env`, and
  omen `ada-kk-dev.env` → `ADA_COMMAND_LLM_URL=http://100.72.146.39:8777`.
- Live units active on idc03: ada-chaba, ada-ha-tony, ada-kk,
  ada-tg-relay-kk.

## What landed on master (from attempt-1 branch, now merged)

- `ansible/playbooks/con01-jev-services.yml` + `ansible/files/con01/user-units/open-jev.service` (new)
- `ansible/playbooks/idc02-jev-services.yml` (open-jev marked standby)
- secrets-config declarations for `ADA_COMMAND_LLM_URL` (idc03, tony-omen host_vars)
- `scripts/jev/noul-gate.py` default URL → con01; `scripts/ada/nest-overview.py` heavy-a → con01
- `.devin/skills/noul-gate/SKILL.md` endpoint table
- SSOT: `ssot.model-routing.yml` (dormant label fixed), `ssot.host-capacity.yml`,
  `ssot.audit.hosts.yml` (con01 +open-jev active; idc02 → inactive/standby),
  `ssot.systemd-governance.yml`, `ssot.reports.yml`
- Evidence: `docs/ssot/jobs/infrastructure/2026-12-05-openjev-relocate-con01.yml`
- Dispatch outcome doc from attempt 1

## How to verify

- `curl -s http://100.72.146.39:8777/health` → ok:true
- `ssh idc02 'systemctl --user is-enabled is-active open-jev.service'` → disabled/inactive
- `git log origin/master --oneline -3` → merge commits present; `0a7b7265a9d` on master
- `python3 scripts/ops/converge-check.py --check` (or grep CONVERGES) shows both jevos-service and con01-jev-services entries

## Rollback

idc02 warm copy intact through ~2026-12-12: `ssh idc02`,
`systemctl --user enable --now open-jev.service`, then flip
`ADA_COMMAND_LLM_URL` back to `http://100.123.163.11:8777` via env-key-set.

lessons:
- Merge-sweep conflicts on CONVERGES-style registry files are usually adjacent-entry collisions — resolve by keeping both entries, don't pick a side.
- `systemctl --user is-active` inactive ≠ disabled: check `is-enabled` too — a "stopped" unit can still be boot-enabled and resurrect.
- Dispatch attempt-2 pattern that worked: fresh worktree off master tip + merge the prior dispatch branch + re-merge moving master + `git push origin HEAD:master` (ff) — lands without needing the served checkout.
- kanban-commit moves master every ~15min; expect at least one re-merge between conflict resolution and push.
