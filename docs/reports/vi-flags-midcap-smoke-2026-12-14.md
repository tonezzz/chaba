# VI forensic flags — 2026-12-14

Layer 1.5 machine half of the Financial-Statement Deep-Read (lesson-c6c510b1be5c). **Additive report only** — not wired into vi-score.py scoring or vi-paper.py selection.

- Universe: 6 TH names (siamchart top-80 turnover)
- Names scored: 6; names with >=1 red flag: 4; insufficient data: 0
- Flag counts: accruals_gap=1, fcf_conversion=1, wc_drift=1, leverage_trend=1, earnings_volatility=3

## Flag definitions (machine half)

| Flag | Metric | Trigger |
|---|---|---|
| accruals_gap | (NI-OCF)/assets trend | NI rising while OCF flat/declining 2+ consecutive years |
| fcf_conversion | cumulative OCF/NI, last 3-5y | <0.8 |
| wc_drift | AR+inventory growth vs revenue growth | WC growing >1.3x revenue 2+ consecutive years |
| capex_trajectory | \|capex\|/D&A + direction | informational only (expansion/harvest) |
| div_coverage | FCF / dividends paid, 3y sums | <1.0 (BANPU trap) |
| leverage_trend | net debt direction + interest coverage | net debt rising while coverage <3x |
| earnings_volatility | NI max/min over window | >3x, or loss year in profitable window |

## Human deep-read checklist (manual layer — run quarterly on ~10 shortlisted names)

1. Notes-section reading: off-balance-sheet items — guarantees, leases, commitments buried in the notes (not on the main page).
2. Auditor judgment: auditor changes, late filings, going-concern warnings, audit opinions.
3. Industry context: is this flag normal for the sector? A shipping firm's wild swings are structural; the same swings at a manufacturer are a warning.
4. Related-party deals: sales to companies insiders own — common in Thai groups; fine when understood, dangerous when hidden.
5. Thai-specific: major shareholders pledging shares (หุ้นจำนำ) — a real SET warning sign not yet in our data.
6. Dividend policy shifts: payout raised in a bad year = confidence or desperation; cut in a good year = hidden stress.
7. Confirm/deny matrix at refresh: price trend x earnings x cash — see lesson-c6c510b1be5c for the full table.

## Flagged names

| Sym | Worst | # | accruals | fcf_conv | wc_drift | div_cov | leverage | earn_vol | capex(traj) |
|---|---|---|---|---|---|---|---|---|---|
| CREDIT.BK | **HIGH** | 3 | med | **HIGH** | med | — | — | — | maintenance |
| PSL.BK | **HIGH** | 2 | — | — | — | — | med | **HIGH** | expansion |
| STGT.BK | med | 1 | — | — | — | — | — | med | harvest |
| TTA.BK | med | 1 | — | — | — | — | — | med | expansion |

## Flag detail (flagged names)

### CREDIT.BK — **HIGH** (3 flag(s))

- `accruals_gap` [**FLAG**]: NI rose while OCF flat/declined for 2+ consecutive years — earnings quality watch
- `fcf_conversion` [**FLAG**]: cumulative OCF/NI = -0.46 over 5y (<0.8) — profits not cash-backed
- `wc_drift` [**FLAG**]: receivables+inventory growing >1.3x revenue for 2+ consecutive years
- `capex_trajectory` [info]: capex/D&A=0.98, capex up -> maintenance (informational)
- `div_coverage` [ok]: FCF/dividends = 6.99 (ttm)
- `leverage_trend` [ok]: insufficient leverage series
- `earnings_volatility` [ok]: NI max/min = 2.1x over 5y

### PSL.BK — **HIGH** (2 flag(s))

- `accruals_gap` [ok]: NI/OCF trends not diverging over last 0 period(s)
- `fcf_conversion` [ok]: cumulative OCF/NI = 1.72 over 5y
- `wc_drift` [ok]: WC/revenue growth divergence in 1/4 periods
- `capex_trajectory` [info]: capex/D&A=2.91, capex up -> expansion (informational)
- `div_coverage` [ok]: FCF/dividends = 1.93 (annual-3y)
- `leverage_trend` [**FLAG**]: net debt rising 2y while interest coverage 1.7x (<3)
- `earnings_volatility` [**FLAG**]: NI max/min = 11.7x over 5y (>3x) — cyclical earnings, scorer-v2 input

### STGT.BK — med (1 flag(s))

- `accruals_gap` [ok]: NI/OCF trends not diverging over last 0 period(s)
- `fcf_conversion` [ok]: cumulative OCF/NI = 1.33 over 5y
- `wc_drift` [ok]: WC/revenue growth divergence in 1/4 periods
- `capex_trajectory` [info]: capex/D&A=0.37, capex down -> harvest (informational)
- `div_coverage` [ok]: FCF/dividends = 1.03 (annual-3y)
- `leverage_trend` [ok]: net debt down, coverage 0.0x
- `earnings_volatility` [**FLAG**]: NI swings through loss years within window (1/5y non-positive) — cyclical earnings, scorer-v2 input

### TTA.BK — med (1 flag(s))

- `accruals_gap` [ok]: NI/OCF trends not diverging over last 0 period(s)
- `fcf_conversion` [ok]: cumulative OCF/NI = 1.95 over 5y
- `wc_drift` [ok]: WC/revenue growth divergence in 1/4 periods
- `capex_trajectory` [info]: capex/D&A=1.41, capex up -> expansion (informational)
- `div_coverage` [ok]: FCF/dividends = 1.26 (annual-3y)
- `leverage_trend` [ok]: net debt up, coverage 3.4x
- `earnings_volatility` [**FLAG**]: NI max/min = 3.2x over 5y (>3x) — cyclical earnings, scorer-v2 input

## vi-paper ledger overlay

Ledger 2026-12-13, NAV 998,497.77 THB, 6 holdings:

| Sym | Weight | Flags | Worst | Price vs 200d | 1y ret |
|---|---|---|---|---|---|
| AEONTS.BK | +16.7% | clean | — | below | -5.5% |
| BBL.BK | +16.7% | clean | — | above | +13.5% |
| RCL.BK | +16.7% | clean | — | above | +49.4% |
| SIRI.BK | +16.7% | clean | — | below | +2.1% |
| SPALI.BK | +16.7% | clean | — | below | -11.6% |
| TOP.BK | +16.7% | clean | — | below | +56.3% |


## Clean names (data present, no red flags)

BAY.BK, TOA.BK

## Caveats

- Timeseries store is shallow: ~4-5 annual FYs + ~7 quarters per type. Trend flags run on annual series; quarterly used for freshness + TTM dividend cross-check only.
- period1/period2 FILTER the store — they do not page deeper. Two windows recover the full ~5y annual depth; nothing older exists on this endpoint.
- Flags are heuristics, not verdicts: a flag means 'read the statements', not 'sell'. Severity is machine-assigned.
- Additive only: NOT wired into vi-score.py scoring or vi-paper.py selection. Flag-vs-outcome correlation evaluated after >=2 quarterly refreshes; gating decision is a separate card.
- Universe = vi-score.py siamchart top-80 turnover (same liquid-SET set as vi-paper.py) — survivorship-biased as documented there.
- Occasional bad ticks exist in the feed (e.g. PTT.BK AR print 2025-12-31) — flags require 2+ consecutive periods, which filters single-point glitches but not persistent ones.
- Banks/insurers lack EBIT/OperatingIncome/CommonStockDividendPaid series on this endpoint: leverage_trend n/a (interest coverage is meaningless for a bank anyway); div_coverage falls back to a TTM estimate = chart dividend-events x shares when the CF type is absent. Financials' OCF/FCF are structurally distorted (deposit/premium float) — accruals_gap, fcf_conversion and div_coverage will fire systematically on insurers/banks; treat with sector context (human layer).

Generator: `scripts/vi-flags.py` (stdlib; reuses vi-backtest.py timeseries fetcher + vi-score.py universe + vi-backtest.py bar fetcher for the ledger overlay). Machine-readable detail: `vi-flags-2026-12-14.json`.
