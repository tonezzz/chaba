# Dispatch outcome — gold_THB flat-sleeve expression feasibility (OPS-0141)

## What changed

- New report: `docs/reports/set-gold-sleeve-feasibility-2026-12-18.md`
  (committed on `dispatch/25691218-201346-follow-up-to-ops-2623-merged-d`,
  commit 506b65f779a). No code changes — research deliverable only.

## Result

Per-instrument verdict for delivering the OPS-2623 `gold_thb` sleeve
(XAUUSD × USDTHB, 100% weight during the 102 FLAT months / 19 episodes,
avg 5.4mo, longest 17) at Thai retail:

- **PoTang "gold" = Gold Wallet** (Krungthai platform routing to shops
  YLG/MTS/Aurora) — no proprietary desk, no gold passbook, no CFD.
  96.5% (บาททอง, THB-native) + 99.99% (oz, USD via eFCD/KTB special FX),
  min ~0.1 บาททอง (~6k THB), zero commission, ~19h/day.
- **YLG Gold Wallet bar96: HARVESTABLE, cheapest measured** — RT spread
  0.116–0.124% already measured in `docs/kb/gold-trading-ylg.md`
  (~2.5× cheaper than the eval's 0.15%/side). Tony already has the
  account (member 00231489).
- **GLD.BK (KTAM Gold ETF Tracker): HARVESTABLE, portfolio-native** —
  only live liquid SET gold ETF (GOLD99/KG965 dead, BCHAY/TGOLD
  unverified); unhedged (FX Hedging 0.00% per KTAM factsheet) so its THB
  price IS the tested gold_THB composite; ~5–15M THB/day liquidity;
  costs ~0.5–0.7% per crossing (~1.7–2× model) + ~0.82%/yr fee —
  immaterial vs the +650pp edge. Trades via existing TTB account.
- Physical bars/ornaments dominated or fail (~2–5% ornament RT);
  K-GOLD-A mutual fund FX-hedges → wrong sleeve (gold_USD not
  gold_THB); eToro residency-blocked for Thais (SEC alert, re-verified
  in the OPS-2618 memo); gold-miner equity (THL/NEM/Zijin DRs) and BTC
  are different expressions needing their own evals.
- Cost math: ledger has 36 flat↔invested crossings; model drag ~10.8%
  cumulative. GLD.BK adds ~+14–21pp — composite ~+990% instead of
  +1010%, still decisively beats cash. Verdict robust to realistic costs.
- **Recommendation for the paper ledger's instrument field**: keep
  `flat_sleeve: gold_thb` marks; record
  `flat_sleeve_instrument: "GLD.BK"` (alt `"gold-wallet-ylg-bar96"`) —
  one comment line in ssot.jobs.yml set-sector-paper block suffices.

## How to verify

- Report: `docs/reports/set-gold-sleeve-feasibility-2026-12-18.md`
- GLD liveness: https://www.set.or.th/th/market/product/etf/quote/GLD/price
  (live quote, ~1–3M units/day, 2026-12-18)
- KTAM factsheet: FX Hedging 0.00%, SPDR feeder ≥80%, fee 0.82%
- YLG measured spread: `docs/kb/gold-trading-ylg.md` + public board
  `register.ylgbullion.co.th/api/price/gold`
- Crossing count: 36 transitions in
  `~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv`

lessons:
- SET has exactly ONE live liquid gold ETF: GLD.BK (KTAM, unhedged
  SPDR feeder = gold_THB). GOLD99/KG965 are dead; BCHAY status
  unverifiable — always check liveness before recommending an ETF.
- "PoTang gold" is not a PoTang product — it's Gold Wallet routing to
  YLG/MTS/Aurora shops; 96.5% book quotes THB natively (no FX leg),
  USD book settles via KTB eFCD at a special rate.
- KTAM publishes an "FX Hedging %" stat in fund factsheets — check it
  before assuming a THB gold fund gives unhedged gold_THB exposure
  (K-GOLD-A hedges → wrong sleeve).
- eToro remains residency-blocked for Thai residents (SEC alert) —
  "eToro reactivating" does not change that without a non-TH entity.
