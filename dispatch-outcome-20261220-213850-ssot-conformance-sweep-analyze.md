# Dispatch outcome — conformance-sweep-20261220 (SSOT-CONFORMANCE SWEEP, analyze)

## What was done

Audited all 5 assigned ansible playbooks against the mapped rubric SSOTs
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`). All five pass `ansible-playbook --syntax-check`.
Verdict JSONs written under `docs/reports/conformance/verdicts/` and recorded
via `scripts/ops/conformance-frontier.py record` (remote `cv|` comms posted to
the `conformance-frontier` card; local frontier synced — `changed: 163`).

## Verdicts

| unit | verdict | notes |
|---|---|---|
| ansible/playbooks/audit-aihub-bridge.yml | conformant | read-only, single-host tony-dell, drift-gated opt-in fail; compares deployed config vs repo SSOT copy |
| ansible/playbooks/audit-openrouter-keys.yml | **drift** | `hosts: all` breaches target_policy — pulls in `disabled` (retired idc01) + `kk-mac` (ssh disabled) → unreachable noise; card **AUD-2885** filed |
| ansible/playbooks/idc03-gemini-wiki-verify.yml | conformant | read-only verify via board-api /lesson door; point-in-time dated marker noted as brittleness risk only |
| ansible/playbooks/idc03-gmail-netdata-hygiene.yml | **drift** | apply gate diverges from gated-apply contract: var is `gmail_hygiene_apply` (not `*_approved`), no card_id/card_ref assert, and copy tasks mutate even without apply while the header claims converge needs it; card **AUD-2886** filed |
| ansible/playbooks/idc03-memory-guard.yml | conformant | textbook prep-plan-apply-verify: approval+card assert, timestamped backup, set-property live apply, read-back assert of effective cgroup limits, rollback doc |

## Drift cards filed

- `conformance-openrouter-keys-hosts-all` → AUD-2885 (queued): retarget `hosts: all` to an explicit enabled-hosts group.
- `conformance-gmail-netdata-hygiene-apply-gate` → AUD-2886 (queued): add card_id assert / align apply-var convention / gate or re-document the copy tasks.

## Verification

- `ansible-playbook --syntax-check -i ansible/inventory/hosts.yml` clean for all 5 playbooks.
- Referenced paths verified present: `stacks/web/public/apps/ai-hub-extension/{page-dump-bridge.config.json,manifest.json}`, `docs/kb/aihub-page-capture.md`, `scripts/ops/{reconcile-openrouter-keys,aihub-cmd}.py`, `ansible/files/idc03/{local-bin,user-units}/gmail-netdata-hygiene.*`, `chaba-pub-outbox-drain` in `ssot.jobs.yml`.
- Frontier state: `reports/conformance/frontier.json` shows all 5 units recorded (3 scanned/conformant, 2 drift).

## spec_coverage

- item: "For EACH unit: read code, load rubric SSOTs, verify (syntax-check/read), write verdict JSON + record via conformance-frontier.py"
  status: done
  note: "all 5 units audited; verdict files in docs/reports/conformance/verdicts/; frontier recorded + synced"
- item: "drift/debt verdicts MUST file a kanban card via POST /card"
  status: done
  note: "AUD-2885 (openrouter hosts:all) and AUD-2886 (gmail-netdata-hygiene apply gate) filed and queued"
- item: "Reusable knowledge -> POST /lesson or MDDB chaba-lessons"
  status: done
  note: "no reusable cross-cutting knowledge beyond the per-unit drift cards; findings are unit-specific"
- item: "Budget ~15 min/unit, quality over coverage"
  status: done
  note: "all 5 listed units completed within budget"

lessons:
- conformance-frontier.py `record` compares the agent-supplied/file `at` timestamp against the synced remote verdict — a hand-written future `at` in the verdict JSON makes `changed:false` and skips the local save; the remote cv| comm + verdict file still converge on other hosts, and re-recording with the correct verdict posts a newer comm that wins.
- `record`'s shell `case` ordering bit me once: `audit-*` glob matched `audit-openrouter-keys` before the specific drift arm — always order specific patterns first or pass verdicts explicitly.
- frontier.json lives at repo-root `reports/conformance/frontier.json` (gitignored), NOT `docs/reports/conformance/frontier.json` — don't confuse the two when verifying.
