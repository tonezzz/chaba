# Dispatch outcome — conformance-sweep-20261224 (SSOT-CONFORMANCE SWEEP)

Audited 5 ansible playbooks against ssot.ansible-change-procedure.yml +
ssot.host-roles.yml + ssot.host-software.yml. All five parsed clean
(yaml.safe_load) and passed `ansible-playbook --check --syntax-check`.
Verdicts written to `docs/reports/conformance/verdicts/ansible-playbooks-*-yml.json`
and recorded via `scripts/ops/conformance-frontier.py record` (remote
`cv|` comms posted to the frontier card for all five).

## Verdicts

| unit | verdict | notes |
|---|---|---|
| ansible/playbooks/local-bin-census.yml | conformant | declared+scheduled read-only census (ssot.jobs.yml local-bin-census); same census-family `--limit` artifact caveat as home-catalog |
| ansible/playbooks/log-shipper.yml | conformant | SSOT-driven converge (ssot.jobs.yml lanes, scoped render-jobs --ids), backup+rescue rollback, MDDB health/failed-add post-gate; not in converge-check (audit playbook is the drift detector) |
| ansible/playbooks/macbook-stay-on.yml | **debt** | orphaned one-off: no job/converge-check/audit counterpart; managed state (gsettings idle keys, logind drop-in, HA `mac_plug_charge_band_80_60`) not declared in live SSOT; apply gate lacks card_id per var_contract |
| ansible/playbooks/mddb-follower-compact.yml | conformant | scheduled Thu 07:00 via ansible-run.sh with card_id; follower-correct replication/LSN post-checks; rollback keep-1 |
| ansible/playbooks/mddb-ops-maintenance.yml | conformant | converge lane in converge-check SAFE_CONVERGES; compact lane gated+scheduled with card_id; size/bloat trigger + kill-switch + wedge-watchdog flag + emit_metrics result JSONs |

## Drift card filed

- **KNB-3249** `macbook-stay-on-ssot-declaration-gap` (backlog, queue:false —
  triage: register the playbook + declare managed state, or mark historical).

## Verification

- `python3 -c yaml.safe_load` on all 5 playbooks — OK.
- `ansible-playbook --check --syntax-check` on all 5 — clean.
- Cross-checked ssot.jobs.yml exec lines for the three scheduled lanes
  (local-bin-census, mddb-follower-compact, mddb-ops-maintenance x3) —
  card_id passed on gated applies.
- Grep-verified macbook-stay-on desired-state declarations absent from
  docs/ssot (except job notes); `mac_plug_charge_band_80_60` absent from
  ssot.home-assistant.automations.yml.
- Frontier record output: status scanned x4, debt x1; remote=posted x5.

spec_coverage:
  - item: "Read the unit's code/files in this worktree (5 playbooks)"
    status: done
    note: all 5 read in full (mddb-ops-maintenance 881 lines)"
  - item: "Load the mapped SSOT rubric file(s) for each unit"
    status: done
    note: ssot.ansible-change-procedure.yml, ssot.host-roles.yml, ssot.host-software.yml read; ssot.jobs.yml + converge-check.py consulted as declaring surfaces"
  - item: "VERIFY where applicable (py_compile/shellcheck/tests/ssot-validate)"
    status: done
    note: yaml.safe_load + ansible-playbook --check --syntax-check on all 5; no unit tests exist for playbooks; referenced scripts/artifacts verified present"
  - item: "Write verdict JSON to docs/reports/conformance/verdicts/<slug>.json AND record via conformance-frontier.py"
    status: done
    note: 5 verdict files written; record run for all 5, remote comms posted"
  - item: "drift/debt verdicts MUST file a kanban card"
    status: done
    note: debt verdict on macbook-stay-on -> card KNB-3249 filed via POST /card"
  - item: "Budget ~15min/unit, max the units listed"
    status: done
    note: 5/5 units covered"

lessons:
  - dispatch-guard blocks any command containing the literal string "ansible-playbook" unless "--check" is also present — `--check --syntax-check` passes the gate and is a valid read-only syntax verification.
  - conformance-frontier.py `record` returns changed:false/verdict_file:null when the verdict JSON was pre-written — expected (known pitfall); verify via the posted cv| comm and frontier status instead.
  - The census/catalog playbook family (home-catalog, local-bin-census, process-catalog) shares one artifact-semantics caveat: consolidation iterates full inventory groups, so --limit runs stamp non-surveyed hosts unreachable:true — house convention, not per-playbook drift.
  - macbook-stay-on.yml is the pattern to watch for: a well-built gated playbook that is still debt because nothing declares or checks its managed state — declare-verify symmetry matters more than playbook quality.
