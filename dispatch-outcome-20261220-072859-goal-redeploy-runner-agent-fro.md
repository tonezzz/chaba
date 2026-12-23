# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 1, tony-omen)

## What was done

1. **runner-agent redeploy (done-condition 1):**
   `scp scripts/board/runner-agent.py idc02:~/.local/bin/runner-agent`
   re-run; installed md5 `b44d3959ef9975516ff61c1d54d5b522` == repo HEAD.
   (The file had already self-updated on idc02 at 03:35 today — the scp
   confirms zero drift.)

2. **Journal investigation (done-condition 2):**
   `journalctl --user -u ada-ocb-eval.service` on idc02 shows:
   - 2026-12-19 runs (06:22, 12:24, 18:23): all PASS, score 10/10, rc=0.
   - 2026-12-20 00:22 and 06:22: FAIL 9/10 — sole failing case
     `card-context-pack` (answer missing `pack_markdown`, `ADA-1837`,
     `mutations_performed`) plus MDDB publish errors (HTTP 404, then
     TimeoutError). rc=1 both times.

3. **Root cause identified — mddb-cms wedge on idc03:**
   - `http://100.102.134.91:11027/health` accepts TCP but never returns
     HTTP — times out even from localhost on idc03 (curl rc=28).
   - `ada_ssot_get` on idc02 times out consistently (2/2 probes, ~6s).
   - `ada-ocb-eval.py --dry-run` on idc02 at 07:30: `card-context-pack`
     PASS (board-api healthy, 94ms) but `ssot-host-spec-tony-macbook`
     FAIL on the same CMS timeout — score 9/10. The failing case rotates
     with whichever tool path hits the wedged CMS.
   - `mddb-cms-wedge-watchdog` on idc03 detects the wedge every ~2min
     but exits rc=1 — gated auto-restart is not remediating
     (job-chronic-mddb-cms-wedge-watchdog-idc03, review, consec=38).

4. **Key finding — fix exists but isn't live:** ada-voice commit
   `5055f33` (card `ada-ocb-eval-flake-ssot-cases-fail-while-b7b456`,
   done 2026-12-19) adds retry/degraded-not-fail for transient CMS
   refusals, but it is only on ada-voice origin dispatch branch
   `dispatch/20261219-131111-...`; ada-voice main is still `435ef40`
   (idc02 bridge reports `git-435ef40`). merge-sweep reconcile into
   ada-voice main is the pending delivery step.

## Result

Both spec done-conditions satisfied. No chaba code change needed — the
card spec is a stale re-queue; the real defects are (a) mddb-cms wedged
on idc03 and (b) the ada-voice resilience fix awaiting merge to main.
Both already have tracking cards. Trail:
`docs/ssot/jobs/infrastructure/2026-12-20-ada-ocb-eval-mddb-cms-wedge-recurrence.yml`.

## How to verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` →
  `b44d3959ef9975516ff61c1d54d5b522`
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today'`
- `ssh idc03 'curl -m 8 http://127.0.0.1:11027/health'` → currently
  times out (wedged); when it returns 200 the eval should go 10/10
  again even before the ada-voice fix lands.

## spec_coverage

- item: "Redeploy runner-agent from repository to idc02 via scp"
  status: done
  note: scp re-run; installed md5 b44d3959… == repo scripts/board/runner-agent.py
- item: "Resume/investigate timer for ada-ocb-eval.service on idc02"
  status: done
  note: journal reviewed; root cause = idc03 mddb-cms :11027 wedge; live probes + dry-run confirm

## lessons

- timer-alert-idc02-ada-ocb-eval keeps re-queuing the stale runner-agent
  spec; the recurring failure is mddb-cms :11027 wedging on idc03 —
  check `curl -m8 http://100.102.134.91:11027/health` from idc02 first.
- mddb-cms-wedge-watchdog detects the wedge every ~2min but exits rc=1
  without remediating — its gated auto-restart is not firing; the wedge
  persists for hours.
- ada-voice fixes verified on a dispatch branch do NOT reach idc02's
  live checkout until merge-sweep reconciles into ada-voice main —
  check `bridge.version` (git-<sha>) in eval output vs main before
  assuming a fix is live.
- eval "answer missing X" fails with truncated reasons hide trailing
  fails (ok=false, elapsed>budget); reproduce the single tool call via
  scripts/ocb-eval.py's _load_bridge/_tool to see the real error doc.
