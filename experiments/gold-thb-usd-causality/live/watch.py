#!/usr/bin/env python3
"""Intraday gold/THB watcher — TG alerts on signal-state transitions.

Cron every 30min. Fetches live GC=F + THB=X (Yahoo), overlays on lab daily
series, posts via @ChabaGoldBot group when gold-tg-bot.env creds exist
(OPS-2107), else Tony's Ada DM via ada-tg-relay :8911 (ssh idc03 loopback)
— ONLY when a tracked state flips, no heartbeat spam.

Tracked states:
  sell_window : r5_xau > +3% AND thb > med20 AND thb <= 34.85  (sell gate)
  orders      : USD/BG parity vs Tony's asks in gold_position.json
                zones: below (lowest ask) | mid | above (highest ask)
  floor       : XAU-THB/BG vs GATA floor 60,750
  regime      : USD/THB vs 34.85 (weak-baht) / 30.90 (strong-baht)
  usd_convert : held sell-proceeds USD -> convert window opens when
                USD/THB > med20 + dead band (OPS-2049, 21d deadline)
  usd_deadline: earliest 21d conversion deadline within 3 days

State: ~/gold-eval/watch_state.json   Run log: stdout -> watch_cron.log
"""
import json
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_trade as pt  # load(), BG_OZ, SPIKE, MED_N, REGIME_*
import tg_send             # gold-bot direct API / relay fallback

ICT = timezone(timedelta(hours=7))
STATE = Path.home() / "gold-eval/watch_state.json"
POS_PATH = Path.home() / "gold-eval/gold_position.json"
BG_OZ = pt.BG_OZ
SPIKE, MED_N = pt.SPIKE, pt.MED_N
STALE_H = 3
UA = {"User-Agent": "Mozilla/5.0"}


def _opt_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_pos():
    """Tony's gold position + resting orders — single source is
    ~/gold-eval/gold_position.json (edit there when orders change).
    Values the file does not carry stay None / [] so every surface can
    hide them instead of inventing a position or phantom asks."""
    try:
        pos = json.loads(POS_PATH.read_text())
    except Exception:
        pos = {}
    return {
        "position_bg": _opt_float(pos.get("position_bg")),
        "recent_bg": _opt_float(pos.get("recent_bg")),
        "recent_cost": _opt_float(pos.get("recent_cost_usd_bg")),
        "asks": [(float(a["px"]), float(a.get("bg", 0)))
                 for a in (pos.get("asks") or [])],
        "usd_lots": [{"usd": float(l["usd"]), "at": str(l["at"])}
                     for l in (pos.get("usd_lots") or [])
                     if l.get("usd") and l.get("at")],
        "floor_thb_bg": float(pos.get("floor_thb_bg", 60750.0)),
    }


POS = load_pos()
FLOOR_THB_BG = POS["floor_thb_bg"]


def yahoo_last_ex(symbol, interval="5m", rng="1d"):
    """Return (last_close, last_bar_utc_dt, from_bars) or (None, None, None).

    from_bars=False means the range had no bars (market closed, weekend or
    holiday) and the value is the last known quote from the chart meta.
    """
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(symbol)}?interval={interval}&range={rng}")
    try:
        with urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=15) as r:
            d = json.loads(r.read())
        res = (d.get("chart") or {}).get("result") or []
        if not res:
            return None, None, None
        r0 = res[0]
        q = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
        ts, closes = r0.get("timestamp") or [], q.get("close") or []
        for i in range(len(ts) - 1, -1, -1):
            if i < len(closes) and closes[i] is not None:
                dt = datetime.fromtimestamp(ts[i], timezone.utc)
                return float(closes[i]), dt, True
        # no bars in range: closed market -> last known quote from meta
        meta = r0.get("meta") or {}
        px, t = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
        if px is not None and t is not None:
            return (float(px),
                    datetime.fromtimestamp(t, timezone.utc), False)
    except Exception as e:
        print(f"yahoo {symbol} failed: {e}", file=sys.stderr)
    return None, None, None


def yahoo_last(symbol, interval="5m", rng="1d"):
    """Return (last_close, last_bar_utc_dt) or (None, None)."""
    px, dt, _ = yahoo_last_ex(symbol, interval, rng)
    return px, dt


def send_tg(text):
    """Gold alerts -> @ChabaGoldBot group when creds exist (OPS-2107),
    else Tony's Ada DM via ada-tg-relay :8911. A gold-bot failure falls
    back to the DM so a bot outage never silences a zone-cross."""
    resp = tg_send.send_gold_bot(text)
    if resp is not None and resp.get("ok"):
        return True
    payload = json.dumps({"text": text[:3500]})
    try:
        subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             "idc03", "curl -s -m 8 -X POST http://127.0.0.1:8911/send "
             "-H 'Content-Type: application/json' --data-binary @-"],
            input=payload, text=True, timeout=20,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as e:
        print(f"tg send failed: {e}", file=sys.stderr)
        return False


def zone(usd_bg):
    pxs = sorted(p for p, _ in POS["asks"])
    if not pxs:
        return "unknown"
    if usd_bg < pxs[0]:
        return "below"
    if usd_bg <= pxs[-1]:
        return "mid"
    return "above"


def main():
    now = datetime.now(ICT)
    df = pt.load()
    xau_d, thb_d = df["xau"], df["thb"]

    today = now.date()
    # drop any daily row dated today-or-later (partial bar); live price = today
    comp_x = xau_d[[d.date() < today for d in xau_d.index]]
    comp_t = thb_d[[d.date() < today for d in thb_d.index]]

    xau_now, xau_ts, xau_bars = yahoo_last_ex("GC=F")
    thb_now, thb_ts = yahoo_last("THB=X", "1h", "5d")
    if xau_now is None or thb_now is None:
        print(f"{now:%Y-%m-%d %H:%M} ICT SKIP: feed missing xau={xau_now} thb={thb_now}")
        return
    if xau_bars and \
            (now - xau_ts.astimezone(ICT)).total_seconds() > STALE_H * 3600:
        print(f"{now:%Y-%m-%d %H:%M} ICT SKIP: GC=F stale ({xau_ts:%H:%M}Z)")
        return

    # metrics
    med20 = float(comp_t.tail(MED_N).median())
    r5 = xau_now / float(comp_x.iloc[-5]) - 1 if len(comp_x) >= 6 else float("nan")
    xau_thb_bg = xau_now * thb_now * BG_OZ
    usd_bg = xau_now * BG_OZ
    thb_st = pt.live_thb_state(df, thb_now, med20, today)
    sell_win = bool(r5 > SPIKE and thb_st == "above"
                    and thb_now <= pt.REGIME_HI)

    st = {}
    if STATE.exists():
        st = json.loads(STATE.read_text())
    armed = bool(st.get("armed"))

    alerts = []
    prev = st.get("state", {})

    # sell window transition
    cur_sw = "on" if sell_win else "off"
    if prev.get("sell_window") is not None and prev["sell_window"] != cur_sw:
        alerts.append(
            f"SELL-WINDOW {'OPEN — strategy says sell into strength'
                          if sell_win else 'CLOSED'}")
    # order zone transition
    cur_z = zone(usd_bg)
    if prev.get("zone") is not None and prev["zone"] != cur_z:
        asks_txt = "/".join(f"${p:,.0f}" for p, _ in POS["asks"])
        alerts.append(
            f"USD/BG ${usd_bg:,.0f} crossed into '{cur_z}' zone "
            f"(asks {asks_txt})")
    # GATA floor cross
    cur_fl = "above" if xau_thb_bg >= FLOOR_THB_BG else "below"
    if prev.get("floor") is not None and prev["floor"] != cur_fl:
        alerts.append(
            f"XAU-THB/BG {xau_thb_bg:,.0f} crossed GATA floor 60,750")
    # THB regime cross
    cur_rg = ("weak" if thb_now > pt.REGIME_HI
              else "strong" if thb_now < pt.REGIME_LO else "neutral")
    if prev.get("regime") is not None and prev["regime"] != cur_rg:
        alerts.append(f"USD/THB {thb_now:.2f} regime -> {cur_rg}")

    # USD leg from gold sells (OPS-2049: convert USD->THB within 21d).
    # Window opens when USD/THB is above med20+dead-band (hysteresis),
    # i.e. baht weak = more THB per USD.
    usd_lots = POS["usd_lots"]
    usd_total = sum(l["usd"] for l in usd_lots)
    days_left = None
    cur_uc, cur_ud = "na", "na"
    if usd_lots:
        due = min(datetime.strptime(l["at"], "%Y-%m-%d").date()
                  for l in usd_lots) + timedelta(days=21)
        days_left = (due - today).days
        cur_uc = "on" if thb_st == "above" else "off"
        cur_ud = "due" if days_left <= 3 else "ok"
        if prev.get("usd_convert") not in (None, "na") \
                and prev["usd_convert"] != cur_uc:
            alerts.append(
                (f"USD-CONVERT window OPEN (USD/THB {thb_now:.2f} > "
                 f"med20+buf {med20 + pt.HYST_BUF:.2f}) — convert "
                 f"${usd_total:,.0f} USD->THB, {days_left}d to deadline")
                if cur_uc == "on" else
                f"USD-CONVERT window CLOSED (USD/THB {thb_now:.2f} back "
                f"below median+buf) — {days_left}d to deadline")
        if prev.get("usd_deadline") not in (None, "na") \
                and prev["usd_deadline"] != cur_ud and cur_ud == "due":
            alerts.append(f"USD-CONVERT deadline near: {days_left}d left "
                          f"for ${usd_total:,.0f} held USD")

    vol5 = float(df["vol5"].iloc[-1]) if "vol5" in df else float("nan")
    snap = (f"XAU ${xau_now:,.1f} | USD/THB {thb_now:.2f} (med20 {med20:.3f}"
            f" st={thb_st})"
            f" | XAU-THB ฿{xau_thb_bg:,.0f}/BG | USD/BG ${usd_bg:,.0f}"
            f" | r5 {r5*100:+.1f}% vol5 {vol5:.2f}")

    if not armed:
        msg = ("GOLD WATCH armed — 30min checks, alerts on state changes only.\n"
               + snap)
        send_tg(msg)
        print(f"{now:%Y-%m-%d %H:%M} ICT ARMED {snap}")
    elif alerts:
        msg = "GOLD WATCH alert:\n" + "\n".join("- " + a for a in alerts) + \
              "\n" + snap
        send_tg(msg)
        print(f"{now:%Y-%m-%d %H:%M} ICT ALERT {'; '.join(alerts)} | {snap}")
    else:
        print(f"{now:%Y-%m-%d %H:%M} ICT ok sell={cur_sw} zone={cur_z} "
              f"floor={cur_fl} rg={cur_rg} usd={cur_uc}/{cur_ud} | {snap}")

    STATE.write_text(json.dumps({
        "armed": True,
        "state": {"sell_window": cur_sw, "zone": cur_z, "floor": cur_fl,
                  "regime": cur_rg, "usd_convert": cur_uc,
                  "usd_deadline": cur_ud},
        "ts": now.isoformat(), "snap": snap}))


if __name__ == "__main__":
    main()
