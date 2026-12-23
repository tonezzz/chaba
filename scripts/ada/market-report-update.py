#!/usr/bin/env python3
"""market-report-update.py — daily market snapshot -> CMS `market-report`.

Fetches FX / DXY / commodities from Yahoo chart API (same source as the
SET watchlist — the trade-api leg was retired with OPS-2197 and the
trade DB feeds went stale) plus the Thai gold-bar fixing from
api.chnwt.dev, renders the managed <!-- market:auto --> block, publishes
en+th pages to ada-cms-pages, updates the ada-cms-automation registry
doc, and writes reports/market-summary.json for report-daily-brief.py
(morning edition picks up the one-liner).

Stdlib only — same contract as flood-news-update.py.

Env:
    MDDB_BASE_URL   default http://100.102.134.91:11027/v1
    YAHOO_RANGE     default 2mo (lookback for stock deltas)
    THAI_GOLD_API   default https://api.chnwt.dev/thai-gold-api/latest
    GOLD_HISTORY    default <repo>/reports/market-thai-gold.jsonl

Usage:
    market-report-update.py            # gated by registry interval
    market-report-update.py --force    # run regardless
    market-report-update.py --dry-run  # render + print, write nothing
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

MDDB = os.environ.get("MDDB_BASE_URL", "http://100.102.134.91:11027/v1").rstrip("/")
YAHOO_RANGE = os.environ.get("YAHOO_RANGE", "2mo")
THAI_GOLD_API = os.environ.get(
    "THAI_GOLD_API", "https://api.chnwt.dev/thai-gold-api/latest")
GOLD_HISTORY = os.environ.get("GOLD_HISTORY", os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "reports", "market-thai-gold.jsonl"))
COLLECTION = "ada-cms-pages"
REGISTRY = "ada-cms-automation"
PAGE = "market-report"
BLOCK_BEGIN = "<!-- market:auto -->"
BLOCK_END = "<!-- /market:auto -->"
ICT = timezone(timedelta(hours=7))
STALE_DAYS = 3
SUMMARY_JSON = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "reports", "market-summary.json")

FX_MAJORS = ["THB", "EUR", "JPY", "CNY", "GBP"]
WATCHLIST = [("^SET.BK", "SET"), ("PTT.BK", "PTT"), ("AOT.BK", "AOT"),
             ("KBANK.BK", "KBANK"), ("DELTA.BK", "DELTA")]
SOURCES = ["yahoo-finance chart api", "api.chnwt.dev thai-gold-api"]
SUMMARY = ("Daily market snapshot — USD/THB, gold, DXY, SET watchlist "
           "(^SET, PTT, AOT, KBANK, DELTA). Morning briefing reads the "
           "one-liner from here.")


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "chaba-market-report/1.0"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def _post(path, payload, timeout=60):
    req = urllib.request.Request(
        f"{MDDB}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


# ---------- series ----------

def _delta(series, days):
    """series: [(date_str, value)] oldest->newest. Nearest point >= days back."""
    if len(series) < 2:
        return None
    latest_d, latest_v = series[-1]
    cutoff = datetime.fromisoformat(latest_d) - timedelta(days=days)
    for d, v in reversed(series[:-1]):
        if datetime.fromisoformat(d) <= cutoff:
            return (latest_v - v) / v * 100
    return None


def _stale(date_str, now):
    return (now.date() - datetime.fromisoformat(date_str).date()).days > STALE_DAYS


# FX (per USD) — Yahoo ticker + whether to invert. Report convention is
# units of quote currency per 1 USD (matches the old exchange_rates
# table): THB=X/JPY=X/CNY=X are already per-USD; EURUSD=X/GBPUSD=X are
# USD-per-unit so they get inverted.
FX_TICKERS = {
    "THB": ("THB=X", False),
    "EUR": ("EURUSD=X", True),
    "JPY": ("JPY=X", False),
    "CNY": ("CNY=X", False),
    "GBP": ("GBPUSD=X", True),
}

# commodity_prices replacements — (commodity, symbol) -> Yahoo ticker.
YAHOO_SERIES = {
    ("GOLD", "GOLD"): "GC=F",        # COMEX gold front-month ≈ spot XAU/USD
    ("OIL", "USOIL"): "CL=F",       # WTI crude futures
    ("OIL", "WTI"): "CL=F",
    ("OIL", "OIL"): "CL=F",
}


def _yahoo_series(ticker):
    """-> [(date, close)] via Yahoo chart API, or None."""
    try:
        time.sleep(0.4)  # pace calls — Yahoo 429s on bursts
        d = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
                 f"?interval=1d&range={YAHOO_RANGE}", timeout=15)
        res = (d.get("chart") or {}).get("result") or []
        if not res:
            return None
        ts = res[0].get("timestamp") or []
        closes = (res[0].get("indicators", {}).get("quote") or [{}])[0].get("close") or []
        out = [(datetime.fromtimestamp(t, ICT).date().isoformat(), c)
               for t, c in zip(ts, closes) if c is not None]
        return out or None
    except Exception as e:
        print(f"warn: yahoo {ticker}: {e}", file=sys.stderr)
        return None


def fetch_fx(ccy):
    """-> [(date, rate)] units of ccy per 1 USD, or None."""
    tick = FX_TICKERS.get(ccy)
    if not tick:
        return None
    series = _yahoo_series(tick[0])
    if series and tick[1]:
        series = [(d, round(1 / v, 6)) for d, v in series if v]
    return series or None


def fetch_dxy():
    return _yahoo_series("DX-Y.NYB")


def _gold_history_load():
    rows = []
    try:
        with open(GOLD_HISTORY) as f:
            for line in f:
                line = line.strip()
                if line:
                    r = json.loads(line)
                    rows.append((r["date"], float(r["price"])))
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"warn: gold history read: {e}", file=sys.stderr)
    return rows


def _gold_history_save(rows):
    try:
        os.makedirs(os.path.dirname(GOLD_HISTORY), exist_ok=True)
        with open(GOLD_HISTORY, "w") as f:
            for d, v in rows:
                f.write(json.dumps({"date": d, "price": v}) + "\n")
    except Exception as e:
        print(f"warn: gold history write: {e}", file=sys.stderr)


def fetch_thai_gold_bar():
    """-> [(date, price)] Thai gold-bar fixing (฿/baht-weight).

    api.chnwt.dev exposes only /latest (GTA fixing ~09:00 ICT); history
    accumulates in GOLD_HISTORY so w/w and m/m deltas resolve over time.
    """
    try:
        d = _get(THAI_GOLD_API, timeout=15)
        price = float(str(d["response"]["price"]["gold_bar"]["sell"]
                           ).replace(",", ""))
        today = datetime.now(ICT).date().isoformat()
        rows = _gold_history_load()
        if rows and rows[-1][0] == today:
            rows[-1] = (today, price)
        else:
            rows.append((today, price))
        _gold_history_save(rows)
        return rows
    except Exception as e:
        print(f"warn: thai gold bar: {e}", file=sys.stderr)
        return _gold_history_load() or None


def fetch_commodity(commodity, symbol):
    """-> [(date, price)] for the mapped Yahoo series, or None."""
    if (commodity.upper(), symbol.upper()) == ("GOLD", "XAU-THB"):
        return fetch_thai_gold_bar()
    ticker = YAHOO_SERIES.get((commodity.upper(), symbol.upper()))
    if not ticker:
        return None
    return _yahoo_series(ticker)


def fetch_stock(ticker):
    """-> [(date, close)] for a SET/stock ticker via Yahoo."""
    return _yahoo_series(ticker)


# ---------- render ----------

def _fmt(v, dec=2):
    return f"{v:,.{dec}f}"


def _pct(d):
    return "—" if d is None else f"{d:+.2f}%"


def _sane(d, bound):
    """None/None-safe delta sanity: abs(delta) > bound% is a data bug
    (e.g. an inverted-pair import) — surface it, don't print the lie."""
    return d is not None and abs(d) > bound


def _line(name, series, unit, dec, stale, now, suspect_bound=None):
    """'USD/THB 33.60 (+0.1% w/w)' or stale/unavailable marker."""
    if not series:
        return f"{name} — unavailable"
    d, v = series[-1]
    w, m = _delta(series, 7), _delta(series, 30)
    s = f"{name} {_fmt(v, dec)}{unit} ({_pct(w)} w/w, {_pct(m)} m/m)"
    if suspect_bound and (_sane(w, suspect_bound) or _sane(m, suspect_bound)):
        s += "  ⚠ suspect delta — data bug (e.g. inverted pair)"
    if _stale(d, now):
        s += f"  ⚠ data as of {d}"
    return s


def render_block(now, en=True):
    """Returns (block_md, summary_dict). en=False -> Thai labels."""
    fx = {c: fetch_fx(c) for c in FX_MAJORS}
    thb = fx["THB"]
    rows_fx = [_line(f"USD/{c}", s, "", 2, True, now, suspect_bound=15)
               for c, s in fx.items()]
    dxy = fetch_dxy()
    gold_spot = fetch_commodity("GOLD", "GOLD")
    gold_thb = fetch_commodity("GOLD", "XAU-THB")
    oil = fetch_commodity("OIL", "USOIL") or fetch_commodity("OIL", "WTI") \
        or fetch_commodity("OIL", "OIL")
    stocks = {label: fetch_stock(t) for t, label in WATCHLIST}

    stamp = now.strftime("%Y-%m-%d %H:%M")
    L = []
    if en:
        L += [BLOCK_BEGIN,
              f"## Market snapshot — {stamp} ICT", ""]
        L += ["### FX (per USD)"] + [f"- {r}" for r in rows_fx]
        L += ["", "### Dollar index",
              f"- {_line('DXY', dxy, '', 2, True, now)}"]
        L += ["", "### Gold",
              f"- {_line('Thai gold bar (฿/baht-weight)', gold_thb, ' ฿', 0, True, now)}",
              f"- {_line('Gold XAU/USD (GC=F)', gold_spot, ' $', 2, True, now)}"]
        L += ["", "### Energy",
              f"- {_line('WTI crude', oil, ' $', 2, True, now)}"]
        L += ["", "### SET watchlist"]
    else:
        L += [BLOCK_BEGIN,
              f"## ภาพรวมตลาด — {stamp} น.", ""]
        L += ["### อัตราแลกเปลี่ยน (ต่อ 1 USD)"] + [f"- {r}" for r in rows_fx]
        L += ["", "### ดัชนีดอลลาร์",
              f"- {_line('DXY', dxy, '', 2, True, now)}"]
        L += ["", "### ทองคำ",
              f"- {_line('ทองแท่ง (บาท/บาททองคำ)', gold_thb, ' ฿', 0, True, now)}",
              f"- {_line('ทองคำโลก XAU/USD (GC=F)', gold_spot, ' $', 2, True, now)}"]
        L += ["", "### พลังงาน",
              f"- {_line('น้ำมัน WTI', oil, ' $', 2, True, now)}"]
        L += ["", "### หุ้น SET เฝ้าดู"]

    missing_stocks = []
    for label, series in stocks.items():
        if series:
            # ^SET.BK serves spot only on Yahoo — single-point history.
            if len(series) < 2:
                L.append(f"- {label} {_fmt(series[-1][1])} THB (spot only)")
                continue
            w, m = _delta(series, 7), _delta(series, 30)
            extra = ""
            if _stale(series[-1][0], now):
                extra = f"  ⚠ data as of {series[-1][0]}"
            L.append(f"- {label} {_fmt(series[-1][1])} THB "
                     f"({_pct(w)} w/w, {_pct(m)} m/m){extra}")
        else:
            missing_stocks.append(label)
    if missing_stocks:
        L.append("- " + ("unavailable: " if en else "ไม่พร้อมใช้: ")
                 + ", ".join(missing_stocks))

    footer = (f"Generated by scripts/ada/market-report-update.py · "
              f"sources: yahoo-finance, thai-gold-api")
    L += ["", f"*{footer}*", BLOCK_END]

    # Compact one-liner for daily-brief consumption.
    summary = {
        "generated": now.isoformat(timespec="seconds"),
        "usd_thb": round(thb[-1][1], 2) if thb else None,
        "usd_thb_d": _pct(_delta(thb, 7)) if thb else None,
        "gold_bar_thb": round(gold_thb[-1][1]) if gold_thb else None,
        "gold_bar_d": _pct(_delta(gold_thb, 7)) if gold_thb else None,
        "xauusd": round(gold_spot[-1][1], 2) if gold_spot else None,
        "dxy": round(dxy[-1][1], 2) if dxy else None,
        "wti": round(oil[-1][1], 2) if oil else None,
        "set": round(stocks["SET"][-1][1], 2) if stocks.get("SET") else None,
        "stale": any(_stale(s[-1][0], now) for s in
                     [thb, gold_thb, gold_spot, dxy, oil] if s),
    }
    return "\n".join(L), summary


# ---------- MDDB ----------

def _search_all(collection, page_size=500):
    docs, offset = [], 0
    while True:
        page = _post("search", {"collection": collection, "query": "",
                                "limit": page_size, "offset": offset})
        docs += page
        if len(page) < page_size:
            return docs
        offset += page_size


def get_page(lang):
    docs = _search_all(COLLECTION)
    return next((d for d in docs
                 if d.get("key") == PAGE and d.get("lang") == lang), None)


BLOCK_RE = re.compile(
    re.escape(BLOCK_BEGIN) + r".*?" + re.escape(BLOCK_END), re.S)

# Any <!-- name:sub --> ... <!-- /name:sub --> managed block on the page
# (market:auto, market:research, market:news, ...). Insertion must never
# land inside one — a naive "first ## heading" search hits the heading
# rendered INSIDE a sibling block and corrupts it (card
# market-news-feeds-collect).
MANAGED_RE = re.compile(
    r"<!--\s*([\w-]+:[\w-]+)\s*-->(.*?)<!--\s*/\1\s*-->", re.S)


def first_heading_pos(body):
    """Offset of the first '## ' heading outside every managed block,
    or -1 when there is none."""
    spans = [m.span() for m in MANAGED_RE.finditer(body or "")]
    for m in re.finditer(r"^## ", body or "", re.M):
        if not any(s <= m.start() < e for s, e in spans):
            return m.start()
    return -1


def apply_block(body, block):
    if BLOCK_RE.search(body or ""):
        return BLOCK_RE.sub(lambda m: block, body, count=1)
    pos = first_heading_pos(body or "")
    if pos >= 0:
        return body[:pos] + block + "\n\n" + body[pos:]
    return (body or "").rstrip() + "\n\n" + block + "\n"


def publish(lang, body, now):
    doc = get_page(lang) or {}
    meta = {k: (v if isinstance(v, list) else [str(v)])
            for k, v in (doc.get("meta") or {}).items()}
    meta.update({
        "updated": [now.isoformat(timespec="seconds")],
        "last_verified": [now.date().isoformat()],
        "lang": [lang],
        "kind": ["report"],
        "attribute": ["report"],
        "report_role": ["rollup"],
        "generated_by": ["market-report-update.py"],
        "summary": [SUMMARY],
        "domain": ["finance"],
        "fresh_for": ["1d"],
        "sources": SOURCES,
        "title": ["Market Report" if lang == "en" else "รายงานตลาด"],
        "written_by": ["market-report-update"],
    })
    _post("add", {"collection": COLLECTION, "key": PAGE, "lang": lang,
                  "contentMd": body, "meta": meta}, timeout=120)


def save_registry(cfg, now):
    meta = {"kind": ["automation-config"], "bank": ["cms"], "scope": ["tony"],
            "status": ["active"], "source": ["api"],
            "written_by": ["market-report-update"], "subject": [PAGE],
            "attribute": ["automation"], "slug": [PAGE],
            "title": [f"CMS automation: {PAGE}"], "format": ["json"],
            "lang": ["en"], "updated": [now.isoformat(timespec="seconds")],
            "last_verified": [now.date().isoformat()]}
    _post("add", {"collection": REGISTRY, "key": PAGE, "lang": "en",
                  "contentMd": json.dumps(cfg, ensure_ascii=False, indent=2),
                  "meta": meta}, timeout=120)


def load_registry():
    try:
        docs = _search_all(REGISTRY)
    except Exception as e:
        print(f"warn: registry unreachable ({e}) — running anyway",
              file=sys.stderr)
        return {}, False
    for d in docs:
        if d.get("key") == PAGE:
            try:
                return json.loads(d.get("contentMd") or "{}"), True
            except json.JSONDecodeError:
                return {}, True
    return {}, True


def gated(cfg, now, force):
    if not cfg.get("enabled", True):
        return "disabled"
    if force or cfg.get("run_now"):
        return None
    interval = int(cfg.get("interval_min") or 0)
    last = cfg.get("last_run")
    if interval and last:
        try:
            last_dt = datetime.fromisoformat(last)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            if now < last_dt + timedelta(minutes=interval, seconds=-30):
                return f"interval (last run {last})"
        except ValueError:
            pass
    return None


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    now_utc = datetime.now(timezone.utc)
    now = now_utc.astimezone(ICT)
    cfg, reg_up = load_registry()
    why = gated(cfg, now_utc, args.force)
    if why:
        print(f"market-report: skipped ({why})")
        return 0

    status, error = "ok", None
    try:
        en_block, summary = render_block(now, en=True)
        th_block, _ = render_block(now, en=False)

        en_body = apply_block((get_page("en") or {}).get("contentMd") or
                              "# Market Report\n", en_block)
        th_body = apply_block((get_page("th") or {}).get("contentMd") or
                              "# รายงานตลาด\n", th_block)

        if args.dry_run:
            print(en_block)
            print("---")
            print(th_block)
            print(json.dumps(summary, ensure_ascii=False))
            return 0

        publish("en", en_body, now_utc)
        publish("th", th_body, now_utc)
        print(f"published {PAGE} en+th — "
              f"USD/THB {summary['usd_thb']} · gold ฿{summary['gold_bar_thb']}")

        os.makedirs(os.path.dirname(SUMMARY_JSON), exist_ok=True)
        with open(SUMMARY_JSON, "w") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        if reg_up:
            st = dict(cfg)
            st.update({"run_now": False,
                       "last_run": now_utc.isoformat(timespec="seconds"),
                       "last_status": status,
                       "generated_by": "market-report-update.py",
                       "pages": [PAGE], "owner": "market-report-update.py",
                       "schedule": "daily ~06:45 ICT (before daily-brief 07:05)"})
            save_registry(st, now_utc)
    except Exception as e:
        status, error = "error", str(e)
        print(f"error: {e}", file=sys.stderr)
        if reg_up and not args.dry_run:
            try:
                st = dict(cfg)
                st.update({"run_now": False,
                           "last_run": now_utc.isoformat(timespec="seconds"),
                           "last_status": "error",
                           "last_error": str(e)[:500]})
                save_registry(st, now_utc)
            except Exception:
                pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
