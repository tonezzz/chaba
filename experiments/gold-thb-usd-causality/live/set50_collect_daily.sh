#!/usr/bin/env bash
# set50_collect_daily.sh — daily prospective SET50 data collection.
# Job: set50-factsheet-collect (ssot.jobs.yml), card set50-factsheet-forward-collect.
#
# Chain: fetch_set_bulk.py all --refresh (17 API endpoints x 52 tickers via
# Playwright page-context through Incapsula + new weblink filing zips,
# resumable; --refresh re-pulls API JSONs which plain 'all' would skip)
#   -> parse_set_factsheets.py   (api JSONs -> fundamentals_panel.jsonl)
#   -> parse_set_filings_xlsx.py (filing zips -> xlsx_panel.jsonl, audited-actuals layer)
#   -> dated archive of fundamentals_panel.jsonl into panels/<YYYY-MM-DD>.jsonl
#     (+ xlsx_panel.jsonl -> <date>.xlsx.jsonl)
#   -> check_xlsx_panel.py QC gate (fixture re-parse diff + panel sanity
#     scan; runs LAST so its exit code is the service verdict — a hard
#     failure fails the unit and surfaces via emit_run/job-health)
#
# The dated archive is the forward-history layer: api/<T>/*.json are
# overwritten each run and the API only serves a ~3yr trailing window, so
# without snapshots periods age out. xlsx_panel.jsonl gets its own dated
# copy (<date>.xlsx.jsonl) as cheap insurance against regen bugs — it is
# resumable append-per-zip so the archive is a snapshot, not a necessity.
set -euo pipefail
cd "$(dirname "$0")/.."

# Single-runner lock: the fetch is resumable but NOT concurrency-safe —
# two overlapping runs (e.g. a manual recovery run + the 18:30 timer)
# race the same api/<T>/*.json files and double the Incapsula request
# rate, which is what pushed 2026-12-29's run past its timeout.
exec 9>"$HOME/set-eval/set50-collect.lock"
if ! flock -n 9; then
  echo "set50-collect: another run holds the lock — skipping this invocation"
  exit 0
fi

mkdir -p data/set50_factsheets/panels

xvfb-run -a .venv/bin/python live/fetch_set_bulk.py all --refresh
.venv/bin/python live/parse_set_factsheets.py
.venv/bin/python live/parse_set_filings_xlsx.py
cp data/set50_factsheets/fundamentals_panel.jsonl \
   "data/set50_factsheets/panels/$(date +%F).jsonl"
cp data/set50_factsheets/xlsx_panel.jsonl \
   "data/set50_factsheets/panels/$(date +%F).xlsx.jsonl"
.venv/bin/python live/check_xlsx_panel.py
