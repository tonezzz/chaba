# Dispatch outcome — nesttools-scorecard-delta-findings

Card: `nesttools-scorecard-delta-findings` (KNB-1924)
Branch: `dispatch/20261206-173738-context-parity-scorecard-py-ru` (2 commits, not pushed)

## What changed

- **`scripts/nesttools/parity-delta.py`** (new, ~570 lines) — scorecard delta
  consumer. Loads current + previous `reports/nesttools-parity/<date>.json`,
  computes week-over-week findings, posts ONE deduped board-api `/inbox`
  note only when the finding set changes. Findings: lane `coverage_pct`
  drop >=5pp, parity `pass->fail` (plus `no_surface/declared->fail` as
  `parity_new_fail`), lane going dark (`probe_failed` or zero matched with
  declared rows), NEW `policy_bypass`/`policy_drift` verdicts, and
  `all_lanes_dark` (critical; guarded against `--lanes` subset reports and
  requires >=2 declared lanes). Dedupe = sha256 over canonical finding
  identities in `~/var/chaba/nesttools-parity-delta.json` — same pattern as
  `podman-census-audit`/`socket-census-audit`. Critical findings
  auto-file a backlog card via `/card` with deterministic ids
  (`nesttools-parity-bypass-<fx>-<lane>`, `nesttools-parity-all-lanes-dark`);
  existing cards get a comms comment, done cards reopen. Producer boundary
  kept: reads artifacts only, never writes triage state.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — third ExecStart added to
  `nesttools-parity-scorecard` (`parity-delta.py` after run+publish); note
  documents the consumer, dedupe contract, and the BEN-1923 verdict
  contract (bypass must be a distinct verdict, not plain `fail`, to page
  as critical).
- **`systemd/generated/idc03/nesttools-parity-scorecard.{service,timer}`**
  — rendered units (were missing entirely since the job was declared in
  4c55bbb3b3b; service now has all 3 ExecStart lines).
- **`docs/ssot/jobs/mcp-tools/2026-12-06-nesttools-parity-scorecard.yml`** —
  `delta_consumer_2026_12_06` section documents contract/dedupe/severity.
- **`tests/ops/test_parity_delta.py`** (new) — 16 unit tests pinning
  finding kinds, thresholds, dark/all-dark guards, and signature dedupe.

## Incidental repair (separate commit 89ceea1276f)

`render-jobs.py` output had never been committed for three declared jobs:
litellm-{ledger,restart,budget-watch} moved idc03->idc02 in the manifest
(stale idc03 units, missing idc02 units) and podman-census-audit +
autostart-cron-audit had no units at all. Synced the generated tree —
`tests/ops/test_render_jobs.py::GeneratedTree` was red on master, now green.

## Verification (DONE WHEN)

Seeded two-report fixture against a stub board-api (BOARD_API env
override, request log):

- regression run -> exactly **1** `POST /inbox` (3 warning findings)
- identical rerun -> **0** requests (signature dedup)
- critical run (policy_bypass + all lanes dark) -> 1 `/inbox` + 2 `/card`
  creates; identical rerun -> 0 requests
- no-change run -> silent; missing previous report -> baseline no-op;
  missing current -> exit 1
- `pytest tests/ops/test_parity_delta.py` — 16 passed;
  `render-jobs.py --check` — OK 369 jobs; `test_render_jobs.py` — green

## Notes for reviewer / next steps

- First real delta run happens after the second weekly scorecard
  (2026-12-13+); state file starts empty so the first comparison posts
  only if findings exist.
- BEN-1923 (`nesttools-policy-conformance-fixtures`) should emit a
  distinct bypass verdict for ungated mutations — documented in the job
  note + script docstring; plain `fail` pages as warning `parity_regress`.
- `--dry-run`, `--no-card`, `--reports-dir`, `--state`, `--drop-pp`,
  `--json` flags available for manual runs.

lessons:
- render-jobs.py writes but never deletes — manifest host moves leave
  stale generated units behind; the GeneratedTree test catches it but
  only when someone runs it (not in the dispatch smoke set).
- Job-declaring dispatches keep forgetting to render units (hit twice:
  nesttools-parity-scorecard, litellm-*); worth a CI gate or checklist item.
- board-api /inbox has no server-side dedupe — client-side signature
  state (~/var/chaba/*.json) is the established pattern; BOARD_API env
  override + a localhost stub makes inbox producers testable without
  touching the real board.
