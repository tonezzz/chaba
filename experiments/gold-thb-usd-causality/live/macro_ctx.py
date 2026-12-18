#!/usr/bin/env python3
"""Macro board snapshot for desk surfaces (BEN-2588).

Reads the lab's data/*.csv files (fetch_global_indexes*.py,
fetch_funds.py, fred_*, cot_*, news_sentiment_* outputs) and returns
compact per-series snapshots shared by set_stock_screen (wiki + CMS
pages) and forecast_report (TG desk digest) so every surface quotes
the same numbers.

Three layers:
  snapshot()  price series -> {key: {px, r5, above?, sma200?}}
              kind "eq" adds the SMA200 trend flag; kind "lvl" shows
              level only (rates/credit — r5 of a spread is noise)
  breadth()   fraction of equity series above SMA200 (global risk gauge)
  extras()    non-price signals: COT positioning z, news sentiment,
              GLD tonnes momentum

Run: imported, not executed.
"""
import csv
import math
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

# key -> (csv file, kind)   kind: "eq" sma200 flag, "px" level+r5,
# "lvl" level only
SERIES = {
    # --- US / AU anchors ---
    "SPX":    ("us_spx.csv",   "eq"),
    "VIX":    ("us_vix.csv",   "px"),
    "DXY":    ("dxy.csv",      "px"),
    "US10Y":  ("us10y.csv",    "lvl"),
    "ASX200": ("asx200.csv",   "eq"),
    "AUDUSD": ("audusd.csv",   "px"),
    # --- regional equity indexes (fetch_global_indexes wave-2 set) ---
    "SSE":    ("idx_sse.csv",     "eq"),
    "CSI300": ("idx_csi300.csv",  "eq"),
    "HSI":    ("idx_hsi.csv",     "eq"),
    "NKY":    ("idx_nikkei.csv",  "eq"),
    "TPX":    ("idx_topix.csv",   "eq"),
    "BSESN":  ("idx_sensex.csv",  "eq"),
    "NSEI":   ("idx_nifty.csv",   "eq"),
    "SX5E":   ("idx_stoxx50.csv", "eq"),
    "DAX":    ("idx_dax.csv",     "eq"),
    "UKX":    ("idx_ftse.csv",    "eq"),
    "FCHI":   ("idx_cac40.csv",   "eq"),
    "KS11":   ("idx_kospi.csv",   "eq"),
    "KOSPI2": ("idx_kospi200.csv", "eq"),
    "TWII":   ("idx_twii.csv",    "eq"),
    "TW50":   ("idx_tw50.csv",    "eq"),
    "EWT":    ("idx_mscitw.csv",  "eq"),
    "BVSP":   ("idx_bovespa.csv", "eq"),
    "URTH":   ("idx_msciw.csv",   "eq"),
    "EEM":    ("idx_msciem.csv",  "eq"),
    # --- FX crosses ---
    "USDJPY": ("fx_usdjpy.csv",  "px"),
    "USDCNY": ("fx_usdcny.csv",  "px"),
    "USDKRW": ("fx_usdkrw.csv",  "px"),
    "EURUSD": ("fx_eurusd.csv",  "px"),
    "EURTHB": ("fx_eurthb.csv",  "px"),
    # --- commodities / miners ---
    "XAU":    ("xau_usd.csv",    "px"),
    "XAG":    ("xag_usd.csv",    "px"),
    "WTI":    ("wti.csv",        "px"),
    "BRENT":  ("brent.csv",      "px"),
    "HG":     ("hg.csv",         "px"),
    "GDX":    ("gdx.csv",        "eq"),
    # --- crypto (fetch_crypto_bars.py, Binance USDT klines, OHLCV) ---
    # kind "px" — kept out of breadth() so crypto doesn't dilute the
    # global-equity SMA200 gauge
    "BTC":    ("btc_usdt.csv",   "px"),
    "ETH":    ("eth_usdt.csv",   "px"),
    # --- rates / credit (level only) ---
    "REAL10Y":  ("real10y.csv",          "lvl"),
    "BE10Y":    ("breakeven10y.csv",     "lvl"),
    "BAA10Y":   ("fred_BAA10Y.csv",      "lvl"),
    "HY_OAS":   ("fred_BAMLH0A0HYM2.csv", "lvl"),
    "STLFSI":   ("fred_STLFSI4.csv",      "lvl"),
}

PCT_SUFFIX = {"US10Y", "REAL10Y", "BE10Y", "BAA10Y", "HY_OAS"}
# explicit decimals for series the magnitude rules get wrong
DECIMALS = {"HG": 2, "STLFSI": 2}

# display grouping for the long-form pages (wiki/CMS)
GRP = {}
for _k in ("SPX", "VIX", "DXY", "US10Y", "ASX200", "AUDUSD"):
    GRP[_k] = "ANCHOR"
for _k in ("SSE", "CSI300", "HSI", "NKY", "TPX", "BSESN", "NSEI",
           "SX5E", "DAX", "UKX", "FCHI", "KS11", "KOSPI2", "TWII",
           "TW50", "EWT", "BVSP", "URTH", "EEM"):
    GRP[_k] = "IDX"
for _k in ("USDJPY", "USDCNY", "USDKRW", "EURUSD", "EURTHB"):
    GRP[_k] = "FX"
for _k in ("XAU", "XAG", "WTI", "BRENT", "HG", "GDX"):
    GRP[_k] = "CMD"
for _k in ("BTC", "ETH"):
    GRP[_k] = "CRYPTO"
for _k in ("REAL10Y", "BE10Y", "BAA10Y", "HY_OAS", "STLFSI"):
    GRP[_k] = "RATE"


def groups(snap=None):
    """-> {grp: [seg,...]} for the long-form market-context section."""
    snap = snap if snap is not None else snapshot()
    out = {}
    for k, d in snap.items():
        out.setdefault(GRP.get(k, "?"), []).append(seg(k, d))
    return out


def _load(path):
    """-> [(date, close)] — schema-agnostic: any CSV with date+close
    columns (2-col, OHLC, OHLCV all work via DictReader)."""
    rows = []
    try:
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                try:
                    rows.append((r.get("date") or "",
                                 float(r["close"])))
                except (TypeError, ValueError, KeyError):
                    pass
    except OSError:
        return []
    return rows


def snapshot():
    """-> {key: {px, r5?, above?, sma200?}} — {} entries skipped when
    the file is missing/thin."""
    out = {}
    for key, (fname, kind) in SERIES.items():
        rows = _load(DATA / fname)
        if len(rows) < 30:
            continue
        closes = [c for _, c in rows[-220:]]
        px = closes[-1]
        d = {"px": px, "kind": kind}
        if kind in ("px", "eq") and len(closes) >= 6:
            d["r5"] = px / closes[-6] - 1
        if kind == "eq" and len(closes) >= 200:
            sma = sum(closes[-200:]) / 200
            d["sma200"] = sma
            d["above"] = px > sma
        out[key] = d
    return out


_GDX_POS_CACHE = None


def gdx_ratio_pos():
    """{date: GDX/XAU ratio position vs trailing-200d mean - 1}.

    Miner-leverage regime (OPS-0121): miners rich vs gold (rpos>=0)
    marks an equity-beta-driven gold bid; cheap (rpos<0) marks a
    'pure' bid. Min 60 bars of ratio history before scoring.
    """
    global _GDX_POS_CACHE
    if _GDX_POS_CACHE is not None:
        return _GDX_POS_CACHE
    gx = dict(_load(DATA / "gdx.csv"))
    xx = dict(_load(DATA / "xau_usd.csv"))
    dates = sorted(set(gx) & set(xx))
    ratio = {d: gx[d] / xx[d] for d in dates}
    out = {}
    for i, d in enumerate(dates):
        if i < 60:
            continue
        win = [ratio[t] for t in dates[max(0, i - 199):i + 1]]
        out[d] = ratio[d] / (sum(win) / len(win)) - 1
    _GDX_POS_CACHE = out
    return out


def breadth(snap=None):
    """Global equity risk gauge: fraction of 'eq' series above SMA200."""
    snap = snap if snap is not None else snapshot()
    eq = [d for k, d in snap.items()
          if SERIES.get(k, (None, ""))[1] == "eq" and "above" in d]
    if not eq:
        return None
    n = sum(1 for d in eq if d["above"])
    return {"n_above": n, "n_total": len(eq)}


def _fmt_px(px):
    if px >= 1000:
        return f"{px:,.0f}"
    if px >= 100:
        return f"{px:,.1f}"
    if px >= 10:
        return f"{px:,.2f}"
    return f"{px:,.4f}"


def fmt(key, d):
    if key in PCT_SUFFIX:
        return f"{d['px']:.2f}%"
    dec = DECIMALS.get(key)
    if dec is not None:
        return f"{d['px']:,.{dec}f}"
    return _fmt_px(d["px"])


def seg(key, d):
    """One-line segment: 'SPX 7,197 +2.1% <sma200' / 'BAA10Y 1.65%'."""
    s = f"{key} {fmt(key, d)}"
    if d.get("r5") is not None:
        s += f" {d['r5'] * 100:+.1f}%"
    if "above" in d:
        s += ">sma200" if d["above"] else "<sma200"
    return s


# ---------- extras: non-price signals ----------

def _cot(fname):
    """COT managed-money net (long-short) latest + z vs trailing 52
    weekly reports. Returns display string or None."""
    path = DATA / fname
    try:
        with open(path, newline="") as f:
            rows = [r for r in csv.DictReader(f)
                    if r.get("mm_long") and r.get("mm_short")]
    except OSError:
        return None
    if len(rows) < 10:
        return None
    nets = [int(r["mm_long"]) - int(r["mm_short"]) for r in rows]
    last = nets[-1]
    win = nets[-53:-1] or nets[:-1]
    mu = sum(win) / len(win)
    var = sum((x - mu) ** 2 for x in win) / len(win)
    sd = math.sqrt(var) or 1
    z = (last - mu) / sd
    return f"{last / 1000:+.0f}k z{z:+.1f}"


def _sent(fname, label):
    """Latest news-sentiment score -> 'XAU +0.33'."""
    try:
        with open(DATA / fname, newline="") as f:
            rr = list(csv.DictReader(f))
        if not rr:
            return None
        s = float(rr[-1]["score"])
        return f"{label} {s:+.2f}"
    except Exception:
        return None


def _gld_tonnes():
    """GLD tonnes held + 20-observation momentum -> 'GLD 1029t +2.1%'."""
    try:
        with open(DATA / "gld_flows.csv", newline="") as f:
            rr = [r for r in csv.DictReader(f) if r.get("tonnes")]
        t = [float(r["tonnes"]) for r in rr]
        if len(t) < 25:
            return None
        mom = t[-1] / t[-21] - 1
        return f"{t[-1]:,.0f}t {mom * 100:+.1f}%"  # consumer adds GLD
    except Exception:
        return None


def _gold_silver_ratio(snap):
    """XAU/XAG spot ratio level + 5d change."""
    xau = _load(DATA / "xau_usd.csv")
    xag = _load(DATA / "xag_usd.csv")
    if len(xau) < 10 or len(xag) < 10:
        return None
    # align on common dates
    xa = {d: c for d, c in xau}
    pairs = [(d, xa[d] / c) for d, c in xag if d in xa]
    if len(pairs) < 10:
        return None
    ratio = pairs[-1][1]
    r5 = ratio / pairs[-6][1] - 1 if len(pairs) >= 6 else None
    s = f"GSR {ratio:.1f}"
    if r5 is not None:
        s += f" {r5 * 100:+.1f}%"
    return s


def extras(snap=None):
    """-> {group: display_string} for the macro board."""
    snap = snap if snap is not None else snapshot()
    out = {}
    br = breadth(snap)
    if br:
        out["BREADTH"] = f"{br['n_above']}/{br['n_total']} eq>sma200"
    gsr = _gold_silver_ratio(snap)
    if gsr:
        out["GSR"] = gsr
    cot = []
    for label, fn in (("GC", "cot_gc.csv"), ("SI", "cot_si.csv")):
        v = _cot(fn)
        if v:
            cot.append(f"{label} {v}")
    if cot:
        out["COT"] = " ".join(cot)
    sent = [s for s in (_sent("news_sentiment_xau.csv", "XAU"),
                        _sent("news_sentiment_set.csv", "SET"),
                        _sent("news_sentiment_thb.csv", "THB"))
            if s]
    if sent:
        out["SENT"] = " ".join(sent)
    gld = _gld_tonnes()
    if gld:
        out["GLD"] = gld
    return out
