#!/usr/bin/env python3
"""jh_live_eval.py — live-window evaluation of the jump-hazard gauge
(OPS-2437 evidence-window machinery).

Reads the production hazard CSVs written daily by jump_hazard.py
(data/jump_hazard_{,thb_}abs2.csv), recomputes the abs2 h5 label from
the leg return column using the same recipe as add_labels()
(fwd max |r| over h days > q98(|r|), full-sample threshold), and scores
every hazard column family on a trailing live window vs reference
windows.

Windows: --days N (default 60) trailing rows with observable labels =
"live"; the N rows before that = "prior"; all earlier = "history".
The late-January alert decision reads the live column.

Metrics per scorer (all scores are 0-1 percentiles/probabilities):
  top10_lift   event rate in the top score decile / base rate
  brier        mean((score - y)^2)
  recall@0.9   fraction of event-days scored >= 0.9
  prec@0.9     fraction of >=0.9 days that are event-days

Outputs:
  data/jh_live_eval.json              machine-readable
  docs/reports/jh-live-eval-<date>.md human table (committed artifact)

Run (from the lab dir, on tony-dell):
  .venv/bin/python research/jh_live_eval.py [--days 60]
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
    "p_evt_h5",           # raw evt prob — only meaningful for Brier
]

WINDOWS = [("live", 0), ("prior", 1), ("history", 2)]


def add_abs2_label(ret: pd.Series, h: int = H, q: float = Q) -> pd.Series:
    """Same recipe as jump_hazard.add_labels: max |fwd ret| over h days
    vs full-sample q98(|ret|). NaN on the trailing h rows."""
    fwd_abs = ret.abs().shift(-1)[::-1].rolling(h).max()[::-1]
    thr = ret.abs().quantile(q)
    y = (fwd_abs > thr).astype(float)
    y.iloc[-h:] = np.nan
    return y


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


def eval_leg(csv_name: str, ret_col: str, days: int) -> dict:
    df = pd.read_csv(DATA / csv_name, parse_dates=["date"])
    df["y"] = add_abs2_label(df[ret_col])
    valid = df.dropna(subset=["y"]).reset_index(drop=True)
    n = len(valid)
    bounds = {"live": (max(0, n - days), n),
              "prior": (max(0, n - 2 * days), max(0, n - days)),
              "history": (0, max(0, n - 2 * days))}
    out = {"csv": csv_name, "rows": n,
           "last_date": str(valid["date"].iloc[-1].date()),
           "scorers": {}}
    for sc in SCORERS:
        if sc not in valid.columns:
            continue
        entry = {}
        for wname, (lo, hi) in bounds.items():
            sub = valid.iloc[lo:hi]
            entry[wname] = window_metrics(sub[sc], sub["y"])
        out["scorers"][sc] = entry
    return out


def render_md(result: dict, days: int) -> str:
    L = [f"# Jump-hazard live eval — {result['generated']}", ""]
    L.append(f"Window: last **{days}d** of observable labels per leg;"
             f" `prior` = the {days}d before it; `history` = everything"
             " earlier. Label = abs2 h5 (|fwd max ret| > q98).")
    L.append("")
    for leg, res in result["legs"].items():
        L.append(f"## {leg.upper()} leg — `{res['csv']}`"
                 f" (through {res['last_date']}, {res['rows']} rows)")
        L.append("")
        L.append("| scorer | win | n | events | base | top10 lift |"
                 " brier | recall@.9 | prec@.9 |")
        L.append("|---|---|---|---|---|---|---|---|---|")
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
    L.append("_generated by research/jh_live_eval.py — scores are"
             " production OOS percentiles; labels recomputed from leg"
             " returns (same recipe as add_labels)._")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--json-out", default=str(DATA / "jh_live_eval.json"))
    ap.add_argument("--md-out", default=None)
    args = ap.parse_args()

    result = {"generated": str(date.today()), "days": args.days,
              "legs": {leg: eval_leg(c, r, args.days)
                       for leg, (c, r) in LEGS.items()}}
    Path(args.json_out).write_text(json.dumps(result, indent=2))
    md_out = Path(args.md_out) if args.md_out else (
        REPORTS / f"jh-live-eval-{result['generated']}.md")
    md_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.write_text(render_md(result, args.days))
    print(f"jh_live_eval: {args.days}d window -> {args.json_out},"
          f" {md_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
