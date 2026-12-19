#!/usr/bin/env python3
"""Fetch daily OHLC for the geopolitical-risk exposure matrix.

Sources (decided Phase 2, card geopolitical-risk-phase2-catalog-build):
  SET names : PRIMARY = local siamchart PIT store
              ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set_pit_stocks/<T>.csv
              (the same daily OHLCV the sector-mom12 ledger / set-sector-paper
              uses — verified 2026-12-19, covers 295 names incl. delisted,
              through ~2026-12-14). Override with --set-pit-dir.
              FALLBACK = Yahoo chart API <T>.BK when the PIT file is absent.
  US names  : Yahoo chart API (same pattern as tech-shock-events/fetch_prices.py).
  Benchmarks: SPY + ^GSPC (US via Yahoo); ^SET.BK (SET index) — PRIMARY the
              local set.csv index bars from the same chaba-data store the
              sector-mom12 ledger uses (Yahoo .BK index returns ~1 row —
              verified 2026-12-19 — so it is only a last-resort fallback).

Outputs:
  data/set_prices/<T>.csv   date,open,high,low,close,volume,adjclose (adjclose=close; no dividend adjustment in PIT store)
  data/us_prices/<T>.csv    same schema as tech-shock (adjclose from Yahoo adjclose)
Resumable; polite pacing + 429 backoff.
Usage: python3 fetch_prices.py [--force] [--set-pit-dir DIR] [--only TICKER ...]
"""
import argparse, json, os, sys, time, urllib.request, urllib.error
import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
MATRIX = os.path.join(ROOT, "exposure-matrix.yaml")
OUT_SET = os.path.join(ROOT, "data", "set_prices")
OUT_US = os.path.join(ROOT, "data", "us_prices")
DEFAULT_PIT = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set_pit_stocks")
DEFAULT_SET_INDEX = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set.csv")
P1, P2 = 1420070400, 1798761600  # 2015-01-01 .. 2027-01-01 UTC


def load_names():
    d = yaml.safe_load(open(MATRIX))
    return [(c["ticker"], c["exchange"]) for c in d["companies"]]


def yahoo_fetch(t):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{t}"
           f"?period1={P1}&period2={P2}&interval=1d&events=div%2Csplit")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())
    res = d["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose")
    df = pd.DataFrame({
        "date": pd.to_datetime(ts, unit="s", utc=True).tz_convert("America/New_York").date,
        "open": q.get("open"), "high": q.get("high"), "low": q.get("low"),
        "close": q.get("close"), "volume": q.get("volume"),
        "adjclose": adj if adj else q.get("close"),
    })
    return df.dropna(subset=["close"])


def fetch_yahoo_to(t, outdir, fname=None):
    """Yahoo fetch with 429 backoff; returns (ok, n_rows_or_err)."""
    path = os.path.join(outdir, (fname or t).replace("^", "_") + ".csv")
    for attempt in range(4):
        try:
            df = yahoo_fetch(t)
            if len(df) < 50:
                raise ValueError(f"only {len(df)} rows")
            df.to_csv(path, index=False)
            return True, len(df)
        except urllib.error.HTTPError as ex:
            if ex.code == 429 and attempt < 3:
                time.sleep(10 * (attempt + 1)); continue
            return False, f"HTTP {ex.code}"
        except Exception as ex:
            return False, f"{type(ex).__name__} {ex}"
    return False, "retries exhausted"


def fetch_set(t, pit_dir, force):
    """SET name: prefer local PIT store, else Yahoo <T>.BK."""
    outdir = OUT_SET
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, t + ".csv")
    if os.path.exists(path) and not force:
        return True, "cached"
    src = os.path.join(pit_dir, t + ".csv")
    if os.path.exists(src):
        df = pd.read_csv(src, parse_dates=["date"])
        df = df.dropna(subset=["close"]).sort_values("date")
        if "adjclose" not in df.columns:
            df["adjclose"] = df["close"]
        df = df[["date", "open", "high", "low", "close", "volume", "adjclose"]]
        df.to_csv(path, index=False)
        return True, f"pit {len(df)} rows {df.date.min().date()}..{df.date.max().date()}"
    # fallback: Yahoo .BK
    ok, info = fetch_yahoo_to(t + ".BK", outdir, fname=t)
    if ok:
        return True, f"yahoo.BK {info}"
    return False, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--set-pit-dir", default=DEFAULT_PIT)
    ap.add_argument("--set-index", default=DEFAULT_SET_INDEX,
                    help="local SET index CSV (date,open,high,low,close,volume)")
    ap.add_argument("--only", nargs="*", default=None)
    a = ap.parse_args()
    os.makedirs(OUT_SET, exist_ok=True)
    os.makedirs(OUT_US, exist_ok=True)

    names = load_names()
    if a.only:
        names = [n for n in names if n[0] in set(a.only)]

    # benchmarks always ensured
    bench_us = ["SPY", "^GSPC"]
    bench_set = ["^SET.BK"]

    ok, fail = [], []

    # --- SET names ---
    for t, exch in names:
        if exch != "SET":
            continue
        if a.only and t not in a.only:
            continue
        good, info = fetch_set(t, a.set_pit_dir, a.force)
        (ok if good else fail).append(t)
        print(f"SET {t}: {'OK' if good else 'FAIL'} {info}", flush=True)
        time.sleep(0.3)

    # --- US names ---
    for t, exch in names:
        if exch == "SET":
            continue
        path = os.path.join(OUT_US, t.replace("^", "_") + ".csv")
        if os.path.exists(path) and not a.force:
            ok.append(t); continue
        good, info = fetch_yahoo_to(t, OUT_US)
        (ok if good else fail).append(t)
        print(f"US  {t}: {'OK' if good else 'FAIL'} {info}", flush=True)
        time.sleep(0.35)

    # --- benchmarks ---
    for t in bench_us:
        good, info = fetch_yahoo_to(t, OUT_US)
        (ok if good else fail).append(t)
        print(f"US  {t}: {'OK' if good else 'FAIL'} {info}", flush=True)
        time.sleep(0.35)
    for t in bench_set:
        path = os.path.join(OUT_SET, t.replace("^", "_") + ".csv")
        if os.path.exists(path) and not a.force:
            ok.append(t); continue
        # primary: local set.csv index bars (same store as sector-mom12 ledger)
        if os.path.exists(a.set_index):
            df = pd.read_csv(a.set_index, parse_dates=["date"]).dropna(subset=["close"])
            df = df.sort_values("date")
            if "adjclose" not in df.columns:
                df["adjclose"] = df["close"]
            df = df[["date", "open", "high", "low", "close", "volume", "adjclose"]]
            df.to_csv(path, index=False)
            ok.append(t)
            print(f"SET {t}: OK local-index {len(df)} rows {df.date.min().date()}..{df.date.max().date()}", flush=True)
        else:
            good, info = fetch_yahoo_to(t, OUT_SET)
            (ok if good else fail).append(t)
            print(f"SET {t}: {'OK' if good else 'FAIL'} {info} (yahoo fallback — index history unreliable)", flush=True)
        time.sleep(0.35)

    print(f"DONE ok={len(ok)} fail={len(fail)} fails={fail}")


if __name__ == "__main__":
    main()
