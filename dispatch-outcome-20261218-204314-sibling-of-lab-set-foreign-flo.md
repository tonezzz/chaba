# Dispatch outcome — lab-set-margin-credit-probe

## What changed / found

- Probed SET margin/credit data within the ~1h timebox. **Data exists:** `https://www.set.or.th/en/market/statistics/market-statistics/margin-accounts` publishes monthly "Securities Pledged in Margin Accounts" files for **2008-11 → 2026-10** (216 months, no auth). Since **2025-05** the files include **Table 1: Total Client Margin Collateral Value to Margin Loan** — market-wide margin loan MB, collateral MB, and coverage times — the credit-balance series the card wanted, but only **18 monthly observations** so far.
- Backfilled all 216 EN files and wrote gitignored data under `experiments/fdi-sector-impact/data/`: `set_margin_pledged_monthly.csv` (216 rows), `set_margin_pledged_by_security.csv` (84,513 rows), `set_margin_credit_monthly.csv` (18 rows), plus probe CSVs.
- Quick signal check vs next-20d SET returns (`set_index_daily.csv` copied from tony-dell through 2026-12-17): margin-loan MoM is weakly negative on the pub-lag alignment (Spearman −0.789, sign agreement 0.176, n=17) — consistent with "leverage up + prices down = distribution risk" but far too short/one-regime to call a signal. The long pledged-share collateral ratio is NULL (|r| ≲ 0.2).
- Added forward collector `experiments/fdi-sector-impact/research/fetch_set_margin_accounts.py` (verified `--latest 2`) and probe script `experiments/fdi-sector-impact/research/set_margin_credit_probe.py`; both `py_compile` clean.
- Wrote report `docs/reports/set-margin-credit-probe-2026-12-18.md` and trail `docs/ssot/jobs/lab/2026-12-18-set-margin-credit-probe.yml`.

## Result

Data-availability matrix filled; preliminary correlation reported (inconclusive/weakly negative for credit momentum, NULL for pledged-share ratio). Collector armed as a script for monthly accrual; full study deferred until Table-1 history accrues (~12–24mo) or SEC/gdcc quarterly margin-loan history is extracted. No commits made; files are untracked in the dispatch worktree for merge.

## How to verify

- Report: `docs/reports/set-margin-credit-probe-2026-12-18.md`
- Rebuild probe CSVs/tables: `/tmp/setprobe-venv/bin/python experiments/fdi-sector-impact/research/set_margin_credit_probe.py` (venv has pandas/openpyxl/xlrd; or use the gold-lab venv on tony-dell).
- Collector smoke test: `python3 experiments/fdi-sector-impact/research/fetch_set_margin_accounts.py --latest 1 --workdir /tmp/set_margin_accounts_test`.
- Data files are gitignored; regenerate via collector `--backfill --by-security` if needed.

lessons:
- SET margin-accounts page exposes monthly pledged/margin files on media.set.or.th without login; since 2025-05 files embed Table 1 margin loan MB + collateral coverage — check file contents, not just the page title.
- The `pct_paidup`/`free_float` columns in those files changed scale percent→fraction around 2025-10; normalize per-file (max pct > 1.5 ⇒ percent) before aggregating paid-up shares.
- market.sec.or.th and gdcc.data.go.th 403 curl/urllib but are reachable via playwright+chrome on tony-dell; SEC `BL9_MARGIN_EN.xls` is chart-only (no cell table) despite LibreOffice conversion.
- `set.or.th/api/set/shortsales/*` is real but shallow: allowed-period only ~6 months and statistics/list date-range params 400 in tested formats.
