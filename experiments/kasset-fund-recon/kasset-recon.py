#!/usr/bin/env python3
"""kasset-recon — reconcile KAsset/KBank fund trading history.

Sources (all local on tony-dell):
  1. ~/bank-harvest/pdf-index.db  — FTS-indexed KBank PDFs:
       - *ConsolidateStatement_*.pdf : monthly per-fund snapshots
         (units, avg cost/unit, NAV, value, unrealized P&L)
       - STM_SA*.pdf : savings-account cash ledger — fund subscription
         payments (ชำระเงิน ... บัญชีจองซื้อกองทุน / รหัสอ้างอิง RBA|KMP)
         and redemption auto-credits (รับโอนเงินอัตโนมัติ จาก X#### กองทุนเปิด...)
  2. ~/bank-harvest/kasset_trades.jsonl — parsed trade emails:
       - role=confirm : units+NAV+amount (authoritative fills)
       - role=order  : order-level acks (amounts only)

Output:
  ~/bank-harvest/kasset_ledger.jsonl  — normalized events
  ~/bank-harvest/kasset_recon_report.txt — human report

Two eras:
  A) 2011-2017 K-Cyber Invest: confirms carry full detail -> avg-cost ledger.
  B) 2024-2026 K PLUS / Wealth PLUS: statements give monthly units+cost;
     STM gives dated cash legs; emails fill what they can. Redemptions are
     costed at the statement's reported avg cost (ราคาต้นทุน).
"""
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

REPO_DATA = Path(__file__).resolve().parent / "inputs"
# Live data dir on tony-dell; BANK_HARVEST_DIR overrides. Inputs fall
# back to the committed repo snapshot in inputs/ when absent.
HERE = Path(os.environ.get("BANK_HARVEST_DIR",
                           Path.home() / "bank-harvest"))
DB = HERE / "pdf-index.db"


def _input(*names):
    """First existing path among BANK_HARVEST_DIR names, else repo inputs/."""
    for n in names:
        p = HERE / n
        if p.exists():
            return p
    for n in names:
        p = REPO_DATA / n
        if p.exists():
            return p
    return HERE / names[0]


TRADES = [_input("kasset_trades.jsonl"),
          _input("kasset_trades_gmail.jsonl")]
ERA_A_SNAPS = _input("kasset-stmts/trading_account_snaps.json")
LEDGER_OUT = HERE / "kasset_ledger.jsonl"
REPORT = HERE / "kasset_recon_report.txt"
SUMMARY = HERE / "kasset_summary.json"

# STM account-descriptor -> fund name (from กองทุนเปิด... descriptions)
X_FUND = {
    "X2990": "K-FIXED-A",      # กองทุนเปิดเค ตราสารหนี้ ชนิดผู้ลงทุนทั่วไป
    "X1493": "K-FIXEDPRO",     # กองทุนเปิดเค ตราสารหนี้ โปรแอคทีฟ
    "X0869": "K-TREASURY",     # กองทุนเปิดเค ตราสารรัฐระยะสั้น
    "X6376": "K-WPBALANCED",   # กองทุนเปิดเวลธ์พลัส บาลานซ์
}
DESC_FUND = [
    ("ตราสารหนี้ ชนิดผู้", "K-FIXED-A"),
    ("ตราสารหนี้ โปรแอคทีฟ", "K-FIXEDPRO"),
    ("ตราสารรัฐระยะสั้น", "K-TREASURY"),
    ("เวลธ์พลัส บาลานซ์", "K-WPBALANCED"),
]
FUND_ORDER = ["K-TREASURY", "K-WPBALANCED", "K-FIXED-A", "K-FIXEDPRO"]

# KAsset settlement lags (business days after trade date T) — official
# "Switching Schedule" PDF + fund profiles + announcement of 25-Sep-2026
# (11 funds incl. the Wealth PLUS family moved redemption settlement
# T+6 -> T+5 for orders from 1-Oct-2026). For a switch A->B the OUT leg
# redeems fund_out and the IN leg is struck at fund_in's offer price
# T+n: units land n business days after the order and can straddle a
# month-end, splitting one switch across two monthly statements.
# Settlement days skip weekends AND Thai public holidays (incl. the
# Monday in-lieu substitutes) — see THAI_HOLIDAYS below.
SETTLE_LAG = {  # business days
    "K-TREASURY": 0, "K-MONEY": 0, "K-CASH-A": 0, "K-SF-A": 1,
    "K-SFPLUS-A": 1, "K-CBOND-A": 1, "K-DFIXED": 1,
    "K-FIXED-A": 2, "K-FIXEDPLUS-A": 2, "K-FIXEDPRO": 2,
    "K-PLAN1": 1, "K-PLAN2": 1, "K-PLAN3": 1,
}
WP_FOF_LAG = 6          # Wealth PLUS FOF family (K-WPLIGHT/BALANCED/
                        # SPARK/SPEEDUP/ULTIMATE) before the change
WP_FOF_LAG_NEW = 5      # ... from 2026-10-01 (announcement 25-Sep-2026)
WP_FOF_CHANGE = "2026-10-01"

# Thai public holidays 2023-2028 (incl. ชดเชย in-lieu Mondays and special
# cabinet days; generated from python-holidays TH public calendar).
# Islamic holidays are regional (4 southern provinces) only — not
# Bangkok settlement days. Extend before running on dates past 2028.
THAI_HOLIDAYS = {
    # 2023:
    "2023-01-01", "2023-01-02", "2023-01-03", "2023-01-14", "2023-03-06", "2023-04-06",
    "2023-04-13", "2023-04-14", "2023-04-15", "2023-04-17", "2023-05-01", "2023-05-04",
    "2023-05-05", "2023-06-03", "2023-06-05", "2023-07-28", "2023-07-31", "2023-08-01",
    "2023-08-02", "2023-08-12", "2023-08-14", "2023-10-13", "2023-10-23", "2023-12-05",
    "2023-12-10", "2023-12-11", "2023-12-29", "2023-12-31",
    # 2024:
    "2024-01-01", "2024-01-13", "2024-02-24", "2024-02-26", "2024-04-06", "2024-04-08",
    "2024-04-12", "2024-04-13", "2024-04-14", "2024-04-15", "2024-04-16", "2024-05-01",
    "2024-05-04", "2024-05-06", "2024-05-22", "2024-06-03", "2024-07-20", "2024-07-21",
    "2024-07-22", "2024-07-28", "2024-07-29", "2024-08-12", "2024-10-13", "2024-10-14",
    "2024-10-23", "2024-12-05", "2024-12-10", "2024-12-30", "2024-12-31",
    # 2025:
    "2025-01-01", "2025-01-11", "2025-02-12", "2025-04-06", "2025-04-07", "2025-04-13",
    "2025-04-14", "2025-04-15", "2025-04-16", "2025-05-01", "2025-05-04", "2025-05-05",
    "2025-05-11", "2025-05-12", "2025-06-02", "2025-06-03", "2025-07-10", "2025-07-11",
    "2025-07-28", "2025-08-11", "2025-08-12", "2025-10-13", "2025-10-23", "2025-12-05",
    "2025-12-10", "2025-12-31",
    # 2026:
    "2026-01-01", "2026-01-02", "2026-01-10", "2026-03-03", "2026-04-06", "2026-04-13",
    "2026-04-14", "2026-04-15", "2026-05-01", "2026-05-04", "2026-05-31", "2026-06-01",
    "2026-06-03", "2026-07-28", "2026-07-29", "2026-07-30", "2026-08-12", "2026-10-13",
    "2026-10-23", "2026-12-05", "2026-12-07", "2026-12-10", "2026-12-31",
    # 2027:
    "2027-01-01", "2027-01-09", "2027-02-21", "2027-02-22", "2027-04-06", "2027-04-13",
    "2027-04-14", "2027-04-15", "2027-05-01", "2027-05-03", "2027-05-04", "2027-05-20",
    "2027-06-03", "2027-07-18", "2027-07-19", "2027-07-20", "2027-07-28", "2027-08-12",
    "2027-10-13", "2027-10-23", "2027-10-25", "2027-12-05", "2027-12-06", "2027-12-10",
    "2027-12-31",
    # 2028:
    "2028-01-01", "2028-01-03", "2028-01-08", "2028-02-10", "2028-04-06", "2028-04-13",
    "2028-04-14", "2028-04-15", "2028-04-17", "2028-05-01", "2028-05-04", "2028-05-08",
    "2028-06-03", "2028-06-05", "2028-07-06", "2028-07-07", "2028-07-28", "2028-08-12",
    "2028-08-14", "2028-10-13", "2028-10-23", "2028-12-05", "2028-12-10", "2028-12-11",
    "2028-12-31",
}


def settle_lag(f, dstr):
    """Business-day settlement lag for fund f on order date dstr."""
    if f.startswith("K-WP"):
        return WP_FOF_LAG_NEW if dstr >= WP_FOF_CHANGE else WP_FOF_LAG
    return SETTLE_LAG.get(f, 1)


def add_biz_days(dstr, n):
    """dstr YYYY-MM-DD + n Thai business days (Mon-Fri, no public holidays)."""
    d = date.fromisoformat(dstr)
    step = 1 if n >= 0 else -1
    for _ in range(abs(n)):
        d += timedelta(days=step)
        while d.weekday() >= 5 or d.isoformat() in THAI_HOLIDAYS:
            d += timedelta(days=step)
    return d.isoformat()


def baht(s):
    return float(str(s).replace(",", ""))


def norm_fund(name):
    n = re.sub(r"\s+(K-Cyber Invest|Internet|K PLUS|Wealth PLUS).*$", "", name or "")
    n = re.sub(r"\s+ROBO\s+Advisory$", "", n)
    return n.strip()


# ---------------------------------------------------------------- statements
def load_snapshots(con):
    """{fund: {yyyymmdd: {units,cost,nav,val,nav_date}}}"""
    pat = re.compile(
        r"(?:KBANK-x+\d+\s+)?(K-[A-Z0-9]+(?:-[A-Z0-9]+)*)\s+"
        r"([\d,]+\.\d+)\s+([\d.]+)\s+([\d.]+)\s+(\d{2}/\d{2}/\d{4})\s+"
        r"([\d,]+\.\d+)\s+(-?[\d,]+\.\d+)")
    out = defaultdict(dict)
    for path, text in con.execute(
            "SELECT path, text FROM fts WHERE path LIKE '%Consolidate%'"):
        m = re.search(r"ConsolidateStatement_(\d{8})", path)
        if not m:
            continue
        d = m.group(1)
        for mm in pat.finditer(text):
            try:
                out[norm_fund(mm.group(1))][d] = dict(
                    units=baht(mm.group(2)), cost=float(mm.group(3)),
                    nav=float(mm.group(4)), val=baht(mm.group(6)),
                    nav_date=mm.group(5))
            except (ValueError, IndexError):
                continue
    return out


# ------------------------------------------------------------------ stm cash
def stm_fund(desc):
    for key, fund in DESC_FUND:
        if key in desc:
            return fund
    return None


def load_cashflows(con):
    """Fund-related bank cash legs -> {date, dir, fund|None, amount, channel, ref, acct}"""
    events = []
    credit_re = re.compile(
        r"(\d{2})-(\d{2})-(\d{2})\s+\d{2}:\d{2}\s+รับโอนเงินอัตโนมัติ\s+"
        r"([\d,]+\.\d{2})\s+[\d,]+\.\d{2}\s+โอนเข้า/หักบัญชีอัตโนมัติ\s+"
        r"จาก\s+(?:(X\d+)\s+)?(กองทุนเปิด\S.*?)\s*$")
    debit_re = re.compile(
        r"(\d{2})-(\d{2})-(\d{2})\s+\d{2}:\d{2}\s+ชำระเงิน\s+"
        r"([\d,]+\.\d{2})\s+[\d,]+\.\d{2}\s+(\S+(?:\s+\S+)?)\s+"
        r"(.+?)\s*$")
    for path, text in con.execute(
            "SELECT path, text FROM fts WHERE path LIKE '%STM_SA%'"):
        acct = re.search(r"STM_SA(\d+?)_", path)
        acct = acct.group(1) if acct else "?"
        for line in text.split("\n"):
            ls = " ".join(line.split())
            m = credit_re.search(ls)
            if m:
                dd, mm, yy, amt, xacct, desc = m.groups()
                fund = X_FUND.get(xacct) or stm_fund(desc)
                if fund:
                    events.append(dict(
                        date=f"20{yy}-{mm}-{dd}", dir="in", fund=fund,
                        amount=baht(amt), channel="auto", ref=xacct or "",
                        acct=acct, raw=ls[:160]))
                continue
            m = debit_re.search(ls)
            if not m:
                continue
            dd, mm, yy, amt, chan, desc = m.groups()
            if not ("จองซื้อกองทุน" in desc or "Wealth Plus" in chan
                    or re.search(r"รหัสอ้างอิง\s+(RBA|KMP)\d+", desc)):
                continue
            ref = re.search(r"(RBA\d+|KMP\d+|Ref X\d+)", desc)
            events.append(dict(
                date=f"20{yy}-{mm}-{dd}", dir="out", fund=None,
                amount=baht(amt),
                channel="wealth-plus" if "Wealth" in chan else "k-plus",
                ref=ref.group(1) if ref else "",
                acct=acct, raw=ls[:160]))
    events.sort(key=lambda e: e["date"])
    return events


# ------------------------------------------------------------- email trades
def load_trades():
    recs = []
    seen = set()
    for path in TRADES:
        if not path.exists():
            continue
        for line in open(path):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("role") != "confirm":
                continue
            fund = norm_fund(r.get("fund"))
            key = (r.get("date"), fund, r.get("units"), r.get("nav"),
                   r.get("amount"), r.get("type"))
            if key in seen:
                continue
            seen.add(key)
            recs.append(r)
    recs.sort(key=lambda r: (r.get("date") or "", r.get("fund") or ""))
    return recs


def load_switches():
    """K PLUS fund-switching acks -> unit transfers between funds.

    role=order, type=switch, channel=k-plus records carry fund_out/fund_in
    and a THB amount but no units/NAV — same limitation as order acks.
    """
    out = []
    for path in TRADES:
        if not path.exists():
            continue
        for line in open(path):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if (r.get("type") == "switch" and r.get("fund_out")
                    and r.get("fund_in") and r.get("amount")):
                out.append(r)
    out.sort(key=lambda r: r.get("date") or "")
    return out


SIDE = {"purchase": "buy", "buy": "buy", "subscription": "buy",
        "redemption": "sell", "sell": "sell", "auto_redeem": "sell",
        "switch_in": "switch_in", "switch_out": "switch_out",
        "switch": "switch"}


def era_a_anchored(snaps_j, confirms):
    """Statement-anchored era A ledger (K-Cyber Invest 2011-2017).

    Confirms alone can't reconstruct positions (auto-subscriptions and
    pre-2011 openings never emailed). KAsset outstanding-units statements
    pin actual units at 5 dates — this walks confirms between anchors and
    injects the residual as flagged 'auto' flows so units reconcile.

    Cost model: avg-cost pool. Confirmed inflows carry amount; outflows
    (sell/redemption) realize proceeds-vs-avg-cost; switch legs transfer
    units+cost between funds without realization (carryover method —
    economic P&L, not Thai switch-tax treatment). Residual outflows are
    treated as unconfirmed redemptions with proceeds estimated at the
    snapshot NAV — flagged, since they may actually be unconfirmed
    switches (cost would then belong to another fund).
    """
    SIDE_IN = {"buy", "purchase", "subscription", "switch_in"}
    SIDE_OUT = {"sell", "redemption", "auto_redeem", "switch_out"}
    CASH_OUT = {"sell", "redemption", "auto_redeem"}

    funds = set()
    for s in snaps_j.get("snaps", []):
        funds.update(k for k in s.get("funds", {}) if k != "total")
    for r in confirms:
        if r.get("fund"):
            funds.add(norm_fund(r["fund"]))

    snaps_by_fund = defaultdict(list)   # fund -> [(date, units, nav)]
    for s in snaps_j.get("snaps", []):
        for f, d in s.get("funds", {}).items():
            if f != "total":
                snaps_by_fund[f].append(
                    (s["date"], d["units"], d.get("nav")))
    for f in snaps_by_fund:
        snaps_by_fund[f].sort()

    conf_by_fund = defaultdict(list)
    for r in confirms:
        f = norm_fund(r.get("fund"))
        if f and r.get("date") and r.get("units") is not None:
            conf_by_fund[f].append(r)
    for f in conf_by_fund:
        conf_by_fund[f].sort(key=lambda r: r["date"])

    result = {}
    for f in sorted(funds):
        units, cost = 0.0, 0.0
        realized = 0.0
        events = []
        confs = conf_by_fund.get(f, [])
        snaps = snaps_by_fund.get(f, [])
        ci = 0
        auto_in_u = auto_out_u = 0.0

        def avg_cost():
            return cost / units if units > 0 else 0.0

        def apply_confirm(r):
            nonlocal units, cost, realized, auto_out_u
            typ = SIDE.get(r.get("type"), r.get("type"))
            u = r.get("units") or 0.0
            amt = r.get("amount") or 0.0
            if typ in SIDE_IN:
                units += u
                cost += amt
                events.append(dict(date=r["date"], fund=f, side=typ,
                                   units=u, amount=amt, src="confirm"))
            elif typ in SIDE_OUT:
                # confirmed units can only sell what confirmed flows bought;
                # excess = unconfirmed auto-position liquidated at this
                # confirm's NAV (realized ~0 — cost unknown, assume ~NAV)
                avail = max(units, 0.0)
                sell_u = min(u, avail)
                excess = u - sell_u
                nav_c = r.get("nav") or (amt / u if u else 0.0) or 1.0
                if sell_u > 0:
                    ac = cost / units if units > 0 else 0.0
                    cost_rel = sell_u * ac
                    units -= sell_u
                    cost -= min(cost_rel, cost)
                    if units < 0:
                        units = 0.0
                    if typ in CASH_OUT:
                        # proceeds scale with confirmed portion
                        proc = amt * (sell_u / u) if u else amt
                        realized += proc - cost_rel
                        events.append(dict(
                            date=r["date"], fund=f, side=typ,
                            units=sell_u, amount=proc, cost_rel=cost_rel,
                            realized=proc - cost_rel, src="confirm"))
                    else:
                        events.append(dict(
                            date=r["date"], fund=f, side=typ,
                            units=sell_u, amount=amt * (sell_u / u),
                            cost_rel=cost_rel, src="confirm"))
                if excess > 0.5:
                    est_proc = excess * nav_c
                    # cost assumed ≈ NAV -> realized ≈ 0 (auto-position)
                    events.append(dict(
                        date=r["date"], fund=f, side="auto_out_est",
                        units=excess, nav=nav_c, amount=est_proc,
                        realized=0.0, src="confirm-excess"))
                    auto_out_u += excess
                units = max(units, 0.0)
                if cost < 0:
                    cost = 0.0

        # walk snapshots; before each, apply confirms dated <= snap date
        for sd, su, snav in snaps:
            while ci < len(confs) and confs[ci]["date"] <= sd:
                apply_confirm(confs[ci])
                ci += 1
            resid = su - units
            if abs(resid) > 0.5:
                nav = snav or (cost / units if units > 0 else 0.0) or 1.0
                if resid > 0:
                    units += resid
                    cost += resid * nav
                    auto_in_u += resid
                    events.append(dict(
                        date=sd, fund=f, side="auto_in", units=resid,
                        nav=nav, amount=resid * nav, src="stmt-residual"))
                else:
                    out_u = -resid
                    ac = avg_cost()
                    cost_rel = out_u * ac if units > 0 else out_u * nav
                    est_proc = out_u * nav
                    realized += est_proc - cost_rel
                    units -= out_u
                    cost -= min(cost_rel, cost)
                    auto_out_u += out_u
                    events.append(dict(
                        date=sd, fund=f, side="auto_out", units=out_u,
                        nav=nav, amount=est_proc, cost_rel=cost_rel,
                        realized=est_proc - cost_rel,
                        src="stmt-residual-est"))
        # tail: confirms after last snapshot
        while ci < len(confs):
            apply_confirm(confs[ci])
            ci += 1

        result[f] = dict(units=units, cost=cost, realized=realized,
                         events=events,
                         auto_in_units=auto_in_u, auto_out_units=auto_out_u,
                         n_snaps=len(snaps), n_confs=len(confs))
    return result


def era_a_ledger(confirms, mark_dates=()):
    """2011-2017 K-Cyber era: avg-cost lot ledger from confirms only.

    mark_dates: statement dates — pos is snapshotted as-of each date so the
    confirm-derived units can be cross-checked against KAsset statements.
    """
    pos = defaultdict(lambda: dict(units=0.0, cost=0.0))  # fund -> units, cost pool
    realized = defaultdict(float)
    bought_u = defaultdict(float)
    sold_u = defaultdict(float)
    events = []
    marks = {}   # date -> {fund: units}
    pending = sorted(mark_dates)
    for r in confirms:
        # K-Cyber era only: 2024+ trades re-report via k-cyber-invest channel
        # (dual feed with wealth-plus) — exclude by date.
        if (r.get("channel") or "") != "k-cyber-invest" or \
                (r.get("date") or "") >= "2018":
            continue
        fund = norm_fund(r.get("fund"))
        typ = SIDE.get(r.get("type"), r.get("type"))
        units = r.get("units") or 0.0
        amount = r.get("amount") or 0.0
        nav = r.get("nav")
        p = pos[fund]
        if typ in ("buy", "purchase", "subscription", "switch_in"):
            p["units"] += units
            p["cost"] += amount
            bought_u[fund] += units
            events.append(dict(date=r["date"], fund=fund, side=typ,
                               units=units, nav=nav, amount=amount,
                               src="email-confirm"))
        elif typ in ("sell", "redemption", "auto_redeem", "switch_out"):
            avg = p["cost"] / p["units"] if p["units"] > 0 else 0.0
            cost_rel = units * avg if p["units"] > 0 else amount
            realized[fund] += amount - cost_rel
            p["units"] -= units
            p["cost"] -= min(cost_rel, p["cost"])
            sold_u[fund] += units
            events.append(dict(date=r["date"], fund=fund, side=typ,
                               units=units, nav=nav, amount=amount,
                               realized=amount - cost_rel,
                               src="email-confirm"))
        else:
            events.append(dict(date=r["date"], fund=fund, side=typ,
                               units=units, nav=nav, amount=amount,
                               src="email-confirm"))
        # record statement marks strictly before this confirm's date
        # (units-as-of includes all confirms dated <= the mark)
        while pending and pending[0] < r["date"]:
            md = pending.pop(0)
            marks[md] = {f: p["units"] for f, p in pos.items()}
    while pending:                      # marks after last confirm -> final pos
        marks[pending.pop(0)] = {f: p["units"] for f, p in pos.items()}
    complete = {f: pos[f]["units"] >= -1.0 for f in pos}
    return pos, realized, events, dict(bought_u=bought_u, sold_u=sold_u,
                                       complete=complete, marks=marks)


# ------------------------------------------------------------- era B engine
def yyyymm(iso):
    return iso[:4] + iso[5:7]


def yyyymm_prev(ym):
    y, m = int(ym[:4]), int(ym[4:])
    m -= 1
    if m == 0:
        y, m = y - 1, 12
    return f"{y:04d}{m:02d}"


def snap_at(snaps, fund, ym):
    """Latest statement for fund in month ym (key[:6]==ym), else latest earlier."""
    ds = snaps.get(fund) or {}
    if not ds:
        return None
    same = [k for k in ds if k[:6] == ym]
    if same:
        return ds[sorted(same)[-1]]
    earlier = [k for k in ds if k[:6] < ym]
    if earlier:
        return ds[sorted(earlier)[-1]]
    return ds[sorted(ds)[0]]


def era_b_recon(snaps, cashflows, confirms, switches):
    """Monthly flow reconciliation for 2024+ funds."""
    funds = sorted(snaps)
    months = sorted({k[:6] for f in funds for k in snaps[f]})

    # attribute 'out' cashflows to funds: WP channel -> K-WPBALANCED;
    # KMP/K PLUS -> fund with largest unexplained unit growth that month.
    outflows = [c for c in cashflows if c["dir"] == "out"]
    inflows = [c for c in cashflows if c["dir"] == "in"]

    # switch legs: THB leaves fund_out and enters fund_in — no bank trace.
    # {fund: {yym: baht}} per direction. Bucketed by SETTLE month, not
    # order month: a month-end order's legs land n business days later
    # and can fall in the next statement month (see settle_out/settle_in).
    sw_out_legs = defaultdict(lambda: defaultdict(float))
    sw_in_legs = defaultdict(lambda: defaultdict(float))
    settle_dates = {}   # switch index -> (settle_out, settle_in)
    for i, s in enumerate(switches):
        fo, fi = norm_fund(s["fund_out"]), norm_fund(s["fund_in"])
        amt = float(s["amount"])
        so_d = add_biz_days(s["date"], settle_lag(fo, s["date"]))
        si_d = add_biz_days(s["date"], settle_lag(fi, s["date"]))
        settle_dates[i] = (so_d, si_d)
        sw_out_legs[fo][yyyymm(so_d)] += amt
        sw_in_legs[fi][yyyymm(si_d)] += amt

    # build per-fund per-month unit deltas
    delta = defaultdict(dict)   # fund -> {yyyymm: dUnits}
    snap_by = {}
    for f in funds:
        ds = sorted(snaps[f])
        prev = None
        for d in ds:
            yym = d[:6]
            snap_by[(f, yym)] = snaps[f][d]
            if prev is not None:
                delta[f][yym] = snaps[f][d]["units"] - snaps[f][prev]["units"]
            prev = d

    # for each month, distribute outflows
    attribution = {}  # (fund, yyyymm) -> baht bought
    for c in outflows:
        yym = yyyymm(c["date"])
        if c["channel"] == "wealth-plus":
            attribution[("K-WPBALANCED", yym)] = \
                attribution.get(("K-WPBALANCED", yym), 0) + c["amount"]
            continue
        # k-plus: pick fund with max positive unexplained unit growth
        best, bestscore = None, -1
        for f in funds:
            du = delta.get(f, {}).get(yym, 0.0)
            s = snap_by.get((f, yym))
            nav = s["nav"] if s else 10.0
            # unexplained baht growth = du*nav (rough); choose largest positive
            score = du * nav
            if score > bestscore:
                best, bestscore = f, score
        if best and bestscore > 0:
            attribution[(best, yym)] = attribution.get((best, yym), 0) + c["amount"]
        else:
            attribution[("?", yym)] = attribution.get(("?", yym), 0) + c["amount"]

    # realized P&L per redemption event using statement avg cost;
    # prefer exact units/nav from a matching email confirm when present
    conf_by_fund = defaultdict(list)
    for r in confirms:
        if r.get("date") and r.get("units") and \
                SIDE.get(r.get("type")) in ("sell", "switch_out"):
            conf_by_fund[norm_fund(r.get("fund"))].append(r)

    def confirm_match(f, date_iso, amount):
        best = None
        for r in conf_by_fund.get(f, []):
            try:
                dd = abs((date.fromisoformat(r["date"]) -
                          date.fromisoformat(date_iso)).days)
            except (ValueError, TypeError):
                continue
            if dd <= 14 and r.get("amount") and \
                    abs(baht(r["amount"]) - amount) / max(amount, 1) < 0.02:
                if best is None or dd < best[0]:
                    best = (dd, r)
        return best[1] if best else None

    realized_events = []
    for c in inflows:
        f = c["fund"]
        yym = yyyymm(c["date"])
        cm = confirm_match(f, c["date"], c["amount"])
        s = snap_at(snaps, f, yyyymm_prev(yym))  # pre-event cost basis
        cost = s["cost"] if s else None
        if cm and cm.get("units") and cm.get("nav"):
            units_est, nav = cm["units"], cm["nav"]
        else:
            nav = s["nav"] if s else None
            units_est = c["amount"] / nav if nav else None
        cost_rel = units_est * cost if (units_est and cost) else None
        realized = c["amount"] - cost_rel if cost_rel is not None else None
        realized_events.append(dict(
            date=c["date"], fund=f, proceeds=c["amount"],
            units=units_est, nav=nav, cost=cost,
            realized=realized, src="stm-credit",
            confirm=bool(cm), ref=c.get("ref"), raw=c.get("raw")))

    # switch events: out-leg is a redemption of fund_out (realizes P&L vs
    # statement avg cost), in-leg is a subscription of fund_in carrying the
    # same baht as new cost basis. Portfolio-neutral apart from fees.
    switch_events = []
    for i, s in enumerate(switches):
        yym = yyyymm(s["date"])
        amt = float(s["amount"])
        fo, fi = norm_fund(s["fund_out"]), norm_fund(s["fund_in"])
        # T+n settlement: out-leg lands at fund_out's lag, in-leg units
        # are struck at fund_in's offer price T+n — the in-leg can
        # settle in a later month than the order (month-end straddle).
        settle_out, settle_in = settle_dates[i]
        so = snap_at(snaps, fo, yyyymm_prev(yym))
        si = snap_at(snaps, fi, yyyymm(settle_in))
        nav_o = so["nav"] if so else None
        units_o = amt / nav_o if nav_o else None
        cost_o = so["cost"] if so else None
        cost_rel = units_o * cost_o if (units_o and cost_o) else None
        realized = amt - cost_rel if cost_rel is not None else None
        nav_i = si["nav"] if si else None
        units_i = amt / nav_i if nav_i else None
        switch_events.append(dict(
            date=s["date"], fund_out=fo, fund_in=fi, amount=amt,
            units_out=units_o, nav_out=nav_o, cost_out=cost_o,
            realized=realized, units_in=units_i, nav_in=nav_i,
            settle_out=settle_out, settle_in=settle_in,
            txn_no=s.get("txn_no"), src="kplus-switch-ack"))

    # per-fund monthly summary
    summary = {}
    for f in funds:
        rows = []
        ds = sorted(snaps[f])
        for i, d in enumerate(ds):
            yym = d[:6]
            s = snaps[f][d]
            cash_in = sum(c["amount"] for c in inflows
                          if c["fund"] == f and yyyymm(c["date"]) == yym)
            cash_out = attribution.get((f, yym), 0.0)
            sw_in = sw_in_legs.get(f, {}).get(yym, 0.0)
            sw_out = sw_out_legs.get(f, {}).get(yym, 0.0)
            du = delta[f].get(yym)
            nav = s["nav"] or 1.0
            implied = ((cash_out + sw_in) - (cash_in + sw_out)) / nav \
                if nav else 0.0
            resid = (du - implied) if du is not None else None
            rows.append(dict(month=yym, units=s["units"], cost=s["cost"],
                             nav=s["nav"], val=s["val"], dUnits=du,
                             cash_in=cash_in, cash_out=cash_out,
                             sw_in=sw_in, sw_out=sw_out, resid=resid))
        summary[f] = rows
    return summary, realized_events, attribution, inflows, outflows, \
        switch_events


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        con = sqlite3.connect(DB)
        snaps = load_snapshots(con)
        cashflows = load_cashflows(con)
        con.close()
    else:
        # repo-only run: era A still works (snaps+trades), era B needs
        # the bank-harvest pdf-index.db which is not committed
        snaps, cashflows = {}, []
    confirms = load_trades()
    switches = load_switches()

    # ---- era A statement snapshots (KAsset outstanding-units PDFs)
    era_a_snaps_j = {}
    if ERA_A_SNAPS.exists():
        era_a_snaps_j = json.loads(ERA_A_SNAPS.read_text())
    era_a_snaps = era_a_snaps_j.get("snaps", [])
    mark_dates = [s["date"] for s in era_a_snaps]

    # ---- era A (K-Cyber Invest only — same filter as era_a_ledger;
    # era-B K PLUS confirms share fund names and would leak in)
    confirms_a = [r for r in confirms
                  if (r.get("channel") or "") == "k-cyber-invest"
                  and (r.get("date") or "") < "2018"]
    posA, realA, evA, covA = era_a_ledger(confirms, mark_dates=mark_dates)
    anchA = era_a_anchored(era_a_snaps_j, confirms_a) \
        if era_a_snaps_j else {}

    # ---- era B
    summB, realB, attr, inflows, outflows, switch_events = era_b_recon(
        snaps, cashflows, confirms, switches)

    # positions AS OF the newest statement month — a fund absent from
    # that statement has exited (last-appearance-per-fund would show
    # stale phantom positions forever)
    latest_b_month = max((r["month"] for rows in summB.values()
                          for r in rows), default=None)

    def latest_pos(f):
        if not latest_b_month:
            return None
        for r in summB.get(f, []):
            if r["month"] == latest_b_month:
                return r
        return None

    def last_seen(f):
        rows = summB.get(f, [])
        return rows[-1]["month"] if rows else None

    # ---- write ledger
    with open(LEDGER_OUT, "w") as fh:
        era_a_events = []
        for f, d in anchA.items():
            era_a_events.extend(d["events"])
        era_a_events.sort(key=lambda e: (e.get("date") or "",
                                         e.get("fund") or ""))
        for e in (era_a_events if era_a_events else evA):
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
        for c in inflows:
            fh.write(json.dumps(dict(
                date=c["date"], fund=c["fund"], side="redeem_cash",
                amount=c["amount"], src="stm-credit",
                ref=c.get("ref"), acct=c.get("acct")),
                ensure_ascii=False) + "\n")
        for c in outflows:
            fh.write(json.dumps(dict(
                date=c["date"], side="subscribe_cash", amount=c["amount"],
                channel=c["channel"], ref=c.get("ref"), acct=c.get("acct"),
                src="stm-debit"), ensure_ascii=False) + "\n")
        for s in switch_events:
            fh.write(json.dumps(dict(
                date=s["date"], side="switch", amount=s["amount"],
                fund_out=s["fund_out"], fund_in=s["fund_in"],
                units_out=s["units_out"], units_in=s["units_in"],
                settle_out=s["settle_out"], settle_in=s["settle_in"],
                realized=s["realized"], txn_no=s.get("txn_no"),
                src=s["src"]), ensure_ascii=False) + "\n")

    # ---- report
    L = []
    p = L.append
    p("KAsset fund reconciliation — generated %s" %
      datetime.now().strftime("%Y-%m-%d %H:%M"))
    p("")
    p("=" * 70)
    p("ERA A — K-Cyber Invest 2011-2017 (statement-anchored)")
    p("Anchored on KAsset outstanding-units PDFs (5 snapshots).")
    p("'auto' flows = residual units the confirms can't explain")
    p("(auto-subscriptions / unconfirmed trades) injected at snapshot")
    p("NAV — cost basis for those is estimated. Switch legs transfer")
    p("cost without realization; only cash redemptions realize.")
    p("=" * 70)
    tot_est = 0.0
    if anchA:
        tot_real = tot_est = 0.0
        for f in sorted(anchA):
            d = anchA[f]
            est = sum(e.get("realized", 0) for e in d["events"]
                      if e.get("src") == "stmt-residual-est")
            conf_real = d["realized"] - est
            flag = "  [est]" if d["auto_out_units"] else ""
            p(f"  {f:15s} realized {d['realized']:>15,.2f}{flag}"
              f"  (confirm {conf_real:,.0f} + est {est:,.0f})")
            tot_real += d["realized"]
            tot_est += est
            p(f"    {'':15s} end_units={d['units']:>12,.0f} "
              f"cost_pool={d['cost']:>14,.0f} "
              f"auto_in={d['auto_in_units']:>10,.0f}u "
              f"auto_out={d['auto_out_units']:>10,.0f}u "
              f"snaps={d['n_snaps']} confs={d['n_confs']}")
        p(f"  {'TOTAL':15s} realized {tot_real:>15,.2f}")
        p(f"  {'':15s} (of which ~{tot_est:,.0f} estimated on")
        p(f"  {'':15s}  unconfirmed outflows at snapshot NAV)")
        p(f"  {'':15s} caveats: est P&L assumes unconfirmed flows cost")
        p(f"  {'':15s} ~avg pool; KFI3MAF/KFI6MAQ realized=0 means")
        p(f"  {'':15s} UNKNOWN (positions predate email coverage);")
        p(f"  {'':15s} nonzero end_units = exit never captured")
    else:
        tot_real = 0.0
        for f in sorted(realA):
            flag = "" if covA["complete"].get(f, True) else "  [INCOMPLETE]"
            p(f"  {f:15s} realized {realA[f]:>15,.2f}{flag}")
            tot_real += realA[f]
        p(f"  {'TOTAL':15s} realized {tot_real:>15,.2f}")
    p("")
    p("-- unanchored confirm-only ledger (for coverage comparison) --")
    for f in sorted(posA):
        u, c = posA[f]["units"], posA[f]["cost"]
        bu, su = covA["bought_u"].get(f, 0), covA["sold_u"].get(f, 0)
        p(f"    {f:15s} bought={bu:>12,.0f} sold={su:>12,.0f} "
          f"end_units={u:>12,.0f} cost_pool={c:>14,.0f}")
    p("")
    if era_a_snaps:
        p("-- era A statement cross-check (KAsset outstanding-units PDFs) --")
        p("    stmt_units = actual registrar units; ledger_units =")
        p("    confirm-derived (buy-side incomplete -> expect shortfall)")
        p(f"    {'date':12s} {'fund':12s} {'stmt_units':>14s} "
          f"{'ledger_units':>14s} {'delta':>12s} {'stmt_value':>12s}")
        for s in era_a_snaps:
            md = s["date"]
            lpos = covA["marks"].get(md, {})
            for f, d in sorted(s["funds"].items()):
                if f == "total":
                    continue
                su = d["units"]
                lu = lpos.get(f, 0.0)
                p(f"    {md:12s} {f:12s} {su:>14,.2f} {lu:>14,.2f} "
                  f"{su - lu:>12,.2f} {d.get('value', 0):>12,.2f}")
            p(f"    {md:12s} {'TOTAL':12s} "
              f"{s['funds'].get('total', 0):>14,.2f} "
              f"{'':>14s} {'':>12s} {'':>12s}")
        p("")
    p("=" * 70)
    p("ERA B — K PLUS / Wealth PLUS 2024-2026 (statements + bank cash)")
    p("=" * 70)
    p("-- redemption proceeds (bank-verified) --")
    tot_in = tot_real_b = 0.0
    for e in realB:
        r = e["realized"]
        tot_in += e["proceeds"]
        tot_real_b += r or 0.0
        rs = f"{r:>12,.2f}" if r is not None else "        n/a"
        p(f"  {e['date']} {e['fund']:15s} proceeds={e['proceeds']:>12,.2f} "
          f"units~{e['units'] or 0:>10,.0f} cost={e['cost'] or 0:>7.4f} "
          f"realized={rs}")
    p(f"  TOTAL proceeds {tot_in:,.2f}  realized~{tot_real_b:,.2f}")
    p("")
    p("-- fund switches (K PLUS acks — no bank trace, units estimated) --")
    tot_sw_real = 0.0
    for s in switch_events:
        r = s["realized"]
        tot_sw_real += r or 0.0
        rs = f"{r:>12,.2f}" if r is not None else "        n/a"
        uo = f"{s['units_out']:>10,.0f}" if s["units_out"] else " " * 10
        ui = f"{s['units_in']:>10,.0f}" if s["units_in"] else " " * 10
        p(f"  {s['date']} {s['fund_out']:15s} -> {s['fund_in']:15s} "
          f"amt={s['amount']:>12,.2f} u_out~{uo} u_in~{ui} realized={rs} "
          f"settle {s['settle_out']} / {s['settle_in']}")
    p(f"  switch-out realized total ~{tot_sw_real:,.2f} "
      f"(internal transfers — portfolio-neutral apart from fees/tax)")
    p("")
    p("-- settlement timing (KAsset T+n policy) --")
    p("  units and cash settle on different clocks: units move ~T+1-2")
    p("  while redemption cash pays at the fund's lag — T+0 money")
    p("  market, T+2 fixed income, Wealth PLUS FOF T+6 -> T+5 for")
    p("  orders from 2026-10-01 (KAsset announcement 25-Sep-2026).")
    p("  Month-end orders straddle two statements: units appear in")
    p("  one month's snapshot while cash lands in the next — e.g.")
    p("  K-FIXED-A Sep/Oct-2025 resid pair (~+-54k units) = the")
    p("  Sep-26/29/30 redemptions; K-WPBALANCED Dec-2025/Jan-2026")
    p("  pair = 23-Dec redemption paid at T+5. Every K PLUS order")
    p("  sends an ack email — residuals are timing, not missing")
    p("  records. Switch in-leg units are struck at fund_in offer")
    p("  price T+n (settle_in above); business days skip Thai public")
    p("  holidays too (THAI_HOLIDAYS, 2023-2028), so Songkran/NY")
    p("  windows shift settle dates a day or two vs weekends-only.")
    p("")
    p("-- subscription payments (bank-verified) --")
    tot_out = 0.0
    for c in outflows:
        tot_out += c["amount"]
        p(f"  {c['date']} {c['channel']:12s} {c['amount']:>12,.2f} "
          f"ref={c.get('ref') or '-'} acct={c.get('acct')}")
    p(f"  TOTAL paid {tot_out:,.2f}")
    p("")
    p("-- monthly positions --")
    for f in FUND_ORDER:
        rows = summB.get(f)
        if not rows:
            continue
        p(f"  {f}:")
        p(f"    {'month':8s} {'units':>12s} {'cost':>8s} {'nav':>8s} "
          f"{'value':>12s} {'dUnits':>10s} {'resid':>10s} "
          f"{'cashIn':>11s} {'cashOut':>11s} {'swIn':>10s} {'swOut':>10s}")
        for r in rows:
            du = f"{r['dUnits']:>10,.0f}" if r["dUnits"] is not None else " " * 10
            rs = f"{r['resid']:>10,.0f}" if r.get("resid") is not None else " " * 10
            p(f"    {r['month']:8s} {r['units']:>12,.2f} {r['cost']:>8.4f} "
              f"{r['nav']:>8.4f} {r['val']:>12,.2f} {du} {rs} "
              f"{r['cash_in']:>11,.0f} {r['cash_out']:>11,.0f} "
              f"{r['sw_in']:>10,.0f} {r['sw_out']:>10,.0f}")
    p("")
    p("-- residual straddle check (month-end T+n timing) --")
    p("  opposite-signed resid pairs in adjacent months ~= units")
    p("  deducted in one statement while cash settles in the next")
    for f in FUND_ORDER:
        rows = summB.get(f) or []
        for a, b in zip(rows, rows[1:]):
            ra, rb = a.get("resid"), b.get("resid")
            if ra is None or rb is None or ra * rb >= 0:
                continue
            if abs(ra) < 5000 or abs(rb) < 5000:
                continue
            p(f"  {f}: {a['month']} {ra:+,.0f}u <-> "
              f"{b['month']} {rb:+,.0f}u — probable "
              f"month-end settlement straddle")
    p("")
    p("-- positions as of latest statement "
      f"({latest_b_month or 'n/a'}) --")
    for f in FUND_ORDER:
        last = latest_pos(f)
        if last is None:
            ls = last_seen(f)
            p(f"  {f:15s} EXITED (last seen {ls or 'never'})")
            continue
        unr = last["units"] * (last["nav"] - last["cost"])
        p(f"  {f:15s} units={last['units']:>12,.2f} "
          f"value={last['val']:>12,.2f} cost={last['units']*last['cost']:>12,.2f} "
          f"unrealized={unr:>10,.2f}")

    REPORT.write_text("\n".join(L) + "\n")

    # machine-readable summary for live/my_funds.py
    era_a_funds = {}
    for f, d in anchA.items():
        est = sum(e.get("realized", 0) for e in d["events"]
                  if e.get("src") == "stmt-residual-est")
        era_a_funds[f] = dict(
            realized=round(d["realized"], 2),
            confirm_realized=round(d["realized"] - est, 2),
            est_realized=round(est, 2),
            end_units=round(d["units"], 2),
            auto_in_units=round(d["auto_in_units"], 0),
            auto_out_units=round(d["auto_out_units"], 0),
            n_snaps=d["n_snaps"], n_confs=d["n_confs"])
    era_b_latest = {}
    era_b_exited = {}
    for f in FUND_ORDER:
        last = latest_pos(f)
        if last:
            era_b_latest[f] = dict(
                month=last["month"], units=round(last["units"], 2),
                nav=last["nav"], value=round(last["val"], 2),
                cost=round(last["units"] * last["cost"], 2),
                unrealized=round(
                    last["units"] * (last["nav"] - last["cost"]), 2))
        else:
            ls = last_seen(f)
            if ls:
                era_b_exited[f] = ls
    SUMMARY.write_text(json.dumps(dict(
        generated=datetime.now().strftime("%Y-%m-%d %H:%M"),
        era_a=dict(
            label="K-Cyber Invest 2011-2017",
            total_realized=round(tot_real, 2),
            est_portion=round(tot_est, 2),
            n_snaps=len(era_a_snaps),
            funds=era_a_funds),
        era_b=dict(
            label="K PLUS / Wealth PLUS 2024-2026",
            redemption_proceeds=round(tot_in, 2),
            redemption_realized=round(tot_real_b, 2),
            subscriptions_paid=round(tot_out, 2),
            switch_realized=round(tot_sw_real, 2),
            as_of=latest_b_month,
            latest=era_b_latest,
            exited=era_b_exited),
        inputs=dict(trades_a=str(TRADES[0]), trades_b=str(TRADES[1]),
                    snaps=str(ERA_A_SNAPS), db=str(DB),
                    db_present=DB.exists()),
    ), ensure_ascii=False, indent=1) + "\n")

    print(f"wrote {LEDGER_OUT}, {REPORT} and {SUMMARY}")
    print(f"eraA realized total: {tot_real:,.2f}")
    print(f"eraB redemption proceeds: {tot_in:,.2f} realized~{tot_real_b:,.2f}")
    print(f"eraB subscriptions paid: {tot_out:,.2f}")


if __name__ == "__main__":
    main()
