#!/usr/bin/env python3
"""Daily technical + macro snapshot for the gold lab morning brief.

Reads data/*.csv (written by collect.py), computes indicators and a
3-state regime label, then emits:
  data/tech_snapshot.json   — machine-readable snapshot
  data/morning_brief.md     — dated markdown brief (also copied to
                               data/briefs/YYYY-MM-DD.md)
  data/brief_lesson.html    — HTML fragment ready for lesson-add.py

Position block is a hand-maintained CONFIG — update when the YLG
ledger changes (source: gdrive:takeout-nest/classified/gold-ledger.csv
+ YLG monthly statement; KB doc docs/kb/gold-trading-ylg.md).

Run:  .venv/bin/python tech_snapshot.py
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DATA = ROOT / "data"
BRIEFS = DATA / "briefs"

# ── position facts — ~/gold-eval/gold_position.json is the source of
# truth (shared with watch.py / my_gold.py / gold_tg_report.py);
# constants below are last-resort fallbacks only ─────────────────
BG_HELD = 51.0
RECENT3 = {"bg": 5.0, "cost_usd_per_bg": 1837.74,
           "note": "Nov16 2026 buy still held (fallback only)"}
POS_PATH = Path.home() / "gold-eval" / "gold_position.json"


def load_position():
    try:
        d = json.loads(POS_PATH.read_text())
        return {"bg": float(d["position_bg"]),
                "recent_bg": float(d.get("recent_bg") or 0.0),
                "recent_cost": float(d.get("recent_cost_usd_bg") or 0.0)}
    except Exception:
        return {"bg": BG_HELD, "recent_bg": RECENT3["bg"],
                "recent_cost": RECENT3["cost_usd_per_bg"]}
BG_TO_OZ_PURITY965 = 0.4729   # 15.244g x 0.965 / 31.1035 — verified vs GATA
ASSOC_BUYBACK_FLOOR_THB = 60750.0  # GATA 96.5% announced 2026-12-05
# ───────────────────────────────────────────────────────────────────


def load_close(fname):
    df = pd.read_csv(DATA / fname, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    col = "close" if "close" in df.columns else df.columns[-1]
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    return s


def rsi(close, n=14):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def macd(close, fast=12, slow=26, sig=9):
    ema_f = close.ewm(span=fast, adjust=False).mean()
    ema_s = close.ewm(span=slow, adjust=False).mean()
    line = ema_f - ema_s
    signal = line.ewm(span=sig, adjust=False).mean()
    return line, signal, line - signal


def regime_hmm(ret, n_states=3):
    """Gaussian HMM on (return, 20d vol) -> state labels by mean return.

    2-D features keep high-vol bear distinct from low-vol bull.
    Uses predict_proba marginals for BOTH state and probs — hmmlearn
    predict() is Viterbi and can disagree with the marginals.
    """
    try:
        from hmmlearn.hmm import GaussianHMM
        vol = ret.rolling(20).std()
        df = pd.concat([ret, vol], axis=1).dropna()
        x = df.values
        x = (x - x.mean(0)) / (x.std(0) + 1e-12)
        m = GaussianHMM(n_components=n_states, covariance_type="diag",
                        n_iter=200, random_state=7)
        m.fit(x)
        probs_last = m.predict_proba(x[-1:].reshape(1, -1))[0]
        cur = int(probs_last.argmax())
        # decode full path for state-mean estimates (viterbi is fine here)
        states = m.predict(x)
        raw = ret.loc[df.index].values
        means = {s: float(raw[states == s].mean())
                 for s in range(n_states)}
        order = sorted(means, key=means.get)          # worst -> best
        label_of = {order[0]: "bear", order[-1]: "bull"}
        for s in order[1:-1]:
            label_of[s] = "sideways"
        return {"state": label_of[cur],
                "state_probs": {label_of[s]: round(float(probs_last[s]), 3)
                                for s in range(n_states)},
                "means": {label_of[s]: round(means[s] * 100, 3)
                          for s in range(n_states)}}
    except Exception as e:
        return {"state": "unknown", "error": str(e)[:120]}


def last_rows(s, n=260):
    return s.dropna().iloc[-n:]


def pct(a, b):
    return round((a / b - 1) * 100, 2) if b else None


def main():
    xau_c = load_close("xau_usd.csv")
    xau = pd.read_csv(DATA / "xau_usd.csv", parse_dates=["date"])
    xau = xau.set_index("date").sort_index()
    thb_c = load_close("usd_thb.csv")

    close = xau_c.dropna()
    last_date = close.index[-1].strftime("%Y-%m-%d")
    px = float(close.iloc[-1])

    sma = {n: float(close.rolling(n).mean().iloc[-1]) for n in (20, 50, 100, 200)}
    r14 = rsi(close, 14)
    line, sig, hist = macd(close)
    sd = close.rolling(20).std()
    ma20 = close.rolling(20).mean()
    bb_up, bb_lo = ma20 + 2 * sd, ma20 - 2 * sd
    pct_b = float((close.iloc[-1] - bb_lo.iloc[-1]) /
                  (bb_up.iloc[-1] - bb_lo.iloc[-1]))
    ret = close.pct_change()
    rets = {f"{n}d": round(float(ret.iloc[-n:].sum() * 100), 2)
            for n in (5, 10, 20, 60, 120)}
    # realized vol proxy (xau_usd.csv is close-only — no true ATR)
    vol20 = round(float(ret.iloc[-20:].std() * np.sqrt(252) * 100), 1)
    hi_52w = float(close.iloc[-252:].max())
    lo_52w = float(close.iloc[-252:].min())
    ath = float(close.max())
    ath_date = close.idxmax().strftime("%Y-%m-%d")

    # primary regime = transparent trend rule (stable day-to-day);
    # HMM kept as experimental secondary signal
    above200 = px > sma[200]
    sma50_up = sma[50] > sma[200]
    trend_regime = ("bull" if above200 and sma50_up else
                    "bear" if not above200 and not sma50_up else
                    "sideways")
    hmm = regime_hmm(ret)
    reg = {"state": trend_regime, "trend_rule": True,
           "hmm_state": hmm.get("state"),
           "hmm_probs": hmm.get("state_probs"),
           "hmm_means": hmm.get("means")}

    # THB leg
    thb_last = float(thb_c.dropna().iloc[-1])
    thb_date = thb_c.dropna().index[-1].strftime("%Y-%m-%d")
    spot_usd_bg = px * BG_TO_OZ_PURITY965
    spot_thb_bg = spot_usd_bg * thb_last

    # macro latests
    macro = {}
    for f, label in [("real10y.csv", "us_real10y_pct"),
                     ("nominal10y.csv", "us_nominal10y_pct"),
                     ("fedfunds.csv", "fedfunds_pct"),
                     ("breakeven10y.csv", "breakeven10y_pct")]:
        try:
            s = load_close(f).dropna()
            if len(s) >= 21:
                macro[label] = {
                    "value": round(float(s.iloc[-1]), 3),
                    "date": s.index[-1].strftime("%Y-%m-%d"),
                    "chg20d_bp": round(float(s.iloc[-1] - s.iloc[-21]) * 100, 1),
                }
        except Exception:
            pass

    # sentiment + model score
    sent, score = {}, {}
    try:
        sn = pd.read_csv(DATA / "news_sentiment.csv")
        sent = {"date": str(sn["date"].iloc[-1]),
                "score": round(float(sn["score"].iloc[-1]), 3),
                "headlines": int(sn["n_headlines"].iloc[-1])}
    except Exception:
        pass
    try:
        sw = json.loads((DATA / "scored_window.json").read_text())
        tm = sw.get("threshold_model", {})
        score = {
            "last30_acc": (tm.get("window") or {}).get("directional_accuracy"),
            "oos_acc": tm.get("oos_accuracy"),
            "meets_60": (tm.get("window") or {}).get(
                "meets_metric_gt_60pct"),
        }
    except Exception:
        pass

    # position math
    tpos = load_position()
    pos = {
        "bg_held": tpos["bg"],
        "recent_bg": tpos["recent_bg"],
        "recent_cost_usd_bg": tpos["recent_cost"],
        "spot_usd_per_bg": round(spot_usd_bg, 2),
        "spot_thb_per_bg": round(spot_thb_bg, 0),
        "recent3_cost_usd": round(tpos["recent_cost"] * tpos["recent_bg"], 0),
        "recent3_pnl_spot_usd": round(
            (spot_usd_bg - tpos["recent_cost"]) * tpos["recent_bg"], 0),
        "recent3_pnl_spot_thb": round(
            (spot_thb_bg - tpos["recent_cost"] * thb_last)
            * tpos["recent_bg"], 0),
        "assoc_floor_thb": ASSOC_BUYBACK_FLOOR_THB,
        "spot_vs_floor_pct": round((spot_thb_bg / ASSOC_BUYBACK_FLOOR_THB
                                    - 1) * 100, 2),
    }

    snap = {
        "date": last_date, "generated": datetime.now(timezone.utc)
        .strftime("%Y-%m-%dT%H:%M:%SZ"),
        "xau_usd": px, "usd_thb": thb_last, "thb_asof": thb_date,
        "returns": rets,
        "sma": {f"sma{n}": round(v, 1) for n, v in sma.items()},
        "sma_dist_pct": {f"vs_sma{n}": pct(px, v)
                         for n, v in sma.items()},
        "rsi14": round(float(r14.iloc[-1]), 1),
        "macd": {"line": round(float(line.iloc[-1]), 2),
                 "signal": round(float(sig.iloc[-1]), 2),
                 "hist": round(float(hist.iloc[-1]), 2)},
        "bollinger_pctB": round(pct_b, 2),
        "range_52w": {"high": hi_52w, "low": lo_52w,
                      "pos_pct": round((px - lo_52w) /
                                       (hi_52w - lo_52w) * 100, 1),
                      "from_high_pct": pct(px, hi_52w)},
        "vol20_ann_pct": vol20,
        "ath": {"price": ath, "date": ath_date,
                "from_ath_pct": pct(px, ath)},
        "regime": reg, "macro": macro, "sentiment": sent,
        "model": score, "position": pos,
        "step_advisor": step_advisor(),
    }
    (DATA / "tech_snapshot.json").write_text(json.dumps(snap, indent=2))

    bias, reasons = call_bias(snap)
    md = render_md(snap, bias, reasons)
    (DATA / "morning_brief.md").write_text(md)
    BRIEFS.mkdir(exist_ok=True)
    (BRIEFS / f"{last_date}.md").write_text(md)
    wt = render_wikitext(snap, bias, reasons)
    (DATA / "brief_lesson.wikitext").write_text(wt)
    _record_forecast(snap)
    print(f"snapshot -> data/tech_snapshot.json, morning_brief.md "
          f"({last_date}), brief_lesson.wikitext | bias={bias}")
    return 0


def _record_forecast(snap):
    """OPS-2434 — freeze the daily step-advisor call into the forecast
    ledger (once per lab date; HOLD included). Never fatal."""
    try:
        adv = snap.get("step_advisor") or {}
        if adv.get("error") or not adv.get("bias"):
            return
        sys.path.insert(0, str(ROOT / "live"))
        import forecast_ledger as fl
        fl.record_prediction(
            theory_id="gold-bias-ladder-trend",
            variant_id="step-advisor-daily",
            producer="tech_snapshot.py",
            asset="XAU_THB_BG",
            action=adv["bias"],
            confidence_label=adv.get("confidence"),
            decision_timeframe="1d",
            horizons=["1d", "3d", "5d", "10d", "21d"],
            input_snapshot={
                "xau": adv.get("xau"), "usd_thb": adv.get("usd_thb"),
                "r5_xau_pct": adv.get("r5_xau_pct"),
                "thb_state": adv.get("thb_state"),
                "ref_usd_bg": adv.get("ref_usd_bg"),
                "ref_thb_bg": adv.get("ref_thb_bg"),
                "regime": (snap.get("regime") or {}).get("state"),
                "rsi14": snap.get("rsi14"),
                "asof": adv.get("asof"),
            },
            forecast_extra={
                "asof": adv.get("asof"),
                "gates_passed": adv.get("gates_passed"),
                "invalidation": "gate flip on next daily close",
            },
            dedupe_key=f"ts:{snap.get('date')}",
            created_ts=datetime.now(timezone.utc),
        )
    except Exception as e:
        print(f"forecast ledger skip: {e}", file=sys.stderr)


CLIP_BG = 5.0            # Tony's observed clip size (BG per clip)
BUY_LADDER = [(0.40, 0.000), (0.30, -0.004), (0.30, -0.008)]
SELL_LADDER = [(1 / 3, 0.004), (1 / 3, 0.008), (1 / 3, 0.012)]


def _conf(conds):
    """HIGH when every gate passes, MED at half or more, else LOW."""
    n_ok = sum(1 for _, ok in conds if ok)
    ratio = n_ok / len(conds) if conds else 0.0
    return ("HIGH" if ratio >= 1.0 else "MED" if ratio >= 0.5 else "LOW",
            n_ok, len(conds))


def step_advisor():
    """OPS-2091 — daily step-ladder advisor.

    Same gates as live/gold_tg_report.bias (eval_steps ladder_trend
    variant: SMA200 trend gate + hysteresis THB state) and the OPS-2055
    spec. Daily bars strictly before today; ref = last completed close.
    Returns a render-ready dict; None on failure (brief still renders).
    """
    try:
        sys.path.insert(0, str(ROOT / "live"))
        import paper_trade as pt
        df = pt.load()
        df["sma200"] = df["xau"].rolling(200).mean()
        row = df.iloc[-1]
        xau, thb = float(row["xau"]), float(row["thb"])
        r5 = float(row["r5_xau"])
        sma = row["sma200"]
        thb_st = row["thb_state"] or "?"
        acc = [("r5<=0", r5 <= 0),
               ("thb_st=below", thb_st == "below"),
               (f"thb<={pt.REGIME_HI}", thb <= pt.REGIME_HI),
               ("xau>sma200", bool(sma != sma or xau > sma))]
        dis = [("r5>+3%", r5 > pt.SPIKE),
               ("thb_st=above", thb_st == "above"),
               (f"{pt.REGIME_LO}<=thb<={pt.REGIME_HI}",
                pt.REGIME_LO <= thb <= pt.REGIME_HI)]
        if all(ok for _, ok in acc):
            bias = "ACCUMULATE"
        elif all(ok for _, ok in dis):
            bias = "DISTRIBUTE"
        else:
            bias = "HOLD"
        ref_usd_bg = xau * pt.BG_OZ
        ref_thb_bg = ref_usd_bg * thb
        held = load_position()["bg"]
        ladders = {"buy": [], "sell": []}
        if bias == "ACCUMULATE":
            for frac, off in BUY_LADDER:
                px = ref_usd_bg * (1 + off)
                ladders["buy"].append({
                    "qty_bg": round(CLIP_BG * frac, 2),
                    "usd_bg": round(px, 2),
                    "thb_bg": round(px * thb, 0),
                    "xau": round(px / pt.BG_OZ, 1),
                    "off_pct": round(off * 100, 1)})
        elif bias == "DISTRIBUTE" and held:
            for frac, off in SELL_LADDER:
                px = ref_usd_bg * (1 + off)
                ladders["sell"].append({
                    "qty_bg": round(held * frac, 1),
                    "usd_bg": round(px, 2),
                    "thb_bg": round(px * thb, 0),
                    "xau": round(px / pt.BG_OZ, 1),
                    "off_pct": round(off * 100, 1)})
        conf, n_ok, n = _conf(acc if bias == "ACCUMULATE"
                              else dis if bias == "DISTRIBUTE" else acc + dis)
        return {
            "bias": bias, "asof": str(df.index[-1].date()),
            "xau": round(xau, 2), "usd_thb": round(thb, 2),
            "r5_xau_pct": round(r5 * 100, 2), "thb_state": thb_st,
            "ref_usd_bg": round(ref_usd_bg, 2),
            "ref_thb_bg": round(ref_thb_bg, 0),
            "acc_gates": [{"name": n_, "ok": bool(ok)} for n_, ok in acc],
            "dis_gates": [{"name": n_, "ok": bool(ok)} for n_, ok in dis],
            "confidence": conf, "gates_passed": f"{n_ok}/{n}",
            "held_bg": held, "clip_bg": CLIP_BG,
            "ladders": ladders,
        }
    except Exception as e:
        return {"error": str(e)[:160]}


def call_bias(s):
    """Deterministic bias label — research surface, not advice."""
    r, reg = s["returns"], s["regime"].get("state", "?")
    above200 = s["sma_dist_pct"]["vs_sma200"] > 0
    above50 = s["sma_dist_pct"]["vs_sma50"] > 0
    bounce = r["5d"] > 2 and r["20d"] < -3
    reasons = []
    if reg == "bull" and above200:
        bias = "BUY/ADD zone"
        reasons.append("trend regime=bull + above SMA200")
    elif bounce:
        bias = "HOLD — bounce inside downtrend"
        reasons.append("5d bounce after 20d decline; no trend repair")
    elif reg == "bear" and not above50:
        bias = "SELL/TRIM or stay out"
        reasons.append("trend regime=bear + below SMA50, no bounce")
    else:
        bias = "HOLD"
        reasons.append(f"regime={reg}, mixed momentum")
    if s["position"]["spot_vs_floor_pct"] < 1:
        reasons.append("spot within 1% of GATA buy-back floor — "
                       "spread decides, not signals")
    return bias, reasons


def render_md(s, bias, reasons):
    p, m = s["position"], s["macro"]
    L = [f"# Gold morning brief — {s['date']}", "",
         f"**Bias: {bias}** — " + "; ".join(reasons), "",
         "## Price", "",
         f"- XAU/USD **${s['xau_usd']:,.2f}** ({s['date']}) | "
         f"USD/THB {s['usd_thb']:.2f} ({s['thb_asof']})",
         f"- 96.5% baht-gold spot: **฿{p['spot_thb_per_bg']:,.0f}/BG** "
         f"(${p['spot_usd_per_bg']:,.2f}/BG) | GATA floor ฿{p['assoc_floor_thb']:,.0f} "
         f"({p['spot_vs_floor_pct']:+.1f}%)", "",
         "## Technicals", "",
         "| indicator | value | read |", "|---|---|---|"]
    sd = s["sma_dist_pct"]
    for n in (20, 50, 100, 200):
        d = sd[f"vs_sma{n}"]
        L.append(f"| vs SMA{n} | {d:+.1f}% | "
                 f"{'above' if d > 0 else 'below'} |")
    L += [
        f"| RSI14 | {s['rsi14']} | "
        f"{'oversold' if s['rsi14'] < 30 else 'overbought' if s['rsi14'] > 70 else 'neutral'} |",
        f"| MACD hist | {s['macd']['hist']} | "
        f"{'positive' if s['macd']['hist'] > 0 else 'negative'} |",
        f"| Bollinger %B | {s['bollinger_pctB']} | "
        f"{'upper half' if s['bollinger_pctB'] > 0.5 else 'lower half'} |",
        f"| 52w position | {s['range_52w']['pos_pct']}% | "
        f"${s['range_52w']['low']:,.0f}–${s['range_52w']['high']:,.0f} |",
        f"| ann. vol (20d) | {s['vol20_ann_pct']}% | "
        f"{'high' if s['vol20_ann_pct'] > 20 else 'normal' if s['vol20_ann_pct'] > 12 else 'low'} |",
        f"| returns | 5d {s['returns']['5d']:+.1f}% / "
        f"20d {s['returns']['20d']:+.1f}% / 120d {s['returns']['120d']:+.1f}% | |",
        "",
        f"## Regime — {s['regime'].get('state', '?')} (trend rule: "
        f"close vs SMA200 + SMA50>SMA200)", ""]
    hmm_probs = s["regime"].get("hmm_probs") or {}
    if hmm_probs:
        L.append("HMM (experimental, returns+vol): " +
                 f"{s['regime'].get('hmm_state', '?')} — " +
                 ", ".join(f"{k} {v:.0%}" for k, v in hmm_probs.items()))
        L.append("")
    L += ["## Macro (FRED)", "",
          "| series | latest | 20d chg |", "|---|---|---|"]
    for k, v in m.items():
        L.append(f"| {k} | {v['value']}% ({v['date']}) | "
                 f"{v['chg20d_bp']:+.0f}bp |")
    L += ["", "*(real10y = gold's key headwind; rising = bearish)*", "",
          "## Model + sentiment", "",
          f"- THB→XAU lab: last-30 dir acc "
          f"{(s['model'].get('last30_acc') or 0) * 100:.1f}% "
          f"(gate >60%, {'PASS' if s['model'].get('meets_60') else 'below'})",
          f"- News sentiment: {s['sentiment'].get('score', 'n/a')} "
          f"({s['sentiment'].get('date', '')}, "
          f"{s['sentiment'].get('headlines', '?')} headlines)", "",
          "## Your position", "",
          f"- ~{p['bg_held']:.0f} BG held; recent lot "
          f"({p['recent_bg']:.0f} BG @ "
          f"${p['recent_cost_usd_bg']:,.0f}/BG)",
          f"- P&L @ spot: **${p['recent3_pnl_spot_usd']:+,.0f}** "
          f"(฿{p['recent3_pnl_spot_thb']:+,.0f})",
          f"- Spot is {p['spot_vs_floor_pct']:+.1f}% vs GATA buy-back floor — "
          "check YLG in-app S-quote before selling", ""]
    adv = s.get("step_advisor") or {}
    if adv and not adv.get("error"):
        L += _advisor_md(adv)
    return "\n".join(L)


def _advisor_md(adv):
    """Markdown lines for the Step advisor section (OPS-2091)."""
    L = ["## Step advisor (OPS-2091 ladder rules)", "",
         f"**Bias: {adv['bias']}** — asof {adv['asof']} | "
         f"XAU ${adv['xau']:,.2f} | USD/THB {adv['usd_thb']:.2f} | "
         f"ref ${adv['ref_usd_bg']:,.2f}/BG (฿{adv['ref_thb_bg']:,.0f}/BG) | "
         f"confidence {adv['confidence']} ({adv['gates_passed']} gates) | "
         f"thb_state {adv['thb_state']}", ""]
    L.append("Gates — ACC: " + " ".join(
        f"{g['name']}[{'ok' if g['ok'] else '--'}]"
        for g in adv["acc_gates"]) + " · DIS: " + " ".join(
        f"{g['name']}[{'ok' if g['ok'] else '--'}]"
        for g in adv["dis_gates"]))
    L.append("")
    for side, label in (("buy", "BUY ladder"), ("sell", "SELL ladder")):
        rows = adv["ladders"].get(side) or []
        if not rows:
            continue
        L.append(f"{label}:")
        L.append("| qty BG | USD/BG | THB/BG | XAU $/oz | vs ref |")
        L.append("|---|---|---|---|---|")
        for r in rows:
            L.append(f"| {r['qty_bg']} | ${r['usd_bg']:,.2f} | "
                     f"฿{r['thb_bg']:,.0f} | ${r['xau']:,.1f} | "
                     f"{r['off_pct']:+.1f}% |")
        L.append("")
    if not adv["ladders"]["buy"] and not adv["ladders"]["sell"]:
        L.append("No ladder armed (HOLD).")
        L.append("")
    return L


def _advisor_wt(adv):
    """Wikitext lines for the Step advisor section (OPS-2091)."""
    L = ["=== Step advisor ===", "",
         f"* Bias: '''{adv['bias']}''' — asof {adv['asof']} | "
         f"confidence {adv['confidence']} ({adv['gates_passed']} gates) | "
         f"thb_state {adv['thb_state']}",
         f"* Ref ${adv['ref_usd_bg']:,.2f}/BG "
         f"(฿{adv['ref_thb_bg']:,.0f}/BG, XAU ${adv['xau']:,.2f})",
         "* Gates — ACC: " + " ".join(
             f"{g['name']}[{'ok' if g['ok'] else '--'}]"
             for g in adv["acc_gates"]) + " · DIS: " + " ".join(
             f"{g['name']}[{'ok' if g['ok'] else '--'}]"
             for g in adv["dis_gates"]), ""]
    for side, label in (("buy", "BUY ladder"), ("sell", "SELL ladder")):
        rows = adv["ladders"].get(side) or []
        if not rows:
            continue
        L.append(f"* {label}:")
        L.append('{| class="wikitable" style="font-size:0.9em"')
        L.append("! qty BG !! USD/BG !! THB/BG !! XAU $/oz !! vs ref")
        for r in rows:
            L.append(f"|-\n| {r['qty_bg']} || ${r['usd_bg']:,.2f} || "
                     f"฿{r['thb_bg']:,.0f} || ${r['xau']:,.1f} || "
                     f"{r['off_pct']:+.1f}%")
        L.append("|}")
        L.append("")
    if not adv["ladders"]["buy"] and not adv["ladders"]["sell"]:
        L.append("* No ladder armed (HOLD).")
        L.append("")
    return L


def render_wikitext(s, bias, reasons):
    """Wikitext for the Education page — filed via lesson-add --format
    wikitext (stores verbatim; the html->wikitext converter flattens
    pipe tables into run-on text)."""
    p = s["position"]
    L = [f"=== Gold morning brief — {s['date']} ===", "",
         f"'''Bias: {bias}''' — {'; '.join(reasons)}", "",
         "=== Price ===", "",
         f"* XAU/USD '''${s['xau_usd']:,.2f}''' | USD/THB "
         f"{s['usd_thb']:.2f} ({s['thb_asof']})",
         f"* 96.5% baht-gold spot: '''฿{p['spot_thb_per_bg']:,.0f}/BG''' "
         f"(${p['spot_usd_per_bg']:,.2f}/BG) | GATA floor "
         f"฿{p['assoc_floor_thb']:,.0f} ({p['spot_vs_floor_pct']:+.1f}%)",
         "", "=== Technicals ===", "",
         '{| class="wikitable" style="font-size:0.9em"',
         "! indicator !! value !! read"]
    for n in (20, 50, 100, 200):
        d = s["sma_dist_pct"][f"vs_sma{n}"]
        L.append(f"|-\n| vs SMA{n} || {d:+.1f}% || "
                 f"{'above' if d > 0 else 'below'}")
    r14 = s["rsi14"]
    L += [
        f"|-\n| RSI14 || {r14} || "
        f"{'oversold' if r14 < 30 else 'overbought' if r14 > 70 else 'neutral'}",
        f"|-\n| MACD hist || {s['macd']['hist']} || "
        f"{'positive' if s['macd']['hist'] > 0 else 'negative'}",
        f"|-\n| Bollinger %B || {s['bollinger_pctB']} || "
        f"{'upper half' if s['bollinger_pctB'] > 0.5 else 'lower half'}",
        f"|-\n| 52w position || {s['range_52w']['pos_pct']}% || "
        f"${s['range_52w']['low']:,.0f}–${s['range_52w']['high']:,.0f}",
        f"|-\n| ann. vol (20d) || {s['vol20_ann_pct']}% || "
        f"{'high' if s['vol20_ann_pct'] > 20 else 'normal' if s['vol20_ann_pct'] > 12 else 'low'}",
        f"|-\n| returns || colspan=\"2\" | 5d {s['returns']['5d']:+.1f}% / "
        f"20d {s['returns']['20d']:+.1f}% / 120d {s['returns']['120d']:+.1f}%",
        "|}", "",
        "=== Regime ===", "",
        f"{s['regime'].get('state', '?')} ''(trend rule: close vs SMA200 "
        "+ SMA50>SMA200)''", ""]
    hmm_probs = s["regime"].get("hmm_probs") or {}
    if hmm_probs:
        L.append("''HMM (experimental, returns+vol): "
                 f"{s['regime'].get('hmm_state', '?')} — " +
                 ", ".join(f"{k} {v:.0%}" for k, v in hmm_probs.items()) + "''")
        L.append("")
    L += ["=== Macro (FRED) ===", ""]
    for k, v in s["macro"].items():
        L.append(f"* {k}: {v['value']}% ({v['date']}), "
                 f"20d {v['chg20d_bp']:+.0f}bp")
    L += ["", "''real10y = gold's key headwind; rising = bearish''", "",
          "=== Model + position ===", "",
          f"* THB→XAU lab last-30 acc: "
          f"{(s['model'].get('last30_acc') or 0) * 100:.1f}% "
          f"(gate &gt;60%)",
          f"* News sentiment: {s['sentiment'].get('score', 'n/a')} "
          f"({s['sentiment'].get('date', '')})",
          f"* ~{p['bg_held']:.0f} BG held; recent-lot P&amp;L @ spot: "
          f"'''${p['recent3_pnl_spot_usd']:+,.0f}''' "
          f"(฿{p['recent3_pnl_spot_thb']:+,.0f})",
          f"* Spot {p['spot_vs_floor_pct']:+.1f}% vs GATA buy-back floor — "
          "check YLG in-app S-quote before selling", ""]
    adv = s.get("step_advisor") or {}
    if adv and not adv.get("error"):
        L += _advisor_wt(adv)
    L += ["",
          "''Auto-generated by experiments/gold-thb-usd-causality/"
          "tech_snapshot.py — research surface, not financial advice."
          " Related: [[Education:Gold-Technical-Indicators-Field-Guide]], "
          "[[Education:Gold-Macro-Drivers-FRED]], "
          "[[Education:Gold-Lab-THB-Causality-How-To-Read]], "
          "[[Education:Thai-Gold-Baht-Weight-965-Pricing]]''"]
    return "\n".join(L)


if __name__ == "__main__":
    sys.exit(main())
