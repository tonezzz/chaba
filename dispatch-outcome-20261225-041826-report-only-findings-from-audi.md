# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, fifteenth dispatch)

## What this run was

Fifteenth dispatch on the same card. Dispatches 1–14 produced the
full classification plus fourteen delta passes; the card
auto-closes each time and Tony re-spawns from the report page.
This run took the **04:18 manual re-spawn on mn01** covering the
~04:0x converge wave — the first wave with full fleet coverage
since the 02xx pass.

## What I did

- Read the live card + merged classification report (155-name
  verdict table + fourteen prior `reaudit_delta_*` sections).
- Regenerated `--audit-context`: **catalog unchanged** since
  `152b4ea3c2a` (the 14xx dispatch_repos pin rotation) — 10 tools /
  66 deploys / 5 external; manifest still 66 deploys entries (no
  CRD/ollama-l7 entries yet — OPS-3185 apply still pending).
- Fresh per-host audit JSONs from the ~04:0x converge wave:
  tony-dell local 04:10:19 (**65**, single-host — written before
  the fleet apply), then the **fleet report 04:21:42** covering
  SIX remote hosts (con01 10, idc02 35, idc03 15, mn01 8,
  tony-macbook 17, tony-omen 85), plus self-written idc02
  04:05:53 (35), tony-macbook 04:05:35 (17), con01 04:08:48 (10).
- Verbatim audit-block re-runs ~04:19–04:22 staged at
  `/tmp/rt-gaps-0418/` (block extracted verbatim from
  `ansible/playbooks/audit-runner-tools.yml`,
  `inventory_hostname` substituted, fresh catalog.json): mn01
  local, idc03 + tony-omen + tony-dell via ssh.
- **Cross-checks (4 independent comparisons, all agree):**
  verbatim outputs on mn01/idc03/tony-omen name-set IDENTICAL to
  the same hosts' sections in tony-dell's fleet JSON; fleet
  sections on idc02/macbook/con01 identical to their self JSONs;
  tony-dell's 04:10:19 local JSON identical to its verbatim re-run.
- Name-set diffs vs saved 02xx artifacts (`/tmp/rt-gaps-0254/`):
  **EMPTY on every host** — per-name extraction/diff, not counts.
- Token histogram: 227 UNCATALOGED + 8 MISSING-INFO
  (emergency-watchdog.py ×7 + staleness-sentinel.sh on omen);
  zero DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED.
- chaba-phone: ssh :8022 timed out again; absent from the fleet
  converge host list since 18:11 on 12-24 — unreachable (last
  verified `~/.local/bin` EMPTY, 7+ waves).
- CRD pair sha256 re-verified on all 4 CRD hosts:
  crd-apply-wallpaper.sh `c855db6c736b` + crd-host-overlay.py
  `0ce4e4220333` — unchanged, installed==repo everywhere.

## Result

**Delta vs 02xx baseline: +0 new names, +0 host-findings, +0
resolved — 155 unique names / 235 host-findings across 7
reachable hosts, IDENTICAL (second consecutive stable wave at the
post-02xx baseline).** 0 unclassified / 0 UNJUDGED / 0 actionable.

Infra notes:

- tony-dell runner-tools-converge fleet pass extended its clean
  streak to **FIVE consecutive rc=0 cycles** (20:15, 22:12, 00:10,
  02:18, **04:21:46**). This wave's fleet leg covered SIX remote
  hosts — broadest since recovery: idc02 rejoined (no active
  dispatch there) and mn01 was inside the reachable-hosts check
  (04:10:57) before this session's claim registered.
- Fleet-posted gaps fingerprint this wave:
  `0b4dd37b8a3a99b5` at 04:21:33 (comment_deduped=false → posted
  to the card). The fp differs from the spec's
  `9f6b961eaaa2eec7` purely because the fleet fp covers whatever
  host subset the audit leg reached (6 hosts this wave vs 5 at
  02xx) — the known host-subset effect, NOT a finding change.
  con01's self-run findings are byte-identical so its
  single-host fp still reproduces `9f6b961eaaa2eec7`.
- tony-dell's local pass ran normally at 04:10:19 — no
  active-dispatch skip this wave (last wave's skip was transient).
- Routing: appended `reaudit_delta_2026-12-25-04xx` to
  `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  (YAML re-validated). No manifest or host mutations — report-only
  per card spec. OPS-3185 apply pass still has THREE byte-verified
  declare_leaf entries ready (crd-apply-wallpaper.sh,
  crd-host-overlay.py, ollama-l7-proxy.py).

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  — appended `reaudit_delta_2026-12-25-04xx`.
- `dispatch-outcome-20261225-041826-report-only-findings-from-audi.md`
  — this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json`
  on tony-dell (04:21:42 fleet report, 6 host keys), idc02
  (04:05:53), tony-macbook (04:05:35), con01 (04:08:48). Verbatim
  re-run outputs + catalog at `/tmp/rt-gaps-0418/` on mn01; same
  staging scp'd to idc03/tony-omen/tony-dell (`out-*.txt`,
  `audit-*.py`, `catalog.json`). Prior-wave baseline preserved at
  `/tmp/rt-gaps-0254/`.
- `ssh tony-dell 'journalctl --user -u runner-tools-converge.service
  --since "2026-12-25 04:00"'` — fleet apply 04:16:10 → audit
  04:21:19 → re-audit 04:21:33 → done rc=0 04:21:46.
- Card comms carry the wave's fp post (0b4dd37b8a3a99b5) and this
  run's DONE summary.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "155 unique names; +0 new this wave — every name carries a verdict in the classification report; 0 unclassified remain"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings beyond the verdicted by-design/needs_decision entries; 0 UNJUDGED"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit (227 UNCATALOGED + 8 MISSING-INFO only)"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "spec fp still literally current for con01's self-run (findings byte-identical); fleet-posted fp 0b4dd37b8a3a99b5 differs only by audited host subset — verified, not a finding delta"

lessons:
  - "The fleet audit JSON on tony-dell is written TWICE per wave: the local pass first (single-host key), then the fleet leg overwrites it with the multi-host report minutes later — fetch AFTER the fleet re-audit or you get the local-only snapshot (this wave: 04:10:19 local vs 04:21:42 fleet, ~11min apart)."
  - "Fleet-leg host coverage varies per wave by design: active-dispatch guards exclude busy hosts and the reachable check runs before late claims register — a host can be audited by fleet AND verbatim in the same wave; always cross-check both paths."
  - "mn01 running a dispatch does NOT exclude it from tony-dell's fleet leg if the reachable-hosts check fires before the claim registers — expect mn01 to appear in fleet JSONs even while a dispatch runs here."
  - "chaba-phone has now been absent from the converge fleet list AND unreachable on :8022 for 10+ hours (since ~18:11 on 12-24) — treat as offline; its last-verified ~/.local/bin EMPTY stands as the coverage evidence."
