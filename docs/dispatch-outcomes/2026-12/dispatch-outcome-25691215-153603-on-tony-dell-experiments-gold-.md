# Dispatch outcome — edge-exhaust-sector-mom12-pit (OPS-2537)

**Verdict: NO COLLAPSE — sector-mom12 survives PIT membership gating;
recommend keeping the paper lane (do not retire).**

## What I found

- The card's premise was partially stale: `research/set_sector_rotation.py`
  already restricts group returns to `members_at(SET50∪SET100 PIT)` per
  month-end plus a 45-day liveness gate — the +358.3%/Sharpe 0.55 ledger
  (2026-12-14) was produced by that code (verified: my lag-0 rebuild is
  cell-identical and reproduces the published stats exactly).
- The real residual flaw was subtler: **EoP vs BoP membership timing** —
  each month's group return was weighted by the *end-of-month* roster, so
  next month's index adds/drops leaked into the just-finished month. The
  codebase's own PIT convention (`set_pit_factor_paper.py`) gates at the
  rebalance date. I rebuilt the group/EW panels with BoP membership
  (`research/set_sector_pit_audit.py`) and re-ran base + global-overlay
  books through the unchanged live `run()` loops.
- Results (2007-01→2026-12, regime6m, 0.15% cost): base **+362.7%/0.56/
  −37.4%** vs insample +358.3%/0.55/−44.1%; overlay **+236.9%/0.57/
  −26.1%** vs +206.9%/0.53/−35.6%. Excess vs SET bench *grew* on every
  book — collapse is negative (−1.8% base, −32.4% overlay), far below
  the 50% retire threshold. Coarse `industry` level also improved
  (+392.0% BoP) — robustness check for the "index-level" task (no SET
  sector-index price series exists; sector EW of PIT members is the
  card-sanctioned proxy).
- Task 1 confirmations: `set_pit_stocks` = union of all SET50+SET100 PIT
  symbols + 5 index series (290 stock + 5 index files; 33 PIT symbols
  lack price files — archive gaps, all immaterial post-2007 except 7
  classified names that left by end-2007). `set_pit_sectors.csv` is a
  current-only snapshot (no PIT sector archive exists at SET); 7.55% of
  member-months drop out as UNKNOWN-sector and those names measurably
  underperform (−0.135%/mo vs +0.365%/mo) → exclusion mildly flatters,
  bounded to a few tenths of a pp/yr.
- Data note honored: unadjusted prices flagged in the report, not fixed
  (`trading-corporate-action-total-return` owns it). `~/set-eval/paper`
  ledgers untouched; all outputs under docs/reports + /tmp only.

## Deliverables (committed on dispatch branch, not pushed)

- `docs/reports/edge-exhaust/sector-mom12-pit-2026-12-15.md` + `.json`
- 8 pit-gated/eop ledger CSVs alongside (evidence)
- `experiments/gold-thb-usd-causality/research/set_sector_pit_audit.py`
  (self-checking: aborts if lag-0 panels diverge from `sr` built-ins)

## Verify

`cd experiments/gold-thb-usd-causality && .venv/bin/python
research/set_sector_pit_audit.py --out docs/reports/edge-exhaust`
(data/ is gitignored — copy the needed CSVs/set_pit_stocks from the exec
checkout first). Card comms posted with the full breakdown.

lessons:
- sector-mom12 was ALREADY membership-PIT-gated; the real gap was EoP-vs-BoP roster timing (end-of-month membership weighting the just-ended month) — check `members_at(d)` call sites before assuming "no gating".
- `set_pit_sectors.csv` current-snapshot gap is bounded, not fatal: UNKNOWN-sector members are ~7.5% of member-months and underperform ~0.5pp/mo, so exclusion flatters only slightly.
- Dispatch worktrees need `data/` copied from tony-dell exec checkout: set.csv, set_pit_sectors.csv, set_constituents_pit.csv, set_pit_stocks/ (57MB), {bovespa,msci_em,ftse}.csv for the overlay variant; use the exec checkout's `.venv/bin/python`.
