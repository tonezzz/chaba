#!/usr/bin/env python3
"""picks_tracker.py — daily published-picks basket tracker (KNB-3201).

Recurring exercise (Tony 2026-12-24): track the equity picks we publish
and report honestly whether following them makes profit. Static basket,
marked daily against SET, the near52w paper book, a synthetic gold_THB
sleeve (XAUUSD x USDTHB — the tested expression) and a USDTHB leg.

Basket (default, adjustable via BASKET_* constants):
  momentum5 = the 2026-12-23 TG/ChabaGold picks (SCB,TU,CBG,CHG,BDMS)
  vi5       = VI consensus picks (PTTEP,KBANK,TISCO,BBL,ADVANC)

Inputs (all local, tony-dell exec checkout):
  data/set_pit_stocks/<T>.csv   OHLC daily (PIT TR panel, set-factor-paper
                                refreshes 07:30)
  data/set.csv                  SET index OHLC
  data/xau_usd.csv              gold USD/oz daily close
  data/usd_thb.csv              USDTHB OHLC
  ~/set-eval/paper/ledger_oos_near52w.csv   23-name book equity curve

Outputs docs/reports/picks-tracker-<latest>.<json,md> — committed by
scripts/picks-tracker-commit.sh (ExecStart[1], anomaly-scan twin).

Conventions:
  - daily-rebalanced EW for the equity basket; a name with no bar on a
    calendar day is excluded from that day's mean (halted/thin names
    don't silently dilute)
  - "morning follow" metric = basket open->close on the latest day —
    what buying at that morning's open actually yielded
  - macro legs use last-observation-carried-forward onto the equity
    calendar (xau/usd_thb refresh on their own cadence and lag)
  - cost: ~0.7% round-trip per name applied ONCE at inception as a
    NAV hair-cut (static basket = one entry, not daily churn); the
    report states this so nobody mistakes gross for net
"""

import csv
import json
import sys
from datetime import date
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]
DATA = EXP / "data"
REPO = EXP.parent.parent
REPORTS = REPO / "docs" / "reports"
BOOK_LEDGER = Path.home() / "set-eval" / "paper" / "ledger_oos_near52w.csv"

INCEPTION = "2026-11-30"          # near52w paper-book start — same base
COST_HAIRCUT = 0.007              # ~0.7% RT per name, one-time at inception

MOMENTUM5 = ["SCB", "TU", "CBG", "CHG", "BDMS"]
VI5 = ["PTTEP", "KBANK", "TISCO", "BBL", "ADVANC"]
BASKET = MOMENTUM5 + VI5
N_EQ = len(BASKET)


def _rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def load_ohlc(path):
    """date -> (open, close) floats."""
    out = {}
    for r in _rows(path):
        try:
            out[r["date"]] = (float(r["open"]), float(r["close"]))
        except (KeyError, ValueError):
            continue
    return out


def load_close(path):
    out = {}
    for r in _rows(path):
        try:
            out[r["date"]] = float(r.get("close") or r.get("price"))
        except (KeyError, ValueError):
            continue
    return out


def last_le_ok(series, d):
    """value at the last key <= d (locf), or None."""
    ks = [k for k in series if k <= d]
    return series[ks[-1]] if ks else None


def series_ret(series):
    """date -> close/prev_close - 1 for a {date: price} map."""
    days = sorted(series)
    out = {}
    prev = None
    for d in days:
        if prev is not None and series[d]:
            out[d] = series[d] / prev - 1.0
        prev = series[d]
    return out


def main():
    panels = {}
    missing = []
    for t in BASKET:
        p = DATA / "set_pit_stocks" / f"{t}.csv"
        if not p.exists():
            missing.append(t)
            continue
        panels[t] = load_ohlc(p)
    if missing:
        print(f"picks-tracker: missing panels {missing} — aborting",
              file=sys.stderr)
        return 1

    set_px = load_ohlc(DATA / "set.csv")
    xau = load_close(DATA / "xau_usd.csv")
    thb = load_ohlc(DATA / "usd_thb.csv")
    book = {}
    if BOOK_LEDGER.exists():
        for r in _rows(BOOK_LEDGER):
            try:
                book[r["date"]] = float(r["eq"])
            except (KeyError, ValueError):
                pass

    # equity calendar: dates >= inception where the index also trades
    cal = sorted(d for d in set_px
                 if d >= INCEPTION
                 and any(d in panels[t] for t in BASKET))
    if not cal:
        print("picks-tracker: empty calendar", file=sys.stderr)
        return 1

    # per-name daily returns on the calendar
    eq_cc, eq_oc = {}, {}
    name_rows = {}   # date -> {ticker: (oc, cc)}
    for d in cal:
        ccs, ocs, nr = [], [], {}
        for t in BASKET:
            px = panels[t]
            if d not in px:
                continue
            o, c = px[d]
            prev_days = [k for k in px if k < d]
            if not prev_days:
                continue
            pc = px[prev_days[-1]][1]
            cc = c / pc - 1.0
            oc = c / o - 1.0 if o else 0.0
            ccs.append(cc)
            ocs.append(oc)
            nr[t] = (oc, cc)
        if ccs:
            eq_cc[d] = sum(ccs) / len(ccs)
            eq_oc[d] = sum(ocs) / len(ocs)
            name_rows[d] = nr

    # macro legs on the same calendar (locf)
    xau_ret = series_ret(xau)
    thb_ret = series_ret({d: v[1] for d, v in thb.items()})
    # gold_THB synthetic = XAUUSD(USD/oz) x USDTHB, locf each leg onto
    # the union calendar so a one-sided feed gap doesn't drop the day
    union_days = sorted(set(xau) | set(thb))
    gold_idx = {}
    for d in union_days:
        x = last_le_ok(xau, d)
        t = last_le_ok({k: v[1] for k, v in thb.items()}, d)
        if x and t:
            gold_idx[d] = x * t
    gold_ret = series_ret(gold_idx)
    set_ret = series_ret({d: v[1] for d, v in set_px.items()})
    book_ret = series_ret(book)

    def leg_ret(ret_map, d):
        """return of a leg series as of calendar day d (locf)."""
        ks = [k for k in ret_map if k <= d]
        return ret_map[ks[-1]] if ks else 0.0

    # cumulative NAVs from inception
    nav = {"eq": 1.0 - COST_HAIRCUT, "morning": 1.0 - COST_HAIRCUT,
           "gold": 1.0, "usd": 1.0, "set": 1.0, "book": 1.0}
    daily = []
    for d in cal:
        r_eq = eq_cc.get(d, 0.0)
        nav["eq"] *= 1 + r_eq
        nav["morning"] *= 1 + eq_oc.get(d, 0.0)
        nav["gold"] *= 1 + leg_ret(gold_ret, d)
        nav["usd"] *= 1 + leg_ret(thb_ret, d)
        nav["set"] *= 1 + set_ret.get(d, 0.0)
        nav["book"] *= 1 + book_ret.get(d, 0.0)
        daily.append({
            "date": d,
            "eq_cc": r_eq, "eq_oc": eq_oc.get(d, 0.0),
            "gold_thb": leg_ret(gold_ret, d),
            "usdthb": leg_ret(thb_ret, d),
            "set": set_ret.get(d, 0.0),
            "book": book_ret.get(d, 0.0),
            "n_names": len(name_rows.get(d, {})),
            "nav_eq": nav["eq"], "nav_morning": nav["morning"],
            "nav_gold": nav["gold"], "nav_usd": nav["usd"],
            "nav_set": nav["set"], "nav_book": nav["book"],
        })

    last = daily[-1]
    first = daily[0]
    tot = {k: nav[k] - 1 for k in nav}
    excess_set = (nav["eq"] / nav["set"] - 1) * 100
    excess_book = (nav["eq"] / nav["book"] - 1) * 100

    # streaks
    up = down = 0
    for r in reversed(daily):
        if r["eq_cc"] > 0:
            if down:
                break
            up += 1
        elif r["eq_cc"] < 0:
            if up:
                break
            down += 1
        else:
            break

    # freshness of each source
    fresh = {
        "equities": max(d for t in BASKET for d in panels[t]),
        "set": max(set_px),
        "xau_usd": max(xau),
        "usd_thb": max(thb),
        "book": max(book) if book else None,
    }

    win = "up" if last["eq_cc"] > 0 else ("down" if last["eq_cc"] < 0
                                        else "flat")
    expl = []
    expl.append(
        f"Basket day {last['date']}: open→close {last['eq_oc'] * 100:+.2f}% "
        f"(the 'buy at this morning's open' result) / close→close "
        f"{last['eq_cc'] * 100:+.2f}% vs SET {last['set'] * 100:+.2f}%, "
        f"near52w book {last['book'] * 100:+.2f}%, gold_THB "
        f"{last['gold_thb'] * 100:+.2f}%, USDTHB {last['usdthb'] * 100:+.2f}%.")
    expl.append(
        f"Since {first['date']}: basket {tot['eq'] * 100:+.2f}% vs SET "
        f"{(nav['set'] - 1) * 100:+.2f}% ({excess_set:+.2f}pp) and book "
        f"{(nav['book'] - 1) * 100:+.2f}% ({excess_book:+.2f}pp); "
        f"{len(daily)} sessions, {sum(1 for r in daily if r['eq_cc'] > 0)} "
        f"up / {sum(1 for r in daily if r['eq_cc'] < 0)} down. "
        f"Streak: {up if win == 'up' else down} {win} "
        f"day{'s' if (up if win == 'up' else down) != 1 else ''}.")
    expl.append(
        "10-name equal-weight basket bought once at inception — not the "
        "23-name book; crash-scenario drawdown risk is materially higher "
        "and ~0.7% round-trip friction per name is already shaved off "
        "the NAV. Macro legs (gold/USD) lag equities when their feeds "
        "are stale — check the freshness block before reading the day.")

    out = {
        "as_of": last["date"], "inception": first["date"],
        "basket": BASKET, "n_equities": N_EQ,
        "cost_haircut": COST_HAIRCUT,
        "totals_pct": {k: round(v * 100, 3) for k, v in tot.items()},
        "excess_vs_set_pp": round(excess_set, 2),
        "excess_vs_book_pp": round(excess_book, 2),
        "sessions": len(daily),
        "up_days": sum(1 for r in daily if r["eq_cc"] > 0),
        "down_days": sum(1 for r in daily if r["eq_cc"] < 0),
        "streak": {"dir": win, "n": up if win == "up" else down},
        "last_day": last,
        "freshness": fresh,
        "daily": daily,
        "explanation": expl,
    }

    REPORTS.mkdir(parents=True, exist_ok=True)
    stem = REPORTS / f"picks-tracker-{last['date']}"
    stem.with_suffix(".json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False) + "\n")

    lines = [
        f"# Picks tracker — {last['date']}",
        "",
        f"Basket: {'+'.join(BASKET)} EW ({N_EQ} names; momentum5 "
        f"{','.join(MOMENTUM5)} + VI5 {','.join(VI5)}) + gold_THB "
        "synthetic (XAUUSD×USDTHB) + USDTHB leg. Inception "
        f"{first['date']}, ~0.7% RT cost hair-cut applied once.",
        "",
        "## Latest day",
        "",
        "| leg | day ret |",
        "|---|---|",
        f"| equities open→close (morning follow) | {last['eq_oc'] * 100:+.2f}% |",
        f"| equities close→close | {last['eq_cc'] * 100:+.2f}% |",
        f"| gold_THB synthetic | {last['gold_thb'] * 100:+.2f}% |",
        f"| USDTHB | {last['usdthb'] * 100:+.2f}% |",
        f"| SET index | {last['set'] * 100:+.2f}% |",
        f"| near52w book (23 names) | {last['book'] * 100:+.2f}% |",
        "",
        "### Per-name (latest day)",
        "",
        "| name | open→close | close→close |",
        "|---|---|---|",
    ]
    for t in BASKET:
        if t in name_rows.get(last["date"], {}):
            oc, cc = name_rows[last["date"]][t]
            lines.append(f"| {t} | {oc * 100:+.2f}% | {cc * 100:+.2f}% |")
        else:
            lines.append(f"| {t} | — | — |")
    lines += [
        "",
        "## Since inception",
        "",
        "| series | total return |",
        "|---|---|",
    ]
    for k, label in [("eq", "equity basket (net of cost)"),
                     ("morning", "morning-follow variant"),
                     ("gold", "gold_THB synthetic"),
                     ("usd", "USDTHB hold"),
                     ("set", "SET index"),
                     ("book", "near52w book")]:
        lines.append(f"| {label} | {tot[k] * 100:+.2f}% |")
    lines += [
        "",
        f"Excess vs SET: {excess_set:+.2f}pp · vs book: {excess_book:+.2f}pp",
        "",
        "## Read",
        "",
    ] + [f"- {s}" for s in expl] + [
        "",
        "## Data freshness",
        "",
        "| source | latest |",
        "|---|---|",
    ]
    for k, v in fresh.items():
        lines.append(f"| {k} | {v or '—'} |")
    lines += [
        "",
        "_Generated by experiments/gold-thb-usd-causality/live/"
        "picks_tracker.py — card picks-tracker-daily-report (KNB-3201)._",
        "",
    ]
    stem.with_suffix(".md").write_text("\n".join(lines))
    print(f"picks-tracker: wrote {stem.name}.{{json,md}} as_of={last['date']} "
          f"eq={tot['eq'] * 100:+.2f}% vs SET {(nav['set'] - 1) * 100:+.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
