# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, third dispatch)

## What this run was

Third dispatch on the same card. Dispatch 1 (17:07, mn01) produced the full
classification and merged 17:55; dispatch 2 (18:08, idc02) re-audited the 18:06
fingerprint wave and merged 18:32. Card auto-closed 18:32. At 20:07 Tony
re-spawned from the report page; the ~20:0x converge wave posted
fp=2cd1ad8368d0e022 (tony-dell, 20:08) and this session took it at 20:08.

The wave coincides with the CRD per-host wallpaper rollout — commit
81c2a10d73a (19:51) deployed new `~/.local/bin` entries at ~20:10.

## What I did

- Pulled fresh audit JSONs: con01 20:08:11, idc02 20:09:26 (local),
  tony-dell 20:08:41, tony-macbook 20:10:02.
- idc03/mn01/tony-omen skip local converge (no ansible — by design) and
  depend on tony-dell's fleet pass, so I re-ran the playbook's audit python
  block verbatim with a fresh `tooling_catalog.py --audit-context`
  (10 tools / 66 deploys / 5 external) on each (~20:15).
- chaba-phone checked directly via dell->phone key (port 8022):
  `~/.local/bin` EMPTY.
- Byte-verified the new names against repo sources and inspected the
  installed files, running processes, and deploy mechanism.

## Result

**Delta: +2 new names, −5 resolved, 0 actionable, 0 unclassified after
verdicts.** 156 unique names / 234 host-findings across 8 hosts.

New names (both from the in-flight CRD hostname-distinction work):

- `crd-apply-wallpaper.sh` — UNCATALOGED on all 4 CRD hosts
  (mn01/dell/omen/macbook = exactly `crd-host-wallpaper.yml`'s hosts list).
  Verdict: **declare deploys-registry leaf entry** (source
  `ansible/files/crd/crd-apply-wallpaper.sh`, deploy
  `ansible:crd-host-wallpaper.yml`). Caveat: installed bytes
  (77953af3edf2, 3036B) are a NEWER UNCOMMITTED revision than repo
  (6746fd89a6f0, 2831B) — the deployed copy adds the overlay launcher.
  Expect intentional DRIFT-INFO until the v2 commit lands.
- `crd-host-overlay.py` — UNCATALOGED on mn01 + tony-omen only, RUNNING as
  live processes, 2202B GTK hostname chip. NOT in the repo anywhere, no
  playbook/hook — manually deployed prototype. Verdict:
  **promote-then-declare** (needs `ansible/files/crd/` home + playbook
  wiring once the experiment settles; remove-candidate if abandoned).

Resolved since 18:24: card_schema.py + cards-dump fleet-OK (leaf tools
converged), dell-restic-offsite-copy.sh + job-run stay converged, pnpm no
longer flagged, phone-watchdog .bak strays on idc03 down to 3 (was 6).

Process note worth keeping: `crd-host-wallpaper.yml` deployed uncommitted
bytes — it lacks the dirty-checkout guard `deploy-runner-tools.yml` has for
pinned tools.

Routing: verdicts appended as `reaudit_delta_2026-12-23-20xx` in
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`;
comms left on OPS-3185 (apply-declare-leaf) so the deploys entry lands in
that pass. crd-host-overlay.py explicitly excluded until it has a repo
source.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
  appended `reaudit_delta_2026-12-23-20xx` (YAML re-validated).
- `dispatch-outcome-20261223-200857-report-only-findings-from-audi.md` — this.

No manifest or host state modified — report-only, per card spec.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- `ssh <host> 'sha256sum ~/.local/bin/crd-apply-wallpaper.sh'` →
  77953af3edf2… on mn01/dell/omen/macbook vs repo 6746fd89a6f0…
- `ssh mn01 'pgrep -af crd-host-overlay'` → live process.
- Card comms carry the delta summary.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "0 unclassified across all 8 hosts; the 2 new names (crd-apply-wallpaper.sh, crd-host-overlay.py) classified in reaudit_delta_2026-12-23-20xx"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings remain; prior converge_only verdicts stayed converged"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations; crd-host-overlay.py flagged promote-then-declare not remove"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "that fp was the 16:08 con01 wave; this run covered the newer 20:08 wave (fp=2cd1ad8368d0e022 tony-dell) plus fresh audits of all other hosts"

lessons:
  - "idc03/mn01/tony-omen have no ansible — their converge timer exits 0 SKIP and the fleet pass depends on tony-dell; when dell's fleet apply fails those 3 hosts go unaudited, so verbatim re-runs of the playbook python block are the coverage fallback."
  - "The card comms findings JSON truncates ~500 chars — the per-host ~/.local/state/chaba/runner-tooling-audit.json is the only complete source, and fingerprint-dedupe means unchanged hosts post nothing."
  - "A playbook commit can deploy uncommitted working-tree bytes: crd-host-wallpaper.yml has no dirty-checkout guard — installed sha256 differed from origin/master on all 4 hosts within minutes of the commit."
  - "In-flight agent work shows up here first: crd-host-overlay.py was running on 2 hosts before existing anywhere in git — check pgrep + repo before classifying a new UNCATALOGED name as stale."
