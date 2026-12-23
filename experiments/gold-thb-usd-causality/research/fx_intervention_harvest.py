#!/usr/bin/env python3
"""FX-intervention episode harvest -> event store (card
lab-fx-intervention-gold-politics, prereg research/prereg/
fx_intervention.yml).

BOT publishes NO intervention dates/amounts (verified 2026-12-19:
bot.or.th "Net Foreign Exchange Operations" page = one semi-annual
aggregate only; apigw.bot.or.th dead per OPS-2670; IMF WPFXI
key-gated). Harvest = detection + stated-confirmation hybrid:

  price_signature  USDTHB daily log-return residual vs a DXY-implied
                   move (OLS beta on the full sample) with |resid|
                   >= RESID_THR, clustered within CLUSTER_TD; episode
                   anchored at the max-|resid| day. These are
                   "unexplained large baht moves" — the operational
                   proxy for intervention episodes (BOT leans against
                   spot pressure; idiosyncratic Thai news days are the
                   known contamination).
  stated_confirmed press-verified BOT intervention windows; when a
                   detected episode sits within ANCHOR_TD of the
                   window the episode is upgraded (subtype=
                   stated_confirmed, confidence=medium); otherwise a
                   stated_window record is anchored at the window's
                   max-|resid| day (confidence=low, date_note discloses
                   window-level dating).

Outputs:
  experiments/event-store/events/fx_intervention.jsonl  (via store.append)
  data/fx_intervention_episodes.csv                    (gitignored)

Run:
  python3 experiments/gold-thb-usd-causality/research/fx_intervention_harvest.py
      [--data-dir DIR] [--dry-run]
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]                      # gold-thb-usd-causality/
REPO = HERE.parents[2]                      # repo root
sys.path.insert(0, str(REPO / "experiments" / "event-store"))
import store  # noqa: E402

CARD = "lab-fx-intervention-gold-politics"
RESID_THR = 0.010          # |resid| >= 1.0% daily
CLUSTER_TD = 10            # merge flagged days within 10 calendar days
ANCHOR_TD = 15             # stated<->detected merge radius (calendar)

# Press-verified BOT intervention statements (all inside usd_thb.csv
# coverage 2014-11..2026-12). Windows are the stated/lookback period;
# the exact intervention days are never published.
STATED = [
    ("2018-06-15", "2018-07-31",
     "BOT sold USD 'sporadically' to slow baht slide (9-month low)",
     "https://www.bangkokpost.com/business/general/1502314/"
     "central-bank-steps-in-to-slow-baht-slide"),
    ("2020-10-01", "2020-11-30",
     "BOT intervened to curb baht appreciation (governor 5y lookback; "
     "baht 10-month high 30.13 on 2020-11-16)",
     "https://www.businesstimes.com.sg/companies-markets/banking-finance/"
     "thai-central-bank-intervenes-curb-rapid-rise-baht"),
    ("2022-09-15", "2022-10-15",
     "BOT 'entered the market' to reduce volatility; baht at 16-yr lows",
     "https://www.bangkokpost.com/business/general/2404841/"
     "bot-says-it-has-intervened-to-steady-baht"),
    ("2024-04-15", "2024-04-30",
     "BOT intervened 'at times' after baht breached 37 (6-month low)",
     "https://www.bangkokpost.com/business/general/2781395/"
     "central-bank-intervenes-to-steady-baht"),
    ("2024-08-01", "2024-10-05",
     "BOT managed baht during Aug-Sep surge (31-month high 32.40)",
     "https://www.bangkokpost.com/business/general/2875118/"
     "central-bank-intervenes-in-bahts-exchange-rate"),
    ("2025-08-15", "2025-09-19",
     "BOT intervened to slow baht rise; ~31.87, strongest in 4 years",
     "https://www.bangkokpost.com/business/general/3107316/"
     "bank-of-thailand-intervenes-to-slow-currency-moves-official"),
]


def load_fx(data_dir):
    thb = pd.read_csv(data_dir / "usd_thb.csv", parse_dates=["date"]) \
        .set_index("date").sort_index()
    dxy = pd.read_csv(data_dir / "dxy.csv", parse_dates=["date"]) \
        .set_index("date").sort_index()
    r_thb = np.log(thb["close"] / thb["close"].shift(1))
    r_dxy = np.log(dxy["close"] / dxy["close"].shift(1))
    df = pd.concat([r_thb.rename("thb"), r_dxy.rename("dxy")],
                   axis=1, join="inner").dropna()
    return df


def detect(df):
    """Return df with resid + flagged episode anchors."""
    b, a = np.polyfit(df["dxy"], df["thb"], 1)
    df = df.copy()
    df["resid"] = df["thb"] - (a + b * df["dxy"])
    df["flag"] = df["resid"].abs() >= RESID_THR
    # cluster flagged days within CLUSTER_TD calendar days
    fl = df.index[df["flag"]]
    episodes = []
    cur = []
    for d in fl:
        if cur and (d - cur[-1]).days <= CLUSTER_TD:
            cur.append(d)
        else:
            if cur:
                episodes.append(cur)
            cur = [d]
    if cur:
        episodes.append(cur)
    anchors = []
    for ep in episodes:
        sub = df.loc[ep]
        a_date = sub["resid"].abs().idxmax()
        anchors.append({
            "date": a_date,
            "resid": float(df.loc[a_date, "resid"]),
            "thb_ret": float(df.loc[a_date, "thb"]),
            "dxy_ret": float(df.loc[a_date, "dxy"]),
            "n_flagged": int(len(ep)),
            "cluster_first": ep[0], "cluster_last": ep[-1],
        })
    return df, anchors


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", default=str(
        Path.home() / "CascadeProjects" / "chaba-data" /
        "gold-thb-usd-causality" / "data"))
    ap.add_argument("--tier-env", default=True,
                    help="honor $DATA_DIR/gold-thb-usd-causality/data")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import os
    data_dir = Path(args.data_dir)
    if args.tier_env and os.environ.get("DATA_DIR"):
        cand = Path(os.environ["DATA_DIR"]) / "gold-thb-usd-causality" / "data"
        if cand.is_dir():
            data_dir = cand

    df, anchors = detect(load_fx(data_dir))
    print(f"sample {df.index.min().date()}..{df.index.max().date()} "
          f"n={len(df)}  beta={np.polyfit(df['dxy'], df['thb'], 1)[0]:.3f}")
    print(f"detected episodes: {len(anchors)}")

    records = []
    used = set()
    # stated windows first: upgrade matching detected episodes
    for w0, w1, note, src in STATED:
        w = df.loc[w0:w1]
        if w.empty:
            print(f"  ! stated window {w0}..{w1} has no FX days")
            continue
        a_date = w["resid"].abs().idxmax()
        match = None
        for i, ep in enumerate(anchors):
            if abs((ep["date"] - a_date).days) <= ANCHOR_TD and i not in used:
                match = i
                break
        if match is not None:
            used.add(match)
            ep = anchors[match]
            subtype, conf = "stated_confirmed", "medium"
            date_note = (f"press-confirmed intervention window "
                         f"{w0}..{w1}; anchored on strongest |resid| "
                         f"day in window")
        else:
            ep = {"date": a_date,
                  "resid": float(w.loc[a_date, "resid"]),
                  "thb_ret": float(w.loc[a_date, "thb"]),
                  "dxy_ret": float(w.loc[a_date, "dxy"]),
                  "n_flagged": 0,
                  "cluster_first": a_date, "cluster_last": a_date}
            subtype, conf = "stated_window", "low"
            date_note = (f"window-level confirmation only — exact "
                         f"intervention days unpublished; anchored on "
                         f"strongest |resid| day in {w0}..{w1}")
        records.append({
            "class": "fx_intervention", "subtype": subtype,
            "ann_date": ep["date"].strftime("%Y-%m-%d"),
            "effective_date": None,
            "entity": "USDTHB", "entities": ["USDTHB", "SET"],
            "direction": "thb_weakens" if ep["resid"] > 0
                         else "thb_strengthens",
            "source": src, "confidence": conf, "card_ref": CARD,
            "first_seen": "2026-12-19", "market": "th",
            "title": f"BOT FX intervention {ep['date'].date()} "
                     f"({subtype})",
            "meta": {"resid": round(ep["resid"], 5),
                     "thb_ret": round(ep["thb_ret"], 5),
                     "dxy_ret": round(ep["dxy_ret"], 5),
                     "n_flagged": ep["n_flagged"],
                     "stated_note": note, "date_note": date_note},
        })
        print(f"  stated {w0}..{w1} -> {ep['date'].date()} "
              f"{subtype} resid={ep['resid']:+.3%}")

    for i, ep in enumerate(anchors):
        if i in used:
            continue
        records.append({
            "class": "fx_intervention", "subtype": "price_signature",
            "ann_date": ep["date"].strftime("%Y-%m-%d"),
            "effective_date": None,
            "entity": "USDTHB", "entities": ["USDTHB", "SET"],
            "direction": "thb_weakens" if ep["resid"] > 0
                         else "thb_strengthens",
            "source": "fx_intervention_harvest.py resid-detector",
            "confidence": "low", "card_ref": CARD,
            "first_seen": "2026-12-19", "market": "th",
            "title": f"USDTHB unexplained move {ep['date'].date()}",
            "meta": {"resid": round(ep["resid"], 5),
                     "thb_ret": round(ep["thb_ret"], 5),
                     "dxy_ret": round(ep["dxy_ret"], 5),
                     "n_flagged": ep["n_flagged"],
                     "cluster": [ep["cluster_first"].strftime("%Y-%m-%d"),
                                 ep["cluster_last"].strftime("%Y-%m-%d")],
                     "date_note": "detected |resid|>=1% vs DXY-implied "
                                  "move; intervention unconfirmed"},
        })

    # episode table for the report/data dir
    rows = [{"ann_date": r["ann_date"], "subtype": r["subtype"],
             "resid": r["meta"]["resid"], "thb_ret": r["meta"]["thb_ret"],
             "direction": r["direction"]} for r in records]
    epdf = pd.DataFrame(rows).sort_values("ann_date")
    out_csv = ROOT / "data" / "fx_intervention_episodes.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    epdf.to_csv(out_csv, index=False)
    print(f"wrote {out_csv} ({len(epdf)} rows)")

    added = skipped = 0
    for r in records:
        try:
            _, did = store.append(r, dry_run=args.dry_run)
        except ValueError as e:
            print(f"  ! skip: {e}")
            skipped += 1
            continue
        added += did
        skipped += (not did)
    print(f"store: added={added} dup/bad={skipped}"
          + (" (dry-run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
