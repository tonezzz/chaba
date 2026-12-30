#!/usr/bin/env python3
"""Market chart renderer — PNG for the 08:45 consolidated TG brief
(card tg-market-brief-consolidation, parent tg-report-system-
consolidation phase 3).

Three sparkline panels + an optional regime bar in one image:
  NW      net-worth trendline from ~/bank-harvest/portfolio_history.jsonl
          (appended by portfolio_digest.py; skipped when <2 pts)
  XAU-THB gold spot (xau_usd.csv close) x USDTHB (usd_thb.csv close),
          inner-joined on date — the baht gold price
  SET50   set50.csv daily close
  bar     SET buy-zone regime counts (BUY_ZONE / ABOVE / BELOW) from
          data/set50_stock_screen.json — the set-stock-screen output the
          brief absorbs; skipped when the screen json is missing/stale

Agg backend only; stdlib + matplotlib, no other deps (portfolio_chart.py
pattern). NOTE: run with SYSTEM python3, not the lab .venv — the venv
has no matplotlib (same reason portfolio_digest uses system python3).
daily_loop._market_chart_png shells out to `python3` for exactly this.
Run: python3 live/market_chart.py [--data DIR] [--out PATH] [--days N]
"""
import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data"
BANK = Path.home() / "bank-harvest"
HISTORY = BANK / "portfolio_history.jsonl"
DEFAULT_OUT = Path.home() / "set-eval" / "market_chart.png"
SCREEN_JSON = "set50_stock_screen.json"
SCREEN_STALE_D = 2  # mtime freshness window (job runs daily 07:20 ICT)

C_NW = "#4a7ebb"
C_XAU = "#d4a017"
C_SET = "#3d9970"
C_BZ = "#3d9970"
C_ABOVE = "#4a7ebb"
C_BELOW = "#b0413e"


def _read_csv(path):
    """{date: close} from a date,close CSV (extra cols tolerated)."""
    out = {}
    try:
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                try:
                    out[str(r["date"])[:10]] = float(r["close"])
                except (KeyError, TypeError, ValueError):
                    continue
    except OSError:
        pass
    return out


def load_nw(path=HISTORY, limit=120):
    """[(label, value)] net-worth points, oldest->newest."""
    rows = []
    try:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            v = r.get("net_worth") or r.get("total")
            if v:
                rows.append((str(r.get("at", ""))[:10], float(v)))
    except OSError:
        pass
    return rows[-limit:]


def load_xau_thb(data_dir, limit=400):
    """XAUUSD x USDTHB aligned on date -> [(date, thb_per_oz)]."""
    xau = _read_csv(Path(data_dir) / "xau_usd.csv")
    thb = _read_csv(Path(data_dir) / "usd_thb.csv")
    pts = [(d, xau[d] * thb[d]) for d in sorted(xau)
           if d in thb and xau[d] and thb[d]]
    return pts[-limit:]


def load_set50(data_dir, limit=400):
    s = _read_csv(Path(data_dir) / "set50.csv")
    return [(d, v) for d, v in sorted(s.items())][-limit:]


def load_zone_counts(data_dir):
    """{BUY_ZONE, ABOVE, BELOW} counts from the screen json, or None when
    missing or the file is stale. Freshness = mtime (the screen job runs
    daily 07:20 ICT; its `date` field is the last TRADING day, which
    legitimately lags over weekends)."""
    p = Path(data_dir) / SCREEN_JSON
    try:
        if (datetime.now().timestamp()
                - p.stat().st_mtime) > SCREEN_STALE_D * 86400:
            return None
        j = json.loads(p.read_text())
    except (OSError, ValueError):
        return None
    counts = {"BUY_ZONE": 0, "ABOVE": 0, "BELOW": 0}
    for s in j.get("stocks") or []:
        z = s.get("zone")
        if z in counts:
            counts[z] += 1
    return counts


def _spark(ax, pts, color, fmt_value, title):
    """One sparkline panel: line + end dot + min/max-lite labels."""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ax.plot(range(len(ys)), ys, "-", color=color, lw=1.4)
    ax.plot(len(ys) - 1, ys[-1], "o", color=color, ms=4)
    ax.set_title(f"{title}  {fmt_value(ys[-1])}  "
                 f"({(ys[-1] / ys[0] - 1) * 100:+.1f}%)",
                 loc="left", fontsize=9, color="#333")
    step = max(1, len(ys) // 5)
    ax.set_xticks(range(0, len(ys), step))
    ax.set_xticklabels([xs[i][5:] for i in range(0, len(ys), step)],
                       fontsize=6.5, rotation=30)
    ax.grid(alpha=0.25)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def _baht(v):
    a = abs(v)
    if a >= 1e6:
        return f"฿{v/1e6:,.2f}M"
    if a >= 1e3:
        return f"฿{v/1e3:,.0f}k"
    return f"฿{v:,.0f}"


def render(data_dir=DEFAULT_DATA, out=DEFAULT_OUT, nw_path=HISTORY,
           days=None):
    """Build the PNG; returns the Path. Panels drop out gracefully when
    their series is missing/short — at least one panel always renders."""
    nw = load_nw(nw_path)
    xau = load_xau_thb(data_dir)
    s50 = load_set50(data_dir)
    if days:
        nw, xau, s50 = nw[-days:], xau[-days:], s50[-days:]
    zones = load_zone_counts(data_dir)

    panels = [("Net worth", nw, C_NW, _baht),
              ("XAU-THB (฿/oz)", xau, C_XAU, lambda v: f"฿{v:,.0f}"),
              ("SET50", s50, C_SET, lambda v: f"{v:,.1f}")]
    panels = [p for p in panels if len(p[1]) >= 2]
    has_bar = zones is not None
    n = len(panels) + (1 if has_bar else 0)
    if not n:
        raise RuntimeError("no market series available to chart")

    fig = plt.figure(figsize=(9, 2.1 * n + 0.4), dpi=130)
    top = 0.97
    rh = 0.86 / n
    for i, (title, pts, color, fmt) in enumerate(panels):
        ax = fig.add_axes([0.07, top - rh * (i + 1), 0.9, rh * 0.82])
        _spark(ax, pts, color, fmt, title)
    if has_bar:
        ax = fig.add_axes([0.07, 0.03, 0.9, rh * 0.7])
        labels = ["BUY ZONE", "ABOVE", "BELOW"]
        vals = [zones.get(k, 0) for k in ("BUY_ZONE", "ABOVE", "BELOW")]
        cols = [C_BZ, C_ABOVE, C_BELOW]
        ypos = list(range(len(vals)))[::-1]
        ax.barh(ypos, vals, color=cols, height=0.55)
        ax.set_yticks(ypos)
        ax.set_yticklabels(labels, fontsize=8)
        for y, v in zip(ypos, vals):
            ax.text(v + max(vals or [1]) * 0.02, y, str(v),
                    va="center", fontsize=8)
        ax.set_xlim(0, max(vals or [1]) * 1.25)
        ax.set_title("SET50 stock zones (buy-zone screen)",
                     loc="left", fontsize=9, color="#333")
        ax.grid(axis="x", alpha=0.25)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.text(0.07, 0.995, "Market — morning brief",
             fontsize=11, fontweight="bold")
    fig.text(0.93, 0.995,
             f"generated {datetime.now():%Y-%m-%d %H:%M}",
             fontsize=7, color="#666", ha="right")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return Path(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--nw-history", default=str(HISTORY))
    ap.add_argument("--days", type=int, default=None,
                    help="limit each series to last N points")
    a = ap.parse_args()
    p = render(a.data, a.out, a.nw_history, a.days)
    print(p)


if __name__ == "__main__":
    main()
