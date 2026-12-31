#!/usr/bin/env python3
"""Corporate-group linkage wave-3 — ownership-cluster lead-lag
(card corporate-group-linkage-wave-3-do-listed-fefd7e, Tony directive
2026-12-15: 'what about SCC and other PTT related companies? there're
many, perhaps we can grab some opportunity if we keep watching.').

Wave-1/2 (industry_linkage.py / industry_linkage_wave2.py, OPS-2446/2459)
tested SECTOR-cluster linkage and found group-level arrows mostly dead
or co-movement artifacts. This card tests a different, arguably
stronger linkage: same CONTROLLING SHAREHOLDER = real economic
connection (internal capital allocation, cross-shareholdings, shared
board, same political exposure). Tony's 'related businesses follow'
thesis applied at the ownership level.

Membership is hand-built from annual-report major-shareholder
disclosures + known structure (confidence per edge in GROUPS below);
cross-holdings make 'control' fuzzy — disclosed honestly.

Corrections vs the card's loose 'PTT ecosystem' list (verified
2026-12-15):
  - OR.BK = Bangkok Petroleum — PTT owns ~75% (PTT investor deck
    2026-02). It IS PTT group.
  - BCPG.BK = Bangchak Power — Bangchak group (BCP parent), NOT PTT.
  - APT.BK = AP (Thailand) — a property developer, NOT energy/PTT.
    Excluded from every group here; flagged in the report.
  - SCG renamed to SCC (SCC.BK) — the SET quote/factsheet now shows
    'SCC'; listed subs: SCGP, SCGJWD, SCGD, SCGC.

Data: Yahoo chart API daily bars 2010-01-01 -> now, cached under
data/group-linkage/bars/<sym>.json (gitignored). Market control =
^SET.BK. Method = wave-1/2 machinery verbatim: il.pair_test —
partial-corr of L_ret[t] vs F_ret[t+k] controlling outcome-window
SET return + follower 3m momentum (+ follower contemporaneous return
in strict spec), Newey-West t, BH-FDR q=0.10, volatility-matched
random-pair control drawn from CROSS-GROUP pairs (groups are the
treatment; cross-group pairs are the null), month-end = last trading
day per month on the SET calendar.

Event propagation (lite): quarterly period-ends from
vi-verdict-report.fetch_peer_earnings (Yahoo timeseries, ~2015->now).
Announcement dates are NOT in the free feeds, so the event window =
trading days [qe+1, qe+45] (Thai Q filing deadline is 45d for
Q1-Q3). Proxy announcement day = leader's max |daily ret| inside the
window. Measures: (a) same-day corr leader<->member inside vs outside
windows, (b) member same-day + next-day return on proxy-earnings
days vs baseline — the 'same-day vs lag' answer.

Usage:
  .venv-research/bin/python research/corporate_group_linkage.py \
      --out docs/reports --prefix corporate-group-linkage-2026-12-15
"""
import argparse
import importlib.util
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent          # experiments/gold-thb-usd-causality
REPO = ROOT.parents[1]                                  # repo root
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(REPO / "scripts"))

import industry_linkage as il          # noqa: E402  (pair_test etc.)
import set_sector_rotation as sr       # noqa: E402  (month_ends)

CHART_API = "https://query1.finance.yahoo.com/v8/finance/chart/"
BAR_START = "2010-01-01"
BAR_DIR = ROOT / "data" / "group-linkage" / "bars"
LIVE_DAYS = 45
MIN_MONTHS = il.MIN_MONTHS
FDR_Q = il.FDR_Q
UA = {"User-Agent": "Mozilla/5.0"}

# ------------------------------------------------------- group map --
# role: holdco|sub|affiliate. conf: high|med|low with note.
GROUPS = {
    "ptt": {
        "label": "PTT Public Company (state-controlled via MOF)",
        "leader": "PTT",
        "members": [
            ("PTT", "holdco", "high",
             "PTT PCL — MOF ~all shares via FC; group market cap ~50% "
             "of PTT group (PTT investor update 2026-02)"),
            ("PTTEP", "sub", "high",
             "PTT 65.29% direct+indirect (PTT investor deck 2025-09)"),
            ("TOP", "sub", "high",
             "PTT 48.00% but consolidated (control via shareholders "
             "agreement)"),
            ("IRPC", "sub", "high",
             "PTT 48.05% consolidated (same deck)"),
            ("GPSC", "sub", "high",
             "PTT 75.23% consolidated (same deck)"),
            ("OR", "sub", "high",
             "Bangkok Petroleum — PTT Oil & Retail Business holds "
             "75.00% (same deck); NOTE: NOT Bangchak — card's loose "
             "'PTT ecosystem' label accidentally right here"),
            ("PTTGC", "sub", "med",
             "PTT Global Chemical — PTT 48.18% consolidated "
             "(same deck); ticker assumed PTTGC.BK"),
        ],
    },
    "scc": {
        "label": "SCC (ex-SCG, Siam Cement group — renamed 2025)",
        "leader": "SCC",
        "members": [
            ("SCC", "holdco", "high",
             "Siam Cement PCL renamed SCC; SCG One Report 2026 lists "
             "listed subs with asterisk"),
            ("SCGP", "sub", "high",
             "SCG Packaging — listed 2020, SCG-controlled"),
            ("SJWD", "sub", "med",
             "SCGJWD Logistics — trades as SJWD on SET (SET100 member "
             "since 2023-04); SCG-controlled; ~46mo history — "
             "borderline untestable"),
            ("SCGD", "sub", "med",
             "SCG Decor — listed subsidiary per One Report chart"),
            ("SCGC", "sub", "med",
             "SCG Chemicals — listed subsidiary per One Report chart; "
             "listed ~2024-01 (<24mo history) and NO free-feed coverage "
             "found — kept in map, dropped from tests"),
        ],
    },
    "cp": {
        "label": "Charoen Pokphand (CP) group",
        "leader": "CPF",
        "members": [
            ("CPF", "holdco", "med",
             "Charoen Pokphand Foods — largest/most liquid CP listco; "
             "no listed pure holdco, CPF acts as anchor"),
            ("CPALL", "sub", "high", "CP All — CP group retail arm"),
            ("CPAXT", "sub", "high", "CP Axtra — CP group transport arm"),
        ],
    },
    "central": {
        "label": "Central Group",
        "leader": "CPN",
        "members": [
            ("CPN", "holdco", "med",
             "Central Pattana — anchors Central family's property arm"),
            ("CRC", "sub", "high",
             "Central Restaurant Group — Central-controlled"),
            ("CENTEL", "sub", "high",
             "Central Group hotels arm"),
            ("CBG", "sub", "med",
             "Central Glass — Central Group materials arm"),
        ],
    },
    "bangchak": {
        "label": "Bangchak group (BCP)",
        "leader": "BCP",
        "members": [
            ("BCP", "holdco", "med",
             "Bangchak Corporation — diffuse ownership (Alpha Chartered "
             "20.1%, Vayupak 19.8%, SSO 15.1%, MOF 4.8%); control via "
             "concerted parties, not a single holder"),
            ("BCPG", "sub", "high",
             "Bangchak Power — BCP-controlled listed subsidiary"),
            ("BSRC", "sub", "med",
             "Bangchak Sriracha — BCP held ~81.7%, tender offer to "
             "delist approved AGM 2025-04; series may end mid-2025"),
        ],
    },
    "minor": {
        "label": "Minor International (Heinecke family)",
        "leader": "MINT",
        "members": [
            ("MINT", "holdco", "high",
             "Minor Intl — Heinecke family ~34%+ (grouped holders)"),
            ("MINTF", "sub", "high",
             "The Minor Food Group — MINT holds ~99.7%; listed "
             "2022-11. NO free-feed coverage found (absent from Yahoo "
             "and siamchart archive — SET NVDR-style listing quirk); "
             "kept in map, dropped from tests — backfill candidate"),
        ],
    },
    "gulf": {
        "label": "Gulf Energy Development (Sarath Ratanavadi)",
        "leader": "GULF",
        "members": [
            ("GULF", "holdco", "high",
             "Gulf Energy Development PCL — listed holdco"),
            ("GFPT", "sub", "med",
             "Gulf polymer arm — Gulf-controlled listco (confirm "
             "exact stake; GFPT = Gulf's listed polymer sub)"),
            ("INTUCH", "sub", "high",
             "Intouch Holdings — GULF held 47.37% (2024-02 filing); "
             "MERGED INTO GULF 2025-04-01 (remap_predecessor_tickers: "
             "GULF+INTUCH -> GULF) — series ends 2025-03; post-merger "
             "they are one company. Pre-merger pairs testable vs "
             "GFPT/GULF-history only"),
        ],
    },
    "tcc": {
        "label": "TCC / Charan Sirivadhanabhakdi group",
        "leader": "THBEV",
        "members": [
            ("THBEV", "holdco", "med",
             "Thai Beverage — TCC group beverage arm; PRIMARY listing "
             "is SGX:Y92 (SET line is NVDR). Bars fetched as Y92.SI "
             "(SGD) — FX noise vs THB peers disclosed"),
            ("BJC", "sub", "med",
             "Berli Jucker PCL — TCC/Sirivadhanabhakdi-controlled "
             "distribution arm"),
        ],
    },
    "landhouse": {
        "label": "Land & House group (Osathanugrah)",
        "leader": "LH",
        "members": [
            ("LH", "holdco", "high",
             "Land & House PCL — holds ~30% of HMPRO directly"),
            ("QH", "sub", "med",
             "Quality House PCL — sister company; LH+QH together ~50% "
             "of HMPRO (HMPRO major-shareholder table 2026-04)"),
            ("HMPRO", "sub", "high",
             "HomePro Thailand — LH 30.23% + QH 19.87% = ~50% "
             "combined; controlled JV of the two families"),
        ],
    },
}

# Card-flagged symbols resolved OUT of groups (documented, not tested):
EXCLUDED = {
    "APT.BK": "AP (Thailand) PCL — SET property developer, NOT "
              "energy/PTT. The card's 'PTT ecosystem' list was a "
              "loose sector bucket; APT belongs to property_dev.",
}

BENCH = "^SET.BK"

# symbols whose bars come from the siamchart EOD archive harvest
# (harvest_group_bars_siamchart.py) instead of Yahoo — Yahoo lacks
# them or truncates history (GULF.BK only has post-merger 2025+).
SIAMCHART = {"GULF", "INTUCH", "BSRC", "SJWD"}
# Yahoo symbol aliases (SET NVDR / foreign primary listings)
YAHOO_ALIAS = {"THBEV": "Y92.SI"}   # ThaiBev primary = SGX:Y92 (SGD)


# ------------------------------------------------------------- fetch --

def _get_json(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def fetch_bars(sym, refresh=False):
    """Daily bars {t:[ts,o,h,l,c,v,adj]} 2010->now, cached per symbol.
    Thai tickers need the .BK suffix on Yahoo; bare names can resolve
    to unrelated US listings (CPF almost did)."""
    if sym in SIAMCHART:
        sp = BAR_DIR.parent / "bars-siamchart" / f"{sym}.json"
        if sp.exists():
            try:
                return json.loads(sp.read_text())
            except (OSError, json.JSONDecodeError):
                pass
        raise RuntimeError(f"{sym}: no siamchart bars")
    ysym = YAHOO_ALIAS.get(sym, sym)
    if "." not in ysym and not ysym.startswith("^"):
        ysym += ".BK"
    safe = "".join(c if c.isalnum() or c in ".^-" else "_" for c in sym)
    path = BAR_DIR / f"{safe}.json"
    if path.exists() and not refresh:
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    p1 = int(pd.Timestamp(BAR_START, tz="UTC").timestamp())
    p2 = int(time.time())
    bars = {}
    p = p1
    while p < p2:
        pe = min(p + 1826 * 86400, p2)
        url = (CHART_API + urllib.parse.quote(ysym, safe="")
               + f"?period1={p}&period2={pe}&interval=1d"
               + "&events=div,split")
        try:
            d = _get_json(url)
            res = ((d.get("chart") or {}).get("result") or [None])[0]
            if res:
                ts = res.get("timestamp") or []
                q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
                adj = (((res.get("indicators") or {})
                        .get("adjclose") or [{}])[0]).get("adjclose") or []
                for i, t in enumerate(ts):
                    o = q.get("open", [None] * len(ts))[i]
                    h = q.get("high", [None] * len(ts))[i]
                    l = q.get("low", [None] * len(ts))[i]
                    c = q.get("close", [None] * len(ts))[i]
                    v = q.get("volume", [None] * len(ts))[i]
                    a = adj[i] if i < len(adj) else None
                    if None in (o, h, l, c):
                        continue
                    bars[int(t)] = [int(t), float(o), float(h), float(l),
                                    float(c), float(v or 0),
                                    float(a) if a is not None else float(c)]
        except Exception as e:  # noqa: BLE001
            print(f"warn: {sym} chunk [{p},{pe}]: {e}", file=sys.stderr)
        p = pe
        time.sleep(0.4)
    if not bars:
        raise RuntimeError(f"{sym}: no bars")
    out = {"symbol": ysym,
           "bars": [bars[t] for t in sorted(bars)]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    return out


def load_close(rec):
    """adjclose series indexed by date."""
    df = pd.DataFrame(rec["bars"],
                      columns=["ts", "o", "h", "l", "c", "v", "adj"])
    df["date"] = pd.to_datetime(df["ts"], unit="s", utc=True) \
        .dt.tz_localize(None).dt.normalize()
    return df.set_index("date")["adj"].astype(float).sort_index()


# ------------------------------------------------------ monthly panel --

def month_end_panel(closes, cal):
    """{sym: monthly returns} on cal month-ends; me = last cal day/month.
    A month counts only if the symbol has a raw close within LIVE_DAYS
    of the month-end (suspension/delisting gate)."""
    me = sr.month_ends(pd.DatetimeIndex(cal))
    me = me[me >= pd.Timestamp("2011-01-01")]
    out = {}
    cal_d = np.array(cal.values.astype("datetime64[D]"))
    for sym, c in closes.items():
        raw = c.index.values.astype("datetime64[D]")
        vals = c.values.astype(float)
        px = np.full(len(me), np.nan)
        for i, d in enumerate(me.values.astype("datetime64[D]")):
            j = np.searchsorted(raw, d, side="right") - 1
            if j >= 0:
                age = (d - raw[j]).astype("timedelta64[D]").astype(int)
                if age <= LIVE_DAYS:
                    px[i] = vals[j]
        s = pd.Series(px, index=me)
        r = s / s.shift(1) - 1.0
        r[s.isna() | s.shift(1).isna()] = np.nan
        out[sym] = r
    return out, me


# ------------------------------------------------------------- stats ---

def summarize_pair(rec, strict_rec):
    def slim(r):
        if not r:
            return None
        return {k: (round(v, 5) if isinstance(v, float) else v)
                for k, v in r.items()}
    return {"lag1": slim(rec.get("lag1")),
            "lag2": slim(rec.get("lag2")),
            "lag3": slim(rec.get("lag3")),
            "lag1_strict": slim(strict_rec.get("lag1")),
            "lag2_strict": slim(strict_rec.get("lag2"))}


def run_pair_series(Fr, Lr, mkt_fwd, Fmom, Ft, k, strict=False):
    return il.pair_test(Fr, Lr, mkt_fwd, Fmom, Ft, k, strict=strict)


def _load_vb():
    spec = importlib.util.spec_from_file_location(
        "vi_backtest", REPO / "scripts" / "trading" / "vi" / "vi-backtest.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["vi_backtest"] = mod
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------- event study --

def earnings_windows(vb, sym, cal, max_q=44):
    """Quarter-end -> window of next 45 trading days (filing deadline).
    Quarterly income asOfDates via Yahoo timeseries, fetched one
    calendar year per request (the endpoint caps ~4-5 latest points
    per response — vi-verdict-report.fetch_peer_earnings therefore
    only reaches ~7 quarters; chunked yearly windows reach ~2015).
    Returns list of (qe_date, [window trading dates])."""
    ends = set()
    for year in range(2015, pd.Timestamp.now().year + 1):
        p1 = int(pd.Timestamp(f"{year}-01-01", tz="UTC").timestamp())
        p2 = int(pd.Timestamp(f"{year + 1}-01-01", tz="UTC")
                 .timestamp())
        url = (vb.TS_API + urllib.parse.quote(sym, safe="")
               + f"?symbol={urllib.parse.quote(sym, safe='')}"
               + "&type=quarterlyNetIncomeCommonStockholders"
               + f"&period1={p1}&period2={p2}")
        try:
            d = vb._get_json(url)
        except Exception as e:  # noqa: BLE001
            print(f"  warn: {sym} earnings {year}: {e}", file=sys.stderr)
            continue
        for r in (d.get("timeseries") or {}).get("result") or []:
            for e in r.get("quarterlyNetIncomeCommonStockholders") or []:
                if e.get("asOfDate"):
                    ends.add(e["asOfDate"])
        time.sleep(0.3)
    out = []
    cal_idx = list(cal)
    for qe in sorted(ends):
        qd = pd.Timestamp(qe)
        # window = trading days in (qe, qe+62 calendar days], cap 45
        w = [d for d in cal_idx
             if qd < d <= qd + pd.Timedelta(days=62)]
        w = w[:45]
        if len(w) >= 20:
            out.append((qd, w))
    return out[-max_q:]


def event_study(daily_ret, bench_ret, windows, members, leader):
    """For each group: proxy announcement day per window = leader's
    max |ret| day; member same-day/next-day returns vs baseline."""
    D = pd.DataFrame(daily_ret)          # columns = symbols
    daily_ret = {s: D[s] for s in D.columns}
    res = {"leader": leader, "n_windows": len(windows), "members": {}}
    base_mask = pd.Series(True, index=D.index)
    in_mask = pd.Series(False, index=D.index)
    for _, w in windows:
        in_mask.loc[w] = True
    base_mask &= ~in_mask
    for m in members:
        if m == leader or m not in daily_ret:
            continue
        r = daily_ret[m]
        rb = bench_ret.reindex(r.index)
        ar = r - rb
        # proxy announcement days
        ev_days = []
        for qe, w in windows:
            lr = daily_ret[leader].reindex(w).abs()
            if lr.notna().any():
                ev_days.append(lr.idxmax())
        ev_days = [d for d in ev_days if d in r.index]
        same = r.reindex(ev_days)
        nxt_dates = [d + pd.Timedelta(days=1) for d in ev_days]
        # next TRADING day for member
        nxt = []
        for d in ev_days:
            fut = r.index[r.index > d]
            nxt.append(r.loc[fut[0]] if len(fut) else np.nan)
        nxt = pd.Series(nxt, index=ev_days)
        res["members"][m] = {
            "n_events": len(ev_days),
            "same_day_mean": (None if same.isna().all() else
                              round(float(same.mean()), 5)),
            "next_day_mean": (None if nxt.isna().all() else
                              round(float(nxt.mean()), 5)),
            "baseline_daily_mean": round(float(ar[base_mask].mean()), 6),
            "baseline_daily_std": round(float(ar[base_mask].std()), 6),
            "same_day_abn_mean": (
                None if same.isna().all() else round(
                    float((same - rb.reindex(same.index)).mean()), 5)),
            "inwindow_absret_mean": round(
                float(ar[in_mask & r.notna()].abs().mean()), 5)
            if (in_mask & r.notna()).any() else None,
            "outwindow_absret_mean": round(
                float(ar[base_mask & r.notna()].abs().mean()), 5)
            if (base_mask & r.notna()).any() else None,
        }
    # leader<->member daily corr inside vs outside windows
    for m in members:
        if m == leader or m not in daily_ret:
            continue
        a = daily_ret[leader]
        b = daily_ret[m]
        both_in = in_mask & a.notna() & b.notna()
        both_out = base_mask & a.notna() & b.notna()
        ci = float(np.corrcoef(a[both_in], b[both_in])[0, 1]) \
            if both_in.sum() > 30 else None
        co = float(np.corrcoef(a[both_out], b[both_out])[0, 1]) \
            if both_out.sum() > 100 else None
        res["members"][m]["corr_in_window"] = (
            None if ci is None or not np.isfinite(ci) else round(ci, 4))
        res["members"][m]["corr_out_window"] = (
            None if co is None or not np.isfinite(co) else round(co, 4))
    return res


# ----------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "docs" / "reports"))
    ap.add_argument("--prefix", default="corporate-group-linkage-2026-12-15")
    ap.add_argument("--map-csv",
                    default=str(REPO / "docs" / "reports"
                                / "corporate-group-map-2026-12-15.csv"))
    ap.add_argument("--refresh-bars", action="store_true")
    ap.add_argument("--skip-events", action="store_true")
    ap.add_argument("--null-draws", type=int, default=400)
    a = ap.parse_args()

    syms = sorted({s for g in GROUPS.values() for s, _, _, _ in
                   g["members"]} | {BENCH})
    # benchmark: repo's canonical SET index series (Yahoo ^SET.BK only
    # serves ~1 bar via the chart API) — copied from the exec checkout.
    set_csv = BAR_DIR.parent / "set.csv"
    if not set_csv.exists():
        raise SystemExit(f"missing {set_csv} — copy set.csv from the "
                         "exec checkout data dir")
    closes = {}
    bdf = pd.read_csv(set_csv, parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    closes[BENCH] = bdf
    print(f"fetching bars for {len(syms) - 1} symbols ...",
          file=sys.stderr)
    ok_syms = []
    for s in syms:
        if s == BENCH:
            continue
        try:
            rec = fetch_bars(s, refresh=a.refresh_bars)
            closes[s] = load_close(rec)
            ok_syms.append(s)
            print(f"  {s}: {len(closes[s])} bars "
                  f"{closes[s].index[0].date()}.."
                  f"{closes[s].index[-1].date()}", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f"  {s}: FETCH FAILED {e}", file=sys.stderr)
    bench = closes[BENCH]
    cal = bench.index

    # group map CSV
    rows = []
    for g, gd in GROUPS.items():
        for sym, role, conf, note in gd["members"]:
            ticker = sym + ".BK"
            rows.append({"group": g, "group_label": gd["label"],
                         "leader": gd["leader"], "symbol": sym,
                         "ticker": ticker, "role": role,
                         "confidence": conf, "ownership_note": note,
                         "bars_ok": sym in ok_syms,
                         "n_bars": (int(len(closes[sym]))
                                    if sym in closes else 0)})
    map_csv = pd.DataFrame(rows)
    map_csv.to_csv(a.map_csv, index=False)
    print(f"group map -> {a.map_csv}", file=sys.stderr)

    # monthly returns
    rets, me = month_end_panel({s: c for s, c in closes.items()
                                if s != BENCH}, cal)
    # market monthly returns aligned to me
    bpx = bench.reindex(me, method=None)
    # bench close at each me (bench IS the calendar source -> exact)
    bpx = bench.reindex(me).ffill()
    mkt_m = bpx / bpx.shift(1) - 1.0
    mkt_m.iloc[0] = np.nan
    # follower momentum + contemporaneous per symbol
    all_syms = [s for s in ok_syms if s != BENCH]
    R = pd.DataFrame({s: rets.get(s, pd.Series(dtype=float))
                      for s in all_syms})
    R = R.reindex(me)
    Gm3 = {s: il.trailing_mom(R[s].to_frame(name=s), 3)[s]
           for s in all_syms}
    mkt_fwd = {k: mkt_m for k in (1, 2, 3)}

    # ------------------------------------------------ within-group pairs
    pair_results = []
    pool_lag1 = {}   # (L,F) -> stats for null pool (cross-group)
    for g, gd in GROUPS.items():
        mem = [s for s, _, _, _ in gd["members"] if s in ok_syms]
        for L in mem:
            for F in mem:
                if L == F:
                    continue
                rec = {}
                strict = {}
                for k in (1, 2, 3):
                    rec[f"lag{k}"] = run_pair_series(
                        R[F], R[L], mkt_fwd, Gm3[F], R[F], k)
                    if k in (1, 2):
                        strict[f"lag{k}"] = run_pair_series(
                            R[F], R[L], mkt_fwd, Gm3[F], R[F], k,
                            strict=True)
                contemp = il.contemp_corr(R[L], R[F])
                own_ac = il.autocorr1(R[L])
                n_valid = int((R[L].notna() & R[F].notna()).sum())
                pair_results.append({
                    "group": g, "leader_name": gd["leader"],
                    "leader": L, "follower": F,
                    "is_parent_edge": L == gd["leader"],
                    "is_child_edge": F == gd["leader"],
                    "is_sibling": (L != gd["leader"]
                                   and F != gd["leader"]),
                    "n_months": n_valid,
                    "contemp_corr": (None if not np.isfinite(contemp)
                                     else round(contemp, 4)),
                    "h4_mechanical": (
                        None if not (np.isfinite(own_ac)
                                     and np.isfinite(contemp))
                        else round(float(own_ac * contemp), 4)),
                    **summarize_pair(rec, strict)})
                print(f"  pair {g}:{L}->{F} done", file=sys.stderr)

    # -------------------------------------------- cross-group null pool
    # all ordered pairs of symbols in DIFFERENT groups (lag1 pc only)
    sym2grp = {}
    for g, gd in GROUPS.items():
        for s, *_ in gd["members"]:
            sym2grp[s] = g
    cross = [(L, F) for L in all_syms for F in all_syms
             if L != F and sym2grp.get(L) != sym2grp.get(F)
             and sym2grp.get(L) is not None
             and sym2grp.get(F) is not None]
    print(f"cross-group null pool: {len(cross)} pairs", file=sys.stderr)
    vol = {s: float(np.nanstd(R[s].values)) for s in all_syms}
    null_pc = {}
    for i, (L, F) in enumerate(cross):
        r = run_pair_series(R[F], R[L], mkt_fwd, Gm3[F], R[F], 1)
        if r and np.isfinite(r["pc"]):
            null_pc[(L, F)] = r["pc"]
        if i % 200 == 0:
            print(f"  null {i}/{len(cross)}", file=sys.stderr)
    null_vals = np.array(list(null_pc.values()))
    print(f"null pool usable: {len(null_vals)}", file=sys.stderr)

    def matched_percentile(L, F, k=1):
        vF, vL = vol.get(F, np.nan), vol.get(L, np.nan)
        cand = [pc for (l2, f2), pc in null_pc.items()
                if 0.6 * vF <= vol[f2] <= 1.7 * vF
                and 0.6 * vL <= vol[l2] <= 1.7 * vL]
        if len(cand) < 30:
            cand = list(null_vals)
        pc = None
        for pr in pair_results:
            if pr["leader"] == L and pr["follower"] == F:
                pc = (pr["lag1"] or {}).get("pc") if k == 1 else \
                     (pr["lag2"] or {}).get("pc")
                break
        if pc is None or not np.isfinite(pc) or len(cand) == 0:
            return None, len(cand)
        return round(float((np.array(cand) < pc).mean()), 3), len(cand)

    # attach percentiles + FDR flags
    def bh_fdr(pvals, q=FDR_Q):
        p = np.array([v if np.isfinite(v) else 1.0 for v in pvals],
                     float)
        n = len(p)
        order = np.argsort(p, kind="stable")
        ps = p[order]
        ranks = np.arange(1, n + 1)
        ok = ps <= q * ranks / n
        if not ok.any():
            return np.zeros(n, bool)
        kmax = int(np.max(np.nonzero(ok)[0]))
        return p <= ps[kmax]

    tested = [pr for pr in pair_results if pr.get("lag1")]
    sig1 = bh_fdr([pr["lag1"]["p_x"] for pr in tested])
    sig2 = bh_fdr([(pr.get("lag2") or {}).get("p_x", 1.0)
                   for pr in tested])
    for pr, s1, s2 in zip(tested, sig1, sig2):
        pr["fdr_sig_lag1"] = bool(s1)
        pr["fdr_sig_lag2"] = bool(s2)
        pct, nc = matched_percentile(pr["leader"], pr["follower"], 1)
        pr["null_pctile_lag1"] = pct
        pr["null_pool_n"] = nc
    for pr in pair_results:
        if not pr.get("lag1"):
            pr["fdr_sig_lag1"] = pr["fdr_sig_lag2"] = False
            pr["null_pctile_lag1"] = None

    # ------------------------------------------------------- summaries --
    def edge_class(pr):
        if pr["is_parent_edge"]:
            return "parent->sub"
        if pr["is_child_edge"]:
            return "sub->parent"
        return "sibling->sibling"

    def pc_of(pr, k=1, strict=False):
        key = f"lag{k}" + ("_strict" if strict else "")
        r = pr.get(key)
        return (r or {}).get("pc")

    classes = {}
    for pr in tested:
        c = edge_class(pr)
        pc = pc_of(pr, 1)
        if pc is None or not np.isfinite(pc):
            continue
        classes.setdefault(c, []).append(pc)
    class_summary = {c: {"n": len(v),
                         "mean_pc": round(float(np.mean(v)), 4),
                         "mean_abs_pc": round(float(np.mean(np.abs(v))), 4),
                         "n_pos": int(sum(x > 0 for x in v))}
                       for c, v in classes.items()}

    # per-group leader-vs-rest
    group_summary = {}
    for g, gd in GROUPS.items():
        prs = [pr for pr in tested if pr["group"] == g]
        if not prs:
            continue
        lead = gd["leader"]
        out_l = [pc_of(pr) for pr in prs
                 if pr["leader"] == lead and pr["follower"] != lead]
        in_l = [pc_of(pr) for pr in prs
                if pr["follower"] == lead and pr["leader"] != lead]
        sib = [pc_of(pr) for pr in prs
               if pr["is_sibling"]]
        def stats(v):
            v = [x for x in v if x is not None and np.isfinite(x)]
            return {"n": len(v),
                    "mean_pc": round(float(np.mean(v)), 4) if v else None,
                    "mean_abs": round(float(np.mean(np.abs(v))), 4)
                    if v else None}
        group_summary[g] = {
            "label": gd["label"], "leader": lead,
            "leader_to_others": stats(out_l),
            "others_to_leader": stats(in_l),
            "sibling_pairs": stats(sib),
            "pairs": [{"leader": pr["leader"], "follower": pr["follower"],
                       "lag1_pc": pc_of(pr),
                       "lag1_p": (pr["lag1"] or {}).get("p_x"),
                       "lag1_strict_pc": pc_of(pr, 1, True),
                       "contemp": pr["contemp_corr"],
                       "null_pctile": pr["null_pctile_lag1"],
                       "fdr_sig": pr["fdr_sig_lag1"]}
                      for pr in prs]}

    # ------------------------------------------------------- events -----
    events = {}
    if not a.skip_events:
        vb = _load_vb()
        # daily returns per symbol on common trading days
        daily = {}
        for s in all_syms:
            c = closes[s]
            daily[s] = c / c.shift(1) - 1.0
        bench_d = bench / bench.shift(1) - 1.0
        common_idx = bench_d.dropna().index
        for g, gd in GROUPS.items():
            lead = gd["leader"]
            mem = [s for s, *_ in gd["members"] if s in ok_syms]
            if lead not in ok_syms:
                continue
            try:
                wins = earnings_windows(vb, lead + ".BK", common_idx)
            except Exception as e:  # noqa: BLE001
                print(f"  earnings {lead}: {e}", file=sys.stderr)
                continue
            if len(wins) < 4:
                continue
            events[g] = event_study(daily, bench_d, wins, mem, lead)
            print(f"  events {g}: {len(wins)} windows", file=sys.stderr)

    # -------------------------------------------------------- outputs ---
    results = {
        "meta": {
            "generated": str(pd.Timestamp.now()),
            "card": "corporate-group-linkage-wave-3-do-listed-fefd7e",
            "directive": "Tony 2026-12-15: SCC and other PTT-related "
                         "companies — ownership-level linkage",
            "window": [str(me[0].date()), str(me[-1].date())],
            "n_symbols": len(all_syms),
            "groups": {g: {"leader": gd["leader"],
                           "members": [s for s, *_ in gd["members"]]}
                       for g, gd in GROUPS.items()},
            "excluded": EXCLUDED,
            "method": "il.pair_test — partial corr L_ret[t] vs "
                      "F_ret[t+k] controlling outcome-window SET ret + "
                      "follower 3m mom (+ contemp in strict); NW t; "
                      "BH-FDR q=0.10; vol-matched cross-group random "
                      "null; month-end = last SET trading day/month",
            "caveats": [
                "group membership is hand-built from major-shareholder "
                "disclosures; cross-holdings make control fuzzy — "
                "confidence per edge in corporate-group-map CSV",
                "bars are Yahoo adjclose 2010->now; NOT the PIT SET "
                "universe — includes names never in SET50/100",
                "event study uses quarter-ends + 45d filing window; "
                "proxy announcement day = leader max |ret| in window",
            ],
        },
        "class_summary": class_summary,
        "group_summary": group_summary,
        "pairs": pair_results,
        "null": {"n_pool_pairs": len(cross), "n_usable": len(null_vals),
                 "mean_pc": round(float(null_vals.mean()), 4),
                 "std_pc": round(float(null_vals.std()), 4)},
        "events": events,
    }
    out_json = Path(a.out) / f"{a.prefix}.json"
    out_json.write_text(json.dumps(results, indent=1, default=str))
    print(f"json -> {out_json}", file=sys.stderr)

    # ------------------------------------------------------------ md ----
    md = render_md(results)
    out_md = Path(a.out) / f"{a.prefix}.md"
    out_md.write_text(md)
    print(f"md -> {out_md}", file=sys.stderr)


def render_md(res):
    m = res["meta"]
    L = []
    L.append(f"# Corporate-group linkage wave-3 — {m['window'][0][:7]}"
             f"..{m['window'][1][:7]}")
    L.append("")
    L.append("Card `corporate-group-linkage-wave-3-do-listed-fefd7e` — "
             "Tony directive 2026-12-15: *\"what about SCC and other PTT "
             "related companies? there're many, perhaps we can grab some "
             "opportunity if we keep watching.\"*")
    L.append("")
    L.append("Wave-1/2 tested SECTOR clusters (OPS-2446/2459). This wave "
             "tests OWNERSHIP clusters — same controlling shareholder. "
             "Method identical: `industry_linkage.pair_test` "
             "partial-corr machinery, BH-FDR q=0.10, volatility-matched "
             "random control — except the null pool is CROSS-GROUP "
             "pairs (groups are the treatment).")
    L.append("")
    L.append("## Group map (full edge detail: "
             "`corporate-group-map-2026-12-15.csv`)")
    L.append("")
    L.append("| group | leader | members |")
    L.append("|---|---|---|")
    for g, gd in res["meta"]["groups"].items():
        gs = res["group_summary"].get(g, {})
        L.append(f"| {g} ({gs.get('label','')}) | {gd['leader']} | "
                 + ", ".join(gd["members"]) + " |")
    L.append("")
    L.append("**Corrections to the card's loose 'PTT ecosystem' list "
             "(verified 2026-12-15):** OR.BK *is* PTT group (PTT holds "
             "75% of Bangkok Petroleum); BCPG.BK is Bangchak group "
             "(BCP parent), not PTT; APT.BK is AP (Thailand), a "
             "property developer — excluded, belongs to property_dev; "
             "SCG renamed SCC (SCC.BK) with listed subs SCGP, SCGJWD, "
             "SCGD, SCGC.")
    L.append("")
    L.append("## Headline")
    L.append("")
    cs = res["class_summary"]
    L.append("| edge class | n | mean pc lag1 | mean |pc| | n>0 |")
    L.append("|---|---|---|---|---|")
    for c, v in cs.items():
        L.append(f"| {c} | {v['n']} | {v['mean_pc']} | "
                 f"{v['mean_abs_pc']} | {v['n_pos']} |")
    L.append("")
    L.append("## Per-group: does the leader lead?")
    L.append("")
    L.append("| group | leader->others mean pc | others->leader mean pc "
             "| sibling mean pc |")
    L.append("|---|---|---|---|")
    for g, gs in res["group_summary"].items():
        def mp(d):
            return d.get("mean_pc") if d.get("n") else "n/a"
        L.append(f"| {g} ({gs['leader']}) | "
                 f"{mp(gs['leader_to_others'])} | "
                 f"{mp(gs['others_to_leader'])} | "
                 f"{mp(gs['sibling_pairs'])} |")
    L.append("")
    L.append("## Within-group pairs (lag-1 partial corr, strict, null "
             "pctile)")
    L.append("")
    L.append("| group | L -> F | pc1 | p | strict pc1 | contemp | "
             "null pctile | FDR sig |")
    L.append("|---|---|---|---|---|---|---|---|")
    for g, gs in res["group_summary"].items():
        for pr in gs["pairs"]:
            L.append(f"| {g} | {pr['leader']} -> {pr['follower']} | "
                     f"{pr['lag1_pc']} | {pr['lag1_p']} | "
                     f"{pr['lag1_strict_pc']} | {pr['contemp']} | "
                     f"{pr['null_pctile']} | {'Y' if pr['fdr_sig'] else ''} |")
    L.append("")
    L.append("## Event propagation lite (earnings windows)")
    L.append("")
    if not res["events"]:
        L.append("_skipped_")
    for g, ev in res["events"].items():
        L.append(f"### {g} (leader {ev['leader']}, "
                 f"{ev['n_windows']} quarter windows)")
        L.append("")
        L.append("| member | n_ev | same-day mean | next-day mean | "
                 "baseline | in-win corr | out-win corr | |ar| in/out |")
        L.append("|---|---|---|---|---|---|---|---|")
        for mem, d in ev["members"].items():
            L.append(f"| {mem} | {d['n_events']} | {d['same_day_mean']} | "
                     f"{d['next_day_mean']} | {d['baseline_daily_mean']} | "
                     f"{d['corr_in_window']} | {d['corr_out_window']} | "
                     f"{d['inwindow_absret_mean']}/"
                     f"{d['outwindow_absret_mean']} |")
        L.append("")
    L.append("## Caveats")
    L.append("")
    for c in m["caveats"]:
        L.append(f"- {c}")
    L.append("")
    L.append("Machine-readable: `corporate-group-linkage-2026-12-15.json` "
             "; generator `experiments/gold-thb-usd-causality/research/"
             "corporate_group_linkage.py`; group map CSV "
             "`corporate-group-map-2026-12-15.csv`.")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
