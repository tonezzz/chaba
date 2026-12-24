# dispatch outcome — nesttools-audit-findings-consumer (AUD-2009)

## What changed

- **`scripts/nesttools/audit-delta.py`** (new, ~810 lines) — consumer for
  `reports/ansible-benchmark/nesttools-audit/<ts>/` runs, built on the
  parity-delta.py pattern. Diffs the two newest run dirs and posts ONE
  deduped board-api `/inbox` note (label `nesttools-audit-delta`) only
  when the finding signature changes; state file
  `~/var/chaba/nesttools-audit-delta.json` (env `AUDIT_DELTA_STATE`).
  Finding kinds: `host_dark`/`hosts_dark`(critical)/`host_recovered`/
  `host_joined`/`host_missing`, `backend_lost`/`backend_back`/
  `backend_fleet_down`(critical), `agent_surface_lost`/`agent_surface_up`/
  `agent_servers_changed`, `util_stale`/`util_lost`/`util_back`.
  `snapshot:no` (--limit) hosts map to `unprobed` and never page;
  kk-mac/tony-macbook/mn01 dark state is info-level (portable/member —
  sleep is normal). Critical findings auto-file deterministic-id cards
  via `/card` (create/comment/reopen, same as parity-delta).
  **Baseline mode**: a single eligible run posts ONE current-state note
  so the first scheduled run proves the pipe — this is what "first
  delta note" meant for a consumer with no transition history yet.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — `nesttools-efficiency-audit`
  exec is now a list: `ansible-playbook playbooks/nesttools-audit.yml`
  then `python3 %h/CascadeProjects/chaba/scripts/nesttools/audit-delta.py`
  (oneshot chain; tony_dell where artifacts live). Job note documents
  the consumer. Job stays declare-only — needs `render-jobs.py --host
  tony_dell --install` after review (unchanged from before).
- **`ansible/playbooks/templates/nesttools-audit-summary.j2`** — bug fix:
  `{%- for/- endfor %}` whitespace stripping produced INVALID YAML
  (`error: ""  idc02:` run-together). Removed the dashes; verified the
  next run's summary.yml parses.
- **`tests/ops/test_audit_delta.py`** — 28 tests pinning transitions,
  aggregates, baseline mode, signature dedupe.
- **`systemd/generated/tony_dell/nesttools-efficiency-audit.{service,timer}`**
  — rendered units (2x ExecStart verified in the .service).
- **`docs/ssot/jobs/mcp-tools/2026-12-07-nesttools-audit-findings-consumer.yml`**
  — trail/runbook per dispatch convention.

## Verification (all live, not stubbed)

- Two real `nesttools-audit.yml` runs from this worktree (8 probed,
  kk-mac unreachable by design, 0 errors).
- Delta T2-vs-T1 on identical fleet state → **0 findings, no post**.
- Baseline → **exactly 1 `/inbox` POST (http 200)**; focus-inbox file
  `2026-12-07-110304-nesttools-audit-delta.yml` confirmed on idc03's
  served checkout — 4 real findings: kk-mac `host_dark`(info),
  mn01 `ada_call_logs` stale 1391.7h, tony-macbook `ada_call_logs`
  stale 282.6h, tony-omen `ada_control_calls` stale 398.7h.
- Immediate rerun → **dup suppressed**, no second note.
- `pytest tests/ops/test_audit_delta.py` → 28 passed; render-jobs
  `--check` clean; `summary.yml` yaml.safe_load OK post-fix.

## How to verify

- `python3 scripts/nesttools/audit-delta.py --dry-run` on tony-dell's
  exec checkout after the job is installed; or inspect
  `reports/ansible-benchmark/nesttools-audit/*/delta.json`.
- Board side: focus-inbox label `nesttools-audit-delta`; state file
  `~/var/chaba/nesttools-audit-delta.json`.

## Notes / follow-ups

- Card spec said "third exec line" — the job had ONE exec line and no
  publish step, so the delta is the second ExecStart (chain:
  playbook → delta). Flagged in card comms.
- The two 2026-12-06 artifact runs lived on tony-macbook (session
  checkout) — not on tony-dell; this worktree's two probe runs are the
  first artifacts under the job's own path pattern on dell. The
  exec-checkout reports dir starts empty, so the first SCHEDULED run
  will post its own baseline note (per-checkout artifact history) —
  expected, not a dup.
- Utilization staleness findings are real signal worth a look:
  mn01 ada voice unused ~58d, tony-macbook ~12d, tony-omen
  ada-control ~16d — likely idle hosts, not breakage.

lessons:
- nesttools-audit-summary.j2 emitted invalid YAML (Jinja `{%-` dash +
  Ansible trim_blocks collapse) — always yaml.safe_load rendered
  templates in tests; the bug was invisible until a real consumer
  parsed it.
- parity-delta's "no previous report -> silent baseline" does not fit
  a done-condition requiring a first verified note; audit-delta adds a
  one-time baseline note of current-state findings instead.
- --limit/partial ansible runs must map to 'unprobed', never 'missing' —
  otherwise every partial run false-pages host_dark fleet-wide.
- EXPECTED_DARK host set (kk-mac + portable group) is load-bearing:
  without it every weekly run pages on sleeping laptops.
