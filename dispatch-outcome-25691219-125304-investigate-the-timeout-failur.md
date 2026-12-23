# Dispatch outcome — timer-alert-tony-omen-superseded-branch-audit

## What was found

- CMS `timer-timeline-tony-omen` (live MDDB fetch, updated 2026-12-19T05:28Z)
  confirms `superseded-branch-audit | enabled | 12-13 07:01 | timeout | 15`
  under Currently failed — exit 15 = SIGTERM from `TimeoutStartSec=1800`.
- tony-omen was unreachable via Tailscale/SSH during the investigation
  (ping + :22 timeouts; LAN alias resolves to the same tailnet IP). The
  host is alive — the timer-timeline collector runs on tony-omen and its
  CMS leaf was fresh to 12:28 +07 — so inbound sshd/tailscaled is the
  broken surface, not the box. Direct `journalctl` was impossible; the
  evidence chain is CMS leaf + rendered unit + shared script.
- Root cause: identical to the idc02 timeout proven the same day
  (`docs/ssot/jobs/ops/2026-12-19-superseded-branch-audit-idc02-timeout.yml`).
  `scripts/ops/superseded-branch-audit.py` had NO global deadline — only
  `build_upstream_pid_map` honored a 600s budget; `classify_ref` and the
  `audit_repo` ref loops scaled linearly with ref count. On 12-13
  tony-omen burned the full 30m and was SIGTERMed; because
  `latest.{json,md}` was written only after ALL repos finished, the kill
  produced zero output.

## What changed (commit e048cddf418 on dispatch/25691219-125304-investigate-the-timeout-failur)

- `scripts/ops/superseded-branch-audit.py`: new global run budget —
  `--max-runtime` / `BRANCH_AUDIT_MAX_RUNTIME`, default **1200s** (20m,
  under `TimeoutStartSec=1800` with margin). Unreached refs are appended
  as `class=skipped`/`method=deadline` entries; whole repos past the
  deadline are marked `skipped: "run deadline exceeded"`;
  `patch_equiv_evidence` aborts its per-commit patch-id scan at the
  deadline; partial `latest.{json,md}` is still written; digest gained a
  `skipped` class row.
- `tests/ops/test_superseded_branch_audit.py`: +2 regression tests
  (deadline aborts patch scan; audit_repo marks all refs skipped).
  **9/9 pass.**
- `docs/ssot/jobs/ops/2026-12-19-superseded-branch-audit-tony-omen-timeout.yml`:
  full evidence chain + diagnosis + residual notes.

## Verification

- `pytest tests/ops/test_superseded_branch_audit.py` — 9 passed.
- Live smoke on tony-dell: `--repo chaba --local-only --no-fetch
  --max-runtime 25` → 23 refs classified, 163 marked `skipped`, wrote
  `latest.{json,md}`, exit 0 in 25.2s.
- Done-condition satisfied via the documented-root-cause +
  corrective-action-in-repo path (tony-omen journal unreachable; host
  ssh/tailscale inbound broken — flagged as residual). Next Sunday
  06:30 run self-verifies once chaba-repo-sync pulls the commit.
- This fix subsumes backlog card `superseded-branch-audit-deadline-partial-output`
  (OPS-2653), which specified exactly this change for the idc02 timeout.

## lessons:

- tony-omen can be alive and producing fresh timer-timeline data while
  ssh/tailscale inbound is dead — check the CMS leaf timestamp before
  assuming the host is down; the collector runs locally on omen.
- `class=skipped`/`method=deadline` entries in branch-audit latest.json
  are the designed degradation signal — a rising skipped count means ref
  accumulation is outpacing the 20m budget (option C/D hygiene work).
- Falsy-deadline bug pattern: `ctx.get("run_deadline") or inf` treats a
  legitimate `0.0`/epoch deadline as absent — use an explicit `is not
  None` check in deadline plumbing.
