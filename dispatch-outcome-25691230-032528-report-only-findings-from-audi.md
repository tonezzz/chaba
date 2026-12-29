# Dispatch outcome — runner-tooling-catalog-gaps (2026-12-30 03:25, tony-dell)

## What was done

Report-only re-audit of `~/.local/bin` vs `scripts/devin/runner-tooling.manifest.json`
(schemaVersion 2 catalog: 12 tools / 67 deploys / 5 external) across the runner fleet,
covering the ~26h gap since the 01xx wave merged verified (2026-12-29 01:40) — the
longest gap yet due to repeated host-cap/rate-limit defers. First dell-hosted wave
in the recent chain.

Method (same as prior waves): fresh `--audit-context` catalog generated from this
worktree, playbook python block re-verified unchanged, verbatim audit-block runs on
all 7 reachable hosts ~03:3x–03:4x (staged `/tmp/rt-audit-0325/` on each host).
Cross-checked against tony-dell's 20:17 fleet JSON (5 hosts) — name-sets
byte-identical on all 5 covered hosts; mn01 was absent from that fleet pass so its
verbatim run is the only current source, same for tony-dell itself.

## Findings

- **1 new name this wave** — `caddy-inode-watch.bak-20261229` on idc02 (2381B bash,
  created 12-29 17:33): VERDICT **remove_candidates** — same-day backup stray left
  by the OPS-3465 repair. Joins the `runner-tooling-bin-remove-candidates` (OPS-3187)
  queue; never auto-deleted.
- **idc02 caddy-inode-watch unit repair verified live** — was broken-from-birth
  203/EXEC (~570 failures over ~2.3 days); ExecStart repointed to
  `~/.local/bin/caddy-inode-watch`, last fire 03:29:47 Result=success status=0.
  The script itself keeps its needs_decision verdict (OPS-3465 owns promote-vs-
  remove once inode-stale cards resolve).
- **CRD pair repo homes confirmed landed** — `ansible/files/crd/crd-host-overlay.py`
  committed 12-23 (520694dedd6) + apply fixes through 12-24; installed==repo sha256
  (c855db6c736b / 0ce4e4220333) re-verified on all 4 CRD hosts. declare_leaf deploys
  entries still pending — manifest still at 67 deploys; declare_leaf backlog
  (crd-apply-wallpaper.sh, crd-host-overlay.py, ollama-l7-proxy.py) is now fully
  repo-homed and byte-verified, ready for the OPS-3185 apply pass.
- **runner-agent pin rotation converged fleet-wide** — pin dead76c43939→1b3fc5540e39
  (a9d8505cac5 10:27); installed==pin on all 7 reachable hosts within ~17h.
  devin-dispatch pin unchanged 00eb0595f2c0. Zero deploy want_sha256 changes.
- **Deploy-registry drift: CLEAN** — 0 DRIFT-INFO, 0 UNJUDGED, 0 MISSING-DEST,
  0 actionable DRIFT fleet-wide; 93 host-scoped deploy checks clean; all 12 pinned
  tools OK on all 7 hosts.
- **Totals**: 241 host-findings / 161 unique names — tony-omen 85, tony-dell 68,
  idc02 37, tony-macbook 17, idc03 16, con01 10, mn01 8 (+1 vs 01xx baseline = the
  new .bak). Token histogram: 233 UNCATALOGED + 8 MISSING-INFO.
- **Spec fingerprint fp=9f6b961eaaa2eec7 verified literally current** — recomputed
  locally over con01's 10-name finding set; byte-identical to spec, to the 20:17
  fleet JSON, and to verbatim re-run.
- **Coverage gaps**: kk-mac unreachable 2nd consecutive wave (ssh timeout —
  verdicts stand); chaba-phone unreachable this wave (honor-phone :8022 banner
  timeout; ~/.local/bin verified EMPTY last wave).
- Classification queue remains **COMPLETE** — 0 unclassified report-class findings.

## Result

Classification queue COMPLETE: 1 new name judged (remove_candidates → OPS-3187),
0 unresolved, deploy-registry drift clean. No manifest or host mutations —
report-only as specified.

## Deliverable

`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
new section `reaudit_delta_2026-12-30-03xx` (appended, YAML-validated).

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Re-run any host: `scp /tmp/rt-audit-0325/{audit_block.py,rt-catalog-0325.json} <host>:/tmp/ && ssh <host> 'python3 /tmp/audit_block.py <inv-name> /tmp/rt-catalog-0325.json'` (regenerate catalog via `python3 scripts/devin/tooling_catalog.py --repo . --audit-context`)
- Spec fp check: con01-only fingerprint recomputes to `9f6b961eaaa2eec7`; 7-host verbatim fleet fp is `25577f088fd18c8a`; 20:17 fleet-JSON fp `b276b1dc1e2f9d7f` reproduces from `~/.local/state/chaba/runner-tooling-audit.json`.
- idc02 repair evidence: `ssh idc02 'systemctl --user show caddy-inode-watch.service -p ExecStart,Result'` → ExecStart=~/.local/bin path, Result=success.

spec_coverage:
  - item: "Report-only findings from audit-runner-tools.yml: binaries in ~/.local/bin not accounted for by the manifest"
    status: done
    note: "verbatim audit-block runs on all 7 reachable hosts; cross-checked vs tony-dell 20:17 fleet JSON (5 hosts byte-identical); kk-mac + chaba-phone unreachable — verdicts stand"
  - item: "Classify each finding: pin it / declare leaf-or-catalog-only / remove it (never auto-delete)"
    status: done
    note: "1 new name judged (caddy-inode-watch.bak-20261229 -> remove_candidates, routed to OPS-3187); all other findings carry standing verdicts; zero deletions or manifest edits"
  - item: "Deploy-registry drift and unjudged entries"
    status: done
    note: "0 DRIFT-INFO, 0 UNJUDGED, 0 MISSING-DEST fleet-wide; 93 host-scoped deploy checks clean; kk-mac deploys unverifiable (host unreachable)"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "verified literally current — local recompute over con01's 10-name set reproduces it exactly (also matches 20:17 fleet JSON con01 subset)"

lessons:
- The shared ~/.local/state/chaba/runner-tooling-audit.json holds only the LAST writer: runner-tools-converge runs local (self-only) then fleet passes, and the drift-gated design means the audit only runs when deploy-check finds drift — on clean waves the JSON goes stale by design and verbatim re-runs are the only current source.
- mn01/tony-dell drop out of the fleet JSON non-deterministically: mn01 was absent from the 20:17 fleet pass (ansible ping/busy exclusion) and tony-dell's own set is always overwritten by the fleet pass — never rely on the JSON for those two hosts.
- First direct-from-dell wave worked fine: con01/mn01 ssh OK from tony-dell (the 12-23 omen->con01 relay note was omen-specific); only kk-mac and chaba-phone(:8022) were unreachable.
- Runner-agent pin rotations now converge fleet-wide within ~17h (a9d8505cac5 10:27 -> installed==pin everywhere by 03:4x) — check manifest git log before expecting DRIFT on re-audit.
- OPS-3465's caddy-inode-watch repair landed between waves: .bak strays appear the same day a host-local script is repaired — expect one new remove_candidate per manual fix; the unit itself now succeeds.
