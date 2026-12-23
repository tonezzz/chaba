#!/usr/bin/env python3
"""SET daily-gainer v2 — KILL-OR-PROMOTE test — card OPS-2638
(dead-cat-gainer-reversion-v2-borrow-cove-41b3bd).

Follow-up to set_daily_gainer_eval.py (OPS-2601, report
set-daily-gainer-2026-12-15.md). The day-1 continuation/short-dead-cat
LS showed net Sharpe ~1.75-2.97 in up-regimes but on tiny baskets, with
borrow feasibility, entry timing and the SET uptick rule unmodeled.
This script runs the four pre-registered realism tests:

  1. BORROW COVERAGE — dead-cat events (mom6<=0 gainers, up-regime)
     intersected with SET100 PIT membership at the event date and with
     a broker SBL allowable list (Bualuang snapshot 2026-12-04 — TTB
     Wealth's site was unreachable; Bualuang publishes the same class
     of broker borrow list. NOT point-in-time: today's list applied to
     all history — upper bound on borrowability).
  2. ENTRY TIMING — day-1 spread under (a) signal-close entry,
     (b) next-day open entry with the SET zero-plus-tick constraint
     (short orders must be >= last traded price = prior close; a gap
     below prior close fills only if price trades back up to it),
     (c) next-day first-hour VWAP from set_intraday 5m bars where
     coverage exists (2026-11-16 -> 2026-12-17 only, ~106 symbols).
  3. UPTICK RULE — SET rule: if a stock's close drops >=10% vs the
     prior business day, NEXT-day shorts must be priced strictly above
     last traded price. Flagged per entry-day convention; +pen_bps
     charged on flagged short entries; spread reported with/without.
     (The card-literal flag — signal-day close >=10% below prior close
     — is vacuous for >=+3% gainers; count reported for the record.)
  4. POOLED BASKET — >=+3% events (superset of >=+5%) filtered by
     signal-day volume > 2x trailing-20d median volume; daily LS sim
     re-run under realistic entry/borrow/uptick variants; basket-size
     distribution + net Sharpe reported.

Kill criteria (pre-registered on the card): promote to paper-ledger
candidate ONLY IF borrow coverage >=50% AND net Sharpe >=1.0 survives
entry-at-open AND uptick penalty. Otherwise registry -> reject.

Usage (worktree with staged data/, same as v1):
  .venv/bin/python research/set_daily_gainer_v2.py \
      --from 2007-01-01 --out ../../docs/reports
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_constituents as sc          # noqa: E402
import set_daily_gainer_eval as g      # noqa: E402  (v1 module reuse)
import set_sector_rotation as ssr      # noqa: E402

COST = g.COST
MOM6_LB = g.MOM6_LB
PEN_BPS = 50.0          # flat extra cost on strict-uptick-flagged shorts
VOL_SURGE_X = 2.0       # signal-day volume > X * trailing-20d median
VOL_MED_WIN = 20
UPTICK_DROP = -0.10     # close-to-close ret <= -10% -> uptick next day

SBL_FILE = ROOT / "research" / "set_sbl_bualuang_2026-12-04.txt"
# one header comment documenting provenance is prepended to the token
# file below at write time; parser skips '#' lines and accepts any
# alphanumeric token containing >=1 ASCII letter (Thai tickers may
# contain digits, e.g. COM7; DR01/foreign underlyings simply never
# match a price-panel column).
INTRA_SUB = "set_intraday"


# ---------------------------------------------------------------- data --

def load_ohlcv_panels(data, stocks_sub, want, cal):
    """Open/High/Volume panels reindexed to the SET calendar (NaN where
    the name did not trade that day — NO ffill, unlike the close panel)."""
    O, H, V = {}, {}, {}
    for f in sorted((data / stocks_sub).glob("*.csv")):
        t = f.stem
        if t in ssr.IDX or t not in want:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        if df.empty:
            continue
        O[t] = df["open"].astype(float)
        H[t] = df["high"].astype(float)
        V[t] = df["volume"].astype(float)
    return (pd.DataFrame(O).reindex(cal),
            pd.DataFrame(H).reindex(cal),
            pd.DataFrame(V).reindex(cal))


def pit_index_mask(cal, pit_csv, index, columns):
    """Boolean DataFrame (cal x columns): PIT membership in `index`.

    Symbols without any interval for `index` are all-False; columns
    absent from the CSV are also all-False."""
    by = {}
    for r in sc.load_pit(pit_csv):
        if r["index"] != index:
            continue
        by.setdefault(r["symbol"], []).append(
            (r["valid_from"], r["valid_to"]))
    cols = {}
    for sym in columns:
        m = pd.Series(False, index=cal)
        for a, b in by.get(sym, []):
            m = m | ((cal >= pd.Timestamp(a))
                     & (cal <= pd.Timestamp(b)))
        cols[sym] = m
    return pd.DataFrame(cols, index=cal).astype(bool)


def load_sbl_symbols(path):
    """Parse the Bualuang SBL token dump -> candidate symbol set.

    Accepts alphanumeric tokens with >=1 ASCII letter (Thai tickers may
    contain digits, e.g. COM7); DR01/foreign underlyings and junk
    tokens never match a price-panel column, so over-inclusion is
    harmless — membership is intersected with P.columns downstream."""
    syms = set()
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        tok = line.split()[0].strip(".,;:()")
        if (1 <= len(tok) <= 12
                and all(c.isascii() and c.isalnum() for c in tok)
                and any(c.isascii() and c.isalpha() for c in tok)):
            syms.add(tok)
    return syms


# ------------------------------------------------------- entry returns --

def build_entry_returns(P, O, H, R, live_both):
    """Day-indexed h=1 return matrices + rule flags (cal x stocks).

    Entry on day d (signal was close of d-1), exit at close d.

    ret_close : close(d-1) -> close(d), live-masked (v1 convention)
    ret_open  : open(d) -> close(d), live-masked (long-leg open entry)
    ret_zp    : zero-plus-compliant SHORT open entry on day d:
                  O[d] >= P[d-1]                -> fill at O[d]
                  O[d] <  P[d-1], H[d]>=P[d-1]  -> fill at P[d-1]
                  O[d] <  P[d-1], H[d]< P[d-1]  -> unfilled -> NaN
                (live-masked; unfilled also NaN)
    unfilled  : gapped below prior close and never traded back up
    flag_up   : strict-uptick rule for a SHORT entered on day d:
                stock close-to-close ret on d-1 <= -10%
    flag_lit  : card-literal flag R[d] <= -10% (signal-day reading —
                vacuous for >=+3% gainers; reported for the record)
    """
    Pprev = P.shift(1)
    ret_open = (P / O - 1).where(O.notna() & (O > 0))
    gapped_below = (O < Pprev)
    reached_prev = (H >= Pprev)
    unfilled = (gapped_below & ~reached_prev).fillna(False)
    entry_px = O.where(~(gapped_below & reached_prev.fillna(False)),
                       Pprev)
    ret_zp = (P / entry_px - 1).where(
        O.notna() & Pprev.notna() & (entry_px > 0) & ~unfilled)
    Rprev = R.shift(1)
    return {
        "ret_close": R.where(live_both),
        "ret_open": ret_open.where(live_both),
        "ret_zp": ret_zp.where(live_both),
        "unfilled": unfilled,
        "flag_up": (Rprev <= UPTICK_DROP).fillna(False),
        "flag_lit": (R <= UPTICK_DROP).fillna(False),
    }


# ---------------------------------------------------------------- sim --

def ls_sim_h1(E_long, E_short, ret_long, ret_short, regime_up,
              cost=COST, borrow=None, flag_day=None, pen_bps=PEN_BPS):
    """1-day-hold daily LS sim; signal at close of d-1, entry day d.

    E_* are signal-day (cal x stocks) boolean event masks; ret_* are
    day-indexed return matrices for entry day d (see
    build_entry_returns). regime_up gates on the prior close (same
    convention as v1: day-d P&L gated by regime at d-1).
    borrow: optional signal-day boolean mask ANDed into E_short.
    flag_day + pen_bps: strict-uptick penalty charged once per newly
    opened flagged short position on its entry day.
    """
    EL = E_long.shift(1, fill_value=False)
    ES = E_short.shift(1, fill_value=False)
    if borrow is not None:
        ES = ES & borrow.shift(1, fill_value=False)
    reg_prev = regime_up.shift(1).fillna(False)

    def leg(O, ret, flag=None):
        O = O & ret.notna()          # only filled, live positions
        n_open = O.sum(axis=1)
        prev = O.shift(1, fill_value=False)
        entries = (O & ~prev).sum(axis=1)
        exits = (prev & ~O).sum(axis=1)
        with np.errstate(invalid="ignore"):
            daily = ret.where(O).mean(axis=1)
        denom = np.maximum(
            np.maximum(n_open.shift(1).fillna(0), n_open), 1)
        to = (entries + exits) / denom
        pen = ((flag & O & ~prev).sum(axis=1) / denom) \
            if flag is not None else pd.Series(0.0, index=O.index)
        return daily, to, n_open, pen

    rl, tol, nl, _ = leg(EL & reg_prev.values[:, None], ret_long)
    rs, tos, ns, ps = leg(OS_safe(ES, reg_prev), ret_short,
                           flag=flag_day)
    gross = rl - rs
    net = gross - cost * (tol + tos) - (pen_bps / 1e4) * ps
    out = {}
    for tag, s in (("gross", gross), ("net", net)):
        s = s.dropna()
        if len(s) < 60:
            out[tag] = {"n_days": int(len(s))}
            continue
        eq = (1 + s.fillna(0)).cumprod()
        dd = (eq / eq.cummax() - 1).min()
        out[tag] = {
            "n_days": int(len(s)),
            "mean_bp_day": round(float(s.mean()) * 1e4, 2),
            "ann_pct": round(float(s.mean() * 252) * 100, 2),
            "sharpe": round(float(s.mean() / s.std() * np.sqrt(252)), 2)
            if s.std() else None,
            "hit_rate": round(float((s > 0).mean()), 3),
            "maxdd_pct": round(float(dd) * 100, 2),
        }
    for nm, n in (("long", nl), ("short", ns)):
        q = n.quantile([0.1, 0.5, 0.9])
        out[f"basket_{nm}"] = {
            "mean": round(float(n.mean()), 2),
            "p10": round(float(q.loc[0.1]), 2),
            "median": round(float(q.loc[0.5]), 2),
            "p90": round(float(q.loc[0.9]), 2),
            "pct_zero_days": round(float((n == 0).mean()), 3),
        }
    return out


def OS_safe(ES, reg_prev):
    return ES & reg_prev.values[:, None]


# ------------------------------------------------------------- stats --

def spread_by_entry(ev_long, ev_short, entries, pen_bps=PEN_BPS):
    """Day-1 spread stats per entry variant for one event definition.

    ev_long / ev_short: signal-day boolean masks (caller applies the
    up-regime restriction). entries: dict from build_entry_returns;
    day-indexed returns/flags are shifted back one day to the signal
    index. Spread = EW mean(long ret) - EW mean(short ret).
    """
    out = {}
    r_by = {"close": entries["ret_close"],
            "open": entries["ret_open"],
            "zp": entries["ret_zp"]}
    # uptick flag aligned to each variant's ENTRY day:
    #   close entry executes in day t's ATC -> rule = flag_up[t]
    #   open/zp entry executes on day t+1    -> rule = flag_up[t+1]
    # flag_up is day-indexed (flag_up[d] = strict-uptick for shorts on d)
    fl_by = {"close": entries["flag_up"],
             "open": entries["flag_up"].shift(-1),
             "zp": entries["flag_up"].shift(-1)}
    fl_lit = entries["flag_lit"]             # signal-day literal flag
    for name, rd in r_by.items():
        r = rd.shift(-1)                     # day t+1 return at signal t
        fl_up = fl_by[name]
        rv = {}
        for leg_name, ev in (("long", ev_long),
                             ("short", ev_short)):
            mask = ev.values
            v = r.values[mask]
            v = v[np.isfinite(v)]
            fv = fl_up.values[mask]
            fv = fv[np.isfinite(r.values[mask])]
            rv[leg_name] = (v, fv)
        lv, lf = rv["long"]
        sv, sf = rv["short"]
        n_l, n_s = len(lv), len(sv)
        if not (n_l and n_s):
            out[name] = {"n_long": n_l, "n_short": n_s}
            continue
        spread = float(np.mean(lv) - np.mean(sv))
        flag_rate = float(np.mean(sf)) if len(sf) else 0.0
        lit = fl_lit.values[ev_short.values]
        lit = lit[np.isfinite(r.values[ev_short.values])]
        lit_rate = float(np.mean(lit)) if len(lit) else 0.0
        out[name] = {
            "n_long": n_l, "n_short": n_s,
            "spread_pct": round(spread * 100, 3),
            "spread_net_2xCOST_pct": round((spread - 2 * COST) * 100, 3),
            "uptick_entryday_flag_rate": round(flag_rate, 4),
            "uptick_pen_spread_pct": round(
                (spread - (pen_bps / 1e4) * flag_rate) * 100, 3),
            "literal_signalday_flag_rate": round(lit_rate, 4),
        }
    return out


# ------------------------------------------------------------- VWAP --

def first_hour_vwap(symbol, target_date, intra_dir):
    """VWAP of the first hour (ICT 10:00-10:55 bars) of `target_date`
    for `symbol` from set_intraday 5m bars; None if uncovered."""
    f = intra_dir / f"{symbol.lower()}_bk_5m.csv"
    if not f.exists():
        return None
    df = pd.read_csv(f)
    if df.empty:
        return None
    ts = pd.to_datetime(df["ts"], unit="s", utc=True) \
        + pd.Timedelta(hours=7)          # ICT
    d = ts.dt.date
    tod = ts.dt.hour * 60 + ts.dt.minute
    m = (d == target_date) & (tod >= 10 * 60) & (tod < 11 * 60)
    sub = df[m]
    if len(sub) < 3:
        return None
    tp = (sub["high"] + sub["low"] + sub["close"]) / 3.0
    vol = sub["volume"].astype(float)
    if vol.sum() <= 0:
        return float(tp.mean())
    return float((tp * vol).sum() / vol.sum())


def intra_windows(intra_dir):
    """symbol -> (min_date, max_date) covered by 5m bars (one pass over
    the ts column only)."""
    out = {}
    for f in intra_dir.glob("*_bk_5m.csv"):
        sym = f.name.split("_bk_5m")[0].upper()
        ts = pd.read_csv(f, usecols=["ts"])["ts"]
        d = (pd.to_datetime(ts, unit="s", utc=True)
             + pd.Timedelta(hours=7)).dt.date
        out[sym] = (min(d), max(d))
    return out


def vwap_entry_spreads(ev_long, ev_short, P, cal, intra_dir, windows,
                       pen_bps=PEN_BPS):
    """Day-1 spread with next-day first-hour VWAP entry (small sample).

    Only events whose t+1 date lies inside that symbol's intraday
    coverage window are evaluated. pct_vwap_below_prevclose counts
    entries where the VWAP print is below the signal close — i.e.
    zero-plus-constrained for a compliant short.
    """
    prev_close = P.shift(1)
    covered = {"long": [], "short": []}
    for leg_name, ev in (("long", ev_long), ("short", ev_short)):
        pos = np.argwhere(ev.values)
        for t, i in pos:
            if t + 1 >= len(cal):
                continue
            sym = P.columns[i]
            win = windows.get(sym)
            if win is None:
                continue
            d1 = cal[t + 1].date()
            if not (win[0] <= d1 <= win[1]):
                continue
            vw = first_hour_vwap(sym, d1, intra_dir)
            if vw is None or not np.isfinite(vw) or vw <= 0:
                continue
            close1 = P.iat[t + 1, i]
            if not np.isfinite(close1):
                continue
            pc = prev_close.iat[t, i]
            covered[leg_name].append(
                (close1 / vw - 1.0,
                 bool(np.isfinite(pc)) and vw < pc))
    out = {}
    for leg_name in ("long", "short"):
        vals = covered[leg_name]
        if vals:
            rets = np.array([v[0] for v in vals])
            out[leg_name] = {
                "n": len(vals),
                "mean_pct": round(float(rets.mean()) * 100, 3),
                "pct_vwap_below_prevclose": round(
                    float(np.mean([v[1] for v in vals])) * 100, 1),
            }
        else:
            out[leg_name] = {"n": 0}
    if covered["long"] and covered["short"]:
        lv = np.array([v[0] for v in covered["long"]])
        sv = np.array([v[0] for v in covered["short"]])
        spread = float(lv.mean() - sv.mean())
        out["spread_pct"] = round(spread * 100, 3)
        out["spread_net_2xCOST_pct"] = round(
            (spread - 2 * COST) * 100, 3)
    return out


# ---------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--out", default="/tmp/set-daily-gainer-v2")
    ap.add_argument("--sbl", default=str(SBL_FILE))
    ap.add_argument("--pen-bps", type=float, default=PEN_BPS)
    a = ap.parse_args()
    data = Path(a.data)
    pen_bps = a.pen_bps

    sectors = {}
    sdf = pd.read_csv(data / a.sectors)
    for _, r in sdf.iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"],
                                "name": r.get("name", "")}

    uni = ssr.load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    P, L, bench, cal = ssr.load_prices(data, a.stocks, want)
    cal = cal[cal >= pd.Timestamp(a.start)]
    P = P.reindex(cal)
    L = L.reindex(cal)
    O, H, V = load_ohlcv_panels(data, a.stocks, want, cal)

    # --- conditioners (identical to v1) --------------------------------
    S = g.sector_daily_returns(P, L, uni, sectors, cal)
    Ter, mom12 = g.build_terciles(S)
    col_sector = {c: sectors.get(c, {}).get("sector") for c in P.columns}
    Ter_stock = pd.DataFrame(index=cal, columns=P.columns,
                             dtype=object)
    for sec in Ter.columns:
        cols = [c for c, s in col_sector.items() if s == sec]
        if cols:
            blk = np.repeat(Ter[sec].values[:, None].astype(object),
                            len(cols), axis=1)
            Ter_stock[cols] = pd.DataFrame(
                blk, index=cal, columns=cols)
    mom6 = P / P.shift(MOM6_LB) - 1
    bench_c = bench.reindex(cal).ffill()
    mkt_mom6 = bench_c / bench_c.shift(MOM6_LB) - 1
    regime_up = (mkt_mom6 > 0)

    live_both = L & L.shift(1)
    elig = live_both & mom6.notna() & Ter_stock.notna()
    terc_m = Ter_stock
    mom6pos_m = (mom6 > 0)
    reg_bool = pd.DataFrame(
        np.broadcast_to(regime_up.values[:, None], P.shape),
        index=cal, columns=P.columns)

    # --- events ---------------------------------------------------------
    R = P.pct_change()
    vol_med = V.shift(1).rolling(VOL_MED_WIN,
                                min_periods=10).median()
    vol_surge = V > VOL_SURGE_X * vol_med
    raw_events = {
        "e3": R >= 0.03,
        "e5": R >= 0.05,
        "pooled": (R >= 0.03) & vol_surge,
    }
    events = {k: v & elig for k, v in raw_events.items()}

    # --- borrow masks ----------------------------------------------------
    borrow_set100 = pit_index_mask(
        cal, data / "set_constituents_pit.csv", "SET100", P.columns)
    borrow_set50u100 = borrow_set100 | pit_index_mask(
        cal, data / "set_constituents_pit.csv", "SET50", P.columns)
    sbl_syms = load_sbl_symbols(a.sbl) if Path(a.sbl).exists() else set()
    borrow_sbl = pd.DataFrame(
        {c: c in sbl_syms for c in P.columns},
        index=cal).astype(bool)

    # --- entry returns ---------------------------------------------------
    entries = build_entry_returns(P, O, H, R, live_both)
    intra_dir = data / INTRA_SUB
    windows = intra_windows(intra_dir) if intra_dir.exists() else {}

    EVDEFS = {
        "e3": events["e3"],
        "e5": events["e5"],
        "pooled_vol2x": events["pooled"],
    }

    res = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "window": [str(cal[0].date()), str(cal[-1].date())],
        "n_trading_days": int(len(cal)),
        "n_symbols": int(len(P.columns)),
        "cost": COST,
        "pen_bps_uptick": pen_bps,
        "uptick_rule": "SET: close drop >=10% vs prior business day "
                       "-> next-day shorts must be > last price; "
                       "zero-plus tick (short >= last) applies daily",
        "sbl_source": "Bualuang Securities SBL List 2026-12-04 "
                      "(TTB Wealth site unreachable - HTTP 503; "
                      "broker list is a current snapshot, NOT PIT)",
        "session_note": "SET hours post-2026-11-16 reform: "
                        "pre-open ~09:30-10:00, continuous ~10:00-"
                        "12:30 + ~14:00-16:30 ICT, pre-close auction "
                        "16:30->~16:40 random close ~16:35-16:40; "
                        "close-entry = closing-auction fill",
        "event_counts": {k: int(v.values.sum())
                         for k, v in events.items()},
        "intraday_coverage": "set_intraday 5m bars cover "
                             "2026-11-16..2026-12-17, ~106 symbols",
    }, "borrow_coverage": {}, "entry_timing": {},
        "vwap_entry": {}, "uptick": {}, "basket_sim": {}}

    # ================= 1. BORROW COVERAGE ===============================
    for ev_name, ev in EVDEFS.items():
        dead = ev & ~mom6pos_m & reg_bool & elig
        n_ev = int(dead.values.sum())
        cov = {"n_events_total": n_ev}
        for mask_name, bm in (
                ("set100_pit", borrow_set100),
                ("set50u100_pit", borrow_set50u100),
                ("bualuang_sbl_2026_12_04", borrow_sbl)):
            inter = dead & bm
            cov[mask_name] = {
                "n_events": int(inter.values.sum()),
                "pct_events": round(
                    100 * inter.values.sum() / max(n_ev, 1), 2)}
        both = dead & borrow_set100 & borrow_sbl
        cov["set100_pit_AND_sbl"] = {
            "n_events": int(both.values.sum()),
            "pct_events": round(
                100 * both.values.sum() / max(n_ev, 1), 2)}
        pos = np.argwhere(dead.values)
        cov["n_unique_symbols"] = len(
            {P.columns[i] for _, i in pos})
        res["borrow_coverage"][ev_name] = cov

    # ================= 2/3. ENTRY TIMING + UPTICK ======================
    for ev_name, ev in EVDEFS.items():
        ev_long = ev & (terc_m == "top") & mom6pos_m & reg_bool
        ev_short = ev & ~mom6pos_m & reg_bool
        et = spread_by_entry(ev_long, ev_short, entries,
                             pen_bps=pen_bps)
        res["entry_timing"][ev_name] = et
        lit = int((ev_short & entries["flag_lit"]).values.sum())
        res["uptick"][ev_name] = {
            "literal_signalday_flags": lit,
            "note": "literal reading (signal-day close >=10% below "
                    "prior close) is vacuous for >=+3% gainers; the "
                    "operative flag is the entry-day rule in "
                    "entry_timing.*.uptick_entryday_flag_rate",
        }
        if windows:
            res["vwap_entry"][ev_name] = vwap_entry_spreads(
                ev_long, ev_short, P, cal, intra_dir, windows,
                pen_bps=pen_bps)

    # ================= 4. POOLED BASKET SIM =============================
    flag_day = entries["flag_up"]      # day-indexed entry-day rule
    for ev_name, ev in EVDEFS.items():
        E_long = ev & (terc_m == "top") & mom6pos_m
        E_short = ev & ~mom6pos_m & mom6.notna()
        sims = {}
        sims["close_entry"] = ls_sim_h1(
            E_long, E_short, entries["ret_close"],
            entries["ret_close"], regime_up)
        # close-entry uptick flag: entry in day-(d-1) ATC -> rule is
        # flag_up[d-1] -> shift(1) onto the day-d position index
        sims["close_entry_uptickpen"] = ls_sim_h1(
            E_long, E_short, entries["ret_close"],
            entries["ret_close"], regime_up,
            flag_day=flag_day.shift(1).fillna(False), pen_bps=pen_bps)
        sims["open_naive"] = ls_sim_h1(
            E_long, E_short, entries["ret_open"],
            entries["ret_open"], regime_up)
        sims["open_zp_short"] = ls_sim_h1(
            E_long, E_short, entries["ret_open"],
            entries["ret_zp"], regime_up)
        sims["open_zp_borrow_set100"] = ls_sim_h1(
            E_long, E_short, entries["ret_open"],
            entries["ret_zp"], regime_up, borrow=borrow_set100)
        sims["open_zp_borrow_set100_uptickpen"] = ls_sim_h1(
            E_long, E_short, entries["ret_open"],
            entries["ret_zp"], regime_up, borrow=borrow_set100,
            flag_day=flag_day, pen_bps=pen_bps)
        sims["open_zp_borrow_sbl_snapshot"] = ls_sim_h1(
            E_long, E_short, entries["ret_open"],
            entries["ret_zp"], regime_up, borrow=borrow_sbl)
        res["basket_sim"][ev_name] = sims

    # unfilled-open diagnostics (signal-day aligned)
    unf = entries["unfilled"].shift(-1).fillna(False)
    res["meta"]["open_unfilled_signal_events"] = {
        k: int((ev & unf).values.sum()) for k, ev in EVDEFS.items()}

    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    jpath = outdir / "set-daily-gainer-v2-2026-12-18.json"
    jpath.write_text(json.dumps(res, indent=2, default=str))
    print(f"wrote {jpath}")

    # console digest
    for ev_name in EVDEFS:
        print(f"\n== {ev_name} borrow coverage ==")
        for k, v in res["borrow_coverage"][ev_name].items():
            print(f"  {k}: {v}")
        print(f"-- entry timing --")
        for var, st in res["entry_timing"][ev_name].items():
            print(f"  {var}: {st}")
        if ev_name in res["vwap_entry"]:
            print(f"-- vwap1h -- {res['vwap_entry'][ev_name]}")
        print(f"-- basket sim --")
        for sn, sv in res["basket_sim"][ev_name].items():
            print(f"  {sn}: net={sv.get('net', {})} "
                  f"basket_s={sv.get('basket_short')}")


if __name__ == "__main__":
    main()
