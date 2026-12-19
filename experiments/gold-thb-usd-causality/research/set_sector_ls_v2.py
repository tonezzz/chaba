#!/usr/bin/env python3
"""SET sector LS v2 — execution-realistic upgrades to set_sector_ls.py.

Card: sector-ls-v2-cover-on-demotion-rule-real-0fca7f (OPS-2621).
Follow-up to OPS-2602 (set_sector_ls.py eval, report
set-sector-ls-2026-12-15.md) and OPS-2618 / set-short-leg-feasibility
(2026-12-18 memo: SBL via TTB Wealth confirmed; stock-borrow basket is
the chosen expression).

v1 modeled the LS at GROUP level (EW of member returns) with flat
per-turnover costs and static eligibility. v2 moves the short leg to
single-name level and adds the rules reality imposes:

  1. COVER-ON-DEMOTION — a shorted name that drops out of SET100
     mid-hold becomes non-shortable (SET rule post-2026-11-16:
     eligible = SET100 constituents + SSF underlyings + ETF/DR/NVDR).
     The position is force-covered at the first trading day after
     valid_to; it earns the short P&L only until cover. Counted and
     priced explicitly. Long leg unaffected (shares can be held).
  2. REAL BORROW COST — 3.5%/yr on outstanding short notional,
     daily-accrued (calendar days/365), per-name until exit/cover,
     instead of a flat % of turnover. Plus a per-roll borrow-side
     spread (default 10bp x |dShortW| per rebalance — locate/friction;
     sensitivity reported). WHT 15% applies to the lender side of the
     SBL fee (borrower quotes are gross) — noted, not modeled.
     On-call recall CANNOT be modeled — flagged as operational risk.
  3. EXECUTION RULES (encoded where possible at monthly granularity):
     - no borrow across XD/XR/XW: candidate shorts with a corporate-
       action ex-date inside the intended hold month are excluded at
       entry and the group weight renormalizes over remaining names
       (counted). ca_type set {XD, XR, XW, XD(ST), XB, SPLIT} from
       trading-strategy-eval/corporate-actions-v1.jsonl.
     - uptick rule: a short entered the day after a >=10% down close
       must fill strictly above the last price. Flagged per entry;
       optional flat penalty (--uptick-bps) as sensitivity.
     - ATO/ATC: rebalance assumed at month-end close; opening/closing
       auction restrictions noted, not modeled (no intraday fills).

Basket construction (matches set_ls_short_coverage.py): at each
invested month-end rebalance, bottom-tercile fine sectors get weight
-1/n_bot split EW across eligible member stocks (PIT member of the
SET50+SET100 union, known sector, live<=45d at rebalance, SET100-PIT
member for the short leg, finite price). Long leg mirrors with +1/n_top
and no SET100/CA restrictions.

Usage (worktree/exec checkout with data/ staged):
  python3 research/set_sector_ls_v2.py --from 2007-01-01 \
      --out ../../docs/reports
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
import set_sector_rotation as sr       # noqa: E402

COST = sr.COST                        # 0.0015 long-leg per |dw|
LOOKBACK = 12
LEVEL_COL = "sector"
BORROW_ANN = 0.035                    # 3.5%/yr SBL fee on borrow notional
ROLL_BPS = 10.0                       # per-roll short-side spread, bps
UPTICK_DROP = -0.10                   # close-to-close <= -10% -> uptick
CA_TYPES = {"XD", "XR", "XW", "XD(ST)", "XB", "SPLIT"}
CA_FILE = ROOT.parent / "trading-strategy-eval" / \
    "corporate-actions-v1.jsonl"


# ---------------------------------------------------------------- data --

def load_intervals(data, pit_csv):
    """symbol -> {'all': [(from,to)], 'set100': [(from,to)]}.

    Two representations per side: 'str' tuples for sr.members_at
    (string compare) and 'ts' Timestamps for demotion dating.
    'all' = SET50 u SET100 union (eval universe); 'set100' = the
    short-sale eligibility floor."""
    out = {}
    for r in sr.sc.load_pit(Path(data) / pit_csv):
        if r["index"] not in ("SET50", "SET100"):
            continue
        sym = r["symbol"]
        rec = out.setdefault(sym, {"all": [], "set100": []})
        s_iv = (r["valid_from"], r["valid_to"])
        t_iv = (pd.Timestamp(r["valid_from"]),
                pd.Timestamp(r["valid_to"]))
        rec["all"].append((s_iv, t_iv))
        if r["index"] == "SET100":
            rec["set100"].append((s_iv, t_iv))
    uni_all = {s: [x[0] for x in v["all"]] for s, v in out.items()}
    uni_100 = {s: [x[0] for x in v["set100"]]
               for s, v in out.items() if v["set100"]}
    iv_ts = {s: {"all": [x[1] for x in v["all"]],
                 "set100": [x[1] for x in v["set100"]]}
             for s, v in out.items()}
    return uni_all, uni_100, iv_ts


def member_at(intervals, d):
    ds = str(d.date())
    return any(a <= ds <= b for a, b in intervals)


def covering_interval(intervals, d):
    """The membership interval active at d with the LATEST valid_to
    (PIT rows are per-review-period; overlapping rows for one symbol
    are merged by taking the max end). `intervals` are
    (valid_from, valid_to) Timestamps."""
    best = None
    for a, b in intervals:
        if a <= d <= b and (best is None or b > best[1]):
            best = (a, b)
    return best


def symbol_member_on(intervals_str, datestr):
    ds = str(pd.Timestamp(datestr).date())
    return any(a <= ds <= b for a, b in intervals_str)


def load_ca_exdates(path):
    """ticker -> set of xdate strings for borrow-relevant CA types."""
    out = {}
    p = Path(path)
    if not p.exists():
        return out
    for line in p.read_text().splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("ca_type") in CA_TYPES and r.get("xdate"):
            out.setdefault(str(r["ticker"]).upper(), set()).add(
                str(r["xdate"])[:10])
    return out


def prepare(data, stocks_sub, sectors_csv, pit_csv, min_members=2):
    """Shared panels: prices, live mask, calendar, month-ends, group
    returns, PIT intervals, regime momentum, CA ex-dates."""
    data = Path(data)
    sectors = {}
    for _, r in pd.read_csv(data / sectors_csv).iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}
    uni_all, uni_100, iv_ts = load_intervals(data, pit_csv)
    want = set(uni_all) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, stocks_sub, want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)], index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    G, cnt, R = sr.build_group_returns(
        P, L, uni_all, sectors, LEVEL_COL, me, min_members)
    ew_all = sr.ew_all_monthly(R, uni_all, me)
    # per-column sorted cal positions where the name is "live" —
    # used to mark delisted/suspended names at their last live price
    live_pos = {c: np.flatnonzero(L[c].values) for c in L.columns}
    ret1 = P.pct_change()             # daily close-close, for uptick
    return {
        "P": P, "L": L, "bench": bench, "cal": cal, "me": me,
        "G": G, "R": R, "ew_all": ew_all, "sectors": sectors,
        "uni_all": uni_all, "uni_100": uni_100, "iv_ts": iv_ts,
        "mkt_mom6": mkt_mom6,
        "live_pos": live_pos, "ret1": ret1,
        "ca": load_ca_exdates(CA_FILE),
    }


# ------------------------------------------------------------- baskets --

def baskets(prep, d, dn, top, bot, cfg):
    """Stock-level long/short weight dicts at rebalance date d.

    Returns (wl, ws, meta) where wl/ws map symbol -> signed weight
    (longs +, shorts -), each leg summing to +/-1 over filled names.
    meta counts CA-excluded, non-SET100 and unborrowable short
    candidates.

    Borrow overlay (cfg["borrow"] = {symbol: route} | None): when set,
    a short candidate must ALSO be in the borrow snapshot (the decided
    SBL+SSF expression — same-sector next-best-name substitution is
    the re-EW across surviving members; a bottom-tercile group with
    zero survivors is dropped and its weight lands in
    uncovered_notional). borrow=None reproduces v2 exactly.
    """
    P, L, cal = prep["P"], prep["L"], prep["cal"]
    sectors, uni_all, uni_100 = (prep["sectors"], prep["uni_all"],
                                 prep["uni_100"])
    ca = prep["ca"]
    borrow = cfg.get("borrow")
    grp_of = {}
    for t in sr.members_at(uni_all, d):
        s = sectors.get(t, {}).get(LEVEL_COL)
        if s and s != "UNKNOWN" and t in P.columns \
                and bool(L.loc[d, t]) and np.isfinite(P.loc[d, t]):
            grp_of[t] = s
    wl, ws = {}, {}
    n_ca_excl = n_not100 = n_borr = 0
    subs, unc_names, dropped = [], [], []
    raw_cov = 0.0
    for side, groups, sign in (("long", top, +1.0),
                               ("short", bot, -1.0)):
        n_grp = len(groups)
        if not n_grp:
            continue
        for g in groups:
            members = [t for t, gg in grp_of.items() if gg == g]
            if side == "short":
                kept = []
                borr_drop = []
                for t in members:
                    if not member_at(uni_100.get(t, []), d):
                        n_not100 += 1
                        continue
                    if borrow is not None and t not in borrow:
                        n_borr += 1
                        borr_drop.append(t)
                        continue
                    if cfg["ca_exclude"]:
                        xd = {x for x in ca.get(t, ())
                              if str(d.date()) < x <= str(dn.date())}
                        if xd:
                            n_ca_excl += 1
                            continue
                    kept.append(t)
                if borrow is not None and members:
                    n_cov = sum(
                        1 for t in members
                        if member_at(uni_100.get(t, []), d)
                        and t in borrow)
                    raw_cov += (1.0 / n_grp) * n_cov / len(members)
                if not kept:
                    if members:
                        dropped.append(g)
                        unc_names += [f"{t}>{g}" for t in borr_drop]
                    members = []
                else:
                    subs += [f"{t}>{g}" for t in borr_drop]
                    members = kept
            if not members:
                continue
            for t in members:
                w = sign / (n_grp * len(members))
                (wl if sign > 0 else ws)[t] = w
    meta = {"ca_excluded": n_ca_excl, "short_not_set100": n_not100,
            "borrow_substituted": n_borr, "substitutions": subs,
            "uncovered_names": unc_names, "dropped_groups": dropped,
            "borrow_coverage_raw": raw_cov}
    return wl, ws, meta


def _exit_info(prep, t, d, dn, is_short, demote_cover=True):
    """(exit_date, exit_px, cover_event|None) for a held name.

    Longs and un-demoted shorts exit at the last live price <= dn.
    Shorts whose SET100 interval ends before dn are covered at the
    first trading day after valid_to (last live price <= that day)
    when demote_cover is on; otherwise they ride to the normal exit
    (the v1 static-eligibility assumption).
    """
    P, L, cal = prep["P"], prep["L"], prep["cal"]
    di = cal.searchsorted(d)
    ni = cal.searchsorted(dn)
    ev = None
    if is_short and demote_cover:
        iv = covering_interval(
            prep["iv_ts"].get(t, {}).get("set100", []), d)
        if iv is not None and iv[1] < dn:
            # PIT rows are per-review-period: a valid_to followed by a
            # contiguous next interval is NOT a demotion. Scan trading
            # days after valid_to for the first day the symbol is
            # genuinely outside SET100.
            ivs = prep["uni_100"].get(t, [])
            ci = cal.searchsorted(iv[1], side="right")
            while ci <= ni:
                cd = cal[ci]
                if not symbol_member_on(ivs, cd):
                    ev = {"symbol": t,
                          "valid_to": str(iv[1].date()),
                          "cover_date": str(cd.date())}
                    ni = ci
                    break
                ci += 1
    # last live cal position in (di, ni]
    pos = prep["live_pos"].get(t)
    if pos is not None and len(pos):
        j = np.searchsorted(pos, ni, side="right") - 1
        if j >= 0 and pos[j] > di:
            ni = int(pos[j])
    xd = cal[ni]
    return xd, float(P.loc[xd, t]), ev


# ---------------------------------------------------------------- sim --

def fmt_holdings(w):
    """'SYM:w' pairs sorted by |w| desc — ledger holdings column."""
    return "|".join(f"{t}:{v:.6f}" for t, v in
                    sorted(w.items(), key=lambda kv: -abs(kv[1])))


def simulate(prep, start, end, cfg):
    """Monthly LS sim. cfg keys:
      lookback, regime_gate, cost_long, borrow_ann, roll_bps,
      demote_cover, ca_exclude, uptick_bps, uptick_drop,
      borrow (optional {sym: route} — SBL/SSF coverage overlay),
      emit_holdings (optional bool — serialize wl/ws into rows),
      extra_gate (optional {Timestamp: bool} — additional flat-gate
        veto ANDed with regime_gate at each decision date; used by
        donchian_overlay_ext_eval.py X1; None = v2 behavior unchanged)
    Returns (rows DataFrame, stats dict, covers list)."""
    P, G, me, cal = prep["P"], prep["G"], prep["me"], prep["cal"]
    mkt_mom6, ret1 = prep["mkt_mom6"], prep["ret1"]
    borrow = cfg.get("borrow")
    di_of = {d: i for i, d in enumerate(cal)}
    eq = 1.0
    prev_w = {}
    rows = []
    covers = []
    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < pd.Timestamp(start) or d > pd.Timestamp(end):
            continue
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        invest = regime_up if cfg["regime_gate"] else True
        extra_gate = cfg.get("extra_gate")
        if extra_gate is not None and not bool(extra_gate.get(d, False)):
            invest = False
        wl, ws, bmeta = ({}, {}, {})
        top_s = bot_s = ""
        if invest:
            sig = sr.momentum(G, d, cfg["lookback"])
            tr = sr.terciles(sig) if sig is not None else None
            if tr is not None:
                top, mid, bot = tr
                top_s, bot_s = "|".join(top), "|".join(bot)
                wl, ws, bmeta = baskets(prep, d, dn, top, bot, cfg)
        w = dict(wl)
        for t, v in ws.items():
            w[t] = w.get(t, 0.0) + v     # signed; shorts negative
        to_l = to_s = 0.0
        for t in set(w) | set(prev_w):
            nw, pw = w.get(t, 0.0), prev_w.get(t, 0.0)
            to_l += abs(max(nw, 0.0) - max(pw, 0.0))
            to_s += abs(min(nw, 0.0) - min(pw, 0.0))
        prev_w = w
        # ---- earn the month ----
        port_gross = 0.0
        borrow_fee = 0.0
        n_cover = 0
        drag_cover = 0.0
        up_flag_n = 0
        up_flag_w = 0.0
        di = di_of[d]
        for t, wt in w.items():
            if wt == 0.0 or t not in P.columns:
                continue
            is_short = wt < 0
            xd, px, ev = _exit_info(prep, t, d, dn, is_short,
                                    cfg["demote_cover"])
            entry = float(P.loc[d, t])
            if not np.isfinite(entry) or entry <= 0 or px <= 0:
                continue
            r = px / entry - 1.0
            port_gross += wt * r
            if ev is not None:
                n_cover += 1
                covers.append({"rebalance": str(d.date()),
                               "earn_month": str(dn.date()),
                               **ev})
                # drag vs hypothetical hold-to-dn (still prices)
                _, pxh, _ = _exit_info(prep, t, d, dn, False)
                if pxh > 0:
                    drag_cover += wt * ((pxh / entry - 1.0) - r)
            if is_short:
                days = max((xd - d).days, 0)
                borrow_fee += abs(wt) * cfg["borrow_ann"] * days / 365.0
                # uptick flag: prior trading day close-to-close <= drop
                if di > 0:
                    rp = ret1.iloc[di - 1].get(t, np.nan)
                    if np.isfinite(rp) and rp <= cfg["uptick_drop"]:
                        up_flag_n += 1
                        up_flag_w += abs(wt)
        cost_l = cfg["cost_long"] * to_l
        cost_s = (cfg["roll_bps"] / 1e4) * to_s
        pen = (cfg["uptick_bps"] / 1e4) * up_flag_w
        port_net = port_gross - cost_l - cost_s - borrow_fee - pen
        eq *= 1.0 + port_net
        row = dict(
            date=str(d.date()), earn_month=str(dn.date()),
            regime_up=int(regime_up), invested=int(invest),
            n_long=len(wl), n_short=len(ws),
            short_notional=round(sum(abs(v) for v in ws.values()), 4),
            groups_long=top_s, groups_short=bot_s,
            to_long=round(to_l, 4), to_short=round(to_s, 4),
            borrow_fee=round(borrow_fee, 6),
            roll_cost=round(cost_s, 6), long_cost=round(cost_l, 6),
            uptick_pen=round(pen, 6),
            port_gross=round(port_gross, 6),
            port_net=round(port_net, 6),
            cover_events=n_cover, cover_drag=round(drag_cover, 6),
            uptick_flag_n=up_flag_n,
            uptick_flag_w=round(up_flag_w, 4),
            ca_excluded=bmeta.get("ca_excluded", 0),
            eq=round(eq, 6))
        if borrow is not None:
            row.update(
                substitutions=";".join(bmeta.get("substitutions", [])),
                uncovered_names=";".join(
                    bmeta.get("uncovered_names", [])),
                dropped_groups="|".join(
                    bmeta.get("dropped_groups", [])),
                n_substituted=len(bmeta.get("substitutions", [])),
                borrow_coverage_raw=round(
                    bmeta.get("borrow_coverage_raw", 0.0), 6),
                uncovered_notional=round(
                    max(0.0, 1.0 - sum(abs(v) for v in ws.values())), 6)
                if invest else 0.0)
        if cfg.get("emit_holdings"):
            row["long_holdings"] = fmt_holdings(wl)
            row["short_holdings"] = fmt_holdings(ws)
            if borrow is not None:
                row["short_routes"] = "|".join(
                    f"{t}:{borrow[t]}" for t in sorted(ws)
                    if t in borrow)
        rows.append(row)
    df = pd.DataFrame(rows)
    stats = {}
    if not df.empty:
        r = df["port_net"]
        n = len(r)
        stats = {
            "n_months": n,
            "window": [df["date"].iloc[0], df["earn_month"].iloc[-1]],
            "ann_pct": round(float(r.mean() * 12 * 100), 2),
            "hit_rate": round(float((r > 0).mean()), 3),
            "t_stat": round(float(r.mean() / (r.std() / np.sqrt(n))), 2)
            if n > 2 and r.std() else None,
            "total_ret_pct": round((df["eq"].iloc[-1] - 1) * 100, 2),
            "maxdd_pct": round(
                float((df["eq"] / df["eq"].cummax() - 1).min()) * 100, 2),
            "avg_borrow_fee_mo_pct": round(
                float(df["borrow_fee"].mean()) * 100, 3),
            "avg_to_short": round(float(df["to_short"].mean()), 4),
            "avg_to_long": round(float(df["to_long"].mean()), 4),
            "cover_events_total": int(df["cover_events"].sum()),
            "months_with_cover": int((df["cover_events"] > 0).sum()),
            "invested_months": int(df["invested"].sum()),
            "covers_per_invested_month": round(
                float(df["cover_events"].sum())
                / max(int(df["invested"].sum()), 1), 2),
            "avg_short_notional": round(
                float(df.loc[df["invested"] == 1, "short_notional"]
                      .mean()), 3)
            if (df["invested"] == 1).any() else None,
            "uptick_flag_entries": int(df["uptick_flag_n"].sum()),
            "uptick_flag_notional": round(
                float(df["uptick_flag_w"].sum()), 2),
            "cover_drag_total_pct": round(
                float(df["cover_drag"].sum()) * 100, 2),
            "ca_excluded_total": int(df["ca_excluded"].sum()),
        }
        yrs = (pd.Timestamp(df["earn_month"].iloc[-1])
               - pd.Timestamp(df["date"].iloc[0])).days / 365.25
        if yrs:
            stats["cagr_pct"] = round(
                (df["eq"].iloc[-1] ** (1 / yrs) - 1) * 100, 2)
            dr = df["eq"].pct_change().dropna()
            stats["sharpe_mo"] = round(
                float(dr.mean() / dr.std() * np.sqrt(12)), 2) \
                if len(dr) > 2 and dr.std() else None
    return df, stats, covers


# ---------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--ca", default=str(CA_FILE))
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--out", default="/tmp/set-sector-ls-v2")
    ap.add_argument("--borrow-ann", type=float, default=BORROW_ANN)
    ap.add_argument("--roll-bps", type=float, default=ROLL_BPS)
    a = ap.parse_args()

    prep = prepare(a.data, a.stocks, a.sectors, a.pit, a.min_members)
    prep["me"] = prep["me"][prep["me"] <= pd.Timestamp(a.end)] \
        if a.end else prep["me"]
    # CA file may be overridden for tests
    if a.ca != str(CA_FILE):
        prep["ca"] = load_ca_exdates(a.ca)

    base = dict(lookback=LOOKBACK, regime_gate=True, cost_long=COST,
                borrow_ann=a.borrow_ann, roll_bps=a.roll_bps,
                demote_cover=True, ca_exclude=True,
                uptick_bps=0.0, uptick_drop=UPTICK_DROP)
    variants = {
        # stock-level, sym 15bp both legs, demotion ON — isolates the
        # cover-on-demotion effect vs the group-level v1 eval
        "stock_sym15": {**base, "borrow_ann": 0.0, "roll_bps": 15.0},
        # v1-equivalent asymmetric flat costs (15bp long / 45bp short
        # per unit turnover), demotion OFF + no CA rule — closest v1
        # replica at stock level
        "v1replica": {**base, "borrow_ann": 0.0, "roll_bps": 45.0,
                      "demote_cover": False, "ca_exclude": False},
        # PRIMARY v2: demotion + real borrow + CA exclusion
        "v2_realborrow": base,
        # demotion OFF under real borrow — prices the cover rule
        "v2_nodemote": {**base, "demote_cover": False},
        # no CA exclusion under real borrow — prices the XD/XR/XW rule
        "v2_noca": {**base, "ca_exclude": False},
        # borrow-fee sensitivity: double fee
        "v2_borrow2x": {**base, "borrow_ann": a.borrow_ann * 2},
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "card": "sector-ls-v2-cover-on-demotion-rule-real-0fca7f",
        "parent": "set-sector-ls-2026-12-15.md (OPS-2602)",
        "feasibility": "set-short-leg-feasibility-2026-12-18.md",
        "window": [a.start, a.end or str(prep["me"][-1].date())],
        "lookback": LOOKBACK, "level": LEVEL_COL,
        "borrow_ann": a.borrow_ann, "roll_bps": a.roll_bps,
        "cost_long": COST,
        "wht_note": "15% WHT applies to the lender side of the SBL "
                    "fee; borrower quotes are gross — not added.",
        "recall_note": "SBL on-call recall cannot be modeled — "
                       "operational risk, see report.",
        "rules": {
            "cover_on_demotion": "shorted name leaving SET100 PIT "
                                 "mid-hold -> cover at first trading "
                                 "day after valid_to",
            "ca_exclude": "no short entry when an XD/XR/XW/XB/SPLIT "
                          "ex-date falls inside the hold month",
            "uptick": "flag only: prior-day close-close <= -10% "
                      "-> strict-uptick next day (penalty=0 base)",
            "ato_atc": "rebalance at month-end close; auction-session "
                       "restrictions noted, not modeled",
        },
    }, "variants": {}, "covers": {}}
    cover_rows = []
    for name, cfg in variants.items():
        df, stats, covers = simulate(prep, a.start,
                                     a.end or str(prep["me"][-1]),
                                     cfg)
        df.to_csv(out / f"ls-v2-{name}.csv", index=False)
        results["variants"][name] = {
            "cfg": {k: v for k, v in cfg.items()},
            "stats": stats}
        if name == "v2_realborrow":
            cover_rows = covers
            # per-year cover counts
            if covers:
                cy = {}
                for c in covers:
                    y = c["cover_date"][:4]
                    cy[y] = cy.get(y, 0) + 1
                results["cover_events_by_year"] = cy
                results["cover_detail_head"] = covers[:50]
    (out / "set-sector-ls-v2-2026-12-18.json").write_text(
        json.dumps(results, indent=2, default=str))
    write_md(results, out / "set-sector-ls-v2-2026-12-18.md")
    print(json.dumps({"wrote": str(out)}, indent=2))


def write_md(res, path):
    L = []
    L.append("# SET sector LS v2 — execution-realistic upgrades — "
             "2026-12-18\n")
    L.append("Card: sector-ls-v2-cover-on-demotion-rule-real-"
             "0fca7f (OPS-2621). Follow-up to OPS-2602 "
             "(set-sector-ls-2026-12-15.md) + OPS-2618 "
             "(set-ls-expression-feasibility-2026-12-15.md) + "
             "set-short-leg-feasibility-2026-12-18.md.\n")
    m = res["meta"]
    L.append(f"Window {m['window']}, mom{m['lookback']} fine-sector "
             f"dollar-neutral LS, regime6m gate. Borrow "
             f"{m['borrow_ann']*100:.2f}%/yr + roll {m['roll_bps']}bp; "
             f"long cost {m['cost_long']*100:.2f}%/|dw|. {m['wht_note']} "
             f"{m['recall_note']}\n")
    L.append("## Variant stats (monthly net)\n")
    L.append("| variant | n | ann% | hit | t | total% | CAGR% | "
             "Sharpe(mo) | maxDD% | borrow/mo % | to_s | "
             "short not | covers/mo | cover drag % | CA excl | "
             "uptick flags |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name, v in res["variants"].items():
        s = v["stats"]
        L.append(
            f"| {name} | {s.get('n_months','?')} | "
            f"{s.get('ann_pct','?')} | {s.get('hit_rate','?')} | "
            f"{s.get('t_stat','?')} | {s.get('total_ret_pct','?')} | "
            f"{s.get('cagr_pct','?')} | {s.get('sharpe_mo','?')} | "
            f"{s.get('maxdd_pct','?')} | "
            f"{s.get('avg_borrow_fee_mo_pct','?')} | "
            f"{s.get('avg_to_short','?')} | "
            f"{s.get('avg_short_notional','?')} | "
            f"{s.get('covers_per_invested_month','?')} | "
            f"{s.get('cover_drag_total_pct','?')} | "
            f"{s.get('ca_excluded_total','?')} | "
            f"{s.get('uptick_flag_entries','?')} |")
    L.append("\n## Cover-on-demotion events (v2_realborrow)\n")
    L.append(f"- total forced covers: see stats; by year: "
             f"{res.get('cover_events_by_year')}")
    L.append("- first rows: "
             + json.dumps(res.get("cover_detail_head", [])[:10]))
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
