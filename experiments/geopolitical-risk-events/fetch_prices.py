#!/usr/bin/env python3
"""Fetch daily OHLC for the geopolitical-risk exposure matrix.

Sources (decided Phase 2, card geopolitical-risk-phase2-catalog-build;
price-adjustment repair Phase-2.1, card geopolitical-risk-phase21-catalog-repair):
  SET names : PRIMARY = local siamchart PIT store
              ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set_pit_stocks/<T>.csv
              (the same daily OHLCV the sector-mom12 ledger / set-sector-paper
              uses — verified 2026-12-19, covers 295 names incl. delisted,
              through ~2026-12-14). Override with --set-pit-dir.
              ADJUSTMENT = sibling total-return panel set_pit_stocks_tr/<T>.csv
              (built daily by build_total_return.py inside the paper jobs;
              tr_close is split+dividend+rights adjusted and anchored to the
              latest close). We write tr_close as `adjclose` so CAR returns are
              total-return and split artifacts (PTT 10:1 2018-04-24 etc.) never
              enter the pipeline. Names without a TR panel fall back to raw
              close->adjclose plus split_adjust() best-effort detection.
              FALLBACK = Yahoo chart API <T>.BK when the PIT file is absent.
  US names  : Yahoo chart API (same pattern as tech-shock-events/fetch_prices.py).
  Benchmarks: SPY + ^GSPC (US via Yahoo); ^SET.BK (SET index) — PRIMARY the
              local set.csv index bars from the same chaba-data store the
              sector-mom12 ledger uses (Yahoo .BK index returns ~1 row —
              verified 2026-12-19 — so it is only a last-resort fallback).

Lineage splices (PREDECESSORS): a relisted/renamed ticker continues its
predecessor's PIT history. CPAXT (CP AXTRA) traded as MAKRO until the
2023-06 rename and the 2024-10-01 Ek-Chai amalgamation relisting; Yahoo only
carries CPAXT.BK from 2024-10-03 and MAKRO/CPAXTT are gone from Yahoo. The
splice joins MAKRO PIT rows (through 2023-06-20) with CPAXT.BK rows — the
~15-month CPAXTT-era hole stays empty (no ffill across it; see
ffill_capped() in event_study.py) rather than fabricating flat prices.

Outputs:
  data/set_prices/<T>.csv   date,open,high,low,close,volume,adjclose
                            (adjclose = TR-adjusted where available; raw close
                            columns stay untouched)
  data/us_prices/<T>.csv    same schema as tech-shock (adjclose from Yahoo adjclose)
Resumable; polite pacing + 429 backoff.
Usage: python3 fetch_prices.py [--force] [--set-pit-dir DIR] [--set-tr-dir DIR]
                               [--only TICKER ...]
"""
import argparse, json, os, sys, time, urllib.request, urllib.error
import numpy as np
import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
MATRIX = os.path.join(ROOT, "exposure-matrix.yaml")
OUT_SET = os.path.join(ROOT, "data", "set_prices")
OUT_US = os.path.join(ROOT, "data", "us_prices")
DEFAULT_PIT = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set_pit_stocks")
DEFAULT_TR = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set_pit_stocks_tr")
DEFAULT_SET_INDEX = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set.csv")
P1, P2 = 1420070400, 1798761600  # 2015-01-01 .. 2027-01-01 UTC

# ticker lineage: successor -> predecessor PIT symbol. The predecessor's
# series supplies history before the successor's own coverage begins.
PREDECESSORS = {"CPAXT": "MAKRO"}

# Corporate-action share multipliers m (new/old shares); the theoretical
# ex-date price ratio is ~1/m. Used only when no TR panel exists.
SPLIT_MULTS = [20.0, 10.0, 5.0, 4.0, 3.0, 2.0, 1.5, 0.8, 0.5, 0.4, 0.25,
               0.2, 0.1]
ARTIFACT_LOG_RET = 0.6          # |log ret| above this is a data artifact
SPLIT_TOL = 0.22                # ~25% — split gaps move with the market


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


def split_adjust(df):
    """Best-effort back-adjustment for unadjusted closes.

    Detects |log ret| > ARTIFACT_LOG_RET days whose price ratio matches a
    clean corporate-action factor (1/m for m in SPLIT_MULTS, within
    SPLIT_TOL) and multiplies all earlier adjclose values by 1/m. Ambiguous
    jumps (no clean factor) are left raw — the downstream artifact screen in
    battery_cars.py/event_study.py drops the contaminated pairs. Returns
    (df_with_adjclose, n_adjusted).
    """
    df = df.sort_values("date").reset_index(drop=True).copy()
    close = df["close"].astype(float)
    ret = np.log(close / close.shift(1))
    adj = close.copy()
    n_adj = 0
    for i in range(1, len(df)):
        r = close.iloc[i] / close.iloc[i - 1]
        if not np.isfinite(r) or abs(np.log(r)) <= ARTIFACT_LOG_RET:
            continue
        # find best matching share multiplier m -> theoretical ratio 1/m
        best_m, best_d = None, SPLIT_TOL
        for m in SPLIT_MULTS:
            dev = abs(np.log(r) - np.log(1.0 / m))
            if dev < best_d:
                best_m, best_d = m, dev
        if best_m is None:
            continue                      # not a clean split signature
        adj.iloc[:i] *= (1.0 / best_m)   # scale pre-split prices down
        n_adj += 1
    df["adjclose"] = adj
    return df, n_adj


def pit_frame(src, tr_dir):
    """Load a PIT raw csv + overlay TR tr_close as adjclose when available."""
    df = pd.read_csv(src, parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    tr_path = os.path.join(tr_dir, os.path.basename(src))
    if os.path.exists(tr_path):
        tr = pd.read_csv(tr_path, parse_dates=["date"])
        df = df.merge(tr[["date", "tr_close"]], on="date", how="left")
        n_missing = int(df["tr_close"].isna().sum())
        df["adjclose"] = df["tr_close"].fillna(df["close"])
        df = df.drop(columns=["tr_close"])
        src_note = f"pit+tr ({n_missing} tr gaps)"
    else:
        df, n_adj = split_adjust(df)
        src_note = f"pit+splitadj({n_adj})" if n_adj else "pit+splitadj(0)"
    df = df[["date", "open", "high", "low", "close", "volume", "adjclose"]]
    return df, src_note


def fetch_set(t, pit_dir, tr_dir, force):
    """SET name: prefer local PIT store, else predecessor splice + Yahoo."""
    outdir = OUT_SET
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, t + ".csv")
    if os.path.exists(path) and not force:
        return True, "cached"
    src = os.path.join(pit_dir, t + ".csv")
    if os.path.exists(src):
        df, note = pit_frame(src, tr_dir)
        df.to_csv(path, index=False)
        return True, (f"{note} {len(df)} rows "
                      f"{df.date.min().date()}..{df.date.max().date()}")

    # lineage splice: predecessor PIT history + own Yahoo .BK tail
    pred = PREDECESSORS.get(t)
    pred_src = os.path.join(pit_dir, pred + ".csv") if pred else None
    if pred_src and os.path.exists(pred_src):
        try:
            own = yahoo_fetch(t + ".BK")
        except Exception as ex:
            own = None
            own_err = f"{type(ex).__name__} {ex}"
        pred_df, pnote = pit_frame(pred_src, tr_dir)
        parts = [pred_df]
        if own is not None and len(own):
            own = own.copy()
            own["date"] = pd.to_datetime(own["date"])
            first_own = own["date"].min()
            pred_df = pred_df[pred_df["date"] < first_own]
            parts = [pred_df, own]
            tail = f"+yahoo.BK {len(own)} rows from {first_own}"
        else:
            tail = f"(yahoo.BK failed: {own_err if own is None else 'empty'} — predecessor only)"
        df = pd.concat(parts, ignore_index=True).dropna(subset=["close"])
        df = df.drop_duplicates(subset=["date"]).sort_values("date")
        df = df[["date", "open", "high", "low", "close", "volume", "adjclose"]]
        df.to_csv(path, index=False)
        return True, (f"splice {pred}->{t} {pnote} {len(df)} rows "
                      f"{df.date.min().date()}..{df.date.max().date()} {tail}")

    # fallback: Yahoo .BK
    ok, info = fetch_yahoo_to(t + ".BK", outdir, fname=t)
    if ok:
        return True, f"yahoo.BK {info}"
    return False, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--set-pit-dir", default=DEFAULT_PIT)
    ap.add_argument("--set-tr-dir", default=DEFAULT_TR,
                    help="sibling total-return panel dir (set_pit_stocks_tr)")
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
        good, info = fetch_set(t, a.set_pit_dir, a.set_tr_dir, a.force)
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
