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

STATE = mp.BANK / "portfolio_digest_state.json"
HISTORY = mp.BANK / "portfolio_history.jsonl"
CHART = mp.BANK / "portfolio_chart.png"
WIKI = ("https://wiki.h3.gizmo-thailand.com/index.php"
        "?title=Education%3AMy-Portfolio")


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
        L.append(f"Gold {g['bg']:,.2f} BG — "
                 f"{baht(g.get('value_thb'))}"
                 f"{delta(g.get('value_thb') or 0, pv.get('gold'))}")
    for f in sorted(funds):
        d = funds[f]
        L.append(f"{f} — {baht(d.get('value'))}"
                 f"{delta(d.get('value') or 0, pv.get('fund:' + f))}")
    for s in snap.get("securities") or []:
        mark_tag = ("·live" if s.get("live_marks")
                    else "·sync" if s.get("mark_src") else "")
        L.append(f"{s.get('broker', 'Broker')} SET{mark_tag} — "
                 f"{baht(s.get('value_thb'))}"
                 f"{delta(s.get('value_thb') or 0, pv.get('sec:' + str(s.get('acct'))))}")
    nc = snap.get("net_cash_thb")
    if nc is not None:
        L.append(f"Cash+wallets — {baht(nc)}"
                 f"{delta(nc, pv.get('net_cash'))}")
    unr = []
    if g and g.get("unreal_thb") is not None:
        unr.append(f"gold {g['unreal_thb']:+,.0f}")
    fu = sum(d.get("unrealized") or 0 for d in funds.values())
    if funds:
        unr.append(f"funds {fu:+,.0f}")
    if unr:
        L.append(f"Unrealized {' · '.join(unr)} ฿")
    if eb:
        L.append(f"Realized +{eb.get('redemption_realized', 0):,.0f} ฿ "
                 f"(fund redemptions) · gold FIFO "
                 f"{(g or {}).get('realized_thb', {}).get('fifo', 0):+,.0f} ฿")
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
                "at": datetime.now().isoformat(), **values}) + "\n")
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
