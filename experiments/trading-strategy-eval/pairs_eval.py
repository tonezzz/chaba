#!/usr/bin/env python3
"""pairs_eval.py — scored variants for card
trading-pairs-hedged-groups-explore (OPS-2713): PHASE B frozen rules
+ PHASE C contract scoring + PHASE D oracle bound.

Frozen rules (registered in strategy-registry.json BEFORE scoring —
entries set-pairs-zfade / set-resid-mom-ls):

  ROSTER (monthly, PIT): at each month-end decision date every
  unordered pair of set_pit_stocks_tr names is gated on a trailing
  756-observation window ending at the decision date:
    common obs >= 504, |ret corr| >= 0.20,
    ADF(spread, maxlag=1) p < 0.05  (spread = logP_a - beta*logP_b -
    alpha, OLS hedge on the same window),
    OU kappa > 0, half-life in [3,60] trading days, kappa t > 1.96,
    hedge-beta split-half drift <= 0.5,
    hurdle proxy > 1 at the frozen z-bands,
    both names borrowable (SBL snapshot U SSF list) and both live
    (print within 45d).
  Rank survivors by kappa t desc; top N_PAIRS eligible. Spread params
  (beta, alpha, mu, sd) frozen for the month.

  POSITIONS (daily, mark-only, close-to-close; decisions at day-t
  close earn from t+1):
    z = (spread - mu)/sd on frozen params.
    Enter when z_in <= |z| <= z_stop; z > 0 -> short spread (short a,
    long beta*b), z < 0 -> long spread. Exit |z| <= z_out, |z| >=
    z_stop while held, age > max_hold bars, roster drop, or member
    stale >45d (delist/suspension -> close at last common print).
    Sizing: per-pair gross notional = pair_frac*equity at entry,
    leg weights kf = pair_frac/(1+|beta|) on a, -beta*kf on b
    (signed; beta<0 flips both legs short — borrow fee applies to
    every negative-share leg). Idle book = cash.

  COSTS: cost_model_v2 per-side bps on EVERY leg trade (both legs);
  borrow 3.5%/yr per calendar day on outstanding short share
  notional. Sensitivities: --cost-mode flat (15bps/side),
  --cost-scale 2.0.

  HEDGE: OLS beta on LOG TOTAL-RETURN prices (tr_close) — frozen vs
  price-return hedge (TR is the economically correct basis).

Scoring: daily NAV metrics; purged/embargoed walk-forward over the
small frozen grid z_in{1.5,2.0,2.5} x n_pairs{5,10} via
walkforward_purged.py -> stitched OOS + DSR (deflated_sharpe.py,
n_trials = grid size); oracle bound = hindsight-best eligible pair
per month (Phase D); NAV tape for stress_replay.py.

Usage:
  python3 experiments/trading-strategy-eval/pairs_eval.py \
      --data experiments/gold-thb-usd-causality/data \
      --cost-panel data/cost-model-v2/cost_panel.pkl \
      --out docs/reports/trading-strategy-eval/pairs-eval-2027-01-01
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pairs_screen as ps  # noqa: E402

# ---- frozen rules (must match strategy-registry.json) ----
ROSTER_WIN = 756
ROSTER_MIN_OBS = 504
CORR_MIN = 0.20
ADF_ALPHA = 0.05
HL_MIN_D, HL_MAX_D = 3.0, 60.0
KAPPA_T_MIN = 1.96
BETA_DRIFT_MAX = 0.5
HURDLE_MIN = 1.0
Z_IN, Z_OUT, Z_STOP = 2.0, 0.5, 3.5
MAX_HOLD = 63
LIVENESS_D = 45
BORROW_ANN = 0.035
PAIR_FRAC = 0.10
N_PAIRS = 10
ROSTER_TOPK = 15           # superset for the WF n_pairs grid
EVAL_START = "2007-01-01"
_FLAT_BPS = 15.0


# ---------------------------------------------------------------------------
# fast per-symbol arrays for window extraction
# ---------------------------------------------------------------------------

def sym_arrays(logp):
    """sym -> (dates64 sorted, logp values aligned)."""
    out = {}
    for s in logp.columns:
        ser = logp[s].dropna()
        if len(ser) < 250:
            continue
        out[s] = (ser.index.values.astype("datetime64[ns]"),
                  ser.values.astype(float))
    return out


_SA = None      # sym_arrays, fork-shared
_PAIRLIST = None
_BORROW = None
_ROSTER_WIN = ROSTER_WIN
_ROSTER_MIN = ROSTER_MIN_OBS


def _pair_diag(la, lb):
    """Trailing-window diagnostics on aligned LOG prices (numpy)."""
    n = len(la)
    if n < _ROSTER_MIN:
        return None
    ra, rb = np.diff(la), np.diff(lb)
    sa, sb = np.std(ra), np.std(rb)
    if sa <= 0 or sb <= 0:
        return None
    corr = float(np.corrcoef(ra, rb)[0, 1])
    if not np.isfinite(corr) or abs(corr) < CORR_MIN:
        return None
    X = np.column_stack([np.ones(n), lb])
    coef, *_ = np.linalg.lstsq(X, la, rcond=None)
    b = float(coef[1])
    alpha = float(coef[0])
    spread = la - b * lb - alpha
    h = n // 2
    b1 = float(np.polyfit(lb[:h], la[:h], 1)[0])
    b2 = float(np.polyfit(lb[h:], la[h:], 1)[0])
    beta_drift = abs(b2 - b1) / max(abs(b), 1e-9)
    s_lag, ds = spread[:-1], np.diff(spread)
    ok = np.isfinite(s_lag) & np.isfinite(ds)
    s_lag, ds = s_lag[ok], ds[ok]
    if len(s_lag) < 200 or np.std(s_lag) <= 0:
        return None
    Xo = np.column_stack([np.ones(len(s_lag)), s_lag])
    oc, *_ = np.linalg.lstsq(Xo, ds, rcond=None)
    kappa = -float(oc[1])
    hl = math.log(2) / kappa if kappa > 0 else float("nan")
    resid = ds - Xo @ oc
    dof = max(1, len(s_lag) - 2)
    s2 = float((resid ** 2).sum()) / dof
    try:
        covb = s2 * np.linalg.inv(Xo.T @ Xo)
        se_k = math.sqrt(max(covb[1, 1], 0.0))
    except np.linalg.LinAlgError:
        se_k = float("nan")
    kappa_t = float(oc[1] / se_k) if se_k and np.isfinite(se_k) \
        and se_k > 0 else float("nan")
    try:
        from statsmodels.tsa.stattools import adfuller
        adf_p = float(adfuller(spread, regression="c", maxlag=1,
                               autolag=None)[1])
    except Exception:
        adf_p = float("nan")
    sd = float(np.std(spread))
    cap_bps = (Z_IN - Z_OUT) * sd * 1e4 if sd > 0 else float("nan")
    rt_bps = ps.RT_COST_BPS + ps.SHORT_BORROW_BPS_YR * (
        hl / 252.0 if np.isfinite(hl) else 60.0)
    hurdle = cap_bps / rt_bps if np.isfinite(cap_bps) \
        and np.isfinite(rt_bps) and rt_bps > 0 else float("nan")
    gates = {
        "adf": np.isfinite(adf_p) and adf_p < ADF_ALPHA,
        "hl": np.isfinite(hl) and HL_MIN_D <= hl <= HL_MAX_D,
        "kappa": kappa > 0 and np.isfinite(kappa_t)
        and kappa_t > KAPPA_T_MIN,
        "beta_stable": beta_drift <= BETA_DRIFT_MAX,
        "hurdle": np.isfinite(hurdle) and hurdle > HURDLE_MIN,
    }
    if not all(gates.values()):
        return None
    mu = float(np.mean(spread))
    return {"beta": b, "alpha": alpha, "mu": mu, "sd": sd,
            "kappa_t": kappa_t, "hl": hl, "adf_p": adf_p,
            "hurdle": hurdle, "corr": corr}


def _roster_month(args):
    """Worker: one month-end -> eligible pair list (topk sliced later)."""
    d64, d_lag, topk = args
    sa = _SA
    rows = []
    for a, b in _PAIRLIST:
        if a not in _BORROW or b not in _BORROW:
            continue
        da, va = sa[a]
        db, vb = sa[b]
        # liveness: last print within LIVENESS_D days of decision
        if (pd.Timestamp(d64).date()
                - pd.Timestamp(da[-1]).date()).days > LIVENESS_D or \
                (pd.Timestamp(d64).date()
                 - pd.Timestamp(db[-1]).date()).days > LIVENESS_D:
            continue
        ia = int(np.searchsorted(da, d64, side="right"))
        ib = int(np.searchsorted(db, d64, side="right"))
        if ia < _ROSTER_MIN or ib < _ROSTER_MIN:
            continue
        sa_w = slice(max(0, ia - _ROSTER_WIN), ia)
        sb_w = slice(max(0, ib - _ROSTER_WIN), ib)
        ta, tb = da[sa_w], db[sb_w]
        va_w, vb_w = va[sa_w], vb[sb_w]
        # common dates
        ci, cj = np.intersect1d(ta, tb, return_indices=True)
        # intersect1d returns sorted unique of ta with indices into
        # ta and tb — but we need (ta_idx, tb_idx) pairs; use
        # searchsorted on tb instead for exact pairing
        if len(ci) < _ROSTER_MIN:
            continue
        # map: positions in ta-window and tb-window for each common d
        pos_a = np.searchsorted(ta, ci)
        pos_b = np.searchsorted(tb, ci)
        la = va_w[pos_a]
        lb = vb_w[pos_b]
        dg = _pair_diag(la, lb)
        if dg is None:
            continue
        rows.append({"sym_a": a, "sym_b": b, **dg})
    rows.sort(key=lambda r: -(r["kappa_t"]
                              if np.isfinite(r["kappa_t"]) else -9))
    return d64, rows[:topk]


def build_rosters(logp, month_ends, borrowable, topk=ROSTER_TOPK,
                  workers=8):
    """PIT monthly rosters via fork pool over month-ends."""
    global _SA, _PAIRLIST, _BORROW
    t0 = time.time()
    _SA = sym_arrays(logp)
    syms = sorted(_SA)
    # pair universe: pairs whose FULL-history common dates >= MIN_OBS
    _PAIRLIST = []
    for i, a in enumerate(syms):
        da, _ = _SA[a]
        for b in syms[i + 1:]:
            db, _ = _SA[b]
            # quick overlap via searchsorted count
            lo = max(da[0], db[0])
            hi = min(da[-1], db[-1])
            if hi < lo:
                continue
            na = np.searchsorted(da, hi, "right") - \
                np.searchsorted(da, lo, "left")
            nb = np.searchsorted(db, hi, "right") - \
                np.searchsorted(db, lo, "left")
            # both must have >= MIN_OBS prints inside the overlap
            # era — cheap approximation: use min(na,nb)
            if min(na, nb) >= _ROSTER_MIN:
                _PAIRLIST.append((a, b))
    _BORROW = borrowable
    print(f"[roster] {len(_PAIRLIST)} pair universe, "
          f"{len(month_ends)} month-ends", flush=True)

    tasks = [(np.datetime64(d).astype("datetime64[ns]"), None, topk)
             for d in month_ends]
    rosters = {}
    if workers > 1:
        import multiprocessing as mp
        ctx = mp.get_context("fork")
        with ctx.Pool(workers) as pool:
            for k, (d64, rows) in enumerate(
                    pool.imap_unordered(_roster_month, tasks,
                                        chunksize=4)):
                rosters[pd.Timestamp(d64)] = rows
                if (k + 1) % 24 == 0:
                    print(f"[roster] {k+1}/{len(tasks)} "
                          f"({time.time()-t0:.0f}s)", flush=True)
    else:
        for t in tasks:
            d64, rows = _roster_month(t)
            rosters[pd.Timestamp(d64)] = rows
    rosters = dict(sorted(rosters.items()))
    print(f"[roster] done {time.time()-t0:.0f}s", flush=True)
    return rosters


# ---------------------------------------------------------------------------
# daily book simulation
# ---------------------------------------------------------------------------

def _px_lookup(logp):
    """-> (px DataFrame, per-sym (dates64, pxvals) for last-print)."""
    px = np.exp(logp)
    lut = {}
    for s in px.columns:
        ser = px[s].dropna()
        lut[s] = (ser.index.values.astype("datetime64[ns]"),
                  ser.values.astype(float))
    return px, lut


def simulate_pairs(px, lut, rosters, month_ends, trading_days,
                    cost_panel, cost_mode="v2", cost_scale=1.0,
                    borrow_ann=BORROW_ANN, z_in=Z_IN, z_out=Z_OUT,
                    z_stop=Z_STOP, max_hold=MAX_HOLD,
                    n_pairs=N_PAIRS, pair_frac=PAIR_FRAC,
                    start=None, end=None):
    """Corrected daily sim (single implementation — simulate_pairs
    above is superseded; kept name for clarity of diff)."""
    t0 = time.time()
    cp = cost_panel if cost_mode == "v2" else None
    cp_idx = cp.index.values.astype("datetime64[ns]") if cp is not None \
        else None
    cp_cols = set(cp.columns) if cp is not None else set()
    cp_med = cp.median(axis=1) if cp is not None else None

    def cost_frac(sym, day64, notional):
        if cost_mode == "flat":
            return abs(notional) * _FLAT_BPS / 1e4
        if cp is not None and sym in cp_cols:
            i = int(np.searchsorted(cp_idx, day64, "right")) - 1
            if i >= 0:
                v = cp.iloc[i][sym]
                if np.isfinite(v):
                    return abs(notional) * float(v) / 1e4 * cost_scale
        if cp_med is not None:
            j = int(np.searchsorted(cp_idx, day64, "right")) - 1
            if j >= 0:
                v = float(cp_med.iloc[j])
                if np.isfinite(v):
                    return abs(notional) * v / 1e4 * cost_scale
        return abs(notional) * 30.0 / 1e4 * cost_scale

    me_keys = sorted(rosters.keys())
    me64 = np.array([np.datetime64(d) for d in me_keys])
    day_roster = {}
    for day in trading_days:
        i = bisect.bisect_right(me64, np.datetime64(day)) - 1
        day_roster[day] = rosters[me_keys[i]][:n_pairs] if i >= 0 else []

    def last_px(sym, day64):
        d, v = lut[sym]
        i = int(np.searchsorted(d, day64, "right")) - 1
        return (float(v[i]), d[i]) if i >= 0 else (np.nan,
                                                 np.datetime64("NaT"))

    days64 = np.array([np.datetime64(d) for d in trading_days])
    cash = 1.0
    positions = {}
    ledger = []
    nav_rows = []
    stats = {"n_entries": 0, "n_exits": 0, "cost_total": 0.0,
             "borrow_total": 0.0, "turnover_total": 0.0,
             "delist_closes": 0, "roster_drops": 0,
             "z_out": 0, "z_stop": 0, "time_stop": 0,
             "pair_open_max": 0}
    prev_day64 = None

    def do_close(pos, day, day64, reason):
        nonlocal cash
        pa, _ = last_px(pos["sym_a"], day64)
        pb, _ = last_px(pos["sym_b"], day64)
        if not (np.isfinite(pa) and np.isfinite(pb)):
            pa = pos.get("_pa", pa)
            pb = pos.get("_pb", pb)
        mv = pos["q_a"] * pa + pos["q_b"] * pb
        cash += mv
        c = cost_frac(pos["sym_a"], day64, abs(pos["q_a"] * pa)) + \
            cost_frac(pos["sym_b"], day64, abs(pos["q_b"] * pb))
        cash -= c
        stats["cost_total"] += c
        stats["turnover_total"] += abs(pos["q_a"] * pa) + \
            abs(pos["q_b"] * pb)
        stats["n_exits"] += 1
        stats[reason] = stats.get(reason, 0) + 1
        ledger.append({"day": str(day.date()), "event": "exit",
                       "key": f"{pos['sym_a']}|{pos['sym_b']}",
                       "reason": reason, "mv": round(mv, 6),
                       "cost": round(c, 6)})

    for day in trading_days:
        if start and day < pd.Timestamp(start):
            continue
        if end and day > pd.Timestamp(end):
            break
        day64 = np.datetime64(day)
        cal_gap = 1.0 if prev_day64 is None else max(
            1.0, float((day64 - prev_day64)
                       / np.timedelta64(1, "D")))

        pos_val = 0.0
        borrow = 0.0
        for pos in positions.values():
            pa, da = last_px(pos["sym_a"], day64)
            pb, db = last_px(pos["sym_b"], day64)
            if np.isfinite(pa) and np.isfinite(pb):
                pos_val += pos["q_a"] * pa + pos["q_b"] * pb
                if pos["q_a"] < 0:
                    borrow += abs(pos["q_a"] * pa) * borrow_ann \
                        / 365.0 * cal_gap
                if pos["q_b"] < 0:
                    borrow += abs(pos["q_b"] * pb) * borrow_ann \
                        / 365.0 * cal_gap
        cash -= borrow
        stats["borrow_total"] += borrow
        equity = cash + pos_val

        roster_today = {(p["sym_a"], p["sym_b"])
                        for p in day_roster[day]}

        for key, pos in list(positions.items()):
            a, b = pos["sym_a"], pos["sym_b"]
            pa, da = last_px(a, day64)
            pb, db = last_px(b, day64)
            stale = (not np.isfinite(pa)) or (not np.isfinite(pb)) \
                or float((day64 - da) / np.timedelta64(1, "D")) \
                > LIVENESS_D \
                or float((day64 - db) / np.timedelta64(1, "D")) \
                > LIVENESS_D
            if stale:
                pos["_pa"], pos["_pb"] = pa, pb
                do_close(pos, day, day64, "delist")
                stats["delist_closes"] += 1
                del positions[key]
                continue
            if (a, b) not in roster_today:
                pos["_pa"], pos["_pb"] = pa, pb
                do_close(pos, day, day64, "roster_drop")
                stats["roster_drops"] += 1
                del positions[key]
                continue
            spread_now = math.log(pa) - pos["beta"] * math.log(pb) \
                - pos["alpha"]
            z_now = (spread_now - pos["mu"]) / pos["sd"] \
                if pos["sd"] > 0 else 0.0
            i0 = int(np.searchsorted(days64, np.datetime64(
                pos["entry_day"])))
            i1 = int(np.searchsorted(days64, day64))
            age_bars = i1 - i0
            if abs(z_now) <= z_out:
                pos["_pa"], pos["_pb"] = pa, pb
                do_close(pos, day, day64, "z_out")
                del positions[key]
            elif abs(z_now) >= z_stop:
                pos["_pa"], pos["_pb"] = pa, pb
                do_close(pos, day, day64, "z_stop")
                del positions[key]
            elif age_bars > max_hold:
                pos["_pa"], pos["_pb"] = pa, pb
                do_close(pos, day, day64, "time_stop")
                del positions[key]

        for p in day_roster[day]:
            key = f"{p['sym_a']}|{p['sym_b']}"
            if key in positions:
                continue
            a, b = p["sym_a"], p["sym_b"]
            da, va = lut[a]
            db, vb = lut[b]
            ia = int(np.searchsorted(da, day64))
            ib = int(np.searchsorted(db, day64))
            if ia >= len(da) or ib >= len(db) or da[ia] != day64 \
                    or db[ib] != day64:
                continue
            pa, pb = float(va[ia]), float(vb[ib])
            if pa <= 0 or pb <= 0:
                continue
            spread_now = math.log(pa) - p["beta"] * math.log(pb) \
                - p["alpha"]
            z_now = (spread_now - p["mu"]) / p["sd"] \
                if p["sd"] > 0 else 0.0
            if not (z_in <= abs(z_now) <= z_stop):
                continue
            sgn = -1.0 if z_now > 0 else 1.0
            kf = pair_frac / (1.0 + abs(p["beta"]))
            na = sgn * kf * equity
            nb = -sgn * p["beta"] * kf * equity
            q_a, q_b = na / pa, nb / pb
            c = cost_frac(a, day64, abs(na)) + \
                cost_frac(b, day64, abs(nb))
            cash -= (na + nb) + c
            stats["cost_total"] += c
            stats["turnover_total"] += abs(na) + abs(nb)
            stats["n_entries"] += 1
            positions[key] = {"q_a": q_a, "q_b": q_b, "sym_a": a,
                              "sym_b": b, "entry_day": day,
                              "beta": p["beta"], "alpha": p["alpha"],
                              "mu": p["mu"], "sd": p["sd"],
                              "notional_a": na, "notional_b": nb}
            ledger.append({"day": str(day.date()), "event": "entry",
                           "key": key, "z": round(z_now, 3),
                           "sym_a": a, "sym_b": b,
                           "notional": round(pair_frac * equity, 4),
                           "cost": round(c, 6)})
        stats["pair_open_max"] = max(stats["pair_open_max"],
                                     len(positions))

        pos_val = 0.0
        for pos in positions.values():
            pa, _ = last_px(pos["sym_a"], day64)
            pb, _ = last_px(pos["sym_b"], day64)
            if np.isfinite(pa) and np.isfinite(pb):
                pos_val += pos["q_a"] * pa + pos["q_b"] * pb
        equity = cash + pos_val
        nav_rows.append({"date": day, "equity": equity,
                         "n_pos": len(positions)})
        prev_day64 = day64

    nav = pd.DataFrame(nav_rows).set_index("date")["equity"]
    stats["elapsed_s"] = round(time.time() - t0, 1)
    return nav, pd.DataFrame(ledger), stats


# ---------------------------------------------------------------------------
# metrics + oracle bound
# ---------------------------------------------------------------------------

def nav_metrics(nav, bench=None):
    r = nav.pct_change().dropna()
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    tot = float(nav.iloc[-1] / nav.iloc[0] - 1)
    cagr = (nav.iloc[-1] / nav.iloc[0]) ** (1 / yrs) - 1 if yrs > 0 \
        else float("nan")
    vol = float(r.std() * math.sqrt(252))
    sharpe = float(r.mean() / r.std() * math.sqrt(252)) \
        if len(r) > 2 and r.std() > 0 else float("nan")
    dd = float((nav / nav.cummax() - 1).min())
    out = {"total_ret_pct": round(tot * 100, 2),
           "cagr_pct": round(cagr * 100, 2),
           "ann_vol_pct": round(vol * 100, 2),
           "sharpe": round(sharpe, 3),
           "maxdd_pct": round(dd * 100, 2),
           "n_days": int(len(r)),
           "window": [str(nav.index[0].date()),
                      str(nav.index[-1].date())]}
    if bench is not None:
        b = bench.reindex(nav.index).ffill().dropna()
        bb = b.loc[nav.index[0]:nav.index[-1]]
        if len(bb) > 1:
            bt = float(bb.iloc[-1] / bb.iloc[0] - 1)
            out["bench_total_ret_pct"] = round(bt * 100, 2)
            out["excess_pp"] = round(tot * 100 - bt * 100, 2)
    return out


def oracle_bound(rosters, px, lut, month_ends, trading_days,
                 z_in=Z_IN, z_out=Z_OUT, z_stop=Z_STOP,
                 pair_frac=PAIR_FRAC, n_pairs=N_PAIRS):
    """Phase D: hindsight-best eligible pair per month.

    For each month, every roster pair's spread z is replayed on the
    month's trading days; the best achievable single z-fade trade
    (best entry index i with |z_i| in [z_in, z_stop], fade direction,
    exit at first j>i with |z_j| <= z_out else month-end) sets the
    month's return at pair_frac gross notional. Oracle NAV =
    compounded best-month returns — the headroom ceiling. Costs are
    NOT charged (upper bound by construction).
    """
    t0 = time.time()
    eq = 1.0
    rows = []
    me_keys = sorted(rosters.keys())
    day_list = [pd.Timestamp(d) for d in trading_days]
    day64s = np.array([np.datetime64(d) for d in day_list])

    def pair_z_path(p, lo64, hi64):
        a, b = p["sym_a"], p["sym_b"]
        da, va = lut[a]
        db, vb = lut[b]
        ia0 = int(np.searchsorted(da, lo64))
        ia1 = int(np.searchsorted(da, hi64, "right"))
        ib0 = int(np.searchsorted(db, lo64))
        ib1 = int(np.searchsorted(db, hi64, "right"))
        if ia1 - ia0 < 3 or ib1 - ib0 < 3:
            return None
        ta, tb = da[ia0:ia1], db[ib0:ib1]
        va_w, vb_w = va[ia0:ia1], vb[ib0:ib1]
        # common dates: ta is sorted; mask + searchsorted on tb
        mask_a = np.isin(ta, tb)
        if mask_a.sum() < 3:
            return None
        cdates = ta[mask_a]
        pos_b = np.searchsorted(tb, cdates)
        la = va_w[mask_a]
        lb = vb_w[pos_b]
        if len(la) < 3:
            return None
        spread = la - p["beta"] * lb - p["alpha"]
        z = (spread - p["mu"]) / p["sd"] if p["sd"] > 0 else spread
        return z

    for mi, md in enumerate(me_keys):
        nxt = me_keys[mi + 1] if mi + 1 < len(me_keys) else None
        i0 = int(np.searchsorted(day64s, np.datetime64(md), "right"))
        i1 = int(np.searchsorted(day64s, np.datetime64(nxt), "right")) \
            if nxt is not None else len(day64s)
        mdays = day_list[i0:i1]
        if len(mdays) < 3:
            continue
        lo64 = np.datetime64(mdays[0])
        hi64 = np.datetime64(mdays[-1])
        best = None  # (capture, pair)
        for p in rosters[md][:n_pairs]:
            z = pair_z_path(p, lo64, hi64)
            if z is None or len(z) < 3:
                continue
            # best single fade trade with hindsight over entry idx
            best_cap = -1e9
            for i in range(len(z)):
                zi = z[i]
                if abs(zi) < z_in or abs(zi) > z_stop:
                    continue
                sgn = -1.0 if zi > 0 else 1.0
                for j in range(i + 1, len(z)):
                    zj = z[j]
                    if abs(zj) <= z_out or j == len(z) - 1:
                        cap = sgn * (zj - zi) * p["sd"]
                        if cap > best_cap:
                            best_cap = cap
                        break
            if best is None or best_cap > best[0]:
                best = (best_cap, p)
        if best is not None and best[0] > 0:
            # capture is in log-spread points ~ simple return on the
            # hedged spread; gross notional pair_frac of equity
            r_m = pair_frac * best[0]
            eq *= 1 + r_m
            rows.append({"month_end": str(pd.Timestamp(md).date()),
                         "best_pair": f"{best[1]['sym_a']}|"
                                     f"{best[1]['sym_b']}",
                         "capture": round(best[0], 5),
                         "month_ret": round(r_m, 6),
                         "eq": round(eq, 4)})
    out = pd.DataFrame(rows)
    stats = {"n_months": len(rows),
             "total_ret_pct": round((eq - 1) * 100, 2) if len(rows)
             else None,
             "note": "hindsight-best roster pair per month, no costs",
             "elapsed_s": round(time.time() - t0, 1)}
    return out, stats


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(
        ROOT / "experiments" / "gold-thb-usd-causality" / "data"))
    ap.add_argument("--cost-panel", default=str(
        ROOT / "data" / "cost-model-v2" / "cost_panel.pkl"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default=EVAL_START)
    ap.add_argument("--end", default=None)
    ap.add_argument("--z-in", type=float, default=Z_IN)
    ap.add_argument("--z-out", type=float, default=Z_OUT)
    ap.add_argument("--z-stop", type=float, default=Z_STOP)
    ap.add_argument("--n-pairs", type=int, default=N_PAIRS)
    ap.add_argument("--max-hold", type=int, default=MAX_HOLD)
    ap.add_argument("--cost-mode", choices=["v2", "flat"],
                    default="v2")
    ap.add_argument("--cost-scale", type=float, default=1.0)
    ap.add_argument("--borrow-ann", type=float, default=BORROW_ANN)
    ap.add_argument("--rosters", default=None)
    ap.add_argument("--skip-sim", action="store_true")
    ap.add_argument("--oracle", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    data = Path(a.data)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    print("loading panels ...", flush=True)
    t0 = time.time()
    logp, ret = ps.load_tr_panel(data)
    px, lut = _px_lookup(logp)
    print(f"panel {logp.shape} {time.time()-t0:.0f}s", flush=True)
    borrowable = ps.load_borrowable(ROOT)

    all_days = px.index[(px.index >= pd.Timestamp(a.start))]
    if a.end:
        all_days = all_days[all_days <= pd.Timestamp(a.end)]
    trading_days = list(all_days)
    me_labels = list(pd.date_range(all_days[0], all_days[-1],
                                   freq="ME"))

    if a.rosters and Path(a.rosters).exists():
        rosters = pd.read_pickle(a.rosters)
        print(f"rosters loaded: {len(rosters)}", flush=True)
    else:
        rosters = build_rosters(logp, me_labels, borrowable,
                                topk=ROSTER_TOPK, workers=a.workers)
        pd.to_pickle(rosters, out / "rosters.pkl")
        rs = [{"month_end": str(d.date()), "n": len(v),
               "top": [{k: (round(p[k], 4) if isinstance(p[k], float)
                            else p[k])
                        for k in ("sym_a", "sym_b", "kappa_t", "hl",
                                  "adf_p", "hurdle", "corr", "beta")
                        if k in p} for p in v[:5]]}
              for d, v in rosters.items()]
        with open(out / "rosters_summary.json", "w") as f:
            json.dump(rs, f, indent=1, default=str)

    if a.skip_sim:
        print("rosters built; sim skipped", flush=True)
        return 0

    cost_panel = pd.read_pickle(a.cost_panel) \
        if a.cost_mode == "v2" else None
    nav, ledger, stats = simulate_pairs2(
        px, lut, rosters, me_labels, trading_days, cost_panel,
        cost_mode=a.cost_mode, cost_scale=a.cost_scale,
        borrow_ann=a.borrow_ann, z_in=a.z_in, z_out=a.z_out,
        z_stop=a.z_stop, max_hold=a.max_hold, n_pairs=a.n_pairs,
        pair_frac=PAIR_FRAC, start=a.start, end=a.end)

    nav.to_csv(out / f"nav_pairs_zfade_z{a.z_in}_n{a.n_pairs}.csv",
               header=["equity"])
    if len(ledger):
        ledger.to_csv(out / f"ledger_pairs_zfade_z{a.z_in}_n{a.n_pairs}"
                            ".csv", index=False)

    bench = None
    set_csv = data / "set.csv"
    if set_csv.exists():
        b = pd.read_csv(set_csv, parse_dates=["date"]) \
            .set_index("date")["close"].astype(float)
        bench = b
    metrics = nav_metrics(nav, bench)
    metrics["sim_stats"] = stats
    metrics["rules"] = {"z_in": a.z_in, "z_out": a.z_out,
                        "z_stop": a.z_stop, "max_hold": a.max_hold,
                        "n_pairs": a.n_pairs, "pair_frac": PAIR_FRAC,
                        "cost_mode": a.cost_mode,
                        "cost_scale": a.cost_scale,
                        "borrow_ann": a.borrow_ann,
                        "roster_win": ROSTER_WIN,
                        "hedge": "OLS log-TR beta"}
    tag = f"z{a.z_in}_n{a.n_pairs}_{a.cost_mode}x{a.cost_scale}"
    with open(out / f"metrics_pairs_{tag}.json", "w") as f:
        json.dump(metrics, f, indent=1, default=str)
    print(json.dumps(metrics, indent=1, default=str)[:4000],
          flush=True)

    if a.oracle:
        oc, os_ = oracle_bound(rosters, px, lut, me_labels,
                               trading_days, z_in=a.z_in,
                               z_out=a.z_out, z_stop=a.z_stop,
                               pair_frac=PAIR_FRAC)
        oc.to_csv(out / "oracle_pairs_monthly.csv", index=False)
        with open(out / "oracle_pairs.json", "w") as f:
            json.dump(os_, f, indent=1)
        print("oracle:", os_, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
