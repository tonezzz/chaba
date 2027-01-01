#!/usr/bin/env python3
"""data-asset-catalog.py — generated index of the Chaba data estate.

Card lab-data-asset-catalog (follow-up to KNB-0070 report-ledger:
generated index over sinks, no parallel registry). Answers three
questions over every store Tony's data lives in:

  where is X         -> stores[] entries (id/kind/host/path/endpoint)
  what updates when  -> update.jobs + cadence derived LIVE from
                        ssot.jobs.yml (never hand-copied — the manifest
                        is the cadence SSOT; only exec/cwd matches count
                        as producers, note-only mentions are 'related')
  what's stale       -> last_write probe vs expected cadence ->
                        status ok|stale|untracked|missing|
                        unreachable|declared; ?stale=1 / --stale

Staleness honesty notes:
  - file mtime only moves on WRITE. Event-driven append stores (news
    candidates, catalogs) and on-change state files can look stale
    while legitimately quiet — seeds carry stale_after_h overrides
    where the naive interval x cadence would false-positive.
  - checkout-relative (git) trees are track:false — file mtime in a
    worktree is checkout age, not producer freshness; git log + the
    single-writer jobs own that signal.
  - declared-catalog assets keep status=declared — data-census.py
    owns their probe contract; this index only points at them.

Sources (discovery, not a registry — the script re-derives everything):
  seeds       STORE_SEEDS below — the known-store list from the card,
              verified by probe; unreachable hosts marked honestly.
  jobs        docs/ssot/infrastructure/ssot.jobs.yml — config.repo
              host->checkout map, jobs[] producer/cadence matching,
              and exec-path token expansion (data-ish paths no seed
              covers become source=jobs-exec stores).
  declared    docs/ssot/infrastructure/ssot.data-catalog.yml — the
              OPS-1989 analytical registry; assets merge in deduped
              by host+path.
  mddb        --mddb (default on): /v1/stats on both planes -> volume
              counts on the plane + named-collection stores.
  board-api   fixed read surfaces (/cards /lesson /report
              /report-ledger /news-candidates /jobs /publish).
  feeds       external producers cataloged for 'where does X come
              from' (kind=feed — no file probe).

Probes: remote file stores go through ONE ssh python3 call per host
(data-census.py pattern, paths embedded as argv); api/db get a light
HTTP probe. --no-probe skips all network IO (shape-only run).

Usage:
  data-asset-catalog.py                      # probe + write generated yml
  data-asset-catalog.py --no-probe           # offline shape only
  data-asset-catalog.py --stale              # only stale stores (JSON)
  data-asset-catalog.py --query gold         # substring over id/path/…
  data-asset-catalog.py --host tony-dell --kind file --json
  data-asset-catalog.py --out /tmp/x.yml

Env: MDDB_LEADER (default http://100.102.134.91:11023/v1),
     MDDB_CMS    (default http://100.102.134.91:11027/v1),
     BOARD_API   (default https://idc03.taila0626a.ts.net:10000),
     SSH_OPTS    (default "-o BatchMode=yes -o ConnectTimeout=6").
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
JOBS_YML = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"
DATA_CATALOG_YML = REPO / "docs/ssot/infrastructure/ssot.data-catalog.yml"
OUT_YML = REPO / "docs/ssot/generated/data-assets.yml"

MDDB_LEADER = os.environ.get("MDDB_LEADER",
                             "http://100.102.134.91:11023/v1").rstrip("/")
MDDB_CMS = os.environ.get("MDDB_CMS",
                          "http://100.102.134.91:11027/v1").rstrip("/")
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
SSH_OPTS = os.environ.get("SSH_OPTS",
                          "-o BatchMode=yes -o ConnectTimeout=6").split()

# jobs.yml host key -> ssh alias. Everything else maps '_'->'-'
# (tony_dell->tony-dell, tony_omen->tony-omen). 'macbook' is the odd
# one: the jobs host key is `macbook`, the tailnet/ssh name tony-macbook.
SSH_ALIAS = {"macbook": "tony-macbook"}
HOST_ALIAS_REV = {v: k for k, v in SSH_ALIAS.items()}

LOCAL_HOST = os.uname().nodename

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv",
             ".cache", "site-packages"}

# Exec-path tokens that look like data stores.
DATA_PATH_RE = re.compile(r"(?:%h|~|\$HOME)/[^\s'\";|&)]+")
DATA_HINTS = ("gold-eval", "bank-harvest", "set-eval", "hotline",
              "/data/", "data/", "reports/", "var/chaba", "catalog",
              "bank-alerts", "mddb-backups")

EVERY_RE = re.compile(r"^(\d+)(min|m|h|d|s)$")


# ---------------------------------------------------------------------
# schedule -> expected interval (hours). Best-effort OnCalendar parse;
# unparseable -> None (freshness untracked, honest).
# ---------------------------------------------------------------------

def _every_hours(spec: str) -> float | None:
    m = EVERY_RE.match(str(spec or "").strip())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    return {"s": 1 / 3600, "min": 1 / 60, "m": 1 / 60,
            "h": 1.0, "d": 24.0}[unit] * n


def schedule_interval_h(job: dict) -> float | None:
    """Expected producer interval in hours, or None."""
    if job.get("every"):
        return _every_hours(str(job["every"]))
    oc = job.get("on_calendar")
    cal = ("; ".join(oc) if isinstance(oc, list) else str(oc or ""))
    cal = cal.split("#")[0].strip()
    if not cal:
        return None
    low = cal.lower()
    if low in ("hourly", "daily", "weekly", "monthly", "yearly"):
        return {"hourly": 1.0, "daily": 24.0, "weekly": 168.0,
                "monthly": 24.0 * 30.4,
                "yearly": 24.0 * 365.0}[low]
    # minute-step patterns: '*:0/5' -> 5min, '*:17/30:00' -> 30min
    m = re.search(r":0/(\d+)(?::\d+)?$", cal)
    if m:
        return int(m.group(1)) / 60.0
    m = re.search(r":\d+/(\d+):\d+$", cal)
    if m:
        return int(m.group(1)) / 60.0
    # weekday or day-range -> weekly; bare day-of-month -> monthly
    if re.search(r"\b(mon|tue|wed|thu|fri|sat|sun)\b", low):
        return 168.0
    if re.search(r"\*-\*-\d", cal) and "*-*-*" not in cal:
        return 168.0 if ".." in cal else 24.0 * 30.4
    # '*-*-* <timefield>' — timefield '*'->hourly, 'H,HH,..'->n fires/day
    m = re.search(r"\*-\*-\*\s+(\S+)", cal)
    if m:
        tf = m.group(1)
        if tf.startswith("*"):
            return 1.0
        hours = tf.split(":")[0]
        n = len(hours.split(",")) if "," in hours else 1
        return 24.0 / n
    return None


def stale_after_h(interval_h: float | None) -> float | None:
    """Age at which a store counts as stale, given producer cadence."""
    if interval_h is None:
        return None
    if interval_h <= 0.1:
        return 1.0
    if interval_h <= 6:
        return max(4 * interval_h, 2.0)
    if interval_h <= 30:
        return interval_h * 2.0
    return interval_h * 1.5


# ---------------------------------------------------------------------
# jobs.yml loading + producer matching
# ---------------------------------------------------------------------

def load_jobs(path: Path = JOBS_YML) -> dict:
    d = yaml.safe_load(path.read_text()) or {}
    jobs = {}
    for j in d.get("jobs") or []:
        if isinstance(j, dict) and j.get("id"):
            jobs[str(j["id"])] = j
    return {"config": d.get("config") or {}, "jobs": jobs}


def _exec_blob(j: dict) -> str:
    ex = j.get("exec")
    exs = ex if isinstance(ex, list) else [ex]
    return (" ".join(str(e) for e in exs) + " " +
            str(j.get("cwd") or "")).lower()


def _full_blob(j: dict) -> str:
    return yaml.safe_dump(j, allow_unicode=True).lower()


def find_producer_jobs(frags, jobs: dict):
    """-> (exec_hits, related_hits). A job is a producer candidate only
    when the fragment appears in exec/cwd; note/name-only mentions are
    consumers/watchdogs, never cadence evidence."""
    if isinstance(frags, str):
        frags = [frags]
    frags = [f.lower() for f in (frags or []) if f]
    exec_hits, related = [], []
    for j in jobs.values():
        eb, fb = _exec_blob(j), _full_blob(j)
        if any(f in eb for f in frags):
            exec_hits.append(j)
        elif any(f in fb for f in frags):
            related.append(j)
    exec_hits.sort(key=lambda j: schedule_interval_h(j) or 1e9)
    related.sort(key=lambda j: schedule_interval_h(j) or 1e9)
    return exec_hits[:8], related[:8]


def cadence_from_jobs(job_list: list[dict]):
    ids = [str(j.get("id")) for j in job_list]
    ivs = [schedule_interval_h(j) for j in job_list]
    ivs = [i for i in ivs if i is not None]
    fast = min(ivs) if ivs else None
    sched = {str(j.get("id")): str(j.get("every") or
                                    ("; ".join(j["on_calendar"])
                                     if isinstance(j.get("on_calendar"), list)
                                     else j.get("on_calendar") or ""))
             for j in job_list[:6]}
    if fast is None:
        cad = None
    elif fast < 1 / 24:
        cad = f"every {int(round(fast * 1440))}min"
    elif fast < 1:
        cad = f"every {fast:.1f}h"
    elif fast < 48:
        cad = f"every {fast:.0f}h"
    else:
        cad = f"every {fast / 24:.1f}d"
    return ids, fast, cad, sched


# ---------------------------------------------------------------------
# store model
# ---------------------------------------------------------------------

def store(id, kind, host, path, schema="", consumers=None, owner=None,
          sensitivity="internal", source="seed", notes=None,
          endpoint=None, declared_in=None, expect_stale=False,
          track=True, stale_after_h_override=None):
    return {
        "id": id, "kind": kind, "host": host,
        "path": path, "endpoint": endpoint,
        "schema_hint": schema,
        "update": {"jobs": [], "related_jobs": [], "cadence": None,
                   "interval_hours": None, "schedules": {}},
        "consumers": consumers or [],
        "owner_card": owner,
        "sensitivity": sensitivity,
        "source": source,
        "notes": notes,
        "declared_in": declared_in or [],
        "_expect_stale": expect_stale,
        "_track": track,
        "_stale_after_override": stale_after_h_override,
        "last_write": None,
        "status": "unprobed",
        "stale": None,
        "stale_after_hours": None,
    }


# Known stores — the card's seed list, verified+expanded by probe.
# `match` = str|list of fragments matched against job exec/cwd to find
# PRODUCERS (script names work best — data filenames usually only
# appear in notes). stale_after_h overrides the cadence-derived
# threshold where event-driven writes would false-positive.
STORE_SEEDS = [
    # ---- tony-dell ~/gold-eval (YLG gold book + lab state) ----------
    dict(id="gold-position-json", kind="file", host="tony_dell",
         path="~/gold-eval/gold_position.json",
         schema="json: YLG book state (position_bg, lots, cost basis)",
         consumers=["live/my_gold.py", "portfolio-my-page",
                    "gold-my-page", "costbasis.py"],
         owner="OPS-2201", match="ylg_email_sync",
         sensitivity="confidential", stale_after_h=168.0,
         notes="Authoritative gold book; ylg-email-sync merges broker "
               "statements, manual edits possible. EVENT-DRIVEN — the "
               "sync writes only when changes>0 (verified 2026-12-19: "
               "runs every 30m, changes=0 for days = no new broker "
               "mail, NOT a dead job). 7d mtime silence is the stale "
               "line; producer health lives on ylg-email-sync.timer."),
    dict(id="gold-watch-state", kind="file", host="tony_dell",
         path="~/gold-eval/watch_state.json",
         schema="json: intraday signal state (sell-window/zones/regime)",
         consumers=["live/watch.py", "gold-tg-report"],
         owner=None, match="live/watch.py",
         sensitivity="confidential"),
    dict(id="gold-trades-ledger", kind="file", host="tony_dell",
         path="~/gold-eval/trades.jsonl",
         schema="jsonl: FIFO gold trades from YLG monthly statements",
         consumers=["live/my_gold.py", "live/costbasis.py"],
         owner=None, match=None,
         sensitivity="confidential",
         notes="Statement-aggregate ledger — NOT auto-synced "
               "(ylg_email_sync.py writes ylg_ledger.jsonl instead); "
               "manual/statement cadence -> freshness untracked."),
    dict(id="ylg-email-events", kind="file", host="tony_dell",
         path="~/gold-eval/ylg_email_events.jsonl",
         schema="jsonl: YLG order-confirmation emails (auto-synced)",
         consumers=["live/ylg_email_sync.py", "my_gold.py"],
         owner="OPS-2201", match="ylg_email_sync",
         sensitivity="confidential", stale_after_h=168.0,
         notes="EVENT-DRIVEN append — mtime moves only on new YLG "
               "broker mail; 7d silence = stale line (see "
               "gold-position-json note)."),
    dict(id="ylg-ledger", kind="file", host="tony_dell",
         path="~/gold-eval/ylg_ledger.jsonl",
         schema="jsonl: sync-owned YLG position ledger",
         consumers=["live/ylg_email_sync.py"],
         owner="OPS-2201", match="ylg_email_sync",
         sensitivity="confidential", stale_after_h=168.0,
         notes="EVENT-DRIVEN append — same writer/cadence caveat as "
               "ylg-email-events."),
    dict(id="my-gold-state", kind="file", host="tony_dell",
         path="~/gold-eval/my_gold_state.json",
         schema="json: rendered-state sha for Education:My-Gold-Portfolio",
         consumers=["live/my_gold.py", "kasset-ext-watchdog"],
         owner=None, match="live/my_gold.py",
         sensitivity="internal",
         notes="Written only on content flips — quiet periods are "
               "normal; kasset-ext-watchdog owns the dead-man alert."),
    dict(id="gold-tg-report-state", kind="file", host="tony_dell",
         path="~/gold-eval/gold_tg_report_state.json",
         schema="json: last-sent report state (edit-in-place dedupe)",
         consumers=["live/gold_tg_report.py"],
         owner=None, match="live/gold_tg_report.py",
         sensitivity="internal"),
    dict(id="gold-paper-ledgers", kind="dir", host="tony_dell",
         path="~/gold-eval/paper",
         schema="dir: ledger_{oos,oos-vol,oos-sm2t15mh730,...}.csv + "
                "cron.log — daily paper-trade variants",
         consumers=["live/paper_trade.py", "portfolio-pulse"],
         owner=None, match="gold-eval/paper",
         sensitivity="internal"),
    dict(id="gold-forecast-store", kind="dir", host="tony_dell",
         path="~/gold-eval/forecast",
         schema="dir: predictions.jsonl, report.{md,json}, trail/set_trail "
                "probe state — forecast-vs-reality ledger",
         consumers=["live/advisor_emit.py", "forecast_resolve.py",
                    "forecast_report.py"],
         owner="OPS-2434", match="gold-eval/forecast",
         sensitivity="internal"),

    # ---- tony-dell ~/bank-harvest (bank/KAsset recon) -----------------
    dict(id="kasset-summary", kind="file", host="tony_dell",
         path="~/bank-harvest/kasset_summary.json",
         schema="json: KAsset fund positions summary (era A/B)",
         consumers=["kasset-recon.py", "my_funds.py",
                    "portfolio-my-page", "kasset-ext-watchdog"],
         owner=None, match="kasset-recon",
         sensitivity="confidential"),
    dict(id="kasset-ledger", kind="file", host="tony_dell",
         path="~/bank-harvest/kasset_ledger.jsonl",
         schema="jsonl: KAsset trade/position ledger rows",
         consumers=["kasset-recon.py", "my_funds.py"],
         owner=None, match="kasset-recon",
         sensitivity="confidential"),
    dict(id="kasset-trades", kind="file", host="tony_dell",
         path="~/bank-harvest/kasset_trades.jsonl",
         schema="jsonl: harvested KAsset trade emails "
                "(+ kasset_trades_gmail.jsonl sibling)",
         consumers=["kasset-recon.py"],
         owner=None, match="kasset-harvest",
         sensitivity="confidential", stale_after_h=200.0,
         notes="Written by kasset-trade-harvest (Sun 05:30 weekly) — "
               "200h covers the weekly gap + slack; matched-job "
               "min-interval (12h nav-harvest) would false-positive."),
    dict(id="cash-summary", kind="file", host="tony_dell",
         path="~/bank-harvest/cash_summary.json",
         schema="json: cash/wallet/securities-cash positions",
         consumers=["portfolio-my-page", "portfolio-morning-digest",
                    "kasset-ext-watchdog"],
         owner=None, match="cash_positions",
         sensitivity="confidential"),
    dict(id="my-portfolio-state", kind="file", host="tony_dell",
         path="~/bank-harvest/my_portfolio_state.json",
         schema="json: rendered-state sha for Education:My-Portfolio",
         consumers=["live/my_portfolio.py"],
         owner=None, match="live/my_portfolio.py",
         sensitivity="internal", stale_after_h=30.0,
         notes="Written only on content change (sha1 gate) — portfolio "
               "inputs refresh daily, so >30h silence means the page "
               "job or its inputs are quiet/stuck."),
    dict(id="bank-txns-db", kind="db", host="tony_dell",
         path="~/bank-harvest/txns.db",
         schema="sqlite: txns(bank,account,posted_date,counterparty,"
                "debit,credit,balance,source,doc) — the structured "
                "finance source",
         consumers=["scripts/ops/bank-tx.py", "portfolio-cash-harvest"],
         owner="OPS-2365", match="bank-tx-index",
         sensitivity="confidential"),
    dict(id="bank-pdf-index-db", kind="db", host="tony_dell",
         path="~/bank-harvest/pdf-index.db",
         schema="sqlite FTS5: docs(path,bank,status) + statement text",
         consumers=["bank-pdf-index.py", "search-index-audit",
                    "fanout pdf-index"],
         owner=None, match="bank-pdf-index",
         sensitivity="confidential"),
    dict(id="bank-harvest-manifest", kind="file", host="tony_dell",
         path="~/bank-harvest/manifest.jsonl",
         schema="jsonl: harvest manifest rows (resumable state)",
         consumers=["bank-harvest.py"],
         owner="OPS-1797", match="bank-harvest.py",
         sensitivity="confidential"),
    dict(id="hotmail-meta", kind="file", host="tony_dell",
         path="~/hotmail-meta.jsonl",
         schema="jsonl: ~77k hotmail message metadata rows",
         consumers=["fanout.py", "bank-harvest discovery",
                    "ylg-email-sync", "kasset harvests"],
         owner=None, match="hotmail-scan",
         sensitivity="confidential",
         declared_in=["ssot.data-catalog.yml#hotmail-meta"]),
    dict(id="bank-alerts-dir", kind="dir", host="tony_dell",
         path="~/bank-alerts",
         schema="dir: per-domain alert *.jsonl + txns/ parse output",
         consumers=["bank-alert-index.py", "bank-tx-index.py",
                    "catalog-drift.py"],
         owner=None, match="bank-alert-index",
         sensitivity="confidential",
         declared_in=["ssot.data-catalog.yml#bank-alerts"]),
    dict(id="kasset-search-cache", kind="dir", host="tony_dell",
         path="~/bank-harvest/kasset-search",
         schema="dir: persistent KAsset mail-search caches",
         consumers=["kasset-harvest.py --search"],
         owner=None, match="kasset-fund-recon",
         sensitivity="confidential", stale_after_h=168.0,
         notes="Cache dir — rewritten only when --search turns up new "
               "KAsset mail; 7d silence = stale line, not per-run."),

    # ---- tony-macbook legacy copies (verified stale by probe) --------
    dict(id="macbook-bank-harvest", kind="dir", host="macbook",
         path="~/bank-harvest",
         schema="dir: kasset_{summary.json,ledger.jsonl,recon_report.txt}",
         consumers=["(legacy — nothing live reads this)"],
         owner=None, match=None,
         sensitivity="confidential", expect_stale=True,
         notes="LEGACY copy — the live bank-harvest store and all its "
               "jobs run on tony-dell. Frozen ~2026-12-13; kept for "
               "history. Cataloged so 'where is bank data' doesn't "
               "resolve here by accident."),
    dict(id="macbook-gold-eval", kind="dir", host="macbook",
         path="~/gold-eval",
         schema="dir: vestigial (paper/ only)",
         consumers=[], owner=None, match=None,
         sensitivity="internal", expect_stale=True,
         notes="Vestigial — live gold-eval is on tony-dell."),

    # ---- tony-dell experiments/*/data + state dirs --------------------
    dict(id="gold-lab-data", kind="dir", host="tony_dell",
         path="~/CascadeProjects/chaba/experiments/"
              "gold-thb-usd-causality/data",
         schema="dir ~380 files: xau_usd*.csv, usd_thb*.csv, mai.csv, "
                "set{,50,100}*.csv, set-foreign-trade.csv, "
                "set_intraday/, gdelt_raw/, news_sentiment_*.csv, "
                "set_market_stats_monthly.csv, "
                "bot_interest_rates_monthly.csv, th_cpi_monthly.csv, "
                "set_breadth_daily.csv, set_*_daily.csv "
                "(set-market-expansion job outputs)",
         consumers=["live/*.py", "daily_loop.py", "research/*",
                    "paper_trade.py"],
         owner=None,
         match=["collect.py", "collect_set_intraday",
                "fetch_global_indexes", "fetch_crypto_bars",
                "news_sentiment.py", "fetch_set_market_live",
                "fetch_set_market_stats", "fetch_bot_macro",
                "derive_set_breadth"],
         sensitivity="internal", stale_after_h=96.0,
         notes="Market-calendar store — weekends/hols legitimately go "
               "days without writes; 96h threshold covers that."),
    dict(id="set-eval-state", kind="dir", host="tony_dell",
         path="~/set-eval",
         schema="dir: screen_state.json, set_positions_live.json, "
                "set_positions_aihub.json, settrade-portfolio/, "
                "shadow-alerts/, paper/, mean-reversion/ — SET paper "
                "eval state + broker-book feeds",
         consumers=["trading-strategy-eval/daily_loop.py",
                    "set-paper-trade", "trading-shadow-alerts",
                    "portfolio-pulse", "portfolio-morning-advice",
                    "settrade-aihub-portfolio"],
         owner=None, match="set-eval",
         sensitivity="internal", stale_after_h=96.0,
         notes="Trading-day store — 96h covers weekends."),
    dict(id="pm25-lab-data", kind="dir", host="tony_dell",
         path="~/CascadeProjects/chaba/experiments/pm25-lab/data",
         schema="dir: pm25-{bkk,cnx,kk}.csv + brief_lesson.wikitext",
         consumers=["pm25-air-lab job", "lesson-add.py"],
         owner=None, match="pm25-lab",
         sensitivity="internal"),

    # ---- idc03 served checkout (chaba-tony-dell) ----------------------
    dict(id="news-candidates-pool", kind="file", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/experiments/"
              "fdi-sector-impact/data/news_candidates.jsonl",
         schema="jsonl ~16.7k rows: news-event candidate pool "
                "(cid-deduped; GET /news-candidates reads this file)",
         consumers=["board-api /news-candidates", "event_news_study.py",
                    "news-event-feeds", "primary-source-boi"],
         owner="OPS-2607",
         match=["news_event_feeds", "primary_source_feeds"],
         sensitivity="internal", stale_after_h=30.0,
         notes="GITIGNORED — lives only in the served checkout; the "
               "card's 'data/news_candidates.jsonl' shorthand resolves "
               "HERE (experiments/fdi-sector-impact/data/). Event-"
               "driven appends — 30h silence = feeds likely broken."),
    dict(id="news-event-study-csv", kind="file", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/experiments/"
              "fdi-sector-impact/data/news_event_study_th.csv",
         schema="csv: event x basket x window CAR results "
                "(news_event_study_{th,us}.csv pair — th shown, us "
                "sibling same dir)",
         consumers=["news-event-study job", "event_classes.yml",
                    "backtest_rules_*.yml"],
         owner=None, match="news_event_study",
         sensitivity="internal",
         notes="Daily 06:35 news-event-study output on the served "
               "checkout. Verified present 2026-12-19."),
    dict(id="news-es-summary", kind="file", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/experiments/"
              "fdi-sector-impact/data/news_es_summary_th.json",
         schema="json: per-basket/window stats + hypothesis verdicts "
                "(news_es_summary_{th,us}.json pair)",
         consumers=["news-event-study job", "idea-register"],
         owner=None, match="news_event_study",
         sensitivity="internal",
         notes="Daily 06:35 news-event-study output (us sibling "
               "same dir). Verified present 2026-12-19."),
    dict(id="moc-trade-monthly", kind="file", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/experiments/"
              "fdi-sector-impact/data/moc_trade_monthly.csv",
         schema="csv: Thailand monthly trade stats (MOC OPENDATA) "
                "+ moc_trade_releases.csv sibling",
         consumers=["moc_trade_event_study.py", "backtest_rules_*.yml"],
         owner=None, match="fetch_moc_trade",
         sensitivity="internal",
         notes="Written by fetch_moc_trade.py — AD-HOC (no declared "
               "job). Verified ABSENT on the idc03 served checkout "
               "2026-12-19 -> status missing is honest: expected by "
               "the card seed + moc_trade_event_study.py but never "
               "run there."),
    dict(id="fdi-set-stocks", kind="dir", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/experiments/"
              "fdi-sector-impact/data/set_stocks",
         schema="dir: per-ticker price panels (SET50+watch universe)",
         consumers=["event_news_study.py", "news-event-study job",
                    "primary_source_feeds.py"],
         owner=None, match=["fetch_set_archive", "set_stocks"],
         sensitivity="internal", stale_after_h=96.0,
         notes="Panels refreshed by news-event-study daily "
               "(fetch_set_archive.py --refresh); market-calendar "
               "quiet spells -> 96h."),
    dict(id="fdi-us-prices", kind="dir", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/experiments/"
              "fdi-sector-impact/data/us_prices",
         schema="dir: US-listed price panels for cross-market CARs",
         consumers=["event_news_study.py", "news-event-study job",
                    "fetch_us_prices.py"],
         owner=None, match=["fetch_us_prices", "us_prices"],
         sensitivity="internal", stale_after_h=96.0,
         notes="Panels refreshed daily by news-event-study "
               "(fetch_us_prices.py --force); weekends -> 96h."),
    dict(id="fdi-event-catalog", kind="dir", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/experiments/"
              "fdi-sector-impact/catalog",
         schema="dir: events_{th,us}.jsonl, news_events_*.jsonl, "
                "macro_events_th.jsonl — promoted event catalog",
         consumers=["event_news_study.py", "POST /news-event promote"],
         owner=None, match=None, track=False,
         sensitivity="internal",
         notes="Continuous writes via board-api /news-event promote + "
               "study runs — freshness untracked."),
    dict(id="fdi-data-dir", kind="dir", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/experiments/"
              "fdi-sector-impact/data",
         schema="dir: remainder of the fdi data plane "
                "(news_es_summary_*.json, *_seen.txt, watch.txt, "
                "primary_source_seen.txt)",
         consumers=["news_event_feeds.py", "primary_source_feeds.py",
                    "event_news_study.py"],
         owner=None,
         match=["news_event_feeds", "primary_source_feeds"],
         sensitivity="internal", stale_after_h=30.0,
         notes="Umbrella for the dir; named files above are the "
               "card-spot-check stores. Event-driven — 30h threshold."),
    dict(id="served-checkout-data", kind="dir", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/data",
         schema="dir: etoro/, vi-{backtest,flags,paper,score}/, "
                "report-ledger-digest-state.json, migration-snapshots/",
         consumers=["board-api (etoro catalog)", "vi-paper jobs",
                    "report-delivery-digest"],
         owner=None, match=None, track=False,
         sensitivity="internal",
         notes="Mixed producers + gitignored runtime state + committed "
               "subtrees (data/etoro is git-tracked) — per-subdir "
               "entries own freshness where it matters."),
    dict(id="report-ledger-digest-state", kind="file", host="idc03",
         path="~/CascadeProjects/chaba-tony-dell/data/"
              "report-ledger-digest-state.json",
         schema="json: last-digest baseline for delivery transitions",
         consumers=["report-delivery-digest.py"],
         owner=None, match="report-delivery-digest",
         sensitivity="internal"),

    # ---- checkout-relative trees (every checkout; writer = idc03) ----
    dict(id="kanban-cards", kind="dir", host="checkout",
         path="docs/ssot/kanban/cards",
         schema="dir: one yml per card (+ archive/) — comms/requests/"
                "action append-only trails",
         consumers=["board-api", "dispatch lanes", "report-ledger.py",
                    "merge-sweep"],
         owner=None, match=None, track=False,
         sensitivity="internal",
         notes="Single-writer: board-api on idc03 served checkout; "
               "kanban-commit.timer auto-commits ~15min. Git tree — "
               "freshness owned by the writer jobs, not file mtime."),
    dict(id="focus-inbox", kind="dir", host="checkout",
         path="docs/ssot/focus-inbox",
         schema="dir: dated yml inbox items (+ processed/)",
         consumers=["sweeps", "report-ledger.py", "focus-dispatcher"],
         owner=None, match=None, track=False, sensitivity="internal"),
    dict(id="ssot-generated", kind="dir", host="checkout",
         path="docs/ssot/generated",
         schema="dir: generated indexes — report-ledger.yml (nightly), "
                "jobs.<host>.yml (render-jobs), data-assets.yml (this)",
         consumers=["board-api /report-ledger", "/data-assets",
                    "jobs-render"],
         owner=None, match=None, track=False, sensitivity="internal"),
    dict(id="docs-reports", kind="dir", host="checkout",
         path="docs/reports",
         schema="dir: *.md report artifacts (committed + generated)",
         consumers=["report pipelines", "digests", "agents"],
         owner=None, match=None, track=False, sensitivity="internal"),
    dict(id="idea-register", kind="file", host="checkout",
         path="docs/ssot/idea-register.yml",
         schema="yml: idea pipeline register (hypotheses -> verdicts)",
         consumers=["idea-evaluation-pipeline", "news-event-rescore"],
         owner=None, match=None, track=False, sensitivity="internal"),
    dict(id="ssot-jobs-manifest", kind="file", host="checkout",
         path="docs/ssot/infrastructure/ssot.jobs.yml",
         schema="yml: THE scheduled-work manifest — cadence SSOT this "
                "catalog derives from",
         consumers=["render-jobs.py", "job-dispatcher.py",
                    "data-asset-catalog.py"],
         owner=None, match=None, track=False, sensitivity="internal"),
    dict(id="ssot-data-catalog", kind="file", host="checkout",
         path="docs/ssot/infrastructure/ssot.data-catalog.yml",
         schema="yml: OPS-1989 declared analytical asset registry "
                "(merged into this catalog as source=declared-catalog)",
         consumers=["data-census.py", "catalog-drift.py",
                    "data-asset-catalog.py"],
         owner="OPS-1989", match=None, track=False,
         sensitivity="internal"),
    dict(id="ssot-search-indexes", kind="file", host="checkout",
         path="docs/ssot/infrastructure/ssot.search-indexes.yml",
         schema="yml: searchable-index registry + freshness contracts "
                "(search-index-audit owns drift)",
         consumers=["search-index-audit", "catalog-drift.py"],
         owner=None, match=None, track=False, sensitivity="internal"),
    dict(id="ada-memory-tree", kind="dir", host="checkout",
         path="docs/ada-memory",
         schema="dir: ada memory mirror docs (general/projects/people/"
                "home/inbox banks)",
         consumers=["ada-voice recall", "fanout mddb", "agents"],
         owner=None, match=None, track=False, sensitivity="private"),
    dict(id="etoro-catalog", kind="dir", host="checkout",
         path="data/etoro",
         schema="dir: instruments.csv (~15.3k slugs) + catalog-summary.json"
                " — GIT-TRACKED, refreshed by etoro-bars-refresh on "
                "tony_dell then synced",
         consumers=["etoro-bars-refresh", "advisory scans"],
         owner=None, match="etoro-catalog.py",
         sensitivity="internal"),

    # ---- MDDB planes + named collections ------------------------------
    dict(id="mddb-cms-plane", kind="db", host="idc03",
         path="http://100.102.134.91:11027/v1",
         endpoint="http://100.102.134.91:11027/v1",
         schema="MDDB plane: ada-cms-pages(~1951), chaba-lessons(354), "
                "job-runs(~522k), infrastructure-ssot(~20k), "
                "documents, chaba-glossary, kb-* — the CMS content plane",
         consumers=["ada-voice", "info-find", "lesson mirror",
                    "report-ledger.py", "board-api"],
         owner=None, match=None, sensitivity="private",
         notes="Collections are partitioned across planes — chaba-"
               "lessons lives HERE (:11027), not on the :11023 leader "
               "(OPS-2015 split-brain trap)."),
    dict(id="mddb-leader-plane", kind="db", host="idc03",
         path="http://100.102.134.91:11023/v1",
         endpoint="http://100.102.134.91:11023/v1",
         schema="MDDB leader plane: ada-ha-bank-* (~20 banks), "
                "devin-lesson-bank, ada-ha-nlm-answers-*, events",
         consumers=["ada-voice memory", "mddb-vector-reindex",
                    "embed lanes"],
         owner=None, match=None, sensitivity="private"),
    dict(id="mddb-chaba-lessons", kind="db", host="idc03",
         path="collection:chaba-lessons@mddb-cms",
         endpoint="http://100.102.134.91:11027/v1",
         schema="collection: one doc per lesson topic slug (upsert); "
                "html content + level + thai mirror",
         consumers=["agents via MDDB search", "spaced review",
                    "Education surface", "embed-lane-lessons"],
         owner=None, match=None, sensitivity="private",
         notes="Written via board-api /lesson -> MDDB mirror "
               "(mddb-cms content plane)."),
    dict(id="mddb-ada-cms-pages", kind="db", host="idc03",
         path="collection:ada-cms-pages@mddb-cms",
         endpoint="http://100.102.134.91:11027/v1",
         schema="collection: CMS report/wiki pages (~1951 docs)",
         consumers=["report-ledger.py", "CMS surface", "digests"],
         owner=None, match=None, sensitivity="private"),
    dict(id="mddb-job-runs", kind="db", host="idc03",
         path="collection:job-runs@mddb-cms",
         endpoint="http://100.102.134.91:11027/v1",
         schema="collection: ~522k job-run envelopes (jobrun metadata "
                "rollout)",
         consumers=["job-run-distill.py", "fleet-jobs-report.py",
                    "jobruns.py"],
         owner=None, match=None, sensitivity="internal"),

    # ---- board-api read surfaces --------------------------------------
    dict(id="board-api-cards", kind="api", host="idc03",
         path="/cards", endpoint=f"{BOARD_API}/cards",
         schema="api: filtered card reads (?id&column&tag&fields&compact)",
         consumers=["agents", "dispatch", "digests"],
         owner=None, match=None, sensitivity="internal"),
    dict(id="board-api-lesson", kind="api", host="idc03",
         path="/lesson", endpoint=f"{BOARD_API}/lesson",
         schema="api: WP lesson CPT + wiki pages door — Education:"
                "My-Gold-Portfolio, My-Portfolio, My-Funds-Portfolio "
                "live here",
         consumers=["lesson-add.py", "kasset-my-page", "gold-my-page",
                    "portfolio-my-page"],
         owner=None, match=None, sensitivity="private"),
    dict(id="board-api-report", kind="api", host="idc03",
         path="/report", endpoint=f"{BOARD_API}/report",
         schema="api: WP report CPT + ada-cms-pages reports "
                "(search|note|create)",
         consumers=["report pipelines", "data-census --publish",
                    "report-delivery-digest"],
         owner=None, match=None, sensitivity="private"),
    dict(id="board-api-report-ledger", kind="api", host="idc03",
         path="/report-ledger", endpoint=f"{BOARD_API}/report-ledger",
         schema="api: filtered view of generated/report-ledger.yml",
         consumers=["/apps/report-ledger page", "agents"],
         owner="KNB-0070", match=None, sensitivity="internal"),
    dict(id="board-api-news-candidates", kind="api", host="idc03",
         path="/news-candidates",
         endpoint=f"{BOARD_API}/news-candidates",
         schema="api: paginated read over news_candidates.jsonl "
                "(?state=&limit=&offset=)",
         consumers=["news-event studies", "agents", "dispatch "
                    "worktrees (pull-then-study)"],
         owner="OPS-2607", match=None, sensitivity="internal"),
    dict(id="board-api-jobs", kind="api", host="idc03",
         path="/jobs", endpoint=f"{BOARD_API}/jobs",
         schema="api: read-only execution evidence (lane metrics, "
                "runner usage, envelopes)",
         consumers=["control pane", "agents"],
         owner="KNB-0229", match=None, sensitivity="internal"),
    dict(id="board-api-publish", kind="api", host="idc03",
         path="/publish", endpoint=f"{BOARD_API}/publish",
         schema="api: canonical PublicationEvent fan-out (nest_job, "
                "lesson, report, news CPT, telegram, comms, ledger)",
         consumers=["all producers"],
         owner=None, match=None, sensitivity="internal"),

    # ---- external feeds (sources, not stores) -------------------------
    dict(id="feed-ylg-email", kind="feed", host="tony_dell",
         path="hotmail:ylggoldwallet@* via Graph",
         schema="feed: YLG statement PDFs + order confirmations -> "
                "gold_position.json / ylg_*.jsonl",
         consumers=["ylg-email-sync job"], owner="OPS-2201",
         match=None, sensitivity="confidential"),
    dict(id="feed-set-newswire", kind="feed", host="tony_dell",
         path="set.or.th /api/set/news/search (Incapsula-walled, "
              "xvfb Chrome)",
         schema="feed: SET filings/news -> news_candidates via api sink",
         consumers=["primary-source-set job"], owner="OPS-2616",
         match=None, sensitivity="internal"),
    dict(id="feed-boi-osos", kind="feed", host="idc03",
         path="osos.boi.go.th E-NEWS year groups (plain HTTPS)",
         schema="feed: BOI/OSOS items -> news_candidates.jsonl",
         consumers=["primary-source-boi job"], owner="OPS-2616",
         match=None, sensitivity="internal"),
    dict(id="feed-google-news-rss", kind="feed", host="idc03",
         path="Google News RSS queries (news_event_feeds.py)",
         schema="feed: curated queries -> news_candidates.jsonl + "
                "digest",
         consumers=["news-event-feeds job"], owner="OPS-2607",
         match=None, sensitivity="internal"),
]


# ---------------------------------------------------------------------
# declared catalog (ssot.data-catalog.yml) ingest
# ---------------------------------------------------------------------

_KIND_MAP = {
    "http-api": "api", "api": "api", "file-jsonl": "file",
    "gdrive-jsonl": "file", "gdrive-pdfs": "file", "gdrive-tree": "file",
    "sqlite-fts": "db", "sqlite": "db", "git-tree": "file",
    "git": "file", "dir-jsonl": "dir", "file": "file",
}

_PATH_TOKEN_RE = re.compile(
    r"(https?://[^\s,;)\"']+|gdrive:[^\s,;)\"']+|"
    r"~/[^\s,;)\"']+|%h/[^\s,;)\"']+|/[^\s,;)\"']+|docs/[^\s,;)\"']+)")
_KNOWN_HOST_PREFIX = re.compile(
    r"^(tony-dell|tony-omen|idc01|idc02|idc03|con01|mn01|"
    r"macbook|tony-macbook|gdrive)\s*:")


def _declared_parse(location: str):
    """-> (host, path, endpoint). Descriptive locations with no real
    path -> ('external', location, None) — declared-only, no probe."""
    loc = str(location or "").strip()
    host_hint = None
    m = _KNOWN_HOST_PREFIX.match(loc)
    if m:
        host_hint = HOST_ALIAS_REV.get(m.group(1),
                                       m.group(1)).replace("-", "_")
        rest = loc[m.end():].strip()
    else:
        rest = loc
    # gdrive: prefix was consumed as host hint — rebuild the remote
    # path from the remainder instead of matching an absolute '/'
    # token inside it.
    if host_hint == "gdrive":
        tok = "gdrive:" + rest.split()[0].rstrip(".,:") \
            .split("*")[0].rstrip("/") if rest.split() else None
        return "gdrive", tok or loc, None
    tok = None
    for t in _PATH_TOKEN_RE.findall(rest):
        t = t.rstrip(".,:")
        # cut glob tails: 'cards/*.yml' -> 'cards'
        t = t.split("*")[0].rstrip("/")
        # reject API routes / single-segment abs paths ('/lesson')
        if t.startswith("/") and t.count("/") < 2:
            continue
        # first plausible token wins: http endpoint, home path,
        # docs/ tree, or a multi-segment absolute path
        if t.startswith(("http", "~/", "docs/")) or \
                (t.startswith("/") and t.count("/") >= 2):
            tok = t
            break
    if tok is None:
        return "external", loc, None
    if tok.startswith("http"):
        return (host_hint or "fleet"), tok, tok
    if tok.startswith("%h/"):
        return "fleet", "~" + tok[2:], None
    if tok.startswith(("~/", "/", "docs/")):
        return (host_hint or "checkout"), tok, None
    return "external", loc, None


def _norm_endpoint(ep: str) -> str:
    ep = str(ep or "").strip().rstrip("/")
    if ep.endswith("/v1"):
        ep = ep[:-3]
    return ep


def ingest_declared_catalog(path: Path, existing_keys: set) -> list[dict]:
    out = []
    try:
        cat = yaml.safe_load(path.read_text()) or {}
    except Exception as e:
        return [{"error": f"catalog unreadable: {e}"}]
    for a in cat.get("assets") or []:
        if not isinstance(a, dict) or not a.get("id"):
            continue
        host, p, endpoint = _declared_parse(str(a.get("location") or ""))
        key = (host, _norm_path(p))
        ekey = ("endpoint", _norm_endpoint(endpoint)) \
            if endpoint else None
        if key in existing_keys or (ekey and ekey in existing_keys):
            continue
        kind = _KIND_MAP.get(str(a.get("kind") or "").lower(), "file")
        st = store(
            id=f"cat-{a['id']}", kind=kind, host=host, path=p,
            endpoint=endpoint,
            schema=str((a.get("schema") or {}).get("grain") or
                       a.get("title") or "")[:160],
            consumers=[str(c) for c in (a.get("consumers") or [])][:6],
            owner=str(a.get("producer") or "")[:80] or None,
            sensitivity=str(a.get("sensitivity") or "internal"),
            source="declared-catalog",
            notes=f"Declared in ssot.data-catalog.yml ({a['id']}); "
                  f"census probe: {(a.get('census') or {}).get('probe')} "
                  f"— data-census.py owns its freshness",
            declared_in=[f"ssot.data-catalog.yml#{a['id']}"])
        st["status"] = "declared"
        out.append(st)
    return out


# ---------------------------------------------------------------------
# exec-path discovery
# ---------------------------------------------------------------------

def discover_exec_paths(jobs: dict, covered: set,
                        cap: int = 40) -> list[dict]:
    found = {}
    for j in jobs.values():
        jid = str(j.get("id"))
        texts = []
        ex = j.get("exec")
        texts += [str(e) for e in (ex if isinstance(ex, list) else [ex])]
        if j.get("cwd"):
            texts.append(str(j["cwd"]))
        for t in texts:
            for tok in DATA_PATH_RE.findall(t):
                tok = tok.rstrip(".,:)]}")
                if not any(h in tok for h in DATA_HINTS):
                    continue
                if re.search(r"\.(log|tmp|pid|lock)$", tok):
                    continue
                # code/env paths are not data stores
                if re.search(r"\.(py|sh|bash|js|mjs|ts|tsx|jsx|rb|pl|"
                             r"yml|yaml|toml|cfg|ini|service|timer)$",
                             tok):
                    continue
                if "/venv/" in tok or "/bin/" in tok or \
                        "/scripts/" in tok or "/node_modules/" in tok:
                    continue
                host = str(j.get("host") or "")
                p = re.sub(r"^%h|^~", "~", tok)
                key = (host, _norm_path(p))
                if key in covered or key in found:
                    if key in found:
                        found[key]["jobs"].add(jid)
                    continue
                found[key] = {"host": host, "path": p, "jobs": {jid}}
    out = []
    for (host, _), ent in sorted(found.items()):
        if len(out) >= cap:
            break
        job_list = [jobs[i] for i in sorted(ent["jobs"]) if i in jobs]
        ids, fast, cad, sched = cadence_from_jobs(job_list)
        out.append(store(
            id=f"disc-{re.sub(r'[^a-z0-9]+', '-', ent['path'].lower())[:60]}"
                f"-{host}",
            kind="file", host=ent["host"], path=ent["path"],
            schema="discovered: path token in job exec/cwd — probe "
                   "resolves file vs dir",
            consumers=[f"job:{i}" for i in ids[:4]],
            sensitivity="internal", source="jobs-exec",
            notes="Auto-discovered from ssot.jobs.yml exec paths; "
                  "verify before relying."))
        out[-1]["update"] = {"jobs": ids, "related_jobs": [],
                             "cadence": cad, "interval_hours": fast,
                             "schedules": sched}
    return out


def _norm_path(p: str) -> str:
    p = str(p or "").strip().rstrip("/")
    p = re.sub(r"^%h", "~", p)
    return p


# ---------------------------------------------------------------------
# probes
# ---------------------------------------------------------------------

def _ssh_name(host_key: str) -> str:
    return SSH_ALIAS.get(host_key, str(host_key).replace("_", "-"))


def _is_local_host(host_key: str) -> bool:
    if host_key == "checkout":
        return True
    if host_key in ("fleet", "gdrive", "external", ""):
        return False
    return _ssh_name(host_key) == LOCAL_HOST or \
        str(host_key).replace("_", "-") == LOCAL_HOST


REMOTE_STAT_PY = r'''
import json, os, sys, time
paths = __PATHS__
out = {}
SKIP = {".git","node_modules","__pycache__",".venv","venv",
        ".cache","site-packages"}
now = time.time()
for raw in paths:
    p = os.path.expanduser(raw)
    ent = {"path": p}
    try:
        st = os.stat(p)
        ent["exists"] = True
        ent["is_dir"] = os.path.isdir(p)
        if ent["is_dir"]:
            n = 0; newest = st.st_mtime; total = 0
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP]
                for f in files:
                    n += 1
                    if n > 20000:
                        break
                    try:
                        s = os.stat(os.path.join(root, f))
                        newest = max(newest, s.st_mtime)
                        total += s.st_size
                    except OSError:
                        pass
                if n > 20000:
                    break
            ent["files"] = n
            ent["bytes"] = total
            ent["mtime"] = newest
        else:
            ent["bytes"] = st.st_size
            ent["mtime"] = st.st_mtime
    except OSError as e:
        ent["exists"] = False
        ent["error"] = str(e)[:120]
    out[raw] = ent
print(json.dumps(out))
'''


def probe_remote_group(host_key: str, paths: list[str],
                       timeout: int = 60) -> dict:
    target = _ssh_name(host_key)
    # paths are embedded as a Python literal — survives ssh arg
    # splitting/quoting (a JSON argv broke on spaces, 2026-12-19).
    code = REMOTE_STAT_PY.replace("__PATHS__", json.dumps(paths))
    try:
        r = subprocess.run(
            ["ssh"] + SSH_OPTS + [target, "python3", "-"],
            input=code, capture_output=True, text=True,
            timeout=timeout)
        if r.returncode != 0:
            return {"__error__": (r.stderr or r.stdout).strip()[:200]}
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception as e:
        return {"__error__": str(e)[:200]}


def probe_local_path(path: str) -> dict:
    p = Path(os.path.expanduser(path))
    ent = {"path": str(p)}
    try:
        st = p.stat()
        ent["exists"] = True
        ent["is_dir"] = p.is_dir()
        if ent["is_dir"]:
            files = [f for f in p.rglob("*") if f.is_file()]
            ent["files"] = len(files)
            ent["bytes"] = sum(f.stat().st_size
                               for f in files[:20000])
            ent["mtime"] = max(
                (f.stat().st_mtime for f in files[:20000]),
                default=st.st_mtime)
        else:
            ent["bytes"] = st.st_size
            ent["mtime"] = st.st_mtime
    except OSError as e:
        ent["exists"] = False
        ent["error"] = str(e)[:120]
    return ent


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(
        ts, dt.timezone.utc).isoformat(timespec="seconds")


def apply_probe(st: dict, ent: dict | None, now: dt.datetime):
    if ent is None:
        st["status"] = "unreachable"
        st["probe"] = "no stat returned"
        return
    if not ent.get("exists"):
        st["status"] = "missing"
        st["probe"] = ent.get("error") or "not found"
        return
    mt = ent.get("mtime")
    st["status"] = "ok"
    st["is_dir"] = ent.get("is_dir")
    st["bytes"] = ent.get("bytes")
    st["files"] = ent.get("files")
    if mt:
        age_h = (now.timestamp() - mt) / 3600.0
        st["last_write"] = {"at": _iso(mt),
                            "age_hours": round(age_h, 2)}
    if not st.get("_track"):
        st["stale"] = None
        st["status"] = "untracked"
        return
    interval = (st.get("update") or {}).get("interval_hours")
    sa = st.get("_stale_after_override") or stale_after_h(interval)
    st["stale_after_hours"] = sa
    if st.get("_expect_stale"):
        # known-frozen legacy copy — stale by design, no cadence needed
        st["stale"] = True
        st["status"] = "stale"
        st["notes"] = ((st.get("notes") or "") +
                       " [expect_stale: legacy copy]").strip()
    elif sa is None:
        st["stale"] = None
        st["status"] = "untracked"
    elif mt is None:
        st["stale"] = None
    else:
        st["stale"] = age_h > sa
        if st["stale"]:
            st["status"] = "stale"


def probe_all(stores: list[dict], do_probe: bool,
              do_api: bool = True) -> dict:
    stats = {"probed_hosts": [], "unreachable_hosts": [],
             "api_probed": 0, "api_failed": 0, "skipped": 0}
    now = dt.datetime.now(dt.timezone.utc)
    if not do_probe:
        stats["skipped"] = len(stores)
        stats["note"] = "--no-probe: last_write/status unprobed"
        return stats

    groups: dict[str, list[dict]] = {}
    for st in stores:
        if st["status"] != "unprobed":
            continue
        # file-backed stores: file/dir always; db only when its path
        # is a filesystem path (sqlite files), not a collection/URL.
        fileish = st["kind"] in ("file", "dir") or (
            st["kind"] == "db" and st["path"].startswith(("~", "/")))
        if not fileish:
            continue
        host = st["host"]
        p = st["path"]
        if host == "gdrive" or any(c in p for c in "*?["):
            st["status"] = "declared"
            st["probe"] = "remote/glob path — data-census owns probe"
            continue
        if _is_local_host(host):
            lp = str(REPO / p) if host == "checkout" else p
            apply_probe(st, probe_local_path(
                os.path.expanduser(lp)), now)
        else:
            groups.setdefault(host, []).append(st)

    def _run_group(item):
        host, sts = item
        return host, sts, probe_remote_group(
            host, [s["path"] for s in sts])

    with ThreadPoolExecutor(max_workers=6) as ex:
        for host, sts, res in ex.map(_run_group, groups.items()):
            stats["probed_hosts"].append(_ssh_name(host))
            if "__error__" in res:
                stats["unreachable_hosts"].append(
                    {"host": _ssh_name(host), "error": res["__error__"]})
                for st in sts:
                    st["status"] = "unreachable"
                    st["probe"] = res["__error__"]
                continue
            for st in sts:
                apply_probe(st, res.get(st["path"]), now)

    if do_api:
        def _http(st):
            ep = st.get("endpoint") or ""
            if not ep.startswith("http"):
                return st, None
            try:
                with urllib.request.urlopen(ep, timeout=8) as r:
                    return st, {"http": r.status}
            except urllib.error.HTTPError as e:
                # Any HTTP response proves the door is alive — 404/405
                # just means no GET route (POST doors like /lesson,
                # /publish). MDDB /v1 gets a real /stats check.
                if e.code in (404, 405) and ep.rstrip("/").endswith(
                        "/v1"):
                    try:
                        req = urllib.request.Request(
                            ep.rstrip("/") + "/stats", data=b"{}",
                            headers={"Content-Type":
                                     "application/json"})
                        with urllib.request.urlopen(
                                req, timeout=8) as r:
                            return st, {"http": r.status,
                                        "via": "stats"}
                    except Exception as e2:
                        return st, {"http": e.code,
                                    "note": f"GET {e.code}; stats: "
                                            f"{str(e2)[:80]}"}
                return st, {"http": e.code,
                            "note": "no GET route" if e.code in
                                    (404, 405) else ""}
            except Exception as e:
                return st, {"error": str(e)[:120]}

        api_stores = [s for s in stores
                      if s["status"] == "unprobed"
                      and s["kind"] in ("api", "db")]
        with ThreadPoolExecutor(max_workers=8) as ex:
            for st, res in ex.map(_http, api_stores):
                stats["api_probed"] += 1
                if res and "http" in res:
                    st["probe"] = f"http {res['http']}" + (
                        f" ({res['note']})" if res.get("note") else "")
                    if st["status"] == "unprobed":
                        st["status"] = "ok"
                elif res:
                    stats["api_failed"] += 1
                    st["probe"] = f"endpoint: {res['error']}"
                    if st["status"] == "unprobed":
                        st["status"] = "unreachable"
    # anything still unprobed has no applicable probe (external feeds,
    # endpoint-less api doors) — freshness is untracked by design.
    for st in stores:
        if st["status"] == "unprobed":
            st["status"] = "untracked"
            st["stale"] = None
            st["probe"] = st.get("probe") or \
                "no probe applicable (external feed / no endpoint)"
    return stats


# ---------------------------------------------------------------------
# build + output
# ---------------------------------------------------------------------

def build(args) -> dict:
    jobs_doc = load_jobs()
    jobs = jobs_doc["jobs"]
    now = dt.datetime.now()

    stores: list[dict] = []
    covered = set()

    for seed in STORE_SEEDS:
        kw = {k: v for k, v in seed.items()
              if k not in ("match", "stale_after_h")}
        st = store(**kw)
        st["schema_hint"] = seed.get("schema", "")
        st["owner_card"] = seed.get("owner")
        st["_stale_after_override"] = seed.get("stale_after_h")
        exec_hits, related = find_producer_jobs(
            seed.get("match"), jobs)
        ids, fast, cad, sched = cadence_from_jobs(exec_hits)
        rids = [str(j.get("id")) for j in related]
        st["update"] = {"jobs": ids, "related_jobs": rids,
                        "cadence": cad, "interval_hours": fast,
                        "schedules": sched}
        if not ids:
            st["update"]["note"] = (
                "no exec-matched producer — manual/continuous/"
                "event-driven; see related_jobs")
        stores.append(st)
        covered.add((st["host"], _norm_path(st["path"])))
        if st.get("endpoint"):
            covered.add(("endpoint",
                         _norm_endpoint(st["endpoint"])))

    declared = ingest_declared_catalog(DATA_CATALOG_YML, covered)
    declared_errors = [d for d in declared if "error" in d]
    stores += [d for d in declared if "error" not in d]
    for d in declared:
        if "error" not in d:
            covered.add((d["host"], _norm_path(d["path"])))
            if d.get("endpoint"):
                covered.add(("endpoint",
                             _norm_endpoint(d["endpoint"])))

    disc = discover_exec_paths(jobs, covered)
    stores += disc
    for d in disc:
        covered.add((d["host"], _norm_path(d["path"])))

    # MDDB stats for volume hints
    mddb_stats = {}
    if args.probe and args.mddb:
        for label, base in (("leader", MDDB_LEADER),
                            ("cms", MDDB_CMS)):
            try:
                req = urllib.request.Request(
                    f"{base}/stats", data=b"{}",
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    mddb_stats[label] = json.loads(r.read())
            except Exception as e:
                mddb_stats[label] = {"error": str(e)[:120]}

    def _col_docs(plane, name):
        for c in (mddb_stats.get(plane) or {}).get(
                "collections") or []:
            if c.get("name") == name:
                return c.get("documentCount")
        return None

    for st in stores:
        if st["id"] == "mddb-cms-plane" and \
                isinstance(mddb_stats.get("cms"), dict) and \
                "collections" in mddb_stats["cms"]:
            s = mddb_stats["cms"]
            st["volume"] = {
                "collections": len(s.get("collections") or []),
                "total_docs": sum(c.get("documentCount") or 0
                                  for c in s.get("collections") or [])}
        if st["id"] == "mddb-leader-plane" and \
                isinstance(mddb_stats.get("leader"), dict) and \
                "collections" in mddb_stats["leader"]:
            s = mddb_stats["leader"]
            st["volume"] = {
                "collections": len(s.get("collections") or []),
                "total_docs": sum(c.get("documentCount") or 0
                                  for c in s.get("collections") or [])}
        for sid, plane, coll in (
                ("mddb-chaba-lessons", "cms", "chaba-lessons"),
                ("mddb-ada-cms-pages", "cms", "ada-cms-pages"),
                ("mddb-job-runs", "cms", "job-runs")):
            if st["id"] == sid:
                n = _col_docs(plane, coll)
                if n is not None:
                    st["volume"] = {"docs": n}

    probe_stats = probe_all(stores, do_probe=args.probe,
                            do_api=args.probe_api)

    for st in stores:
        for k in ("_expect_stale", "_track", "_stale_after_override"):
            st.pop(k, None)

    by_kind, by_status = {}, {}
    for st in stores:
        by_kind[st["kind"]] = by_kind.get(st["kind"], 0) + 1
        by_status[st["status"]] = by_status.get(st["status"], 0) + 1

    stale_list = [s["id"] for s in stores if s.get("stale")]
    untracked = [s["id"] for s in stores
                 if s.get("stale") is None
                 and s["kind"] in ("file", "dir")
                 and s["status"] in ("ok", "untracked")]

    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "generated_by": "scripts/data-asset-catalog.py",
        "host": LOCAL_HOST,
        "card": "lab-data-asset-catalog",
        "guardrail": "generated index — no hand-maintained registry; "
                     "cadence derives live from ssot.jobs.yml exec/"
                     "cwd matches; declared assets merge from "
                     "ssot.data-catalog.yml; freshness contract owned "
                     "by ssot.search-indexes.yml + search-index-audit; "
                     "sensitivity classes carried from the declared "
                     "catalog — no secrets or values, paths+schemas "
                     "only",
        "sources": {
            "jobs_yml": str(JOBS_YML.relative_to(REPO)),
            "jobs_total": len(jobs),
            "data_catalog_yml":
                str(DATA_CATALOG_YML.relative_to(REPO)),
            "seeds": len(STORE_SEEDS),
            "declared_catalog_errors": declared_errors,
            "probe": probe_stats,
            "mddb": {k: ("ok" if isinstance(v, dict)
                         and "collections" in v
                         else (v or {}).get("error", "skipped"))
                     for k, v in mddb_stats.items()},
        },
        "summary": {
            "stores": len(stores),
            "by_kind": by_kind,
            "by_status": by_status,
            "stale": len(stale_list),
            "stale_ids": stale_list,
            "untracked_freshness": len(untracked),
        },
        "stores": stores,
    }


def query_view(cat: dict, args) -> dict:
    stores = cat.get("stores") or []
    if args.stale:
        stores = [s for s in stores if s.get("stale")]
    if args.host:
        h = args.host.replace("-", "_")
        stores = [s for s in stores
                  if s.get("host") in (h, args.host)]
    if args.kind:
        stores = [s for s in stores if s.get("kind") == args.kind]
    if args.status:
        stores = [s for s in stores
                  if s.get("status") == args.status]
    if args.source:
        stores = [s for s in stores
                  if s.get("source") == args.source]
    if args.query:
        q = args.query.lower()

        def hit(s):
            blob = " ".join(str(s.get(k) or "")
                            for k in ("id", "path", "endpoint",
                                      "schema_hint", "notes")).lower()
            blob += " " + " ".join(s.get("consumers") or []).lower()
            return q in blob
        stores = [s for s in stores if hit(s)]
    lim = args.limit or len(stores)
    return {"ok": True, "generated_at": cat.get("generated_at"),
            "summary": cat.get("summary"),
            "count": len(stores), "stores": stores[:lim]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(OUT_YML))
    ap.add_argument("--probe", dest="probe", action="store_true",
                    default=True)
    ap.add_argument("--no-probe", dest="probe", action="store_false")
    ap.add_argument("--probe-api", dest="probe_api",
                    action="store_true", default=True)
    ap.add_argument("--no-api", dest="probe_api",
                    action="store_false")
    ap.add_argument("--mddb", dest="mddb", action="store_true",
                    default=True)
    ap.add_argument("--no-mddb", dest="mddb", action="store_false")
    ap.add_argument("--stale", action="store_true",
                    help="only stores past expected cadence")
    ap.add_argument("--query", help="substring over id/path/schema/"
                    "consumers — 'where is X'")
    ap.add_argument("--host", help="filter host (jobs key or ssh name)")
    ap.add_argument("--kind", help="filter kind file|dir|api|db|feed")
    ap.add_argument("--status", help="filter status")
    ap.add_argument("--source", help="filter source "
                    "seed|declared-catalog|jobs-exec")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    cat = build(args)
    if (args.json or args.stale or args.query or args.host
            or args.kind or args.status or args.source):
        print(json.dumps(query_view(cat, args), ensure_ascii=False,
                         indent=2, default=str))
        return 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(cat, allow_unicode=True,
                                  sort_keys=False, width=110))
    s = cat["summary"]
    print(f"wrote {out}: {s['stores']} stores "
          f"(stale={s['stale']} untracked={s['untracked_freshness']})")
    for sid in s["stale_ids"][:10]:
        print(f"  stale: {sid}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
