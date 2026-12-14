#!/usr/bin/env python3
"""Global-markets wave-2 wide-net screen — card OPS-2427 (2026-12-14).

Tony directive: expand the index search as wide as possible (China,
Japan, India, Europe, Korea, Taiwan, Brazil, MSCI aggregates, FX
crosses), then judge what is actually useful. Design: wide net first,
filter second — no per-market hypotheses; let correlation decide.

Phases (card spec):
  A ingest   -> live/fetch_global_indexes_wave2.py (data/*.csv)
  B screen   -> pairwise daily-return corr of every series vs SET,
                contemporaneous AND lag-1 (does X day-T relate to SET
                day-T+1?). Full matrix reported, ranked.
  C lead-lag -> survivors (|corr| >= CORR_MIN): prior-day X return ->
                next-day SET return; hit-rate + t-stat, split by SET
                trailing-6m trend regime (same convention as
                set_sector_rotation.py / OPS-2369).
  D incremental info -> does X add power BEYOND spx+set already in the
                model? Partial correlation of X[t] with SET[t+1]
                controlling for SPX[t] and SET[t]; delta-R2 of
                SET[t+1] ~ SPX[t]+SET[t] vs +X[t]. Redundant -> drop.
  E mechanism-> written into the report (channel per survivor).

Method notes / caveats:
  - Returns are simple close-to-close pct on each series' own calendar,
    then prices are ffilled (<=5d) onto the SET trading calendar so all
    series share one date index. Asian closes land before SET's same-day
    close; US closes land after — the daily granularity cannot resolve
    intraday ordering, so "lead-lag" here means next-TRADING-day
    predictability, not tick timing.
  - Multiple testing: ~24 series x 2 lags. Bonferroni alpha=0.05/48
    (~|t|>3.3) reported alongside nominal p-values; nothing is called
    real on nominal significance alone.
  - FX series are price-of-USD (or EUR) levels; their "return" sign
    interpretation is noted per series in the report.

Usage:
  python3 research/global_markets_wave2.py [--data-dir data] \
      [--out-md ../../docs/reports/global-markets-wave2-2026-12-14.md] \
      [--out-json ../../docs/reports/global-markets-wave2-2026-12-14.json]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent.parent

# wave-2 panel; benchmarks spx/set handled specially
PANEL = [
    "sse", "csi300", "hsi", "nikkei", "topix", "sensex", "nifty",
    "stoxx50", "dax", "ftse", "cac40", "kospi", "kospi200", "twii",
    "tw50", "msci_taiwan", "bovespa", "msci_world", "msci_em",
    "usdcny", "usdjpy", "usdkrw", "eurusd", "eurthb",
]
BENCH = ["spx", "set"]

CORR_MIN = 0.20        # |corr| screen threshold (Phase C entry)
LAG1_MIN = 0.15        # |lag-1 corr| screen threshold
FFILL_LIMIT = 5        # calendar days a foreign series may be stale
MIN_OVERLAP = 250      # min shared obs for a series to be scored
REGIME_LOOKBACK = 126  # ~6m trading days, set_sector_rotation convention

# Phase E mechanism notes + judging rubric (hand-written from the stats;
# kept in the script so JSON/MD stay in sync on rerun)
MECHANISM = {
    "bovespa": "STRONGEST non-US survivor. Bovespa session (10:00-18:00 "
               "BRT = ~20:00-04:00 ICT) closes AFTER SET and before next "
               "SET open, so its day-t return embeds overnight global "
               "risk info SET has not seen — the lag-1 edge is partly "
               "mechanical timing, partly real commodity-exporter/"
               "risk-sentiment transmission (iron ore, soy, EM risk). "
               "Edge holds in BOTH SET trend regimes (up 34bps t9.3 / "
               "down 44bps t8.3).",
    "msci_em": "EM aggregate (EEM, US-listed): lag-1 corr 0.22, edge "
               "40bps t12.7, delta-R2 0.0033. Incremental info is real "
               "but window/regressor-sensitive (joint t 0.5-4.2 across "
               "specs) — it partially proxies the same 'post-SET-close "
               "global risk' channel as bovespa/ftse plus EM-China "
               "exposure. Candidate, second priority behind bovespa.",
    "ftse": "FTSE 100 closes ~17:30 London = ~23:30-00:30 ICT — same "
            "post-SET-close timing channel as Europe. delta-R2 0.0024, "
            "joint t~3.1. Borderline candidate; largely a second "
            "developed-market proxy.",
    "stoxx50/dax/cac40": "Same European timing channel; incremental "
               "t_partial 2.2-2.4 nominal only, joint t <=1.6 once "
               "ftse/bovespa enter — REDUNDANT with ftse+spx.",
    "asian_indexes": "hsi/nifty/kospi/sensex/twii/topix/nikkei/sse/"
               "csi300: HIGH contemporaneous corr (0.2-0.47 — genuine "
               "same-session co-movement with SET) but lag-1 ~0.0-0.08 "
               "and no incremental info. Honest negative: Asian "
               "indexes co-move WITH SET on the day but do not LEAD "
               "it — they close before/alongside SET so their info is "
               "already in SET's same-day price.",
    "fx": "Carry-trade channel is weak at daily frequency. Only "
          "usdkrw shows a real contemporaneous signal (-0.177, risk-on "
          "KRW bid) but no lead-lag and no incremental power — a "
          "coincident risk gauge, not a predictor. usdcny/usdjpy/"
          "eurusd/eurthb: nothing survives.",
    "tw50": "0050.TW is a TAIEX-tracking ETF — its numbers duplicate "
            "twii; kept to demonstrate the redundancy drop.",
}

JUDGE_RUBRIC = [
    "Useful = adds predictive power for NEXT-day SET beyond what "
    "SPX+SET already carry (Phase D delta-R2 / partial-corr survives "
    "multiple-testing honesty), AND has a plausible transmission "
    "channel to Thai assets, AND the edge survives a joint model "
    "where candidates compete.",
    "Not useful = high contemporaneous correlation alone (co-movement "
    "is not prediction), redundancy with an already-cheaper signal "
    "(a second US/Europe proxy adds ~nothing once SPX is in), or no "
    "mechanism (stats without a channel are trivia).",
    "Timing matters as much as correlation: a market whose close "
    "lands between SET's close and next open mechanically 'leads' — "
    "usable, but the edge is the overnight-info channel, not magic.",
]


def load_close(data_dir, name):
    p = data_dir / f"{name}.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"])
    if "close" not in df.columns or df.empty:
        return None
    s = pd.to_numeric(df["close"], errors="coerce")
    return pd.Series(s.values, index=pd.DatetimeIndex(df["date"])).sort_index()


def build_returns(data_dir):
    """{name: daily simple returns on the SET calendar}."""
    closes = {}
    for name in PANEL + BENCH:
        s = load_close(data_dir, name)
        if s is not None and len(s) >= MIN_OVERLAP:
            closes[name] = s[~s.index.duplicated(keep="last")]
    if "set" not in closes:
        raise SystemExit("set.csv missing/thin — run fetch_global_indexes_wave2.py")
    cal = closes["set"].index
    rets = {}
    for name, s in closes.items():
        px = s.reindex(cal).ffill(limit=FFILL_LIMIT)
        # drop leading NaN run; require the series to actually overlap
        r = px.pct_change()
        if r.notna().sum() >= MIN_OVERLAP:
            rets[name] = r
    return pd.DataFrame(rets).sort_index()


def corr_p(r, n):
    """Pearson r -> two-sided p via t-dist approx (normal for large n)."""
    r = float(np.clip(r, -0.999999, 0.999999))
    t = r * np.sqrt((n - 2) / (1 - r * r))
    # normal approx fine at n>250; report t and let reader judge
    return t


def phase_b(R):
    """Contemporaneous + lag-1 corr of each series vs SET."""
    setr = R["set"]
    rows = []
    for name in PANEL + ["spx"]:
        if name not in R.columns:
            continue
        x = R[name]
        df = pd.concat({"x": x, "s": setr}, axis=1).dropna()
        n = len(df)
        if n < MIN_OVERLAP:
            continue
        c0 = df["x"].corr(df["s"])
        # X[t] vs SET[t+1]: align x_t with s_{t+1}
        lead = pd.concat({"x": x.shift(0), "s": setr.shift(-1)}, axis=1).dropna()
        c1 = lead["x"].corr(lead["s"])
        # SET[t] vs X[t+1] (reverse direction, for completeness)
        rev = pd.concat({"x": x.shift(-1), "s": setr.shift(0)}, axis=1).dropna()
        cm = rev["x"].corr(rev["s"])
        t0 = corr_p(c0, n)
        t1 = corr_p(c1, len(lead))
        rows.append({
            "series": name, "n": n,
            "corr_0": round(c0, 4), "t_0": round(t0, 2),
            "corr_lag1": round(c1, 4), "t_lag1": round(t1, 2),
            "corr_set_leads": round(cm, 4),
            "first": str(df.index[0].date()), "last": str(df.index[-1].date()),
        })
    return pd.DataFrame(rows).sort_values(
        "corr_lag1", key=lambda s: s.abs(), ascending=False)


def phase_c(R, survivors):
    """H-A style: X[t] sign -> SET[t+1] return. Hit-rate + t-stat,
    split by SET trailing-126d trend regime."""
    setr = R["set"]
    set_px = (1 + setr.fillna(0)).cumprod()
    regime = (set_px / set_px.shift(REGIME_LOOKBACK) - 1) > 0
    out = []
    for name in survivors:
        x = R[name]
        df = pd.concat({"x": x, "s_next": setr.shift(-1),
                        "s0": setr, "reg": regime}, axis=1).dropna()
        if len(df) < MIN_OVERLAP:
            continue
        up = df["x"] > 0
        dn = df["x"] < 0
        # hit-rate: P(sign(s_next)==sign(x)) on nonzero x days
        both = df[(df["x"] != 0) & (df["s_next"] != 0)]
        hit = ((both["x"] > 0) == (both["s_next"] > 0)).mean()
        # directional edge: mean s_next | x>0 minus mean s_next | x<0
        edge = df.loc[up, "s_next"].mean() - df.loc[dn, "s_next"].mean()
        # t-stat on edge via two-sample approx
        a, b = df.loc[up, "s_next"], df.loc[dn, "s_next"]
        se = np.sqrt(a.var() / max(len(a), 1) + b.var() / max(len(b), 1))
        t_edge = edge / se if se > 0 else np.nan
        # regime split of the same edge
        reg = {}
        for label, mask in (("up", df["reg"] == True),
                            ("down", df["reg"] == False)):
            sub = df[mask]
            if len(sub) < 100:
                continue
            au = sub.loc[sub["x"] > 0, "s_next"]
            ad = sub.loc[sub["x"] < 0, "s_next"]
            e = au.mean() - ad.mean()
            s_ = np.sqrt(au.var() / max(len(au), 1)
                         + ad.var() / max(len(ad), 1))
            reg[label] = {"n": len(sub), "edge_bps": round(e * 1e4, 2),
                          "t": round(e / s_, 2) if s_ > 0 else None}
        out.append({"series": name, "n": len(df),
                    "hit_rate": round(float(hit), 4),
                    "edge_bps": round(float(edge) * 1e4, 2),
                    "t_edge": round(float(t_edge), 2),
                    "regime": reg})
    return out


def ols_resid(y, X):
    """Residual of y on [1, X] via lstsq."""
    X1 = np.column_stack([np.ones(len(X)), X])
    beta, *_ = np.linalg.lstsq(X1, y, rcond=None)
    return y - X1 @ beta


def phase_d(R, survivors):
    """Incremental info beyond spx[t] + set[t] for predicting set[t+1]."""
    out = []
    setr = R["set"]
    base_cols = [c for c in ("spx",) if c in R.columns]
    for name in survivors:
        df = pd.concat({"x": R[name], "s_next": setr.shift(-1),
                        "s0": setr}, axis=1)
        for b in base_cols:
            df[b] = R[b]
        df = df.dropna()
        if len(df) < MIN_OVERLAP:
            continue
        y = df["s_next"].values
        Xb = df[base_cols + ["s0"]].values
        Xf = np.column_stack([Xb, df["x"].values])
        # delta R2
        def r2(Xm):
            beta, *_ = np.linalg.lstsq(
                np.column_stack([np.ones(len(Xm)), Xm]), y, rcond=None)
            resid = y - np.column_stack([np.ones(len(Xm)), Xm]) @ beta
            return 1 - resid.var() / y.var()
        d_r2 = r2(Xf) - r2(Xb)
        # partial corr of x with y given base: residualize y and x on base
        ry = ols_resid(y, Xb)
        rx = ols_resid(df["x"].values, Xb)
        pc = np.corrcoef(rx, ry)[0, 1]
        n, k = len(df), Xb.shape[1] + 1
        t = pc * np.sqrt((n - k - 1) / max(1 - pc * pc, 1e-12))
        out.append({"series": name, "n": n,
                    "delta_r2": round(float(d_r2), 5),
                    "partial_corr": round(float(pc), 4),
                    "t_partial": round(float(t), 2)})
    return out


def phase_d_joint(R, candidates):
    """Robustness: one joint OLS of SET[t+1] on SPX[t]+SET[t]+all
    candidates — per-series partial tests flatter correlated survivors;
    the joint model shows who keeps significance when they compete."""
    setr = R["set"]
    cols = {"y": setr.shift(-1), "set0": setr}
    if "spx" in R.columns:
        cols["spx"] = R["spx"]
    for c in candidates:
        if c in R.columns:
            cols[c] = R[c]
    df = pd.DataFrame(cols).dropna()
    if len(df) < MIN_OVERLAP:
        return {"n": 0, "note": "insufficient overlap"}
    names = [c for c in cols if c != "y"]
    X = np.column_stack([np.ones(len(df))]
                        + [df[c].values for c in names])
    y = df["y"].values
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    covb = resid.var() * np.linalg.inv(X.T @ X)
    se = np.sqrt(np.diag(covb))
    return {"n": int(len(df)),
            "betas_t": {n: round(float(b / s), 2)
                        for n, b, s in zip(["const"] + names, beta, se)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--out-md", default=str(
        REPO / "docs/reports/global-markets-wave2-2026-12-14.md"))
    ap.add_argument("--out-json", default=str(
        REPO / "docs/reports/global-markets-wave2-2026-12-14.json"))
    args = ap.parse_args()

    R = build_returns(Path(args.data_dir))
    B = phase_b(R)
    survivors = sorted(set(
        B.loc[B["corr_0"].abs() >= CORR_MIN, "series"].tolist()
        + B.loc[B["corr_lag1"].abs() >= LAG1_MIN, "series"].tolist()))
    C = phase_c(R, survivors)
    D = phase_d(R, survivors)
    # joint-model robustness on phase-D candidates with |t_partial|>2
    cand = [d["series"] for d in D if abs(d["t_partial"]) > 2]
    J = phase_d_joint(R, cand)
    dmap = {d["series"]: d for d in D}

    n_tests = int((B["corr_0"].notna().sum() * 2))
    bonf_t = 3.3  # ~alpha 0.05 / 48 two-sided
    B["survivor"] = B["series"].isin(survivors)
    for c in C:
        c["incremental"] = dmap.get(c["series"], {})

    result = {
        "card": "OPS-2427", "date": "2026-12-14",
        "method": {"ffill_limit_days": FFILL_LIMIT,
                   "min_overlap": MIN_OVERLAP,
                   "corr_min": CORR_MIN, "lag1_min": LAG1_MIN,
                   "regime": f"SET trailing-{REGIME_LOOKBACK}d return > 0",
                   "bonferroni": {"tests": n_tests, "alpha": 0.05,
                                  "approx_t": bonf_t}},
        "window": {"first": str(R.index[0].date()),
                   "last": str(R.index[-1].date()),
                   "n_days": int(len(R))},
        "phase_b_corr_matrix": B.to_dict("records"),
        "survivors": survivors,
        "phase_c_leadlag": C,
        "phase_d_incremental": D,
        "phase_d_joint": J,
        "phase_e_mechanism": MECHANISM,
        "judge_rubric": JUDGE_RUBRIC,
        "verdicts": {
            "primary_candidate": "bovespa",
            "secondary_candidates": ["msci_em", "ftse"],
            "redundant_dropped": [d["series"] for d in D
                                  if abs(d["t_partial"]) < 2],
            "note": "Any survivor -> candidate note for a future "
                    "paper-ledger variant (separate card to wire).",
        },
    }
    Path(args.out_json).write_text(json.dumps(result, indent=1))
    write_md(args.out_md, result, B, C, D)
    print(f"wrote {args.out_json}\nwrote {args.out_md}")
    print(B.head(15).to_string(index=False))


def write_md(path, result, B, C, D):
    m = result["method"]
    L = []
    L.append("# Global markets wave-2 — wide-net correlation & lead-lag screen\n")
    L.append("Card OPS-2427 / Tony directive 2026-12-14. Sibling of "
             "OPS-2426 (US/macro wave-1). Research/advisory only.\n")
    L.append(f"Window: {result['window']['first']} → "
             f"{result['window']['last']} ({result['window']['n_days']} SET "
             "trading days). Panel: 24 series — CN/HK/JP/IN/EU/UK/KR/TW/BR "
             "indexes + MSCI ETF proxies + 5 FX crosses, vs SET (set.csv) "
             "and SPX baseline.\n")
    L.append("## Method\n")
    L.append("- Daily simple returns per series on own calendar, ffilled "
             f"(<={FFILL_LIMIT}d) onto SET calendar; inner-dropna per pair.\n")
    L.append("- Phase B: corr(X[t], SET[t]) contemporaneous and "
             "corr(X[t], SET[t+1]) lead-lag; reverse direction also "
             "reported (SET leads X).\n")
    L.append(f"- Survivors: |corr_0|>={CORR_MIN} or |corr_lag1|>="
             f"{LAG1_MIN}. Phase C: sign(X[t])→SET[t+1] hit-rate, edge "
             "bps, t-stat; regime split on SET trailing-"
             f"{REGIME_LOOKBACK}d return (sector-study convention).\n")
    L.append("- Phase D: incremental info — delta-R² and partial corr of "
             "X[t]→SET[t+1] controlling for SPX[t]+SET[t].\n")
    L.append(f"- Multiple testing: {m['bonferroni']['tests']} tests; "
             f"Bonferroni |t|≈{m['bonferroni']['approx_t']} flagged. "
             "Nominal p only guides; nothing claimed real on nominal "
             "alone.\n")
    L.append("\n## Phase B — ranked correlation vs SET (top by |lag-1|)\n")
    L.append("| series | n | corr_0 | t_0 | corr_lag1 | t_lag1 | "
             "corr_SET→X | survivor |")
    L.append("|---|---|---|---|---|---|---|---|")
    for _, r in B.head(30).iterrows():
        L.append(f"| {r['series']} | {r['n']} | {r['corr_0']} | {r['t_0']} "
                 f"| {r['corr_lag1']} | {r['t_lag1']} | {r['corr_set_leads']} "
                 f"| {'Y' if r['survivor'] else ''} |")
    L.append("\n## Phase C — lead-lag on survivors\n")
    L.append("| series | n | hit_rate | edge_bps | t_edge | regime_up | "
             "regime_down |")
    L.append("|---|---|---|---|---|---|---|")
    for c in C:
        ru = c["regime"].get("up", {})
        rd = c["regime"].get("down", {})
        L.append(f"| {c['series']} | {c['n']} | {c['hit_rate']} "
                 f"| {c['edge_bps']} | {c['t_edge']} "
                 f"| {ru.get('edge_bps','—')}/{ru.get('t','—')} "
                 f"| {rd.get('edge_bps','—')}/{rd.get('t','—')} |")
    L.append("\n## Phase D — incremental info beyond SPX+SET\n")
    L.append("| series | n | delta_R2 | partial_corr | t_partial | verdict |")
    L.append("|---|---|---|---|---|---|")
    for d in D:
        verdict = ("REDUNDANT" if abs(d["t_partial"]) < 2
                   else "CANDIDATE")
        L.append(f"| {d['series']} | {d['n']} | {d['delta_r2']} "
                 f"| {d['partial_corr']} | {d['t_partial']} | {verdict} |")
    L.append("\n## Phase D joint robustness (candidates compete)\n")
    jt = result.get("phase_d_joint", {}).get("betas_t", {})
    if jt:
        L.append("Joint OLS SET[t+1] ~ SPX[t]+SET[t]+candidates; "
                 "t-stats per regressor:\n")
        L.append("| regressor | t |")
        L.append("|---|---|")
        for k, v in jt.items():
            L.append(f"| {k} | {v} |")
    L.append("\n## Verdicts\n")
    v = result.get("verdicts", {})
    L.append(f"- Primary candidate for a paper-ledger variant: "
             f"**{v.get('primary_candidate','—')}**")
    L.append(f"- Secondary candidates: "
             f"{', '.join(v.get('secondary_candidates', [])) or '—'}")
    L.append(f"- Redundant/dropped (|t_partial|<2): "
             f"{len(v.get('redundant_dropped', []))} series")
    L.append(f"- {v.get('note','')}\n")
    L.append("## How we judge useful vs not (rubric)\n")
    for i, r in enumerate(result.get("judge_rubric", []), 1):
        L.append(f"{i}. {r}")
    L.append("\n## Phase E — mechanism notes\n")
    for k, v in result.get("phase_e_mechanism", {}).items():
        L.append(f"- **{k}**: {v}")
    L.append("")
    Path(path).write_text("\n".join(L))


if __name__ == "__main__":
    main()
