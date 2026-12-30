#!/usr/bin/env python3
"""Gold trade reporter — intraday market + suggestion card.

Runs every 30min; live prices via watch.yahoo_last (GC=F, THB=X); daily
context via paper_trade.load(); bias = eval_steps ladder_trend rules with
live-overlaid hysteresis THB state (the variant that won the step-ladder
backtest, KNB-2091/OPS-2055).

Transport (OPS-2107): posts to the dedicated @ChabaGoldBot 'ChabaGold'
group via direct Bot API when ~/.config/secrets/gold-tg-bot.env exists;
until then falls back to the DevNestHA 'Gold trade' forum topic (thread
287) through devnest-tg-relay /send on idc03 (ssh, port 8919). Edit-in-
place: an unchanged change-signature edits the previous card instead of
posting a new one, so the surface accumulates one card per meaningful
change, not one per tick.

Position + asks come from ~/gold-eval/gold_position.json (shared with
watch.py / my_gold.py — edit there when orders change in the YLG app).

Run:  .venv/bin/python live/gold_tg_report.py   (from the lab dir)
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_trade as pt  # load(), BG_OZ, SPIKE, MED_N, REGIME_*
import tg_send             # gold-bot direct API / relay fallback
import watch as w         # yahoo_last(), zone()

ICT = timezone(timedelta(hours=7))
BG_OZ = pt.BG_OZ
POS = w.POS                     # ~/gold-eval/gold_position.json via watch.py
POSITION_BG = POS["position_bg"]
RECENT_BG, RECENT_COST = POS["recent_bg"], POS["recent_cost"]
ASKS = POS["asks"]               # [(usd_per_bg, bg), ...]
USD_LOTS = POS["usd_lots"]        # [{"usd", "at"}, ...] held sell proceeds
FLOOR_THB_BG = POS["floor_thb_bg"]

# OPS-2420: informational jump-hazard line — latest abs2/h5 row per leg.
# lr/evt/ens3 = score_h5 / score_evt_h5 / score_ens3_h5 percentiles;
# e=score_ext_h5, x=score_ensx_h5 appended (BEN-2588: evt saturates so
# ext is the discriminating component; ensx=max(evt,ext) is the
# regime-gate input). Older CSVs without ext/ensx fall back to 3-tuple.
# evt percentile saturates at 1.0 in persistent high-vol regimes, so
# p_evt_h5 (raw exceedance prob) is appended when it pins >=0.995.
# Informational only: NOT part of the change signature — hazard flips
# alone never trigger a re-post.
HAZARD_DIR = Path(__file__).resolve().parent.parent / "data"
HAZARD_FILES = {"U": "jump_hazard_abs2.csv",
                "THB": "jump_hazard_thb_abs2.csv"}
HAZARD_STALE_D = 2


def _tail_row(path: Path) -> dict | None:
    """Last CSV row as dict — header line + tail-seek (files ~9k rows)."""
    try:
        with path.open() as f:
            header = f.readline().strip().split(",")
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            lines = f.read().strip().splitlines()
        if not lines:
            return None
        return dict(zip(header, lines[-1].split(",")))
    except Exception:
        return None


def hazard_line(today) -> str | None:
    parts, sat = [], []
    for leg, fn in HAZARD_FILES.items():
        row = _tail_row(HAZARD_DIR / fn)
        if not row:
            parts.append(f"{leg} n/a")
            continue
        try:
            age = (today - datetime.strptime(
                row.get("date", ""), "%Y-%m-%d").date()).days
        except Exception:
            age = 999
        if age > HAZARD_STALE_D:
            parts.append(f"{leg} stale")
            continue
        try:
            lr = float(row["score_h5"])
            evt = float(row["score_evt_h5"])
            ens = float(row["score_ens3_h5"])
        except (KeyError, TypeError, ValueError):
            parts.append(f"{leg} n/a")
            continue
        seg = f"{leg} {lr:.2f}/{evt:.2f}/{ens:.2f}"
        try:
            seg += (f" e{float(row['score_ext_h5']):.2f}"
                    f" x{float(row['score_ensx_h5']):.2f}")
        except (KeyError, TypeError, ValueError):
            pass
        parts.append(seg)
        if evt >= 0.995:
            try:
                sat.append(f"{leg} p_evt "
                           f"{float(row['p_evt_h5']):.3f}")
            except (KeyError, TypeError, ValueError):
                pass
    if not parts:
        return None
    line = ("hz abs2/h5 lr/evt/ens3 e=ext x=ensx "
            + " | ".join(parts))
    if sat:
        line += " (evt pinned — " + ", ".join(sat) + ")"
    return line
CLIP_BG = 5.0
BUY_OFFSETS = (0.0, -0.004, -0.008)     # eval_steps BUY_OFFSETS
BUY_W = (0.4, 0.3, 0.3)
SELL_OFFSETS = (0.004, 0.008, 0.012)    # eval_steps SELL_OFFSETS
STALE_H = 3
LAB_STALE_D = 4                   # daily rows older than this -> warn
STATE = Path.home() / "gold-eval" / "gold_tg_report_state.json"
THREAD_ID = 287                   # DevNestHA fallback topic
PROJECT_ID = "gold-trade"
RELAY_PORT = 8919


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


def _gates(row, thb_st):
    """ACC/DIS gate pass-fail on the last completed daily row — shared by
    the display lines and the change signature."""
    thb = row["thb"]
    hi, lo = pt.REGIME_HI, pt.REGIME_LO
    sma = row.get("sma200")
    acc = [("r5<=0", bool(row["r5_xau"] <= 0)),
           ("thb_st=below", thb_st == "below"),
           (f"thb<={hi}", bool(thb <= hi)),
           ("xau>sma200", bool(sma == sma and row["xau"] > sma))]
    dis = [("r5>+3%", bool(row["r5_xau"] > pt.SPIKE)),
           ("thb_st=above", thb_st == "above"),
           (f"{lo}<=thb<={hi}", bool(lo <= thb <= hi))]
    return acc, dis


def gate_lines(row, thb_st) -> str:
    """Show which bias gates pass/fail — makes HOLD/ACCUMULATE/
    DISTRIBUTE explainable at a glance."""
    acc, dis = _gates(row, thb_st)

    def fmt(conds):
        return " ".join(f"{n}[{'ok' if ok else '--'}]" for n, ok in conds)
    return f"ACC: {fmt(acc)}\nDIS: {fmt(dis)}"


def conf_label(conds):
    """Confidence of a signal side from its gate list: HIGH when every
    gate passes, MED at half or more, LOW otherwise."""
    n_ok, n = sum(1 for _, ok in conds if ok), len(conds)
    ratio = n_ok / n if n else 0.0
    return ("HIGH" if ratio >= 1.0 else "MED" if ratio >= 0.5 else "LOW",
            n_ok, n)


def send_tg(text, edit_message_id=None, thread_id=None):
    """Gold-bot direct API when creds exist, else devnest relay :8919.
    thread_id routes NEW posts into the ChabaGold 'market' forum topic
    (edits ignore it — message_ids are chat-unique). Returns the
    normalized {ok, message_id} dict, or None on transport failure."""
    resp = tg_send.send_gold_bot(text, edit_message_id=edit_message_id,
                                 thread_id=thread_id)
    if resp is not None:
        return resp
    return tg_send.send_relay(
        RELAY_PORT, text, thread_id=THREAD_ID, project_id=PROJECT_ID,
        edit_message_id=edit_message_id)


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
    xau_5ago = float(comp["xau"].iloc[-5]) if len(comp) >= 6 else None
    r5_live = xau_now / xau_5ago - 1 if xau_5ago else float("nan")
    floor_pct = (thb_bg / FLOOR_THB_BG - 1) * 100
    recent_pnl = (RECENT_BG * (usd_bg - RECENT_COST)
                  if RECENT_BG is not None and RECENT_COST is not None
                  else None)
    zone_ = w.zone(usd_bg)
    lab_stale = lab_age > LAB_STALE_D

    # change signature: bias + hysteresis state + gate pattern + zone +
    # floor side + stale flag. Price drift alone does NOT post — it edits
    # the live card.
    acc_g, dis_g = _gates(row, thb_st)
    sig = json.dumps([b, thb_st, [ok for _, ok in acc_g],
                      [ok for _, ok in dis_g], zone_,
                      "above" if thb_bg >= FLOOR_THB_BG else "below",
                      lab_stale])
    prev = {}
    if STATE.exists():
        try:
            prev = json.loads(STATE.read_text())
        except Exception:
            prev = {}
    edit_id = prev.get("message_id") if prev.get("signature") == sig \
        else None
    # market consolidation: the pinned card lives in the ChabaGold
    # 'market' topic once Topics are enabled. A topic binding that
    # differs from the state's means the card predates it — re-post
    # into the topic and best-effort delete the stale main-chat copy
    # so no frozen duplicate lingers.
    topic = tg_send.market_thread_id()
    if topic != prev.get("topic") and prev.get("message_id"):
        if topic is not None:
            tg_send.delete_gold_bot_message(prev["message_id"])
        edit_id = None

    # Freshness labels (card tg-report-event-schema-freshness): the card
    # overlays live yahoo prices on EOD daily rows — every figure group
    # says which it is: ·live (intraday feed, <=STALE_H) / ·EOD (last
    # completed daily row, bias gates, med20, SMA200, hazard, lab).
    LIVE = "·live"
    EOD = "·EOD"
    lines = [
        f"[gold] {now:%Y-%m-%d %H:%M} ICT",
        f"src: px/usd_bg/thb_bg/r5/thb_st {LIVE} | "
        f"gates/med20/SMA200/hz/lab {EOD}",
        f"XAU ${fmt(xau_now)} | USD/THB {fmt(thb_now)} | "
        f"${fmt(usd_bg, 0)}/BG | THB {fmt(thb_bg, 0)}/BG "
        f"(floor {FLOOR_THB_BG:,}: {floor_pct:+.1f}%) {LIVE}",
        f"r5 {r5_live*100:+.1f}% {LIVE} | bias {b} "
        f"(thb_st {thb_st or '?'} {LIVE}, gates {EOD})"
        + (f" | XAU {xau_vs_sma:+.1f}% vs SMA200 {EOD}"
           if xau_vs_sma == xau_vs_sma else ""),
        gate_lines(row, thb_st).replace("\n", f" {EOD}\n") + f" {EOD}",
    ]
    if xau_5ago:
        buy_lvl = xau_5ago * BG_OZ                 # r5 = 0
        sell_lvl = xau_5ago * (1 + pt.SPIKE) * BG_OZ   # r5 = +3%
        bl, bn, bt = conf_label(acc_g)
        sl, sn, st_n = conf_label(dis_g)
        lines.append(f"Next BUY ${fmt(buy_lvl, 0)}/BG "
                     f"(THB {fmt(buy_lvl * thb_now, 0)}/BG) "
                     f"conf {bl} {bn}/{bt} {EOD}")
        lines.append(f"Next SELL ${fmt(sell_lvl, 0)}/BG "
                     f"(THB {fmt(sell_lvl * thb_now, 0)}/BG) "
                     f"conf {sl} {sn}/{st_n} {EOD}")
    if POSITION_BG is not None:
        pos_line = f"You: {POSITION_BG:.0f} BG"
        if recent_pnl is not None:
            pos_line += (f" | recent {RECENT_BG:.0f}BG @${RECENT_COST:,.0f}"
                         f" -> {recent_pnl:+,.0f} USD "
                         f"({(usd_bg/RECENT_COST-1)*100:+.1f}%)")
        lines.append(pos_line + f" {LIVE}")
    if ASKS:
        ask_txt = " + ".join(f"{q:.0f}BG@${p:,.0f}" for p, q in ASKS)
        lines.append(f"Asks: {ask_txt} | zone {zone_} "
                     f"(<{min(p for p, _ in ASKS):.0f}/mid/"
                     f"{max(p for p, _ in ASKS):.0f}) {LIVE}")
    if USD_LOTS:
        usd_total = sum(l["usd"] for l in USD_LOTS)
        first = min(l["at"] for l in USD_LOTS)
        due = min(datetime.strptime(l["at"], "%Y-%m-%d").date()
                  for l in USD_LOTS) + timedelta(days=21)
        days_left = (due - today).days
        conv = thb_st == "above"
        lines.append(
            f"USD {usd_total:,.0f} held (since {first}) | USD/THB "
            f"{fmt(thb_now)} {LIVE} vs med20 {fmt(med20_live, 3)} {EOD} -> "
            f"{'CONVERT' if conv else 'HOLD'} at >"
            f"{fmt(med20_live + pt.HYST_BUF, 3)} {EOD} | {days_left}d to 21d deadline")
    if lab_stale:
        lines.append(f"WARN lab daily stale (last {lab_last}) — "
                     f"bias may be wrong {EOD}")
    hz = hazard_line(today)
    if hz:
        lines.append(hz + f" {EOD}")

    if b == "ACCUMULATE":
        lines.append(f"SUGGEST BUY ladder — {CLIP_BG:.0f} BG clip {LIVE}:")
        for o, wt in zip(BUY_OFFSETS, BUY_W):
            px = usd_bg * (1 + o)
            lines.append(f"  {CLIP_BG*wt:.1f} BG @ ${fmt(px,0)}/BG ({o*100:+.1f}%) {LIVE}")
    elif b == "DISTRIBUTE":
        q = POSITION_BG / 3 if POSITION_BG else CLIP_BG
        lines.append(f"SUGGEST SELL ladder — thirds of {POSITION_BG or 0:.0f} BG {LIVE}:")
        for o in SELL_OFFSETS:
            px = usd_bg * (1 + o)
            lines.append(f"  {q:.0f} BG @ ${fmt(px,0)}/BG ({o*100:+.1f}%) {LIVE}")
    else:
        lines.append("SUGGEST HOLD — no ladder armed.")

    # forecast ledger (OPS-2434): freeze this advice as an immutable
    # prediction — deduped on the same change-signature, HOLD included.
    try:
        import forecast_ledger as fl
        conf, _, _ = conf_label(acc_g if b == "ACCUMULATE"
                                else dis_g if b == "DISTRIBUTE"
                                else acc_g + dis_g)
        fl.record_prediction(
            theory_id="gold-bias-ladder-trend",
            variant_id="gold-tg-30m",
            producer="gold_tg_report.py",
            asset="XAU_THB_BG",
            action=b,
            confidence_label=conf,
            decision_timeframe="30m",
            horizons=["12h", "1d", "3d", "5d"],
            input_snapshot={
                "xau": round(xau_now, 2),
                "usd_thb": round(thb_now, 4),
                "usd_bg": round(usd_bg, 2),
                "thb_bg": round(thb_bg, 0),
                "r5_live": round(r5_live, 4)
                if r5_live == r5_live else None,
                "thb_state": thb_st,
                "lab_last_date": str(lab_last),
                "lab_age_d": lab_age,
                "xau_vs_sma200_pct": round(xau_vs_sma, 2)
                if xau_vs_sma == xau_vs_sma else None,
                "zone": zone_,
            },
            forecast_extra={
                "invalidation": "thb_state flip or r5 regime change",
                "bias_signature": sig,
            },
            dedupe_key=f"gtg:{sig}:{now:%Y%m%d}",
            created_ts=now,
        )
    except Exception as e:
        print(f"forecast ledger skip: {e}", file=sys.stderr)

    msg = "\n".join(lines)
    resp = send_tg(msg, edit_message_id=edit_id, thread_id=topic)
    mode = "edit" if edit_id is not None else "post"
    if resp is not None and not resp.get("ok") and edit_id is not None:
        # stale message_id (deleted card etc.) — fall back to a new post
        resp = send_tg(msg, thread_id=topic)
        mode = "post(fallback)"
    ok = bool(resp and resp.get("ok"))
    mid = (resp or {}).get("message_id") or edit_id
    via = "goldbot" if tg_send.gold_bot_creds() else "relay8919"
    print(f"{now:%Y-%m-%d %H:%M} ICT bias={b} usd_bg={usd_bg:.0f} "
          f"thb_bg={thb_bg:,.0f} via={via} mode={mode} mid={mid} ok={ok}")
    if ok:
        STATE.write_text(json.dumps(
            {"last_ok": now.isoformat(), "bias": b,
             "usd_bg": round(usd_bg, 2), "message_id": mid,
             "signature": sig, "topic": topic}))
    else:
        print(msg, file=sys.stderr)


if __name__ == "__main__":
    main()
