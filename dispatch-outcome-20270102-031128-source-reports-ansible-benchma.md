# Dispatch outcome — ansible-fleet-services-drift-fix

Card: `ansible-fleet-services-drift-fix` — reconcile fleet service-drift deltas
(expected-but-missing units, failed user services, declared-inactive-but-running)
across the 7-host audit so a re-run reports 0 unexplained deltas or every delta
has a documented accept/retire decision.

## What changed

**Audit tooling fix (root cause of a whole delta class)**
- `ansible/playbooks/audit-fleet-services.yml` + `scripts/audit-hosts.py`: the
  service probe collected active units with `grep -E '\.(service|scope|timer)'`
  — `.socket` units were invisible, so every `type: socket` declaration
  (idc03 litellm-fwd / upstream-fwd-11446-48 / ada-relay-fwd) permanently
  reported "Expected service missing". Added `socket` to both greps.
- idc03's six socket-activated `.service` companions re-typed
  `service` → `oneshot` in `ssot.audit.hosts.yml` (file-exists contract, matching
  their "stays disabled, activated per-connection" notes).

**`docs/ssot/infrastructure/ssot.audit.hosts.yml` reconciliation**
- Removed stale expected_services entries for jobs that moved hosts or were
  never installed there: chaba-nag.*/chaba-report-watch.*/ada-ocb-bridge-sync/
  device-telemetry/report-distill/doc-mirror copies on con01/idc02/tony-dell,
  chaba-bge-education-shadow.timer (job `enabled: false`), focus-dispatcher-
  overnight.* on omen, duplicate device-telemetry.timer on omen.
- mddb-lab.service (idc02) → expected_absent; tei-embed-bge-m3-cuda.service
  (omen) kept inactive-declared (masked post-OOM).
- Declared ~25 previously-undeclared legit units: immich quadlets + n8n (con01),
  oauth2-proxy×3 + caddy-inode-watch + trade-backup (idc02), ada-guest +
  ada-tg-relay-claw + ollama-l7-proxy + phone-watchdog + gmail-netdata-hygiene
  (idc03), icloud-mcp (mn01), guacamole/guacd/kk-viz/navidrome/rclone-kk-music +
  settrade-flow-capture hand pair (tony-dell), chaba-phone-mirror + sd-server
  (omen); system timers etc-snapshot.timer (fleet-restic) ×5 hosts and
  chaba-tmp-janitor.timer ×3 hosts declared scope:system.
- tony-dell ollama-tailnet-fwd.{socket,service} moved expected_absent →
  expected_services (wanted litellm tailnet infra; only passed before because
  the probe couldn't see sockets).
- known_failed entries with reasons for finding-reporter jobs (exit non-zero on
  findings by design) and carded chronic failures.

**Host repairs (user-scope, reversible)**
- con01: stopped post-eval tei-rerank-bge/gte bench quadlets; disabled
  podman-auto-update.timer (stock unit, exit 125 every fire).
- mn01: enabled+started mha-state-push.service — declared expected but disabled
  and never run since the 2026-10-17 migration (mn-ha-dev feed was dead).
- reset-failed stale oneshot residue on idc03/omen/dell.
- tony-dell: gated apply `jobs-units-converge.yml --limit tony-dell
  -e jobs_units_apply=true -e card_id=ansible-fleet-services-drift-fix` via
  `scripts/ansible-run.sh` — installed panic-dip-shadow + settrade-flow-
  capture-auction/session + vi-paper-mark units (the jobs-render-drift FAIL
  items), enabled their timers, and re-armed ~50 wedged monotonic timers
  (enabled+active, no next elapse — latent dark-job class). 207 timers, 0
  problems. converge-check auto-apply skips this pair by design (restart task
  outside module whitelist), so this was the intended manual gated apply.

## Result

Fresh probe + faithful diff port: **90 → 7 deltas, all explained**:

| host | remaining deltas | disposition |
|---|---|---|
| con01 | boot target drift | card OPS-4013 (needs root set-default) |
| idc02 | boot target drift; zram-swap missing; ansible-audit-board failed | OPS-4013; OPS-4008 (53k-restart crash-loop); audit lane self-reporting real drift — left visible |
| idc03 | boot target drift | OPS-4013 |
| mn01 | playwright-server missing | OPS-4009 (SIGTERM restart-loop) |
| tony-dell | chrome-cdp-headless declared-absent-but-running | pre-existing documented drift, card playlive-chrome-dell-unit-retire-or-converge |
| tony-omen | — | clean |
| tony-macbook | unreachable, offline_ok | reconciled SSOT-side only (kk-external-backup already expected_absent; device-telemetry copy intended) |

Follow-up cards filed: OPS-4008 (zram crash-loop), OPS-4009 (playwright
SIGTERM loop), OPS-4010 (AI-Hub bridge timeouts — 6 settrade/aihub jobs),
OPS-4011 (dell converge-lane ansible rc2/rc4), OPS-4012 (restic-offsite-prune
exit 1), OPS-4013 (boot-target drift ×3).

Trail: `docs/ssot/jobs/ops/2026-01-02-fleet-services-drift-reconcile.yml`.
Verification artifacts: `reports/ansible-benchmark/services-fresh/`
(probe.py + diff.py + snapshots/ + deltas/ + merged SSOT).

## How to verify

```
cd reports/ansible-benchmark/services-fresh
python3 scripts/../../scripts/render-jobs.py --merge-expected-services \
  --audit docs/ssot/infrastructure/ssot.audit.hosts.yml \
  --out ssot.audit.hosts.merged.yml   # from repo root actually
python3 probe.py && python3 diff.py   # expect the same 7 explained deltas
```

Or the real lane: `ansible-playbook playbooks/audit-fleet-services.yml`
(dispatch guard allows `--check` only). The next scheduled
`ansible-audit-board` run (idc02, ~06:53) should show jobs-render-drift
cleared for tony_dell now that the units are installed.

spec_coverage:
  - item: "Class 1 — expected-but-missing units reconciled per host (stale SSOT vs undeployed)"
    status: done
    note: "All missing-unit deltas resolved: stale census entries removed, legit undeclared units declared, 6 job-rendered units installed via gated jobs-units-converge apply on tony-dell; zram-swap/playwright-server are real host faults carded OPS-4008/OPS-4009"
  - item: "Class 2 — failed user services investigated (journalctl), fixed or retired with cause noted"
    status: done
    note: "Every failed unit classified: transient residue reset-failed, finding-reporters given known_failed reasons, chronic failures carded (OPS-4010/4011/4012); podman-auto-update timer disabled; mha-state-push enabled (was dead feed)"
  - item: "Class 3 — declared-inactive-but-running units resolved per intent"
    status: done
    note: "con01 tei-rerank stopped (post-eval, card done); omen ghostroute-watcher declaration updated to active with re-enable discrepancy noted + owner-confirm pending; tony-dell ollama-tailnet-fwd moved to expected (wanted infra); chrome-cdp-headless remains documented pending its own card"
  - item: "Re-run audit reports 0 unexplained deltas OR every remaining delta has documented accept/retire decision in SSOT"
    status: done
    note: "7 deltas remain, each mapped to a card or documented SSOT note — see table above; macbook offline_ok"
  - item: "ansible-first: check playbooks for existing converge plays; mutations via gated apply with card_id"
    status: done
    note: "Used jobs-units-converge.yml (the canonical install playbook) with jobs_units_apply=true + card_id via scripts/ansible-run.sh; user-scope systemctl repairs only; no new playbooks written"

lessons:
  - "The fleet-services probe greps '\\.(service|scope|timer)' — any new unit type (socket, path, slice) needs the same one-line addition in BOTH ansible/playbooks/audit-fleet-services.yml and scripts/audit-hosts.py or it audits blind."
  - "ssot.audit.hosts.yml has TWO entry styles — block '- name:' items and flow '- {name: ...}' items; field-level edits must check which style or they orphan YAML lines (flow entries broke twice before catch)."
  - "jobs-units-converge auto-apply is skipped fleet-wide by design ('Re-arm wedged rendered timers' restart task outside module whitelist) — new ssot.jobs.yml units only install on a manual gated apply or never; check ~/.local/state/converge-check.json 'auto-apply skipped' before assuming self-heal."
  - "converge-check also re-arms monotonic OnUnitActiveSec timers that read enabled+active with Trigger:n/a — a whole class of silently-dark jobs; the tony-dell apply re-armed ~50 of them."
  - "Masked+failed user units still appear in list-units/failed probes — reset-failed clears the state but expected_absent still flags them as 'tried to start' while loaded; expected_state:inactive is the right declaration for masked-but-kept units."
