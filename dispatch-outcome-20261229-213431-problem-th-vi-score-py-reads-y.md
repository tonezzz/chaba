# Dispatch outcome — vi-set-pit-fundamentals (OPS-3299, attempt 2)

## What changed / was found

Built a filing-date-keyed point-in-time fundamentals audit for the Thai
vi-score universe and added an optional PIT ingest path to vi-score.py.

- `scripts/vi-set-pit-audit.py` (new): merges TRUE SET filing dates from
  two already-harvested tony-dell stores — `xlsx_panel.jsonl` (parsed FIN
  zips; publish timestamp embedded in new-scheme zip names
  `NNNN<TYPE><DDMMYYYY><hhmmss>...T.zip`, old-scheme 8-digit names resolved
  via `filing_urls_pre2023.jsonl` `filing_date`) and
  `fundamentals_panel.jsonl` (SET factsheet API lane downloadUrl
  timestamps, ~12-month span guard) — into
  `data/vi-set-pit/filing_map.json`
  (`{ticker:{period_end:{statement_group:earliest_public_date}}}`).
  Re-scores 87 cached .BK names at 8 quarter-ends 2024-03-31..2025-12-31
  under three arms differing only in fundamentals availability (price +
  quoteSummary snapshot fields held fixed, same convention as the
  2026-12-15 audit): `naive` (asOfDate<=D period-end keying, = current
  Yahoo behavior), `pit` (true filing date<=D, per-type statement-group
  gating), `lag150` (prior 150d convention, continuity). Scorer is the
  unmodified vi-score.py compute_metrics/score/intrinsic_value.
- `scripts/vi-score.py` (modified, additive only): `--pit-dir <dir>`
  ingests per-symbol PIT records (`{quoteSummary, timeseries full
  history, pit.filing}`) built by `--emit-store`; timeseries is filtered
  to periods publicly filed on/before run date via `_pit_public_date()`
  (statement-group filing date -> any-group date -> asof+150d fallback).
  Gate/selection/scoring untouched; default Yahoo path unchanged.
  Verified: `--pit-dir data/vi-set-pit/fund --thai 3 --us 0` scores 3 TH
  names correctly offline.
- `docs/reports/vi-set-pit-audit-2026-12-29.{md,json}` (new): lookahead
  table + quantified deltas.
- `docs/ssot/jobs/analysis/2026-12-29-vi-set-pit-audit.yml` (new): trail.

## Headline findings

- Period-end keying inflates TH scores mainly AT fiscal year-ends:
  2024-12-31 mean naive-pit +2.30 / max +29.59 (TFG); 2025-12-31 mean
  +2.54 / max +23.17 (STECON). Other quarter-ends ~0.
- Overall 696 name-dates: mean +0.82, mean|delta| 1.30, rank mean|delta|
  2.99 (max 63), 12 gate flips.
- Measured ANNUAL filing lag: median ~56d, p90 ~60d, tail to ~240d+
  (late filers e.g. CPAXT FY2023 filed 2024-09-30 — a fixed lag cannot
  see this; naive-pit +19.1 persisted Q1-Q3 2024).
- The 150d convention is accidentally accurate AT year-ends
  (naive-pit +2.30 vs naive-lag150 +2.40 at 2024-12-31) but ~3x too
  conservative off-boundary (2024-03-31: pit scores ~9pts ABOVE lag150
  because FY2023 was already public).
- Non-Dec FY ends matter: AOT Sep-FY boundary +19.9 at 2024-09-30;
  AEONTS Feb-FY gate flip at 2025-03-31.

## How to verify

```
python3 scripts/vi-set-pit-audit.py --smoke   # 3 syms x 2 dates, offline
python3 scripts/vi-score.py --pit-dir data/vi-set-pit/fund --no-bars --thai 3 --us 0
```

Data provenance: source panels are NOT in the shared data tier
(set50_factsheets ~1.1G doc-store) — pulled read-only via scp from
tony-dell `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/
set50_factsheets/*.jsonl` + `~/CascadeProjects/chaba/data/{vi-backtest/
timeseries,vi-score/fundamentals}/*.json` into this worktree's gitignored
`data/`. Rebuild: re-pull then `python3 scripts/vi-set-pit-audit.py
[--emit-store]`. No network needed for the audit itself.

Commit `2b210a32008` on branch `dispatch/20261229-213431-problem-th-vi-
score-py-reads-y` (not pushed, per dispatch rules).

## Caveats

- Values are today's Yahoo snapshot — restatement leak identical to the
  US EDGAR audit's documented caveat.
- quoteSummary snapshot fields (price/PE/PB/div yield/insider%) are
  current-only; held fixed across arms so deltas isolate the
  fundamentals channel.
- fundamentals_panel gives the API-linked (usually latest) filing per
  period+endpoint; amendment-only rows overestimate first-public date
  (conservative direction).
- 2 recent period-ends unmapped (AEONTS 2023-02-28, STECON 2023-12-31)
  and all pre-2023 periods use the 150d fallback — all eligible under
  every arm in the 2024-25 window, no score impact.
- PIT store covers only the 88-symbol Yahoo-cache universe; xlsx_panel
  covers 54 of them (SET50/100 members) — 34 names rely on
  fundamentals_panel-derived filing dates with 150d fallback. `--pit-dir`
  with `--us >0` logs FUNDAMENTALS FAIL for US tickers (no US records —
  acceptable for TH-only audit).
- Attempt 1 (tony-omen) died exit=1 in ~4.5s — env/startup failure, not
  work; this attempt ran clean on idc02.

spec_coverage:
  - item: "(1) download SET factsheet/XLS fundamentals with true filing dates for the backtest window"
    status: done
    note: "Reused already-harvested tony-dell set50_factsheets panels (xlsx_panel 3889 rows/58 tickers audited IS/BS/CF + fundamentals_panel 31486 rows/931 tickers) — they already contain true filing timestamps; report documents reproduction steps. 2024-25 window fully covered; no new downloads needed."
  - item: "(2) re-score TH universe with filing-date-lagged fundamentals; report score/rank deltas vs Yahoo keying + per-field lookahead table"
    status: done
    note: "docs/reports/vi-set-pit-audit-2026-12-29.{md,json}: 3-arm comparison (naive/pit/lag150) on 87 names x 8 quarter-ends; per-field lookahead table (source/timestamp/public-availability/lag/verdict); lag stats; worst-name table."
  - item: "(3) add optional PIT source behind a flag in vi-score.py ingest (rule unchanged)"
    status: done
    note: "--pit-dir flag + load_pit_fundamentals()/_pit_public_date(); default Yahoo path unchanged; smoke-tested offline."
  - item: "acceptance: docs/reports/vi-set-pit-audit-<date>.md with lookahead table + quantified delta on 2024-2025 sample; PIT input path exists, default live scorer unchanged"
    status: done
    note: "Report committed; --pit-dir verified; git diff on vi-score.py is additive-only (no gate/selection/scoring edits)."

lessons:
  - "SET filing publish timestamps are embedded in new-scheme zip names (NNNN<TYPE><DDMMYYYY><hhmmss>...T.zip); old-scheme 8-digit names need the filing_urls_pre2023.jsonl URL map — don't parse dates out of old filenames."
  - "xlsx_panel period 'Q92024' means ANNUAL (9M ending Dec-31 FY-end); FY-end varies by ticker (Dec 16, Sep 20, Jun 15, Mar 5, other 2) — annual-vs-interim must be detected by period span (~300-550d), not the label digit."
  - "The 150d fundamentals-availability convention is accidentally accurate at fiscal year-ends but ~3x too conservative at other quarter-ends — it hides ~9pts of real PIT-vs-naive delta off-boundary."
  - "SET factsheet doc-store (~1.1G) is NOT in the shared data tier; pull panels live from tony-dell experiments/gold-thb-usd-causality/data/set50_factsheets/ — ssh works from idc02 dispatches."
  - "Pre-commit ssot-optimize --staged runs dev-system-assess.py which git-rev-lists every local branch — on a 131-commits-behind worktree it takes ~7min; budget for it, don't --no-verify."
