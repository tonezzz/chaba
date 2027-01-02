# Dispatch outcome — settrade-fills-blotter-e-report-doc-endp-925304 (verify-only re-run)

**Card:** KNB-3393 (follow-up to settrade-aihub-coverage-expansion / OPS-3333)
**Dispatch:** 20261226-100245-follow-up-to-settrade-aihub-co
**Prior delivery:** commit `7cdcc4d8694` (dispatch 20261226-054429), already
merged to `origin/master` at 06:25 +07 — confirmed ancestor of this
worktree's HEAD. This run is Tony's 06:58 manual retry; the work itself
was complete, so this session re-verified live state and closed the loop.

## What this run did

1. Read card comms — confirmed the prior dispatch's `done` comms
   (06:20) and auto-merge (06:25). The retry was triggered after the card
   sat in review; no new spec work was pending.
2. Re-ran `scripts/settrade_aihub_portfolio.py` live from this worktree
   (2026-12-26 ~10:05–10:07 +07, `SETAHP_NO_MDDB=1`, all output/state/fills
   paths redirected into the worktree — zero writes outside):
   - WMA page reachable via AI Hub bridge (eval attempt 2 found the
     React store, 3 equity rows, ฿156,357 book).
   - REST pass healthy — the `x.timeout`-on-sync-XHR bug fix from
     `7cdcc4d` is live: portfolios/orders/ereport all populated.
   - `/orders` still shows only the two cancelled 2026-12-25 BANPU
     orders on acct 2039790 (matched=0); acct 2039791 empty.
   - `fills`: 0 deals / 0 filled orders / 0 pending — **no matched>0
     order exists in the ~1-2d window**, so non-empty `/deals` readback
     remains unverifiable until the first real fill (next trading day,
     Mon 2026-12-29 at earliest — today is Saturday, SET closed).
3. No code changes — deliverable already on master.

## Status of prior deliverables (all on master)

- **(a) fills feed:** `settrade_aihub_portfolio.py` fetches
  `/api/fis/v5/{broker}/accounts/{acct}/orders/{orderNoFis}/deals` for
  every matched>0 order each 30-min cycle, normalizes to the
  `settrade-sync fills.jsonl` schema, dedups via `state.json seen_fills`,
  appends to `~/set-eval/settrade-sync/fills.jsonl` — the file
  `settrade_email_sync` already consumes. Zero consumer changes.
- **(b) e-report docs:** confirmed NOT fetchable in-page — all ereport
  document endpoints are mktrep-scoped (403 ERGW-03 / 404); only
  `client-account-info` readable. Contract notes/e-statements require
  SET's external e-reporting portal (separate auth).
- **Bonus fix in same commit:** removed `x.timeout` on synchronous XHR
  in `apiGet()` — had silently killed the entire REST pass since the
  OPS-3333 merge.
- Findings trail: `docs/ssot/jobs/trading/2026-12-26-settrade-aihub-fills-ereport-findings.yml`
  (incl. `wiring_2026-12-26_pm` block); job note updated in
  `docs/ssot/infrastructure/ssot.jobs.yml`.

## spec_coverage

```yaml
spec_coverage:
  - item: "drive the logged-in WMA tab via AI Hub to Trade Report / Deal Summary / Order History and E-Reporting pages; capture exact XHR endpoints+params"
    status: done
    note: "Carried from 7cdcc4d + findings yml — exhaustive live probing mapped the surface; per-order /orders/{orderNoFis}/deals is the only client fill path; ereport docs mktrep-only. Re-verified live this run: REST pass healthy, /orders window unchanged."
  - item: "(a) wire daily fills into a settrade fill feed to replace the stale settrade-email-sync"
    status: done
    note: "On master (7cdcc4d): per-order deals -> fills.jsonl shared with settrade_email_sync, dedup via state.json, fills/latest in live JSON+MDDB. Live re-run 10:07 +07 confirms pipeline green end-to-end (0 deals — no fills exist yet)."
  - item: "(b) determine whether contract notes/e-statements are fetchable for corporate actions/dividends"
    status: done
    note: "Not fetchable via in-page API (mktrep-scoped 403/404); external SET e-reporting portal required. Recorded in findings yml."
  - item: "verify by reading back non-empty deal data for a known trade date"
    status: partial
    note: "Re-checked live 2026-12-26 10:07 +07: /orders still holds only the two cancelled 2026-12-25 BANPU orders (matched=0); no filled order exists in-window and SET is closed Saturday. First real fill auto-captures; pending_orders surfaces matched>0 orders awaiting deal propagation."
```

## Lessons

- Re-verify before re-implementing: this card's retry fired after the
  work had already merged — `git merge-base --is-ancestor <commit> HEAD`
  + card comms tail is a 30-second check that avoids duplicate work.
- Saturday runs can't close fill-verification spec items — SET equity is
  closed; the ~1-2d `/orders` window only holds Friday's orders and both
  were cancelled. Schedule fill readback verification for a trading day.
- Redirecting `SETAHP_OUT_DIR`/`SETAHP_PORTFOLIO_DIR`/`SETAHP_STATE_DIR`/
  `SETAHP_FILLS_PATH` into the worktree + `SETAHP_NO_MDDB=1` makes the
  portfolio script fully sandbox-safe for dispatch probes.

## Trail

- Prior outcome doc (full detail):
  `dispatch-outcome-20261226-054429-follow-up-to-settrade-aihub-co.md`
- Findings: `docs/ssot/jobs/trading/2026-12-26-settrade-aihub-fills-ereport-findings.yml`
