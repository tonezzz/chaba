# SET options/volatility feasibility probe

Card: `set-options-vol-feasibility` (OPS-3357)
Date: 2026-12-25 · Author: Devin session (inline — dispatch fleet saturated)
Scope: PROBE ONLY — can we get SET options data good enough to evaluate
vol-premium / skew / VRP strategies under the 5-gate contract?

## Verdict: **COLLECT-FORWARD (free) — proceed to a bounded screen; paid backfill only if the screen shows promise**

The TFEX public API already serves everything needed for forward
collection at zero cost, and ~2 years of backfill. Deep history (19y)
is purchasable but should wait for evidence — same elimination-cheap
ordering as every other God.

## What exists

Thailand has **no single-stock options**. The listed option complex on
TFEX (Thailand Futures Exchange):

| Product | Underlying | Style | Since | Notes |
|---|---|---|---|---|
| **SET50 Index Options** | SET50 Index | European, THB 200/point, cash-settled | 2007-10-29 | S50C/S50P series; 3 nearest months + quarterly months; strike interval 10 pts |
| Currency Options | FX pairs (USD/THB etc.) | — | — | secondary interest for gold/THB lab |
| (no options on) | Sector Index Futures, Single Stock Futures, gold | — | — | futures only |

For vol-premium work the SET50 Index Options chain is the venue.

## Data sources — verified live 2026-12-25

| Source | History | Latency | Creds | Verdict |
|---|---|---|---|---|
| **TFEX public API** `tfex.co.th/api/set/tfex/marketlist/TXI_O/options-trading` | n/a (snapshot) | ~real-time/delayed | cookie+uuid header only | **FULL CHAIN daily** — all months/strikes/C/P, volume, OI, ATM (~190KB JSON). Verified live. |
| **TFEX public API** `…/series/{SYMBOL}/historical-trading?fromDate&toDate` | **~2y rolling** (floor ≈ 2024-12-25); per-contract full trading life if queried within window | EOD | same | **Per-series OHLCV for options AND futures.** Verified: S50Z26C970/P970 live series, S50M26 futures 242 rows back to 2025-06-27. Expired-series 404s beyond retention. |
| `…/series-search/instrument-type` + `…/series-search/active-series` | n/a | n/a | same | **Series enumeration** for the collector — no guessing of symbols needed. |
| SET historical data request (set.or.th) | **Options EOD by series from Oct 2007**; USD 200 per year-of-data, emailed within 7 business days | EOD | payment | Deep backfill: 5y (2021–26) ≈ USD 1,000; full ~19y ≈ USD 3,800. PSIMS-Derivatives variant may add more fields. |
| SET ODQ API subscription | forward EOD, all derivative series | daily ~18:30 | THB 2,000/month (~USD 55) | Cheaper forward path than scraping, but the public API is free — prefer collector. |
| Yahoo `SET50.BK/options` | — | — | — | **Dead end** — page exists, chain empty; Yahoo does not carry TFEX options. |
| stooq / investing.com | — | — | — | No TFEX options coverage found. |
| TFEX website monthly/yearly reports | aggregates only | — | free | Market stats, not per-series prices — useless for backtest. |
| Our infra: WMA `derivativesTradeReport` | Tony's own fills only | — | existing | Not market data; useful only for execution-cost realism if Tony trades TFEX. KAsset/settrade flows are equity-only. |

## Key mechanics discovered

- The existing `experiments/chirp-market-pilot/fetch_tfex_s50.py`
  (OPS-2748) already implements the session-cookie + `x-client-uuid`
  pattern for the per-series endpoint — extending it to options is a
  small delta, not new infrastructure.
- Chain snapshot gives OI/volume per strike — enough to define
  tradable, liquid contracts (filter OI>~500, volume>0).
- Historical-trading payload is OHLCV only (`hasThbSettlement:false`,
  `unit:"Point"`) — **no IV/settlement column**. Implied vol must be
  computed from option prices + SET50 index history (we have the index)
  + a THB rate proxy. Standard, but adds a model layer — flag it.
- Retention boundary measured: S50Z25 futures returns full life from
  2024-12-27; S50Z24 returns only its final 3 sessions; S50M24 and older
  return nothing. **Floor ≈ 2024-12-25, rolling ~2y.**

## What this unlocks (candidate evals, all needing registration first)

1. **Vol risk premium / put-write** — short OTM SET50 puts vs realized
   vol; the classic index-option harvest. Needs full chain history.
2. **VRP spread timing** — implied (computed) vs realized vol as a
   *regime input* for existing sleeves (meta-policy OPS-2712 consumes
   this as a feature, not a standalone strategy).
3. **Skew/crash-hedge timing** — put-call IV skew extremes as a
   risk-off signal for the equity books.
4. **USD/THB currency options** — secondary; relevant to gold-THB lab
   hedging questions.

## Recommended path

1. **Now (free):** card a collector — daily job extending the
   fetch_tfex_s50.py pattern: (a) pull `options-trading` chain snapshot,
   (b) pull `historical-trading` for every active S50 series, (c) append
   JSONL under `data/tfex/options/`. ~2y backfill available immediately
   for all live series; forward accumulation makes the deep set free.
2. **First screen (once ~6-12mo accumulated, or on the 2y backfill now):**
   VRP level + put-write variant vs cost model — cheap, kills or
   confirms before any spend.
3. **Only if screen survives:** buy SET historical backfill
   (USD ~1,000 for 2021–26) to extend the sample for purged-WF.

## Cost/execution notes

- Contract: THB 200/index-point; tick 0.1 pt = THB 20. Retail-accessible.
- Fees: broker commission + TFEX/clearing fees are published percentages
  of premium — source exact schedule from any TFEX broker page at eval
  time; order-of-magnitude ~0.05–0.15% of premium round-trip + min fees.
  Options on index = no borrow, no early-exercise (European), physical
  settlement is cash — clean contract for backtesting.
- Execution realism caveat: Thai index options are thin outside ATM
  strikes; the OI filter in the collector spec is mandatory, not
  optional.

## Registry note

`deferred_or_reference` entry added: `set-options-vol` — feasibility
probe complete, collect-forward path defined, no strategy scored yet.
