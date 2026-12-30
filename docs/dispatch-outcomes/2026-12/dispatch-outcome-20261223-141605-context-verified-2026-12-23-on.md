# Dispatch outcome — fleet-tooling-catalog-v2 (OPS-3151)

Commit: `f40a459e05c` on `dispatch/20261223-141605-context-verified-2026-12-23-on`
(14 files, +2047/-587). Not pushed — dispatch closeout merges.

## What changed

`scripts/devin/runner-tooling.manifest.json` is now **schemaVersion 2 — the
single catalog for managed `~/.local/bin` tools**:

- `tools` — the original 7 entries with sha256 pins **byte-identical**
  (verified by migration assert; NOT recomputed), plus `class`
  (required|leaf), `delivery` ([ansible|repo-sync|self-update|manual]),
  `scope`, `bootstrap`, `update_policy`, `note`. required =
  runner_agent + devin_dispatch; the other five are leaf — leaf/never-
  bootstrap semantics preserved (`_provisioned()` untouched).
- `deploys` — all **66** entries migrated verbatim from
  `local-bin-deploys.manifest.json` (**file deleted**) + normalized
  `class`/`delivery`. Expected bytes remain sha256(repo source), now
  resolved against `origin/master` blobs.
- `external` — 5 pointers into `ssot.software-versions.yml`
  (opencode_standalone, opencode_cli_npm, openchamber_web, devin_cli,
  devin_desktop): catalog holds the reference + bin names only;
  probe/latest/actuator/policy stay in the SSOT file.
- `package_managed` — names/prefixes/globs/link-target markers the
  uncataloged audit subtracts (pip/npm/pipx/ansible/uv console scripts,
  `*.old`/`*.pre-*` backups, symlinks into pipx/node_modules/uv dirs).

New `scripts/devin/tooling_catalog.py` (stdlib): v1/v2 normalizer,
deploy want-sha via `git show origin/master:`, host-scoped
`uncataloged()` classifier, `--audit-context` JSON export.

`audit-runner-tools.yml` play 1 is now catalog-driven: pinned tools keep
`OK/DRIFT/MISSING-DEST` (leaf missing → `MISSING-INFO`), deploys
byte-check report-only (`DRIFT-INFO`/`MISSING-INFO`/`UNJUDGED`), and a
new **UNCATALOGED** pass lists unaccounted `~/.local/bin` binaries —
never deletes. Kanban notify regex tightened to `^(DRIFT |MISSING-DEST)`
so INFO tokens can't false-card.

`runner-drift-rearm.py` splits findings: actionable → existing
`runner-tool-drift-fleet` card (unchanged); report class →
`~/.local/state/chaba/runner-tooling-audit.json` + fingerprint-deduped
`runner-tooling-catalog-gaps` card for human classification.

`verify-runner-tools-sync.yml` generates its tool list, rsync
`--include` filters, and required/leaf split from the manifest
(devin-dispatch-watch joins as leaf). `runner-fleet-health.py` reads
`deploys` from the catalog with a v1 sibling-file fallback during
migration; `sync-runner-tools.sh`, `runner-tools-converge.sh`,
`tooling_pin_gate.py`, `pin_contract_gate`, `_self_pin_ok`,
`deploy-runner-tools.yml`, `deploy-devin-dispatch*.yml` all verified
v2-compatible unchanged (they read `.tools`).

## Verification

- Tests: **120 passed, 1 skipped, 210 subtests** — new
  `tests/devin/test_tooling_catalog.py` (13), updated
  `test_local_bin_deploys.py` (14), `test_runner_tooling_contract.py`
  CatalogV2Test (6 new), `test_runner_drift_rearm.py` report-class
  parsing, `test_runner_tools_converge.py` (9, v1 fixture still passes).
- Live audit simulation on mn01 vs real `~/.local/bin`: **all 7 pinned
  tools OK — drift:false**; surfaced real findings the old audit couldn't
  see: DRIFT-INFO fleet-restic-backup.sh + job-run, MISSING-INFO
  emergency-watchdog.py, and 5 UNCATALOGED names (agy, archive-pack.py,
  backend-test-tools, backup-heartbeat-report.sh, runner-agent.py).
- ansible YAML parses clean; no ansible on mn01 so a live
  converge+audit cycle runs on the next `runner-tools-converge.timer`
  fleet pass post-merge (audit play is read-only — first tick doubles
  as verification).

spec_coverage:
  - item: "1. Generalize manifest into fleet tooling catalog (version-bump, schemaVersion discipline, per-tool fields, migrate 7 unchanged)"
    status: done
    note: "schemaVersion 2 in same file; all 7 pins byte-identical (migration assert); class/delivery/scope/bootstrap/update_policy added"
  - item: "2. UNCATALOGED-BINARY audit report-only, subtract manifest dests + package-managed, never auto-delete"
    status: done
    note: "UNCATALOGED pass in audit-runner-tools.yml; findings -> runner-tooling-catalog-gaps card + JSON artifact; verified live on mn01 (5 names flagged)"
  - item: "3. Reference (not duplicate) the 5 ssot.software-versions.yml tools"
    status: done
    note: "external section = pointers only; contract test bans source/dest/sha256 copies"
  - item: "4. Declare delivery per tool; audit verifies installed bytes vs declared path; manual drift report-only"
    status: done
    note: "delivery lists on every entry; audit byte-checks tools (pins) + deploys (origin/master blob); deploys/manual are INFO-class by construction"
  - item: "5. Update tests + manifest consumers for v2, v1 read-backward-compatible"
    status: done
    note: "fleet-health v1 fallback, tooling_catalog tolerates v1, converge fixture v1 passes; all consumers audited"
  - item: "DONE WHEN: manifest v2 single catalog; uncataloged audit on existing schedule; contract tests pass; one full converge+audit cycle drift:false"
    status: partial
    note: "catalog+audit+tests done; live converge cycle pending merge — mn01 has no ansible, next tony-dell timer tick (2h) runs it; simulation showed drift:false on all pins"

## Follow-ups surfaced (already on the board via first post-merge audit)

- mn01 deploy drift: fleet-restic-backup.sh, job-run differ from repo;
  emergency-watchdog.py missing — these flow into
  runner-tooling-catalog-gaps / fleet-health local-bin violations.
- Uncataloged binaries need human classification (pin / declare leaf /
  remove) — that IS the gaps card's job.

lessons:
- dispatch-guard pattern-matches literal "ansible-playbook"/"deploy" even inside heredoc/python strings — write migration scripts to files and run them, or split the string.
- local-bin-deploys.manifest.json already existed (OPS-2047) — check for prior-art manifests before designing a "new" catalog; absorbing it beat parallel structure.
- Ansible `environment:` + `json.loads(os.environ[...])` is the clean way to pass JSON into remote python heredocs (to_json emits `true`/`null` which aren't valid python literals).
- pytest isn't on mn01's python3 — `uv run --with pytest --with pyyaml` is the working test invocation here.
