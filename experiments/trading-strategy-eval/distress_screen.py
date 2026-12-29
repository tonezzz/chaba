#!/usr/bin/env python3
"""Distress screen for the cheap-basket names via settfex balance sheets.
Latest period per symbol -> equity, liabilities/assets, current ratio,
retained earnings. Flags terminal-distress candidates.

Run: ~/.venvs/settfex/bin/python distress_screen.py
"""
import asyncio, csv, json, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BASKET = REPO / "experiments/trading-strategy-eval/set_cheap_basket.csv"
OUT = REPO / "experiments/trading-strategy-eval/set_cheap_basket_distress.csv"

ACCT = {"607": "assets", "613": "liabilities", "622": "equity",
        "604": "cur_assets", "611": "cur_liab", "617": "retained"}


async def one(sym, sem):
    from settfex.services.set import get_balance_sheet
    async with sem:
        try:
            r = await get_balance_sheet(sym, "en")
        except Exception as e:
            return sym, {"error": str(e)[:120]}
    if not r:
        return sym, {"error": "no data"}
    latest = max(r, key=lambda x: (x.year, x.quarter or ""))
    vals = {}
    for a in latest.accounts:
        if a.account_code in ACCT and a.amount is not None:
            vals[ACCT[a.account_code]] = float(a.amount)
    ta, tl = vals.get("assets"), vals.get("liabilities")
    eq = vals.get("equity")
    ca, cl = vals.get("cur_assets"), vals.get("cur_liab")
    return sym, {
        "period": f"{latest.year}-{latest.quarter}",
        "assets": ta, "liabilities": tl, "equity": eq,
        "retained": vals.get("retained"),
        "lev": (tl / ta) if ta else None,
        "cur_ratio": (ca / cl) if cl else None,
        "neg_equity": eq is not None and eq <= 0,
        "neg_retained": vals.get("retained") is not None
                        and vals["retained"] < 0,
    }


async def main():
    syms = [r["sym"] for r in csv.DictReader(open(BASKET))]
    sem = asyncio.Semaphore(4)
    res = await asyncio.gather(*[one(s, sem) for s in syms])
    brows = {r["sym"]: r for r in csv.DictReader(open(BASKET))}
    rows = []
    for sym, d in res:
        row = {"sym": sym,
               "basket_score": brows.get(sym, {}).get("basket_score", "")}
        row.update(d)
        rows.append(row)
    fields = ["sym", "basket_score", "period", "assets", "liabilities",
              "equity", "retained", "lev", "cur_ratio", "neg_equity",
              "neg_retained", "error"]
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields,
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    n_neg = sum(1 for _, d in res if d.get("neg_equity"))
    n_err = sum(1 for _, d in res if "error" in d)
    print(f"{len(rows)} screened: {n_neg} negative equity, "
          f"{n_err} errors -> {OUT}", file=sys.stderr)
    for sym, d in sorted(res, key=lambda x: (x[1].get("lev") or 0),
                         reverse=True)[:15]:
        print(sym, {k: (round(v, 2) if isinstance(v, float) else v)
                    for k, v in d.items()}, file=sys.stderr)


asyncio.run(main())
