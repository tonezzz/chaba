# Dispatch outcome — news-sentiment-auto-eval (OPS-2293)

## What changed

- `experiments/gold-thb-usd-causality/sentiment_eval.py` (new): weekly
  per-asset sentiment-variant eval. For each of xau/thb/set it scores
  threshold/sentgate/sentaug/sentsolo and appends one JSON line per
  (asset, variant, metric) to `data/sentiment_eval.jsonl`
  ({date, asset, variant, metric, value, n_scored_days, n_eff_days,
  sent_lag1_autocorr, window, low_power, sentiment_file, data_end, +
  wilson90_ci / p-values / n_predictions / spans}). Metrics:
  window_dir_acc (last-30 + Wilson 90% CI + binomial p-values, same as
  score_window.score), oos_dir_acc, coverage_dir_acc (covered-days
  accuracy; threshold's is on the SAME covered days).
- `experiments/gold-thb-usd-causality/score_window.py`: refactor only —
  extracted `build_predictions()` from main(), parametrized
  `load_sentiment(path)` and `sentiment_coverage(actual_col)`.
  main() output unchanged (verified on live data: identical numbers).
- `docs/ssot/infrastructure/ssot.jobs.yml`: new job `news-sentiment-eval`
  (tony_dell, `Sun *-*-* 07:00:00`, persistent, 15m, emit_run) + restored
  the gold-thb-usd-lab note that merge e2b63f385dd accidentally reverted
  to the pre-per-asset text.
- `systemd/generated/tony_dell/news-sentiment-eval.{service,timer}` +
  `docs/ssot/generated/jobs.tony_dell.yml` re-rendered.
- `docs/ssot/jobs/lab/2026-12-13-news-sentiment-auto-eval.yml`: job trail.

## Design decisions

- xau reuses `score_window.build_predictions()` verbatim — the lab's
  real THB->XAU threshold baseline (variant SSOT for OPS-2290).
- thb/set have no lab causality model, so the threshold baseline is the
  same Sharpe-searched monthly threshold on each asset's OWN
  TREND_WINDOW-day return sum, with signal direction also searched —
  the generic analogue; the sentgate/sentaug/sentsolo block is
  identical. thb sign-flips USD/THB returns into baht terms (sentiment
  +1 = baht up).
- LOW-POWER GUARD: `n_eff_days` = covered prediction days discounted by
  AR(1) autocorrelation of the sentiment series (thb/set scores are
  120h/168h trailing windows); every line is `low_power:true` and no
  verdict is emitted while n_eff < 60.
- Found live: `xau_usd.csv`/`usd_thb.csv`/`usd_eur.csv`/`scored_window.json`/
  `predictions.csv` are COMMITTED snapshots — tony-dell's hourly
  repo-sync rewound them to HEAD at 07:02 today (verified: files ended
  12-06 while untracked returns.csv kept 12-11). The eval therefore
  reads only untracked files (returns.csv, set.csv) and recomputes
  predictions rather than parsing scored_window.json.

## Verification (on tony-dell)

- First real run: 28 JSONL lines appended to
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/sentiment_eval.jsonl`
  — all 3 assets LOW_POWER (xau scored_days=5; thb/set=0, per-asset
  sentiment CSVs created same day).
- Refactored score_window.py rerun on live data reproduces
  scored_window.json variant numbers exactly.
- `render-jobs.py --check` OK (473 jobs); `jobs-render-drift.py
  --repo-only` 1 ok / 0 fail; `test_render_jobs.py` 44 passed.
- Also ran `news_sentiment.py` once on tony-dell to create
  news_sentiment_{xau,thb,set}.csv + seed xau from legacy history a day
  early (idempotent; refreshed today's xau score 0.2692->0.312).

## Cadence / low-power

- Sun 07:00 tony_dell (+5min jitter), after the 06:30 lab chain and
  06:50 thai-assets-lab, clear of 07:15+ paper-trade timers. First
  scheduled run Sun 2026-12-14 ~07:00-07:05 after merge + repo-sync +
  unit install (standard jobs-units-converge path — NOT deployed by
  this dispatch).
- Low-power labeling is per-asset on every JSONL line until ~60
  effective scored days; consumers (OPS-2273, ~2027-01-04 scorer-flip
  gate, OPS-2290) read the trail — the job never emits a verdict.

## How to verify

- `journalctl --user -u news-sentiment-eval.service` on tony-dell after
  Sunday run; `tail data/sentiment_eval.jsonl` for the JSONL lines.
- Pre-merge manual run already produced the first 28 lines.

lessons:
- Tracked files under experiments/*/data/ are committed snapshots that
  repo-sync rewinds to HEAD — scheduled jobs must read the gitignored
  outputs (returns.csv, set.csv), never the tracked CSVs or
  scored_window.json.
- render-jobs.py + render-jobs-catalog.py must BOTH run for a new job;
  jobs-render-drift.py --repo-only verifies committed artifacts match.
- 3-way ssot.jobs.yml dedup merges can silently revert unrelated note
  hunks — diff job notes after big manifest merges.
- pandas Series has no .set_index — use df.set_index("date")["close"].
