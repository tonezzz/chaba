# Dispatch outcome — conformance-sweep-20261213 (SSOT-CONFORMANCE SWEEP, analyze)

## What was done
Audited all 5 assigned ansible playbook units against the mapped rubrics
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`), wrote one verdict JSON per unit under
`docs/reports/conformance/verdicts/`, and recorded each via
`scripts/ops/conformance-frontier.py record` (remote `cv|` comms posted to
the `conformance-frontier` card).

## Verdicts
| unit | verdict | verdict file |
|---|---|---|
| ansible/playbooks/disk-remediate.yml | **drift** | ansible-playbooks-disk-remediate-yml.json |
| ansible/playbooks/earlyoom-avoid-devin-desktop.yml | conformant | ansible-playbooks-earlyoom-avoid-devin-desktop-yml.json |
| ansible/playbooks/earlyoom-deploy.yml | conformant | ansible-playbooks-earlyoom-deploy-yml.json |
| ansible/playbooks/embed-pool-converge.yml | conformant | ansible-playbooks-embed-pool-converge-yml.json |
| ansible/playbooks/emergency-brake.yml | conformant | ansible-playbooks-emergency-brake-yml.json |

## Key finding (drift)
`disk-remediate.yml` lost the OPS-2013 part-C handlers in the PR #342
rewrite (d65337b47ec, 2026-12-10): the Chrome Service-Worker
CacheStorage probe+sweep (`disk_chrome_sw_cap_gib`), the devin
sessions.db VACUUM double-gate, and the tony-dell devin prune parity —
all added by PR #328 (f904ae9a395) + 7cc8b6ce09c — are gone from the
current file. Consumers still reference them:
`scripts/ops/chrome-sw-cache-gc.py` header and two jobs docs
(2026-12-07-chrome-sw-cache-gc, 2026-12-06-disk-response-playbooks)
claim disk-remediate is the reactive SW-cache backstop — it no longer is.

## Cards filed (board-api)
- **MED-2351** `disk-remediate-yml-lost-ops-2013-part-c-ffe98f` (backlog,
  medium): restore or formally retire the lost handlers + reconcile
  consumer docs.
- **AUD-2352** `ssot-audit-hosts-yml-declare-earlyoom-se-09d0af` (backlog,
  low): `ssot.audit.hosts.yml` declares `earlyoom.service` only for
  idc03 although the fleet runs it with per-host EARLYOOM_ARGS
  exemptions (idc02 jev, tony-dell devin-desktop|devin, mn01 -m 5) —
  audit-invisible drift surface.

## Verification
- `yaml.safe_load` clean on all 5 playbooks + 3 rubric files.
- converge-check.py CONVERGES grep: neither disk-remediate nor
  emergency-brake is scheduled (correct — both are manual/apply-gated).
- `git log -S` archaeology confirmed add (#328) -> remove (#342) for the
  lost handlers.
- Inventory groups verified: `systemd_governed` (7 hosts),
  `embed_pool_shim` (idc03), `macos`/`disabled` exclusions respected.
- frontier `record` returned status drift/scanned for all 5, remote
  comms posted.

## Notes
- The four conformant playbooks are genuinely well-built: approval+card
gates, timestamped backups, consumer-grade verify lanes (argv asserts,
/health membership assert, regex proofs), and correct absence from
converge-check.
- earlyoom fleet-declaration gap (AUD-2352) is pre-existing SSOT debt,
not playbook drift — playbooks themselves conform.

lessons:
- PR rewrites of ansible playbooks can silently drop handlers added by
  earlier PRs — `git log -S <feature-var>` across the file's history is
  the fast check before trusting "still there" claims in jobs docs.
- conformance verdict slugs: `ansible/playbooks/x.yml` ->
  `ansible-playbooks-x-yml.json` (unit_slug lowercases, non-alnum -> `-`).
- `conformance-frontier.py record` auto-posts `cv|unit|verdict|ref` to the
  standing card; verdict files must exist BEFORE record or `--ref` won't
  resolve (verdict_file was null in output because files were already
  written — correct order: write JSON, then record).
