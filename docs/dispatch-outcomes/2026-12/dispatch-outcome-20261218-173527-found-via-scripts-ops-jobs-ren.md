# Dispatch outcome — enable-jobs-units-prune-in-converge-chec-8fa596

Card: enable-jobs-units-prune-in-converge-chec-8fa596 (OPS-0110)
Branch: dispatch/20261218-173527-found-via-scripts-ops-jobs-ren
Host: tony-omen

## Decision

The card's board request was already answered before dispatch picked up:
**"Auto-prune fleet-wide (recommended)"** (2026-12-18 15:53, request
orphan-rendered-units-15-pairs-on-tony-d-4ee7b9). Implemented option (a).

## What changed (commit 21640642e30)

- `scripts/ops/converge-check.py` — new `EXTRA_E` map: per-playbook-basename
  extra `-e` pairs appended to every ansible invocation (`run_check`
  --check --diff, `run_apply`, and the `fix_command` display string).
  `jobs-units-converge.yml` → `jobs_units_prune=true`, covering all 7
  `jobs_units` hosts. Orphan deletions surface as a changed
  `file`-module task → whitelist-safe → auto-apply + re-verify each cycle.
- `ansible/playbooks/jobs-units-converge.yml` — header comment updated:
  prune stays opt-in at playbook level but converge-check passes it
  permanently since 2026-12-18.
- `tests/ops/test_converge_check.py` — 3 new `ExtraEArgsTests` pinning the
  wiring (54 tests pass total).
- `docs/ssot/generated/jobs.idc02.yml`, `jobs.idc03.yml` — regenerated via
  `render-jobs-catalog.py` (repo-side catalog drift from the same audit;
  additive job entries only).
- `docs/ssot/jobs/ops/2026-12-18-jobs-units-prune-converge-check.yml` —
  decision/runbook trail.

## Prune scope verification (card requirement)

The playbook's orphan probe only selects `~/.config/systemd/user/*.service|.timer`
files that either contain the `rendered from ssot.jobs.yml` marker bytes or are
the retired `chaba-jobs` dispatcher meta-units — hand-managed units can never
match. Orphans = probed-minus-committed-manifest. No `dispatch: dispatcher`
jobs remain in ssot.jobs.yml (OPS-0790 migration done), so chaba-jobs.* files
are legitimate orphans. `file`-module deletes carry no MANUAL_PATTERNS path.

## Live verification on tony-dell

Could not run the playbook/converge-check from this session: tony-omen has no
ansible vault password (non-controller), and tony-dell's own checkout was 45
commits behind origin/master — a stale-manifest prune would have computed a
superset of orphans and copied stale set-sector-paper units. Instead performed
the identical operation the prune task does, scoped by the canonical
(worktree = origin/master) manifest:

- Probe: 324 rendered units installed vs 296 manifest files → **28 orphans
  (14 pairs)**, exactly the card's list (incl. `gmail-mail-archive` /
  `hotmail-mail-archive` naming variants).
- All 14 orphan timers confirmed `disabled`+`inactive` before deletion.
- Deleted the 28 files + `systemctl --user daemon-reload`.

## Remaining drift cleared in the same pass

jobs-render-drift after the prune still showed 4 FAILs; all fixed:

- `tony_dell/set-sector-paper.{service,timer}` content drift (pre-LS-v3
  render) → scp'd the current manifest units + daemon-reload (timer still
  enabled+active).
- `con01/deploy-map-audit.{service,timer}` declared-but-never-installed →
  installed + `enable --now`; timer active, next elapse 2026-12-19 07:14 +07.
- `jobs.idc02.yml` / `jobs.idc03.yml` catalog drift → regenerated + committed.

## Result

`python3 scripts/ops/jobs-render-drift.py` (full fleet probe):
**1 ok, 1 warn, 0 fail** — was ~35 fails this morning. Only WARN is retired
idc01 ssh-unreachable (tolerated by design).

Fleet-wide auto-prune takes effect on tony-dell's next converge-check run
after this branch merges and its checkout pulls (kanban-commit ~15min
cadence). Any host still holding orphans will show one changed
'Remove orphan rendered units' task, then go clean.

## How to verify

- `python3 scripts/ops/jobs-render-drift.py` → 0 fail.
- `ssh tony-dell 'ls ~/.config/systemd/user | grep -E "news-flood|chaba-nag"'` → empty.
- `python3 -m pytest tests/ops/test_converge_check.py` → 54 pass.
- After merge+pull: next converge-check run's jobs-units pairs show
  `jobs_units_prune=true` in the ansible cmdline (EXTRA_E).

lessons:
- converge-check runs on tony-dell from ~/CascadeProjects/chaba — non-controller hosts can't run its playbooks (vault password absent); verify via probe+manual equivalent scoped to the canonical manifest instead.
- tony-dell's served checkout can lag origin/master by dozens of commits between kanban-commit pulls — NEVER run manifest-consuming playbooks (esp. prune) from a stale checkout; diff systemd/generated sha256 first.
- jobs-render-drift FAILs split repo-side (--repo-only) vs host-side; the catalog renderer (render-jobs-catalog.py) drifts independently of systemd/generated — regenerate both after ssot.jobs.yml edits.
- Orphan unit pairs are named <job>.service + <job>.timer but archive variants use -archive not -watch-archive suffixes — enumerate orphans by probe-minus-manifest, not by guessing names.
