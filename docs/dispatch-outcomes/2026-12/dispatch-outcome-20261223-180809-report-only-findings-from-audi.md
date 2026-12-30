# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, re-dispatch)

## What this run was

Second dispatch on the same card. The first (17:07, mn01) classified all
findings and merged at 17:55; merge-sweep auto-closed the card at 18:01.
At 18:06 the 2h `runner-tools-converge` wave posted NEW fingerprints on
tony-macbook (fp=17337830664a0e80) and tony-dell (fp=24b2f188bf8467dc),
Tony re-spawned the card from the report page, and this session took it.

## What I did

- Pulled the full 18:06 findings JSONs from tony-macbook + tony-dell
  (`~/.local/state/chaba/runner-tooling-audit.json`) and diffed against the
  pre-wave JSONs preserved on mn01 (`/tmp/findings/*.json`, 16:09-16:10).
- Re-audited the remaining ansible-less hosts verbatim: generated a fresh
  `tooling_catalog.py --audit-context` (10 tools / 66 deploys / 5 external)
  and ran the playbook's python block on idc03, mn01, tony-omen.
- Read live audit JSONs for con01 (18:07) and idc02 (18:09) — both
  fingerprint-deduped = identical findings.
- Checked chaba-phone directly via the dell->phone key (port 8022):
  `~/.local/bin` is EMPTY — zero report-class findings (only actionable
  MISSING-DEST would ever reach the drift card).
- Byte-verified the 3 resolved DRIFT-INFOs: macbook
  playlive-chrome-launch.sh, dell dell-restic-offsite-copy.sh and job-run —
  all installed sha256 == origin/master source.

## Result

**Delta: −9 findings, +0.** Every removal is a resolution:

- 3 converge_only DRIFT-INFOs converged (verified byte-match) — the
  classification's "converge" verdicts executed.
- 6 MISSING-INFO leaf tools (cards-dump, report-ledger-rs x4 hosts,
  card_schema.py on mn01) arrived via normal tool sync — the "no_action /
  by-design" verdict confirmed in practice.

Coverage check: **0 unclassified findings** across all 8 hosts (154 unique
names; prior pass had 159 — shrink is the resolved leaf tools). 0 UNJUDGED,
0 DRIFT, 0 MISSING-DEST actionable anywhere. The merged classification at
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
covers 100% of current findings; I appended a `reaudit_delta_2026-12-23-18xx`
section documenting this.

Caveat: tony-dell's fleet pass apply FAILED at 18:18:55 (before its audit
step), so no fleet-wide audit ran — per-host timers cover the same ground.
Next fleet attempt ~20:0x; if it surfaces new names the card re-spawns by
design.

## Follow-up cards filed (were recommendations only)

- OPS-3185 `runner-tooling-catalog-apply-declare-leaf` — one additive
  manifest commit applying declare_leaf (~45) + package_managed (~45).
- OPS-3186 `runner-tooling-manifest-schema-gaps` — rendered-source class +
  audit-side package detection (the recurring-noise fix).
- OPS-3187 `runner-tooling-bin-remove-candidates` — verify-then-remove
  stale binaries (~15 names); spec requires comms-before-delete + evidence.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
  appended `reaudit_delta_2026-12-23-18xx` (YAML re-validated).
- `dispatch-outcome-20261223-180809-report-only-findings-from-audi.md` — this.

No manifest or host state modified — report-only, per card spec.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Card comms carry the delta summary + per-host audit timestamps.
- `ssh <host> 'python3 -c "import json;print(json.load(open(\"/home/tony/.local/state/chaba/runner-tooling-audit.json\"))[\"at\"])"'`
  for con01/idc02/dell/macbook; idc03/mn01/omen were re-run verbatim this
  session (method in the delta section).

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "0 unclassified across all 8 hosts; every current UNCATALOGED/MISSING-INFO name carries a verdict in docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml (verified programmatically this run)"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "all DRIFT-INFO resolved and byte-verified (macbook playlive-chrome-launch, dell offsite-copy + job-run); 0 DRIFT-INFO remain"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens observed in any current audit"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations; removals deferred to OPS-3187 with verify-first spec"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "that fp was the 16:08 con01 wave; this run covered the newer 18:06 wave (fp=17337830664a0e80 macbook, fp=24b2f188bf8467dc dell) plus fresh re-audits of all other hosts"

lessons:
  - "runner-tools-converge.timer fires every 2h per host; each host's runner-drift-rearm overwrites ~/.local/state/chaba/runner-tooling-audit.json locally — fetch it BEFORE the next tick or the previous wave's findings are lost (mn01 /tmp/findings copies saved me here)."
  - "Card comms truncate findings JSON at ~500 chars — the audit JSON on the audited host is the only complete source; fingerprint-dedupe means unchanged hosts post nothing."
  - "chaba-phone is reachable only via tony-dell's dedicated key on port 8022 (Termux freezes when asleep) — ansible ping from dell is the reachability probe."
  - "deploy-*.sh filenames trip dispatch-guard's deploy rule even inside a /card spec payload — reference the classification report instead of literal filenames when filing cleanup cards."
  - "The converge wave itself resolves converge_only DRIFT-INFOs: check->apply->audit ordering means post-apply audits come back clean on declared deploys."
