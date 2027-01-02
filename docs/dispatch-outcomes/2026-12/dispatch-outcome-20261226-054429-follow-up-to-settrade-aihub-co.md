# Dispatch outcome — settrade-fills-blotter-e-report-doc-endp-925304

**Card:** KNB-3393 (follow-up to settrade-aihub-coverage-expansion / OPS-3333)
**Dispatch:** 20261226-054429-follow-up-to-settrade-aihub-co
**Commit:** `7cdcc4d8694` on `dispatch/20261226-054429-follow-up-to-settrade-aihub-co`

## What changed

### 1. Wired daily fills into the shared fills feed (spec item a — done)

`scripts/settrade_aihub_portfolio.py`:

- `EXTRACT_JS` REST pass now, after fetching `/orders` per account, GETs
  `/api/fis/v5/{broker}/accounts/{acct}/orders/{orderNoFis}/deals` for
  every order with `matched > 0` (cap 20/account to bound eval time).
  `/orders` covers only ~1-2 days and ignores all query params, so the
  30-min cadence is what makes this a real blotter.
- `_fills_section()` normalizes each execution into the
  `settrade-sync fills.jsonl` schema (`_norm_fill`: quantity,
  unit_price, amount_thb, direction, drcr, fee_*, net_amount_thb,
  trade_date, plus order_no_fis/order_no_seos and raw `deal_raw` so the
  first real fill teaches the exact schema). Defensive key picking —
  the deal payload has never been observed non-empty.
- `emit_fills()` appends new rows to
  `~/set-eval/settrade-sync/fills.jsonl` — **the same file
  `settrade_email_sync._iter_fills` already reads** when rebuilding
  `set_positions_live.json`. The consumer needed zero changes: aihub
  deal executions now flow into the daily positions rebuild, which is
  the actual "replace settrade-email-sync" wiring. Dedup is
  sha1(acct|orderNoFis|raw-deal) persisted in `state.json seen_fills`
  (cap 4000) — required because each fill is seen ~48x/day.
- Live JSON + MDDB gained a `fills/latest` doc (n_deals,
  n_filled_orders, pending_orders, per-fill table). Orders with
  matched>0 but still-empty `/deals` surface in `pending_orders`
  every cycle instead of being silently dropped.
- Env escape hatch: `SETAHP_FILLS_PATH`.

### 2. Fixed a live outage found during verification (bonus, significant)

`apiGet()` set `x.timeout = 10000` on a **synchronous** `XMLHttpRequest`
— sync XHR rejects the timeout property with `InvalidAccessError`, so
**every** apigw REST call in the eval pass has been dead since the
OPS-3333 merge: portfolios/orders/ereport all returned the exception.
The `/orders` blotter and account 2039791's book were silently never
captured. Fix: removed the line (sync XHR has no timeout knob anyway).

Verified live from the worktree (06:16–06:18Z, `SETAHP_NO_MDDB=1`,
isolated out/state dirs): orders populated for **both** accounts
(2039790: 2 cancelled BANPU orders; 2039791: empty), ereport
client-account-info populated — REST fully restored.

### 3. Endpoint surface exhausted (spec item b — done, reaffirmed)

Additional live probes this session closed the remaining surface:
seos/v4+v5 account deal-summary → 403 SEOSGW-00 "Invalid front type"
(FIS-front account); seos `/deals` → 404; seosd → 401 GWD-02;
fis/v5 trades/deals/executions/fills/order-history → 404;
fis/v5 deal-summary/by-order|by-deal → 404; dgw → CORS NetworkError;
`orders/history` requires extOrderNo(orderNoFis)+tradeDate — per-order
lookup only, no lister; `epayment-fis/v3 .../transactions` → 200 but
cash DEPOSIT/WITHDRAW only; `epayment/v2` → 403 EPGW-004.

**Verdict:** per-order `/orders/{orderNoFis}/deals` is the ONLY
client-readable fill surface. **Contract notes / e-statements are NOT
fetchable** via this API — all document endpoints are mktrep-scoped
(403 ERGW-03 / 404) for the client login; only `client-account-info`
is readable. Corporate actions require SET's external e-reporting
portal (separate auth) — out of scope for the in-page REST pattern.

## Verification

- `python3 -c "import ast; ast.parse(...)"` clean; SSOT pre-commit
  validation passed.
- Live run of the patched script green end-to-end (extract → build →
  write → mddb skipped → emit → state).
- `_fills_section` + `emit_fills` exercised on a synthetic 2-deal
  payload: rows match the `settrade_email_sync` consumer contract
  (direction/qty/px/fees/ISO trade_date) and dedup correctly blocks
  re-append on second pass (2 new → 0 new).
- **Not verified against real deal data:** no `matched>0` order exists
  in the ~1-2d `/orders` window (both recent orders cancelled), so no
  non-empty `/deals` payload could be captured. The wiring captures
  the first real fill automatically; `deal_raw` preserves the schema
  either way, and `pending_orders` surfaces matched orders whose deals
  haven't propagated.

## How to verify after merge

1. `render-jobs.py --host tony_dell --ids settrade-aihub-portfolio --install`
   is NOT needed — the unit already exists; the next repo-sync +
   30-min timer run picks up the new script.
2. After the next trading day with a fill: check
   `~/set-eval/settrade-portfolio/latest.json` → `fills.rows` /
   `fills.pending_orders`, `fills/latest` in MDDB, and new lines in
   `~/set-eval/settrade-sync/fills.jsonl` with `"source":"settrade-aihub"`.
3. `settrade-email-sync` (daily 06:45) rebuilds `set_positions_live.json`
   from the same fills.jsonl — aihub fills appear there with no change.

## spec_coverage

```yaml
spec_coverage:
  - item: "drive the logged-in WMA tab via AI Hub to Trade Report / Deal Summary / Order History and E-Reporting pages; capture exact XHR endpoints+params"
    status: done
    note: "Prior dispatch + this session's exhaustive live probing mapped the full surface; per-order /orders/{orderNoFis}/deals is the only fill path; ereport doc endpoints confirmed mktrep-only (403/404). Findings in docs/ssot/jobs/trading/2026-12-26-settrade-aihub-fills-ereport-findings.yml"
  - item: "(a) wire daily fills into a settrade fill feed to replace the stale settrade-email-sync"
    status: done
    note: "settrade_aihub_portfolio.py now appends normalized deal executions to ~/set-eval/settrade-sync/fills.jsonl — the exact file settrade_email_sync consumes; dedup via state.json; fills/latest in live JSON + MDDB. Verified live + synthetic end-to-end; real-deal schema pending first fill (deal_raw preserved)"
  - item: "(b) determine whether contract notes/e-statements are fetchable for corporate actions/dividends"
    status: done
    note: "Not fetchable via in-page API — all ereport doc endpoints mktrep-scoped (403 ERGW-03/404); only client-account-info readable. External SET e-reporting portal required. Recorded in findings yml + card comms"
  - item: "verify by reading back non-empty deal data for a known trade date"
    status: partial
    note: "Endpoint verified 200 and returns [] for cancelled orders; /orders window holds only 2026-12-25 orders (both cancelled, matched=0) — no filled order exists to read back. First real fill will be captured automatically; pending_orders surfaces matched>0 orders awaiting deal propagation"
```

## Lessons

- Sync `XMLHttpRequest` in page context throws `InvalidAccessError` on
  `x.timeout` — the whole REST pass died silently for a day; check
  `rest_status`/`rest` payloads in live JSON when REST sections go
  empty.
- `/orders/{orderNoFis}/deals` is the only FIS-equity fill surface;
  `/orders` window is ~1-2 days with all query params ignored —
  capture must run every cycle or fills are lost.
- `epayment-fis` transactions are cash DEPOSIT/WITHDRAW only — not a
  trade blotter.
- Deal-summary endpoints are settlement snapshots (param-less
  by-symbol); seos investor deal paths are front-type-blocked for FIS
  accounts.

## Trail

- Findings + wiring notes:
  `docs/ssot/jobs/trading/2026-12-26-settrade-aihub-fills-ereport-findings.yml`
  (`wiring_2026-12-26_pm` block)
- Job spec updated: `docs/ssot/infrastructure/ssot.jobs.yml`
  `settrade-aihub-portfolio` note now documents the fills feed.
- Card comms posted at start (endpoint exhaustion + bug find) and end
  (outcome summary).
