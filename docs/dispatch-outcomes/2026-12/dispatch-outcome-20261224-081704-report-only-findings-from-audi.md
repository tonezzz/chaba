# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, ninth dispatch)

## What this run was

Ninth dispatch on the same card. Dispatches 1–8 (17:07 mn01, 18:08 idc02,
20:08 idc02, 22:06 tony-dell, 00:07 mn01, 02:08 tony-dell, 04:06 mn01,
06:05 tony-omen) produced the full classification plus seven delta passes;
the card auto-closed each time and Tony re-spawned from the report page.
This run took the **08:06 manual re-spawn on mn01** — NOT a new fingerprint
wave: no `catalog-gap findings fp=` comments since 22:10 on 12-23. The
spec's "latest fingerprint fp=9f6b961eaaa2eec7" remains the stale 16:08
con01 wave — con01's findings are still byte-identical to it.

## What I did

- Fresh per-host audit JSONs from the ~08:05 converge wave, fetched live
  08:17–08:19 before the next tick: tony-dell 08:09:58 (64 findings,
  fp=723d67caf6959a57 deduped), idc02 08:06:42 (35), tony-macbook
  08:10:02 (17), con01 08:08:46 (10, via the tony-dell relay).
- Re-ran the playbook's audit python block verbatim with a fresh
  `tooling_catalog.py --audit-context` (10 tools / 66 deploys / 5
  external — manifest unchanged since 74f9eb02b30) on the ansible-less
  hosts ~08:18: mn01 locally (8 findings), idc03 (14), tony-omen (85)
  via ssh with script+catalog staged in /tmp/rt-gaps-0817/.
- chaba-phone via the dell->honor-phone key (:8022): `~/.local/bin`
  EMPTY (0 entries) — zero findings possible.
- Re-verified the CRD pair sha256 on all 4 CRD hosts: installed == repo
  (crd-apply-wallpaper.sh 77953af3edf2, crd-host-overlay.py
  0ce4e4220333).
- Name-set diffed every host vs prior waves (not just counts): the four
  JSON hosts are identical to the 04xx wave, tony-omen identical to
  06xx, mn01 identical to 04xx.
- tony-dell fleet pass: **8th consecutive rc=1** — NEW failure mode:
  fleet --check itself failed 08:13:22 (previous 7 cycles passed check,
  failed at apply). fleet-check.txt deleted by EXIT trap again; all 8
  hosts ansible-ping SUCCESS at ~08:2x, so transient/task-level, not
  reachability. Evidence comms posted on OPS-3180.

## Result

**Delta: +0 new names, -3 host-findings (all resolutions), 0
unclassified, 0 UNJUDGED, 0 actionable.** 153 unique names / 233
host-findings across 8 hosts. The only delta: the three
`phone-watchdog.sh.bak-v310-*` strays on idc03 (classified
remove_candidates at first pass) are GONE — cleanup completed since the
04xx pass (6→3 at 20xx, 3→0 now). idc03 set is 14 findings (was 17).

Only MISSING-INFOs anywhere: emergency-watchdog.py on all 7 POSIX hosts
(by-design no_action — digest-only playbook) and staleness-sentinel.sh
on tony-omen (needs_decision verdict unchanged, file still absent). No
DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED tokens in any fresh audit.

Routing: appended `reaudit_delta_2026-12-24-08xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only per
card spec.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
  appended `reaudit_delta_2026-12-24-08xx`.
- `dispatch-outcome-20261224-081704-report-only-findings-from-audi.md` —
  this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json` on
  tony-dell (08:09:58), idc02 (08:06:42), tony-macbook (08:10:02), con01
  (08:08:46). Verbatim re-run outputs saved at `/tmp/rt-gaps-0817/` on
  mn01, idc03, tony-omen (`out-{mn01,idc03,tony-omen}.txt`); fetched
  copies `audit-{tony-dell,idc02,tony-macbook,con01}.json`.
- `journalctl --user -u runner-tools-converge.service --since "2026-12-24 08:05"` on
  tony-dell — fleet check FAILED 08:13:22 (new mode); on mn01 — SKIP
  08:07:47 (no ansible, by design).
- `ssh tony-dell 'ssh honor-phone "ls ~/.local/bin | wc -l"'` → 0.
- Card comms carry the delta summary; OPS-3180 has the 8th-failure
  evidence.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "0 unclassified across all 8 hosts; +0 new names this wave — 153 unique names all carry verdicts (3 removed .bak names were already classified remove_candidates)"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings beyond the two by-design/needs_decision entries already verdicted"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations; all names remain classified, none removed by me"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "stale spec fp (16:08 con01 wave, still current — con01 findings unchanged); this run covered the 08:05 wave fresh audits of all 8 hosts"

lessons:
  - "The fleet-apply failure mode can move upstream: 08:1x cycle failed at --check (08:13:22) not apply — don't assume 'apply failed' from job-runs rc=1 alone; grep the journal for 'check failed' vs 'apply failed'."
  - "chaba-phone ssh alias on tony-dell is 'honor-phone' (100.92.65.6:8022, user u0_a218) — 'phone' does not resolve; prior 'dell->phone key' notes mean this alias."
  - "Prior-wave verbatim outputs persist in /tmp/rt-gaps-<HHMM>/ on remote hosts for days — diffing name-sets vs the freshest prior out-*.txt is faster than reconstructing expected sets from the prose report."
  - "The card re-spawns on EVERY manual 're-spawned from report page' click even when no new fingerprint wave exists — expect repeated near-zero-delta dispatches; per-host audit JSON timestamps are the fastest wave detector."
