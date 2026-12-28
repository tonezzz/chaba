# Dispatch outcome — ssot-conformance-sweep-analyze (2026-12-29)

Card: conformance-sweep-20261225. Contract: conformance audit of 5 ansible
playbooks vs ssot.ansible-change-procedure.yml + ssot.host-roles.yml +
ssot.host-software.yml.

## Result

All 5 units audited, verdict JSONs written to
`docs/reports/conformance/verdicts/ansible-playbooks-<unit>-yml.json`,
recorded via `scripts/ops/conformance-frontier.py record` (cv| comms
posted to the standing `conformance-frontier` card; `remote: posted` for
all five). `ansible-playbook --syntax-check --check` clean on all 5.

| unit | verdict | note |
|---|---|---|
| immich-upgrade.yml | conformant | exemplary gated apply; namespaced `immich_upgrade_card_id` invisible to ansible-ledger board_notify (systemic, minor) |
| kk-mac-gdrive-backup.yml | conformant | prior debt/drift findings verified FIXED on disk: `kk_backup_card_id` asserts in all 3 plays, units codified under ansible/files/tony-dell/user-units/, timer declared in ssot.audit.hosts.yml |
| memory-prepare.yml | **drift** | mutates session_capture hosts (enable/start render timer + forced render) with no apply gate / card_id vs var_contract.gated_apply — open card `memory-prepare-yml-lacks-gated-apply-con-f802b6` (MEM-3524) already covers it; commented there, not duplicated |
| memory-pressure-dig.yml | conformant | genuinely read-only probes; only opt-in localhost trend append |
| memory-verify.yml | conformant | read-only on hosts; hard limit read live from ssot.chaba.memory.yml |

## Follow-ups surfaced (no new cards filed)

- OPS-3525 (`kk-mac-gdrive-backup-yml-gated-applies-l-9acdee`, backlog) is
  stale: its finding (no card_id on gated applies) was fixed by
  conformance-kk-mac-gdrive-backup-catalog (done 2026-12-28). Only
  residual nuance: `kk_backup_card_id` is namespaced, so
  scripts/ops/ansible-ledger.py (key=='card_id' only) still won't
  auto-board-notify gated applies. Same pattern in immich-upgrade
  (`immich_upgrade_card_id`) and ~3 other playbooks — candidate for one
  small card aligning ledger extraction or the var_contract naming.
- kk-mac rclone+gdrive remote dependency is not a declared
  ssot.host-software capability (kk-mac lists python3/venv/ollama_bge_m3
  only); playbook preflights it, so failure mode is a clean report.

## How to verify

- `git show --stat HEAD` — 5 verdict JSONs committed.
- `python3 scripts/ops/conformance-frontier.py next 10` after `sync` —
  units show scanned/drift; `reports/conformance/frontier.json` (local,
  gitignored) has the entries.
- Card comms on conformance-sweep-20261225 + standing
  `conformance-frontier` card carry the `cv|` records.

spec_coverage:
  - item: "Audit each of the 5 listed playbooks vs the 3 mapped SSOT rubrics"
    status: done
    note: "all 5 read end-to-end; rubrics loaded; host/inventory/group_vars/artifact references verified on disk"
  - item: "VERIFY where applicable (py_compile / shellcheck-ish / own tests / ssot-validate)"
    status: done
    note: "ansible-playbook --syntax-check --check clean x5 (dispatch-guard requires --check); YAML parse clean; no unit tests exist for playbooks"
  - item: "Write verdict JSON to docs/reports/conformance/verdicts/<slug>.json AND record via conformance-frontier.py record"
    status: done
    note: "5 files committed; record returned changed:true + remote:posted for all 5 (verdict_file:null is the known pre-written-file pitfall)"
  - item: "drift/debt verdicts MUST file a kanban card"
    status: done
    note: "memory-prepare=drift reuses existing open card memory-prepare-yml-lacks-gated-apply-con-f802b6 (MEM-3524) — commented there rather than filing a duplicate; no new drift/debt verdicts otherwise"

lessons:
  - These 5 units were already swept 3x (20261225/26/27 cards); verdict files from those runs never reached master — only cv| comms did. Always write+commit the verdict JSON in the worktree; the comm alone does not preserve the full verdict.
  - ansible-ledger.py board_notify only fires on literal `-e card_id=`; playbooks using `<name>_card_id` (immich_upgrade_card_id, kk_backup_card_id, ~3 others) enforce traceability in-playbook but are invisible to the ledger — systemic naming gap worth one card.
  - conformance-kk-mac-gdrive-backup-catalog (done 2026-12-28) already fixed the kk-mac gated-apply drift — verify prior card status before re-filing drift findings on re-swept units.
  - dispatch-guard blocks bare `ansible-playbook`; `--syntax-check --check -i inventory/hosts.yml` passes the guard and is a cheap syntax gate.
