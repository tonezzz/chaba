#!/usr/bin/env python3
"""USD/THB deep-leg driver decomposition + intraday timing.

Ported from the 2026-12-19 tony-macbook session scratch
(.dispatch-scratch/usdthb_deep.py; card
lab-land-usdthb-deep-py-per-leg-driver-d-d6527a, ref OPS-2722) so the
analysis behind the deep-legs report is repeatable. The scratch read a
hand-copied data dir (.dispatch-scratch/tony-dell-data2, since deleted);
this port reads the canonical data/ dir via --data and tolerates
missing optional inputs (a fresh worktree only has the committed
csvs — run with --data "$DATA_DIR/gold-thb-usd-causality/data" or on
tony-dell for the full picture).

Scratch blocks (kept verbatim):
  * rolling 120d OLS beta of daily THB returns on DXY and XAU returns
  * 2% zigzag legs x full driver deltas (DXY/XAU/EUR/US10y/US2y/
    MSCI-EM; FTSE is loaded for coverage only, as in the scratch)
  * intraday hour-of-day clustering of big THB moves from
    thb_x_1h.csv / thb_x_15m.csv

Port additions (per card spec — reproduce report sections §5b/§5c):
  * BOT policy-rate gap block: bot_policy_rate.csv (OPS-2684,
    landed c6e1716) vs FRED EFFR (fallback fedfunds.csv). Report §5b
    verdict: the US-BOT gap is the widest in the sample but corr~0
    with THB — background pressure, not a timing signal.
  * hourly THB~DXY same-bar/lead-lag corr (thb_x_1h.csv + dxy_1h.csv).
    Report §5c: same-bar corr ~0.48 stable across the 2026-08-21
    regime break — the daily-beta decay is idiosyncratic-variance
    growth, not decoupling.

First-run findings (2026-12-19): rolling beta thb~dxy 0.78 -> 0.34,
thb~xau -0.26 -> -0.08; big moves cluster 07-10 + 19-22 BKK.

Caveats (from the report): zigzag pivots are ex-post (need a >=2%
reversal to confirm); driver deltas are leg-window totals, not a
fitted attribution — DXY/US2y/EM are collinear so shares must not be
summed; yield "deltas" are % changes of yield levels; msci_em/ftse
typically lag ~1-2 weeks; the current leg extends as collect.py
appends, so tail rows move between runs.

Scratch quirk kept for comparability: the beta "2024 avg" window is
the pandas label slice ['2024':'2025'] which actually spans
2024-01 -> 2025-12 (it overlaps the '2025'-> window). Relabeled
"2024-25" below; numbers identical to the scratch run.

Usage (on tony-dell, lab venv):
  .venv/bin/python research/usdthb_deep.py
  .venv/bin/python research/usdthb_deep.py --data /path/to/data
  .venv/bin/python research/usdthb_deep.py --legs-since 2025-01-01
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data"

# leg-table drivers: (filename, column label). FTSE stays coverage-only
# exactly as in the scratch (loaded, never tabled).
DRIVERS = [
    ("dxy.csv", "DXY"),
    ("xau_usd.csv", "XAU"),
    ("usd_eur.csv", "EUR"),
    ("nominal10y.csv", "US10y"),
    ("dgs2.csv", "US2y"),
    ("msci_em.csv", "EM"),
]
COVERAGE_ONLY = ["ftse.csv"]

# report §5c split: the 2026-08-21 pivot that ended the dollar-beta era
LEADLAG_SPLIT = "2026-08-21"


def load_daily(data, fn, col="close"):
    """date -> close Series, or None when the file is absent."""
    p = data / fn
    if not p.exists():
        return None
    df = pd.read_csv(p)
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")[col].astype(float).sort_index()


def fret(s):
    return s.pct_change()


def roll_beta(y, x, w=120):
    """Rolling w-day OLS beta of y on x (scratch loop, verbatim)."""
    df = pd.concat([y.rename("y"), x.rename("x")], axis=1, sort=True).dropna()
    out = {}
    for i in range(w, len(df)):
        seg = df.iloc[i - w:i]
        if seg["x"].std() == 0:
            continue
        out[df.index[i]] = np.cov(seg["y"], seg["x"])[0, 1] / seg["x"].var()
    return pd.Series(out)


def zigzag(prices, dates, thresh):
    piv = [(0, dates[0], prices[0])]
    trend = 0
    ei, ep = 0, prices[0]
    for i in range(1, len(prices)):
        p = prices[i]
        if trend >= 0:
            if p > ep:
                ei, ep = i, p
            if p <= ep * (1 - thresh):
                piv.append((ei, dates[ei], ep))
                trend = -1
                ei, ep = i, p
        else:
            if p < ep:
                ei, ep = i, p
            if p >= ep * (1 + thresh):
                piv.append((ei, dates[ei], ep))
                trend = 1
                ei, ep = i, p
    piv.append((len(prices) - 1, dates[-1], prices[-1]))
    return piv


def nearest(s, d):
    ks = s.index
    j = ks.searchsorted(pd.Timestamp(d))
    c = [ks[j - 1] if j > 0 else None, ks[j] if j < len(ks) else None]
    c = [x for x in c if x is not None]
    return min(c, key=lambda x: abs((x - pd.Timestamp(d)).days)) if c else None


def chg(s, d0, d1):
    a, b = nearest(s, d0), nearest(s, d1)
    if a is None or b is None or a == b:
        return np.nan
    return (s[b] / s[a] - 1) * 100


def load_policy_gap(data):
    """US-policy minus BOT-policy gap in pct points, ffilled daily.

    US leg: fred_EFFR.csv (effective fed funds — the series the report's
    'Fed funds eff.' row used), falling back to fedfunds.csv. BOT leg:
    bot_policy_rate.csv decision-date steps (OPS-2684). Returns
    (gap Series, us_source_name) or (None, None).
    """
    bot_path = data / "bot_policy_rate.csv"
    us, us_name = None, None
    for fn in ("fred_EFFR.csv", "fedfunds.csv"):
        s = load_daily(data, fn)
        if s is not None:
            us, us_name = s, fn
            break
    if us is None or not bot_path.exists():
        return None, None
    bot = (pd.read_csv(bot_path, parse_dates=["date"])
           .set_index("date")["policy_rate_pct"].astype(float)
           .sort_index())
    bot = bot[~bot.index.duplicated(keep="last")]
    idx = us.index.union(bot.index)
    gap = us.reindex(idx).ffill() - bot.reindex(idx).ffill()
    return gap.dropna(), us_name


def rate_gap_block(thb, gap, us_name):
    """Report §5b: policy gap level + honest-negative corr stats."""
    g = gap.reindex(thb.index, method="ffill")
    m = g.notna()
    if m.sum() < 60:
        print(f"\n=== BOT policy-rate gap ({us_name} - bot_policy_rate) ===")
        print(f"  insufficient overlap (n={int(m.sum())})")
        return
    g = g[m]
    thb_a = thb[m]
    print(f"\n=== BOT policy-rate gap ({us_name} - bot_policy_rate.csv, pp) ===")
    print(f"coverage {g.index[0].date()}..{g.index[-1].date()} n={len(g)}")
    print(f"latest={g.iloc[-1]:.2f}pp  max={g.max():.2f}pp @ {g.idxmax().date()}  "
          f"min={g.min():.2f}pp @ {g.idxmin().date()}")
    # daily: corr(dTHB, dgap)
    d_thb = thb_a.pct_change()
    d_gap = g.diff()
    mm = d_thb.notna() & d_gap.notna()
    if mm.sum() > 30:
        r = np.corrcoef(d_thb[mm], d_gap[mm])[0, 1]
        print(f"corr(dTHB_daily, dgap_daily)      = {r:+.3f}  (n={int(mm.sum())})")
    # 60d: corr(THB 60d%, gap 60d chg)
    t60 = thb_a.pct_change(60)
    g60 = g.diff(60)
    mm = t60.notna() & g60.notna()
    if mm.sum() > 30:
        r = np.corrcoef(t60[mm], g60[mm])[0, 1]
        print(f"corr(THB_60d%, gap_60d_chg)       = {r:+.3f}  (n={int(mm.sum())})")
    # level
    mm = thb_a.notna() & g.notna()
    if mm.sum() > 30:
        r = np.corrcoef(thb_a[mm], g[mm])[0, 1]
        print(f"corr(THB_level, gap_level)        = {r:+.3f}  (n={int(mm.sum())})")
    print("  (report §5b verdict: widest gap in sample but corr~0 — "
          "background pressure, not timing signal)")


def hourly_frame(data, fn):
    p = data / fn
    if not p.exists():
        return None
    df = pd.read_csv(p)
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    return df.set_index("ts").sort_index()


def leadlag_block(data):
    """Report §5c: hourly THB~DXY same-bar corr + lead-lag."""
    th = hourly_frame(data, "thb_x_1h.csv")
    dx = hourly_frame(data, "dxy_1h.csv")
    if th is None or dx is None:
        print("\n=== hourly THB~DXY lead-lag ===")
        print("  skipped — need thb_x_1h.csv + dxy_1h.csv")
        return
    j = pd.concat([th["close"].pct_change().rename("thb"),
                   dx["close"].pct_change().rename("dxy")],
                  axis=1, join="inner").dropna()
    print(f"\n=== hourly THB~DXY lead-lag ({len(j)} bars, "
          f"{j.index[0]}..{j.index[-1]}) ===")
    same = np.corrcoef(j["thb"], j["dxy"])[0, 1]
    print(f"same-bar corr = {same:+.3f}")
    sp = j.index < pd.Timestamp(LEADLAG_SPLIT, tz="UTC")
    for tag, m in (("pre-" + LEADLAG_SPLIT, sp),
                   ("post-" + LEADLAG_SPLIT, ~sp)):
        if m.sum() > 100:
            r = np.corrcoef(j.loc[m, "thb"], j.loc[m, "dxy"])[0, 1]
            print(f"  {tag}: {r:+.3f}  (n={int(m.sum())})")
    # offset k: corr(THB_t, DXY_{t+k}) — dxy.shift(-k) is DXY k hours ahead
    for k in (-6, -3, -2, -1, 1, 2, 3, 6):
        d = j["dxy"].shift(-k)
        m = j["thb"].notna() & d.notna()
        r = np.corrcoef(j.loc[m, "thb"], d[m])[0, 1]
        print(f"  THB_t vs DXY_t{'+' if k > 0 else ''}{k}h: {r:+.3f}")
    print("  (report §5c: same-bar ~0.48 stable across the regime break -> "
          "beta decay is idiosyncratic-variance growth, not decoupling)")


def intraday_block(data):
    """Hour-of-day clustering of big THB moves (scratch block, verbatim)."""
    print("\n=== intraday move timing (thb_x_1h, UTC hour of |ret|>0.15%) ===")
    for fn in ("thb_x_1h.csv", "thb_x_15m.csv"):
        ih = hourly_frame(data, fn)
        if ih is None:
            print(f"{fn}: missing, skip")
            continue
        ih["ret"] = ih["close"].pct_change()
        thr = 0.0015 if "1h" in fn else 0.0008
        big = ih[ih["ret"].abs() > thr]
        print(f"{fn}: {ih.index[0]}..{ih.index[-1]} n={len(ih)} big={len(big)}")
        hr = big.index.hour.value_counts().sort_index()
        print("  hour dist (UTC; +7 = BKK):",
              {int(k): int(v) for k, v in hr.items()})
        top = big.reindex(big["ret"].abs()
                          .sort_values(ascending=False).index).head(8)
        for ts, r in top.iterrows():
            print(f"    {ts}  {r['ret'] * 100:+.2f}%  "
                  f"{r['open']:.3f}->{r['close']:.3f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(DEFAULT_DATA),
                    help="canonical data dir (default: experiment data/)")
    ap.add_argument("--legs-since", default="2024-06-01",
                    help="only print legs starting on/after this date")
    ap.add_argument("--thresh", type=float, default=0.02,
                    help="zigzag reversal threshold (default 0.02 = 2%%)")
    a = ap.parse_args()
    data = Path(a.data)

    thb = load_daily(data, "usd_thb.csv")
    if thb is None:
        sys.exit(f"usd_thb.csv not found under {data} — pass --data")

    drivers = {}
    for fn, label in list(DRIVERS) + [(f, f[:-4].upper())
                                    for f in COVERAGE_ONLY]:
        s = load_daily(data, fn)
        if s is None:
            print(f"note: {fn} missing under {data} — skipped",
                  file=sys.stderr)
        else:
            drivers[label] = s
    tbl = {lbl: drivers[lbl] for _, lbl in DRIVERS if lbl in drivers}

    print("coverage:", {k: (str(v.index[0].date()), str(v.index[-1].date()),
                            len(v)) for k, v in
                        [("thb", thb)] + list(drivers.items())})

    r_thb = fret(thb)

    # ---- rolling betas (scratch windows kept; labels corrected) ----
    beta_dxy = None
    for name, xs in (("dxy", "DXY"), ("xau", "XAU")):
        if xs not in tbl:
            continue
        beta = roll_beta(r_thb, fret(tbl[xs]))
        if len(beta) == 0:
            continue
        if xs == "DXY":
            beta_dxy = beta
        b24 = beta["2024":"2025"].mean()   # scratch slice: spans 2024-25
        b25 = beta["2025":].mean()
        print(f"\nrolling beta thb~{name}: 2024-25 avg={b24:.2f} "
              f"2025-26 avg={b25:.2f} latest={beta.iloc[-1]:.2f}")

    # ---- 2% zigzag legs x full driver deltas ----
    dates = [d.strftime("%Y-%m-%d") for d in thb.index]
    px = thb.values.astype(float)
    piv = zigzag(px, dates, a.thresh)

    print(f"\n=== {a.thresh:.0%} legs since {a.legs_since} — "
          "full driver deltas (% over leg) ===")
    cols = [lbl for _, lbl in DRIVERS if lbl in tbl]
    has_beta = beta_dxy is not None
    hdr = (f"{'leg':33}{'THB':>7}" + "".join(f"{c:>7}" for c in cols)
           + (f"{'beta~':>6}" if has_beta else ""))
    print(hdr)
    for (i0, d0, p0), (i1, d1, p1) in zip(piv, piv[1:]):
        if d0 < a.legs_since:
            continue
        row = [f"{d0}->{d1}", f"{(p1 / p0 - 1) * 100:+.2f}"]
        for lbl in cols:
            row.append(f"{chg(tbl[lbl], d0, d1):+.2f}")
        tail = ""
        if has_beta:
            b = beta_dxy.asof(pd.Timestamp(d1))
            tail = f"{b:.2f}" if pd.notna(b) else "  -  "
        print(f"{row[0]:33}{row[1]:>7}"
              + "".join(f"{c:>7}" for c in row[2:]) + f"{tail:>6}")

    intraday_block(data)
    leadlag_block(data)

    gap, us_name = load_policy_gap(data)
    if gap is not None:
        rate_gap_block(thb, gap, us_name)
    else:
        print("\n=== BOT policy-rate gap ===")
        print("  skipped — need bot_policy_rate.csv + fred_EFFR.csv/"
              "fedfunds.csv")


if __name__ == "__main__":
    main()
