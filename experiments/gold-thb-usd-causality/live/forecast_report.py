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
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forecast_ledger as fl  # noqa: E402

try:
    import tg_send  # noqa: E402
except Exception:
    tg_send = None

OUT_DIR = fl.LEDGER_DIR
REPORT_MD = OUT_DIR / "report.md"
REPORT_JSON = OUT_DIR / "report.json"
TG_STATE = OUT_DIR / "tg_state.json"
CMS_SLUG = "market-theory-benchmark"
CMS_TITLE = "Market theory benchmark — forecast vs reality"
BOARD_API = "https://idc03.taila0626a.ts.net:10000/report"
MIN_N = 5            # below this, hit-rates are shown but flagged small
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
        "calibration": cal,
        "invalid_by_theory": invalid_by_theory,
        "open": open_preds,
        "n_predictions": len(preds),
        "n_resolutions": len(ress),
        "resolved_today": len(resolved_today),
        "predicted_today": len(predicted_today),
        "generated": now.isoformat(),
    }


def render_md(agg, theories):
    L = [f"# {CMS_TITLE}", "",
         f"Generated {agg['generated']} by forecast_report.py "
         "(OPS-2434). Source ledger: `~/gold-eval/forecast/` "
         "(JSONL canonical + Postgres mirror).", ""]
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


def render_tg(agg, theories):
    """Compact one-screen summary. Values real, not illustrative."""
    parts = []
    # per-horizon pooled hit across theories for the headline numbers
    by_h = {}
    for key, c in agg["cells"].items():
        h = key.split("|")[1]
        b = by_h.setdefault(h, {"n": 0, "hits": 0})
        b["n"] += c["n"]
        b["hits"] += c["hits"]
    for h in ("12h", "1d", "3d", "5d", "10d", "21d", "63d"):
        b = by_h.get(h)
        if not b or not b["n"]:
            continue
        hr = b["hits"] / b["n"]
        small = "" if b["n"] >= MIN_N else "(n<5)"
        parts.append(f"{h} {pct(hr)} n={b['n']}{small}")
    fc = " | ".join(parts) if parts else "no resolved predictions yet"
    live = [t for t, m in theories.items() if m.get("status") == "live"]
    shadow = [t for t, m in theories.items() if m.get("status") == "shadow"]
    lines = [
        f"[market benchmark] {datetime.now(ICT):%Y-%m-%d %H:%M} ICT",
        f"Forecast: {fc}",
        f"Ledger: {agg['n_predictions']} preds / {agg['n_resolutions']} "
        f"resolutions ({agg['resolved_today']} today, "
        f"{agg['predicted_today']} new)",
        f"Champion: {', '.join(live) or '-'} | shadow: "
        f"{len(shadow)} theory(ies)",
        "Full: ada-cms-pages market-theory-benchmark",
    ]
    return "\n".join(lines)


def cms_publish(md):
    """Upsert the stable CMS page via board-api /report create."""
    body = json.dumps({
        "slug": CMS_SLUG, "title": CMS_TITLE,
        "content_md": md,
        "meta": {"domain": "finance", "confidence": "medium",
                 "written_by": "forecast_report.py"},
    }).encode()
    req = urllib.request.Request(
        BOARD_API, data=body,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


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
    md = render_md(agg, theories)
    REPORT_MD.write_text(md)
    REPORT_JSON.write_text(json.dumps(agg, indent=2, default=str))
    tg = render_tg(agg, theories)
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
