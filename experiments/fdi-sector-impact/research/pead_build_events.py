#!/usr/bin/env python3
"""Build the SET PEAD earnings-event panel (card lab-set-pead-study).

Joins three already-banked local sources (all under data/, gitignored):

  data/set50_factsheets/news_index_pre2023.jsonl
      SET newswire index enumerated by live/enum_set_filings.py —
      every disclosure per ticker 2021-12..2026-12 with exact
      `datetime` (+07:00). F45 headlines ("สรุปผลการดำเนินงานของ บจ.")
      are the quarterly/annual operating-result announcements = the
      PEAD event.  Bank/finance groups file a semi-annual variant
      ("งวดครึ่งปีสำหรับกลุ่มสถาบันการเงิน") -> treated as H1 events.

  data/set50_factsheets/filing_urls_pre2023.jsonl
      news_id -> filing downloadUrl; used to date old-scheme zips
      (8-digit names carry no datetime).

  data/set50_factsheets/xlsx_panel.jsonl
      parse_set_filings_xlsx.py output — income_statement rows with
      {period,endDate,eps,net_profit_parent,total_revenue,source_zip}.
      Thai FS are cumulative-YTD; the period label encodes months
      covered: Q<n> = 3-month standalone quarter ending in quarter n,
      6M/9M = cumulative, Q9 = fiscal-year (12M).

Event -> period matching: for each F45 event, candidate panel rows are
those with endDate in [announce-150d, announce-3d]; the winner minimizes
|zip filing datetime - announce datetime| (the FS zip rides the same
disclosure batch as the F45 PDF).  Basis ties (same endDate, 3M vs 9M)
are resolved by this proximity, with headline-implied coverage
(FY->12M, H1->6M, quarter->3M) as prior.

Surprise (PRE-REGISTERED, card spec fallback — Yahoo estimate coverage
for .BK is documented separately and is far below 30%):
  eps_yoy  = eps(period) / eps(same endDate-month AND same months-
             covered, year-1) - 1        (guard prev<=0 -> NaN)
  np_yoy   = same on net_profit_parent (secondary check)
  sue      = (eps_yoy - trailing_mean(eps_yoy of prior 4 scored
             periods for the ticker)) / trailing_std   (NaN if std=0)
Cross-sectional surprise rank is computed per announcement cluster
(events sharing filing YYYY-MM) in pead_event_study.py.

Restatements: per (ticker,endDate,months) keep the EARLIEST zip
(original filing — card forbids restated earnings).

Output: data/pead_events.csv  one row per F45 event
        data/pead_fundamentals.csv  deduped income panel used
Run: python3 research/pead_build_events.py
"""
import json
import math
import os
import re
import sys
from collections import defaultdict

import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
DATA = os.path.join(EXP, "data")
FS = os.path.join(DATA, "set50_factsheets")

F45 = re.compile(r"สรุปผลการดำเนินงานของ บจ\.")
QTR = {"ไตรมาสที่ 1": ("Q1", 3, 3), "ไตรมาสที่ 2": ("Q2", 3, 6),
       "ไตรมาสที่ 3": ("Q3", 3, 9), "ประจำปี": ("FY", 12, 12),
       "งวดครึ่งปี": ("H1", 6, 6)}
IDX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}


def months_of(period):
    if not period:
        return None
    if period.startswith("9M"):
        return 9
    if period.startswith("6M"):
        return 6
    if period.startswith("Q9"):
        return 12
    m = re.match(r"Q(\d)", period)
    return 3 if m else None


def zip_dt(name):
    """New-scheme FIN zips embed DDMMYYYYhhmmss; old 8-digit -> None."""
    m = re.search(r"FIN(\d{2})(\d{2})(\d{4})(\d{6})", name)
    if not m:
        return None
    dd, mm, yy, hms = m.groups()
    return pd.Timestamp(f"{yy}-{mm}-{dd} {hms[:2]}:{hms[2:4]}:{hms[4:]}")


def load_f45_events():
    evs = []
    for line in open(os.path.join(FS, "news_index_pre2023.jsonl")):
        try:
            r = json.loads(line)
        except Exception:
            continue
        h = r.get("headline", "")
        if not F45.search(h):
            continue
        t = r.get("ticker")
        if not t or t in IDX_TICKERS:
            continue
        dt = pd.Timestamp(r["datetime"]).tz_localize(None)
        q = None
        for k, v in QTR.items():
            if k in h:
                q = v
                break
        # corrected re-filings ("(แก้ไข)") share the period; keep the
        # earliest announce per (ticker, quarter-label, ~same month)
        evs.append({"ticker": t, "news_id": r.get("news_id"),
                    "announce": dt, "qlabel": q[0] if q else None,
                    "months_hint": q[1] if q else None,
                    "end_month_hint": q[2] if q else None,
                    "headline": h})
    df = pd.DataFrame(evs).sort_values(["ticker", "announce"])
    # dedupe re-filings: same ticker + same inferred fiscal period.
    # infer fiscal endDate first pass via announce month heuristics is
    # fragile; instead collapse events <10d apart with same qlabel.
    keep = []
    for t, g in df.groupby("ticker"):
        last = None
        for _, r in g.iterrows():
            if (last is not None and r.qlabel == last.qlabel
                    and abs((r.announce - last.announce).days) < 10):
                continue  # corrected re-filing -> keep earliest
            keep.append(r)
            last = r
    return df.loc[[r.name for r in keep]].reset_index(drop=True)


def load_incomes():
    rows = []
    for line in open(os.path.join(FS, "xlsx_panel.jsonl")):
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("statement") != "income_statement":
            continue
        t = r.get("ticker")
        if not t or t in IDX_TICKERS:
            continue
        rows.append({"ticker": t, "period": r.get("period"),
                     "endDate": r.get("endDate"), "months": months_of(r.get("period")),
                     "eps": r.get("eps"), "np": r.get("net_profit_parent"),
                     "rev": r.get("total_revenue"),
                     "zip": r.get("source_zip")})
    df = pd.DataFrame(rows)
    df["zip_dt"] = df["zip"].map(lambda z: zip_dt(z) if z else None)
    # fill missing zip_dt from filing_urls (old-scheme names)
    furl = {}
    for line in open(os.path.join(FS, "filing_urls_pre2023.jsonl")):
        try:
            r = json.loads(line)
        except Exception:
            continue
        u = r.get("url") or ""
        base = u.rsplit("/", 1)[-1]
        fd = r.get("filing_date")
        if base and fd:
            try:
                furl[base] = pd.Timestamp(fd).tz_localize(None)
            except Exception:
                pass
    df["zip_dt"] = df["zip_dt"].fillna(df["zip"].map(furl))
    # dedupe: earliest zip per (ticker,endDate,months); exact-duplicate
    # values collapse first
    df = df.dropna(subset=["endDate", "months"])
    df = df.sort_values(["ticker", "endDate", "months", "zip_dt"])
    df = df.drop_duplicates(subset=["ticker", "endDate", "months", "eps", "np"],
                            keep="first")
    df = df.sort_values(["zip_dt"]).drop_duplicates(
        subset=["ticker", "endDate", "months"], keep="first")
    return df.reset_index(drop=True)


def match_event(row, panel_by_t):
    """Best panel row for one F45 event."""
    cands = panel_by_t.get(row.ticker)
    if cands is None:
        return None, "no-panel"
    a = row.announce.normalize()
    lo, hi = a - pd.Timedelta(days=150), a - pd.Timedelta(days=3)
    c = cands[(cands.endDate >= lo) & (cands.endDate <= hi)]
    if c.empty:
        return None, "no-endDate-window"
    # basis prior from headline
    hint_m = row.months_hint
    c = c.copy()
    c["basis_pen"] = (c.months != hint_m).astype(int) if hint_m else 0
    # proximity to announce datetime
    c["dt_gap"] = (c.zip_dt - row.announce).abs()
    c = c.sort_values(["basis_pen", "dt_gap"],
                      na_position="last")
    best = c.iloc[0]
    gap_days = (a - pd.Timestamp(best.endDate)).days
    if gap_days > 200:
        return None, "stale-endDate"
    return best, "ok"


def main():
    ev = load_f45_events()
    pan = load_incomes()
    print(f"F45 events: {len(ev)}  tickers={ev.ticker.nunique()}  "
          f"range {ev.announce.min().date()}..{ev.announce.max().date()}")
    print(f"income rows: {len(pan)}  tickers={pan.ticker.nunique()}")

    pan["endDate"] = pd.to_datetime(pan["endDate"])
    pby = {t: g.sort_values("endDate") for t, g in pan.groupby("ticker")}

    recs, misses = [], defaultdict(int)
    for _, r in ev.iterrows():
        best, why = match_event(r, pby)
        if best is None:
            misses[why] += 1
            continue
        recs.append({"ticker": r.ticker, "news_id": r.news_id,
                     "announce": r.announce, "announce_t": r.announce.time(),
                     "qlabel": r.qlabel, "months_hint": r.months_hint,
                     "period": best.period, "endDate": best.endDate.date(),
                     "months": int(best.months), "eps": best.eps,
                     "np": best.np, "rev": best.rev, "zip": best.zip})
    E = pd.DataFrame(recs)
    print("matched:", len(E), "misses:", dict(misses))
    if E.empty:
        return
    E["announce"] = pd.to_datetime(E["announce"])
    E["cluster"] = E.announce.dt.strftime("%Y-%m")

    # ---- surprise: same endDate-month + same months-covered, year-1 --
    pan_idx = pan.set_index(["ticker", "endDate", "months"])

    def yoy(row, val):
        try:
            prev = pan_idx.loc[(row.ticker,
                                pd.Timestamp(row.endDate) -
                                pd.DateOffset(years=1),
                                row.months)]
        except KeyError:
            return math.nan
        if isinstance(prev, pd.DataFrame):
            prev = prev.iloc[0]
        p = prev[val]
        c = row[val]
        if p is None or c is None or not (p > 0):
            return math.nan
        try:
            return float(c) / float(p) - 1.0
        except Exception:
            return math.nan

    E["eps_yoy"] = E.apply(lambda r: yoy(r, "eps"), axis=1)
    E["np_yoy"] = E.apply(lambda r: yoy(r, "np"), axis=1)
    # trailing-4 scored-period mean/std of eps_yoy per ticker (expanding,
    # only prior events — no lookahead)
    sue = []
    for t, g in E.sort_values("announce").groupby("ticker"):
        hist = []
        for _, r in g.iterrows():
            if len(hist) >= 4:
                h = [x for x in hist if not math.isnan(x)]
                if len(h) >= 3:
                    m = sum(h) / len(h)
                    sd = (sum((x - m) ** 2 for x in h) /
                          (len(h) - 1)) ** 0.5
                    sue.append((r.name, (r.eps_yoy - m) / sd
                                if sd > 1e-9 and not math.isnan(r.eps_yoy)
                                else math.nan))
                else:
                    sue.append((r.name, math.nan))
            else:
                sue.append((r.name, math.nan))
            if not math.isnan(r.eps_yoy):
                hist.append(r.eps_yoy)
    E["sue"] = pd.Series(dict(sue))

    E.to_csv(os.path.join(DATA, "pead_events.csv"), index=False)
    pan.to_csv(os.path.join(DATA, "pead_fundamentals.csv"), index=False)

    cov_t = E.groupby("ticker").size()
    print("\nper-ticker events: min/med/max",
          cov_t.min(), int(cov_t.median()), cov_t.max())
    print("events with eps_yoy:", int(E.eps_yoy.notna().sum()),
          f"({E.eps_yoy.notna().mean():.0%})")
    print("events with sue:", int(E.sue.notna().sum()))
    print("years covered:", E.endDate.astype(str).str[:4]
          .value_counts().sort_index().to_dict())
    print("by qlabel:", E.qlabel.value_counts().to_dict())


if __name__ == "__main__":
    main()
