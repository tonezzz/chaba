#!/usr/bin/env python3
"""SET real-book position risk block — descriptive monitoring surface.

Reads the live broker positions feed (settrade-email-sync ->
~/set-eval/set_positions_live.json) and renders a wikitext section for
the portfolio-morning-advice brief: per-position weight, unrealized
PnL vs cost, trend state vs SMA50/200, 52w drawdown, distance to the
nearest set-trail stop (~/gold-eval/forecast/set_trail_state.json),
and the SET foreign-flow sector label where the ticker maps to a
flow-study basket.

DESCRIPTIVE ONLY — same contract as experiments/portfolio-snapshot/
live/advisory.py: no orders, no sizing, no trade rules. Facts a human
reads; decisions stay with Tony.

Usage:
  set_positions_risk.py                 # print wikitext section
  set_positions_risk.py --insert PATH   # splice section into the
                                        # portfolio_brief.wikitext
                                        # before the auto-gen footer
"""
import argparse
import csv
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import set_nvdr_flow as nvdr_flow
except ImportError:
    nvdr_flow = None

try:
    import yaml
except ImportError:  # gold-lab venv has no pyyaml — sector_map.yml is
    yaml = None        # regular "key: [\"A\",\"B\"]" lines; parse directly

ROOT = Path(__file__).resolve().parents[1]          # gold-thb-usd-causality/
DATA = ROOT / "data"
EXP = ROOT.parent                                   # experiments/
POSITIONS = Path(os.environ.get(
    "POSITIONS_LIVE_JSON", Path.home() / "set-eval" / "set_positions_live.json"))
# Broker feed preferred when fresh (settrade-aihub-portfolio job,
# MEM-3123): the WMA streaming page is the actual book — corporate
# actions already reflected, marks streamed live. <7d old wins.
POSITIONS_AIHUB = Path(os.environ.get(
    "POSITIONS_AIHUB_JSON",
    Path.home() / "set-eval" / "set_positions_aihub.json"))
AIHUB_MAX_AGE_D = 7
TRAIL_STATE = Path(os.environ.get(
    "SET_TRAIL_STATE", Path.home() / "gold-eval" / "forecast"
    / "set_trail_state.json"))
FLOW_CSV = DATA / "set-foreign-trade.csv"
SMAP_YML = EXP / "fdi-sector-impact" / "sector_map.yml"
PX_DIR = DATA / "set_pit_stocks_tr"

FLOW_STALE_D = 45
Z_WINDOWS = (12, 24)
# flow-study surviving cells (docs/reports/set-foreign-flow-2026-12-18.md)
FLOW_LONG_BASKETS = {"tourism", "estates", "operations"}   # fz12 > +1.5
FLOW_CAUTION_BASKETS = {"petrochem_utilities", "utilities",
                        "construction"}                     # fz24 < -1.5
# synthetic baskets from flow_study.build_monthly_panels (not in SMAP)
EXTRA_BASKETS = {
    "petrochem_utilities": ["IRPC", "IVL", "PTT", "PTTEP", "PTTGC",
                            "TOP", "BCP"],
}


def _doc_fresh(doc: dict, max_age_d: int) -> bool:
    try:
        gen = datetime.fromisoformat(str(doc.get("generated_at", ""))).date()
        return (date.today() - gen).days <= max_age_d
    except Exception:
        return False


def _positions():
    # POSITIONS_LIVE_JSON env is an explicit override — honour it alone,
    # no freshness gate (old behaviour). Otherwise prefer the AI Hub
    # broker feed while <AIHUB_MAX_AGE_D old, then the email-sync feed.
    if "POSITIONS_LIVE_JSON" in os.environ:
        candidates = [(POSITIONS, None)]
    else:
        candidates = [(POSITIONS_AIHUB, AIHUB_MAX_AGE_D), (POSITIONS, None)]
    for path, max_age in candidates:
        try:
            doc = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not (doc.get("ok") and doc.get("accounts")):
            continue
        if max_age is not None and not _doc_fresh(doc, max_age):
            continue
        # accounts[] is per-account since OPS-3333 (was a single
        # "merged" entry) — union positions across all of them.
        positions = []
        total_mv = 0.0
        for a in doc.get("accounts", []):
            positions.extend(a.get("positions") or [])
            total_mv += float(a.get("mkt_value_thb") or 0)
        return positions, total_mv
    return [], 0.0


def _trail_stops():
    """ticker -> (stop_px, variant) — nearest (highest) stop across
    variants wins: the level at which ANY tracked trail would exit."""
    try:
        doc = json.loads(TRAIL_STATE.read_text())
    except (OSError, ValueError):
        return {}
    out = {}
    for variant, tickers in doc.items():
        for t, st in (tickers or {}).items():
            sp = st.get("stop_px")
            if not sp:
                continue
            if t not in out or sp > out[t][0]:
                out[t] = (float(sp), variant)
    return out


def _px_series(t):
    f = PX_DIR / f"{t}.csv"
    if not f.exists():
        return None
    try:
        df = pd.read_csv(f)
        col = ("tr_close" if "tr_close" in df.columns
               else "close" if "close" in df.columns else None)
        if col is None:
            return None
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        return s if len(s) else None
    except (OSError, ValueError):
        return None


def _flow_z():
    """(fz12, fz24, month) — stdlib port of advisory.py flow_line /
    flow_study.build_flow rolling convention."""
    try:
        rows = []
        with open(FLOW_CSV, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    b = float(r["set_buy_mbath"])
                    s = float(r["set_sell_mbath"])
                except (KeyError, TypeError, ValueError):
                    continue
                if b + s > 0:
                    rows.append(((r.get("date") or "")[:7],
                                 (b - s) / (b + s)))
    except OSError:
        return None, None, "?"
    if not rows:
        return None, None, "?"
    vals = [v for _, v in rows]

    def z(w):
        win = vals[-w:]
        need = max(6, w // 2)
        if len(win) < need:
            return None
        mu = sum(win) / len(win)
        if len(win) < 2:
            return None
        var = sum((x - mu) ** 2 for x in win) / (len(win) - 1)
        sd = var ** 0.5
        return None if sd == 0 else (vals[-1] - mu) / sd

    return z(12), z(24), rows[-1][0]


def _load_smap():
    """sector_map.yml -> {'th': {basket: [tickers]}}. Prefers yaml;
    falls back to a line parser for the file's regular
    `name: ["A", "B"]` flow style (only the `th:` section is used)."""
    try:
        text = SMAP_YML.read_text()
    except OSError:
        return {}
    if yaml is not None:
        try:
            doc = yaml.safe_load(text)
            th = (doc or {}).get("th") or {}
            return {k: list(v or []) for k, v in th.items()}
        except ValueError:
            pass
    import re
    out, in_th = {}, False
    for ln in text.splitlines():
        if ln.startswith("th:"):
            in_th = True
            continue
        if in_th and ln and not ln.startswith((" ", "#")):
            break
        m = re.match(r'^\s{2}([A-Za-z_]+):\s*\[(.*)\]', ln)
        if in_th and m:
            out[m.group(1)] = re.findall(r'"([A-Z0-9]+)"', m.group(2))
    return out


def _ticker_baskets():
    out = {}
    for name, members in _load_smap().items():
        for t in members or []:
            out.setdefault(t, []).append(name)
    for name, members in EXTRA_BASKETS.items():
        for t in members:
            out.setdefault(t, []).append(name)
    return out


def _flow_label(t, baskets_of, fz12, fz24):
    names = baskets_of.get(t, [])
    if not names:
        return ""
    if fz12 is not None and fz12 > 1.5 and any(
            b in FLOW_LONG_BASKETS for b in names):
        return "flow:risk-on"
    if fz24 is not None and fz24 < -1.5 and any(
            b in FLOW_CAUTION_BASKETS for b in names):
        return "flow:caution"
    return ""


def _risk_word(weight, pnl, dist_stop, trend, flow, mv):
    # dust: sub-1% weight AND <฿1k market value — flag noise, not risk
    if weight < 1.0 and mv < 1000:
        return "DUST", ""
    flags = []
    if weight >= 50:
        flags.append("CONCENTRATED")
    elif weight >= 25:
        flags.append("heavy")
    if pnl is not None and pnl <= -50:
        flags.append("deep-underwater")
    elif pnl is not None and pnl <= -20:
        flags.append("underwater")
    if dist_stop is not None and dist_stop <= 5:
        flags.append("NEAR-STOP")
    elif dist_stop is not None and dist_stop <= 12:
        flags.append("stop-warn")
    if trend == "downtrend":
        flags.append("downtrend")
    if flow == "flow:caution":
        flags.append("flow-caution")
    if "CONCENTRATED" in flags or "NEAR-STOP" in flags \
            or "deep-underwater" in flags:
        return "HIGH", "+".join(flags)
    if flags:
        return "MED", "+".join(flags)
    return "LOW", ""


def section():
    positions, total = _positions()
    if not positions or total <= 0:
        return ["=== SET positions — real book ===",
                "_positions feed unavailable "
                "(set_positions_live.json)_", ""]
    stops = _trail_stops()
    fz12, fz24, fmonth = _flow_z()
    baskets_of = _ticker_baskets()
    fz_txt = (f"fz12 {fz12:+.2f} · fz24 {fz24:+.2f}" if fz12 is not None
              and fz24 is not None else "z n/a")
    nvdr_sigs = (nvdr_flow.stock_signals()
                 if nvdr_flow else {})
    nvdr_ctx = nvdr_flow.market_line() if nvdr_flow else ""

    rows = []
    for p in positions:
        t = p.get("ticker", "?")
        qty = float(p.get("qty") or 0)
        cost = float(p.get("avg_cost") or 0)
        px = float(p.get("mkt_price") or 0)
        mv = float(p.get("mkt_value") or qty * px)
        weight = mv / total * 100 if total else 0.0
        pnl = (px / cost - 1) * 100 if cost and px else None
        src = p.get("px_src") or ""

        s = _px_series(t)
        trend, vs200, dd52, last_px, last_date = "?", None, None, px, ""
        if s is not None and len(s) >= 50:
            last_px = float(s.iloc[-1])
            px = last_px or px
            sma200 = float(s.iloc[-200:].mean()) if len(s) >= 200 else None
            sma50 = float(s.iloc[-50:].mean())
            vs200 = ((last_px / sma200 - 1) * 100
                     if sma200 else None)
            hi252 = float(s.iloc[-252:].max()) if len(s) >= 60 else None
            dd52 = ((last_px / hi252 - 1) * 100
                    if hi252 else None)
            trend = ("uptrend" if vs200 is not None and vs200 > 0
                     else "downtrend" if vs200 is not None else "?")
        stop = stops.get(t)
        dist = ((px / stop[0] - 1) * 100 if stop and stop[0] and px
                else None)
        flow = _flow_label(t, baskets_of, fz12, fz24)
        risk, why = _risk_word(weight, pnl, dist, trend, flow, mv)
        rows.append({
            "t": t, "qty": qty, "px": px, "cost": cost, "mv": mv,
            "weight": weight, "pnl": pnl, "src": src, "trend": trend,
            "vs200": vs200, "dd52": dd52, "stop": stop, "dist": dist,
            "flow": flow, "risk": risk, "why": why,
            "nvdr": (nvdr_flow.cell(t, nvdr_sigs.get(t))
                     if nvdr_flow else "—"),
        })
    rows.sort(key=lambda r: -r["weight"])

    L = ["=== SET positions — real book risk ===", "",
         "''descriptive monitoring only — not trade instructions; "
         "positions from settrade-email-sync feed, stops from "
         "set-trail shadow variants, flow = monthly foreign-flow "
         "z-labels''", "",
         f"book ฿{total:,.0f} · {len(rows)} positions · "
         f"SET flow {fmonth}: {fz_txt}", ""]
    if nvdr_ctx:
        L += [f"{nvdr_ctx} — per-name = net NVDR value 20d · "
              "NVDR%vol · 🔥=NVDR≥10% of underlying vol", ""]
    L += [
         "{|- class=\"wikitable\" style=\"font-size:0.9em\"",
         "! ticker !! qty !! px !! vs cost !! weight !! vs SMA200 !! "
         "52w dd !! stop !! dist !! flow !! nvdr !! risk"]
    for r in rows:
        pnl = f"{r['pnl']:+.1f}%" if r["pnl"] is not None else "?"
        vs200 = f"{r['vs200']:+.1f}%" if r["vs200"] is not None else "?"
        dd52 = f"{r['dd52']:+.1f}%" if r["dd52"] is not None else "?"
        stop = (f"{r['stop'][0]:.2f}({r['stop'][1]})"
                if r["stop"] else "—")
        dist = (f"{r['dist']:+.1f}%" if r["dist"] is not None else "—")
        stale = " ⚠stale-px" if "stale" in r["src"] else ""
        L.append(
            f"|-\n| {r['t']}{stale} || {r['qty']:,.0f} || "
            f"{r['px']:.2f} || {pnl} || {r['weight']:.1f}% || "
            f"{vs200} || {dd52} || {stop} || {dist} || "
            f"{r['flow'] or '—'} || {r['nvdr']} || "
            f"'''{r['risk']}''' {r['why']}")
    L += ["|}", ""]
    return L


def _insert(path, lines):
    txt = Path(path).read_text()
    marker = "''Auto-generated by experiments/gold-thb-usd-causality/"
    idx = txt.find(marker)
    body = "\n".join(lines) + "\n"
    if idx >= 0:
        Path(path).write_text(txt[:idx] + body + txt[idx:])
    else:
        Path(path).write_text(txt.rstrip() + "\n\n" + body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--insert", metavar="PATH",
                    help="splice section into wikitext before footer")
    args = ap.parse_args()
    lines = section()
    if args.insert:
        _insert(args.insert, lines)
        print(f"inserted {len(lines)} lines -> {args.insert}")
    else:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
