# Dispatch outcome — local-bin census + codify (fleet-wide OPS-1788)

Card: `local-bin-census-inventory-local-bin-fle-68ebd7` (AUD-1799)
Worktree: `dispatch-wt-20261205-133041-local-bin-census-codify-extend`
Date: 2026-12-05. No commits, no pushes, no deploys — converge happens on
the next scheduled *-base.yml apply.

## What changed

### Phase 1 — census
- `scripts/ops/local-bin-census.py` (new): per-host collector emitting
  `{host, at, entries:[{name,type,size,mtime,mode,sha256(<=64MiB),
  link_target,shebang}], unit_refs}` — unit_refs greps
  `~/.config/systemd/user` + `/etc/systemd/system` unit files for
  `/.local/bin/<name>` tokens.
- `scripts/ops/local-bin-census-report.py` (new): RepoContext indexes
  ansible/files, playbooks, repo basenames+sha256, generated units,
  ssot.jobs.yml execs, ssot.services; `classify()` -> managed_by in
  {ansible-files, playbook-ref, repo-sync, tool-installed, host-local};
  `referenced_by()` -> ssot.jobs/generated ExecStart/ssot.services hits.
- `ansible/playbooks/local-bin-census.yml` (new): modeled on
  process-catalog.yml — stages collector to /tmp per host, gathers raw
  JSON, delegate_to:localhost writes `reports/local-bin/` artifacts,
  board `/report` on `board_notify=true`.
- `docs/ssot/infrastructure/ssot.jobs.yml`: new weekly job
  `local-bin-census` (Sun 06:20 Asia/Bangkok, host idc02).
- `systemd/generated/idc02/local-bin-census.{service,timer}` rendered
  via render-jobs.py (manifest validated, 235 jobs OK).
- Census run: 435 entries across 6 reachable hosts; con01 unreachable.
  Artifacts: `reports/local-bin/{latest.json, <host>-2026-12-05.json,
  digest-2026-12-05.md, stats.jsonl, raw/}`.

### Phase 2 — codify (host-local + referenced by declared unit/job)
Canonical copies -> `ansible/files/<host>/local-bin/` + deploy task
(copy mode=0755) in each host's `*-base.yml`:

- idc02: `gdrive-backup.sh`, `wp-watch.py` (ssot.jobs) +
  `sidecar-collector` (declared sidecar-collector.service)
- idc03: `rika-hmi-watch.sh`, `wp-heartbeat.py`, `yomi-backup.sh`
  (ssot.jobs) + `sidecar-collector`
- tony-dell: `mcp-debug-h3-sync.sh` (ssot.jobs), `nbapi`, `nlm`,
  `nlm-add` (ssot.services) + `sidecar-collector`
- tony-omen: `notebooklm-rest-auth-refresh` (ssot.services) +
  `sidecar-collector`
- tony-macbook: `devin-desktop-watchdog.sh` deployed directly from
  `scripts/devin/` (repo-canonical — live copy had drifted stale behind
  the display_targets refactor) + `sidecar-collector`, `lid-blank-watch`
  (pre-existing loop).

Orphan host-local scripts (no referencing declared unit) were NOT
adopted — listed in `reports/local-bin/digest-2026-12-05.md` only
(e.g. `.bak`-style `archive-pack.py.*~` residue, `fleet-converge.sh`,
`gemini-tier`, `mddb-backup-offload.sh`).

### Phase 3 — drift guard (`scripts/audit-hosts.py`)
- `linux_services()` probe: added `~/.local/bin` enumeration
  (type/sha256<=64MiB/size/shebang, symlinks emit target only) plus a
  unit->script ref scan (`R|script|unit` over user+system unit dirs).
- `_parse_local_bin`, `_parse_local_bin_refs`, lazy
  `_local_bin_report_mod()`/`_local_bin_ctx()` (importlib, same pattern
  as _render_jobs_mod) so audit and census share one classifier.
- `_local_bin_drift()` appends "Unmanaged local-bin script referenced
  by declared unit" deltas in `diff_against_ssot`: referenced_by
  (ssot.jobs/generated/ssot.services) OR live unit ref intersected with
  the host's declared `expected_services`; finding fires only when
  managed_by == host-local.

## Verification
- `audit-hosts.py --host mn01` and `--host idc03`: zero local-bin
  findings post-codify (remaining deltas are pre-existing unrelated
  service/timer drift). Unit-tested `_local_bin_drift` flag +
  undeclared-unit-ignore paths.
- `ansible-playbook --check --diff` (controller tony-dell, rsync'd
  ansible tree at /tmp/chaba-lbc): all 5 edited `*-base.yml` +
  `local-bin-census.yml` clean — only expected mode tighten
  0775->0755 (0644->0755 for nlm-add) on adopted scripts and the stale
  macbook watchdog content update. idc02-base drift-audit reported
  pre-existing "3 junk file(s)" unrelated to this change.
- render-jobs.py manifest validation OK; playbook YAML syntax checked.

## How to verify
- `python3 scripts/audit-hosts.py --host <h>` — local-bin section +
  `local_bin_unit_refs` in `reports/audit-hosts/<host>-*.yml`.
- `reports/local-bin/digest-2026-12-05.md` — classification table,
  codify candidates, orphan list.
- Next converge: `ansible-playbook playbooks/<host>-base.yml
  --limit <host>` applies the new deploy tasks (mode-only diffs).
- Weekly: `local-bin-census.timer` on idc02 refreshes
  `reports/local-bin/` every Sunday 06:20 +07.

## Notes / follow-ups
- con01 was unreachable during census — rerun picks it up.
- live unit refs that are NOT in expected_services are ignored by the
  guard (undeclared units are process-catalog/audit territory).
- tony-macbook `devin-desktop-watchdog.sh` live copy was stale; the
  next base apply will update it to the repo version (verified diff is
  the display_targets/selftest refactor only).

lessons:
- `Path.endswith("*.service")` treats `*` literally — use fnmatch or suffix tuple for glob-style unit filtering.
- `#!/usr/bin/env python3` shebangs false-match `/usr/` tool-path regexes; exclude env-shebangs or anchor tool detection to the resolved binary.
- Files >64MiB with sha256 skipped get misclassified — run tool-installed checks even when hashing is capped.
- ssot.audit.hosts.yml-declared user units (e.g. sidecar-collector.service) have no ssot.jobs/services ExecStart trail — live unit-file grep intersected with expected_services is required to see them.
- ansible --check --diff from tony-dell works fine against an rsync'd ansible tree at /tmp when the dispatch host lacks a proper checkout.
