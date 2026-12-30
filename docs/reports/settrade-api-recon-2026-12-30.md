# SETtrade API recon — 2026-12-30

Reverse-engineered the SETtrade WMA streaming SPA's API surface by driving the
logged-in Chrome session through the AI Hub page-dump bridge (tony-dell,
`127.0.0.1:9876`) and probing `apigw.settrade.com` / `apigwcld.settrade.com`
with synchronous XHR from the page context (`withCredentials`, session cookies).

**Auth model:** everything rides the logged-in browser session — no tokens are
extracted or stored. Market-data WebSocket auth uses
`apigwcld.settrade.com/api/market-data-auth/v1/token?service=DISPATCHER&codeChallenge=…`
(PKCE-style, minted inside the page). REST calls need only the session cookies.

**How to call:** enqueue `eval_js` via `scripts/ops/aihub-cmd.py` (or write to
`~/.local/ai-hub/commands.json` directly) on tab matching `wma1.settrade.com`,
run sync `XMLHttpRequest`s inside the SPA origin. Bridge polls ~60s.

## Verified working (probed 2026-12-30, market closed)

| Endpoint | Method | Returns |
|---|---|---|
| `apigw…/api/marketdata/v14/016/snapshot` | POST `{symbolList:[...]}` | per-symbol init/summary/**bidOffer**/projected — **top-of-book, works pre-market**. `bidOffer`: `bidFlag`/`askFlag` ∈ `ATO`\|`NORMAL_PRICE` (ATO = auction-only order → **pre-open imbalance readable**), `bidPrice/bidVolume/askPrice/askVolume` |
| `apigw…/api/marketdata/v14/016/historical-by-date/{SYM}?isExtended=` | GET | daily bars **~58 trading days only** (isExtended does not deepen) + per-day `pe`, `marketCap`, `dividendYield`, `avgPrice`, `totalValue`. 404 for delisted/renamed symbols |
| `apigw…/api/marketdata/v3/016/quote/{SYM}?market=E` | GET | fundamentals: eps, pe, pbv, **percentYield**, marketStatus |
| `apigw…/api/marketdata/v4/016/static-data/{SYM}?market=E` | GET | ceiling/floor circuit limits, tick size, firstBid/firstAsk, prev close |
| `apigw…/api/marketdata/v14/016/historical-chart/{SYM}` | GET | daily OHLCV bars (observed back to ≥2026-08) |
| `apigw…/api/marketdata/v14/016/intraday-chart/{SYM}` | GET | **current session only** (~135 bars, 3-min), pre-market skeleton before open |
| `apigw…/api/marketdata/v14/016/volume-by-price/{SYM}` | GET | in-session aggregates: `percentBuyVol/SellVol/NoSideVol` at **stock + sector + market** level, `averageBuy/Sell`, sectorName, total buy/sell/noSide volume — **relative-flow feature in one call** |
| `apigw…/api/marketdata/v14/016/volume-by-price-details/{SYM}?numberOfDays=N` | GET | same, N-day window (empty pre-market) |
| `apigw…/api/marketdata/v14/016/market-summary` | GET | SET index + SET50/SET100/etc sub-indices |
| `apigw…/api/marketdata/v4/016/instrument-list/equity` | GET | **full SET instrument list** (names TH/EN, ETF flags) |
| `apigw…/api/marketdata/v4/016/instrument-list/ranking` | GET | ranking type list: most active value/volume, top gainer/loser, top swing |
| `apigwcld…/api/setsmart/v1/016/market-insight?reportDate=YYYY-MM-DD&reportRound=N` | GET | Settrade analyst market report (Thai markdown) |
| `apigw…/api/ereport/v4/016/fis-turnover-stocks` + `/dgw-turnover-stocks` | GET | turnover-tier symbol lists (t1…tn, incl. -F/-O/-W warrants) |
| `apigw…/api/ereport/v3/016/client-account-info/{acct}` | GET | account holder name/ids |
| `apigw…/api/ereport/v4/016/client-account-info/{acct}` | GET | same, v4 |
| `apigw…/api/fis/v5/016/accounts/{acct}/portfolios?accountType=CASH_BALANCE` | GET | cash positions per account |
| `apigw…/api/fis/v5/016/accounts/{acct}/orders` | GET | recent orders (~1-2 days only) |
| `apigw…/api/fis/v5/016/accounts/{acct}/orders/{orderNoFis}/deals` | GET | per-order executions (the fills blotter) |
| `apigw…/api/fis/v3/016/accounts/{acct}` | GET | account summary |
| `apigw…/api/disclaimer/v1/016/CONDY/status` | GET | disclaimer/terms status |

## API families present in the SPA bundle (31)

`cond v1-3, dca v1/v3, dgw v1/v3/v5, disclaimer v1, eform v1, epayment*
(v1-3, deriv/fis/qr), ereport v1/v3/v4, fis v1/v3/v5, fund-ia v2, fund v3,
market-data-auth v1, marketdata v1/v3/v4/v13/v14, marketmaker v1, oam v1,
seos v1/v3/v4/v5, seosd v1-3, setsmart v1, stock-screener v2, streaming-
settings v1, token v1, trd v1, um v1` — plus legacy JSP data endpoints under
`wma1/wwwe40.settrade.com/realtime/streaming7/data/*.jsp`.

Route templates extracted from chunks (c6.js = API client): marketdata v14
has snapshot/ticker/market-ticker/instrument-info (POST, JSON),
market-summary/intraday-chart/historical-chart/historical-by-date/
volume-by-price(-details)/historical-volume-by-price-details/oddlot-
info/oddlot-tickers/options-* (GET); v13 = protobuf variants of
snapshot/ticker/instrument-info/market-summary/market-ticker; v3 =
quote/{sym}, quote-info-index/underlying (POST), instrument-list/*
(protobuf), futures/options quotes; v4 = static-data, instrument-list
(JSON), bond-dealer/*.

ereport v1 has `mktrep/accounts/{acct}/stock-balances`,
`stock-transactions?balanceType=`, `cash-transactions`,
`mktrep/order-no/{orderNo}/deal-histories` — returned ERGW-00 for our
client account (likely market-rep role only). `seosd/v2 …/trade-summaries`
failed with NetworkError (CORS/role). fis/v5 has portfolios/orders/deals
(verified). stock-screener is a separate app (`/realtime/stockscreener/`).

## Not yet working / dead ends

- `instrument-list/ranking/{type}` — path valid (400 moved to groupType
  conversion); needs correct groupType enum, unfound.
- Full 10-level order book: flows over the market-data WS only when the
  SPA's "Bids Offers" page subscribes (`bidsOffers` store,
  `webSocket.pushState`). REST snapshot gives best bid/ask + size only.
- ereport v1 mktrep/* account-history endpoints — ERGW-00 for client acct.
- volume-by-price populated only in-session (empty pre-market).

## Useful for Chaba

- **Pre-market book check**: snapshot endpoint gives live top-of-book
  before open — used 2026-12-30 for BANPU sell-queue read (ask 12.10×42k
  vs bid 12.05×10.2k).
- ** fundamentals cross-check**: v3 quote percentYield/PE/PBV per symbol.
- **market breadth**: market-summary + fis/dgw-turnover-stocks +
  volume-by-price (in-session).
- **intraday-chart**: current-session bars — could supplement the 28-day
  5m panel gap if polled and accumulated daily.
- WS depth capture at 10:00 open remains the path to real order-book stack.

## Addendum — 2026-12-30 pm (first live session + sweep)

- **Auction imbalance confirmed readable**: pre-open snapshot showed BANPU
  `bidFlag=NORMAL_PRICE bidPrice=12.85 bidVolume=31,200` vs ~1.4k sell-side
  ATO interest; the bid vanished before the bell (open flat 12.05–12.10).
  Imbalances can be pulled — treat as context, not signal, until accumulated.
- **All-symbol valuation sweep done**: `historical-by-date` over the 288-name
  `set_pit_stocks_tr` universe → 224 symbols OK (59×404 delisted, 5 empty),
  **12,930 daily rows** (2026-10-01→12-29) with close/totalValue/PE/marketCap/
  dividendYield → `~/set-eval/settrade-valpanel-58d.csv` on tony-dell.
  PE>0 coverage 81%, mcap 100%, yield>0 79%.
- **Flow accumulator shipped**: `scripts/ops/settrade-flow-capture.py`
  captures snapshot+volume-by-price for a 12-symbol watchlist in ONE bridge
  eval (~75s round trip), appends to `~/set-eval/flow/YYYY-MM-DD/flow.jsonl`.
  First capture validated post-close (BANPU: stock sell 54% vs sector buy
  51% — relative-flow divergence persisted into the close).
- **Rate-limit observation**: ~300 GETs across the sweep + ~40 monitor polls,
  zero throttling/429s. Bridge queue serializes with the 30-min portfolio job
  without conflict (all read-only evals).

Caveats: undocumented/internal API — shapes may change without notice;
rate limits unknown but none observed at sweep scale;
all access is session-bound to Tony's logged-in Chrome on tony-dell.
