# Dispatch outcome — vi-th-book-sector-autopsy-does-sector-fi-0df13a

Card: `vi-th-book-sector-autopsy-does-sector-fi-0df13a` (OPS-3315)
Branch: `dispatch/25691226-002424-run-vi-th-pit-book-variant-exc`, commit `c18182d19a0`

## What was done

Ran the sector-filtered PIT-book variant the card asked for, reusing
`scripts/vi-th-pit-book.py` machinery verbatim (imported as a module)
on the **same** score dates (18 quarter-ends 2022-06-30..2026-09-30),
window (2022-01-04..2026-12-14), TR price frame (Yahoo adjclose +
4%/yr proxy, `tr_proxy_yield=0.04`), book rule and COST_RT=0.004 as the
canonical artifact `vi-th-pit-book-tr-2026-12-15.json`. New script
`scripts/vi-th-sector-book.py` builds the pit-leg candidates
(SET50/SET100 members_on ∪ PIT top-80 turnover, 101–108 names/date,
union=147), fetches missing Yahoo caches into the worktree, scores
v1abs + rank metrics (1866 name-dates), resolves sectors
(decay-study scorecard+supplement → live Yahoo `assetProfile` →
`set_pit_sectors.csv` crosswalk + documented ENERG hand-map), and
re-sims three variants × two scorers. Rank scorer is re-ranked
cross-sectionally within each filtered set (correct universe-relative
semantics).

PIT price data came from the shared data tier
(`$DATA_DIR/gold-thb-usd-causality/data/set_pit_stocks`, 254 symbols)
via `--data-dir`; Yahoo timeseries/bars caches were seeded from
tony-dell's `~/CascadeProjects/chaba/data/vi-backtest` (92+91 files)
then 58 symbols fetched fresh. Sector labels: 84 decay-smap, 52
Yahoo-live (assetProfile — `quoteType` no longer carries sector),
9 SET-crosswalk/hand, 4 unresolved (kept; 0 unresolved picks).

## Result — delta vs live book rule

| variant | scorer | total_ret | bench | excess | Sharpe | Δtotal pp | Δexcess pp |
|---|---|---|---|---|---|---|---|
| live | v1abs | −0.2% | −10.6% | +10.4% | 0.09 | — | — |
| **ex-cc-re** | **v1abs** | **+12.6%** | −7.4% | **+20.0%** | **0.24** | **+12.8** | **+9.6** |
| ex-bottom3 | v1abs | +11.3% | −4.8% | +16.1% | 0.23 | +11.5 | +5.7 |
| live | rank | +36.1% | −10.6% | +46.7% | 0.47 | — | — |
| ex-cc-re | rank | +13.0% | −7.4% | +20.4% | 0.26 | −23.1 | −26.3 |
| ex-bottom3 | rank | +4.7% | −4.8% | +9.5% | 0.15 | −31.5 | −37.2 |

- **v1abs (the live book rule): filtered book wins.** Excluding
  Consumer Cyclical + Real Estate adds +12.8pp total return, +9.6pp
  own-bench excess, doubles Sharpe; vs the *live* bench the filtered
  book makes +23.2pp excess. Broad-based (better 2023/2025/2026,
  flat 2022, slightly worse 2024). Real Estate was the real drag —
  38/~200 pick-slots; CC only 4. **The named pair beats bottom-3-rho:**
  adding Utilities gives back ~1.3pp (utilities were net contributors).
- **rank scorer reverses hard** (−23pp/−31.5pp): excluded sectors held
  the recent winners and filtering thins the gated pool (gate 12→6,
  quintile fallback 6→12). Sector exclusion is v1abs-specific evidence,
  not a universal book improvement.
- Reproduction check: live:v1abs rerun matches the published artifact
  to <0.001pp; live:rank −0.3pp (6 delisted names lack Yahoo bar
  caches → PIT-close fallback; noise level).

## Proposal (if filtered book wins — it does, for v1abs)

Add `sector_exclude` to `SHADOW_VARIANTS`/`shadow_select` in
`scripts/vi-paper.py`, variant `v1-exccre` = v1 scorer excluding
{Consumer Cyclical, Real Estate}, racing mark-only — NOT a live-book
gate (single PIT window + rank reversal argue for forward shadow
evidence). Full proposal in the report's Read section.

**Blocker found:** `vi-paper.fetch_sectors` reads `modules=quoteType`,
which Yahoo no longer populates with sector/industry →
`data/vi-paper/sectors.json` is 79/79 null since 2026-12-15 → every
`sector_cap` shadow variant has been a silent no-op (unknown sector →
unique `?sym` bucket → cap never binds). Fix = `modules=assetProfile`
(verified; query1 works, query2 401s).

## Follow-up cards filed (auto-armed)

- **OPS-3399** `vi-paper-fetch-sectors-reads-dead-yahoo-0f4312` (high) —
  fetch_sectors dead-module fix + cache invalidation.
- **OPS-3400** `vi-paper-sector-exclude-shadow-variant-v-fe9ce5`
  (medium) — v1-exccre shadow variant; depends on OPS-3399.

## Deliverables

- `scripts/vi-th-sector-book.py` — the variant runner (reusable for
  other sector cuts; `--data-dir`, `--no-fetch`, `--scorers`).
- `docs/reports/edge-exhaust/vi-th-pit-book-sector-2026-12-26.json` —
  full sims, quarters, by-year, pick sector mixes, deltas, artifact
  check.
- `docs/reports/edge-exhaust/vi-th-pit-book-sector-2026-12-26.md` —
  report with Read section (result + proposal + caveats).
- Worktree caches (gitignored): `data/vi-th-sector-book/` (candidates,
  views, metric rows, TR frame, Yahoo sector cache),
  `data/vi-backtest/` (seeded + fetched Yahoo caches).

## Verify

```
python3 scripts/vi-th-sector-book.py --no-fetch   # reruns sims from
# caches in seconds; writes a fresh dated JSON/MD
# or inspect: docs/reports/edge-exhaust/vi-th-pit-book-sector-2026-12-26.json
# -> sims["ex-cc-re:v1abs"].total_ret == 0.1262, delta_vs_live
```

spec_coverage:
  - item: "Run vi-th-pit-book variant excluding Consumer Cyclical/Real Estate on the same PIT universe/window"
    status: done
    note: "ex-cc-re variant run on identical score dates/window/TR frame; artifact_check reproduces live leg <0.001pp (v1abs)"
  - item: "(or bottom-3 sectors by decay rho)"
    status: done
    note: "ex-bottom3 variant also run (Utilities+ConsumerCyclical+RealEstate); named pair won, bottom-3 gave back ~1.3pp"
  - item: "compare NAV/excess vs live book rule"
    status: done
    note: "delta_vs_live in JSON + MD tables: v1abs +12.8pp total / +9.6pp own-bench excess / +23.2pp vs live bench; rank −23.1pp/−31.5pp"
  - item: "Report delta"
    status: done
    note: "docs/reports/edge-exhaust/vi-th-pit-book-sector-2026-12-26.{json,md} + card comms"
  - item: "if filtered book wins, propose rebalance rule for vi-paper selector"
    status: done
    note: "filtered book wins for v1abs only; proposal = sector_exclude SHADOW_VARIANTS entry v1-exccre (mark-only), carded OPS-3400 + blocker OPS-3399"

lessons:
  - Yahoo quoteSummary `modules=quoteType` no longer returns sector/industry — use `modules=assetProfile` (and query1, not query2 which 401s). `data/vi-paper/sectors.json` was silently all-null, making every sector_cap shadow a no-op.
  - vi-th-pit-book.py caches (candidates/views) are NOT in the shared data tier — only set_pit_stocks is. A variant run must re-score (~147 syms, minutes) but Yahoo timeseries/bars caches on tony-dell's main checkout (`~/CascadeProjects/chaba/data/vi-backtest`) seed most of it; copy them into the worktree first (plain cp refreshes mtime past the 400d staleness gate).
  - Sector-filtered book sims are cheap once views exist: `ptb.simulate(views, filtered_cand, P, cal, scorer, 60, 0.77)` — but the rank scorer must be RE-RANKED within the filtered candidate set (percentile ranks are universe-relative), which needs the raw metric_rows that `build_views` discards — `vi-th-sector-book.build_views_full` returns them.
  - "Exclude bottom sectors" is scorer-dependent: it rescued v1abs (+12.8pp) but destroyed rank (−23pp) because the excluded sectors held the recent winners under rank semantics. Always run both scorers before proposing selector changes.
  - set_pit_sectors.csv (SET taxonomy) can't split ENERG into Yahoo's Energy-vs-Utilities — 8 delisted names needed a hand map; live Yahoo assetProfile covers the listed ones.
