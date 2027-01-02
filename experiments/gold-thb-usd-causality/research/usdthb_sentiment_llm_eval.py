#!/usr/bin/env python3
"""Third-construct eval: LLM-scored THB news sentiment vs USD/THB.

Card colab-pack-llm-scored-thb-set-news-senti-6ef514 step 4
(ref OPS-2742 / OPS-3896). Scores the daily series produced by the
Colab pack thb-news-sentiment-llm-v2 (Qwen3-8B over the Google News
RSS corpus, 2024-01-01 -> 2026-12-31) with the SAME math as
usdthb_sentiment_legs.py so the verdict is comparable to the GDELT
(hist, context-only per OPS-2456) and live-lexicon constructs.

CONSTRUCT SEAM — never mix series: this script reads
news_sentiment_thb_llm.csv as its own construct and reports it in
separate blocks; it never averages it with hist or live.

Input (canonical data/ dir — gitignored, lives on the job host /
data-tier mirror):
  usd_thb.csv                  daily USD->THB OHLC (same as legs script)
  news_sentiment_thb_llm.csv   LLM construct: date,score,n_headlines
                               from gdrive:ada-nest/packs/
                               thb-news-sentiment-llm-v2/out/
                               daily_sentiment_thb.csv (rename on copy)

Usage (lab venv / uv):
  uv run --with pandas --with numpy python \
      research/usdthb_sentiment_llm_eval.py --data /path/to/data
  ... --fresh   # top up usd_thb.csv from Yahoo THB=X (same caveat as
                # usdthb_sentiment_legs.py --fresh / data/SEAM.md)
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usdthb_sentiment_legs as legs  # noqa: E402

# max calendar-day gap between a USD/THB return date and the nearest
# LLM sentiment observation for the "fresh" corr variant. The corpus
# has zero-article days (358 concentrated in early 2024); plain ffill
# would carry a stale score across multi-week holes.
FRESH_DAYS = 5


def load_llm(data):
    path = data / "news_sentiment_thb_llm.csv"
    if not path.exists():
        sys.exit(f"{path} missing — copy the pack's "
                 "daily_sentiment_thb.csv here as news_sentiment_thb_llm.csv")
    df = pd.read_csv(path, parse_dates=["date"])
    s = df.set_index("date")["score"]
    n = df.set_index("date")["n_headlines"]
    return s, n


def corr_block(name, series, ret, fresh_days=None):
    """Lagged daily corr of sentiment vs USD/THB log returns.

    fresh_days=None -> plain ffill (same method as the legs script).
    fresh_days=N    -> additionally require the last sentiment obs to
                       be <=N calendar days old on the return date.
    """
    al = series.reindex(ret.index, method="ffill")
    m = al.notna() & ret.notna()
    if fresh_days is not None:
        # days since the most recent sentiment observation per date
        obs_days = series.index.normalize()
        age = ret.index.to_series().apply(
            lambda d: (d - obs_days[obs_days <= d].max()).days
            if (obs_days <= d).any() else np.inf)
        m = m & (age <= fresh_days)
    print(f"=== daily corr ({name} vs USD/THB log ret, "
          f"n={int(m.sum())}{', fresh<=%dd' % fresh_days if fresh_days else ''}) ===")
    if m.sum() <= 100:
        print(f"  insufficient overlap (n={int(m.sum())} <= 100)")
        return
    for lag in (-2, -1, 0, 1, 2):
        s = al.shift(lag)
        mm = m & s.notna()
        if mm.sum() > 100:
            print(f"  lag {lag:+d}: corr={np.corrcoef(ret[mm], s[mm])[0, 1]:+.3f}"
                  f"  (n={int(mm.sum())})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(legs.DEFAULT_DATA))
    ap.add_argument("--since", default="2024-01-01")
    ap.add_argument("--thresh", type=float, default=0.02)
    ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()
    data = Path(a.data)

    dates, prices, last_csv, added = legs.load_prices(data, a.fresh)
    if a.fresh and added:
        print(f"usd_thb: csv ends {last_csv}, --fresh added {len(added)} "
              f"-> {max(added)}")
    prices = np.array(prices)

    llm, llm_n = load_llm(data)
    hist, live = legs.load_sentiment(data)
    print(f"LLM coverage {llm.index[0].date()}..{llm.index[-1].date()} "
          f"days={len(llm)} articles={int(llm_n.sum())} "
          f"mean={llm.mean():+.3f} sd={llm.std():.3f} "
          f"min={llm.min():+.2f} max={llm.max():+.2f}")
    print(f"hist coverage {hist.index[0].date()}..{hist.index[-1].date()} "
          f"n={len(hist)}   live n={len(live)}")

    # construct-vs-construct agreement on shared days (context only —
    # never mixed into one series)
    both = pd.concat([llm.rename("llm"), hist.rename("hist")],
                     axis=1).dropna()
    if len(both) > 30:
        print(f"construct corr llm-vs-hist on {len(both)} shared days: "
              f"{np.corrcoef(both['llm'], both['hist'])[0, 1]:+.3f}")
    bothl = pd.concat([llm.rename("llm"), live.rename("live")],
                      axis=1).dropna()
    if len(bothl) > 10:
        print(f"construct corr llm-vs-live on {len(bothl)} shared days: "
              f"{np.corrcoef(bothl['llm'], bothl['live'])[0, 1]:+.3f}")

    # ---- 2% zigzag legs (identical pivots to the legs script) ----
    piv = legs.zigzag(prices, dates, a.thresh)
    print(f"\n=== legs since {a.since} — LLM construct vs prior verdicts ===")
    print(f"{'leg':36} {'THB%':>7} {'llm_mean':>8} {'llm_d':>7} {'n':>4} "
          f"{'div?':>5} | {'gdelt_mean':>10} {'live_mean':>9}")
    leg_rows = []
    for (i0, d0, p0), (i1, d1, p1) in zip(piv, piv[1:]):
        if d0 < a.since:
            continue
        thb_chg, s0, sd, n0 = legs.leg_stats(d0, d1, p0, p1, llm)
        chg = thb_chg
        div = legs.div_flag(chg, s0)
        gs0, _ = legs.sent_mean(hist, pd.Timestamp(d0), pd.Timestamp(d1))
        vs0, vn = legs.sent_mean(live, pd.Timestamp(d0), pd.Timestamp(d1))
        leg_rows.append((d0, d1, chg, s0, sd, n0, div))
        print(f"{d0}->{d1} {p0:.2f}->{p1:.2f} {chg:+7.2f} "
              f"{s0 if np.isfinite(s0) else float('nan'):+8.3f} "
              f"{sd if np.isfinite(sd) else float('nan'):+7.3f} {n0:4d} "
              f"{'DIV' if div else ('ok' if np.isfinite(s0) and s0 != 0 else '--'):>5} | "
              f"{gs0:+10.3f} {vs0 if vn else float('nan'):+9.3f}")

    # leg-level hit rate: does sent_mean sign oppose the USD/THB move
    # (aligned = news sentiment correctly anticipates direction)?
    hits = [r for r in leg_rows
            if np.isfinite(r[3]) and r[3] != 0 and r[2] != 0]
    if hits:
        aligned = sum(1 for r in hits if np.sign(r[2]) == -np.sign(r[3]))
        print(f"\nleg sign-agreement: {aligned}/{len(hits)} legs have "
              f"sent_mean opposing the USD/THB move (expected direction)")

    # ---- regime rollup (LLM coverage only reaches 2024+) ----
    print("\n=== regime sentiment (LLM construct, overlap only) ===")
    for ra, rb in legs.REGIMES:
        s, n = legs.sent_mean(llm, pd.Timestamp(ra), pd.Timestamp(rb))
        w = llm[(llm.index >= ra) & (llm.index <= rb)]
        if n:
            print(f"  {ra}..{rb}: sent_mean={s:+.3f} sd={w.std():.3f} "
                  f"n={n} min={w.min():+.3f} max={w.max():+.3f}")
        else:
            print(f"  {ra}..{rb}: no coverage")

    # ---- lagged daily corr ----
    ret = pd.Series({d: math.log(prices[i] / prices[i - 1])
                     for i, d in enumerate(dates) if i > 0})
    ret.index = pd.to_datetime(ret.index)
    corr_block("LLM thb sent (ffill)", llm, ret)
    corr_block("LLM thb sent", llm, ret, fresh_days=FRESH_DAYS)

    # ---- news VOLUME (LLM n_headlines=articles/day) around recent pivots ----
    print("\n=== LLM article volume (5d trailing sum) around recent pivots ===")
    vol = llm_n.rolling(5, min_periods=1).sum()
    vol_mu, vol_sd = vol.mean(), vol.std()
    print(f"vol baseline mean={vol_mu:.1f} sd={vol_sd:.1f} articles/5d")
    recent = [((i0, d0, p0), (i1, d1, p1))
              for (i0, d0, p0), (i1, d1, p1) in zip(piv, piv[1:])][-14:]
    for (i0, d0, p0), (i1, d1, p1) in recent:
        if d0 < "2025-06-01":
            continue
        v = vol.asof(pd.Timestamp(d0))
        z = (v - vol_mu) / vol_sd if vol_sd else 0
        print(f"  pivot {d0} px={p0:.2f} -> leg to {d1} {p1:.2f}: "
              f"vol5d={v:.0f} z={z:+.1f}")


if __name__ == "__main__":
    main()
