# Dispatch outcome — conformance-sweep-20261225 (attempt 2)

## What was done

SSOT-conformance audit of the 5 assigned ansible playbook units against
`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`. Prior attempt never ran (fleet host deferrals —
no code failure). All 5 playbooks read in full; YAML syntax verified via
`yaml.safe_load`; cross-checked against the procedure's var_contract,
workflow gates, ssot.jobs.yml consumers, and inventory groups.

## Verdicts (recorded via conformance-frontier.py, remote cv| comms posted)

| unit | verdict | verdict file |
|---|---|---|
| ansible/playbooks/immich-upgrade.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-immich-upgrade-yml.json |
| ansible/playbooks/kk-mac-gdrive-backup.yml | debt | docs/reports/conformance/verdicts/ansible-playbooks-kk-mac-gdrive-backup-yml.json |
| ansible/playbooks/memory-prepare.yml | drift | docs/reports/conformance/verdicts/ansible-playbooks-memory-prepare-yml.json |
| ansible/playbooks/memory-pressure-dig.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-memory-pressure-dig-yml.json |
| ansible/playbooks/memory-verify.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-memory-verify-yml.json |

## Findings

- **memory-prepare.yml = drift (real work):** mutates session_capture hosts
  (systemctl enable/start chaba-render-memory.timer + forced render-memory.py
  run writing ~/.local/share/chaba/*) with NO apply/approved gate and no
  card_id — violates var_contract.gated_apply and the ansible-run.sh
  run-ledger mandate. No ssot.jobs.yml job invokes it, so every run is an
  untracked ad-hoc mutation. Filed card **MEM-3524**
  (`memory-prepare-yml-lacks-gated-apply-con-f802b6`).
- **kk-mac-gdrive-backup.yml = debt:** correctly gated
  (kk_external_retire_apply / kk_mac_backup_apply / sudoers -K flag) but no
  card_id/card_ref var, so gated applies can't be traced on a card and
  ansible-run.sh board_notify can't fire. Filed card **OPS-3525**
  (`kk-mac-gdrive-backup-yml-gated-applies-l-9acdee`). Both cards stamped
  `ansible:` disposition + `spec_verified=2026-12-28` via /card-set.
- **immich-upgrade.yml = conformant:** full gated-apply contract
  (apply var + card_id assert), timestamped backup incl. pg_dumpall before
  mutation, ordered restart, consumer-proof post-verify, secrets no_log'd.
- **memory-pressure-dig.yml = conformant:** fully read-only probes;
  opt-in controller-side trend feed matches its declared ssot.jobs.yml job.
- **memory-verify.yml = conformant:** read-only; freshness asserted on the
  render service's last-success epoch (correctly avoids --if-stale mtime
  false-drift); runs inside the canonical ansible-audit-board lane.

## Verification

- `python3 -c "yaml.safe_load(...)"` on all 5 playbooks: OK.
- `conformance-frontier.py record` x5: all `changed:true`, `remote:posted`
  (verdict_file:null is the known pre-written-verdict pitfall; frontier.json
  + cv| comms carry the state).
- ansible-playbook --check not run: dispatch-guard blocks ansible-playbook
  invocations in dispatch sessions; audit was read-based per contract
  ("shellcheck-ish read" tier).

spec_coverage:
  - item: "For EACH unit: read code, load mapped SSOT rubrics, verify where applicable, write verdict JSON + record via conformance-frontier.py"
    status: done
    note: "5/5 units audited; verdicts under docs/reports/conformance/verdicts/, all recorded (scanned/debt/drift)"
  - item: "drift/debt verdicts MUST file a kanban card via board-api POST /card"
    status: done
    note: "MEM-3524 (drift, memory-prepare) + OPS-3525 (debt, kk-mac-gdrive-backup) created, ansible+spec_verified stamped"
  - item: "reusable knowledge -> POST /lesson or MDDB chaba-lessons"
    status: done
    note: "no new reusable knowledge beyond the two filed cards; verdict JSONs carry the detail"
  - item: "post progress + final comms to card conformance-sweep-20261225"
    status: done
    note: "start + outcome comments posted to board-api on idc03:10000 (local 8787 refused — used the tailnet door)"

lessons:
  - "dispatch-guard pattern-matches the literal string 'ansible-playbook' anywhere in a command — including heredoc file CONTENT; write verdict/report files with the write tool, not cat heredocs."
  - "Local board-api 127.0.0.1:8787 is not always up in dispatch worktrees; the tailnet door https://idc03.taila0626a.ts.net:10000/{card,comment,card-set} works and is the same API."
  - "Cards filed via POST /card that cite live infra need `ansible:` (playbook path or 'na: <reason>') + spec_verified stamped via /card-set or they land unclaimable — do it in the same breath as filing."
  - "memory-prepare.yml is the ungated-mutation outlier in the memory playbook family: memory-verify and memory-pressure-dig are properly read-only; prepare is the only one that writes host state without a gate."
