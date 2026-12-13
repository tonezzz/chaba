"""Graph edge filter + k-NN with silver (XAG) and volatility targeting.

Same as trended_graph_knn_silver.py, but the position is scaled by
TARGET_VOL / trailing realized XAU volatility. Research only.

Usage:
    WINDOW=2 K=30 TARGET_VOL=0.20 .venv/bin/python trended_graph_knn_vol_silver.py
"""
import json
import os
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.stattools import grangercausalitytests

warnings.filterwarnings("ignore", category=FutureWarning)

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
LOOKBACK = int(os.environ.get("LOOKBACK", "252"))
WINDOW = int(os.environ.get("WINDOW", "2"))
K = int(os.environ.get("K", "30"))
WEIGHTED = os.environ.get("WEIGHTED", "1") in ("1", "true", "True", "yes")
P_THRESHOLD = float(os.environ.get("P_THRESHOLD", "0.01"))
MAX_LAG = int(os.environ.get("MAX_LAG", "2"))
EDGE_LOOKBACK = int(os.environ.get("EDGE_LOOKBACK", "504"))
TC = float(os.environ.get("TC", "0.0005"))
TARGET_VOL = float(os.environ.get("TARGET_VOL", "0.10"))
MAX_LEVERAGE = float(os.environ.get("MAX_LEVERAGE", "2.0"))
REGIME = os.environ.get("REGIME", "both")
VOL_WINDOW = int(os.environ.get("VOL_WINDOW", "30"))


def load():
    if not (DATA / "aligned_silver.csv").exists():
        print("Run prepare_silver.py first to generate data/aligned_silver.csv", file=sys.stderr)
        raise SystemExit(1)
    df = pd.read_csv(DATA / "aligned_silver.csv", parse_dates=["date"])
    df = df.sort_values("date").dropna()
    df.set_index("date", inplace=True)
    logdf = np.log(df)
    rets = logdf.diff().dropna()
    rets.columns = ["xau_ret", "thb_ret", "xag_ret"]
    rets["xau_t1"] = logdf["xau"].shift(-1) - logdf["xau"]
    return rets.dropna()


def build_features(df, window):
    cols = ["thb_ret", "xau_ret", "xag_ret"]
    rets = df[cols].values
    n = len(rets)
    X = []
    dates = []
    for t in range(window - 1, n):
        X.append(rets[t - window + 1 : t + 1].ravel().astype(np.float64))
        dates.append(df.index[t])
    return np.array(X), pd.to_datetime(dates)


def search_threshold(y_pred, y_true):
    best = {"sharpe": -np.inf, "threshold": 0.0}
    upper = np.percentile(np.abs(y_pred), 90)
    for c in np.linspace(0.0, upper, 21):
        signal = np.where(np.abs(y_pred) > c, np.sign(y_pred), 0.0)
        rets = signal * y_true
        if rets.std() == 0:
            continue
        sharpe = rets.mean() / rets.std() * np.sqrt(252)
        if sharpe > best["sharpe"]:
            best = {"sharpe": sharpe, "threshold": float(c)}
    return best["threshold"]


def performance(rets, eq):
    rets = rets.dropna()
    if len(rets) == 0 or rets.std() == 0:
        return {"sharpe": 0.0, "annual_return": 0.0, "annual_vol": 0.0, "max_dd": 0.0, "win_rate": 0.0}
    running_max = eq.cummax()
    drawdown = eq / running_max - 1.0
    return {
        "sharpe": float(rets.mean() / rets.std() * np.sqrt(252)),
        "annual_return": float(rets.mean() * 252),
        "annual_vol": float(rets.std() * np.sqrt(252)),
        "max_dd": float(drawdown.min()),
        "win_rate": float((rets > 0).sum() / len(rets)),
    }


def predict(X_train, y_train, X_query, k, weighted):
    knn = NearestNeighbors(n_neighbors=min(k + 1, len(X_train)), metric="euclidean")
    knn.fit(X_train)
    distances, indices = knn.kneighbors(X_query)
    y_pred = []
    for i, (dists, idx) in enumerate(zip(distances, indices)):
        mask = idx != i
        dists = dists[mask][:k]
        idx = idx[mask][:k]
        if weighted:
            w = np.exp(-dists / (dists.mean() + 1e-12))
            w = w / w.sum()
            y_pred.append(float(np.dot(w, y_train[idx])))
        else:
            y_pred.append(float(y_train[idx].mean()))
    return np.array(y_pred)


def granger_p(train, maxlag=2):
    data = train[["xau_ret", "thb_ret"]].dropna().values
    if len(data) < maxlag * 4 + 10:
        return 1.0
    try:
        tests = grangercausalitytests(data, maxlag=maxlag, verbose=False)
        pvals = [tests[lag][0]["ssr_ftest"][1] for lag in tests]
        return float(min(pvals))
    except Exception:
        return 1.0


def main():
    df = load()
    X_all, dates = build_features(df, WINDOW)
    y_all = df.loc[dates, "xau_t1"].values

    month_map = pd.Series(dates).dt.to_period("M")
    months = dates.to_period("M").unique()

    records = []
    prev_pos = 0.0
    equity = 1.0
    month_records = []

    for month in months:
        month_mask = month_map == month
        month_dates = dates[month_mask]
        if len(month_dates) == 0:
            continue
        start = month_dates[0]

        # k-NN train: LOOKBACK days strictly before month
        train_end = start - pd.Timedelta(days=1)
        train_idx = np.array([i for i, d in enumerate(dates) if d < train_end]).astype(int)
        train_idx = train_idx[-LOOKBACK:]

        # Graph train: EDGE_LOOKBACK days before month (raw df days)
        raw_train = df[df.index < start].tail(EDGE_LOOKBACK)
        p_value = granger_p(raw_train)
        graph_active = p_value <= P_THRESHOLD

        # Regime filter based on realized XAU volatility
        vols = raw_train["xau_ret"].rolling(window=VOL_WINDOW, min_periods=VOL_WINDOW).std().dropna()
        if len(vols) > 0:
            current_vol = float(vols.iloc[-1])
            median_vol = float(vols.median())
            if REGIME == "high":
                regime_active = current_vol >= median_vol
            elif REGIME == "low":
                regime_active = current_vol < median_vol
            else:
                regime_active = True
        else:
            current_vol = 0.0
            median_vol = 0.0
            regime_active = False

        edge_active = graph_active and regime_active

        if len(train_idx) < max(WINDOW + K, 63) or not edge_active:
            for d in month_dates:
                records.append({
                    "date": d,
                    "position": 0.0,
                    "y_pred": 0.0,
                    "p_value": float(p_value),
                    "xau_t1": df.loc[d, "xau_t1"],
                    "strategy_ret": 0.0,
                    "equity": equity,
                })
            month_records.append({
                "month": str(month),
                "graph_active": bool(graph_active),
                "regime_active": bool(regime_active),
                "edge_active": bool(edge_active),
                "p_value": float(p_value),
                "current_vol": float(current_vol),
                "median_vol": float(median_vol),
                "threshold": 0.0,
                "n_train": int(len(train_idx)),
                "n_test": int(len(month_dates)),
            })
            continue

        X_train = X_all[train_idx]
        y_train = y_all[train_idx]

        scaler = StandardScaler().fit(X_train)
        X_train_s = scaler.transform(X_train)

        train_pred = predict(X_train_s, y_train, X_train_s, K, WEIGHTED)
        threshold = search_threshold(train_pred, y_train)

        # Volatility-targeted position size for this month
        daily_target = TARGET_VOL / np.sqrt(252)
        realized_vol = y_train.std()
        if realized_vol > 0 and not np.isnan(realized_vol):
            vol_size = min(MAX_LEVERAGE, daily_target / realized_vol)
        else:
            vol_size = 0.0

        test_idx = np.where(month_mask)[0]
        X_test = X_all[test_idx]
        X_test_s = scaler.transform(X_test)
        y_test = y_all[test_idx]
        y_pred = predict(X_train_s, y_train, X_test_s, K, WEIGHTED)

        for d, yp, y in zip(month_dates, y_pred, y_test):
            pos = 0.0
            if yp > threshold:
                pos = vol_size
            elif yp < -threshold:
                pos = -vol_size
            ret = pos * y - TC * abs(pos - prev_pos)
            prev_pos = pos
            equity *= np.exp(ret)
            records.append({
                "date": d,
                "position": pos,
                "y_pred": float(yp),
                "p_value": float(p_value),
                "xau_t1": float(y),
                "strategy_ret": float(ret),
                "equity": float(equity),
            })

        month_records.append({
            "month": str(month),
            "graph_active": bool(graph_active),
            "regime_active": bool(regime_active),
            "edge_active": bool(edge_active),
            "p_value": float(p_value),
            "current_vol": float(current_vol),
            "median_vol": float(median_vol),
            "threshold": threshold,
            "n_train": int(len(train_idx)),
            "n_test": int(len(test_idx)),
        })

    result = pd.DataFrame(records).set_index("date").sort_index()
    buyhold = np.exp(result["xau_t1"].cumsum())
    strat_perf = performance(result["strategy_ret"], result["equity"])
    bh_perf = performance(result["xau_t1"], buyhold)

    print(f"Graph+k-NN+silver vol-sized+regime={REGIME}: WINDOW={WINDOW}, K={K}, TARGET_VOL={TARGET_VOL}, MAX_LEV={MAX_LEVERAGE}, P_THRESHOLD={P_THRESHOLD}, EDGE_LB={EDGE_LOOKBACK}, TC={TC*100:.4f}%")
    print(f"Total OOS days: {len(result)}")
    print(f"Date range: {result.index.min().date()} to {result.index.max().date()}")
    print()

    print(f"=== Graph+k-NN+silver vol-sized+regime={REGIME} (walk-forward OOS) ===")
    for k, v in strat_perf.items():
        print(f"  {k}: {v:.4f}")
    print()

    print("=== Buy-and-hold XAU (same days) ===")
    for k, v in bh_perf.items():
        print(f"  {k}: {v:.4f}")
    print()

    suffix = REGIME.replace("/", "_")
    result.to_csv(DATA / f"trended_graph_knn_vol_silver_regime_{suffix}_equity.csv")
    summary = {
        "window": WINDOW,
        "k": K,
        "regime": REGIME,
        "vol_window": VOL_WINDOW,
        "weighted": WEIGHTED,
        "p_threshold": P_THRESHOLD,
        "max_lag": MAX_LAG,
        "edge_lookback": EDGE_LOOKBACK,
        "lookback_days": LOOKBACK,
        "target_vol": TARGET_VOL,
        "max_leverage": MAX_LEVERAGE,
        "tc_per_trade": TC,
        "n_months": len(month_records),
        "n_days": int(len(result)),
        "strategy_metrics": strat_perf,
        "buyhold_metrics": bh_perf,
        "monthly_thresholds": month_records,
        "note": f"k-NN with THB, XAU, XAG/silver, and volatility sizing; graph edge only in {REGIME} vol regime. Research only.",
    }
    (DATA / f"trended_graph_knn_vol_silver_regime_{suffix}_results.json").write_text(json.dumps(summary, indent=2))
    print(f"Saved: data/trended_graph_knn_vol_silver_regime_{suffix}_equity.csv, data/trended_graph_knn_vol_silver_regime_{suffix}_results.json")


if __name__ == "__main__":
    main()
