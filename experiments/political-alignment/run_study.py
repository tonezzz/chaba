#!/usr/bin/env python3
"""Political-alignment classification pilot — SET (card
political-alignment-classification-pilot-58f810, Tony directive 2026-12-14).

Method (per card spec):
  1. REVEALED REACTION (primary): curated political-event calendar
     (catalog/political-events.csv, 2005-2026) -> market-model CARs in
     [-1,+3] td windows vs SET index -> cluster stocks by reaction
     pattern. No prior alignment assumptions.
  2. OWNERSHIP VALIDATION: cluster x controller_type crosstab from
     docs/ssot/trading/groups.yaml (filing-verified registry).
  3. NEWS CO-MENTION: deferred to v2 (Thai NLP) — not attempted.

Tests:
  (a) regime-rotation: do winning-side cluster baskets outperform
      forward 3-12m after clean elections?
  (b) event-risk: do high-|alignment| stocks show fatter adverse-event
      reactions?
  (c) VI interaction: VI scores are not in the shared data tier
      (produced by vi-paper pipeline on tony-dell) -> deferred, noted.

Data: $DATA_DIR/gold-thb-usd-causality/data (read-only tier):
  set_pit_stocks_tr/*.csv (tr_close = split/dividend-adjusted close)
  set.csv (SET index, unadjusted close — dividends small vs windows)

Outputs:
  data/            gitignored intermediates (returns, car long table)
  results/         committed: reaction_matrix.csv, clusters.csv,
                   cluster_stability.json, regime_rotation.csv,
                   event_risk.json, ownership_crosstab.csv, results.json

Neutral cluster labels (cluster-0/1/...) — political side mapping is
documented separately in catalog/cluster-legend.md (internal only).
"""
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
DATA = Path(os.environ.get(
    "DATA_DIR", "/home/tony/CascadeProjects/chaba-data")) \
    / "gold-thb-usd-causality" / "data"
STOCKS = DATA / "set_pit_stocks_tr"
INDEX_CSV = DATA / "set.csv"
SECTORS_CSV = DATA / "set_pit_sectors.csv"
GROUPS_YAML = REPO / "docs" / "ssot" / "trading" / "groups.yaml"
CAL = ROOT / "catalog" / "political-events.csv"
OUT_DATA = ROOT / "data"
OUT_RES = ROOT / "results"

EST_LO, EST_HI = -120, -21      # estimation window (trading days vs t0)
EV_LO, EV_HI = -1, 3            # event window [-1,+3] per spec
MIN_EST_OBS = 60
MIN_EV_DAYS = 4
MIN_SHARED_EVENTS = 10
N_BOOT = 200
SEED = 20261219
TOP_N = 80
# coverage filters for the clusterable universe
COVER_START_MAX = "2007-12-31"
COVER_END_MIN = "2025-06-01"
TURNOVER_RECENT_FROM = "2021-01-01"
# extra liquid names listed after COVER_START_MAX — CARs computed and
# reported in the watchlist, excluded from clustering (too many NaN events)
WATCHLIST = ["GULF", "TTB", "GPSC", "IVL", "MTC", "BGRIM", "PTTGC", "WHA",
             "JMART", "DOHOME", "BEM", "AWC", "OR", "CPAXT", "TIDLOR",
             "SAWAD", "TRUE", "ERW"]

rng = np.random.default_rng(SEED)


def load_index():
    df = pd.read_csv(INDEX_CSV, parse_dates=["date"]).sort_values("date") \
        .reset_index(drop=True)
    df["r_m"] = np.log(df["close"].astype(float) /
                       df["close"].astype(float).shift(1))
    return df


def load_stock(path):
    df = pd.read_csv(path, usecols=["date", "close", "tr_close", "volume"],
                     parse_dates=["date"]).sort_values("date") \
        .reset_index(drop=True)
    # tr_close may be NaN for early rows on some names; fall back handled
    # by caller via 'px' column choice
    df["px"] = pd.to_numeric(df["tr_close"], errors="coerce")
    if df["px"].isna().all():
        df["px"] = pd.to_numeric(df["close"], errors="coerce")
    df["r"] = np.log(df["px"] / df["px"].shift(1))
    return df


def build_universe(idx):
    """Scan all tickers; pick top-N core + watchlist."""
    rows = []
    frames = {}
    for f in sorted(STOCKS.glob("*.csv")):
        t = f.stem
        df = load_stock(f)
        if len(df) < 500:
            continue
        frames[t] = df
        recent = df[df["date"] >= TURNOVER_RECENT_FROM]
        med_to = float((recent["px"] * recent["volume"]).median()) \
            if len(recent) else 0.0
        rows.append({
            "ticker": t,
            "start": df["date"].iloc[0].date().isoformat(),
            "end": df["date"].iloc[-1].date().isoformat(),
            "n_days": len(df),
            "med_turnover_2021p": med_to,
        })
    meta = pd.DataFrame(rows)
    elig = meta[(meta["start"] <= COVER_START_MAX) &
                (meta["end"] >= COVER_END_MIN)] \
        .sort_values("med_turnover_2021p", ascending=False)
    core = elig.head(TOP_N)["ticker"].tolist()
    watch = [t for t in WATCHLIST if t in frames and t not in core]
    uni = meta[meta["ticker"].isin(core + watch)].copy()
    uni["universe"] = np.where(uni["ticker"].isin(core), "core", "watch")
    return core, watch, uni, frames


def car_for_stock(df, idx, events):
    """Market-model CAR per event for one stock. Returns dict."""
    r = df.set_index("date")["r"]
    out = {}
    dates = idx["date"].values
    pos = {d: i for i, d in enumerate(dates)}
    for ev in events:
        i0 = pos.get(np.datetime64(ev["t0"]))
        if i0 is None:
            out[ev["id"]] = (np.nan, np.nan, "no_t0")
            continue
        est_sl = slice(max(0, i0 + EST_LO), max(0, i0 + EST_HI))
        ev_sl = slice(max(0, i0 + EV_LO), min(len(idx), i0 + EV_HI + 1))
        m_est = idx["r_m"].values[est_sl]
        s_est = r.reindex(idx["date"].values[est_sl]).values
        ok = ~(np.isnan(m_est) | np.isnan(s_est))
        if ok.sum() < MIN_EST_OBS:
            out[ev["id"]] = (np.nan, np.nan, "thin_est")
            continue
        x, y = m_est[ok], s_est[ok]
        # OLS with intercept
        xm, ym = x.mean(), y.mean()
        b = float(((x - xm) * (y - ym)).sum() / ((x - xm) ** 2).sum()) \
            if ((x - xm) ** 2).sum() > 0 else 0.0
        a = ym - b * xm
        m_ev = idx["r_m"].values[ev_sl]
        s_ev = r.reindex(idx["date"].values[ev_sl]).values
        ar = s_ev - (a + b * m_ev)
        good = ~np.isnan(ar)
        flag = ""
        if np.nanmax(np.abs(s_ev[good])) > 0.6 if good.any() else False:
            flag = "artifact_ret_gt60pct"
        if good.sum() < MIN_EV_DAYS:
            out[ev["id"]] = (np.nan, np.nan, "thin_ev" + (";" + flag if flag else ""))
            continue
        car = float(np.nansum(ar))
        # [-1,+1] robustness window
        sl11 = slice(max(0, i0 - 1), min(len(idx), i0 + 2))
        ar11 = (r.reindex(idx["date"].values[sl11]).values
                - (a + b * idx["r_m"].values[sl11]))
        car11 = float(np.nansum(ar11)) if (~np.isnan(ar11)).sum() >= 3 else np.nan
        out[ev["id"]] = (car, car11, flag)
    return out


def zscore_rows(M):
    """Z-score each row (event) across stocks, NaN-aware."""
    Z = M.copy()
    for i in range(Z.shape[0]):
        row = Z.iloc[i]
        mu, sd = row.mean(), row.std(ddof=0)
        if sd and sd > 0:
            Z.iloc[i] = (row - mu) / sd
    return Z


def corr_dist(Z):
    """1 - pairwise Pearson corr over shared non-NaN events."""
    n = Z.shape[1]
    D = np.ones((n, n))
    Zv = Z.values
    for i in range(n):
        for j in range(i + 1, n):
            a, b = Zv[:, i], Zv[:, j]
            m = ~(np.isnan(a) | np.isnan(b))
            if m.sum() < MIN_SHARED_EVENTS:
                continue
            if a[m].std() == 0 or b[m].std() == 0:
                continue
            c = np.corrcoef(a[m], b[m])[0, 1]
            if not np.isnan(c):
                D[i, j] = D[j, i] = float(np.clip(1 - c, 0, 2))
    return D


def silhouette(D, labels):
    n = len(labels)
    if len(set(labels)) < 2:
        return -1.0, []
    sil = []
    for i in range(n):
        same = [j for j in range(n) if labels[j] == labels[i] and j != i]
        diff = {}
        for j in range(n):
            if labels[j] != labels[i]:
                diff.setdefault(labels[j], []).append(j)
        a = float(np.mean([D[i, j] for j in same])) if same else 0.0
        b = min((float(np.mean([D[i, j] for j in js]))
                 for js in diff.values() if js), default=0.0)
        sil.append((b - a) / max(a, b) if max(a, b) > 0 else 0.0)
    return float(np.mean(sil)), sil


def cluster_boot(Z, k, B=N_BOOT):
    """Bootstrap events -> co-association stability for chosen k."""
    nev = Z.shape[0]
    n = Z.shape[1]
    tickers = Z.columns.tolist()
    co = np.zeros((n, n))
    for b in range(B):
        idxs = rng.integers(0, nev, nev)
        Zb = Z.iloc[idxs]
        Db = corr_dist(Zb)
        L = linkage(squareform(Db, checks=False), method="average")
        lab = fcluster(L, k, criterion="maxclust")
        for i in range(n):
            for j in range(i + 1, n):
                if lab[i] == lab[j]:
                    co[i, j] += 1
    co /= B
    np.fill_diagonal(co, np.nan)
    return co, tickers


def fwd_returns(frames, members, idx, t0_date, horizon):
    """EW cumulative log return of basket over [t0, t0+horizon] td."""
    i0 = idx.index[idx["date"] == t0_date]
    if len(i0) == 0:
        return np.nan, 0
    i0 = i0[0]
    i1 = min(len(idx) - 1, i0 + horizon)
    dates = idx["date"].values[i0:i1 + 1]
    rets = []
    for t in members:
        df = frames.get(t)
        if df is None:
            continue
        r = df.set_index("date")["r"].reindex(dates).values
        if (~np.isnan(r)).sum() >= max(3, int(0.6 * len(dates))):
            rets.append(float(np.nansum(r)))
    if len(rets) < max(2, math.ceil(len(members) / 2)):
        return np.nan, len(rets)
    return float(np.mean(rets)), len(rets)


def main():
    OUT_DATA.mkdir(exist_ok=True)
    OUT_RES.mkdir(exist_ok=True)
    idx = load_index()
    cal = pd.read_csv(CAL, parse_dates=["date"])
    # map event date -> first trading day >= date
    cal["t0"] = [idx["date"].values[
        np.searchsorted(idx["date"].values, np.datetime64(d))]
        if np.searchsorted(idx["date"].values, np.datetime64(d)) < len(idx)
        else pd.NaT for d in cal["date"]]
    cal["t0"] = pd.to_datetime(cal["t0"])
    cal = cal.dropna(subset=["t0"]).reset_index(drop=True)
    events = cal.to_dict("records")
    print(f"{len(events)} events mapped")

    core, watch, uni, frames = build_universe(idx)
    print(f"universe: {len(core)} core + {len(watch)} watch")
    uni.to_csv(OUT_DATA / "universe.csv", index=False)

    all_tickers = core + watch
    car_long = []
    for t in all_tickers:
        res = car_for_stock(frames[t], idx, events)
        for ev in events:
            car, car11, flag = res[ev["id"]]
            car_long.append({"event": ev["id"], "ticker": t,
                             "car": car, "car_p1": car11, "flag": flag})
        print(f"  {t} done", flush=True)
    cl = pd.DataFrame(car_long)
    cl.to_csv(OUT_DATA / "car_long.csv", index=False)

    M = cl.pivot(index="event", columns="ticker", values="car") \
        .reindex([e["id"] for e in events])
    M11 = cl.pivot(index="event", columns="ticker", values="car_p1") \
        .reindex([e["id"] for e in events])
    M.to_csv(OUT_RES / "reaction_matrix.csv")
    M11.to_csv(OUT_RES / "reaction_matrix_p1.csv")

    # ---- clustering on core names ----
    Z = zscore_rows(M[core])
    D = corr_dist(Z)
    np.fill_diagonal(D, 0.0)
    L = linkage(squareform(D, checks=False), method="average")
    sil_rows = []
    labels_by_k = {}
    for k in (2, 3, 4, 5):
        lab = fcluster(L, k, criterion="maxclust")
        labels_by_k[k] = lab
        s, per = silhouette(D, lab.tolist())
        sil_rows.append({"k": k, "mean_silhouette": s})
    best_k = max(sil_rows, key=lambda r: r["mean_silhouette"])["k"]
    lab = labels_by_k[best_k]
    clusters = pd.DataFrame({
        "ticker": core,
        "cluster": [f"cluster-{int(x)}" for x in lab],
    })
    # watchlist assigned to nearest core centroid? keep 'unclustered'
    for t in watch:
        clusters.loc[len(clusters)] = {"ticker": t,
                                       "cluster": "unclustered-watch"}
    clusters.to_csv(OUT_RES / "clusters.csv", index=False)

    co, tickers = cluster_boot(Z, best_k)
    # per-cluster stability = mean co-association of member pairs
    lab_map = dict(zip(core, lab))
    stab = {}
    for c in sorted(set(lab)):
        mem = [i for i, t in enumerate(core) if lab_map[t] == c]
        pairs = [(i, j) for x, i in enumerate(mem) for j in mem[x + 1:]]
        vals = [co[i, j] for i, j in pairs if not np.isnan(co[i, j])]
        stab[f"cluster-{int(c)}"] = float(np.mean(vals)) if vals else None
    stability = {"k": best_k, "silhouettes": sil_rows,
                 "cluster_stability": stab, "n_boot": N_BOOT}
    (OUT_RES / "cluster_stability.json").write_text(
        json.dumps(stability, indent=1))

    # ---- alignment scoring: pro_thaksin=+1, establishment=-1, mixed=0
    benefit = {e["id"]: e["benefit"] for e in events}
    bvec = pd.Series({e["id"]: {"pro_thaksin": 1.0,
                                "establishment": -1.0}.get(e["benefit"], 0.0)
                      for e in events})
    Zc = Z.copy()
    Zc.index = Zc.index  # event ids already
    # stock score = mean(zCAR on pro events) - mean(zCAR on est events)
    pro_ids = [e["id"] for e in events if e["benefit"] == "pro_thaksin"]
    est_ids = [e["id"] for e in events if e["benefit"] == "establishment"]
    score = (Zc.loc[pro_ids].mean() - Zc.loc[est_ids].mean())
    score.name = "alignment_score"
    align = score.to_frame()
    align["cluster"] = clusters.set_index("ticker").loc[core, "cluster"] \
        .values
    align.to_csv(OUT_DATA / "alignment_scores.csv")

    # ---- (a) regime rotation ----
    # clean elections: benefit resolved, not nullified/mixed
    clean_el = [e for e in events if e["type"] == "election"
                and e["benefit"] in ("pro_thaksin", "establishment")
                and e["id"] != "e2014el"]  # nullified -> no realized winner
    # baskets: cluster with top alignment score vs bottom
    cscore = align.groupby("cluster")["alignment_score"].mean() \
        .sort_values(ascending=False)
    top_cl, bot_cl = cscore.index[0], cscore.index[-1]
    basket_top = align[align["cluster"] == top_cl].index.tolist()
    basket_bot = align[align["cluster"] == bot_cl].index.tolist()
    rot_rows = []
    for e in clean_el:
        winner_is_top = (e["benefit"] == "pro_thaksin") == \
            (cscore[top_cl] > 0)
        win_b, lose_b = (basket_top, basket_bot) if winner_is_top \
            else (basket_bot, basket_top)
        row = {"event": e["id"], "date": str(e["t0"].date()),
               "benefit": e["benefit"], "winner_basket":
               "top_align" if winner_is_top else "bot_align"}
        for h in (63, 126, 252):
            rw, nw = fwd_returns(frames, win_b, idx, e["t0"], h)
            rl, nl = fwd_returns(frames, lose_b, idx, e["t0"], h)
            row[f"win_fwd{h}"] = rw
            row[f"lose_fwd{h}"] = rl
            row[f"diff{h}"] = (rw - rl) if not (np.isnan(rw) or np.isnan(rl)) else np.nan
        rot_rows.append(row)
    rot = pd.DataFrame(rot_rows)
    rot.to_csv(OUT_RES / "regime_rotation.csv", index=False)
    rot_summary = {}
    for h in (63, 126, 252):
        d = rot[f"diff{h}"].dropna()
        rot_summary[f"h{h}"] = {
            "n": int(len(d)),
            "n_positive": int((d > 0).sum()),
            "median_diff": float(d.median()) if len(d) else None,
            "mean_diff": float(d.mean()) if len(d) else None,
            # exact two-sided sign test
            "sign_test_p": float(min(1.0, 2 * min(
                sum(math.comb(len(d), i) for i in range(int((d > 0).sum()) + 1)),
                sum(math.comb(len(d), i) for i in range(int((d <= 0).sum()) + 1)))
                / 2 ** len(d))) if len(d) else None,
        }

    # ---- (b) event risk ----
    # per-stock lean: sign of alignment score; |score| = alignment strength
    s = score.reindex(core)
    strength = s.abs()
    q33, q67 = strength.quantile(1 / 3), strength.quantile(2 / 3)
    hi = strength[strength >= q67].index.tolist()
    lo = strength[strength <= q33].index.tolist()
    adverse_rows = []
    # vectorized: build stock x event zCAR again aligned to core
    Zs = Z.copy()
    ev_benefit = pd.Series({e["id"]: e["benefit"] for e in events})
    pro_mask = ev_benefit.isin(["pro_thaksin"]).values
    est_mask = ev_benefit.isin(["establishment"]).values
    adverse_mean = {}
    fav_mean = {}
    abs_car = {}
    for t in core:
        col = Zs[t]
        lean_pro = s[t] > 0
        if lean_pro:
            adv_mask = est_mask
            fav_mask = pro_mask
        else:
            adv_mask = pro_mask
            fav_mask = est_mask
        adverse_mean[t] = float(np.nanmean(col.values[adv_mask])) \
            if adv_mask.any() else np.nan
        fav_mean[t] = float(np.nanmean(col.values[fav_mask])) \
            if fav_mask.any() else np.nan
        abs_car[t] = float(np.nanmean(np.abs(col.values)))
    risk = pd.DataFrame({
        "ticker": core,
        "alignment_score": s.values,
        "abs_alignment": strength.values,
        "mean_zcar_adverse": pd.Series(adverse_mean).reindex(core).values,
        "mean_zcar_favorable": pd.Series(fav_mean).reindex(core).values,
        "mean_abs_zcar": pd.Series(abs_car).reindex(core).values,
        "cluster": align.loc[core, "cluster"].values,
    })
    risk["tercile"] = np.where(risk["abs_alignment"] >= q67, "high",
                               np.where(risk["abs_alignment"] <= q33,
                                        "low", "mid"))
    risk.to_csv(OUT_DATA / "event_risk_scores.csv", index=False)
    terr = risk.groupby("tercile").agg(
        n=("ticker", "count"),
        mean_adverse_zcar=("mean_zcar_adverse", "mean"),
        median_adverse_zcar=("mean_zcar_adverse", "median"),
        mean_abs_zcar=("mean_abs_zcar", "mean"),
        mean_score=("alignment_score", "mean"),
    )
    # spearman |score| vs adverse negativity
    from scipy.stats import spearmanr
    rho, p = spearmanr(risk["abs_alignment"],
                       -risk["mean_zcar_adverse"])
    event_risk = {"terciles": terr.reset_index().to_dict("records"),
                  "spearman_abs_score_vs_adverse": {
                      "rho": float(rho), "p": float(p), "n": len(risk)}}
    (OUT_RES / "event_risk.json").write_text(json.dumps(event_risk, indent=1))

    # ---- ownership validation ----
    groups = yaml.safe_load(GROUPS_YAML.read_text())["groups"]
    t2g, t2ct = {}, {}
    for g in groups:
        for m in g.get("members", []):
            t2g[m["ticker"]] = g["group_id"]
            t2ct[m["ticker"]] = g.get("controller_type", "?")
    own_rows = []
    for c in sorted(clusters["cluster"].unique()):
        mem = clusters[clusters["cluster"] == c]["ticker"].tolist()
        cts = [t2ct.get(t, "unmapped") for t in mem]
        for ct in sorted(set(cts)):
            own_rows.append({"cluster": c, "controller_type": ct,
                             "n": cts.count(ct)})
    own = pd.DataFrame(own_rows)
    own.to_csv(OUT_RES / "ownership_crosstab.csv", index=False)
    # group concentration per cluster
    grp_rows = []
    for c in sorted(clusters["cluster"].unique()):
        mem = clusters[clusters["cluster"] == c]["ticker"].tolist()
        gs = [t2g.get(t) for t in mem]
        gs = [g for g in gs if g]
        vc = pd.Series(gs).value_counts()
        grp_rows.append({"cluster": c,
                         "n_mapped": len(gs),
                         "top_groups": vc.head(5).to_dict()})
    (OUT_RES / "cluster_groups.json").write_text(
        json.dumps(grp_rows, indent=1, default=str))

    # sector crosstab (bonus)
    try:
        sec = pd.read_csv(SECTORS_CSV).set_index("symbol")["sector"]
        sec_rows = []
        for c in sorted(clusters["cluster"].unique()):
            mem = clusters[clusters["cluster"] == c]["ticker"].tolist()
            ss = [sec.get(t, "?") for t in mem]
            vc = pd.Series(ss).value_counts()
            for sname, n in vc.items():
                sec_rows.append({"cluster": c, "sector": sname, "n": int(n)})
        pd.DataFrame(sec_rows).to_csv(OUT_RES / "sector_crosstab.csv",
                                      index=False)
    except Exception as e:
        print("sector crosstab failed:", e)

    results = {
        "events": len(events),
        "universe_core": len(core), "universe_watch": len(watch),
        "cluster_k": best_k,
        "silhouettes": sil_rows,
        "cluster_stability": stab,
        "cluster_alignment_scores": cscore.to_dict(),
        "baskets": {"top_align": basket_top, "bot_align": basket_bot},
        "regime_rotation": rot_summary,
        "event_risk": event_risk,
        "rotation_table": rot.to_dict("records"),
        "cluster_members": clusters.to_dict("records"),
        "alignment_scores": align.reset_index().rename(
            columns={"index": "ticker"}).to_dict("records"),
        "notes": [
            "market model: r_s = a + b*r_SET over [-120,-21] td; "
            "CAR = sum residuals over [-1,+3] td",
            "zCAR per event cross-sectional for clustering",
            "correlation distance, average linkage; k by silhouette",
            "tr_close used (split/div adjusted); |ret|>0.6 flagged",
            "mixed-benefit events excluded from side contrast",
            "e2014el (nullified election) kept in clustering, excluded "
            "from rotation test",
            "VI-score interaction deferred: VI scores not in shared tier",
        ],
    }
    (OUT_RES / "results.json").write_text(json.dumps(results, indent=1,
                                                   default=str))
    print("DONE")
    print(json.dumps({"k": best_k, "sil": sil_rows,
                      "rotation": rot_summary}, indent=1))


if __name__ == "__main__":
    main()
