# Dispatch outcome — etoro-universe-instrument-catalog-evalua-7b8e56

Tony directive 2026-12-14: catalog eToro-tradeable instruments and scan
them through existing pipelines so a watchlist is ready when account
access returns. Advisory only.

## What was delivered (commit d8c612fe875)

- **Catalog**: `data/etoro/instruments.csv` — 15,315 instruments
  enumerated from eToro's PUBLIC `en-markets-sitemap.xml`
  (~15.3k `/markets/<slug>` URLs). eToro's internal market-data API is
  auth-walled; the sitemap is the only unauthenticated full enumeration
  found (audited: api.etoro.com 404s, /api/* returns SPA shell). Slug
  suffix encodes venue/session; asset class resolved via curated crypto
  ticker set + macro/FX/index slug maps. Committed via a `.gitignore`
  carve-out (`data/` is otherwise fully ignored).
- **Scan**: `docs/reports/etoro-scan-2026-12-14.{md,json}` —
  - US equities: 516 names (S&P500+NDX100 ∩ eToro US-facing catalog)
    scored through the UNMODIFIED vi-score.py gate (EDGAR fundamentals
    + Yahoo bars via existing `vi-us-score.py`): **486 scored, 19
    gate-passers**. 4 of the 19 (FOX, FOXA, BKNG, ERIE) flagged
    IV-sanity outliers (P/IV < 0.25 — dual-class share-count artifacts,
    same behavior as upstream vi-us-scores; report says
    score-pass/valuation-unverified).
  - Crypto: 166 catalog instruments → 78 with Binance USDT daily bars
    (new `fetch_crypto_bars.py` → lab data dir, 5y) + trend/vol stats.
    NO crypto VI score pipeline exists — disclosed, watch-only.
  - Commodities/indices/FX: covered only where lab bars exist
    (xau/usd pairs here; global-index files live on tony-dell's lab dir).
  - Coverage honesty: ~8.4k non-US stocks + FX + derivatives cataloged
    but `uncovered` (no fundamentals source in v1).
  - eToro spread-drag disclosure in report (~0.5-1% stocks, ~1.5%+
    crypto round-trip; MOS must exceed it).
- **Jobs** (ssot.jobs.yml + rendered units):
  - `etoro-bars-refresh` @ tony_dell Mon 07:05 — catalog refresh +
    crypto bars into exec-checkout lab dir.
  - `etoro-universe-scan` @ idc03 Mon 08:30 — full scan in the SERVED
    checkout so kanban-commit persists `docs/reports/etoro-scan-*`;
    3h timeout (first run ~1-1.5h cold EDGAR cache, then 21d TTL).
- **Runbook**: `docs/ssot/jobs/trading/2026-12-14-etoro-universe-catalog.yml`.

## How to verify

- `head docs/reports/etoro-scan-2026-12-14.md` — gate-passers table +
  IV-sanity flag + coverage table.
- `column -s, -t data/etoro/instruments.csv | less` — 15,315 rows.
- `python3 scripts/etoro-catalog.py --sitemap <file>` rebuilds catalog.
- `python3 scripts/etoro-scan.py` resumes from `data/etoro/
  edgar-scores-*.jsonl` (per-day cache; rerun is cheap).
- Rendered units: `systemd/generated/{tony_dell/etoro-bars-refresh,
  idc03/etoro-universe-scan}.{service,timer}`.

## Notes / limitations

- Scan set is index-union only (~516 of 6.9k US-facing candidates); the
  long tail of US small-caps on eToro is cataloged but unscored —
  weekly job keeps the liquid core current; widening is a future card.
- Crypto ticker↔equity ticker collisions (w, amp, dash, uni, link)
  are flagged in catalog notes; Binance misses surface as errors.
- Job-card done-when: units are declared+rendered but NOT installed on
  hosts (dispatch close-out doesn't install; kanban-act holds in review
  until timers are active — install is the standard post-merge step).

lessons:
- eToro's public en-markets-sitemap.xml enumerates all ~15.3k instrument slugs unauthenticated; internal APIs are auth-walled. Slug suffix = venue/session (.rth/.24-7/.us/.eur US-facing; exchange codes non-US).
- Root `data/` gitignore needs anchored carve-outs (`/data/`, `!/data/`, `/data/*`, `!/data/etoro/`, …) — a bare `data/*` is root-anchored and silently un-ignores `experiments/*/data` dirs.
- etoro-scan streams per-symbol JSONL — resume-safe across session kills; rebuild report by rerunning (0-to-score path rewrites md/json from cache).
- vi-score gate-passers can carry absurd IV (FOX ~$61B) from dual-class share-count artifacts — flag P/IV<0.25 rather than trusting the table.
