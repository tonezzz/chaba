# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, eighth dispatch)

## What this run was

Eighth dispatch on the same card. Dispatches 1–7 (17:07 mn01, 18:08 idc02,
20:08 idc02, 22:06 tony-dell, 00:07 mn01, 02:06 tony-dell, 04:17 mn01)
produced the full classification plus five delta passes; the card
auto-closed each time and Tony re-spawned from the report page. This run
took the **06:05 manual re-spawn on tony-omen** — NOT a new fingerprint
wave: no `catalog-gap findings fp=` comments since 22:10 on 12-23. The
spec's "latest fingerprint fp=9f6b961eaaa2eec7" is literally still
current — con01's 06:08 re-audit reproduced that exact fingerprint.

## What I did

- Read the live card via board-api (column=doing, this dispatch running)
  + the merged classification report (156-name verdict table + five prior
  `reaudit_delta_*` sections).
- Fresh per-host audit JSONs from the ~06:05 converge wave: tony-dell
  local pass 06:09:20 (64 findings), idc02 06:07:40 (35), tony-macbook
  06:05:51 (17), con01 06:09:00 (10) — all fetched via ssh before the
  next tick.
- Re-ran the playbook's audit python block verbatim (extracted lines
  43–138 of `ansible/playbooks/audit-runner-tools.yml`, comments
  stripped, diff-verified against the YAML source) with a fresh
  `tooling_catalog.py --audit-context` (10 tools / 66 deploys / 5
  external — manifest unchanged since 74f9eb02b30): idc03 (17),
  mn01 (8), tony-omen (85, run locally — this host).
- mn01 reached directly via tailscale IP `tony@100.106.196.22` — the
  `mn01.taila0626a.ts.net` name fails host-key verification from
  tony-omen (no ssh-config entry; IP worked with the default key).
- chaba-phone via the dell->phone key (`ssh honor-phone` on tony-dell,
  :8022): `~/.local/bin` EMPTY (0 entries) — zero findings possible.
- Re-verified the CRD pair sha256 on all 4 CRD hosts: installed ==
  previously verified values (crd-apply-wallpaper.sh 77953af3edf2,
  crd-host-overlay.py 0ce4e4220333).
- tony-dell fleet pass ran to completion: local self-pass OK
  (audit JSON 06:09:20), fleet check OK, **apply FAILED 06:17:45
  (rc=1)** — SEVENTH consecutive fleet-apply failure (job-runs:
  18:06→06:08 on 12-23/24; 16:09 also rc=1 → 8 since last rc=0 at
  14:05). Evidence comms posted on OPS-3180
  (timer-alert-tony-dell-runner-tools-converge). New this cycle: the
  active-dispatch guard excluded tony-omen from fleet apply because
  this session runs here — worked as designed.
- Per-host fingerprint dedupe confirms byte-identical findings:
  con01 fp=9f6b961eaaa2eec7, idc02 fp=7695600580746dc8,
  tony-macbook fp=7e8a4d6424e44c84, tony-dell fp=723d67caf6959a57 —
  all `comment_deduped: true`.

## Result

**Delta: +0 new names, +0 host-findings, +0 resolved, 0 unclassified,
0 UNJUDGED, 0 actionable — sixth consecutive stable wave.** 156 unique
names / 236 host-findings across 8 hosts, identical totals to the
00xx/02xx/04xx/22xx passes; every current finding carries a verdict in
the classification report (all 156 names verified present verbatim).

Only MISSING-INFOs anywhere: emergency-watchdog.py on all 7 POSIX hosts
(by-design no_action — digest-only playbook) and staleness-sentinel.sh
on tony-omen (needs_decision verdict unchanged, file still absent). No
DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED tokens in any fresh audit.

Routing: appended `reaudit_delta_2026-12-24-06xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only per
card spec.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
  appended `reaudit_delta_2026-12-24-06xx`.
- `dispatch-outcome-20261224-060723-report-only-findings-from-audi.md` —
  this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json` on
  tony-dell (06:09:20, local pass — fleet apply failed so no fleet-wide
  overwrite landed), idc02 (06:07:40), tony-macbook (06:05:51), con01
  (06:09:00). Verbatim re-run outputs saved at
  `/tmp/rt-gaps-0607/` on tony-omen (out-{idc03,mn01,tony-omen}.txt,
  staged copies also at /tmp/rt-gaps-0607/ on idc03 and mn01).
- `ssh tony-dell 'journalctl --user -u runner-tools-converge.service --since "2026-12-24 06:08"'` —
  06xx cycle: local OK, fleet check OK 06:09:36, apply FAILED 06:17:45.
- `ssh tony-dell 'grep runner-tools-converge ~/var/chaba/reports/job-runs.jsonl | tail -3'` —
  rc=1 run ts 06:08:47–06:17:45.
- Card comms carry the delta summary; OPS-3180 carries the 7th-failure
  evidence.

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
    note: "con01's 06:08 re-audit reproduced fp=9f6b961eaaa2eec7 exactly — the spec fp is still the live con01 fingerprint; this run covered the fresh 06xx audits of all 8 hosts"

lessons:
  - "mn01 is directly reachable from tony-omen via tailscale IP `ssh tony@100.106.196.22` — only the `mn01.taila0626a.ts.net` NAME fails host-key verification (no ssh-config entry); add a Host block if this recurs."
  - "The tony-dell fleet-apply active-dispatch guard fired for real this wave: it detected this dispatch on tony-omen and excluded it from apply — expect `!<host>` suffixes in the fleet host list during dispatches."
  - "The converge service deletes /tmp/runner-converge-<pid>/ (incl. fleet-apply.txt) via EXIT trap — the apply failure reason is only visible while the run is live; journal shows just 'apply failed — see <path>'."
  - "Each host's runner-drift-rearm gap fingerprint is the cheapest wave detector: `journalctl --user -u runner-tools-converge.service | grep fingerprint` — comment_deduped:true + unchanged fp = byte-identical findings, no JSON fetch needed for that host (still fetch for the record)."
