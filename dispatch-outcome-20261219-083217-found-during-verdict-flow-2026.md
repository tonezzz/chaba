# Dispatch outcome — vi-scorecard-coverage-new-listings (attempt 2)

## What was found (root causes — card's hypothesis was wrong)

The empty OR.BK/APT.BK assessments were NOT caused by "listings
post-dating the run-2 scorecard universe" alone:

1. **`thai_universe()` ticker regex bug** — `scripts/vi-score.py` filtered
   siamchart tickers with `[A-Z]{3,6}`, silently dropping EVERY 2-letter
   SET common stock. OR.BK (PTT Oil & Retail, ~top-10 turnover) plus
   BH, TU, CK, BA, EA, LH, AP were never in any score/flags/paper
   universe — all vi-* scripts inherit the bug via
   `vi-score.thai_universe()`. Fixed to `[A-Z]{2,6}`.
2. **Scorecards were manual-only** — committed
   `docs/reports/*vi-score*.json` existed only because someone ran
   vi-score.py by hand; vi-paper-refresh re-scores live quarterly but
   emits no scorecard JSON, so vi-assess coverage depended on memory.
3. **"APT.BK" does not exist** — zero siamchart rows, Yahoo
   quoteSummary/timeseries/chart all empty/404. The verdict-flow ticker
   was wrong; the company is AP (Thailand) = **AP.BK**, already scored
   in run-2 (77.7). Regenerated as `AP.BK-2026-12-19.md`.

## Coverage diff (acceptance metric)

`vi-score-incremental.py --check` on 2026-12-19: current siamchart
top-80 TH turnover universe vs union of committed scorecard symbols →
**6 missing**: OR.BK, TU.BK, BA.BK, EA.BK, LH.BK (now scored:
72.0 / 62.2 / 71.4 / 41.5 / 53.0 — none gated) and THCOM.BK (skipped —
Yahoo has no data for it at all; documented gap since phase-0).
Post-fix universe adds all 8 two-letter names (BH, OR, TU, CK, BA, EA,
LH, AP); BH/CK/AP/QH were already covered via the run-2 mid-cap
expansion.

## What changed

- `scripts/vi-score.py` — universe regex `{3,6}` → `{2,6}` (+why comment).
- `scripts/vi-score-incremental.py` (new) — diffs current universe vs
  committed scorecards; scores only missing names via the unmodified
  v1 pipeline → `docs/reports/vi-score-incremental-<date>.{json,md}`;
  merges the same names through `vi-flags.score_name` into a fresh
  `docs/reports/vi-flags-<date>.{json,md}` (full names map — vi-assess
  reads only newest `vi-flags-2*.json`). `--check` = diff only.
- `scripts/vi-score-incremental-commit.sh` (new) — pathspec commit+push
  twin of vi-scoreboard-commit.sh.
- `scripts/vi-assess.py` — `scorecard_rows`: "primary" is now the newest
  card CONTAINING the symbol (was cards[0] only) so delta incremental
  files can't demote run-2 rows; gate labels carry the real filename.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job
  `vi-score-incremental-weekly` (tony_dell, Sun 04:45 Asia/Bangkok,
  ≤7d listing→row lag); units rendered under
  `systemd/generated/tony_dell/vi-score-incremental-weekly.{service,timer}`.
- Reports: `docs/reports/vi-score-incremental-2026-12-19.{json,md}`,
  `docs/reports/vi-flags-2026-12-19.{json,md}` (85 names),
  assessments `OR/TU/BA/EA/LH/AP.BK-2026-12-19.md` + index.
- Runbook: `docs/ssot/jobs/trading/2026-12-19-vi-score-incremental.yml`.

## Verified

- `vi-score-incremental.py --check` → missing=6 (pre-run), then real
  run scored 5, skipped THCOM; flags merged 5 names (85 total).
- `vi-assess.py` gate_status/scorecard_rows unit-checked: PTT/AP/AAPL
  still resolve to run-2 primary; OR.BK resolves to incremental;
  THCOM → "no scorecard row".
- OR.BK-2026-12-19.md assessment is fully populated (score 72.0,
  gate False, 0 forensic flags, all auto-metrics) vs the empty
  2026-12-15 draft.
- `render-jobs.py --check` → OK 531 jobs; `--host tony_dell` rendered
  the two new units.

## Not done / follow-ups

- Job NOT installed on tony_dell (dispatch can't reach the host) —
  install via `render-jobs --host tony_dell --ids
  vi-score-incremental-weekly --install` or jobs-units-converge
  post-merge; first fire Sun 2026-12-21 04:45+07.
- Residual gap: digit-leading tickers (2S, COM7 ~335M THB/day, 88TH,
  3BBIF) still excluded by the alpha-only regex — worth a card.
- THCOM.BK needs a non-Yahoo source (SET API/settrade) or stays
  permanently skipped.

lessons:
- The "new listings" framing hid a regex bug: `[A-Z]{3,6}` dropped all
  2-letter SET common stocks (OR is top-10 turnover!) — always diff
  the raw ticker list against the filter before blaming recency.
- `APT.BK` was a wrong ticker all along — real company is AP.BK; verify
  symbol existence (siamchart + Yahoo) before declaring a coverage gap.
- vi-assess picks scorecards by `*vi-score*.json` glob and flags by
  newest `vi-flags-2*.json` only — delta reports must merge into the
  full flags map and "primary" must mean newest-containing, not cards[0].
- Yahoo quoteSummary comma-joined modules (`assetProfile,summaryProfile`)
  is flaky on query2 — fetch modules one at a time.
