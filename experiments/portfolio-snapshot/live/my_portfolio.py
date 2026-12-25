#!/usr/bin/env python3
"""My-Portfolio wiki page — cross-asset snapshot (gold + KAsset funds).

Composes the two existing recon outputs into one allocation view:
  Education:My-Portfolio via board-api /lesson upsert.

Inputs :
  $BANK_HARVEST_DIR/kasset_summary.json      (kasset-recon.py output)
  $GOLD_EVAL_DIR/gold_position.json          (BG position)
  $GOLD_EVAL_DIR/watch_state.json            (XAU-THB, USD/BG, USD/THB snap)
  $GOLD_EVAL_DIR/ylg_email_events.jsonl      (order-level fills, optional)
  <repo>/gold-thb-usd-causality/trades.jsonl + live/costbasis.py

Posts ONLY when rendered content changes (sha1 minus _generated).
"""
import hashlib
import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
TOPIC = "My-Portfolio"
BANK = Path(os.environ.get(
    "BANK_HARVEST_DIR", Path.home() / "bank-harvest"))
GOLD = Path(os.environ.get("GOLD_EVAL_DIR", Path.home() / "gold-eval"))
KASSET_SUMMARY = BANK / "kasset_summary.json"
CASH_SUMMARY = BANK / "cash_summary.json"
STATE = BANK / "my_portfolio_state.json"
# repo layout: experiments/portfolio-snapshot/live/this file
GOLD_DIR = Path(__file__).resolve().parents[2] / "gold-thb-usd-causality"
# live SET book from the AI Hub WMA extract (settrade-aihub-portfolio
# timer, MEM-3123) — preferred over statement marks while fresh.
SET_LIVE = Path(os.environ.get(
    "SET_POSITIONS_LIVE_JSON",
    Path.home() / "set-eval" / "set_positions_aihub.json"))
SET_LIVE_STALE_H = 26
# daily-rebuilt fallback book (settrade-email-sync 06:45): statement
# baseline + settlement fills, marks = screen-eod / Yahoo .BK /
# statement-stale — used when the WMA feed is stale or absent.
SET_LIVE_SYNC = Path(os.environ.get(
    "SET_POSITIONS_SYNC_JSON",
    Path.home() / "set-eval" / "set_positions_live.json"))
SET_SYNC_STALE_H = 48


def baht(v):
    return f"{v:,.0f}" if isinstance(v, (int, float)) and v == v else "n/a"


def _j(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return {}


def snap_prices():
    """Parse watch_state.snap: 'XAU $.. | USD/THB .. | XAU-THB ฿..../BG |
    USD/BG $....' -> dict of floats."""
    snap = (_j(GOLD / "watch_state.json").get("snap") or "")
    out = {}
    m = re.search(r"USD/THB ([\d.]+)", snap)
    if m:
        out["fx"] = float(m.group(1))
    m = re.search(r"XAU-THB ฿([\d,]+)/BG", snap)
    if m:
        out["xau_thb"] = float(m.group(1).replace(",", ""))
    m = re.search(r"USD/BG \$([\d,]+)", snap)
    if m:
        out["usd_bg"] = float(m.group(1).replace(",", ""))
    m = re.search(r"XAU \$([\d,\.]+)", snap)
    if m:
        out["xau_usd"] = float(m.group(1).replace(",", ""))
    return out


def gold_section(prices):
    """Return dict with gold holding/P&L or {} if unavailable."""
    pos = _j(GOLD / "gold_position.json")
    bg = pos.get("position_bg")
    if bg is None:
        return {}
    fx = prices.get("fx")
    xau_thb = prices.get("xau_thb")
    usd_bg = prices.get("usd_bg")
    g = {"bg": float(bg),
         "value_thb": bg * xau_thb if xau_thb else None,
         "note_ts": _j(GOLD / "watch_state.json").get("ts")}
    # cost basis via gold's engine (FIFO headline, all methods for realized)
    try:
        sys.path.insert(0, str(GOLD_DIR / "live"))
        import costbasis as cb
        trades = GOLD_DIR / "trades.jsonl"
        if trades.exists():
            ev = GOLD / "ylg_email_events.jsonl"
            extra = (str(ev),) if ev.exists() else ()
            res = cb.compute(str(trades), usd_bg, extra_paths=extra)
            f = res.get("fifo") or {}
            g["cost_usd"] = f.get("cost")
            g["unreal_usd"] = f.get("unrealized")
            g["realized"] = {k: round(v["realized"], 0)
                             for k, v in res.items()}
            g["remaining_bg"] = f.get("remaining_bg")
    except Exception as e:
        g["cb_error"] = str(e)[:80]
    if fx:
        for k in ("cost_usd", "unreal_usd"):
            if g.get(k) is not None:
                g[k.replace("_usd", "_thb")] = g[k] * fx
        if g.get("realized"):
            g["realized_thb"] = {k: round(v * fx)
                                 for k, v in g["realized"].items()}
    return g


def _book_marks(path, max_age_h):
    """Fresh positions book -> ({ticker: position}, src, as_of) or
    (None, None, None). Positions carry qty/avg_cost/mkt_price/mkt_value/
    status/px_src in the set_positions_live.json shape."""
    try:
        d = _j(path)
        gen = d.get("generated_at") or ""
        ts = datetime.fromisoformat(gen)
        if ts.tzinfo is None:
            ts = ts.astimezone()
        age_h = (datetime.now(ts.tzinfo) - ts).total_seconds() / 3600
        if age_h > max_age_h:
            return None, None, None
    except Exception:
        return None, None, None
    out = {}
    for acct in d.get("accounts") or []:
        for p in acct.get("positions") or []:
            t = p.get("ticker")
            if t:
                out[t] = p
    if not out:
        return None, None, None
    src = ("settrade-wma" if "aihub" in str(path)
           else "set_positions_live")
    return out, src, (d.get("as_of") or d.get("generated_at"))


def _settrade_live():
    """Best available SET marks -> ({ticker: pos}, src, as_of) or
    (None, None, None). WMA extract while <26h fresh, else the daily
    sync book <48h."""
    live, src, as_of = _book_marks(SET_LIVE, SET_LIVE_STALE_H)
    if live:
        return live, src, as_of
    return _book_marks(SET_LIVE_SYNC, SET_SYNC_STALE_H)


def _overlay_set_live(securities, live, src, as_of):
    """Re-mark statement securities with book prices (WMA extract or
    the daily sync book). Keeps the statement cost basis; book
    qty/avg_cost win when present. live_marks is set only for the
    broker's own WMA feed — sync-book marks are tagged mark_src."""
    out = []
    for sec in securities:
        sec = dict(sec)
        positions = []
        hit = False
        for p in sec.get("positions") or []:
            lp = live.get(p.get("ticker"))
            if not lp:
                positions.append(p)
                continue
            hit = True
            qty = lp.get("qty") if lp.get("qty") is not None \
                else p.get("qty")
            cost = lp.get("avg_cost") if lp.get("avg_cost") is not None \
                else p.get("cost")
            positions.append({
                "ticker": p["ticker"], "qty": qty, "cost": cost,
                "price": lp.get("mkt_price"),
                "value": lp.get("mkt_value"),
                "status": lp.get("status") or "",
                "px_src": lp.get("px_src") or src})
        if hit:
            sec["positions"] = positions
            sec["value_thb"] = round(sum(
                p.get("value") or 0.0 for p in positions), 2)
            sec["cost_thb"] = round(sum(
                (p.get("qty") or 0.0) * (p.get("cost") or 0.0)
                for p in positions), 2)
            sec["unrealized_thb"] = round(
                sec["value_thb"] - sec["cost_thb"], 2)
            sec["live_marks"] = (src == "settrade-wma")
            sec["mark_src"] = src
            sec["px_src"] = src
            sec["as_of"] = as_of
        out.append(sec)
    return out


def snapshot():
    """Structured portfolio state — shared by render() and
    portfolio_digest.py so page and Telegram digest read identically."""
    ks = _j(KASSET_SUMMARY)
    eb = ks.get("era_b") or {}
    mark = eb.get("mark") or {}
    latest = {}
    for f, d in (eb.get("latest") or {}).items():
        dd = dict(d)
        m = mark.get(f)
        if m:
            # daily-mark overlay: value/unrealized at the latest published
            # NAV; statement month-end figures kept under stmt_*
            dd["stmt_value"], dd["stmt_unrealized"], dd["stmt_nav"] = \
                dd.get("value"), dd.get("unrealized"), dd.get("nav")
            dd["value"], dd["unrealized"], dd["nav"] = \
                m["value"], m["unrealized"], m["nav"]
            dd["mark_date"] = m["date"]
        latest[f] = dd
    g = gold_section(snap_prices())
    gold_val = g.get("value_thb") or 0.0
    fund_val = sum(d.get("value") or 0.0 for d in latest.values())
    cash = _j(CASH_SUMMARY)
    ctot = cash.get("totals") or {}
    securities = cash.get("securities") or []
    live, src, as_of = _settrade_live()
    if live:
        securities = _overlay_set_live(securities, live, src, as_of)
    sec_val = sum(s.get("value_thb") or 0.0 for s in securities)
    sec_cost = sum(s.get("cost_thb") or 0.0 for s in securities)
    sec_unr = sum(s.get("unrealized_thb") or 0.0 for s in securities)
    holdings_val = gold_val + fund_val + sec_val
    net_cash = ctot.get("net_cash_thb")
    return {
        "generated": datetime.now(),
        "gold": g, "funds": latest, "era_b": eb,
        "era_a_realized": ((ks.get("era_a") or {}).get("total_realized")),
        "gold_value_thb": gold_val, "fund_value_thb": fund_val,
        "total_value_thb": gold_val + fund_val,
        "securities": securities,
        "securities_value_thb": sec_val,
        "securities_cost_thb": sec_cost,
        "securities_unrealized_thb": sec_unr,
        "holdings_value_thb": holdings_val,
        "cash": cash,
        "cash_accounts": cash.get("accounts") or [],
        "cash_unitemized": cash.get("unitemized") or [],
        "cash_debts": cash.get("debts") or [],
        "cash_gaps": cash.get("gaps") or [],
        "net_cash_thb": net_cash,
        "net_worth_thb": (holdings_val + net_cash
                          if net_cash is not None else None),
        "total_cost_thb": ((g.get("cost_thb") or 0.0)
                           + sum(d.get("cost") or 0.0
                                 for d in latest.values())
                           + sec_cost),
    }


def render():
    s = snapshot()
    g, latest, eb = s["gold"], s["funds"], s["era_b"]
    L = []
    p = L.append
    p("Cross-asset portfolio snapshot — tracked investments")
    p(f"_generated {s['generated']:%Y-%m-%d %H:%M} · sources: "
      "kasset_summary.json (bank-verified), gold watch/position state, "
      "costbasis engine_")
    p("")
    p("== Holdings ==")
    p("{| class='wikitable'")
    p("|-")
    p("! asset !! holding !! value (฿) !! cost (฿) !! unrealized (฿)")
    tot_val = tot_cost = 0.0
    have = False
    if g:
        have = True
        bg = g["bg"]
        val = g.get("value_thb")
        cost = g.get("cost_thb")
        unr = g.get("unreal_thb")
        if val:
            tot_val += val
        if cost:
            tot_cost += cost
        p("|-")
        p(f"| Gold (YLG){' ⚠' if g.get('cb_error') else ''} || "
          f"{bg:,.2f} BG || {baht(val)} || {baht(cost)} || {baht(unr)}")
    order = ["K-TREASURY", "K-WPBALANCED", "K-FIXED-A", "K-FIXEDPRO"]
    for f in sorted(latest, key=lambda x: (order.index(x)
                                           if x in order else 99, x)):
        d = latest[f]
        have = True
        tot_val += d["value"]
        tot_cost += d["cost"]
        p("|-")
        p(f"| {f} || {d['units']:,.0f}u || {baht(d['value'])} || "
          f"{baht(d['cost'])} || {d['unrealized']:+,.0f}")
    for sec in s.get("securities") or []:
        have = True
        tick = " · ".join(f"{x['ticker']} {x['qty']:,.0f}u"
                          for x in sec.get("positions") or [])
        tot_val += sec.get("value_thb") or 0.0
        tot_cost += sec.get("cost_thb") or 0.0
        stale_sec = sec.get("as_of") and sec["as_of"] < "2026-10-01"
        mark_tag = (" ·live" if sec.get("live_marks")
                    else " ·sync" if sec.get("mark_src") else "")
        p("|-")
        p(f"| {sec.get('broker', 'Broker')} (SET){mark_tag}"
          f"{' ⚠' if stale_sec else ''} || "
          f"{tick} || {baht(sec.get('value_thb'))} || "
          f"{baht(sec.get('cost_thb'))} || "
          f"{(sec.get('unrealized_thb') or 0):+,.0f}")
    if have:
        p("|-")
        p(f"| '''TOTAL investments''' || || '''{baht(tot_val)}''' || "
          f"'''{baht(tot_cost)}''' ||")
    p("|}")
    if not have:
        p("_no holdings data — recon inputs missing_")
    mark_dates = sorted({d.get("mark_date") for d in latest.values()
                         if d.get("mark_date")})
    if mark_dates:
        p(f"_KAsset funds marked at daily NAV {mark_dates[-1]} "
          "(kasset-nav harvest); statement NAV is month-end._")
    p("")
    # ---- cash & wallets (cash_summary.json via cash_positions.py) ----
    ctot = (s.get("cash") or {}).get("totals") or {}
    accts = s.get("cash_accounts") or []
    unitem = s.get("cash_unitemized") or []
    debts = s.get("cash_debts") or []
    if accts or unitem or debts:
        p("== Cash & wallets ==")
        p("{| class='wikitable'")
        p("|-")
        p("! account !! balance (฿) !! as of !!")
        for a in sorted(accts, key=lambda x: -(x.get("balance_thb") or 0)):
            flag = " ⚠" if a.get("note") else ""
            p("|-")
            p(f"| {a.get('bank')} {a.get('label')}{flag} || "
              f"{baht(a.get('balance_thb'))} || {a.get('as_of') or '?'}")
        for u in unitem:
            p("|-")
            p(f"| {u.get('label')} (unitemized) || "
              f"{baht(u.get('value_thb'))} || {u.get('as_of') or '?'}")
        if ctot.get("cash_thb") is not None:
            p("|-")
            p(f"| '''TOTAL cash''' || '''{baht(ctot['cash_thb'])}''' ||")
        for d in debts:
            p("|-")
            p(f"| {d.get('bank')} {d.get('label')} || "
              f"{baht(d.get('balance_thb'))} || {d.get('as_of') or '?'}")
        if ctot.get("net_cash_thb") is not None:
            p("|-")
            p(f"| '''NET CASH''' || '''{baht(ctot['net_cash_thb'])}''' ||")
        p("|}")
        stale = sorted({a.get("as_of") for a in accts + unitem
                        if a.get("as_of") and a["as_of"] < "2026-11-01"})
        if stale:
            p(f"_per-source statement dates; oldest {stale[0]} — "
              "KTB/Paotang figures are Apr-2026 vintage._")
        gaps = [x for x in (s.get("cash_gaps") or [])
                if not x.startswith("collector error")]
        for gap in gaps[:4]:
            p(f"_⚠ {gap}_")
        if s.get("net_worth_thb") is not None:
            p("")
            p(f"'''NET WORTH''' = investments {baht(tot_val)} + "
              f"net cash {baht(ctot.get('net_cash_thb'))} = "
              f"'''{baht(s['net_worth_thb'])}'''")
    p("")
    p("== Realized P&L ==")
    if g and g.get("realized_thb"):
        r = g["realized_thb"]
        p(f"* Gold (YLG, USD ledger ×FX): FIFO {r.get('fifo', 0):+,.0f} · "
          f"LIFO {r.get('lifo', 0):+,.0f} · AVG {r.get('avg', 0):+,.0f} ฿")
    elif g and g.get("cb_error"):
        p(f"* Gold: cost basis unavailable ({g['cb_error']})")
    if eb:
        ea_real = s["era_a_realized"]
        p(f"* KAsset funds: redemptions {eb.get('redemption_realized', 0):+,.0f}"
          f" ฿ · switches {eb.get('switch_realized', 0):+,.0f} ฿ "
          f"(internal)"
          + (f" · era-A archive {ea_real:+,.0f} ฿" if ea_real is not None
             else ""))
    p("")
    # ---- advisory context (card lab-book-advisory-overlay) ----
    # Descriptive signals only — advisory.py degrades per-source, and
    # any failure lands on the page as a bullet instead of killing it.
    try:
        import advisory
        L.extend(advisory.section())
        p("")
    except Exception as e:
        p(f"== Advisory ==\n_advisory block unavailable ({e})_")
        p("")
    p("Detail: [[Education:My-Gold]] · [[Education:My-Funds-Portfolio]]")
    p("_Gold unrealized/cost shown FIFO; SET marked from the AI Hub WMA "
      "extract when <26h fresh (·live), else the daily sync book "
      "(·sync: screen-eod/Yahoo .BK marks), else TTB Wealth statement; "
      "KTB/Paotang cash is Apr-2026 vintage._")
    return "\n".join(L) + "\n"


def post(body):
    payload = {"topic": TOPIC, "level": "working", "source": "chat",
               "format": "wikitext", "content": body}
    req = urllib.request.Request(
        API, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except Exception as e:
        print(f"post failed: {e}", file=sys.stderr)
        return {}


def main():
    body = render()
    h = hashlib.sha1(re.sub(r"_generated [^\n]+", "",
                            body).encode()).hexdigest()
    try:
        last = json.loads(STATE.read_text()).get("sha1")
    except Exception:
        last = None
    if h == last:
        print(f"states same ({datetime.now():%Y-%m-%d %H:%M})")
        return
    res = post(body)
    if res:
        STATE.write_text(json.dumps(
            {"sha1": h, "at": datetime.now().isoformat()}) + "\n")
        print(f"posted {TOPIC} <- {res.get('message', res)}")
    else:
        print("post failed — state not updated")


if __name__ == "__main__":
    main()
