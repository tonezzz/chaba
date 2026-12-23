#!/usr/bin/env python3
"""Hurst regime gate evaluation — card hurst-regime-detector (OPS-2476).

Consumes the per-date H series written by hurst.py
(data/hurst/hurst_<asset>_w<window>.csv) plus:

  sector-mom12 : the ungated monthly ledger produced by
      live/set_sector_paper.py --tag sector-mom12-ungated
      (copied to data/paper-ungated/). The gated reference ledger from
      tony-dell ~/set-eval/paper is used to VALIDATE the ex-post gate
      reconstruction (regime6m must reproduce eq ~4.58).
  mai-dual-mom : docs/reports/trading-strategy-eval/
      ledger_mai-dual-momentum.csv (daily pos/px/eq).

Gate semantics: the gate is evaluated at the same timestamp the
strategy's own signal uses (month-end close for sector-mom12, daily
close for MAI) and only uses H computed on returns through that date —
no lookahead. Costs follow each engine's convention (0.15%/side).

Outputs hurst-regime-<date>.{json,md} under --out (default
docs/reports/trading-strategy-eval).

Run:
    uv run --no-project --with pandas --with numpy \
        python experiments/trading-strategy-eval/hurst_eval.py \
        --hurst-dir experiments/trading-strategy-eval/data/hurst \
        --window 126
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
COST = 0.0015


# ---------------------------------------------------------------- metrics

def perf_stats(eq: pd.Series, periods_per_year: float) -> dict:
    """Metrics on an equity curve that starts at 1.0 (initial capital
    booked the day before the first observation)."""
    eq = pd.concat([pd.Series([1.0],
                              index=[eq.index[0] - pd.Timedelta(days=1)]),
                    eq])
    r = eq.pct_change().dropna()
    if len(r) < 2:
        return {}
    total = float(eq.iloc[-1] - 1.0)
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = float(eq.iloc[-1] ** (1 / yrs) - 1) if yrs > 0 else np.nan
    sharpe = float(r.mean() / r.std() * np.sqrt(periods_per_year)) \
        if r.std() > 0 else np.nan
    dd = (eq / eq.cummax() - 1).min()
    return {"total_ret_pct": round(total * 100, 2),
            "cagr_pct": round(cagr * 100, 2),
            "sharpe": round(sharpe, 3),
            "maxdd_pct": round(float(dd) * 100, 2)}


def spell_stats(regime: pd.Series) -> dict:
    """Regime spell lengths + transition frequency for a label series."""
    s = regime.dropna()
    if s.empty:
        return {}
    changes = (s != s.shift()).cumsum()
    spells = s.groupby(changes).agg(["first", "size"])
    sizes = spells["size"]
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    return {
        "n_spells": int(len(sizes)),
        "mean_spell_days": round(float(sizes.mean()), 1),
        "median_spell_days": float(sizes.median()),
        "transitions_per_year": round(float(len(sizes) - 1) / yrs, 2)
        if yrs > 0 else None,
        "pct_time": {k: round(float(v) * 100, 1)
                     for k, v in s.value_counts(normalize=True).items()},
    }


# ---------------------------------------------------------------- loaders

def load_hurst(hdir: Path, asset: str, window: int) -> pd.DataFrame:
    f = hdir / f"hurst_{asset}_w{window}.csv"
    if not f.exists():
        return pd.DataFrame()
    df = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
    return df


def h_at(h: pd.DataFrame, when: pd.Timestamp, col: str = "h_dfa",
         extra_lag_days: int = 0) -> float:
    """H value at `when` using the last valid observation on/before
    `when - extra_lag_days` (extra_lag simulates staler labels)."""
    cutoff = when - pd.Timedelta(days=extra_lag_days)
    sub = h.loc[:cutoff, col].dropna()
    return float(sub.iloc[-1]) if len(sub) else np.nan


# ------------------------------------------------------- sector-mom12 gate

def sector_gate_equity(rows: list[dict], gate: dict,
                       hcol_map: dict | None = None) -> pd.Series:
    """Ex-post gated equity from the UNGATED monthly ledger.

    gate: {date_str: bool invest}. Reconstruction rule (validated
    against the gated reference ledger): consecutive invested months
    pay the ledger's group-churn turnover; flat<->invested transitions
    pay COST*1.0; flat months earn 0.
    """
    eq = 1.0
    prev_inv = False
    out = []
    dates = []
    for r in rows:
        invest = bool(gate.get(r["date"], False))
        if invest and prev_inv:
            to = float(r["turnover"])
        elif invest != prev_inv:
            to = 1.0
        else:
            to = 0.0
        eq *= 1 - COST * to
        if invest:
            eq *= 1 + float(r["port_ret_mo"])
        out.append(eq)
        dates.append(pd.Timestamp(r["date"]))
        prev_inv = invest
    return pd.Series(out, index=pd.DatetimeIndex(dates), name="eq")


def sector_eval(hdir: Path, window: int, ungated_csv: Path,
                gated_ref_csv: Path | None) -> dict:
    ung = pd.read_csv(ungated_csv)
    hset = load_hurst(hdir, "set", window)
    hset50 = load_hurst(hdir, "set50", window)
    hset100 = load_hurst(hdir, "set100", window)

    rows = ung.to_dict("records")
    dates = pd.DatetimeIndex(pd.to_datetime(ung["date"]))

    def mk_gate(fn):
        return {str(d.date()): bool(fn(d)) for d in dates}

    # precompute H lookups per row date
    h_dfa = {str(d.date()): h_at(hset, d) for d in dates}
    h_dfa50 = {str(d.date()): h_at(hset50, d) for d in dates}
    h_dfa100 = {str(d.date()): h_at(hset100, d) for d in dates}
    regime_up = dict(zip(ung["date"], ung["regime_up"]))

    gates = {
        "ungated": mk_gate(lambda d: True),
        "regime6m_ref": mk_gate(lambda d: regime_up[str(d.date())] == 1),
        "h>0.55": mk_gate(lambda d: h_dfa[str(d.date())] > 0.55),
        "h>=0.45": mk_gate(lambda d: h_dfa[str(d.date())] >= 0.45),
        "h>0.50": mk_gate(lambda d: h_dfa[str(d.date())] > 0.50),
        "h>0.55_set50": mk_gate(lambda d: h_dfa50[str(d.date())] > 0.55),
        "h>0.55_set100": mk_gate(lambda d: h_dfa100[str(d.date())] > 0.55),
        "regime6m AND h>0.50": mk_gate(
            lambda d: regime_up[str(d.date())] == 1
            and h_dfa[str(d.date())] > 0.50),
        "regime6m OR h>0.55": mk_gate(
            lambda d: regime_up[str(d.date())] == 1
            or h_dfa[str(d.date())] > 0.55),
    }

    results = {}
    eqs = {}
    for name, gate in gates.items():
        eq = sector_gate_equity(rows, gate)
        eqs[name] = eq
        st = perf_stats(eq, periods_per_year=12)
        st["invested_months"] = int(sum(gate.values()))
        st["exposure_pct"] = round(100 * st["invested_months"] / len(rows), 1)
        results[name] = st

    # validation: reconstructed regime6m vs reference gated ledger eq
    validation = None
    if gated_ref_csv and gated_ref_csv.exists():
        ref = pd.read_csv(gated_ref_csv)
        ref_eq = pd.Series(ref["eq"].values,
                           index=pd.DatetimeIndex(pd.to_datetime(ref["date"])))
        mine = eqs["regime6m_ref"].reindex(ref_eq.index)
        # align on common dates
        common = mine.index.intersection(ref_eq.index)
        if len(common):
            diff = float((mine.loc[common] / ref_eq.loc[common] - 1).abs().max())
            validation = {"max_abs_eq_rel_diff": round(diff, 6),
                          "ref_final_eq": float(ref_eq.iloc[-1]),
                          "mine_final_eq": float(mine.iloc[-1])}

    return {"window": window, "gates": results, "validation": validation,
            "n_months": len(rows)}


# ------------------------------------------------------------- MAI dual-mom

def mai_eval(hdir: Path, window: int,
             ledger_csv: Path) -> dict:
    led = pd.read_csv(ledger_csv, parse_dates=["date"]).set_index("date")
    px = led["px"].astype(float)
    base_pos = (led["pos"] == "LONG")

    h_mai = load_hurst(hdir, "mai", window)
    h_fx = load_hurst(hdir, "usd_thb", window)
    h_xau = load_hurst(hdir, "xau_usd", window)

    dates = led.index

    def rebuild(pos: pd.Series) -> pd.Series:
        """Rebuild equity under position series `pos` (bool per date,
        entered at that date's close). Costs 0.15%/side on flips."""
        eq = 1.0
        out = []
        p_prev = False
        pxv = px.to_numpy()
        for i, d in enumerate(dates):
            p = bool(pos.iloc[i])
            if i > 0:
                mkt = pxv[i] / pxv[i - 1] - 1 if pxv[i - 1] else 0.0
                earn = mkt if p_prev else 0.0
            else:
                earn = 0.0
            cost = COST if p != p_prev else 0.0
            eq *= 1 + earn - cost
            out.append(eq)
            p_prev = p
        return pd.Series(out, index=dates)

    # sanity: rebuild with base pos reproduces ledger eq?
    base_eq = rebuild(base_pos)
    ref_eq = led["eq"].astype(float)
    common = base_eq.index.intersection(ref_eq.index)
    recon_err = float((base_eq.loc[common] / ref_eq.loc[common]
                       - 1).abs().max())

    variants = {}
    # gate lookups at each date (h_dfa primary, h_rs secondary)
    def g_mai(thr, col="h_dfa", cmp=">"):
        s = pd.Series({d: h_at(h_mai, d, col) for d in dates}, index=dates)
        return (s > thr) if cmp == ">" else (s >= thr)

    def g_xau(thr, col="h_dfa"):
        s = pd.Series({d: h_at(h_xau, d, col) for d in dates}, index=dates)
        return s > thr

    nan_ok = lambda s: s.fillna(False)

    s_fx = pd.Series({d: h_at(h_fx, d) for d in dates}, index=dates)
    gate_series = {
        "base_no_gate": pd.Series(True, index=dates),
        "h_mai>0.55": nan_ok(g_mai(0.55)),
        "h_mai>=0.45": nan_ok(g_mai(0.45, cmp=">=")),
        "h_mai>0.50": nan_ok(g_mai(0.50)),
        "h_mai>0.55_w_rs": nan_ok(g_mai(0.55, col="h_rs")),
        "h_fx>0.55": nan_ok(s_fx > 0.55),
        "h_xau>0.55": nan_ok(g_xau(0.55)),
        "h_mai>0.55 AND h_fx<=0.55": nan_ok(g_mai(0.55)) & nan_ok(
            s_fx <= 0.55),
        "pure_h_mai>0.55": nan_ok(g_mai(0.55)),  # position = gate alone
    }

    results = {}
    eqs = {}
    for name, gate in gate_series.items():
        pos = base_pos & gate if name != "pure_h_mai>0.55" \
            else gate
        eq = rebuild(pos)
        eqs[name] = eq
        st = perf_stats(eq, periods_per_year=252)
        st["exposure_pct"] = round(100 * float(pos.mean()), 1)
        st["n_entries"] = int((pos & ~pos.shift(fill_value=False)).sum())
        results[name] = st

    # latency: extra lag on the h_mai>=0.45 overlay — the gate reads the
    # H label as of (date - lag), simulating a staler regime estimate
    lag_rows = {}
    h_mai_dfa = h_mai["h_dfa"].dropna()
    for lag in (0, 5, 10, 21, 42, 63):
        g = {}
        for d in dates:
            cutoff = d - pd.Timedelta(days=lag)
            sub = h_mai_dfa.loc[:cutoff]
            g[d] = bool(len(sub) and sub.iloc[-1] >= 0.45)
        g = pd.Series(g)
        pos_l = base_pos & g
        eq = rebuild(pos_l)
        lag_rows[f"lag_{lag}d"] = perf_stats(eq, periods_per_year=252)
        lag_rows[f"lag_{lag}d"]["exposure_pct"] = round(
            100 * float(pos_l.mean()), 1)

    return {"window": window, "recon_max_rel_err": recon_err,
            "gates": results, "lag_decay": lag_rows,
            "ledger_eq_final": float(ref_eq.iloc[-1])}


# ------------------------------------------------------------- descriptive

def describe(hdir: Path, window: int, assets: list[str]) -> dict:
    out = {}
    for a in assets:
        h = load_hurst(hdir, a, window)
        if h.empty:
            continue
        v = h.dropna(subset=["h_dfa"])
        agree = (v["regime_dfa"] == v["regime_rs"]).mean() \
            if len(v) else np.nan
        # h_dfa vs h_rs correlation on valid rows
        both = v.dropna(subset=["h_rs", "h_dfa"])
        corr = float(both["h_dfa"].corr(both["h_rs"])) if len(both) > 10 \
            else np.nan
        out[a] = {
            "n_valid": int(len(v)),
            "span": [str(v.index[0].date()), str(v.index[-1].date())],
            "h_dfa": {k: round(float(v["h_dfa"].describe()[k]), 3)
                      for k in ("mean", "std", "min", "25%", "50%", "75%",
                                "max")},
            "h_rs_mean": round(float(v["h_rs"].mean()), 3),
            "regime_dfa_pct_time": spell_stats(v["regime_dfa"])["pct_time"],
            "regime_dfa_spells": spell_stats(v["regime_dfa"]),
            "method_agreement": round(float(agree), 3),
            "h_dfa_vs_h_rs_corr": round(corr, 3),
            "label_persistence": label_persistence(v["regime_dfa"]),
        }
    return out


def label_persistence(regime: pd.Series) -> dict:
    """Fraction of days where the regime label k days ago equals the
    current label — how long a label stays valid (latency check)."""
    s = regime.dropna()
    out = {}
    for k in (1, 5, 21, 63):
        if len(s) > k + 10:
            out[f"same_as_{k}d_ago_pct"] = round(
                float((s.values[k:] == s.values[:-k]).mean() * 100), 1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hurst-dir",
                    default=str(ROOT / "data" / "hurst"))
    ap.add_argument("--window", type=int, default=126)
    ap.add_argument("--assets", nargs="+",
                    default=["xau_usd", "usd_thb", "set", "set50",
                             "set100", "mai"])
    ap.add_argument("--ungated-ledger",
                    default=str(ROOT / "data" / "paper-ungated" /
                                "ledger_sector_sector-mom12-ungated_mom12.csv"))
    ap.add_argument("--gated-ref",
                    default=str(ROOT / "data" /
                                "ledger_sector_sector-mom12_mom12_regime6m.csv"))
    ap.add_argument("--mai-ledger",
                    default=str(REPO / "docs" / "reports" /
                                "trading-strategy-eval" /
                                "ledger_mai-dual-momentum.csv"))
    ap.add_argument("--out",
                    default=str(REPO / "docs" / "reports" /
                                "trading-strategy-eval"))
    a = ap.parse_args()

    hdir = Path(a.hurst_dir)
    result = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "window": a.window,
        "descriptive": describe(hdir, a.window, a.assets),
        "sector_mom12": sector_eval(hdir, a.window,
                                    Path(a.ungated_ledger),
                                    Path(a.gated_ref)),
        "mai_dual_mom": mai_eval(hdir, a.window, Path(a.mai_ledger)),
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tag = f"hurst-regime-w{a.window}-{pd.Timestamp.now():%Y-%m-%d}"
    (out / f"{tag}.json").write_text(json.dumps(result, indent=1))
    print(json.dumps({"wrote": str(out / f"{tag}.json"),
                      "sector_validation":
                      result["sector_mom12"]["validation"],
                      "mai_recon_err":
                      result["mai_dual_mom"]["recon_max_rel_err"]},
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
