# Dispatch outcome — conformance-sweep-20261216 (SSOT conformance sweep, analyze contract)

## What was done

Audited all 5 assigned ansible playbook units against the mapped rubric SSOTs
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`) plus the declaring SSOTs each playbook touches
(`ssot.jobs.yml`, `ssot.audit.hosts.yml`, `ssot.mysystem.home.yml`,
`ssot.technical-decisions.yml`, `ssot.secrets.yml`,
`local-bin-deploys.manifest.json`, `systemd/generated/`).

Verification per unit: `yaml.safe_load` on all 5 playbooks (all OK),
existence checks on every referenced script/template/vars file (all OK —
`vars/thermal.yml` and `templates/thermal.env.j2` resolve playbook-relative),
and content diff of playbook-embedded units vs `systemd/generated/` output.
No ansible-playbook on this host; all 5 are read-only or apply-gated so no
live run was needed.

## Verdicts (all recorded via conformance-frontier.py record --actor devin)

| unit | verdict | notes |
|---|---|---|
| ansible/playbooks/home-catalog.yml | conformant | read-only collector; governed /report door; family-wide `--limit` unreachable-stub caveat noted as risk |
| ansible/playbooks/host-config-census.yml | conformant | become:true collector with clean unprivileged rescue; same `--limit` caveat |
| ansible/playbooks/host-load-guard.yml | conformant | run-cpu-job.sh declared in local-bin-deploys.manifest; thermal.env in ssot.secrets; decision record in ssot.technical-decisions |
| ansible/playbooks/host-login-screen.yml | **drift** | dual-writer: playbook hand-copies screen-blank-seat.{service,timer} to the same ~/.config/systemd/user paths that ssot.jobs.yml job `screen-blank-seat` renders via systemd/generated/tony_dell/ — playbook versions lack job-emit telemetry, TimeoutStartSec, and use OnBootSec=2min vs rendered 1min. Also: screen-timeout-daemon.service missing from mn01 expected_services in ssot.audit.hosts.yml; stale ':1' seat note in ssot.jobs.yml |
| ansible/playbooks/host-postboot.yml | conformant | single-host assert + serial:1, gated recovery, artifact in canonical reports/ansible-benchmark tree |

Verdict JSONs: `docs/reports/conformance/verdicts/ansible-playbooks-<unit>-yml.json`
(5 new files, untracked — merge-sweep picks them up).

## Drift card filed

`host-login-screen-yml-dual-writes-screen-a4f17e` (SYS-2649, backlog) —
remove/reconcile the playbook's hand-rolled screen-blank-seat unit deploys
so render-jobs stays single writer; add mn01 screen-timeout-daemon.service
to ssot.audit.hosts.yml; fix stale ':1' note. Spec includes verify steps.

## How to verify

- `python3 scripts/ops/conformance-frontier.py sync` then inspect
  `reports/conformance/frontier.json` — all 5 units show scanned/drift.
- Card comms on `conformance-frontier` carry `cv|<unit>|<verdict>|<ref>` lines.
- `git diff`/`git status` shows the 5 verdict JSONs + this outcome doc.

lessons:
- The census/catalog playbook family (home-catalog, host-config-census, disk-headroom, local-bin-census, fs-catalog, process-catalog) all consolidate over full-inventory `groups['all']`, so a documented `--limit` run stamps every non-surveyed host `{unreachable:true}` into reports/ — house convention, but the artifact semantics are misleading; a family-wide guard would fix it once.
- screen-blank-seat on tony-dell has TWO writers: ansible/playbooks/host-login-screen.yml (hand-rolled copy tasks) and ssot.jobs.yml job `screen-blank-seat` via systemd/generated/ + render-jobs — the playbook predates the 2026-12-03 codification and was never reconciled (SYS-2649).
- When auditing playbooks that install user units, always grep `systemd/generated/<host>/` for same-named units — render-jobs output is the declaring writer and hand-copied units in playbooks are the usual drift source.
- `rg -r` is replace mode, not recursive — it silently rewrites matches in output; use plain `rg -n` for content searches (burned once this session).
