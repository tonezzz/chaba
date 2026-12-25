# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, nineteenth dispatch)

## What this run was

Nineteenth dispatch on the same card — claimed on tony-omen ~22:10,
first dispatch since the 08xx wave; covers the whole 10xx->22xx gap.
Two structural events this window: the fleet rebooted tonight
(~19:2x-19:3x all 7 Linux hosts) and runner-tools-converge gained a
drift-gated apply, so clean waves no longer refresh audit JSONs.

## What I did

- Fetched the four self audit JSONs (~22:12): tony-dell local
  18:05:57 (67 — last drift wave; 20:0x/22:0x checks were clean and
  skipped audit by design), idc02 18:08:55 (35), tony-macbook
  18:08:48 (17), con01 18:09:31 (10).
- Regenerated `--audit-context` from this worktree: catalog moved
  since 08xx — manifest now **12 tools / 67 deploys / 5 external**
  (commits 14c3d0d7c6e, f78e038f41d, 4e6535dd6f2, 53668fbaaaa; the
  last added the kk-mac-gdrive-backup pair at 18:59).
- Ran verbatim audit-block re-runs (~22:14-22:16) on ALL 7 reachable
  hosts with the fresh catalog, staged `/tmp/rt-gaps-2210/`
  (audit_block.py + catalog.json + out-*.txt + verbatim-findings.json
  on tony-omen). idc03/mn01/tony-omen are ansible-less — verbatim is
  their only coverage.
- Name-set diffs: idc02/con01/tony-macbook **identical** to their
  self JSONs; tony-dell differs by exactly the catalog change
  (-kk-mac-gdrive-backup-trigger.sh, now a declared deploy judging
  OK) + two post-18:05 installs.
- Fingerprints (runner-drift-rearm `_fingerprint`, sha256[:16]):
  - con01 → **fp=9f6b961eaaa2eec7 — exactly the spec fingerprint**
  - idc02 `7695600580746dc8`, tony-macbook `7e8a4d6424e44c84` —
    unchanged (byte-identical findings)
  - tony-dell `e830650be41211ef` (68 findings, was cfa780f67c1fed92)
  - combined 7-host `1b8a3ecc0ee0e10d` over 238 findings
- Investigated the 18:0x fleet failure: apply hit the 15min unit
  timeout at 18:20:25 mid-apply (status=15/TERM) — same mode the
  new drift-gate avoids on clean waves; drift was real so it ran.
- Confirmed the fleet reboot: `~/logs/fleet-reboot-*.log` on tony-dell
  shows "ALL REMOTE REBOOTS DONE 19:29:08"; tony-dell uptime 2:44 at
  22:16 (~19:32 boot). chaba-phone unreachable (:8022 timeout via
  dell hop; last verified empty 08:3x; phones excluded from the
  reboot loop by design).
- Appended `reaudit_delta_2026-12-25-22xx` to
  `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  (YAML re-validated).

## Result

**+3 names / +3 host-findings vs the 155/235 baseline — all on
tony-dell, all post-18:05 installs, all judged this wave:**

- `os-update-run.sh` (09:50) — **needs_decision, recommend REMOVE**:
  thin wrapper duplicating canonical `scripts/ansible-run.sh
  playbooks/os-update.yml` (bypasses ANSIBLE_CONFIG pinning + run
  ledger); no unit/cron/ansible refs.
- `fleet-reboot.sh` + `dell-reboot-after-fleet.sh` (19:19) —
  **remove_candidates**: spent one-shots for the COMPLETED fleet
  reboot; fleet-reboot.sh bakes in `reboot_approved=true` (loaded
  gun). Governed path: `ansible-run.sh playbooks/host-reboot.yml
  -e reboot_approved=true --limit <h>`.
- `kk-mac-gdrive-backup-trigger.sh` — **resolved-by-catalog**:
  manifest commit 53668fbaaaa (18:59) added it as a required deploy
  (ansible:kk-mac-gdrive-backup.yml, hosts=[tony-dell]); installed
  == repo (c6e8501f4f0d); kk-mac-gdrive-backup.timer live.

Totals: **158 unique names / 238 host-findings**, 0 unclassified, 0
UNJUDGED, 0 actionable (zero DRIFT/MISSING-DEST/DRIFT-INFO in any
audit). Per-host: dell 68, omen 85, idc02 35, macbook 17, idc03 15,
con01 10, mn01 8, phone 0 (unreachable). Report-only: no manifest or
host mutations.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  — appended `reaudit_delta_2026-12-25-22xx`.
- `dispatch-outcome-20261225-221026-report-only-findings-from-audi.md`
  — this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fingerprint reproduction (con01):
  `python3 -c "import json,hashlib; f=json.load(open('$HOME/.local/state/chaba/runner-tooling-audit.json'))['findings']; flat=sorted(f'{h}:{x}' for h,xs in f.items() for x in xs); print(hashlib.sha256('|'.join(flat).encode()).hexdigest()[:16])"` on con01 → `9f6b961eaaa2eec7`
- Verbatim artifacts: `/tmp/rt-gaps-2210/` on tony-omen (out-*.txt,
  catalog.json, audit_block.py, verbatim-findings.json, self-*.json);
  same dir staged on all 6 remote hosts.
- Fleet reboot evidence: `ssh tony-dell 'tail -3 ~/logs/fleet-reboot-*.log; uptime'`
- Fleet timeout evidence: `ssh tony-dell 'journalctl --user -u
  runner-tools-converge.service --since "2026-12-25 18:04" --until
  "2026-12-25 18:25"'` → apply killed status=15/TERM 18:20:25.
- Drift-gate: `scripts/devin/runner-tools-converge.sh` lines ~180-187
  ("check clean — no drift, skipping apply/audit").
- Card comms carry this run's progress + DONE lines.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "158 unique names; +3 new this wave all judged (os-update-run.sh needs_decision-recommend-remove, fleet-reboot.sh+dell-reboot-after-fleet.sh remove_candidates, kk-mac-gdrive-backup-trigger.sh resolved-by-catalog); 0 unclassified remain"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings beyond the verdicted by-design/needs_decision entries; 0 UNJUDGED; 0 DRIFT/MISSING-DEST actionable tokens in any verbatim audit; manifest now 12 tools/67 deploys (kk-mac pair added 18:59)"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens across all 7 verbatim audits (226 UNCATALOGED + 8 MISSING-INFO + OK/DEPLOYS-CHECKED)"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations; remove_candidates are recommendations for operator hands"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "recomputed independently from con01's fresh 18:09:31 self JSON and verbatim re-run — reproduces exactly"

lessons:
  - "runner-tools-converge's new drift-gate (2026-12-25) skips apply+audit+re-audit on check-clean waves — audit JSONs now only refresh when drift exists; on clean waves verbatim audit-block re-runs are the ONLY fresh coverage (20:0x/22:0x wrote nothing)."
  - "The fleet rebooted 2026-12-25 ~19:2x-19:3x via one-shot scripts fleet-reboot.sh + dell-reboot-after-fleet.sh on tony-dell — spent scripts with reboot_approved=true baked in; they now surface as UNCATALOGED remove_candidates."
  - "Manifest/catalog can change mid-gap between dispatches — regenerate --audit-context fresh each wave; kk-mac-gdrive-backup-trigger.sh went UNCATALOGED->declared-OK purely via commit 53668fbaaaa."
  - "tony-dell's audit JSON alternates single-host (local) vs multi-host (fleet) and is now stale-by-design between drift waves — check `at` + host keys before trusting it as current state."
  - "chaba-phone stays excluded from fleet-reboot loops (phones group) and its Termux sshd only answers while unfrozen — unreachable again this wave; last-verified-empty 08:3x stands."
