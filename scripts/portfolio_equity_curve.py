#!/usr/bin/env python3
"""portfolio_equity_curve.py — aggregate the dated portfolio-pulse JSONs
into a single equity-curve artifact (OPS-2547 follow-up).

Scans docs/reports/portfolio-pulse-<date>.json (one per day, written by
portfolio_pulse.py), rebuilds the full history each run — self-healing,
idempotent, no incremental state — and emits:

  docs/reports/portfolio-equity.csv   date,total,gold,funds,cash,set_thb,
                                      vi_th_thb,vi_us_usd,set_src
  docs/reports/portfolio-equity.md    living summary: latest total,
                                      1d/7d/30d deltas, per-venue table,
                                      last ~14 rows

VI-US stays in USD (no FX conversion — consistent units, noted in the doc).
SET value uses the same rule as portfolio_pulse.build(): statement
market value when source=tns-estatement, else held cost-basis sum.

Run:  python3 scripts/portfolio_equity_curve.py [--reports-dir DIR]
"""
import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REPORTS = REPO / "docs" / "reports"
CSV_OUT = REPORTS / "portfolio-equity.csv"
MD_OUT = REPORTS / "portfolio-equity.md"

CSV_FIELDS = ["date", "total_thb", "gold_thb", "funds_thb", "cash_thb",
              "set_thb", "set_src", "vi_th_thb", "vi_us_usd"]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def extract(d: dict) -> dict:
    rm = d.get("real_money") or {}
    g = rm.get("gold") or {}
    f = rm.get("funds") or {}
    c = rm.get("cash") or {}
    s = rm.get("set_equity") or {}
    vt = (d.get("paper_books") or {}).get("vi_th") or {}
    vu = (d.get("paper_books") or {}).get("vi_us") or {}

    if s.get("source") == "tns-estatement":
        set_thb = _f(s.get("total_mkt_value_thb"))
    else:
        set_thb = sum(_f(h.get("cost_thb")) or 0.0
                      for h in s.get("held") or []) or None

    return {
        "date": d.get("date"),
        "total_thb": _f(rm.get("total_est_thb")),
        "gold_thb": _f(g.get("value_thb")),
        "funds_thb": _f(f.get("total_value_thb")),
        "cash_thb": _f(c.get("total_thb")),
        "set_thb": set_thb,
        "set_src": s.get("source") or "?",
        "vi_th_thb": _f(vt.get("nav_thb")),
        "vi_us_usd": _f(vu.get("nav_usd")),
    }


def load_rows(reports_dir: Path) -> list[dict]:
    rows = []
    for p in sorted(reports_dir.glob("portfolio-pulse-*.json")):
        try:
            d = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        r = extract(d)
        if r["date"]:
            rows.append(r)
    # one row per date (glob is date-sorted; later files win on dup dates)
    by_date = {r["date"]: r for r in rows}
    return [by_date[k] for k in sorted(by_date)]


def _baht(x):
    return f"฿{x:,.0f}" if x is not None else "—"


def _delta(rows, idx, n):
    if idx - n < 0:
        return None
    a, b = rows[idx - n]["total_thb"], rows[idx]["total_thb"]
    if a is None or b is None:
        return None
    return b - a, (b / a - 1) * 100 if a else None


def render_md(rows: list[dict]) -> str:
    L = ["# Portfolio equity curve", ""]
    if not rows:
        L.append("_no portfolio-pulse JSONs found yet_")
        return "\n".join(L) + "\n"

    last = rows[-1]
    vius = (f"${last['vi_us_usd']:,.0f}"
            if last["vi_us_usd"] is not None else "—")
    L.append(f"latest **{last['date']}**: total ~**{_baht(last['total_thb'])}**"
             f" (gold {_baht(last['gold_thb'])} · funds"
             f" {_baht(last['funds_thb'])} · cash {_baht(last['cash_thb'])}"
             f" · SET {_baht(last['set_thb'])} [{last['set_src']}]"
             f" · paper VI-TH {_baht(last['vi_th_thb'])} · VI-US {vius})")
    L.append("")
    L.append("| window | Δ total | Δ% |")
    L.append("|---|---|---|")
    for n, label in ((1, "1d"), (7, "7d"), (30, "30d")):
        dl = _delta(rows, len(rows) - 1, n)
        if dl:
            amt, pct = dl
            L.append(f"| {label} | {_baht(amt)} | {pct:+.2f}% |")
        else:
            L.append(f"| {label} | — | — |")
    L.append("")
    L.append("| date | total ฿ | gold | funds | cash | SET | SET src |"
             " VI-TH ฿ | VI-US $ |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in rows[-14:]:
        L.append(f"| {r['date']} | {_baht(r['total_thb'])}"
                 f" | {_baht(r['gold_thb'])} | {_baht(r['funds_thb'])}"
                 f" | {_baht(r['cash_thb'])} | {_baht(r['set_thb'])}"
                 f" | {r['set_src']} | {_baht(r['vi_th_thb'])}"
                 f" | {('$%.0f' % r['vi_us_usd']) if r['vi_us_usd'] is not None else '—'} |")
    L.append("")
    L.append("_rebuilt daily by portfolio_equity_curve.py from"
             " docs/reports/portfolio-pulse-*.json — real money only in"
             " `total_thb`; VI-US kept in USD (no FX conversion)._")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports-dir", default=str(REPORTS))
    args = ap.parse_args()
    rdir = Path(args.reports_dir)

    rows = load_rows(rdir)
    CSV_OUT.parent.mkdir(parents=True, exist_ok=True)
    with CSV_OUT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k))
                        for k in CSV_FIELDS})
    MD_OUT.write_text(render_md(rows))
    print(f"portfolio-equity: {len(rows)} days -> {CSV_OUT.name},"
          f" {MD_OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
