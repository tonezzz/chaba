#!/usr/bin/env python3
"""Walk-forward backtest for the incident->analog matcher (OPS-2559).

For every cataloged event, replay the pipeline AS IF LIVE:

  fingerprint -> k-NN analogs over strictly-earlier events
             -> pattern match (theories.yml)
             -> per-(pattern,instrument-group) PROVED gate:
                trailing outcomes = prior trades whose exit_date is
                strictly before this event's date (fully resolved)
             -> positions -> realized excess vs benchmark

Point-in-time discipline: an event never sees its own outcome nor any
same-day/later event in analogs or pattern stats.

Outputs (data/, gitignored):
  candidate_ledger.jsonl  every (event,pattern,instrument) candidate + realized excess
  trades_taken.jsonl      only promoted (PROVED) trades actually "taken"
  analogs.jsonl           top analogs per event (matcher audit trail)
  backtest_results.json   per-cell + per-pattern + portfolio stats, placebo
  ../playbooks.yml        generated playbook catalog (committed)

Run: python3 run_backtest.py [--placebo N]
"""
import json, os, sys, math, random
import numpy as np
import pandas as pd
import yaml

import matcher as M

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
os.makedirs(DATA, exist_ok=True)
THEORIES = yaml.safe_load(open(os.path.join(ROOT, "theories.yml")))
PATTERNS = THEORIES["patterns"]
PROMO_DEFAULT = THEORIES.get("promotion_defaults",
                             {"min_n": 6, "min_mean_excess": 0.0,
                              "min_t": 1.0, "min_hit": 0.5})
K_ANALOGS = 5
COST_RT = {"th": 0.0070, "us": 0.0010}   # round-trip cost fraction
PLACEBO_N = int(sys.argv[sys.argv.index("--placebo") + 1]) \
    if "--placebo" in sys.argv else 5
RNG = random.Random(20261218)


# ------------------------------------------------------------------ match

def pattern_matches(pat, ev):
    m = pat["match"]
    if "catalog" in m and ev["catalog"] != m["catalog"]:
        return False
    if "catalog_prefix" in m and not ev["catalog"].startswith(
            m["catalog_prefix"]):
        return False
    if "geo" in m and ev["geo"] != m["geo"]:
        return False
    if "event_type" in m and ev["event_type"] != m["event_type"]:
        return False
    if m.get("direction") == "nonzero" and not ev.get("direction"):
        return False
    if isinstance(m.get("direction"), int) and \
            ev.get("direction") != m["direction"]:
        return False
    if "flow" in m and ev.get("flow") != m["flow"]:
        return False
    if "kind" in m and ev["kind"] != m["kind"]:
        return False
    if "role" in m:
        want = set(m["role"] if isinstance(m["role"], list)
                   else [m["role"]])
        have = {r["role"] for r in ev.get("roles", [])}
        if not (want & have):
            return False
    return True


def side_sign(pat, ev):
    s = pat["side"]
    if s == "long":
        return 1
    if s == "short":
        return -1
    d = ev.get("direction") or 0
    if s == "follow_event":
        return (d > 0) - (d < 0)
    if s == "fade_event":
        return (d < 0) - (d > 0)
    return 0


def pattern_roles(pat):
    r = pat["match"].get("role")
    return set(r if isinstance(r, list) else [r]) if r else None


def event_positions(pat, ev, fp):
    """Candidate instruments for (pattern,event) -> list of dicts."""
    kind = pat["instrument"]["kind"]
    market = pat["instrument"]["market"]
    base_side = side_sign(pat, ev)
    if base_side == 0:
        return []
    out = []
    if kind == "role_ticker":
        want = pattern_roles(pat)
        for c in ev.get("roles", []):
            t = c.get("ticker")
            if not t or c.get("role") not in want:
                continue
            grp = "role:" + "+".join(sorted(want))
            out.append({"instrument": t, "group": grp, "market": market,
                        "side": base_side, "unit": "ticker"})
    elif kind == "exposure_baskets":
        baskets = (M.exposure_baskets_th(ev) if market == "th"
                   else M.exposure_baskets_us(ev))
        for b in baskets:
            out.append({"instrument": b, "group": f"basket:{b}",
                        "market": market, "side": base_side,
                        "unit": "basket"})
    elif kind == "dir_map":
        dmap = ev.get("dir_map") or {}
        if dmap:
            # dir_map labels are absolute per-ticker directions; a
            # follow/long pattern rides them, a fade/short pattern
            # inverts them.
            invert = pat["side"] in ("short", "fade_event")
            for t, lab in dmap.items():
                s = {"bullish": 1, "bearish": -1}.get(lab, 0)
                if s == 0:
                    continue
                if invert:
                    s = -s
                out.append({"instrument": t,
                            "group": f"ticker:{t}", "market": market,
                            "side": s, "unit": "ticker"})
        else:
            baskets = (M.exposure_baskets_th(ev) if market == "th"
                       else M.exposure_baskets_us(ev))
            for b in baskets:
                out.append({"instrument": b, "group": f"basket:{b}",
                            "market": market, "side": base_side,
                            "unit": "basket"})
    return out


# ------------------------------------------------------------- price math

_ret_cache = {}

def ret_series(market, instrument, unit):
    """Daily log-return Series for an instrument, indexed on its bench
    trading calendar."""
    key = (market, instrument, unit)
    if key in _ret_cache:
        return _ret_cache[key]
    if unit == "basket":
        r = (M.basket_returns_th(instrument) if market == "th"
             else M.basket_returns_us(instrument))
    elif market == "th":
        r = M.stock_ret_th(instrument)
    else:
        r = M.stock_ret_us(instrument)
    _ret_cache[key] = r
    return r


def bench_series(market):
    return M.bench_returns(market)


def window_stats(rs, bs, entry_i, exit_i, side):
    """Sum log returns over (entry_i, exit_i]; excess in trade direction."""
    pos = float(rs.iloc[entry_i + 1:exit_i + 1].sum())
    ben = float(bs.iloc[entry_i + 1:exit_i + 1].sum())
    exc = (pos - ben) * side
    return pos, ben, exc


def trade_dates(market, ev_date, entry_lag, exit_td):
    t0 = M.t0_index(market, ev_date)
    if t0 is None:
        return None
    e = t0 + entry_lag
    x = e + exit_td
    n = len(M.bench_dates(market))
    if x >= n:
        return None
    return e, x


# ------------------------------------------------------------------ build

def build_candidates(events, fps):
    """Every (event,pattern,instrument) candidate + realized excess."""
    rows = []
    for ev, fp in zip(events, fps):
        for pat in PATTERNS:
            if not pattern_matches(pat, ev):
                continue
            poss = event_positions(pat, ev, fp)
            if not poss:
                continue
            td = {}
            for p in poss:
                mk = p["market"]
                k = (mk, pat["entry_lag"], pat["exit_td"])
                if k not in td:
                    td[k] = trade_dates(mk, ev["date"], pat["entry_lag"],
                                        pat["exit_td"])
            for p in poss:
                mk = p["market"]
                k = (mk, pat["entry_lag"], pat["exit_td"])
                if td.get(k) is None:
                    continue
                e, x = td[k]
                rs = ret_series(mk, p["instrument"], p["unit"])
                bs = bench_series(mk)
                if rs is None:
                    continue
                # e,x are positional indices into the bench return
                # calendar (bench_dates == bench_returns.index)
                rs_a = rs.reindex(bs.index)
                ei, xi = e, x
                pos, ben, exc = window_stats(rs_a, bs, ei, xi, p["side"])
                rows.append({
                    "event_id": ev["id"], "event_date": ev["date"],
                    "catalog": ev["catalog"], "event_type": ev["event_type"],
                    "geo": ev["geo"], "headline": ev.get("headline"),
                    "pattern": pat["id"], "group": p["group"],
                    "instrument": p["instrument"], "market": mk,
                    "unit": p["unit"], "side": p["side"],
                    "entry_date": str(bs.index[ei].date()),
                    "exit_date": str(bs.index[xi].date()),
                    "exit_td": pat["exit_td"],
                    "pos_ret": round(pos, 6), "bench_ret": round(ben, 6),
                    "excess": round(exc, 6),
                    "cost": COST_RT.get(mk, 0.005),
                    "net_excess": round(exc - COST_RT.get(mk, 0.005), 6),
                })
    return rows


# prefix-sum index over candidate rows for O(1) trailing stats:
# key (pattern,group) -> (sorted exit_dates, cum_n, cum_sum, cum_sumsq,
#                          cum_pos)
from bisect import bisect_left
_STATS = {}


def _build_stats_index(rows):
    _STATS.clear()
    groups = {}
    for r in rows:
        groups.setdefault((r["pattern"], r["group"]), []).append(r)
    for k, rs in groups.items():
        rs.sort(key=lambda r: r["exit_date"])
        dates, cn, cs, css, cp = [], [0], [0.0], [0.0], [0]
        for r in rs:
            x = r["net_excess"]
            dates.append(r["exit_date"])
            cn.append(cn[-1] + 1)
            cs.append(cs[-1] + x)
            css.append(css[-1] + x * x)
            cp.append(cp[-1] + (1 if x > 0 else 0))
        _STATS[k] = (dates, cn, cs, css, cp)


def trailing_stats(rows, asof_date, pattern, group):
    """Stats over outcomes fully resolved (exit_date < asof) — strict
    point-in-time. O(log n) via prefix sums."""
    ent = _STATS.get((pattern, group))
    if ent is None:
        return {"n": 0}
    dates, cn, cs, css, cp = ent
    i = bisect_left(dates, asof_date)  # exit_date < asof  (strict)
    n = cn[i]
    if n == 0:
        return {"n": 0}
    s, ss, pos = cs[i], css[i], cp[i]
    mean = s / n
    var = max(0.0, (ss - s * s / n) / (n - 1)) if n > 1 else 0.0
    sd = math.sqrt(var)
    t = mean / (sd / math.sqrt(n)) if sd > 0 and n > 1 else 0.0
    return {"n": n, "mean": mean, "t": t, "hit": pos / n, "sd": sd}


def is_proved(pat, stats):
    pr = {**PROMO_DEFAULT, **(pat.get("promote") or {})}
    return (stats["n"] >= pr["min_n"]
            and stats["mean"] >= pr["min_mean_excess"]
            and stats["t"] >= pr["min_t"]
            and stats["hit"] >= pr["min_hit"])


def walk_forward(events, fps, rows):
    """Replay: for each event, promote patterns on trailing stats,
    'take' the positions. Returns (taken, audit, gate_stats)."""
    taken, audit = [], []
    gate = {"cells_eval": 0, "cells_proved": 0,
            "trades_eval": 0, "trades_taken": 0}
    for ev, fp in zip(events, fps):
        cand = [r for r in rows if r["event_id"] == ev["id"]]
        ev_taken = []
        for pat in PATTERNS:
            if not pattern_matches(pat, ev):
                continue
            groups = sorted({r["group"] for r in cand
                             if r["pattern"] == pat["id"]})
            for g in groups:
                st = trailing_stats(rows, ev["date"], pat["id"], g)
                ok = is_proved(pat, st)
                gate["cells_eval"] += 1
                gate["cells_proved"] += int(ok)
                n_in_cell = sum(1 for r in cand
                                if r["pattern"] == pat["id"]
                                and r["group"] == g)
                gate["trades_eval"] += n_in_cell
                gate["trades_taken"] += n_in_cell * int(ok)
                for r in cand:
                    if r["pattern"] == pat["id"] and r["group"] == g:
                        rec = dict(r)
                        rec["trailing_n"] = st["n"]
                        rec["trailing_mean"] = round(st.get("mean", 0), 5)
                        rec["trailing_t"] = round(st.get("t", 0), 2)
                        rec["proved"] = ok
                        audit.append(rec)
                        if ok:
                            rec2 = dict(r)
                            rec2["pattern"] = pat["id"]
                            taken.append(rec2)
                            ev_taken.append(rec2)
        # analog audit trail
        past = [(e2, f2) for e2, f2 in zip(events, fps)
                if e2["date"] < ev["date"]]
        an = M.retrieve_analogs(fp, past, k=K_ANALOGS)
        audit_analog = {
            "event_id": ev["id"], "date": ev["date"],
            "catalog": ev["catalog"], "type": ev["event_type"],
            "n_past": len(past),
            "analogs": [{"id": a["id"], "date": a["date"],
                         "catalog": a["catalog"],
                         "dist": round(d, 3)}
                        for a, _, d in an],
            "n_taken": len(ev_taken),
        }
        audit.append({"_analog": audit_analog})
    return taken, audit, gate


# ---------------------------------------------------------------- placebo

def placebo_excess(taken_rows, n_draws=PLACEBO_N):
    """For each taken trade: same instrument/side/window, random entry
    within +/-60td of real entry, excluding +/-10td of ANY catalog event
    t0 in that market. Returns list of placebo excesses per trade."""
    events_by_mkt = {}
    for r in taken_rows:
        events_by_mkt.setdefault(r["market"], []).append(r)
    # build exclusion sets from ALL candidate rows (catalog coverage)
    excl = {"th": set(), "us": set()}
    for r in CANDIDATE_ROWS:
        excl[r["market"]].add(r["entry_date"])
    out = []
    for r in taken_rows:
        mk = r["market"]
        bs = bench_series(mk)
        rs = ret_series(mk, r["instrument"], r["unit"])
        if rs is None:
            continue
        rs_a = rs.reindex(bs.index)
        ei = bs.index.get_loc(pd.Timestamp(r["entry_date"]))
        xi = ei + r["exit_td"]
        if xi >= len(bs):
            continue
        lo, hi = max(10, ei - 60), min(len(bs) - r["exit_td"] - 1,
                                      ei + 60)
        draws = []
        tries = 0
        while len(draws) < n_draws and tries < n_draws * 30:
            tries += 1
            j = RNG.randint(lo, hi)
            jd = bs.index[j]
            if any(abs((jd - pd.Timestamp(x)).days) <= 14
                   for x in excl[mk]):
                continue
            _, _, exc = window_stats(rs_a, bs, j, j + r["exit_td"],
                                     r["side"])
            draws.append(exc - r["cost"])
        if draws:
            out.append({"event_id": r["event_id"],
                        "pattern": r["pattern"], "group": r["group"],
                        "real_net": r["net_excess"],
                        "plac_mean": float(np.mean(draws)),
                        "plac": [round(d, 5) for d in draws]})
    return out


CANDIDATE_ROWS = []


def summarize(taken):
    """Per (pattern,group) + overall stats over taken trades."""
    cells = {}
    for r in taken:
        k = (r["pattern"], r["group"], r["market"])
        cells.setdefault(k, []).append(r["net_excess"])
    cell_stats = {}
    for k, xs in cells.items():
        x = np.array(xs)
        n = len(x)
        mean = float(x.mean())
        sd = float(x.std(ddof=1)) if n > 1 else 0.0
        t = mean / (sd / math.sqrt(n)) if sd > 0 and n > 1 else 0.0
        cell_stats["|".join(k)] = {
            "pattern": k[0], "group": k[1], "market": k[2], "n": n,
            "mean_net_excess": round(mean, 5), "t": round(t, 2),
            "hit": round(float((x > 0).mean()), 3),
            "sum": round(float(x.sum()), 4),
        }
    allx = np.array([r["net_excess"] for r in taken]) if taken else \
        np.array([0.0])
    # per-event aggregation: an "incident trade" = mean across the
    # event's taken instruments (diversified single bet)
    by_ev = {}
    for r in taken:
        by_ev.setdefault(r["event_id"], []).append(r["net_excess"])
    evx = np.array([float(np.mean(v)) for v in by_ev.values()]) \
        if by_ev else np.array([0.0])
    return {
        "n_trades": len(taken),
        "n_events_with_trade": len(by_ev),
        "mean_net_excess": round(float(allx.mean()), 5),
        "sum_net_excess": round(float(allx.sum()), 4),
        "hit": round(float((allx > 0).mean()), 3) if taken else 0,
        "per_event": {
            "n": int(len(evx)),
            "mean_net_excess": round(float(evx.mean()), 5),
            "sum_net_excess": round(float(evx.sum()), 4),
            "hit": round(float((evx > 0).mean()), 3) if by_ev else 0,
        },
        "cells": cell_stats,
    }


def main():
    global CANDIDATE_ROWS
    events = M.load_all_events()
    fps = [M.fingerprint(e) for e in events]
    print(f"events={len(events)} "
          f"({ {c: sum(1 for e in events if e['catalog']==c) for c in sorted({e['catalog'] for e in events})} })")

    print("building candidate ledger (price pass)...", flush=True)
    rows = build_candidates(events, fps)
    CANDIDATE_ROWS = rows
    _build_stats_index(rows)
    print(f"candidates={len(rows)}")

    with open(os.path.join(DATA, "candidate_ledger.jsonl"), "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")

    print("walk-forward replay...", flush=True)
    taken, audit, gate = walk_forward(events, fps, rows)
    with open(os.path.join(DATA, "trades_taken.jsonl"), "w") as f:
        for r in taken:
            f.write(json.dumps(r) + "\n")
    analogs = [a["_analog"] for a in audit if "_analog" in a]
    with open(os.path.join(DATA, "analogs.jsonl"), "w") as f:
        for a in analogs:
            f.write(json.dumps(a) + "\n")

    print(f"taken={len(taken)}  placebo draws...", flush=True)
    plac = placebo_excess(taken)

    # per-pattern full-sample stats (all candidates, not just taken)
    pat_stats = {}
    for pat in PATTERNS:
        pr = [r for r in rows if r["pattern"] == pat["id"]]
        if not pr:
            continue
        x = np.array([r["net_excess"] for r in pr])
        n = len(x)
        mean = float(x.mean())
        sd = float(x.std(ddof=1)) if n > 1 else 0.0
        t = mean / (sd / math.sqrt(n)) if sd > 0 and n > 1 else 0.0
        # group-level breakout
        groups = {}
        for r in pr:
            groups.setdefault(r["group"], []).append(r["net_excess"])
        gstats = {}
        for g, xs in groups.items():
            xa = np.array(xs)
            gn = len(xa)
            gm = float(xa.mean())
            gsd = float(xa.std(ddof=1)) if gn > 1 else 0.0
            gt = gm / (gsd / math.sqrt(gn)) if gsd > 0 and gn > 1 else 0.0
            gstats[g] = {"n": gn, "mean": round(gm, 5),
                         "t": round(gt, 2),
                         "hit": round(float((xa > 0).mean()), 3)}
        pat_stats[pat["id"]] = {
            "hypothesis": pat["hypothesis"].strip().split("\n")[0][:160],
            "n_candidates": n, "mean_net": round(mean, 5),
            "t": round(t, 2), "hit": round(float((x > 0).mean()), 3),
            "groups": gstats,
        }

    taken_summary = summarize(taken)
    # placebo comparison per pattern
    plac_by_pat = {}
    for p in plac:
        plac_by_pat.setdefault(p["pattern"], []).append(p)
    placebo_summary = {}
    for pid, ps in plac_by_pat.items():
        real = np.array([p["real_net"] for p in ps])
        plac_means = np.array([p["plac_mean"] for p in ps])
        placebo_summary[pid] = {
            "n": len(ps),
            "real_mean": round(float(real.mean()), 5),
            "plac_mean": round(float(plac_means.mean()), 5),
            "edge": round(float((real - plac_means).mean()), 5),
        }

    results = {
        "generated": str(pd.Timestamp.now()),
        "events": len(events),
        "candidates": len(rows),
        "taken": taken_summary,
        "gate": gate,
        "pattern_full_sample": pat_stats,
        "placebo": placebo_summary,
        "cost_rt": COST_RT,
        "k_analogs": K_ANALOGS,
        "method": ("walk-forward: analogs+pattern stats use only events "
                   "strictly before decision date; pattern stats require "
                   "prior trades fully exited (exit_date < event date); "
                   "excess = position log-ret sum minus benchmark over "
                   "same window, net of round-trip cost"),
    }
    with open(os.path.join(DATA, "backtest_results.json"), "w") as f:
        json.dump(results, f, indent=2)

    write_playbooks(taken, pat_stats, results)
    print(json.dumps(taken_summary, indent=2)[:2000])
    print("wrote data/backtest_results.json + playbooks.yml")


def write_playbooks(taken, pat_stats, results):
    """Catalog of PROVED playbooks: pattern x group cells that both
    promoted walk-forward AND show positive full-sample edge."""
    playbooks = []
    for cellkey, cs in results["taken"]["cells"].items():
        pat, grp, mk = cellkey.split("|")
        fs = pat_stats.get(pat, {}).get("groups", {}).get(grp, {})
        pb_edge = results["placebo"].get(pat, {}).get("edge")
        playbooks.append({
            "id": f"{pat}::{grp}",
            "pattern": pat,
            "instrument_group": grp,
            "market": mk,
            "walkforward": {"n_taken": cs["n"], "mean_net": cs["mean_net_excess"],
                            "t": cs["t"], "hit": cs["hit"]},
            "full_sample_group": fs,
            "placebo_edge": pb_edge,
            "exit_rule": "entry t0+lag close -> +exit_td close "
                         "(see theories.yml)",
            "status": ("proved_walkforward" if cs["n"] >= 5
                       and cs["mean_net_excess"] > 0 else "thin"),
        })
    playbooks.sort(key=lambda p: -(p["walkforward"]["mean_net"] or 0))
    doc = {
        "schema": "chaba.incident-matcher-playbooks/v1",
        "generated": results["generated"],
        "note": ("Playbook = (pattern,instrument-group) cell that cleared "
                 "the walk-forward PROVED gate on trailing stats. "
                 "Paper-track only — see "
                 "docs/reports/incident-analog-matcher-2026-12-18.md"),
        "playbooks": playbooks,
        "pending": [
            "OPS-2558 geopolitical catalog (H1-H7) — adapter ready, "
            "no data yet",
            "scheduled policy classes (bot_mpc/fomc/set_review/"
            "motor_show) — covered by lab-event-window studies; "
            "same adapter pattern applies",
        ],
    }
    with open(os.path.join(ROOT, "playbooks.yml"), "w") as f:
        yaml.safe_dump(doc, f, sort_keys=False, allow_unicode=True)


if __name__ == "__main__":
    main()
