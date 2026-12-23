# Dispatch outcome — daily-trading-loop-v2-shadow-book-for-ga-2518e8

Follow-up to OPS-2640 Phase 1: `experiments/trading-strategy-eval/daily_loop.py`
v2 — shadow book, plan→paper bridge, distance-to-trigger metrics. Same
timers (`trading-daily-brief` 08:45, `trading-daily-reconcile` 17:30 on
tony-dell), same journal, no new units.

## What changed (commit `0074539452b` on `dispatch/20261218-141317-…`)

**`daily_loop.py`** (+~1050 lines):

1. **Shadow book** — `loop_state.json["shadow_book"]` tracks two
   counterfactual books, snapshotted to `journal.jsonl` every reconcile
   as `kind=shadow-position` records (`action=shadow-mark`, journal_id
   `{sid}:{variant}:snapshot:{day}`, deduped per day):
   - `sector-mom12@ungated-regime6m` — the gated ledger's top-tercile
     `groups` (recorded even on gated-off months) mapped to PIT
     constituents at the ledger decision date
     (`set_constituents_pit.csv` SET50/SET100 intervals ∩
     `set_pit_sectors.csv`), group-balanced EW with members EW inside;
     rebalances when `ledger.date` advances; turnover cost
     `0.15% × |Δw|` (sw.COST_BASKET); member marks prefer today's
     `set_intraday` 1h close → `set_pit_stocks` EOD ≤ day, carried ≤10
     trading days.
   - `mai-dual-momentum@buyhold` — always-long MAI marked at the
     post-close px; measures the opportunity cost of flat periods.
   `kind=shadow-position` is deliberately outside the position family
   (`entry/exit/position`), so `_fold_journal` promotion,
   `collect_marks` real-position path, `compute_scoreboard`,
   `_open_positions`, and the wiki open/closed tables never see
   counterfactuals. `loop_state.json` stays daily_loop-owned;
   `state.json` is only read.

2. **Plan→paper bridge** — `run_brief` registers
   `loop["bridge_pending"]["{sid}:{instrument}"]` for plans carrying a
   `bridge` spec (currently MAI dual-momentum LONG:
   `exit_rule=px<sma200`, side=long). `run_reconcile` then: cancels
   pendings whose latest same-day plan went flat, expires >7d, and
   fills survivors at that session's **first `set_intraday` 1h-bar
   open** (`set_intraday/<sym>_bk_1h.csv`, `^SET.BK`→`set_bk`) — the
   realistic next-session fill. Fills become `kind=shadow-position`
   `action=bridge-enter` records (journal_id
   `{sid}:bridge:{plan_date}:{instrument}`); each reconcile marks them
   (`_bridge_mark`: postclose MAI → intraday → EOD) and exits at close
   when the rule fires (`px<sma200`→`sma200/momentum-exit`), net of
   0.15%/side both ways. Bridge positions DO flow through
   `collect_marks` (spec: "marks them like real positions") and appear
   in the shadow scoreboard, never the real one.

3. **Distance-to-trigger** — every brief's `detail.trigger` + TG/wiki
   body gains a "Distance to trigger" section per strategy:
   - `_market`: signed SET % move flipping `mom6_126d` (closed form
     `1/(1+mom)−1`) + days to next month-end rebalance.
   - `sector-mom12(-ls)`: ledger `regime_up` (authoritative, same
     source the plan builder uses) vs recomputed trailing-6m on
     **trading-day** month-ends (the `resample("ME")` pitfall
     avoided), days-to-month-end via a ~45-business-day projected
     calendar, per-strategy un-gate text.
   - `mai-dual-momentum`: flip distance for MAI mom6m>0 and
     USDTHB mom6m<0 entry legs + SMA200 exit distance.
   - `vi-quality-value` / `session-intraday`: refresh-window and
     research-lane notes.

**`shadow_alerts.py`** — `render_journal_page` gains a "Shadow book
(counterfactual — NOT real positions)" section: latest snapshot per
(sid, variant) + last-40 plan-bridge episodes + how-to-read bullet.
No signature/behavior changes for its own job.

**`ssot.jobs.yml`** — notes updated for both jobs (user-visible v2
behavior). **`docs/ssot/jobs/experiments/2026-12-18-trading-daily-loop-v2-shadow-book.yml`**
— runbook/trail doc.

## Result / verification

- `py_compile` clean; `ssot.jobs.yml` + new jobs YAML parse.
- Synthetic-fixture lifecycle on con01 (2-day): brief → 5 plans with
  trigger/shadow/bridge detail + 1 pending; reconcile → bridge filled
  MAI @ first-1h-open, 2 shadow snapshots appended, reconcile record
  carries `detail.shadow` + `detail.bridge_activity`; same-day re-run
  idempotent (+1 reconcile only); next-day MAI<SMA200 → bridge exit
  −17.50% net, buyhold nav 0.8238; wiki renders both new tables.
- Edge tests: flat-plan pending cancel, missing-ledger stale note,
  empty groups, `_session_open_px` wrong-day/missing, `_plan_is_flat`
  on all what-strings, dry-run writes nothing.
- **Not yet live-verified**: timers run on tony-dell; first real
  shadow snapshots land at the next reconcile after merge +
  chaba-repo-sync. No new units needed; no pushes made.

## How to verify post-merge

1. After merge + sync on tony-dell, next 17:30 reconcile writes
   `kind=shadow-position` records — check
   `~/set-eval/shadow-alerts/journal.jsonl` for
   `*:snapshot:YYYY-MM-DD` and any `*:bridge:*` ids.
2. ChabaGold reconcile TG gains the "Shadow book (counterfactual)"
   block; brief TG gains "Shadow book" + "Distance to trigger".
3. Wiki Reports:Trading-Strategy-Evaluation-Program/Journal shows the
   new section.
4. `loop_state.json` gains `shadow_book{}` + `bridge_pending{}`.

lessons:
- `resample("ME").last()` gives CALENDAR month-ends, not trading days — for gate math use `groupby(cal.to_period("M")).max()` on the trading calendar; for lookahead past the calendar's end, union `pd.bdate_range` (~45d) and label the day count "~".
- Ledger `regime_up` is int 0/1 — `is False`/`is True` checks silently fail; use `bool()`.
- `kind=shadow-position` must stay OUTSIDE the `(entry, exit, position)` family or `_fold_journal` promotes it to `position` and counterfactuals contaminate the real scoreboard/marks/wiki tables.
- `_fold_journal` merges `detail` shallowly (top-level keys) — exit records must carry the FULL shadow dict (entry fields + exit fields), not a delta.
- tony-dell timers run the exec checkout — dispatch worktrees on con01 can only verify with synthetic fixtures; say so plainly in the outcome rather than claiming live verification.
