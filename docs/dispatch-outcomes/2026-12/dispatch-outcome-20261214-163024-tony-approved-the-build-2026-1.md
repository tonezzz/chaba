# Dispatch outcome — vi-us-build-edgar-adapter-universe-secto-3c0d75

Card: VI-US build (OPS-2407 GO, Tony-approved 2026-12-14). Attempt 2 —
prior attempt left no failure detail; built fresh. All work advisory:
NO changes to `vi-score.py` gate/selection, NO US names in the paper
book.

## What changed (3 commits on dispatch/20261214-163024-...)

1. `2e03e19` — `scripts/vi-us-edgar.py` + `tests/test_vi_us_edgar.py`
   (12 offline unit tests, all pass). Companyfacts adapter: CIK
   resolution via company_tickers.json + periodic-filings guard
   (XOM→34088 holdco fix in `CIK_OVERRIDE`), ~21d cache, `fp=='FY'`
   instant filter, latest-filed dedupe, `asof=` PIT option, CONCEPTS
   fallback chains. Two NEW heterogeneity bugs found & fixed beyond
   the pilot: wavg-share **unit rescale** anchored on dei cover count
   (MCD tags millions as "shares" — produced a $140M absurd IV before
   the fix) and **stale-wavg demotion** (BRK-B series ends 2014 → now
   falls through to Yahoo fill, iv 565 vs px 561 sane). Yahoo
   quoteSummary secondary fill (one call/name): sector +
   sharesOutstanding + insider%/institution% — closes the
   owner-alignment gap.
2. `8af27da` — `scripts/vi-us-universe.py` + committed snapshot
   `docs/reports/vi-us-universe-2026-12-14.json`. S&P500 (503) +
   Nasdaq-100 list page (101) → 518-name union; median daily $-volume
   ≥$25M over 63 bars via fetch_bars → all 518 pass. PIT membership =
   **current-constituents snapshot with disclosed survivorship caveat**
   (Wayback-CDX & paid history evaluated, rejected for v1 — rationale
   in module docstring).
3. `2735581` — `scripts/vi-us-score.py` + `scripts/vi-us-validate.py` +
   reports + trail doc `docs/ssot/jobs/analysis/2026-12-14-vi-us-build.yml`.

## Validation result (the done-when evidence)

- `docs/reports/vi-us-scores-2026-12-14.{md,json}` — 85/85 run-2
  overlap names scored, 0 errors, 3 gate-pass (BKNG, CMCSA, T).
- `docs/reports/vi-us-validation-2026-12-14.{md,json}` — Spearman
  **0.55 vs run-2** (directional; different scorer variant + 8% req
  yield), **0.90 v1-vs-v2** on identical EDGAR data, dist mean 62.2 vs
  run-2's 69.7. Pilot cross-check reproduces within ~1-9pts.
- Scorer-canonical: **master v1/v2 confirmed as paper-track truth**;
  run-2 stays exploratory (per pilot recommendation, now evidenced).
- **GO for a future US paper-track card** — promotion itself remains
  a separate decision, per constraints.

## Verify

```
python3 -m unittest tests.test_vi_us_edgar        # 12 tests, offline
python3 scripts/vi-us-score.py --overlap --scorer v1   # reuses caches
python3 scripts/vi-us-validate.py                      # regenerates comparison
```

Caches live under gitignored `data/vi-us/` (facts, bars, constituents);
refresh with `--refresh`. EDGAR pacing ~6 req/s, Yahoo crumb-auth
reused from vi-score.py.

## Lessons

- XBRL "shares" unit is not trustworthy: filers tag wavg in actual
  count OR millions under the same unit — always anchor magnitude on
  the dei cover-page count before trusting share-derived per-share
  values (MCD produced a $140M IV before the rescale guard).
- Stale-series demotion must apply to EVERY fallback input, not just
  dei: BRK-B's wavg-share series silently ends in 2014.
- Yahoo sector labels come from `summaryProfile`, NOT `quoteType`;
  quoteSummary modules must be requested explicitly (vi-score's
  QS_MODULES lacks both quoteType and summaryProfile).
- Wikipedia's Nasdaq-100 article has no constituents table — the list
  lives at `List_of_NASDAQ-100_companies`.
- Stored Yahoo crumb in data/vi-score/yahoo-session.json went stale
  mid-session (401s); `Yahoo(refresh=True)` recovered — transient,
  _get's re-login path handled subsequent calls.
