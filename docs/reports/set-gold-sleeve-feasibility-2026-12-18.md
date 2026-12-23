# Gold_THB flat-sleeve expression feasibility — 2026-12-18

Card: `gold-thb-flat-sleeve-expression-feasibil-49a12a` (OPS-0141).
Follow-up to OPS-2623 (`set-flat-regime-defensive-2026-12-18.md`):
the gated sector-mom12 book + gold_THB sleeve composites to
**+1010% / Sharpe 0.73 / maxDD −26.6% / Calmar 0.48** vs cash
+358% / 0.55 / −44.1% / 0.18 across the 102 FLAT months
(19 episodes, avg 5.4 months, longest 17). OPS-0135 has wired the
forward-OOS paper ledger (`--flat-sleeve gold_thb`,
`ledger_sector_sector-mom12-flatgold-oos_mom12_regime6m_flat-gold_thb.csv`).

This memo answers the same question OPS-2618 answered for SET
shorts: **what instrument actually delivers gold_THB exposure at
retail in Thailand, and at what cost?** Research only — public fee
schedules + one already-measured account (YLG Gold Wallet). No
login required.

## Verdict (up front)

**Two harvestable expressions; one is already in Tony's stack.**

1. **YLG Gold Wallet 96.5% via PoTang — cheapest measured retail
   gold_THB.** Round-trip cost *measured* at ~0.12% (70–75 THB spread
   on ~60.3k THB/บาททอง, `docs/kb/gold-trading-ylg.md`) — roughly
   **2.5× cheaper than the eval's 0.15%/side assumption**. THB-native
   quote, fractional tickets from ~0.1 บาททอง (~6k THB), ~19h/day
   trading, no custody. Tony already holds an account (member
   00231489, ~66 BG). **Recommended paper-ledger instrument: this,
   or GLD.BK — see §5.**
2. **GLD.BK (KTAM Gold ETF Tracker) — the portfolio-native SET
   expression.** Only surviving liquid gold ETF on SET; unhedged
   (FX Hedging 0.00% per KTAM factsheet) so THB price = XAUUSD ×
   USDTHB = the exact tested sleeve; trades on the same TTB
   settlement rail as the sector book. Costs ~0.4–0.6% per
   flat↔invested crossing (~1.5–2× model) + ~0.82%/yr fund fee —
   still a rounding error against the +650pp edge.

Everything else is dominated or blocked: physical bars/ornaments
(cost more for the same exposure + custody), PoTang has no
proprietary gold desk/passbook/CFD (Gold Wallet *is* the product),
GOLD99/KG965/BCHAY/TGOLD are dead or unverified, K-GOLD-A hedges FX
(wrong sleeve — that's gold_USD not gold_THB), eToro is
residency-blocked for Thais, and gold-miner equity / BTC are
*different* expressions needing their own evals.

## What "PoTang gold" actually is

PoTang (เป๋าตัง, Krungthai NEXT) does not run its own gold desk.
Its gold product is **Gold Wallet** — a Krungthai-built platform
(live since 2022, >200k accounts) that routes orders to partner
gold shops **YLG, MTS Mae Thongsuk, Aurora**. Verified specs
(krungthai PR + shop docs, Feb 2024 / Dec 2026):

- Products: 96.5% gold (บาททอง, Thai standard) and 99.99% gold
  (troy oz, LBMA standard), both in one wallet.
- Currencies: **THB and USD both supported.** The 96.5% book quotes
  THB per บาททอง natively (YLG's `YLGBGUSD` — the exact series in
  the KB doc); the 99.99% book quotes USD spot (`YLGOZUSD`) or THB.
  USD settlement runs through a Krungthai **eFCD account** (BOT-
  authorized for gold, per MTS x KTB) at a "special" KTB FX rate —
  cheaper than counter FX but the exact spread is unpublished.
- Minimums: 0.1 บาททอง (~1.52 g, ~6k THB today) / 0.05–0.1 oz.
- Fees: **zero commission** — spread-only. Bank transfer in/out
  free. Physical redemption via the shop with a บล็อก/-making fee
  (~100–300+ THB, weight-dependent).
- Hours: Mon–Fri 07:00–02:00 ICT (~19h) — wider than SET hours.
- Order types: market + limit (ตั้งราคา) + pending orders.

There is **no separate PoTang gold passbook (ออมทอง)** — the
wallet's gram balance is the savings vehicle (shop-branded
ออมทอง products like YLG's exist but are the same spread economics
with narrower apps). There is **no PoTang XAU/USD CFD or forex
desk** — "spot" exposure inside PoTang = the Gold Wallet oz quote,
unlevered, physically-backed by the shop.

## Per-instrument survey

### 1. YLG Gold Wallet 96.5% (PoTang) — HARVESTABLE, cheapest measured

| item | value |
|---|---|
| exposure | 96.5% gold priced in THB/บาททอง ≈ XAUUSD×USDTHB×0.965×0.4729 — tracks gold_THB (constant ~3.5% purity discount is a level effect, not a return drag) |
| cost | **measured RT 0.116–0.124%** (public board `register.ylgbullion.co.th/api/price/gold`, 2026-12-09/10; `docs/kb/gold-trading-ylg.md`); buy fills verified ±0.5% of GC=F parity |
| per-side equiv | ~0.06% vs model 0.15% → **~2.5× cheaper than modeled** |
| min ticket | 0.1 บาททอง ≈ ~6,000 THB |
| THB path | none needed — native THB quote; USD book optional via eFCD + KTB special FX |
| switch friction | trivial — app order, ~19h/day window; monthly cadence is nothing |
| hold suitability | excellent — digital balance, no custody; physical redemption optional |
| caveats | app-side quote ≠ public board on sells (unverified — stress bound 0.25% RT still beats model); quotes are shop prices, GC=F basis ~+0.4–0.6% (cancels in RT P&L); single-shop counterparty (YLG) — MTS/Aurora spreads unmeasured |

This is the expression the existing `gold-lab` infra already
prices and reconciles (`ylg_email_sync.py`, gold-ledger CSVs,
`paper_trade.py --cost-rt 0.0012`).

### 2. GLD.BK — KTAM Gold ETF Tracker (SET) — HARVESTABLE, portfolio-native

| item | value |
|---|---|
| exposure | feeder ≥80% into SPDR Gold Trust (LBMA gold); **FX Hedging 0.00%** (KTAM factsheet 2026-09-30) → THB NAV = XAUUSD×USDTHB = **exact tested sleeve** |
| cost | TTB Wealth commission 0.15% (Cash Balance) / 0.20% (Cash Account) + SET fees ~0.007% + ETF spread ~0.1–0.2% → **~0.25–0.37%/side**, ~0.5–0.7% per crossing vs model 0.30% |
| fund fee | ~0.82%/yr total per SET factsheet (incl. SPDR's ~0.40%); Yahoo net shows 0.49% — use 0.8%/yr conservative |
| min ticket | 1 unit ≈ 4.90 THB; practical min = TTB 50 THB/day min commission → ~17–33k THB/order |
| THB path | none — SET trades THB; unhedged USD exposure *is* the sleeve |
| liquidity | ~1–3M units/day ≈ **5–15M THB/day** (~$140–430k), AUM ~1.4B THB, price 4.90 (52wk 4.72–6.94), live quote 2026-12-18 |
| hold suitability | excellent — T+2 settle into the same brokerage account as the sector book; atomic switching |
| caveats | SET hours only (09:30–16:30); thin top-of-book (bid 4.89×100u) — use limit orders for size; other gold ETFs dead (§3) |

### 3. Other SET gold ETFs — DEAD / UNVERIFIED

SET listed four gold ETFs in 2011 (SET CMO statement): **GLD**,
**GOLD99** (ThaiDEX, One Asset — physical bars custodied at TMB),
**KG965** (K-Gold, KAsset), **BCHAY** (Bualuang CHAY, 96.5% domestic
bars). Current state:

- **GOLD99**: dead — Yahoo shows 0.0000/0 volume; treat as delisted.
- **KG965**: dead — Bloomberg "Liquidated"; last trade Sep 2017-ish.
- **BCHAY**: last confirmed alive end-2023 (KGI annual report lists
  it as a PD fund); current quote unverifiable — **treat as not
  investable**. If it still exists it holds domestic 96.5% bars and
  would be a gold_THB expression, but GLD dominates it on
  verification, liquidity and fee disclosure.
- **TGOLD** (Thanachart Gold ETF, registered 2012): no live quote
  found; SET InvestNow's "อยู่ระหว่างจัดตั้ง" note is stale.
- Daily-dealing mutual funds (not exchange-traded): **K-GOLD-A(A)**
  (~9.8B THB, feeder to SPDR GLD) — but it **FX-hedges**, so it
  tracks gold_USD-ish THB-hedged returns, *not* the unhedged
  gold_THB sleeve. **KT-GOLDUH-USD-A** (KTAM unhedged feeder, USD
  class, min $10) is gold_THB-equivalent but settles in USD —
  dominated by GLD.BK for a THB book.

### 4. Physical gold (bars / ornaments) — HARVESTABLE but dominated

- Bar 96.5% at shops/banks: buy/sell spread ~100–200 THB per
  บาททอง (~0.17–0.35% RT, Gold Association posted prices; the
  association widened the *ornament* reference spread to 200 THB in
  Feb 2026). No making charge on bars, but buyback is at the shop's
  bid and you must physically transact (branch visit or shipped
  bars) — incompatible with a monthly-switching systematic sleeve.
- Ornaments (ทองรูปพรรณ): effective RT ~2–5% (making charge paid
  on buy, never returned on buyback — worked example in Thai gold
  guides shows ~4.9%). **Reject for this use.**
- Gold Wallet physical redemption is the same economics plus a
  บล็อก fee — only relevant if the sleeve ever wants deliverable
  gold, which it doesn't.

Verdict: bars are harvestable but strictly worse than Gold Wallet
digital (same 96.5% exposure, looser measured spread, custody and
logistics). Not recommended.

### 5. eToro — BLOCKED for Thai residents

- eToro lists XAUUSD CFD (published spread ~0.01% ≈ $0.40/oz;
  brokerchooser measured ~$1.03/oz ≈ 0.026% + overnight financing)
  and real GLD shares. But **eToro does not accept Thai residents**
  (SEC Investor Alert 2021-07-21; re-verified in
  `set-short-leg-feasibility-2026-12-18.md` §Q2). Tony's "eToro
  reactivating" note conflicts with this — if the account runs
  under a non-TH residency it's grey-zone counterparty risk, and
  CFD financing on ~5-month holds adds a carry cost the eval never
  modeled. **Paper-only; not the expression.** Worth a one-line
  check of which entity/residency the reactivated account uses —
  but it doesn't change the recommendation.

### 6. Different expressions — NEED THEIR OWN EVAL

- **Gold-miner equity**: SET has no clean gold miner — **THL**
  (Tongkah Harbour, listed since 1981) is diversified (Loei gold
  subsidiary + tin + real estate + a bitcoin-mining sub "Crypinvest").
  SET DRs of **Newmont (NEM23/NEM06)** and **Zijin (ZIJIN*)** give
  foreign miner equity in THB, but miners are equity beta with
  idiosyncratic risk — they did not earn the tested sleeve's
  return, they *are* a different bet. Would need its own backtest.
- **BTC proxy**: BTC/THB trades on Thai exchanges, but BTC is not
  gold — correlation is regime-dependent and it adds exchange/
  custody risk for no tested edge. Reject as a substitute.

## Cost reality vs the model

Model convention (`set_flat_regime_defensive.py` /
`set_sector_paper.py`): `0.15% × |Δw|` per weight change. A
flat↔invested crossing turns over 100% twice (sell book + buy
sleeve, or reverse) → **0.30% of book per crossing**. The ledger
has **36 crossings** (19 flat episodes) → ~10.8% cumulative modeled
drag, already netted inside the +1010% composite.

| expression | sleeve-leg cost per crossing | vs model | extra drag over 36 crossings | verdict on cost |
|---|---|---|---|---|
| Gold Wallet bar96 (YLG) | ~0.12% RT measured | **0.4×** | **−6pp better** | cheaper than model |
| GLD.BK via TTB | ~0.5–0.7% | ~1.7–2.3× | +7–14pp + ~7pp fee drag ≈ **+14–21pp** | ~1.5–2× modeled, immaterial vs +650pp edge |
| physical bar 96.5% | ~0.2–0.35% | ~0.7–1.2× | ~0 to +2pp | cost-OK, logistics kill it |
| ornament gold | ~2–5% | ~7–17× | +60–170pp | **fails** |
| eToro XAUUSD CFD | ~0.03–0.1% + financing ~3–6%/yr on notional during hold | mixed | financing dominates | blocked anyway |

Even at the pessimistic end (GLD.BK ~2× model + fees), the
composite gives back ~20pp of +650pp incremental return — the
sleeve verdict is **robust to realistic retail costs**. The only
expressions that break the economics are ornaments and anything
charging per-month carry.

Monthly-switch friction vs the 0.15%/side assumption: the eval
assumes monthly marks and pays only at boundaries; every candidate
above can execute a full-book switch within one SET session or one
app order, so timing risk is nil. The binding costs are the
per-side spread/commission (table above) and, for GLD.BK only, the
~0.8%/yr fee accrual during ~5-month holds (~0.35% per episode —
small).

## Recommendation

**Paper-ledger instrument field: `GLD.BK` (KTAM Gold ETF Tracker)
as primary, `YLG Gold Wallet 96.5% (PoTang)` as the measured-cheap
alternate.**

Rationale:

- `gold_thb` marks = XAUUSD×USDTHB synthetic. **GLD.BK is the only
  live, liquid, verifiable instrument whose THB price IS that
  composite** (unhedged feeder to SPDR Gold Trust, FX Hedging
  0.00%). It settles through the same TTB account as the sector
  book — the flat↔invested switch is two ordinary SET orders.
- YLG Gold Wallet is cheaper per switch (measured 0.12% RT vs
  ~0.5–0.7%) and already operational in Tony's stack — but it is a
  different settlement rail (Paotang e-wallet ↔ KTB), quotes are
  shop-side (app-vs-board sell side unverified), and it concentrates
  counterparty risk in one gold shop. Both are defensible; GLD.BK
  is the cleaner "instrument" for a systematic ledger because its
  price is public, regulated, and daily-settled.
- Concretely: keep `flat_sleeve: gold_thb` in the ledger (marks
  unchanged); record the real-world mapping as
  `flat_sleeve_instrument: "GLD.BK"` with alt
  `"gold-wallet-ylg-bar96"` — one comment line in the
  `set-sector-paper` jobs.yml block (~line 6477) suffices; a
  summary-JSON field is a trivial follow-up if wanted.
- Rejected: physical bars/ornaments, PoTang passbook (doesn't
  exist), PoTang CFD (doesn't exist), GOLD99/KG965/BCHAY/TGOLD
  (dead/unverified), K-GOLD-A (FX-hedged = wrong sleeve), eToro
  (residency-blocked), gold-miner equity/BTC (different expression
  — card a separate eval if wanted).

## Sources

- OPS-2623 report + eval: `docs/reports/set-flat-regime-defensive-
  2026-12-18.md`, `experiments/gold-thb-usd-causality/research/
  set_flat_regime_defensive.py`, `live/set_sector_paper.py`
  (`load_sleeve`); ledger transition count measured this session
  from `~/set-eval/paper/ledger_sector_sector-mom12_mom12_
  regime6m.csv` (36 crossings, 19 episodes).
- YLG Gold Wallet measured spread + account facts:
  `docs/kb/gold-trading-ylg.md` (bar96 RT 0.116–0.124%, member
  00231489, public quote API).
- PoTang Gold Wallet spec: krungthai PR (prachachat/moneylife,
  2024-02-12), mtsgold.co.th MTS x KTB pages, ylgcorporation.co.th
  buy-gold-paotang guide (96.5% + 99.99%, USD+THB, mins, eFCD/BOT),
  dailynews.co.th comparison (no commission, bank fees free,
  บล็อก 100–300+ THB, KTB special FX).
- SET gold ETFs: set.or.th GLD factsheet/quote (live 2026-12-18,
  fee 0.82%, session hours); KTAM factsheet PDF (FX Hedging 0.00%,
  SPDR feeder ≥80%); SEC fund registry + KGI 2023 annual report
  (original four-ETF roster); Yahoo/Bloomberg (GOLD99, KG965 dead);
  mondovisione SET 2012 statement; setinvestnow ETF guide.
- TTB Wealth commission: mitrade.com broker-fee comparison 2026
  (Cash Balance 0.15% / Cash Account 0.20%, min 50 THB/day waived
  e-docs); SET fees ~0.007% per mitrade table.
- Physical gold spreads: thongroo.com TH spread explainer;
  xn--42cf1c8b7b6ab.com making-charge guide (~4.9% ornament RT
  example); dailynews Gold Association spread 100→200 THB (Feb
  2026).
- eToro: etoro.com fee pages (GOLD ~0.01% published) +
  brokerchooser measured ~$1.03/oz + financing; Thai-residency
  block per SEC Investor Alert 2021-07-21 (already verified in
  `set-short-leg-feasibility-2026-12-18.md`).
- Gold miners: tfiic.org equity detail (THL); TradingView TH
  precious-metals DR list (NEM, ZIJIN).

## Verify

```bash
# ETF liveness/liquidity (public, no login):
#   https://www.set.or.th/th/market/product/etf/quote/GLD/price
#   https://www.ktam.co.th/document_fund/fundfactsheet/Factsheet_th_GLD.pdf
#   (FX Hedging 0.00%, mgmt fee, SPDR feeder policy)
# Gold Wallet public board (YLG quotes, no login):
#   curl -s https://register.ylgbullion.co.th/api/price/gold \
#     -H 'Referer: https://www.ylg.co.th/'
# Crossing count behind the cost table:
python3 - <<'EOF'
import csv
rows=list(csv.DictReader(open('/home/tony/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv')))
inv=[int(r['invested']) for r in rows]
print('transitions', sum(a!=b for a,b in zip(inv,inv[1:])))
EOF
```
