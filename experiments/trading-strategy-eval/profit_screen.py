#!/usr/bin/env python3
"""Profitability overlay for the cheap basket — latest net profit
(account 633, owners of parent) via settfex income statements.

Run: ~/.venvs/settfex/bin/python profit_screen.py
Merges onto set_cheap_basket.csv as net_profit_9m + profitable flag.
"""
import asyncio, csv, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TD = REPO / "experiments/trading-strategy-eval"
BASKET = TD / "set_cheap_basket.csv"
OUT = TD / "set_cheap_basket_profit.csv"


async def one(sym, sem):
    from settfex.services.set import get_income_statement
    async with sem:
        try:
            r = await get_income_statement(sym, "en")
        except Exception as e:
            return sym, {"error": str(e)[:120]}
    if not r:
        return sym, {"error": "no data"}
    latest = max(r, key=lambda x: (x.year, x.quarter or ""))
    np_ = None
    for a in latest.accounts:
        if a.account_code == "633" and a.amount is not None:
            np_ = float(a.amount)
    return sym, {"period": f"{latest.year}-{latest.quarter}",
                 "net_profit": np_}


async def main():
    brows = list(csv.DictReader(open(BASKET)))
    syms = [r["sym"] for r in brows]
    sem = asyncio.Semaphore(4)
    res = await asyncio.gather(*[one(s, sem) for s in syms])
    prof = {s: d for s, d in res}
    with open(OUT, "w", newline="") as fh:
        fields = ["sym", "period", "net_profit", "error"]
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for s, d in res:
            w.writerow({"sym": s, **{k: v for k, v in d.items()
                                     if k in fields}})
    # merge back onto basket csv
    rows = []
    for r in brows:
        d = prof.get(r["sym"], {})
        r["net_profit"] = d.get("net_profit")
        r["profit_period"] = d.get("period")
        r["profit_error"] = d.get("error")
        npf = r["net_profit"]
        r["profitable"] = ("" if npf is None or pd_isna(npf)
                           else str(npf > 0))
        rows.append(r)
    fields = list(rows[0].keys())
    with open(BASKET, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields,
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    n_pos = sum(1 for s, d in res
                if d.get("net_profit") is not None
                and d["net_profit"] > 0)
    n_err = sum(1 for _, d in res if "error" in d)
    print(f"{len(res)} screened: {n_pos} profitable, "
          f"{n_err} errors -> {OUT} + merged", file=sys.stderr)


def pd_isna(x):
    try:
        import math
        return x != x
    except Exception:
        return False


asyncio.run(main())
