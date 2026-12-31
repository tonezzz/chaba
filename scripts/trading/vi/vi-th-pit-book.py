#!/usr/bin/env python3
"""vi-th-pit-book.py — VI-Quant edge-exhaustion: book-level PIT backtest
of the live vi-paper.py selector on a true point-in-time TH universe.

Card edge-exhaust-vi-th-pit-book (OPS-2543). vi-backtest.py proved the
Layer-1 score's rank-IC is PIT-clean but only tested rank-IC, not the
tradable book, on a survivorship-biased top-80 universe. This script
simulates the ACTUAL book rule quarterly 2022-06 -> latest on two
universes:

  * current80 — today's siamchart top-80 by median daily turnover,
    applied at every historical score date (the live book's universe;
    survivorship-biased by construction).
  * pit — per score date: symbols in data/set_pit_stocks/ that are
    members_on(SET50,d) or members_on(SET100,d) (PIT roster from
    set_constituents_pit.csv) OR in the top-80 by trailing-252d median
    turnover (close*vol, min 126 obs, liveness <=45d) computed from the
    PIT raw price panel. Delisted/demoted names are present for the
    days they traded.

Book rule (mirrors scripts/trading/vi/vi-paper.py, do not deviate):
  * candidates scored at each quarter-end; selection = score>=GATE AND
    price <= MOS*IV; if fewer than MIN_GATE(5) pass, widen to the top
    quintile (k=max(3, ceil(0.2*n_scored))) of scored names by score.
  * equal-weight, quarterly rebalance at the first trading day on/after
    each quarter-end (signal-close convention, same as the repo's other
    PIT sims), drift between rebalances.
  * costs: COST_RT=0.004 round-trip charged on max(buys,sells) notional
    per rebalance (one-side turnover fraction of pre-trade NAV).
  * benchmark: equal-weight mean of the leg's candidates with a valid
    price at each rebalance date, same schedule, gross of costs.

Scorer semantics — BOTH run (card asks to document + ideally run both):
  * v1abs — vi-score.py v1 absolute saturating-threshold score (0-100)
    + intrinsic-value MOS leg, reimplemented on vi-backtest.py's PIT
    metric panel (annual FYs usable only after a 150d publication lag).
    Documented approximations vs live vi-score.py: insider ownership is
    current-only -> neutral 0.3 (same as live when missing); the 5y
    dividend-yield term is proxied by PIT div_consistency>0; margin-CV
    terms use timeseries values that live v1 lacks (its quoteSummary
    module is gutted -> live stab_s is usually the 0.3 default); FCF
    history depth uses the NI-year count as proxy.
  * rank  — vi-backtest.py rank-percentile semantics: each raw metric
    percentile-ranked cross-sectionally within (score date x leg
    candidate set), component = mean of metric ranks, total = spec
    weights renormalised, >=4/6 components required. The MOS/IV leg is
    the same PIT IV estimate under both scorers (the rank scorer has
    no IV concept of its own).

Prices/returns: data/set_pit_stocks/ RAW siamchart closes for BOTH
legs — single consistent PIT source that keeps delisted names.
--price-mode raw (default) uses those closes directly: dividends and
split/bonus adjustments are NOT in the series (siamchart archive is
raw; corp-action coverage exists for only ~52 tickers), so absolute
returns understate total return by roughly the TH dividend yield
(~3-4%/yr). Both legs share the convention, so the survivorship bound
(a difference) is unaffected to first order.
--price-mode tr builds a total-return index per symbol instead:
Yahoo adjclose daily returns where the bar cache has real adjusted
coverage (adj != close), raw-close returns plus a flat dividend-yield
proxy (--tr-proxy-yield, default 0.04) everywhere else — delisted /
PIT-only names Yahoo 404s, pre-IPO head segments, and names whose
Yahoo bars carry no real adjustment. The delist freeze convention is
kept: TR returns stop at each symbol's last raw PIT row. Coverage per
symbol is reported under results["tr_coverage"]; names lacking adj
coverage are exactly the documented gap. Scoring/MOS gates still use
unadjusted prices (fundamental value vs traded price) — only the
mark-to-market return series changes, so book/bench selections are
identical between modes up to tradability edge cases.
Held names whose series ends freeze at last close (0%/day) until the
next rebalance drops them — the repo's standard delist convention
(score_wave1_pit / set_pit_factor_paper); no terminal haircut.

Coverage caveat: set_pit_stocks holds the union of historical
SET50/SET100 members + index files — MAI and never-indexed liquid names
are absent, so the PIT turnover leg ranks within that pool only. Two
current-top-80 names (CPAXT, DIF) are not SET100 members and have no
pit file; their prices are patched in from Yahoo raw closes for the
current80 leg only.

Usage:
    vi-th-pit-book.py                 # full run -> docs/reports/edge-exhaust/vi-th-pit-book-<date>.{json,md}
    vi-th-pit-book.py --prepare-only  # panel+candidates+fetch list only
    vi-th-pit-book.py --limit 20      # first N union symbols (smoke)
    vi-th-pit-book.py --refresh       # ignore Yahoo caches
    vi-th-pit-book.py --price-mode tr --out-prefix vi-th-pit-book-tr \
        --baseline docs/reports/edge-exhaust/vi-th-pit-book-<date>.json
"""
from __future__ import annotations

import argparse
import bisect
import importlib.util
import json
import math
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
EXP = ROOT / "experiments" / "gold-thb-usd-causality"
PIT_DIR = EXP / "data" / "set_pit_stocks"
LIVE_DIR = EXP / "live"
CACHE_DIR = ROOT / "data" / "vi-th-pit-book"
VBT_CACHE = ROOT / "data" / "vi-backtest"      # reuse vi-backtest caches
OUT_DIR = ROOT / "docs" / "reports" / "edge-exhaust"

INDEX_SYMS = {"SET", "SET50", "SET100", "SETHD", "MAI", "TDEX",
              "SETESG", "SETWB", "SSET"}

SCORE_START = "2022-06-30"
SCORE_END = "2026-09-30"
WINDOW_LO = "2021-01-01"          # panel warmup: 252d turnover + buffers
PUBLISH_LAG_DAYS = 150
LIVE_DAYS = 45                    # calendar-day liveness gate (repo std)
TURNOVER_WIN = 252                # trading rows
TURNOVER_MIN = 126
TOP_N_TURNOVER = 80
MIN_GATE = 5
QUINTILE = 0.20
COST_RT = 0.004
GATE_SCORE = 60.0
MOS_RATIO = 0.77
REQ_YIELD_TH = 0.09
CANON = {"gate": GATE_SCORE, "mos": MOS_RATIO}
GRID_GATES = [55.0, 60.0, 65.0, 70.0]
GRID_MOS = [0.70, 0.77, 0.85, None]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vbt = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")
viscore = _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")
sconst = _load("set_constituents", LIVE_DIR / "set_constituents.py")

# point vi-backtest's fetch caches at the worktree data dir
vbt.TS_DIR = VBT_CACHE / "timeseries"
vbt.BAR_DIR = VBT_CACHE / "bars"
vbt.LAG_DAYS = PUBLISH_LAG_DAYS


# ------------------------------------------------------------- pit panel --

def load_pit_panel() -> dict[str, pd.DataFrame]:
    """sym -> DataFrame[close, volume] indexed by date (raw rows only)."""
    panel = {}
    for f in sorted(PIT_DIR.glob("*.csv")):
        sym = f.stem
        if sym in INDEX_SYMS:
            continue
        df = pd.read_csv(f, usecols=["date", "close", "volume"])
        df["date"] = pd.to_datetime(df["date"])
        df = df[df["date"] >= pd.Timestamp(WINDOW_LO)]
        if df.empty:
            continue
        df = df.set_index("date").sort_index()
        df["close"] = df["close"].astype(float)
        df["volume"] = df["volume"].astype(float)
        panel[sym] = df
    return panel


def master_calendar(panel: dict) -> pd.DatetimeIndex:
    """Union of all raw price dates >= WINDOW_LO (the SET trading cal)."""
    days = set()
    for df in panel.values():
        days.update(df.index)
    return pd.DatetimeIndex(sorted(days))


def price_frame(panel: dict, cal: pd.DatetimeIndex,
                syms: set[str]) -> pd.DataFrame:
    """close prices reindexed to cal with ffill (leading NaN kept)."""
    cols = {}
    for s in sorted(syms):
        df = panel.get(s)
        if df is None:
            continue
        cols[s] = df["close"].reindex(cal, method="ffill")
    return pd.DataFrame(cols, index=cal)


# ------------------------------------------------------- total return ----

def _yahoo_bars(sym_bk: str) -> dict | None:
    path = vbt._bar_cache(sym_bk)
    if not path.exists():
        return None
    try:
        rec = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return rec if rec.get("bars") else None


def tr_price_frame(panel: dict, cal: pd.DatetimeIndex,
                   syms: set[str], proxy_yield: float
                   ) -> tuple[pd.DataFrame, dict]:
    """Total-return 'price' index per symbol on cal.

    Daily return for day d (inside the symbol's raw PIT window
    [first_raw, last_raw], the repo's delist-freeze convention):
      * Yahoo adjclose pct_change when d falls inside the symbol's
        Yahoo bar coverage AND the cached adjclose is a real
        adjustment (adj != close somewhere — Yahoo emits adj==close
        for names with no dividend/split events);
      * otherwise raw-close pct_change grossed up by a flat
        `proxy_yield` dividend accrual: (1+r_raw)*(1+y)^(1/252)-1.

    Level is arbitrary (index starts at 1 on first_raw); only
    pct_change is consumed downstream. Returns (frame, coverage)
    where coverage[sym] records src + day counts for the gap report.
    """
    cols = {}
    cov = {}
    for s in sorted(syms):
        df = panel.get(s)
        if df is None:
            continue
        raw = df["close"].reindex(cal, method="ffill")
        first_raw, last_raw = df.index[0], df.index[-1]
        valid = raw.notna() & (cal <= last_raw)
        n_valid = int(valid.sum())
        if n_valid == 0:
            cols[s] = raw * np.nan
            cov[s] = {"src": "none", "n_valid": 0, "n_adj": 0,
                      "n_proxy": 0, "adj_first": None, "adj_last": None}
            continue

        r_raw = raw.pct_change()
        r_proxy = ((1.0 + r_raw) * (1.0 + proxy_yield) ** (1.0 / 252.0)
                   - 1.0)
        r = r_proxy.copy()
        use = pd.Series(False, index=cal)
        n_adj = n_proxy = 0
        adj_first = adj_last = None
        rec = _yahoo_bars(s + ".BK")
        if rec is not None:
            # adjclose vs close on bar dates -> real adjustment?
            bmap = {}
            for b in rec["bars"]:
                try:
                    bmap[pd.Timestamp(int(b[0]), unit="s").normalize()] = (
                        float(b[4]), float(b[6]))
                except (TypeError, ValueError, IndexError):
                    continue
            if bmap:
                bidx = pd.DatetimeIndex(sorted(bmap))
                bclose = pd.Series({d: v[0] for d, v in bmap.items()})
                badj = pd.Series({d: v[1] for d, v in bmap.items()})
                adj_real = bool(
                    ((badj - bclose).abs() /
                     bclose.replace(0, np.nan)).max() > 1e-6)
                if adj_real:
                    adj_first, adj_last = bidx[0], bidx[-1]
                    A = badj.reindex(cal, method="ffill")
                    r_adj = A.pct_change()
                    in_win = (cal >= adj_first) & (cal <= adj_last)
                    use = in_win & r_adj.notna()
                    r = r_adj.where(use, r)
        n_adj = int((use & valid).sum())
        # proxy days = valid trading days with a real raw return that
        # fell outside Yahoo adj coverage (head/tail gaps, no bars)
        n_proxy = int((valid & ~use & r_raw.notna()).sum())
        r = r.where(valid).fillna(0.0)
        T = (1.0 + r).cumprod().where(valid)
        cols[s] = T
        if n_adj > 0 and n_proxy <= max(3, int(0.02 * n_valid)):
            src = "yahoo-adj"
        elif n_adj > 0:
            src = "yahoo-adj+proxy"
        else:
            src = "proxy" if proxy_yield > 0 else "raw"
        cov[s] = {"src": src, "n_valid": n_valid, "n_adj": n_adj,
                  "n_proxy": n_proxy,
                  "adj_first": (str(adj_first.date())
                                if adj_first is not None else None),
                  "adj_last": (str(adj_last.date())
                               if adj_last is not None else None)}
    return pd.DataFrame(cols, index=cal), cov


# --------------------------------------------------------- pit universe ----

def quarter_ends(start: str, end: str) -> list[str]:
    return vbt.quarter_ends(start, end)


def last_raw_le(panel: dict, sym: str, d: pd.Timestamp) -> pd.Timestamp | None:
    """Last raw row date <= d for sym (None if not listed by d)."""
    df = panel.get(sym)
    if df is None:
        return None
    idx = df.index
    i = idx.searchsorted(d, side="right") - 1
    return idx[i] if i >= 0 else None


def live_at(panel: dict, sym: str, d: pd.Timestamp,
            live_days: int = LIVE_DAYS) -> bool:
    lr = last_raw_le(panel, sym, d)
    return lr is not None and (d - lr).days <= live_days


def turnover_top_n(panel: dict, d: pd.Timestamp, n: int = TOP_N_TURNOVER,
                   win: int = TURNOVER_WIN, min_obs: int = TURNOVER_MIN
                   ) -> list[str]:
    """Top-n symbols by trailing median daily turnover value
    (close*volume), computed PIT-style: last `win` raw rows <= d,
    liveness-gated. Returns bare symbols."""
    scored = []
    for sym, df in panel.items():
        sub = df.loc[:d]
        if len(sub) < min_obs:
            continue
        # liveness: last raw row within live_days of d
        lr = sub.index[-1]
        if (d - lr).days > LIVE_DAYS:
            continue
        win_df = sub.tail(win)
        if len(win_df) < min_obs:
            continue
        tv = (win_df["close"] * win_df["volume"]).replace(
            [np.inf, -np.inf], np.nan).dropna()
        if len(tv) < min_obs:
            continue
        scored.append((sym, float(tv.median())))
    scored.sort(key=lambda kv: -kv[1])
    return [s for s, _ in scored[:n]]


def build_candidates(panel: dict, score_dates: list[str],
                     current80: list[str]) -> tuple[dict, dict]:
    """-> (pit_cand, cur_cand): {score_date: set(bare syms)}."""
    pit_cand, cur_cand = {}, {}
    cur_bare = [s[:-3] for s in current80]      # 'X.BK' -> 'X'
    for sd in score_dates:
        d = pd.Timestamp(sd)
        mem = set(sconst.members_on("SET50", sd)) | \
            set(sconst.members_on("SET100", sd))
        mem_live = {s for s in mem
                    if s in panel and live_at(panel, s, d)}
        top = set(turnover_top_n(panel, d))
        pit_cand[sd] = mem_live | top
        cur_cand[sd] = set(cur_bare)
    return pit_cand, cur_cand


# ------------------------------------------------------------- scoring ----

def _sat(x, target):
    return viscore.sat(x, target)


def score_v1abs(m: dict) -> tuple[float | None, float | None, int]:
    """vi-score.py v1 absolute score + IV on a vi-backtest PIT metric
    row. Returns (score, iv, n_components_with_data).

    Mirrors viscore.score(m,'TH','v1') + viscore.intrinsic_value with
    the PIT approximations documented in the module docstring.
    """
    if not m or m.get("close") is None:
        return None, None, 0
    req = REQ_YIELD_TH
    comps = {}
    data_flags = {}

    # profitability (w20)
    roe_s = _sat(m.get("roe"), 0.20)
    roic_s = _sat(m.get("roic"), 0.15)
    cv = m.get("op_margin_cv")
    stab_s = (1.0 / (1.0 + cv)) if cv is not None else 0.3
    comps["profitability"] = 0.45 * roe_s + 0.30 * roic_s + 0.25 * stab_s
    data_flags["profitability"] = any(
        m.get(k) is not None for k in ("roe", "roic", "op_margin_cv"))

    # earnings consistency (w15)
    frac = m.get("ni_frac_pos")
    yrs = m.get("n_fy") or 0
    if frac is None:
        cons = 0.2
    elif yrs >= 3:
        depth = min(yrs / 5.0, 1.0)
        cons = min(frac * (0.7 + 0.3 * depth), 1.0)
    else:
        cons = 0.2
    comps["earnings_consistency"] = cons
    data_flags["earnings_consistency"] = frac is not None

    # balance sheet (w20)
    nd = m.get("nd_ebitda")
    if nd is None:
        lev_s = 0.2
    elif nd < 1.0:
        lev_s = 1.0
    elif nd < 4.0:
        lev_s = (4.0 - nd) / 3.0
    else:
        lev_s = 0.0
    cov = m.get("int_coverage")
    cov_s = _sat(cov, 5.0) if cov is not None else 0.3
    fcf_frac = m.get("fcf_frac_pos")
    fcf_s = (min(fcf_frac, 1.0) if (fcf_frac is not None and yrs >= 3)
             else 0.2)
    comps["balance_sheet"] = 0.40 * lev_s + 0.25 * cov_s + 0.35 * fcf_s
    data_flags["balance_sheet"] = any(
        m.get(k) is not None for k in ("nd_ebitda", "int_coverage",
                                       "fcf_frac_pos"))

    # moat proxies (w15) — v1 formula
    capex_rev = m.get("capex_rev")
    if capex_rev is None:
        capex_term = 0.3
    elif capex_rev < 0.05:
        capex_term = 1.0
    else:
        capex_term = _sat(max(0.0, 0.15 - capex_rev) / 0.10, 1.0)
    has_rd = bool(m.get("rd_rev") and m["rd_rev"] > 0.02)
    moat_s = 0.45 * stab_s + 0.30 * capex_term
    moat_s += 0.25 * (1.0 if has_rd else 0.4)
    comps["moat_proxies"] = min(moat_s, 1.0)
    data_flags["moat_proxies"] = any(
        m.get(k) is not None for k in ("capex_rev", "rd_rev",
                                       "op_margin_cv", "gp_margin_cv"))

    # owner alignment (w10) — insiders neutral (no PIT source), divs PIT
    ins_s = 0.3
    dy = m.get("div_yield_ttm")
    dfrac = m.get("div_consistency")
    div_s = 0.0
    if dy and dy > 0:
        div_s += 0.5
    if dfrac and dfrac > 0:
        div_s += 0.5                     # proxy for 5y-avg-yield>0
    comps["owner_alignment"] = 0.45 * ins_s + 0.45 * min(div_s, 1.0) \
        + 0.10 * 0.5
    data_flags["owner_alignment"] = (dy is not None or dfrac is not None)

    # valuation/MOS (w20)
    fy = m.get("fcf_yield")
    ey = m.get("earnings_yield")
    yld_s = 0.0
    if fy is not None:
        yld_s = max(_sat(fy, req), _sat(ey or 0.0, req) * 0.7)
    pe = m.get("pe")
    pe_s = _sat(max(0.0, 25.0 - (pe or 99.0)) / 15.0, 1.0) if pe else 0.3
    pb = m.get("pb")
    pb_s = _sat(max(0.0, 3.0 - (pb or 99.0)) / 2.0, 1.0) if pb else 0.3
    comps["valuation"] = 0.5 * yld_s + 0.25 * pe_s + 0.25 * pb_s
    data_flags["valuation"] = any(
        m.get(k) is not None for k in ("fcf_yield", "earnings_yield",
                                       "pe", "pb", "mktcap"))

    weights = {"profitability": 20, "earnings_consistency": 15,
               "balance_sheet": 20, "moat_proxies": 15,
               "owner_alignment": 10, "valuation": 20}
    total = sum(comps[k] * weights[k] for k in weights)

    # intrinsic value per share (v1): oe = fcf_avg3/shares,
    # ni = ni_avg3/shares; from PIT yields x close (mktcap=close*shares)
    px = m.get("close")
    iv_fcf = iv_earn = None
    if m.get("fcf_yield") is not None and px:
        iv_fcf = m["fcf_yield"] * px / req
        if iv_fcf <= 0:
            iv_fcf = None
    if m.get("earnings_yield") is not None and px:
        iv_earn = m["earnings_yield"] * px / req
        if iv_earn <= 0:
            iv_earn = None
    if iv_fcf and iv_earn:
        iv = min(iv_fcf, iv_earn)
    else:
        iv = iv_fcf or iv_earn

    n_data = sum(1 for v in data_flags.values() if v)
    return total, iv, n_data


def rank_scores(rows: list[dict]) -> dict[tuple[str, str], float | None]:
    """vi-backtest rank semantics within one (date x leg) group.
    rows = metric dicts carrying sym/date. Returns {(date,sym): score}."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["date"], []).append(r)
    out: dict[tuple[str, str], float | None] = {}
    metric_map = vbt.METRIC_MAP
    for sd, grp in groups.items():
        metric_rank: dict[str, dict[str, float]] = {}
        for metric, (comp, direction) in metric_map.items():
            vals = [(r["sym"], r[metric], direction)
                    for r in grp
                    if isinstance(r.get(metric), (int, float))
                    and math.isfinite(r[metric])]
            rk = vbt._ranks([(s, v, d) for s, v, d in vals])
            for s, v, d in vals:
                r_ = rk[s]
                metric_rank.setdefault(s, {})[metric] = (
                    r_ if d > 0 else 1.0 - r_ + 1.0 / len(vals))
        for r in grp:
            comps = {}
            for comp in vbt.WEIGHTS:
                rs = [metric_rank[r["sym"]][mm]
                      for mm, (c, _) in metric_map.items()
                      if c == comp and mm in metric_rank.get(r["sym"], {})]
                if rs:
                    comps[comp] = sum(rs) / len(rs)
            if len(comps) < vbt.MIN_COMPONENTS:
                out[(sd, r["sym"])] = None
                continue
            wsum = sum(vbt.WEIGHTS[c] for c in comps)
            out[(sd, r["sym"])] = 100.0 * sum(
                vbt.WEIGHTS[c] * comps[c] for c in comps) / wsum
    return out


def bars_rec_for(sym_bk: str, panel: dict, sym: str) -> dict:
    """bars record for metrics_at: prefer the Yahoo cache (real divs),
    else synthesize from PIT raw closes (no divs)."""
    path = vbt._bar_cache(sym_bk)
    if path.exists():
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    df = panel.get(sym)
    if df is None:
        return {"symbol": sym_bk, "bars": [], "divs": []}
    bars = []
    for ts, row in df.iterrows():
        t = int(ts.timestamp())
        c = float(row["close"])
        bars.append([t, c, c, c, c, float(row["volume"] or 0), c])
    return {"symbol": sym_bk, "bars": bars, "divs": []}


def fetch_missing(syms_bk: list[str], refresh: bool,
                  workers: int = 6) -> None:
    """Fetch Yahoo timeseries + bars for symbols missing caches."""
    todo_ts = [s for s in syms_bk if not vbt._ts_cache(s).exists()]
    todo_bars = [s for s in syms_bk if not vbt._bar_cache(s).exists()]
    print(f"fetch: {len(syms_bk)} syms; timeseries missing "
          f"{len(todo_ts)}, bars missing {len(todo_bars)}", flush=True)

    def work(s):
        vbt.fetch_timeseries(s, refresh)
        try:
            vbt.fetch_bars(s, refresh)
        except Exception as e:  # noqa: BLE001
            print(f"  bars fail {s}: {e}", file=sys.stderr)
        return s

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, s): s for s in todo_ts}
        # bars-only symbols (ts cached, bars not)
        for s in todo_bars:
            if s not in todo_ts:
                futs[ex.submit(lambda x=s: vbt.fetch_bars(x, refresh))] = s
        for fut in as_completed(futs):
            done += 1
            try:
                fut.result()
            except Exception as e:  # noqa: BLE001
                print(f"  fetch fail {futs[fut]}: {e}", file=sys.stderr)
            if done % 20 == 0:
                print(f"  fetched {done}/{len(futs)}", flush=True)


# ------------------------------------------------------------- simulate ---

def build_views(score_dates, cand, panel, cal, P, fetch_syms,
                limit: int = 0):
    """Score panel for one leg. Returns
    views[(sd)] = [{sym,score_v1,iv,px,n_data,score_rank}] plus raw rows
    needed for rank scoring (rank computed per leg afterwards)."""
    # determine needed (sd,sym) pairs
    pairs = set()
    for sd in score_dates:
        for sym in cand[sd]:
            pairs.add((sd, sym))
    syms_needed = sorted({s for _, s in pairs})
    if limit:
        syms_needed = syms_needed[:limit]
        pairs = {(sd, s) for sd, s in pairs if s in set(syms_needed)}

    # group pairs by sym for ts/bars loading
    by_sym: dict[str, list[str]] = {}
    for sd, s in pairs:
        by_sym.setdefault(s, []).append(sd)

    metric_rows = []   # raw metrics_at rows for rank scoring
    view_rows = {}     # sd -> list of view dicts
    t0 = time.time()
    for i, (sym, sds) in enumerate(sorted(by_sym.items())):
        sym_bk = sym + ".BK"
        ts_raw = None
        p = vbt._ts_cache(sym_bk)
        if p.exists():
            try:
                ts_raw = json.loads(p.read_text())
            except (OSError, json.JSONDecodeError):
                ts_raw = None
        bars_rec = bars_rec_for(sym_bk, panel, sym)
        if not ts_raw:
            continue
        for sd in sds:
            m = vbt.metrics_at(ts_raw, bars_rec, sd)
            if not m or m.get("close") is None:
                continue
            tot, iv, n_data = score_v1abs(m)
            rec = {"sym": sym, "date": sd, **{k: v for k, v in m.items()}}
            metric_rows.append(rec)
            view_rows.setdefault(sd, []).append({
                "sym": sym, "px": m.get("close"), "iv": iv,
                "score_v1": tot, "n_data": n_data,
                "gate_v1": bool(tot is not None and tot >= GATE_SCORE
                                and iv and m["close"] <= MOS_RATIO * iv),
            })
        if (i + 1) % 40 == 0:
            print(f"  scored {i+1}/{len(by_sym)} syms "
                  f"({time.time()-t0:.0f}s)", flush=True)

    # rank scores within this leg's per-date candidate groups
    rk = rank_scores(metric_rows)
    for sd, rows in view_rows.items():
        for r in rows:
            r["score_rank"] = rk.get((sd, r["sym"]))
            r["gate_rank"] = bool(
                r["score_rank"] is not None
                and r["score_rank"] >= GATE_SCORE
                and r["iv"] and r["px"] <= MOS_RATIO * r["iv"])
    return view_rows


def select(view: list[dict], scorer: str, gate: float,
           mos: float | None) -> tuple[list[str], str]:
    """vi-paper.py selection rule over a scored view.
    Returns (selected_syms_score_desc, rule) with rule in
    {"gate", "top-quintile", "empty"}."""
    key = "score_v1" if scorer == "v1abs" else "score_rank"
    ndata_key = "n_data"
    scored = []
    for r in view:
        s = r.get(key)
        if s is None:
            continue
        if scorer == "v1abs" and r.get(ndata_key, 0) < 4:
            continue                     # >=4/6 components w/ data
        scored.append(r)
    gated = []
    for r in scored:
        ok_mos = True if mos is None else bool(
            r.get("iv") and r.get("px") and r["px"] <= mos * r["iv"])
        if r[key] >= gate and ok_mos:
            gated.append(r)
    if len(gated) >= MIN_GATE:
        return [r["sym"] for r in
                sorted(gated, key=lambda r: -r[key])], "gate"
    if not scored:
        return [], "empty"
    k = max(3, math.ceil(QUINTILE * len(scored)))
    top = sorted(scored, key=lambda r: -r[key])[:k]
    return [r["sym"] for r in top], "top-quintile"


def simulate(views, cand, P, cal, scorer: str,
             gate: float, mos: float | None,
             cost_panel: "pd.DataFrame | None" = None,
             cost_scale: float = 1.0,
             cost_fallback_bps: float = 15.0) -> dict:
    """Daily-mark book sim. views/cand keyed by score-date str.
    Bench = EW of the leg's SCORED universe per date (vi-paper.py
    convention: same names that produced a score under this scorer,
    gross of costs, same rebalance schedule). Returns records +
    summary.

    cost_panel (optional): DataFrame[cal x sym] per-side cost in BPS
    (cost_model_v2.py output). When given, the rebalance charge becomes
    sum_s |diff_s| * cost_bps(s,d)/1e4 * cost_scale instead of the flat
    COST_RT * max(sells,buys); names missing from the panel fall back
    to the panel's per-date median, then cost_fallback_bps. Per-name
    cost attribution is accumulated into name_cost_frac (fraction of
    pre-trade NAV) and per-rebalance cost_detail rows."""
    sds = sorted(views.keys() | cand.keys())
    # entry date per score date: first cal day >= sd
    cal_dates = list(cal)
    entry = {}
    for sd in sds:
        d = pd.Timestamp(sd)
        i = cal.searchsorted(d)
        if i < len(cal):
            entry[sd] = cal[i]
    # selection per score date
    sel_by_entry = {}
    sel_info = {}
    bench_by_entry = {}
    for sd in sds:
        d = entry.get(sd)
        if d is None:
            continue
        v = views.get(sd) or []
        # restrict view to candidates of this leg
        cset = cand.get(sd) or set()
        v = [r for r in v if r["sym"] in cset]
        # tradable: has price at entry date
        tradable = set()
        for r in v:
            if r["sym"] not in P.columns:
                continue
            val = P[r["sym"]].get(d)
            if val is not None and np.isfinite(val) and val > 0:
                tradable.add(r["sym"])
        v = [r for r in v if r["sym"] in tradable]
        picks, rule = select(v, scorer, gate, mos)
        sel_by_entry[d] = picks
        sel_info[d] = {"rule": rule, "n": len(picks),
                       "names": picks,
                       "n_scored": len(v),
                       "n_gated_view": sum(
                           1 for r in v
                           if r.get("score_v1" if scorer == "v1abs"
                                    else "score_rank") is not None)}
        # bench roster = scored universe under THIS scorer (v already
        # restricted to candidates with a tradable price at entry)
        bkey = "score_v1" if scorer == "v1abs" else "score_rank"
        bench_by_entry[d] = [
            r["sym"] for r in v
            if r.get(bkey) is not None
            and (scorer != "v1abs" or r.get("n_data", 0) >= 4)]

    # daily loop from first entry to end of cal
    start = min(sel_by_entry) if sel_by_entry else None
    if start is None:
        return {"error": "no selections"}
    i0 = cal_dates.index(start)
    window = cal[i0:]
    R = P.pct_change().fillna(0.0)

    cash = 1.0
    pos: dict[str, float] = {}
    bpos: dict[str, float] = {}
    records = []
    turnovers = []
    costs = []
    cost_detail = []
    name_cost_frac: dict[str, float] = {}
    # per-date median fallback for names missing from the cost panel
    cp_med = (cost_panel.median(axis=1) if cost_panel is not None
              else None)
    cp_cols = set(cost_panel.columns) if cost_panel is not None else set()

    def _rate(s: str, d: pd.Timestamp) -> float:
        """Per-side cost fraction for sym s at date d (bps -> frac)."""
        if s in cp_cols:
            try:
                v = cost_panel[s].get(d)
            except Exception:  # noqa: BLE001
                v = None
            if v is not None and np.isfinite(v):
                return float(v) / 1e4
        if cp_med is not None:
            try:
                m = cp_med.get(d)
            except Exception:  # noqa: BLE001
                m = None
            if m is not None and np.isfinite(m):
                return float(m) / 1e4
        return cost_fallback_bps / 1e4

    for d in window:
        if d != window[0]:
            r = R.loc[d]
            for s in list(pos):
                pos[s] *= 1.0 + float(r.get(s, 0.0) or 0.0)
            for s in list(bpos):
                bpos[s] *= 1.0 + float(r.get(s, 0.0) or 0.0)
        nav = cash + sum(pos.values())
        if d in sel_by_entry or d in bench_by_entry:
            sel = sel_by_entry.get(d) or []
            nav_pre = nav
            n = len(sel)
            target = nav_pre / n if n else 0.0
            selset = set(sel)
            sells = buys = 0.0
            newpos = {}
            diffs: dict[str, float] = {}
            for s in set(pos) | selset:
                cur = pos.get(s, 0.0)
                tgt = target if s in selset else 0.0
                diff = tgt - cur
                diffs[s] = diff
                if diff < 0:
                    sells += -diff
                elif diff > 0:
                    buys += diff
                if tgt > 0:
                    newpos[s] = tgt
            turnover = max(sells, buys)
            if cost_panel is None:
                cost = COST_RT * turnover
            else:
                cost = 0.0
                for s, diff in diffs.items():
                    if diff == 0:
                        continue
                    c = abs(diff) * _rate(s, d) * cost_scale
                    cost += c
                    if nav_pre:
                        name_cost_frac[s] = name_cost_frac.get(s, 0.0) \
                            + c / nav_pre
                if diffs:
                    cost_detail.append({
                        "date": str(d.date()),
                        "cost_frac": (cost / nav_pre) if nav_pre else 0.0,
                        "top": sorted(
                            ((s, round(abs(df) * _rate(s, d)
                                       * cost_scale / nav_pre, 6)
                              if nav_pre else 0.0)
                             for s, df in diffs.items() if df != 0),
                            key=lambda kv: -kv[1])[:8]})
            cash += sells - buys - cost
            pos = newpos
            costs.append(cost)
            turnovers.append((d, turnover / nav_pre if nav_pre else 0.0,
                              len(sel), len(bench_by_entry.get(d) or [])))
            # bench rebalance (gross EW reset to equal shares of the
            # CURRENT bench value — compounds like the book, no costs)
            broster = bench_by_entry.get(d) or []
            nb = len(broster)
            if nb:
                bval = sum(bpos.values()) or 1.0  # seed initial bench NAV
                bpos = {s: bval / nb for s in broster}
        nav = cash + sum(pos.values())
        records.append({"date": str(d.date()), "nav": nav,
                        "bench": float(sum(bpos.values()))})
    return {"records": records, "turnovers": turnovers,
            "costs": costs, "sel_by_entry": sel_by_entry,
            "cost_detail": cost_detail,
            "name_cost_frac": name_cost_frac,
            "sel_info": {str(k.date()): v for k, v in sel_info.items()}}


def perf(records: list[dict]) -> dict:
    if len(records) < 2:
        return {}
    nav = pd.Series([r["nav"] for r in records],
                    index=pd.to_datetime([r["date"] for r in records]))
    bnav = pd.Series([r["bench"] for r in records],
                     index=nav.index)
    ret = nav / nav.iloc[0] - 1.0
    bret = bnav / bnav.iloc[0] - 1.0
    yrs = max((nav.index[-1] - nav.index[0]).days / 365.25, 1e-9)
    dr = nav.pct_change().dropna()
    sharpe = (dr.mean() / dr.std() * math.sqrt(252)
              if len(dr) > 2 and dr.std() else None)
    dd = (nav / nav.cummax() - 1.0).min()
    # per-year book vs bench: return over calendar year Y =
    # nav(last record of Y) / nav(last record before Y) - 1
    def _yearly(s: pd.Series) -> dict[str, float]:
        out = {}
        for y in range(s.index[0].year, s.index[-1].year + 1):
            in_y = s[s.index.year == y]
            if in_y.empty:
                continue
            prev = s[s.index < in_y.index[0]]
            base = prev.iloc[-1] if len(prev) else in_y.iloc[0]
            out[str(y)] = float(in_y.iloc[-1] / base - 1.0) \
                if base else None
        return out

    by = _yearly(nav)
    bb = _yearly(bnav)
    yearly = {y: {"book": by[y], "bench": bb.get(y),
                  "excess": (by[y] - bb[y])
                  if (by[y] is not None and bb.get(y) is not None)
                  else None,
                  "hit": bool(by[y] > bb[y])
                  if (by[y] is not None and bb.get(y) is not None)
                  else None}
              for y in by}
    return {
        "total_ret": float(ret.iloc[-1]),
        "bench_ret": float(bret.iloc[-1]),
        "excess": float(ret.iloc[-1] - bret.iloc[-1]),
        "cagr": float((nav.iloc[-1] / nav.iloc[0]) ** (1 / yrs) - 1),
        "bench_cagr": float((bnav.iloc[-1] / bnav.iloc[0])
                             ** (1 / yrs) - 1),
        "sharpe": (float(sharpe) if sharpe is not None else None),
        "maxdd": float(dd),
        "years": yrs,
        "by_year": yearly,
    }


def quarterly_periods(records, sel_by_entry):
    """Per-rebalance-quarter book vs bench returns + hits."""
    nav = pd.Series([r["nav"] for r in records],
                    index=pd.to_datetime([r["date"] for r in records]))
    bnav = pd.Series([r["bench"] for r in records],
                     index=nav.index)
    dates = sorted(sel_by_entry.keys())
    out = []
    prev_d = None
    for d in dates:
        if prev_d is not None and d in nav.index and prev_d in nav.index:
            br = float(nav.loc[d] / nav.loc[prev_d] - 1.0)
            er = float(bnav.loc[d] / bnav.loc[prev_d] - 1.0)
            out.append({"from": str(prev_d.date()), "to": str(d.date()),
                        "book": br, "bench": er,
                        "excess": br - er, "hit": bool(br > er)})
        prev_d = d
    # final stub to end
    if prev_d is not None and nav.index[-1] > prev_d:
        br = float(nav.iloc[-1] / nav.loc[prev_d] - 1.0)
        er = float(bnav.iloc[-1] / bnav.loc[prev_d] - 1.0)
        out.append({"from": str(prev_d.date()),
                    "to": str(nav.index[-1].date()),
                    "book": float(br), "bench": float(er),
                    "excess": float(br - er), "hit": bool(br > er),
                    "stub": True})
    return out


# ------------------------------------------------------------------ main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--prepare-only", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--scorers", default="v1abs,rank")
    ap.add_argument("--out-prefix", default="vi-th-pit-book")
    ap.add_argument("--price-mode", choices=["raw", "tr"], default="raw",
                    help="raw=siamchart closes; tr=Yahoo adjclose "
                         "total-return index w/ dividend proxy fallback")
    ap.add_argument("--tr-proxy-yield", type=float, default=0.04,
                    help="flat annual dividend yield applied to return "
                         "days lacking Yahoo adjclose coverage (tr mode)")
    ap.add_argument("--baseline", default="",
                    help="path to a prior run's JSON to diff against "
                         "(adds a delta section to the report)")
    ap.add_argument("--cost-panel", default="",
                    help="path to cost_model_v2 cost_panel.pkl "
                         "(date x sym bps/side); enables per-name cost "
                         "re-sims in results['sims_costv2']")
    ap.add_argument("--cost-scales", default="1,2",
                    help="comma list of cost multipliers for the "
                         "per-name re-sims")
    ap.add_argument("--cost-fallback-bps", type=float, default=15.0,
                    help="per-side bps used when a name/date is missing "
                         "from the cost panel and its date median")
    args = ap.parse_args()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cand_path = CACHE_DIR / "candidates.json"
    panel_path = CACHE_DIR / "panel_meta.json"

    score_dates = quarter_ends(SCORE_START, SCORE_END)
    print(f"score_dates={len(score_dates)} {score_dates[0]}.."
          f"{score_dates[-1]}", flush=True)

    # current top-80 (siamchart zip already in data/vi-score/)
    current80 = viscore.thai_universe(80, refresh=args.refresh)
    print(f"current80 loaded ({len(current80)})", flush=True)

    # ---- pit panel + candidates ----
    panel = load_pit_panel()
    print(f"pit panel: {len(panel)} symbols", flush=True)
    cal = master_calendar(panel)
    cal = cal[cal >= pd.Timestamp("2022-01-01")]
    print(f"calendar: {len(cal)} days "
          f"{cal[0].date()}..{cal[-1].date()}", flush=True)

    if cand_path.exists() and not args.refresh:
        cj = json.loads(cand_path.read_text())
        pit_cand = {k: set(v) for k, v in cj["pit"].items()}
        cur_cand = {k: set(v) for k, v in cj["cur"].items()}
    else:
        pit_cand, cur_cand = build_candidates(panel, score_dates,
                                              current80)
        cand_path.write_text(json.dumps({
            "pit": {k: sorted(v) for k, v in pit_cand.items()},
            "cur": {k: sorted(v) for k, v in cur_cand.items()},
        }))
    for sd in score_dates:
        print(f"  {sd}: pit_cand={len(pit_cand[sd])} "
              f"cur_cand={len(cur_cand[sd])}", flush=True)

    # union of symbols needing fundamentals
    union_syms = set()
    for sd in score_dates:
        union_syms |= pit_cand[sd] | cur_cand[sd]
    union_syms = sorted(s for s in union_syms if s not in INDEX_SYMS)
    if args.limit:
        union_syms = union_syms[: args.limit]
    print(f"union symbols needing scores: {len(union_syms)}", flush=True)

    if args.prepare_only:
        print("prepare-only done", flush=True)
        return 0

    # ---- fetch missing Yahoo data (before price patch / scoring) ----
    syms_bk = [s + ".BK" for s in union_syms]
    fetch_missing(syms_bk, args.refresh, args.workers)

    # price frame over union (for tradability + bench + returns)
    P = price_frame(panel, cal, set(union_syms))
    # patch CPAXT/DIF (current80 names absent from pit pool): Yahoo raw
    # close -> append to panel/P before scoring returns are used.
    for s in ("CPAXT", "DIF"):
        sym_bk = s + ".BK"
        bp = vbt._bar_cache(sym_bk)
        if bp.exists() and s in cur_cand[score_dates[0]]:
            try:
                rec = json.loads(bp.read_text())
                ser = pd.Series(
                    {pd.Timestamp(b[0], unit="s"): b[4]
                     for b in rec["bars"]})
                ser = ser[ser.index >= pd.Timestamp(WINDOW_LO)]
                if len(ser):
                    panel[s] = pd.DataFrame(
                        {"close": ser, "volume": 0.0})
                    P[s] = ser.reindex(cal, method="ffill")
                    print(f"  patched {s} from Yahoo bars "
                          f"({len(ser)} rows)", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"  patch fail {s}: {e}", file=sys.stderr)

    # total-return price layer: swap the mark-to-market frame. Views,
    # selections and scoring are untouched — only daily returns change.
    tr_cov = None
    if args.price_mode == "tr":
        Ptr, tr_cov = tr_price_frame(panel, cal, set(union_syms),
                                     args.tr_proxy_yield)
        P = Ptr
        srcs = {}
        for c in tr_cov.values():
            srcs[c["src"]] = srcs.get(c["src"], 0) + 1
        print(f"TR price frame: {len(Ptr.columns)} cols, proxy_yield="
              f"{args.tr_proxy_yield}, src counts={srcs}", flush=True)

    # bench rosters per leg per score date: candidates with price at
    # entry date
    def bench_roster(cand_map):
        out = {}
        for sd in score_dates:
            d = pd.Timestamp(sd)
            i = cal.searchsorted(d)
            if i >= len(cal):
                continue
            ed = cal[i]
            roster = []
            for s in cand_map[sd]:
                if s in P.columns:
                    v = P[s].get(ed)
                    if v is not None and np.isfinite(v) and v > 0:
                        roster.append(s)
            out[sd] = roster
        return out

    bench_pit = bench_roster(pit_cand)
    bench_cur = bench_roster(cur_cand)
    for sd in score_dates:
        print(f"  bench {sd}: pit={len(bench_pit.get(sd) or [])} "
              f"cur={len(bench_cur.get(sd) or [])}", flush=True)

    # ---- score panels per leg (rank is leg-relative) ----
    scorers = [s.strip() for s in args.scorers.split(",") if s.strip()]
    legs = {"pit": (pit_cand, bench_pit), "current80": (cur_cand, bench_cur)}
    views = {}
    for leg, (cand_map, bench_map) in legs.items():
        vp = CACHE_DIR / f"views_{leg}.json"
        if vp.exists() and not args.refresh:
            vj = json.loads(vp.read_text())
            views[leg] = {sd: [{**r, "px": r.get("px"),
                                "iv": r.get("iv")}
                               for r in rows]
                          for sd, rows in vj.items()}
            print(f"views[{leg}] loaded from cache", flush=True)
            continue
        print(f"scoring leg={leg} ...", flush=True)
        vw = build_views(score_dates, cand_map, panel, cal, P,
                         union_syms, limit=args.limit)
        views[leg] = vw
        vp.write_text(json.dumps(
            {sd: [{k: (float(v) if isinstance(v, float) else v)
                   for k, v in r.items()} for r in rows]
             for sd, rows in vw.items()}, default=str))
        n_scored = sum(1 for rows in vw.values() for r in rows
                       if r.get("score_v1") is not None)
        print(f"views[{leg}]: {n_scored} scored name-dates", flush=True)

    # ---- simulations ----
    results = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "params": {"score_dates": score_dates,
                          "window": [str(cal[0].date()),
                                     str(cal[-1].date())],
                          "cost_rt": COST_RT, "min_gate": MIN_GATE,
                          "quintile": QUINTILE,
                          "live_days": LIVE_DAYS,
                          "publish_lag_days": PUBLISH_LAG_DAYS,
                          "scorers": scorers,
                          "canonical": CANON,
                          "grid_gates": GRID_GATES,
                          "grid_mos": GRID_MOS,
                          "price_mode": args.price_mode,
                          "tr_proxy_yield": (args.tr_proxy_yield
                                             if args.price_mode == "tr"
                                             else None)}}
    def summarize(sim):
        if "records" not in sim:
            return sim
        p = perf(sim["records"])
        to = sim["turnovers"]
        mean_to = (statistics.mean(t[1] for t in to)
                   if to else None)
        total_cost = sum(sim["costs"])
        qp = quarterly_periods(sim["records"],
                               sim["sel_by_entry"])
        hits = [q["hit"] for q in qp]
        hit_by_year = {}
        for q in qp:
            y = q["to"][:4]
            hit_by_year.setdefault(y, []).append(q["hit"])
        rule_counts = {}
        for info in (sim.get("sel_info") or {}).values():
            rule_counts[info["rule"]] = \
                rule_counts.get(info["rule"], 0) + 1
        ncf = sim.get("name_cost_frac") or {}
        return {
            **p,
            "n_rebalances": len(to),
            "mean_one_side_turnover": mean_to,
            "total_cost_frac": total_cost,
            "cost_drag_pp_yr": (total_cost / p["years"] * 100
                                if p.get("years") else None),
            "quarter_hit_rate": (statistics.mean(hits)
                                 if hits else None),
            "quarter_hit_by_year": {
                y: statistics.mean(v) for y, v in hit_by_year.items()},
            "quarters": qp,
            "selections": sim.get("sel_info"),
            "rule_counts": rule_counts,
            "n_bench_names_first": (to[0][3] if to else 0),
            "name_cost_frac_top": dict(
                sorted(ncf.items(), key=lambda kv: -kv[1])[:15]),
            "cost_detail": sim.get("cost_detail"),
        }

    sims = {}
    for leg, (cand_map, _bench_map) in legs.items():
        for scorer in scorers:
            key = f"{leg}:{scorer}"
            print(f"sim {key} canonical ...", flush=True)
            sim = simulate(views[leg], cand_map, P, cal,
                           scorer, CANON["gate"], CANON["mos"])
            sims[key] = summarize(sim)
            s = sims[key]
            if "total_ret" not in s:
                continue
            print(f"  {key}: total={s['total_ret']*100:+.1f}% "
                  f"bench={s['bench_ret']*100:+.1f}% "
                  f"excess={s['excess']*100:+.1f}% "
                  f"cagr={s['cagr']*100:+.1f}% sharpe={s['sharpe']}",
                  flush=True)

    # ---- per-name cost re-sims (cost model v2, OPS-2585) ----
    sims_v2 = {}
    if args.cost_panel:
        cp = pd.read_pickle(args.cost_panel)
        cost_panel = cp.reindex(cal)
        cov = int(cost_panel.notna().sum().sum())
        print(f"cost panel {cost_panel.shape} "
              f"({cov} finite cells) scales={args.cost_scales}",
              flush=True)
        scales = [float(x) for x in args.cost_scales.split(",")
                  if x.strip()]
        for leg, (cand_map, _bm) in legs.items():
            for scorer in scorers:
                for sc_ in scales:
                    key = f"{leg}:{scorer}@x{sc_:g}"
                    print(f"sim {key} per-name costs ...", flush=True)
                    sim = simulate(views[leg], cand_map, P, cal,
                                   scorer, CANON["gate"], CANON["mos"],
                                   cost_panel=cost_panel,
                                   cost_scale=sc_,
                                   cost_fallback_bps=
                                   args.cost_fallback_bps)
                    sims_v2[key] = summarize(sim)
                    s = sims_v2[key]
                    if "total_ret" in s:
                        print(f"  {key}: total={s['total_ret']*100:+.1f}% "
                              f"excess={s['excess']*100:+.1f}% "
                              f"cost_drag={s.get('cost_drag_pp_yr')}",
                              flush=True)

    # ---- parameter grid on PIT leg ----
    grid = {}
    for scorer in scorers:
        for g in GRID_GATES:
            for mos in GRID_MOS:
                key = f"{scorer}|g{g}|m{mos}"
                sim = simulate(views["pit"], pit_cand, P, cal,
                               scorer, g, mos)
                if "records" not in sim:
                    grid[key] = sim
                    continue
                p = perf(sim["records"])
                to = sim["turnovers"]
                grid[key] = {
                    **{k: p[k] for k in
                       ("total_ret", "bench_ret", "excess", "cagr",
                        "sharpe", "maxdd", "years")},
                    "n_rebalances": len(to),
                    "mean_one_side_turnover": (
                        statistics.mean(t[1] for t in to) if to else None),
                    "total_cost_frac": sum(sim["costs"]),
                }
        print(f"grid done scorer={scorer}", flush=True)

    results["sims"] = sims
    results["sims_costv2"] = sims_v2
    if args.cost_panel:
        results["params"]["cost_model_v2"] = {
            "panel": args.cost_panel,
            "scales": args.cost_scales,
            "fallback_bps": args.cost_fallback_bps,
            "note": "per-side bps/1e4 on |delta weight| per name; "
                    "flat COST_RT=0.004 leg kept in sims[] for "
                    "comparison"}
    results["grid_pit"] = grid

    # TR coverage: join per-symbol return source with how often each
    # name was actually selected into a book (canonical + grid cells
    # share sel_info only on canonical sims — selections key exists
    # only there).
    if tr_cov is not None:
        sel_counts: dict[str, int] = {}
        for s in sims.values():
            for info in (s.get("selections") or {}).values():
                for nm in info.get("names") or []:
                    sel_counts[nm] = sel_counts.get(nm, 0) + 1
        for sym, c in tr_cov.items():
            c["n_selections"] = sel_counts.get(sym, 0)
        results["tr_coverage"] = tr_cov

    # optional baseline diff (e.g. tr run vs the raw-price JSON)
    if args.baseline:
        try:
            base = json.loads(Path(args.baseline).read_text())
            results["delta_vs_baseline"] = delta_vs_baseline(
                results, base, args.baseline)
            print(f"baseline diff vs {args.baseline}", flush=True)
        except (OSError, json.JSONDecodeError) as e:
            print(f"baseline load fail {args.baseline}: {e}",
                  file=sys.stderr)

    # survivorship bound per scorer: (cur excess) - (pit excess)
    results["survivorship_bound"] = {}
    for scorer in scorers:
        c = sims.get(f"current80:{scorer}") or {}
        p = sims.get(f"pit:{scorer}") or {}
        if "excess" in c and "excess" in p:
            results["survivorship_bound"][scorer] = {
                "current80_excess": c["excess"],
                "pit_excess": p["excess"],
                "bound_pp": (c["excess"] - p["excess"]) * 100.0,
                "abs_ret_gap_pp": ((c["total_ret"] - p["total_ret"])
                                   * 100.0),
            }
    results["verdict"] = build_verdict(sims, grid)

    out_json = OUT_DIR / f"{args.out_prefix}-{datetime.now():%Y-%m-%d}.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(results, indent=1, default=str))
    print(f"wrote {out_json}", flush=True)
    write_markdown(out_json.with_suffix(".md"), results)
    print(f"wrote {out_json.with_suffix('.md')}", flush=True)
    return 0


def delta_vs_baseline(results: dict, base: dict,
                      base_path: str) -> dict:
    """Diff this run's sims/grid against a prior run's JSON.

    Returns {baseline, sims: {key: {field: {base,run,delta}}},
    grid: {key: {excess_base, excess_run, delta, ...}}}.
    """
    out = {"baseline": base_path,
           "baseline_generated_at": base.get("generated_at"),
           "sims": {}, "grid": {}}
    bsims = base.get("sims") or {}
    for key, s in (results.get("sims") or {}).items():
        b = bsims.get(key) or {}
        d = {}
        for f in ("total_ret", "bench_ret", "excess", "cagr",
                  "sharpe", "maxdd"):
            if s.get(f) is not None and b.get(f) is not None:
                d[f] = {"base": b[f], "run": s[f],
                        "delta": s[f] - b[f]}
        if d:
            out["sims"][key] = d
    bgrid = base.get("grid_pit") or {}
    for key, s in (results.get("grid_pit") or {}).items():
        b = bgrid.get(key) or {}
        if s.get("excess") is not None and b.get("excess") is not None:
            row = {"excess_base": b["excess"], "excess_run": s["excess"],
                   "delta": s["excess"] - b["excess"]}
            for f in ("total_ret", "bench_ret", "cagr", "sharpe",
                      "maxdd"):
                if s.get(f) is not None and b.get(f) is not None:
                    row[f + "_delta"] = s[f] - b[f]
            out["grid"][key] = row
    return out


def build_verdict(sims: dict, grid: dict) -> dict:
    """Assess canonical results vs vi-paper.py kill/promo bars.

    Kill criterion 1 (book level): two consecutive periods trailing
    the EW scored-universe bench -> here approximated as the trailing
    streak of quarterly book<=bench at the window end, per leg.
    Kill criterion 2 (score-vs-forward Spearman) is IC-level, not
    evaluated by this book sim (see vi-backtest report).
    PROMO_* bars govern shadow variants racing the LIVE selector on
    the live (biased) universe — this PIT study does not enter that
    race; it bounds how much of the live book's measured edge is a
    universe artifact.
    """
    out = {"kill_trail": {}, "param_position": {}}
    for key, s in sims.items():
        qs = s.get("quarters") or []
        if not qs:
            continue
        streak = 0
        for q in reversed(qs):
            if q["book"] <= q["bench"]:
                streak += 1
            else:
                break
        out["kill_trail"][key] = {
            "trailing_trail_quarters": streak,
            "n_quarters": len(qs),
            "quarter_hit_rate": s.get("quarter_hit_rate"),
            "book_level_kill_signal": streak >= 2,
        }
    for scorer in sorted({k.split("|")[0] for k in grid}):
        cells = []
        for g in GRID_GATES:
            for mos in GRID_MOS:
                s = grid.get(f"{scorer}|g{g}|m{mos}") or {}
                ex = s.get("excess")
                if ex is not None:
                    cells.append((g, mos, ex))
        canon = [c for c in cells
                 if c[0] == CANON["gate"] and c[1] == CANON["mos"]]
        if canon and cells:
            ex = canon[0][2]
            out["param_position"][scorer] = {
                "canonical_excess": ex,
                "rank_of_n": 1 + sum(1 for c in cells if c[2] > ex),
                "n_cells": len(cells),
                "is_grid_max": ex == max(c[2] for c in cells),
                "median_excess": statistics.median(c[2] for c in cells),
            }
    return out


def _pct(x, nd=1):
    return "—" if x is None else f"{x * 100:+.{nd}f}%"


def _f(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


def write_markdown(path: Path, res: dict) -> None:
    sims = res.get("sims") or {}
    grid = res.get("grid_pit") or {}
    sb = res.get("survivorship_bound") or {}
    params = res.get("params") or {}
    pmode = params.get("price_mode") or "raw"
    if pmode == "tr":
        price_note = (
            "Prices are a **total-return index**: Yahoo adjclose "
            f"daily returns where the bar cache has real adjusted "
            f"coverage, raw-close returns + flat "
            f"{params.get('tr_proxy_yield'):.0%}/yr dividend proxy "
            "elsewhere (delisted/PIT-only names, pre-coverage heads). "
            "Selections are identical to the raw run — only "
            "mark-to-market returns change. See the coverage section "
            "for exactly which names/dates rely on the proxy.")
    else:
        price_note = (
            "Prices are raw siamchart closes — dividends/splits not "
            "adjusted (understates levels equally on both legs).")
    L = [
        "# VI-TH book-level PIT backtest — edge-exhaustion "
        f"({res['generated_at'][:10]})",
        "",
        "Simulates the live `vi-paper.py` selector (score gate + MOS "
        "gate, top-quintile fallback, equal-weight, quarterly, "
        "COST_RT=0.4% on one-side turnover) on two TH universes: "
        "**current80** (today's siamchart turnover top-80 applied "
        "historically — the live book's survivorship-biased universe) "
        "and **pit** (per-date SET50/SET100 members ∪ PIT top-80 "
        "trailing-turnover from `set_pit_stocks`, delisted names "
        "included). Two scorer semantics run on both: **v1abs** "
        "(vi-score.py absolute score+IV on PIT fundamentals) and "
        "**rank** (vi-backtest.py percentile-rank score). "
        f"{price_note} See `scripts/trading/vi/vi-th-pit-book.py` docstring for "
        "full method.",
        "",
        "## Canonical book sim (gate=60, MOS=0.77)",
        "",
        "| leg | scorer | total | bench | excess | CAGR | Sharpe | "
        "maxDD | turnover/rebal | cost drag pp/yr | q-hit% | rules |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in sorted(sims):
        s = sims[key]
        if "total_ret" not in s:
            L.append(f"| {key} | — | {s.get('error','err')} | | | | | "
                     "| | | | |")
            continue
        rc = s.get("rule_counts") or {}
        rules = ",".join(f"{k}:{v}" for k, v in sorted(rc.items()))
        L.append(
            f"| {key} | {_pct(s['total_ret'])} | {_pct(s['bench_ret'])}"
            f" | {_pct(s['excess'])} | {_pct(s['cagr'])} | "
            f"{_f(s['sharpe'])} | {_pct(s['maxdd'])} | "
            f"{_pct(s.get('mean_one_side_turnover'))} | "
            f"{_f(s.get('cost_drag_pp_yr'),1)} | "
            f"{_pct(s.get('quarter_hit_rate'))} | {rules} |")
    L.append("")
    years = sorted({y for s in sims.values() for y in
                    (s.get("by_year") or {})})
    L += [
        "## Per-year absolute book vs bench (canonical sims)",
        "",
        "cell = book% / bench%; * = book beat bench that year",
        "",
        "| leg:scorer | " + " | ".join(years) + " |",
        "|---|" + "---|" * len(years),
    ]
    for key in sorted(sims):
        s = sims[key]
        by = s.get("by_year") or {}
        cells = []
        for y in years:
            r = by.get(y)
            cells.append(f"{_pct(r['book'])}/{_pct(r['bench'])}"
                         f"{'*' if r['hit'] else ''}" if r else "—")
        L.append(f"| {key} | " + " | ".join(cells) + " |")
    L += [
        "",
        "## Per-year excess (book − bench, pp shown as %)",
        "",
        "| leg:scorer | " + " | ".join(years) + " |",
        "|---|" + "---|" * len(years),
    ]
    for key in sorted(sims):
        s = sims[key]
        by = s.get("by_year") or {}
        cells = []
        for y in years:
            r = by.get(y)
            cells.append(f"{_pct(r['excess'])}{' *' if r['hit'] else ''}"
                         if r else "—")
        L.append(f"| {key} | " + " | ".join(cells) + " |")
    L += [
        "",
        "(* = book beat bench that year; excess shown)",
        "",
        "## Survivorship bound",
        "",
        "| scorer | current80 excess | pit excess | bound (pp) | "
        "abs-ret gap (pp) |",
        "|---|---|---|---|---|",
    ]
    for sc, b in sb.items():
        L.append(f"| {sc} | {_pct(b['current80_excess'])} | "
                 f"{_pct(b['pit_excess'])} | {_f(b['bound_pp'],1)} | "
                 f"{_f(b.get('abs_ret_gap_pp'),1)} |")
    L += [
        "",
        "Bound = current80 excess − pit excess (total-return pp over "
        "the window). Positive = the insample universe flattered the "
        "book vs the PIT universe. abs-ret gap = current80 book total "
        "return − pit book total return (same scorer) — how much of "
        "the headline P&L is universe composition, not selection "
        "(for rank the leg-relative scoring also shifts which names "
        "get picked, so its gap mixes both effects).",
        "",
    ]
    # ---- total-return coverage (tr mode only) ----
    trc = res.get("tr_coverage") or {}
    if trc:
        src_counts: dict[str, int] = {}
        for c in trc.values():
            src_counts[c["src"]] = src_counts.get(c["src"], 0) + 1
        L += [
            "## Total-return coverage (price-mode=tr)",
            "",
            "Per-symbol return source over the union scored universe "
            "(n_valid = trading days inside the raw PIT window; "
            "n_adj = days priced by Yahoo adjclose; n_proxy = days "
            "fell back to raw close + flat dividend proxy).",
            "",
            "| source | symbols |",
            "|---|---|",
        ]
        for src in sorted(src_counts):
            L.append(f"| {src} | {src_counts[src]} |")
        L.append("")
        # every symbol without full adj cover — selected names are
        # flagged via n_selections; unselected ones still move the
        # EW bench through the proxy yield
        partial = [(s, c) for s, c in trc.items()
                   if c["src"] != "yahoo-adj" and c.get("n_valid")]
        partial.sort(key=lambda kv: (-kv[1]["n_proxy"], kv[0]))
        if partial:
            L += [
                "Symbols without full Yahoo adjclose coverage (the "
                "documented gap — uncovered days carry the flat "
                f"{params.get('tr_proxy_yield') or 0:.0%}/yr proxy; "
                "n_selections>0 means the name was actually held by "
                "a canonical book, otherwise it only affects the EW "
                "bench):",
                "",
                "| sym | src | selections | valid days | adj days | "
                "proxy days | adj window |",
                "|---|---|---|---|---|---|---|",
            ]
            for s, c in partial:
                aw = (f"{c['adj_first']}..{c['adj_last']}"
                      if c.get("adj_first") else "—")
                L.append(
                    f"| {s} | {c['src']} | {c['n_selections']} | "
                    f"{c['n_valid']} | {c['n_adj']} | {c['n_proxy']} | "
                    f"{aw} |")
            L.append("")
    # ---- delta vs baseline ----
    dl = res.get("delta_vs_baseline") or {}
    if dl.get("sims"):
        L += [
            "## Delta vs baseline run",
            "",
            f"Baseline: `{dl.get('baseline')}` "
            f"(generated {str(dl.get('baseline_generated_at'))[:10]}). "
            "Δ = this run − baseline.",
            "",
            "Canonical cells, baseline vs this run (side-by-side):",
            "",
            "| cell | base total | run total | base excess | "
            "run excess | base Sharpe | run Sharpe | base maxDD | "
            "run maxDD |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for key in sorted(dl["sims"]):
            d = dl["sims"][key]
            def _g(f):
                return d.get(f) or {}
            L.append(
                f"| {key} | {_pct(_g('total_ret').get('base'))} | "
                f"{_pct(_g('total_ret').get('run'))} | "
                f"{_pct(_g('excess').get('base'))} | "
                f"{_pct(_g('excess').get('run'))} | "
                f"{_f(_g('sharpe').get('base'))} | "
                f"{_f(_g('sharpe').get('run'))} | "
                f"{_pct(_g('maxdd').get('base'))} | "
                f"{_pct(_g('maxdd').get('run'))} |")
        L += [
            "",
            "Per-metric detail:",
            "",
            "| cell | metric | baseline | this run | Δ |",
            "|---|---|---|---|---|",
        ]
        for key in sorted(dl["sims"]):
            for f in ("total_ret", "bench_ret", "excess", "cagr",
                      "sharpe", "maxdd"):
                d = (dl["sims"][key] or {}).get(f)
                if not d:
                    continue
                bv = (_pct(d["base"]) if f != "sharpe"
                      else _f(d["base"]))
                rv = (_pct(d["run"]) if f != "sharpe"
                      else _f(d["run"]))
                dv = (_pct(d["delta"]) if f != "sharpe"
                      else _f(d["delta"]))
                L.append(f"| {key} | {f} | {bv} | {rv} | {dv} |")
        L.append("")
        grid_d = dl.get("grid") or {}
        if grid_d:
            deltas = [g["delta"] for g in grid_d.values()
                      if g.get("delta") is not None]
            canon = {k: g for k, g in grid_d.items()
                     if k.endswith(f"|g{CANON['gate']}|m{CANON['mos']}")}
            L += [
                "Grid (PIT leg) excess deltas: "
                f"mean {_pct(statistics.mean(deltas)) if deltas else '—'}"
                f" ({len(deltas)} cells), "
                f"max |Δ| {_pct(max((abs(x) for x in deltas), default=0))}"
                + (f"; canonical-cell Δ: " + "; ".join(
                    f"{k.split('|')[0]} {_pct(g['delta'])}"
                    for k, g in sorted(canon.items()))
                   if canon else ""),
                "",
            ]
    L += [
        "## Parameter audit — PIT universe grid (excess vs EW bench)",
        "",
    ]
    for scorer in sorted({k.split("|")[0] for k in grid}):
        L += [f"### scorer={scorer}", "",
              "| gate \\ mos | 0.70 | 0.77 | 0.85 | none |",
              "|---|---|---|---|---|"]
        for g in GRID_GATES:
            cells = []
            for mos in GRID_MOS:
                key = f"{scorer}|g{g}|m{mos}"
                s = grid.get(key) or {}
                cells.append(_pct(s.get("excess"))
                             if "excess" in s else "err")
            L.append(f"| {g:g} | " + " | ".join(cells) + " |")
        L.append("")
    L += [
        "Canonical cell = gate 60 / mos 0.77. A canonical value that "
        "is a local spike vs its neighbours suggests in-sample "
        "parameter selection.",
        "",
        "### Parameter position within the PIT grid",
        "",
        "| scorer | canonical excess | rank (of n) | grid max? | "
        "grid median excess |",
        "|---|---|---|---|---|",
    ]
    v = res.get("verdict") or {}
    for scorer in sorted((v.get("param_position") or {})):
        pp = v["param_position"][scorer]
        L.append(f"| {scorer} | {_pct(pp['canonical_excess'])} | "
                 f"{pp['rank_of_n']}/{pp['n_cells']} | "
                 f"{'yes' if pp['is_grid_max'] else 'no'} | "
                 f"{_pct(pp['median_excess'])} |")
    L += [
        "",
        "## Verdict vs live kill/promotion bars",
        "",
        "vi-paper.py kill criteria: (a) two consecutive refreshes "
        "where the paper book trails the EW scored-universe bench; "
        "(b) live score-vs-forward Spearman <= 0 for 2+ refreshes. "
        "PROMO_* bars govern shadow variants racing the live selector "
        "on the live (biased) universe — this PIT study does not "
        "enter that race; it bounds how much of the live book's "
        "measured edge is a universe artifact.",
        "",
        "| leg | trailing trail-qtrs | q-hit% | book-level kill signal |",
        "|---|---|---|---|",
    ]
    for key in sorted(v.get("kill_trail") or {}):
        t = v["kill_trail"][key]
        L.append(f"| {key} | {t['trailing_trail_quarters']} | "
                 f"{_pct(t.get('quarter_hit_rate'))} | "
                 f"{'YES' if t['book_level_kill_signal'] else 'no'} |")
    L += [
        "",
        "The Spearman criterion is IC-level and is not simulated "
        "here — see `vi-backtest-2026-12-13` for the 2025 decay "
        "evidence and the live ledger for the running streak. The "
        "trailing-streak column approximates criterion (a) at "
        "quarterly granularity on the PIT universe.",
        "",
    ]
    # overall read — assembled from computed values
    pit_v = sims.get("pit:v1abs") or {}
    pit_r = sims.get("pit:rank") or {}
    sbv = (res.get("survivorship_bound") or {})
    b_v1 = sbv.get("v1abs") or {}
    b_rk = sbv.get("rank") or {}
    trail_v1 = ((v.get("kill_trail") or {}).get("current80:v1abs")
                or {}).get("trailing_trail_quarters")
    pit_both_pos = bool(pit_v and pit_r) and all(
        (s.get("excess") or -1.0) > 0 for s in (pit_v, pit_r))
    read_bullets = [
        "- Read: a positive bound means the insample current-80 "
        "universe flattered measured excess; the absolute gap shows "
        "how much of the live book's headline return is universe "
        "composition rather than selection skill. "
        + ("Both PIT legs beat their own honest benches at the "
           "canonical cell, so the PIT universe alone does not trip "
           "the book-level kill criterion."
           if pit_both_pos else
           "At least one PIT leg does not beat its honest bench at "
           "the canonical cell — check the kill table."),
    ]
    if trail_v1 and trail_v1 >= 2:
        read_bullets.append(
            f"- Caution: the live-analog leg (current80:v1abs) "
            f"trails its bench for {trail_v1} consecutive quarters "
            "(criterion (a) territory if it persists at refresh "
            "granularity).")
    if pmode == "tr":
        dl = res.get("delta_vs_baseline") or {}
        ds = dl.get("sims") or {}
        ex_d = {k: (v or {}).get("excess", {}).get("delta")
                for k, v in ds.items()}
        sel_gap = sorted(
            ((s, c) for s, c in (res.get("tr_coverage") or {}).items()
             if c.get("n_selections") and c["src"] != "yahoo-adj"),
            key=lambda kv: -kv[1]["n_proxy"])
        gap_txt = ("; selected names off full adj coverage: "
                   + ", ".join(f"{s}({c['n_proxy']}d)"
                               for s, c in sel_gap)
                   if sel_gap else
                   "; every canonical selection is fully "
                   "Yahoo-adjclose covered")
        read_bullets.append(
            "- TR-vs-raw: total-return marking lifts every canonical "
            "cell's absolute return AND excess — the selector tilts "
            "toward dividend payers, so raw closes understated the "
            "book more than the bench. Excess deltas: "
            + ", ".join(f"{k} {_pct(d)}" for k, d in sorted(ex_d.items())
                        if d is not None)
            + ". See the delta + coverage sections for the exact "
            "assumption surface (the flat proxy touches bench names "
            "and pre-coverage head days" + gap_txt + ").")
    L += [
        "### Bottom line",
        "",
        f"- PIT-universe canonical book: v1abs excess "
        f"{_pct(pit_v.get('excess'))} (abs {_pct(pit_v.get('total_ret'))}"
        f", Sharpe {_f(pit_v.get('sharpe'))}, maxDD "
        f"{_pct(pit_v.get('maxdd'))}); rank excess "
        f"{_pct(pit_r.get('excess'))} (abs "
        f"{_pct(pit_r.get('total_ret'))}, Sharpe "
        f"{_f(pit_r.get('sharpe'))}, maxDD "
        f"{_pct(pit_r.get('maxdd'))}).",
        f"- Survivorship bound on excess: v1abs "
        f"{_f(b_v1.get('bound_pp'),1)}pp, rank "
        f"{_f(b_rk.get('bound_pp'),1)}pp; absolute-return gap "
        f"(current80 book − pit book): v1abs "
        f"{_f(b_v1.get('abs_ret_gap_pp'),1)}pp, rank "
        f"{_f(b_rk.get('abs_ret_gap_pp'),1)}pp.",
        *read_bullets,
        "",
        "## Method & caveats",
        "",
        "- Score dates: quarter-ends 2022-06-30..2026-09-30; entry at "
        "first trading day on/after (signal-close). Fundamentals: "
        "Yahoo annual timeseries, FY usable after 150d publication "
        "lag. Universe membership/turnover strictly PIT.",
        "- Prices: " + (
            "total-return index — Yahoo adjclose returns where the "
            "bar cache has real adjusted coverage, raw close + flat "
            f"{params.get('tr_proxy_yield') or 0:.0%}/yr dividend "
            "proxy elsewhere (see coverage table for the exact "
            "names/days). Delist freeze kept: TR returns stop at "
            "each symbol's last raw PIT row."
            if pmode == "tr" else
            "raw siamchart closes, no dividend/split adjustment "
            "-> levels understated ~TH div yield on BOTH legs; the "
            "survivorship bound (a difference) is robust to this."),
        "- Delist convention: series end -> freeze at last close until "
        "next rebalance (no terminal haircut).",
        "- PIT universe pool = historical SET50/SET100 members only "
        "(MAI/never-indexed names absent from set_pit_stocks).",
        "- Fundamentals availability is still current-state: Yahoo "
        "serves no data for long-delisted names, so PIT-only names "
        "that died before ~2021-22 largely can't be scored — the PIT "
        "bound is therefore a LOWER bound on true survivorship bias.",
        "- v1abs approximations vs live vi-score.py: insiders neutral "
        "0.3; 5y-div-yield proxied by div_consistency>0; margin-CV "
        "uses timeseries values live v1 lacks; FCF-depth yrs proxied "
        "by NI-year count.",
        "- Rank scores are computed within each leg's own candidate "
        "set per date (matches vi-backtest's within-universe ranking).",
        "",
    ]
    path.write_text("\n".join(L))


if __name__ == "__main__":
    sys.exit(main())
