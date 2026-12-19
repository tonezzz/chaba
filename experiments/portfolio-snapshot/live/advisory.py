#!/usr/bin/env python3
"""Advisory block for Education:My-Portfolio — descriptive context only.

Card lab-book-advisory-overlay (Tony-approved 2026-12-19): the book is
measured but not advised — research and book were two disconnected
systems. This module connects the existing measured signals onto the
My-Portfolio decision surface. It is NOT auto-trading: no orders, no
position sizing, no new trade rules.

Sources (all read-only):
  gold watch    $GOLD_EVAL_DIR/watch_state.json   (watch.py, 30min cron)
                state dict quoted verbatim — sell_window / zone /
                floor / regime / usd_convert / usd_deadline are the
                existing watch.py mechanics, re-stated not re-derived.
  SET flow      set-foreign-trade.csv -> fz12/fz24 z-scores of monthly
                foreign net-intensity, definitions identical to
                experiments/fdi-sector-impact/research/flow_study.py
                build_flow() (trailing window incl. current month,
                min_periods = max(6, w//2), std ddof=1). Refreshed daily
                by thai-assets-lab (fetch_funds.py setmktstat).
  margin credit set_margin_credit_monthly.csv Table-1 (monthly,
                collector fetch_set_margin_accounts.py; accrued by
                thai-assets-lab --latest 1). 18 obs since 2025-05 —
                context, not a validated signal.

Staleness is shown, never silent: watch_state >3h, monthly flow
month-end >45d (spec), margin month-end >75d (Table-1 files publish
weeks after month-end; 75d tolerates one missed cycle).

Rendered timestamps are deliberately omitted from the stable text so
my_portfolio.py's sha1 change-detection only reposts on meaningful
change; staleness flags carry the freshness signal instead.
"""
import csv
import json
import os
import re
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ICT = timezone(timedelta(hours=7))
GOLD = Path(os.environ.get("GOLD_EVAL_DIR", Path.home() / "gold-eval"))
REPO_EXP = Path(__file__).resolve().parents[2]          # experiments/
FLOW_CSVS = [
    REPO_EXP / "fdi-sector-impact/data/set-foreign-trade.csv",
    REPO_EXP / "gold-thb-usd-causality/data/set-foreign-trade.csv",
]
MARGIN_CSV = (REPO_EXP / "fdi-sector-impact/data/"
              "set_margin_credit_monthly.csv")
FLOW_STALE_D = 45     # spec: >45d for monthly flow
MARGIN_STALE_D = 75   # monthly file + multi-week publication lag
WATCH_STALE_H = 3     # watch.py runs every 30min
Z_WINDOWS = (12, 24)
Z_LABELS = (("fz12", 1.5, "risk-on cyclicals"),
            ("fz24", -1.5, "caution petrochem"))


def _j(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return {}


def _month_end(y, m):
    if m == 12:
        return date(y, 12, 31)
    return date(y, m + 1, 1) - timedelta(days=1)


def _parse_month(s):
    """'2026-11' or '202610' -> (2026, 11); None on failure."""
    s = (s or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})", s)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.match(r"^(\d{4})(\d{2})$", s)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def _age_days(d):
    return (datetime.now(ICT).date() - d).days


# ---------- gold watch state (verbatim) ----------

def _snap_prices():
    """Parse watch_state.snap for XAU-THB ฿/BG (floor-distance input)."""
    snap = (_j(GOLD / "watch_state.json").get("snap") or "")
    m = re.search(r"XAU-THB ฿([\d,]+)/BG", snap)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def gold_line():
    """One wikitext bullet quoting watch_state.state verbatim, plus
    spot-vs-floor distance. Degrades to an _unavailable_ bullet when
    watch_state is absent."""
    ws = _j(GOLD / "watch_state.json")
    state = ws.get("state")
    if not isinstance(state, dict) or not state:
        return "* Gold watch: _unavailable (watch_state.json missing)_"
    kv = " · ".join(f"{k}={v}" for k, v in state.items())
    extra = ""
    xau_thb = _snap_prices()
    floor = _j(GOLD / "gold_position.json").get("floor_thb_bg")
    if xau_thb and floor:
        d = (xau_thb - float(floor)) / float(floor) * 100
        extra = (f" — XAU-THB/BG ฿{xau_thb:,.0f} vs floor "
                 f"฿{float(floor):,.0f} ({d:+.1f}%)")
    stale = ""
    try:
        ts = datetime.fromisoformat(str(ws.get("ts")))
        age_h = (datetime.now(ICT) - ts.astimezone(ICT)).total_seconds() / 3600
        # static-ish marker: "(>3h)" holds for the first day of an
        # outage, then day-granularity — keeps the page's sha1 repost
        # gate from firing hourly on a dead watcher.
        if age_h > WATCH_STALE_H:
            stale = (f" ⚠stale ({int(age_h // 24)}d)" if age_h > 24
                     else f" ⚠stale (>{WATCH_STALE_H}h)")
    except Exception:
        stale = " ⚠stale (no ts)"
    return f"* Gold watch{stale}: {kv}{extra}"


# ---------- SET foreign flow (fz12/fz24) ----------

def _flow_rows(path):
    """[(month 'YYYY-MM', net_int)] from set-foreign-trade.csv."""
    rows = []
    try:
        with open(path, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    b = float(r["set_buy_mbath"])
                    s = float(r["set_sell_mbath"])
                except (KeyError, TypeError, ValueError):
                    continue
                if b + s <= 0:
                    continue
                rows.append(((r.get("date") or "")[:7],
                             (b - s) / (b + s)))
    except OSError:
        return []
    return rows


def _zscore_last(vals, w):
    """fz for the final obs: (x - mean)/std over trailing w obs incl.
    current, min_periods = max(6, w//2), sample std (ddof=1) — the
    flow_study.build_flow() rolling convention, stdlib edition."""
    win = vals[-w:]
    need = max(6, w // 2)
    if len(win) < need or len(vals) < need:
        return None
    mu = sum(win) / len(win)
    if len(win) < 2:
        return None
    sd = statistics.stdev(win)          # ddof=1
    if sd == 0:
        return None
    return (vals[-1] - mu) / sd


def _flow_csv():
    env = os.environ.get("ADVISORY_FLOW_CSV")
    if env:
        return Path(env)
    for p in FLOW_CSVS:
        if p.exists():
            return p
    return FLOW_CSVS[0]


def flow_line():
    rows = _flow_rows(_flow_csv())
    if not rows:
        return "* SET foreign flow: _unavailable (set-foreign-trade.csv)_"
    month, _ = rows[-1]
    vals = [v for _, v in rows]
    fz = {f"fz{w}": _zscore_last(vals, w) for w in Z_WINDOWS}
    labels = [lbl for name, thr, lbl in Z_LABELS
              if fz.get(name) is not None
              and ((thr > 0 and fz[name] > thr)
                   or (thr < 0 and fz[name] < thr))]
    computed = [v for v in fz.values() if v is not None]
    label = (" + ".join(labels) if labels
             else ("neutral" if computed else "n/a"))
    ztxt = " · ".join(f"{n} {fz[n]:+.2f}" for n in fz
                      if fz[n] is not None) or "z n/a"
    stale = ""
    ym = _parse_month(month)
    if ym is None or _age_days(_month_end(*ym)) > FLOW_STALE_D:
        stale = f" ⚠stale (>{FLOW_STALE_D}d)"
    return (f"* SET foreign flow {month}{stale}: {ztxt} → {label}")


# ---------- SET margin credit (Table-1 coverage) ----------

def margin_line():
    path = Path(os.environ.get("ADVISORY_MARGIN_CSV", MARGIN_CSV))
    rows = []
    try:
        with open(path, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    loan = float(r["margin_loan_mb"])
                    cov = float(r["collateral_to_loan"])
                except (KeyError, TypeError, ValueError):
                    continue
                rows.append((r.get("month") or "", loan, cov))
    except OSError:
        rows = []
    rows.sort(key=lambda r: r[0])
    if not rows:
        return ("* SET margin coverage: _unavailable "
                "(set_margin_credit_monthly.csv — run "
                "fetch_set_margin_accounts.py)_")
    month, loan, cov = rows[-1]
    cov_prev = rows[-2][2] if len(rows) > 1 else None
    loan_mom = (loan / rows[-2][1] - 1) * 100 if len(rows) > 1 \
        and rows[-2][1] else None
    bits = [f"collateral/loan {cov:.2f}x"]
    if cov_prev:
        bits.append(f"was {cov_prev:.2f}x")
    if loan_mom is not None:
        bits.append(f"loan {loan_mom:+.1f}% MoM")
    bits.append(f"n={len(rows)}")
    ym = _parse_month(month)
    mon = (f"{ym[0]}-{ym[1]:02d}" if ym else month)
    stale = ""
    if ym is None or _age_days(_month_end(*ym)) > MARGIN_STALE_D:
        stale = f" ⚠stale (>{MARGIN_STALE_D}d)"
    return f"* SET margin coverage {mon}{stale}: {' '.join(bits)}"


# ---------- section ----------

def section():
    """Wikitext lines for the == Advisory == block (no trailing blank).

    Order: header note, gold watch, SET flow, margin coverage. Any
    single-source failure degrades to an '_unavailable_' bullet — the
    block itself always renders.
    """
    return [
        "== Advisory ==",
        "_descriptive context only — not trade instructions; existing "
        "watch_state mechanics quoted verbatim, research signals labeled_",
        gold_line(),
        flow_line(),
        margin_line(),
    ]


if __name__ == "__main__":
    print("\n".join(section()))
