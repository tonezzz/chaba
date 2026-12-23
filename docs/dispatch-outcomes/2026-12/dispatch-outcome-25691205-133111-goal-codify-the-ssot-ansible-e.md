# Dispatch outcome — ansible-ssot-policy-docs

Codified the 2026-12-05 SSOT<->Ansible efficiency policy. Doc-only; no playbook/script/inventory changes.

## What changed

- `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`
  - New `query_routing:` section: exact key/path/field lookups go to grep / ssot-search on the local checkout; fuzzy/topic lookups go to MDDB `infrastructure-ssot` as hints only (always confirm against YAML — mirror lags merges); before fleet runs confirm controller checkout freshness (`chaba-repo-sync.timer` on tony-dell, ~hourly) since playbooks read SSOT from disk at `playbook_dir`.
  - `prep_plan_apply_verify.run_ledger.mandate`: every mutating/approval-gated run MUST go through `scripts/ansible-run.sh`; bare `ansible-playbook` only for read-only `--check`/`--diff`/probe runs.
  - Workflow step 9 `file_evidence`: added declare-verify symmetry — changes altering expected state must update the declaring SSOT (`ssot.audit.hosts.yml` / `ssot.jobs.yml` / `ssot.host-software.yml` / mirrored inventory group) in the same job.
- `.agents/skills/ansible-first/SKILL.md` (repo copy only — the `skill_mirror` canonical): mirrored all three rules — query-routing paragraph in §3, run-ledger guardrail in Guardrails, declare-verify sentence appended to step 9.
- `ansible/README.md` Conventions: two one-line rules — ansible-run.sh mandate for mutating/gated runs; declare-verify symmetry (declaring SSOT + mirrored inventory group in the same commit).

## Verify

- `node scripts/ssot-validate-all.mjs` — 12,400 files, 0 errors; `infrastructure/ssot.ansible-change-procedure.yml` ✅ Valid.
- `git diff --name-only` touches only the three files above.
- Rollback: `git revert` of this commit.

## Card comms

Outcome posted to card `ansible-ssot-policy-docs` via board-api `/comment`.

lessons: []
