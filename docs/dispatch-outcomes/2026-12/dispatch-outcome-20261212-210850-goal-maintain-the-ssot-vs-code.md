# Dispatch outcome — conformance-frontier comm-sink maintenance (2026-12-12)

## What was done
Ran one conformance-sweep slice against `scripts/ops/conformance-frontier.py`:

1. `scan` built `reports/conformance/frontier.json` in this worktree (1969 units,
   1936 pending after syncing card comms + 38 merged verdict files).
2. `next 8` picked the first pending units; audited 5 ansible playbooks against
   `ssot.ansible-change-procedure.yml` (+ host-roles/host-software cross-checks).
3. Wrote full verdict JSONs to `docs/reports/conformance/verdicts/` and recorded
   each via `record --verdict-file --actor devin` — all five returned
   `remote: "posted"`, i.e. `cv|<unit>|<verdict>|<ref>` comms landed on the
   `conformance-frontier` card in the required format.
4. The one `debt` verdict (audit-aide-converge.yml: apply gate lacks the
   card_id/card_ref assert and a pre-mutation backup required by the SSOT var
   contract / workflow step 6) was filed as kanban card **AUD-2234**
   (`conformance-audit-aide-apply-hardening`) via board-api POST /card, per the
   engine contract that drift/debt verdicts must file cards.
5. Committed the 5 verdict files on branch
   `dispatch/20261212-210850-goal-maintain-the-ssot-vs-code` (commit 8edbe754baf).
   No push, per dispatch rules.

## Verdicts
- `ansible/playbooks/audit-aide-converge.yml` — **debt** → AUD-2234
- `ansible/playbooks/backup-heartbeat-converge.yml` — conformant
- `ansible/playbooks/deploy-runner-agent.yml` — conformant
- `ansible/playbooks/deploy-runner-tools.yml` — conformant
- `ansible/playbooks/devin-cli-update.yml` — conformant

## Prior failure addressed
Previous attempts died on profile admission (`wrong_stage job=S3 lane=S2`,
`quota_exceeded`), not on the work itself — the card's lane envelope was
unadmissible under the opencode executor. Routing was already fixed to
`executor=devin` before this run (card comm 2026-12-12 19:55), and this run
completed the slice normally.

## How to verify
- Card comms: `curl -s https://idc03.taila0626a.ts.net:10000/cards | python3 -c ...`
  — five new `cv|ansible/playbooks/...` lines from `devin`.
- Files: `docs/reports/conformance/verdicts/ansible-playbooks-{audit-aide-converge,backup-heartbeat-converge,deploy-runner-agent,deploy-runner-tools,devin-cli-update}-yml.json`
- Frontier state is per-checkout (`reports/conformance/frontier.json`,
  gitignored); the nightly `sweep` on the exec host re-syncs from comms + merged
  verdict files.
- `git show --stat HEAD` on the dispatch branch lists the 5 new verdict JSONs.

lessons:
- `record --verdict-file <path>` does NOT write the file — the agent must write
  the full verdict JSON first; `--ref` is what lands in the cv| comm.
- `record` accepts `--no-sync` to skip the remote pull; harmless for batch
  slices but each record still posts its own comm (remote:"posted" confirms).
- Debt/drift verdicts are contractually required to file a board card — do it
  in the same session (board-api POST /card), then update the verdict JSON's
  followups ref with the real card id.
