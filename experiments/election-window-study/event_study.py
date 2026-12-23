#!/usr/bin/env python3
"""Election-window event study — SET (card ops-election-window-study).

Pre-registered hypotheses (written before first run, 2026-12-19):

  H1 (election premium):      SET index window return [-60,+30] around
                              elections exceeds matched non-election
                              windows (placebo bootstrap p<0.10).
  H2 (pump signature):        pre-election run-up [-30,-1] followed by
                              post-election reversal [+1,+30], stronger
                              in small-caps than large-caps and in the
                              political-exposure basket than the market.
  H3 (patronage sectors):     construction/energy/banking/property
                              baskets show larger election-window excess
                              returns than the cross-section median.
  H4 (political names):       political-exposure basket excess returns
                              around elections exceed size-matched peers.

Honest-negative policy: every hypothesis is reported as supported /
not-supported / inconclusive (small-n). Elections in sample: 3 general,
5 local — this is hypothesis-generating, NOT proof.

Method:
  - Daily log returns, close-to-close (siamchart EOD archive; no
    adjusted prices — dividends small vs window length, disclosed).
  - Basket return = EW mean of member log returns, min ceil(n/2) members.
  - Excess return x_b(t) = r_basket(t) - r_SET(t); window stat = sum(x).
  - Event t0 = first SET trading day >= event date.
  - Placebo: every trading-day start s whose [-60,+30] window contains
    no catalog event t0 (any group) within +-10 td. Group statistic =
    mean over the group's events; placebo distribution = bootstrap of
    n_events windows drawn with replacement (2000 reps). Two-sided
    empirical p; also per-event placebo percentile.
  - Phases: PRE_A [-60,-31], PRE_B [-30,-11], PRE_C [-10,-1],
    POST_A [0,+10], POST_B [+11,+30], FULL [-60,+30].

Run: python3 event_study.py   (from experiments/election-window-study/)
Outputs: data/results.json (gitignored), stdout summary.
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
STOCKS = os.path.join(DATA, "set_stocks")
CAT = os.path.join(ROOT, "catalog", "elections.yml")
SECTORS = os.path.join(DATA, "set_pit_sectors.csv")
PIT = os.path.join(DATA, "set_constituents_pit.csv")
EXPO = os.path.join(ROOT, "..", "..", "docs", "ssot", "trading",
                    "political-exposure.yaml")

PHASES = {
    "PRE_A": (-60, -31), "PRE_B": (-30, -11), "PRE_C": (-10, -1),
    "POST_A": (0, 10), "POST_B": (11, 30),
    "FULL": (-60, 30), "PRE_FULL": (-60, -1), "POST_FULL": (0, 30),
}
BUFFER_TD = 10          # placebo windows must stay this far from events
N_BOOT = 2000
RNG = np.random.default_rng(20261219)


def load_index():
    df = pd.read_csv(os.path.join(STOCKS, "SET.csv"),
                     parse_dates=["date"]).sort_values("date") \
        .reset_index(drop=True)
    df["ret"] = np.log(df["close"].astype(float) / df["close"].astype(float).shift(1))
    return df[["date", "close", "ret"]].rename(columns={"ret": "r_SET"})


def load_panels():
    frames = []
    for fn in sorted(os.listdir(STOCKS)):
        if not fn.endswith(".csv") or fn == "SET.csv":
            continue
        t = fn[:-4]
        d = pd.read_csv(os.path.join(STOCKS, fn), parse_dates=["date"])
        if len(d) < 100:
            continue
        d = d.sort_values("date")
        d["ret"] = np.log(d["close"].astype(float) / d["close"].astype(float).shift(1))
        frames.append(d[["date", "ret"]].rename(columns={"ret": t}))
    wide = frames[0]
    for f in frames[1:]:
        wide = wide.merge(f, on="date", how="outer")
    return wide.sort_values("date").reset_index(drop=True)


def basket_ret(wide, members, dates_idx):
    """EW mean member log-return per date; NaN if < half members present.
    `wide` is already date-indexed and reindexed to `dates_idx`."""
    cols = [t for t in members if t in wide.columns]
    if not cols:
        return pd.Series(np.nan, index=dates_idx)
    sub = wide[cols]
    need = max(2, math.ceil(len(cols) / 2))
    cnt = sub.notna().sum(axis=1)
    mean = sub.mean(axis=1, skipna=True)
    mean[cnt < need] = np.nan
    return mean.reindex(dates_idx)


def window_sum(series, t0_pos, lo, hi):
    """Sum of series over trading-day offsets [lo,hi] around position t0_pos."""
    n = len(series)
    a, b = t0_pos + lo, t0_pos + hi
    if a < 0 or b >= n:
        return np.nan
    v = series.iloc[a:b + 1].dropna()
    if len(v) == 0:
        return np.nan
    return float(v.sum())


def main():
    idx = load_index()
    wide = load_panels()
    cal = idx["date"]                       # trading calendar
    pos = {d: i for i, d in enumerate(cal)}

    # merge stock returns onto index calendar
    rets = wide.set_index("date").reindex(cal)
    r_set = pd.Series(idx["r_SET"].to_numpy(), index=cal)

    cat = yaml.safe_load(open(CAT))
    events = cat["events"]

    # t0 = first trading day >= event date
    for e in events:
        d = pd.Timestamp(e["date"])
        later = cal[cal >= d]
        e["t0"] = pos[later.iloc[0]] if len(later) else None
        e["t0_date"] = str(later.iloc[0].date()) if len(later) else None
    events = [e for e in events if e["t0"] is not None]

    # ---------- baskets ----------
    sec = pd.read_csv(SECTORS).dropna(subset=["sector"])
    sec = sec[sec["sector"] != "UNKNOWN"]
    sector_map = {s: g["symbol"].tolist()
                  for s, g in sec.groupby("sector")}

    pit = pd.read_csv(PIT, dtype=str)
    today = str(cal.iloc[-1].date())
    cur = pit[(pit["valid_from"] <= today) & (pit["valid_to"] >= today)]
    set100 = set(cur.loc[cur["index"] == "SET100", "symbol"])
    all_syms = [c for c in rets.columns]
    large = [t for t in set100 if t in rets.columns]
    small = [t for t in all_syms if t not in set100]

    expo = yaml.safe_load(open(EXPO))
    political = [e["ticker"] for e in expo["entries"] if e["ticker"] in rets.columns]

    PATRONAGE = ["CONS", "CONMAT", "ENERG", "PETRO", "BANK", "FIN", "PROP"]
    baskets = {"ALL": all_syms, "LARGE_SET100": large, "SMALL_EXSET100": small,
               "POLITICAL_EXPO": political}
    for s in PATRONAGE:
        baskets["SEC_" + s] = sector_map.get(s, [])

    # excess-return series per basket (aligned to calendar)
    excess = {}
    for name, members in baskets.items():
        rb = basket_ret(rets, members, cal)
        excess[name] = (rb - r_set).rename(name)
    excess["INDEX_RAW"] = r_set.rename("INDEX_RAW")  # absolute, not excess

    # ---------- event window stats ----------
    def stats_for(name, evs):
        out = {}
        xs = excess[name]
        for ph, (lo, hi) in PHASES.items():
            vals = [window_sum(xs, e["t0"], lo, hi) for e in evs]
            vals = [v for v in vals if not np.isnan(v)]
            out[ph] = {"mean": float(np.mean(vals)) if vals else None,
                       "per_event": [round(v, 4) for v in vals],
                       "n": len(vals),
                       "pos_frac": float(np.mean([v > 0 for v in vals])) if vals else None}
        return out

    groups = {}
    for e in events:
        groups.setdefault(e["group"], []).append(e)

    # ---------- placebo pool ----------
    lo_w, hi_w = -60, 30
    blocked = np.zeros(len(cal), dtype=bool)
    for e in events:
        a = max(0, e["t0"] + lo_w - BUFFER_TD)
        b = min(len(cal) - 1, e["t0"] + hi_w + BUFFER_TD)
        blocked[a:b + 1] = True
    starts = [s for s in range(-lo_w, len(cal) - hi_w)
              if not blocked[s - lo_w:s + hi_w + 1].any()]

    def placebo_group_mean(name, n_ev):
        """Bootstrap: draw n_ev placebo window sums, return their means."""
        xs = excess[name]
        draws = RNG.choice(starts, size=(N_BOOT, n_ev), replace=True)
        # window sum for start s = offsets [-60,+30] => indices s-60..s+30
        arr = xs.to_numpy()
        vals = np.full((N_BOOT, n_ev), np.nan)
        # vectorized per start would be slow; do it directly but bounded
        win = np.lib.stride_tricks.sliding_window_view(arr, 91)
        # win[i] covers arr[i..i+90]; we need arr[s-60..s+30] => i=s-60
        ok = np.array([s - 60 >= 0 and s + 30 < len(arr) for s in starts])
        pool = np.array([win[s - 60].sum() for s, good in zip(starts, ok) if good])
        pool = pool[~np.isnan(pool)]
        if len(pool) == 0:
            return None
        samp = RNG.choice(pool, size=(N_BOOT, n_ev), replace=True)
        return samp.mean(axis=1)

    results = {"generated": "2026-12-19", "card": "ops-election-window-study",
               "hypotheses": {
                   "H1": "index [-60,+30] excess vs placebo",
                   "H2": "pre-runup + post-reversal, small-cap & political amplification",
                   "H3": "patronage sectors beat cross-section",
                   "H4": "political basket beats size-matched peers"},
               "events": [{"id": e["id"], "group": e["group"], "date": e["date"],
                           "t0": e["t0_date"], "label": e["label"]}
                          for e in events],
               "baskets": {k: len(v) for k, v in baskets.items()},
               "stats": {}, "placebo": {}}

    all_names = list(excess.keys())
    for gname, evs in groups.items():
        for bname in all_names:
            st = stats_for(bname, evs)
            results["stats"].setdefault(gname, {})[bname] = st
            n_ev = st["FULL"]["n"] or len(evs)
            if n_ev >= 2:
                pm = placebo_group_mean(bname, n_ev)
                obs = st["FULL"]["mean"]
                if pm is not None and obs is not None:
                    p_two = float(np.mean(np.abs(pm - pm.mean()) >=
                                          abs(obs - pm.mean())))
                    p_hi = float(np.mean(pm >= obs))
                    p_lo = float(np.mean(pm <= obs))
                    results["placebo"].setdefault(gname, {})[bname] = {
                        "n_events": n_ev, "obs_full_mean": round(obs, 4),
                        "placebo_mean": round(float(pm.mean()), 4),
                        "placebo_sd": round(float(pm.std()), 4),
                        "pctile": round(float(np.mean(pm <= obs)), 3),
                        "p_two_sided": round(p_two, 4),
                        "p_gt": round(p_hi, 4), "p_lt": round(p_lo, 4)}

    # per-event percentile vs single-window placebo pool (diagnostic)
    ERA_TD = 504  # ~2y either side — controls era/size drift confound
    for gname, evs in groups.items():
        for bname in all_names:
            xs = excess[bname]
            arr = xs.to_numpy()
            win = np.lib.stride_tricks.sliding_window_view(arr, 91)
            pool = np.array([win[s - 60].sum() for s in starts
                             if 0 <= s - 60 and s + 30 < len(arr)])
            pool = pool[~np.isnan(pool)]
            if len(pool) == 0:
                continue
            pcts, era_pcts = [], []
            for e in evs:
                v = window_sum(xs, e["t0"], -60, 30)
                if np.isnan(v):
                    continue
                pcts.append(round(float(np.mean(pool <= v)), 3))
                # era-matched pool: starts within +-ERA_TD of this event
                lo_s = max(0, e["t0"] - ERA_TD)
                hi_s = min(len(cal) - 1, e["t0"] + ERA_TD)
                ep = [win[s - 60].sum() for s in range(lo_s, hi_s)
                      if 0 <= s - 60 and s + 30 < len(arr)
                      and not blocked[s - 60:s + 91].any()]
                ep = np.array([x for x in ep if not np.isnan(x)])
                if len(ep) < 30:
                    # dense event clusters block the +-2y pool; fall back
                    # to same-calendar-year non-event windows
                    yr = cal[e["t0"]].year
                    ys = [i for i, d in enumerate(cal)
                          if d.year == yr and 60 <= i < len(arr) - 30
                          and not blocked[max(0, i - 60):i + 91].any()]
                    ep = np.array([win[s - 60].sum() for s in ys])
                    ep = ep[~np.isnan(ep)]
                if len(ep):
                    era_pcts.append(round(float(np.mean(ep <= v)), 3))
                    # era-adjusted event value: v minus local placebo mean
                    results["stats"][gname][bname].setdefault(
                        "FULL", {}).setdefault("era_adj", []).append(
                        round(float(v - ep.mean()), 4))
            results["stats"][gname][bname]["FULL"]["placebo_pctiles"] = pcts
            results["stats"][gname][bname]["FULL"]["era_pctiles"] = era_pcts
            if era_pcts:
                results["stats"][gname][bname]["FULL"]["era_pctile_median"] = \
                    round(float(np.median(era_pcts)), 3)
            ea = results["stats"][gname][bname]["FULL"].get("era_adj")
            if ea:
                results["stats"][gname][bname]["FULL"]["era_adj_mean"] = \
                    round(float(np.mean(ea)), 4)
                results["stats"][gname][bname]["FULL"]["era_adj_n"] = len(ea)

    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "results.json"), "w") as f:
        json.dump(results, f, indent=1)

    # ---------- console summary ----------
    print(f"calendar: {cal.iloc[0].date()} .. {cal.iloc[-1].date()} "
          f"({len(cal)} td); stocks with panels: {len(all_syms)}")
    print(f"placebo pool starts: {len(starts)}")
    print(f"baskets: {results['baskets']}")
    print()
    hdr = f"{'basket':<16}{'grp':<18}{'FULL mean':>10}{'pctile':>8}{'p2':>8}"
    print(hdr)
    for gname in groups:
        for bname in all_names:
            st = results["stats"][gname][bname]["FULL"]
            pb = results["placebo"].get(gname, {}).get(bname, {})
            print(f"{bname:<16}{gname:<18}{(st['mean'] if st['mean'] is not None else float('nan')):>10.3f}"
                  f"{pb.get('pctile', float('nan')):>8}{pb.get('p_two_sided', float('nan')):>8}")
    print("\nphase profile (FULL-window basket excess, mean over events):")
    for gname in groups:
        print(f"  [{gname}] n={len(groups[gname])}")
        for bname in ["INDEX_RAW", "ALL", "SMALL_EXSET100", "POLITICAL_EXPO"]:
            ph = results["stats"][gname][bname]
            means = {p: ph[p]["mean"] for p in
                     ["PRE_A", "PRE_B", "PRE_C", "POST_A", "POST_B"]}
            row = " ".join(f"{p}:{v:+.3f}" for p, v in means.items()
                           if v is not None)
            print(f"    {bname:<16} {row}")
    print("\nwrote data/results.json")


if __name__ == "__main__":
    main()
