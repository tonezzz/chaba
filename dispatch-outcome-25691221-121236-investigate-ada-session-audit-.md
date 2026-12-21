# Dispatch outcome — audit-fail-ada-market-quote (ADA-2907)

Card: `audit-fail-ada-market-quote` — investigate Ada session-audit
signature `fail:ada_market_quote` (`kind='gold'` ->
`{'ok': False, 'error': 'None'}` x3 on 2026-12-20).

## Verdict: BOTH an upstream data gap AND a tool bug

1. **Upstream data gap (primary).** The trade-api the tool was built on
   was **retired 2026-12-12 (OPS-2197)** — quadlet parked on idc03,
   tailscale-serve :9002 removed, `/apps/trade/api/*` Caddy routes
   dropped (`ssot.migrated-units.yml`, `ssot.routes.yml`). The tool's
   default base URL `https://tony-dell.taila0626a.ts.net/apps/trade/api`
   now returns a bare Caddy **404 with empty body for every kind** —
   verified live 2026-12-21. Gold was just the sampled kind; fx/dxy/
   oil/silver/copper/natgas were all equally dead.
2. **Tool bug (the 'None' signature).** In
   `ada-voice/backend/tools.d/ada_market_quote.py::_get()`, the
   HTTP>=400 path did `str(msg) or fallback` with
   `msg = data.get("error")`. A 404 with empty/non-JSON body (or a
   FastAPI `{"detail": ...}` body) leaves `msg=None`, and
   `str(None) == 'None'` is truthy — so the literal string `'None'`
   became the tool's `error` field. The runner then attached the
   `usage` hint, producing the audited
   `{'ok': False, 'error': 'None', 'usage': ...}` shape.

## Fix — staged as ada-voice drop 29 (commit eb84a73 on this branch)

The tool file lives in the **ada-voice** repo, outside this chaba
worktree, so the fix is staged through the established
`integrations/ada-voice/` drop mechanism:

- `integrations/ada-voice/backend/tools.d/ada_market_quote.py` —
  full-file replacement. Same DECLARATION/return contract
  (kind/currency args, ok/kind/quotes with
  label/value/unit/as_of/age_days/stale/prev_*/symbol, ops event on
  transport outage) but the backend moves to the live feeds
  `scripts/ada/market-report-update.py` already uses post-OPS-2197:
  - **fx**: Frankfurter `api.frankfurter.dev/v1` range fixings (same
    24 advertised currencies, USD base)
  - **gold**: api.chnwt.dev `thai-gold-api/latest` (GTA gold_bar sell,
    THB/baht-weight, Buddhist-era update_date parsed to as_of) +
    Yahoo `GC=F` (no XAUUSD spot ticker exists on Yahoo)
  - **dxy**: Yahoo `DX-Y.NYB`; **oil**: `CL=F`+`BZ=F`; **silver**:
    `SI=F`; **copper**: `HG=F` (honest USD/**lb** — the old "USD per
    ton" unit was wrong for COMEX); **natural_gas**: `NG=F`
  - Per-kind series fetch concurrently; partial outages return
    surviving quotes + `unavailable:` note. `_err_text()` extracts
    error/detail/message and falls back to `HTTP <status>` — an error
    can never stringify to `'None'` again. `follow_redirects=True`
    (frankfurter.app 301s); 8s timeout covers measured ~7s
    frankfurter cold starts (warm ~30ms); worst case ~16s < the
    manifest's 20s tool timeout.
- `integrations/ada-voice/backend/tool_guide.ada_market_quote.patch` —
  refreshed error-path guide; `git apply --check` clean vs ada-voice
  main @ f7bc3bbc.
- `integrations/ada-voice/tests/test_market_quote.py` — full-file
  replacement, 14 tests: gold success (thai_gold_bar + gold_spot with
  as_of), edge-404-empty-body -> `HTTP 404` (never `'None'`), FastAPI
  `{"detail": ...}` -> real message, transport outage -> ops event,
  partial outage keeps surviving quotes, fx/dxy/oil, stale flag,
  manifest wiring.
- `integrations/ada-voice/tests/scenarios-live/market_quote.yaml` —
  comment refresh only (assertions unchanged).
- `integrations/ada-voice/README.md` — Drop 29 entry with root cause,
  install steps, verification.
- `docs/ssot/infrastructure/ssot.tools.yml` — `market.quote` backend
  field updated to the new sources + drop-29-pending note.

## Verification

- `pytest integrations/ada-voice/tests/test_market_quote.py` —
  **14 passed, 1 skipped** (manifest test skips outside ada-voice).
- **Live run of `run()` from the worktree against the real sources**:
  gold -> thai_gold_bar 59,350 THB/baht-w as_of 2026-12-21 age 0 +
  gold_spot 3,682.20 USD/oz (prev/change populated); fx THB 34.20 /
  JPY 161.50 (as_of 2026-12-18, age 3); dxy 106.34; oil WTI 81.28 +
  Brent 88.27; silver 43.45; copper 5.53 USD/lb; natgas 3.51 — all
  `ok:true`.
- Reproduced the audited failure live: every `/apps/trade/api/*`
  path -> bare Caddy 404 empty body.
- Follow-up install/deploy card filed: **ADA-2910**
  (`install-ada-voice-drop-29-ada-market-quo-b1ee0c`, queued,
  repo=ada-voice) — apply drop, gates, deploy-ada.sh idc02->idc03,
  replay scenario.

## Not done / handed off

- The drop is **staged, not installed** — ada-voice deploys from
  origin/main and this dispatch can't push; ADA-2910 owns install +
  deploy + live verify. Until it lands, `ada_market_quote` still
  fails live (now with a real error string only after install — the
  deployed copy still has the `'None'` bug).
- `docs/kb/ada-tools-commands.{md,json}` deliberately NOT regenerated
  — the generator reads the ada-voice checkout (12 commits behind
  origin/main here) and produced wholesale unrelated drift; regen
  after the drop installs.
- Grounding check: the degraded-`web_search` gold-price answer can't
  be fully audited from here (needs the session transcript), but the
  restored tool returns grounded quotes so the failure mode that
  produced the ungrounded answer is removed.

spec_coverage:
  - item: "Investigate signature fail:ada_market_quote; decide tool bug / upstream gap / schema issue"
    status: done
    note: "both — trade-api retired OPS-2197 (all kinds 404) + str(None) error-stringify bug; evidence in outcome doc"
  - item: "fix or document and close"
    status: partial
    note: "fix written + staged as ada-voice drop 29 with tests; install/deploy handed to ADA-2910 (different repo, no push allowed)"
  - item: "regression test for kind='gold' success and upstream failure producing non-'None' error"
    status: done
    note: "integrations/ada-voice/tests/test_market_quote.py — test_gold_returns_thai_and_spot + test_edge_404_empty_body_is_real_error + test_fastapi_detail_body_is_real_error; 14 passed"
  - item: "verify grounding (degraded web_search let Ada speak a gold price)"
    status: partial
    note: "tool-side grounding restored + live-verified; the spoken-answer audit needs the idc03 transcript, flagged in card comms"
  - item: "report: this card + CMS page ada-session-audit if the daily audit publishes it"
    status: done
    note: "findings posted to card comms; CMS page is emitted by the daily audit job, not hand-written"

lessons:
  - `str(x) or fallback` is a trap when x can be None — `str(None)` is the truthy string 'None'; check `isinstance(msg, str) and msg` or use `msg if msg else fallback`.
  - trade-api is fully retired (OPS-2197) — any tool/SSOT still pointing at /apps/trade/api is dead; market-report-update.py is the reference implementation for the live sources (Frankfurter + chnwt + Yahoo).
  - frankfurter.dev cold-starts ~7s after idle — 6s timeouts flake; 8s + one retry lands warm (~30ms).
  - ada-voice tool fixes from a chaba dispatch go through integrations/ada-voice/ drops + a follow-up ada-voice-repo card; don't regenerate ada-tools-commands.* against a stale ada-voice checkout (wholesale drift).
