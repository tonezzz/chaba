# Dispatch outcome — ssot-conformance-sweep-analyze (conformance-sweep-20261207)

## What was done

Audited all 5 assigned ansible playbook units against the mapped SSOT rubrics
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`), wrote full verdict JSONs, and recorded each via
`scripts/ops/conformance-frontier.py record` (all 5 → `scanned`/`conformant`,
remote `cv|` comms posted to the `conformance-frontier` card).

## Verdicts (all conformant)

| Unit | Verdict | Notes |
|---|---|---|
| ansible/playbooks/audit-stale-checkouts.yml | conformant | read-only exec-checkout drift audit; board-api card+fp-dedupe+decision requests; scheduled via idc02 ansible-audit-board lane. Minor: probe `git fetch`es (loosely "read-only"), not in playbook_registry. |
| ansible/playbooks/audit-worktrees.yml | conformant | read-only worktree hygiene audit; wt_policy + wt_role_overrides correctly encode the idc03 served-writer exception; consumes ssot.audit.hosts.yml offline_ok via ssot_key_map. |
| ansible/playbooks/authelia-deploy.yml | conformant | gated authelia_apply=false, tony-dell-pinned, secrets generated on-target only, health-verified; matches ssot.audit.hosts.yml + ssot.routes.yml declarations. Minor: no card_id traceability vars, not in registry (one-shot pilot). |
| ansible/playbooks/backup-verify.yml | conformant | verified live fleet run 2026-12-07 (job SSOT); restic creds never printed; declared repos mirror DR SSOT + restic_backup group + ssot.jobs.yml cadence binding. |
| ansible/playbooks/become-smoke.yml | conformant | minimal uid-0 become assert (OPS-1597 regression). Minor: `hosts: all` lacks `!disabled:!macos` — blanket run hits dead idc01 + ssh-disabled kk-mac; intended use is --limit per job doc. |

## Finding filed (real drift, not in the playbook itself)

- **KNB-2085** `ssot-jobs-macbook-fleet-restic-codify` (backlog):
  `fleet-restic-backup` has ssot.jobs.yml entries for idc02/idc03/tony_omen/mn01
  but NOT tony-macbook, though the timer is live (05:15 per inventory
  `restic_backup` group). backup-verify.yml carries a `cadence_hours: 24`
  fallback "pending codification" — the job SSOT itself flags "worth a
  follow-up card". Card spec includes dropping the fallback after codifying.

## Deliverables / how to verify

- Verdict files: `docs/reports/conformance/verdicts/ansible-playbooks-{audit-stale-checkouts,audit-worktrees,authelia-deploy,backup-verify,become-smoke}-yml.json` (committed `3a194a3af67` on this dispatch branch).
- Frontier state: `reports/conformance/frontier.json` (gitignored, per-checkout) shows all 5 units `scanned`/`conformant`; `cv|` comms posted to card `conformance-frontier`.
- Verify: `python3 -c "import json;d=json.load(open('reports/conformance/frontier.json'));print({k:v for k,v in d['units'].items() if 'backup-verify' in k})"` or re-run `python3 scripts/ops/conformance-frontier.py sync`.

## Notes

- No drift/debt verdicts → no mandatory drift cards; the one real finding was
  filed anyway as KNB-2085 per the verdict's followups.
- All playbooks parsed clean via `yaml.safe_load`; referenced artifacts
  (worktree-audit.j2, sudo_rs group_vars, stacks/tony-dell/authelia/*,
  ssot_key_map, inventory groups) verified present.

lessons:
- conformance-frontier.py state lives at repo-root `reports/conformance/frontier.json` (gitignored), NOT `docs/reports/conformance/frontier.json` — the latter is a stale committed copy; check `reports/` when verifying record results.
- `record --verdict-file <path>` does not rewrite the file (assumes agent wrote it); pass `--ref docs/reports/...` + `--verdict-file` same path and it just links.
- ansible audit playbooks in this repo share a board_notify pattern: opt-in var, /card create tolerating 'already exists', fp= comment dedupe, fp=cleared close-out — conformant by construction; check for deviations rather than re-deriving.
