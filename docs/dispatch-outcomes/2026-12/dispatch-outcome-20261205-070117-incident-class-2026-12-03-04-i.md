# Dispatch outcome — ansible-systemd-resource-governance (attempt 3)

## What happened

Attempt 2 completed the full implementation and applied it fleet-wide, but its
dispatch branch `dispatch/20261204-191214-...` conflicted with `origin/master`
in `docs/ssot/ssot.index.yml` and `scripts/ops/converge-check.py` (master had
meanwhile gained `ssot.mddb-retention.yml` index entries and the
`ollama-models.yml` converge pairs). Tony answered the merge-conflict request:
"resolve — let devin resolve the conflict and land it".

This run did exactly that:

1. Fetched `origin/master` and the prior dispatch branch.
2. Cherry-picked `8de8a29d4a1` onto current master.
3. Resolved both conflicts — both were purely additive; kept both sides
   (index now lists mddb-retention AND systemd-governance; converge-check now
   has both the ollama-models pairs and the 7 systemd-governance pairs).
4. Rebased onto `origin/master@98c7da48e2e` so the diff is clean (ahead 1,
   behind 0).
5. Pushed `dispatch/20261205-070117-incident-class-2026-12-03-04-i` for
   merge-sweep to land.

## Deliverable (unchanged from attempt 2, now landable)

- `docs/ssot/infrastructure/ssot.systemd-governance.yml` — 5 classes
  (interactive/datastore/gateway/inference = weight 1000;
  batch = 50, derived from ssot.jobs.yml job fleet), per-host unit→class map
  for all 7 governed hosts.
- `ansible/playbooks/systemd-governance.yml` — renders drop-ins
  (`99-cpu-priority.conf` / `99-cpu-deprioritize.conf`) via
  `scripts/systemd-governance.py`; user scope + dell system-scope ollama;
  `systemd_governance_apply=true` gate; check-mode safe census.
- `scripts/systemd-governance.py` — single renderer/validator
  (`--check` wired into `scripts/ci-standard.sh`).
- `scripts/ops/converge-check.py` — 7 new `systemd_governance_apply` converge
  pairs; `.d/` MANUAL_PATTERNS keeps auto-apply human-reviewed by design.
- `ansible/inventory/hosts.yml` — new `systemd_governed` group.
- `docs/ssot/jobs/infrastructure/2026-12-04-systemd-resource-governance.yml`
  — runbook trail (reboot survival, apply/rollback).
- `dispatch-outcome-20261204-191214-...md` — attempt-2 outcome doc.

## Verification this run

- `git diff origin/master` = exactly the 9 governance files, +828, no card
  churn.
- `python3 scripts/systemd-governance.py --check` → `OK 7 hosts, 5 classes,
  260 drop-ins`.
- `systemd-governance.py --host idc03` emits 115 drop-in items (batch fleet
  derived from ssot.jobs + declared units).
- `ssot.index.yml` parses as YAML; `converge-check.py` py_compiles; no
  conflict markers remain.
- Live-state verification was done in attempt 2 (idc03 115 drop-ins applied,
  dell/omen/idc02/con01/mn01/macbook converged, idempotent changed=0) — not
  re-run here; the payload is byte-identical.

## How to verify landing

- Merge-sweep should pick up
  `dispatch/20261205-070117-incident-class-2026-12-03-04-i` and merge cleanly
  (no conflicting paths vs master at push time).
- After merge: `python3 scripts/systemd-governance.py --check` on master.
- Drift detection: converge-check `--check --diff` per host flags any
  drop-in that diverges from SSOT; apply remains gated behind
  `-e systemd_governance_apply=true`.

lessons:
- Merge-sweep conflicts on SSOT index + converge-check.py are almost always
  additive — resolve by keeping both sides, then rebase onto latest master
  before pushing so the new diff is clean.
- origin/master moves fast with board-api card churn; always `git fetch` +
  rebase the dispatch branch before pushing, or the "behind N" noise hides
  real conflicts.
- `cherry-pick` + manual conflict resolution preserved attempt-2's verified
  payload without re-doing live ansible applies — good pattern when a prior
  dispatch did the work but failed only at merge.
