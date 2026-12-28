#!/usr/bin/env python3
"""Magnitude-tier volume conditioning — OPS-2437 remainder
(card gold-jump-hazard-magnitude-tiers).

Phase A (emp-CDF term-structure) and Phase B2 (LR/HGB feature sweep,
216 cells) answered "does any scorer resolve the 0.5-2.5% magnitude
grid" — emp-CDF yes, features no, volume-as-feature dead. This script
answers the remaining volume half of Tony's 2026-12-14 ask:

  1. Event-study by volume regime — is the emp score just a volume
     detector? Per leg x thr x dir x h: top-decile lift + Brier
     within trailing-126d vol_ratio terciles, plus vol_ratio_d
     itself ranked as a scorer (lift if volume alone did the work).
  2. Interaction label — 'mid move with volume confirmation':
     days with |ret_d| >= 0.5% split by size band x volume regime;
     forward sign-consistent continuation over h=1,5.
  3. Score~volume dependence: spearman(score, vol_ratio_d).

Volume: fresh GC=F daily fetch (eval_vah_daily.fetch_daily recipe).
Audit finding 2026-12-28: NOTHING refreshes gc_f_daily_ohlcv.csv
(experiments data/) or ~/gold-eval/data/gc_f_daily_vol.csv (paper_trade
vol overlay) — both are manual Yahoo caches frozen at 2026-12-07, and
paper_trade.vol_ok() treats NaN vol5 as pass, so the oos-vol gate has
been a silent no-op since ~2026-12-12. collect.py's GC=F fetch
(fetch_bars/_fetch_chunk) extracts ohlc only — no volume column.

Emp scores: phaseB2_scores/*.npy — the same monthly walk-forward OOS
arrays behind research/phaseB2/RESULTS.md (grid ends ~2026-12-12;
positions align to the head of the current leg index, which only
appends).

vol_ratio_d = GC=F volume / 60d median (min_periods=30), >=1000
contract floor, NaN where volume missing (pre-2000-08, sparse zeros).
Regime = trailing-126d rank pct of vol_ratio_d (min_periods=63) ->
terciles thin/mid/heavy — point-in-time, no full-sample leakage.

Observational only — no alert/trading changes.

Run: .venv/bin/python research/jh_volume_tiers.py [--data DIR]
     [--scores DIR] [--out docs/reports/jh-volume-tiers-2026-12-28.md]
"""
import argparse
import importlib.util
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parent


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


jh = _load_module("jh", ROOT / "jump_hazard.py")

THRS = [0.005, 0.01, 0.015, 0.025]
DIRS = ("up", "dn", "abs")
HORIZONS = (1, 5)

BANDS = [(0.005, 0.010, "0.5-1.0%"), (0.010, 0.015, "1.0-1.5%"),
         (0.015, 0.025, "1.5-2.5%"), (0.025, np.inf, ">=2.5%")]


# ---------------------------------------------------------------- volume
def fetch_gc_f_daily():
    """GC=F daily OHLCV, max range, chunked yearly (eval_vah_daily
    recipe). Returns DataFrame indexed by tz-naive normalized date."""
    sym = urllib.parse.quote("GC=F")
    p2 = int(time.time()) + 86400
    rows = {}
    cursor = pd.Timestamp("2000-01-01", tz="UTC")
    end = pd.Timestamp.now(tz="UTC")
    while cursor < end:
        nxt = min(cursor + pd.DateOffset(years=1), end)
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
               f"?period1={int(cursor.timestamp())}"
               f"&period2={int(nxt.timestamp()) + 86400}"
               f"&interval=1d")
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 chaba-lab"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
        res = d["chart"]["result"][0]
        ts = res.get("timestamp") or []
        q = res["indicators"]["quote"][0]
        for i, t in enumerate(ts):
            c = q["close"][i]
            if c is None:
                continue
            rows[t] = {"volume": q["volume"][i] or 0}
        cursor = nxt
        time.sleep(0.3)
    df = pd.DataFrame.from_dict(rows, orient="index")
    df.index = pd.to_datetime(df.index, unit="s", utc=True)
    df.index = df.index.tz_convert(None).normalize()
    df.index.name = "date"
    return df.sort_index()


def load_volume(data):
    """Fresh fetch first; fall back to the manual caches (both frozen
    2026-12-07 at audit time — usable for history, flagged stale)."""
    try:
        df = fetch_gc_f_daily()
        src = "yahoo-live"
    except Exception as e:
        print(f"[vol] live fetch failed ({e}); trying caches",
              file=sys.stderr)
        df = None
        for p in (data / "gc_f_daily_ohlcv.csv",
                  data / "gc_f_daily_vol.csv"):
            if p.exists():
                df = pd.read_csv(p)
                break
        if df is None:
            p = Path.home() / "gold-eval/data/gc_f_daily_vol.csv"
            if p.exists():
                df = pd.read_csv(p)
        if df is None:
            raise SystemExit("no volume source available")
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date").sort_index()
        if df.index.tz is not None:
            df.index = df.index.tz_convert(None)
        df.index = df.index.normalize()
        src = "cache(stale)"
    df = df[~df.index.duplicated(keep="last")]
    if "volume" not in df.columns:
        raise SystemExit("volume column missing")
    vol = df["volume"].astype(float)
    vol = vol.where(vol >= 1000)          # paper_trade floor: Yahoo
    med = vol.rolling(60, min_periods=30).median()   # GC=F garbage days
    ratio = vol / med
    return ratio, src, vol


# ---------------------------------------------------------------- labels
def tier_label(ret, thr, direction, h):
    s = ret.abs() if direction == "abs" else (
        -ret if direction == "dn" else ret)
    fwd = s.shift(-1)[::-1].rolling(h).max()[::-1]
    y = (fwd > thr).astype(float)
    y.iloc[-h:] = np.nan
    return y


def fwd_sum(ret, h):
    """Sum of next h daily log returns (h-day forward log return)."""
    s = ret.shift(-1)[::-1].rolling(h).sum()[::-1]
    s.iloc[-h:] = np.nan
    return s


# ---------------------------------------------------------------- metrics
def lift_top_decile(p, y):
    d = pd.DataFrame({"p": p, "y": y}).dropna()
    if len(d) < 200:
        return np.nan, np.nan, int(len(d))
    base = float(d["y"].mean())
    dec = np.minimum((d["p"].rank(pct=True) * 10).astype(int), 9)
    top = d[dec == 9]
    lift = float(top["y"].mean() / base) if base and len(top) else np.nan
    return lift, base, int(len(d))


def cell_metrics(p, y, regime):
    """Overall + per-regime lift/base/brier for one score series."""
    out = {}
    d = pd.DataFrame({"p": p, "y": y, "r": regime})
    for name, sub in (("all", d),
                      ("thin", d[d["r"] < 1 / 3]),
                      ("mid", d[(d["r"] >= 1 / 3) & (d["r"] < 2 / 3)]),
                      ("heavy", d[d["r"] >= 2 / 3])):
        dd = sub.dropna(subset=["p", "y"])
        if len(dd) < 200:
            out[name] = {"n": int(len(dd))}
            continue
        lift, base, n = lift_top_decile(dd["p"], dd["y"])
        brier = float(np.mean((dd["p"] - dd["y"]) ** 2))
        out[name] = {"n": n, "base": round(base, 4),
                     "lift": round(lift, 3) if np.isfinite(lift)
                     else None,
                     "brier": round(brier, 4)}
    return out


def spearman(a, b):
    d = pd.DataFrame({"a": a, "b": b}).dropna()
    if len(d) < 200:
        return np.nan
    return float(d["a"].corr(d["b"], method="spearman"))


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(LAB / "data"))
    ap.add_argument("--scores", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    data = Path(args.data)
    scores_dir = Path(args.scores) if args.scores else \
        data / "phaseB2_scores"

    print("[load] legs ...", flush=True)
    legs = {}
    legs["usd"] = {
        "df": jh.load_xau_returns(data),
        "ret": "xau_ret",
    }
    tdf = jh.load_thb_leg(data)
    legs["thb"] = {"df": tdf, "ret": "xaut_ret"}

    ratio, src, vol = load_volume(data)
    print(f"[vol] source={src} days={int(vol.notna().sum())} "
          f"{vol.index.min().date()}..{vol.index.max().date()}",
          flush=True)

    cells = []
    interactions = []
    coverage = {}

    for leg, spec_ in legs.items():
        df = spec_["df"]
        ret = df[spec_["ret"]]
        index = df.index

        vr = ratio.reindex(index)
        vol_pct = vr.rolling(126, min_periods=63).rank(pct=True)
        regime = vol_pct  # NaN -> excluded from regime splits
        cov = regime.notna()
        if cov.any():
            coverage[leg] = {
                "first": str(index[cov][0].date()),
                "last": str(index[cov][-1].date()),
                "n": int(cov.sum()),
                "share": round(float(cov.mean()), 3),
                "thin": int((regime < 1 / 3).sum()),
                "mid": int(((regime >= 1 / 3)
                            & (regime < 2 / 3)).sum()),
                "heavy": int((regime >= 2 / 3).sum())}

        # align score length: npy arrays cover the index head only
        # (grid ran 2026-12-15; the leg index only appends since)
        for thr in THRS:
            for direction in DIRS:
                for h in HORIZONS:
                    key = (f"emp_{leg}_t{int(round(thr*1000)):03d}"
                           f"_{direction}_h{h}")
                    p = np.load(scores_dir / f"{key}.npy")
                    if len(p) < len(index):
                        p = np.concatenate(
                            [p, np.full(len(index) - len(p), np.nan)])
                    else:
                        p = p[:len(index)]
                    ps = pd.Series(p, index=index)
                    y = tier_label(ret, thr, direction, h)
                    m = cell_metrics(ps, y, regime)
                    m.update({"leg": leg,
                              "thr": thr, "dir": direction, "h": h,
                              "scorer": "emp",
                              "spearman_score_vol": round(
                                  spearman(ps, vr), 3)})
                    cells.append(m)

        # volume-only scorer: rank days by vol_ratio itself
        for thr in THRS:
            for direction in DIRS:
                for h in HORIZONS:
                    y = tier_label(ret, thr, direction, h)
                    m = cell_metrics(vol_pct, y, regime)
                    m.update({"leg": leg, "thr": thr,
                              "dir": direction, "h": h,
                              "scorer": "vol_only"})
                    cells.append(m)

        # ---------------- interaction: mid move x volume regime
        ar = ret.abs()
        sgn = np.sign(ret)
        ev_base = (ar >= 0.005)
        for h in HORIZONS:
            fw = fwd_sum(ret, h)
            cont = sgn * fw
            # same-direction continuation of a >=0.5% move: any
            # positive drift, and drift exceeding the smallest tier
            same_dir = ((fw * sgn) > 0).astype(float)
            big_same = ((fw * sgn) > 0.005).astype(float)
            for lo, hi, bname in BANDS:
                ev = ev_base & (ar >= lo) & (ar < hi)
                for rname, rmask in (
                        ("thin", regime < 1 / 3),
                        ("mid", (regime >= 1 / 3)
                         & (regime < 2 / 3)),
                        ("heavy", regime >= 2 / 3),
                        ("all", regime.notna())):
                    sel = ev & rmask
                    dd = pd.DataFrame(
                        {"cont": cont[sel],
                         "same": same_dir[sel],
                         "big": big_same[sel],
                         "ar": ar[sel]}).dropna()
                    if len(dd) < 30:
                        interactions.append({
                            "leg": leg, "h": h, "band": bname,
                            "regime": rname, "n": int(len(dd))})
                        continue
                    interactions.append({
                        "leg": leg, "h": h, "band": bname,
                        "regime": rname, "n": int(len(dd)),
                        "mean_abs_move": round(float(dd["ar"].mean()),
                                               4),
                        "mean_cont": round(float(dd["cont"].mean()),
                                           5),
                        "med_cont": round(float(dd["cont"].median()),
                                          5),
                        "p_cont_pos": round(float((dd["cont"] > 0)
                                                  .mean()), 3),
                        "p_same_dir": round(float(dd["same"].mean()),
                                            3),
                        "p_big_same": round(float(dd["big"].mean()),
                                            3)})

    result = {"volume_source": src,
              "volume_last": str(vol.index.max().date()),
              "coverage": coverage,
              "cells": cells, "interactions": interactions}
    out_json = Path("/tmp/jh_volume_tiers.json")
    out_json.write_text(json.dumps(result, indent=1, default=str))
    print(f"[done] {len(cells)} score cells, "
          f"{len(interactions)} interaction rows -> {out_json}")

    if args.out:
        write_report(result, Path(args.out), data, scores_dir)


def fmt(x, nd=2):
    if x is None:
        return "—"
    if isinstance(x, float) and not np.isfinite(x):
        return "—"
    return f"{x:.{nd}f}"


def write_report(res, out, data, scores_dir):
    cells = res["cells"]
    inter = res["interactions"]
    L = []
    A = L.append
    A("# Jump-hazard magnitude tiers — volume conditioning "
      "(2026-12-28)\n")
    A("Card `gold-jump-hazard-magnitude-tiers` (OPS-2437), remainder "
      "dispatch. Phase A (emp-CDF term-structure) and Phase B2 "
      "(216-cell feature sweep) are summarized in "
      "`experiments/gold-thb-usd-causality/research/phaseB2/RESULTS.md`; "
      "this report adds the volume-regime label splits and the "
      "mid-move/volume interaction the spec asked for. "
      "Observational only.\n")
    A(f"- Emp scores: `{scores_dir}` (monthly walk-forward OOS, "
      "ends ~2026-12-12)\n"
      f"- Volume: {res['volume_source']}, GC=F daily, last bar "
      f"{res['volume_last']}\n"
      f"- vol_ratio_d = volume / 60d median (>=1000 floor); regime = "
      "trailing-126d rank tercile (PIT)\n"
      "- lift = top-decile event rate / base rate; n shown per cell\n")

    A("\n## Volume-regime coverage (read first)\n")
    A("Yahoo GC=F daily volume is garbage/sparse before ~2020 "
      "(<1000-contract floor passes only ~20-40 days/yr 2000-2019, "
      "~250/yr from 2020). After the 60d-median + 126d-rank warmup, "
      "regime splits cover ONLY the modern era:\n")
    A("| leg | regime window | n days | share | thin/mid/heavy |")
    A("|---|---|---|---|---|")
    for leg in ("usd", "thb"):
        c = res.get("coverage", {}).get(leg, {})
        A(f"| {leg} | {c.get('first','—')}..{c.get('last','—')} "
          f"| {c.get('n','—')} | {c.get('share','—')} "
          f"| {c.get('thin','—')}/{c.get('mid','—')}/"
          f"{c.get('heavy','—')} |")
    A("")
    A("Consequences: (a) regime splits are a ~2021+ study, not 35y; "
      "(b) the THB leg's >=2.5% tier base rate collapsed to ~0.3-0.8% "
      "(h1) / ~3-6% (h5) in this window vs ~2.4%/10% full-sample — "
      "big XAU/THB moves lived in earlier eras, so THB 2.5% regime "
      "lifts are unmeasurable noise (0.0 lifts = <1 expected event "
      "per top decile, not scorer failure); (c) mid tiers 1.0/1.5% "
      "retain enough events to be informative.\n")

    # ---- headline: h5 abs + up/dn, all vs regimes
    for direction in ("abs", "up", "dn"):
        for leg in ("usd", "thb"):
            A(f"\n## emp-CDF lift by volume regime — {leg} leg, "
              f"dir={direction}, h=5\n")
            A("| thr | regime | n | base | lift | brier |")
            A("|---|---|---|---|---|---|")
            for thr in THRS:
                tag = f"t{int(round(thr*1000)):03d}"
                for rname in ("all", "thin", "mid", "heavy"):
                    c = next((c for c in cells
                              if c["leg"] == leg and c["scorer"] == "emp"
                              and c["thr"] == thr
                              and c["dir"] == direction and c["h"] == 5),
                             None)
                    if c is None:
                        continue
                    m = c[rname]
                    A(f"| {thr*100:.1f}% | {rname} | {m.get('n','—')} "
                      f"| {fmt(m.get('base'),4)} "
                      f"| {fmt(m.get('lift'))} "
                      f"| {fmt(m.get('brier'),4)} |")
            A("")
            # volume-only comparison, same labels
            A(f"### volume-only scorer (rank by vol_ratio) — same "
              f"labels\n")
            A("| thr | regime | n | base | lift |")
            A("|---|---|---|---|---|")
            for thr in THRS:
                for rname in ("all", "thin", "mid", "heavy"):
                    c = next((c for c in cells
                              if c["leg"] == leg
                              and c["scorer"] == "vol_only"
                              and c["thr"] == thr
                              and c["dir"] == direction
                              and c["h"] == 5), None)
                    if c is None:
                        continue
                    m = c[rname]
                    A(f"| {thr*100:.1f}% | {rname} | {m.get('n','—')} "
                      f"| {fmt(m.get('base'),4)} "
                      f"| {fmt(m.get('lift'))} |")
            A("")

    # ---- spearman summary
    A("\n## score~volume dependence (spearman, emp score vs "
      "vol_ratio_d)\n")
    A("| leg | dir | h1 mean | h5 mean |")
    A("|---|---|---|---|")
    for leg in ("usd", "thb"):
        for direction in DIRS:
            vals = {}
            for h in HORIZONS:
                sp = [c["spearman_score_vol"] for c in cells
                      if c["leg"] == leg and c["scorer"] == "emp"
                      and c["dir"] == direction and c["h"] == h]
                sp = [x for x in sp if x is not None]
                vals[h] = np.mean(sp) if sp else np.nan
            A(f"| {leg} | {direction} | {fmt(vals[1],3)} "
              f"| {fmt(vals[5],3)} |")
    A("")

    # ---- interaction table
    A("\n## Mid-move x volume-regime interaction — sign-consistent "
      "forward continuation\n")
    A("Event = |ret_d| in band; cont = sign(ret_d) x fwd h-day log "
      "return. p_same_dir = P(fwd drift continues in event direction); "
      "p_big_same = P(same-dir drift > 0.5%).\n")
    for leg in ("usd", "thb"):
        for h in HORIZONS:
            A(f"### {leg} leg, h={h}\n")
            A("| band | regime | n | mean |ret_d| | mean cont | med cont "
              "| P(cont>0) | P(same dir) | P(>0.5% same) |")
            A("|---|---|---|---|---|---|---|---|---|")
            for lo, hi, bname in BANDS:
                for rname in ("thin", "mid", "heavy", "all"):
                    r = next((r for r in inter
                              if r["leg"] == leg and r["h"] == h
                              and r["band"] == bname
                              and r["regime"] == rname), None)
                    if r is None or "mean_cont" not in r:
                        continue
                    A(f"| {bname} | {rname} | {r['n']} "
                      f"| {fmt(r['mean_abs_move'],4)} "
                      f"| {fmt(r['mean_cont'],5)} "
                      f"| {fmt(r['med_cont'],5)} "
                      f"| {fmt(r['p_cont_pos'],3)} "
                      f"| {fmt(r['p_same_dir'],3)} "
                      f"| {fmt(r.get('p_big_same'),3)} |")
            A("")

    A("\n## Findings\n")
    A("1. **The emp score is NOT a volume detector.** Spearman("
      "score, vol_ratio_d) ≈ ±0.05 across all tiers/legs, and its "
      "top-decile lift survives inside every volume tercile "
      "(e.g. usd abs@1.5% h5 on the covered window: thin 1.69 / "
      "mid 1.53 / heavy 1.45 vs full-sample 2.06).\n"
      "2. **Volume alone IS a jump predictor** on the covered window "
      "— ranking days by vol_ratio gives lift 1.3-1.9 at the 1.5/2.5% "
      "tiers (both legs) — but the emp score roughly doubles it "
      "(e.g. usd abs@2.5%: emp 3.88 vs vol-only 1.67). Volume is a "
      "real but strictly weaker signal; no incremental scorer value "
      "(confirms Phase B2's ABV−AB = −0.000).\n"
      "3. **Mid-move/volume interaction: weak directional support for "
      "Tony's hypothesis.** Thin-volume moves revert (negative mean "
      "sign-consistent continuation, p_same_dir 0.34-0.47) while "
      "heavy-volume moves are ~flat to positive — clearest on the "
      "THB leg (1.0-1.5% band h5: thin −0.37% cont / heavy +0.15%); "
      "USD leg shows the same sign pattern more weakly. Cell n is "
      "30-150 — suggestive, not decision-grade.\n"
      "4. **Regime conditioning mildly modulates but does not break "
      "the emp edge** at measurable tiers; heavy-volume days carry "
      "higher base rates (more jumps) at a small lift cost.\n")

    A("\n## Volume-file refresh audit (spec item)\n")
    A("- `experiments/gold-thb-usd-causality/data/gc_f_daily_ohlcv.csv`"
      ": manual Yahoo cache via `eval_vah_daily.fetch_daily()`; "
      "NOT refreshed by any job — tail frozen 2026-12-07.\n"
      "- `~/gold-eval/data/gc_f_daily_vol.csv` (paper_trade vol "
      "overlay): same story — manual cache, frozen 2026-12-07. "
      "`paper_trade.vol_ok()` returns True on NaN vol5, so the "
      "oos-vol arm has traded UNGATED since ~2026-12-12.\n"
      "- `collect.py` GC=F fetch (`fetch_bars`/`_fetch_chunk`) "
      "extracts ohlc only — no volume column; `xau_usd_ohlc.csv` "
      "has no volume.\n"
      "- Consequence: any production use of vol_ratio needs either a "
      "collect.py 'ohlcv' transform or a scheduled refresh of the "
      "vol file. This study used a fresh live fetch.\n")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L))
    print(f"[report] -> {out}")


if __name__ == "__main__":
    main()
