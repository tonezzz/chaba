# Dispatch outcome — vi-us-extension-build-edgar-adapter-universe-sector-ov-9f3a1c

**Result: no-op — card is a stale duplicate; the entire scope was already
delivered and verified by sibling card
`vi-us-build-edgar-adapter-universe-secto-3c0d75` (OPS-2425, column=done,
merge-sweep verified 2026-12-14 17:03).**

## Timeline that produced the duplicate

- 2026-12-14 14:01 — this card captured via board-api (auto follow-on to the
  design/pilot card's GO recommendation; ref OPS-2275).
- 2026-12-14 16:27 — Tony approved the build; a properly-specced card
  (3c0d75, ref OPS-2425) was created and dispatched the same day.
- 2026-12-14 16:55 — 3c0d75 finished: `vi-us-edgar.py`, `vi-us-universe.py`,
  `vi-us-score.py` + `vi-us-validate.py`, 85-name validation, reports
  committed; auto-merged and verified-done.
- This card (9f3a1c) then sat in backlog and burned two dispatch attempts on
  the devin-lane concurrency cap before this run.

## Scope coverage check (this card's 5 items vs what exists on master)

| Scope item | Delivered by | Evidence |
|---|---|---|
| 1. vi-edgar.py adapter (companyfacts fetch+cache, CONCEPTS fallback, CIK guard, fp==FY, filed-date PIT) | `scripts/vi-us-edgar.py` (782 lines) | `fetch`/`resolve`/`facts` CLI; `CIK_OVERRIDE={"XOM":34088}`; `resolve_cik` checks submissions API for 10-K/10-Q/20-F/40-F; `annual_series` fp=='FY' instant filter + unfiltered fallback; `--asof` filed-date PIT |
| 2. US liquidity universe | `scripts/vi-us-universe.py` | S&P500+Nasdaq-100 Wikipedia constituents → union → median daily $ volume (close×vol, 63 bars) via `candle-backtest.fetch_bars`; output `docs/reports/vi-us-universe-2026-12-14.json` (518 names) |
| 3. Sector-aware overrides | `sector_adjustments()` in `scripts/vi-us-score.py` | Financials → balance_sheet/moat neutralized 0.5 + `iv=iv_earn` (NI-based); REITs → excluded (`reit_ffo_not_modeled`, `--include-reits` escape); Utilities → `fcf_leg_degraded` flag |
| 4. Shares-source fallback | `extract_metrics` shares chain + `yahoo_secondary()` | wavg diluted → wavg basic → fresh dei cover → NI/EPS implied → `yahoo_secondary` sharesOutstanding; same call fills heldPercentInsiders/Institutions (owner-alignment gap) + sector label |
| 5. Validation vs run-2 ~85 names before gate change | `scripts/vi-us-validate.py` + committed reports | `docs/reports/vi-us-scores-2026-12-1{4,5}.{md,json}`, `vi-us-validation-2026-12-14.{md,json}`: 85/85 scored, Spearman ρ=0.55 vs run-2, v1-vs-v2 ρ=0.897, 3 gate-passes; verdict GO-for-future-paper-track-card |
| Canonical scorer decision | documented in `vi-us-score.py` docstring + validation report | master `vi-score.py` v1/v2 = paper-track truth; run-2 dispatch-variant scorer = exploratory |
| Advisory constraint | respected | no `vi-score.py` gate/selection changes; no US names in paper book (a later card `vi-us-shadow-book-start-accumulating-us-7dcd7a` covers the separate shadow-book/promotion track) |

## Verification performed this session

- `python3 -m py_compile` on all four scripts — clean.
- Live SEC check: `vi-us-edgar.py resolve XOM` → CIK 34088 via override,
  guard OK (10-K/10-Q present); `resolve AAPL` → CIK 320193 via
  company_tickers.json, guard OK.
- Worktree clean (0 changes); all deliverable files present on this HEAD.

## Follow-on cards already exist for residual work

- `vi-us-asof-pit-completeness` (done) — PIT price leg + pit_mode stamp.
- `vi-us-shadow-book-start-accumulating-us-7dcd7a` — shadow-book accumulation
  + degenerate-score flags (OPS-2440).
- `vi-us-edgar-fox-shares-0-421-unit-scale-b178e5` — share unit-scale bugfix.

No commits produced — spec satisfied by prior merged work. Card comms posted
with the no-op marker for merge-sweep's verified gate.

lessons:
- Check for a same-scope sibling card before building: this card duplicated OPS-2425/3c0d75 which was created 2.5h after this one and finished the same day — the auto follow-on card and the manually-approved build card raced.
- `vi-us-edgar.py resolve <sym>` is a cheap live smoke test of the CIK guard (SEC submissions API, ~1 req) — good first verification step for any EDGAR-adapter change.
