#!/usr/bin/env python3
"""Weekly multi-asset news-sentiment eval for the gold lab.

Card news-sentiment-auto-eval / OPS-2293. Runs the score_window.py
sentiment-variant machinery — sentgate / sentaug / sentsolo vs the
threshold baseline — once per week per asset and appends one JSON line
per (asset, variant, metric) to data/sentiment_eval.jsonl:

    {"date": "2026-12-20", "asset": "xau", "variant": "sentgate",
     "metric": "window_dir_acc", "value": 0.5667, "n_scored_days": 14,
     "window": 30, "low_power": true, ...}

Assets and conventions (sentiment +1 always means "asset up"; thb is
sign-flipped because +1 = baht appreciates = USD/THB DOWN):

  xau — score_window.build_predictions() verbatim: the lab's real
        THB->XAU monthly-recalibrated threshold baseline plus the three
        sentiment variants vs next-day XAU return. Sentiment read from
        data/news_sentiment_xau.csv, falling back to the legacy
        news_sentiment.csv mirror (byte-identical today).
  thb — no lab causality model exists for USD/THB itself, so the
        threshold baseline is the same Sharpe-searched monthly threshold
        on the asset's OWN TREND_WINDOW-day return sum, with the signal
        direction (momentum vs mean-reversion) also searched on the
        train window — the generic analogue of score_window's fixed-
        direction THB->XAU threshold. Target = next-day USD/THB log
        return read from returns.csv thb_ret (untracked, always fresh),
        sign-flipped into baht terms.
  set — same generic machinery vs next-day SET index return
        (data/set.csv close -> log return, falling back to set50.csv);
        +1 = SET up.

LOW-POWER GUARD: n_scored_days = OOS prediction days carrying a
sentiment score. thb/set scores are trailing 120h/168h news windows and
even xau's 30h window overlaps day to day, so the raw count overstates
the evidence — n_eff_days discounts lag-1 autocorrelation of the
sentiment series (AR(1) approx, rho clipped to [0, 0.95]). While
n_eff_days < LOW_POWER_DAYS (default 60) every line for that asset is
low_power:true and NO verdict is emitted — the job exists to accumulate
the evidence trail for the ~2027-01-04 scorer-flip gate, the OPS-2273
sentiment-as-feature decision, and the OPS-2290 live-vs-GDELT-hist
comparison (same variant definitions), not to decide early.

Metrics per variant: window_dir_acc (last-WINDOW predictions, with
Wilson 90% CI + binomial p-values where score_window.score computes
them), oos_dir_acc (full OOS span), coverage_dir_acc (accuracy on
sentiment-covered days only — for threshold this is its accuracy on the
SAME covered days, the honest comparison while coverage is partial).

Read-only on data/ — the only write is appending data/sentiment_eval.jsonl.
Journalctl carries the human summary (stdout).

Usage:
    .venv/bin/python sentiment_eval.py                  # append JSONL
    .venv/bin/python sentiment_eval.py --dry-run        # print, no write
    .venv/bin/python sentiment_eval.py --data-dir /path/to/data
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import score_window  # noqa: E402  (same-dir lab module — variant SSOT)

# Reuse the score_window constants so env overrides (WINDOW, LOOKBACK,
# TREND_WINDOW, SENT_FLOOR) behave identically to the daily scorer.
LOOKBACK = score_window.LOOKBACK
TREND_WINDOW = score_window.TREND_WINDOW
MIN_TRAIN = score_window.MIN_TRAIN
SENT_FLOOR = score_window.SENT_FLOOR
WINDOW = score_window.WINDOW

LOW_POWER_DAYS = 60  # spec: <~60 scored days -> low_power, no verdict

VARIANTS = [
    ("signal_threshold", "threshold"),
    ("signal_sentgate", "sentgate"),
    ("signal_sentaug", "sentaug"),
    ("signal_sentsolo", "sentsolo"),
]

# asset -> sentiment csv candidates (first existing wins), market source,
# kind. market: {"type": "returns", "col": ..., "flip": ...} reads the
# untracked analyzed returns.csv (immune to the tracked-CSV git stomps —
# see note below); {"type": "price", "files": [...], "flip": ...} reads a
# close-price CSV. flip=True: sentiment +1 = instrument price DOWN
# (thb only: +1 = baht up = USD/THB down).
#
# NOTE on tracked data files: xau_usd.csv / usd_thb.csv / usd_eur.csv /
# scored_window.json / predictions.csv are COMMITTED snapshots — the
# exec checkout's hourly repo-sync restores them to HEAD, stomping the
# day's appended bars until the next 06:30 collect re-appends (verified
# 2026-12-13: files rewound to the 12-06 snapshot at 07:02 while
# returns.csv — gitignored — kept its 12-11 rows). The eval therefore
# reads returns.csv / set.csv (untracked) and never the tracked CSVs.
ASSETS = {
    "xau": {"sent": ["news_sentiment_xau.csv", "news_sentiment.csv"],
            "market": None, "kind": "score_window"},
    "thb": {"sent": ["news_sentiment_thb.csv"],
            "market": {"type": "returns", "col": "thb_ret", "flip": True},
            "kind": "generic"},
    "set": {"sent": ["news_sentiment_set.csv"],
            "market": {"type": "price",
                       "files": ["set.csv", "set50.csv"], "flip": False},
            "kind": "generic"},
}


def load_sentiment_for(data_dir, names):
    """First existing sentiment CSV -> (Series, filename) or (None, None)."""
    for name in names:
        s = score_window.load_sentiment(data_dir / name)
        if s is not None:
            return s, name
    return None, None


def load_close(data_dir, names):
    """First existing price CSV -> close Series indexed by date."""
    for name in names:
        p = data_dir / name
        if not p.exists():
            continue
        df = pd.read_csv(p, parse_dates=["date"])
        if "close" not in df.columns:
            continue
        s = (pd.to_numeric(df.set_index("date")["close"], errors="coerce")
             .sort_index())
        s = s[~s.index.duplicated(keep="last")].dropna()
        if len(s):
            return s, name
    return None, None


def asset_frame_from_ret(asset_ret):
    """Daily frame from a bullish-terms return Series (already sign-
    adjusted): asset_t1 = next-day return (target), trend =
    TREND_WINDOW-day sum — the generic analogue of score_window's
    thb_trend."""
    df = pd.DataFrame({"asset_ret": asset_ret})
    df["asset_t1"] = df["asset_ret"].shift(-1)
    df["trend"] = df["asset_ret"].rolling(TREND_WINDOW).sum()
    return df.dropna(subset=["asset_t1", "trend"])


def load_market(data_dir, market):
    """-> (bullish-terms daily return Series, source label) or (None, None)."""
    if market["type"] == "returns":
        p = data_dir / "returns.csv"
        if not p.exists():
            return None, None
        df = pd.read_csv(p, parse_dates=["date"])
        if market["col"] not in df.columns:
            return None, None
        s = (pd.to_numeric(df.set_index("date")[market["col"]],
                           errors="coerce").sort_index().dropna())
        if not len(s):
            return None, None
        return (-s if market["flip"] else s), f"returns.csv:{market['col']}"
    # price: close -> log return -> bullish terms
    close, src = load_close(data_dir, market["files"])
    if close is None:
        return None, None
    logret = np.log(close).diff()
    return (-logret if market["flip"] else logret), src


def search_threshold_dir(train, signal_col="trend", target_col="asset_t1"):
    """score_window.search_threshold generalized for own-asset signals:
    same 21-point Sharpe search over |trend| quantiles, but ALSO searches
    signal direction — +1 keeps score_window's convention (bet against
    the trend = mean-reversion), -1 bets with it (momentum). Returns
    (threshold, direction)."""
    best = {"sharpe": -np.inf, "threshold": 0.0, "direction": 1.0}
    upper = train[signal_col].abs().quantile(0.75)
    if upper == 0 or not np.isfinite(upper):
        return 0.0, 1.0
    for c in np.linspace(0.0, upper, 21):
        gated = pd.Series(0.0, index=train.index)
        gated[train[signal_col] > c] = -1.0
        gated[train[signal_col] < -c] = 1.0
        for d in (1.0, -1.0):
            signal = d * gated
            rets = signal * train[target_col]
            if rets.std() == 0:
                continue
            sharpe = rets.mean() / rets.std() * np.sqrt(252)
            if sharpe > best["sharpe"]:
                best = {"sharpe": sharpe, "threshold": float(c),
                        "direction": d}
    return best["threshold"], best["direction"]


def build_generic_predictions(df, sent_s):
    """Monthly walk-forward for thb/set — mirrors score_window's loop and
    sentiment-variant block exactly, on the asset's own trend signal.
    Returns (pred DataFrame, month_log)."""
    months = df.index.to_period("M").unique()
    rows, month_log = [], []
    for month in months:
        month_dates = df[df.index.to_period("M") == month]
        if len(month_dates) == 0:
            continue
        start = month_dates.index[0]
        train = df[df.index < start].tail(LOOKBACK)
        if len(train) < MIN_TRAIN:
            month_log.append({"month": str(month), "threshold": None,
                              "n_train": int(len(train))})
            continue  # warm-up: no predictions
        threshold, direction = search_threshold_dir(train)
        month_log.append({"month": str(month),
                          "threshold": round(threshold, 6),
                          "direction": direction,
                          "n_train": int(len(train))})
        for date, row in month_dates.iterrows():
            trend = row["trend"]
            gated = (-1.0 if trend > threshold
                     else (1.0 if trend < -threshold else 0.0))
            sig_thr = direction * gated
            sent = score_window.sent_score_at(sent_s, date)
            strong_sent = pd.notna(sent) and abs(sent) >= SENT_FLOOR
            sig_sentgate = sig_thr
            sig_sentaug = sig_thr
            sig_sentsolo = 0.0
            if strong_sent:
                sgn = float(np.sign(sent))
                sig_sentsolo = sgn
                sig_sentaug = sgn
                if sig_thr != 0 and np.sign(sent) == -np.sign(sig_thr):
                    sig_sentgate = 0.0  # news flow fights the signal
            rows.append({
                "date": date,
                "month": str(month),
                "trend": float(trend),
                "threshold": threshold,
                "direction": direction,
                "signal_threshold": sig_thr,
                "signal_sentgate": sig_sentgate,
                "signal_sentaug": sig_sentaug,
                "signal_sentsolo": sig_sentsolo,
                "sent_score": None if pd.isna(sent) else round(float(sent), 4),
                "actual_ret": float(row["asset_t1"]),
            })
    return pd.DataFrame(rows), month_log


def coverage_stats(pred, sent_s):
    """(n_scored_days, lag1 autocorr, n_eff_days, low_power) for an asset.

    n_scored_days = OOS prediction days with a sentiment score.
    n_eff discounts AR(1) autocorrelation of the daily sentiment series
    over the covered span — thb/set trailing news windows make raw
    counts overstate the evidence."""
    n_scored = int(pred["sent_score"].notna().sum()) if len(pred) else 0
    rho = 0.0
    if sent_s is not None and n_scored:
        covered = pred[pred["sent_score"].notna()]
        lo, hi = covered["date"].min(), covered["date"].max()
        s = sent_s.loc[lo:hi].asfreq("D")
        if len(s) >= 3:
            r = s.autocorr(1)
            if np.isfinite(r):
                rho = float(min(max(r, 0.0), 0.95))
    n_eff = n_scored * (1 - rho) / (1 + rho)
    return n_scored, rho, n_eff, bool(n_eff < LOW_POWER_DAYS)


def emit_line(lines, run_date, asset, variant, metric, value,
              n_scored_days, n_eff_days, rho, window, low_power,
              sentiment_file, data_end, **extra):
    line = {
        "date": run_date,
        "asset": asset,
        "variant": variant,
        "metric": metric,
        "value": value,
        "n_scored_days": n_scored_days,
        "n_eff_days": round(n_eff_days, 1),
        "sent_lag1_autocorr": round(rho, 4),
        "window": window,
        "low_power": low_power,
        "sentiment_file": sentiment_file,
        "data_end": data_end,
    }
    line.update({k: v for k, v in extra.items() if v is not None})
    lines.append(line)


def eval_predictions(asset, pred, sent_s, sentiment_file, data_end,
                     run_date):
    """Score the 4 variants on one asset's pred frame; returns JSONL
    lines + a printable summary dict."""
    n_scored, rho, n_eff, low_power = coverage_stats(pred, sent_s)
    lines = []
    summary = {"asset": asset, "sentiment_file": sentiment_file,
               "data_end": data_end, "n_scored_days": n_scored,
               "n_eff_days": round(n_eff, 1), "rho": round(rho, 4),
               "low_power": low_power, "variants": {}}
    for sig_col, name in VARIANTS:
        res = score_window.score(
            pred.rename(columns={sig_col: "signal"}), name)
        w = res["window"]
        cov = score_window.sentiment_coverage(
            pred, sig_col, actual_col="actual_ret")
        vsum = {"window_dir_acc": w.get("directional_accuracy"),
                "oos_dir_acc": res.get("oos_accuracy"),
                "coverage_dir_acc": (
                    cov.get("threshold_accuracy_same_days")
                    if name == "threshold"
                    else cov.get("variant_accuracy"))}
        summary["variants"][name] = vsum

        emit_line(lines, run_date, asset, name, "window_dir_acc",
                  w.get("directional_accuracy"), n_scored, n_eff, rho,
                  WINDOW, low_power, sentiment_file, data_end,
                  n_predictions=w.get("n_predictions"),
                  n_correct=w.get("n_correct"),
                  window_from=w.get("from"), window_to=w.get("to"),
                  wilson90_ci=w.get("wilson90_ci"),
                  p_value_vs_50pct=w.get("p_value_vs_50pct"),
                  p_value_vs_naive_baseline=w.get(
                      "p_value_vs_naive_baseline"),
                  naive_always_up_same_days=w.get(
                      "naive_always_up_accuracy_same_days"))
        emit_line(lines, run_date, asset, name, "oos_dir_acc",
                  res.get("oos_accuracy"), n_scored, n_eff, rho,
                  "oos", low_power, sentiment_file, data_end,
                  n_predictions=res.get("oos_days_with_prediction"),
                  oos_from=res.get("oos_first_prediction"),
                  oos_to=res.get("oos_last_prediction"))
        if cov.get("n_covered_days"):
            emit_line(lines, run_date, asset, name, "coverage_dir_acc",
                      vsum["coverage_dir_acc"], n_scored, n_eff, rho,
                      "covered", low_power, sentiment_file, data_end,
                      n_predictions=cov.get("n_predictions"),
                      covered_from=cov.get("covered_from"),
                      covered_to=cov.get("covered_to"),
                      paired_days_both_called=cov.get(
                          "paired_days_both_called"),
                      paired_days_signal_differs=cov.get(
                          "paired_days_signal_differs"),
                      diff_days_variant_correct=cov.get(
                          "diff_days_variant_correct"),
                      diff_days_threshold_correct=cov.get(
                          "diff_days_threshold_correct"))
    return lines, summary


def eval_xau(data_dir, run_date):
    """xau via score_window's real THB->XAU machinery (variant SSOT)."""
    if not (data_dir / "returns.csv").exists():
        return None, "returns.csv missing (run analyze.py first)"
    df = score_window.load()
    cot_s = score_window.load_cot_pctile()
    sent_s, sent_file = load_sentiment_for(data_dir, ASSETS["xau"]["sent"])
    if sent_s is None:
        return None, "no xau sentiment file"
    pred, _month_log = score_window.build_predictions(df, cot_s, sent_s)
    if pred.empty:
        return None, "no OOS predictions"
    pred = pred.rename(columns={"actual_xau_ret": "actual_ret"})
    data_end = str(df.index.max().date())
    return eval_predictions("xau", pred, sent_s, sent_file, data_end,
                            run_date)


def eval_generic(asset, data_dir, run_date):
    cfg = ASSETS[asset]
    sent_s, sent_file = load_sentiment_for(data_dir, cfg["sent"])
    if sent_s is None:
        return None, f"no {asset} sentiment file yet"
    asset_ret, market_src = load_market(data_dir, cfg["market"])
    if asset_ret is None:
        return None, f"no market series for {asset}"
    frame = asset_frame_from_ret(asset_ret)
    pred, _month_log = build_generic_predictions(frame, sent_s)
    if pred.empty:
        return None, "no OOS predictions (insufficient history)"
    data_end = str(frame.index.max().date())
    lines, summary = eval_predictions(asset, pred, sent_s, sent_file,
                                      data_end, run_date)
    summary["market_source"] = market_src
    for ln in lines:
        ln["market_source"] = market_src
    return lines, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(ROOT / "data"),
                    help="lab data dir (default: ./data next to script)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print JSONL lines, do not append")
    args = ap.parse_args()
    data_dir = Path(args.data_dir)
    score_window.DATA = data_dir  # loaders resolve against --data-dir

    run_date = str(pd.Timestamp.now().date())
    all_lines, summaries, skipped = [], [], []
    for asset in ASSETS:
        try:
            if ASSETS[asset]["kind"] == "score_window":
                res = eval_xau(data_dir, run_date)
            else:
                res = eval_generic(asset, data_dir, run_date)
        except Exception as e:
            skipped.append(f"{asset}: ERROR {e}")
            print(f"[{asset}] eval failed: {e}", file=sys.stderr)
            continue
        if res[0] is None:
            skipped.append(f"{asset}: {res[1]}")
            continue
        lines, summary = res
        all_lines.extend(lines)
        summaries.append(summary)

    out_path = data_dir / "sentiment_eval.jsonl"
    if args.dry_run:
        for ln in all_lines:
            print(json.dumps(ln))
    elif all_lines:
        data_dir.mkdir(exist_ok=True)
        with open(out_path, "a") as f:
            for ln in all_lines:
                f.write(json.dumps(ln) + "\n")

    # human summary -> journalctl
    print(f"[sentiment-eval] {run_date} assets={len(summaries)} "
          f"lines={len(all_lines)} "
          f"{'-> ' + str(out_path) if not args.dry_run else '(dry-run)'}")
    for s in summaries:
        lp = "LOW_POWER" if s["low_power"] else "ok"
        print(f"  {s['asset']}: scored_days={s['n_scored_days']} "
              f"n_eff={s['n_eff_days']} rho={s['rho']} {lp} "
              f"({s['sentiment_file']}, data_end={s['data_end']}"
              + (f", mkt={s['market_source']}" if s.get("market_source")
                 else "") + ")")
        for name, m in s["variants"].items():
            print(f"    {name:10s} w{WINDOW}={m['window_dir_acc']} "
                  f"oos={m['oos_dir_acc']} cov={m['coverage_dir_acc']}")
    for sk in skipped:
        print(f"  skipped {sk}")
    if not all_lines:
        print("no assets produced eval lines", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
