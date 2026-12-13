#!/usr/bin/env python3
"""Cost-basis engine for Tony's gold ledger (trades.jsonl).

Three conventions over the same fill records:
  FIFO — oldest lots consumed first
  LIFO — newest lots consumed first
  AVG  — single weighted-average cost, sells reduce qty proportionally

Lot prices come from usd_bg (USD per BG) or usd/bg fallback. Monthly
statement aggregates stay as single lots — intra-month order is already
encoded by record order in trades.jsonl.

Usage:
    from costbasis import compute
    res = compute(Path.home()/"gold-eval"/"trades.jsonl", usd_bg_now)
    # res["fifo"|"lifo"|"avg"] = {realized, remaining_bg, cost,
    #                            avg_cost, unrealized, sold_bg}
"""
import json
import sys
from collections import deque
from pathlib import Path


def _price(rec):
    if rec.get("usd_bg"):
        return float(rec["usd_bg"])
    if rec.get("usd_bg_avg"):
        return float(rec["usd_bg_avg"])
    if rec.get("usd") and rec.get("bg"):
        return float(rec["usd"]) / float(rec["bg"])
    return None


def _load(path):
    return [json.loads(l) for l in Path(path).read_text().splitlines()
            if l.strip()]


def _records(path, extra_paths=()):
    """Load trades.jsonl plus auto-grown event ledgers (ylg_email_events).

    Dedup rules (events are order-level truth, trades.jsonl is frozen
    history):
      - slip records (usd_bg) matching an event on side/bg/price/date±4d
        are dropped — same fill seen twice
      - monthly aggregates (usd_bg_avg) for a (month, side) fully covered
        by events (bg totals match) are dropped — events are finer-grained
        truth for the same fills; on mismatch the aggregate is kept and a
        warning printed (possible partial event coverage)
    """
    base = _load(path)
    events = [r for p in extra_paths for r in _load(p)
              if r.get("side") in ("buy", "sell")
              and str(r.get("product", "")).upper().find("BG") >= 0
              and _price(r) is not None and r.get("bg")]
    if not events:
        return base

    def _d(s):
        return str(s or "")[:10]

    def _match(a, b):
        return (a.get("side") == b.get("side")
                and abs(float(a.get("bg") or 0) - float(b.get("bg") or 0)) < 0.01
                and abs(_price(a) - _price(b)) < 0.5
                and abs((_parse_date(a.get("date"))
                         - _parse_date(b.get("date"))).days) <= 4)

    ev_groups = {}
    for e in events:
        key = (_d(e.get("date"))[:7], e.get("side"))
        g = ev_groups.setdefault(key, [0.0, 0.0])
        g[0] += float(e["bg"])
        g[1] += float(e["bg"]) * _price(e)

    kept = []
    for r in base:
        if "usd_bg_avg" in r:                        # monthly aggregate
            key = (_d(r.get("date"))[:7], r.get("side"))
            if key in ev_groups:
                ev_bg = ev_groups[key][0]
                if abs(ev_bg - float(r.get("bg") or 0)) < 0.05:
                    continue                         # events replace it
                print(f"WARN costbasis: {key} events {ev_bg}BG vs "
                      f"aggregate {r.get('bg')}BG — keeping aggregate "
                      f"(partial coverage?)", file=sys.stderr)
        elif any(_match(r, e) for e in events):
            continue                                 # slip dup of event
        kept.append(r)

    merged = kept + events
    merged.sort(key=lambda r: _d(r.get("date")))
    return merged


def _parse_date(s):
    from datetime import date
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return date.min


def _run_lots(recs, newest_first):
    """FIFO/LIFO lot consumption. Returns (realized, lots deque)."""
    lots = deque()          # [qty, unit_cost]
    realized = 0.0
    for r in recs:
        side = r.get("side")
        bg = float(r.get("bg") or 0)
        px = _price(r)
        if bg <= 0 or px is None:
            continue
        if side == "buy":
            lots.append([bg, px])
        elif side == "sell":
            left = bg
            proceeds = 0.0
            while left > 1e-9 and lots:
                lot = lots[-1] if newest_first else lots[0]
                take = min(lot[0], left)
                proceeds += take * px
                realized -= take * lot[1]
                lot[0] -= take
                left -= take
                if lot[0] <= 1e-9:
                    lots.pop() if newest_first else lots.popleft()
            if left > 1e-9:
                print(f"WARN oversell {left} BG in {r.get('date')}")
            realized += proceeds
    cost = sum(q * c for q, c in lots)
    qty = sum(q for q, _ in lots)
    return realized, lots, qty, cost


def _run_avg(recs):
    """Average-cost: sells realize qty*(price - running_avg)."""
    qty = cost = realized = 0.0
    for r in recs:
        side = r.get("side")
        bg = float(r.get("bg") or 0)
        px = _price(r)
        if bg <= 0 or px is None:
            continue
        if side == "buy":
            qty += bg
            cost += bg * px
        elif side == "sell":
            avg = cost / qty if qty else 0.0
            realized += bg * (px - avg)
            qty -= bg
            cost -= bg * avg
    avg_cost = cost / qty if qty else 0.0
    return realized, qty, cost, avg_cost


def compute(path, usd_bg_now=None, extra_paths=()):
    """Return {'fifo','lifo','avg'} dicts with P&L vs current price."""
    recs = _records(path, extra_paths)
    out = {}
    for name, rev in (("fifo", False), ("lifo", True)):
        realized, lots, qty, cost = _run_lots(recs, rev)
        avg_cost = cost / qty if qty else 0.0
        unreal = qty * (usd_bg_now - avg_cost) if usd_bg_now else None
        out[name] = {"realized": realized, "remaining_bg": qty,
                     "cost": cost, "avg_cost": avg_cost,
                     "unrealized": unreal, "lots": len(lots)}
    realized, qty, cost, avg_cost = _run_avg(recs)
    unreal = qty * (usd_bg_now - avg_cost) if usd_bg_now else None
    out["avg"] = {"realized": realized, "remaining_bg": qty,
                  "cost": cost, "avg_cost": avg_cost,
                  "unrealized": unreal, "lots": 1}
    return out


if __name__ == "__main__":
    import sys
    p = sys.argv[1] if len(sys.argv) > 1 else str(
        Path.home() / "gold-eval" / "trades.jsonl")
    px = float(sys.argv[2]) if len(sys.argv) > 2 else None
    ev = Path.home() / "gold-eval" / "ylg_email_events.jsonl"
    extra = (ev,) if len(sys.argv) <= 3 and ev.exists() else ()
    res = compute(p, px, extra_paths=extra)
    for k, v in res.items():
        print(f"{k:5} realized={v['realized']:+,.0f}  "
              f"remain={v['remaining_bg']:.0f}BG cost={v['cost']:,.0f} "
              f"avg={v['avg_cost']:,.0f}  "
              f"unreal={v['unrealized'] if v['unrealized'] is None else format(v['unrealized'],'+,.0f')}")
