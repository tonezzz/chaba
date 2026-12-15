#!/usr/bin/env python3
"""MAI executable-proxy evaluation (card god-mai-executable-proxy).

Answers: can MAI dual-momentum be traded through an executable proxy?

Pipeline (all data gitignored — regenerate, don't commit):
  1. fetch: siamchart full-history EOD zip -> per-ticker daily CSVs
     (MAI index, candidate ETFs, ~199 current mai constituents matched
     from investing.com component names -> TradingView tickers).
  2. eval: equal-weight / turnover-weighted baskets vs MAI —
     daily-return correlation, tracking error, liquidity.
  3. score: exact_rules dual-momentum (score_wave1.evaluate_mai
     semantics) run proxy-natively AND with MAI-index signals executed
     on the proxy.

Usage:
  uv run --no-project --with pandas --with numpy \
      python3 mai_proxy_eval.py --data-dir <gold-lab data dir> \
          --basket-dir <dir of per-ticker CSVs> --out <json>

--fetch-tickers <file> with one ticker per line also re-parses the
siamchart zip into --basket-dir (needs ~102MB download, ~3min).
"""
import argparse
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

MOM_N = 126
SMA_N = 200
COST = 0.0015
SIAM_FULL = "https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip"
SIAM_YEAR = "https://siamchart.com/downloads/set-archive_EOD.zip"
SINCE = "2010-01-01"
ETF_CANDIDATES = ["TDEX", "BSET100", "BMSCG", "1DIV"]
INDEX_TICKERS = {"MAI", "SET", "SET50"}


# ---------------- fetch ----------------

def _http(url, timeout=600):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def _cell(v):
    v = (v or "").strip()
    if v in ("", "-"):
        return None
    try:
        return float(v)
    except ValueError:
        return v


def _parse_zip(blob, wanted, since, rows):
    date_re = re.compile(r"(\d{4}-\d{2}-\d{2})")
    n = 0
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in z.namelist():
            if not name.endswith(".csv"):
                continue
            m = date_re.search(name)
            if m and m.group(1) < since:
                continue
            n += 1
            try:
                with z.open(name) as fh:
                    text = io.TextIOWrapper(fh, encoding="utf-8",
                                            errors="replace")
                    for line in text:
                        p = line.rstrip("\n").split(",")
                        if len(p) < 7 or p[0] not in wanted:
                            continue
                        d = "%s-%s-%s" % (p[1][0:4], p[1][4:6], p[1][6:8])
                        rows[p[0]][d] = [_cell(p[2]), _cell(p[3]),
                                         _cell(p[4]), _cell(p[5]),
                                         _cell(p[6])]
            except Exception:
                continue
    print(f"  members parsed: {n}", file=sys.stderr)
    return rows


def fetch_tickers(tickers, out_dir):
    """Download siamchart zips once; write <ticker>.csv per ticker."""
    import csv
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wanted = set(tickers) | INDEX_TICKERS | set(ETF_CANDIDATES)
    rows = {t: {} for t in wanted}
    print("downloading siamchart full archive (~102MB)...",
          file=sys.stderr)
    rows = _parse_zip(_http(SIAM_FULL), wanted, SINCE, rows)
    rows = _parse_zip(_http(SIAM_YEAR), wanted, "1970-01-01", rows)
    for t, rr in rows.items():
        if not rr:
            print(f"  WARNING no rows for {t}", file=sys.stderr)
            continue
        with open(out_dir / f"{t}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "open", "high", "low", "close", "volume"])
            for d in sorted(rr):
                w.writerow([d] + rr[d])
    print(f"wrote {sum(1 for r in rows.values() if r)} tickers",
          file=sys.stderr)


# ---------------- eval ----------------

def load_close(path):
    df = pd.read_csv(path, parse_dates=["date"])
    df = df.set_index("date")
    col = "close" if "close" in df.columns else df.columns[0]
    return df[col].astype(float).sort_index()


def load_turnover(path):
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    return df["close"].astype(float) * df["volume"].astype(float)


def basket_returns(panel, turnover, names, mode="ew"):
    """Daily basket return series from a close panel + turnover panel."""
    cols = [c for c in names if c in panel.columns]
    if not cols:
        return None
    rets = panel[cols].pct_change()
    if mode == "ew":
        return rets.mean(axis=1)
    w = turnover[cols].median().clip(lower=0)
    w = w / w.sum()
    return (rets * w).sum(axis=1, min_count=max(3, len(cols) // 4))


def level(ret):
    return (1 + ret.fillna(0)).cumprod()


def proxy_stats(mai, px, label):
    j = pd.DataFrame({"mai": mai, "p": px}).dropna().loc["2015-01-01":]
    j = j[j.index <= mai.index[-1]]
    both = pd.concat([j["mai"].pct_change().rename("m"),
                      j["p"].pct_change().rename("p")], axis=1).dropna()
    rm, rp = both["m"], both["p"]
    corr = float(rm.corr(rp))
    te = float((rp - rm).std() * np.sqrt(252))
    beta = float(np.cov(rm, rp)[0, 1] / np.var(rm))
    return {
        "label": label,
        "n_days": int(len(j)),
        "corr_daily": round(corr, 4),
        "te_ann_pct": round(te * 100, 2),
        "beta": round(beta, 3),
        "r2": round(corr ** 2, 3),
        "proxy_ret_pct": round(float(j["p"].iloc[-1] / j["p"].iloc[0] - 1)
                               * 100, 2),
        "mai_ret_pct": round(float(j["mai"].iloc[-1] / j["mai"].iloc[0] - 1)
                             * 100, 2),
    }


def dual_mom(px, thb, start="2015-06-01", sig=None, end=None):
    """exact_rules dual-momentum. sig=None -> signals on px itself;
    sig=series -> signals on sig, P&L on px (signal-observable variant)."""
    s = sig if sig is not None else px
    idx = s.index.union(px.index).sort_values()
    df = pd.DataFrame(index=idx)
    df["sig"] = s.reindex(idx, method="ffill")
    df["px"] = px.reindex(idx, method="ffill")
    df["sma200"] = df["sig"].rolling(SMA_N).mean()
    df["mom6m"] = df["sig"].pct_change(MOM_N)
    t = thb.reindex(idx, method="ffill")
    df["thb_mom6m"] = t.pct_change(MOM_N)
    df = df.dropna(subset=["mom6m", "thb_mom6m", "sma200", "px"])
    if end:
        df = df[df.index <= pd.Timestamp(end)]
    start_ts = pd.Timestamp(start)
    rows = []
    pos, prev = "FLAT", None
    eq = 1.0
    b0 = None
    for d, row in df.iterrows():
        p = float(row["px"])
        if b0 is None and d >= start_ts:
            b0 = p
        if prev is not None and pos == "LONG":
            eq *= p / prev
        if d < start_ts:
            prev = p
            continue
        if pos == "FLAT":
            if row["mom6m"] > 0 and row["thb_mom6m"] < 0:
                pos = "LONG"
                eq *= 1 - COST
        elif float(row["sig"]) < row["sma200"]:
            eq *= 1 - COST
            pos = "FLAT"
        if d >= start_ts:
            rows.append({"date": str(d.date()), "eq": eq,
                         "bench_eq": p / b0 if b0 else np.nan,
                         "pos": pos})
        prev = p
    led = pd.DataFrame(rows)
    if led.empty:
        return None
    eqs = led["eq"].astype(float)
    daily = eqs.pct_change().dropna()
    yrs = len(led) / 252.0
    return {
        "window": f"{led['date'].iloc[0]}..{led['date'].iloc[-1]}",
        "total_ret_pct": round(float(eqs.iloc[-1] - 1) * 100, 2),
        "bench_ret_pct": round(float(led["bench_eq"].iloc[-1] - 1) * 100, 2),
        "cagr_pct": round(float(eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs > 0 else None,
        "sharpe": round(float(daily.mean() / daily.std() * np.sqrt(252)), 3)
        if daily.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        "pct_days_long": round(float((led["pos"] == "LONG").mean()) * 100, 1),
    }


def evaluate(data_dir, basket_dir, start="2015-06-01"):
    data_dir, basket_dir = Path(data_dir), Path(basket_dir)
    mai = load_close(data_dir / "mai.csv")
    thb = load_close(data_dir / "usd_thb.csv")

    closes, turns = {}, {}
    for f in sorted(basket_dir.glob("*.csv")):
        t = f.stem
        if t in INDEX_TICKERS or t in ETF_CANDIDATES:
            continue
        try:
            closes[t] = load_close(f)
            turns[t] = load_turnover(f)
        except Exception as e:
            print(f"  skip {t}: {e}", file=sys.stderr)
    panel = pd.DataFrame(closes).sort_index()
    turnover = pd.DataFrame(turns).sort_index()
    med_turn = turnover.median()

    out = {"n_member_tickers": len(closes),
           "med_member_turnover_mthb":
               round(float(med_turn.median() / 1e6), 3),
           "members_ge2m_thb": int((med_turn >= 2e6).sum()),
           "candidates": {}}

    cands = {}
    # baskets
    all_names = panel.columns.tolist()
    cands["ew_all_members"] = level(basket_returns(panel, turnover,
                                                 all_names, "ew"))
    for thr in (1.0, 2.0, 5.0):
        names = med_turn[med_turn >= thr * 1e6].index.tolist()
        cands[f"ew_members_turnover_gt{thr}m"] = level(
            basket_returns(panel, turnover, names, "ew"))
    cands["tw_all_members"] = level(basket_returns(panel, turnover,
                                                 all_names, "tw"))
    liq = med_turn[med_turn >= 2e6].index.tolist()
    cands["tw_members_turnover_gt2m"] = level(
        basket_returns(panel, turnover, liq, "tw"))
    # ETFs from basket dir
    for etf in ETF_CANDIDATES:
        p = basket_dir / f"{etf}.csv"
        if p.exists():
            cands[etf.lower()] = load_close(p)

    for name, px in cands.items():
        if px is None or len(px.dropna()) < 200:
            continue
        entry = {"tracking": proxy_stats(mai, px, name)}
        pxn = px.dropna()
        pxn.index = pd.to_datetime(pxn.index)
        entry["dualmom_proxy_native"] = dual_mom(pxn, thb, start)
        entry["dualmom_mai_signal_on_proxy"] = dual_mom(pxn, thb, start,
                                                      sig=mai)
        out["candidates"][name] = entry
        # persist proxy-native ledger? keep scorecard only
    # index baseline for reference
    out["mai_index_dualmom"] = dual_mom(mai, thb, start)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--basket-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fetch-tickers", default=None,
                    help="file of tickers; fetch into --basket-dir then exit")
    ap.add_argument("--start", default="2015-06-01")
    a = ap.parse_args()
    if a.fetch_tickers:
        tickers = [l.strip() for l in open(a.fetch_tickers) if l.strip()]
        fetch_tickers(tickers, a.basket_dir)
        return
    res = evaluate(a.data_dir, a.basket_dir, a.start)
    Path(a.out).write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str)[:4000])


if __name__ == "__main__":
    main()
