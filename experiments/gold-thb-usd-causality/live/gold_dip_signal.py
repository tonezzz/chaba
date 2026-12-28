#!/usr/bin/env python3
"""gold_dip_signal.py — live scorer + conditioned dip-buy rule.

Card gold-dip-buy-live-scorer-operationalize-059ee7 / strategy
gold-dip-conditioned-accumulate (OPS-3330 edge, registry candidate).

The walk-forward EVT/HGB machinery already runs daily in the
gold-thb-usd-lab 06:30 chain (research/jump_hazard.py --label
{up,dn,abs2} x {usd,thb}); this script is the consumer: it reads the
incremental preds ckpts + hazard CSVs and evaluates the conditioned
rule

    fire(leg, t) = dn_h5 top-decile AND ret5 < -3%

per leg (usd = XAU USD/oz, thb = XAU/THB per oz):

  - dn_h5 model  : jump_hazard_preds_{,thb_}dn_AB_{,_thb_}combined_h5_hgb
                   — the exact combo the OPS-3330 edge was measured on
                   (35y: n=105, 61% fwd5 win, +0.68%/5d, +1.87%/10d,
                   ~3 fires/yr; pure direction top-decile is coin-flip,
                   the edge exists ONLY conditioned on the fresh drop)
  - top-decile   : trailing-252d percentile of the OOS prob >= 0.9 —
                   PIT-safe stand-in for the study's full-sample decile
                   rank, which is not knowable live (same window/minp
                   as jump_hazard.py's score_* columns)
  - ret5         : 5d simple return of the leg's price series
                   (expm1 of the 5d log-return sum == px.pct_change(5),
                   the study's exact definition)

Outputs (under ~/gold-eval/forecast/, FORECAST_LEDGER_DIR-aware):

  gold_dip_state.json    latest row per leg + shadow/live mode +
                         recent fires — what forecast_report reads
  gold_dip_signal.jsonl  full-history per-leg daily rows, rewritten
                         each run (the preds jsonl the forecast
                         report/advisor consume)
  gold_dip_shadow.jsonl  append-only would-have-fired events, deduped
                         by (leg, signal_date); retro history is
                         backfilled on first run so recent misses are
                         visible immediately
  forecast ledger        a GOLD-DIPBUY prediction is recorded ONLY for
                         a fire on the latest scoring date — retro
                         fires are shadow-log only (their resolve
                         window already passed; recording them now
                         would score future prices, not the signal)

Shadow-first: mode stays "shadow" for SHADOW_DAYS=14 after the first
run; forecast_report renders fires tagged SHADOW and suppresses the TG
hint until mode flips to "live". The ledger predictions ARE the shadow
evidence — they resolve and score like every other shadow theory.

Run:  .venv/bin/python live/gold_dip_signal.py   (lab dir, daily —
      wired into the gold-forecast-eval 08:10 chain before
      forecast_report.py)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
DATA = Path(os.environ.get("GOLD_DIP_DATA", LAB / "data"))
OUT_DIR = Path(os.environ.get(
    "GOLD_DIP_DIR",
    os.environ.get("FORECAST_LEDGER_DIR",
                   Path.home() / "gold-eval" / "forecast")))

sys.path.insert(0, str(HERE))
import forecast_ledger as fl  # noqa: E402

try:  # reuse the production trailing-percentile convention
    sys.path.insert(0, str(LAB / "research"))
    from jump_hazard import trailing_pct  # noqa: E402
except Exception:  # sklearn-less env fallback — keep parity by hand
    def trailing_pct(s, window=252, minp=60):
        v = s.astype(float)
        out = pd.Series(np.nan, index=s.index, dtype=float)
        arr = v.values
        for i in range(len(arr)):
            lo = max(0, i - window + 1)
            hist = arr[lo:i + 1]
            hist = hist[~np.isnan(hist)]
            if len(hist) < minp or np.isnan(arr[i]):
                continue
            out.iloc[i] = float(np.mean(hist <= arr[i]))
        return out

ICT = timezone(timedelta(hours=7))

# leg -> preds ckpt (the conditioned model), hazard csv (ret col +
# primary-score context), forecast-ledger asset
LEGS = {
    "usd": {
        "preds": "jump_hazard_preds_dn_AB_combined_h5_hgb.csv",
        "hazard": "jump_hazard_dn.csv",
        "ret_col": "xau_ret",
        "asset": "XAU_USD",
    },
    "thb": {
        "preds": "jump_hazard_preds_thb_dn_AB_thb_combined_h5_hgb.csv",
        "hazard": "jump_hazard_thb_dn.csv",
        "ret_col": "xaut_ret",
        "asset": "XAU_THB_BG",
    },
}
# context hazard csvs per leg for the up/dn/abs2 primary h5 probs
CTX_FILES = {
    "usd": {"up": "jump_hazard_up.csv", "dn": "jump_hazard_dn.csv",
            "abs2": "jump_hazard_abs2.csv"},
    "thb": {"up": "jump_hazard_thb_up.csv", "dn": "jump_hazard_thb_dn.csv",
            "abs2": "jump_hazard_thb_abs2.csv"},
}

TOP_DECILE = 0.9        # trailing-pct threshold == study's top decile
RET5_MAX = -0.03        # fresh-drop gate (study: ret5 < -3%)
SHADOW_DAYS = 14        # would-have-fired logging window before UI
DIP_CLIP_BG = 5.0       # pilot clip, same convention as ACCUMULATE
# dip-buy ladder — deliberately DEEPER rungs than the ACCUMULATE
# champion (0/-0.4/-0.8%): the conditioned edge is a capitulation
# bounce, so bids sit further below mark to catch a continuing flush.
# Same 0.4/0.3/0.3 weight split as GOLD_BUY_RUNGS_W.
DIP_BUY_RUNGS = [(-1.0, 0.4), (-2.0, 0.3), (-3.0, 0.3)]
THEORY_ID = "gold-dip-conditioned-accumulate"
PRODUCER = "gold_dip_signal.py"
STALE_DAYS = 4          # hazard/preds older than this -> no fires
RECENT_FIRES_N = 10

STATE_JSON = OUT_DIR / "gold_dip_state.json"
META_JSON = OUT_DIR / "gold_dip_meta.json"
SIGNAL_JSONL = OUT_DIR / "gold_dip_signal.jsonl"
SHADOW_JSONL = OUT_DIR / "gold_dip_shadow.jsonl"


def _f(x):
    try:
        if x in (None, ""):
            return None
        v = float(x)
        return v if v == v else None
    except Exception:
        return None


def load_preds(leg):
    """dn_AB_*_h5_hgb OOS prob series for the leg (ckpt csv)."""
    p = DATA / LEGS[leg]["preds"]
    if not p.exists():
        return None
    s = (pd.read_csv(p, parse_dates=["date"])
         .sort_values("date").drop_duplicates("date")
         .set_index("date").iloc[:, 0].astype(float))
    return s[~s.index.duplicated(keep="last")].sort_index()


def load_ret5(leg):
    """5d simple return of the leg's price series, indexed like preds.

    expm1(sum of 5 daily log rets) == px.pct_change(5) — the study's
    exact ret5 definition, computed off the hazard CSV's own return
    column so no second price source can drift.
    """
    p = DATA / LEGS[leg]["hazard"]
    if not p.exists():
        return None
    df = pd.read_csv(p, usecols=["date", LEGS[leg]["ret_col"]],
                     parse_dates=["date"])
    ret = (df.sort_values("date").drop_duplicates("date")
           .set_index("date")[LEGS[leg]["ret_col"]].astype(float))
    return np.expm1(ret.rolling(5).sum())


def leg_frame(leg):
    """Per-day scorer frame for one leg: p, trailing score, ret5, fire."""
    p = load_preds(leg)
    r5 = load_ret5(leg)
    if p is None or r5 is None or not len(p):
        return None
    df = pd.DataFrame({"p": p}).join(r5.rename("ret5"), how="left")
    df["score"] = trailing_pct(df["p"])
    df["fired"] = ((df["score"] >= TOP_DECILE)
                   & (df["ret5"] < RET5_MAX)).astype("float")
    return df


def hazard_tail(leg, label):
    """Last row of a hazard csv as dict (header + tail seek)."""
    p = DATA / CTX_FILES[leg][label]
    if not p.exists():
        return {}
    try:
        with p.open() as f:
            header = f.readline().strip().split(",")
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            lines = f.read().strip().splitlines()
        if not lines:
            return {}
        return dict(zip(header, lines[-1].split(",")))
    except Exception:
        return {}


def ctx_probs(leg, hdate):
    """Latest primary h5 probs for up/dn/abs2 on the leg's hazard date."""
    out = {}
    for lab in ("up", "dn", "abs2"):
        row = hazard_tail(leg, lab)
        if not row or (row.get("date") or "")[:10] != hdate:
            continue
        tag = "thb_" if leg == "thb" else ""
        for col in (f"p_{tag}{lab}_h5", f"p_{tag}{lab}_h1"):
            v = _f(row.get(col))
            if v is not None:
                out[col] = round(v, 5)
    return out


def market_px():
    """Latest XAU / USDTHB closes -> per-Baengold marks (best-effort)."""
    try:
        def last_close(name):
            lines = (DATA / name).read_text().strip().splitlines()
            return float(lines[-1].split(",")[1]) if lines else None
        xau = last_close("xau_usd.csv")
        fx = last_close("usd_thb.csv")
        if xau and fx:
            return {"xau_usd": round(xau, 2), "usd_thb": round(fx, 4),
                    "usd_bg": round(xau * 0.4729, 2),
                    "thb_bg": round(xau * 0.4729 * fx, 0)}
    except Exception:
        pass
    return {}


def dip_ladder():
    """DIPBUY suggestion payload — deeper rungs than ACCUMULATE."""
    return {
        "clip_bg": DIP_CLIP_BG,
        "side": "buy",
        "offsets_pct": [off for off, _ in DIP_BUY_RUNGS],
        "weights": [w for _, w in DIP_BUY_RUNGS],
        "rungs": [{"side": "buy", "offset_pct": off, "weight": w,
                   "bg": round(DIP_CLIP_BG * w, 2)}
                  for off, w in DIP_BUY_RUNGS],
        "note": ("deeper than ACCUMULATE 0/-0.4/-0.8% — capitulation "
                 "bounce conditioned on dn_h5 top-decile + ret5<-3% "
                 "(OPS-3330)"),
    }


def load_meta(today):
    try:
        m = json.loads(META_JSON.read_text())
        if m.get("first_run"):
            return m
    except Exception:
        pass
    m = {"first_run": today.isoformat(), "shadow_days": SHADOW_DAYS}
    try:
        META_JSON.write_text(json.dumps(m, indent=1))
    except Exception:
        pass
    return m


def shadow_keys():
    keys = set()
    try:
        for line in SHADOW_JSONL.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                keys.add((r.get("leg"), r.get("signal_date")))
    except Exception:
        pass
    return keys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-ledger", action="store_true",
                    help="evaluate + write state/shadow but skip "
                         "forecast-ledger prediction writes")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now(ICT).date()
    meta = load_meta(today)
    first_run = date.fromisoformat(meta["first_run"])
    shadow_days = int(meta.get("shadow_days") or SHADOW_DAYS)
    promote_after = (first_run + timedelta(days=shadow_days)
                     ).isoformat()
    mode = ("shadow" if (today - first_run).days < shadow_days
            else "live")

    frames = {}
    state = {"generated": datetime.now(timezone.utc).isoformat(),
             "mode": mode, "promote_after": promote_after,
             "first_run": meta["first_run"], "rule": {
                 "dn_model": "AB_combined_h5_hgb",
                 "top_decile": f"trailing252_pct>={TOP_DECILE}",
                 "ret5_max": RET5_MAX},
             "evidence": {"n": 105, "win_fwd5": 0.61,
                          "fwd5_mean_pct": 0.68,
                          "fwd10_mean_pct": 1.87,
                          "source": "OPS-3330 ~/gold-jump-spliced 35y"},
             "legs": {}, "recent_fires": []}
    fires = []          # (leg, signal_date, row dict) newest first
    signal_rows = []

    for leg in LEGS:
        df = leg_frame(leg)
        if df is None:
            state["legs"][leg] = {"error": "missing preds/hazard csv"}
            continue
        frames[leg] = df
        last = df.iloc[-1]
        sdate = str(df.index[-1].date())
        try:
            age = (today - df.index[-1].date()).days
        except Exception:
            age = 99
        hz = hazard_tail(leg, "dn")
        hdate = (hz.get("date") or "")[:10] or None
        latest = {
            "leg": leg, "signal_date": sdate,
            "hazard_date": hdate,
            "hazard_age_d": age,
            "p_dn_h5_hgb": _f(last["p"]),
            "score_dn_h5_pct": _f(last["score"]),
            "ret5": _f(last["ret5"]),
            "fired": bool(last["fired"]),
            "stale": age > STALE_DAYS,
        }
        if hdate:
            latest["ctx_probs"] = ctx_probs(leg, hdate)
        state["legs"][leg] = latest

        # full-history signal rows (preds jsonl consumers read)
        for d, r in df.iterrows():
            signal_rows.append({
                "leg": leg, "date": str(d.date()),
                "p_dn_h5_hgb": _f(r["p"]),
                "score_dn_h5_pct": _f(r["score"]),
                "ret5": _f(r["ret5"]),
                "fired": bool(r["fired"]),
            })
        # fire events for shadow log + recent list (newest first)
        fdf = df[df["fired"] > 0]
        for d, r in fdf.iloc[::-1].iterrows():
            fires.append((leg, str(d.date()), r))
    fires.sort(key=lambda t: t[1], reverse=True)

    # ---- gold_dip_signal.jsonl — full history, rewritten (idempotent)
    try:
        with SIGNAL_JSONL.open("w") as f:
            for r in signal_rows:
                f.write(json.dumps(r) + "\n")
    except Exception as e:
        print(f"gold_dip_signal: signal.jsonl write failed: {e}",
              file=sys.stderr)

    # ---- gold_dip_shadow.jsonl — append-only, deduped by (leg,date)
    seen = shadow_keys()
    px = market_px()
    new_shadow = []
    for leg, sdate, r in fires:
        if (leg, sdate) in seen:
            continue
        # a fire is "live" only when it sits on the leg's latest row —
        # older fires backfilled on first run are retro context.
        leg_latest = (str(frames[leg].index[-1].date())
                      if leg in frames else None)
        is_latest = sdate == leg_latest
        rec = {
            "at": datetime.now(timezone.utc).isoformat(),
            "leg": leg, "signal_date": sdate,
            "retro": not is_latest,
            "mode": mode,
            "p_dn_h5_hgb": _f(r["p"]),
            "score_dn_h5_pct": _f(r["score"]),
            "ret5": _f(r["ret5"]),
            "rule": ("dn_AB_combined_h5_hgb trailing252_pct>=0.9 "
                     "AND ret5<-0.03"),
            "evidence": state["evidence"],
            "ladder": dip_ladder(),
            "market": px,
        }
        new_shadow.append(rec)
        seen.add((leg, sdate))

    # recent fires = the newest fired rows across legs, whether or not
    # they were newly logged this run (shadow.jsonl dedupes appends;
    # the state file always reflects the latest known fires)
    state["recent_fires"] = [
        {"leg": leg, "signal_date": sdate,
         "score": _f(r["score"]), "ret5": _f(r["ret5"]),
         "retro": sdate != (str(frames[leg].index[-1].date())
                           if leg in frames else None)}
        for leg, sdate, r in fires[:RECENT_FIRES_N]]
    if new_shadow:
        try:
            with SHADOW_JSONL.open("a") as f:
                for rec in new_shadow:
                    f.write(json.dumps(rec, default=str) + "\n")
        except Exception as e:
            print(f"gold_dip_signal: shadow.jsonl append failed: {e}",
                  file=sys.stderr)
    state["market"] = px

    # ---- forecast-ledger prediction for a CURRENT fire only
    if not args.no_ledger:
        for leg, sdate, r in fires:
            if leg not in frames:
                continue
            if sdate != str(frames[leg].index[-1].date()):
                continue                      # retro — window passed
            legst = state["legs"].get(leg) or {}
            if legst.get("stale"):
                continue                      # don't fire on stale data
            snap = {
                "signal_date": sdate,
                "hazard_date": legst.get("hazard_date"),
                "p_dn_h5_hgb": _f(r["p"]),
                "score_dn_h5_pct": _f(r["score"]),
                "ret5": _f(r["ret5"]),
                "rule": ("dn_AB_combined_h5_hgb top-decile "
                         "(trailing252>=0.9) + ret5<-3%"),
                "strategy": THEORY_ID,
                "mode": mode,
            }
            snap.update(ctx_probs(leg, legst.get("hazard_date")))
            rec = fl.record_prediction(
                theory_id=THEORY_ID,
                variant_id=f"gold-dip-{leg}",
                producer=PRODUCER,
                asset=LEGS[leg]["asset"],
                action="GOLD-DIPBUY",
                direction="up",
                confidence_label="dip_conditioned",
                decision_timeframe="1d",
                horizons=["5d", "10d", "21d"],
                input_snapshot=snap,
                forecast_extra={
                    "regime": "dip_fire",
                    "leg": leg,
                    "levels": dip_ladder()["rungs"],
                    "shadow_mode": mode == "shadow",
                },
                dedupe_key=f"{THEORY_ID}:{leg}:{sdate}",
            )
            pid = (rec or {}).get("prediction_id")
            print(f"  ledger {leg}: GOLD-DIPBUY {sdate} "
                  f"{'[shadow]' if mode == 'shadow' else ''}"
                  f"{f' [{pid}]' if pid else ' [write failed]'}")

    try:
        STATE_JSON.write_text(json.dumps(state, indent=1, default=str))
    except Exception as e:
        print(f"gold_dip_signal: state.json write failed: {e}",
              file=sys.stderr)

    # ---- console digest
    bits = []
    for leg, st in state["legs"].items():
        if "error" in st:
            bits.append(f"{leg}: {st['error']}")
            continue
        fire = " FIRE" if st.get("fired") else ""
        stale = " STALE" if st.get("stale") else ""
        bits.append(
            f"{leg.upper()} {st['signal_date']} "
            f"p={st.get('p_dn_h5_hgb')} score={st.get('score_dn_h5_pct')} "
            f"ret5={st.get('ret5')}{fire}{stale}")
    print(f"gold_dip_signal {today} mode={mode} "
          f"(promotes {promote_after}): " + " | ".join(bits))
    nf = len(state["recent_fires"])
    if nf:
        print(f"  recent fires: {nf} (see gold_dip_shadow.jsonl)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
