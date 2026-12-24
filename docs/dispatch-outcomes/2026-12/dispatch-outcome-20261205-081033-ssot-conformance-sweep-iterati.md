# dispatch outcome — conformance-sweep phase 1 (SSOT-vs-code iterative audit engine)

Card: `conformance-sweep-ssot-vs-code-iterative-1af31c` (AUD-1766).
Branch: `dispatch/20261205-081033-ssot-conformance-sweep-iterati`, commit `ceb6294d7b6`.

## What was built

- **`scripts/ops/conformance-frontier.py`** — frontier manager with
  `scan` / `next N` / `record` / `sweep --n 5` / `sync`. Inventories
  **1743 chaba units** across `scripts/`, `ansible/playbooks`,
  `ansible/roles`, `docs/ssot/infrastructure`, `systemd/`,
  `mcp-servers/`, `tests/` — file-level units, dir units for
  roles/mcp-servers, service+timer pairs for systemd, vendored/
  generated/data excluded. Rule-based SSOT rubric mapping
  (`RUBRIC_RULES`) emits candidate `ssot.*.yml` refs + focus per unit.
  Verdict schema documented in the script header
  (purpose/ssot_refs/strengths/drift_or_risk/verdict/followups/
  children/evidence).
- **Cross-host state**: `reports/conformance/frontier.json` is
  gitignored per-checkout; `record` also posts a compact
  `cv|unit|verdict|ref` comm to the standing card
  **`conformance-frontier`** (created, OPS-1774) and the full verdict
  JSON lands in committed `docs/reports/conformance/verdicts/`.
  `sync` (auto-run by scan/next/sweep) replays comms + merged verdict
  files — newest `at` wins; children self-expand as pending units.
- **Nightly job** `conformance-sweep` declared in
  `docs/ssot/infrastructure/ssot.jobs.yml` (tony_dell, 21:30 daily) —
  runs `sweep --n 5`, upserts ONE dated dispatch card
  `conformance-sweep-YYYYMMDD` (executor=devin, lane=free_lane,
  queue=true) embedding units + the verbatim analyze contract.
  Rendered: `systemd/generated/tony_dell/conformance-sweep.{service,timer}`
  (render also emitted previously-undeclared mem-trend-tony-dell and
  opencode-models-verify units — committed).
- **Tests**: `tests/ops/test_conformance_frontier.py` (10 tests, all
  pass via unittest; no pytest on this host) and registered in
  `dispatch_repos.REPO_TESTS` chaba merge-gate command; bumped the
  runner-tooling manifest sha256 for dispatch_repos.py (pre-commit pin).
- **Runbook**: `docs/ssot/jobs/ops/2026-12-05-conformance-sweep.yml`.

## Live loop proof (done-when)

- `scan` seeded 1743 units; `next 5` emits JSON slices.
- **3 units verdicted with evidence** (all `debt`):
  `ansible/playbooks/ada-ocb-{audit,plan,preflight}.yml` — verdict JSONs
  in `docs/reports/conformance/verdicts/`, cv| comms on
  conformance-frontier, frontier entries `debt`.
- **Drift carded**: `conformance-ocb-playbook-registry-gap` (OPS-1776) —
  playbook_registry gap + dead `ocb_ssot_raw` fact + duplicated inline
  checks vs tasks/ada-ocb-assert.yml.
- **First sweep card dispatched**: `conformance-sweep-20261205`
  (AUD-1777) created+queued with the next 5 pending units
  (ada-ocb-upgrade/verify, agent-runner, aihub-bridge,
  audit-cloudflare-tokens).

## How to verify

```bash
python3 scripts/ops/conformance-frontier.py scan --prune   # ~1743 units
python3 scripts/ops/conformance-frontier.py next 5
python3 -m unittest tests.ops.test_conformance_frontier    # 10 tests
python3 scripts/render-jobs.py --check                     # 231 jobs OK
curl -s https://idc03.taila0626a.ts.net:10000/card/conformance-frontier   # cv| comms
curl -s https://idc03.taila0626a.ts.net:10000/card/conformance-sweep-20261205
```

Remaining manual step (needs merge→repo-sync first, render-jobs
--install is local-only): on tony_dell run
`render-jobs.py --host tony_dell --ids conformance-sweep --install`.

lessons:
- board-api /card writes can saturate the flock for minutes ("board write lock saturated — retry"); a retry loop with 15s sleeps got through on attempt ~4.
- docs/ssot/jobs/*.yml runbooks must be valid YAML — plain-scalar list items ending in ':' or starting with backticks break the pre-commit SSOT validator; match the job:/title:/summary: folded-scalar convention.
- Editing scripts/board/dispatch_repos.py trips the runner-tooling pin — bump its sha256 in scripts/devin/runner-tooling.manifest.json in the SAME commit.
- conformance-frontier record syncs verdict files BEFORE applying --verdict, so hand-written "at" timestamps in the future silently skip the local save (remote comm still posts); use real `date` output, not guesses.
- pytest is absent on mn01 dispatch hosts — unittest works for tests/ops; the merge gate runs pytest on the claiming host instead.
