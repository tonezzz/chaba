# gold-thb-usd-causality

Gold (XAU) vs THB/USD causality research + Tony's live gold-trading
operations (YLG physical gold, USD/THB conversion, sell/buy signals).

## Layout

| Path | Contents |
|---|---|
| `live/` | Every script a systemd timer executes (see job map below) |
| `research/` | One-off experiments — backtests, evals, tunes, probes. Not scheduled; safe to move/archive individually |
| `data/` | Market data CSVs/JSON (bars, SET50, sentiment, predictions) |
| `app/` | Static web tools (analysis viewers) |
| Root `*.py` | The **production pipeline** invoked by the daily job — do not move without updating `ssot.jobs.yml` |

## Production pipeline (root)

Daily job chain (`gold-*` job in `docs/ssot/infrastructure/ssot.jobs.yml`):

```
collect_cot.py → collect.py → collect_intraday.py → news_sentiment.py
→ analyze.py → score_window.py → walkforward.py → tech_snapshot.py
→ intraday.py → collect_gld.py → load_bars.py → benchmark.py
```

Supporting modules imported by the chain: `eval_bias.py`, `eval_vah.py`,
`eval_vah_daily.py`. `analyze_thai.py` runs under its own job.

`news_sentiment.py` is multi-asset (2026-12-13): xau/thb/set feeds →
`data/news_sentiment_{xau,thb,set}.csv` (gold also mirrors to legacy
`news_sentiment.csv` for score_window/tech_snapshot) plus scored
headlines in `data/news_headlines_YYYY-MM.jsonl`. All three assets
merge en+th Google News feeds into one pool (OPS-2291 thb/set,
OPS-2323 xau — Thai retail gold-price reports are the dominant local
gold signal); JSONL records carry `lang` (en|th) and the lexicon
scorer has Thai phrase lists + a BOT-context-gated rate rule for thb
— seam notes in the script docstring for the ~2027-01-04 eval (xau's
seam lands one dispatch-cycle after thb/set's). thb score +1 = baht
appreciates vs USD; set +1 = SET index up; xau +1 = gold price up.

All root scripts resolve `data/` via `ROOT = Path(__file__).parent` —
that's why they must stay at the experiment root. `research/` scripts
use `Path(__file__).parent.parent` for the same reason.

Data freshness gotcha (2026-12-13, card lab-usd-thb-stale-since-1206):
the market CSVs in `data/` are git-TRACKED. collect.py's daily appends
leave the tony-dell exec checkout dirty, and ansible repo-sync-recover
resets wip-behind checkouts to the last committed snapshot (WIP is
preserved on `rescue/tony-dell-wip-*` branches, not lost). So a CSV can
show a multi-day gap even when Yahoo is current — check
`git log -1 -- <file>` and the rescue branches before suspecting the
source. Runbook: docs/ssot/jobs/lab/2026-12-13-usd-thb-stale-repo-sync-recover.yml

## Live jobs (all declared in ssot.jobs.yml)

| Script | Cadence | Role |
|---|---|---|
| `live/watch.py` | intraday | signal watcher → `~/gold-eval/watch_state.json` |
| `live/gold_tg_report.py` | session windows | Telegram report → `gold_tg_report_state.json` |
| `live/my_gold.py` | 30m | Education:My-Gold wiki page (cost basis incl.) |
| `live/paper_trade.py` | daily | OOS paper-trade baseline + vol variant |
| `live/set_paper_trade.py` / `set_factor_paper.py` / `set_stock_screen.py` | daily | SET50 paper-trade experiments |
| `live/gold_report_watchdog.py` | 30m | local dead-man (tony-dell) |
| `live/gold_ext_watchdog.py` | 30m | external dead-man (idc03) |
| `live/fetch.py` / `fetch_funds.py` / `fetch_set50_stocks.py` | on demand / jobs | market data fetchers |
| `live/mtf.py`, `live/eval.py`, `live/profit_table.py`, `live/vol_check.py` | libs / manual | shared helpers |
| `live/ylg_email_sync.py` | 30m | YLG confirmation emails → `~/gold-eval/ylg_email_events.jsonl` |
| `live/tg_send.py` | lib | Telegram send helper |
| `live/costbasis.py` | lib | FIFO/LIFO/AVG engine over `trades.jsonl` + email events |

## State & outputs (outside the repo)

- `~/gold-eval/` on tony-dell — position, watch/report/watchdog state,
  `ylg_email_events.jsonl`, paper-trade logs
- `~/set-eval/` — SET50 experiment outputs
- `trades.jsonl` (repo) — frozen monthly-statement ledger; email events
  merge in `costbasis.compute(..., extra_paths=~/gold-eval/ylg_email_events.jsonl)`
- Wiki: `Education:My-Gold` (detail), `Education:My-Portfolio` (cross-asset)

## Conventions

- New scheduled code goes in `live/`; experiments go in `research/`.
- `.venv/` is the project venv — chain scripts needing pandas/statsmodels
  run via `.venv/bin/python` (see job exec lines).

## Data freshness caveat (2026-12-13, OPS-2328/OPS-2329)

`data/*.csv` market series are **git-tracked** even though `collect.py`
rewrites them daily. On the tony-dell exec checkout, ansible
`repo-sync-recover` (Sun 07:00 full lane) treats the daily appends as
WIP: it commits them to `rescue/tony-dell-wip-<epoch>` (pushed to
origin — rows are preserved there, not lost) then `git checkout master`
reverts the files to the last *committed* snapshot. If a series looks
stale (e.g. `usd_thb.csv` ending days behind `xau_usd.csv`), check
`git log -1 --format=%ci -- data/<file>` and `git ls-remote origin
"rescue/*"` before blaming the Yahoo/FRED source — the fetch itself is
healthy (journal shows per-series `added=` counts). Refresh is just
`python3 collect.py` (+ the analyze chain); the durable fix is tracked
in OPS-2329.
