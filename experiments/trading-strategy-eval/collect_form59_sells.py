#!/usr/bin/env python3
"""Form 59 insider-sell collector — SEC executive trades via settfex.

Card KNB-3124 follow-up / DEV-3208 spec: feeds the pump-watch insider90
INFO flag. Research found insider sells are a weak-but-real conditioner
(2023+ climax + prior-90d insider sell: med60 -13.9% vs -12.7%, med120
-25.6% vs -21.0%; n=185).

Requires the settfex venv (durable install at ~/.venvs/settfex, source
~/src/settfex — includes the Form59 layout patch pending upstream PR):

  ~/.venvs/settfex/bin/python \
      experiments/trading-strategy-eval/collect_form59_sells.py

Pulls get_executive_trades(date_type="transaction") in monthly chunks for
the trailing --days window (default 120 — must cover the pump-watch 90d
lookback every run, since old transaction dates are never re-fetched
otherwise; ~4 monthly chunks per weekly run is cheap), filters to market
sells of common shares (side=sell, security_type=หุ้นสามัญ), dedupes via
settfex economic_trades(), and appends to shard files:

  experiments/gold-thb-usd-causality/data/form59_sells/
      trades_<start>_<end>.jsonl     (raw rows, one per trade)
  experiments/gold-thb-usd-causality/data/set_insider_sells.json
      {"<SYM>": ["YYYY-MM-DD", ...]}  (rebuilt each run, sells only,
                                      trailing ~400d)

The .jsonl shards are named by window so re-pulling the same window is
idempotent (file is rewritten, not appended). set_insider_sells.json is
the only file pump-watch reads.

Seed/backfill: the one-time Apr-2023+ history already lives in
~/tmp-stock-analysis/form59_all.csv; convert it to a shard once if deep
history is ever needed — the 90d flag window only needs ~120d of shards.
"""
import argparse
import asyncio
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXP = REPO / "experiments" / "gold-thb-usd-causality"
OUT_DIR = EXP / "data" / "form59_sells"
MAP_PATH = EXP / "data" / "set_insider_sells.json"
MAP_KEEP_DAYS = 400
COMMON = "หุ้นสามัญ"


def month_chunks(start: date, end: date):
    cur = start
    while cur <= end:
        nxt = (cur.replace(day=28) + timedelta(days=7)).replace(day=1)
        yield cur, min(nxt - timedelta(days=1), end)
        cur = nxt


async def pull_window(start: date, end: date):
    from settfex.services.sec import get_executive_trades
    rows = []
    for cs, ce in month_chunks(start, end):
        try:
            r = await get_executive_trades(
                date_type="transaction",
                start=cs.isoformat(), end=ce.isoformat())
            trades = r.economic_trades()
        except Exception as e:  # noqa: BLE001 — one bad chunk must not
            print(f"form59: chunk {cs}..{ce} failed: {e}", file=sys.stderr)
            continue
        for t in trades:
            if (t.side == "sell" and t.security_type == COMMON
                    and not t.is_revoked and t.symbol
                    and t.transaction_date):
                rows.append({
                    "symbol": t.symbol,
                    "transaction_date": t.transaction_date.isoformat(),
                    "quantity": t.quantity,
                    "price": str(t.price) if t.price is not None else None,
                    "executor": t.executor_name or t.reporter_name,
                    "trans_id": t.trans_id,
                })
        print(f"form59: {cs}..{ce} -> {len(trades)} trades "
              f"({len(rows)} sells kept)", file=sys.stderr)
    return rows


def rebuild_map(out_dir: Path, map_path: Path):
    cutoff = (date.today() - timedelta(days=MAP_KEEP_DAYS)).isoformat()
    sells = {}
    for f in sorted(out_dir.glob("trades_*.jsonl")):
        with open(f) as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                d = r.get("transaction_date", "")
                if d >= cutoff:
                    sells.setdefault(r["symbol"], []).append(d)
    out = {s: sorted(set(ds)) for s, ds in sells.items()}
    map_path.parent.mkdir(parents=True, exist_ok=True)
    map_path.write_text(json.dumps(out, indent=0, sort_keys=True))
    return len(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120,
                    help="transaction-date window to pull (default 120 — "
                         "covers the 90d pump-watch lookback)")
    ap.add_argument("--start", default=None, help="YYYY-MM-DD override")
    ap.add_argument("--end", default=None, help="YYYY-MM-DD override")
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--map", default=str(MAP_PATH))
    args = ap.parse_args()

    end = date.fromisoformat(args.end) if args.end else date.today()
    start = (date.fromisoformat(args.start) if args.start
             else end - timedelta(days=args.days))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    shard = out_dir / f"trades_{start.isoformat()}_{end.isoformat()}.jsonl"

    rows = asyncio.run(pull_window(start, end))
    shard.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                            for r in rows))
    n_syms = rebuild_map(out_dir, Path(args.map))
    print(f"form59-sells: {len(rows)} sell rows -> {shard.name}; "
          f"map covers {n_syms} symbols", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
