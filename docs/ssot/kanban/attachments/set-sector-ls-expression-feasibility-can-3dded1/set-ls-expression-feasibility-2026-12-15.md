# SET sector-LS expression feasibility — 2026-12-15

Card: `set-sector-ls-expression-feasibility-can-3dded1` (OPS-2618).
Follow-up to `set-sector-ls-2026-12-15.md` (OPS-2602): gated dollar-neutral
fine-sector mom12 LS beats the live long-only ledger on risk-adjusted
metrics, but the short leg's implementability was the open question.
This report answers: *which structure can actually express the trade?*

## Verdict (up front)

**Stock-borrow LS on SET100 members is FEASIBLE** — and the OPS-2602
caveat was too pessimistic. SET short-sale eligibility is binary
(SET100 constituent / ETF / DR / NVDR), not sector-dependent, and our
entire eval universe *is* the SET50+SET100 PIT union — every name we
might short is eligible by rule. Real borrow cost ~3.5%/yr, 50% initial
margin, on-call recall risk. The eval's 0.45%/month short-leg assumption
is roughly realistic (borrow fee + spread + uptick friction), maybe
slightly conservative for monthly holds.

**Sector ETF pairs are feasible instruments but insufficient
granularity** — only ~7 sector ETFs exist and they don't cover the
fine sectors where the spread actually lives.

**CFD route is index-level only** — offshore brokers offer SET/SET50
index CFDs; no sector CFDs. Not viable for this strategy.

## 1. Stock-borrow LS (SBL) — the real route

### Eligibility (SET rules, verified)

- Short-eligible: **SET100 constituents**, single-stock-future
  underlyings, **ETFs, DRs, NVDRs**. Since April 2025, non-SET100
  "other securities" were removed — eligibility tightened, not loosened.
- Our universe (SET50+SET100 PIT union) ⊂ eligible set **at entry**.
  Caveat: a stock that drops out of SET100 mid-hold becomes
  non-shortable → forced cover. The PIT membership data already tracks
  this; the strategy needs an explicit "cover on demotion" rule the
  eval didn't model.
- Price rules: Zero-Plus Tick normally; **Uptick** (short must be above
  last price) for the day after a ≥10% down close. Affects execution
  quality on exactly the volatile names a LS book touches.
- No shorting in ATO/ATC sessions; prohibited around corporate actions
  (XD/XR/XW) — month-end rebalance dates occasionally collide; needs a
  T-1 check rule.

### Cost reality (broker SBL schedules, verified)

| Broker | Borrower fee | Collateral |
|---|---|---|
| Bualuang | ~3.5% p.a. (daily, on close) | ~50% of borrow value |
| Phillip | 3.5% p.a. "ขึ้นไป" (3.5%+) | IM 50% / MM 40% / FM 30% |
| Kasikorn | principal-facilitator model | collateral earns interest |

- Min borrow 100 shares; **lender can recall anytime** (on-call) →
  forced buyback is a real operational risk the eval can't see.
- Withholding tax 15% applies to the *lending* fee side.

**vs the eval assumption:** 0.45% per month on short-leg turnover.
For a monthly-rebalanced book holding ~7 short positions, borrow fee
≈ 3.5%/yr on ~1× notional ≈ 0.29%/month carry — plus borrow-side
spread/slippage on monthly rolls. **0.45%/month is fair-to-slightly-
conservative.** The +305.5%/Sharpe 0.65 asymmetric-cost result likely
holds, possibly improves.

## 2. Sector ETF pairs — feasible but too coarse

SET sector ETFs (verified live): **ENGYETF** (Energy & Utilities),
**BNKETF** (Banking), **PROPERTY**, **HCETF** (Healthcare), **COMETF**
(Commerce), **TECHETF** (Technology), **GREENETH** (Green Energy), plus
broad TDEX/KTSET100/SETHD/1AMSET50/MIDCAP. ETFs are short-eligible.

Mapping our 21 fine sectors onto them:

- Top-tercile *right now* (CONS, ICT, ETRON, PKG, STEEL, TOURISM,
  PETRO): only **ICT → TECHETF** has a direct ETF.
- Bottom-tercile (FIN −1.7%, FASHION −3.0%, MEDIA, AUTO, HELTH...):
  FIN partially → BNKETF (banks ≠ all financials); FASHION/MEDIA/TOURISM
  → nothing.

The alpha lives in the fine-sector dispersion (CONS +149% vs FASHION
−3%); ETF pairs collapse it to ~7 coarse buckets and would capture
maybe a third of the spread. Verdict: **works as a diluted expression,
not as the strategy.**

## 3. CFD — index-level only

- Offshore CFD brokers (e.g., CoinUnited THAI50, Hantec, FXCG-style)
  offer **SET/SET50 index CFDs** — long/short the index, not sectors.
- Thai SEC does not regulate CFDs; access is via international brokers
  in a regulatory grey zone with counterparty risk.
- No sector-level Thai CFDs found. Verdict: **not viable** for sector
  LS; could only express the market-beta leg, which the strategy
  deliberately removes.

## Recommendation

The gated LS is harvestable **via stock-borrow SBL on SET100 members** —
the same brokers that offer Thai equity accounts (Bualuang, Kasikorn,
Phillip, Maybank) provide SBL. Before treating the eval result as
tradeable, two model upgrades:

1. Add **cover-on-SET100-demotion** rule (PIT membership already
   available).
2. Replace flat 0.45%/month short cost with **3.5%/yr borrow on
   outstanding notional + per-roll spread** — likely *improves* the
   result.

Whether *you* can access SBL depends on your broker account — the card
request captures that. If no SBL access: the LS stays a paper-tracking
hypothesis and the live sector-mom12 long-only ledger remains the only
harvestable expression.

## Sources

- SET short-selling rules + eligible securities:
  set.or.th/en/market/information/trading-procedure/short-selling
- SEC supervision of short selling (eligibility tightened Apr 2025):
  sec.or.th EN Template3 Articles 2025/031025.pdf
- Sector ETF list: setinvestnow.com ETF types; euetfscan.com Thailand
- SBL terms: bualuang.co.th SBL Service Guide; kasikornsecurities.com
  SBL; phillip.co.th/en/sbl
- CFD landscape: daytrading.com/th/cfd; coinunited.io THAI50
