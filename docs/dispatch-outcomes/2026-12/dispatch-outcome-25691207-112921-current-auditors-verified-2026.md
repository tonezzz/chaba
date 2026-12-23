# Dispatch outcome — nesttools-mcp-health-verdict (OPS-1928)

## What changed

Made `mcp-fleet` (scripts/mcp-inventory.py → reports/mcp-fleet → wiki
Reports:Fleet-MCP-Inventory, job `mcp-fleet-report` on idc03, daily) the
ONE scheduled MCP-health verdict surface, and documented which tool
answers which MCP-health question.

### Question → tool ownership (declared in `ssot.mcp.yml`
`fleet_observation.verdict_ownership`, mirrored in `ssot.mcp-tools.yml`
`policy.mcp_fleet_verdict` and AGENTS.md "MCP health verdicts")

- declared-vs-configured drift → mcp-fleet (L1/L2)
- host/config-surface reachability → mcp-fleet
- live-call success (MCP initialize + tools/list) → mcp-fleet, which now
  CALLS `verify-all-mcp-servers.py --json` per reachable host (local
  fast-path or SSH into `~/CascadeProjects/chaba` on the host) instead
  of re-implementing the probe
- interactive on-demand service health → `mcp-health` MCP server
  (unchanged; explicitly not the scheduled verdict)
- unit/job health → `timer-alert-*` cards via timer-sentinel
  (unchanged; different signal)

Precedence: mcp-fleet wins for fleet MCP health; the other surfaces
answer different questions, so no two scheduled jobs can publish
contradictory "MCP is down" signals.

### Dedup

- `scripts/ops/ansible-audit-board.sh`: `audit-mcp-verify` removed from
  PLAYBOOKS (9 → 8 playbooks); header documents why.
- `ansible/playbooks/audit-mcp-verify.yml`: kept for manual/ad-hoc
  fleet probes + its canonical HA endpoint play; header marks it
  manual-only since 2026-12-07.
- `.github/workflows/mcp-verify.yml`, `ansible/playbooks/nesttools-audit.yml`,
  `ansible/README.md`: comments updated to name mcp-fleet the verdict.
- Live probe covers the devin `mcp_config.json` surface only;
  windsurf/codeium/opencode entries stay config-observed
  (`unprobed_expected` count in artifacts).

### Code

- `scripts/mcp-inventory.py`: `live_probe()`/`probe_failures()`/
  `live_probe_findings()`; probe runs when host reachable, skipped for
  unreachable or `--no-probe`; L0 artifact + meta carry `live_probe`
  {ran, skipped, error, ok, ok_count, total, servers,
  failing_expected, unprobed_expected}; `live-probe-fail` /
  `live-probe-error` warn findings flip L1 status and L2 rollup to
  delta; new "Live-call probe" section in MCP-FLEET-REPORT.{md,wiki};
  `MCP_INVENTORY_PROBE_TIMEOUT` env (default 240s/host).
- `tests/test_mcp_inventory.py`: probe contract tests (20 pass).
- `docs/ssot/infrastructure/ssot.jobs.yml`: `mcp-fleet-report` gains
  `timeout: 45m` (live probes need headroom over the ~300s default);
  `ansible-audit-board` note records the playbook removal.
- `systemd/generated/idc03/mcp-fleet-report.{service,timer}`:
  regenerated (TimeoutStartSec 300 → 2700).
- `docs/ssot/infrastructure/ssot.reports.yml`: mcp-fleet node purpose
  names it the scheduled verdict.
- `docs/ssot/jobs/mcp-tools/2026-12-07-mcp-health-verdict.yml`: job
  trail (coverage diff, decision, verification, followups).

## Result

DONE-WHEN satisfied: one SSOT paragraph-block
(`fleet_observation.verdict_ownership`) says which tool answers which
MCP-health question; overlapping live probes are deduplicated
(audit-mcp-verify retired from the scheduled lane, mcp-inventory calls
the same verify-all probe rather than duplicating it); precedence is
documented.

## How to verify

- `python3 -m pytest tests/test_mcp_inventory.py` → 20 passed.
- `python3 scripts/mcp-inventory.py --host tony_dell` → live probe
  17/17 OK, artifact `live_probe.ran=true`.
- `python3 scripts/mcp-inventory.py --host idc02` → remote SSH probe
  path verified, 7/7 OK.
- `python3 scripts/mcp-inventory.py --consolidate` → "Live-call probe"
  section renders per-host probe state.
- `yaml.safe_load` clean on all edited SSOT/playbook/workflow/job docs.
- Card comms posted to nesttools-mcp-health-verdict.

## Followups (not done — need host access / merge)

- After merge: `scripts/render-jobs.py --host idc03 --install` so the
  re-rendered mcp-fleet-report unit (TimeoutStartSec=2700) takes effect
  before the next daily run; until then live probes could exceed the
  old 300s cap on a bad day.
- `ansible-mcp-verify-alert` card is now dormant — close with a pointer
  comms when convenient.

lessons:
- Devin CLI compaction commits the whole worktree mid-session — after a
  context resume, check `git status`/`git show --stat HEAD` before
  assuming edits are uncommitted; here all WIP landed inside the
  auto-generated "Compaction summary" commit.
- Plain-scalar YAML list items cannot contain `: ` (colon+space) —
  `eyeballed: per-host` broke yaml.safe_load; use ` — ` or quote.
- The scheduled probe timeout lives in ssot.jobs.yml `timeout:` →
  render-jobs.py → systemd TimeoutStartSec; adding a slow per-host pass
  to a daily job requires bumping it there AND reinstalling the unit on
  the job host (idc03) post-merge.
- verify-all-mcp-servers.py --json tolerates being driven over SSH:
  `cd ~/CascadeProjects/chaba && timeout N python3
  scripts/verify-all-mcp-servers.py --json` from the producer works on
  every exec-checkout host — reuse it rather than re-implementing MCP
  probes.
