#!/usr/bin/env python3
"""jh_live_eval.py — point-in-time evaluation of the jump-hazard gauge
(OPS-2437 evidence-window machinery).

Reads the production hazard CSVs written daily by jump_hazard.py
(data/jump_hazard_{,thb_}abs2.csv). Those CSVs already hold ~35y of
walk-forward OOS scores, so a point-in-time (PIT) eval is pure slicing:
no rescoring, ~ms per eval. The only correctness rule is label
observability — a row's abs2 h5 label uses returns t+1..t+h, so as of
date X only rows <= X-h trading rows have known labels.

Modes:
  windows   (default) trailing --days window split live/prior/history —
            the daily evidence read; late-January decision input.
  --asof D  single --days window ending at date D (labels masked to
            what was observable on D). "eval as of any point in time".
  events    jump-episode anchored: clusters of |ret|>=q98 days, top --top
            by peak |ret|; for each, every scorer's max/last/hot-frac
            over the --lead rows BEFORE onset. Answers "did the gauge
            fire ahead of the move?" across 35y of episodes.
  calendar  regime-diversity anchors every --every trading rows
            (~quarter): window metrics per anchor, aggregated per
            scorer. Answers "does discrimination survive calm eras?"
            (the false-positive side).

Metrics per scorer (all scores are 0-1 percentiles/probabilities):
  top10_lift   event rate in the top score decile / base rate
  brier        mean((score - y)^2)
  recall@0.9   fraction of event-days scored >= 0.9
  prec@0.9     fraction of >=0.9 days that are event-days

Outputs:
  data/jh_live_eval.json              machine-readable
  docs/reports/jh-live-eval-<date>.md human table (committed artifact)

Run (from the lab dir, on tony-dell):
  .venv/bin/python research/jh_live_eval.py                      # windows
  .venv/bin/python research/jh_live_eval.py --asof 2025-06-01
  .venv/bin/python research/jh_live_eval.py --mode events --top 20
  .venv/bin/python research/jh_live_eval.py --mode calendar
"""
import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path(__file__).resolve().parent.parent
DATA = LAB / "data"
REPORTS = LAB.parents[1] / "docs" / "reports"

H = 5
Q = 0.98

# leg -> (csv, return column carrying that leg's target series)
LEGS = {
    "usd": ("jump_hazard_abs2.csv", "xau_ret"),
    "thb": ("jump_hazard_thb_abs2.csv", "xaut_ret"),
}

# scorer column suffixes evaluated (all h5)
SCORERS = [
    "score_h5",          # LR primary (model_h5 family)
    "score_evt_h5",
    "score_emp_h5",
    "score_ens_h5",
    "score_ens3_h5",
    "score_emp_t010_h5",  # mid-tier emp (BT3 term-structure candidates)
    "score_emp_t015_h5",
    "score_ext_h5",        # extension-vs-200dMA percentile (Jan-2026 autopsy)
    "score_ensx_h5",       # max(evt, ext) union detector
    "p_evt_h5",           # raw evt prob — only meaningful for Brier
]


def add_abs2_label(ret: pd.Series, h: int = H, q: float = Q) -> pd.Series:
    """Same recipe as jump_hazard.add_labels: max |fwd ret| over h days
    vs full-sample q98(|ret|). NaN on the trailing h rows."""
    fwd_abs = ret.abs().shift(-1)[::-1].rolling(h).max()[::-1]
    thr = ret.abs().quantile(q)
    y = (fwd_abs > thr).astype(float)
    y.iloc[-h:] = np.nan
    return y


def load_leg(csv_name: str, ret_col: str) -> pd.DataFrame:
    df = pd.read_csv(DATA / csv_name, parse_dates=["date"])
    df["y"] = add_abs2_label(df[ret_col])
    return df


def observable_asof(df: pd.DataFrame, asof) -> pd.DataFrame:
    """Point-in-time mask: score rows <= asof; labels only for rows
    whose h-day forward window also ends <= asof (drop trailing h)."""
    sub = df[df["date"] <= pd.Timestamp(asof)]
    return sub.iloc[:-H] if len(sub) > H else sub.iloc[0:0]


def window_metrics(score: pd.Series, y: pd.Series) -> dict:
    d = pd.DataFrame({"s": score, "y": y}).dropna()
    if len(d) < 10 or d["y"].sum() < 1:
        return {"n": int(len(d)), "events": int(d["y"].sum())}
    base = d["y"].mean()
    top = d[d["s"] >= d["s"].quantile(0.9)]
    lift = (top["y"].mean() / base) if base > 0 and len(top) else None
    hot = d[d["s"] >= 0.9]
    ev = d[d["y"] == 1]
    return {
        "n": int(len(d)),
        "events": int(d["y"].sum()),
        "base_rate": round(float(base), 4),
        "top10_lift": round(float(lift), 2) if lift is not None else None,
        "brier": round(float(((d["s"] - d["y"]) ** 2).mean()), 4),
        "recall@0.9": round(float((ev["s"] >= 0.9).mean()), 3)
        if len(ev) else None,
        "prec@0.9": round(float(hot["y"].mean()), 3) if len(hot) else None,
        "hot_days": int(len(hot)),
    }


def scorer_metrics(sub: pd.DataFrame) -> dict:
    return {sc: window_metrics(sub[sc], sub["y"])
            for sc in SCORERS if sc in sub.columns}


# ---------------------------------------------------------------- windows
def eval_windows(df: pd.DataFrame, days: int) -> dict:
    valid = df.dropna(subset=["y"]).reset_index(drop=True)
    n = len(valid)
    bounds = {"live": (max(0, n - days), n),
              "prior": (max(0, n - 2 * days), max(0, n - days)),
              "history": (0, max(0, n - 2 * days))}
    out = {"rows": n, "last_date": str(valid["date"].iloc[-1].date()),
           "scorers": {}}
    for sc in SCORERS:
        if sc not in valid.columns:
            continue
        out["scorers"][sc] = {
            w: window_metrics(valid[sc].iloc[lo:hi],
                              valid["y"].iloc[lo:hi])
            for w, (lo, hi) in bounds.items()}
    return out


def eval_asof(df: pd.DataFrame, asof, days: int) -> dict:
    sub = observable_asof(df, asof)
    win = sub.tail(days)
    return {"asof": str(pd.Timestamp(asof).date()),
            "window_rows": int(len(win)),
            "last_label_date": str(win["date"].iloc[-1].date())
            if len(win) else None,
            "scorers": scorer_metrics(win)}


# ---------------------------------------------------------------- events
def find_episodes(df: pd.DataFrame, ret_col: str,
                  gap_rows: int = 10) -> list[dict]:
    """Cluster days where |ret| >= q98(|ret|) into jump episodes.
    Episode = consecutive event days with <= gap_rows between them."""
    r = df[ret_col].abs()
    thr = r.quantile(Q)
    positions = df.index[r >= thr].tolist()
    clusters = []
    for pos in positions:
        if clusters and pos - clusters[-1][-1] <= gap_rows:
            clusters[-1].append(pos)
        else:
            clusters.append([pos])
    eps = []
    for cl in clusters:
        seg = df.loc[cl]
        peak_pos = int(seg[ret_col].abs().idxmax())
        eps.append({
            "onset_pos": int(cl[0]),
            "onset": str(df.loc[cl[0], "date"].date()),
            "end": str(df.loc[cl[-1], "date"].date()),
            "n_days": len(cl),
            "peak_date": str(df.loc[peak_pos, "date"].date()),
            "peak_abs_ret": round(float(abs(df.loc[peak_pos, ret_col])), 4),
        })
    return eps


def pre_onset_scores(df: pd.DataFrame, onset_pos: int, lead: int,
                     scorers: list[str]) -> dict:
    """Score behavior in the `lead` rows strictly before episode onset —
    'was the gauge already hot when the jump arrived?'."""
    pre = df.iloc[max(0, onset_pos - lead):onset_pos]
    row = {}
    for sc in scorers:
        if sc not in df.columns:
            continue
        s = pre[sc].dropna()
        if len(s) == 0:
            row[sc] = None
            continue
        row[sc] = {"max": round(float(s.max()), 3),
                   "last": round(float(s.iloc[-1]), 3),
                   "hot_frac": round(float((s >= 0.9).mean()), 2)}
    return row


def eval_events(df: pd.DataFrame, ret_col: str, top: int,
                lead: int, scorers: list[str]) -> dict:
    eps = find_episodes(df, ret_col)
    # rank by peak |ret|; need enough pre-history for scores to exist
    eps = [e for e in eps if e["onset_pos"] > lead + 20]
    eps.sort(key=lambda e: -e["peak_abs_ret"])
    eps = eps[:top]
    rows = []
    for e in eps:
        rows.append({**e,
                     "pre": pre_onset_scores(df, e["onset_pos"], lead,
                                             scorers)})
    # per-scorer summary: how often max-pre >= 0.9 across episodes
    summary = {}
    for sc in scorers:
        vals = [r["pre"].get(sc, {}).get("max") for r in rows
                if r["pre"].get(sc)]
        vals = [v for v in vals if v is not None]
        if vals:
            summary[sc] = {
                "episodes": len(vals),
                "frac_max_ge_09": round(float(np.mean([v >= 0.9
                                                       for v in vals])), 3),
                "median_max": round(float(np.median(vals)), 3),
            }
    return {"n_episodes_total": len(find_episodes(df, ret_col)),
            "lead_rows": lead, "episodes": rows, "summary": summary}


# -------------------------------------------------------------- calendar
def eval_calendar(df: pd.DataFrame, days: int, every: int) -> dict:
    anchors = list(range(0, len(df), every))
    rows = []
    for pos in anchors:
        asof = df["date"].iloc[pos]
        sub = observable_asof(df, asof).tail(days)
        if len(sub) < 10:
            continue
        rows.append({"asof": str(asof.date()),
                     "scorers": scorer_metrics(sub)})
    # aggregate per scorer across anchors
    agg = {}
    for sc in SCORERS:
        lifts, briers, bases, hits = [], [], [], 0
        for r in rows:
            m = r["scorers"].get(sc, {})
            if m.get("top10_lift") is not None:
                lifts.append(m["top10_lift"])
            if m.get("brier") is not None:
                briers.append(m["brier"])
            if m.get("base_rate") is not None:
                bases.append(m["base_rate"])
        if lifts:
            agg[sc] = {
                "anchors": len(lifts),
                "median_lift": round(float(np.median(lifts)), 2),
                "p25_lift": round(float(np.percentile(lifts, 25)), 2),
                "p75_lift": round(float(np.percentile(lifts, 75)), 2),
                "frac_lift_ge_15": round(float(np.mean(
                    [v >= 1.5 for v in lifts])), 3),
                "median_brier": round(float(np.median(briers)), 4)
                if briers else None,
                "median_base": round(float(np.median(bases)), 4)
                if bases else None,
            }
    return {"every_rows": every, "window_days": days,
            "n_anchors": len(rows), "anchors": rows, "aggregate": agg}


# ------------------------------------------------------------------ render
def render_windows_md(res: dict, days: int) -> str:
    L = [f"# Jump-hazard live eval — {res['generated']}", ""]
    L.append(f"Window: last **{days}d** of observable labels per leg;"
             f" `prior` = the {days}d before it; `history` = everything"
             " earlier. Label = abs2 h5 (|fwd max ret| > q98).")
    L.append("")
    for leg, r in res["legs"].items():
        L += _windows_leg_md(leg, r)
    return "\n".join(L) + "\n"


def _windows_leg_md(leg: str, res: dict) -> list[str]:
    L = [f"## {leg.upper()} leg — `{res.get('csv','')}`"
         f" (through {res.get('last_date','?')}, {res.get('rows','?')} rows)",
         "",
         "| scorer | win | n | events | base | top10 lift |"
         " brier | recall@.9 | prec@.9 |",
         "|---|---|---|---|---|---|---|---|---|"]
    for sc, wins in res["scorers"].items():
        for wname in ("live", "prior", "history"):
            m = wins[wname]
            if "base_rate" not in m:
                L.append(f"| {sc} | {wname} | {m.get('n',0)} |"
                         f" {m.get('events',0)} | — | — | — | — | — |")
                continue
            L.append(f"| {sc} | {wname} | {m['n']} | {m['events']}"
                     f" | {m['base_rate']:.3f} | {m['top10_lift']}"
                     f" | {m['brier']} | {m['recall@0.9']}"
                     f" | {m['prec@0.9']} |")
    L.append("")
    return L


def render_asof_md(res: dict, days: int) -> str:
    L = [f"# Jump-hazard eval @ {res.get('asof','?')} — {res['generated']}",
         ""]
    for leg, r in res["legs"].items():
        L.append(f"## {leg.upper()} leg — window ending"
                 f" {r.get('last_label_date','?')} ({r.get('window_rows')} rows)")
        L.append("")
        L.append("| scorer | n | events | base | top10 lift | brier |"
                 " recall@.9 | prec@.9 |")
        L.append("|---|---|---|---|---|---|---|---|")
        for sc, m in r["scorers"].items():
            if "base_rate" not in m:
                L.append(f"| {sc} | {m.get('n',0)} | {m.get('events',0)}"
                         " | — | — | — | — | — |")
                continue
            L.append(f"| {sc} | {m['n']} | {m['events']}"
                     f" | {m['base_rate']:.3f} | {m['top10_lift']}"
                     f" | {m['brier']} | {m['recall@0.9']}"
                     f" | {m['prec@0.9']} |")
        L.append("")
    return "\n".join(L) + "\n"


def render_events_md(res: dict) -> str:
    L = [f"# Jump-hazard event-anchored eval — {res['generated']}", ""]
    L.append("For each top jump episode: every scorer's **max** score in"
             " the rows before onset (was the gauge hot before the move?)"
             " — cells show `max/last`.")
    L.append("")
    for leg, r in res["legs"].items():
        L.append(f"## {leg.upper()} leg — {r['n_episodes_total']}"
                 f" episodes total, top {len(r['episodes'])} by peak |ret|"
                 f" (lead {r['lead_rows']} rows)")
        L.append("")
        scorers = [s for s in SCORERS
                   if any(ep["pre"].get(s) for ep in r["episodes"])]
        hdr = "| onset | peak |r| | " + " | ".join(scorers) + " |"
        L.append(hdr)
        L.append("|" + "---|" * (2 + len(scorers)))
        for ep in r["episodes"]:
            cells = []
            for sc in scorers:
                p = ep["pre"].get(sc)
                cells.append(f"{p['max']:.2f}/{p['last']:.2f}"
                             if p else "—")
            L.append(f"| {ep['onset']} | {ep['peak_abs_ret']*100:.1f}% "
                     f"({ep['peak_date']}) | " + " | ".join(cells) + " |")
        L.append("")
        L.append("| scorer | episodes | frac max>=0.9 | median max |")
        L.append("|---|---|---|---|")
        for sc, s in r["summary"].items():
            L.append(f"| {sc} | {s['episodes']} | {s['frac_max_ge_09']}"
                     f" | {s['median_max']} |")
        L.append("")
    return "\n".join(L) + "\n"


def render_calendar_md(res: dict) -> str:
    L = [f"# Jump-hazard calendar-grid eval — {res['generated']}", ""]
    L.append("Window metrics per ~quarterly anchor, aggregated across"
             " 35y — discrimination that survives calm eras wins.")
    L.append("")
    for leg, r in res["legs"].items():
        L.append(f"## {leg.upper()} leg — {r['n_anchors']} anchors"
                 f" every {r['every_rows']} rows, {r['window_days']}d"
                 " windows")
        L.append("")
        L.append("| scorer | anchors | med lift | p25 | p75 |"
                 " frac>=1.5 | med brier | med base |")
        L.append("|---|---|---|---|---|---|---|---|")
        for sc, a in r["aggregate"].items():
            L.append(f"| {sc} | {a['anchors']} | {a['median_lift']}"
                     f" | {a['p25_lift']} | {a['p75_lift']}"
                     f" | {a['frac_lift_ge_15']} | {a['median_brier']}"
                     f" | {a['median_base']} |")
        L.append("")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["windows", "asof", "events",
                                        "calendar"], default="windows")
    ap.add_argument("--asof", default=None,
                    help="eval date for --mode asof (YYYY-MM-DD)")
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--top", type=int, default=20,
                    help="episodes for --mode events")
    ap.add_argument("--lead", type=int, default=10,
                    help="pre-onset rows for --mode events")
    ap.add_argument("--every", type=int, default=63,
                    help="anchor spacing rows for --mode calendar")
    ap.add_argument("--json-out", default=str(DATA / "jh_live_eval.json"))
    ap.add_argument("--md-out", default=None)
    ap.add_argument("--suffix", default="",
                    help="report filename suffix (e.g. --suffix events)")
    args = ap.parse_args()

    mode = "asof" if args.asof and args.mode == "windows" else args.mode
    legs_raw = {leg: load_leg(c, r) for leg, (c, r) in LEGS.items()}
    result = {"generated": str(date.today()), "mode": mode,
              "days": args.days, "legs": {}}

    for leg, df in legs_raw.items():
        csv_name = LEGS[leg][0]
        if mode == "windows":
            result["legs"][leg] = {"csv": csv_name, **eval_windows(df,
                                                                  args.days)}
        elif mode == "asof":
            result["legs"][leg] = {"csv": csv_name,
                                   **eval_asof(df, args.asof, args.days)}
        elif mode == "events":
            result["legs"][leg] = {"csv": csv_name,
                                   **eval_events(df, LEGS[leg][1],
                                                 args.top, args.lead,
                                                 SCORERS)}
        elif mode == "calendar":
            result["legs"][leg] = {"csv": csv_name,
                                   **eval_calendar(df, args.days,
                                                   args.every)}

    Path(args.json_out).write_text(json.dumps(result, indent=2))
    md_out = Path(args.md_out) if args.md_out else (
        REPORTS / f"jh-live-eval-{result['generated']}{args.suffix}.md")
    md_out.parent.mkdir(parents=True, exist_ok=True)
    if mode == "windows":
        md = render_windows_md(result, args.days)
    elif mode == "asof":
        md = render_asof_md(result, args.days)
    elif mode == "events":
        md = render_events_md(result)
    else:
        md = render_calendar_md(result)
    md_out.write_text(md)
    print(f"jh_live_eval[{mode}]: -> {args.json_out}, {md_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
