# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, tenth dispatch)

## What this run was

Tenth dispatch on the same card. Dispatches 1–9 produced the full
classification plus eight delta passes; the card auto-closed each time
and Tony re-spawned from the report page. This run took the **10:06
manual re-spawn on idc02** — NOT a new fingerprint wave: no
`catalog-gap findings fp=` comments since 22:10 on 12-23. The spec's
"latest fingerprint fp=9f6b961eaaa2eec7" remains the stale 16:08 con01
wave — con01 reproduced that exact fp again on both legs of its 10xx
self-converge (10:09:36 + 10:11:04, comment_deduped).

## What I did

- Read the live card via board-api (column=doing, this dispatch
  running) + the merged classification report (153-name verdict table
  + eight prior `reaudit_delta_*` sections).
- Fresh per-host audit JSONs from the ~10:0x converge wave:
  tony-dell 10:06:25 (64 findings, fp=723d67caf6959a57 deduped),
  tony-macbook 10:06:38 (17), con01 10:10:15 (10 — self-converge
  rc=0).
- idc02's own local pass SKIPPED 10:07:42 ("all targets busy — active
  dispatch on idc02" — the dispatch-safety guard); ran the audit block
  verbatim locally instead (35 findings, name-set identical to its
  08:06 JSON).
- Verbatim audit-block re-runs with a fresh `--audit-context`
  (10 tools / 66 deploys / 5 external; catalog.json BYTE-IDENTICAL to
  the 08xx artifact — manifest unchanged since 74f9eb02b30) on the
  controller-fleet-pass-only hosts ~10:08-10:10: mn01 (8), idc03 (14),
  tony-omen (85). tony-omen's timer rc=0 SKIP confirmed (encrypted
  host_vars, no vault password — by design).
- chaba-phone via the dell→honor-phone key (:8022): `~/.local/bin`
  EMPTY (0 entries).
- **Name-set diffs vs the saved 08xx artifacts are EMPTY on every
  host** — verbatim hosts diffed against `mn01:/tmp/rt-gaps-0817/
  out-*.txt`; JSON hosts against the 08xx saved audit JSONs. Not just
  counts — per-name extraction/diff.
- CRD pair sha256 re-verified on all 4 CRD hosts: **sha rotated
  fleet-wide** — crd-apply-wallpaper.sh now c855db6c736b (was
  77953af3edf2), matching the new repo rev after commits
  1f19b0e9698/3aa490b100b; installed==repo everywhere.
  crd-host-overlay.py unchanged (0ce4e4220333).
- tony-dell fleet pass ran check OK (10:06:50→10:13:27 over all 7
  remote hosts); apply leg started 10:13:27 — see infra note.

## Result

**Delta: +0 new names, +0 host-findings, +0 resolved, 0 unclassified,
0 UNJUDGED, 0 actionable — stable at the post-cleanup baseline.**
153 unique names / 233 host-findings across 8 hosts, identical to the
08xx pass (the 00xx–06xx runs held 156/236 until the idc03 .bak-stray
removal). Every current finding carries a verdict in the
classification report; all 153 names verified present in it.

Only MISSING-INFOs anywhere: emergency-watchdog.py on all 7 POSIX
hosts (by-design digest-only absence) and staleness-sentinel.sh on
tony-omen (needs_decision verdict unchanged, file still absent). No
DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED tokens in any fresh audit.

Routing: appended `reaudit_delta_2026-12-24-10xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only per
card spec.

## Infra note

- tony-dell fleet pass FAILED AGAIN — **9th consecutive, new mode**:
  apply leg (deploy-runner-tools.yml over all 7 remote hosts, started
  10:13:27) was SIGTERM'd by systemd at the 15-min TimeoutStartSec
  (10:20:45, service_result=timeout) — prior eight died rc=1 in
  ~9-10 min. Last activity: ansible ssh-mux to **con01**
  (100.72.146.39) with a retrying second playbook — the apply appears
  to hang on con01 (newly self-converging host). Evidence comms
  posted on timer-alert-tony-dell-runner-tools-converge (OPS-3180,
  backlog/high).
- idc02 local converge skipped on the active-dispatch guard — the
  verbatim re-run covered it; expected behavior, not drift.
- mn01/idc03/tony-omen remain without local ansible (encrypted
  host_vars) — verbatim re-runs are their only audit coverage while
  fleet apply keeps failing before the audit leg.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  — appended `reaudit_delta_2026-12-24-10xx`.
- `dispatch-outcome-20261224-100724-report-only-findings-from-audi.md`
  — this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json`
  on tony-dell (10:06:25), tony-macbook (10:06:38), con01 (10:10:15).
  Verbatim re-run outputs at `/tmp/rt-gaps-1007/` on idc02 and staged
  on mn01/idc03/tony-omen.
- `ssh con01 'journalctl --user -u runner-tools-converge.service
  --since "2026-12-24 10:05"'` — self-converge rc=0, fp
  9f6b961eaaa2eec7 deduped on both legs.
- `journalctl --user -u runner-tools-converge.service --since
  "2026-12-24 10:07"` on idc02 — local pass skipped (active dispatch).
- `ssh tony-dell 'journalctl --user -u runner-tools-converge.service
  --since "2026-12-24 10:06"'` — fleet check OK / apply leg.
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
    note: "stale spec fp (16:08 con01 wave); con01 reproduced it exactly again at 10:09/10:11 — this run covered the fresh 10:0x wave on all 8 hosts"

lessons:
  - "con01 accepts direct ssh from idc02 (its own key) — the dell-relay requirement applies only when the dispatch runs on mn01/tony-omen; test direct first, it saves a hop."
  - "A host's runner-tools-converge local pass SKIPs entirely ('all targets busy') while a dispatch runs there — the audit JSON stays stale by one wave; a verbatim audit-block re-run locally is the correct substitute and name-set-diffs clean."
  - "mn01 keeps prior-wave /tmp/rt-gaps-*/ artifacts (audit scripts, catalogs, per-host outputs) for days — fetch them before re-deriving; they make name-set diffs trivial."
  - "crd-apply-wallpaper.sh sha rotates with CRD session work (now c855db6c736b after the set -u/session-file fixes) — always re-verify installed==repo rather than comparing to the last wave's recorded sha."
  - "The card re-spawns on EVERY manual 're-spawned from report page' click even with zero new fingerprint waves — expect repeated zero-delta dispatches; per-host audit JSON 'at' timestamps + card fp= comments are the fastest wave detectors."
