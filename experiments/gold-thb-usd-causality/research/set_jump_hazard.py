#!/usr/bin/env python3
"""SET jump-hazard model — port of the gold jump-hazard framework to SET
stocks/sectors (card set-jump-hazard-model-port-gold-framewor-ee5d5e /
OPS-3331).

Phase 1: index/sector-level abs2_h5 jump model. Universe = SET index
family (set.csv / set50 / set100 / mai / sethd) + equal-weight daily
sector baskets built from set_pit_stocks members classified by
set_pit_sectors.csv (the lab's sector-ETF substitute — no sector ETF
bars exist in the data tier). Features = the ones the sector radar /
sector-mom12 stack already computes, expressed daily:
  own-series : rv5/rv20/rv60, vov, rv_ratio, mom5/20/63/126/252,
               dd52 (drawdown from 252d high), sma200_dist
               (sector mom12 ~ mom252; realized vol; drawdown)
  market     : same block on the SET index — regime6m ~ mkt_mom126
               (the regime6m gate's daily analogue)
Feature sets A_local / B_mkt / AB mirror the gold A/B/AB ablation.

Phase 2 (--phase 2, gated on phase-1 lift): per-name abs2_h5 hazard for
the radar/book universe — every classified set_pit_stocks symbol —
emitting a daily jump-risk score per name joinable to the sector radar
(date,symbol -> score).

Methodology is IDENTICAL to research/jump_hazard.py (gold-jump-hazard-
bakeoff, OPS-2302): monthly walk-forward, TRAIN_DAYS=1260,
MIN_TRAIN_DAYS=756, MIN_POS=4 (JH_MIN_POS env), models lr+hgb,
univariate EVT-GPD + emp-CDF scorers, labels
  up : max fwd h ret  > +2.5%
  dn : max fwd h -ret > +2.5%
  abs2: max fwd h |ret| > q98(|ret|)   (full-sample descriptive thr,
       same convention as gold)
h in {1,5}; metrics = top-decile lift + Brier + event study.

PIT/cleanliness conventions:
  * set_pit_stocks is NOT split-adjusted — daily log returns with
    |r| > 0.6 are masked to NaN (the lab's event-study screen); level
    features run on an exp(cumsum(ret)) index so a split cannot fake a
    drawdown/extension.
  * sector map is the CURRENT snapshot (set_pit_sectors.csv) — same
    bounded caveat as set_sector_rotation/score_sector_basket; basket
    membership = all classified panel symbols live within 45d
    (LIVE_DAYS convention), NOT PIT index membership — wider than the
    SET50/100 books, includes delisted names (anti-survivorship).
  * all features trailing-only; labels use t+1..t+h.

Usage (worktree, tier-symlinked data dir):
  /tmp/jhvenv/bin/python research/set_jump_hazard.py --phase 1
  /tmp/jhvenv/bin/python research/set_jump_hazard.py --phase 2
  /tmp/jhvenv/bin/python research/set_jump_hazard.py --series SET,ENERG
"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

# methodology parity with jump_hazard.py — env must precede import
os.environ.setdefault("JH_MIN_POS", "4")
os.environ.setdefault("JH_TRAIN_DAYS", "1260")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import warnings  # noqa: E402

warnings.filterwarnings("ignore")  # sklearn-1.10 C-deprecation spam

ROOT = Path(__file__).resolve().parent.parent          # gold-thb-usd-causality/
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT / "research"))
import jump_hazard as jh  # noqa: E402  (module constants read env at import)

SPLIT_SCREEN = 0.6        # |log ret| above this = split/unadjusted artifact
LIVE_DAYS = 45            # stock liveness window (calendar days)
MIN_MEMBERS = 2           # min live members for a sector basket day
HORIZONS = jh.HORIZONS    # (1, 5)
UP_JUMP = jh.UP_JUMP      # 0.025
LABELS = ("up", "dn", "abs2")
MODELS = ("lr", "hgb")

IDX_FILES = {             # index-family series -> csv under data/
    "SET": "set.csv",
    "SET50": "set50.csv",
    "SET100": "set100.csv",
    "MAI": "mai.csv",
    "SETHD": "sethd.csv",
}


# ------------------------------------------------------------ data load --
def load_index_close(data, fname):
    p = data / fname
    if not p.exists():
        return None
    s = (pd.read_csv(p, parse_dates=["date"])
         .sort_values("date").dropna(subset=["close"])
         .drop_duplicates("date").set_index("date")["close"]
         .astype(float))
    return s[~s.index.duplicated(keep="last")]


def load_sector_map(data):
    """symbol -> fine sector (current snapshot; UNKNOWN excluded)."""
    p = data / "set_pit_sectors.csv"
    out = {}
    with open(p, newline="") as f:
        for r in csv.DictReader(f):
            sym, sec = r.get("symbol"), r.get("sector")
            if sym and sec and sec != "UNKNOWN":
                out[sym] = sec
    return out


def load_stock_returns(data, cal):
    """Daily log returns + live mask for every set_pit_stocks symbol.

    Returns (R, L): both indexed on the SET calendar `cal`.
    R[sym] = log return earned on that calendar day (NaN when the stock
    did not trade or the move was split-screened); L[sym] = raw bar
    within LIVE_DAYS.
    """
    R, L = {}, {}
    cal_d = cal.values.astype("datetime64[D]")
    n = 0
    for f in sorted((data / "set_pit_stocks").glob("*.csv")):
        t = f.stem
        try:
            df = pd.read_csv(f, parse_dates=["date"],
                             usecols=["date", "close"])
        except Exception:
            continue
        df = (df.dropna(subset=["close"]).sort_values("date")
              .drop_duplicates("date").set_index("date"))
        c = df["close"].astype(float)
        c = c[~c.index.duplicated(keep="last")]
        if len(c) < 60:
            continue
        r = np.log(c).diff()
        r = r.where(r.abs() <= SPLIT_SCREEN)      # split screen -> NaN
        R[t] = r.reindex(cal)
        raw_dates = c.index.values.astype("datetime64[D]")
        pos = np.searchsorted(raw_dates, cal_d, side="right") - 1
        ok = pos >= 0
        last_raw = raw_dates[np.clip(pos, 0, None)]
        age = (cal_d - last_raw).astype("timedelta64[D]").astype(int)
        age = np.where(ok, age, 10 ** 6)
        L[t] = pd.Series((age >= 0) & (age <= LIVE_DAYS), index=cal)
        n += 1
    print(f"  stock panel: {n} symbols "
          f"{min(s.index.min() for s in R.values()):%Y-%m-%d}.."
          f"{max(s.index.max() for s in R.values()):%Y-%m-%d}",
          file=sys.stderr)
    return pd.DataFrame(R), pd.DataFrame(L).fillna(False)


def build_sector_baskets(R, L, sector_of, min_members=MIN_MEMBERS):
    """EW daily log-return basket per fine sector.

    basket_ret[d] = mean of member log returns over members live at d
    with a finite (non-split-screened) return; NaN when fewer than
    min_members qualify. Also returns member-count panel for reports.
    """
    groups = {}
    for t, sec in sector_of.items():
        if t in R.columns:
            groups.setdefault(sec, []).append(t)
    out, counts = {}, {}
    for sec, members in sorted(groups.items()):
        sub = R[members].where(L[members])
        cnt = sub.notna().sum(axis=1)
        ret = sub.mean(axis=1, skipna=True)
        ret = ret.where(cnt >= min_members)
        out[f"SEC_{sec}"] = ret
        counts[sec] = cnt
    # ALL_EW: every classified live member regardless of sector
    sub = R[list({t for ms in groups.values() for t in ms})] \
        .where(L[list({t for ms in groups.values() for t in ms})])
    cnt = sub.notna().sum(axis=1)
    ret = sub.mean(axis=1, skipna=True).where(cnt >= min_members)
    out["ALL_EW"] = ret
    counts["ALL"] = cnt
    return pd.DataFrame(out), counts


# ------------------------------------------------------------- features --
def add_series_features(df, ret_col, prefix):
    """Own-series causal features (gold jump_hazard engineered block,
    generalized; min_periods halved to tolerate basket coverage gaps)."""
    r = df[ret_col]
    df[f"{prefix}_rv5"] = r.rolling(5, min_periods=3).std()
    df[f"{prefix}_rv20"] = r.rolling(20, min_periods=10).std()
    df[f"{prefix}_rv60"] = r.rolling(60, min_periods=30).std()
    df[f"{prefix}_vov"] = df[f"{prefix}_rv20"].rolling(
        60, min_periods=30).std()
    df[f"{prefix}_rv_ratio"] = (df[f"{prefix}_rv5"]
                                / (df[f"{prefix}_rv60"] + 1e-12))
    for w in (5, 20, 63, 126, 252):
        df[f"{prefix}_mom{w}"] = r.rolling(
            w, min_periods=max(2, w // 4)).sum()
    # synthetic price index for level features — immune to unadjusted
    # split level jumps by construction (ratios only).
    px = np.exp(r.fillna(0.0).cumsum())
    df[f"{prefix}_dd52"] = (px / px.rolling(
        252, min_periods=126).max() - 1.0)
    df[f"{prefix}_sma200d"] = (px / px.rolling(
        200, min_periods=100).mean() - 1.0)
    return df


def add_market_features(df, mkt_ret, prefix="mkt"):
    """Shared SET-index context features (regime6m ~ mkt_mom126)."""
    r = mkt_ret
    df[f"{prefix}_rv5"] = r.rolling(5, min_periods=3).std()
    df[f"{prefix}_rv20"] = r.rolling(20, min_periods=10).std()
    df[f"{prefix}_rv60"] = r.rolling(60, min_periods=30).std()
    for w in (63, 126, 252):
        df[f"{prefix}_mom{w}"] = r.rolling(
            w, min_periods=max(2, w // 4)).sum()
    px = np.exp(r.fillna(0.0).cumsum())
    df[f"{prefix}_dd52"] = (px / px.rolling(
        252, min_periods=126).max() - 1.0)
    df[f"{prefix}_sma200d"] = (px / px.rolling(
        200, min_periods=100).mean() - 1.0)
    return df


def add_labels(df, ret_col="ret"):
    """Same label families as jump_hazard.add_labels, parameterized."""
    r = df[ret_col]
    out = pd.DataFrame(index=df.index)
    for h in HORIZONS:
        fwd = r.shift(-1)[::-1].rolling(h).max()[::-1]
        fwd_dn = (-r).shift(-1)[::-1].rolling(h).max()[::-1]
        fwd_abs = r.abs().shift(-1)[::-1].rolling(h).max()[::-1]
        out[f"y_up_h{h}"] = (fwd > UP_JUMP).astype(float)
        out[f"y_dn_h{h}"] = (fwd_dn > -jh.DOWN_JUMP).astype(float)
        out[f"y_abs2_h{h}"] = (fwd_abs > float(
            r.abs().quantile(0.98))).astype(float)
        out[f"fwd_max_h{h}"] = fwd
    for h in HORIZONS:
        cols = [c for c in out.columns if c.endswith(f"_h{h}")]
        out.loc[out.index[-h:], cols] = np.nan
    return out


OWN_FEATURES = [
    "rv5", "rv20", "rv60", "vov", "rv_ratio",
    "mom5", "mom20", "mom63", "mom126", "mom252",
    "dd52", "sma200d",
]
MKT_FEATURES = [
    "rv5", "rv20", "rv60", "mom63", "mom126", "mom252",
    "dd52", "sma200d",
]


def feature_sets_for(is_index):
    """A_local / B_mkt / AB — B skipped for the SET index itself
    (own == market, would duplicate columns)."""
    p = "s"
    own = [f"{p}_{f}" for f in OWN_FEATURES]
    mkt = [f"mkt_{f}" for f in MKT_FEATURES]
    out = {"A_local": own, "AB": own + mkt}
    if not is_index:
        out["B_mkt"] = mkt
    return out


def base_rates(df):
    out = {}
    for h in HORIZONS:
        for kind in LABELS:
            col = f"y_{kind}_h{h}"
            d = df[[col]].dropna()
            out[f"{kind}_h{h}"] = {
                "n": int(len(d)),
                "base_rate": round(float(d[col].mean()), 5),
                "n_events": int(d[col].sum()),
            }
    return out


# ------------------------------------------------------------- scoring --
def run_combo(df, fcols, horizon, model_kind, label_col):
    """One walk-forward combo -> OOS preds series (may be all-NaN)."""
    try:
        p, _ = jh.walk_forward(df, fcols, horizon, model_kind, label_col)
        return p
    except Exception as e:  # noqa: BLE001
        print(f"  WARN walk_forward {model_kind} h{horizon}: {e}",
              file=sys.stderr)
        return pd.Series(np.nan, index=df.index, dtype=float)


def run_univariate(df, ret_col, label, horizon, kind):
    fn = jh.evt_walk_forward if kind == "evt" else jh.emp_walk_forward
    try:
        return fn(df, ret_col, label, horizon)
    except Exception as e:  # noqa: BLE001
        print(f"  WARN {kind} h{horizon}: {e}", file=sys.stderr)
        return pd.Series(np.nan, index=df.index, dtype=float)


def lift_brier(p, y):
    d = pd.DataFrame({"p": p, "y": y}).dropna()
    if len(d) < 100:
        return {"lift": None, "brier": None, "n_oos": int(len(d))}
    return {
        "lift": jh.decile_lift(d, "p", "y"),
        "brier": jh.brier(d, "p", "y"),
        "n_oos": int(len(d)),
    }


def eval_series(name, df, ret_col, is_index, label="abs2",
                models=MODELS, workers_note=""):
    """Run all combos for one series; return (report_dict, score_frame).

    df must contain ret_col, label cols y_{label}_h{1,5}, and feature
    cols. Emits preds for every processed test day (daily-score mode,
    same as jump_hazard.py).
    """
    fsets = feature_sets_for(is_index)
    rep = {"series": name, "is_index": is_index, "label": label,
           "ret_col": ret_col,
           "span": [str(df.index.min().date()),
                    str(df.index.max().date())],
           "n_days": int(len(df)),
           "ret_nonnull": int(df[ret_col].notna().sum()),
           "base_rates": base_rates(df),
           "models": {}, "combos": {}}
    oos = {}
    for sname, fall in fsets.items():
        fcols = [c for c in fall if c in df.columns]
        for h in HORIZONS:
            ycol = f"y_{label}_h{h}"
            for mk in models:
                key = f"{sname}|h{h}|{mk}"
                p = run_combo(df, fcols, h, mk, ycol)
                # key format matches primary reconstruction:
                # "UNI|h1|evt" -> p_UNI_h1_evt
                oos[f"p_{sname}_h{h}_{mk}"] = p
                rep["models"][key] = lift_brier(p, df[ycol])
    # univariate scorers (bake-off winners, feature-set independent)
    for h in HORIZONS:
        for kind in ("evt", "emp"):
            key = f"UNI|h{h}|{kind}"
            p = run_univariate(df, ret_col, label, h, kind)
            oos[f"p_UNI_h{h}_{kind}"] = p
            rep["models"][key] = lift_brier(p, df[f"y_{label}_h{h}"])

    # primary = best top-decile lift among all combos at each horizon
    best = {}
    for h in HORIZONS:
        cands = []
        for key, m in rep["models"].items():
            if f"|h{h}|" not in key:
                continue
            lt = (m.get("lift") or {}).get("lift_x_top_decile")
            if lt is not None:
                cands.append((lt, key))
        best[h] = max(cands)[1] if cands else None
    rep["primary_choice"] = best

    # score frame: raw p_* for every combo + trailing-pct score/streak
    # for the primary (per horizon) and each univariate scorer — the
    # joinable daily artifact.
    score = pd.DataFrame(index=df.index)
    score["ret"] = df[ret_col]
    score["coverage"] = df[ret_col].notna().astype(int)
    for pcol_name, pser in oos.items():
        score[pcol_name] = pser
    for h in HORIZONS:
        if best[h]:
            parts = best[h].split("|")
            pcol = f"p_{parts[0]}_h{parts[1][1:]}_{parts[2]}"
            if pcol in oos:
                score[f"score_h{h}"] = jh.trailing_pct(oos[pcol])
                score[f"streak_h{h}"] = jh.hot_streak(
                    score[f"score_h{h}"])
                score[f"model_h{h}"] = best[h]
        for kind in ("evt", "emp"):
            pcol = f"p_UNI_h{h}_{kind}"
            if pcol in oos:
                score[f"score_{kind}_h{h}"] = jh.trailing_pct(oos[pcol])
                score[f"streak_{kind}_h{h}"] = jh.hot_streak(
                    score[f"score_{kind}_h{h}"])
    rep["_oos"] = oos
    return rep, score


# ------------------------------------------------------------- phase 1 --
def phase1(args):
    data = Path(args.data)
    cal_src = load_index_close(data, "set.csv")
    if cal_src is None:
        sys.exit(f"missing set.csv under {data}")
    cal = cal_src.index
    print(f"[set-jump] calendar {cal[0].date()}..{cal[-1].date()} "
          f"({len(cal)} days)", file=sys.stderr)

    # market returns on the calendar (log)
    mkt_ret = np.log(cal_src).diff().rename("mkt_ret")

    # per-name returns panel (phase 2 reuse + baskets)
    print("[set-jump] loading stock panel...", file=sys.stderr)
    R, L = load_stock_returns(data, cal)
    sector_of = load_sector_map(data)
    baskets, counts = build_sector_baskets(R, L, sector_of,
                                           min_members=args.min_members)

    # ---- assemble series frames ----
    series = {}   # name -> (df, ret_col, is_index)
    idx_ret = {}
    for sname, fname in IDX_FILES.items():
        px = load_index_close(data, fname)
        if px is None:
            continue
        r = np.log(px).diff()
        idx_ret[sname] = r.reindex(cal)
    # ALL_EW + sectors
    for c in baskets.columns:
        idx_ret[c] = baskets[c]

    print(f"[set-jump] {len(idx_ret)} series; building features...",
          file=sys.stderr)
    for name, r in idx_ret.items():
        is_index = name in IDX_FILES
        df = pd.DataFrame(index=cal)
        df["ret"] = r
        df = add_series_features(df, "ret", "s")
        df = add_market_features(df, mkt_ret, "mkt")
        df = df.join(add_labels(df, "ret"))
        series[name] = (df, "ret", is_index)

    # ---- run ----
    report = {"generated_at": str(pd.Timestamp.now()),
              "card": "set-jump-hazard-model-port-gold-framewor-ee5d5e",
              "methodology": {
                  "source": "research/jump_hazard.py (gold-jump-hazard-"
                            "bakeoff OPS-2302)",
                  "train_days": int(jh.TRAIN_DAYS),
                  "min_train_days": int(jh.MIN_TRAIN_DAYS),
                  "min_pos": int(jh.MIN_POS),
                  "up_jump": UP_JUMP,
                  "abs2_thr": "q98(|ret|) full-sample per series",
                  "horizons": list(HORIZONS),
                  "walk_forward": "monthly refit, trailing "
                                  f"{int(jh.TRAIN_DAYS)}d window",
              },
              "data_notes": {
                  "price_source": "set.csv index + set_pit_stocks "
                                  "(siamchart raw closes, NOT "
                                  "split-adjusted)",
                  "split_screen": f"|log ret|>{SPLIT_SCREEN} masked",
                  "sector_map": "set_pit_sectors.csv CURRENT snapshot "
                                "(not PIT) — same caveat as "
                                "set_sector_rotation",
                  "basket_membership": "all classified panel symbols, "
                                       f"live<={LIVE_DAYS}d, "
                                       f">={args.min_members} members",
                  "sector_etfs": "no sector ETF bars in data tier — "
                                 "EW member baskets are the substitute",
              },
              "series": {}}
    all_scores = {}
    for name, (df, ret_col, is_index) in series.items():
        if args.series and name not in args.series:
            continue
        cov = float(df[ret_col].notna().mean())
        if cov < 0.05:
            print(f"  skip {name}: ret coverage {cov:.2f}",
                  file=sys.stderr)
            continue
        print(f"[set-jump] series {name} "
              f"({df[ret_col].notna().sum()} ret days)...",
              file=sys.stderr)
        rep, score = eval_series(name, df, ret_col, is_index,
                                 label=args.label, models=args.models)
        ckey = "ALL" if name == "ALL_EW" else (
            name[4:] if name.startswith("SEC_") else None)
        if ckey in counts:
            mc = counts[ckey].astype(float)
            rep["sector_members"] = {
                "mean": round(float(mc[mc > 0].mean()), 1),
                "max": int(mc.max()),
                "days_ge_min": int((mc >= args.min_members).sum()),
            }
        else:
            rep["sector_members"] = None
        report["series"][name] = rep
        all_scores[name] = score
        lt = {k: (m.get("lift") or {}).get("lift_x_top_decile")
              for k, m in rep["models"].items()}
        best_lift = max((v for v in lt.values() if v is not None),
                        default=None)
        print(f"  {name}: best top-decile lift={best_lift} "
              f"primary={rep['primary_choice']}", file=sys.stderr)

    # ---- write ----
    outdir = Path(args.out) if args.out else data
    outdir.mkdir(parents=True, exist_ok=True)
    rpath = outdir / "set_jump_hazard_report.json"
    # strip the heavy oos frames before json dump
    clean = json.loads(json.dumps(
        {k: {kk: vv for kk, vv in v.items() if kk != "_oos"}
         for k, v in report["series"].items()}, default=str))
    report_out = dict(report)
    report_out["series"] = clean
    rpath.write_text(json.dumps(report_out, indent=2, default=str))
    print(f"[set-jump] wrote {rpath}", file=sys.stderr)

    # combined daily score csv (long format: one row per series-day)
    rows = []
    for name, sc in all_scores.items():
        sc2 = sc.reset_index().rename(columns={"index": "date"})
        sc2.insert(0, "series", name)
        rows.append(sc2)
    if rows:
        allsc = pd.concat(rows, ignore_index=True)
        spath = outdir / "set_jump_hazard_scores.csv"
        allsc.to_csv(spath, index=False)
        print(f"[set-jump] wrote {spath} ({len(allsc)} rows)",
              file=sys.stderr)
    return report_out


# ------------------------------------------------------------- phase 2 --
def phase2(args):
    """Per-name abs2_h5 hazard for the full classified panel — the
    radar/book joinable daily score. Uses the univariate scorters
    (evt+emp, cheap) for every name plus lr/hgb for --names subset.
    """
    data = Path(args.data)
    cal_src = load_index_close(data, "set.csv")
    cal = cal_src.index
    mkt_ret = np.log(cal_src).diff().rename("mkt_ret")
    print("[set-jump p2] loading stock panel...", file=sys.stderr)
    R, L = load_stock_returns(data, cal)
    sector_of = load_sector_map(data)

    names = args.names or sorted(
        t for t in R.columns if sector_of.get(t))
    names2 = set(args.names2 or [])
    print(f"[set-jump p2] {len(names)} names "
          f"({len(names2)} with feature models)", file=sys.stderr)

    out_rows = []
    report = {"generated_at": str(pd.Timestamp.now()), "phase": 2,
              "names": {}, "label": args.label, "methodology":
              "same as phase 1; per-name "
              f"{args.label}_h{{1,5}} univariate evt/emp for all names "
              "+ lr/hgb feature models on the --names2 subset"}
    for i, t in enumerate(names):
        if t not in R.columns:
            continue  # panel file missing or <60 obs -> not in return panel
        r = R[t]
        if r.notna().sum() < 500:
            continue
        df = pd.DataFrame(index=cal)
        df["ret"] = r
        df = add_series_features(df, "ret", "s")
        df = add_market_features(df, mkt_ret, "mkt")
        df = df.join(add_labels(df, "ret"))
        # univariate evt/emp always; lr/hgb only for the --names2 subset
        mk = MODELS if (args.models2 and t in names2) else ()
        rep, score = eval_series(t, df, "ret", is_index=False,
                                 label=args.label, models=mk)
        sc = score.reset_index().rename(columns={"index": "date"})
        sc.insert(0, "symbol", t)
        sc["sector"] = sector_of.get(t, "")
        keep = ["date", "symbol", "sector", "ret", "coverage"]
        keep += [c for c in sc.columns
                 if c.startswith(("p_", "score_", "streak_", "model_"))]
        out_rows.append(sc[keep])
        best5 = None
        for k, m in rep["models"].items():
            if "|h5|" in k:
                lt = (m.get("lift") or {}).get("lift_x_top_decile")
                if lt is not None and (best5 is None or lt > best5):
                    best5 = lt
        report["names"][t] = {
            "sector": sector_of.get(t, ""),
            "ret_days": int(df["ret"].notna().sum()),
            "best_h5_lift": best5,
            "primary": rep.get("primary_choice"),
        }
        if (i + 1) % 25 == 0:
            print(f"  [{i+1}/{len(names)}] {t}", file=sys.stderr)

    outdir = Path(args.out) if args.out else data
    outdir.mkdir(parents=True, exist_ok=True)
    tag = "" if args.label == "abs2" else f"_{args.label}"
    spath = outdir / f"set_jump_risk_scores{tag}.csv"
    pd.concat(out_rows, ignore_index=True).to_csv(spath, index=False)
    rpath = outdir / f"set_jump_risk_report{tag}.json"
    rpath.write_text(json.dumps(report, indent=2, default=str))
    print(f"[set-jump p2] wrote {spath} + {rpath}", file=sys.stderr)
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--out", default=None,
                    help="output dir (default: --data)")
    ap.add_argument("--phase", type=int, default=1, choices=[1, 2])
    ap.add_argument("--label", default="abs2", choices=list(LABELS))
    ap.add_argument("--models", default="lr,hgb",
                    help="feature models (phase 1)")
    ap.add_argument("--series", default=None,
                    help="comma list to restrict phase-1 series")
    ap.add_argument("--names", default=None,
                    help="phase-2: comma list; default = all classified")
    ap.add_argument("--names2", default=None,
                    help="phase-2 subset that ALSO gets lr/hgb models")
    ap.add_argument("--models2", action="store_true",
                    help="phase-2: run feature models for --names2")
    ap.add_argument("--min-members", type=int, default=MIN_MEMBERS)
    args = ap.parse_args()
    args.models = tuple(m.strip() for m in args.models.split(",")
                        if m.strip())
    args.series = (set(s.strip() for s in args.series.split(","))
                   if args.series else None)
    args.names = (set(s.strip() for s in args.names.split(","))
                  if args.names else None)
    args.names2 = (set(s.strip() for s in args.names2.split(","))
                   if args.names2 else None)
    if args.phase == 1:
        phase1(args)
    else:
        phase2(args)


if __name__ == "__main__":
    main()
