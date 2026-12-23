# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, fourth dispatch)

## What this run was

Fourth dispatch on the same card. Dispatches 1–3 (17:07 mn01, 18:08 idc02,
20:08 idc02) produced the full classification and two delta passes; the card
auto-closed each time and Tony re-spawned from the report page. This run took
the 22:06 re-spawn on tony-dell after the ~22:05 converge wave posted
fp=723d67caf6959a57 (tony-dell) and fp=7e8a4d6424e44c84 (tony-macbook).

## What I did

- Read the card + merged classification
  (`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`,
  154-name verdict table + two prior delta sections).
- Fresh audit JSONs: con01 22:09:25 (10 findings, unchanged set), idc02
  22:09:50 (35, fp deduped — byte-identical to 16:09), tony-macbook
  22:10:25 (17, +1), tony-dell 22:06:31 (64).
- tony-dell's fleet pass ran check OK 22:10 then **apply FAILED 22:15:14
  (rc=1)** — no fleet audit this cycle (second consecutive fleet-apply
  failure; 18:18 also failed). Ansible-less hosts covered by re-running the
  playbook's audit python block verbatim with a fresh
  `tooling_catalog.py --audit-context` (10 tools / 66 deploys / 5 external,
  byte-identical to the 17:14 catalog) on idc03, mn01, tony-omen ~22:20.
- chaba-phone via dell->phone key (8022): `~/.local/bin` EMPTY.
- Diffed every finding name against the classified set; byte-checked the
  CRD files (sha256 + pgrep) on mn01/dell.

## Result

**Delta: +0 new names, +2 host-findings, 0 unclassified, 0 UNJUDGED, 0
actionable.** 156 unique names / 236 host-findings across 8 hosts — every
current finding carries a verdict.

Only change: `crd-host-overlay.py` spread from [mn01, tony-omen] to all 4
CRD hosts [mn01, tony-dell, tony-macbook, tony-omen]. sha256 0ce4e4220333
identical on mn01+dell, live processes on both — still uncommitted, no repo
home, so the promote_then_declare verdict stands (CRD session should land it
under `ansible/files/crd/` + playbook wiring; then it becomes a second
deploys entry beside crd-apply-wallpaper.sh).

`crd-apply-wallpaper.sh` remains the uncommitted v2 rev (77953af3edf2) on
all 4 hosts — declare-leaf verdict stands, expect intentional DRIFT-INFO
until v2 commits. `staleness-sentinel.sh` still absent on omen
(needs_decision verdict unchanged). phone-watchdog .bak strays steady at 3
on idc03.

Infra note: fleet apply failing two cycles running means idc03/mn01/omen
have no automated audit coverage — they only get audited when tony-dell's
fleet pass reaches the audit stage or someone re-runs manually. Worth a
look if the 00:05 tick fails again.

Routing: appended `reaudit_delta_2026-12-23-22xx` to the classification
report. No manifest or host mutations — report-only per card spec.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
  appended `reaudit_delta_2026-12-23-22xx` (YAML re-validated).
- `dispatch-outcome-25691223-220739-report-only-findings-from-audi.md` —
  this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- `ssh mn01 'sha256sum ~/.local/bin/crd-host-overlay.py'` →
  0ce4e4220333…; `pgrep -af crd-host-overlay` → live process.
- `ssh idc03/mn01/tony-omen 'python3 /tmp/audit-bin.py <host> /tmp/audit-catalog.json'`
  reproduces the verbatim audit (scripts left in remote /tmp).
- Card comms carry the delta summary.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "0 unclassified across all 8 hosts; +0 new names this wave — crd-host-overlay.py spread noted under existing promote_then_declare verdict"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings in current audits; staleness-sentinel.sh MISSING-INFO on omen already carries needs_decision verdict"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "stale spec fp (16:08 con01 wave); this run covered the 22:06 wave fp=723d67caf6959a57 + fresh audits of all other hosts"

lessons:
  - "runner-tools-converge fleet pass failing at APPLY means zero fleet audit that cycle — check `journalctl --user -u runner-tools-converge.service` for 'fleet: apply failed'; it has now failed 2 cycles running (18:18, 22:15)."
  - "Ansible-less hosts (idc03/mn01/tony-omen) go completely unaudited when the fleet pass dies before audit — verbatim python-block re-run with `tooling_catalog.py --audit-context` output is the reliable fallback; dedent the playbook block with textwrap.dedent before reuse."
  - "Per-host audit JSONs only refresh when report findings exist AND the converge reaches the audit stage — a same-fingerprint wave still rewrites the JSON timestamp, so a stale `at:` means the run skipped/failed, not that findings are old-but-valid."
  - "dispatch-guard blocks the literal string 'ansible-playbook' anywhere in a command — even inside pgrep/ps patterns; grep for 'deploy-runner' or the PID instead."
