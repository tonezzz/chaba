# Dispatch outcome — fleet-tooling-catalog-v2 (OPS-3151), attempt 2

Attempt 1 (`dispatch/20261223-141605-...`) did the full implementation
(commit `f40a459e05c` + outcome doc `25dbce389d4`) but merge-sweep could
not land it: `runner-tooling.manifest.json` conflicted with master (master
had gained `card_schema` + newer `runner_agent`/`dispatch_repos` pins
after the branch was cut), and the sweep's "already in origin/master"
verified-claim was a false positive — master still carried schemaVersion 1.
The card bounced to backlog on the zero-commit gate.

This attempt merged `origin/dispatch/20261223-141605-...` into
`dispatch/20261223-152826-...` and resolved the conflict:

- Kept **master's current pins** for `runner_agent` (5369010c…),
  `dispatch_repos` (338c529a…), `devin_dispatch_watch` — all re-verified
  byte-identical against the worktree sources. The branch's older pins
  would have failed the contract test.
- Added `card_schema` as a v2 `tools` entry: `class: leaf`,
  `delivery: [repo-sync, ansible]`, `bootstrap: false` — matching
  `_provisioned()` reality (no case → never bootstrapped by
  sync-runner-tools.sh; deploy-runner-tools.yml still converges it).
- Updated `tests/devin/test_tooling_catalog.py` (7→8 tools) and
  `tests/board/test_runner_tooling_contract.py` leaf set (+card_schema).

Merge commit: `b1c6ff7811c`.

## Deliverable state (inherited from attempt 1, re-verified)

- `runner-tooling.manifest.json` = **schemaVersion 2**, the single
  `~/.local/bin` catalog: 8 pinned tools (pins unchanged), 66 deploys
  absorbed from the deleted `local-bin-deploys.manifest.json`, 5
  `external` pointers into `ssot.software-versions.yml`,
  `package_managed` filters.
- `scripts/devin/tooling_catalog.py` — stdlib v1/v2 reader +
  `--audit-context` export consumed by `audit-runner-tools.yml`.
- `audit-runner-tools.yml` — catalog-driven audit: `OK/DRIFT/
  MISSING-DEST` (actionable) + `DRIFT-INFO/MISSING-INFO/UNJUDGED/
  UNCATALOGED` (report-only, never deletes). Runs on the existing
  schedule unchanged: `runner-tools-converge.timer` (2h, feeds
  `runner-drift-rearm.py`) and `ansible-audit-board` daily job.
- `runner-drift-rearm.py` — splits actionable vs report findings; report
  class → `~/.local/state/chaba/runner-tooling-audit.json` +
  fingerprint-deduped `runner-tooling-catalog-gaps` card.
- `verify-runner-tools-sync.yml` — tool list/rsync filters/required-leaf
  split now generated from the manifest.
- `runner-fleet-health.py` — reads `deploys` from the catalog with v1
  sibling-file fallback during migration.

## Verification this attempt

- `pytest tests/devin/test_tooling_catalog.py
  tests/board/test_runner_tooling_contract.py
  tests/devin/test_local_bin_deploys.py tests/test_runner_drift_rearm.py
  tests/devin/test_runner_tools_converge.py` → **61 passed, 211
  subtests**; `tests/ops/test_converge_check.py` → 54 passed.
- `tooling_catalog.py --audit-context` emits valid JSON: v2, 8 tools,
  66 deploys, 5 external.
- All three touched playbooks parse as YAML.
- `audit-runner-tools.yml --check --limit con01 -c local` runs clean
  (play structure OK; audit shell is check-skipped as designed).
- Ran the audit's exact embedded python against this host's real
  `~/.local/bin` + live catalog: correctly reports `DRIFT runner-agent`
  (con01's installed copy b6a79756… vs pin 5369010c… — genuine drift the
  converge timer heals), `MISSING-INFO card_schema.py` (leaf absence =
  normal), 2 host-scoped deploys checked, and **9 UNCATALOGED** names
  (fleet-restic-backup.sh, sidecar-collector, restic, ollama, pytest,
  py.test, mcp-debug, ocb-converge.sh, backup-heartbeat-report.sh) —
  the report-only classifier working end-to-end.
- The prior attempt's live mn01 simulation showed all pins OK /
  drift:false; the first post-merge `runner-tools-converge.timer` fleet
  pass on tony-dell is the remaining live converge+audit cycle (same
  caveat as before — ansible actuator runs on the controller schedule,
  not from this worktree).

spec_coverage:
  - item: "1. Generalize manifest into fleet tooling catalog (schemaVersion bump, per-tool fields, migrate pins unchanged)"
    status: done
    note: "schemaVersion 2; 8 tools incl. card_schema added on master post-branch; all pins byte-identical to current sources"
  - item: "2. UNCATALOGED-BINARY audit report-only on existing schedule, never auto-delete"
    status: done
    note: "UNCATALOGED pass in audit-runner-tools.yml; verified live on con01 (9 names flagged); findings -> gaps card + JSON artifact via runner-drift-rearm.py on the 2h converge + daily audit-board schedule"
  - item: "3. Reference (not duplicate) the 5 ssot.software-versions.yml tools"
    status: done
    note: "external section = pointers + bin names only; contract test bans source/dest/sha256 copies"
  - item: "4. Declare delivery per tool; audit verifies installed bytes vs declared path; manual drift report-only"
    status: done
    note: "delivery on every entry; tools byte-check vs pins, deploys vs origin/master blob as DRIFT-INFO/MISSING-INFO; manual-delivery drift is INFO by construction"
  - item: "5. Update tests + manifest consumers for v2, v1 backward-compatible read"
    status: done
    note: "tooling_catalog tolerates v1; fleet-health v1 fallback; converge fixture v1 passes; contract tests updated for 8 tools"
  - item: "DONE WHEN: manifest v2 single catalog; uncataloged audit on existing schedule; contract tests pass; one full converge+audit cycle drift:false"
    status: partial
    note: "catalog + audit + tests done and merge-ready; the live converge+audit cycle runs on the next runner-tools-converge.timer fleet pass post-merge (tony-dell, 2h cadence) — audit playbook verified structurally + logic simulated live on con01"

## Notes for reviewer

- `runner-agent` on con01 is currently DRIFT vs the pin — expected; the
  existing converge path heals it. Not introduced by this change.
- The UNCATALOGED findings on con01 (restic, ollama, pytest, etc.) are
  exactly what the gaps card is for — human classification
  (pin / declare leaf / remove), never auto-delete.

lessons:
- merge-sweep's "already in origin/master" verified-claim can be a false
  positive when the branch content conflicted — always `git merge-base
  --is-ancestor <commit> origin/master` before trusting it; the real
  deliverable here was the merge resolution, not new code.
- When a dispatch branch conflicts on a pinned manifest, resolve by
  keeping MASTER's current sha256 pins (re-hash the sources) and porting
  the schema fields — never take the branch's stale pin values.
- New tools added to the pin set on master after a catalog branch was
  cut must be backfilled into the v2 `tools` map with correct
  class/delivery or the contract tests fail on count/set assertions.
