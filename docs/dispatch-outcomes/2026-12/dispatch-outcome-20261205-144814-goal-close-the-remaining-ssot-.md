# Dispatch outcome — jobs-render-drift-gate-wiring (OPS-1813)

## Verdict: real gap existed → gate built and wired (option a)

### Gap verification (what was already covered vs not)

| Drift class | Covered by | Status before this card |
|---|---|---|
| manifest validity (`render-jobs.py --check`) | ci-standard.sh `gate.jobs-render` | manual pre-push only — nothing scheduled |
| committed `systemd/generated/<host>/` vs render | ci-standard.sh check 3b | manual only |
| committed `docs/ssot/generated/jobs.<host>.yml` catalog | **nothing** | ungated |
| installed unit presence/active-state vs `expected_services` | audit-fleet-services.yml (AUD-1673 merged jobs-derived entries) | covered daily |
| installed unit **content** (ExecStart/OnCalendar/Description bytes) | **nothing** — fleet-services never reads unit bytes | ungated |
| orphan rendered unit files (job removed/disabled/moved) | **nothing** (fleet-services only sees *running* unexpected units) | ungated |
| `~/.ssh/config` vs inventory | playbooks/ssh-mesh-verify.yml | already gated — untouched per spec |

`ssot.quality.yml` `audit.jobs-drift` was literally declared `runner: "TODO — standardization-audit"`.

### What changed (commit 175998f2e7c on dispatch branch, not pushed)

- **`scripts/ops/jobs-render-drift.py`** (new, read-only): repo side diffs committed `systemd/generated/` + `docs/ssot/generated/jobs.*.yml` against fresh renders (file-set + bytes); host side probes each `config.repo` host over BatchMode ssh (`python3 -` remote script) and byte-compares every marker-matched rendered unit + `chaba-jobs.*` against `render_host()` output. FAIL = content drift / orphan unit / artifact drift; WARN = declared-but-not-installed (already gated by fleet-services) and unreachable hosts (portables/retired). `--repo-only` and `--hosts` flags for scoped runs.
- **`scripts/ops/ansible-audit-board.sh`**: phase-1 wiring between parity (phase-0) and the 8 playbooks; nonzero rc fails the unit without skipping audits — same contract as phase-0.
- **`docs/ssot/infrastructure/ssot.quality.yml`**: `audit.jobs-drift` runner TODO → live lane.
- **`docs/ssot/infrastructure/ssot.jobs.yml`**: ansible-audit-board note documents phase-0/1.
- **`docs/ssot/jobs/infrastructure/2026-12-05-jobs-render-drift-gate.yml`**: evidence doc with the full coverage map.
- **Artifact repair**: first run caught real drift on master — commit d5ded958c34 added 13 idc03 jobs without re-rendering. Re-ran `render-jobs.py` + `render-jobs-catalog.py`: +32 `systemd/generated/idc03/` units, new `docs/ssot/generated/jobs.macbook.yml`, 6 catalogs refreshed.

### Live drift found (needs host mutation — carded, out of scope)

`jobs-render-live-unit-drift-remediation` (MED-1816, backlog): 15 FAILs — orphan `chaba-jobs.{service,timer}` on idc03 (dispatcher fully migrated), orphan `devin-cli-summaries-prune`/`flood-alert` units on tony_omen, ExecStart drift on `devin-summaries-sync.service` (omen), undeclared `ConditionPathExists` on `devin-taskdir-prune.service` (omen/mn01/macbook), stale Description hyphen on `opencode-models-verify.service` (omen+dell). Until remediated the daily lane fails at phase-1 — that is the gate working.

### How to verify

- `python3 scripts/ops/jobs-render-drift.py --repo-only` → `1 ok, 0 warn, 0 fail`, rc=0
- `python3 scripts/ops/jobs-render-drift.py` → full fleet probe (verified from con01; idc02→all-hosts ssh confirmed working for the real controller)
- `bash -n scripts/ops/ansible-audit-board.sh`; `python3 scripts/render-jobs.py --check` → OK 281 jobs

### Notes

- No host mutations, no pushes, no card-YAML edits (board-api only).
- con01 cannot ssh to itself (`ssh con01` denied) — expected; the audit runs on idc02 where the alias resolves (verified `ssh idc02 'ssh con01 …'` works).

lessons:
- ssot.jobs.yml edits that add/remove jobs MUST be followed by `render-jobs.py` + `render-jobs-catalog.py` and a commit of systemd/generated + docs/ssot/generated — batch-3 (d5ded958c34) skipped it and the new gate caught 33 artifact drifts immediately.
- Dispatcher migration is complete: zero `dispatch: dispatcher` jobs remain, so chaba-jobs.{service,timer} files still installed on hosts are pure orphans — the file-presence check (not just active-state) is what catches them.
- `ssh <alias>` from a job host to itself can fail (con01→con01 publickey denied) while working fine from the audit controller (idc02) — probe scripts should treat self-ssh failure as WARN-unreachable, which this gate does.
- Installed units can carry hand-drift the manifest never declared (ConditionPathExists on devin-taskdir-prune on 3 hosts but not the other 2) — byte-compare against render_host() is the only check that sees it.
