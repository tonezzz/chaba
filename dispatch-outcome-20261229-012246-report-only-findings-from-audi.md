# Dispatch outcome — runner-tooling-catalog-gaps (2026-12-29 01:22, tony-omen)

## What was done

Report-only re-audit of `~/.local/bin` vs `scripts/devin/runner-tooling.manifest.json`
(schemaVersion 2 catalog: 12 tools / 67 deploys / 5 external) across the runner fleet,
covering the ~5h gap since the 19xx wave merged verified (2026-12-28 20:08).

Method (same as prior waves): fresh `--audit-context` catalog generated from this
worktree, playbook python block re-verified unchanged, verbatim audit-block runs on
all 7 reachable hosts ~01:2x–01:4x. Cross-checked against tony-dell's 22:11 fleet
audit JSON (5 hosts) and con01's 16:09 self JSON — name-sets identical everywhere.
Baseline = saved `/tmp/rt-gaps-1944/out-*.txt` verbatim artifacts.

## Findings

- **ZERO DELTA** — report-class findings byte-identical to the 19xx baseline on all
  7 reachable hosts: tony-omen 85, tony-dell 68, idc02 36, tony-macbook 17,
  idc03 16, con01 10, mn01 8 (240 host-findings / 160 unique names) + chaba-phone
  (0, verified empty via dell→phone :8022 hop). Every finding carries a standing
  verdict — classification queue remains COMPLETE, 0 unclassified.
- **Spec fingerprint fp=9f6b961eaaa2eec7 verified literally current** — recomputed
  locally over con01's current 10-name finding set; byte-identical to spec and to
  con01's 16:09 self JSON.
- **Deploy-registry drift: CLEAN** — 0 DRIFT-INFO, 0 UNJUDGED, 0 MISSING-DEST,
  0 actionable DRIFT fleet-wide. The 19xx wave's 3 actionable DRIFTs fully
  converged: runner-agent + devin-dispatch pin rotations (commits 865fea0887f
  20:09, 3c45ad92e95 22:43) are installed==pin on ALL 7 reachable hosts within ~3h.
- **Catalog name-coverage byte-identical** to 19xx — only the two pin sha256s
  rotated; zero deploy want_sha256 changes; manifest still at 67 deploys.
- **kk-mac UNREACHABLE this wave** (ssh connect timeout — flaky member device;
  covered for the first time last wave). Its 14 findings + DRIFT-watch items are
  unverifiable until it returns; last wave's verdicts stand.
- Standing verdicts re-verified: CRD pair sha unchanged fleet-wide
  (c855db6c736b / 0ce4e4220333 on all 4 CRD hosts); staleness-sentinel.sh still
  absent on omen; emergency-watchdog.py still absent by design on all 7 POSIX
  hosts; idc02 caddy-inode-watch still 203/EXEC-broken (OPS-3465 owns it).

## Result

Classification queue remains **COMPLETE** — 0 unclassified report-class findings,
0 new names to classify, deploy-registry drift clean. No manifest or host
mutations — report-only as specified.

## Deliverable

`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
new section `reaudit_delta_2026-12-29-01xx` (appended, YAML-validated).

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Re-run any host: `python3 /tmp/rt-gaps-0122/audit_block.py <host> /tmp/rt-gaps-0122/catalog.json`
  (staged on all reachable hosts; regenerate catalog via
  `python3 scripts/devin/tooling_catalog.py --repo . --audit-context`)
- Spec fp check: con01-only fingerprint recomputes to `9f6b961eaaa2eec7`.
- idc02 broken unit: `ssh idc02 'journalctl --user -u caddy-inode-watch.service | tail'`
  → status=203/EXEC; `ls /usr/local/bin/caddy-inode-watch` → absent.

spec_coverage:
  - item: "Report-only findings from audit-runner-tools.yml: binaries in ~/.local/bin not accounted for by the manifest"
    status: done
    note: "verbatim audit-block runs on all 7 reachable hosts + chaba-phone hop; cross-checked vs tony-dell 22:11 fleet JSON + con01 16:09 self JSON — zero delta vs 19xx baseline"
  - item: "Classify each finding: pin it / declare leaf-or-catalog-only / remove it (never auto-delete)"
    status: done
    note: "0 new names this wave — all findings carry standing verdicts; classification queue COMPLETE; zero deletions or manifest edits"
  - item: "Deploy-registry drift and unjudged entries"
    status: done
    note: "0 DRIFT-INFO, 0 UNJUDGED, 0 MISSING-DEST fleet-wide; kk-mac deploys unverifiable (host unreachable) — last wave's kk-mac-gdrive-backup OK verdict stands"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "verified literally current — local recompute over con01's 10-name set reproduces it exactly"

lessons:
- kk-mac flaps in/out of ssh reachability across waves (up 19:51 12-28, timeout 01:2x 12-29) — member-device sleep; verbatim-only coverage means its findings silently age between reachable windows. The fleet converge --limit still excludes it.
- Pin rotations converge fleet-wide within ~3h via self-update/repo-sync — a same-night re-audit after a pin bump usually shows 0 DRIFT; check commit timestamps on runner-agent.py/devin-dispatch.sh before expecting drift.
- tony-dell's fleet audit JSON lags ~3h behind verbatim runs but its name-sets matched exactly — good cross-check source when fresh (<6h); con01/idc02/tony-macbook self JSONs can be days stale.
- The spec fp is a per-host-subset fingerprint (con01-only = 9f6b961eaaa2eec7); the same findings on a different host set yield a different fp — reproduce it by recomputing _fingerprint over the single-host finding dict, not the fleet dict.
