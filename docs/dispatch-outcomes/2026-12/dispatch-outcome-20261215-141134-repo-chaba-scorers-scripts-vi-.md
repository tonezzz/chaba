# Dispatch outcome — edge-exhaust-vi-score-pit-audit

**Task:** read-only point-in-time (lookahead) audit of `scripts/vi-score.py`
(TH) and `scripts/vi-us-score.py` + `scripts/vi-us-edgar.py` (US).

**Deliverable:** `docs/reports/edge-exhaust/vi-score-pit-audit-2026-12-15.md`
(committed on the dispatch branch, 1 file, +219 lines). Card comms posted.

## What was found

1. **EDGAR path — CLEAN.** Every fundamental fact is filtered/deduped on
   `filed` (SEC filing/acceptance date) via `_filed_ok()`; fiscal period
   `end` is used only for span/fp filters and latest-selection *after* the
   filed filter. Verified against `data.sec.gov/submissions` for 5
   tickers (AAPL, MSFT, XOM, WMT, KO): `filed` == `filingDate` ==
   `acceptanceDateTime` date on all 20 checked facts; lags 29–113d.
   companyfacts also surfaces facts first disclosed in DEF 14A proxies —
   still correctly dated. Only residual: latest-restated values (no
   as-first-filed vintages) — already documented in the extension design
   doc.

2. **TH path — no SET factsheet; Yahoo timeseries only.** Payload has
   `asOfDate` = fiscal period end and **no filing date**. Live scoring is
   clean (max asOfDate = FY2025, ~8mo stale, nothing unfiled). SET real
   deadlines: quarterly 45d, **annual 2–3 months** — the card's "~45-60d"
   figure is the quarterly deadline; annual needs ~120d+ lag.

3. **Prices:** score inputs use current quote/last close — clean live.
   `vi-us-score.py --asof` is **suspect**: fundamentals filtered to asof
   but `fetch_bars` always runs to *today* (BAR_START=2025-06-01 doesn't
   even cover 2024 asofs) and `yahoo_secondary` fill (sector, shares,
   insider/institutional %) is always current. Trend metrics use
   unadjusted closes (split distortion; dossier fields only, not score).

4. **Lookahead-exposure table** built per input field in the report.

5. **Quantified** (harness, read-only, unmodified `vi.score()`):
   - US: 14 names × 6 asofs, filed-PIT vs period-end-naive → mean|Δ|
     0.70, max 7.43 (CAT, restatement-driven), **0 gate flips**.
   - TH: 14 names × 7 dates, naive vs 150d/60d lag → at FY-boundary dates
     naive inflates mean **+14–15pts, max +20.7**; 60d lag leaves most of
     it intact; mid-year dates delta = 0.

**Bottom line:** live scorers and all production consumers (vi-paper
quarterly, vi-us-paper weekly, vi-backtest/vi-evaluate 150d lag) are
clean. Exposure is confined to `vi-us-score --asof` timeframe mixing and
any hypothetical period-end-keyed TH backtest. Follow-up cards
recommended in report §6 (no scorer changes made, per card).

## How to verify

- Read the report; spot-check §1 table against
  `https://data.sec.gov/submissions/CIK0000320193.json` (AAPL 10-K
  accession → filingDate/acceptanceDateTime).
- Re-run pattern: load `scripts/vi-us-edgar.py` via importlib, monkeypatch
  `_filed_ok` to `end <= asof` for the naive arm, call
  `extract_metrics`/`vi.score` — methodology in report §Reproduction.

## Commits

- `0031e782c0a` — report only. No scorer/data changes (data/ caches are
  gitignored; harness stayed in /tmp).

lessons:
- `vi-us-score.py --asof` filters EDGAR facts by `filed` but still prices at today's close and uses current Yahoo quoteSummary fill — PIT flag is fundamentals-only; BAR_START=2025-06-01 doesn't even reach 2024 asofs.
- SEC companyfacts `filed` == submissions `filingDate` == `acceptanceDateTime` date (verified); facts can first appear via DEF 14A proxies months after the 10-K — `filed` stays correct.
- Yahoo fundamentals-timeseries `asOfDate` is fiscal period end with NO filed/publication date — any TH PIT reconstruction needs an external lag; SET annual deadline is 2-3 months (45d is quarterly only), so 60d lag still leaks ~1-2 months at FY boundaries.
- companyfacts dedup is per (start,end) by latest `filed` — a period-end-keyed naive arm also leaks later-filed RESTATEMENTS of older periods, not just the just-ended FY (CAT ni_avg3 2.4B→9.3B).
- `data/` is gitignored in dispatch worktrees — fundamentals/bars caches fetched during audit live only in the worktree; fine for read-only audits, don't expect them to persist.
