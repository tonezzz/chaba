# Dispatch outcome — vi-us-asof-pit-completeness

Card: `vi-us-asof-pit-completeness` (OPS-2552), audit follow-up from
`docs/reports/edge-exhaust/vi-score-pit-audit-2026-12-15.md` §6.

## What changed (commit 3b56966e78f on dispatch branch)

- `scripts/vi-us-score.py`
  - New `bars_window(asof)`: live mode unchanged (`BAR_START..today`);
    `--asof` fetches `[asof-550d, asof+1d]`. The `+1d` is required —
    Yahoo chart `period2` is EXCLUSIVE at day granularity (verified
    live: `period2=2025-06-30` returns bars only through 2025-06-27),
    so `end=asof` would have priced at the *prior* close.
  - `score_one` records `price_asof` (actual last-bar date) and, under
    `--asof`, `pit_current_fields` listing the Yahoo quoteSummary fill
    that has no PIT variant (sector, industry, yahoo shares fallback,
    heldPercentInsiders/Institutions — XBRL wavg/dei/eps-implied share
    chains stay PIT).
  - Output payload + markdown stamped `pit_mode`:
    `fundamentals_pit_only` (asof) vs `full_pit` (live), plus
    `pit_notes` explaining exactly which fields are current-only.
- `scripts/vi-us-paper.py`: propagates `pit_mode`/`asof` into the
  refresh payload, ledger period record, and report header. Its
  mark-to-market adj bars intentionally stay "now" — the shadow book
  only refreshes live.
- `tests/test_vi_us_score_pit.py` (new, unittest): offline
  `bars_window`/`pit_mode` tests + live AAPL regression at
  asof=2025-06-30 (skips cleanly without network).
- `docs/ssot/jobs/analysis/2026-12-15-vi-us-asof-pit-fix.yml`: job
  trail per dispatch rules.

## Result / verification

- `python3 -m unittest tests.test_vi_us_score_pit` — 6/6 OK, incl.
  live checks: AAPL NI series at asof=2025-06-30 tops out at FY2024
  (end 2024-09-28; FY2025 10-K filed Oct 2025 excluded) and price =
  $205.17 (2025-06-30 close) vs $332.67 today.
- `python3 -m unittest tests.test_vi_us_edgar` — 12/12 still OK.
- End-to-end: `vi-us-score.py --symbols AAPL --asof 2025-06-30` →
  `pit_mode=fundamentals_pit_only`, `price_asof=2025-06-30`; live run
  → `pit_mode=full_pit`, unchanged behavior.
- No scheduled consumer passes `--asof`: `ssot.jobs.yml`
  `vi-us-paper-refresh` ExecStart is `vi-us-paper.py refresh` (no
  flags) — confirmed again in this session.

## How to verify

```
python3 -m unittest tests.test_vi_us_score_pit -v
python3 scripts/vi-us-score.py --symbols AAPL --asof 2025-06-30 \
    --json /tmp/x.json --md /tmp/x.md   # check pit_mode + price_asof
```

## lessons:

- Yahoo chart `period2` is exclusive at day granularity — `end=asof`
  silently prices at the prior trading day's close; pass `asof+1d`.
- `--asof` PIT filtering lived only in EDGAR `filed<=asof`; the price
  leg and Yahoo quoteSummary fill were always "today" — any historical
  score mixed timeframes until this fix.
- mn01 system python3 has no pytest — unittest discovery works.
