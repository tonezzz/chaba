#!/usr/bin/env bash
# set50_collect_daily.sh — daily prospective SET50 data collection.
# Job: set50-factsheet-collect (ssot.jobs.yml), card set50-factsheet-forward-collect.
#
# Chain: fetch_set_bulk.py all --refresh (17 API endpoints x 52 tickers via
# Playwright page-context through Incapsula + new weblink filing zips,
# resumable; --refresh re-pulls API JSONs which plain 'all' would skip)
#   -> parse_set_factsheets.py   (api JSONs -> fundamentals_panel.jsonl)
#   -> parse_set_filings_xlsx.py (filing zips -> xlsx_panel.jsonl, pre-2023 layer)
#   -> dated archive of fundamentals_panel.jsonl into panels/<YYYY-MM-DD>.jsonl
#
# The dated archive is the forward-history layer: api/<T>/*.json are
# overwritten each run and the API only serves a ~3yr trailing window, so
# without snapshots periods age out. xlsx_panel.jsonl is itself resumable
# append-per-zip and needs no dated copy.
set -euo pipefail
cd "$(dirname "$0")/.."

mkdir -p data/set50_factsheets/panels

xvfb-run -a .venv/bin/python live/fetch_set_bulk.py all --refresh
.venv/bin/python live/parse_set_factsheets.py
.venv/bin/python live/parse_set_filings_xlsx.py
cp data/set50_factsheets/fundamentals_panel.jsonl \
   "data/set50_factsheets/panels/$(date +%F).jsonl"
cp data/set50_factsheets/xlsx_panel.jsonl \
   "data/set50_factsheets/panels/$(date +%F).xlsx.jsonl"
