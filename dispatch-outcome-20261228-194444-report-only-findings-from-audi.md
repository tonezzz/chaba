# Dispatch outcome — runner-tooling-catalog-gaps (2026-12-28 19:44, tony-omen)

## What was done

Report-only re-audit of `~/.local/bin` vs `scripts/devin/runner-tooling.manifest.json`
(schemaVersion 2 catalog: 12 tools / 67 deploys / 5 external) across the runner fleet,
covering the gap since the last classified wave (2026-12-25 22xx).

Method (same as prior waves): extracted the audit python block verbatim from
`ansible/playbooks/audit-runner-tools.yml`, generated a fresh `--audit-context` from
this worktree, and ran it on every reachable host ~19:50–20:0x. Cross-checked against
tony-dell's fresh fleet audit JSON (2026-12-28 18:21, 6 hosts) — name-set identical on
all covered hosts. Baseline = saved `/tmp/rt-gaps-2210/out-*.txt` verbatim artifacts.

## Findings

- **Spec fingerprint fp=9f6b961eaaa2eec7 is literally current** — con01's 16:09 self
  audit reproduces it exactly (10-name set byte-identical to baseline).
- **Deploy-registry drift: CLEAN** — 0 DRIFT-INFO, 0 UNJUDGED fleet-wide. Only
  MISSING-INFOs are the by-design `emergency-watchdog.py` (digest-only playbook,
  x7 POSIX hosts) + `staleness-sentinel.sh` on tony-omen (standing needs_decision).
- **+5 genuinely new uncataloged names, all classified:**
  - `caddy-inode-watch` @idc02 → **needs_decision** — host-local inode-stale
    workaround, NO repo home, and BROKEN FROM BIRTH: unit ExecStart points at
    `/usr/local/bin/caddy-inode-watch` (doesn't exist) → 203/EXEC every 5min since
    12-26 21:14 (~570 failures, zero successes). Root-cause evidence posted to
    OPS-3465 (timer-alert-idc02-caddy-inode-watch).
  - `embed-verify-gated-post.py` @idc03 → **remove_candidates** — stale bootstrap
    copy (c45ca1428b7b) of `scripts/mddb/embed-verify-gated-post.py` (origin/master
    28132e81777e); the declared `mddb-embed-verify-gated` job execs the exec-checkout
    repo path and `self_path()` prefers it — bin copy has no delivery path.
  - `smctemp` @kk-mac → **package_managed/tool_installed** (SMC-temp utility 0.7.0).
  - `python3.12` @kk-mac → **package_managed** (uv-python symlink; known
    link_markers gap, now confirmed on macOS).
  - `runner-agent.bak-20261126-223840` + `runner-agent.bak-20261130-144200` @kk-mac
    → **remove_candidates** (.bak-<date> strays; known patterns gap).
- **kk-mac audited for the FIRST time** — it is in the audit playbook's host set
  (macos group) but was outside every prior wave's coverage (outside the fleet
  converge `--limit`, `ssh_enabled:false`, down/unreachable earlier). 16 findings:
  14 report-class (10 leaf-tool MISSING-INFO → no_action, 4 UNCATALOGED above) +
  2 actionable DRIFTs. Its `kk-mac-gdrive-backup.sh` deploy entry judged OK
  (installed == origin/master).
- **3 actionable DRIFTs (not this card's queue):** runner-agent@tony-macbook
  (pin bumped by today's 19:08/19:17 commits — transient self-update lag) and
  runner-agent + devin-dispatch@kk-mac (older installed revs vs today's pins).
  Expected to self-converge; runner-drift-rearm cards only if persistent.
- **chaba-phone** verified reachable via dell→phone :8022 hop — `~/.local/bin` EMPTY.
- Standing verdicts re-verified: CRD pair sha unchanged fleet-wide
  (c855db6c736b / 0ce4e4220333 installed==repo on all 4 CRD hosts);
  staleness-sentinel.sh still absent on omen; emergency-watchdog.py still absent
  by design.

## Result

Classification queue remains **COMPLETE** — 0 unclassified report-class findings
across all 9 audited surfaces (254 host-findings / 173 unique names). No manifest
or host mutations — report-only as specified.

## Deliverable

`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
new section `reaudit_delta_2026-12-28-19xx` (appended, YAML-validated).

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Re-run any host: `python3 /tmp/rt-gaps-1944/audit_block.py <host> /tmp/rt-gaps-1944/catalog.json`
  (staged on all hosts; regenerate catalog via
  `python3 scripts/devin/tooling_catalog.py --repo . --audit-context`)
- idc02 broken unit: `ssh idc02 'journalctl --user -u caddy-inode-watch.service | tail'`
  → status=203/EXEC; `ls /usr/local/bin/caddy-inode-watch` → absent.

spec_coverage:
  - item: "Re-audit ~/.local/bin vs runner-tooling.manifest.json across the fleet (uncataloged binaries)"
    status: done
    note: "verbatim audit-block runs on all 8 reachable hosts + kk-mac first coverage; cross-checked vs tony-dell 18:21 fleet JSON — reaudit_delta_2026-12-28-19xx"
  - item: "Classify each finding: pin it / declare leaf-or-catalog-only / remove it (never auto-delete)"
    status: done
    note: "5 new uncataloged names classified (1 needs_decision, 3 remove_candidates, 1 package_managed + python3.12 known-name ext); 10 kk-mac leaf MISSING-INFOs -> no_action; zero deletions or manifest edits"
  - item: "Deploy-registry drift and unjudged entries"
    status: done
    note: "0 DRIFT-INFO, 0 UNJUDGED fleet-wide; kk-mac-gdrive-backup deploy judged OK; emergency-watchdog.py MISSING-INFOs are by-design no_action"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "verified literally current — con01 16:09 self JSON reproduces it exactly"

lessons:
- kk-mac IS in audit-runner-tools.yml scope (macos group, not disabled/phones) but sits outside the fleet converge --limit and carried ssh_enabled:false — every prior wave silently skipped it; first verbatim audit found 16 findings incl. 2 actionable DRIFTs. Worth deciding whether to add it to the converge limit.
- The card comms findings JSON truncates ~500 chars — always fetch ~/.local/state/chaba/runner-tooling-audit.json or re-run verbatim; per-host fingerprints are host-subset dependent so spec fp= only proves one host's set.
- A ~/.local/bin copy is not proof of a working deploy: idc02's caddy-inode-watch unit ExecStarts /usr/local/bin/... while the script sat in ~/.local/bin — 203/EXEC for ~2 days. Check the unit's ExecStart path, not just the bin listing.
- Bootstrap copies of repo scripts (embed-verify-gated-post.py) go stale silently once the declared job execs the exec-checkout path — remove_candidates, not declare_leaf, when no delivery path targets ~/.local/bin.
