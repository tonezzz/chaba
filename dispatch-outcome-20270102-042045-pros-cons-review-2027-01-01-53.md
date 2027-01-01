# Dispatch outcome — devin-lane-governance-soft-throttle-hone-c9d7bb (DEV-3939)

Commit `906891552c2` on `dispatch/20270102-042045-pros-cons-review-2027-01-01-53` (12 files, +426/-49). Implements all three improvements from the 2027-01-01 pros/cons review of the 53-card stall at `daily_cap=20`.

## What changed

- **SOFT-THROTTLE** — `board-api.py` `_devin_lane_budget()` now reports `throttled` when `daily_spent >= DAILY_COMPLETED_CAP`; `_devin_lane_gate` returns `claim_cap=1` instead of denying outright, so a capped day still trickles 1 session (denials while the trickle slot is busy carry a ~60-90s retry). `DAY_CAP` (claims+adopted) remains the hard bound — the gate still hard-denies at the day cap regardless of throttle state.
- **HONEST SPEND** — `_devin_lane_day_spent()` = completed + failed; `daily_spent`/`day_used` count failed sessions toward the daily budget. Today that would have been 26 spend vs 23 counted.
- **SPILLOVER SIGNAL** — new read-only `_devin_lane_pressure()` exposes gate/inflight/claim_cap/throttled/daily_spent/day_used/denied counters without mutating lane state; `queue_view()` returns `lanes.devin`, so `/queue` consumers (and the iteration loop's would-hold measurement) see devin-capped pressure before claims fail. Every `/devin-lane` response (GET + op=status/check/acquire) spreads the budget block.
- **Clients** — `kanban-dispatch.py`/`runner-agent.py` deny messages and `devin_lane_slots()` honor `claim_cap`; `dispatch_iteration.py` `_lane_available`/`_line_slots` prefer it; `triage_taxonomy.py` `lane_gate_daily_cap` text updated (wait for trickle/ICT reset, not full stop).
- **Board UI** — `render-board2.py` lanes panel shows `daily_spent`/`today_completed`/`today_failed`, an amber "trickle 1" chip when throttled, and retry via `fmtRetry`; `tw.board.*` regenerated via `build-board-tw.sh`.
- **Docs** — `ssot.devin-claims.yml` `doing_limit` updated (DAILY_COMPLETED_CAP = completed+failed spend budget, soft-throttle; DAY_CAP = hard bound); job trail `docs/ssot/jobs/kanban/2026-01-02-devin-lane-soft-throttle.yml`.
- `runner-tooling.manifest.json` pin bumped for `runner_agent` (pre-commit pin gate).

## Verification

- `python3 -m unittest tests/board/test_devin_lane_gate.py` + related board suites: 133 + 83 tests, all pass. New tests cover: trickle-at-1 on daily cap, failed-counts-as-spend, DAY_CAP still hard under throttle, and the `/queue` `lanes.devin` pressure block.
- SSOT validation + optimization gate pass in pre-commit.
- Not deployed: board-api runs only on idc03; merge-sweep/close-out handles promotion. Until the served checkout pulls, live behavior is unchanged.

## spec_coverage

```yaml
spec_coverage:
  - item: "SOFT-THROTTLE — graduated degradation at daily cap (effective_cap=1 trickle) instead of full stop; DAY_CAP=60 stays hard bound"
    status: done
    note: "_devin_lane_budget/_devin_lane_gate in board-api.py; claim_cap=1 while throttled; day_cap check precedes spend check and still hard-denies; test_daily_cap_trickles_one_slot + test_day_cap_hard_under_throttle"
  - item: "HONEST SPEND — count completed+failed toward DAILY_COMPLETED_CAP"
    status: done
    note: "_devin_lane_day_spent() = completed+failed; budget block exposes daily_spent; test_failed_counts_as_daily_spend"
  - item: "SPILLOVER SIGNAL — wire lane-pressure into /queue or fleet-vitals so the board shows devin-capped pressure proactively"
    status: done
    note: "/queue returns lanes.devin via _devin_lane_pressure(); /devin-lane responses carry budget block; render-board2 lanes panel shows spend + trickle chip; test_queue_view_exposes_devin_lane_pressure"
  - item: "Done when: capped day still trickles >=1 job; failed sessions count toward spend; board surfaces lane-capacity pressure"
    status: done
    note: "all three verified by unit tests above; live surface activates on next board-api deploy"
```

## lessons:

- Pre-commit runner-tooling pin gate: editing `scripts/board/runner-agent.py` requires bumping its sha256 in `scripts/devin/runner-tooling.manifest.json` in the SAME commit or the commit is blocked.
- `tw.board.classes.txt`/`tw.board.css` go stale when render-board2.py introduces new Tailwind classes — regenerate via `scripts/board/build-board-tw.sh` before committing.
- The devin-lane gate order matters: brake → stagger → DAY_CAP (hard) → daily-spend (soft trickle) → concurrency; soft-throttle must sit after the hard bound so a throttled day can't bypass DAY_CAP.
