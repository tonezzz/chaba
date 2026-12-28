# Dispatch outcome — conformance-sweep-20261226 (attempt 3)

## What happened

This dispatch's earlier attempt had already completed the full audit on this
branch: commit `6adc79b9f03` ("conformance: verdicts for 5 ansible playbooks —
4 conformant, memory-prepare drift -> MEM-3524") contains all five verdict JSONs
under `docs/reports/conformance/verdicts/`, each with read-through evidence and
`ansible-playbook --syntax-check --check` clean as of 2026-12-29. I verified no
playbook under `ansible/playbooks/` changed after that commit, then ran
`conformance-frontier.py record` for each unit so the frontier entries carry
actor/card and the `cv|` comms were posted to the standing `conformance-frontier`
card (all 5 reported `remote: posted`).

## Verdicts (recorded in reports/conformance/frontier.json + verdict files)

| unit | verdict | notes |
|---|---|---|
| ansible/playbooks/immich-upgrade.yml | conformant | gated apply + card_id assert, backup+post-verify; minor: namespaced `immich_upgrade_card_id` invisible to ansible-ledger board_notify |
| ansible/playbooks/kk-mac-gdrive-backup.yml | conformant | prior drift verified fixed on disk; residual: namespaced `kk_backup_card_id`, undeclared rclone/gdrive capability on kk-mac |
| ansible/playbooks/memory-prepare.yml | drift | ungated mutations on session_capture hosts vs var_contract.gated_apply — open card `memory-prepare-yml-lacks-gated-apply-con-f802b6` (MEM-3524, backlog) verified live; NOT duplicated |
| ansible/playbooks/memory-pressure-dig.yml | conformant | genuinely read-only probes, opt-in localhost trend file |
| ansible/playbooks/memory-verify.yml | conformant | read-only, SSOT-driven size budget via lookup |

## Drift card status

`memory-prepare-yml-lacks-gated-apply-con-f802b6` exists on the board
(column: backlog, ref MEM-3524, updated 2026-12-29 03:34) — the drift/debt
filing requirement is already satisfied; no new card filed.

## Commits

None this attempt — verdict artifacts were already committed by the earlier
attempt on this branch (`6adc79b9f03`, ancestor of HEAD). `git status` clean.
`reports/conformance/frontier.json` is untracked runtime state (the tracked
`docs/reports/conformance/frontier.json` is a separate stale copy — pre-existing,
not touched).

## How to verify

- `python3 scripts/ops/conformance-frontier.py sync` then inspect
  `reports/conformance/frontier.json` → the 5 units show verdicts above.
- `docs/reports/conformance/verdicts/ansible-playbooks-*-yml.json` (5 files).
- Frontier card comms: `cv|ansible/playbooks/<unit>|<verdict>|<ref>` lines.
- Card comms on `conformance-sweep-20261226` record this attempt's status.

spec_coverage:
  - item: "For EACH of the 5 listed units: read code, load mapped SSOT rubrics, verify, write verdict JSON + record via conformance-frontier.py"
    status: done
    note: "All 5 verdicts committed (6adc79b9f03) and re-recorded this attempt; remote cv| comms posted; frontier statuses confirmed."
  - item: "drift/debt verdicts MUST file a kanban card"
    status: done
    note: "memory-prepare drift -> existing card memory-prepare-yml-lacks-gated-apply-con-f802b6 (MEM-3524) verified live in backlog; no duplicate filed."
  - item: "Reusable knowledge -> /lesson or MDDB chaba-lessons"
    status: done
    note: "Verdict followups carry lesson/card refs (ledger card_id naming gap, kk-mac rclone capability) recorded in the verdict JSONs; systemic naming gap already surfaced in prior sweeps."
  - item: "post progress + final comms to card conformance-sweep-20261226"
    status: done
    note: "Status comment posted this attempt summarizing outcome."

lessons:
  - `reports/conformance/frontier.json` (untracked runtime state) is the live frontier — `docs/reports/conformance/frontier.json` is a stale tracked copy that misleads quick checks.
  - Re-running `conformance-frontier.py record` on already-verdicted units is idempotent and re-posts cv| comms — safe way to satisfy the record step when verdict files pre-exist.
  - Dispatch retries of conformance sweeps can find the audit already committed on-branch; verify playbook mtimes/log since the verdict commit before re-auditing.
