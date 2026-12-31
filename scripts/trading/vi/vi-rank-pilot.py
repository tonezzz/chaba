#!/usr/bin/env python3
"""vi-rank-pilot.py — live-pilot tracker for the pit:rank book.

Card vi-rank-pilot-300k-track (Tony directive 2026-12-15). Stage-1 of
the boil-into-real-trade pathway: ~300k THB real fills vs the
pit:rank leg of docs/reports/edge-exhaust/vi-th-pit-book-costv2-*.json.

Subcommands:
  status                 fill state + invested notional from the ledger
  rebalance --sim JSON   diff filled holdings vs the newest pit:rank
                         selection -> buy/sell list (the 2026-12-31
                         score-date mirror; run after the sim is
                         re-run on a host with the PIT caches)
  report --sim JSON --marks JSON [--asof DATE] [--out FILE]
                         quarterly pilot-vs-sim report: pilot NAV vs
                         book-EW benchmark vs sim-implied path,
                         tracking error, excess; appends the quarter
                         to ledger['quarterly_results'] (kill-bar
                         counter source). With no fills yet it emits
                         the inception/baseline section only.

Ledger:   docs/reports/vi-rank-pilot-ledger.json
Marks:    docs/reports/vi-rank-pilot-marks.json
          {"YYYY-MM-DD": {"SYM.BK": close_thb, ...}} — include "SET.BK"
          for secondary index context. Sparse snapshots are fine;
          more dates = tighter tracking-error estimate.
Sim JSON: sims['pit:rank'] must carry 'selections' {score_date:
          {names:[...]}} and 'quarters' [{from,to,book,bench,excess}].

Stdlib only — no price fetches; marks are operator-supplied so the
same numbers Tony sees at his broker are what get recorded.
"""

import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LEDGER = ROOT / "docs" / "reports" / "vi-rank-pilot-ledger.json"
DEFAULT_MARKS = ROOT / "docs" / "reports" / "vi-rank-pilot-marks.json"
LOT = 100


def load_json(p):
    return json.loads(Path(p).read_text())


def save_json(p, d):
    Path(p).write_text(json.dumps(d, indent=1) + "\n")


def pit_rank_sim(sim_path):
    d = load_json(sim_path)
    sims = d.get("sims") or d
    s = sims.get("pit:rank")
    if s is None:
        sys.exit("no sims['pit:rank'] leg in " + str(sim_path))
    return s


def latest_selection(sim):
    sels = sim.get("selections") or {}
    if not sels:
        sys.exit("sim has no selections")
    sd = max(sels)
    return sd, sels[sd].get("names") or []


def filled(h):
    return h.get("status") == "filled" and h.get("shares")


def holding_cost(h):
    if h.get("cost") is not None:
        return float(h["cost"])
    if h.get("shares") and h.get("price"):
        return float(h["shares"]) * float(h["price"])
    return 0.0


def cmd_status(_a):
    led = load_json(LEDGER)
    rows = led["holdings"]
    invested = sum(holding_cost(h) for h in rows if filled(h))
    cash = led.get("pilot_budget_thb", 0) - sum(
        holding_cost(h) for h in rows if filled(h))
    print(f"pilot budget {led.get('pilot_budget_thb')} THB | "
          f"invested {invested:,.0f} | cash {cash:,.0f} | "
          f"filled {sum(1 for h in rows if filled(h))}/{len(rows)}")
    print(f"{'sym':10} {'sector':7} {'status':13} {'shares':>8} "
          f"{'price':>9} {'cost':>12}")
    for h in rows:
        print(f"{h['sym']:10} {h.get('sector',''):7} "
              f"{h.get('status',''):13} "
              f"{(h.get('shares') or 0):>8} "
              f"{(h.get('price') or 0):>9} "
              f"{holding_cost(h):>12,.0f}")
    qs = led.get("quarterly_results") or []
    if qs:
        streak = 0
        for q in reversed(qs):
            if q.get("bench_deficit"):
                streak += 1
            else:
                break
        print(f"quarterly results: {len(qs)} | consecutive bench "
              f"deficits: {streak} (kill bar = 2-3)")


def cmd_rebalance(a):
    led = load_json(LEDGER)
    sim = pit_rank_sim(a.sim)
    sd, names = latest_selection(sim)
    targets = {n if n.endswith(".BK") else n + ".BK" for n in names}
    held = {h["sym"]: h for h in led["holdings"] if filled(h)}

    # NAV base: invested cost + leftover budget as cash sleeve
    invested = sum(holding_cost(h) for h in held.values())
    budget = led.get("pilot_budget_thb", invested)
    cash = budget - invested
    n = len(targets)
    slice_thb = (invested + cash) / n if n else 0

    marks = {}
    if a.marks and Path(a.marks).exists():
        m = load_json(a.marks)
        dk = sorted(m)
        marks = m[dk[-1]] if dk else {}
    elif a.marks:
        sys.exit(f"marks file not found: {a.marks}")

    print(f"target selection @ {sd}: {n} names, EW slice ~"
          f"{slice_thb:,.0f} THB of {invested + cash:,.0f} NAV")
    print(f"{'action':4} {'sym':10} {'cur_sh':>8} {'tgt_sh':>8} "
          f"{'delta_sh':>9} {'px':>8} {'delta_thb':>11}")
    rows = []
    for sym in sorted(targets | set(held)):
        h = held.get(sym)
        cur = int(h["shares"]) if h else 0
        no_mark = marks.get(sym) is None
        tgt_sh = (int(round(slice_thb / LOT / marks[sym])) * LOT
                  if not no_mark else cur)
        delta = tgt_sh - cur
        px = marks.get(sym)
        dthb = delta * px if px else None
        if sym not in targets:
            tgt_sh, delta, dthb, act = 0, -cur, \
                (-cur * px if px else None), "SELL*"
        elif no_mark:
            act = "NEW?" if cur == 0 else "hold?"
        else:
            act = "BUY" if delta > 0 else "SELL" if delta < 0 else "hold"
        rows.append((act, sym, cur, tgt_sh, delta, px, dthb))
    for r in rows:
        px = f"{r[5]:>8.2f}" if r[5] else "       -"
        dthb = f"{r[6]:>11,.0f}" if r[6] is not None else "          -"
        print(f"{r[0]:5} {r[1]:10} {r[2]:>8} {r[3]:>8} {r[4]:>9} "
              f"{px} {dthb}")
    print("\nSELL* = held name dropped from new selection (exit). "
          "BUY/SELL share targets are EW-of-NAV rounded to lot; "
          "actual fills are Tony's at the broker. Names absent from "
          "marks need a price before sizing — membership diff is "
          "still authoritative.")
    if not marks:
        print("NOTE: no marks file -> share targets not computed; "
              "rerun with --marks once prices are available.")


def _nav(led, marks_row):
    """NAV = cash + sum(shares*mark). Cash = budget - sum(cost)."""
    budget = led.get("pilot_budget_thb", 0)
    invested_cost = sum(holding_cost(h) for h in led["holdings"]
                        if filled(h))
    cash = budget - invested_cost
    mv = 0.0
    missing = []
    for h in led["holdings"]:
        if not filled(h):
            continue
        px = marks_row.get(h["sym"])
        if px is None:
            missing.append(h["sym"])
        else:
            mv += h["shares"] * px
    return cash + mv, missing


def _bench_ew(sim, marks, dates):
    """EW-of-selection benchmark index over marks dates.

    At each score date the bench holds EW of that selection; between
    score dates weights drift with prices. marks dates must be sorted;
    selections come from the sim (score_date -> names)."""
    sels = {sd: [n if n.endswith(".BK") else n + ".BK"
                 for n in v.get("names", [])]
            for sd, v in (sim.get("selections") or {}).items()}
    score_dates = sorted(sels)

    def sel_at(d):
        cur = None
        for sd in score_dates:
            if sd <= d:
                cur = sels[sd]
            else:
                break
        return cur or sels[score_dates[0]]

    # value bench in THB units: start 1.0 at first date
    idx = {}
    prev = None
    w = None
    for d in dates:
        row = marks[d]
        names = sel_at(d)
        if prev is None:
            w = {s: 1.0 / len(names) for s in names}
            idx[d] = 1.0
        else:
            # interval return earned by CURRENT (drifting) weights
            r = 0.0
            for s, ws in w.items():
                p0 = marks[prev].get(s)
                p1 = row.get(s)
                if p0 and p1:
                    r += ws * (p1 / p0 - 1.0)
            # drift weights by price relatives for next interval
            tot = 0.0
            for s in w:
                p0 = marks[prev].get(s)
                p1 = row.get(s)
                if p0 and p1:
                    w[s] *= p1 / p0
                    tot += w[s]
            if tot > 0:
                w = {s: v / tot for s, v in w.items()}
            idx[d] = idx[prev] * (1 + r)
            # rebalance to EW of the new selection at score boundaries
            if any(prev < sd <= d for sd in score_dates):
                names2 = sel_at(d)
                w = {s: 1.0 / len(names2) for s in names2}
        prev = d
    return idx


def _sim_path(sim, d0, d1):
    """Cumulative pit:rank book return over quarters fully inside
    [d0,d1]; returns (ret, covered, partial_note)."""
    ret, covered, partial = 1.0, 0, []
    for q in sim.get("quarters") or []:
        if q["from"] >= d0 and q["to"] <= d1:
            ret *= 1 + q["book"]
            covered += 1
        elif q["from"] < d1 and q["to"] > d0:
            partial.append(f"{q['from']}..{q['to']}")
    return ret - 1, covered, partial


def cmd_report(a):
    led = load_json(LEDGER)
    sim = pit_rank_sim(a.sim)
    marks = load_json(a.marks)
    dates = sorted(marks)
    asof = a.asof or (dates[-1] if dates else date.today().isoformat())
    entry = min((h.get("entry_date") for h in led["holdings"]
                 if filled(h) and h.get("entry_date")), default=None)

    out = []
    out.append(f"# VI rank-book pilot report — {asof}\n")
    out.append(f"Card `vi-rank-pilot-300k-track`. Ledger "
               f"`docs/reports/vi-rank-pilot-ledger.json`; sim leg "
               f"`pit:rank` ({a.sim}).\n")
    out.append("## Setup\n")
    out.append("- Selection: 2026-09-30 top-quintile, 21 names EW; "
               "sim entered 2026-10-01, pilot entry is late by "
               "design (~2.5 months — forward edge test, not "
               "replication).")
    out.append("- Benchmark (primary): EW of the same 21 names, "
               "rebalanced at each quarterly score date.")
    out.append("- Benchmark (secondary): SET index (context only — "
               "the sim's bench is the PIT EW universe).")
    out.append("- Kill bar (pre-registered, no sentiment override): "
               "2-3 consecutive quarters of bench deficit -> "
               "strategy dead, report and stop.")
    out.append("- Cost check: real fills vs sim COST_RT=0.4%/side "
               "(costv2 uses the per-name bps panel).\n")

    n_filled = sum(1 for h in led["holdings"] if filled(h))
    if n_filled == 0 or entry is None:
        out.append("## Status: awaiting fills\n")
        out.append(f"{n_filled}/21 holdings filled in the ledger. "
                   "Tony records actual broker fills (entry_date, "
                   "shares, price, cost) in the ledger; rerun "
                   "`scripts/trading/vi/vi-rank-pilot.py report` after fills "
                   "and marks exist.\n")
        out.append("## Sim reference (pit:rank, costv2 2026-12-15)\n")
        s = sim
        out.append(f"- total {s.get('total_ret',0)*100:+.1f}% vs "
                   f"PIT-EW bench {s.get('bench_ret',0)*100:+.1f}% "
                   f"-> excess {s.get('excess',0)*100:+.1f}pp over "
                   f"{s.get('years',0):.1f}y; Sharpe "
                   f"{s.get('sharpe',0):.2f}; maxDD "
                   f"{s.get('maxdd',0)*100:.1f}%; cost drag "
                   f"{s.get('cost_drag_pp_yr',0):.2f}pp/yr; "
                   f"quarter hit-rate {s.get('quarter_hit_rate',0)*100:.0f}%")
        by = s.get("by_year") or {}
        if by:
            out.append("\nPer-year book vs PIT-EW bench (sim):\n")
            out.append("| year | book | bench | excess | hit |")
            out.append("|---|---|---|---|---|")
            for y in sorted(by):
                r = by[y]
                out.append(f"| {y} | {r['book']*100:+.1f}% | "
                           f"{r['bench']*100:+.1f}% | "
                           f"{r['excess']*100:+.1f}pp | "
                           f"{'Y' if r.get('hit') else 'n'} |")
        qs = s.get("quarters") or []
        if qs:
            out.append("\nLast 6 sim quarters (pit:rank book / bench):\n")
            out.append("| from | to | book | bench | excess |")
            out.append("|---|---|---|---|---|")
            for q in qs[-6:]:
                out.append(f"| {q['from']} | {q['to']} | "
                           f"{q['book']*100:+.2f}% | "
                           f"{q['bench']*100:+.2f}% | "
                           f"{q['excess']*100:+.2f}pp |")
        out.append("\n## Pilot book (ledger)\n")
        out.append("| sym | sector | target wt | status | notes |")
        out.append("|---|---|---|---|---|")
        for h in led["holdings"]:
            note = (h.get("notes") or "").replace("|", "/")
            out.append(f"| {h['sym']} | {h.get('sector','')} | "
                       f"{h.get('target_weight',0)*100:.2f}% | "
                       f"{h.get('status','')} | {note} |")
        out.append("\nEW target = 4.76%/name; actual weights will be "
                   "lumpy at 300k THB (1 lot = 100 sh; expensive names "
                   "like ADVANC/KBANK/BBL/BH/PTTEP/TISCO exceed the EW "
                   "slice). Record ACTUAL fills — the lumpy weighting "
                   "is part of what Stage-1 measures.\n")
        out.append("## Rebalance mirror\n")
        sd, names = latest_selection(sim)
        out.append(f"Latest sim selection @ {sd}: {', '.join(names)}")
        out.append("Next score date 2026-12-31: after quarter-end, "
                   "re-run `scripts/trading/vi/vi-th-pit-book.py` on a host "
                   "with the PIT caches "
                   "(experiments/gold-thb-usd-causality/data/"
                   "set_pit_stocks + data/vi-backtest), then "
                   "`vi-rank-pilot.py rebalance --sim <new.json>` "
                   "for the buy/sell list.\n")
        text = "\n".join(out)
        if a.out:
            Path(a.out).write_text(text + "\n")
            print(f"wrote {a.out}")
        else:
            print(text)
        return

    if not dates:
        sys.exit("marks file has no dates — add snapshots to "
                 "docs/reports/vi-rank-pilot-marks.json")
    if asof not in marks:
        sys.exit(f"asof {asof} not in marks dates {dates}")
    wdates = [d for d in dates if d <= asof]

    # ---- filled pilot: compute returns over marks window ----
    d0 = entry if entry >= wdates[0] else wdates[0]
    usable = [d for d in wdates if d >= d0]
    navs, bench_idx = {}, _bench_ew(sim, marks, usable)
    missing_all = set()
    for d in usable:
        nav, miss = _nav(led, marks[d])
        navs[d] = nav
        missing_all |= set(miss)
    if len(usable) < 2:
        out.append("## Status: insufficient marks\n")
        out.append(f"Need >=2 mark dates >= entry {entry}; have "
                   f"{usable}. Add snapshots to the marks file.\n")
        text = "\n".join(out)
        if a.out:
            Path(a.out).write_text(text + "\n")
            print(f"wrote {a.out}")
        else:
            print(text)
        return

    r_pilot = navs[usable[-1]] / navs[usable[0]] - 1
    r_bench = bench_idx[usable[-1]] / bench_idx[usable[0]] - 1
    sret, covered, partial = _sim_path(sim, usable[0], usable[-1])

    # per-interval active returns for tracking error
    act = []
    for i in range(1, len(usable)):
        dprev, d = usable[i - 1], usable[i]
        rp = navs[d] / navs[dprev] - 1
        rb = bench_idx[d] / bench_idx[dprev] - 1
        act.append((dprev, d, rp, rb, rp - rb))
    if len(act) >= 3:
        mean = sum(x[4] for x in act) / len(act)
        var = sum((x[4] - mean) ** 2 for x in act) / (len(act) - 1)
        # annualize: ppy = 365 / mean interval length in days
        span = sum((date.fromisoformat(d) -
                    date.fromisoformat(dp)).days
                   for dp, d, *_ in act) / len(act)
        ppy = 365.0 / span if span > 0 else 4.0
        te = math.sqrt(var * ppy)
    else:
        te = None

    out.append("## Quarter window\n")
    out.append(f"- marks window: {usable[0]} -> {usable[-1]} "
               f"({len(usable)} snapshots)")
    out.append(f"- pilot entry (first fill): {entry}")
    if missing_all:
        out.append(f"- MISSING MARKS: {', '.join(sorted(missing_all))} "
                   "— NAV understated; fix marks file")
    out.append("")
    out.append("| leg | return |")
    out.append("|---|---|")
    out.append(f"| pilot (actual fills) | {r_pilot*100:+.2f}% |")
    out.append(f"| book-EW benchmark | {r_bench*100:+.2f}% |")
    out.append(f"| excess vs bench | {(r_pilot-r_bench)*100:+.2f}pp |")
    out.append(f"| sim-implied pit:rank book | {sret*100:+.2f}% "
               f"({covered} whole quarters"
               + (f"; partial excluded: {', '.join(partial)}"
                  if partial else "") + ") |")
    out.append(f"| pilot vs sim gap | {(r_pilot-sret)*100:+.2f}pp "
               "(includes late entry + fills/slippage) |")
    if te is not None:
        out.append(f"| tracking error vs bench (ann.) | "
                   f"{te*100:.2f}% |")
    out.append("")
    out.append("### Interval detail\n")
    out.append("| from | to | pilot | bench | active |")
    out.append("|---|---|---|---|---|")
    for dprev, d, rp, rb, ra in act:
        out.append(f"| {dprev} | {d} | {rp*100:+.2f}% | "
                   f"{rb*100:+.2f}% | {ra*100:+.2f}pp |")
    out.append("")

    # kill-bar bookkeeping: append quarter result to ledger
    deficit = (r_pilot - r_bench) < 0
    qs = led.setdefault("quarterly_results", [])
    rec = {"asof": asof, "window": [usable[0], usable[-1]],
           "pilot_ret": round(r_pilot, 6),
           "bench_ret": round(r_bench, 6),
           "sim_ret": round(sret, 6),
           "excess_pp": round((r_pilot - r_bench) * 100, 3),
           "bench_deficit": deficit,
           "te_ann": round(te, 6) if te is not None else None,
           "missing_marks": sorted(missing_all)}
    if not qs or qs[-1].get("asof") != asof:
        qs.append(rec)
        save_json(LEDGER, led)
        out.append(f"Appended quarter result to ledger "
                   f"(bench_deficit={deficit}).")
    streak = 0
    for q in reversed(qs):
        if q.get("bench_deficit"):
            streak += 1
        else:
            break
    out.append(f"Consecutive bench-deficit quarters: {streak} "
               f"(kill bar: 2-3 -> strategy dead, report and stop).")

    text = "\n".join(out)
    if a.out:
        Path(a.out).write_text(text + "\n")
        print(f"wrote {a.out}")
    else:
        print(text)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=
                                 argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    pr = sub.add_parser("rebalance")
    pr.add_argument("--sim", required=True)
    pr.add_argument("--marks", default=str(DEFAULT_MARKS))
    rp = sub.add_parser("report")
    rp.add_argument("--sim", required=True)
    rp.add_argument("--marks", default=str(DEFAULT_MARKS))
    rp.add_argument("--asof", default=None)
    rp.add_argument("--out", default=None)
    a = ap.parse_args()
    {"status": cmd_status, "rebalance": cmd_rebalance,
     "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
