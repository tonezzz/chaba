#!/usr/bin/env python3
"""Portfolio morning digest — Telegram summary (job portfolio-morning-digest).

Reads the same snapshot() as my_portfolio.py, formats a compact message,
sends via gold-thb-usd-causality/live/tg_send.py (@ChabaGoldBot ->
ChabaGold group, devnest relay :8919 fallback), and stores the snapshot
in ~/bank-harvest/portfolio_digest_state.json so tomorrow's run can show
day-over-day deltas.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import my_portfolio as mp  # noqa: E402

# Freshness badges use the /publish schema vocabulary (card
# tg-report-event-schema-freshness): ·live / ·EOD / ·stmt <month> /
# ·NAV <date> / ·wk / ·qtr. publication.py is pure/standalone — safe
# to import for its freshness_badge() renderer.
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]
                           / "scripts" / "board"))
    import publication as _pub  # noqa: E402
except Exception:  # badge degrades to the raw kind tag
    _pub = None

STATE = mp.BANK / "portfolio_digest_state.json"
HISTORY = mp.BANK / "portfolio_history.jsonl"
CHART = mp.BANK / "portfolio_chart.png"
WIKI = ("https://wiki.h3.gizmo-thailand.com/index.php"
        "?title=Education%3AMy-Portfolio")


def badge(kind, as_of=None):
    """Schema freshness badge for one digest line, e.g. '·NAV
    2026-12-29' / '·stmt Nov' / '·live'."""
    if _pub is None:
        return {"live": "·live", "eod": "·EOD", "stmt": "·stmt",
                "nav": "·NAV", "weekly": "·wk",
                "quarterly": "·qtr"}.get(kind, "")
    return _pub.freshness_badge({"kind": kind, "as_of": as_of})


def _fund_badge(d):
    """KAsset fund mark freshness: daily published NAV when the
    kasset-nav overlay landed (mark_date), else the statement
    month-end figure (month is YYYYMM)."""
    if d.get("mark_date"):
        return badge("nav", d["mark_date"])
    mo = str(d.get("month") or "")
    as_of = f"{mo[:4]}-{mo[4:6]}-01" if len(mo) == 6 else None
    return badge("stmt", as_of)


def _sec_badge(s):
    """SET security mark freshness — schema vocabulary (was
    ·live/·sync inline tags): WMA feed live, daily sync book EOD,
    statement-only marks stmt."""
    if s.get("live_marks"):
        return badge("live")
    if s.get("mark_src"):
        return badge("eod")
    return badge("stmt")


def freshness_summary(snap):
    """Structured freshness map for the history record — promotes the
    inline tags to a schema-shaped field downstream consumers can
    read without parsing text."""
    secs = snap.get("securities") or []
    sec_kinds = sorted({_sec_kind(s) for s in secs} or {"none"})
    fund_kinds = sorted({_fund_kind(d) for d in snap.get("funds", {})
                         .values()} or {"none"})
    return {"gold": "live" if snap.get("gold") else "none",
            "funds": "+".join(fund_kinds),
            "securities": "+".join(sec_kinds),
            "cash": "stmt" if snap.get("cash") else "none"}


def _sec_kind(s):
    if s.get("live_marks"):
        return "live"
    if s.get("mark_src"):
        return "eod"
    return "stmt"


def _fund_kind(d):
    return "nav" if d.get("mark_date") else "stmt"


def delta(now, prev):
    """' (-0.8%)' vs previous digest, or '' when flat/missing."""
    if not prev:
        return ""
    d = (now - prev) / prev * 100
    return f" ({d:+.1f}%)" if abs(d) >= 0.05 else ""


def baht(v):
    return f"฿{v:,.0f}" if isinstance(v, (int, float)) else "n/a"


def build(snap, prev_values):
    g, funds, eb = snap["gold"], snap["funds"], snap["era_b"]
    pv = prev_values or {}
    nw = snap.get("net_worth_thb")
    head = (f"Portfolio {datetime.now():%H:%M} ICT — "
            f"{baht(nw)} net worth" if nw is not None else
            f"Portfolio {datetime.now():%H:%M} ICT — "
            f"{baht(snap['total_value_thb'])} investments")
    L = [head + (f" (cost {baht(snap['total_cost_thb'])})"
                 if nw is not None else "")]
    if g:
        # gold watch_state snap is the live gold-watch feed (<=30min)
        gb = badge("live")
        L.append(f"Gold {g['bg']:,.2f} BG — "
                 f"{baht(g.get('value_thb'))}"
                 f"{delta(g.get('value_thb') or 0, pv.get('gold'))}"
                 + (f" {gb}" if gb else ""))
    for f in sorted(funds):
        d = funds[f]
        fb = _fund_badge(d)
        L.append(f"{f} — {baht(d.get('value'))}"
                 f"{delta(d.get('value') or 0, pv.get('fund:' + f))}"
                 + (f" {fb}" if fb else ""))
    for s in snap.get("securities") or []:
        sb = _sec_badge(s)
        L.append(f"{s.get('broker', 'Broker')} SET — "
                 f"{baht(s.get('value_thb'))}"
                 f"{delta(s.get('value_thb') or 0, pv.get('sec:' + str(s.get('acct'))))}"
                 + (f" {sb}" if sb else ""))
    nc = snap.get("net_cash_thb")
    if nc is not None:
        # cash/wallet balances are statement-granular (mixed vintages)
        cb = badge("stmt")
        L.append(f"Cash+wallets — {baht(nc)}"
                 f"{delta(nc, pv.get('net_cash'))}"
                 + (f" {cb}" if cb else ""))
    unr = []
    if g and g.get("unreal_thb") is not None:
        gb2 = badge("live")
        unr.append(f"gold {g['unreal_thb']:+,.0f}"
                   + (f" {gb2}" if gb2 else ""))
    fu = sum(d.get("unrealized") or 0 for d in funds.values())
    if funds:
        # funds carry per-fund freshness — tag the roll-up only when
        # every leg shares one kind (mixed -> leave untagged rather
        # than lie)
        fk = {_fund_kind(d) for d in funds.values()}
        fb2 = badge("nav") if fk == {"nav"} else \
            badge("stmt") if fk == {"stmt"} else ""
        unr.append(f"funds {fu:+,.0f}"
                   + (f" {fb2}" if fb2 else ""))
    if unr:
        L.append(f"Unrealized {' · '.join(unr)} ฿")
    if eb:
        # realized P&L is statement-grade closed-position accounting
        sb3 = badge("stmt")
        L.append(f"Realized +{eb.get('redemption_realized', 0):,.0f} ฿ "
                 f"(fund redemptions) · gold FIFO "
                 f"{(g or {}).get('realized_thb', {}).get('fifo', 0):+,.0f} ฿"
                 + (f" {sb3}" if sb3 else ""))
    L.append(WIKI)
    return "\n".join(L)


def main():
    snap = mp.snapshot()
    try:
        prev = json.loads(STATE.read_text())
        prev_values = prev.get("values") or {}
    except Exception:
        prev_values = {}
    values = {"total": snap["total_value_thb"],
              "gold": snap["gold_value_thb"],
              "funds": snap["fund_value_thb"],
              "net_cash": snap.get("net_cash_thb"),
              "net_worth": snap.get("net_worth_thb")}
    for f, d in snap["funds"].items():
        values["fund:" + f] = d.get("value") or 0
    for s in snap.get("securities") or []:
        values["sec:" + str(s.get("acct"))] = s.get("value_thb") or 0
    text = build(snap, prev_values)
    print(text)

    sys.path.insert(0, str(mp.GOLD_DIR / "live"))
    import tg_send
    resp = tg_send.send_gold_bot(text)
    if resp is None:
        resp = tg_send.send_relay(8919, text, project_id="portfolio")
    ok = bool(resp and resp.get("ok"))
    print(f"tg send: {resp}")
    # history + chart are best-effort: a render failure must not kill
    # the digest or its day-over-day state.
    try:
        with HISTORY.open("a") as f:
            f.write(json.dumps({
                "at": datetime.now().isoformat(), **values,
                "freshness": freshness_summary(snap)}) + "\n")
    except OSError as e:
        print(f"history append failed: {e}", file=sys.stderr)
    try:
        import portfolio_chart
        hist = portfolio_chart.load_history()
        snap["generated"] = snap["generated"].isoformat()
        png = portfolio_chart.render(snap, hist, CHART)
        photo = tg_send.send_gold_bot_photo(
            png, caption=f"Portfolio {datetime.now():%Y-%m-%d} — "
                         f"allocation + NW trend")
        print(f"chart: {png} tg photo: {photo}")
    except Exception as e:
        print(f"chart/photo failed (non-fatal): {e}", file=sys.stderr)
    if ok:
        STATE.write_text(json.dumps(
            {"at": datetime.now().isoformat(), "values": values}) + "\n")
    else:
        print("digest NOT sent — state not updated", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
