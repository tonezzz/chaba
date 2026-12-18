#!/usr/bin/env python3
"""bank-tx — query ~/bank-harvest/txns.db (built by bank-tx-index.py).

Usage:
  bank-tx.py income [--min 20000] [--bank kasikorn] [--since 2025-01] [--account ACC]
  bank-tx.py expense [--min N] [same filters]
  bank-tx.py list [--bank B] [--since D] [--until D] [--counterparty TEXT] [--limit N]
  bank-tx.py sql "SELECT ..."   — raw escape hatch

Amounts are native currency — check the currency column (OPS-2422:
ktc card spend and paypal rows can be USD/EUR/THB; legacy rows are
THB). Dates ISO (YYYY-MM-DD or YYYY-MM).
"""
import argparse, sqlite3, sys
from pathlib import Path

DB = Path.home() / "bank-harvest" / "txns.db"


def conn():
    if not DB.exists():
        sys.exit(f"no {DB} — run scripts/ops/bank-tx-index.py on tony-dell first")
    return sqlite3.connect(DB)


def q(con, sql, args=()):
    cur = con.execute(sql, args)
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    print("\t".join(cols))
    for r in rows:
        print("\t".join("" if v is None else str(v) for v in r))
    print(f"-- {len(rows)} rows")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("income", "expense", "list"):
        p = sub.add_parser(name)
        p.add_argument("--min", type=float, default=0)
        p.add_argument("--max", type=float, default=0)
        p.add_argument("--bank")
        p.add_argument("--account")
        p.add_argument("--since")
        p.add_argument("--until")
        p.add_argument("--counterparty")
        p.add_argument("--source", choices=["statement", "alert"])
        p.add_argument("--limit", type=int, default=200)
    sub.add_parser("sql").add_argument("query")
    a = ap.parse_args()
    con = conn()

    if a.cmd == "sql":
        q(con, a.query)
        return

    cond, args = [], []
    if a.cmd == "income":
        cond.append("credit > 0"); cond.append("credit >= ?"); args.append(a.min)
        if a.max: cond.append("credit <= ?"); args.append(a.max)
    elif a.cmd == "expense":
        cond.append("debit > 0"); cond.append("debit >= ?"); args.append(a.min)
        if a.max: cond.append("debit <= ?"); args.append(a.max)
    else:
        if a.min: cond.append("(debit >= ? OR credit >= ?)"); args += [a.min, a.min]
    if a.bank: cond.append("bank = ?"); args.append(a.bank)
    if a.account: cond.append("account LIKE ?"); args.append(f"%{a.account}%")
    if a.since: cond.append("posted_date >= ?"); args.append(a.since)
    if a.until: cond.append("posted_date <= ?"); args.append(a.until)
    if a.counterparty: cond.append("counterparty LIKE ?"); args.append(f"%{a.counterparty}%")
    if a.source: cond.append("source = ?"); args.append(a.source)
    where = " AND ".join(cond) or "1=1"
    q(con, f"""SELECT posted_date, bank, account, description, channel,
        counterparty, debit, credit, balance, source, currency
        FROM txns WHERE {where}
        ORDER BY posted_date DESC, credit DESC, debit DESC LIMIT ?""",
        args + [a.limit])


if __name__ == "__main__":
    main()
