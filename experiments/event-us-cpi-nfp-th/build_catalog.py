#!/usr/bin/env python3
"""Build catalog/events.jsonl — US CPI + NFP releases 2021→now (OPS-3722).

Sources (both committed under sources/ for provenance):
- ziplime_macro_events.csv — ZipLime/us-economic-events (HF dataset):
  embargo-read release timestamps + actuals, BLS Employment Situation
  and CPI reports. Headline prints: CPI_ALL_MOM / CPI_ALL_YOY /
  NONFARM_PAYROLLS_CHANGE.
- consensus_occurrences.csv — Investing.com Economic Calendar snapshot
  (via superpilot69/fred-us-macro-open-data): actual/forecast/
  actualToForecast per occurrence, coverage ends ~2026-05.

Direction semantics: hot = stronger-than-expected, cold =
weaker-than-expected, inline = in-line.
  direction_method: consensus — investing actualToForecast label
                    (positive->hot, negative->cold, neutral->inline)
  direction_method: trend_proxy — no consensus match; surprise vs
                    trailing-12-print median, band = max(0.5*MAD, eps)
"""
import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "sources"
OUT = HERE / "catalog" / "events.jsonl"

A2F = {"positive": "hot", "negative": "cold", "neutral": "inline"}


def et_date(ts):
    return pd.to_datetime(ts, utc=True).tz_convert(
        "America/New_York").date().isoformat()


def trend_dir(values, actual, eps):
    """actual vs trailing median +/- 0.5*MAD band -> hot/cold/inline."""
    hist = [v for v in values if pd.notna(v)][-13:-1] or \
        [v for v in values if pd.notna(v)][:-1]
    if len(hist) < 6:
        return "inline", None
    med = float(pd.Series(hist).median())
    mad = float((pd.Series(hist) - med).abs().median())
    band = max(0.5 * mad, eps)
    s = actual - med
    d = "inline" if abs(s) <= band else ("hot" if s > 0 else "cold")
    return d, round(s, 4)


def main():
    zl = pd.read_csv(DATA / "ziplime_macro_events.csv")
    co = pd.read_csv(DATA / "consensus_occurrences.csv")
    co["occ_date"] = pd.to_datetime(co.occurrenceTime, utc=True) \
        .dt.tz_convert("America/New_York").dt.date.astype(str)
    co["occ_date"] = pd.to_datetime(co.occ_date)

    events = []

    # ---- CPI: anchor on CPI_ALL_MOM release rows; YoY from sibling rows
    mom = zl[zl.indicator == "CPI_ALL_MOM"].sort_values("release_date_et")
    yoy = zl[zl.indicator == "CPI_ALL_YOY"].set_index("release_date_et")
    cons = co[co.series == "US CPI YoY"]
    yoy_hist = []
    for _, r in mom.iterrows():
        d = pd.Timestamp(r.release_date_et)
        rid = r.event_id.rsplit("_", 1)[-1]  # YYYY-MM
        yrow = yoy.loc[r.release_date_et] if r.release_date_et in yoy.index \
            else None
        ayoy = float(yrow.actual) if yrow is not None and \
            pd.notna(yrow.actual) else None

        near = cons[(cons.occ_date - d).abs() <= pd.Timedelta(days=4)]
        fc_yoy = a2f = None
        if len(near):
            o = near.iloc[(near.occ_date - d).abs().argmin()]
            if pd.notna(o.forecast):
                fc_yoy = float(o.forecast)
            a2f = o.a2f if isinstance(o.a2f, str) else None

        if a2f in A2F:
            direction, method = A2F[a2f], "consensus"
            surprise = round(ayoy - fc_yoy, 3) \
                if ayoy is not None and fc_yoy is not None else None
        else:
            direction, surprise = trend_dir(
                yoy_hist + ([ayoy] if ayoy is not None else []),
                ayoy if ayoy is not None else float("nan"), 0.1)
            method = "trend_proxy"
        if ayoy is not None:
            yoy_hist.append(ayoy)

        events.append({
            "id": f"CPI-{rid}", "date": r.release_date_et,
            "type": "cpi_release", "period": r.reference_period,
            "direction": direction,
            "direction_method": method,
            "surprise_yoy": surprise,
            "actual_mom": r.actual, "actual_yoy": ayoy,
            "forecast_yoy": fc_yoy,
            "note": "BLS CPI 08:30 ET; hot = above consensus/trend -> "
                    "hawkish rates impulse",
        })

    # ---- NFP: headline change, consensus in thousands
    nfp = zl[zl.indicator == "NONFARM_PAYROLLS_CHANGE"] \
        .sort_values("release_date_et")
    cons_n = co[co.series == "US Nonfarm Payrolls"]
    k_hist = []
    for _, r in nfp.iterrows():
        d = pd.Timestamp(r.release_date_et)
        rid = r.event_id.rsplit("_", 1)[-1]
        act_k = round(float(r.actual) / 1000.0, 1) \
            if pd.notna(r.actual) else None

        near = cons_n[(cons_n.occ_date - d).abs() <= pd.Timedelta(days=4)]
        fc_k = a2f = None
        if len(near):
            o = near.iloc[(near.occ_date - d).abs().argmin()]
            if pd.notna(o.forecast):
                fc_k = float(o.forecast)
            a2f = o.a2f if isinstance(o.a2f, str) else None

        if a2f in A2F:
            direction, method = A2F[a2f], "consensus"
            surprise = round(act_k - fc_k, 1) \
                if act_k is not None and fc_k is not None else None
        else:
            direction, surprise = trend_dir(
                k_hist + ([act_k] if act_k is not None else []),
                act_k if act_k is not None else float("nan"), 30.0)
            method = "trend_proxy"
        if act_k is not None:
            k_hist.append(act_k)

        events.append({
            "id": f"NFP-{rid}", "date": r.release_date_et,
            "type": "nfp_release", "period": r.reference_period,
            "direction": direction,
            "direction_method": method,
            "surprise_k": surprise,
            "actual_k": act_k, "forecast_k": fc_k,
            "note": "BLS Employment Situation 08:30 ET; hot = stronger "
                    "labor -> hawkish rates impulse",
        })

    events.sort(key=lambda e: e["date"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")

    from collections import Counter
    print(f"{len(events)} events -> {OUT}")
    print(Counter((e["type"], e["direction"]) for e in events))
    print(Counter(e["direction_method"] for e in events))


if __name__ == "__main__":
    main()
