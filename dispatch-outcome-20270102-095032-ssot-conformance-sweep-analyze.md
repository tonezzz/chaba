# Dispatch outcome — SSOT-CONFORMANCE SWEEP (conformance-sweep-20270101)

Date: 2027-01-02. Host: idc02 worktree `dispatch-wt-20270102-095032-ssot-conformance-sweep-analyze`.

## What was done

Audited all 5 assigned ansible playbooks against `ssot.ansible-change-procedure.yml`,
`ssot.host-roles.yml`, `ssot.host-software.yml`. Three units already carried current
verdicts from the 2026-12-31/2027-01-01 sweeps; two needed fresh audits and one needed
a re-audit after its drift fix landed.

| unit | verdict | notes |
|---|---|---|
| ansible/playbooks/audit-board-pipeline.yml | conformant | verified read-only probe; declared units only; explicit `hosts: idc03` |
| ansible/playbooks/board-pipeline-converge.yml | **drift** | gated apply lacks card_id/card_ref assert (var_contract.gated_apply) — card KNB-4040 filed |
| ansible/playbooks/chrome-memory-saver.yml | conformant (re-audit) | prior drift verdict was stale — ebcb81fbad3 added `chrome_mem_saver_apply` gate + card assert + registry entry; residual minors noted |
| ansible/playbooks/deploy-agy-cli.yml | drift (existing, current) | playbook unchanged since 2026-12-31 17:56 verdict; scope/gate drift already carded by prior sweep |
| ansible/playbooks/devin-desktop-health.yml | drift (existing, current) | playbook unchanged since 2026-12-31 verdict; missing card assert on `health_apply` already carded |

## Verdict files

- `docs/reports/conformance/verdicts/ansible-playbooks-audit-board-pipeline-yml.json` (new)
- `docs/reports/conformance/verdicts/ansible-playbooks-board-pipeline-converge-yml.json` (new)
- `docs/reports/conformance/verdicts/ansible-playbooks-chrome-memory-saver-yml.json` (rewritten — supersedes stale drift verdict)

All 5 recorded via `scripts/ops/conformance-frontier.py record --actor devin`
(remote `cv|` comms posted to the `conformance-frontier` card; verified in
`reports/conformance/frontier.json` `verdict_ref` — the printed `verdict_file: null`
is the known cosmetic bug).

## Drift card filed

- **KNB-4040** `conformance-board-pipeline-converge-card-assert` (queued): add the
  standard gated-apply card-traceability assert to board-pipeline-converge.yml,
  mirroring chrome-memory-saver.yml/mn01-base.yml.

## Verification

- `yaml.safe_load` OK on all three audited playbooks.
- `ansible-playbook --syntax-check --check` rc=0 on all three (run from `ansible/`).
- Declare-verify symmetry checked: probed/remediated units (chaba-board-api.service,
  chaba-board-render.timer, kanban-commit.timer, dispatch-iteration-shadow.timer)
  are declared in `ssot.audit.hosts.yml` idc03 expected_services and `ssot.jobs.yml`.
- `ansible_user=tony` on inventory `vps.idc03` confirms `served_checkout` resolves to
  the declared served path `/home/tony/CascadeProjects/chaba-tony-dell`.

## spec_coverage

- item: "For EACH unit: read code, load mapped SSOT rubrics, verify (py_compile/shellcheck/tests/ssot-validate), write verdict JSON to docs/reports/conformance/verdicts/<slug>.json"
  status: done
  note: all 5 units audited; 3 verdict files written/updated; yaml.safe_load + ansible --syntax-check --check as the applicable verifications (no python/shell units in scope)
- item: "record verdict via conformance-frontier.py record --verdict --ref --actor devin"
  status: done
  note: 5 record calls ran rc=0, remote comms posted; verdict_ref verified in reports/conformance/frontier.json
- item: "drift/debt verdicts MUST file a kanban card via POST /card"
  status: done
  note: board-pipeline-converge drift -> KNB-4040; the two pre-existing drift verdicts (deploy-agy-cli, devin-desktop-health) were carded by the prior sweep
- item: "post progress + final comms to card conformance-sweep-20270101"
  status: done
  note: progress comment posted at start; final summary comm posted at end

## lessons

- Conformance verdicts are snapshots: chrome-memory-saver's drift verdict predated its gated-apply fix (ebcb81fbad3) by ~30min — always `git log` the unit since the verdict commit before trusting a stored verdict.
- `conformance-frontier.py record` prints `verdict_file: null` even on success — verify via `reports/conformance/frontier.json` (gitignored per-checkout state at `reports/`, NOT the stale committed `docs/reports/conformance/frontier.json` hand-seed).
- ansible-playbook in dispatch sessions is guard-blocked unless `--check` is present — `--syntax-check --check` passes the guard and still validates syntax.
- board-pipeline playbooks (KNB-3932, added 2026-12-31) probe only ssot-declared units — declare-verify symmetry held on first audit; the converge half still missed the now-standard card_id assert.
