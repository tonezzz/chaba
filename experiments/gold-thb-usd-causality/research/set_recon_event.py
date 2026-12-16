#!/usr/bin/env python3
"""SET50/SET100 index-reconstitution event study (card OPS-2624).

Data: data/set_index_reviews/rosters.jsonl (semi-annual review rosters,
2005-H1..2026-H2) + data/set_pit_stocks/<SYM>.csv daily OHLCV ( siamchart
EOD archive, includes delisted names) + data/set.csv (SET index) +
data/set_constituents_pit.csv (PIT membership spells, for short
eligibility).

Events: for each (index, period) the *announced* roster = latest doc
published before period_start (pre-effective revisions included); the
*final* roster = last doc published inside the period (intra-period
"revised"/"update" files). Scheduled adds/drops = announced_P vs
final_{P-1}. Intra-period doc diffs are collected as special_update
events (corporate-action driven, reported separately).

Dates: `published` = announcement date (PDF era only; XLS era 2005-2014
has none -> announcement stats cover 2015+). period_start = effective
window start per the document's own "for calculating the index during"
line; effective trading day = first SET trading day >= period_start.

Abnormal return = stock close-close return minus SET index return
(market-adjusted). CAR windows [-10,+10] trading days around the
announcement trading day (first td >= published) and the effective
trading day. Placebo: per-event K random same-year dates on the same
symbol, same windows.

Tradeable variant: enter at OPEN of first trading day AFTER the
announcement date (no same-day timing assumption), exit at CLOSE of
effective+{0,5,10} trading days. Long adds / short drops, EW per
review. Costs 0.15%/side; borrow 3.5%/yr on shorts. Short eligibility:
pre-2025-04-16 all former-index names assumed eligible (pre-tightening
rules covered large caps); after that only while the symbol remains a
SET100 member (PIT spells) — SET100 leavers must cover before the
effective day.

Run from experiments/gold-thb-usd-causality/:
  python3 research/set_recon_event.py [--out JSON]
"""
import bisect
import csv
import json
import random
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parents[1]
DATA = ROOT / "data"
ROSTERS = DATA / "set_index_reviews" / "rosters.jsonl"
PITDIR = DATA / "set_pit_stocks"
PITCSV = DATA / "set_constituents_pit.csv"
OUT_DEFAULT = REPO / "docs" / "reports" / \
    "set-index-reconstitution-2026-12-16.json"
DETAIL_CSV = DATA / "set_recon_events_detail.csv"

sys.path.insert(0, str(ROOT / "live"))
from build_set_constituents_pit import ALIASES, d, fix_pub_year  # noqa: E402

W = 10                 # event window half-width (trading days)
VOL_WIN = 60           # median-volume lookback
PLACEBO_K = 10         # placebo dates per event
COST_SIDE = 0.0015     # 0.15% per side
BORROW_ANN = 0.035     # 3.5%/yr short borrow
SHORT_RULE_DATE = date(2025, 4, 16)   # KorSor.(Wor) 004/2025 tightening

# era ticker -> price-file symbol (verified: CP7-11 was CP All's ticker;
# '1' handled by ALIASES -> TRUE)
PRICE_ALIAS = {"CP7-11": "CPALL"}


# ---------- market data ----------

def load_index_csv(path):
    dates, close = [], {}
    with open(path) as f:
        for r in csv.DictReader(f):
            dates.append(r["date"])
            close[r["date"]] = float(r["close"])
    return dates, close


def build_returns(cal, close):
    """daily close-close returns keyed by date (first day -> 0)."""
    ret = {}
    prev = None
    for dt in cal:
        if prev is None:
            ret[dt] = 0.0
        else:
            ret[dt] = close[dt] / close[prev] - 1.0
        prev = dt
    return ret


class Stock:
    __slots__ = ("sym", "dates", "close", "vol", "ret", "cal_idx")

    def __init__(self, sym):
        self.sym = sym
        self.dates, self.close, self.vol = [], {}, {}
        p = PITDIR / f"{sym}.csv"
        if not p.exists():
            return
        with open(p) as f:
            for r in csv.DictReader(f):
                dt = r["date"]
                self.dates.append(dt)
                self.close[dt] = float(r["close"])
                self.vol[dt] = float(r["volume"])
        self.ret = {}
        prev = None
        for dt in self.dates:
            self.ret[dt] = 0.0 if prev is None else \
                self.close[dt] / self.close[prev] - 1.0
            prev = dt

    @property
    def ok(self):
        return bool(self.dates)

    def ret_on(self, cal_dt):
        """stock return on cal_dt if it traded that day else None."""
        return self.ret.get(cal_dt)


# ---------- roster -> events ----------

def group_docs(recs):
    """One (index,period) group -> (pstart, pend, announced, final,
    inside_docs). Mirrors build_set_constituents_pit interval rules."""
    pstart = d(recs[0]["period_start"])
    pend = d(recs[0]["period_end"])
    docs = []
    for r in recs:
        pub, _fixed = fix_pub_year(r.get("published"), pstart, pend)
        docs.append({
            "pub": d(pub) or (pstart - timedelta(days=1)),
            "pub_raw": pub,
            "file": r["file"],
            "symbols": {ALIASES.get(s, s) for s in r["symbols"]},
        })
    docs.sort(key=lambda x: x["pub"])
    pre = [x for x in docs if x["pub"] < pstart]
    inside = [x for x in docs if pstart <= x["pub"] <= pend]
    announced = pre[-1] if pre else docs[0]
    final = inside[-1] if inside else announced
    return pstart, pend, announced, final, inside


def build_events():
    groups = defaultdict(list)
    for line in open(ROSTERS):
        r = json.loads(line)
        groups[(r["index"], r["period_start"], r["period_end"])].append(r)

    events = []
    specials = []
    for idx in ("SET50", "SET100"):
        periods = sorted(
            {(ps, pe) for (i, ps, pe) in groups if i == idx})
        pinfo = {}
        for ps, pe in periods:
            pinfo[(ps, pe)] = group_docs(groups[(idx, ps, pe)])
        for i, (ps, pe) in enumerate(periods):
            pstart, pend, ann, fin, inside = pinfo[(ps, pe)]
            if i == 0:
                continue
            pps, ppe = periods[i - 1]
            _, _, _, pfin, _ = pinfo[(pps, ppe)]
            adds = sorted(ann["symbols"] - pfin["symbols"])
            drops = sorted(pfin["symbols"] - ann["symbols"])
            for s in adds:
                events.append(mk_event(idx, s, "add", ps, pe, ann))
            for s in drops:
                events.append(mk_event(idx, s, "drop", ps, pe, ann))
            # intra-period doc diffs -> special_update events.
            # Only diffs whose NEW doc published inside the period
            # count (pre->pre revisions are pre-effective corrections,
            # already reflected in the announced roster).
            pstart_d = pinfo[(ps, pe)][0]
            all_docs = _all_docs(groups[(idx, ps, pe)])
            for j in range(1, len(all_docs)):
                prev, cur = all_docs[j - 1], all_docs[j]
                if cur["pub"] < pstart_d:
                    continue
                for s in sorted(cur["symbols"] - prev["symbols"]):
                    specials.append(mk_event(
                        idx, s, "special_add", ps, pe, cur))
                for s in sorted(prev["symbols"] - cur["symbols"]):
                    specials.append(mk_event(
                        idx, s, "special_drop", ps, pe, cur))
    return events, specials


def _all_docs(recs):
    pstart = d(recs[0]["period_start"])
    pend = d(recs[0]["period_end"])
    docs = []
    for r in recs:
        pub, _ = fix_pub_year(r.get("published"), pstart, pend)
        docs.append({"pub": d(pub) or (pstart - timedelta(days=1)),
                     "file": r["file"],
                     "symbols": {ALIASES.get(s, s)
                                 for s in r["symbols"]},
                     "pub_raw": pub})
    docs.sort(key=lambda x: x["pub"])
    return docs


def mk_event(idx, sym, kind, ps, pe, doc):
    price_sym = PRICE_ALIAS.get(sym, sym)
    return {
        "index": idx, "symbol": sym, "price_symbol": price_sym,
        "kind": kind, "period_start": ps, "period_end": pe,
        "ann_pub": doc.get("pub_raw"),
        "ann_file": doc["file"],
    }


# ---------- PIT membership (short eligibility) ----------

def load_pit_membership():
    """(index,symbol) -> list of (valid_from, valid_to) date pairs."""
    m = defaultdict(list)
    with open(PITCSV) as f:
        for r in csv.DictReader(f):
            m[(r["index"], r["symbol"])].append(
                (d(r["valid_from"]), d(r["valid_to"])))
    return m


def is_member(memb, idx, sym, day):
    for vf, vt in memb.get((idx, sym), []):
        if vf <= day <= vt:
            return True
    return False


# ---------- stats helpers ----------

def tstat(xs):
    n = len(xs)
    if n < 2:
        return None
    mean = sum(xs) / n
    var = sum((x - mean) ** 2 for x in xs) / (n - 1)
    if var <= 0:
        return None
    return mean / (var ** 0.5 / n ** 0.5)


def mean(xs):
    return sum(xs) / len(xs) if xs else None


# ---------- main ----------

def main():
    out_path = Path(sys.argv[sys.argv.index("--out") + 1]) \
        if "--out" in sys.argv else OUT_DEFAULT
    rng = random.Random(20261216)

    cal, set_close = load_index_csv(DATA / "set.csv")
    calset = set(cal)
    set_ret = build_returns(cal, set_close)
    pos = {dt: i for i, dt in enumerate(cal)}

    def first_td_on_or_after(ds):
        i = bisect.bisect_left(cal, ds)
        return cal[i] if i < len(cal) else None

    def first_td_after(ds):
        i = bisect.bisect_right(cal, ds)
        return cal[i] if i < len(cal) else None

    def td_offset(dt, k):
        i = pos.get(dt)
        if i is None:
            return None
        j = i + k
        return cal[j] if 0 <= j < len(cal) else None

    events, specials = build_events()
    memb = load_pit_membership()

    stock_cache = {}

    def get_stock(psym):
        if psym not in stock_cache:
            stock_cache[psym] = Stock(PRICE_ALIAS.get(psym, psym))
        return stock_cache[psym]

    def window_ar(st, center_td, lo=W, hi=W):
        """sum of ARs over cal days [center-k .. center+k]; also per-day
        list. Returns (car, ndays_present, ndays_total, daily)."""
        i = pos.get(center_td)
        if i is None:
            return None
        j0, j1 = max(0, i - lo), min(len(cal) - 1, i + hi)
        daily = []
        for j in range(j0, j1 + 1):
            dt = cal[j]
            sr = st.ret_on(dt)
            if sr is None:
                daily.append(None)
            else:
                daily.append(sr - set_ret[dt])
        vals = [x for x in daily if x is not None]
        if not vals:
            return None
        return sum(vals), len(vals), j1 - j0 + 1, daily

    def car_around(st, center_td):
        return window_ar(st, center_td)

    # --- per-event measurement ---
    measured = []
    excluded = defaultdict(int)
    detail_rows = []

    for ev in events + specials:
        kind = ev["kind"]
        st = get_stock(ev["price_symbol"])
        if not st.ok:
            excluded["no_price_file"] += 1
            continue
        ann_pub = d(ev["ann_pub"]) if ev["ann_pub"] else None
        # announcement trading day: first td >= published; for special
        # events the doc pub IS the event date.
        if ann_pub is None:
            ann_td = None
        else:
            ann_td = first_td_on_or_after(ann_pub.isoformat())
        eff_td = first_td_on_or_after(ev["period_start"])
        if eff_td is None:
            excluded["beyond_calendar"] += 1
            continue
        rec = dict(ev)
        rec["ann_td"] = ann_td
        rec["eff_td"] = eff_td

        # --- CARs around effective date (always available) ---
        eff_win = car_around(st, eff_td)
        if eff_win is None:
            excluded["no_eff_window"] += 1
            continue
        eff_car, eff_nd, eff_ntot, eff_daily = eff_win
        rec["car_eff_m10_p10"] = eff_car
        rec["eff_coverage"] = eff_nd / eff_ntot

        # sub-windows around effective (trading-day offsets rel eff_td)
        def seg(a, b):  # trading-day offsets a..b rel to eff_td
            i = pos[eff_td]
            s, n = 0.0, 0
            for k in range(a, b + 1):
                j = i + k
                if 0 <= j < len(cal):
                    sr = st.ret_on(cal[j])
                    if sr is not None:
                        s += sr - set_ret[cal[j]]
                        n += 1
            return s if n else None
        rec["car_eff_pre10_1"] = seg(-W, -1)
        rec["car_eff_0_10"] = seg(0, W)
        rec["car_eff_m5_p5"] = seg(-5, 5)
        rec["car_eff_day0"] = seg(0, 0)
        rec["car_eff_day1"] = seg(1, 1)

        # --- CARs around announcement (published era only) ---
        if ann_td is not None and ann_td <= cal[-1]:
            ann_win = car_around(st, ann_td)
            if ann_win is not None:
                ann_car, ann_nd, ann_ntot, _ = ann_win
                rec["car_ann_m10_p10"] = ann_car
                rec["ann_coverage"] = ann_nd / ann_ntot

                def segA(a, b):
                    i = pos[ann_td]
                    s, n = 0.0, 0
                    for k in range(a, b + 1):
                        j = i + k
                        if 0 <= j < len(cal):
                            sr = st.ret_on(cal[j])
                            if sr is not None:
                                s += sr - set_ret[cal[j]]
                                n += 1
                    return s if n else None
                rec["car_ann_pre10_1"] = segA(-W, -1)
                rec["car_ann_0_10"] = segA(0, W)
                rec["car_ann_m5_p5"] = segA(-5, 5)
                rec["car_ann_day0"] = segA(0, 0)
                rec["car_ann_day1"] = segA(1, 1)

                # relative volume around announcement
                i = pos[ann_td]
                vols = []
                for j in range(max(0, i - VOL_WIN), i):
                    v = st.vol.get(cal[j])
                    if v is not None:
                        vols.append(v)
                if vols:
                    vols.sort()
                    med = vols[len(vols) // 2]
                    if med > 0:
                        rv = []
                        for k in range(0, 6):
                            j = i + k
                            if j < len(cal):
                                v = st.vol.get(cal[j])
                                if v is not None:
                                    rv.append(v / med)
                        rec["relvol_ann_0_5"] = \
                            sum(rv) / len(rv) if rv else None
                # turnover for size split (median close*vol, THB)
                tos = []
                for j in range(max(0, i - VOL_WIN), i):
                    c = st.close.get(cal[j])
                    v = st.vol.get(cal[j])
                    if c is not None and v is not None:
                        tos.append(c * v)
                if tos:
                    tos.sort()
                    rec["turnover60_med_thb"] = tos[len(tos) // 2]

        # --- placebo CARs (announcement anchor if available else eff)
        anchor = ann_td if rec.get("car_ann_m10_p10") is not None \
            else eff_td
        placebo_cars = []
        if anchor is not None:
            ai = pos[anchor]
            year = cal[ai][:4]
            cand = [j for j, dt in enumerate(cal)
                    if dt[:4] == year and abs(j - ai) > 30]
            for _ in range(PLACEBO_K):
                if not cand:
                    break
                pj = rng.choice(cand)
                pw = window_ar(st, cal[pj])
                if pw is not None:
                    placebo_cars.append(pw[0])
        rec["placebo_cars"] = placebo_cars

        measured.append(rec)
        detail_rows.append(rec)

    # ---------- aggregate CAR stats ----------
    def agg(rows, key):
        xs = [r[key] for r in rows if r.get(key) is not None]
        if not xs:
            return {"n": 0}
        return {"n": len(xs), "mean": mean(xs), "t": tstat(xs),
                "pct_pos": sum(1 for x in xs if x > 0) / len(xs),
                "mean_abs": mean([abs(x) for x in xs])}

    car_results = {}
    for kind in ("add", "drop", "special_add", "special_drop"):
        for idx in ("SET50", "SET100", "ALL"):
            rows = [r for r in measured if r["kind"] == kind and
                    (idx == "ALL" or r["index"] == idx)]
            if not rows:
                continue
            car_results[f"{kind}|{idx}"] = {
                "car_ann_m10_p10": agg(rows, "car_ann_m10_p10"),
                "car_ann_0_10": agg(rows, "car_ann_0_10"),
                "car_ann_pre10_1": agg(rows, "car_ann_pre10_1"),
                "car_ann_day0": agg(rows, "car_ann_day0"),
                "car_ann_day1": agg(rows, "car_ann_day1"),
                "car_eff_m10_p10": agg(rows, "car_eff_m10_p10"),
                "car_eff_0_10": agg(rows, "car_eff_0_10"),
                "car_eff_pre10_1": agg(rows, "car_eff_pre10_1"),
                "car_eff_m5_p5": agg(rows, "car_eff_m5_p5"),
                "relvol_ann_0_5": agg(rows, "relvol_ann_0_5"),
            }

    # review-clustered t for headline CARs: mean CAR per review period
    def clustered(rows, key):
        byrev = defaultdict(list)
        for r in rows:
            if r.get(key) is not None:
                byrev[(r["index"], r["period_start"])].append(r[key])
        revmeans = [mean(v) for v in byrev.values() if v]
        return {"n_reviews": len(revmeans), "mean": mean(revmeans),
                "t": tstat(revmeans)}

    clustered_res = {}
    for kind in ("add", "drop"):
        for idx in ("SET50", "SET100", "ALL"):
            rows = [r for r in measured if r["kind"] == kind and
                    (idx == "ALL" or r["index"] == idx)]
            clustered_res[f"{kind}|{idx}"] = {
                "car_ann_m10_p10": clustered(rows, "car_ann_m10_p10"),
                "car_ann_0_10": clustered(rows, "car_ann_0_10"),
                "car_eff_m10_p10": clustered(rows, "car_eff_m10_p10"),
                "car_eff_0_10": clustered(rows, "car_eff_0_10"),
            }

    # ---------- placebo comparison ----------
    placebo_res = {}
    for kind in ("add", "drop"):
        rows = [r for r in measured if r["kind"] == kind]
        real = [r["car_ann_m10_p10"] for r in rows
                if r.get("car_ann_m10_p10") is not None]
        plc = [c for r in rows for c in r.get("placebo_cars", [])]
        # per-event diff: real CAR minus mean of that event's own
        # same-year placebo CARs (controls symbol+year effects)
        diffs = []
        for r in rows:
            c = r.get("car_ann_m10_p10")
            pcs = r.get("placebo_cars") or []
            if c is not None and len(pcs) >= 5:
                diffs.append(c - mean(pcs))
        res = {}
        if real and plc:
            res = {
                "real_mean": mean(real), "real_mean_abs":
                mean([abs(x) for x in real]),
                "placebo_mean": mean(plc),
                "placebo_mean_abs": mean([abs(x) for x in plc]),
                "real_abs_gt2pct": sum(1 for x in real
                                       if abs(x) > 0.02) / len(real),
                "plc_abs_gt2pct": sum(1 for x in plc
                                      if abs(x) > 0.02) / len(plc),
                "n_real": len(real), "n_plc": len(plc),
            }
        res["per_event_diff"] = {
            "n": len(diffs), "mean": mean(diffs), "t": tstat(diffs),
            "pct_pos": sum(1 for x in diffs if x > 0) / len(diffs)
            if diffs else None}
        placebo_res[kind] = res

    # ---------- tradeable variant ----------
    def mom6_at(td):
        i = pos.get(td)
        if i is None or i < 126:
            return None
        return set_close[cal[i]] / set_close[cal[i - 126]] - 1.0

    # membership lookup uses PIT spells (symbol canonical = price_symbol
    # where aliases applied; spells already alias-normalized)
    def short_eligible(rec, exit_td):
        """returns (ok, reason)"""
        ann = d(rec["ann_pub"]) if rec.get("ann_pub") else None
        if ann is None:
            return False, "no_ann_date"
        if ann < SHORT_RULE_DATE:
            return True, "pre_2025_rules"
        # post-tightening: must remain SET100 member through exit
        eff = rec["eff_td"]          # ISO strings compare correctly
        sym = rec["symbol"]
        exit_d = date.fromisoformat(exit_td)
        if exit_td < eff:
            return True, "member_until_effective"
        ok = is_member(memb, "SET100", sym, exit_d)
        return ok, "set100_at_exit" if ok else "left_set100"

    trades = []
    for rec in measured:
        if rec["kind"] not in ("add", "drop"):
            continue
        st = get_stock(rec["price_symbol"])
        ann_pub = d(rec["ann_pub"]) if rec.get("ann_pub") else None
        if ann_pub is None:
            continue
        entry_td = first_td_after(ann_pub.isoformat())
        if entry_td is None:
            continue
        entry_px = None
        # open of entry day: need open — Stock only kept close/vol.
        # Approximate with close? No — reload with open. (handled below)
        trades.append((rec, st, entry_td))

    # NOTE: Stock lacks open; reload quickly with open prices for trades
    def load_open(sym):
        p = PITDIR / f"{PRICE_ALIAS.get(sym, sym)}.csv"
        o = {}
        if p.exists():
            with open(p) as f:
                for r in csv.DictReader(f):
                    o[r["date"]] = float(r["open"])
        return o

    open_cache = {}

    def get_open(sym):
        if sym not in open_cache:
            open_cache[sym] = load_open(sym)
        return open_cache[sym]

    trade_rows = []
    for rec, st, entry_td in trades:
        opens = get_open(rec["price_symbol"])
        epx = opens.get(entry_td)
        if epx is None:
            continue
        for k in (0, 5, 10):
            exit_td = td_offset(rec["eff_td"], k)
            if exit_td is None:
                continue
            xpx = st.close.get(exit_td)
            if xpx is None:
                continue
            is_short = rec["kind"] == "drop"
            gross = (epx / xpx - 1.0) if is_short else (xpx / epx - 1.0)
            ok, why = (True, "long") if not is_short else \
                short_eligible(rec, exit_td)
            hold_td = pos[exit_td] - pos[entry_td]
            borrow = BORROW_ANN * hold_td / 252.0 if is_short else 0.0
            net = gross - 2 * COST_SIDE - borrow if ok else None
            mom = mom6_at(entry_td)
            trade_rows.append({
                "index": rec["index"], "symbol": rec["symbol"],
                "kind": rec["kind"], "period": rec["period_start"],
                "entry_td": entry_td, "exit_td": exit_td,
                "exit_k": k, "gross": gross, "net": net,
                "eligible": ok, "elig_reason": why,
                "hold_td": hold_td, "borrow": borrow,
                "mom6": mom,
                "turnover": rec.get("turnover60_med_thb"),
            })

    def trade_agg(rows, key="net"):
        xs = [r[key] for r in rows if r.get(key) is not None]
        if not xs:
            return {"n": 0}
        return {"n": len(xs), "mean": mean(xs), "t": tstat(xs),
                "sum": sum(xs), "pct_pos":
                sum(1 for x in xs if x > 0) / len(xs)}

    trade_results = {}
    inelig_counts = defaultdict(int)
    for r in trade_rows:
        if not r["eligible"]:
            inelig_counts[f"k{r['exit_k']}"] += 1
    for k in (0, 5, 10):
        rows = [r for r in trade_rows if r["exit_k"] == k]
        elig = [r for r in rows if r["eligible"]]
        # unconstrained: every event traded, costs+borrow charged,
        # eligibility ignored (upper bound if borrow were universal)
        gross_rows = [dict(r, net=r["gross"] - 2 * COST_SIDE - r["borrow"])
                      for r in rows]
        for scope, rs in (("gross_unconstrained", gross_rows),
                          ("eligible_only", elig)):
            for leg in ("add", "drop", "combined"):
                if leg == "combined":
                    # per-review equal-weight of both legs
                    byrev = defaultdict(list)
                    for r in rs:
                        byrev[(r["index"], r["period"])].append(r)
                    vals = []
                    for v in byrev.values():
                        adds = [x["net"] for x in v
                                if x["kind"] == "add" and
                                x.get("net") is not None]
                        drops = [x["net"] for x in v
                                 if x["kind"] == "drop" and
                                 x.get("net") is not None]
                        parts = []
                        if adds:
                            parts.append(mean(adds))
                        if drops:
                            parts.append(mean(drops))
                        if parts:
                            vals.append(mean(parts))
                    trade_results[f"k{k}|{scope}|{leg}"] = {
                        "n_reviews": len(vals), "mean": mean(vals),
                        "t": tstat(vals), "sum": sum(vals),
                        "pct_pos": sum(1 for x in vals if x > 0)
                        / len(vals) if vals else None}
                else:
                    legrows = [r for r in rs if r["kind"] == leg]
                    # per-review mean then across reviews
                    byrev = defaultdict(list)
                    for r in legrows:
                        if r.get("net") is not None:
                            byrev[(r["index"], r["period"])].append(
                                r["net"])
                    vals = [mean(v) for v in byrev.values() if v]
                    trade_results[f"k{k}|{scope}|{leg}"] = {
                        "n_reviews": len(vals), "mean": mean(vals),
                        "t": tstat(vals),
                        "sum": sum(vals),
                        "pct_pos": sum(1 for x in vals
                                       if x > 0) / len(vals)
                        if vals else None}

    # trade-level placebo: for each eligible k=5 trade, same symbol,
    # same year, random entry >=40td away, same hold, same direction,
    # same costs -> diff = real net - mean(placebo net)
    trade_placebo = {"add": defaultdict(list), "drop": defaultdict(list)}
    for r in trade_rows:
        if not r["eligible"]:
            continue
        sym = r["symbol"]
        st = get_stock(PRICE_ALIAS.get(sym, sym))
        opens = get_open(sym)
        ei = pos[r["entry_td"]]
        year = r["entry_td"][:4]
        cand = [j for j, dt in enumerate(cal)
                if dt[:4] == year and abs(j - ei) > 40]
        pcs = []
        for _ in range(5):
            if not cand:
                break
            pj = rng.choice(cand)
            p_entry = cal[pj]
            p_exit = td_offset(p_entry, r["hold_td"])
            if p_exit is None:
                continue
            epx = opens.get(p_entry)
            xpx = st.close.get(p_exit)
            if epx is None or xpx is None:
                continue
            is_short = r["kind"] == "drop"
            g = (epx / xpx - 1.0) if is_short else (xpx / epx - 1.0)
            b = BORROW_ANN * r["hold_td"] / 252.0 if is_short else 0.0
            pcs.append(g - 2 * COST_SIDE - b)
        if len(pcs) >= 3 and r.get("net") is not None:
            trade_placebo[r["kind"]][r["exit_k"]].append(
                r["net"] - mean(pcs))
    trade_placebo_res = {
        kind: {f"k{k}": {"n": len(v), "mean": mean(v), "t": tstat(v),
                        "pct_pos": sum(1 for x in v if x > 0) / len(v)
                        if v else None}
               for k, v in sorted(kd.items())}
        for kind, kd in trade_placebo.items()}

    # regime split on headline trade (k=5, eligible_only, combined)
    regime_res = {}
    rows5 = [r for r in trade_rows if r["exit_k"] == 5 and
             r["eligible"] and r.get("net") is not None]
    for name, cond in (("mom6_pos", lambda m: m is not None and m > 0),
                       ("mom6_neg", lambda m: m is not None and m <= 0)):
        rs = [r for r in rows5 if cond(r["mom6"])]
        regime_res[name] = {
            "add": trade_agg([r for r in rs if r["kind"] == "add"]),
            "drop": trade_agg([r for r in rs if r["kind"] == "drop"]),
        }
    # CAR regime split (announcement window)
    car_regime = {}
    for name, cond in (("mom6_pos", lambda m: m is not None and m > 0),
                       ("mom6_neg", lambda m: m is not None and m <= 0)):
        rs = []
        for r in measured:
            if r["kind"] not in ("add", "drop"):
                continue
            if r.get("car_ann_m10_p10") is None:
                continue
            td = r.get("ann_td")
            if td is None:
                continue
            m6 = mom6_at(td)
            if cond(m6):
                rs.append(r)
        car_regime[name] = {
            "add_car_ann": agg([r for r in rs if r["kind"] == "add"],
                               "car_ann_m10_p10"),
            "drop_car_ann": agg([r for r in rs if r["kind"] == "drop"],
                                "car_ann_m10_p10"),
        }

    # size split: turnover terciles across measured events
    tos = sorted(r["turnover60_med_thb"] for r in measured
                 if r.get("turnover60_med_thb"))
    if tos:
        t1, t2 = tos[len(tos) // 3], tos[2 * len(tos) // 3]
        size_res = {}
        for name, cond in (
                ("small", lambda t: t is not None and t < t1),
                ("mid", lambda t: t is not None and t1 <= t < t2),
                ("large", lambda t: t is not None and t >= t2)):
            rs = [r for r in measured
                  if r["kind"] in ("add", "drop") and
                  cond(r.get("turnover60_med_thb"))]
            size_res[name] = {
                "add_car_ann": agg(
                    [r for r in rs if r["kind"] == "add"],
                    "car_ann_m10_p10"),
                "drop_car_ann": agg(
                    [r for r in rs if r["kind"] == "drop"],
                    "car_ann_m10_p10"),
                "drop_car_eff": agg(
                    [r for r in rs if r["kind"] == "drop"],
                    "car_eff_m10_p10"),
            }
        size_res["_tercile_edges_thb"] = [t1, t2]
    else:
        size_res = {}

    # ---------- coverage ----------
    # events where the same symbol+period is added/dropped on BOTH
    # indices (SET50 subset of SET100 overlap -> double-count check)
    by_sp = defaultdict(set)
    for r in measured:
        if r["kind"] in ("add", "drop"):
            by_sp[(r["symbol"], r["period_start"], r["kind"])].add(
                r["index"])
    dual = sum(1 for v in by_sp.values() if len(v) == 2)
    no_eff = [r for r in measured
              if r.get("car_eff_m10_p10") is None]
    coverage = {
        "events_raw": len(events), "specials_raw": len(specials),
        "measured": len(measured),
        "excluded": dict(excluded),
        "price_symbols_used": len(stock_cache),
        "calendar": [cal[0], cal[-1]],
        "dual_index_events": dual,
        "no_eff_window_by_kind": dict(
            defaultdict(int,
                        {k: sum(1 for r in no_eff if r["kind"] == k)
                         for k in set(r["kind"] for r in no_eff)})),
    }

    result = {
        "meta": {
            "card": "set-index-reconstitution-event-study-do-eb53cc",
            "ref": "OPS-2624",
            "generated": "2026-12-16",
            "conventions": {
                "ar": "stock close-close return minus SET index return",
                "window": "[-10,+10] trading days",
                "ann_anchor": "first trading day >= published",
                "eff_anchor": "first trading day >= period_start",
                "cost_side": COST_SIDE, "borrow_ann": BORROW_ANN,
                "short_rule_date": SHORT_RULE_DATE.isoformat(),
                "entry": "open of first trading day after published",
            },
        },
        "coverage": coverage,
        "car": car_results,
        "car_clustered_by_review": clustered_res,
        "placebo": placebo_res,
        "trade": trade_results,
        "trade_placebo": trade_placebo_res,
        "trade_ineligible_counts": dict(inelig_counts),
        "trade_regime_mom6": regime_res,
        "car_regime_mom6": car_regime,
        "size_terciles": size_res,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, default=str))

    # detail CSV (flat, no nested lists)
    DETAIL_CSV.parent.mkdir(parents=True, exist_ok=True)
    keys = ["index", "symbol", "price_symbol", "kind", "period_start",
            "ann_pub", "ann_td", "eff_td", "car_ann_m10_p10",
            "car_ann_0_10", "car_ann_pre10_1", "car_ann_day0",
            "car_ann_day1", "car_eff_m10_p10", "car_eff_0_10",
            "car_eff_pre10_1", "relvol_ann_0_5",
            "turnover60_med_thb"]
    with open(DETAIL_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in measured:
            w.writerow(r)

    # console summary
    print(f"events={len(events)} specials={len(specials)} "
          f"measured={len(measured)} excluded={dict(excluded)}")
    for k, v in car_results.items():
        a = v.get("car_ann_m10_p10", {})
        e = v.get("car_eff_m10_p10", {})
        if a.get("n") or e.get("n"):
            print(f"{k:24s} ann n={a.get('n',0):3d} "
                  f"mean={a.get('mean')} t={a.get('t')} | "
                  f"eff n={e.get('n',0):3d} mean={e.get('mean')} "
                  f"t={e.get('t')}")
    print("--- clustered ---")
    for k, v in clustered_res.items():
        print(k, {kk: (round(vv['mean'], 4) if vv.get('mean') is not None
                       else None,
                      round(vv['t'], 2) if vv.get('t') is not None
                      else None, vv.get('n_reviews'))
                  for kk, vv in v.items()})
    print("--- placebo ---")
    for k, v in placebo_res.items():
        print(k, {kk: (round(vv, 4) if isinstance(vv, float) else vv)
                  for kk, vv in v.items()})
    print("--- trade placebo (eligible) ---")
    for kind, kd in trade_placebo_res.items():
        for k, v in kd.items():
            print(kind, k, {kk: (round(vv, 4) if isinstance(vv, float)
                                 else vv) for kk, vv in v.items()})
    print("--- trade k=5 eligible_only ---")
    for k, v in trade_results.items():
        if k.startswith("k5|") and "eligible_only" in k:
            print(k, {kk: (round(vv, 4) if isinstance(vv, float)
                           else vv) for kk, vv in v.items()})
    print(f"wrote {out_path}")
    print(f"wrote {DETAIL_CSV}")


if __name__ == "__main__":
    main()
