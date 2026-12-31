#!/usr/bin/env python3
"""pairs_screen.py — Phase-A cheap screens for card
trading-pairs-hedged-groups-explore (OPS-2713). ZERO scored trials:
this script emits diagnostics only — no strategy NAV, no registry
trial increment.

Two screens on the set_pit_stocks_tr total-return panel (~20y daily,
PIT incl. delisted names):

  (a) PAIR DISCOVERY — every unordered name pair with enough overlap:
        * return correlation (daily log TR returns, pairwise-complete)
        * Engle-Granger cointegration p (statsmodels coint, trend='c')
        * spread OU half-life (AR(1) on log-price spread, kappa=-slope,
          HL=ln2/kappa trading days)
        * hedge-beta stability: OLS beta on log TR prices, split-half
          sign/magnitude consistency
        * cost hurdle: frozen z-fade bands (entry |z|>=2.0, exit
          |z|<=0.5) -> expected per-cycle capture vs round-trip cost
          at the implied cycle frequency; hurdle>1 flag
        * borrowable flag: short leg must appear in the SBL snapshot
          or SSF underlying list (same snapshots as sector-mom12-ls)
      Stats reuse: Newey-West t (clustered_edge.py convention) on
      split-half spread-mean-reversion t-stats is approximated by the
      OU kappa t-stat; BH-FDR q-values across the tested family
      (causality_screen.py convention).

  (b) SECTOR-NEUTRAL RESIDUAL MOMENTUM — strip each stock's daily
      return of its fine-sector (set_pit_sectors.csv 'sector' code)
      EW return via trailing-252d beta; rank trailing-252d cumulative
      residual momentum at each month-end; dollar-neutral top-tercile
      long / bottom-tercile short book (mark-only diagnostic). Edge
      stats: daily-collapsed spread vs 0 with Newey-West t (h-1 lag),
      split-half and SET-regime-conditioned stability, BH q over the
      tested horizon grid.

Outputs (under --out, default docs/reports/trading-strategy-eval/
pairs-screen-<date>/):
  pairs_candidates.csv    per-pair diagnostics, all gates applied
  pairs_gates.json        funnel counts + thresholds
  resid_mom_screen.json   residual-momentum book diagnostics
  resid_mom_ledger.csv    monthly LS book returns (screen evidence)
  summary.md              human-readable verdict notes (written by
                          caller/report step if needed)

Usage:
  python3 experiments/trading-strategy-eval/pairs_screen.py \
      --data experiments/gold-thb-usd-causality/data \
      --out docs/reports/trading-strategy-eval/pairs-screen-2027-01-01
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from clustered_edge import daily_collapsed_edge  # noqa: E402

TR_DIRNAME = "set_pit_stocks_tr"
SECTORS_CSV = "set_pit_sectors.csv"
SBL_FILE = ("experiments/gold-thb-usd-causality/research/"
            "set_sbl_bualuang_2026-12-04.txt")
SSF_FILE = ("experiments/gold-thb-usd-causality/research/"
            "set_ssf_kasikorn_2026-12-18.txt")

# ---- frozen screen gates (Phase-A diagnostics; NOT scored rules) ----
MIN_OVERLAP = 504          # ~2y trading days for pair stats
CORR_MIN = 0.20            # |daily log-ret corr| gate before coint
Coint_MAXLAG = 10
ADF_ALPHA = 0.05
HL_MIN_D, HL_MAX_D = 3.0, 120.0     # tradable reversion window
BETA_STAB_TOL = 0.5        # |beta2-beta1|/|beta| <= tol -> stable
Z_IN, Z_OUT = 2.0, 0.5     # frozen z-fade bands for the hurdle proxy
RT_COST_BPS = 60.0         # round-trip both-leg cost proxy (screen)
SHORT_BORROW_BPS_YR = 350  # 3.5%/yr SBL borrow on short notional
N_COINT_WORKERS = 8


def load_borrowable(root: Path) -> set[str]:
    """SBL snapshot + SSF underlying list -> borrowable ticker set."""
    out = set()
    for rel in (SBL_FILE, SSF_FILE):
        p = root / rel
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            t = line.strip()
            if t and not t.startswith("#") and " " not in t:
                out.add(t.split("|")[0].strip())
    return out


def load_tr_panel(data: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """-> (log tr_close panel, daily log-return panel), union cal."""
    d = data / TR_DIRNAME
    closes = {}
    for f in sorted(d.glob("*.csv")):
        sym = f.stem
        df = pd.read_csv(f, usecols=["date", "tr_close"],
                         parse_dates=["date"]).set_index("date")
        s = df["tr_close"].astype(float).sort_index()
        s = s[~s.index.duplicated(keep="last")]
        s = s[s > 0]
        if len(s) >= 250:
            closes[sym] = s
    px = pd.DataFrame(closes).sort_index()
    logp = np.log(px)
    ret = logp.diff()
    return logp, ret


def load_sectors(data: Path) -> dict[str, str]:
    df = pd.read_csv(data / SECTORS_CSV)
    return {r.symbol: (r.sector if isinstance(r.sector, str)
                       and r.sector != "UNKNOWN" else "UNKNOWN")
            for r in df.itertuples()}


# ---------------------------------------------------------------------------
# pair statistics
# ---------------------------------------------------------------------------

def _nw_t_stat(x: np.ndarray, lag: int = 0) -> float:
    """Newey-West t for mean(x)==0 (clustered_edge convention)."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 3:
        return float("nan")
    mean = x.mean()
    u = x - mean
    g0 = float((u * u).sum()) / n
    s2 = g0
    for l in range(1, min(lag, n - 1) + 1):
        w = 1.0 - l / (lag + 1.0)
        cov = float((u[l:] * u[:-l]).sum()) / n
        s2 += 2.0 * w * cov
    if s2 <= 0:
        return 0.0 if mean == 0 else math.copysign(float("inf"), mean)
    return float(mean / math.sqrt(s2 / n))


_LP = None  # fork-shared log-price panel for pool workers


def pair_stats(args):
    """Worker: (sym_a, sym_b) -> scalar diagnostics dict or None."""
    sym_a, sym_b = args
    lp = _LP
    try:
        y = lp[sym_a]
        x = lp[sym_b]
        both = pd.concat([y, x], axis=1, keys=["a", "b"]).dropna()
        n = len(both)
        if n < MIN_OVERLAP:
            return None
        # lp is already LOG tr_close — use directly
        la, lb = both["a"].values.astype(float), \
            both["b"].values.astype(float)
        # hedge beta: OLS la ~ a + b*lb  (spread = la - b*lb - a)
        X = np.column_stack([np.ones(n), lb])
        beta, *_ = np.linalg.lstsq(X, la, rcond=None)
        b = float(beta[1])
        spread = la - b * lb - float(beta[0])
        # OU on spread: ds_t = c + k*s_{t-1} + e  -> kappa=-k, HL=ln2/kappa
        s_lag = spread[:-1]
        ds = np.diff(spread)
        ok = np.isfinite(s_lag) & np.isfinite(ds)
        s_lag, ds = s_lag[ok], ds[ok]
        if len(s_lag) < 200 or np.std(s_lag) <= 0:
            return None
        Xo = np.column_stack([np.ones(len(s_lag)), s_lag])
        coef, *_ = np.linalg.lstsq(Xo, ds, rcond=None)
        kappa = -float(coef[1])
        hl = math.log(2) / kappa if kappa > 0 else float("nan")
        resid = ds - Xo @ coef
        dof = max(1, len(s_lag) - 2)
        s2 = float((resid ** 2).sum()) / dof
        try:
            covb = s2 * np.linalg.inv(Xo.T @ Xo)
            se_k = math.sqrt(max(covb[1, 1], 0.0))
        except np.linalg.LinAlgError:
            se_k = float("nan")
        # t-stat of kappa itself: kappa = -slope, se_kappa = se_slope
        # -> t = -slope/se. POSITIVE = significant mean reversion.
        # (2027-01-01 fix: was coef[1]/se_k which is negative for MR
        # pairs and made the kappa_sig gate select divergent pairs.)
        kappa_t = (float(-coef[1] / se_k)) if se_k and np.isfinite(
            se_k) and se_k > 0 else float("nan")
        # split-half beta stability
        h = n // 2
        b1 = float(np.polyfit(lb[:h], la[:h], 1)[0])
        b2 = float(np.polyfit(lb[h:], la[h:], 1)[0])
        beta_drift = abs(b2 - b1) / max(abs(b), 1e-9)
        # Engle-Granger cointegration on log prices (y=la on x=lb)
        try:
            from statsmodels.tsa.stattools import coint
            _, p_coint, _ = coint(la, lb, trend="c", maxlag=Coint_MAXLAG,
                                  autolag="aic")
            p_coint = float(p_coint)
        except Exception:
            p_coint = float("nan")
        # spread z stats + cost hurdle proxy
        mu, sd = float(np.mean(spread)), float(np.std(spread))
        z = (spread - mu) / sd if sd > 0 else spread * np.nan
        # expected per-cycle capture: (z_in - z_out) * sd_spread (log pts)
        cap_bps = (Z_IN - Z_OUT) * sd * 1e4 if sd > 0 else float("nan")
        # cycles/yr ~ 252 / (2*HL) round-trips at HL per leg
        cyc_yr = (252.0 / (2.0 * hl)) if np.isfinite(hl) and hl > 0 \
            else float("nan")
        gross_ann_bps = cap_bps * cyc_yr if np.isfinite(cyc_yr) else np.nan
        rt_bps = RT_COST_BPS + SHORT_BORROW_BPS_YR * (hl / 252.0) \
            if np.isfinite(hl) else float("nan")
        hurdle = (gross_ann_bps / (rt_bps * cyc_yr)) \
            if np.isfinite(gross_ann_bps) and rt_bps else float("nan")
        return {
            "sym_a": sym_a, "sym_b": sym_b, "n_overlap": int(n),
            "beta": round(b, 4), "beta_drift": round(beta_drift, 4),
            "kappa": round(kappa, 6),
            "hl_days": round(hl, 2) if np.isfinite(hl) else None,
            "kappa_t": round(kappa_t, 3)
            if np.isfinite(kappa_t) else None,
            "spread_sd": round(sd, 5),
            "coint_p": round(p_coint, 5) if np.isfinite(p_coint)
            else None,
            "cap_bps_cycle": round(cap_bps, 1)
            if np.isfinite(cap_bps) else None,
            "cyc_per_yr": round(cyc_yr, 2) if np.isfinite(cyc_yr)
            else None,
            "gross_ann_bps": round(gross_ann_bps, 0)
            if np.isfinite(gross_ann_bps) else None,
            "rt_bps": round(rt_bps, 1) if np.isfinite(rt_bps) else None,
            "hurdle": round(hurdle, 2) if np.isfinite(hurdle) else None,
            "last": str(both.index[-1].date()),
        }
    except Exception as e:  # noqa: BLE001 - worker isolation
        return {"sym_a": sym_a, "sym_b": sym_b, "error": str(e)[:160]}


def bh_qvalues(pvals):
    """Benjamini-Hochberg q-values (causality_screen convention)."""
    p = np.asarray(pvals, dtype=float)
    n = len(p)
    order = np.argsort(p)
    q = np.empty(n)
    prev = 1.0
    for rank in range(n, 0, -1):
        i = order[rank - 1]
        pv = p[i]
        if not np.isfinite(pv):
            q[i] = np.nan
            continue
        val = min(prev, pv * n / rank)
        q[i] = val
        prev = val
    return q


def screen_pairs(logp, ret, borrowable):
    """Pairwise screen. Returns (candidates_df, funnel dict)."""
    t0 = time.time()
    syms = list(logp.columns)
    # 1) pairwise-complete return correlation on the union calendar
    rc = ret.corr(min_periods=MIN_OVERLAP)
    # 2) overlap count via notna on logp (proxy: pairwise corr already
    #    gates min_periods; re-check overlap on prices)
    funnel = {"n_syms": len(syms),
              "n_pairs_total": len(syms) * (len(syms) - 1) // 2}
    # candidate extraction: |corr| >= CORR_MIN
    cands = []
    cols = list(rc.columns)
    for i, a in enumerate(cols):
        row = rc.iloc[i]
        for j in range(i + 1, len(cols)):
            b = cols[j]
            c = row.iloc[j]
            if np.isfinite(c) and abs(c) >= CORR_MIN:
                cands.append((a, b))
    funnel["corr_gate"] = len(cands)
    print(f"[pairs] corr gate -> {len(cands)} candidates "
          f"({time.time()-t0:.0f}s)", flush=True)

    # 3) heavy stats in a process pool. Fork shares the logp frame
    #    copy-on-write via the module global — tasks stay tiny.
    global _LP
    _LP = logp
    tasks = cands
    results = []
    if N_COINT_WORKERS > 1:
        import multiprocessing as mp
        # fork context REQUIRED: workers inherit the _LP panel
        # copy-on-write (py3.14 default forkserver would not).
        ctx = mp.get_context("fork")
        with ctx.Pool(N_COINT_WORKERS) as pool:
            for k, res in enumerate(pool.imap_unordered(pair_stats,
                                                        tasks,
                                                        chunksize=32)):
                results.append(res)
                if (k + 1) % 1000 == 0:
                    print(f"[pairs] {k+1}/{len(tasks)} "
                          f"({time.time()-t0:.0f}s)", flush=True)
    else:
        for k, t in enumerate(tasks):
            results.append(pair_stats(t))
            if (k + 1) % 1000 == 0:
                print(f"[pairs] {k+1}/{len(tasks)} "
                      f"({time.time()-t0:.0f}s)", flush=True)
    _LP = None

    rows, errors = [], 0
    for r in results:
        if r is None:
            continue
        if "error" in r:
            errors += 1
            continue
        r["ret_corr"] = None  # filled below
        rows.append(r)
    funnel["stats_ok"] = len(rows)
    funnel["errors"] = errors

    # ret_corr + borrowable flags
    out_rows = []
    for r in rows:
        a, b = r["sym_a"], r["sym_b"]
        rc_ab = float(rc.loc[a, b]) if a in rc.index and b in rc.columns \
            else float("nan")
        r["ret_corr"] = round(rc_ab, 4)
        r["borrowable"] = bool(
            (a in borrowable and b in borrowable))
        # strict gates
        p = r.get("coint_p")
        hl = r.get("hl_days")
        kap_t = r.get("kappa_t")
        gates = {
            "coint_pass": p is not None and np.isfinite(p)
            and p < ADF_ALPHA,
            "hl_gate": hl is not None and HL_MIN_D <= hl <= HL_MAX_D,
            "kappa_sig": kap_t is not None and kap_t > 1.96,
            "beta_stable": r.get("beta_drift") is not None
            and r["beta_drift"] <= BETA_STAB_TOL,
            "hurdle_gt1": r.get("hurdle") is not None
            and r["hurdle"] > 1.0,
        }
        r["gates"] = gates
        r["strict_pass"] = all(gates.values())
        out_rows.append(r)

    if len(out_rows) == 0:
        funnel["stats_ok"] = 0
        funnel["errors"] = errors
        print(f"[pairs] NO RESULTS (errors={errors}) — check worker "
              f"context", flush=True)
        return pd.DataFrame(), funnel, rc
    df = pd.DataFrame(out_rows).sort_values(
        ["strict_pass", "hurdle"], ascending=[False, False])
    funnel["adf_pass5"] = int(df["gates"].map(lambda g: g["coint_pass"])
                            .sum()) if len(df) else 0
    funnel["strict_pass"] = int(df["strict_pass"].sum()) if len(df) else 0
    funnel["both_borrowable"] = int(
        df.loc[df["strict_pass"], "borrowable"].sum()) if len(df) else 0
    funnel["member_alive_2025"] = int(
        ((df["last"] >= "2025-01-01") & df["strict_pass"]).sum()) \
        if len(df) else 0
    # BH q on coint p across tested family
    if len(df):
        ps = df["coint_p"].astype(float).values
        qs = bh_qvalues(np.where(np.isfinite(ps), ps, np.nan))
        df["coint_q"] = np.round(qs, 5)
    print(f"[pairs] done {time.time()-t0:.0f}s funnel={funnel}",
          flush=True)
    return df, funnel, rc


# ---------------------------------------------------------------------------
# (b) sector-neutral residual momentum screen
# ---------------------------------------------------------------------------

def residual_momentum_screen(logp, ret, sectors, borrowable):
    """Strip sector beta -> residual momentum LS book diagnostics."""
    t0 = time.time()
    px = np.exp(logp)
    # sector EW daily return per fine-sector code (member mean)
    sec_of = {s: sectors.get(s, "UNKNOWN") for s in ret.columns}
    sec_ret = {}
    for sec in sorted(set(sec_of.values())):
        mem = [s for s in ret.columns if sec_of[s] == sec]
        if len(mem) >= 2:
            sec_ret[sec] = ret[mem].mean(axis=1)
    sec_df = pd.DataFrame(sec_ret)
    # per-stock trailing-252d beta on own-sector return + residuals
    BETA_WIN = 252
    MOM_WIN = 252
    resid_cols = {}
    for s in ret.columns:
        sec = sec_of.get(s, "UNKNOWN")
        if sec == "UNKNOWN" or sec not in sec_df.columns:
            continue
        r = ret[s]
        g = sec_df[sec]
        both = pd.concat([r, g], axis=1, keys=["r", "g"]).dropna()
        if len(both) < BETA_WIN + 60:
            continue
        # expanding-then-trailing beta via rolling OLS on 252d
        beta = both["r"].rolling(BETA_WIN, min_periods=126).cov(
            both["g"]) / both["g"].rolling(BETA_WIN,
                                           min_periods=126).var()
        resid = both["r"] - beta * both["g"]
        resid_cols[s] = resid
    resid_panel = pd.DataFrame(resid_cols)
    mom = resid_panel.rolling(MOM_WIN, min_periods=126).sum()
    # month-end decision dates
    me = px.resample("ME").last().dropna(how="all").index
    me = me[(me >= px.index[0] + pd.Timedelta(days=400))]
    # forward 21d-ahead residual-market-neutral LS return per month:
    # long top-tercile mom, short bottom-tercile mom, EW, dollar-neutral
    # leg returns measured on TOTAL returns of the names (raw ret),
    # beta-stripped only for RANKING (spec: residual momentum signal).
    rets = []
    for d in me:
        # d is a calendar month-end label; decide on the last trading
        # day <= d (as-of-month-end convention)
        hist = mom.loc[:d]
        if hist.empty:
            continue
        row = hist.iloc[-1]
        valid = row.dropna()
        if len(valid) < 30:
            continue
        q_hi = valid.quantile(2 / 3)
        q_lo = valid.quantile(1 / 3)
        longs = valid[valid >= q_hi].index.tolist()
        shorts = valid[valid <= q_lo].index.tolist()
        # borrow gate on shorts (screen flag; scored version enforces)
        shorts_b = [s for s in shorts if s in borrowable]
        if not longs or not shorts_b:
            continue
        # next-month window: trading days after d until next month-end
        nxt = me[me > d]
        end = nxt[0] if len(nxt) else px.index[-1]
        fwd_days = px.index[(px.index > d) & (px.index <= end)]
        if len(fwd_days) < 5:
            continue
        # per-day LS return series for clustered stats
        daily = (ret.loc[fwd_days, longs].mean(axis=1)
                 - ret.loc[fwd_days, shorts_b].mean(axis=1))
        rets.append((d.date().isoformat(), daily))
    # pooled daily LS returns -> one obs per calendar day
    by_day = {}
    for dstr, daily in rets:
        for ts, v in daily.items():
            if np.isfinite(v):
                by_day.setdefault(ts.date().isoformat(), []).append(
                    float(v))
    day_series = pd.Series({d: float(np.mean(v))
                            for d, v in by_day.items()}).sort_index()
    # clustered_edge.daily_collapsed_edge with a zero baseline =
    # mean daily LS return + Newey-West t (h-1 lag convention)
    sig_pairs = [(d, float(v)) for d, v in day_series.items()]
    zero_base = {d: 0.0 for d in day_series.index}
    ce = daily_collapsed_edge(sig_pairs, zero_base, nw_lag=4)
    x = day_series.values
    n = len(x)
    out = {"n_months": len(rets), "n_days": n,
           "window": [rets[0][0], rets[-1][0]] if rets else None,
           "mean_daily_bp": round(float(np.mean(x)) * 1e4, 2)
           if n else None,
           "ann_pct": round(float(np.mean(x)) * 252 * 100, 2)
           if n else None,
           "nw_t": round(ce["t"], 2) if np.isfinite(ce["t"]) else None,
           "edge_bp": round(ce["edge"] * 1e4, 2)
           if np.isfinite(ce["edge"]) else None,
           "p": ce["p"],
           "sharpe_daily": round(float(np.mean(x) / np.std(x)
                                       * math.sqrt(252)), 2)
           if n > 2 and np.std(x) > 0 else None,
           }
    # split-half stability on monthly LS sums
    mo = []
    for dstr, daily in rets:
        v = daily.values
        v = v[np.isfinite(v)]
        if len(v):
            mo.append(float(v.sum()))
    mo = np.array(mo)
    if len(mo) >= 24:
        h = len(mo) // 2
        out["split_half_mean_bp_mo"] = [
            round(float(mo[:h].mean()) * 1e4, 1),
            round(float(mo[h:].mean()) * 1e4, 1)]
        out["pos_months"] = int((mo > 0).sum())
        out["n_months_scored"] = int(len(mo))
    # IC: spearman of mom score vs next-21d raw return (per month-end)
    ics = []
    for d in me[::3]:  # every 3rd month-end for speed
        try:
            hist = mom.loc[:d]
            if hist.empty:
                continue
            row = hist.iloc[-1]
        except Exception:
            continue
        valid = row.dropna()
        if len(valid) < 30:
            continue
        nxt = me[me > d]
        end = nxt[0] if len(nxt) else px.index[-1]
        fwd = px.loc[(px.index > d) & (px.index <= end)]
        if len(fwd) < 5:
            continue
        fwd_ret = (fwd.iloc[-1] / fwd.iloc[0] - 1)
        both = pd.concat([valid.rename("mom"),
                          fwd_ret.rename("fwd")], axis=1).dropna()
        if len(both) < 30:
            continue
        ic = both["mom"].rank().corr(both["fwd"].rank())
        if np.isfinite(ic):
            ics.append((d.date().isoformat(), float(ic)))
    if ics:
        iv = np.array([c[1] for c in ics])
        out["ic_mean"] = round(float(iv.mean()), 4)
        out["ic_nw_t"] = round(_nw_t_stat(iv, lag=2), 2)
        out["ic_n"] = len(iv)
    out["elapsed_s"] = round(time.time() - t0, 1)
    print(f"[resid-mom] {out}", flush=True)
    return out, rets, resid_panel, mom


# ---------------------------------------------------------------------------

def main() -> int:
    global CORR_MIN, MIN_OVERLAP, N_COINT_WORKERS
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(
        ROOT / "experiments" / "gold-thb-usd-causality" / "data"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--corr-min", type=float, default=CORR_MIN)
    ap.add_argument("--min-overlap", type=int, default=MIN_OVERLAP)
    ap.add_argument("--workers", type=int, default=N_COINT_WORKERS)
    ap.add_argument("--skip-pairs", action="store_true")
    ap.add_argument("--skip-resid", action="store_true")
    a = ap.parse_args()

    CORR_MIN, MIN_OVERLAP, N_COINT_WORKERS = (a.corr_min, a.min_overlap,
                                            a.workers)
    data = Path(a.data)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    borrowable = load_borrowable(ROOT)
    print(f"borrowable names: {len(borrowable)}", flush=True)

    print("loading TR panel ...", flush=True)
    t0 = time.time()
    logp, ret = load_tr_panel(data)
    print(f"panel {logp.shape} in {time.time()-t0:.0f}s "
          f"({logp.index[0].date()}..{logp.index[-1].date()})",
          flush=True)
    sectors = load_sectors(data)

    funnel_all = {}
    if not a.skip_pairs:
        df, funnel, rc = screen_pairs(logp, ret, borrowable)
        funnel_all["pairs"] = funnel
        if len(df):
            df.to_csv(out / "pairs_candidates.csv", index=False)
            strict = df[df["strict_pass"]]
            strict.to_csv(out / "pairs_strict.csv", index=False)
            # top pairs by hurdle among strict+borrowable, preferring
            # pairs whose overlap reaches the recent era
            recent = strict[strict["last"] >= "2024-01-01"]
            pool = recent if len(recent) else strict
            top = pool[pool["borrowable"] == True] \
                .nlargest(50, "hurdle") if len(pool) else pool
            top.to_csv(out / "pairs_top50.csv", index=False)
        with open(out / "pairs_gates.json", "w") as f:
            json.dump({"funnel": funnel,
                       "gates": {"min_overlap": MIN_OVERLAP,
                                 "corr_min": CORR_MIN,
                                 "coint_alpha": ADF_ALPHA,
                                 "hl_range": [HL_MIN_D, HL_MAX_D],
                                 "beta_stab_tol": BETA_STAB_TOL,
                                 "z_bands": [Z_IN, Z_OUT],
                                 "rt_cost_bps": RT_COST_BPS,
                                 "borrow_bps_yr": SHORT_BORROW_BPS_YR},
                       "n_borrowable": len(borrowable)},
                      f, indent=1)
    if not a.skip_resid:
        rinfo, rets, rp, mom = residual_momentum_screen(
            logp, ret, sectors, borrowable)
        with open(out / "resid_mom_screen.json", "w") as f:
            json.dump(rinfo, f, indent=1)
        rows = []
        for dstr, daily in rets:
            for ts, v in daily.items():
                if np.isfinite(v):
                    rows.append({"date": ts.date().isoformat(),
                                 "ls_ret": float(v)})
        pd.DataFrame(rows).to_csv(out / "resid_mom_ledger.csv",
                                  index=False)
    print("wrote", out, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
