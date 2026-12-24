# VI cache TTL / silent-staleness audit (OPS-3202, 2026-12-23)

Sweep of `scripts/vi-*.py` for forever-caches of remote data and
producer jobs lacking "did I emit signal" guards. Trigger: OPS-3154 —
`vi-score.py fetch_fundamentals` cached Yahoo responses with no TTL;
scorecards silently froze at first-fetch dates for ~10 days.

## Verdict table

| Site | Cache | TTL / age check? | Verdict |
|---|---|---|---|
| vi-score.py `fetch_fundamentals` | quoteSummary+timeseries → `data/vi-score/fundamentals/` | **YES — fixed OPS-3154** (`--fund-max-age` 75d + `fundamentals_stale`) | OK now |
| vi-flags.py `fetch_timeseries` | annual+quarterly TS → `data/vi-flags/timeseries/` | YES — `max_age_days` arg (75d default via callers) | OK |
| vi-paper.py `fetch_fundamentals_fresh` | wraps vi-score FUND_DIR | YES — `FUND_MAX_AGE_DAYS=75` age check | OK |
| vi-paper.py rankvbt/bars | `vietc._ts_cache` mtime check | YES — `(now - mtime)/86400 > fund_max_age` refetch | OK |
| vi-us-edgar.py | SEC companyfacts | YES — `_cache_fresh` TTL 21d | OK |
| vi-us-paper.py adjbars | `data/vi-us/adjbars/` | Self-validating — cache accepted only if bars span requested window | OK (range-coverage, not TTL) |
| **vi-backtest.py `fetch_timeseries`** | `data/vi-backtest/timeseries/` | **NO — forever cache, no `fetched_at` stored** | **FINDING** |
| **vi-backtest.py `fetch_bars`** | `data/vi-backtest/bars/` | **NO — forever cache, no `fetched_at`** | **FINDING** |
| vi-evaluate.py panel cache | `data/vi-eval/panel-th.json` | Partial — keyed on `_v`+universe set, **no date/age** | Minor |
| vi-cohort-decay.py `fetch_us10y` | `data/vi-cohort-decay/us10y.json` | **NO — forever** (stores fetched_at but never checks) | Minor (research-only) |
| vi-flags-divstudy / vi-div-decomp / vi-mom-interact | read-only consumers of vi-backtest/vi-flags caches | inherit upstream staleness | covered by findings above |
| vi-assess.py | read-only consumer of FUND_DIR | inherits vi-score freshness (post-3154 OK) | OK |
| vi-us-score / vi-us-universe* | universe/run inputs | n/a — committed artifacts | OK |

## Findings

**F1 — vi-backtest.py caches never expire (the real residual).**
`fetch_timeseries` (~line 200) and `fetch_bars` (~line 237) return any
existing cache file regardless of age and don't even store
`fetched_at`. Consequence: any "current" analysis built on
`data/vi-backtest/` silently uses stale bars/timeseries — same failure
class as OPS-3154, one level down. Mitigating factor: these caches
feed *research/backtest* scripts where callers pass `--refresh`
deliberately, and the PIT panels they build are historical by design —
but nothing warns when a "latest" run reuses year-old bars.
Fix sketch (needs care, NOT done inline): store `fetched_at` on write,
accept `max_age_days` param, default conservative (e.g. 400d for bars,
400d for TS) — or at minimum print cache age on hit so staleness is
visible. Card-worthy because vi-backtest is shared infra for
vi-flags-backtest, vi-mom-interact, vi-div-decomp, vi-cohort-decay,
vi-th-pit-book.

**F2 — vi-evaluate.py panel cache has no date dimension.** Rebuilds
only when `_v` or the symbol set changes; a same-universe rerun months
later reuses frozen rows. Lower risk (eval panels are PIT artifacts,
rebuilt per study) but worth a `panel_date` field + warn-on-age.

**F3 — vi-cohort-decay us10y forever-cache.** Stores `fetched_at` but
never reads it. One-line fix; research-only impact. Trivial.

## Producer "did I emit signal" guards

- vi-score-incremental: **fixed OPS-3154** — stderr WARNING when
  todo non-empty but 0 scored.
- vi-paper-refresh / vi-us-paper-refresh: nonzero exit on failure →
  systemd marks unit failed (loud by default). OK.
- vi-scoreboard-weekly / vi-eval-refresh: report generators; empty
  inputs would produce empty reports silently — no explicit guard,
  but inputs are committed artifacts so emptiness is visible in diff.
  Acceptable.

## Recommended actions

1. Card F1 (vi-backtest cache TTL) — medium; shared-infra change,
   needs a decision on default max-age and whether PIT panel builders
   should opt out.
2. F3 one-liner can ride along with F1's card or be fixed inline next
   session touching that file.
3. F2 optional — add `built_at` to panel cache payload.
