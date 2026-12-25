#!/usr/bin/env python3
"""Portfolio chart renderer — PNG for the 07:00 TG digest (KNB-3143).

Two panels in one image:
  top    net-worth trendline from ~/bank-harvest/portfolio_history.jsonl
         (appended by portfolio_digest.py each run; skipped when <2 pts)
  bottom allocation bar — market-cap style, one bar per holding
         (gold BG, each KAsset fund, each SET position, cash+wallets)

Agg backend only; writes to --out (default ~/bank-harvest/
portfolio_chart.png). Stdlib + matplotlib, no other deps.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BANK = Path.home() / "bank-harvest"
HISTORY = BANK / "portfolio_history.jsonl"
DEFAULT_OUT = BANK / "portfolio_chart.png"

# allocation bar colors by asset class
C_GOLD = "#d4a017"
C_FUND = "#4a7ebb"
C_SET = "#3d9970"
C_CASH = "#888888"


def _baht_axis(v):
    """Axis formatter: 2.96M / 157k style."""
    a = abs(v)
    if a >= 1e6:
        return f"฿{v/1e6:,.1f}M"
    if a >= 1e3:
        return f"฿{v/1e3:,.0f}k"
    return f"฿{v:,.0f}"


def load_history(path=HISTORY, limit=120):
    rows = []
    try:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    except OSError:
        pass
    return rows[-limit:]


def allocation_bars(snap):
    """[(label, value_thb, color, detail)] sorted desc by value."""
    bars = []
    g = snap.get("gold") or {}
    if g.get("value_thb"):
        bars.append((f"Gold {g.get('bg', 0):,.1f} BG",
                     g["value_thb"], C_GOLD, ""))
    for f, d in sorted((snap.get("funds") or {}).items(),
                       key=lambda kv: -(kv[1].get("value") or 0)):
        if d.get("value"):
            bars.append((f, d["value"], C_FUND, ""))
    for sec in snap.get("securities") or []:
        for p in sec.get("positions") or []:
            v = p.get("value")
            if not v:
                continue
            unr = ((p.get("value") or 0)
                   - (p.get("qty") or 0) * (p.get("cost") or 0))
            tag = f" ({unr/1e3:+,.0f}k)" if abs(unr) >= 1000 else ""
            tag = ("·live" if sec.get("live_marks")
                   else "·sync" if sec.get("mark_src") else "")
            bars.append((f"{p.get('ticker')}{tag}",
                         v, C_SET if unr >= 0 else "#b0413e", tag))
    nc = snap.get("net_cash_thb")
    if nc:
        bars.append(("Cash+wallets", nc, C_CASH, ""))
    bars.sort(key=lambda b: -b[1])
    return bars


def render(snap, history, out=DEFAULT_OUT):
    bars = allocation_bars(snap)
    has_trend = len(history) >= 2
    fig = plt.figure(figsize=(9, 5.2 if has_trend else 3.6), dpi=130)
    if has_trend:
        ax_t = fig.add_axes([0.07, 0.52, 0.9, 0.42])
        xs = [r.get("at", "") for r in history]
        ys = [r.get("net_worth") or r.get("total") or 0
              for r in history]
        ax_t.plot(range(len(ys)), ys, "-o", ms=3, color="#4a7ebb",
                  lw=1.4)
        ax_t.set_title("Net worth trend (฿M)", loc="left", fontsize=10)
        ax_t.yaxis.set_major_formatter(
            plt.FuncFormatter(lambda v, _:
                              f"{v/1e6:,.2f}"))
        step = max(1, len(ys) // 6)
        ax_t.set_xticks(range(0, len(ys), step))
        ax_t.set_xticklabels(
            [xs[i][5:10] for i in range(0, len(ys), step)],
            fontsize=7, rotation=30)
        ax_t.grid(alpha=0.25)
        for s in ("top", "right"):
            ax_t.spines[s].set_visible(False)
        ax_a = fig.add_axes([0.07, 0.07, 0.9, 0.38])
    else:
        ax_a = fig.add_axes([0.07, 0.08, 0.9, 0.84])

    labels = [b[0] + b[3] for b in bars]
    vals = [b[1] for b in bars]
    cols = [b[2] for b in bars]
    ypos = range(len(bars))
    ax_a.barh(list(ypos)[::-1], vals, color=cols, height=0.62)
    ax_a.set_yticks(list(ypos)[::-1])
    ax_a.set_yticklabels(labels, fontsize=8)
    xmax = max(vals) if vals else 1
    for y, v in zip(list(ypos)[::-1], vals):
        ax_a.text(v + xmax * 0.01, y, _baht_axis(v),
                  va="center", fontsize=8)
    ax_a.set_xlim(0, xmax * 1.28)
    ax_a.set_title("Allocation (฿)", loc="left", fontsize=10)
    ax_a.xaxis.set_major_formatter(
        plt.FuncFormatter(lambda v, _:
                          f"{v/1e6:,.1f}M" if abs(v) >= 1e6
                          else f"{v/1e3:,.0f}k"))
    ax_a.grid(axis="x", alpha=0.25)
    for s in ("top", "right"):
        ax_a.spines[s].set_visible(False)

    nw = snap.get("net_worth_thb")
    if nw:
        fig.text(0.07, 0.985, f"Net worth ฿{nw:,.0f}",
                 fontsize=12, fontweight="bold")
        fig.text(0.07, 0.955,
                 f"generated {snap.get('generated')} · live="
                 f"{'yes' if any(s.get('live_marks') for s in snap.get('securities') or []) else 'no'}",
                 fontsize=7, color="#666")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return Path(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", help="snapshot JSON (default: import "
                    "my_portfolio.snapshot())")
    ap.add_argument("--history", default=str(HISTORY))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    a = ap.parse_args()
    if a.snapshot:
        snap = json.loads(Path(a.snapshot).read_text())
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import my_portfolio as mp
        snap = mp.snapshot()
        snap["generated"] = snap["generated"].isoformat()
    p = render(snap, load_history(a.history), a.out)
    print(p)


if __name__ == "__main__":
    main()
