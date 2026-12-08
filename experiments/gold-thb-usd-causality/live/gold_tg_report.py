#!/usr/bin/env python3
"""Gold trade topic reporter — DevNestHA intraday market + suggestion card.

Cron every 30min inside the YLG trading window (Mon 06:00-Sat 05:00 ICT).
Live prices via watch.yahoo_last (GC=F, THB=X); daily context via
paper_trade.load(); bias = eval_steps ladder_trend rules (the variant that
won the step-ladder backtest, KNB-2091). Posts a compact plain-text card
to the DevNestHA 'Gold trade' forum topic (thread 287) through the
devnest-tg-relay loopback /send on idc03 (ssh, port 8919).

Position + asks come from ~/gold-eval/gold_position.json (shared with
watch.py / my_gold.py — edit there when orders change in the YLG app).

Run:  .venv/bin/python live/gold_tg_report.py   (from the lab dir)
"""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_trade as pt  # load(), BG_OZ, SPIKE, MED_N, REGIME_*
import watch as w         # yahoo_last(), zone()

ICT = timezone(timedelta(hours=7))
BG_OZ = pt.BG_OZ
POS = w.POS                     # ~/gold-eval/gold_position.json via watch.py
POSITION_BG = POS["position_bg"]
RECENT_BG, RECENT_COST = POS["recent_bg"], POS["recent_cost"]
ASKS = POS["asks"]               # [(usd_per_bg, bg), ...]
FLOOR_THB_BG = POS["floor_thb_bg"]
CLIP_BG = 5.0
BUY_OFFSETS = (0.0, -0.004, -0.008)     # eval_steps BUY_OFFSETS
BUY_W = (0.4, 0.3, 0.3)
SELL_OFFSETS = (0.004, 0.008, 0.012)    # eval_steps SELL_OFFSETS
STALE_H = 3
LAB_STALE_D = 4                   # daily rows older than this -> warn
STATE = Path.home() / "gold-eval" / "gold_tg_report_state.json"
THREAD_ID = 287
PROJECT_ID = "gold-trade"


def bias(row, thb_st) -> str:
    """eval_steps ladder_trend bias on the last completed daily row,
    with live-overlaid hysteresis THB state (med20 +- 0.03 dead band)."""
    thb = row["thb"]
    acc = (row["r5_xau"] <= 0 and thb_st == "below"
           and thb <= pt.REGIME_HI)
    sma = row.get("sma200")
    if acc and sma == sma:                # NaN check; gate skipped if absent
        acc = row["xau"] > sma
    if acc:
        return "ACCUMULATE"
    if (row["r5_xau"] > pt.SPIKE and thb_st == "above"
            and pt.REGIME_LO <= thb <= pt.REGIME_HI):
        return "DISTRIBUTE"
    return "HOLD"


def send_tg(text):
    """POST to devnest-tg-relay /send on idc03 loopback via ssh.

    Explicit message_thread_id wins over project routing in route_send —
    delivery does not depend on the topic registry staying intact."""
    payload = json.dumps({
        "text": text[:3500],
        "message_thread_id": THREAD_ID,
        "project_id": PROJECT_ID,
    })
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             "idc03", "curl -s -m 8 -X POST http://127.0.0.1:8919/send "
             "-H 'Content-Type: application/json' --data-binary @-"],
            input=payload, text=True, timeout=20, capture_output=True)
        # relay answers {"ok": true|false, ...} — ssh/curl succeeding is
        # not delivery; the watchdog's last_ok depends on this check
        try:
            return bool(json.loads(r.stdout or "{}").get("ok"))
        except Exception:
            return '"ok": true' in (r.stdout or "")
    except Exception as e:
        print(f"tg send failed: {e}", file=sys.stderr)
        return False


def gate_lines(row, thb_st) -> str:
    """Show which bias gates pass/fail on the last completed daily row —
    makes HOLD/ACCUMULATE/DISTRIBUTE explainable at a glance."""
    thb = row["thb"]
    hi, lo = pt.REGIME_HI, pt.REGIME_LO
    sma = row.get("sma200")
    acc = [("r5<=0", row["r5_xau"] <= 0), ("thb_st=below", thb_st == "below"),
           (f"thb<={hi}", thb <= hi),
           ("xau>sma200", bool(sma == sma and row["xau"] > sma))]
    dis = [("r5>+3%", row["r5_xau"] > pt.SPIKE), ("thb_st=above", thb_st == "above"),
           (f"{lo}<=thb<={hi}", lo <= thb <= hi)]

    def fmt(conds):
        return " ".join(f"{n}[{'ok' if ok else '--'}]" for n, ok in conds)
    return f"ACC: {fmt(acc)}\nDIS: {fmt(dis)}"


def fmt(x, nd=2):
    return f"{x:,.{nd}f}"


def main():
    now = datetime.now(ICT)
    df = pt.load()
    df["sma200"] = df["xau"].rolling(200).mean()

    today = now.date()
    comp = df[[d.date() < today for d in df.index]]
    if comp.empty:
        print(f"{now:%Y-%m-%d %H:%M} ICT SKIP: no completed daily rows")
        return
    row = comp.iloc[-1]
    xau_sma = row["sma200"]
    xau_vs_sma = (row["xau"] / xau_sma - 1) * 100 if xau_sma == xau_sma else float("nan")
    lab_last = comp.index[-1].date()
    lab_age = (today - lab_last).days

    xau_now, xau_ts = w.yahoo_last("GC=F")
    thb_now, thb_ts = w.yahoo_last("THB=X", "1h", "5d")
    if xau_now is None or thb_now is None:
        print(f"{now:%Y-%m-%d %H:%M} ICT SKIP: feed missing "
              f"xau={xau_now} thb={thb_now}")
        return
    if (now - xau_ts.astimezone(ICT)).total_seconds() > STALE_H * 3600:
        print(f"{now:%Y-%m-%d %H:%M} ICT SKIP: GC=F stale ({xau_ts:%H:%M}Z)")
        return

    med20_live = float(comp["thb"].tail(pt.MED_N).median())
    thb_st = pt.live_thb_state(df, thb_now, med20_live, today)
    b = bias(row, thb_st)

    usd_bg = xau_now * BG_OZ
    thb_bg = xau_now * thb_now * BG_OZ
    r5_live = xau_now / float(comp["xau"].iloc[-5]) - 1 \
        if len(comp) >= 6 else float("nan")
    floor_pct = (thb_bg / FLOOR_THB_BG - 1) * 100
    recent_pnl = RECENT_BG * (usd_bg - RECENT_COST)

    lines = [
        f"[gold] {now:%Y-%m-%d %H:%M} ICT",
        f"XAU ${fmt(xau_now)} | USD/THB {fmt(thb_now)} | "
        f"${fmt(usd_bg, 0)}/BG | THB {fmt(thb_bg, 0)}/BG "
        f"(floor {FLOOR_THB_BG:,}: {floor_pct:+.1f}%)",
        f"r5 {r5_live*100:+.1f}% | bias {b} (thb_st {thb_st or '?'})"
        + (f" | XAU {xau_vs_sma:+.1f}% vs SMA200" if xau_vs_sma == xau_vs_sma else ""),
        gate_lines(row, thb_st),
        f"You: {POSITION_BG:.0f} BG | recent {RECENT_BG:.0f}BG "
        f"@${RECENT_COST:,.0f} -> {recent_pnl:+,.0f} USD "
        f"({(usd_bg/RECENT_COST-1)*100:+.1f}%)",
    ]
    if lab_age > LAB_STALE_D:
        lines.append(f"WARN lab daily stale (last {lab_last}) — "
                     f"bias may be wrong")
    ask_txt = " + ".join(f"{q:.0f}BG@${p:,.0f}" for p, q in ASKS)
    lines.append(f"Asks: {ask_txt} | zone {w.zone(usd_bg)} "
                 f"(<{min(p for p,_ in ASKS):.0f}/mid/{max(p for p,_ in ASKS):.0f})")

    if b == "ACCUMULATE":
        lines.append(f"SUGGEST BUY ladder — {CLIP_BG:.0f} BG clip:")
        for o, wt in zip(BUY_OFFSETS, BUY_W):
            px = usd_bg * (1 + o)
            lines.append(f"  {CLIP_BG*wt:.1f} BG @ ${fmt(px,0)}/BG ({o*100:+.1f}%)")
    elif b == "DISTRIBUTE":
        q = POSITION_BG / 3
        lines.append(f"SUGGEST SELL ladder — thirds of {POSITION_BG:.0f} BG:")
        for o in SELL_OFFSETS:
            px = usd_bg * (1 + o)
            lines.append(f"  {q:.0f} BG @ ${fmt(px,0)}/BG ({o*100:+.1f}%)")
    else:
        lines.append("SUGGEST HOLD — no ladder armed.")

    msg = "\n".join(lines)
    ok = send_tg(msg)
    print(f"{now:%Y-%m-%d %H:%M} ICT bias={b} usd_bg={usd_bg:.0f} "
          f"thb_bg={thb_bg:,.0f} sent={ok}")
    if ok:
        STATE.write_text(json.dumps(
            {"last_ok": now.isoformat(), "bias": b,
             "usd_bg": round(usd_bg, 2)}))
    else:
        print(msg, file=sys.stderr)


if __name__ == "__main__":
    main()
