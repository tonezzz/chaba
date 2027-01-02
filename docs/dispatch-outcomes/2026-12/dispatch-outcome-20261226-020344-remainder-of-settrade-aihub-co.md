# Dispatch outcome — settrade-aihub-coverage-expansion spec-gap remainder (OPS-3394)

Date: 2026-12-26 ~02:45 +07 · host: tony-omen · branch: dispatch/20261226-020344-remainder-of-settrade-aihub-co

## What changed

Investigation-only dispatch — no code changes. Both uncovered spec items
were resolved to endpoint-level answers by driving the live logged-in WMA
tab through the ai-hub-page-dump-bridge on tony-dell:

1. Clicked Portfolio → **Deal Summary** in the SPA, installed MAIN-world
   `fetch`/`XMLHttpRequest` hooks (`window.__cap`, `world:"MAIN"` eval —
   the isolated USER_SCRIPT world cannot patch page globals) and captured
   the app's own calls: the view fires
   `GET /api/fis/v5/016/accounts/2039790/deal-summary/by-symbol` (plain
   GET, no params, no body).
2. Mined the loaded webpack chunks in-page (sync XHR + regex/indexOf) for
   every `/api/*` template — recovered the full endpoint contract for
   deal-summary, orders/history, orders/{no}/deals, and the entire
   ereport surface (v1/v3/v4).
3. Probed ~30 candidate endpoints live with `withCredentials` sync XHR.

### Findings (fills)

- `equityTradeReport`/`derivativesTradeReport` store keys = order-ticket
  form state (parent finding re-confirmed; the "Place Order / Stop /
  Trailing / Bracket / DCA" tabs own them).
- **Daily fills ARE obtainable**: `GET /api/fis/v5/{broker}/accounts/{acct}/orders/{orderNoFis}/deals`
  → per-order executions (verified 200, `[]` on the two cancelled
  2026-12-25 orders). `GET .../orders/history?extOrderNo={orderNoFis}&tradeDate={YYYY-MM-DD}`
  → per-order history (verified 200; extOrderNo must be the **FIS**
  number 24065 — seos 78436199 → FISGW-01; missing tradeDate → 400).
- `deal-summary/by-symbol` takes **no params** — bundle signature is
  `(base, broker, account)` across fis v1/v3/v5, dgw v1/v3/v5, seos v1;
  POST → 405. It is a current-settlement snapshot
  (`{tradeDate:null, settlementDate:null, fees…, dealSummaryList[]}`),
  NOT a date-range blotter. UI's "Settlement Date" dropdown is disabled.
- `/orders` (already wired) ignores every query param and shows only a
  short recent window (~1-2 days: on Sat it returned only Fri's two
  orders) → the fills job MUST run daily; historical backfill is
  impossible without knowing extOrderNo+tradeDate up front.

### Findings (ereport)

- Client scope exposes ONLY `{v1,v3}/{broker}/client-account-info/{acct}`
  (+ `/deriv/` variant → 403, no permission). v4 adds only
  `fis-turnover-stocks`/`dgw-turnover-stocks`.
- EVERY document endpoint is `mktrep/accounts/{acct}/…` —
  transaction-histories[-excel], cash-transactions, confirmation-report,
  stock-transactions, interest-payments, paydowns, stock-balances,
  withdraws — probed live: v3 → **403 ERGW-03 "user permissions
  mismatch"**, v1 → 404 ERGW-00. These are broker/dealer-console APIs.
- The bundle's `trade-report/*` functions (getTradeReportCPMList,
  placeTradeReport → seos mktrep POST) are market-rep trade reporting.
- **Verdict: contract notes / e-statements / dividends are NOT fetchable
  via the in-page REST API for this login** — they live on SET's external
  e-reporting portal (separate auth). Confirms + endpoint-verifies the
  parent's conclusion.

## Deliverables

- `docs/ssot/jobs/trading/2026-12-26-settrade-aihub-fills-ereport-findings.yml`
  — full endpoint contract, pipeline recommendation, caveats.
- Card comms on `settrade-aihub-coverage-expansion-spec-gap` (this card)
  and `settrade-fills-blotter-e-report-doc-endp-925304` (KNB-3393) with
  the discovered endpoints so its dispatch wires fills without
  rediscovery.

## Verification

All endpoint claims verified live against the logged-in session on
2026-12-26 ~02:05-02:40 +07 (statuses + response heads recorded in the
findings doc). No code changed → nothing to regression-test; the 30-min
`settrade-aihub-portfolio` job is untouched and its last run (01:37)
was green.

spec_coverage:
  - item: "Investigate equityTradeReport blotter → daily fills for the sync pipeline."
    status: done
    note: "Resolved: store key is order-ticket state; real fill path = /orders → /orders/{orderNoFis}/deals (+orders/history?extOrderNo&tradeDate), all verified live. deal-summary/by-symbol is a param-less settlement snapshot. Daily-cadence requirement + no-backfill caveat recorded; wiring delegated to KNB-3393 (comment posted with full contract)."
  - item: "Investigate ereport document fetch (contract notes) for corporate actions."
    status: done
    note: "Resolved: every doc endpoint is mktrep-scoped → 403 ERGW-03/404 verified live; only client-account-info client-readable. External SET e-reporting portal required — recorded on card + findings doc + KNB-3393."

lessons:
  - "aihub eval_js supports world:\"MAIN\" on the WMA page — MAIN-world eval can install fetch/XHR hooks that capture the SPA's own API calls (isolated USER_SCRIPT world cannot patch page globals)."
  - "Bridge/eval results >~20KB get truncated in the output path — chunk bundle-mining probes and keep returns small."
  - "The WMA Deal Summary view fires deal-summary/by-symbol with zero params — bundle function signature (base,broker,account) is the ground truth for whether an endpoint takes filters; GET-only endpoints 405 on POST."
  - "orders/history wants extOrderNo=orderNoFis (the FIS number), NOT orderNoSeos — the two ids differ (24065 vs 78436199) and using the wrong one returns FISGW-01 'FIS Order not found'."
  - "ereport/mktrep/* endpoints exist in the bundle but are broker-console scoped — 403 ERGW-03 for client logins; don't probe them again, the permission boundary is proven."
