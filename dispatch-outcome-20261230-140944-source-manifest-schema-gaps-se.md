# Dispatch outcome — runner-tooling-manifest-schema-gaps (OPS-3186)

Date: 2026-12-30 · Host: mn01 · Branch: dispatch/20261230-140944-source-manifest-schema-gaps-se
Commit: 4556bf9dc20 (not pushed — dispatch rails)

## What changed

Closed both manifest/audit schema gaps from
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
`manifest_schema_gaps` that regenerate UNCATALOGED noise every audit run.

1. **New `catalog_only` manifest section** — the report's recommended
   option (b): presence cataloged per declared hosts, bytes never
   checked. Six entries (the 5 rendered/inline names from the spec plus
   `git-cred-github-pat.sh`, same report bucket deferred by the OPS-3185
   apply commit):
   - `ocb-converge.sh` — template render via converge-ocb-services.yml,
     hosts = the playbook's `all:!macos:!disabled:!phones` target set
   - `fleet-converge.sh`, `mcp-health-ssh.sh` — frozen leftovers of the
     RETIRED converge-fleet-services.yml (2a6aff8dfff; template never
     committed) on idc02/tony-dell
   - `chaba-session-capture` — session-capture.yml `content:` inline,
     session_capture group (idc03/tony-dell/tony-omen)
   - `jevos-swap-reclaim.sh` — archived idc03-swap-placement.yml inline,
     live unit on idc03
   - `git-cred-github-pat.sh` — host-local credential helper, tony-omen
2. **Content-based package detection** in both audit halves:
   `tooling_catalog.classify_bin_head()` (pure: elf / shebang-marker /
   pip-stub) + `uncataloged(is_pkg_content=)`; the
   audit-runner-tools.yml heredoc mirrors it inline (`is_pkg_content`
   reads first 8KB of regular files only). link_markers and
   package_managed.patterns extensions had already landed via the
   OPS-3185 apply (commit dd58f146892) — verified present, no re-work
   needed there.
3. Tests extended, not weakened: `test_tooling_catalog.py` (+8 cases:
   catalog_only host-scoping, observed-names coverage, ClassifyBinHead
   suite) and `test_runner_tooling_contract.py` (catalog_only schema +
   dest-disjointness vs tools/deploys).

## Verification

- `python3 -m unittest tests.devin.test_tooling_catalog
  tests.board.test_runner_tooling_contract` — 45 tests OK; plus
  test_local_bin_deploys + test_runner_tools_converge +
  test_converge_check — 68 tests OK. (pytest absent on mn01; unittest
  discovery runs the same suite.)
- Fresh `tooling_catalog.py --repo . --audit-context`: schemaVersion 2,
  12 tools / 103 deploys / 5 external / **6 catalog_only**, valid JSON.
- **Synthetic spot re-run**: extracted playbook python block run
  verbatim per host against a fake `~/.local/bin` (8 hosts × {6
  catalog_only names + pip stub + ELF + shebang-tool-dir + unknown
  control}). Every catalog_only name absent from UNCATALOGED exactly on
  declared hosts (ocb-converge on all 7 linux hosts, correctly absent
  on kk-mac); fake pip-stub/ELF/tool-dir files never flagged;
  `totally-unknown-thing` still UNCATALOGED everywhere.
- **Live re-runs** (read-only, real `~/.local/bin`):
  - mn01: 1 UNCATALOGED = `archive-pack.py` (known `promote_then_declare`
    bucket — other card's scope, correct signal).
  - idc03: 6 UNCATALOGED — all known buckets; `chaba-session-capture` +
    `jevos-swap-reclaim.sh` GONE.
  - tony-dell: 24 UNCATALOGED — all known promote/decision buckets;
    `ocb-converge.sh` + `fleet-converge.sh` + `chaba-session-capture`
    GONE.
- **package_managed coverage without new names**: re-checked mn01's real
  package_managed.names members by content — uv/uvx/websocat/rclone/
  eget/agy classify `elf`, vncdo `shebang-marker`, f2py/numpy-config/
  check-node/check-model `pip-stub`. The names entries stay as
  belt-and-suspenders; future installs of these shapes need no entry.

Trail: `docs/ssot/jobs/infrastructure/2026-12-30-runner-tooling-manifest-schema-gaps.yml`.

spec_coverage:
  - item: "1) catalog-only/external entry class silencing UNCATALOGED for rendered/inline installs (ocb-converge.sh, fleet-converge.sh, chaba-session-capture, mcp-health-ssh.sh, jevos-swap-reclaim.sh)"
    status: done
    note: "new manifest catalog_only section, 6 entries (5 spec names + git-cred-github-pat.sh from same report bucket); verified absent from UNCATALOGED on every declared host via verbatim block re-runs (synthetic x8 + live idc03/tony-dell/mn01)"
  - item: "2) audit detects pip entry-point stubs + shebang-into-tool-dir/ELF binaries in audit-runner-tools.yml python block AND tooling_catalog.py; link_markers + package_managed.patterns extensions"
    status: done
    note: "classify_bin_head + is_pkg_content in both places; link_markers (.local/share/{esphome,esp32-tools,uv/python,batch-transcribe}, .local/node, opt/node-*, .hermes) and patterns (*.bak-*, *.old-*) verified already applied by OPS-3185 commit dd58f146892"
  - item: "3) keep test_runner_tooling_contract.py + test_tooling_catalog.py green; bump manifest sha256 pins same-commit for any pinned tool touched"
    status: done
    note: "45 contract/catalog tests + 68 adjacent tests green; no pinned tool sources touched (manifest JSON, controller-side tooling_catalog.py, playbook, tests only) so no pin bumps required — test_pin_hashes_match_sources confirms"
  - item: "done-when: fresh audit-context + spot re-run shows the 5 rendered names no longer UNCATALOGED and pip-stub/tool-dir detection covers the package_managed set without new names entries"
    status: done
    note: "audit-context emits catalog_only[6]; live mn01/idc03/tony-dell re-runs show zero catalog_only names UNCATALOGED; content detection verified against real package_managed files on mn01 (ELF/shebang-marker/pip-stub shapes)"

lessons:
  - "The audit heredoc cannot import tooling_catalog.py on remote hosts — content-detection logic must be mirrored inline; keep classify_bin_head and is_pkg_content in sync manually (both carry a comment pointing at each other)."
  - "converge-fleet-services.yml was RETIRED (2a6aff8dfff) and its fleet-converge.sh.j2/mcp-health-ssh.sh.j2 templates never committed — installed copies are frozen leftovers; catalog_only entries document this so removal stays an ops decision, not audit noise."
  - "catalog_only host lists should mirror the managing playbook's target group when the render is fleet-wide (ocb-converge = all:!macos:!disabled:!phones), not just observed hosts — otherwise the next converge re-flags the name elsewhere."
  - "pip/distlib console stubs vary the exit call (sys.exit(main()) vs sys.exit(console_main())) — detect the loader shape (import re + import sys + re.sub( + sys.exit() not the function name."
  - "pytest is not installed on mn01 — python3 -m unittest discovery runs the same test files; don't burn time installing pytest for verification."
