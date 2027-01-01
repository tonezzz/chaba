# Dispatch outcome — settrade-aihub-coverage-expansion (OPS-3333)

Date: 2026-12-25 ~23:00 +07 · host: tony-omen · branch: dispatch/20261225-222753-from-live-store-probe-of-the-l

## What changed

`scripts/settrade_aihub_portfolio.py` — the 30-min WMA extractor now captures
three new surfaces in the same eval_js pass:

1. **All equity accounts.** The React store walk is unchanged, but the eval now
   also reads `mmCore.accountData` (accountEquityList/DerivList/FundList +
   default/current account) and calls the SPA's own apigw REST endpoints via
   synchronous XHR (same session cookies, `withCredentials`):
   `GET /api/fis/v5/{broker}/accounts/{acct}/portfolios?accountType=CASH_BALANCE`
   and `.../orders` for **every** equity account under the login — no UI
   account switching needed. Verified live: 2039790 (3 positions, ฿156,357) and
   2039791 (empty `portfolioList`, matching Tony's 14:45 confirmation — it is
   the pay-2-days-later credit-cycle account).
2. **Order blotter.** REST `/orders` per account + the store `orderStatus.*`
   lists (equity/condition/derivatives/DCA/all — covers surfaces REST lacks).
   Normalized into `live.orders` / `catalog.orders` with open_orders,
   stale_open_orders (balance>0 and trade_date < today), store_open_orders,
   store_lists counts. New MDDB doc `orders/latest`. TG alert (throttled
   ALERT_REPEAT_S, market-hours gated) when stale working orders exist —
   the "forgotten order" case.
3. **eReport client info** (`ereport/v3/{broker}/client-account-info/{acct}`)
   captured into `live.ereport` / `catalog.ereport`.

Output shape: `set_positions_aihub.json` `accounts[]` is now **per-account**
(real account numbers, was a single `"merged"` entry). Positions carry
`account` + `px_src` (`settrade-wma` for store-overlaid marks on the current
account, `settrade-apigw-rest` for REST-only rows). `account_registry`,
`orders`, `ereport` sections added with `src`/`as_of` freshness tags.

MDDB `settrade-portfolio`: `account/<acct>` per account (was selected-only),
`equity/<SYM>` (or `equity/<acct>/<SYM>` on cross-account symbol collision),
`orders/latest`, richer `snapshot/` and `catalog/index`. Stale-doc deletion
migrated from ticker set to doc keys (`position_keys` in state.json, legacy
`ticker` fallback). `ssot.mddb-write-door.yml` note updated for new keys.

`experiments/gold-thb-usd-causality/live/set_positions_risk.py` — was the only
consumer hard-requiring `account=="merged"`; now unions positions across
`accounts[]`. portfolio_pulse.py and my_portfolio.py already iterate
`accounts[]` — compatible unchanged.

Bug fix: `_bridge_local()` now verifies `GET /status` returns
`service == "ai-hub-page-dump-bridge"` — a stale `~/.local/ai-hub/` dir on
tony-omen (cookie-bridge host) was hijacking enqueue into a file nothing
reads (my first test run timed out enqueueing locally).

## Verification (live, 2026-12-25 ~22:50 +07)

- Full pipeline run from tony-omen against the real bridge: store found,
  REST portfolios+orders for both accounts, wrote live+catalog JSON.
- `set_positions_aihub.json`: 2 accounts (2039790: 3 pos ฿156,356.52;
  2039791: 0 pos), orders 2 cancelled BANPU (open=0, stale=0), ereport info
  populated, total MV unchanged ฿156,356.52.
- MDDB run: **8 put / 0 del** → settrade-portfolio (account/2039790,
  account/2039791, equity/{BANPU,BLISS,WIN}, orders/latest,
  snapshot/2026-12-25, catalog/index).
- `py_compile` clean on both touched scripts; write-door YAML parses.

## Blotter / ereport feasibility findings (recorded per DONE WHEN)

- **equityTradeReport / derivativesTradeReport in the store are order-ticket
  state** (symbol/side/volume/price form fields), NOT blotters — the spec's
  hope that they hold the intraday blotter is disproven.
- Real blotter candidates from the SPA bundle: `deal-summary/by-{symbol,order,
  deal}` under `/api/{fis,seos,dgw}/v{1,3,4,5}/{broker}/accounts/{acct}/` and
  `getInvestorDeals` → `/api/seos/v{4,5}/{broker}/deals?accountNo=&orderNo=
  &lastTradeId=&pageSize=`. Probed live: `fis/v5 .../deal-summary/by-symbol`
  → **200 with valid schema** (fees + `dealSummaryList`) but **empty for every
  param combo tried** (tradeDate/settlementDate/from-to/pageSize/symbol);
  by-deal/by-order 404 under fis; seos account-scoped → 403 "Invalid front
  type" (acct is FIS front); `/deals` paths 404. Param contract unresolved —
  likely needs the Deal Summary UI's exact call (date/settlement scope or
  POST). **Follow-up filed: KNB-3393** (drive the WMA Trade Report/Deal
  Summary/E-Reporting pages via AI Hub, capture exact endpoints, then wire
  fills + contract notes).
- **ereport**: API exposes only `client-account-info` (v1/v3/v4 all 200;
  `/deriv/` variant 403 — no deriv e-report permission). Contract notes /
  e-statements are NOT in this API — the module links to SET's external
  e-reporting portal. Document fetch = external portal auth, out of scope
  for the in-page REST pattern. Same follow-up card.
- marketSummary.setMarketData: still empty on this page (unchanged).

## Deploy note

No new job — the existing `settrade-aihub-portfolio.timer` on tony-dell picks
up the new code on the next `chaba-repo-sync` (exec checkout `~/CascadeProjects/
chaba` on dell). First post-merge run will write the new doc keys; the
`position_keys` migration deletes nothing incorrectly (legacy `symbols`
fallback maps to the same `equity/<SYM>` keys).

spec_coverage:
  - item: "Extract account 2039791 book (switch account in UI or find store-level account selector; verify with real positions count). Merge into set_positions_aihub.json accounts[] + MDDB."
    status: done
    note: "No UI switch needed — mmCore.accountData registry + apigw /portfolios per account. 2039791 verified empty live (REST portfolioList=[]); both accounts in accounts[] + MDDB account/* docs."
  - item: "Capture orderStatus open-order counts into the catalog doc (alert when nonzero/forgotten)."
    status: done
    note: "live/catalog orders section (REST /orders per acct + store orderStatus lists), MDDB orders/latest, state.json counts, TG alert on stale_open_orders>0 (market-hours, 4h throttle)."
  - item: "Investigate equityTradeReport blotter → daily fills for the sync pipeline."
    status: partial
    note: "Store equityTradeReport = order-ticket state, not blotter (disproven). Order blotter captured via /orders; true fills need deal-summary/deals param discovery — KNB-3393 filed."
  - item: "Investigate ereport document fetch (contract notes) for corporate actions."
    status: partial
    note: "ereport client-account-info captured; doc endpoints absent from API (external SET e-reporting portal) — KNB-3393 filed."
  - item: "Each new surface: freshness tag + consumer wiring per existing px_src/mark_src pattern."
    status: done
    note: "px_src settrade-apigw-rest/settrade-wma on positions; src+as_of on orders/ereport/registry sections; consumers read px_src/accounts[] unchanged (set_positions_risk patched for per-account shape)."

lessons:
  - "aihub eval_js is synchronous-only — async/await returns 'async results unsupported'; use sync XMLHttpRequest with withCredentials for in-page API calls (apigw.settrade.com accepts the WMA session cookies cross-origin)."
  - "_bridge_local() must verify the /status service name, not just commands.json existence — tony-omen has a stale ~/.local/ai-hub dir (cookie-bridge) that silently swallows enqueues."
  - "The WMA React store's equityTradeReport/derivativesTradeReport are order-ticket form state, not blotters — don't trust key names, dump the structure."
  - "SPA bundle grep (performance resource .js + regex for /api/ paths) recovers endpoint templates the store doesn't expose — deal-summary/*, /deals, ereport v1/v3/v4."
  - "fis deal-summary/by-symbol answers 200 with valid schema but empty dealSummaryList for all tried params — endpoint exists, param contract (likely settlement-scoped via the Deal Summary UI) still unknown."
