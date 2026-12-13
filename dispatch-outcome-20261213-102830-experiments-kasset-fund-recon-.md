# Dispatch outcome — kasset-recon-settle-hardening (2026-12-13)

## What changed

`experiments/kasset-fund-recon/kasset-recon.py` (commit bc7379641fd on
`dispatch/20261213-102830-experiments-kasset-fund-recon-`):

1. **Settle-month bucketing** — `sw_in_legs`/`sw_out_legs` in
   `era_b_recon` were keyed by switch order month. Now each leg is
   bucketed by its own settle month: `sw_out` at
   `add_biz_days(date, settle_lag(fund_out))`, `sw_in` at
   `settle_lag(fund_in)`. Settle dates are computed once into
   `settle_dates` and reused by the `switch_events` loop (no
   duplicated lag math). Month-end orders whose T+n legs land in the
   next statement month no longer create phantom residuals.

2. **Thai holiday calendar** — `add_biz_days` skipped weekends only.
   Now skips `THAI_HOLIDAYS`, a static frozenset of 156 dates covering
   2023–2028 generated from the `holidays` python package TH public
   calendar (includes ชดเชย in-lieu Mondays and cabinet special days).
   Islamic holidays verified as regional-only (4 southern provinces),
   not Bangkok settlement days. Report narrative updated (was
   "weekends only, no holidays").

Trail: `docs/ssot/jobs/experiments/2026-12-13-kasset-recon-settle-hardening.yml`.

## Result / verification

- `python3 -m py_compile` clean; full script run with
  `BANK_HARVEST_DIR=/tmp/kh-test` completes (era A realized −390,084.61;
  era B empty — no pdf-index.db in worktree).
- Real data: 6 recorded switches checked — none straddle an order
  month under either model, so current report figures unchanged except
  settle dates. One real correction: the 2025-10-06
  K-FIXED-A→K-WPBALANCED in-leg settle moves **2025-10-14 → 2025-10-15**
  because 2025-10-13 (King Bhumibol memorial) is a holiday.
- Synthetic `era_b_recon` test: a 2025-09-30 order settling 10-02/10-08
  buckets both legs in 202510 (not 202509); a 2025-09-26 order splits
  legs across 202509/202510 correctly.
- `add_biz_days`: 2026-04-09 +2bd → 2026-04-16 (skips Songkran
  13–15 Apr); 2025-12-24 +5bd → 2026-01-05 (skips NY + 31-Dec holiday).
- Straddle-pair detector: unchanged code path; the Sep/Oct-2025
  K-FIXED-A and Dec/Jan K-WPBALANCED pairs are driven by STM cash legs
  (units deducted order-month, cash credited settle-month) — switch
  bucketing does not touch them. With no month-straddling switches in
  the data, resid values are identical.

## Caveats

- "Report dates match KAsset contract notes" needs
  `~/bank-harvest/pdf-index.db` on tony-dell — not present in this
  worktree. Run `BANK_HARVEST_DIR=~/bank-harvest python3
  experiments/kasset-fund-recon/kasset-recon.py` there for the full
  era-B check.
- THAI_HOLIDAYS ends at 2028-12-31; lunar dates 2026+ come from the
  holidays lib's Thai calendar (authoritative through ~2025 per its
  docs, computed thereafter — spot-check if a 2027+ run matters).

lessons:
- python-holidays TH `bank` category is empty for 2024+ — public holidays (incl. in-lieu Mondays) are the operative settlement calendar; Islamic holidays are 4SP-southern-province only, not Bangkok.
- Worktree has no ~/bank-harvest/pdf-index.db — era B of kasset-recon can only be smoke-tested with synthetic snaps; full contract-note verification must run on tony-dell.
- pip is PEP-668 blocked on this host; `python3 -m venv /tmp/... && pip install holidays` works for generating static date tables.
