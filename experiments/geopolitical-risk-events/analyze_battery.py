#!/usr/bin/env python3
"""Phase-3 analysis — geopolitical-risk event-study battery.

Reads data/car_all.csv (all event x company CARs, market + factor-controlled),
data/car_all_clean.csv (artifact-screened), data/placebo{,_clean}.csv,
catalog/events.jsonl, exposure-matrix.yaml.

Produces data/battery_results.json + prints per-hypothesis blocks.

Artifact screen (Phase-2.1, card geopolitical-risk-phase21-catalog-repair):
baked into battery_cars.py/event_study.py permanently — any (event,ticker)
pair whose estimation+event span contains a |daily log return| > 0.6 is
dropped before CARs are written (car_artifact_flags.csv lists them).
fetch_prices.py now writes TR-adjusted adjclose for SET names, so flags
should be ~0. Legacy car_all_clean.csv/placebo_clean.csv are still honored
if present.

Battery cells: 6 event types x 7 windows = 42 cells on the exposure-paired
subset. Deflation: Bonferroni p across 42 cells (bar ~|t|=3.24); placebo
percentile via bootstrap of placebo cell means. Every hypothesis test runs on
market CAR and factor-controlled CAR (stock ~ market + Brent + USD/THB for
SET names, + DXY for US names).
"""
import json, os, sys
import numpy as np
import pandas as pd
import yaml
from scipy import stats
from scipy.stats import norm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_study as es

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
ALLW = list(es.WINDOWS.keys())
NCELLS = 6 * 7
rng = np.random.default_rng(23)
NBOOT = 4000

events = [json.loads(l) for l in open(es.CAT) if l.strip()]
matrix = yaml.safe_load(open(es.MATRIX))["companies"]
comp_by_ticker = {c["ticker"]: c for c in matrix}
MODELS = list(es.EXCHANGE_MODEL.values())
COS_BY_MODEL = {m: [c for c in matrix if es.EXCHANGE_MODEL.get(c["exchange"]) == m]
                for m in MODELS}


def paired_tickers(e):
    out = set()
    for comps in COS_BY_MODEL.values():
        for c in es.paired(comps, e, "exposure"):
            out.add(c["ticker"])
    return out


PAIRED_MAP = {e["id"]: paired_tickers(e) for e in events}


def peer_set(e, exposed_tickers):
    ev_ctys = set(e["geography"]["country"]) | set(e.get("countries_exposed", []))
    ev_sectors = set(e.get("sectors", []))
    out = []
    for c in matrix:
        if c["ticker"] in exposed_tickers:
            continue
        if not (set(c.get("sectors", [])) & ev_sectors):
            continue
        if es.company_countries(c) & ev_ctys:
            continue
        out.append(c["ticker"])
    return out


def run_battery(car_in, plac_in, label):
    car = car_in.copy()
    plac = plac_in.copy()
    if "cluster_id" not in car.columns:
        car["cluster_id"] = ""
    car["paired"] = [t in PAIRED_MAP.get(eid, set())
                     for eid, t in zip(car.event_id, car.ticker)]
    exp = car[car.paired].copy()
    R = {"meta": {"label": label, "n_events_measured": int(car.event_id.nunique()),
                  "n_obs_paired": int(len(exp)), "n_obs_all": int(len(car)),
                  "n_placebo": int(len(plac))}}

    def cell_stats(df, col):
        out = {}
        for t, gt in df.groupby("type"):
            for w in ALLW:
                x = gt.loc[gt.window == w, col].dropna()
                if len(x) == 0:
                    out[(t, w)] = {"n": 0}; continue
                se = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else np.nan
                tstat = x.mean() / se if se and se > 0 else np.nan
                p = 2 * stats.t.sf(abs(tstat), len(x) - 1) if np.isfinite(tstat) else np.nan
                out[(t, w)] = {"n": int(len(x)), "mean": float(x.mean()),
                               "median": float(x.median()),
                               "sd": float(x.std(ddof=1)) if len(x) > 1 else 0.0,
                               "se": float(se) if np.isfinite(se) else None,
                               "t": float(tstat) if np.isfinite(tstat) else None,
                               "p": float(p) if np.isfinite(p) else None,
                               "ci95": [float(x.mean() - 1.96 * se), float(x.mean() + 1.96 * se)]
                               if np.isfinite(se) else None,
                               "n_events": int(gt.event_id.nunique()),
                               "n_clusters": int(
                                   gt.assign(cid=gt.cluster_id.replace("", np.nan)
                                             .fillna(gt.event_id)).cid.nunique()),
                               "n_firms": int(gt.ticker.nunique())}
        return out

    cells = cell_stats(exp, "car")
    cells_ctl = cell_stats(exp, "car_ctl")

    plac_means, plac_means_ctl = {}, {}
    for w in ALLW:
        x = plac.loc[plac.window == w, "car"].dropna().values
        if len(x) >= 30:
            plac_means[w] = rng.choice(x, size=(NBOOT, min(len(x), 400)), replace=True).mean(axis=1)
        xc = plac.loc[plac.window == w, "car_ctl"].dropna().values
        if len(xc) >= 30:
            plac_means_ctl[w] = rng.choice(xc, size=(NBOOT, min(len(xc), 400)), replace=True).mean(axis=1)

    def placebo_p(real_mean, w, ctl=False):
        b = (plac_means_ctl if ctl else plac_means).get(w)
        if b is None or real_mean is None or not np.isfinite(real_mean):
            return None
        p = (b <= real_mean).mean() if real_mean < 0 else (b >= real_mean).mean()
        return float(min(1.0, 2 * p))

    for coll, ctlflag in ((cells, False), (cells_ctl, True)):
        for (t, w), s in coll.items():
            if s.get("n", 0) == 0:
                continue
            s["placebo_p"] = placebo_p(s["mean"], w, ctl=ctlflag)
            s["p_bonf"] = min(1.0, s["p"] * NCELLS) if s.get("p") is not None else None
            s["survives_deflated"] = bool(s.get("p") is not None and s["p"] * NCELLS < 0.05)

    R["battery_cells"] = {f"{t}|{w}": v for (t, w), v in cells.items()}
    R["battery_cells_ctl"] = {f"{t}|{w}": v for (t, w), v in cells_ctl.items()}

    def hypothesis_tests(col):
        d = car[["event_id", "date", "ticker", "exchange", "type", "severity",
                 "window", "paired", "cluster_id"]].copy()
        d["car"] = car[col].values
        expd = d[d.paired].copy()
        H = {}

        # H1 — mapping validity
        h1 = expd[expd.window == "m5p5"].dropna(subset=["car"]).copy()
        h1["beta"] = h1.ticker.map(lambda t: comp_by_ticker[t].get("geopolitical_beta"))
        h1["abs_car"] = h1.car.abs()
        rho, rho_p = stats.spearmanr(h1.beta, h1.abs_car)
        sev2 = h1[h1.severity >= 2]
        hi = sev2[sev2.beta >= 2].car
        lo = sev2[sev2.beta <= 1].car
        t_h1, p_h1 = stats.ttest_ind(hi, lo, equal_var=False)
        # H1 claim is about |CAR| ("show |CAR| > placebo") — abs-value tests:
        ahi = sev2[sev2.beta >= 2].abs_car
        alo = sev2[sev2.beta <= 1].abs_car
        t_abs, p_abs = stats.ttest_ind(ahi, alo, equal_var=False)
        # event-paired version: per-event mean |CAR| hi vs lo (controls event mix)
        evp = sev2.groupby("event_id").apply(
            lambda x: pd.Series({"hi": x.loc[x.beta >= 2, "abs_car"].mean(),
                                 "lo": x.loc[x.beta <= 1, "abs_car"].mean()}),
            include_groups=False).dropna()
        t_rel, p_rel = stats.ttest_rel(evp.hi, evp.lo) if len(evp) > 3 else (np.nan, np.nan)
        # placebo percentile for |CAR|: bootstrap placebo |car| means at n=hi
        pl_abs = plac.loc[plac.window == "m5p5", "car"].abs().dropna().values
        pct = np.nan
        if len(pl_abs) >= 30 and len(ahi) >= 10:
            boots = rng.choice(pl_abs, size=(NBOOT, min(len(pl_abs), 400)),
                               replace=True).mean(axis=1)
            pct = float((boots <= ahi.mean()).mean())
        H["H1"] = {"n_obs": int(len(h1)), "n_events": int(h1.event_id.nunique()),
                   "n_firms": int(h1.ticker.nunique()),
                   "spearman_beta_vs_absCAR_m5p5": {"rho": float(rho), "p": float(rho_p), "n": int(len(h1))},
                   "sev_ge2_beta_ge2": {"n": int(len(hi)), "mean": float(hi.mean()), "median": float(hi.median())},
                   "sev_ge2_beta_le1": {"n": int(len(lo)), "mean": float(lo.mean()), "median": float(lo.median())},
                   "signed_welch_t": float(t_h1), "signed_p": float(p_h1),
                   "absCAR_welch": {"mean_hi": float(ahi.mean()), "mean_lo": float(alo.mean()),
                                    "t": float(t_abs), "p": float(p_abs)},
                   "absCAR_event_paired": {"n_events": int(len(evp)),
                                           "mean_hi": float(evp.hi.mean()),
                                           "mean_lo": float(evp.lo.mean()),
                                           "t": float(t_rel), "p": float(p_rel)},
                   "absCAR_placebo_percentile": pct}

        # H2 — sanctions vs global peers
        h2_rows = []
        for e in events:
            if e["type"] != "sanctions_export_controls":
                continue
            pt = PAIRED_MAP[e["id"]]
            peers = peer_set(e, pt)
            g = d[(d.event_id == e["id"]) & (d.window == "m5p20")]
            ex = g[g.ticker.isin(pt)].car.dropna()
            pr = g[g.ticker.isin(peers)].car.dropna()
            if len(ex) and len(pr):
                h2_rows.append({"event_id": e["id"], "date": e["date"], "severity": e["severity"],
                                "exposed_mean": float(ex.mean()), "peer_mean": float(pr.mean()),
                                "diff": float(ex.mean() - pr.mean()), "n_ex": len(ex), "n_peer": len(pr)})
        h2 = pd.DataFrame(h2_rows)
        if len(h2):
            tt = stats.ttest_1samp(h2["diff"], 0)
            H["H2"] = {"n_events": int(len(h2)),
                       "n_exposed_firms_total": int(h2.n_ex.sum()),
                       "mean_diff": float(h2["diff"].mean()),
                       "median_diff": float(h2["diff"].median()),
                       "sign_test_neg": int((h2["diff"] < 0).sum()),
                       "binom_p": float(stats.binomtest(int((h2["diff"] < 0).sum()), len(h2), 0.5,
                                         alternative="greater").pvalue),
                       "t": float(tt.statistic), "p": float(tt.pvalue)}
        else:
            H["H2"] = {"n_events": 0}

        # H3 — trade war
        h3_rows = []
        for e in events:
            if e["type"] != "trade_tax_wall":
                continue
            ev_sectors = set(e.get("sectors", []))
            ev_ctys = set(e["geography"]["country"]) | set(e.get("countries_exposed", []))
            imp, expd_ = [], []
            for c in matrix:
                t = c["ticker"]
                row = d[(d.event_id == e["id"]) & (d.ticker == t) & (d.window == "m5p20")]
                if row.empty:
                    continue
                v = row.car.iloc[0]
                if not np.isfinite(v):
                    continue
                is_ts = bool(set(c.get("sectors", [])) & ev_sectors)
                in_tc = bool(es.company_countries(c) & ev_ctys)
                te = c.get("trade_exposure")
                if te == "import-dependent" and is_ts:
                    imp.append(v)
                if te == "export-dependent" and in_tc:
                    expd_.append(v)
            h3_rows.append({"event_id": e["id"], "date": e["date"],
                            "imp_mean": float(np.mean(imp)) if imp else None, "imp_n": len(imp),
                            "exp_mean": float(np.mean(expd_)) if expd_ else None, "exp_n": len(expd_)})
        h3 = pd.DataFrame(h3_rows)
        imp_v = h3.imp_mean.dropna(); exp_v = h3.exp_mean.dropna()
        H["H3"] = {
            "n_events": int(len(h3)),
            "import_dep_target_sector": {
                "n_events_with": int(len(imp_v)),
                "mean": float(imp_v.mean()) if len(imp_v) else None,
                "sign_test_neg_p": float(stats.binomtest(int((imp_v < 0).sum()), len(imp_v), 0.5,
                                          alternative="greater").pvalue) if len(imp_v) else None,
                "t": float(stats.ttest_1samp(imp_v, 0).statistic) if len(imp_v) > 1 else None,
                "p": float(stats.ttest_1samp(imp_v, 0).pvalue) if len(imp_v) > 1 else None},
            "export_dep_target_country": {
                "n_events_with": int(len(exp_v)),
                "mean": float(exp_v.mean()) if len(exp_v) else None,
                "sign_test_pos_p": float(stats.binomtest(int((exp_v > 0).sum()), len(exp_v), 0.5,
                                              alternative="greater").pvalue) if len(exp_v) else None}}

        # H4 — conflict proximity by sector
        h4_groups = {"defense": ["defense"], "tourism_leisure_air": ["tourism", "airlines", "retail"]}
        h4 = {}
        for e in events:
            if e["type"] != "hot_conflict":
                continue
            g = d[(d.event_id == e["id"]) & (d.window == "m5p20")]
            for grp, secs in h4_groups.items():
                tick = [t for t in g.ticker.unique()
                        if set(comp_by_ticker[t].get("sectors", [])) & set(secs)]
                vals = g[g.ticker.isin(tick)].car.dropna()
                if len(vals):
                    h4.setdefault(grp, []).append(float(vals.mean()))
        for grp, vals in h4.items():
            v = np.array(vals)
            expect_pos = grp == "defense"
            hits = int((v > 0).sum()) if expect_pos else int((v < 0).sum())
            h4[grp] = {"n_events": int(len(v)), "mean_of_event_means": float(v.mean()),
                       "median_of_event_means": float(np.median(v)),
                       "sign_hits": hits,
                       "binom_p": float(stats.binomtest(hits, len(v), 0.5, alternative="greater").pvalue),
                       "t_vs_zero": float(stats.ttest_1samp(v, 0).statistic) if len(v) > 1 else None,
                       "p_vs_zero": float(stats.ttest_1samp(v, 0).pvalue) if len(v) > 1 else None}
        H["H4"] = h4 if h4 else {}

        # H6 — SET vs US transmission
        h6 = []
        for e in events:
            g = d[(d.event_id == e["id"]) & (d.window == "m5p20")]
            setv = g[g.exchange == "SET"].car.abs().mean()
            usv = g[g.exchange != "SET"].car.abs().mean()
            if np.isfinite(setv) and np.isfinite(usv) and usv > 0:
                h6.append({"event_id": e["id"], "date": e["date"], "type": e["type"],
                           "abs_car_set": float(setv), "abs_car_us": float(usv),
                           "ratio_set_over_us": float(setv / usv)})
        h6d = pd.DataFrame(h6)
        if len(h6d):
            lr = np.log(h6d.ratio_set_over_us)
            t6, p6 = stats.ttest_1samp(lr, 0)
            boot = rng.choice(lr.values, size=(NBOOT, len(lr)), replace=True).mean(axis=1)
            ci = np.percentile(boot, [2.5, 97.5])
            H["H6"] = {"n_events": int(len(h6d)),
                       "mean_abs_car_set": float(h6d.abs_car_set.mean()),
                       "mean_abs_car_us": float(h6d.abs_car_us.mean()),
                       "median_ratio": float(h6d.ratio_set_over_us.median()),
                       "mean_log_ratio": float(lr.mean()), "t": float(t6), "p": float(p6),
                       "ci95_log_ratio": [float(ci[0]), float(ci[1])],
                       "share_ratio_lt1": float((h6d.ratio_set_over_us < 1).mean())}
        else:
            H["H6"] = {}

        # H7 — term structure for regulatory types
        h7 = {}
        for t in ["political_tension", "sanctions_export_controls"]:
            sub = expd[expd.type == t]
            term = {}
            for w in ALLW:
                x = sub.loc[sub.window == w, "car"].dropna()
                term[w] = {"n": int(len(x)),
                           "mean": float(x.mean()) if len(x) else None,
                           "median": float(x.median()) if len(x) else None,
                           "mean_abs": float(x.abs().mean()) if len(x) else None}
            peak_abs = max(term.items(), key=lambda kv: kv[1]["mean_abs"] or 0)
            h7[t] = {"term_structure": term, "peak_meanabs_window": peak_abs[0],
                     "pre10_mean": term.get("pre10", {}).get("mean"),
                     "n_events": int(sub.event_id.nunique()), "n_obs": int(len(sub))}
        H["H7"] = h7

        # H5 — accident announcer vs sector-vulnerable peers (Phase-2.1:
        # catalog now carries affected_firm/affected_ticker; paired()
        # admits announcer tickers directly, peers pair via
        # accident_disaster:* exposure channels)
        h5_rows = []
        for e in events:
            if e["type"] != "accident_disaster":
                continue
            ann = set(e.get("affected_ticker") or [])
            g = d[(d.event_id == e["id"]) & (d.window == "m5p20") & d.paired]
            ann_v = g[g.ticker.isin(ann)].car.dropna()
            peer_v = g[~g.ticker.isin(ann)].car.dropna()
            h5_rows.append({
                "event_id": e["id"], "date": e["date"],
                "cluster_id": e.get("cluster_id") or "",
                "affected_firm": "; ".join(e.get("affected_firm") or []),
                "affected_ticker": ",".join(sorted(ann)),
                "ann_n": int(len(ann_v)),
                "ann_mean": float(ann_v.mean()) if len(ann_v) else None,
                "peer_n": int(len(peer_v)),
                "peer_mean": float(peer_v.mean()) if len(peer_v) else None,
                "diff": float(ann_v.mean() - peer_v.mean())
                        if len(ann_v) and len(peer_v) else None})
        h5 = pd.DataFrame(h5_rows)
        testable = h5.dropna(subset=["diff"])
        if len(testable):
            diffs = testable["diff"]
            # claim: announcer CAR < peer CAR (announcer absorbs the hit)
            neg = int((diffs < 0).sum())
            tt5 = stats.ttest_1samp(diffs, 0)
            H["H5"] = {
                "n_catalog_events": int(len(h5)),
                "n_testable_events": int(len(testable)),
                "n_announcer_obs": int(testable.ann_n.sum()),
                "n_peer_obs": int(testable.peer_n.sum()),
                "mean_diff": float(diffs.mean()),
                "median_diff": float(diffs.median()),
                "ann_lower_count": neg,
                "binom_p": float(stats.binomtest(neg, len(diffs), 0.5,
                                                 alternative="greater").pvalue),
                "t": float(tt5.statistic), "p": float(tt5.pvalue),
                "cluster_ids": sorted({r.cluster_id for r in testable.itertuples()
                                       if r.cluster_id}),
                "rows": h5_rows}
        else:
            H["H5"] = {"n_catalog_events": int(len(h5)),
                       "n_testable_events": 0,
                       "reason": "no accident event has both announcer "
                                 "(affected_ticker in matrix) and peer CARs",
                       "rows": h5_rows}
        return H

    R["tests_market"] = hypothesis_tests("car")
    R["tests_controlled"] = hypothesis_tests("car_ctl")

    R["H5"] = {"n_catalog_events": int(sum(1 for e in events
                                           if e["type"] == "accident_disaster")),
               "market": R["tests_market"].get("H5", {}),
               "controlled": R["tests_controlled"].get("H5", {})}
    return R


results = {"deflated_bar": {"n_cells": NCELLS, "alpha": 0.05,
                            "bonferroni_p": 0.05 / NCELLS,
                            "t_bar_normal": float(norm.ppf(1 - 0.05 / (2 * NCELLS))),
                            "note": "42 cells = 6 event types x 7 windows on exposure-paired obs"},
           "n_events_catalog": len(events)}

car_all = pd.read_csv(os.path.join(DATA, "car_all.csv"))
plac_all = pd.read_csv(os.path.join(DATA, "placebo.csv"))
results["screened"] = run_battery(car_all, plac_all,
                                  "artifact-screened (permanent |logret|>0.6)")

# Legacy clean-file runs still honored if a pre-Phase-2.1 data/ dir lingers
car_cln_path = os.path.join(DATA, "car_all_clean.csv")
plac_cln_path = os.path.join(DATA, "placebo_clean.csv")
if os.path.exists(car_cln_path) and os.path.exists(plac_cln_path):
    results["clean-legacy"] = run_battery(
        pd.read_csv(car_cln_path), pd.read_csv(plac_cln_path),
        "legacy-clean-artifact-screen")

json.dump(results, open(os.path.join(DATA, "battery_results.json"), "w"), indent=1)

# ------------------------------------------------------------------ print ---
def show(R, title):
    print(f"\n########## {title} ##########")
    print(f"{'type':26s} {'win':6s} {'n':>4s} {'ev':>3s} {'fm':>3s} {'mean%':>7s} {'med%':>7s} {'t':>6s} {'p':>7s} {'plcp':>6s} {'pb':>6s} | {'ctl%':>7s} {'ctlt':>6s} {'ctlpb':>6s}")
    for k, s in R["battery_cells"].items():
        if s.get("n", 0) == 0:
            continue
        t, w = k.split("|")
        sc = R["battery_cells_ctl"].get(k, {})
        f = lambda v, fmt="{:.4f}": (fmt.format(v) if v is not None and np.isfinite(v) else "   -   ")
        print(f"{t:26s} {w:6s} {s['n']:4d} {s['n_events']:3d} {s['n_firms']:3d} "
              f"{s['mean']*100:7.2f} {s['median']*100:7.2f} {f(s['t'],'{:.2f}'):>6s} "
              f"{f(s['p'],'{:.4f}'):>7s} {f(s.get('placebo_p'),'{:.3f}'):>6s} {f(s.get('p_bonf'),'{:.3f}'):>6s} | "
              f"{(sc.get('mean',0)*100 if sc.get('n') else 0):7.2f} {f(sc.get('t'),'{:.2f}'):>6s} {f(sc.get('p_bonf'),'{:.3f}'):>6s}")
    for name, coll in [("MARKET", "tests_market"), ("CONTROLLED", "tests_controlled")]:
        print(f"--- {name} ---")
        for h in ["H1", "H2", "H3", "H4", "H5", "H6"]:
            print(f"[{h}]", json.dumps(R[coll].get(h, {}))[:900])
        print("[H7]", json.dumps({t: {"peak": v["peak_meanabs_window"], "pre10": v["pre10_mean"],
                                      "n": v["n_events"]} for t, v in R[coll]["H7"].items()}))

for label, R in results.items():
    if not isinstance(R, dict) or "battery_cells" not in R:
        continue
    show(R, label.upper())
for label, R in results.items():
    if isinstance(R, dict) and "H5" in R:
        h5m = R["H5"].get("market", {})
        print(f"\nH5 [{label}] testable={h5m.get('n_testable_events')} "
              f"mean_diff={h5m.get('mean_diff')} binom_p={h5m.get('binom_p')}")
print("\nDEFLATED BAR", json.dumps(results["deflated_bar"]))
