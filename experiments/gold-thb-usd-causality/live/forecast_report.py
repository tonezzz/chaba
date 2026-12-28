#!/usr/bin/env python3
"""Forecast benchmark report — OPS-2434 / market-theory-reality-ledger.

Aggregates ~/gold-eval/forecast/{predictions,resolutions}.jsonl into:
  ~/gold-eval/forecast/report.md    full daily report (markdown)
  ~/gold-eval/forecast/report.json  machine-readable aggregate
  ada-cms-pages `market-theory-benchmark`  stable CMS page (via
      board-api /report create; best-effort, non-fatal)
  Telegram: one compact summary via tg_send (gold bot -> relay fallback),
      content-hash gated so an unchanged day does not spam.

Sections follow the design report (market-theory-reality-ledger-design
§6.1): scoreboard by horizon/theory, decision value, resolved-today,
confidence calibration, champion-vs-shadow, data health, trial ledger.

Run:  .venv/bin/python live/forecast_report.py   (from lab dir)
"""
import hashlib
import json
import math
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forecast_ledger as fl  # noqa: E402
import macro_ctx  # noqa: E402

try:
    import tg_send  # noqa: E402
except Exception:
    tg_send = None

OUT_DIR = fl.LEDGER_DIR
REPORT_MD = OUT_DIR / "report.md"
REPORT_JSON = OUT_DIR / "report.json"
TG_STATE = OUT_DIR / "tg_state.json"
DATA_DIR = HERE.parent / "data"
CMS_SLUG = "market-theory-benchmark"
CMS_TITLE = "Market theory benchmark — forecast vs reality"
BOARD_API = "https://idc03.taila0626a.ts.net:10000/report"
# public-readable mirror of the SET buy-zone table (wiki page is
# login-gated); ada-cms-pages slug set-buyzone-screen
WIKI_URL = "https://cms.surf-thailand.com/p/set-buyzone-screen"
MIN_N = 5            # below this, hit-rates are shown but flagged small
# friction ladder — eval_steps COSTS_RT convention
# (docs/kb/gold-trading-ylg.md): 0.15% = measured YLG spread + margin,
# 0.5%/1.0% = stress bounds for unmeasured legs (app quote, Paotang FX)
COST_LADDER = [0.0015, 0.005, 0.010]
ICT = timezone(timedelta(hours=7))


def wilson(k, n, z=1.96):
    if not n:
        return (None, None)
    p = k / n
    den = 1 + z * z / n
    c = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - half) / den), min(1.0, (c + half) / den))


def pct(x, nd=1):
    return f"{x * 100:.{nd}f}%" if x is not None else "n/a"


def regime_key(p):
    """Regime-split bucket for a prediction (BEN-2588 follow-up).

    Gold preds: forecast.regime + bear_comp bucket from the snapshot
    (bear_lo <0.5 / bear_mid <0.8 / bear_hi >=0.8 — the jh_bear_score
    thresholds). SET preds: idx_above (index vs SMA200) hostility flag.
    Older preds without these snapshot fields fall back to the regime
    label alone."""
    snap = p.get("input_snapshot") or {}
    fc = p.get("forecast") or {}
    bear = snap.get("bear")
    if bear is not None:
        try:
            b = float(bear)
            bk = ("bear_hi" if b >= 0.8
                  else "bear_mid" if b >= 0.5 else "bear_lo")
        except (TypeError, ValueError):
            bk = "bear_?"
        # "/" not "|" — regime_cells keys are "tid|rk|h" and split("|")
        # must yield exactly 3 (crashed forecast_report 2026-12-17/18)
        return f"{fc.get('regime') or 'na'}/{bk}"
    ia = snap.get("idx_above")
    if ia is not None:
        return f"idx_{'above' if ia else 'below'}"
    # legacy theories carry regime inside input_snapshot, not forecast
    return fc.get("regime") or snap.get("regime") or None


def build_aggregate(preds, ress):
    """Join predictions to their resolutions; return aggregate dict."""
    by_pid = {p["prediction_id"]: p for p in preds}
    res_by_key = {}
    for r in ress:
        res_by_key[(r.get("prediction_id"), r.get("horizon"))] = r

    # per (theory_id, horizon) stats
    cells = {}
    for (pid, h), r in res_by_key.items():
        p = by_pid.get(pid)
        if not p or r.get("status") != "resolved":
            continue
        key = (p.get("theory_id") or "?", h)
        c = cells.setdefault(key, {
            "n": 0, "hits": 0, "dec_bp": [], "fwd_ret": [],
            "opp_bp": [], "invalid": 0})
        c["n"] += 1
        sc = r.get("scores") or {}
        if sc.get("direction_correct") is not None:
            c["hits"] += int(sc["direction_correct"])
        oc = r.get("outcome") or {}
        if oc.get("decision_value_bp_net") is not None:
            c["dec_bp"].append(oc["decision_value_bp_net"])
        if oc.get("forward_return_pct") is not None:
            c["fwd_ret"].append(oc["forward_return_pct"])
        if oc.get("opportunity_cost_bp") is not None:
            c["opp_bp"].append(oc["opportunity_cost_bp"])
    # level-fill stats per (theory, horizon) — rung ladders (BEN-2588)
    lf_cells = {}
    for (pid, h), r in res_by_key.items():
        p = by_pid.get(pid)
        if not p or r.get("status") != "resolved":
            continue
        fills = ((r.get("outcome") or {}).get("level_fills")) or []
        if not fills:
            continue
        key = (p.get("theory_id") or "?", h)
        c = lf_cells.setdefault(key, {"buy_n": 0, "buy_hit": 0,
                                      "sell_n": 0, "sell_hit": 0})
        for f in fills:
            if f.get("side") == "buy":
                c["buy_n"] += 1
                c["buy_hit"] += int(bool(f.get("filled")))
            elif f.get("side") == "sell":
                c["sell_n"] += 1
                c["sell_hit"] += int(bool(f.get("filled")))

    # regime-split cells — same stats conditioned on regime context
    # (BEN-2588: 'does the advisor work in regime X under bear Y')
    regime_cells = {}
    for (pid, h), r in res_by_key.items():
        p = by_pid.get(pid)
        if not p or r.get("status") != "resolved":
            continue
        rk = regime_key(p)
        if not rk:
            continue
        key = (p.get("theory_id") or "?", rk, h)
        c = regime_cells.setdefault(key, {
            "n": 0, "hits": 0, "dec_bp": [], "fwd_ret": []})
        c["n"] += 1
        sc = r.get("scores") or {}
        if sc.get("direction_correct") is not None:
            c["hits"] += int(sc["direction_correct"])
        oc = r.get("outcome") or {}
        if oc.get("decision_value_bp_net") is not None:
            c["dec_bp"].append(oc["decision_value_bp_net"])
        if oc.get("forward_return_pct") is not None:
            c["fwd_ret"].append(oc["forward_return_pct"])

    # directional-only hit pooled by horizon — flat HOLD calls score
    # direction-miss whenever |ret|>band, which makes the pooled hit%
    # look alarming ("1d 0.0%") while saying nothing about signal
    # quality. TG digest shows both numbers.
    dir_hit = {}
    for (pid, h), r in res_by_key.items():
        p = by_pid.get(pid)
        if not p or r.get("status") != "resolved":
            continue
        if ((p.get("forecast") or {}).get("direction")) not in (
                "up", "down"):
            continue
        sc = r.get("scores") or {}
        if sc.get("direction_correct") is None:
            continue
        c = dir_hit.setdefault(h, {"n": 0, "hits": 0})
        c["n"] += 1
        c["hits"] += int(sc["direction_correct"])

    # cost sensitivity — directional resolutions re-scored on the
    # eval_steps COSTS_RT ladder (docs/kb/gold-trading-ylg.md). dec_bp
    # is linear in cost: s*ret*100 - cost*1e4, so gross edge recomputes
    # at any friction. HOLD/flat exempt — no roundtrip is paid.
    cost_sens = {}  # horizon -> {"n": int, "gross_bp": [s*ret*100]}
    for (pid, h), r in res_by_key.items():
        p = by_pid.get(pid)
        if not p or r.get("status") != "resolved":
            continue
        direction = ((p.get("forecast") or {}).get("direction"))
        if direction not in ("up", "down"):
            continue
        ret = ((r.get("outcome") or {})
               .get("forward_return_pct"))
        if ret is None:
            continue
        s = 1.0 if direction == "up" else -1.0
        c = cost_sens.setdefault(h, {"n": 0, "gross_bp": []})
        c["n"] += 1
        c["gross_bp"].append(s * ret * 100.0)

    # invalid count per theory
    invalid_by_theory = {}
    for (pid, h), r in res_by_key.items():
        if r.get("status") == "invalid":
            p = by_pid.get(pid)
            tid = (p or {}).get("theory_id") or "?"
            invalid_by_theory[tid] = invalid_by_theory.get(tid, 0) + 1

    # calibration by confidence label (pooled across horizons)
    cal = {}
    for (pid, h), r in res_by_key.items():
        p = by_pid.get(pid)
        if not p or r.get("status") != "resolved":
            continue
        lab = ((p.get("forecast") or {}).get("confidence_label")) or "?"
        c = cal.setdefault(lab, {"n": 0, "hits": 0})
        sc = r.get("scores") or {}
        if sc.get("direction_correct") is not None:
            c["n"] += 1
            c["hits"] += int(sc["direction_correct"])

    # open / due bookkeeping
    now = datetime.now(timezone.utc)
    open_preds = []
    for p in preds:
        pid = p.get("prediction_id")
        horizons = p.get("horizons") or []
        n_done = sum(1 for h in horizons
                     if (pid, h) in res_by_key)
        if n_done >= len(horizons):
            continue
        open_preds.append({
            "prediction_id": pid,
            "theory_id": p.get("theory_id"),
            "variant_id": p.get("variant_id"),
            "producer": p.get("producer"),
            "created_ts": p.get("created_ts"),
            "action": (p.get("forecast") or {}).get("action"),
            "horizons_done": n_done, "horizons_total": len(horizons),
        })
    resolved_today = [r for r in ress
                      if (r.get("resolved_ts") or "")[:10]
                      == now.date().isoformat()]
    predicted_today = [p for p in preds
                       if (p.get("created_ts") or "")[:10]
                       == now.date().isoformat()]

    return {
        "cells": {f"{t}|{h}": v for (t, h), v in cells.items()},
        "level_fills": {f"{t}|{h}": v for (t, h), v
                        in lf_cells.items()},
        "regime_cells": {f"{t}|{rk}|{h}": v for (t, rk, h), v
                         in regime_cells.items()},
        "cost_sensitivity": {
            h: {"n": c["n"],
                "mean_dec_bp": {
                    f"{cost:g}": round(
                        sum(g - cost * 1e4 for g in c["gross_bp"])
                        / len(c["gross_bp"]), 2)
                    for cost in COST_LADDER}}
            for h, c in cost_sens.items() if c["gross_bp"]},
        "calibration": cal,
        "dir_hit": dir_hit,
        "invalid_by_theory": invalid_by_theory,
        "open": open_preds,
        "n_predictions": len(preds),
        "n_resolutions": len(ress),
        "resolved_today": len(resolved_today),
        "predicted_today": len(predicted_today),
        "generated": now.isoformat(),
    }


# --- OPS-0140 lane scoreboard -----------------------------------------
# portfolio-overlay-design.md §5: the ~12 gold theories are ~3 families
# on ONE XAU series — pooled as a single "gold" lane, not 12 votes.
# §2 evidence gates: probe = >=30 resolved predictions w/ positive net
# expectancy (each theory's own cost_model already netted into
# decision_value_bp_net) OR >=20 closed shadow trades PF>1.3.
# dec_bp pools all resolved horizons per lane — horizon mix noted in
# the report; the gate counts distinct resolved PREDICTIONS.

def _lane_of(tid):
    if not tid:
        return None
    if tid.startswith("gold-"):
        return "gold"
    if tid == "set-buy-zone-ladder":
        return "set-screen"
    if tid == "dr80-buy-zone-ladder":
        return "dr80"
    return tid


TRAIL_TRADES = OUT_DIR / "set_trail_trades.jsonl"
TRAIL_STATE = OUT_DIR / "set_trail_state.json"
PROBE_DIR = Path.home() / "gold-eval" / "probe"
# lane -> probe state file
LANE_PROBES = {"gold": "gld_probe_state.json",
               "set-trails": "set_trail_probe_state.json"}
LANE_TRAIL_VARIANT = "ZT12_stop"   # the variant carrying the probe
TRAIL_LIVE_SINCE = "2026-12-15"    # overlay ship date (e6f113400aa)


def _pf_stats(recs):
    """PF/mean over a list of ret_net_pct values."""
    gw = sum(r for r in recs if r > 0)
    gl = sum(abs(r) for r in recs if r <= 0)
    return {"n": len(recs),
            "pf": round(gw / gl, 2) if gl > 0 else None,
            "mean_ret": round(sum(recs) / len(recs), 2) if recs else None}


def _trail_stats():
    """Closed-trade stats per variant from set_trail_trades.jsonl.

    The file is the FULL-history backtest recomputed daily — split
    into full-history (context) and live cohort (entries on/after
    TRAIL_LIVE_SINCE; the only part that counts as shadow evidence).
    """
    full, live = {}, {}
    try:
        lines = TRAIL_TRADES.read_text().splitlines()
    except FileNotFoundError:
        lines = []
    for line in lines:
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("open"):
            continue
        v = r.get("variant") or "?"
        ret = float(r.get("ret_net_pct") or 0.0)
        full.setdefault(v, []).append(ret)
        if (r.get("entry_date") or "") >= TRAIL_LIVE_SINCE:
            live.setdefault(v, []).append(ret)
    out = {v: {"full": _pf_stats(rs), "live": _pf_stats(
        live.get(v, []))} for v, rs in full.items()}
    # open counts from the overlay state
    try:
        st = json.loads(TRAIL_STATE.read_text())
        open_n = {v: len(vs) for v, vs in st.items() if vs}
    except Exception:
        open_n = {}
    return out, open_n


def _probe_state(name):
    try:
        return json.loads((PROBE_DIR / name).read_text())
    except Exception:
        return None


# --- lane QC grades (backtest_qc battery, compact form) ---------------
# lesson-d938ec42649b institutionalized into the daily scoreboard:
# every lane with a trade ledger gets a qc verdict so edge decay /
# mirages / cost-fragility surface in the digest, not just in ad-hoc
# audits. Lanes without trade ledgers (prediction-level: gold
# variants, set-screen, dr80) show "—" — QC applies to trade P&L.
QC_INDEX = HERE.parent / "data" / "set50.csv"
QC_LANES = {"set-trails": (TRAIL_TRADES, LANE_TRAIL_VARIANT)}
QC_MIN_TRADES = 30


def _qc_regime():
    """[(date, idx_above_sma200)] from the SET50 benchmark CSV."""
    try:
        import csv
        pts = []
        with open(QC_INDEX) as f:
            for r in csv.DictReader(f):
                pts.append((r["date"], float(r["close"])))
        pts.sort()
        closes = [c for _, c in pts]
        out = []
        for i, (d, c) in enumerate(pts):
            if i >= 199:
                out.append((d, c > sum(closes[i - 199:i + 1]) / 200))
        return out
    except Exception:
        return []


def _qc_era(entry):
    try:
        y = int(str(entry)[:4])
    except Exception:
        return "unknown"
    return ("<=2005" if y <= 2005 else "2006-15" if y <= 2015
            else "2016-25" if y <= 2025 else "2026+")


def _lane_qc():
    """QC verdict per lane from its trade ledger (stdlib-only)."""
    import bisect
    reg = _qc_regime()
    reg_dates = [d for d, _ in reg]

    def regime(d):
        i = bisect.bisect_right(reg_dates, d) - 1
        return reg[i][1] if i >= 0 else None

    out = {}
    for lane, (path, variant) in QC_LANES.items():
        try:
            rows = [json.loads(l) for l in
                    path.read_text().splitlines() if l.strip()]
        except Exception:
            continue
        ts = [r for r in rows if not r.get("open")
              and r.get("variant") == variant
              and r.get("ret_net_pct") is not None]
        if len(ts) < QC_MIN_TRADES:
            out[lane] = {"verdict": "thin", "n": len(ts)}
            continue
        net = sorted(float(r["ret_net_pct"]) for r in ts)
        gross = [float(r.get("ret_gross_pct")
                       or r["ret_net_pct"]) for r in ts]
        mean = sum(net) / len(net)
        ex5 = (sum(net[:-5]) / len(net[:-5])) if len(net) > 5 else mean
        keep5 = ex5 / mean if mean else 0.0
        c06 = sum(g - 0.60 for g in gross) / len(gross)
        eras = {}
        for r in ts:
            eras.setdefault(_qc_era(r.get("entry_date")),
                            []).append(float(r["ret_net_pct"]))
        era_means = {e: sum(v) / len(v) for e, v in eras.items()}
        worst_era = min(era_means.values()) if era_means else None
        regs = {}
        for r in ts:
            g = regime(str(r.get("entry_date") or "")[:10])
            if g is not None:
                regs.setdefault(g, []).append(float(r["ret_net_pct"]))
        reg_means = {g: sum(v) / len(v) for g, v in regs.items()}
        if mean <= 0:
            verdict = "fail"
        elif (keep5 < 0.7 or c06 <= 0
              or (worst_era is not None and worst_era <= 0)):
            verdict = "warn"
        else:
            verdict = "pass"
        decay = (worst_era is not None and mean > 0
                 and worst_era < 0.5 * mean)
        out[lane] = {
            "verdict": verdict + ("·decay" if decay else ""),
            "n": len(ts), "mean": round(mean, 2),
            "exbest5": round(keep5, 2), "cost06": round(c06, 2),
            "worst_era": round(worst_era, 2)
            if worst_era is not None else None,
            "regimes": {("above" if g else "below"):
                        round(m, 2) for g, m in reg_means.items()},
        }
    return out


def build_lanes(preds, ress):
    """Roll predictions+resolutions+shadow ledgers+probes up to lanes."""
    res_by_key = {(r.get("prediction_id"), r.get("horizon")): r
                  for r in ress}
    lanes = {}
    for p in preds:
        lane = _lane_of(p.get("theory_id"))
        if not lane:
            continue
        L = lanes.setdefault(lane, {
            "n_preds": 0, "resolved_pids": set(), "dec_bp": [],
            "hits": 0, "hit_n": 0, "theories": set()})
        L["n_preds"] += 1
        L["theories"].add(p.get("theory_id"))
        pid = p.get("prediction_id")
        for h in (p.get("horizons") or []):
            r = res_by_key.get((pid, h))
            if not r or r.get("status") != "resolved":
                continue
            L["resolved_pids"].add(pid)
            oc = r.get("outcome") or {}
            if oc.get("decision_value_bp_net") is not None:
                L["dec_bp"].append(oc["decision_value_bp_net"])
            sc = r.get("scores") or {}
            if sc.get("direction_correct") is not None:
                L["hit_n"] += 1
                L["hits"] += int(sc["direction_correct"])

    trail_stats, trail_open = _trail_stats()
    for lane, L in lanes.items():
        L["n_resolved_preds"] = len(L["resolved_pids"])
        L["mean_dec_bp"] = (round(sum(L["dec_bp"]) / len(L["dec_bp"]), 2)
                            if L["dec_bp"] else None)
        L["hit_rate"] = (round(L["hits"] / L["hit_n"], 3)
                         if L["hit_n"] else None)
        L["theories"] = sorted(L["theories"])
        del L["resolved_pids"], L["dec_bp"]

    # trails lane — not prediction-based; stats from the shadow ledger.
    # Gate evidence = LIVE cohort only (entries >= TRAIL_LIVE_SINCE);
    # full-history PF is context, not OOS proof.
    tv = trail_stats.get(LANE_TRAIL_VARIANT) or {}
    live_st = tv.get("live") or {}
    full_st = tv.get("full") or {}
    lanes["set-trails"] = {
        "n_preds": 0, "n_resolved_preds": 0,
        "theories": ["set_trail_overlay (shadow)"],
        "trail_variant": LANE_TRAIL_VARIANT,
        "trail_closed": live_st.get("n", 0),
        "trail_pf": live_st.get("pf"),
        "trail_mean_ret_pct": live_st.get("mean_ret"),
        "trail_pf_full": full_st.get("pf"),
        "trail_n_full": full_st.get("n", 0),
        "trail_open": trail_open,
        "mean_dec_bp": None, "hit_rate": None,
    }

    # probes + evidence grade (§2 gates)
    qc_map = _lane_qc()
    for lane, fname in LANE_PROBES.items():
        ps = _probe_state(fname)
        L = lanes.setdefault(lane, {"n_preds": 0,
                                    "n_resolved_preds": 0,
                                    "theories": []})
        L["probe"] = ({"eq": ps.get("eq"), "pos": ps.get("pos"),
                       "n_trades": ps.get("n_trades"),
                       "cash": ps.get("cash")}
                      if ps else None)
        if lane in qc_map:
            L["qc"] = qc_map[lane]
    for lane, L in lanes.items():
        pred_gate = (L.get("n_resolved_preds", 0) >= 30
                     and (L.get("mean_dec_bp") or -1) > 0)
        trail_gate = (lane == "set-trails"
                      and (L.get("trail_closed") or 0) >= 20
                      and (L.get("trail_pf") or 0) > 1.3)
        if L.get("probe"):
            L["grade"] = ("probing·gate-pass" if pred_gate or trail_gate
                          else "probing·gate-open")
        elif pred_gate or trail_gate:
            L["grade"] = "probe-eligible"
        elif (L.get("n_resolved_preds", 0) >= 30
              and (L.get("mean_dec_bp") or 0) <= 0):
            L["grade"] = "watch-negative"
        else:
            L["grade"] = "shadow"
    return lanes


def render_md(agg, theories, preds=None):
    L = [f"# {CMS_TITLE}", "",
         f"Generated {agg['generated']} by forecast_report.py "
         "(OPS-2434). Source ledger: `~/gold-eval/forecast/` "
         "(JSONL canonical + Postgres mirror).", ""]
    L += _ladder_md(gold_ladder(preds))
    L += _dip_md(_dip_state())
    # scoreboard
    H_ORDER = {h: i for i, h in enumerate(
        ("12h", "1d", "3d", "5d", "10d", "21d", "63d"))}
    L += ["## Scoreboard — forecast quality by theory × horizon", "",
          "| theory | horizon | n | hit% | Wilson 95% | mean fwd% | "
          "mean dec.value bp |", "|---|---|---|---|---|---|---|"]
    def _cell_key(key):
        tid, h = key.split("|")
        return (tid, H_ORDER.get(h, 99))
    for key in sorted(agg["cells"], key=_cell_key):
        tid, h = key.split("|")
        c = agg["cells"][key]
        if not c["n"]:
            continue
        lo, hi = wilson(c["hits"], c["n"])
        hr = c["hits"] / c["n"]
        flag = " <5" if c["n"] < MIN_N else ""
        dec = (sum(c["dec_bp"]) / len(c["dec_bp"]) if c["dec_bp"] else None)
        fwd = (sum(c["fwd_ret"]) / len(c["fwd_ret"])
               if c["fwd_ret"] else None)
        dec_s = f"{dec:+.1f}" if dec is not None else "n/a"
        fwd_s = f"{fwd:+.2f}" if fwd is not None else "n/a"
        L.append(f"| {tid} | {h} | {c['n']}{flag} | {pct(hr)} | "
                 f"{pct(lo)}–{pct(hi)} | {fwd_s} | {dec_s} |")
    if not agg["cells"]:
        L.append("| — | — | 0 | — | — | — | — |")
    L.append("")
    # calibration
    L += ["## Calibration — confidence label vs realised hit", "",
          "| label | n | hit% |", "|---|---|---|"]
    for lab in sorted(agg["calibration"]):
        c = agg["calibration"][lab]
        if c["n"]:
            L.append(f"| {lab} | {c['n']} | {pct(c['hits'] / c['n'])} |")
    L.append("")
    # cost sensitivity — does directional edge survive real friction?
    if agg.get("cost_sensitivity"):
        L += ["## Cost sensitivity — directional edge vs friction", "",
              "Mean dec.bp recomputed at the eval_steps COSTS_RT "
              "ladder; directional predictions only (HOLD/flat pays "
              "no roundtrip). 0.15% = measured YLG board spread + "
              "margin; 0.5%/1.0% = stress bounds for unmeasured legs "
              "(app quote, Paotang FX settlement).",
              "",
              "| horizon | n | @0.15% | @0.5% | @1.0% |",
              "|---|---|---|---|---|"]
        for h in sorted(agg["cost_sensitivity"],
                        key=lambda x: H_ORDER.get(x, 99)):
            c = agg["cost_sensitivity"][h]
            decs = c["mean_dec_bp"]
            cells = " | ".join(
                f"{decs.get(f'{cost:g}', 0):+.1f}"
                for cost in COST_LADDER)
            L.append(f"| {h} | {c['n']} | {cells} |")
        L.append("")
    # level fills (rung ladders — BEN-2588)
    if agg.get("level_fills"):
        L += ["## Level fills — rung ladders (close-only, conservative)",
              "",
              "| theory | horizon | buy fill% | sell fill% |",
              "|---|---|---|---|"]
        for key in sorted(agg["level_fills"], key=_cell_key):
            tid, h = key.split("|")
            c = agg["level_fills"][key]
            bs = (f"{pct(c['buy_hit'] / c['buy_n'])} (n={c['buy_n']})"
                  if c["buy_n"] else "—")
            ss = (f"{pct(c['sell_hit'] / c['sell_n'])} (n={c['sell_n']})"
                  if c["sell_n"] else "—")
            L.append(f"| {tid} | {h} | {bs} | {ss} |")
        L.append("")
    # regime splits — does the advisor work in regime X under bear Y
    if agg.get("regime_cells"):
        L += ["## Regime splits — hit% / dec.value bp by context", "",
              "Gold: `regime/bear_bucket` (bear_lo<0.5, mid<0.8, "
              "hi>=0.8). SET: `idx_above`/`idx_below` SMA200. "
              "Cells <5 flagged.", "",
              "| theory | regime | horizon | n | hit% | mean dec bp |",
              "|---|---|---|---|---|---|"]
        for key in sorted(agg["regime_cells"],
                          key=lambda k: (k.split("|")[0],
                                         k.split("|")[1],
                                         H_ORDER.get(k.split("|")[2],
                                                     99))):
            tid, rk, h = key.split("|")
            c = agg["regime_cells"][key]
            if not c["n"]:
                continue
            flag = " <5" if c["n"] < MIN_N else ""
            hr = c["hits"] / c["n"] if c["n"] else None
            dec = (sum(c["dec_bp"]) / len(c["dec_bp"])
                   if c["dec_bp"] else None)
            dec_s = f"{dec:+.1f}" if dec is not None else "n/a"
            L.append(f"| {tid} | {rk} | {h} | {c['n']}{flag} | "
                     f"{pct(hr)} | {dec_s} |")
        L.append("")
    # champion vs shadow
    L += ["## Champion vs shadow (theories.json)", "",
          "| theory | status | spec | resolved | invalid |", "|---|---|---|---|---|"]
    res_count = {}
    for key, c in agg["cells"].items():
        tid = key.split("|")[0]
        res_count[tid] = res_count.get(tid, 0) + c["n"]
    for tid, meta in sorted(theories.items()):
        L.append(f"| {tid} | {meta.get('status', '?')} | "
                 f"{meta.get('spec_version', '?')} | "
                 f"{res_count.get(tid, 0)} | "
                 f"{agg['invalid_by_theory'].get(tid, 0)} |")
    L.append("")
    # lane scoreboard — OPS-0140 overlay: theories pooled into lanes,
    # evidence graded vs the §2 probe gates
    if agg.get("lanes"):
        L += ["## Lane scoreboard — OPS-0140 evidence gates", "",
              "Theories pooled per portfolio-overlay-design §5 "
              "(gold variants = one XAU signal). dec.bp pools all "
              "resolved horizons, net of each theory's own cost "
              "model. Gates: probe = ≥30 resolved preds w/ mean "
              "dec.bp>0, or ≥20 closed trail trades PF>1.3.", "",
              "| lane | grade | preds | resolved | mean dec bp | "
              "hit% | trail PF | probe eq | qc |",
              "|---|---|---|---|---|---|---|---|---|"]
        for lane in sorted(agg["lanes"]):
            b = agg["lanes"][lane]
            pf = b.get("trail_pf")
            pf_s = f"{pf:.2f}" if pf is not None else "—"
            tr_n = b.get("trail_closed")
            fpf = b.get("trail_pf_full")
            fn = b.get("trail_n_full") or 0
            tr_s = (f"{pf_s} live n={tr_n}"
                    + (f" (hist {fpf:.2f} n={fn})"
                       if fpf is not None else "")
                    if tr_n or fn else "—")
            pe = b.get("probe") or {}
            eq_s = (f"{pe['eq']:.3f}" if pe.get("eq") is not None
                    else "—")
            pos_s = f" {pe['pos']}pos" if pe.get("pos") else ""
            dec = b.get("mean_dec_bp")
            dec_s = f"{dec:+.1f}" if dec is not None else "—"
            hr = b.get("hit_rate")
            hr_s = pct(hr) if hr is not None else "—"
            nres = (f"{b.get('n_resolved_preds', 0)}/"
                    f"{b.get('n_preds', 0)}")
            qc = b.get("qc") or {}
            qc_s = (f"{qc.get('verdict', '?')} n={qc.get('n', 0)}"
                    if qc else "—")
            L.append(f"| {lane} | {b.get('grade', '?')} | "
                     f"{b.get('n_preds', 0)} | {nres} | {dec_s} | "
                     f"{hr_s} | {tr_s} | {eq_s}{pos_s} | {qc_s} |")
        L.append("")
    # health
    open_n = len(agg["open"])
    L += ["## Data health", "",
          f"- predictions on file: {agg['n_predictions']} "
          f"({agg['predicted_today']} today)",
          f"- resolutions on file: {agg['n_resolutions']} "
          f"({agg['resolved_today']} today)",
          f"- predictions with open horizons: {open_n}",
          ""]
    return "\n".join(L)


def _jload(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return None


def _verdict(ensx, ext):
    """Champion regime_action() thresholds -> word for the digest."""
    if ensx is None:
        return "NO_DATA"
    if ensx >= 0.9 and ext is not None and ext >= 0.9:
        return "HOT_EXT"
    if ensx < 0.5:
        return "COLD"
    return "NEUTRAL"


# --- today's gold ladder (suggestion report block) ---
# Resolves the champion theory's emitted rung offsets to absolute
# THB/BG prices for a pilot clip, alongside the jump-hazard
# expectation. USD/BG = XAU(USD/oz) * 0.4729 (eval_steps convention);
# THB/BG = USD/BG * USDTHB.
GOLD_THEORY = "gold-jump-hazard-regime"
GOLD_CLIP_BG = 5.0
XAU_USD_PER_BG = 0.4729


def _csv_last_row(path):
    try:
        lines = Path(path).read_text().strip().splitlines()
        return lines[-1].split(",") if lines else None
    except Exception:
        return None


def gold_market():
    """-> (xau_usd, usdthb, thb_per_bg) from latest daily closes."""
    try:
        x = _csv_last_row(DATA_DIR / "xau_usd.csv")
        f = _csv_last_row(DATA_DIR / "usd_thb.csv")
        if not x or not f:
            return None
        xau, fx = float(x[1]), float(f[1])
        return xau, fx, xau * XAU_USD_PER_BG * fx
    except Exception:
        return None


def gold_hazard_latest():
    """Latest jump_hazard_thb_abs2.csv row -> jump-expectation dict."""
    import csv as _csv
    try:
        with open(DATA_DIR / "jump_hazard_thb_abs2.csv") as fh:
            rows = list(_csv.DictReader(fh))
        if not rows:
            return {}
        r = rows[-1]
        out = {"date": r.get("date")}
        for k in ("p_thb_abs2_h1", "p_thb_abs2_h5", "score_h1",
                  "score_h5", "score_ensx_h5", "streak_h5"):
            try:
                out[k] = float(r[k])
            except Exception:
                pass
        return out
    except Exception:
        return {}


def gold_ladder(preds):
    """Champion theory's latest THB-leg suggestion resolved to absolute
    THB/BG rungs sized on a GOLD_CLIP_BG pilot clip."""
    mkt = gold_market()
    hz = gold_hazard_latest()
    cands = [p for p in (preds or [])
             if (p.get("theory_id") or "") == GOLD_THEORY]
    thb = [p for p in cands
           if (p.get("forecast") or {}).get("leg") == "thb"
           or p.get("asset") == "XAU_THB_BG"]
    pred = (thb or cands or [None])[-1]
    f = (pred or {}).get("forecast") or {}
    px = mkt[2] if mkt else None
    rungs = []
    for lv in f.get("levels") or []:
        try:
            off = float(lv.get("offset_pct"))
            w = float(lv.get("weight") or 0)
        except Exception:
            continue
        rungs.append({
            "side": lv.get("side"), "offset_pct": off, "weight": w,
            "px_thb_bg": px * (1 + off / 100) if px else None,
            "bg": GOLD_CLIP_BG * w,
        })
    return {"market": mkt, "hazard": hz,
            "action": f.get("action") or ("NO_PRED" if not pred else "?"),
            "regime": f.get("regime"),
            "pred_ts": (pred or {}).get("created_ts"),
            "levels": rungs}


def _ladder_tg(lad):
    """Compact GOLD-LADDER line for the desk digest."""
    hz = lad["hazard"]
    jmp = ""
    if hz.get("p_thb_abs2_h5") is not None:
        jmp = (f"jmp5 {hz['p_thb_abs2_h5'] * 100:.0f}%"
               f" scr{hz.get('score_h5', 0):.2f}")
    px = lad["market"][2] if lad["market"] else None
    sides = {}
    for r in lad["levels"]:
        sides.setdefault(r["side"], []).append(r)
    seg = []
    for side in ("buy", "sell"):
        rs = sides.get(side)
        if not rs or px is None:
            continue
        pxs = "/".join(f"{r['px_thb_bg']:,.0f}" for r in rs)
        bgs = "/".join(f"{r['bg']:.1f}" for r in rs)
        seg.append(f"{side} {pxs} ({bgs}BG)")
    body = " ".join(seg) if seg else (f"px ฿{px:,.0f}" if px else "")
    return (f"GOLD-LADDER {lad['action']} {body} {jmp}".rstrip())


def _ladder_md(lad):
    """Markdown section for report.md / CMS page."""
    mkt, hz = lad["market"], lad["hazard"]
    if not mkt and not hz:
        return []
    L = ["## Today's gold ladder", ""]
    if mkt:
        xau, fx, px = mkt
        L.append(f"Mark: XAU ${xau:,.2f} × USD/THB {fx:,.2f} "
                 f"→ **฿{px:,.0f}/BG** (USD/BG ${xau * XAU_USD_PER_BG:,.0f}). "
                 f"Champion `{GOLD_THEORY}` latest suggestion: "
                 f"**{lad['action']}** (regime `{lad['regime'] or '-'}`, "
                 f"pred {str(lad['pred_ts'] or '-')[:10]}), "
                 f"rungs sized on a {GOLD_CLIP_BG:.0f} BG pilot clip.")
        L.append("")
    if lad["levels"]:
        L += ["| side | offset | ฿/BG | BG | THB |",
              "|---|---|---|---|---|"]
        for r in lad["levels"]:
            if r["px_thb_bg"] is None:
                continue
            L.append(f"| {r['side']} | {r['offset_pct']:+.1f}% "
                     f"| {r['px_thb_bg']:,.0f} | {r['bg']:.1f} "
                     f"| {r['px_thb_bg'] * r['bg']:,.0f} |")
        L.append("")
    if hz:
        L.append("Jump expectation (THB leg, "
                 f"{hz.get('date', '?')}): "
                 f"P(|move|>2%/5d)={hz.get('p_thb_abs2_h5', 0) * 100:.1f}%, "
                 f"P(|move|>2%/1d)={hz.get('p_thb_abs2_h1', 0) * 100:.1f}%, "
                 f"score_h5={hz.get('score_h5', 0):.2f}, "
                 f"ensx_h5={hz.get('score_ensx_h5', 0):.2f}, "
                 f"streak_h5={hz.get('streak_h5', 0):.0f}.")
        L.append("")
    return L


# --- conditioned dip-buy signal (OPS-3330 / gold-dip-conditioned-accumulate)
# live/gold_dip_signal.py writes gold_dip_state.json each run; this
# section renders the rule state + would-have-fired ladder. Shadow-first:
# while state.mode == "shadow" fires are logged but NOT promoted to the
# TG desk digest — the hint line only appears once mode flips "live".
DIP_STRATEGY = "gold-dip-conditioned-accumulate"
DIP_STATE = OUT_DIR / "gold_dip_state.json"


def _dip_state():
    return _jload(DIP_STATE) or {}


def _dip_fired_now(dip):
    """Legs whose LATEST scoring row currently satisfies the rule."""
    out = []
    for leg, st in (dip.get("legs") or {}).items():
        if st.get("fired") and not st.get("stale"):
            out.append((leg, st))
    return out


def _dip_ladder_rows():
    """Dip-buy rungs resolved to absolute prices off the current mark.

    Same mark conventions as gold_ladder: USD/BG = XAU*0.4729,
    THB/BG = USD/BG * USDTHB. Returns [] when no market px."""
    mkt = gold_market()
    if not mkt:
        return []
    xau, fx, thb_bg = mkt
    usd_bg = xau * XAU_USD_PER_BG
    # offsets/weights mirror gold_dip_signal.DIP_BUY_RUNGS — deeper
    # than ACCUMULATE (0/-0.4/-0.8%) on a 5 BG clip
    rungs = [(-1.0, 0.4, 2.0), (-2.0, 0.3, 1.5), (-3.0, 0.3, 1.5)]
    out = []
    for off, w, bg in rungs:
        out.append({"offset_pct": off, "weight": w, "bg": bg,
                    "px_usd_bg": usd_bg * (1 + off / 100),
                    "px_thb_bg": thb_bg * (1 + off / 100)})
    return out


def _dip_md(dip):
    """Markdown section for report.md / CMS page."""
    legs = dip.get("legs") or {}
    if not legs:
        return []
    mode = dip.get("mode") or "shadow"
    L = ["## Gold dip-buy — conditioned down-jump hazard "
         f"({DIP_STRATEGY})", ""]
    L.append("Rule: `dn_AB_combined_h5_hgb` top-decile "
             "(trailing-252d score ≥0.90) AND `ret5` < -3% — "
             "capitulation/bounce conditioned edge (OPS-3330). "
             "Backtest 35y USD leg: n=105, 61% fwd5 win, "
             "+0.68%/5d, +1.87%/10d, ~3 fires/yr. THB leg runs the "
             "same rule on `AB_thb_combined_h5_hgb` + XAU/THB ret5 "
             "(extension — backtest evidence is USD-leg).")
    L.append("")
    badge = ("**SHADOW** — logging only, not promoted"
             if mode == "shadow"
             else "**LIVE** — hint eligible for TG digest")
    L.append(f"Mode: {badge} "
             f"(first run {dip.get('first_run', '?')}, "
             f"promotes {dip.get('promote_after', '?')}).")
    L.append("")
    L += ["| leg | signal date | p_dn_h5 | score pct | ret5 | "
          "hazard age | fired |",
          "|---|---|---|---|---|---|---|"]
    for leg in ("usd", "thb"):
        st = legs.get(leg) or {}
        if st.get("error"):
            L.append(f"| {leg} | — | — | — | — | — | {st['error']} |")
            continue
        fired = "**YES**" if st.get("fired") else "no"
        if st.get("stale"):
            fired += " (stale)"
        L.append(
            f"| {leg} | {st.get('signal_date', '?')} | "
            f"{pct(st.get('p_dn_h5_hgb'))} | "
            f"{pct(st.get('score_dn_h5_pct'))} | "
            f"{pct(st.get('ret5'))} | "
            f"{st.get('hazard_age_d', '?')}d | {fired} |")
    L.append("")
    fires_now = _dip_fired_now(dip)
    if fires_now:
        L.append("**GOLD-DIPBUY armed** — conditioned rule currently "
                 "true on: "
                 + ", ".join(leg.upper() for leg, _ in fires_now)
                 + ". Suggested ladder (deeper than ACCUMULATE "
                 "0/-0.4/-0.8%): buy rungs -1.0/-2.0/-3.0% on a "
                 "5 BG clip (weights 0.4/0.3/0.3).")
        L.append("")
        rows = _dip_ladder_rows()
        if rows:
            L += ["| rung | offset | BG | USD/BG | THB/BG |",
                  "|---|---|---|---|---|"]
            for r in rows:
                L.append(f"| buy | {r['offset_pct']:+.1f}% | "
                         f"{r['bg']:.1f} | ${r['px_usd_bg']:,.0f} | "
                         f"฿{r['px_thb_bg']:,.0f} |")
            L.append("")
    rf = dip.get("recent_fires") or []
    if rf:
        L.append("Recent would-have-fired events "
                 "(gold_dip_shadow.jsonl):")
        L.append("")
        L += ["| leg | signal date | score pct | ret5 | retro |",
              "|---|---|---|---|---|"]
        for r in rf[:10]:
            L.append(f"| {r.get('leg')} | {r.get('signal_date')} | "
                     f"{pct(r.get('score'))} | {pct(r.get('ret5'))} | "
                     f"{'yes' if r.get('retro') else 'no'} |")
        L.append("")
    return L


def _dip_tg(dip):
    """Compact GOLD-DIPBUY line for the desk digest — LIVE mode only.

    Shadow-first: while mode=='shadow' nothing reaches TG; the fires
    are logged in report.md + gold_dip_shadow.jsonl instead."""
    if (dip.get("mode") or "shadow") != "live":
        return None
    fired = _dip_fired_now(dip)
    if not fired:
        return None
    segs = []
    for leg, st in fired:
        segs.append(
            f"{leg.upper()} {st.get('signal_date')} "
            f"dn5 {pct(st.get('score_dn_h5_pct'))} "
            f"ret5 {pct(st.get('ret5'))}")
    return ("GOLD-DIPBUY " + " | ".join(segs)
            + " — buy -1/-2/-3% rungs (5BG clip)")


def render_tg(agg, theories, preds=None):
    """Daily desk digest (BEN-2588): regime verdicts + today's advisor
    actions + trail/set-trail state + benchmark line — the 'what do I
    do today' surface the ledger suggestions were missing. Compact
    one-screen; full detail stays in report.md / CMS page."""
    parts = []
    # per-horizon pooled hit across theories for the headline numbers
    by_h = {}
    for key, c in agg["cells"].items():
        h = key.split("|")[1]
        b = by_h.setdefault(h, {"n": 0, "hits": 0})
        b["n"] += c["n"]
        b["hits"] += c["hits"]
    dir_hit = agg.get("dir_hit") or {}
    for h in ("12h", "1d", "3d", "5d", "10d", "21d", "63d"):
        b = by_h.get(h)
        if not b or not b["n"]:
            continue
        hr = b["hits"] / b["n"]
        small = "" if b["n"] >= MIN_N else "(n<5)"
        s = f"{h} {pct(hr)} n={b['n']}{small}"
        d = dir_hit.get(h)
        if d and d["n"]:
            s += f" dir{pct(d['hits'] / d['n'])} n={d['n']}"
        parts.append(s)
    fc = " | ".join(parts) if parts else "no resolved predictions yet"
    live = [t for t, m in theories.items() if m.get("status") == "live"]
    shadow = [t for t, m in theories.items() if m.get("status") == "shadow"]

    now = datetime.now(ICT)
    lines = [f"[desk] {now:%Y-%m-%d %H:%M} ICT"]

    # --- gold regime verdicts + trail overlay state ---
    trail = _jload(OUT_DIR / "trail_state.json") or {}
    gold_bits, trail_bits = [], []
    for leg in ("usd", "thb"):
        vs = trail.get(leg) or {}
        r0 = next(iter(vs.values()), {}) if vs else {}
        ensx, ext, bear = (r0.get("ensx"), r0.get("ext"),
                           r0.get("bear"))
        v = _verdict(ensx, ext)
        ctx = []
        if ext is not None:
            ctx.append(f"ext{ext:.2f}")
        if bear is not None:
            ctx.append(f"bear{bear:.2f}")
        gold_bits.append(f"{leg.upper()} {v}"
                         + (f" ({', '.join(ctx)})" if ctx else ""))
        if vs:
            n_long = sum(1 for r in vs.values() if r.get("pos"))
            ds = [r["delta_vs_bh"] for r in vs.values()
                  if r.get("delta_vs_bh") is not None]
            d_s = (f" d{min(ds):+.2f}..{max(ds):+.2f}"
                   if ds else "")
            trail_bits.append(f"{leg.upper()} {n_long}/{len(vs)}L{d_s}")
    if gold_bits:
        lines.append("GOLD " + " | ".join(gold_bits))
    if trail_bits:
        lines.append("trails " + " | ".join(trail_bits))

    # --- today's gold ladder: champion rungs resolved + jump risk ---
    lad = gold_ladder(preds)
    if lad["market"] or lad["hazard"]:
        lines.append(_ladder_tg(lad))

    # --- conditioned dip-buy hint (OPS-3330) — LIVE mode only; while
    # shadow, fires are logged in report.md / gold_dip_shadow.jsonl ---
    dip_line = _dip_tg(_dip_state())
    if dip_line:
        lines.append(dip_line)

    # --- today's advisor actions (gold regime theories) ---
    today_ict = now.date().isoformat()
    acts = {}
    for p in preds or []:
        tid = p.get("theory_id") or ""
        if not tid.startswith("gold-jump-hazard-regime"):
            continue
        try:
            d = datetime.fromisoformat(
                p.get("created_ts") or "").astimezone(ICT).date()
        except Exception:
            continue
        if d.isoformat() != today_ict:
            continue
        a = (p.get("forecast") or {}).get("action") or "?"
        acts[a] = acts.get(a, 0) + 1
    if acts:
        lines.append("advisors today: "
                     + ", ".join(f"{a}×{n}" for a, n in
                                 sorted(acts.items())))

    # --- SET screen + trail shadow ---
    scr = _jload(HERE.parent / "data" / "set50_stock_screen.json") or {}
    bz = [s for s in (scr.get("stocks") or [])
          if s.get("zone") == "BUY_ZONE"]
    idx = scr.get("index") or {}
    if bz or idx.get("above") is not None:
        seg = f"SET {len(bz)} buy-zone"
        if idx.get("above") is not None:
            seg += (" | index above sma200" if idx.get("above")
                    else " | index BELOW sma200 (hostile)")
        lines.append(seg)
        for s in sorted(bz, key=lambda s: -(s.get("mom6") or -9))[:3]:
            px = s["px"]
            r = [px * (1 - x) for x in (0.03, 0.06, 0.09)]
            sma = s.get("sma")
            sup = f"{sma:,.2f}" if sma else "-"
            lines.append(
                f"  {s['t']} {px:,.2f} L{r[0]:,.2f}/{r[1]:,.2f}"
                f"/{r[2]:,.2f} sup {sup}")
        lines.append("  table: " + WIKI_URL)
    set_trail = _jload(OUT_DIR / "set_trail_state.json") or {}
    st_bits = []
    for v, vs in sorted(set_trail.items()):
        if not vs:
            continue
        top = max(vs.items(),
                  key=lambda kv: kv[1].get("u_pnl_pct") or -999)
        st_bits.append(f"{v} {len(vs)}L "
                       f"{top[0]} {(top[1].get('u_pnl_pct') or 0):+.0f}%")
    if st_bits:
        lines.append("set-trail " + " | ".join(st_bits))

    # --- macro board: anchors + breadth + commodities/rates/COT ---
    snap = macro_ctx.snapshot()
    us = " ".join(macro_ctx.seg(k, snap[k]) for k in
                  ("SPX", "VIX", "DXY", "US10Y") if k in snap)
    au = " ".join(macro_ctx.seg(k, snap[k]) for k in
                  ("ASX200", "AUDUSD") if k in snap)
    macro = []
    if us:
        macro.append("US " + us)
    if au:
        macro.append("AU " + au)
    br = macro_ctx.breadth(snap)
    if br:
        macro.append(f"breadth {br['n_above']}/{br['n_total']} eq>sma")
    if macro:
        lines.append("Macro " + " | ".join(macro))
    ex = macro_ctx.extras(snap)
    board = []
    cmd = " ".join(macro_ctx.seg(k, snap[k]) for k in
                   ("XAU", "XAG", "WTI", "BRENT", "HG", "GDX")
                   if k in snap)
    if ex.get("GSR"):
        cmd += " " + ex["GSR"]
    if cmd:
        board.append("CMD " + cmd)
    crypto = " ".join(macro_ctx.seg(k, snap[k]) for k in
                      ("BTC", "ETH") if k in snap)
    if crypto:
        board.append("CRYPTO " + crypto)
    rate = " ".join(macro_ctx.seg(k, snap[k]) for k in
                    ("REAL10Y", "BE10Y", "BAA10Y", "HY_OAS", "STLFSI")
                    if k in snap)
    if rate:
        board.append("RATE " + rate)
    for k in ("COT", "SENT", "GLD"):
        if ex.get(k):
            board.append(k + " " + ex[k])
    if board:
        lines.append("Board " + " | ".join(board))

    lines += [
        f"Forecast: {fc}",
        f"Ledger: {agg['n_predictions']} preds / "
        f"{agg['n_resolutions']} resolutions "
        f"({agg['resolved_today']} today, "
        f"{agg['predicted_today']} new)",
        f"Champion: {', '.join(live) or '-'} | shadow: "
        f"{len(shadow)} theory(ies)",
        "Full: ada-cms-pages market-theory-benchmark",
    ]
    return "\n".join(lines)


def cms_publish(md):
    """Upsert the stable CMS page via board-api /report create.

    /report also regenerates the CMS index, so a write can legitimately
    exceed a short API timeout even when board-api health is fast. The
    slug-keyed create is idempotent, making one retry safe (OPS-2564).
    """
    body = json.dumps({
        "slug": CMS_SLUG, "title": CMS_TITLE,
        "content_md": md,
        "meta": {"domain": "finance", "confidence": "medium",
                 "written_by": "forecast_report.py"},
    }).encode()
    for attempt in (1, 2):
        req = urllib.request.Request(
            BOARD_API, data=body,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == 2:
                raise
        except (TimeoutError, urllib.error.URLError):
            if attempt == 2:
                raise
        time.sleep(3)
    raise RuntimeError("cms_publish retry loop exited unexpectedly")


def tg_send_summary(text):
    h = hashlib.sha256(text.encode()).hexdigest()[:16]
    state = {}
    try:
        state = json.loads(TG_STATE.read_text())
    except Exception:
        pass
    if state.get("hash") == h:
        return "skipped-unchanged"
    sent = False
    if tg_send is not None:
        resp = tg_send.send_gold_bot(text)
        if resp is None:
            resp = tg_send.send_relay(
                8919, text, thread_id=287, project_id="gold-trade")
        sent = bool(resp and resp.get("ok"))
    if sent:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        TG_STATE.write_text(json.dumps(
            {"hash": h, "at": datetime.now(timezone.utc).isoformat()}))
        return "sent"
    return "failed"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    preds = fl.load_predictions()
    ress = fl.load_resolutions()
    theories = fl._load_theories()
    agg = build_aggregate(preds, ress)
    agg["lanes"] = build_lanes(preds, ress)
    md = render_md(agg, theories, preds)
    REPORT_MD.write_text(md)
    REPORT_JSON.write_text(json.dumps(agg, indent=2, default=str))
    tg = render_tg(agg, theories, preds)
    tg_status = tg_send_summary(tg)
    cms_status = "skipped"
    try:
        r = cms_publish(md)
        cms_status = "published"
    except Exception as e:
        cms_status = f"failed: {str(e)[:120]}"
    print(f"forecast_report: {agg['n_predictions']} preds, "
          f"{agg['n_resolutions']} res | tg={tg_status} cms={cms_status} "
          f"-> {REPORT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
