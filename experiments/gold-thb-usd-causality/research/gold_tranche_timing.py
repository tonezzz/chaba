#!/usr/bin/env python3
"""Gold tranche-timing study for YLG spot gold (OPS-3537).

YLG Gold Wallet has no resting bids: tranche timing is the limit-order
problem. This script builds the THB-per-BG mark, then measures the
fill-vs-wait frontier for staggered buys: P(mark dips x% within h bars)
and the expected acquisition saving vs buy-now, conditioned on DXY trend,
the eval_steps bias state, and the live gold_dip dn_h5 score.
"""
from __future__ import annotations

import argparse
import json
import os
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

BG_OZ = 0.4729
OFFSETS = [0.005, 0.010, 0.015, 0.020, 0.030]
DAILY_HORIZONS = [1, 3, 5, 10, 20]
HOURLY_HORIZONS = [6, 12, 24, 72, 120, 240]
REGIME_LO, REGIME_HI = 30.90, 34.85
SPIKE, MED_N, HYST_BUF = 0.03, 20, 0.03
RT_COST_BP = 12.0


def data_dir() -> Path:
    if os.environ.get("GOLD_CAUSALITY_DATA"):
        return Path(os.environ["GOLD_CAUSALITY_DATA"])
    if os.environ.get("DATA_DIR"):
        return Path(os.environ["DATA_DIR"]) / "gold-thb-usd-causality" / "data"
    return Path(__file__).resolve().parents[1] / "data"


def signal_path() -> Path:
    if os.environ.get("GOLD_DIP_SIGNAL"):
        return Path(os.environ["GOLD_DIP_SIGNAL"])
    return Path.home() / "gold-eval" / "forecast" / "gold_dip_signal.jsonl"


def state_path() -> Path:
    if os.environ.get("GOLD_DIP_STATE"):
        return Path(os.environ["GOLD_DIP_STATE"])
    return Path.home() / "gold-eval" / "forecast" / "gold_dip_state.json"


def thb_hyst_state(thb: pd.Series, med: pd.Series, buf: float = HYST_BUF) -> pd.Series:
    state, out = None, []
    for t, m in zip(thb.values, med.values):
        if pd.isna(m):
            out.append(state)
            continue
        if t > m + buf:
            state = "above"
        elif t < m - buf:
            state = "below"
        out.append(state)
    return pd.Series(out, index=thb.index)


def bias_series(df: pd.DataFrame) -> pd.Series:
    acc = ((df["xau_ret5"] <= 0) & (df["thb_state"] == "below")
           & (df["thb_close"] <= REGIME_HI))
    dist = ((df["xau_ret5"] > SPIKE) & (df["thb_state"] == "above")
            & (df["thb_close"] >= REGIME_LO) & (df["thb_close"] <= REGIME_HI))
    out = pd.Series("HOLD", index=df.index, dtype=object)
    out[acc] = "ACCUMULATE"
    out[dist & ~acc] = "DISTRIBUTE"
    return out


def load_signal() -> pd.DataFrame:
    p = signal_path()
    if not p.exists():
        return pd.DataFrame(columns=["score", "ret5", "fired"])
    rows = []
    with p.open() as f:
        for line in f:
            try:
                o = json.loads(line)
            except json.JSONDecodeError:
                continue
            if o.get("leg") != "thb":
                continue
            rows.append({
                "date": pd.Timestamp(o["date"]),
                "score": o.get("score_dn_h5_pct"),
                "ret5": o.get("ret5"),
                "fired": bool(o.get("fired")),
            })
    if not rows:
        return pd.DataFrame(columns=["score", "ret5", "fired"])
    df = pd.DataFrame(rows).set_index("date").sort_index()
    return df[~df.index.duplicated(keep="last")]


def load_daily(data: Path) -> pd.DataFrame:
    xau = pd.read_csv(data / "xau_usd_ohlc.csv", parse_dates=["date"]).set_index("date")
    thb = pd.read_csv(data / "usd_thb.csv", parse_dates=["date"]).set_index("date")
    dxy = pd.read_csv(data / "dxy.csv", parse_dates=["date"]).set_index("date")["close"]
    x = xau.rename(columns={c: f"xau_{c}" for c in xau.columns})
    t = thb.rename(columns={c: f"thb_{c}" for c in thb.columns})
    df = x.join(t, how="inner").sort_index()
    df["dxy_close"] = dxy.reindex(df.index).ffill()
    df["xau_ret5"] = df["xau_close"] / df["xau_close"].shift(5) - 1
    df["thb_med20"] = df["thb_close"].rolling(MED_N).median()
    df["thb_state"] = thb_hyst_state(df["thb_close"], df["thb_med20"])
    df["bias"] = bias_series(df)
    df["dxy_ret20"] = df["dxy_close"].pct_change(20)
    df["dxy_trend"] = np.where(df["dxy_ret20"] > 0, "up", "down")
    df.loc[df["dxy_ret20"].isna(), "dxy_trend"] = "na"
    df["mark_close"] = df["xau_close"] * df["thb_close"] * BG_OZ
    df["mark_low"] = df["xau_low"] * df["thb_low"] * BG_OZ
    df["mark_low_cons"] = df["xau_low"] * df["thb_close"] * BG_OZ
    sig = load_signal()
    if not sig.empty:
        sig = sig.rename(columns={"score": "dn_score", "ret5": "sig_ret5"})
        df = df.join(sig, how="left")
    for c in ("dn_score", "sig_ret5", "fired"):
        if c not in df.columns:
            df[c] = np.nan if c != "fired" else False
    df["dn_fired"] = df["fired"].eq(True)
    df["dn_bin"] = pd.cut(
        df["dn_score"], bins=[-0.001, 0.5, 0.8, 0.9, 1.001],
        labels=["<0.50", "0.50-0.80", "0.80-0.90", ">=0.90"],
        include_lowest=True,
    ).astype(object)
    df.loc[df["dn_score"].isna(), "dn_bin"] = np.nan
    return df.loc["2015-01-01":].copy()


def load_1h(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df = df.set_index("ts").sort_index()
    return df.resample("1h").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )


def load_hourly(data: Path, daily: pd.DataFrame) -> pd.DataFrame:
    gc = load_1h(data / "gc_f_1h.csv")
    fx = load_1h(data / "thb_x_1h.csv")
    start = max(gc.index.min(), fx.index.min())
    end = min(gc.index.max(), fx.index.max())
    idx = pd.date_range(start=start, end=end, freq="1h", tz="UTC")
    gc = gc.reindex(idx)
    fx = fx.reindex(idx)
    h = pd.DataFrame(index=idx)
    h["gc_open"], h["gc_high"], h["gc_low"], h["gc_close"] = (
        gc["open"], gc["high"], gc["low"], gc["close"])
    h["fx_open"], h["fx_high"], h["fx_low"], h["fx_close"] = (
        fx["open"], fx["high"], fx["low"], fx["close"])
    h["mark_close"] = h["gc_close"] * h["fx_close"] * BG_OZ
    h["mark_low"] = h["gc_low"] * h["fx_low"] * BG_OZ
    h["mark_low_cons"] = h["gc_low"] * h["fx_close"] * BG_OZ
    feat = daily[["dxy_trend", "bias", "dn_bin", "dn_score", "sig_ret5", "dn_fired"]].copy()
    feat.index = feat.index.normalize()
    h["feat_date"] = (h.index - pd.Timedelta(days=1)).normalize().tz_localize(None)
    for col in feat.columns:
        h[col] = feat[col].reindex(h["feat_date"]).values
    return h.drop(columns=["feat_date"])


def future_windows(close: np.ndarray, low: np.ndarray, horizon: int) -> dict | None:
    close = np.asarray(close, dtype=float)
    low = np.asarray(low, dtype=float)
    n = len(close)
    m = n - horizon
    if m <= 0:
        return None
    cff = pd.Series(close).ffill().values
    windows = sliding_window_view(low, horizon)
    block = windows[1:]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        mins = np.nanmin(block, axis=1)
    end_close = cff[horizon:]
    ref = close[:m]
    valid = np.isfinite(ref) & np.isfinite(mins) & np.isfinite(end_close)
    return {"m": m, "ref": ref, "block": block, "mins": mins,
            "end_close": end_close, "valid": valid}


def offset_arrays(hz: dict, offset: float) -> dict:
    ref = hz["ref"]
    mins = hz["mins"]
    end_close = hz["end_close"]
    valid = hz["valid"]
    block = hz["block"]
    min_ratio = mins / ref
    end_ratio = end_close / ref
    fill = valid & (min_ratio <= (1.0 - offset) + 1e-12)
    threshold = ref * (1.0 - offset)
    mask = block <= threshold[:, None]
    first = np.argmax(mask, axis=1)
    wait = np.where(fill, first + 1, np.nan)
    purchase = np.where(fill, 1.0 - offset, end_ratio)
    edge_bp = (1.0 - purchase) * 1e4
    return {"valid": valid, "fill": fill, "wait": wait,
            "purchase": purchase, "edge_bp": edge_bp}


def stats_df(df: pd.DataFrame) -> dict | None:
    mask = df["valid"].values & np.isfinite(df["edge_bp"].values)
    if not mask.any():
        return None
    sub = df.loc[mask]
    fill = sub["fill"].values.astype(bool)
    edge = sub["edge_bp"].values.astype(float)
    wait = sub["wait"].values.astype(float)
    n = int(mask.sum())
    filled = fill & np.isfinite(wait)
    med_wait = float(np.nanmedian(wait[filled])) if filled.any() else None
    return {
        "n": n,
        "fill_rate": round(float(fill.mean()), 4),
        "med_wait": None if med_wait is None else round(med_wait, 1),
        "mean_edge_bp": round(float(edge.mean()), 2),
        "median_edge_bp": round(float(np.median(edge)), 2),
        "win_rate": round(float((edge > 0).mean()), 4),
        "mean_purchase_ratio": round(float(sub["purchase"].values.astype(float).mean()), 6),
    }


def group_stats(labels: np.ndarray, tmp: pd.DataFrame) -> dict:
    lab = pd.Series(labels, index=tmp.index)
    out = {}
    for cat in pd.unique(lab.dropna()):
        mask = (lab == cat).values
        s = stats_df(tmp.loc[mask])
        if s is not None:
            out[str(cat)] = s
    return out


def off_label(offset: float) -> str:
    return f"{offset * 100:g}%"


def compute_frontier(close, low, horizons, offsets, labels=None) -> dict:
    close = np.asarray(close, dtype=float)
    low = np.asarray(low, dtype=float)
    labels = labels or {}
    res = {}
    for h in horizons:
        hz = future_windows(close, low, h)
        if hz is None:
            continue
        hres = {"m": int(hz["m"]), "offsets": {}, "regimes": {d: {} for d in labels}}
        for off in offsets:
            st = offset_arrays(hz, off)
            tmp = pd.DataFrame({
                "valid": st["valid"], "fill": st["fill"], "wait": st["wait"],
                "purchase": st["purchase"], "edge_bp": st["edge_bp"],
            })
            hres["offsets"][off_label(off)] = {"overall": stats_df(tmp)}
            for dim, arr in labels.items():
                hres["regimes"][dim][off_label(off)] = group_stats(
                    np.asarray(arr)[: hz["m"]], tmp)
        res[str(h)] = hres
    return res


def slim_overall(frontier: dict) -> dict:
    return {h: {off: cell.get("overall") for off, cell in horizons.get("offsets", {}).items()}
            for h, horizons in frontier.items()}


def events_frame(df: pd.DataFrame, low_col: str = "mark_low") -> tuple[pd.DataFrame, dict]:
    out = pd.DataFrame({
        "key": df.index.astype(str),
        "mark_close": df["mark_close"].values,
        "mark_low": df[low_col].values,
        "dxy_trend": df["dxy_trend"].values,
        "bias": df["bias"].values,
        "dn_bin": df["dn_bin"].astype(object).values,
        "dn_score": df["dn_score"].values,
        "sig_ret5": df["sig_ret5"].values,
        "dn_fired": df["dn_fired"].values,
    }).reset_index(drop=True)
    labels = {
        "dxy_trend": out["dxy_trend"].values,
        "bias": out["bias"].values,
        "dn_bin": out["dn_bin"].values,
    }
    return out, labels


def eval_plans(frontier: dict, plans: list[dict]) -> list[dict]:
    rows = []
    for plan in plans:
        edge = 0.0
        detail = []
        for off, h, w in plan["tranches"]:
            st = frontier.get(str(h), {}).get("offsets", {}).get(off_label(off), {}).get("overall")
            e = st["mean_edge_bp"] if st else np.nan
            edge += w * (e if np.isfinite(e) else 0.0)
            detail.append({"offset": off_label(off), "h": h, "w": w, "edge_bp": e})
        rows.append({"name": plan["name"], "now_weight": plan.get("now", 0.0),
                     "edge_bp": round(edge, 2), "tranches": detail})
    return rows


def fmt_pct(x) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def fmt_bp(x) -> str:
    return "—" if x is None else f"{x:+.0f}"


def fmt_wait(x, unit: str) -> str:
    return "—" if x is None else f"{x:g}{unit}"


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join(["---"] * len(headers)) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def frontier_tables(frontier: dict, horizons: list[int], offsets: list[float], unit: str,
                    fill_title: str, edge_title: str, wait_title: str) -> tuple[str, str, str]:
    hlabels = [str(h) for h in horizons]
    offrows = [off_label(o) for o in offsets]
    fill_rows, edge_rows, wait_rows = [], [], []
    for off in offrows:
        frow, erow, wrow = [off], [off], [off]
        for h in hlabels:
            st = frontier.get(h, {}).get("offsets", {}).get(off, {}).get("overall")
            frow.append(fmt_pct(st["fill_rate"]) if st else "—")
            erow.append(fmt_bp(st["mean_edge_bp"]) if st else "—")
            wrow.append(fmt_wait(st["med_wait"], unit) if st else "—")
        fill_rows.append(frow); edge_rows.append(erow); wait_rows.append(wrow)
    cols = ["offset"] + [f"{h}{unit}" for h in horizons]
    return (md_table(cols, fill_rows), md_table(cols, edge_rows), md_table(cols, wait_rows))


def regime_table(frontier: dict, h: int, offsets: list[float], dims: list[str],
                 unit: str) -> str:
    order = {
        "dxy_trend": ["down", "up", "na"],
        "bias": ["ACCUMULATE", "HOLD", "DISTRIBUTE"],
        "dn_bin": ["<0.50", "0.50-0.80", "0.80-0.90", ">=0.90"],
    }
    rows = []
    for dim in dims:
        cats = []
        for off in offsets:
            regs = frontier.get(str(h), {}).get("regimes", {}).get(dim, {}).get(off_label(off), {})
            cats += list(regs.keys())
        def cat_key(cat, dim=dim):
            seq = order.get(dim, [])
            return (seq.index(cat) if cat in seq else len(seq), str(cat))
        for cat in sorted(set(cats), key=cat_key):
            row = [f"{dim}={cat}"]
            for off in offsets:
                st = frontier.get(str(h), {}).get("regimes", {}).get(dim, {}).get(off_label(off), {}).get(cat)
                row.append("—" if st is None else f"{st['fill_rate'] * 100:.0f}% / {st['mean_edge_bp']:+.0f}bp / {fmt_wait(st['med_wait'], unit)}")
            rows.append(row)
    return md_table(["regime"] + [off_label(o) for o in offsets], rows)


def sens_summary(daily: dict, hourly: dict, res: dict) -> str:
    ds = res.get("daily_low_sensitivity", {})
    hs = res.get("hourly_low_sensitivity", {})

    def primary(front, h, off):
        return front.get(str(h), {}).get("offsets", {}).get(off, {}).get("overall")

    def slim(front, h, off):
        return front.get(str(h), {}).get(off)

    def cell(st):
        return "—" if not st else f"{st['fill_rate'] * 100:.0f}%/{st['mean_edge_bp']:+.0f}bp"

    d5 = {"same-day lows": {off: primary(daily, 5, off) for off in ("0.5%", "1%", "2%")},
          "FX at close": {off: slim(ds.get("fx_close", {}), 5, off) for off in ("0.5%", "1%", "2%")},
          "one-factor min": {off: slim(ds.get("one_factor_min", {}), 5, off) for off in ("0.5%", "1%", "2%")}}
    h24 = {"same-hour lows": {off: primary(hourly, 24, off) for off in ("0.5%", "1%")},
           "FX at hour close": {off: slim(hs.get("fx_close", {}), 24, off) for off in ("0.5%", "1%")}}
    h120 = {"same-hour lows": {off: primary(hourly, 120, off) for off in ("0.5%", "1%")},
            "FX at hour close": {off: slim(hs.get("fx_close", {}), 120, off) for off in ("0.5%", "1%")}}

    def table(title, data, offs):
        rows = [[k] + [cell(v.get(off)) for off in offs] for k, v in data.items()]
        return title + "\n\n" + md_table(["low proxy"] + list(offs), rows)

    return "\n\n".join([
        "### FX-synchronization sensitivity",
        "",
        "Primary uses same-bar lows for XAU and USDTHB. If USDTHB does not dip with gold, "
        "the shallow-wait edge shrinks; treat it as discipline/risk management rather than "
        "large alpha.",
        "",
        table("Daily, 5 trading-day window (`fill%/edge bp`)", d5, ("0.5%", "1%", "2%")),
        "",
        table("Hourly, 24h window (`fill%/edge bp`)", h24, ("0.5%", "1%")),
        "",
        table("Hourly, 120h≈5d window (`fill%/edge bp`)", h120, ("0.5%", "1%")),
        "",
        "Deep -2%/-3% rungs remain unattractive in every variant; prefer -0.5%/-1% with "
        "short deadlines, and only size them as tranches you are happy to own at the "
        "end-of-window fallback price.",
    ])


def load_current(daily_last: pd.Series) -> dict:
    cur = {"daily_date": str(daily_last.name)}
    p = state_path()
    if p.exists():
        try:
            st = json.loads(p.read_text())
            cur["state_generated"] = st.get("generated")
            cur["market"] = st.get("market", {})
            leg = st.get("legs", {}).get("thb", {})
            cur["dn_score"] = leg.get("score_dn_h5_pct")
            cur["ret5"] = leg.get("ret5")
            cur["dn_fired"] = leg.get("fired")
            cur["signal_date"] = leg.get("signal_date")
        except Exception:
            pass
    for k, v in daily_last.items():
        if k in ("mark_close", "xau_close", "thb_close", "bias", "dxy_trend",
                 "dxy_ret20", "dn_score", "sig_ret5", "dn_bin"):
            cur[f"daily_{k}"] = None if pd.isna(v) else v
    return cur


def render_report(res: dict, meta: dict) -> str:
    daily = res["daily"]["frontier"]
    hourly = res["hourly"]["frontier"]
    dmeta = res["daily"]["meta"]
    hmeta = res["hourly"]["meta"]
    d_fill, d_edge, d_wait = frontier_tables(
        daily, DAILY_HORIZONS, OFFSETS, "d", "P(fill)", "edge", "wait")
    h_fill, h_edge, h_wait = frontier_tables(
        hourly, HOURLY_HORIZONS, OFFSETS, "h", "P(fill)", "edge", "wait")
    d_reg = regime_table(daily, 5, [0.005, 0.010, 0.020],
                         ["dxy_trend", "bias", "dn_bin"], "d")
    h_reg24 = regime_table(hourly, 24, [0.005, 0.010, 0.020],
                           ["dxy_trend", "bias", "dn_bin"], "h")
    sens_md = sens_summary(daily, hourly, res)
    plans = res["plans"]
    plan_rows = [[p["name"], f"{p['now_weight']:.0%}", f"{p['edge_bp']:+.1f}"]
                 for p in plans]
    cur = meta.get("current", {})
    lines = [
        "# Gold tranche-timing study — YLG spot gold (2026-12-28)",
        "",
        "**Card:** OPS-3537 · **Type:** advisory research only · **Prior art:** OPS-3339 SET limit-order study",
        "",
        "## Method",
        "",
        "- Mark = `XAUUSD × USDTHB × 0.4729` THB per 1 BG (YLGBGUSD is 96.5% gold; "
        "0.4729 troy oz pure per BG). Daily uses `xau_usd_ohlc.csv` + `usd_thb.csv`; "
        "hourly uses `gc_f_1h.csv` × `thb_x_1h.csv` on a complete hourly grid. Source "
        "note: the card pointed at `~/gold-eval/data`, but that folder only caches "
        "DXY/intraday files ending 2026-12-07; the daily XAU/USDTHB OHLC and fresher "
        "DXY used here come from the shared lab tier "
        "`$DATA_DIR/gold-thb-usd-causality/data`.",
        "- Decision at bar close. A wait-for-`d` tranche buys at the first later bar whose "
        "low ≤ ref×(1−d) within `h` bars; if it never touches, it buys at the end-of-window "
        "close. `edge_bp` = expected acquisition saving vs buy-now (positive = cheaper).",
        "- Spread treatment: measured YLG round-trip ≈ **0.12% (12bp)** "
        "(`docs/kb/gold-trading-ylg.md`). The same spread is paid whenever a tranche is "
        "eventually bought and sold, so it **cancels in the buy-now-vs-wait timing "
        "comparison**; `edge_bp` is therefore the timing edge net of that common cost. "
        "As an absolute hurdle, only edges clearly above ~12bp are likely to survive "
        "unmeasured Paotang/app-vs-board friction.",
        "- Regimes: DXY trend = sign of 20d DXY close return; bias = `eval_steps.py` "
        "ACCUMULATE/HOLD/DISTRIBUTE gates; dn_h5 = `gold_dip_signal.jsonl` THB-leg "
        "trailing-252d score bins (<0.50 / 0.50-0.80 / 0.80-0.90 / >=0.90).",
        "- Caveats: daily low proxy assumes XAU and USDTHB lows coincide (USDTHB daily "
        "range is small; hourly FX range is tiny). GC=F carries a common ~+0.4-0.7% "
        "futures basis vs YLG spot — it cancels in ratios but makes absolute marks ~basis "
        "high. Touch-of-low is optimistic vs queue/last-look; no intraday path beyond bars.",
        "",
        f"## Daily frontier — {dmeta['start']} → {dmeta['end']} (n={dmeta['n']})",
        "",
        "Horizons are trading days. `d` = wait-for dip below ref.",
        "",
        "### P(mark dips x% within h days)",
        "",
        d_fill,
        "",
        "### Expected acquisition edge vs buy-now (bp; + = cheaper)",
        "",
        d_edge,
        "",
        "### Median wait when filled",
        "",
        d_wait,
        "",
        "## Hourly frontier — recent window (n=" + str(hmeta["n"]) + ")",
        "",
        f"{hmeta['start']} → {hmeta['end']}. Horizons are clock hours on a complete grid "
        "(market-closed hours contribute no lows but count toward the deadline).",
        "",
        "### P(mark dips x% within h hours)",
        "",
        h_fill,
        "",
        "### Expected acquisition edge vs buy-now (bp)",
        "",
        h_edge,
        "",
        "### Median wait when filled",
        "",
        h_wait,
        "",
        sens_md,
        "",
        "## Regime splits",
        "",
        "Cell = `fill% / edge bp / med wait`. Marginal splits only (not joint regimes).",
        "",
        f"### Daily, 5 trading-day wait window",
        "",
        d_reg,
        "",
        "### Hourly, 24h wait window",
        "",
        h_reg24,
        "",
        "Full grids for every horizon/offset/regime are in `gold-tranche-timing-2026-12-28.json`.",
        "",
        "## Candidate tranche plans (daily overall edge)",
        "",
        md_table(["plan", "buy-now weight", "expected edge bp"], plan_rows),
        "",
        "## Current read (for the 5BG pilot)",
        "",
    ]
    if cur:
        mark = cur.get("market", {}).get("thb_bg") or cur.get("daily_mark_close")
        trig = ""
        if mark:
            m = float(mark)
            trig = (f" Trigger marks on ~{m:,.0f} THB/BG: -0.5% ≈ {m * 0.995:,.0f}, "
                    f"-1% ≈ {m * 0.99:,.0f}, -2% ≈ {m * 0.98:,.0f}.")
        lines += [
            f"- Latest complete daily regime ({cur.get('daily_date','?')}): "
            f"bias={cur.get('daily_bias')}, DXY trend={cur.get('daily_dxy_trend')} "
            f"(20d {cur.get('daily_dxy_ret20')}), dn_h5 bin={cur.get('daily_dn_bin')} "
            f"(score {cur.get('daily_dn_score')}).",
            f"- Live dip signal through {cur.get('signal_date','?')}: dn_h5 score "
            f"**{cur.get('dn_score')}**, ret5 **{cur.get('ret5')}**, fired "
            f"**{cur.get('dn_fired')}** (newer than the price marks above).",
            f"- Market snapshot from state: XAU {cur.get('market',{}).get('xau_usd')} , "
            f"USDTHB {cur.get('market',{}).get('usd_thb')} , THB/BG {cur.get('market',{}).get('thb_bg')} .",
            "",
            "Suggested 5 BG pilot (advisory): **2.0 BG now**, **1.5 BG** tranche if mark "
            "≤ -0.5% within 3d else buy at day-3 close, **1.5 BG** tranche if mark ≤ -1.0% "
            "within 5d else buy at day-5 close." + trig + " Expected edge vs all-now is "
            "≈ +12.5bp on the primary same-day-low proxy but only ~breakeven under the "
            "FX-at-close sensitivity — size as discipline/risk management, not alpha. "
            "Avoid -2%/-3% as primary rungs; keep a small -2% tranche only when dn_h5 is "
            "top-decile or bias=DISTRIBUTE (see regime table).",
        ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=None)
    ap.add_argument("--out-md", type=Path, default=Path("docs/reports/gold-tranche-timing-2026-12-28.md"))
    ap.add_argument("--out-json", type=Path, default=Path("docs/reports/gold-tranche-timing-2026-12-28.json"))
    args = ap.parse_args()
    data = args.data or data_dir()
    daily = load_daily(data)
    hourly = load_hourly(data, daily)

    d_events, d_labels = events_frame(daily, "mark_low")
    h_events, h_labels = events_frame(hourly, "mark_low")
    d_frontier = compute_frontier(d_events["mark_close"].values, d_events["mark_low"].values,
                                  DAILY_HORIZONS, OFFSETS, d_labels)
    h_frontier = compute_frontier(h_events["mark_close"].values, h_events["mark_low"].values,
                                  HOURLY_HORIZONS, OFFSETS, h_labels)

    sens_daily = {}
    daily_close = d_events["mark_close"].values
    daily_variants = {
        "fx_close": daily["mark_low_cons"].values,
        "one_factor_min": (np.minimum(daily["xau_low"] * daily["thb_close"],
                                      daily["xau_close"] * daily["thb_low"]) * BG_OZ).values,
    }
    for name, low in daily_variants.items():
        sens_daily[name] = slim_overall(compute_frontier(
            daily_close, low, [1, 5, 20], [0.005, 0.010, 0.020]))
    sens_hourly = {
        "fx_close": slim_overall(compute_frontier(
            h_events["mark_close"].values, hourly["mark_low_cons"].values,
            [24, 120, 240], [0.005, 0.010, 0.020])),
    }

    plans = [
        {"name": "all_now", "now": 1.0, "tranches": []},
        {"name": "pilot_40/30/30", "now": 0.4,
         "tranches": [(0.005, 3, 0.3), (0.010, 5, 0.3)]},
        {"name": "shallow_50/25/25", "now": 0.5,
         "tranches": [(0.005, 5, 0.25), (0.010, 5, 0.25)]},
        {"name": "value_20/40/40", "now": 0.2,
         "tranches": [(0.010, 5, 0.4), (0.020, 10, 0.4)]},
        {"name": "deep_only_50", "now": 0.5,
         "tranches": [(0.020, 10, 0.5)]},
    ]
    plan_rows = eval_plans(d_frontier, plans)

    last = daily.iloc[-1]
    meta = {
        "generated": str(pd.Timestamp.now(tz="UTC")),
        "bg_oz_purity965": BG_OZ,
        "rt_cost_bp": RT_COST_BP,
        "offsets": OFFSETS,
        "current": load_current(last),
    }
    out = {
        "meta": meta,
        "daily": {"meta": {"start": str(d_events["key"].iloc[0]),
                           "end": str(d_events["key"].iloc[-1]),
                           "n": int(len(d_events))},
                  "frontier": d_frontier},
        "hourly": {"meta": {"start": str(h_events["key"].iloc[0]),
                            "end": str(h_events["key"].iloc[-1]),
                            "n": int(len(h_events))},
                   "frontier": h_frontier},
        "daily_low_sensitivity": sens_daily,
        "hourly_low_sensitivity": sens_hourly,
        "plans": plan_rows,
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2, default=str))
    args.out_md.write_text(render_report(out, meta))
    print(f"wrote {args.out_md} and {args.out_json}")
    print(json.dumps({"daily_n": out["daily"]["meta"], "hourly_n": out["hourly"]["meta"],
                      "plans": plan_rows}, indent=2, default=str))


if __name__ == "__main__":
    main()
