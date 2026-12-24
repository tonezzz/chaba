#!/usr/bin/env python3
"""My-Gold-Portfolio wiki page updater — adaptive cadence.

Renders Tony's live gold position page (Education:My-Gold-Portfolio via
board-api /lesson upsert) and POSTs ONLY when it matters:

  - tracked state tuple changes  (sell_window / zone / floor / regime /
    r5 bucket / order-zone proximity)  -> event-driven update
  - OR >20h since last write          -> daily price-refresh floor

Runs every 30min from cron alongside watch.py; self-throttles so wiki
revisions only land on meaningful change. No-op runs cost 2 Yahoo
fetches + 1 file read.

State: ~/gold-eval/my_gold_state.json
"""
import hashlib
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_trade as pt
import watch as w
import costbasis as cb

ICT = timezone(timedelta(hours=7))
STATE = Path.home() / "gold-eval/my_gold_state.json"
API = "https://idc03.taila0626a.ts.net:10000/lesson"
TOPIC = "My-Gold-Portfolio"
MAX_AGE_H = 20
POS = w.POS
_repo_trades = Path(__file__).resolve().parent.parent / "trades.jsonl"
TRADES = (_repo_trades if _repo_trades.exists()
          else Path.home() / "gold-eval" / "trades.jsonl")
EVENTS = Path.home() / "gold-eval" / "ylg_email_events.jsonl"
FLOOR_THB_BG = POS["floor_thb_bg"]


def tracked(r5, usd_bg, bias):
    return {
        "sw": "on" if (r5 > pt.SPIKE) else "off",
        "zone": w.zone(usd_bg),
        "bias": bias,
        "r5_bucket": ("spike" if r5 > pt.SPIKE else
                      "neg" if r5 <= 0 else "mid"),
    }


def suggestion(r5, thb, med20, vol5, usd_bg, thb_st):
    """HOLD/SELL/BUY from the OPS-2055 gates (hysteresis THB state).
    Returns (call, reason)."""
    sell = (r5 > pt.SPIKE and thb_st == "above"
            and pt.REGIME_LO <= thb <= pt.REGIME_HI)
    buy = r5 <= 0 and thb_st == "below" and thb <= pt.REGIME_HI
    vol_note = (" vol5 %.2f <1.0 — volume-variant would skip"
                % vol5) if vol5 < 1.0 else ""
    if sell:
        if w.zone(usd_bg) == "below":
            lo_ask = min(p for p, _ in POS["asks"])
            return ("SELL",
                    f"signal ON but price below your asks — they may not "
                    f"fill; consider lowering ${lo_ask:,.0f} or partial "
                    f"market sell." + vol_note)
        return ("SELL",
                "signal ON and price at/above ask zone — expect fills; "
                "convert USD→THB promptly (THB near 52w high)." + vol_note)
    if buy:
        return ("BUY",
                "pullback + cheap-THB zone — as holder: don't sell; add "
                "in clips only if you want more." + vol_note)
    return ("HOLD",
            "no signal — keep asks working, wait for next setup." + vol_note)


def render(now, xau, thb, med20, r5, vol5, usd_bg, xau_thb_bg, st, call,
           why, cb_res=None):
    pos_bg, rec_bg, rec_cost = (POS['position_bg'], POS['recent_bg'],
                                POS['recent_cost'])
    asks = POS['asks']
    hold = (f"* '''{pos_bg:.0f} baht-weight bars (บาททอง, 96.5%)''' — physical, shop/YLG channel"
            if pos_bg is not None else
            "* Position not tracked (no position_bg in gold_position.json)")
    if cb_res:
        hold += ("\n* Cost basis: full ledger below "
                 "(FIFO/LIFO/avg — trades.jsonl)")
    elif rec_bg is not None and rec_cost is not None:
        hold += f"\n* Recent clips: {rec_bg:.0f} BG @ ~${rec_cost:,.0f}/BG cost"
    if (cb_res is None and pos_bg is not None and rec_bg is not None):
        hold += (f"\n* Older ~{pos_bg - rec_bg:.0f} BG: cost basis not in "
                 f"CONFIG — add when known")
    orders = "\n".join(
        f"* SELL {bg:.0f} BG @ ${px:,.0f}/BG (≈${px/pt.BG_OZ:,.0f}/oz XAU)"
        for px, bg in asks) or "* No working orders"
    if pos_bg is not None:
        orders += (f"\n* {pos_bg - sum(bg for _, bg in asks):.0f} BG "
                   f"uncommitted — strategy decides the rest")
    cb_sec = ""
    if cb_res:
        rows = "\n".join(
            f"|-\n| {m.upper():5} || {v['realized']:+,.0f} "
            f"|| ${v['cost']:,.0f} ({v['remaining_bg']:.0f} BG) "
            f"|| ${v['avg_cost']:,.0f} "
            f"|| {v['unrealized']:+,.0f}"
            for m, v in cb_res.items())
        cb_sec = f"""
== Cost basis — FIFO / LIFO / average ==

Ledger: trades.jsonl (YLG monthly statements) + ylg_email_events.jsonl (order confirmations, auto-synced). {len(cb_res)} methods, same fills.

{{| class="wikitable"
|-
! Method !! Realized USD !! Remaining cost !! Avg $/BG !! Unrealized @{usd_bg:,.0f}
{rows}
|}}
"""
    return f"""= My Gold — Tony's position tracker =

Live state of Tony's Thai gold holdings (96.5% baht-weight bars).
AUTO-UPDATED by my_gold.py (tony-dell) — do not hand-edit.

''Last updated: {now:%Y-%m-%d %H:%M} ICT · adaptive: on state change + daily floor''

== 🎯 Suggestion: {call} ==

{why}

== Holdings ==

{hold}
{cb_sec}
== Open orders (working) ==
{orders}

== Market snapshot ==

* XAU/USD ${xau:,.1f} | USD/THB {thb:.2f} (med20 {med20:.3f})
* Parity: ~${usd_bg:,.0f}/BG | XAU-THB ฿{xau_thb_bg:,.0f}/BG
  (GATA floor ฿{FLOOR_THB_BG:,.0f} → {(xau_thb_bg/FLOOR_THB_BG-1)*100:+.2f}%)
* r5_xau {r5*100:+.1f}% | vol5 {f"{vol5:.2f}" if vol5 == vol5 else "n/a"} | USD/BG zone: {st['zone']}
  | THB hysteresis state: {st['thb_state'] or 'unset'}

== Strategy state ==

* Sell window: '''{"ON" if st["sw"] == "on" else "OFF"}'''
  (r5 {'>+3%' if r5 > pt.SPIKE else '≤+3%'},
  THB state {st['thb_state'] or '?'}, regime {st['regime']})
* Bias bucket: {st['bias']} | order zone: {st['zone']}
* Conversion rule: USD→THB within 21d of any sale
  (post-spike drift −1.51%/90d)

== Update policy ==

Adaptive: re-filed when sell-window / order-zone / regime state flips
or daily (~20h) for price refresh. my_gold.py on tony-dell, cron */30.
"""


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
    now = datetime.now(ICT)
    df = pt.load()
    comp_t = df["thb"][[d.date() < now.date() for d in df.index]]
    comp_x = df["xau"][[d.date() < now.date() for d in df.index]]

    xau, _ = w.yahoo_last("GC=F")
    thb, _ = w.yahoo_last("THB=X", "1h", "5d")
    if xau is None or thb is None:
        print(f"{now:%H:%M} SKIP feeds xau={xau} thb={thb}")
        return

    med20 = float(comp_t.tail(pt.MED_N).median())
    r5 = xau / float(comp_x.iloc[-5]) - 1 if len(comp_x) >= 6 \
        else float("nan")
    usd_bg = xau * pt.BG_OZ
    xau_thb_bg = xau * thb * pt.BG_OZ
    vol5 = float(df["vol5"].iloc[-1]) if "vol5" in df else float("nan")

    # hysteresis THB-vs-med20 state — the gate, not the raw comparison
    thb_st = pt.live_thb_state(df, thb, med20, now.date())
    sw_on = bool(r5 > pt.SPIKE and thb_st == "above"
                 and thb <= pt.REGIME_HI)
    call, why = suggestion(r5, thb, med20, vol5, usd_bg, thb_st)
    buy_on = bool(r5 <= 0 and thb_st == "below" and thb <= pt.REGIME_HI)
    bias = ("SELL" if sw_on else "BUY" if buy_on else "HOLD")
    st = tracked(r5, usd_bg, bias)
    st["sw"] = "on" if sw_on else "off"
    st["thb_state"] = thb_st
    st["thb_vs_med"] = "above" if thb > med20 else "below"
    st["regime"] = ("weak" if thb > pt.REGIME_HI else
                    "strong" if thb < pt.REGIME_LO else "neutral")
    st["floor"] = "above" if xau_thb_bg >= FLOOR_THB_BG else "below"

    cb_res = (cb.compute(TRADES, usd_bg,
                         extra_paths=(EVENTS,) if EVENTS.exists() else ())
              if TRADES.exists() else None)
    if cb_res:
        st["cb"] = "|".join(
            f"{m}:{v['remaining_bg']:.0f}/{v['realized']:.0f}"
            for m, v in cb_res.items())

    body = render(now, xau, thb, med20, r5, vol5, usd_bg, xau_thb_bg,
                  st, call, why, cb_res)
    h = hashlib.sha1(body.encode()).hexdigest()[:12]

    prev = {}
    if STATE.exists():
        prev = json.loads(STATE.read_text())
    changed = prev.get("states") != st
    stale = (now - datetime.fromisoformat(prev["ts"])
             ).total_seconds() > MAX_AGE_H * 3600 if prev.get("ts") else True

    if changed or stale or not prev:
        res = post(body)
        print(f"{now:%Y-%m-%d %H:%M} ICT {'WROTE' if res.get('ok') or res.get('slug') else 'post?'} "
              f"hash={h} changed={changed} stale={stale} -> {str(res)[:120]}")
    else:
        print(f"{now:%H:%M} ICT skip hash={h} (states same, fresh)")

    STATE.write_text(json.dumps({
        "ts": now.isoformat(), "hash": h, "states": st}))


if __name__ == "__main__":
    main()
