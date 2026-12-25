# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, eighteenth dispatch)

## What this run was

Eighteenth dispatch on the same card. Manual re-spawn 08:07, claimed
by mn01 08:19, session started 08:20 — targeting the ~08:0x converge
wave. Unlike recent waves, **tony-dell's fleet leg FAILED at the apply
stage** (rc=1 at 08:22:05) so no multi-host fleet audit JSON was
written; coverage came from self-written JSONs plus verbatim
audit-block re-runs on every reachable host — a superset of the usual
coverage.

## What I did

- Fetched fresh self audit JSONs (~08:07-08:10 +0700): tony-dell
  local 08:08:42 (65), idc02 08:09:37 (35), tony-macbook 08:07:15
  (17), con01 08:09:56 (10, direct ssh — works from mn01 via tailnet).
- Regenerated the audit context (`tooling_catalog.py
  --audit-context`): catalog.json md5 `46e7bf33def45aec` —
  **byte-identical** to the 04xx wave's; manifest unchanged since
  `152b4ea3c2a` (10 tools / 66 deploys / 5 external).
- Ran verbatim audit-block re-runs (~08:25-08:40) on ALL 7 reachable
  hosts — mn01 local + idc03/tony-omen/tony-dell/con01/idc02/
  tony-macbook via ssh, staged under `/tmp/rt-gaps-0820/`. On the four
  self-writing hosts the verbatim name-sets are **identical** to their
  self JSONs (independent cross-check, all agree).
- chaba-phone is **back online**: tony-dell's 08:09 ansible ping
  reached it (first time since ~18:11 on 12-24) and a manual :8022 ssh
  via the tony-dell hop (`id_ed25519_phone_dell`) verified
  `~/.local/bin` EMPTY (0 entries) — coverage upgraded from
  unreachable to verified-empty.
- Diffed per-name sets vs the saved 04xx baseline
  (`/tmp/rt-gaps-0418/` on mn01): **+0 new / +0 resolved on every
  host** — 155 unique names / 235 host-findings identical to
  04xx/06xx (third consecutive stable wave).
- Token histogram: **227 UNCATALOGED + 8 MISSING-INFO**; zero DRIFT /
  MISSING-DEST / DRIFT-INFO / UNJUDGED in any audit — no actionable
  deploy-registry drift, no unjudged entries.
- Recomputed fingerprints (runner-drift-rearm `_fingerprint`,
  sha256[:16] over sorted `host:token name` lines):
  - con01 self JSON → **fp=9f6b961eaaa2eec7 — exactly the spec
    fingerprint**, still literally current.
  - idc02 `7695600580746dc8`, tony-macbook `7e8a4d6424e44c84`,
    tony-dell local `cfa780f67c1fed92` — all unchanged.
  - Combined 7-host findings → `783c710f968be382`.
- Investigated the fleet apply failure: journal shows check mode
  passed (08:09:15-08:14:28), apply failed ~7.5min in; the detailed
  `fleet-apply.txt` was under the unit's `$WORK` tmpdir and removed by
  the EXIT trap — failing host not recoverable post-hoc. mn01 was
  inside the apply limit (no active dispatch at the 08:09 busy-check;
  this session started 08:20). chaba-phone was reachable throughout —
  possible but unproven failure point. Next wave 10:05 retries;
  timer-sentinel expected to re-alert
  (`timer-alert-tony-dell-runner-tools-converge` auto-resolved
  12-24 20:32 after the recovery streak).
- Appended `reaudit_delta_2026-12-25-08xx` to
  `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  (YAML re-validated).

## Result

**Zero delta vs `reaudit_delta_2026-12-25-06xx`/`04xx`** — 155 unique
names / 235 host-findings, 0 unclassified, 0 UNJUDGED, 0 actionable.
Every current UNCATALOGED/MISSING-INFO name carries a verdict in the
classification report. Report-only per card spec: no manifest or host
mutations. The three byte-verified declare_leaf candidates
(crd-apply-wallpaper.sh, crd-host-overlay.py, ollama-l7-proxy.py)
remain pending the OPS-3185 apply pass.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  — appended `reaudit_delta_2026-12-25-08xx`.
- `dispatch-outcome-20261225-082026-report-only-findings-from-audi.md`
  — this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fingerprint reproduction (con01):
  `python3 -c "import json,hashlib; f=json.load(open('$HOME/.local/state/chaba/runner-tooling-audit.json'))['findings']; flat=sorted(f'{h}:{x}' for h,xs in f.items() for x in xs); print(hashlib.sha256('|'.join(flat).encode()).hexdigest()[:16])"` on con01 → `9f6b961eaaa2eec7`
- Fleet failure evidence: `ssh tony-dell 'journalctl --user -u
  runner-tools-converge.service --since "2026-12-25 08:00"'` → apply
  failed 08:22:05, rc=1; job-run rc=1 in
  `~/var/chaba/reports/job-runs.jsonl`.
- chaba-phone: `ssh tony-dell 'ssh -i ~/.ssh/id_ed25519_phone_dell -p
  8022 tony@100.92.65.6 "ls -A ~/.local/bin | wc -l"'` → 0.
- Verbatim artifacts: `/tmp/rt-gaps-0820/` on mn01 (self-*.json,
  out-*.txt, catalog.json, diffnames.py).
- Card comms carry this run's progress + DONE lines.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "155 unique names; +0 new this wave — every name carries a verdict in the classification report; 0 unclassified remain"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings beyond the verdicted by-design/needs_decision entries; 0 UNJUDGED; 0 DRIFT/MISSING-DEST actionable tokens in any verbatim audit; manifest unchanged since 152b4ea3c2a"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit (227 UNCATALOGED + 8 MISSING-INFO across 235 host-findings)"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "recomputed independently from con01's fresh 08:09:56 self JSON — reproduces exactly"

lessons:
  - "tony-dell's fleet leg can fail AFTER local pass + check mode succeed — apply runs ~7.5min then rc=1 with detail lost to the \$WORK tmpdir EXIT trap; when the fleet JSON is absent/stale, self JSONs + verbatim audit-block re-runs on every host still give full coverage (this wave covered all 7 + phone-verified-empty)."
  - "chaba-phone coverage upgraded: it was unfrozen during the 08:09 converge ping and answered :8022 via the tony-dell hop (id_ed25519_phone_dell) — 'offline since 12-24' was a freezer state, not death; re-check each wave."
  - "con01 IS directly ssh-able from mn01 by bare name (tailnet DNS + default key) despite not being in ~/.ssh/config — no need for the tony-dell hop."
  - "runner-tools-converge's busy-host exclusion checks devin-task-* BEFORE the dispatch claim registers — a host starting a dispatch mid-wave still gets included in that wave's fleet apply limit (mn01 was in the 08:09 limit, session started 08:20)."
  - "The audit JSON on tony-dell alternates single-host (local pass) -> multi-host (fleet leg) within one wave; a failed fleet apply leaves the single-host snapshot in place — check `at` + key count before assuming fleet coverage."
