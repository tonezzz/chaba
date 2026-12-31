#!/usr/bin/env python3
"""portfolio_pulse.py — unified portfolio + signal pulse (OPS-2547).

One daily report answering "what do I hold everywhere, and what are
the signals saying" — the aggregation layer over surfaces that already
exist separately:

  REAL MONEY (THB view)
    * gold BG lots + audited cost basis + spot marks + bias/hazard state
      (~/gold-eval/{gold_position,watch_state,gold_tg_report_state}.json
      + latest jump_hazard_{,thb_}abs2.csv rows)
    * usd_lots sell-proceeds tracker (21d convert deadline logic mirror)
    * KAsset fund units x NAV (~/bank-harvest/kasset_summary.json era_b)
    * cash accounts (~/bank-harvest/cash_summary.json — staleness flagged)
    * SET equity book reconstructed from TNS settlement alerts
      (~/gold-eval/imports/settrade-email/trades.jsonl) — PARTIAL:
      alerts cover 2011->2025-10 only; pre-2011 opening lots missing,
      so shorts/delisted names are filtered and the section is labeled
      approximate until the e-statement holdings parser lands.

  PAPER BOOKS (consume, never rebuild)
    * docs/reports/vi-scoreboard-<latest>.json — all forward tracks
      fwd-vs-bench (vi-th, vi-us, set-eval, gold-eval)
    * docs/reports/vi-paper-ledger.json — VI-TH book positions/cash/NAV
    * docs/reports/vi-us-paper-ledger.json — VI-US names + latest picks

  SIGNALS
    * gold: bias + sell_window/zone/floor + hazard score table
    * SET: set50_stock_screen.json buy-zone list + index regime flag

Honesty rules: every section degrades to "no data" rather than killing
the report; approximate/partial coverage is labeled inline; nothing
here mutates a ledger, fetches network data, or writes outside --out-dir.

Usage:
    portfolio_pulse.py                 # write dated .md + .json into docs/reports/
    portfolio_pulse.py --out-dir /tmp  # test redirect
    portfolio_pulse.py --date 2026-12-15
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ICT = timezone(timedelta(hours=7))
ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "docs" / "reports"
LAB_DATA = (ROOT / "experiments" / "gold-thb-usd-causality" / "data")
GOLD_EVAL = Path(os.environ.get("GOLD_EVAL_DIR", Path.home() / "gold-eval"))
SET_EVAL = Path(os.environ.get("SET_EVAL_DIR", Path.home() / "set-eval"))
BANK = Path(os.environ.get("BANK_HARVEST_DIR", Path.home() / "bank-harvest"))

FLOOR_THB_BG = 60750.0
USD_LOTS_DEADLINE_D = 21
# hazard columns surfaced in the signal table (label, csv, cols)
HAZARD_SERIES = [
    ("USD abs2", "jump_hazard_abs2.csv"),
    ("THB abs2", "jump_hazard_thb_abs2.csv"),
]
HAZARD_COLS = ["score_h5", "score_emp_h5", "score_ens3_h5",
               "score_emp_t015_h5", "streak_ens3_h5"]
GOLDTRADERS_URL = "https://goldtraders.or.th/dailyprices"


def fetch_thai_gold() -> dict | None:
    """สมาคมค้าทองคำ latest fix — ทองคำแท่ง/รูปพรรณ 96.5% per บาท.
    The site appends ~12 fixes/day; last embedded row wins. Returns
    None on any failure (pulse must never break on this feed)."""
    try:
        req = urllib.request.Request(
            GOLDTRADERS_URL, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=12).read().decode(
            "utf-8", "replace")
    except Exception:
        return None
    h = html.replace('\\"', '"')
    rows = re.findall(
        r'"asTime":"([^"]+)"[^{}]*?"bL_BuyPrice":(\d+),'
        r'"bL_SellPrice":(\d+)[^{}]*?"oM965_BuyPrice":([\d.]+),'
        r'"oM965_SellPrice":(\d+)', h)
    if not rows:
        return None
    t, bb, bs, ob, os_ = rows[-1]
    return {"as_time": t, "bar_buy": int(bb), "bar_sell": int(bs),
            "orn_buy": float(ob), "orn_sell": int(os_)}


def _jload(path: Path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def _num(v, nd=0):
    try:
        f = float(v)
        return f"{f:,.{nd}f}" if f == f else "n/a"
    except (TypeError, ValueError):
        return "n/a"


def _pct(v, nd=1):
    try:
        f = float(v)
        return f"{f*100:+.{nd}f}%" if f == f else "n/a"
    except (TypeError, ValueError):
        return "n/a"


def latest_scoreboard() -> dict | None:
    cands = sorted(REPORTS.glob("vi-scoreboard-*.json"))
    return _jload(cands[-1]) if cands else None


def advisors_section() -> dict:
    """BEN-2588 advisor benchmark — per-theory open/resolved counts +
    hit rates from ~/gold-eval/forecast/report.json (written 08:10 by
    gold-forecast-eval, may lag a day). Missing file -> empty section,
    never kills the pulse."""
    rep = _jload(GOLD_EVAL / "forecast" / "report.json") or {}
    theories = {}
    for key, c in (rep.get("cells") or {}).items():
        tid, _, h = key.partition("|")
        t = theories.setdefault(tid, {"cells": {}})
        n = c.get("n") or 0
        hits = c.get("hits") or 0
        t["cells"][h] = {"n": n,
                         "hit_pct": round(100 * hits / n) if n else None}
    open_by = {}
    for p in rep.get("open") or []:
        tid = p.get("theory_id") or "?"
        open_by[tid] = open_by.get(tid, 0) + 1
    # theories with open predictions but zero resolved cells yet
    # (e.g. set-buy-zone-ladder before its first 5d resolution lands)
    # still belong in the section — otherwise live advisors are
    # invisible until they score.
    for tid in open_by:
        if tid != "?":
            theories.setdefault(tid, {"cells": {}})
    trail = _jload(GOLD_EVAL / "forecast" / "trail_state.json") or {}
    set_trail = _jload(GOLD_EVAL / "forecast"
                       / "set_trail_state.json") or {}
    return {"generated": rep.get("generated"),
            "n_predictions": rep.get("n_predictions"),
            "n_resolutions": rep.get("n_resolutions"),
            "theories": theories, "open": open_by,
            "trail": trail, "set_trail": set_trail}


def hazard_tail(fname: str) -> dict | None:
    p = LAB_DATA / fname
    if not p.exists():
        return None
    try:
        with p.open() as f:
            rows = list(csv.DictReader(f))
        if not rows:
            return None
        r = rows[-1]
        return {"date": r.get("date", "?"),
                **{c: (float(r[c]) if r.get(c) not in (None, "", "nan")
                       else None) for c in HAZARD_COLS if c in r}}
    except Exception:
        return None


def gold_section() -> dict:
    pos = _jload(GOLD_EVAL / "gold_position.json") or {}
    watch = _jload(GOLD_EVAL / "watch_state.json") or {}
    tg = _jload(GOLD_EVAL / "gold_tg_report_state.json") or {}
    snap = (watch.get("snap") or "")
    st = watch.get("state") or {}

    bg = float(pos.get("position_bg") or 0)
    lots = pos.get("buy_lots") or []
    held = [l for l in lots if l.get("status", "held") == "held"]
    qty = sum(float(l.get("bg") or 0) for l in held)
    usd_cost = sum(float(l.get("usd_total") or 0) for l in held)
    avg_usd = usd_cost / qty if qty else None

    # spot marks parsed from watch snap: "XAU-THB ฿59,713/BG | USD/BG $1,759"
    thb_bg = usd_bg = None
    m = re.search(r"XAU-THB\s*฿([\d,]+)/BG", snap)
    if m:
        thb_bg = float(m.group(1).replace(",", ""))
    m = re.search(r"USD/BG\s*\$([\d,]+)", snap)
    if m:
        usd_bg = float(m.group(1).replace(",", ""))

    usd_lots = pos.get("usd_lots") or []
    oldest = min((l.get("at") for l in usd_lots), default=None)
    days_left = None
    if oldest:
        try:
            days_left = (datetime.strptime(oldest, "%Y-%m-%d").date()
                         + timedelta(days=USD_LOTS_DEADLINE_D)
                         - date.today()).days
        except Exception:
            pass

    return {
        "position_bg": bg, "held_lots": len(held), "held_bg": qty,
        "avg_cost_usd_bg": avg_usd,
        "thb_bg": thb_bg, "usd_bg": usd_bg,
        "value_thb": qty * thb_bg if thb_bg else None,
        "usd_lots": [{"usd": l.get("usd"), "at": l.get("at")}
                     for l in usd_lots],
        "usd_lots_total": sum(float(l.get("usd") or 0) for l in usd_lots),
        "usd_lots_oldest": oldest, "usd_lots_days_left": days_left,
        "bias": tg.get("bias"),
        "sell_window": st.get("sell_window"), "zone": st.get("zone"),
        "floor": st.get("floor"), "regime": st.get("regime"),
        "snap": snap,
    }


def funds_section() -> dict:
    ks = _jload(BANK / "kasset_summary.json") or {}
    latest = ((ks.get("era_b") or {}).get("latest")) or {}
    funds = {}
    total_val = total_unreal = 0.0
    for name, d in latest.items():
        if not isinstance(d, dict) or "units" not in d:
            continue
        val = float(d.get("value") or 0)
        unr = float(d.get("unrealized") or 0)
        funds[name] = {"units": d.get("units"), "nav": d.get("nav"),
                       "value_thb": val, "unrealized_thb": unr,
                       "month": d.get("month")}
        total_val += val
        total_unreal += unr
    return {"funds": funds, "total_value_thb": total_val,
            "total_unrealized_thb": total_unreal,
            "as_of": (ks.get("era_b") or {}).get("as_of")}


def cash_section() -> dict:
    cs = _jload(BANK / "cash_summary.json") or {}
    accts = cs.get("accounts") or []
    today = date.today()
    rows = []
    total = 0.0
    for a in accts:
        bal = float(a.get("balance_thb") or 0)
        total += bal
        asof = a.get("as_of") or ""
        stale = False
        try:
            y, m, dd = (int(x) for x in asof.split("-"))
            stale = (today - date(y, m, dd)).days > 120
        except Exception:
            stale = True
        rows.append({"bank": a.get("bank"), "label": a.get("label"),
                     "balance_thb": bal, "as_of": asof, "stale": stale})
    return {"accounts": rows, "total_thb": total,
            "generated": cs.get("generated")}


def _live_doc_age_days(doc: dict):
    try:
        gen = datetime.fromisoformat(str(doc.get("generated_at", ""))).date()
        return (date.today() - gen).days
    except Exception:
        return None


def set_equity_section() -> dict:
    """SET equity book — broker feed first, then sync, statement, alerts.

    Primary: ~/set-eval/set_positions_aihub.json written by
    scripts/trading/set/settrade_aihub_portfolio.py — the broker's actual book pulled
    from the SETtrade WMA streaming page via AI Hub (corporate actions
    already reflected, streamed marks). Preferred while <7d old.

    Fallback 1: ~/set-eval/set_positions_live.json written by
    scripts/trading/set/settrade_email_sync.py — tns_positions.json baseline plus
    settlement-alert fills after the statement period, marked with
    set50-screen EOD prices where covered (statement marks are months
    stale; live px caught BANPU -14.5% on day one).

    Fallback 1: ~/bank-harvest/tns_positions.json — TTB Wealth monthly
    e-statement Securities Statement table (~monthly cadence).

    Fallback 2: trades.jsonl settlement alerts — PARTIAL (2011->2025-10
    only, pre-2011 opening lots missing -> phantom shorts).
    """
    live = _jload(SET_EVAL / "set_positions_aihub.json")
    if live and live.get("ok") and live.get("accounts"):
        age = _live_doc_age_days(live)
        if age is not None and age <= 7:
            pass  # fresh broker feed — use it
        else:
            live = None
    if not live:
        live = _jload(SET_EVAL / "set_positions_live.json")
    if live and live.get("ok") and live.get("accounts"):
        sync = live.get("sync") or {}
        accounts = []
        total_mv = 0.0
        for a in live["accounts"]:
            poss = a.get("positions") or []
            mv = sum(float(p.get("mkt_value") or 0) for p in poss)
            total_mv += mv
            accounts.append({
                "account": a.get("account"),
                "account_type": a.get("account_type"),
                "n_positions": len(poss),
                "mkt_value_thb": mv,
                "positions": [{
                    "ticker": p.get("ticker"),
                    "qty": p.get("qty", p.get("qty_cf")),
                    "avg_cost": p.get("avg_cost"),
                    "mkt_price": p.get("mkt_price"),
                    "mkt_value": p.get("mkt_value"),
                    "status": p.get("status"),
                    "px_src": p.get("px_src")}
                    for p in poss]})
        age_d = _live_doc_age_days(live)
        return {"source": live.get("source") or
                        "tns-statement+settlement-sync",
                "as_of_month": live.get("as_of_month"),
                "generated_at": live.get("generated_at"),
                "sync_age_days": age_d,
                "accounts": accounts,
                "total_mkt_value_thb": total_mv,
                "coverage": (sync.get("coverage") or
                             "statement + settlement sync") +
                            (f" — sync {age_d}d old" if age_d else "")}

    tns = _jload(BANK / "tns_positions.json")
    if tns and tns.get("accounts"):
        accounts = []
        total_mv = 0.0
        for a in tns["accounts"]:
            poss = a.get("positions") or []
            mv = sum(float(p.get("mkt_value") or 0) for p in poss)
            total_mv += mv
            accounts.append({
                "account": a.get("account"),
                "account_type": a.get("account_type"),
                "n_positions": len(poss),
                "mkt_value_thb": mv,
                "positions": [{
                    "ticker": p.get("ticker"), "qty": p.get("qty_cf"),
                    "avg_cost": p.get("avg_cost"),
                    "mkt_price": p.get("mkt_price"),
                    "mkt_value": p.get("mkt_value"),
                    "status": p.get("status")}
                    for p in poss]})
        return {"source": "tns-estatement",
                "as_of_month": tns.get("as_of_month"),
                "statement_file": tns.get("statement_file"),
                "generated_at": tns.get("generated_at"),
                "accounts": accounts,
                "total_mkt_value_thb": total_mv,
                "coverage": f"TTB Wealth monthly statement "
                            f"{tns.get('as_of_month')} — positions as-of "
                            f"statement month; refreshes ~monthly"}

    trades_path = GOLD_EVAL / "imports" / "settrade-email" / "trades.jsonl"
    qty = defaultdict(float)
    cost = defaultdict(float)
    last_trade = {}
    if trades_path.exists():
        for line in trades_path.read_text().splitlines():
            try:
                t = json.loads(line)
            except Exception:
                continue
            sec = t.get("security")
            q = float(t.get("quantity") or 0)
            px = float(t.get("unit_price") or 0)
            if not sec or not q:
                continue
            sign = 1.0 if t.get("direction") == "buy" else -1.0
            qty[sec] += sign * q
            cost[sec] += sign * q * px
            d = t.get("trade_date") or ""
            if d > last_trade.get(sec, ""):
                last_trade[sec] = d
    held = []
    for sec, q in sorted(qty.items()):
        if q <= 0.5 or "-W" in sec:
            continue
        held.append({"ticker": sec, "qty": q,
                     "avg_cost_thb": cost[sec] / q if q else None,
                     "cost_thb": cost[sec],
                     "last_trade": last_trade.get(sec)})
    return {"source": "trades-alerts-partial", "partial": True,
            "coverage": "TNS settlement alerts 2011-05 -> 2025-10; "
                        "pre-2011 opening lots missing — treat as "
                        "approximate until e-statement holdings parse",
            "n_held": len(held), "held": held[:15],
            "n_truncated": max(0, len(held) - 15)}


# mechanical ladder rungs (fractions of screen EOD px) — disclosed
# approximation, not a model output
LADDER_BIDS = (0.97, 0.94, 0.91)
LADDER_OFFERS = (1.03, 1.06, 1.09)


def set_suggestions_section() -> dict:
    """SET ladder suggestions — OPS-2547 decision: universe = BOTH the
    daily screen buy-zone list AND VI-TH book holdings.

    px/zone/sma come from set50_stock_screen.json (siamchart EOD,
    SET50+EXTRA universe). Names outside that universe are listed with
    px=None — no ladder until a price feed covers them."""
    scr = _jload(LAB_DATA / "set50_stock_screen.json") or {}
    stocks = {s.get("t"): s for s in scr.get("stocks") or []}
    scr_date = scr.get("date")

    # screen_state.json retired (tg-market-brief-consolidation): the
    # buy-zone signature now derives from SCREEN_JSON itself — same
    # run, same fields (zone per stock + index.above).
    buy_zone = sorted(s["t"] for s in scr.get("stocks") or []
                      if s.get("zone") == "BUY_ZONE" and s.get("t"))

    led = _jload(REPORTS / "vi-paper-ledger.json") or {}
    vi_names = sorted({(sym.split(".")[0])
                       for sym in (led.get("positions") or {})})

    def row(ticker, universe):
        s = stocks.get(ticker)
        r = {"ticker": ticker, "universe": universe,
             "screen_px": s.get("px") if s else None,
             "zone": s.get("zone") if s else None,
             "dist_sma": s.get("dist_sma") if s else None,
             "screen_date": scr_date if s else None}
        if s and s.get("px"):
            px = float(s["px"])
            r["bids"] = [round(px * f, 2) for f in LADDER_BIDS]
            r["offers"] = [round(px * f, 2) for f in LADDER_OFFERS]
        return r

    picks = [row(t, "screen-buy-zone") for t in buy_zone]
    held = [row(t, "vi-th-holding") for t in vi_names]
    return {"screen_date": scr_date,
            "n_buy_zone": len(buy_zone),
            "idx_above": (scr.get("index") or {}).get("above"),
            "picks": picks, "vi_holdings": held,
            "note": "bids -3/-6/-9%, offers +3/+6/+9% off screen EOD px "
                    "(mechanical); px=None -> outside screen universe"}


def vi_th_section() -> dict:
    led = _jload(REPORTS / "vi-paper-ledger.json") or {}
    pos = led.get("positions") or {}
    holdings = []
    for sym, d in pos.items():
        lots = d.get("lots") or []
        thb = sum(float(l.get("thb") or 0) for l in lots)
        holdings.append({"symbol": sym, "value_thb": thb,
                         "n_lots": len(lots)})
    return {"nav_thb": led.get("nav_post"), "nav_date": led.get("nav_date"),
            "nav0": led.get("nav0"), "cash_thb": led.get("cash"),
            "kill": led.get("kill"), "holdings": holdings,
            "bench_nav": (led.get("bench") or {}).get("nav_post")}


def vi_us_section() -> dict:
    led = _jload(REPORTS / "vi-us-paper-ledger.json") or {}
    book = led.get("book") or {}
    periods = led.get("periods") or []
    last = periods[-1] if periods else {}
    picks = [{"symbol": p.get("symbol"), "score": p.get("score"),
              "price": p.get("price"), "iv": p.get("iv"),
              "p_iv": p.get("p_iv")}
             for p in (last.get("picks") or [])[:10]]
    return {"nav_usd": book.get("nav"), "nav_date": book.get("date"),
            "nav0": book.get("nav0"), "names": book.get("names"),
            "n_names": len(book.get("names") or []),
            "last_refresh_date": last.get("date"),
            "last_picks": picks,
            "bench_nav": (led.get("bench") or {}).get("nav")}


def set_signal_section() -> dict:
    # screen_state.json retired (tg-market-brief-consolidation): derive
    # the same signature fields from SCREEN_JSON — zone per stock +
    # index.above, written by the same 07:20 screen run.
    scr = _jload(LAB_DATA / "set50_stock_screen.json") or {}
    idx = scr.get("index") or {}
    buy_zone = sorted(s["t"] for s in scr.get("stocks") or []
                      if s.get("zone") == "BUY_ZONE" and s.get("t"))
    return {"buy_zone": buy_zone, "idx_above": idx.get("above"),
            "updated": scr.get("date"), "n_buy_zone": len(buy_zone)}


def build(date_str: str) -> dict:
    sb = latest_scoreboard() or {}
    gold = gold_section()
    funds = funds_section()
    cash = cash_section()
    seteq = set_equity_section()
    vith = vi_th_section()
    vius = vi_us_section()
    setsig = set_signal_section()
    setsug = set_suggestions_section()
    hazards = {label: hazard_tail(fname)
               for label, fname in HAZARD_SERIES}

    # real-money THB total: gold mark + funds + cash + SET
    # (statement market value when available, else alert cost-basis)
    if seteq.get("accounts") is not None:
        set_val = seteq.get("total_mkt_value_thb") or 0.0
    else:
        set_val = sum(h["cost_thb"] for h in seteq.get("held", [])
                      if h.get("cost_thb"))
    total_thb = ((gold.get("value_thb") or 0) + funds["total_value_thb"]
                 + cash["total_thb"] + set_val)

    return {
        "date": date_str,
        "generated_at": datetime.now(ICT).isoformat(),
        "real_money": {
            "gold": gold, "funds": funds, "cash": cash,
            "set_equity": seteq,
            "total_est_thb": total_thb if total_thb else None,
            "total_note": "gold@spot + funds@NAV + cash + SET"
                          + ("@statement-marks" if seteq.get("source")
                             == "tns-estatement"
                             else "@mkt-marks" if seteq.get("accounts")
                             is not None else "@cost-basis")
                          + " (see set_equity.coverage)",
        },
        "paper_books": {
            "vi_th": vith, "vi_us": vius,
            "scoreboard_headline": sb.get("headline"),
            "scoreboard_date": sb.get("date"),
        },
        "signals": {
            "gold": {"bias": gold.get("bias"),
                     "sell_window": gold.get("sell_window"),
                     "zone": gold.get("zone"), "floor": gold.get("floor"),
                     "hazard": hazards},
            "thai_gold": fetch_thai_gold(),
            "set": setsig,
            "set_suggestions": setsug,
            "advisors": advisors_section(),
        },
        "coverage": {
            "etoro": "catalog only — no account access",
            "set_equity": seteq["coverage"],
            "cash": "balances as-of per account; stale flagged >120d",
        },
    }


def render_md(d: dict) -> str:
    g = d["real_money"]["gold"]
    f = d["real_money"]["funds"]
    c = d["real_money"]["cash"]
    s = d["real_money"]["set_equity"]
    vt = d["paper_books"]["vi_th"]
    vu = d["paper_books"]["vi_us"]
    sg = d["signals"]
    L = []
    L.append(f"# Portfolio pulse — {d['date']}")
    L.append(f"generated {d['generated_at']} · read-only aggregation "
             f"(OPS-2547)\n")

    L.append("## Real money (THB)")
    L.append(f"- **Gold BG**: {g['held_bg']:,.0f} BG held "
             f"({g['held_lots']} lots, avg ${_num(g['avg_cost_usd_bg'])}/BG)"
             f" — mark ${_num(g['usd_bg'])}/BG ≈ ฿{_num(g['thb_bg'])}/BG"
             f" → ~฿{_num(g['value_thb'])}; bias **{g['bias']}**, "
             f"sell_window={g['sell_window']}, zone={g['zone']}, "
             f"floor={g['floor']}")
    if g["usd_lots"]:
        L.append(f"- **USD lots**: {_num(g['usd_lots_total'],0)} USD "
                 f"({len(g['usd_lots'])} lots, oldest {g['usd_lots_oldest']},"
                 f" {g['usd_lots_days_left']}d to deadline)")
    else:
        L.append("- **USD lots**: none (proceeds convert to THB)")
    if f["funds"]:
        parts = " + ".join(
            f"{k} {v['units']:,.0f}u@{v['nav']}≈฿{v['value_thb']:,.0f}"
            for k, v in f["funds"].items())
        L.append(f"- **KAsset funds** ({f['as_of']}): {parts}"
                 f" — total ฿{f['total_value_thb']:,.0f}"
                 f" (unrealized {_num(f['total_unrealized_thb'])})")
    stale_n = sum(1 for a in c["accounts"] if a["stale"])
    L.append(f"- **Cash**: ฿{c['total_thb']:,.0f} across "
             f"{len(c['accounts'])} accounts ({stale_n} stale >120d)")
    if s.get("accounts") is not None:
        n_pos = sum(a["n_positions"] for a in s["accounts"])
        src_lbl = s.get("source") or "statement"
        when = s.get("as_of_month")
        L.append(f"- **SET equity**{(' ' + when) if when else ''} "
                 f"({src_lbl}"
                 f"{', sync ' + str(s['sync_age_days']) + 'd old' if s.get('sync_age_days') is not None else ''}): "
                 f"{n_pos} positions ≈ ฿{s['total_mkt_value_thb']:,.0f} "
                 f"— {s['coverage']}")
        for a in s["accounts"]:
            if not a["positions"]:
                continue
            names = ", ".join(
                f"{p['ticker']} {p['qty']:,.0f}@"
                f"{_num(p['mkt_price'],2)}=฿{p['mkt_value']:,.0f}"
                for p in a["positions"])
            L.append(f"  {a['account']} ({a['account_type']}): {names}")
    else:
        L.append(f"- **SET equity**: {s['n_held']} names held "
                 f"(~฿{sum(h['cost_thb'] or 0 for h in s['held']):,.0f} "
                 f"at cost) — ⚠ {s['coverage']}")
        if s["held"]:
            names = ", ".join(f"{h['ticker']} {h['qty']:,.0f}@"
                              f"{_num(h['avg_cost_thb'],2)}"
                              for h in s["held"][:10])
            L.append(f"  {names}" + (" …" if s["n_truncated"] else ""))
    L.append(f"- **Total est**: ฿{_num(d['real_money']['total_est_thb'])}"
             f" — {d['real_money']['total_note']}\n")

    L.append("## Paper books")
    L.append(f"- **VI-TH**: NAV ฿{_num(vt['nav_thb'])} vs ฿{_num(vt['nav0'])}"
             f" bench ({vt['nav_date']}); {len(vt['holdings'])} positions;"
             f" kill={vt['kill'].get('status') if vt['kill'] else '?'}")
    if vt["holdings"]:
        L.append("  " + ", ".join(
            f"{h['symbol']} ฿{h['value_thb']:,.0f}" for h in vt["holdings"]))
    L.append(f"- **VI-US**: NAV ${_num(vu['nav_usd'])} vs ${_num(vu['nav0'])}"
             f" bench ({vu['nav_date']}); {vu['n_names']} names EW")
    if vu["last_picks"]:
        L.append("  last picks: " + ", ".join(
            f"{p['symbol']}({p['score']})" for p in vu["last_picks"][:8]))
    L.append(f"- Scoreboard: {d['paper_books']['scoreboard_headline']}"
             f" ({d['paper_books']['scoreboard_date']})\n")

    L.append("## Signals")
    tg = sg.get("thai_gold")
    if tg:
        L.append(f"- **Thai gold 96.5%** (สมาคมค้าทองคำ {tg['as_time']}): "
                 f"แท่ง รับ ฿{tg['bar_buy']:,.0f} / ขาย ฿{tg['bar_sell']:,.0f}"
                 f" · รูปพรรณ รับ ฿{tg['orn_buy']:,.0f} / ขาย "
                 f"฿{tg['orn_sell']:,.0f} ต่อบาท")
    else:
        L.append("- **Thai gold 96.5%**: feed n/a")
    hz = sg["gold"]["hazard"]
    L.append("| series | date | prim h5 | emp h5 | ens3 h5 | emp@1.5% h5 | ens3 streak |")
    L.append("|---|---|---|---|---|---|---|")
    for label, h in hz.items():
        if not h:
            L.append(f"| {label} | n/a | — | — | — | — | — |")
            continue
        L.append(f"| {label} | {h['date']} | {_num(h.get('score_h5'),2)} "
                 f"| {_num(h.get('score_emp_h5'),2)} "
                 f"| {_num(h.get('score_ens3_h5'),2)} "
                 f"| {_num(h.get('score_emp_t015_h5'),2)} "
                 f"| {_num(h.get('streak_ens3_h5'),0)} |")
    st = sg["set"]
    L.append(f"\n- **SET screen** ({st['updated']}): "
             f"idx_above={st['idx_above']}, buy-zone "
             f"{st['n_buy_zone']} names: "
             + (", ".join(st["buy_zone"][:15]) or "none"))
    if st.get("idx_above") is False:
        L.append("  ⚠ index below sma200 — hostile regime for new "
                 "buy-zone entries (2023+ replay −0.9%/trade, "
                 "26% win); size small, prefer wide rungs")

    sug = sg.get("set_suggestions") or {}
    if sug.get("picks") or sug.get("vi_holdings"):
        L.append(f"\n### SET ladders ({sug.get('screen_date')} EOD) — "
                 f"{sug.get('note','')}")
        L.append("| name | px | zone | dist SMA200 | bids -3/-6/-9% | "
                 "offers +3/+6/+9% |")
        L.append("|---|---|---|---|---|---|")
        for r in (sug.get("picks") or []) + (sug.get("vi_holdings") or []):
            uni = {"screen-buy-zone": "BZ", "vi-th-holding": "VI"}.get(
                r["universe"], r["universe"])
            if r.get("screen_px"):
                bids = "/".join(f"{b:,.2f}" for b in r["bids"])
                offs = "/".join(f"{o:,.2f}" for o in r["offers"])
            else:
                bids = offs = "—"
            L.append(f"| {r['ticker']} {uni} | {_num(r.get('screen_px'),2)} "
                     f"| {r.get('zone') or '—'} "
                     f"| {_pct(r.get('dist_sma'))} | {bids} | {offs} |")

    adv = sg.get("advisors") or {}
    if adv.get("n_predictions"):
        L.append(f"\n### Advisors — forecast benchmark "
                 f"({str(adv.get('generated') or '?')[:16]})")
        L.append(f"{adv['n_predictions']} predictions / "
                 f"{adv['n_resolutions']} resolutions on file")
        for tid, t in sorted((adv.get("theories") or {}).items()):
            cells = " ".join(
                f"{h}:n{c['n']}/{c['hit_pct']}%"
                for h, c in sorted((t.get("cells") or {}).items()))
            L.append(f"- **{tid}**: {adv['open'].get(tid, 0)} open · "
                     f"{cells or 'no resolved yet'}")
        trail = adv.get("trail") or {}
        if trail:
            for leg, vs in sorted(trail.items()):
                parts = " | ".join(
                    f"{v} {'LONG' if r.get('pos') else 'FLAT'}"
                    f"/{r.get('state')}"
                    + (f" stop -{r['stop_below_pct']}%"
                       if r.get("stop_below_pct") else "")
                    + f" Δ{r.get('delta_vs_bh', 0):+.2f}"
                    for v, r in sorted(vs.items()))
                L.append(f"- trail overlay {leg.upper()}: {parts}")
        set_trail = adv.get("set_trail") or {}
        for vname, vs in sorted(set_trail.items()):
            if not vs:
                continue
            ranked = sorted(
                vs.items(),
                key=lambda kv: -(kv[1].get("u_pnl_pct") or 0))
            top = ", ".join(f"{t} {r['u_pnl_pct']:+.1f}%"
                            for t, r in ranked[:3])
            L.append(f"- set-trail {vname}: {len(vs)} long · "
                     f"top {top}")
        L.append("- scoreboard: ada-cms `market-theory-benchmark`")
    L.append("\n## Coverage notes")
    for k, v in d["coverage"].items():
        L.append(f"- **{k}**: {v}")
    return "\n".join(L) + "\n"


TG_STATE = BANK / "portfolio_pulse_tg_state.json"
TG_PROJECT = "portfolio-pulse"       # DevNestHA 'PRJ portfolio-pulse' topic


def render_tg(d: dict) -> str:
    """Glance card (Tony 2026-12-15): line 1 = Thai gold 96.5% shop
    price (the number he actually sees), line 2 = portfolio totals,
    line 3 = ⚠️ only when something needs attention. Tactical gold
    detail stays in the 'Gold trade' topic; full breakdown in the MD."""
    g = d["real_money"]["gold"]
    f = d["real_money"]["funds"]
    c = d["real_money"]["cash"]
    s = d["real_money"]["set_equity"]
    vt = d["paper_books"]["vi_th"]
    vu = d["paper_books"]["vi_us"]
    tg = d["signals"].get("thai_gold")

    if tg:
        hhmm = (tg.get("as_time") or "")[11:16] or "?"
        gold_line = (f"🥇 ทอง 96.5% แท่ง ฿{tg['bar_sell']:,.0f}/บาท "
                     f"(รับ ฿{tg['bar_buy']:,.0f}) · รูปพรรณ "
                     f"฿{tg['orn_sell']:,.0f} · {hhmm}")
    elif g.get("thb_bg"):
        gold_line = (f"🥇 ทอง ~฿{_num(g['thb_bg'])}/BG (96.5% feed n/a"
                     f" — est)")
    else:
        gold_line = "🥇 ทอง n/a"

    if s.get("accounts") is not None:
        set_txt = f"SET ฿{s['total_mkt_value_thb']:,.0f}"
    else:
        set_txt = (f"SET ~฿{sum(h['cost_thb'] or 0 for h in s['held']):,.0f}"
                   f"?")
    port_line = (
        f"💼 ~฿{_num(d['real_money']['total_est_thb'])}: "
        f"ทอง {g['held_bg']:,.0f}BG ฿{_num(g['value_thb'])} | "
        f"กองทุน ฿{f['total_value_thb']:,.0f} | "
        f"เงินสด ฿{c['total_thb']:,.0f} | {set_txt} | "
        f"paper VI-TH ฿{_num(vt['nav_thb'])}/US ${_num(vu['nav_usd'])}")

    warns = []
    if not tg:
        warns.append("ทอง feed n/a")
    try:
        cutoff = (date.fromisoformat(d["date"]) - timedelta(days=2)
                  ).isoformat()
        for label, h in (d["signals"]["gold"]["hazard"] or {}).items():
            if h and h.get("date") and h["date"] < cutoff:
                warns.append(f"hazard {label} stale @{h['date']}")
                break
    except Exception:
        pass
    kill = (vt.get("kill") or {}).get("status")
    if kill and kill != "alive":
        warns.append(f"VI-TH kill={kill}")
    try:
        sug_date = (d["signals"].get("set_suggestions") or {}
                    ).get("screen_date")
        if sug_date and sug_date < (date.fromisoformat(d["date"])
                                    - timedelta(days=4)).isoformat():
            warns.append(f"SET screen stale @{sug_date}")
    except Exception:
        pass
    if s.get("source") == "tns-statement+settlement-sync":
        age = s.get("sync_age_days")
        if age is not None and age > 10:
            warns.append(f"SET sync {age}d stale")
    elif s.get("source") == "tns-estatement" and s.get("as_of_month"):
        try:
            m = datetime.strptime(s["as_of_month"], "%Y-%m").date()
            if (date.today() - m).days > 45:
                warns.append(f"SET stmt {s['as_of_month']} stale")
        except Exception:
            pass

    lines = [f"[portfolio-pulse] {d['date']}", gold_line, port_line]
    if warns:
        lines.append("⚠️ " + " · ".join(warns))
    lines.append(f"detail: docs/reports/portfolio-pulse-{d['date']}.md")
    return "\n".join(lines)


def send_tg(text: str, date_str: str) -> str:
    """Post/edit today's pulse card in the DevNestHA portfolio-pulse
    topic via devnest-tg-relay /send on idc03. Same-day reruns edit in
    place (gold-report signature pattern); a new day posts a fresh
    card so the topic keeps a dated history. Returns status string."""
    edit_id = None
    try:
        st = json.loads(TG_STATE.read_text())
        if st.get("date") == date_str:
            edit_id = st.get("message_id")
    except Exception:
        pass
    body = {"text": text[:3500], "project_id": TG_PROJECT}
    if edit_id:
        body["edit_message_id"] = int(edit_id)
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             "idc03",
             "curl -s -m 8 -X POST http://127.0.0.1:8919/send "
             "-H 'Content-Type: application/json' --data-binary @-"],
            input=json.dumps(body), text=True, timeout=25,
            capture_output=True)
        res = json.loads(r.stdout or "{}")
    except Exception as exc:
        return f"tg-send failed: {exc}"
    if not res.get("ok"):
        return f"tg-send rejected: {str(res)[:120]}"
    TG_STATE.write_text(json.dumps(
        {"date": date_str, "message_id": res.get("message_id"),
         "edited": bool(res.get("edited"))}))
    return ("tg-edited" if res.get("edited") else "tg-sent") + \
        f" msg={res.get('message_id')}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--out-dir", default=str(REPORTS))
    ap.add_argument("--json-only", action="store_true")
    ap.add_argument("--no-tg", action="store_true")
    args = ap.parse_args()

    d = build(args.date)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"portfolio-pulse-{args.date}.json").write_text(
        json.dumps(d, indent=1, ensure_ascii=False))
    if not args.json_only:
        (out / f"portfolio-pulse-{args.date}.md").write_text(
            render_md(d))
    print(f"wrote portfolio-pulse-{args.date}.{{md,json}} -> {out}")
    if not args.no_tg:
        print(send_tg(render_tg(d), args.date))
    return 0


if __name__ == "__main__":
    sys.exit(main())
