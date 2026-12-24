# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, sixth dispatch)

## What this run was

Sixth dispatch on the same card. Dispatches 1–5 (17:07 mn01, 18:08 idc02,
20:08 idc02, 22:06 tony-dell, 00:07 mn01) produced the full classification
plus four delta passes; the card auto-closed each time and Tony re-spawned
from the report page. This run took the **02:06 manual re-spawn on
tony-dell** — NOT a new fingerprint wave: no `catalog-gap findings fp=`
comments since 22:10 on 12-23. The spec's "latest fingerprint
fp=9f6b961eaaa2eec7" remains the stale 16:08 con01 wave — con01's findings
are still byte-identical to it.

## What I did

- Read the live card via board-api (column=doing, this dispatch running)
  + the merged classification report (156-name verdict table + four prior
  `reaudit_delta_*` sections).
- Fresh per-host audit JSONs from the ~02:05 converge wave: tony-dell
  02:09:21 (64 findings, local pass — fp=723d67caf6959a57 deduped,
  byte-identical to 22:06), idc02 02:07:06 (35), tony-macbook 02:07:48
  (17), con01 02:07:06 (10).
- **con01 now self-converges** — ansible-playbook present in its
  ~/.local/bin and its own runner-tools-converge.timer ran a full local
  pass 02:06–02:07 (check/apply/audit/re-audit, rc=0). First local audit
  JSON observed; prior passes treated con01 as ansible-less.
- Re-ran the playbook's audit python block verbatim with a fresh
  `tooling_catalog.py --audit-context` (10 tools / 66 deploys / 5
  external — manifest unchanged since 74f9eb02b30) on the ansible-less
  hosts ~02:12: mn01 (8 findings), idc03 (17), tony-omen (85).
- chaba-phone via the dell->phone key (:8022): `~/.local/bin` EMPTY (0
  entries) — zero findings possible.
- Re-verified the CRD pair sha256 on all 4 CRD hosts: installed == repo
  (crd-apply-wallpaper.sh 77953af3edf2, crd-host-overlay.py
  0ce4e4220333).
- tony-dell fleet pass ran to completion: check OK 02:13:22, **apply
  FAILED 02:18:48 (rc=1)** — fifth consecutive fleet-apply failure
  (job-runs.jsonl: every 2h run since 18:06 on 12-23). Only the local
  self-pass succeeds; fleet apply covers chaba-phone+6 remote hosts.
  Already carded as OPS-3180 (timer-alert-tony-dell-runner-tools-
  converge, backlog/high) — posted evidence comms there. Because the
  apply dies before the audit leg, ansible-less hosts get no automated
  fleet audit coverage; the verbatim re-runs covered them instead.

## Result

**Delta: +0 new names, +0 host-findings, +0 resolved, 0 unclassified,
0 UNJUDGED, 0 actionable — fourth consecutive stable wave.** 156 unique
names / 236 host-findings across 8 hosts, identical totals to the 00xx
and 22xx passes; every current finding carries a verdict in the
classification report.

Only MISSING-INFOs anywhere: emergency-watchdog.py on all 7 POSIX hosts
(by-design no_action — digest-only playbook) and staleness-sentinel.sh
on tony-omen (needs_decision verdict unchanged, file still absent). No
DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED tokens in any fresh audit.

Routing: appended `reaudit_delta_2026-12-24-02xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only per
card spec.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
  appended `reaudit_delta_2026-12-24-02xx`.
- `dispatch-outcome-25691224-020812-report-only-findings-from-audi.md` —
  this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json` on
  tony-dell (02:09:21, local pass — fleet apply failed so no fleet-wide
  overwrite landed), idc02 (02:07:06), tony-macbook (02:07:48),
  con01 (02:07:06). Verbatim re-run outputs saved at
  `/tmp/rt-gaps-0208/out-{mn01,idc03,tony-omen}.txt` on tony-dell and
  `/tmp/rt-gaps-0208/` on each remote host.
- `ssh con01 'journalctl --user -u runner-tools-converge.service --since "2026-12-24 02:00"'` —
  con01's first observed self-converge (rc=0).
- `journalctl --user -u runner-tools-converge.service --since "2026-12-24 02:09"` on
  tony-dell — fleet pass check OK / apply FAILED 02:18:48.
- Card comms carry the delta summary.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "0 unclassified across all 8 hosts; +0 new names this wave — 156 unique names all carry verdicts"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings beyond the two by-design/needs_decision entries already verdicted"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations; all names remain classified, none removed"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "stale spec fp (16:08 con01 wave, still current — con01 findings unchanged); this run covered the 02:05 wave fresh audits of all 8 hosts"

lessons:
  - "con01 is no longer ansible-less: it has ansible-playbook in ~/.local/bin and its own runner-tools-converge.timer self-converges (first observed 02:06 rc=0) — check for a local runner-tooling-audit.json before assuming relay/verbatim coverage is needed."
  - "From tony-dell, direct `ssh con01` works fine — the 'con01 needs the dell relay' lesson only applies to non-dell hosts (mn01/idc02)."
  - "dispatch-guard blocks any command containing the literal string 'ansible-playbook' in dispatch sessions — check con01's ansible via `ls ~/.local/bin | grep -i ansible` instead."
  - "The card re-spawns on EVERY manual 're-spawned from report page' click even when no new fingerprint wave exists — expect repeated zero-delta dispatches; the per-host audit JSON timestamps are the fastest wave detector."
