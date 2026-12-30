# Dispatch outcome — runner-tooling-catalog-apply-declare-leaf (OPS-3185)

Date: 2026-12-30 · Host: idc02 · Branch: dispatch/20261230-082047-source-of-truth-docs-reports-2
Commit: `dd58f146892` — `feat(tooling-catalog): apply declare_leaf + package_managed classification (OPS-3185)`

## What changed

One file: `scripts/devin/runner-tooling.manifest.json` (+568/−11).

**deploys 66 → 103 entries.** Every `declare_leaf` name in
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
now has a manifest entry with source/hosts/delivery:

- 32 new `class: leaf`, `required: false` entries covering the declare_leaf
  backlog — incl. the reaudit-pending trio `crd-apply-wallpaper.sh` +
  `crd-host-overlay.py` (ansible:crd-host-wallpaper.yml, hosts
  tony-dell/mn01/tony-omen/tony-macbook) and `ollama-l7-proxy.py`
  (ansible:idc03-base.yml, idc03).
- 5 host extensions on existing entries: `fleet_restic_backup` +con01,
  `omen_audit_cast` +tony-dell (delivery becomes ansible+manual),
  playlive chrome trio (`chrome-cdp-open.sh`, `chrome-cdp-profile.sh`,
  `playlive-chrome-launch.sh`) +tony-dell.
- Delivery paths verified against the owning playbooks before writing:
  ansible-managed where a playbook owns the dest
  (backup-heartbeat-converge, phone-watchdog-deploy, tony-dell-base,
  restic-gdrive-mirror, phone-screen-launcher, deploy-playlive-browser,
  crd-host-wallpaper, idc03-base, deploy-mcp-scripts); `manual` with
  repo-canonical or documented cross-host copy provenance otherwise
  (e.g. omen copies of tony-dell local-bin sources, con01 sidecar-collector
  standby copy, archived-installer cases gpu-llama-worker.py /
  open-jev-reclaim.sh).
- Host coverage diffed programmatically: all 38 unique declare_leaf names,
  all report-listed hosts — zero gaps.

**package_managed** extended exactly per the report buckets:

- `names` +54: 31 pip entry-point stubs + 23 tool-installed binaries
  (report `pip_stubs`/`tool_installed` name lists, verbatim).
- `patterns` +2: `*.bak-*`, `*.old-*` (report explicitly notes `*.bak`/`*.old`
  miss dated suffixes like `devin-dispatch.bak-20261107`).
- `link_markers` +7: `.local/share/esphome`, `.local/share/esp32-tools`,
  `.local/share/batch-transcribe`, `.local/share/uv/python`,
  `.local/node`, `opt/node-`, `.hermes`.
- `prefixes` unchanged — the report requested none.
- `external_tool` `mcp-debug` deliberately NOT added to names — the report
  recommends an `external/` catalog-only note instead (different card).

**catalog_only names NOT added** (per spec — rendered/inline installs can
never satisfy `want=sha256`; schema-gap card owns them): ocb-converge.sh,
fleet-converge.sh, chaba-session-capture, mcp-health-ssh.sh,
jevos-swap-reclaim.sh (+ git-cred-github-pat.sh found in the same bucket).

`updated` bumped to 2026-12-30. No `tools` pins touched.

## Verification

- `python3 -m pytest tests/board/test_runner_tooling_contract.py
  tests/devin/test_tooling_catalog.py tests/devin/test_local_bin_deploys.py
  -x -q` → **50 passed, 327 subtests passed**. (Card's verify path said
  `tests/devin/test_runner_tooling_contract.py`; the file actually lives at
  `tests/board/` — ran the real path.)
- `tooling_catalog.py --audit-context` regenerates clean: 12 tools /
  103 deploys / 5 external; `want_sha256` computed for all 103 deploys
  (no UNJUDGED entries).
- Live spot check: ansible-playbook `--check` skips the read-only shell
audit task, so I ran the playbook's embedded audit python verbatim on
remote hosts via ansible shell (`runuser -u tony`, same AUDIT_CATALOG):
  - **tony-dell**: 12 pinned tools all OK; DEPLOYS-CHECKED 41; the four
    predicted DRIFT-INFO fired exactly as expected (cms-h3-publish.sh,
    barrier-pin-vt.sh, restic-gdrive-mirror.sh, cast-desktop-run.sh);
    zero UNCATALOGED for any declare_leaf/package_managed name.
  - **idc03**: all pinned OK; DEPLOYS-CHECKED 18; zero DRIFT-INFO
    (phone-watchdog.sh, mddb-backup-offload.sh, ollama-l7-proxy.py all
    match repo bytes); zero UNCATALOGED for scoped names.
- Every name still flagged UNCATALOGED on both hosts maps to an
  out-of-scope classification bucket: promote_then_declare,
  remove_candidates, needs_decision, catalog_only, external_tool,
  or transient ops scripts (disk-offload-wd750g.sh, fleet-reboot.sh,
  dell-reboot-after-fleet.sh, os-update-run.sh — all with explicit
  reaudit-delta verdicts).

## Expected follow-on signal

Next fleet audit will show intentional DRIFT-INFO on installed copies
that diverge from repo source — that IS the signal working; repair stays
with each entry's declared delivery path (noted in the commit message):
phone-watchdog.sh, cms-h3-publish.sh, chaba-ask, barrier-pin-vt.sh,
gpu-llama-worker.py, restic-gdrive-mirror.sh, cast-desktop-run.sh,
mcp-debug-h3-sync.sh (tony-omen), fleet-restic-backup.sh (con01).

## spec_coverage

- item: "add deploys entries for every declare_leaf name with the source/hosts/delivery listed per entry"
  status: done
  note: "38/38 declare_leaf names covered (32 new + 5 host extensions); reaudit-delta trio crd-apply-wallpaper.sh/crd-host-overlay.py/ollama-l7-proxy.py included; host coverage diffed vs report = zero gaps"
- item: "extend package_managed.names/prefixes/patterns/link_markers for the package_managed set (prefer link_markers/patterns over names where the report says so)"
  status: done
  note: "+54 names (31 pip_stubs + 23 tool_installed verbatim), +2 patterns (*.bak-*, *.old-*), +7 link_markers; prefixes untouched (report asked none); external_tool mcp-debug excluded per report's external/-note recommendation"
- item: "catalog_only names have NO manifest slot — do NOT force them into deploys"
  status: done
  note: "0 catalog_only names added; all 6 still flag UNCATALOGED live (verified on tony-dell/idc03); schema-gap card owns them"
- item: "verify: pytest tests/devin/test_runner_tooling_contract.py tests/devin/test_tooling_catalog.py -x -q"
  status: done
  note: "contract test actually lives at tests/board/test_runner_tooling_contract.py — ran it + test_tooling_catalog.py + test_local_bin_deploys.py: 50 passed, 327 subtests"
- item: "regenerate tooling_catalog --audit-context and confirm added names no longer UNCATALOGED on a --limit spot check if ansible is available"
  status: done
  note: "audit-context regenerated (103 deploys, all want_sha256 computed); ansible available — embedded audit script run on tony-dell + idc03, zero UNCATALOGED for all scoped names"
- item: "expect intentional DRIFT-INFO on the 9 listed names — note it in the commit message"
  status: done
  note: "all 9 names appear in commit body; 4 already confirmed firing live on tony-dell"
- item: "report-only card parent: runner-tooling-catalog-gaps"
  status: done
  note: "context only — no parent-card writes needed; progress + final posted to this card's comms"

lessons:
- audit-runner-tools.yml's audit task is a read-only ansible.builtin.shell heredoc — `--check` skips it entirely; for spot checks run the embedded python directly on the target (copy catalog JSON + script, `runuser -u <user>` since idc02->dell ssh lands as root).
- The manifest's `deploys` registry allows multiple entries per dest (one per host/source pair) — host coverage must be unioned across entries when diffing against a report's per-name host lists.
- `uncataloged_classification` buckets are per-entry `names:` lists, not flat name fields — and reaudit_delta_* sections carry verdicts for names that never entered the base buckets.
- classification reports keep a live pending-declare_leaf backlog across waves; always re-scan the latest reaudit_delta before applying or you miss late additions (crd pair + ollama-l7-proxy here).
