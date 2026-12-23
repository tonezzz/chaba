# Dispatch outcome — investigate superseded-branch-audit timeout on idc02

Card: timer-alert-idc02-superseded-branch-audit (ref AUD-2246)
Date: 2026-12-19

## Root cause (documented — done-condition met)

**Throughput-vs-timeout mismatch, not a hang or data loss.**

- The 2026-12-13 run (timer fired 06:32:52 +07) was killed by systemd at
  07:02:54 with `Result: timeout` after **25m39s of CPU** — it was
  actively computing when `TimeoutStartSec=1800` (job `timeout: 30m`)
  SIGTERMed it.
- `scripts/ops/superseded-branch-audit.py` classifies every non-ancestor
  local branch, every `origin/*` head, and every detached
  `dispatch-wt-*` worktree across the repo whitelist. On idc02 — the
  dispatch executor — chaba alone has **~2,500 refs**: 803 local
  branches (536 `dispatch/*`, 179 `shadow/*`), ~1,711 origin heads
  (1,496 `dispatch/*`), 456 remote + 128 local refs not ancestor of
  `origin/master`, plus worktrees. Peer hosts completed the same job
  with 532–829 *total* refs.
- Measured per-ref cost on idc02: `git merge-base --is-ancestor` ≈0.77s,
  `git merge-tree --write-tree` ≈0.84s; unmerged refs additionally run
  per-commit `git show` + `git patch-id` scans (up to 200 commits each).
  ~600 full-path refs × ~1–4s blows the 30m budget; the ~1,900 ancestry
  refs each still cost ~4 git subprocess calls.
- **Structural gap:** only `build_upstream_pid_map` honors a deadline
  (600s/repo). `classify_ref`/`audit_repo` have none — runtime scales
  linearly with ref count.
- **All-or-nothing output:** `latest.{json,md}` is written only after
  all repos finish. `reports/branch-audit/` on idc02 is empty — the kill
  produced zero report, so `emit_metrics` had nothing.
- Aggravator: `~/.local/share/devin-dispatch/repos.conf` is missing on
  idc02 → bundled fallback audits ada-voice twice (`ada-pi` alias) and
  adds gods-eye-view.
- Journald for the 12-13 run is unrecoverable (idc02 rebooted 12-17;
  user journal non-persistent). Evidence: systemctl state, CMS
  `timer-timeline-idc02` (still lists `timeout | 15`), repo state, and
  live probes — all consistent.

## What changed

- `docs/ssot/jobs/ops/2026-12-19-superseded-branch-audit-idc02-timeout.yml`
  — full investigation writeup (verified evidence, diagnosis, options).
  Committed on `dispatch/20261219-120412-investigate-the-timeout-failur`.
- Card comms: root cause posted; follow-up fix carded as
  **OPS-2653** (`superseded-branch-audit-deadline-partial-output`,
  backlog, high) — add global deadline + partial output, optional
  timeout bump 30m→60m.

## How to verify

- `systemctl --user status superseded-branch-audit.service` on idc02 →
  failed (Result: timeout), CPU 25m39s, last trigger 12-13.
- CMS `timer-timeline-idc02` still shows `timeout | 15`; next fire
  Sun 2026-12-20 06:32 +07 — expect recurrence without OPS-2653.
- Ref counts: `git -C ~/CascadeProjects/chaba for-each-ref
  refs/remotes/origin/ | wc -l` on idc02 (~1,711).

lessons:
- superseded-branch-audit.py has no global deadline — only the upstream
  pid-map build is bounded; per-ref classify cost ~1-4s makes runtime
  O(refs) with no ceiling vs TimeoutStartSec.
- The audit writes latest.{json,md} only after ALL repos finish —
  any timeout yields zero output; partial-write/deadline is the fix.
- idc02's chaba checkout accumulates dispatch/* refs (803 local + ~1.7k
  remote heads); peer hosts audit 532-829 total refs and finish fine.
- User journald on idc02 does not persist across reboots — investigate
  timer-alert cards quickly or the journal evidence is gone.
- repos.conf missing on idc02 → bundled fallback double-audits
  ada-voice via the legacy ada-pi alias.
