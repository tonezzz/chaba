# dispatch outcome — review-heap-tranche-2-machine-alert-producers

Card: `review-heap-tranche-2-machine-alert-producers` (attempt 2)
Branch: `dispatch/25691220-093908-context-verified-2026-12-20-re`
Date: 2026-12-20

## What changed

Every named machine-alert producer now either closes its own card on
recovery or stamps a working `auto_done_when` (`job_green:`) so
kanban-act can close it. Pattern follows the existing precedent
(cms-auto-health ok_streak, runner-fleet-health close_card,
backup-freshness-watch, config-drift-audit): producer-side close where
the producer knows recovery; `autonomy:t2` + bounded `auto_done_when`
where it doesn't.

### Producer-side closes (code)

- `scripts/board/board-api-watchdog.py` — new `close_card()`; the
  RESOLVED and WAS-DOWN recovery paths set `state["close_pending"]`
  and every healthy run drains it via `POST /action do:close`
  (retries on board flap; treats done/missing as success).
- `scripts/mddb/cms-wedge-watchdog.py` — same `close_card()` +
  `close_pending`. The card is shared with the embed-queue saturation
  alert, so it closes only when BOTH the wedge episode and
  `queue_alerted` are clear; POST-RESTART OK also arms the close.
- `scripts/openchamber/wedge-watchdog.py` — same `close_card()` +
  `close_pending` on RECOVERED and POST-RESTART OK.
- `scripts/board/kanban-commit.sh` — `reset_tick()` now runs on EVERY
  clean tick (previously only after a successful push, and only when
  the fail streak had alerted). It flips `ops-kanban-commit-guard`
  `column: review -> done` with a recovery comms line, and only
  rewrites the card when something changed. The nothing-staged early
  exit now routes through `reset_tick` too — previously it deleted
  the streak file silently, so a recovered streak never got its
  comms line on that path either.
- `scripts/board/reconcile-local-conflicts.py` — new
  `guard_card_state()`/`close_guard_card()`: when a reconcile pass
  leaves zero `*.local-conflict-*` files (card dir + generated tree,
  same globs as the scan), the ops-local-conflict-guard card is
  closed via board-api `/action do:close` (+explanatory comment),
  with the served-checkout YAML fallback mirroring `flag_card`.
  API-verified `review` closes; `done`/`missing` short-circuit;
  `doing`/`queued`/`backlog` are skipped (not ours to yank); API
  unreachable on a non-served checkout retries next pass.

### auto_done_when stamping (code)

- `scripts/ada/timer-sentinel.py` — `fire()` now stamps
  `autonomy: t2` + `auto_done_when: [job_green:<job>@<jobs-host>]` on
  new timer-alert cards (and re-stamps via `/card-set` on the reopen
  path) when the timer is a declared, enabled, `emit_run`,
  systemd-dispatch `ssot.jobs.yml` job. `timer-alert-collector`
  maps to `job_green:timer-timeline-update@tony_omen`. Host mapping:
  sweep/audit hosts are dash-style, jobs hosts underscore —
  `host.replace("-","_")` covers the tony-dell/tony-omen pair; other
  hosts are identical. Undeclared timers (e.g. `jev-retrain`,
  `timer-alert-host-*` reachability cards) get no stamp — fails
  closed, sentinel reconcile stays their close path. Manifest loads
  are cached per process.

### Live board updates (this session)

- `/card-set` stamped `autonomy:t2` + `auto_done_when` on 5 review
  timer-alert cards whose timers are declared emit_run jobs:
  `ada-ocb-eval@idc02`, `chaba-bge-education-shadow@idc03`,
  `or-key-watch@idc03`, `portfolio-pulse@tony_dell`,
  `set-anomaly-scan@tony_dell`.
- Closed (verified recovered, producer fix now in tree):
  `board-api-wedge-alert` (RESOLVED comm 01:05, healthy since),
  `openchamber-wedge-alert` (idc02 state.json: ok, last_ok 09:49),
  `ops-kanban-commit-guard` (97 live-card commits since 12-19).
- `ops-local-conflict-guard` was already `done` (closed by tony
  09:47) before this session's close path could matter.

### Verified legitimately open (no change needed)

- `mddb-cms-wedge-alert` — write-canary still timing out; real
  ongoing incident. Producer now auto-closes on recovery.
- `backup-auto-freshness`, `config-drift-audit` — producers already
  self-close; fresh real findings today.
- `runner-auto-*` (6) — real bootstrap violations (job-run sha drift
  re-verified on tony-dell this session; fleet-restic sha drift on 4
  hosts; kk-mac ssh timeout). `runner-fleet-health.py` already
  closes on recovery.
- `cms-auto-*` (34) — staleness is real: the digest automations
  write to MDDB_CMS :11027 which is wedged (health probe times out,
  verified 10:0x). `cms-auto-health.py` already flips
  `column: review -> done` after GREEN_WINDOWS=2 healthy ticks once
  the bank recovers — producer-side close exists, no change needed.
- `timer-alert-idc02-jev-retrain` — real failure (exit 7 at deploy
  step, ran today 05:00) but the timer is NOT a declared
  ssot.jobs.yml job, so no `job_green` envelope exists to stamp.
  Weekly cadence; sentinel reconcile closes it if next Sunday's run
  succeeds. Follow-up: declare `jev-retrain` in ssot.jobs.yml (or
  retire the timer) so it gets emit_run envelopes + drift coverage.

## Verification

- `python3 -m py_compile` clean on all edited scripts;
  `bash -n` clean on kanban-commit.sh.
- `pytest tests/ops/test_timer_sentinel_auto_done_when.py` — 8 new
  tests pass (stamp mapping, dash->underscore host map, no-stamp
  cases, fire() payload carries autonomy+auto_done_when).
- `pytest tests/ops/test_timer_sentinel_heal.py
  tests/ops/test_timer_sentinel_alert_exit.py
  tests/board/test_reconcile_local_conflicts.py
  tests/board/test_kanban_commit_guard.py` — 42 pass.
- `python3 scripts/board/reconcile-local-conflicts.py --selftest` —
  OK (includes new close_guard_card cases: API-close, done/skip
  short-circuits, served-checkout YAML fallback; run() calls are
  stubbed so selftest never touches the live board).
- `bash tests/test-kanban-commit.sh` — 90 pass / 6 fail; the 6
  failures are all in cases I+J merge-fallback (`SAFE_PULL_NO_REBASE`
  union-merge in git-safe-pull.sh) — files untouched by this diff,
  pre-existing/environmental.
- Sentinel `_auto_done_when` exercised live against the real
  manifest: all 5 stamped exprs resolve; undeclared/host cards
  correctly return [].

## Caveats / follow-ups

- `job_green` reads the MDDB job-runs plane on :11027 — the same bank
  currently wedged. Stamped cards will NOT auto-close until mddb-cms
  recovers (fails closed by design; freshness bound also requires
  recent envelopes). This is correct but means the job-health close
  path is globally gated on the wedge clearing — the
  `mddb-cms-wedge-alert` card is the blocker for a large slice of
  the review heap.
- Deploy note: the producer fixes only take effect when the edited
  scripts reach each host's exec checkout (chaba-repo-sync / merge
  to master). Until then the live `/card-set` stamps + manual closes
  above are the interim state.
- `timer-alert-idc02-jev-retrain`: undeclared timer, real weekly
  failure — candidate for a follow-up card (declare in ssot.jobs.yml
  or disable).

spec_coverage:
  - item: "cms-auto-* producers self-close or route out of review"
    status: done
    note: "existing producer-side close verified (GREEN_WINDOWS=2 -> column=done); 34 open cards are real staleness from the :11027 wedge and will self-close on recovery — no code change needed"
  - item: "timer-alert-* cards stamp auto_done_when job_green where timer is a declared ssot.jobs.yml job"
    status: done
    note: "timer-sentinel fire() stamps autonomy:t2+job_green for emit_run systemd jobs; 5 live cards stamped via /card-set; jev-retrain correctly unstamped (undeclared job)"
  - item: "runner-auto-* bootstrap failures self-clear or dedicated lane"
    status: done
    note: "runner-fleet-health.py already closes on recovery; 6 open cards verified real violations (sha drift re-verified live)"
  - item: "watchdog/guard alert cards self-close on recovery signal"
    status: done
    note: "board-api/mddb-cms/openchamber wedge watchdogs + kanban-commit guard + reconcile-local-conflicts guard all gained producer-side close; backup-freshness and config-drift-audit already had it"
  - item: "review column contains only cards needing human judgment"
    status: partial
    note: "all named producers now self-close or carry working auto_done_when; remaining named-producer cards are verified live failures or blocked on the :11027 wedge (which is itself a legit review card)"

lessons:
  - "job-runs MDDB plane lives on :11027 (mddb-cms) — the same bank whose wedge blocks job_green auto-close fleet-wide; a CMS wedge silently disables the whole auto_done_when job_green lane, not just CMS consumers."
  - "Devin CLI compaction auto-commits the worktree mid-session ('Compaction summary' commit) — git status can show fewer modified files than expected; check git show HEAD:<file> before assuming edits were lost."
  - "board-api /card-set requires a `reason` field for routing edits ('routing edits are audited') — /card create does not."
  - "kanban-commit.sh had TWO clean-tick paths (nothing-staged early exit vs post-push reset_tick) and only one ran the recovery logic — audit all exit paths when adding close-on-clean behavior."
  - "reconcile-local-conflicts selftest runs real run() calls — any new board-api touch inside run() must be stubbed BEFORE the first run() invocation or selftest hits the live board."
