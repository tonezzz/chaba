# Dispatch outcome — vi-quality-value PIT fundamentals audit (2026-12-18)

## What was done

Read-only PIT/lookahead audit of the `vi-quality-value` God
(`incubate-paper`, first quarterly mark ~March 2026) per card
`vi-quality-value-pit-fundamentals-audit-11cc80`. Answered all four scope
questions with file/line and recomputed evidence:

1. **PIT universe** — two panels exist. Live `vi-paper.py` uses today's
   siamchart top-80 turnover snapshot, but scored/benchmarked as-of each
   refresh (`vi-paper.py:1661,1759-1764`) → PIT-correct for forward OOS.
   Insample `vi-th-pit-book.py` runs both `current80` (snapshot applied
   retroactively — biased) and `pit` (SET50/100 `members_on` ∪ PIT
   top-80 trailing turnover — clean) legs. Recomputed churn: PIT
   universe 101–108 names/qtr, 0–10 enter+exit per quarter, 147 unique;
   69 PIT-union names absent from current80 (10 dead by window end, 59
   alive-but-fallen-out); 25–42 candidates/qtr excluded by the snapshot;
   only 2 current80 names never PIT-eligible.
2. **Fundamentals timing** — clean: Yahoo `asOfDate + 150d` publish lag
   (`vi-backtest.py:77-78,302-310`; `vi-th-pit-book.py:119,150`) vs SET
   ~60–90d annual deadline; live scorer uses latest-filed data only.
   Residual: restated-vs-first-reported values (unquantified, small).
3. **Survivorship** — bounded: 12 dark names = 3.6% of candidate-quarters
   (sibling audit `pit-universe-delisted-2026-12-15.md`); bench −2.0pp,
   book ~1–3pp. Forward book clean by construction.
4. **Score sensitivity (new computation)** — wrote
   `scripts/vi-qv-pit-audit.py`, which rebuilds the TR price frame for
   the 69 pick names, replicates the book sim exactly (current80 legs
   reproduce the committed artifact to ~1e-7), and drops top-3/bottom-3
   contributors per quarter. Result: canonical `pit:v1abs` excess
   (~+10pp reported) drops to ~0pp; `pit:rank` retains ~+22pp. Edge is
   tail-name concentrated (BCP/PSL/PTTEP/RCL/AP recur).

**Recommendation: keep incubating** — no lookahead found; the forward
ledger is the arbiter; concentration flagged for the March mark.

## Deliverables (committed on dispatch branch)

- `docs/reports/vi-quality-value-pit-audit-2026-12-18.md` — per-question
  verdicts + recommendation
- `docs/reports/vi-quality-value-pit-audit-2026-12-18.json` — machine-
  readable numbers (universe churn, per-sim sensitivity variants)
- `scripts/vi-qv-pit-audit.py` — reproducible evidence script

Card comms posted with the outcome summary.

## How to verify

`python3 scripts/vi-qv-pit-audit.py` (needs `data/set_pit_stocks`,
`data/vi-backtest`, `data/vi-score` caches — gitignored, copied from the
exec checkout) → regenerates the JSON; compare `q4_sensitivity` tables
in the MD report.

## Notes / caveats

- PIT-leg recomputation drifted ≤1.6pp/quarter vs the committed artifact
  because Yahoo bar caches and `set_pit_stocks` were refreshed after
  2026-12-15 (adjclose revisions); window was truncated to the artifact's
  2026-12-14 end. current80 legs replicate exactly.
- No card request to Tony needed — no material lookahead found, so no
  strategy change was triggered (per spec).

lessons:
- The pit-book caches (`data/vi-th-pit-book/views_*.json`) die with the
  dispatch worktree; raw inputs (`set_pit_stocks`, `data/vi-backtest`,
  `data/vi-score`) persist in `~/CascadeProjects/chaba/data` — copy them
  into the worktree to rerun sims.
- Yahoo bar caches get refetched by later jobs → adjclose revisions make
  old TR-mode artifacts non-reproducible to float precision; truncate
  `cal` to the artifact's `params.window[1]` and expect ≤~1.6pp/qtr drift
  on legs holding proxy/delisted names (current-survivor legs stay exact).
- `vi-th-pit-book.py` selections in committed JSONs are keyed by ENTRY
  date (first cal day >= score date), matching `quarters[].from/to` —
  reuse them directly for per-name re-sims.
