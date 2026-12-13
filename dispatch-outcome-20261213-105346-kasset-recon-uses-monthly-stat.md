# Dispatch outcome — kasset-daily-nav-harvest (OPS-2255)

**Card:** `kasset-daily-nav-harvest` · **Branch:** `dispatch/20261213-105346-kasset-recon-uses-monthly-stat` · **Commit:** `a14171d44f3`

## What changed

KAsset fund profile pages (`kasikornasset.com/kasset/en/mutual-fund/fund-template/Pages/<FUND>.aspx`)
embed the **full daily NAV history as JSON** (`DataPerNavTable_DIV`) — no auth,
no K-My Funds API needed. This was already proven by
`experiments/gold-thb-usd-causality/live/fetch_funds.py`; the card's "investigate
which is scrapeable" resolves to: the public pages, scrapeable today.

- **`experiments/kasset-fund-recon/harvest/kasset-nav-harvest.py`** (new) —
  stdlib scraper for the 4 era-B funds (K-TREASURY, K-WPBALANCED, K-FIXED-A,
  K-FIXEDPRO) → `~/bank-harvest/kasset-nav/<FUND>.csv`
  (`date,nav,offer,bid,nav_total_thb`), idempotent upsert, existing rows frozen.
- **`inputs/kasset-nav/`** (new, committed) — bootstrap snapshot, 14,524 rows:
  K-FIXED-A 6,565 (since 2000), K-TREASURY 5,261 (2005), K-FIXEDPRO 1,586 (2019),
  K-WPBALANCED 1,112 (2021-08). Recon consumes daily prices from merge onward,
  even before the first live harvest.
- **`kasset-recon.py`** — `load_nav_series()` (live `~/bank-harvest/kasset-nav/`
  first, then `inputs/kasset-nav/`; absent → statement NAV, unchanged) +
  `daily_nav()` (on-or-before lookup, offer/bid kinds). Consumption:
  - order acks: `units = amount / trade-date offer|bid` (was month NAV ~0.5%)
  - switch legs: `units_out = amt / bid(fund_out @ settle_out)`,
    `units_in = amt / offer(fund_in @ settle_in)` — settle-date P&L
  - STM redemption credits: `units = amount / bid` at estimated trade date
    (credit date − settle_lag biz days)
  - `era_b.mark` in `kasset_summary.json` + "daily mark" report section
- **`live/my_funds.py`** — My-Funds-Portfolio page gains a "Daily mark" table.
- **`experiments/portfolio-snapshot/live/my_portfolio.py`** — `snapshot()`
  overlays mark value/unrealized onto fund rows (statement figures kept under
  `stmt_*`); My-Portfolio page footnote + the shared snapshot means the
  portfolio_digest Telegram gets real day-over-day fund deltas.
- **`ssot.jobs.yml`** — new `kasset-nav-harvest` job (tony_dell, every 12h,
  10m timeout); regenerated `systemd/generated/tony_dell/kasset-nav-harvest.{service,timer}`.
- **`thai-assets.json`** — added K-TREASURY/K-FIXEDPRO series so the lab
  collector covers all 4 held/watchlist funds.
- **`tests/test_kasset_recon_nav.py`** — 7 pytest tests (daily_nav lookup,
  live-vs-inputs precedence, switch settle-date prices, redemption trade-date
  bid, order-ack offer/bid, statement-NAV fallback).
- Trail doc: `docs/ssot/jobs/experiments/2026-12-13-kasset-daily-nav-harvest.yml`.

## Result / verification

- All 4 fund pages fetched live; full histories extracted (offer/bid fully
  populated). `merge_file` idempotency verified (frozen existing rows).
- `python3 -m py_compile` clean on all touched files;
  `render-jobs.py --host tony_dell` produced only the 2 new units;
  `--check`: OK 487 jobs; commit hooks (SSOT validation) passed.
- `BANK_HARVEST_DIR=/tmp/kh-nav-test python3 kasset-recon.py` → era A realized
  −390,084.61 unchanged; `inputs.nav_series` lists all 4 funds.
- Synthetic `era_b_recon` verification (no pytest on tony-macbook — ran via
  shim): switch legs priced at settle-date bid/offer vs statement NAV
  (e.g. units_out 7,097.23 vs 7,142.86); STM redemption walkback estimated
  trade date 2025-12-23 for a 2026-01-05 credit — exactly the documented real
  23-Dec WP redemption; fallback path byte-identical without series.
- my_funds.py + my_portfolio.py render verified against synthetic summaries.

## Not verified here / follow-ups

- Era-B end-to-end needs `~/bank-harvest/pdf-index.db` on tony-dell (absent in
  this worktree — known pitfall). After merge + first `kasset-nav-harvest`
  run, recon on tony-dell picks up live `~/bank-harvest/kasset-nav/` (which
  takes precedence over the repo snapshot).
- Unit deployment lands via the normal jobs-units converge path (not deployed
  by this dispatch, per constraints).
- Offer/bid carry front-end fees vs NAV — used deliberately: they are the
  actual transaction prices for subscriptions/redemptions.

lessons:
- KAsset daily NAV needs no API/auth: fund profile pages embed full history as
  `DataPerNavTable_DIV` JSON — same scrape as gold-lab fetch_funds.py; offer =
  selling price (subscriptions), bid = redemption price.
- Recon unit estimates improve ~10x by pricing at trade/settle-date daily
  offer/bid instead of month-statement NAV; credit-date minus settle_lag
  recovers the trade date for STM redemption credits.
- Root `.gitignore` `data/` ignores every `data/` dir at any depth — commit
  durable snapshots under `inputs/` instead.
- `snapshot()` in my_portfolio.py is shared by the wiki page AND
  portfolio_digest.py — overlaying mark fields there marks both surfaces at
  once (and makes Telegram day-over-day deltas real).
- systemd units are rendered from ssot.jobs.yml via scripts/render-jobs.py —
  edit the manifest, re-render, commit generated/<host>/ files; never hand-edit.
