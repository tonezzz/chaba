# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, seventh dispatch)

## What this run was

Seventh dispatch on the same card. Dispatches 1–6 (17:07 mn01, 18:08 idc02,
20:08 idc02, 22:06 tony-dell, 00:07 mn01, 02:08 tony-dell) produced the full
classification plus five delta passes; the card auto-closed each time and
Tony re-spawned from the report page. This run took the **04:06 manual
re-spawn on mn01** — NOT a new fingerprint wave: no `catalog-gap findings
fp=` comments since 22:10 on 12-23. The spec's "latest fingerprint
fp=9f6b961eaaa2eec7" remains the stale 16:08 con01 wave — con01's findings
are still byte-identical to it.

## What I did

- Read the live card via board-api (column=backlog→doing this dispatch;
  last activity 04:10 defer notes) + the merged classification report
  (156-name verdict table + five prior `reaudit_delta_*` sections).
- Fresh per-host audit JSONs from the ~04:05 converge wave, fetched live
  at 04:17–04:19 before the next tick: tony-dell 04:10:24 (64 findings,
  local pass — fp=723d67caf6959a57 deduped), idc02 04:07:52 (35),
  tony-macbook 04:10:27 (17), con01 04:06:22 (10 — still self-converging).
- Re-ran the playbook's audit python block verbatim with a fresh
  `tooling_catalog.py --audit-context` (10 tools / 66 deploys / 5
  external — manifest unchanged since 74f9eb02b30) on the ansible-less
  hosts ~04:18: mn01 (local, 8 findings), idc03 (17), tony-omen (85).
  Script+catalog staged in /tmp/rt-gaps-0417/ on each remote.
- Diffed the three verbatim outputs line-for-line against the 02xx wave's
  saved outputs (/tmp/rt-gaps-0208/ on tony-dell): **byte-identical**.
- chaba-phone via the dell->phone key (:8022): `~/.local/bin` EMPTY (0
  entries) — zero findings possible.
- Re-verified the CRD pair sha256 on all 4 CRD hosts: installed == repo
  (crd-apply-wallpaper.sh 77953af3edf2, crd-host-overlay.py
  0ce4e4220333).
- tony-dell fleet pass ran and **FAILED AGAIN at apply 04:18:26 (rc=1)**
  — sixth consecutive fleet-apply failure (18:06, 20:07, 22:05, 00:08,
  02:08, 04:08 on 12-23/24). Fleet host list this cycle included mn01
  (chaba-phone:con01:idc02:idc03:mn01:tony-macbook:tony-omen) — the
  active-dispatch exclusion did not trigger. Local self-pass on tony-dell
  still succeeds. Already carded as OPS-3180
  (timer-alert-tony-dell-runner-tools-converge, backlog/high) — posted
  6th-failure evidence comms there.

## Result

**Delta: +0 new names, +0 host-findings, +0 resolved, 0 unclassified,
0 UNJUDGED, 0 actionable — fifth consecutive stable wave.** 156 unique
names / 236 host-findings across 8 hosts, identical totals to the
00xx/02xx/22xx passes; every current finding carries a verdict in the
classification report (name-set verified against the doc's classified
names — the only two names not in `names:` lists are the deploy-registry
MISSING-INFOs emergency-watchdog.py ×7 and staleness-sentinel.sh on
omen, both verdicted no_action / needs_decision).

Only MISSING-INFOs anywhere: emergency-watchdog.py on all 7 POSIX hosts
(by-design no_action — digest-only playbook) and staleness-sentinel.sh
on tony-omen (needs_decision verdict unchanged, file still absent). No
DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED tokens in any fresh audit.

Routing: appended `reaudit_delta_2026-12-24-04xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only per
card spec.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
  appended `reaudit_delta_2026-12-24-04xx`.
- `dispatch-outcome-20261224-041739-report-only-findings-from-audi.md` —
  this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json` on
  tony-dell (04:10:24, local pass), idc02 (04:07:52), tony-macbook
  (04:10:27), con01 (04:06:22). Verbatim re-run outputs saved at
  `/tmp/rt-gaps-0417/out-{mn01,idc03,tony-omen}.txt` locally on mn01 and
  staged in `/tmp/rt-gaps-0417/` on idc03/tony-omen; prior-wave outputs
  for diff at `/tmp/rt-gaps-0208/` on tony-dell.
- `ssh tony-dell 'journalctl --user -u runner-tools-converge.service --since "2026-12-24 04:09"'` —
  fleet apply FAILED 04:18:26 (6th consecutive).
- `sha256sum ~/.local/bin/crd-host-overlay.py` on any CRD host →
  0ce4e4220333… == `sha256sum ansible/files/crd/crd-host-overlay.py`.
- Card comms carry the delta summary; OPS-3180 carries the fleet-apply
  failure evidence.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "0 unclassified across all 8 hosts; +0 new names this wave — 156 unique names all carry verdicts"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-DEST deploy findings; only MISSING-INFOs are emergency-watchdog.py x7 (no_action) + staleness-sentinel.sh on omen (needs_decision), both verdicted"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations; all names remain classified, none removed"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "stale spec fp (16:08 con01 wave, still current — con01 findings unchanged); this run covered the 04:05 wave fresh audits of all 8 hosts"

lessons:
  - "The 04xx converge wave lands ~04:05-04:10 and tony-dell's fleet apply fails ~04:18 — fetching audit JSONs at 04:17 catches the fresh local-pass JSONs just before the fleet leg can overwrite them; the window is minutes, not hours."
  - "Prior-wave verbatim outputs persist at /tmp/rt-gaps-0208/ on tony-dell — diffing fresh re-runs against them is a cheap byte-identical proof when counts alone could hide a name swap."
  - "mn01 was NOT excluded from tony-dell's 04:08 fleet apply host list despite this dispatch being active — the active-dispatch exclusion seen at 00:08 did not trigger; don't assume it protects the host."
  - "con01's self-converge is now routine (4th observed local audit JSON) — fetch ~/.local/state/chaba/runner-tooling-audit.json via the dell relay directly; no verbatim re-run needed."
