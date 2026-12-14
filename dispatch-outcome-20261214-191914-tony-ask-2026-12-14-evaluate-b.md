# Dispatch outcome — market-theory-reality-ledger-8f4d2a

**Task:** Tony ask 2026-12-14 — evaluate/benchmark market theory vs reality;
design future-outcome evaluation at half-day/daily/multi-day/weekly horizons;
durable progress record; full daily reports + short Telegram summaries.

## What happened

The design phase was already complete (ada-cms-pages
`market-theory-reality-ledger-design`). The open board request was answered
by Tony: **proceed-gold-postgres-jsonl** (gold MVP, Postgres canonical +
JSONL audit mirror, advisory promotion). This dispatch implemented the MVP.

## What changed (commit d4ddc5f78a1 on dispatch branch)

- `experiments/gold-thb-usd-causality/theories.yml` — versioned theory
  registry: `gold-bias-ladder-trend` (live), `gold-paper-oos` (live paper),
  `gold-paper-oos-vol` + `gold-paper-oos-sm2t15mh730` (shadow), with
  horizons, cost model, baselines, kill criteria.
- `live/forecast_ledger.py` — append-only writer: deterministic
  `prediction_id`, `dedupe_key` seen-store, JSONL canonical under
  `~/gold-eval/forecast/`, best-effort Postgres mirror
  (`forecast_predictions`/`forecast_resolutions` via `docker exec
  chaba-postgres-16 psql`, `FORECAST_PG=0` disables, never fatal).
- Producer instrumentation (all non-fatal, HOLD logged as a flat decision):
  - `live/gold_tg_report.py` — freezes each advice generation, deduped on
    the existing change-signature (horizons 12h/1d/3d/5d);
  - `tech_snapshot.py` — daily step-advisor call, once per lab date
    (horizons 1d–21d);
  - `live/paper_trade.py` — per-variant latest decision per ledger date
    (horizons 1d–63d), theory mapped from `--tag`.
- `live/forecast_resolve.py` — independent resolver at
  +12h/1d/3d/5d/10d/21d/63d. Daily closes for d+ horizons; 1h bars for 12h
  (per-leg multiplicative composite approximation, documented). Weekend /
  holiday resolve dates roll to the next session (bounded +5d); missing
  outcomes mark `invalid` after a 4d grace; absent intraday collection
  stays pending rather than invalidating everything. Scores: directional
  hit, MFE/MAE, decision value net of measured roundtrip cost, HOLD
  opportunity cost.
- `live/forecast_report.py` — aggregates to
  `~/gold-eval/forecast/report.{md,json}` (scoreboard by theory×horizon
  with Wilson CIs, confidence calibration, champion-vs-shadow, data
  health), upserts stable CMS page `market-theory-benchmark` via board-api
  `/report`, sends a compact hash-gated Telegram summary via `tg_send`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job `gold-forecast-eval`
  on tony_dell, daily 08:10 ICT (after 06:30 lab + 06:45 paper-trade):
  resolve then report. `render-jobs.py --host tony_dell --check` OK.

## Verification done here (con01 worktree)

- `py_compile` all touched files; `theories.yml` parses; jobs YAML parses
  (492 jobs, render check OK).
- End-to-end with `FORECAST_PG=0`, `FORECAST_LEDGER_DIR=/tmp/fl-test`,
  `GOLD_DATA_DIR=` con01's exec-checkout lab CSVs (through 2026-12-11):
  recorded 3 synthetic predictions (ACCUMULATE/HOLD/BUY), dedupe returned
  the same id, resolver wrote 10 resolution records with correct
  hit/decision-value/opportunity-cost semantics, second run wrote 0
  (idempotent), report renderer produced scoreboard + calibration +
  champion/shadow + health sections and the TG text.
- NOT verified here (needs tony-dell): producer runs under `.venv`
  (pandas), Postgres mirror against `chaba-postgres-16`, real TG/CMS
  sends, intraday 12h resolution (no `gc_f_1h.csv`/`thb_x_1h.csv` on
  con01's checkout — they exist on tony-dell).

## Pending / how to verify live

1. Merge dispatch branch; on tony-dell run jobs render/install for
   `gold-forecast-eval` (declared-but-uninstalled until then —
   jobs-render-drift will flag it, expected for a job card).
2. After first producer runs: `~/gold-eval/forecast/predictions.jsonl`
   should gain rows from `gold_tg_report` (on signature flips),
   `tech_snapshot` (daily), `paper_trade` (3 tags daily).
3. `gold-forecast-eval` first run resolves matured horizons and publishes
   CMS `market-theory-benchmark` + TG summary; check
   `~/gold-eval/forecast/cron.log`.
4. Postgres mirror: `docker exec chaba-postgres-16 psql -U chaba -d chaba
   -c 'select count(*) from forecast_predictions'`.

## Notes / caveats

- Advisory only per approved option — no automatic promotion.
- 12h horizon uses hourly bars; con01 lacks them so those stay pending
  until tony-dell's `collect_intraday.py` data is present (it is, on the
  live host).
- Same-calendar-day horizon collisions (Fri +1d and +3d both land on Mon)
  resolve to the same session — honest elapsed-time semantics, documented.
- Card has no `auto_done_when` install checks; install evidence is the
  pending step above — flagging per job-card rules.

lessons:
- dispatch worktree path typo created a stray sibling dir — always
  `pwd`-verify absolute paths before `write` on first file.
- daily-horizon resolvers must roll weekend/holiday resolve_at forward
  to the next session, not require a bar on the resolve date itself.
- "last close <= resolve date" deadlocks when resolve lands on a
  non-trading day equal to the start bar; "first close >= resolve date,
  bounded +5d" is the workable convention.
- mark-invalid needs an "intraday collection absent" escape or a missing
  optional feed permanently invalidates a whole horizon lane.
- board-api `/report` create mode upserts ada-cms-pages by slug — usable
  as a daily-refresh stable dashboard surface.
