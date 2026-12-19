#!/usr/bin/env python3
"""News-sentiment OVERLAY/GATE eval — card god-news-event-overlay (OPS-2456).

Prior art: sentiment-backfill-backtest (OPS-2290) answered "is sentiment a
directional signal?" — NO on SET, weak-n.s. on gold. This eval asks the
overlay question the card specifies: does sentiment help as a REGIME GATE /
sizing filter on top of existing Gods, not as a signal?

Pre-registered tests (card spec):
  A) VOL REGIME   : does extreme/bearish news sentiment predict higher
                    FORWARD realized volatility? (sizing-filter hypothesis)
  B) DIVERGENCE   : does price-up + sentiment-down precede reversals?
  C) GATE         : sentiment overlay on MAI dual-mom (wave-1 God,
                    live/set_paper_trade.py D_dual_mom rule) and on
                    sector-mom12 (live/set_sector_paper.py variant) —
                    capture/drawdown vs the ungated baseline.

Data: data/news_sentiment_{xau,thb,set}_hist.csv — GDELT timeline-tone
backfill 2021-01-01-> (source=gdelt_timeline). HONESTY SEAM: this is a
DIFFERENT construct than the live Google-News-RSS + lexicon series
(docs/ssot/jobs/lab/2026-12-13-news-sentiment-backfill.yml); results are
construct-specific and do not transfer to the live scorer.

Lookahead discipline (same as set_backtest.load_sentiment): the sentiment
row dated T is usable for T+1 decisions only — the series is ffilled onto
the asset's trading calendar then shifted(1). Rows with n_headlines==0
are treated as MISSING (no coverage), not neutral: they are masked before
the ffill so the prior scored day carries forward.

xau caveat: the GDELT gold-tone series is bullish-skewed (mean +0.20,
min -0.17, ~zero days <= -0.10), so "extreme negative" barely exists in
absolute terms — for xau the relative states (bottom-decile / z<-1 vs
trailing year) are the operative read. thb/set have real negative tails.

Multiple comparisons: ~4 assets x ~5 states x 3 horizons for (A), 4 assets
x 2 divergences x 3 horizons for (B), ~10 strategy variants for (C). All
p-values are nominal; treat |t|>3 as interesting, not 0.05. Sentiment
regimes cluster, so n_episodes (run count) is the honest effective-n.

Usage (on tony-dell, scratch copy of research/+live/):
  .venv/bin/python research/sentiment_overlay_eval.py \
      --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --out /tmp/sent_overlay_results.json

Sentiment source (card mddb-market-sentiment-doc-is-rolling-1-d-c5888d):
  --sentiment-source hist-csv (default) reads the GDELT backfill
  news_sentiment_{xau,thb,set}_hist.csv — the construct this eval was
  pre-registered on. --sentiment-source mddb rebuilds the LIVE
  lexicon/llm construct from the append-only MDDB docs
  ada-cms-automation/market-sentiment-YYYY-MM-DD (meta history_date,
  series=market-sentiment) — the re-test path that needs no local
  sentiment files. The live series only started accumulating
  ~2026-12-05/13, so the mddb re-test reports 'insufficient coverage'
  until ~200 scored days exist (~mid-2026); that is the honest gate,
  not a bug.
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT / "live"))

COST = 0.0015  # per unit weight, matches set_backtest.py / set_sector_paper.py


# ------------------------------------------------------------------ data --

def load_px(data, fn, col="close"):
    df = pd.read_csv(data / fn, parse_dates=["date"])
    return df.set_index("date")[col].astype(float).sort_index()


def load_sent_hist(data, fn):
    """Raw sentiment hist CSV -> score Series indexed by score date.
    n_headlines==0 rows masked as missing (no coverage != neutral)."""
    p = data / fn
    if not p.exists():
        return None
    s = pd.read_csv(p, parse_dates=["date"])
    s = s.dropna(subset=["score"])
    if "n_headlines" in s.columns:
        s = s[s["n_headlines"].fillna(0).astype(float) > 0]
    return s.set_index("date")["score"].astype(float).sort_index()


SENTIMENT_COLLECTION = "ada-cms-automation"
HISTORY_KEY_PREFIX = "market-sentiment-"


def load_sent_mddb(base=None, timeout=30):
    """Live-construct sentiment from the append-only MDDB history docs.

    Returns {asset: score Series indexed by score date} for
    xau/thb/set, or {asset: None} for assets with no coverage. Docs are
    'market-sentiment-YYYY-MM-DD' in ada-cms-automation carrying meta
    history_date + series=market-sentiment; per-asset presence in the
    body is the coverage signal (partial docs simply lack the assets
    not scored that run — same semantics as the n_headlines>0 mask in
    load_sent_hist). Raises on transport/parse failure of the search
    itself — callers decide whether that is fatal."""
    base = (base or os.environ.get("MDDB_CMS_URL")
            or os.environ.get("MDDB_BASE_URL")
            or "http://100.102.134.91:11027").rstrip("/")
    url = base if base.endswith("/v1") else base + "/v1"
    pts = {a: {} for a in ("xau", "thb", "set")}
    offset = 0
    while True:
        payload = {"collection": SENTIMENT_COLLECTION, "query": "",
                   "limit": 500, "offset": offset,
                   "filter": {"history_date": {"exists": True}}}
        req = urllib.request.Request(
            f"{url}/search", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        docs = json.load(urllib.request.urlopen(req, timeout=timeout))
        if isinstance(docs, dict):
            docs = docs.get("results") or docs.get("documents") or []
        if not docs:
            break
        for d in docs:
            key = d.get("key") or ""
            if not key.startswith(HISTORY_KEY_PREFIX):
                continue
            try:
                data = json.loads(d.get("contentMd") or "{}")
            except json.JSONDecodeError:
                continue
            date = str(data.get("date") or "")[:10]
            if not re.match(r"\d{4}-\d{2}-\d{2}$", date):
                continue
            for a in pts:
                v = data.get(a)
                if not isinstance(v, dict):
                    continue
                try:
                    pts[a][date] = float(v["score"])
                except (KeyError, TypeError, ValueError):
                    pass
        offset += len(docs)
        if len(docs) < 500:
            break
    out = {}
    for a, v in pts.items():
        if not v:
            out[a] = None
            continue
        s = pd.Series(v).sort_index()
        s.index = pd.to_datetime(s.index)
        out[a] = s.astype(float)
    return out


def align_sent(sent, index):
    """ffill onto trading calendar, shift(1): row T usable for T+1 only."""
    if sent is None:
        return None
    return sent.reindex(index, method="ffill").shift(1)


# ------------------------------------------------------- A) vol regime ----

def fwd_std(ret, h):
    """Std of the NEXT h daily returns, indexed at t (uses t+1..t+h).
    0-fill cumsums + finite-count guard: windows with any NaN are
    skipped via the n<h check."""
    r = ret.to_numpy(dtype=float)
    ok = np.isfinite(r)
    rf = np.where(ok, r, 0.0)
    c = np.concatenate([[0.0], np.cumsum(rf)])
    c2 = np.concatenate([[0.0], np.cumsum(rf * rf)])
    cn = np.concatenate([[0], np.cumsum(ok.astype(int))])
    out = np.full(len(r), np.nan)
    for i in range(len(r) - h):
        j = i + 1 + h
        n = cn[j] - cn[i + 1]
        if n < h:
            continue
        s1 = c[j] - c[i + 1]
        s2 = c2[j] - c2[i + 1]
        var = s2 / n - (s1 / n) ** 2
        out[i] = np.sqrt(max(var, 0.0))
    return pd.Series(out, index=ret.index)


def fwd_abs(ret, h):
    r = np.abs(ret.to_numpy(dtype=float))
    ok = np.isfinite(r)
    c = np.concatenate([[0.0], np.cumsum(np.where(ok, r, 0.0))])
    cn = np.concatenate([[0], np.cumsum(ok.astype(int))])
    out = np.full(len(r), np.nan)
    for i in range(len(r) - h):
        j = i + 1 + h
        n = cn[j] - cn[i + 1]
        if n < h:
            continue
        out[i] = (c[j] - c[i + 1]) / n
    return pd.Series(out, index=ret.index)


def sentiment_states(sent):
    """State flags on a contiguous covered sentiment series.
    Relative states use trailing 252d (min 60) so they adapt to each
    series' own level — required for the bullish-skewed xau series."""
    roll = sent.rolling(252, min_periods=60)
    z = (sent - roll.mean()) / roll.std()
    pct = sent.rolling(252, min_periods=60).apply(
        lambda w: float((w[:-1] < w[-1]).mean()), raw=True)
    return {
        "abs_neg10": sent <= -0.10,
        "abs_neg20": sent <= -0.20,
        "rel_low10": pct <= 0.10,
        "z_neg1": z <= -1.0,
        "rel_high90": pct >= 0.90,  # symmetry: does GOOD news calm vol?
    }


def n_episodes(mask):
    """Runs of consecutive True — honest effective-n for clustered
    sentiment regimes."""
    m = mask.fillna(False).astype(int).to_numpy()
    if len(m) == 0:
        return 0
    return int(np.sum(np.diff(np.concatenate([[0], m, [0]])) == 1))


def welch(a, b):
    """Welch t-test p-value, None when degenerate (keeps JSON clean)."""
    if len(a) < 2 or len(b) < 2 or a.std() == 0 or b.std() == 0:
        return None
    return round(float(stats.ttest_ind(a, b, equal_var=False)[1]), 5)


def vol_block(ret, sent):
    """Test A for one asset, restricted to sentiment-covered days."""
    cov = sent.notna()
    if cov.sum() < 200:
        return {"error": "insufficient coverage", "n": int(cov.sum())}
    ret_c = ret[cov]
    sent_c = sent[cov]
    states = sentiment_states(sent_c)
    out = {}
    for h in (5, 10, 21):
        fv = fwd_std(ret, h).reindex(ret_c.index)
        fa = fwd_abs(ret, h).reindex(ret_c.index)
        med = fv.median()
        for name, m0 in states.items():
            m = m0.reindex(ret_c.index).fillna(False)
            a = fv[m & fv.notna()]
            b = fv[~m & fv.notna()]
            if len(a) < 15:
                continue
            p = welch(a, b)
            out[f"h{h}_{name}"] = {
                "n_days": int(len(a)),
                "n_episodes": n_episodes(m),
                "fv_mean_state": round(float(a.mean()), 6),
                "fv_mean_rest": round(float(b.mean()), 6),
                "fv_ratio": round(float(a.mean() / b.mean()), 3)
                if b.mean() else None,
                "p_fv_gt_median": round(float((fv[m] > med).mean()), 3),
                "p_fv_gt_median_rest": round(float((fv[~m] > med).mean()), 3),
                "welch_p": p,
                "absret_mean_state": round(float(fa[m].mean()), 6),
                "absret_mean_rest": round(float(fa[~m].mean()), 6),
            }
    return out


# ----------------------------------------------------- B) divergence ------

def fwd_ret(px, h):
    """Forward h-day aligned-price return, indexed at t."""
    return px.shift(-h) / px - 1.0


def divergence_block(apx, sent):
    """Test B. apx = sentiment-aligned price index (for thb: baht
    strength = 1/usd_thb so 'price up' = the direction sentiment calls
    bullish). Divergence = aligned 10d momentum > 0 while sentiment < 0
    (news flow disagrees with the trend); mirror for momentum < 0 &
    sentiment > 0. Contrast = same momentum sign, sentiment agreeing."""
    cov = sent.notna()
    if cov.sum() < 200:
        return {"error": "insufficient coverage", "n": int(cov.sum())}
    mom10 = apx.pct_change(10)
    out = {}
    for h in (5, 10, 21):
        fr = fwd_ret(apx, h)
        div_up = ((mom10 > 0) & (sent < 0)).reindex(fr.index).fillna(False)
        div_dn = ((mom10 < 0) & (sent > 0)).reindex(fr.index).fillna(False)
        base_up = ((mom10 > 0) & (sent >= 0)).reindex(fr.index).fillna(False)
        base_dn = ((mom10 < 0) & (sent <= 0)).reindex(fr.index).fillna(False)
        covm = cov.reindex(fr.index).fillna(False)
        for tag, m, bm in (("up_bear", div_up, base_up),
                           ("dn_bull", div_dn, base_dn)):
            m = m & covm
            bm = bm & covm
            a = fr[m & fr.notna()]
            bb = fr[bm & fr.notna()]
            if len(a) < 15:
                continue
            p = welch(a, bb)
            out[f"h{h}_{tag}"] = {
                "n_events": int(len(a)),
                "n_episodes": n_episodes(m),
                "fwd_mean": round(float(a.mean()), 5),
                "fwd_median": round(float(a.median()), 5),
                "p_fwd_neg": round(float((a < 0).mean()), 3),
                "base_n": int(len(bb)),
                "base_mean": round(float(bb.mean()), 5),
                "base_p_fwd_neg": round(float((bb < 0).mean()), 3),
                "welch_p": p,
            }
    return out


# ------------------------------------------------- C1) MAI dual-mom gate --

def simulate_sized(df, entry_ok, weight_fn, exit_fn):
    """Fractional-weight variant of set_backtest.simulate() (close fill).

    Signal at close of day i sets state; day i+1 earns w_i * ret where
    w_i is the target weight decided at close i-1... i.e. held[i] =
    w_target[i-1], same one-day lag as simulate(). Costs = COST x
    |delta w| per transition (0.15%/unit, sector-ledger convention).
    Returns (equity array, held-weight array)."""
    px = df["px"].to_numpy(dtype=float)
    n = len(px)
    rets = np.zeros(n)
    rets[1:] = px[1:] / px[:-1] - 1.0

    w_target = np.zeros(n)
    cur = False
    for i in range(n):
        r = df.iloc[i]
        if not cur and entry_ok(r):
            cur = True
        elif cur and exit_fn(r):
            cur = False
        w_target[i] = weight_fn(r) if cur else 0.0

    held = np.concatenate([[0.0], w_target[:-1]])
    gross = np.cumprod(1.0 + held * rets)
    trans = np.abs(np.diff(np.concatenate([[0.0], held])))
    eq = gross * np.cumprod(1.0 - COST * trans)
    return eq, held


def perf(eq, idx):
    eq = np.asarray(eq, dtype=float)
    dr = pd.Series(np.diff(np.log(eq)), index=idx[1:])
    yrs = (idx[-1] - idx[0]).days / 365.25
    tot = eq[-1] / eq[0] - 1.0
    cagr = (1 + tot) ** (1 / yrs) - 1 if yrs > 0 else np.nan
    sharpe = dr.mean() / dr.std() * np.sqrt(252) if len(dr) > 2 and dr.std() else np.nan
    peak = np.maximum.accumulate(eq)
    return {
        "ret_pct": round(float(tot) * 100, 2),
        "cagr_pct": round(float(cagr) * 100, 2) if np.isfinite(cagr) else None,
        "sharpe": round(float(sharpe), 2) if np.isfinite(sharpe) else None,
        "maxdd_pct": round(float((eq / peak - 1).min()) * 100, 2),
    }


_SENT_DEFAULT = object()  # sentinel: load the default hist CSV


def mai_gate_block(data, sent_raw=_SENT_DEFAULT):
    """Test C1: sentiment overlays on MAI D_dual_mom, covered window
    (fresh flat start at sentiment coverage, same convention as
    set_backtest.py 'cov' window). sent_raw overrides the default
    news_sentiment_set_hist.csv load (mddb source passes the live
    construct series; explicit None = no coverage, NOT a CSV fallback —
    mixing constructs would corrupt the eval)."""
    import set_backtest as sb
    sb.DATA = data  # point the imported module at --data

    mai = load_px(data, "mai.csv")
    thb = load_px(data, "usd_thb.csv")
    df = sb.prep(mai, thb)
    if sent_raw is _SENT_DEFAULT:
        sent_raw = load_sent_hist(data, "news_sentiment_set_hist.csv")
    sent = align_sent(sent_raw, df.index)
    if sent is None or sent.notna().sum() < 200:
        return {"error": "insufficient set sentiment coverage"}
    df["sent"] = sent
    cov = df[df["sent"].notna()]
    idx = cov.index

    def dm_entry(r):
        return (not np.isnan(r.get("mom6m", np.nan))
                and r["mom6m"] > 0
                and r.get("thb_mom6m", 0) < 0)

    def px_below_sma(r):
        return bool(r["px"] < r["sma200"])

    def s(r):
        v = r.get("sent")
        return np.nan if v is None else float(v)

    def sent_ok(r, floor):
        v = s(r)
        return pd.isna(v) or v >= -floor

    variants = {}

    def norm(m):
        """set_backtest.simulate() keys -> perf() key names."""
        sh = m.get("sharpe")
        return {
            "ret_pct": round(m["ret"] * 100, 2),
            "cagr_pct": round(m["cagr"] * 100, 2)
            if m.get("cagr") is not None else None,
            "sharpe": round(float(sh), 2)
            if sh is not None and np.isfinite(sh) else None,
            "maxdd_pct": round(m["maxdd"] * 100, 2),
            "trades": m.get("trades"),
            "win": m.get("win"),
        }

    variants["D_dual_mom"] = norm(sb.simulate(
        cov, dm_entry, lambda r, h: px_below_sma(r)))
    for fl in (0.10, 0.20):
        variants[f"F_sentgate_{int(fl * 100)}"] = norm(sb.simulate(
            cov,
            lambda r, fl=fl: dm_entry(r) and sent_ok(r, fl),
            lambda r, h, fl=fl: px_below_sma(r) or not sent_ok(r, fl)))
    # NEW overlay variants (this card's hypotheses)
    variants["entry_veto_tail20"] = norm(sb.simulate(
        cov,
        lambda r: dm_entry(r) and sent_ok(r, 0.20),
        lambda r, h: px_below_sma(r)))
    variants["divgate_sent_nonneg"] = norm(sb.simulate(
        cov,
        lambda r: dm_entry(r) and (pd.isna(s(r)) or s(r) >= 0),
        lambda r, h: px_below_sma(r)))
    # sizing overlay: 1.0 normal, 0.5 when sentiment < 0, flat when
    # sent <= -0.20 (tail) or px < sma200 or signal off
    eq, held = simulate_sized(
        cov,
        lambda r: dm_entry(r) and sent_ok(r, 0.20),
        lambda r: 0.5 if (pd.notna(s(r)) and s(r) < 0) else 1.0,
        lambda r: px_below_sma(r) or not sent_ok(r, 0.20))
    m = perf(eq, idx)
    m["avg_exposure"] = round(float(held.mean()), 3)
    variants["size_sent"] = m

    px = cov["px"]
    bh_ret = float(px.iloc[-1] / px.iloc[0] - 1)
    d_ret = variants["D_dual_mom"]["ret_pct"] / 100
    for k, mm in variants.items():
        if "ret_pct" in mm:
            mm["delta_ret_vs_D_pp"] = round(
                (mm["ret_pct"] / 100 - d_ret) * 100, 2)
            mm["delta_maxdd_vs_D_pp"] = round(
                mm["maxdd_pct"] - variants["D_dual_mom"]["maxdd_pct"], 2)
    variants["E_buy_hold"] = {
        "ret_pct": round(bh_ret * 100, 2),
        "bh_over_D_ret": round(bh_ret / d_ret, 3) if d_ret else None,
    }
    return {"window": [str(idx[0].date()), str(idx[-1].date())],
            "n_days": int(len(idx)),
            "coverage_from": str(sent.first_valid_index().date()),
            "variants": variants}


# --------------------------------------------- C2) sector-mom12 gate -----

def sector_gate_block(data, sent_raw):
    """Test C2: sentiment gate on sector-mom12 (fine-sector top-tercile
    momentum; registered variant carries the regime6m gate)."""
    import set_sector_rotation as sr
    import set_sector_paper as sp

    sectors = {}
    for _, r in pd.read_csv(data / "set_pit_sectors.csv").iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}
    uni = sr.load_symbols(data, "set_pit_stocks")
    want = set(uni) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, "set_pit_stocks", want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    G, cnt, R = sr.build_group_returns(P, L, uni, sectors, "sector", me, 2)
    ew_all = sr.ew_all_monthly(R, uni, me)

    # sentiment on the SET trading calendar, shifted 1 day (T -> T+1)
    sent_cal = align_sent(sent_raw, cal)
    if sent_cal is None or sent_cal.notna().sum() < 200:
        return {"error": "insufficient set sentiment coverage"}
    sent_me = sent_cal.reindex(me, method="ffill")

    def run_gated(start, end, regime6m, sent_floor):
        """set_sector_paper.run() + optional sentiment flat-month gate:
        flat when month-end (shifted) sentiment < -sent_floor."""
        mkt_me = pd.Series(
            [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
             if i > 0 else np.nan for i, d in enumerate(me)],
            index=me)
        mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
            np.prod, raw=True) - 1
        eq = beq = eweq = 1.0
        prev_w = {}
        rows = []
        for k in range(len(me) - 1):
            d, dn = me[k], me[k + 1]
            if d < pd.Timestamp(start) or d > pd.Timestamp(end):
                continue
            sig = sr.momentum(G, d, 12)
            top = sp.tercile_top(sig) if sig is not None else []
            regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
            invest = bool(top) and (regime_up or not regime6m)
            sent_block = False
            if invest and sent_floor is not None:
                sv = sent_me.get(d, np.nan)
                sent_block = bool(np.isfinite(sv) and sv < -sent_floor)
            invest = invest and not sent_block
            w = {g: 1.0 / len(top) for g in top} if invest else {}
            to = sum(abs(w.get(g, 0.0) - prev_w.get(g, 0.0))
                     for g in set(w) | set(prev_w))
            eq *= 1 - COST * to
            prev_w = w
            nxt = G.loc[dn]
            vals = [nxt[g] for g in top if np.isfinite(nxt.get(g, np.nan))]
            port_r = float(np.mean(vals)) if invest and vals else 0.0
            eq *= 1 + port_r
            beq *= 1 + float(bench.loc[dn] / bench.loc[d] - 1)
            ewv = ew_all.get(dn, np.nan)
            eweq *= 1 + (float(ewv) if np.isfinite(ewv) else 0.0)
            rows.append(dict(date=str(d.date()), eq=eq, beq=beq,
                             ew_eq=eweq, invested=int(invest),
                             sent_block=int(sent_block),
                             regime_up=int(regime_up)))
        return pd.DataFrame(rows)

    def summarize(led):
        if led.empty:
            return {"error": "no rows"}
        eqs = led["eq"].astype(float)
        beqs = led["beq"].astype(float)
        ews = led["ew_eq"].astype(float)
        dr = eqs.pct_change().dropna()
        yrs = (pd.Timestamp(led["date"].iloc[-1])
               - pd.Timestamp(led["date"].iloc[0])).days / 365.25
        return {
            "window": [led["date"].iloc[0], led["date"].iloc[-1]],
            "n_months": int(len(led)),
            "invested_months": int(led["invested"].sum()),
            "sent_blocked_months": int(led["sent_block"].sum()),
            "ret_pct": round(float(eqs.iloc[-1] - 1) * 100, 2),
            "cagr_pct": round(float(eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
            if yrs else None,
            "sharpe_m": round(float(dr.mean() / dr.std() * np.sqrt(12)), 2)
            if len(dr) > 2 and dr.std() else None,
            "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
            "bench_ret_pct": round(float(beqs.iloc[-1] - 1) * 100, 2),
            "ew_ret_pct": round(float(ews.iloc[-1] - 1) * 100, 2),
        }

    cov_start = str(sent_cal.first_valid_index().date())
    variants = {}
    for tag, reg, fl in [
        ("ungated", False, None),
        ("regime6m", True, None),
        ("regime6m_sentgate10", True, 0.10),
        ("regime6m_sentgate20", True, 0.20),
        ("ungated_sentgate10", False, 0.10),
    ]:
        led_full = run_gated("2005-01-01", str(me[-1].date()), reg, fl)
        led_cov = run_gated(cov_start, str(me[-1].date()), reg, fl)
        variants[tag] = {"full": summarize(led_full),
                         "cov": summarize(led_cov)}
        print(f"  sector {tag}: cov_ret={variants[tag]['cov'].get('ret_pct')}",
              flush=True)
    return {"coverage_from": cov_start,
            "note": "cov window = fresh-flat start at sentiment coverage; "
                    "full window carries position state from 2005",
            "variants": variants}


# ------------------------------------------------------------------ main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--sentiment-source", choices=["hist-csv", "mddb"],
                    default="hist-csv",
                    help="hist-csv = GDELT _hist.csv backfill (default, "
                         "the pre-registered construct); mddb = live "
                         "construct from market-sentiment-YYYY-MM-DD "
                         "docs (card mddb-market-sentiment-doc-is-"
                         "rolling-1-d-c5888d)")
    ap.add_argument("--mddb-url", default=None,
                    help="MDDB base for --sentiment-source mddb "
                         "(default: $MDDB_CMS_URL/$MDDB_BASE_URL or "
                         "idc03 :11027)")
    a = ap.parse_args()
    data = Path(a.data)
    use_mddb = a.sentiment_source == "mddb"

    res = {"card": "god-news-event-overlay",
           "construct": ("mddb_live_lexicon" if use_mddb
                         else "gdelt_timeline"),
           "sentiment_source": a.sentiment_source,
           "honesty": ("live RSS+lexicon/llm construct persisted to MDDB "
                       "per-date docs; still accumulating (~200 scored "
                       "days needed for power); in-sample overlay eval; "
                       "nominal p-values only" if use_mddb else
                       "GDELT tone != live lexicon construct; in-sample "
                       "overlay eval; nominal p-values only")}

    mddb_sent = None
    mddb_err = None
    if use_mddb:
        try:
            mddb_sent = load_sent_mddb(a.mddb_url)
        except Exception as e:
            mddb_err = str(e)
            print(f"[mddb] sentiment fetch failed: {e}", file=sys.stderr)
            res["sentiment_source_error"] = mddb_err
        else:
            res["mddb_days"] = {
                k: (int(v.notna().sum()) if v is not None else 0)
                for k, v in mddb_sent.items()}

    # ---- A) vol regime + B) divergence on xau/thb/set/mai ----
    # aligned sign: +1 = the direction sentiment calls bullish
    # (thb sentiment +1 = baht appreciates = 1/usd_thb up)
    assets = {
        "xau": ("xau_usd.csv", +1, "news_sentiment_xau_hist.csv", "xau"),
        "thb": ("usd_thb.csv", -1, "news_sentiment_thb_hist.csv", "thb"),
        "set": ("set.csv", +1, "news_sentiment_set_hist.csv", "set"),
        "mai": ("mai.csv", +1, "news_sentiment_set_hist.csv", "set"),
    }
    testA, testB = {}, {}
    for name, (fn, sgn, sent_fn, sent_asset) in assets.items():
        px = load_px(data, fn)
        if use_mddb:
            sent_raw = (mddb_sent or {}).get(sent_asset)
            sent_label = (f"mddb:{SENTIMENT_COLLECTION}/{HISTORY_KEY_PREFIX}*"
                          + (f" ({mddb_err})" if mddb_err else ""))
        else:
            sent_raw = load_sent_hist(data, sent_fn)
            sent_label = sent_fn
        sent = align_sent(sent_raw, px.index)
        if sent is None or sent.notna().sum() < 200:
            testA[name] = {"error": "insufficient sentiment coverage"}
            testB[name] = {"error": "insufficient sentiment coverage"}
            continue
        ret = np.log(px).diff()  # log returns, returns.csv convention
        aligned_px = px if sgn > 0 else 1.0 / px
        testA[name] = {
            "sent_file": sent_label,
            "n_sent_days": int(sent.notna().sum()),
            "sent_mean": round(float(sent.mean()), 4),
            "sent_min": round(float(sent.min()), 4),
            "vol": vol_block(ret, sent),
        }
        testB[name] = divergence_block(aligned_px, sent)
        print(f"[A/B] {name}: sent_days={sent.notna().sum()} "
              f"vol_blocks={len(testA[name]['vol'])} "
              f"div_blocks={len(testB[name])}", flush=True)
    res["test_a_vol_regime"] = testA
    res["test_b_divergence"] = testB

    # ---- C) gates ----
    if use_mddb:
        sent_set_raw = (mddb_sent or {}).get("set")
    else:
        sent_set_raw = load_sent_hist(data, "news_sentiment_set_hist.csv")
    res["test_c1_mai_dual_mom"] = mai_gate_block(
        data, sent_raw=sent_set_raw)
    print("[C1] mai dual-mom done", flush=True)
    res["test_c2_sector_mom12"] = sector_gate_block(data, sent_set_raw)
    print("[C2] sector-mom12 done", flush=True)

    txt = json.dumps(res, indent=2)
    if a.out:
        Path(a.out).write_text(txt)
        print(f"wrote {a.out}")
    else:
        print(txt)


if __name__ == "__main__":
    main()
