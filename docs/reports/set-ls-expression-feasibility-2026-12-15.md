# SET sector-LS expression feasibility — 2026-12-15

Card: `set-sector-ls-expression-feasibility-can-3dded1` (OPS-2618).
Follow-up to `set-sector-ls-2026-12-15.md` (OPS-2602): gated dollar-neutral
fine-sector mom12 LS beats the live long-only ledger on risk-adjusted
metrics, but the short leg's implementability was the open question.
This report answers: *which structure can actually express the trade?*

**Update (2026-12-15 21:08 ICT):** Tony confirmed access — SET via TTB
account, gold/USDTHB/foreign via PoTang, eToro reactivating. TTB Wealth
Securities is verified on the SEC licensee register with **Securities
Borrowing and Lending (Principal and Agent)** (register updated
2026-12-03), so SBL is available pending account-level activation.
See §1.4.

## Verdict (up front)

**Stock-borrow LS on SET100 members is FEASIBLE** — and the OPS-2602
caveat was too pessimistic. SET short-sale eligibility is binary
(SET100 constituent / ETF / DR / NVDR / SBL-underlying), not
sector-dependent, and our entire eval universe *is* the SET50+SET100 PIT
union — every name we might short is eligible by rule. Real borrow cost
~3.5%/yr, 50% initial margin, on-call recall risk, plus a tightening
regulatory regime in 2026–27 (see §1.5). The eval's 0.45%/month
short-leg assumption is roughly realistic (borrow fee + spread + uptick
friction), maybe slightly conservative for monthly holds.

**Sector ETF pairs are feasible instruments but insufficient
granularity** — only ~7 sector ETFs exist and they don't cover the
fine sectors where the spread actually lives.

**CFD route is index-level only** — offshore brokers offer SET/SET50
index CFDs; no sector CFDs. Not viable for this strategy.

## 1. Stock-borrow LS (SBL) — the real route

### 1.1 Eligibility (SET rules, verified)

- Short-eligible: **SET100 constituents**, underlyings of Single Stock
  Futures / DW / ETF, plus **ETFs, DRs, NVDRs** as "other products".
- Since **April 16, 2025** the list was tightened: non-SET100
  large-cap/liquid common stocks were REMOVED (KorSor.(Wor) 004/2025).
  Eligibility only shrank — SET100 membership is now the whole ballgame
  for single stocks.
- The eligible list is published semi-annually (**Jan 1–Jun 30** and
  **Jul 1–Dec 31**) with mid-cycle adjustments — see
  set.or.th/en/market/information/securities-list/short-selling-eligible-list.
- Our universe (SET50+SET100 PIT union) ⊂ eligible set **at entry**.
  Caveat: a stock that drops out of SET100 mid-hold becomes
  non-shortable → forced cover. The PIT membership data already tracks
  this; the strategy needs an explicit "cover on demotion" rule the
  eval didn't model.
- Price rules: **Zero-Plus Tick** normally (short ≥ last price); **Uptick**
  (strictly above last) for the day after a ≥10% down close, reassessed
  daily. Affects execution quality on exactly the volatile names a LS
  book touches. Note: prior to Nov 16, 2026 the Uptick rule applied more
  broadly; SET revised it to the current conditional form.
- No shorting in ATO/ATC sessions; prohibited around corporate actions
  (XD/XR/XW) — month-end rebalance dates occasionally collide; needs a
  T-1 check rule.

### 1.2 Cost reality (broker SBL schedules, verified)

| Broker | Borrower fee | Collateral |
|---|---|---|
| Bualuang | ~3.5% p.a. (daily, on close) | ~50% of borrow value |
| Phillip | 3.5% p.a. "ขึ้นไป" (3.5%+) | IM 50% / MM 40% / FM 30% |
| Kasikorn | principal-facilitator model | collateral earns interest |
| Krungsri | principal model, both lender+borrower sides | cash collateral |

- Min borrow 100 shares; **lender can recall anytime** (on-call) →
  forced buyback is a real operational risk the eval can't see.
- Withholding tax 15% applies to the *lending* fee side.

**vs the eval assumption:** 0.45% per month on short-leg turnover.
For a monthly-rebalanced book holding ~7 short positions, borrow fee
≈ 3.5%/yr on ~1× notional ≈ 0.29%/month carry — plus borrow-side
spread/slippage on monthly rolls. **0.45%/month is fair-to-slightly-
conservative.** The +305.5%/Sharpe 0.65 asymmetric-cost result likely
holds, possibly improves.

### 1.3 Pair-trade structure — compliant

Long top-tercile sector basket (cash equities) vs short bottom-tercile
basket via SBL on SET100 members is a standard, legal structure: no
portfolio margining exoticism needed, just a normal margin account with
an SBL agreement. The only structural friction is borrow availability
on specific names — SET100 membership guarantees *eligibility*, not
*lender inventory*. In practice SBL desks quote on request; illiquid
borrow can cost more than 3.5% or be unavailable for a given name/day.
Mitigation: EW basket of ~7 bottom-tercile sectors' members means the
short is diversified across ~30–40 names, so single-name borrow failure
is diluted, not fatal — but the model must allow substituting the next-
best eligible name in the same sector when a borrow is refused.

### 1.4 Tony's account access (confirmed 2026-12-15)

- **SET: TTB account → TTB Wealth Securities.** Verified on the SEC
  licensee register: Securities Borrowing and Lending **(Principal and
  Agent)** among its licenses (register dated 2026-12-03). To activate:
  sign the SBL agreement at TTB Wealth + post collateral (~50% IM on
  borrow value per standard Thai SBL terms).
- Gold/USDTHB/foreign equities: PoTang; eToro reactivating (foreign
  only — irrelevant to the SET LS leg).
- Net: **the short leg is a real, licensed, accessible channel — the
  gated LS result is harvestable, not paper-only**, once SBL is
  activated on the TTB account.

### 1.5 Regulatory drift to model (new since OPS-2602)

- **Jan 1, 2027:** SEC revised SBL/short-selling rules — brokers must
  verify share availability across domestic AND overseas pools, tighter
  locate/KYC checks; aimed at duplicate-lending and naked-short
  loopholes. Expect stricter borrow availability confirmation and
  possibly higher fees. Source: thai.news wrap of SEC notifications.
- **Nov 16, 2026:** SET revised short-sell price rules to the current
  Zero-Plus Tick / conditional-Uptick form (relaxes the previous
  blanket Uptick). Mildly positive for execution.
- Both argue for re-checking the 0.45%/month short-cost assumption
  annually rather than treating it as permanent.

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
not as the strategy.** ETFs remain useful as *substitutes* inside the
stock-borrow basket when a single-name borrow is unavailable.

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
and Tony already has the channel: TTB Wealth Securities is SEC-licensed
for SBL (Principal and Agent). Before treating the eval result as
tradeable, two model upgrades:

1. Add **cover-on-SET100-demotion** rule (PIT membership already
   available) + **borrow-refusal substitution** within the same
   bottom-tercile sector.
2. Replace flat 0.45%/month short cost with **3.5%/yr borrow on
   outstanding notional + per-roll spread** — likely *improves* the
   result. Re-validate after the Jan 2027 SBL rule tightening lands.

Remaining gate is operational, not research: activate the SBL agreement
with TTB Wealth, confirm borrow availability/fee quotes on a sample of
bottom-tercile names, then wire `set_sector_ls_paper.py` with the two
model upgrades above.

## Sources

- SET short-selling rules + eligible securities:
  set.or.th/en/market/information/trading-procedure/short-selling
- SEC supervision of short selling (eligibility tightened Apr 2025):
  sec.or.th EN Template3 Articles 2025/031025.pdf; KorSor.(Wor) 004/2025
- Eligible-list cadence (semi-annual + mid-cycle):
  set.or.th/en/market/information/securities-list/short-selling-eligible-list
- SBL/short-sale tightening effective 2027-01-01 + Nov-2026 price-rule
  revision: thai.news "Thailand Tightens Short-Selling and SBL Rules"
  (2026-12-03); SET circular attachment-file/379.pdf
- TTB Wealth SBL license: SEC Thailand licensee register via
  thailicensecheck.com (Securities Borrowing and Lending, Principal and
  Agent; register updated 2026-12-03)
- Sector ETF list: setinvestnow.com ETF types; euetfscan.com Thailand
- SBL terms: bualuang.co.th SBL Service Guide; kasikornsecurities.com
  SBL; phillip.co.th/en/sbl; krungsrisecurities.com SBL
- CFD landscape: daytrading.com/th/cfd; coinunited.io THAI50
