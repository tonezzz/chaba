# Dispatch outcome — sentiment-backfill-backtest (attempt 2)

## Question
Does news sentiment improve gold/SET trading signals? Answered via
historical backtest instead of waiting ~30d for live coverage.

## What changed
- `experiments/gold-thb-usd-causality/score_window.py`: `SENTIMENT_CSV`,
  `OUT_JSON`, `OUT_PREDS` env overrides so backfill evals don't clobber
  live artifacts.
- `experiments/gold-thb-usd-causality/research/set_backtest.py`:
  `load_sentiment()` (ffill + 1-day shift lookahead guard),
  `--sentiment` arg, pre-registered variants
  F_dual_mom_sentgate / G_dual_mom_sentaug / H_sent_solo, plus a `cov`
  window that evaluates only the sentiment-covered span.
- New: `research/gdelt_probe.py`, `gdelt_probe_omen.py`,
  `gdelt_backfill.py`, `gdelt_fetch2.py`, `gdelt_full_fetch.py`,
  `gdelt_build_hist.py`.
- `docs/ssot/jobs/lab/2026-12-13-news-sentiment-backfill.yml`: full
  honesty/construct-seam doc + metrics.

## Result
- Backfill: GDELT DOC 2.0 timeline modes (artlist only reaches ~3mo)
  gave daily tone+volume 2021-01-01→2026-12-13 for xau/thb/set.
  `news_sentiment_{xau,thb,set}_hist.csv` (2173 days each,
  live-lookback parity 2d/5d/7d) built and archived on tony-dell
  `experiments/gold-thb-usd-causality/data/` (+ raw JSONs in
  `data/gdelt_raw/`; rebuild verified byte-identical).
- GOLD eval: threshold OOS 57.98% vs sentgate 56.48 / sentaug 52.27 /
  sentsolo 53.87 — no variant beats baseline; SENT_FLOOR=0.20 same.
- SET eval (cov window 2021-01→2026-12): F_sentgate beat D_dual_mom on
  5/6 indices at floor 0.10 but the edge vanished at floor 0.20 —
  not robust. G_sentaug/H_sent_solo worse everywhere.
- VERDICT: no reliable sentiment edge for gold or SET under the GDELT
  construct. OPS-2273 open request answered: recommend option (a)
  revisit post-coverage ~2027-01-04; do not wire sentiment into
  set_paper_trade/set_stock_screen now.

## How to verify
- `cd experiments/gold-thb-usd-causality`
- Gold: `SENTIMENT_CSV=data/news_sentiment_xau_hist.csv
  OUT_JSON=/tmp/sw.json OUT_PREDS=/tmp/preds.csv .venv/bin/python
  score_window.py` → compare variant accuracies in /tmp/sw.json.
- SET: `.venv/bin/python research/set_backtest.py --sentiment
  data/news_sentiment_set_hist.csv` (SENT_FLOOR=0.20 for sensitivity).
- Rebuild CSVs: `.venv/bin/python research/gdelt_build_hist.py --raw
  <dir with {theme}.{mode}.json>` (raws on tony-dell data/gdelt_raw/).

## Notes / blockers hit
- GDELT hard-429'd nearly every host for ~35min; all 6 chunks eventually
  landed via parallel resumable fetchers (con01 sequential won).
- AV NEWS_SENTIMENT cross-check blocked: premium endpoint, free-tier key.
- Commits on dispatch branch only (03f8ddd, 4b0882b); not pushed per
  dispatch rules.

lessons:
- GDELT DOC 2.0 artlist reaches only ~3 months; timelinevolraw/timelinetone reach 2017+ in ONE call per theme/mode at daily resolution — use those for any historical news backfill.
- GDELT rate limit is erratic per-IP 429s (~1 success per few min per IP, no Retry-After): run resumable fetchers with 90-400s backoff on 3-4 different hosts in parallel; one sequential all-themes fetcher is enough — it finished first.
- GDELT tone is bullish-skewed on gold themes (93.6% days |score|>=0.10) — sentiment variants degenerate to always-long; always run a SENT_FLOOR sensitivity before trusting a variant "win".
- A variant edge concentrated in the marginal score band evaporates at a higher floor — floor sensitivity is the cheapest overfitting check for sentiment gates.
- /tmp on remote hosts is not durable (xau raw JSONs vanished mid-session) — scp results back to the worktree/dell immediately, don't trust remote /tmp to persist.
