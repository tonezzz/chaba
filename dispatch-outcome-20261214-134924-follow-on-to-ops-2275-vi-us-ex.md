# Dispatch outcome — VI-US extension design + pilot scoring (2026-12-14)

## What was done

Follow-on to OPS-2275 / card `vi-us-extension-design-pilot-scoring-for-761d8c`.
Design-first, pilot-second; **no changes to the live vi-score.py gate or
selection; no US names enter the paper book.**

1. **Design doc** — `docs/reports/vi-us-extension-2026-12-14.md`:
   - Fundamentals: SEC EDGAR `companyfacts` recommended over Yahoo for US
     (free, keyless, per-fact `filed` dates → PIT-capable, ~10y annual
     depth). Yahoo stays for prices/trend + gap-fill fields.
   - Currency: scores are unitless ratios — USD scoring needs no FX
     conversion; USD/THB is a portfolio-sleeve decision, not a score input.
   - Universe: S&P500+NDX100 constituents filtered by median daily $
     volume via existing `fetch_bars`.
   - Sector: keep Yahoo quoteType labels (consistent with run-2/vi-assess);
     GICS not worth a paid source now.
   - Subscore→source map completed; flagged no-clean-equivalent legs:
     insider %, bank/financial semantics (net debt, EBITDA, FCF, interest
     coverage), REIT FFO-vs-FCF, utility capex tagging gaps.
2. **Pilot** — `scripts/vi-us-edgar-pilot.py`: imports `vi-score.py`
   `score()`/`intrinsic_value()` unmodified; extracts the same metric
   dict from EDGAR companyfacts. 12 names across sectors (JPM BAC CAT HON
   MSFT WMT KO JNJ XOM NEE PLD V) scored under master scorer v1 and v2.
   Result: **0/12 gated** (consistent with efficient US large caps;
   run-2 had 5/84 under a different scorer). Metrics sanity-checked vs
   known fundamentals — divergences exactly at the flagged legs.
3. **Recommendation: GO** — worth a build card (~3–4 dispatch units:
   EDGAR adapter, US universe, sector overrides, validation). Jobs trail:
   `docs/ssot/jobs/trading/2026-12-14-vi-us-extension-design-pilot.yml`.

## Files

- `docs/reports/vi-us-extension-2026-12-14.md` — design + pilot table + go/no-go
- `scripts/vi-us-edgar-pilot.py` — advisory pilot scorer (stdlib only)
- `docs/reports/vi-us-edgar-pilot-v{1,2}-2026-12-14.json` — pilot output
- `docs/ssot/jobs/trading/2026-12-14-vi-us-extension-design-pilot.yml` — trail
- `data/vi-us-pilot/` (gitignored) — EDGAR companyfacts cache + bars cache

## How to verify

```
python3 scripts/vi-us-edgar-pilot.py            # ~1 min, cached EDGAR facts
python3 scripts/vi-us-edgar-pilot.py --scorer v2
```

EDGAR facts were fetched live to `data/vi-us-pilot/facts/` (re-fetch by
deleting the file; script does not auto-fetch — cache-first by design).

## Lessons

- SEC `company_tickers.json` can map a ticker to a non-filing holdco —
  XOM → CIK 2115436 (Form-4-only); verify the CIK files 10-K/10-Q via
  submissions API before trusting companyfacts.
- companyfacts instant facts mix quarterly BS dates — filter `fp=='FY'`;
  filers also migrate tags, so pick the candidate reaching the latest FY
  (V's `StockholdersEquity` goes stale at 2011).
- `*DividendsPerShare*` XBRL tags are unreliable (quarterly rate tagged
  on FY facts) — derive DPS from `PaymentsOfDividends` ÷ wavg shares.
- dei `EntityCommonStockSharesOutstanding` can be years-stale (V: 2010) —
  guard by recency vs latest FY end; keep a shares fallback chain
  (wavg → dei-fresh → NI/EPS implied → manual).
- Bank/REIT names break FCF/EBITDA-based legs by construction — any US
  scorer needs sector-aware overrides before the gate means anything.
