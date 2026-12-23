# Dispatch outcome — mcp-devin-lane-coverage (attempt 2, executor=devin @ tony-dell)

## What I found

The named finding had already cleared: the latest scheduled mcp-fleet
rollup on idc03 (reports/mcp-fleet/meta.yml, generated 2026-12-18) shows
the devin lane at **100% coverage, missing []** — `colab-mcp` is
configured+live-probed on tony-omen and `mn-ha-dev` on both agent-lane
hosts. No `mcp-devin-lane-coverage` finding is emitted anymore.

The real defect was the recurrence mode: `lane_coverage`'s devin observer
unions enabled `~/.config/devin/mcp_config.json` keys across
agent_lane_hosts, so an unreachable host (tony-omen was offline during
this session) contributes nothing and every server scoped ONLY to it
false-reports `missing`. Live repro before the fix: coverage 77.3%,
missing = mcp.alphavantage, mcp.colab_upstream, mcp.google_home_lan,
mcp.icloud, mcp.llama — the same failure shape as the original finding.

## What changed (commit 3a6aba6fe7c on dispatch/25691219-130436-…)

- `scripts/mcp-inventory.py` — new `_row_verdict_devin`: resolves each
  devin surface key's expected agent_lane_hosts via
  `ssot.mcp.yml servers.<key>.scope` +
  `generate-mcp-config.py::scope_includes_host`; candidates whose
  expected hosts are all unreachable are skipped, and a row with no
  verifiable candidates reports `unobserved` (excluded from the coverage
  denominator, never missing). `agent-lanes` scope stays verifiable
  while any lane host answers; genuinely absent servers on reachable
  hosts still fire the finding. Lane entries gain `unobserved[]`;
  report table, finding detail and docstrings updated.
- `tests/test_mcp_inventory.py` — 4 new tests (24 pass).
- `docs/ssot/jobs/mcp-tools/2026-12-19-devin-lane-coverage-unobserved.yml`
  — decision/trail doc.
- Evidence: `evals/opencode-lane/out/mcp-devin-lane-coverage-2026-12-19.md`
  (gitignored per evals/*/out/, as the done-condition specifies).

## Verification

- `pytest tests/test_mcp_inventory.py` — 24 passed.
- Live `lane_coverage()` re-run on tony-dell with tony-omen offline:
  devin `coverage_pct: 100.0`, `missing: []`,
  `unobserved: [mcp.alphavantage, mcp.colab_upstream,
  mcp.google_home_lan, mcp.icloud, mcp.llama]`, findings `[]`.
- Pre-existing unrelated failure: `tests/test_ssot_inventory_parity.py`
  fails on clean HEAD too (ansible inventory vs ssot.audit.hosts
  tony-macbook drift) — not caused by this change.

## Notes for review

- No `finding_triage` entry added: the finding is gone from the latest
  meta and ssot.mcp.yml triages only live findings; the fix removes the
  false-positive mode so any future devin lane-coverage finding is real.
- The change takes effect on the next scheduled `mcp-fleet-report` run
  on idc03 after this merges (job host pulls repo via chaba-repo-sync).

lessons:
- lane-coverage union semantics silently drop unreachable agent_lane_hosts — scope-restricted servers on a sleeping workstation false-report missing; check per-host `present` before trusting `missing`.
- The 2026-12-08 finding likely fired for the same reason (omen offline at report time), not because the servers were undeclared — verify L1 per-host artifacts before assuming misdeclaration.
- `evals/*/out/` and `reports/*` are gitignored — evidence there satisfies the done-condition but the durable trail must also land in docs/ssot/jobs/ to survive merge.
