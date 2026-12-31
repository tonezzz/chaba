# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, twelfth dispatch)

## What this run was

Twelfth dispatch on the same card. Dispatches 1–11 produced the full
classification plus ten delta passes; the card auto-closed each time
and Tony re-spawned from the report page. This run took the **12:07
manual re-spawn on idc02** — NOT a new fingerprint wave: no
`catalog-gap findings fp=` comments introducing a new fingerprint
since 22:10 on 12-23. The spec's "latest fingerprint
fp=9f6b961eaaa2eec7" remains the stale 16:08 con01 wave — con01
reproduced that exact fp again on both legs of its 12xx self-converge
(12:08:47 + 12:09:03, comment_deduped).

## What I did

- Read the live card via board-api (column=doing, this dispatch
  running) + the merged classification report (153-name verdict table
  + ten prior `reaudit_delta_*` sections).
- Regenerated `--audit-context`: **BYTE-IDENTICAL** to the 10xx
  artifact (10 tools / 66 deploys / 5 external — manifest unchanged
  since 74f9eb02b30).
- Fresh per-host audit JSONs from the ~12:0x converge wave:
  tony-dell 12:07:31 (64 findings), tony-macbook 12:08:21 (17),
  con01 12:08:51 (10 — self-converge rc=0 12:09:03, spec fp
  reproduced + deduped).
- idc02's own local pass **RAN** this wave (rc=0 12:10:19 — unlike
  the 10xx active-dispatch skip): audit JSON 12:10:15 (35 findings);
  it posted its stable fp=7695600580746dc8 findings comment at 12:10
  (same fp as the original 12-23 16:09 wave — not a new wave).
- Verbatim audit-block re-runs with the unchanged catalog on the
  controller-fleet-pass-only hosts ~12:11-12:12: mn01 (8), idc03 (14),
  tony-omen (85). Audit script + catalog reused from each host's
  /tmp/rt-gaps-1007/ staging (catalog verified byte-identical).
- chaba-phone via the dell→honor-phone key (:8022, 100.92.65.6):
  `~/.local/bin` EMPTY (0 entries).
- **Name-set diffs vs the saved 10xx artifacts are EMPTY on every
  host** — verbatim hosts diffed against `/tmp/rt-gaps-1007/out-*.txt`;
  JSON hosts against the 10xx saved audit JSONs + idc02's fresh
  local JSON. Per-name extraction/diff, not just counts.
- Token histogram across all fresh audits: exactly 225 UNCATALOGED +
  8 MISSING-INFO; zero DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED.
- All 153 unique names re-verified present verbatim in the
  classification report's verdict table — 0 unclassified.
- CRD pair sha256 re-verified on all 4 CRD hosts: crd-apply-wallpaper.sh
  c855db6c736b + crd-host-overlay.py 0ce4e4220333 — unchanged since
  the 10xx rotation, installed==repo.
- tony-dell fleet apply leg ran 12:11:25→12:15:38 then rc=1 — see
  infra note.

## Result

**Delta: +0 new names, +0 host-findings, +0 resolved, 0 unclassified,
0 UNJUDGED, 0 actionable — stable at the post-cleanup baseline for a
third consecutive wave.** 153 unique names / 233 host-findings across
8 hosts, identical to the 10xx and 08xx passes. Only MISSING-INFOs
anywhere: emergency-watchdog.py on all 7 POSIX hosts (by-design
digest-only absence) and staleness-sentinel.sh on tony-omen
(needs_decision verdict unchanged, file still absent).

Routing: appended `reaudit_delta_2026-12-24-12xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only per
card spec.

## Infra note

- tony-dell fleet pass FAILED AGAIN — **10th consecutive**, back to
  exit-code mode: apply leg (deploy-runner-tools.yml over all 7
  remote hosts) ran 12:11:25→12:15:38 (~4min) then rc=1 — matching
  the ~4-10min exit-code mode of failures 1-8, NOT the 9th wave's
  15-min TimeoutStartSec hang on con01. fleet-apply.txt under
  /tmp/runner-converge-3971624/ was cleaned before capture, so the
  failing host/task is unrecoverable; job-runs.jsonl records only
  rc=1/service_result=exit-code. Evidence comms posted on
  timer-alert-tony-dell-runner-tools-converge (OPS-3180,
  backlog/high).
- idc02 local converge ran clean this wave (rc=0) — first local-pass
  coverage since 08xx; the verbatim re-run was not needed locally.
- mn01/idc03/tony-omen remain without local ansible (encrypted
  host_vars) — verbatim re-runs are their only audit coverage while
  fleet apply keeps failing before the audit leg.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  — appended `reaudit_delta_2026-12-24-12xx`.
- `dispatch-outcome-20261224-120855-report-only-findings-from-audi.md`
  — this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json`
  on tony-dell (12:07:31), tony-macbook (12:08:21), con01 (12:08:51),
  idc02 (12:10:15). Verbatim re-run outputs at `/tmp/rt-gaps-1208/`
  on idc02 (out-{mn01,idc03,tony-omen}.txt); remote staging reused
  /tmp/rt-gaps-1007/ (catalog byte-identical).
- `ssh con01 'journalctl --user -u runner-tools-converge.service
  --since "2026-12-24 12:05"'` — self-converge rc=0, fp
  9f6b961eaaa2eec7 deduped on both legs.
- `journalctl --user -u runner-tools-converge.service --since
  "2026-12-24 12:05"` on idc02 — local pass rc=0 12:10:19.
- `ssh tony-dell 'journalctl --user -u runner-tools-converge.service
  --since "2026-12-24 12:07"'` — fleet check OK / apply rc=1 12:15:38.
- Card comms carry the delta summary; OPS-3180 carries the 10th
  failure evidence.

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
    note: "stale spec fp (16:08 con01 wave); con01 reproduced it exactly again at 12:08/12:09 — this run covered the fresh 12:0x wave on all 8 hosts"

lessons:
  - "The fleet apply failure mode alternates: exit-code rc=1 in ~4-10min (failures 1-8, 10) vs the 9th wave's 15-min TimeoutStartSec hang on con01 — a fast rc=1 does NOT mean the con01 stall is fixed; fleet-apply.txt is cleaned before a dispatch can read it, so journal timestamps are the only surviving evidence."
  - "idc02's local converge pass runs even during an active dispatch on some waves (12xx rc=0) but skips on others (10xx 'all targets busy') — always check the audit JSON 'at' timestamp before assuming a verbatim re-run is needed."
  - "The converge findings poster emits 'catalog-gap findings fp=' comments per host wave even when comment_deduped:true on the verify leg — a posted fp= comment is not proof of a new fingerprint; compare the fp value itself."
  - "Reusing a prior wave's /tmp/rt-gaps-*/ staging on remote hosts is safe when the regenerated catalog.json is byte-identical — verify with cmp before skipping the re-upload."
