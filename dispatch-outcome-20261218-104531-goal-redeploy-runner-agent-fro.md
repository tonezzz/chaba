# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt: tony-macbook re-run)

## Task
Redeploy runner-agent from repository to idc02 via scp and resume timer
investigation for `ada-ocb-eval.service`.

## Result — verified, no changes needed (no-op)

- **Deploy check:** `md5sum` of `scripts/board/runner-agent.py` in this
  worktree = `58c46f53f0122f4ac966fe448c90b743`; installed
  `~/.local/bin/runner-agent` on idc02 = same md5. Already in sync —
  redeployed by the 09:45 idc02 dispatch and re-verified at 10:37 by the
  tony-omen dispatch. No drift.
- **Journal investigation:** `journalctl --user -u ada-ocb-eval.service`
  on idc02 shows the 00:21 and 06:20 runs both score 9/10 and exit 1.
  The only FAIL is `ssot-host-spec-tony-macbook` — the bridge answer is
  missing tokens `100.77.76`, `Ubuntu`, `MacBookPro13`. The eval's own
  MDDB publish also gets `Connection refused`.
- **Root cause (confirmed live):** `ada_ssot_get` reads SSOT via MDDB CMS
  on idc03:11027, which currently returns `503 warming_up /
  "opening database"` — the 74G `mddb.db` `-compact-db` run started
  ~10:30 is still in progress. The failing eval case depends on that CMS
  read, so the FAIL is environmental, not a runner-agent defect. Prior
  dispatch (09:45) showed a manual `--dry-run` scoring 10/10 once CMS was
  reachable.
- **Follow-up already filed:** card `ada-ocb-eval-flake-ssot-cms` (per
  10:37 comms) covers making ocb-eval retry/degrade on transient CMS
  unavailability — the right fix lives in ada-voice, not chaba.
- Next scheduled run ~12:23 +07; will likely still fail until the CMS
  compact/restart finishes. That is expected, not a new defect.

## Deliverables
- No repo changes required; only this outcome doc.
- Card comms updated with verification evidence.

## How to verify
- `md5sum scripts/board/runner-agent.py` vs
  `ssh idc02 'md5sum ~/.local/bin/runner-agent'` — must match.
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today'`
- `curl http://idc03.taila0626a.ts.net:11027/v1/health` — should return
  healthy once mddb-cms finishes compaction; eval should return to 10/10.

## Lessons
- timer-alert cards re-queue the same stale spec (runner-agent redeploy)
  while the real defect is eval fixture/tool rot in a DIFFERENT repo
  (ada-voice) — check which repo owns the failing artifact before
  scoping.
- When `ada-ocb-eval` fails only on `ssot-host-spec-*` cases plus MDDB
  publish refused, check `idc03:11027/v1/health` first — a `warming_up`
  status means mddb-cms is mid-compact and the failure is environmental.
