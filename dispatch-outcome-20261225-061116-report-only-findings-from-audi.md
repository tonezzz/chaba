# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, seventeenth dispatch)

## What this run was

Seventeenth dispatch on the same card. A sibling dispatch
(`devin-task-20261225-060710-report-only-findings-from-audi`) claimed
the card 4 minutes before this session (061116) and is live on the same
host (idc02) running the full 06xx wave analysis — verbatim audit-block
re-runs on the ansible-less hosts already staged under
`/tmp/rt-gaps-0607/`. This run is therefore an **independent
verification pass** over the same ~06:0x/06:2x converge wave, not a
second full analysis. To avoid a merge collision on the shared
classification report (both sessions would append at EOF), this run
deliberately does NOT edit
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
— the sibling's `reaudit_delta_2026-12-25-06xx` append is the wave's
durable report entry; this outcome doc carries the independent
verification trail.

## What I did

- Fetched live per-host audit JSONs (`~/.local/state/chaba/
  runner-tooling-audit.json`) at ~06:12-06:25 +0700:
  - Self JSONs: idc02 06:06:08 (35), tony-macbook 06:06:36 (17),
    con01 06:10:14 (10), tony-dell local 06:09:48 (65).
  - tony-dell fleet JSON landed 06:20:25 covering FIVE remotes
    (con01 10, idc03 15, mn01 8, tony-macbook 17, tony-omen 85) —
    **idc02 absent from the fleet leg** because two devin-task units
    were active on it (this session + the sibling), so
    runner-tools-converge's busy-host exclusion dropped it from the
    fleet `--limit`. idc02's own self JSON covers it instead.
  - idc03/mn01/tony-omen carry no self JSONs (ansible-less — expected);
    their findings live inside the fleet report. Cross-checked against
    the sibling's fresh verbatim audit-block re-runs staged at
    `/tmp/rt-gaps-0607/out-{idc03,mn01,tony-omen,tony-dell}.txt` — all
    name-set IDENTICAL to the 04xx baseline sections.
  - chaba-phone still unreachable: ssh :22 refused, :8022 timeout
    (offline since ~18:11 on 12-24; last-verified `~/.local/bin`
    EMPTY stands as coverage).
- Diffed name-sets (per-name, not counts) vs the saved 04xx baseline
  artifacts (`/tmp/rt-gaps-0607/baseline-04xx/`, the 04xx wave's JSONs):
  every host +0 new / +0 resolved.
- Recomputed fingerprints with the `runner-drift-rearm.py`
  `_fingerprint` algorithm (sha256[:16] over sorted `host:token name`
  lines):
  - con01 self findings → **fp=9f6b961eaaa2eec7** — exactly the spec
    fingerprint; still literally current.
  - tony-macbook self → fp=7e8a4d6424e44c84 (same fp posted 18:07/22:12
    on 12-24); idc02 self → fp=7695600580746dc8 (same as 12xx wave);
    tony-dell local → fp=cfa780f67c1fed92 (same as 16:09 on 12-24).
  - Fleet leg fp over its 5-host subset = 17dcfc20ae3fa145 (host-subset
    fingerprint — idc02's exclusion is the only difference vs the 04xx
    6-host fleet; underlying name sets byte-identical).
- Cross-checks: fleet sections == self JSONs for con01 and
  tony-macbook (both legs fresh this wave, identical sets); sibling's
  independently fetched self JSONs identical to mine on all 4 hosts.
- Confirmed `scripts/devin/runner-tooling.manifest.json` unchanged
  since `152b4ea3c2a` — still 66 deploys / 10 tools; the three
  byte-verified declare_leaf candidates (crd-apply-wallpaper.sh,
  crd-host-overlay.py, ollama-l7-proxy.py) remain absent pending the
  OPS-3185 apply pass. Sibling's audit-context catalog.json is
  byte-identical (md5 46e7bf33…) to the 14xx wave's — same manifest
  state.

## Result

**Zero delta vs `reaudit_delta_2026-12-25-04xx`** — third consecutive
stable wave at the post-02xx baseline. Merged unique-host view:

- 235 host-findings / **155 unique names** — identical to 04xx.
- Token histogram: **227 UNCATALOGED + 8 MISSING-INFO** — identical.
  The 8 MISSING-INFO are exactly the verdicted set: emergency-watchdog.py
  on all 7 reachable POSIX hosts (by-design digest-only absence) +
  staleness-sentinel.sh on tony-omen (needs_decision, file still absent).
- **0 DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED** in any audit —
  no actionable deploy-registry drift, no unjudged entries.
- Per-host: tony-dell 65, tony-omen 85, idc02 35, tony-macbook 17,
  idc03 15, con01 10, mn01 8, chaba-phone 0 (unreachable).

Every current UNCATALOGED/MISSING-INFO name carries a verdict in the
classification report (+0 new names means nothing unclassified was
introduced). Report-only per card spec: no manifest or host mutations.

## Files changed

- `dispatch-outcome-20261225-061116-report-only-findings-from-audi.md`
  — this.
- (No repo report edit — see "What this run was"; sibling dispatch
  060710 owns the 06xx `reaudit_delta` append to the classification
  report.)

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fingerprint reproduction (con01):
  `python3 -c "import json,hashlib; f=json.load(open('$HOME/.local/state/chaba/runner-tooling-audit.json'))['findings']; flat=sorted(f'{h}:{x}' for h,xs in f.items() for x in xs); print(hashlib.sha256('|'.join(flat).encode()).hexdigest()[:16])"` → `9f6b961eaaa2eec7`
- Fleet JSON: `ssh tony-dell 'cat ~/.local/state/chaba/runner-tooling-audit.json'` → `at: 2026-12-25T06:20:25+0700`, keys con01/idc03/mn01/tony-macbook/tony-omen (idc02 excluded — active dispatches).
- Card comms carry this run's progress + DONE lines.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "155 unique names; +0 new this wave — every name carries a verdict in the classification report; 0 unclassified remain"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings beyond the verdicted by-design/needs_decision entries; 0 UNJUDGED; manifest unchanged since 152b4ea3c2a"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit (227 UNCATALOGED + 8 MISSING-INFO across 235 host-findings)"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "recomputed independently from con01's live 06:10:14 audit JSON — reproduces exactly"

lessons:
  - "Two dispatches for the same card can land minutes apart on one host — check `systemctl --user list-units | grep devin-task` before duplicating a fleet-wide audit; a same-wave independent verify is still a valid cheap deliverable, and skipping the shared report append avoids an EOF merge conflict with the sibling."
  - "runner-tools-converge excludes hosts with an active devin-task-* unit from BOTH apply and audit — a host running a dispatch drops out of tony-dell's fleet leg that wave (idc02 missing from the 06:20 fleet JSON) but its self-written JSON still covers it; don't read the missing key as drift."
  - "The spec fingerprint fp=<hex> is just runner-drift-rearm.py's _fingerprint (sha256[:16] over sorted 'host:token name' lines) — recompute it locally from ~/.local/state/chaba/runner-tooling-audit.json to prove currency without re-running audits."
  - "idc03/mn01/tony-omen never self-write runner-tooling-audit.json — they are ansible-less and only appear inside tony-dell's fleet report; verbatim audit-block re-runs are the cross-check when the fleet leg is delayed."
