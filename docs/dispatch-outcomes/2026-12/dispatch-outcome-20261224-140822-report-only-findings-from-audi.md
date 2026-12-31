# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, thirteenth dispatch)

## What this run was

Thirteenth dispatch on the same card. Dispatches 1–12 produced the
full classification plus eleven delta passes; the card auto-closed
each time and Tony re-spawned from the report page. This run took
the **14:07 manual re-spawn on idc02** — NOT a new fingerprint wave:
no `catalog-gap findings fp=` comments introducing a new fingerprint
since 22:10 on 12-23. The spec's "latest fingerprint
fp=9f6b961eaaa2eec7" remains the stale con01 wave — con01 reproduced
that exact fp again on its 14xx self-converge (14:08:43,
comment_deduped).

## What I did

- Read the live card via board-api (column=doing, this dispatch
  running) + the merged classification report (153-name verdict
  table + eleven prior `reaudit_delta_*` sections).
- Regenerated `--audit-context`: **FIRST catalog change since
  74f9eb02b30** — `dispatch_repos` pin rotated
  `338c529a3cc2` → `56879b695e72` (source edit `152b4ea3c2a`
  13:25 "fix(board): outcome_spec_coverage accepts '##
  spec_coverage' heading docs" + manifest sha256 bump in the same
  commit, per the runner-tooling contract). Otherwise identical:
  10 tools / 66 deploys / 5 external.
- Fresh per-host audit JSONs from the ~14:0x converge wave:
  tony-dell 14:07:12 (64 findings, fp=723d67caf6959a57 deduped),
  tony-macbook 14:09:48 (17), con01 14:08:30 (10 — self-converge
  rc=0 14:08:43, spec fp reproduced + deduped), idc02 14:11:13
  (35 — local pass rc=0 14:11:16, second consecutive wave with
  local coverage).
- **Pin-rotation check:** sha256 of installed
  `~/.local/bin/dispatch_repos.py` verified directly on all 7 POSIX
  hosts == new pin `56879b695e72` — repo-sync delivered the new
  rev BEFORE the 14xx audits, so zero DRIFT. Verbatim re-runs on
  mn01/idc03/tony-omen show `OK dispatch_repos.py
  pin=56879b695e72 inst=56879b695e72` — the ONLY line differing
  vs the 12xx outputs.
- Verbatim audit-block re-runs with the NEW catalog ~14:11-14:12
  staged at `/tmp/rt-gaps-1408/` on each host (audit.py reused
  from /tmp/rt-gaps-1007/, catalog.json freshly generated +
  scp'd — catalog was NOT byte-identical this wave, unlike prior
  passes).
- chaba-phone via the dell→honor-phone key (:8022, 100.92.65.6):
  `~/.local/bin` EMPTY (0 entries).
- **Name-set diffs vs the saved 12xx artifacts are EMPTY on every
  host** — verbatim hosts diffed against `/tmp/rt-gaps-1208/
  out-*.txt`; JSON hosts against the 12xx saved audit JSONs +
  idc02's fresh local JSON. Per-name extraction/diff, not just
  counts.
- Token histogram across all fresh audits: exactly 225 UNCATALOGED
  + 8 MISSING-INFO; zero DRIFT / MISSING-DEST / DRIFT-INFO /
  UNJUDGED.
- All 153 unique names re-verified present verbatim in the
  classification report's verdict table — 0 unclassified.
- CRD pair sha256 re-verified on all 4 CRD hosts:
  crd-apply-wallpaper.sh c855db6c736b + crd-host-overlay.py
  0ce4e4220333 — unchanged, installed==repo.
- staleness-sentinel.sh still MISSING-INFO on tony-omen
  (needs_decision verdict unchanged, file still absent);
  emergency-watchdog.py MISSING-INFO on all 7 POSIX hosts
  (by-design digest-only absence).
- tony-dell fleet pass: local legs clean; fleet check mode
  14:07:32→14:12:07, apply leg started 14:12:07 — see infra note.

## Result

**Delta: +0 new names, +0 host-findings, +0 resolved, 0
unclassified, 0 UNJUDGED, 0 actionable — stable at the
post-cleanup baseline for a fourth consecutive wave.** 153 unique
names / 233 host-findings across 8 hosts, identical to the
12xx/10xx/08xx passes. Only catalog delta: the dispatch_repos pin
rotation, absorbed cleanly fleet-wide via repo-sync before the
audit wave (installed==pin everywhere, contract held).

Routing: appended `reaudit_delta_2026-12-24-14xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only
per card spec.

## Infra note

- tony-dell fleet pass FAILED AGAIN — **11th consecutive**,
  exit-code mode: apply leg (deploy-runner-tools.yml over all 7
  remote hosts) ran 14:12:07→14:18:19 (~6min12s) then rc=1 at
  14:18:19 — matching the ~4-10min exit-code mode of failures
  1-8 and 10. fleet-apply.txt under /tmp/runner-converge-138695/
  cleaned before capture; journal timestamps only. Local legs
  all clean (dell audit JSON 14:07:12). Failure is unrelated to
  this wave's catalog change — all hosts already carried
  installed==pin via repo-sync. Evidence comms posted on
  timer-alert-tony-dell-runner-tools-converge (OPS-3180,
  backlog/high).
- mn01/idc03/tony-omen remain without local ansible (encrypted
  host_vars) — verbatim re-runs are their only audit coverage
  while fleet apply keeps failing before the audit leg.
- First wave where the audit catalog itself changed mid-card:
  the dispatch_repos pin rotation (152b4ea3c2a) propagated via
  repo-sync faster than the 2h converge cadence — every host was
  already on the new pin when its audit ran.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  — appended `reaudit_delta_2026-12-24-14xx`.
- `dispatch-outcome-20261224-140822-report-only-findings-from-audi.md`
  — this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json`
  on tony-dell (14:07:12), tony-macbook (14:09:48), con01 (14:08:30),
  idc02 (14:11:13). Verbatim re-run outputs at `/tmp/rt-gaps-1408/`
  on idc02 (out-{mn01,idc03,tony-omen}.txt, catalog.json,
  audit.py); same staging scp'd to each remote host.
- `ssh con01 'journalctl --user -u runner-tools-converge.service
  --since "2026-12-24 14:05"'` — self-converge rc=0, fp
  9f6b961eaaa2eec7 deduped.
- `journalctl --user -u runner-tools-converge.service --since
  "2026-12-24 14:09"` on idc02 — local pass rc=0 14:11:16.
- `ssh tony-dell 'journalctl --user -u runner-tools-converge.service
  --since "2026-12-24 14:07"'` — fleet check 14:07:32→14:12:07,
  apply leg 14:12:07→14:18:19 rc=1 (11th consecutive failure).
- `sha256sum ~/.local/bin/dispatch_repos.py` on any POSIX host —
  `56879b695e72…` == manifest pin.
- Card comms carry the delta summary.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "0 unclassified across all 8 hosts; +0 new names this wave — 153 unique names all carry verdicts"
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
    note: "stale spec fp (12-23 16:08 con01 wave); con01 reproduced it exactly again at 14:08 — this run covered the fresh 14:0x wave on all 8 hosts"

lessons:
  - "The audit catalog CAN change mid-card: dispatch_repos pin rotated 338c529a->56879b69 via commit 152b4ea3c2a — always diff the regenerated --audit-context against the prior wave's catalog.json before assuming byte-identical staging reuse (cmp, not just tool/deploy counts)."
  - "A same-commit manifest pin bump + repo-sync means installed==new-pin fleet-wide BEFORE the next converge audit — the pin rotation produced zero DRIFT findings; verify installed sha directly when the catalog changes rather than trusting the audit JSON alone."
  - "chaba-phone reachability from idc02 is via tony-dell relay: ssh tony-dell then ssh -p 8022 tony@100.92.65.6 — ~/.local/bin has been empty (0 entries) for 6+ consecutive waves."
  - "tony-dell fleet converge legs are sequential: local check/apply/audit (~14:05-14:07) THEN fleet check (~5min) THEN fleet apply (~4-15min) — the fleet apply result lands ~7-13min after the local audit JSON timestamp; poll journalctl rather than assuming the wave is done when local JSONs refresh."
