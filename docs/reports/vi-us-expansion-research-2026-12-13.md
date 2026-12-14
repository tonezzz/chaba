# VI-US expansion research — foreign-stock rails for Thai residents

Card: `vi-us-expansion` (OPS-2275) · Date: 2026-12-13 · Type: research only, no build.

## TL;DR / recommendation

- **For the VI project itself, no broker is needed yet.** `vi-score.py`/`vi-backtest.py`
  already score ~89 US large caps through the same Yahoo path as SET; `alphavantage`
  MCP (omen-scoped) adds daily bars/FX. The US *data* leg is plumbing that mostly exists.
  `vi-paper.py` is TH-only by construction — a US paper leg needs a US universe flag,
  a US cost model, and ledger sections, not a broker.
- **If/when real US capital is deployed, primary pick: NEXT INVEST / KTX
  (บล.กรุงไทย เอ็กซ์สปริง)** for a TH-resident retail VI account — zero-friction THB
  funding via Krungthai NEXT, advertised no-minimum commission, free W-8BEN, free
  real-time data, same-day USD deposit, consolidated portfolio view, SEC-TH regulated.
- **Secondary / automation-grade pick: Interactive Brokers** — cheapest at scale,
  best data export (Flex Query/API/CSV) if the VI pipeline ever wants broker-side
  reconciliation; cost is USD-wire funding friction and a US-entity account.
- **TNS Global (Think+ Global)** stays viable as the "same-broker-as-SET" convenience
  rail (acct 2039791) but its site is currently down and exact fees are unverified —
  activate only if the bundle/relationship perks matter; re-check fee table when the
  site returns.
- **Webull Securities (Thailand)** is the strongest pure-fee challenger
  (0.10% no-min US commission, $1 fractional, 24h, SEC-TH entity); worth opening as a
  second rail if KTX's real fee schedule disappoints.
- Skip for this use case: Phillip (50k THB min + 0.20–0.35%), Trading212 (0.15% FX,
  UK entity), AASTOCKS (weak TH onboarding).

## 1. TNS Global Investment / Think+ Global (Thanachart Securities; dev = TTB Wealth Securities)

Verified 2026-12-13 (earlier recon + this pass):

- Product: Nuxt SPA at `global-investment.thanachartsec.com`; trading inside
  "Think+ Global" app. Markets: **9 countries** per archived homepage snapshot
  (2026-06-18); Dec-2025 promo claimed expansion to 10. US, CN, HK, VN confirmed.
- Instruments: US stocks, ETFs, **US fractional shares**; ~24h trading; no minimum
  (promo claim); free transfer fees in/out; US tax filing service ~1,000 THB.
- Fee table: JS-rendered (`Country | Commission | Minimum Commission | Trading
  Currency | Settlement`) + separate FX buy/sell spread table — **exact numbers not
  retrievable**: whole `*.thanachartsec.com` is TCP-unreachable from tony-macbook,
  tony-dell, AND idc02, and even jina.ai's fetcher times out → genuine outage/block,
  not our network. Wayback has only the JS-shell homepage; fee data comes from
  `uat-gateway.thanachartsec.net` API (also down). **Action: re-scrape when site
  returns, or read in-app after activation.**
- Account path: existing TNS acct 2039791 → activate global-investment sub-account.
  Docs: ID card + house-reg copy + bank book + 3-mo statements + W-8BEN (US);
  ~3 business days per broker norms.
- Exportability: TNS already sends structured SETTRADE settlement emails for acct
  2039791 (proven by settrade-email card — 127 fills extracted to trades.jsonl).
  TNS Global almost certainly emits analogous settlement emails → **the existing
  `scripts/lab/settrade_email_ingest.py` pattern likely extends to the US leg with
  minimal work** — verify post-activation. Portfolio-level export: unknown (likely
  PDF statements in Think+ app).

## 2. NEXT INVEST / KTX — บล.กรุงไทย เอ็กซ์สปริง (Krungthai Xspring Securities)

Via Krungthai NEXT app "เป๋าลงทุน" (Pao Invest) — POATANG's investment arm.

- Coverage: **35 markets / 27 countries / 20,000+ securities** (US, HK, VN, …);
  one onboarding → up to 4 accounts (Cash Balance, Cash T+2, TFEX, foreign securities).
- Advertised terms (KTX + Krungthai NEXT marketing, verified): **no minimum
  commission**, W-8BEN fee waived (norm 2,000 THB/3yr), free funding via Krungthai
  NEXT, same-day USD/HKD deposit, in-system real-time FX, real-time market data free,
  ~2-min in-app onboarding. KTX = top-3 TH retail foreign-trading share, >12B THB AUM.
- Caveat: detailed per-market fee schedule not publicly indexed — lives in the
  downloadable "คู่มือลงทุนต่างประเทศ" guide / KTX Inter Trade app (behind login).
  Public API (`appservice.krungthaixspring.com/ktzwebsmart`) cracked 2026-12-13 for
  **market data** (token recipe documented on card); trading UI + fee schedule
  remain behind auth.
- Exportability: consolidated portfolio view in-app; contract notes/statements via
  KTX Inter Trade. Automated export path unproven — weaker than IBKR, similar to
  other local brokers. Email-confirm ingestion plausible but unverified.

## 3. Alternatives (verified from primary sources, 2026-12-13)

| Rail | Entity / regulation | Min deposit | US commission | FX cost | Fractional | Hours | Data export |
|---|---|---|---|---|---|---|---|
| **NEXT INVEST / KTX** | KTX, SEC-TH | none advertised | "no minimum commission" (detail in-app) | in-system real-time FX (spread n/a) | yes | ~24h (US) | app statements; API for quotes only |
| **TNS Global** | TNS, SEC-TH (TTB Wealth dev) | none (promo) | **unverified — site down** | table exists, numbers unread | yes (US) | ~24h | settlement emails likely (SETTRADE precedent); PDF statements |
| **Webull Securities (TH)** | Webull Securities (Thailand), SEC-TH | none (bank min THB 20) | **0.10%** trade value, no min (reg+ext hrs); 0.15% overnight | THB→USD auto-conversion (spread inside rate) | yes, from $1 / 0.0001 sh | 24h | in-app statements (PDF/CSV-grade) |
| **Interactive Brokers** | IBKR LLC (US), SEC/CFTC/FINRA | $0 | Lite **$0** US stocks/ETFs; Pro fixed $0.005/sh min $1 or tiered $0.0005–0.0035 min $0.35 | manual 0.20 bp min $2; AutoFX ~0.03% | yes ($1 min US) | ~24h | **best-in-class**: Flex Query, API, CSV |
| **Trading 212** | Trading 212 UK Ltd (serves TH) | ~€1 | **$0** US stocks/ETFs | interbank **+0.15%** | yes (£1 min) | extended hrs | statements CSV/PDF, moderate |
| **Phillip Securities (TH)** | PhillipCapital, SEC-TH | **50,000 THB** | 0.20% online / 0.35% dealer (US) | multicurrency acct; out-transfer 1,000 THB/round/ccy | via POEMS | market hrs + | POEMS statements, dealer support |
| AASTOCKS | HK broker | varies | per-trade + data fees | n/a | yes | market hrs | weaker TH onboarding — skipped |

Reference local peers found while searching: Kasikorn foreign stocks US = $0.08/sh
(≥$20) / $0.02/sh (<$20), min $4.99; TISCO global US = 8¢/sh, min $4.99 — both
materially worse than KTX/Webull/IBKR for US-only VI use.

## 4. VI-project fit assessment

- **Data path already exists.** `scripts/vi-score.py` header documents US coverage:
  Yahoo chart API (`.BK` + US), quoteSummary crumb auth, fundamentals-timeseries —
  all verified 2026-12-12. `vi-backtest.py` already includes the ~89-name US
  large-cap universe. US names were excluded from the *verdict* (no edge in
  backtest) and from `vi-paper.py` (TH-only by construction: siamchart universe,
  region="TH", 0.15% TH cost), **not** for lack of data.
- **alphavantage MCP** is wired but omen-scoped, allowlisted to daily time series +
  FX/quote endpoints — supplementary, not primary. Free fundamentals continue via
  Yahoo (no key, already cached under `data/vi-score/`).
- **A US paper leg is mostly plumbing**: extend `vi-paper.py` with a US universe
  flag (reuse vi-score's US list), a US cost model (0–0.10% RT depending on rail),
  and either FX-naive returns (consistent with the TH leg's THB-local convention)
  or an FX overlay. No broker dependency until real capital.
- **Broker-side data for reconciliation**: if the pipeline later wants actual fills,
  IBKR's Flex/API export is the only rail with a real programmatic path; TNS Global's
  probable settlement-email pattern is the cheapest local analog (settrade-email
  precedent). KTX/Webull/Trading212 = manual/PDF statements only.

## 5. Open items / verify-later

1. TNS Global fee table + FX spread — re-scrape `global-investment.thanachartsec.com`
   (and `/market/us`) when the site recovers; or read in-app post-activation.
2. KTX per-market commission detail — inside KTX Inter Trade app / guide PDF.
3. Whether TNS Global emits structured settlement emails like SETTRADE — check inbox
   after first US trade.
4. Thai tax treatment of US capital gains/dividends for a TH tax resident —
   W-8BEN covers US withholding (30%→10% dividends); TH-side gains tax needs an
   accountant answer before sizing real money.
5. IBKR Lite availability/commission-free terms for TH residents — verify at
   application (Lite US-stock commission-free is marketed broadly; confirm entity
   terms).

## Sources

- Archived TNS Global homepage (Wayback 2026-06-18) + live reachability tests
  (thanachartsec.com, gateway subdomains, jina.ai reader — all TCP timeout).
- KTX: help.krungthaixspring.com Zendesk API (fee article → guide link);
  mgronline 2024-09-12 KTX H1 report; moneybuffalo NEXT INVEST overview;
  krungthaixspring.com Angular bundle endpoint map; appservice API recipe (card comms).
- IBKR: interactivebrokers.com pricing pages (stocks, spot FX), FAQ AutoFX/fractional.
- Webull TH: webull.co.th/pricing + /en/us-stocks + FAQ (min deposit, fees).
- Trading 212: helpcentre FX-fee article + supported-countries list.
- Phillip TH: phillip.co.th/en/global/stocks + how-to-invest + stock-dca pages.
- VI internals: scripts/vi-score.py, vi-backtest.py, vi-paper.py docstrings;
  docs/ssot/jobs/analysis/2026-12-13-vi-paper-phase3.yml; ssot.mcp.yml alphavantage block.
