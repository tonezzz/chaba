# Dispatch outcome — conformance-sweep-20261206 (analyze batch)

## What was done
Audited 5 ansible playbooks against ssot.ansible-change-procedure.yml,
ssot.host-roles.yml, ssot.host-software.yml. Wrote verdict JSONs to
`docs/reports/conformance/verdicts/ansible-playbooks-*-yml.json`, recorded
each via `scripts/ops/conformance-frontier.py record` (remote comms posted),
and committed on the dispatch branch (cfb7cce).

## Verdicts
- `archive-offload.yml` — **conformant**. Apply doubly gated
  (offload_apply + mandatory offload_card), --limit asserted in-play,
  rclone check must be clean before any rm, canonical artifact root,
  ansible-run.sh usage. Nits: not in curated playbook_registry;
  `--check`+apply fails spuriously at check_clean; run_once comment names
  only first host.
- `audit-fleet-services.yml` — **conformant**. Read-only; merges
  render-jobs expected_services (declare-verify symmetry, AUD-1673);
  delta strings identical to audit-hosts.py; fp-deduped board notify.
- `audit-log-shipper.yml` — **debt**. Embedded probe echoes live+expected
  env VALUES into findings -> report artifact; currently only non-secret
  MDDB URLs and reports are gitignored, but a future secret env var on a
  shipper job would leak verbatim (violates no-secret-values gate).
- `audit-mcp-verify.yml` — **drift**. Play 1 targets `all:!disabled`
  including the macos group (kk-mac member device, ssh_enabled:false,
  often offline) -> 'unreachable' counted in alert fingerprint -> false
  drift card under board_notify=true; every sibling audit excludes macos.
  Also hardcodes the 3 canonical HA MCP URLs (incl. private_ tokens)
  instead of sourcing ssot.home-assistant.mcp.yml.
- `audit-runner-tools.yml` — **conformant**. Pins vs
  runner-tooling.manifest.json per known_ground_truth; sync_mode opt-in
  documented preview-first; dispatch_repos.py exclusion deliberate.

## Findings carded
`conformance-audit-ansible-mcp-verify-log-shipper-20261206` -> **AUD-2031**
(backlog) covering the mcp-verify macos drift, hardcoded MCP URLs, and the
log-shipper env-echo debt.

## Verify
- `python3 scripts/ops/conformance-frontier.py scan|next` shows the 5
  units scanned/drift/debt; `sync` replays the `cv|` comms.
- Verdict files: `docs/reports/conformance/verdicts/ansible-playbooks-{archive-offload,audit-fleet-services,audit-log-shipper,audit-mcp-verify,audit-runner-tools}-yml.json`
- Card AUD-2031 on the board.

lessons:
- ansible-playbook is NOT installed on mn01 dispatch hosts — YAML parse via python yaml.safe_load is the available cheap check; --syntax-check stays controller-side (tony-dell).
- The `all:!disabled` vs `all:!macos:!disabled` distinction is the recurring fleet-audit conformance trap: member devices (kk-mac) must stay out of scheduled audit targets or unreachable -> false drift cards.
- Verdict JSON files must not have a trailing comma after the closing brace — write tool appends exactly what you give it; validate with json.load before `record`.
- conformance-frontier.py record posts a `cv|unit|verdict|ref` comm to the standing conformance-frontier card automatically — remote:"posted" in output confirms cross-host convergence.
