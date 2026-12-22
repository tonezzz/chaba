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
import bisect
import csv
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

# Daily NAV series (harvest/kasset-nav-harvest.py -> kasset-nav/<FUND>.csv,
# cols date,nav,offer,bid,nav_total_thb). Live copies land in
# $BANK_HARVEST_DIR/kasset-nav/ on tony-dell; a committed bootstrap
# snapshot lives in inputs/kasset-nav/. Absent -> statement-NAV
# estimates exactly as before.
NAV_SUBDIR = "kasset-nav"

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


def load_orders():
    """All role=order acks (buy/sell/switch/open) from the trade files.

    Era B K PLUS / Wealth PLUS acks carry date+fund+amount — a
    transaction-level feed (no units/NAV). Used to attribute bank
    debits to the right fund and to verify monthly residuals.
    """
    out, seen = [], set()
    for path in TRADES:
        if not path.exists():
            continue
        for line in open(path):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("role") != "order":
                continue
            key = (r.get("src_id"), r.get("date"), r.get("type"),
                   r.get("fund") or r.get("fund_out"), r.get("amount"))
            if key in seen:
                continue
            seen.add(key)
            out.append(r)
    out.sort(key=lambda r: (r.get("date") or "", r.get("fund") or ""))
    return out


_FUND_CODE = re.compile(r"(K-[A-Z0-9]+(?:-[A-Z0-9]+)*)")


def order_fund(o):
    """Clean fund code from an order ack.

    The k-plus Investment-Plan parser sometimes leaves trailing text in
    Fund Code ('K-WPBALANCED Amount (Baht): 200,000.00') — take the
    leading K- code; fall back to norm_fund for Thai names.
    """
    f = (o.get("fund") or "").strip()
    m = _FUND_CODE.match(f)
    if m:
        return m.group(1)
    return norm_fund(f) if f else None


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


# ------------------------------------------------------- daily NAV series
def load_nav_series():
    """{fund: {"dates": [iso...], "rows": {iso: (nav, offer, bid)}}}

    Reads kasset-nav/<FUND>.csv — $BANK_HARVEST_DIR first (live harvest),
    then the committed inputs/ snapshot. offer/bid fall back to nav when
    the page leaves them blank. Missing dir/files -> {} (callers fall
    back to statement NAV).
    """
    series = {}
    for d in (HERE / NAV_SUBDIR, REPO_DATA / NAV_SUBDIR):
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.csv")):
            fund = p.stem.upper()
            if fund in series:
                continue          # live dir wins over repo snapshot
            rows = {}
            try:
                with open(p, newline="") as fh:
                    for r in csv.DictReader(fh):
                        dt = (r.get("date") or "").strip()
                        if not dt:
                            continue

                        def fnum(k, r=r):
                            v = (r.get(k) or "").replace(",", "").strip()
                            try:
                                return float(v) if v else None
                            except ValueError:
                                return None

                        nav = fnum("nav")
                        if nav is None:
                            continue
                        offer, bid = fnum("offer"), fnum("bid")
                        rows[dt] = (nav, offer if offer is not None else nav,
                                    bid if bid is not None else nav)
            except OSError:
                continue
            if rows:
                series[fund] = {"dates": sorted(rows), "rows": rows}
    return series


def daily_nav(series, fund, date_iso, kind="nav"):
    """Daily price for fund on date_iso — the most recent published date
    <= target (funds don't strike on weekends/holidays). kind is
    nav|offer|bid; offer = subscription price, bid = redemption price.
    None when the fund has no series or no date <= target."""
    if not date_iso:
        return None
    ent = (series or {}).get(fund)
    if not ent:
        return None
    i = bisect.bisect_right(ent["dates"], date_iso) - 1
    if i < 0:
        return None
    return ent["rows"][ent["dates"][i]][{"nav": 0, "offer": 1,
                                       "bid": 2}[kind]]


def era_b_recon(snaps, cashflows, confirms, switches, orders=(),
                nav_series=None):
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

    # order-ack feed: every K PLUS / Wealth PLUS order emails an ack with
    # date+fund+amount (no units/NAV). Match each bank debit to its ack —
    # the ack's fund is authoritative; the STM channel label is not
    # (Wealth PLUS orders for non-WP funds debit via the 'K PLUS'
    # descriptor, and k-plus plan orders debit via 'Wealth Plus').
    buy_orders = [o for o in orders
                  if o.get("type") == "buy" and o.get("amount")
                  and order_fund(o)]

    def match_order(c):
        best = None
        for o in buy_orders:
            if abs(o["amount"] - c["amount"]) / max(c["amount"], 1) > 0.01:
                continue
            try:
                dd = abs((date.fromisoformat(o["date"]) -
                          date.fromisoformat(c["date"])).days)
            except (ValueError, TypeError):
                continue
            if dd <= 5 and (best is None or dd < best[0]):
                best = (dd, o)
        return best[1] if best else None

    # for each month, distribute outflows
    attribution = {}  # (fund, yyyymm) -> baht bought
    for c in outflows:
        yym = yyyymm(c["date"])
        o = match_order(c)
        if o is not None:
            f = order_fund(o)
            attribution[(f, yym)] = attribution.get((f, yym), 0) + c["amount"]
            c["fund_attr"], c["attr_via"] = f, "order-ack"
            c["order_date"], c["order_amount"] = o["date"], o["amount"]
            continue
        if c["channel"] == "wealth-plus":
            attribution[("K-WPBALANCED", yym)] = \
                attribution.get(("K-WPBALANCED", yym), 0) + c["amount"]
            c["fund_attr"], c["attr_via"] = "K-WPBALANCED", "channel"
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
            c["fund_attr"], c["attr_via"] = best, "growth"
        else:
            attribution[("?", yym)] = attribution.get(("?", yym), 0) + c["amount"]
            c["fund_attr"], c["attr_via"] = "?", "unmatched"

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
            # proceeds = units x redemption (bid) price at trade date;
            # cash lands ~settle_lag biz days later — walk back.
            tdate = add_biz_days(c["date"], -settle_lag(f, c["date"]))
            px = daily_nav(nav_series, f, tdate, "bid")
            nav = px if px is not None else (s["nav"] if s else None)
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
        # daily NAV when harvested: out-leg redeems at fund_out's bid on
        # settle_out, in-leg subscribes at fund_in's offer on settle_in —
        # near-exact vs month-statement NAV (~0.5%).
        px_o = daily_nav(nav_series, fo, settle_out, "bid")
        nav_o = px_o if px_o is not None else (so["nav"] if so else None)
        units_o = amt / nav_o if nav_o else None
        cost_o = so["cost"] if so else None
        cost_rel = units_o * cost_o if (units_o and cost_o) else None
        realized = amt - cost_rel if cost_rel is not None else None
        px_i = daily_nav(nav_series, fi, settle_in, "offer")
        nav_i = px_i if px_i is not None else (si["nav"] if si else None)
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


# ---------------------------------------------------- residual explanations
RESID_PAIR_MIN = 5000.0    # units — same bar as the straddle check
RESID_SINGLE_MIN = 2000.0  # units — below this is NAV-timing noise
RESID_TOL = 0.15           # est-units vs resid magnitude tolerance


def _next_ym(ym):
    y, m = int(ym[:4]), int(ym[4:]) + 1
    if m == 13:
        y, m = y + 1, 1
    return f"{y:04d}{m:02d}"


def _prev_ym(ym):
    return yyyymm_prev(ym)


def _last_biz_day(ym):
    y, m = int(ym[:4]), int(ym[4:])
    d = (date(y, 12, 31) if m == 12
         else date(y, m + 1, 1) - timedelta(days=1))
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _month_end_order(dstr):
    """Order in the last ~3 business days of its month: units strike at
    the next statement (the month-end snapshot predates settlement)."""
    return date.fromisoformat(dstr) >= date.fromisoformat(add_biz_days(
        _last_biz_day(yyyymm(dstr)).isoformat(), -2))


def _order_units(o, snaps, f, nav_series=None):
    """Estimated units for an order ack = amount / transaction price.

    With a daily NAV series this is the trade-date offer (buy) or bid
    (sell) — near-exact. Otherwise the statement NAV of the order
    month (trade-date NAV is not published; month NAV is the closest
    durable proxy — good to ~0.5%)."""
    kind = "bid" if o.get("type") == "sell" else "offer"
    px = daily_nav(nav_series, f, o.get("date") or "", kind)
    if px and o.get("amount"):
        return o["amount"] / px
    s = snap_at(snaps, f, yyyymm(o["date"]))
    nav = s["nav"] if s else None
    if not nav or not o.get("amount"):
        return None
    return o["amount"] / nav


def _straddle_months(o, f):
    """(unit_month, cash_month) for an order ack; None if same month.

    sell: units deducted ~trade month, cash pays at the fund's T+n
    settlement lag (weekend-only model — misses holidays; prefer the
    bank-credit legs from _straddle_legs when available). buy: cash
    debits ~order month, units strike order month unless it is a
    month-end order (then next month).
    """
    d = o.get("date")
    if not d or not o.get("amount"):
        return None
    ud = yyyymm(d)
    if o.get("type") == "sell":
        um, cm = ud, yyyymm(add_biz_days(d, settle_lag(f, d)))
    elif o.get("type") == "buy":
        um, cm = (_next_ym(ud) if _month_end_order(d) else ud), ud
    else:
        return None
    return (um, cm) if um != cm else None


def _straddle_legs(orders, inflows, snaps, nav_series=None):
    """Unit/cash month legs for orders that straddle a month boundary.

    Sell legs are matched to the actual bank redemption credit — the
    modeled T+n lag misses holidays (e.g. a 23-Dec WP redemption pays
    5-Jan, not the modeled late-Dec). Unmatched sells fall back to the
    modeled lag. Buy legs use the month-end order rule.
    """
    legs = []
    sells = [o for o in orders if o.get("type") == "sell"
             and order_fund(o) and o.get("date")]
    used = set()
    for c in sorted(inflows, key=lambda x: x["date"]):
        f = c.get("fund")
        if not f:
            continue
        best = None
        for i, o in enumerate(sells):
            if i in used or order_fund(o) != f:
                continue
            try:
                dd = (date.fromisoformat(c["date"]) -
                      date.fromisoformat(o["date"])).days
            except (ValueError, TypeError):
                continue
            if not (0 <= dd <= 25):
                continue
            amt_ok = bool(o.get("amount")) and \
                abs(o["amount"] - c["amount"]) / c["amount"] <= 0.03
            if o.get("amount") and not amt_ok:
                continue
            score = (dd, 0 if amt_ok else 1)
            if best is None or score < best[0]:
                best = (score, i, o)
        if best is None:
            continue
        _, i, o = best
        used.add(i)
        est = _order_units(dict(o, amount=c["amount"]), snaps, f,
                           nav_series)
        legs.append(dict(fund=f, date=o["date"], cash_date=c["date"],
                         amount=c["amount"], type="sell",
                         unit_month=yyyymm(o["date"]),
                         cash_month=yyyymm(c["date"]),
                         est_units=est, src="sell-ack+stm"))
    for i, o in enumerate(sells):
        if i in used:
            continue
        f = order_fund(o)
        sm = _straddle_months(o, f)
        if not sm:
            continue
        legs.append(dict(fund=f, date=o["date"], amount=o["amount"],
                         type="sell", unit_month=sm[0], cash_month=sm[1],
                         est_units=_order_units(o, snaps, f, nav_series),
                         src="sell-ack-model"))
    for o in orders:
        if o.get("type") != "buy" or not o.get("amount"):
            continue
        f = order_fund(o)
        if not f:
            continue
        sm = _straddle_months(o, f)
        if not sm:
            continue
        legs.append(dict(fund=f, date=o["date"], amount=o["amount"],
                         type="buy", unit_month=sm[0], cash_month=sm[1],
                         est_units=_order_units(o, snaps, f, nav_series),
                         src="buy-ack"))
    return legs


def explain_residuals(summary, orders, inflows, snaps, nav_series=None):
    """Annotate each monthly resid with order-ack evidence.

    Adjacent-month opposite-sign resid pairs are units/cash booked in
    different months; each pair is checked against K PLUS / Wealth PLUS
    order acks — 'verified' when the straddling orders' estimated units
    match the pair magnitude, 'no-order-evidence' when nothing explains
    it (the real residual gap). Single-month resids above the noise
    floor are checked against nearby same-fund orders.
    """
    legs = _straddle_legs(orders, inflows, snaps, nav_series)
    by_fund = defaultdict(list)
    for o in orders:
        f = order_fund(o)
        if (f and o.get("type") in ("buy", "sell") and o.get("amount")
                and o.get("date")):
            by_fund[f].append(o)

    notes = {}
    for f, rows in summary.items():
        rs = [r for r in rows if r.get("resid") is not None]
        paired = set()
        for a, b in zip(rs, rs[1:]):
            ra, rb = a["resid"], b["resid"]
            if ra is None or rb is None or ra * rb >= 0:
                continue
            if abs(ra) < RESID_PAIR_MIN or abs(rb) < RESID_PAIR_MIN:
                continue
            mag = (abs(ra) + abs(rb)) / 2
            cands = [l for l in legs
                     if l["fund"] == f
                     and {l["unit_month"], l["cash_month"]}
                     == {a["month"], b["month"]}]
            tot = sum(l["est_units"] or 0 for l in cands)
            if cands and abs(tot - mag) / mag <= RESID_TOL:
                verdict = "verified"
            elif cands:
                verdict = "partial"
            else:
                verdict = "no-order-evidence"
            notes.setdefault(f, []).append(dict(
                kind="pair", months=[a["month"], b["month"]],
                resid=[ra, rb], mag=mag, est_units=tot,
                verdict=verdict,
                orders=[dict(date=l["date"], type=l["type"],
                             amount=l["amount"], est_units=l["est_units"],
                             src=l["src"]) for l in cands]))
            paired.update((a["month"], b["month"]))
        for r in rs:
            resid = r.get("resid")
            if (resid is None or r["month"] in paired
                    or abs(resid) < RESID_SINGLE_MIN):
                continue
            cands = []
            for o in by_fund.get(f, []):
                if o["date"][:6] not in (r["month"], _prev_ym(r["month"]),
                                         _next_ym(r["month"])):
                    continue
                est = _order_units(o, snaps, f, nav_series)
                if est and abs(est - abs(resid)) / abs(resid) <= RESID_TOL:
                    cands.append((o, est))
            notes.setdefault(f, []).append(dict(
                kind="single", month=r["month"], resid=resid,
                verdict="explained" if cands else "unexplained",
                orders=[dict(date=o["date"], type=o["type"],
                             amount=o["amount"], est_units=e)
                        for o, e in cands]))
    return notes


# ------------------------------------------------------- settlement watch
# Card kasset-portfolio-settlement-watch: track role=order acks from
# order_date until settlement evidence lands, so the My-Funds page can
# show the "moving wait time" (money committed but not yet struck).
#
# Expected settle = order_date + the fund's KAsset T+n business-day lag
# (SETTLE_LAG / WP_FOF_LAG*, Thai holidays via add_biz_days) — the same
# convention the switch-leg model already uses and the recon report
# prints as 'settle <out> / <in>'. Empirical check below compares the
# modeled lag against observed order->bank-credit lags for sells.
#
# Evidence that flips an order to 'settled' (first match wins):
#   1. role=confirm with units+nav+amount in the window (wealth-plus /
#      kasikornasset confirm emails — buys & sells only; switches never
#      confirm by email)
#   2. STM redemption auto-credit for sells (bank-verified cash leg —
#      the truest settlement timestamp)
#   3. monthly ConsolidateStatement snap whose unit delta covers the
#      expected units (per fund+direction, grouped by candidate snap)
#
# Statuses: pending (today <= expected_settle, no evidence yet),
# settled (evidence found), awaiting_evidence (past expected settle —
# money presumed moved, confirmation pending; normal for weeks because
# statement snaps publish monthly and the weekly trade harvest is the
# only email refresh).
SETTLE_EVIDENCE_DAYS = 45     # calendar-day window to hunt evidence
CONFIRM_AMOUNT_TOL = 0.02
STM_AMOUNT_TOL = 0.03
ERA_B_WATCH_FROM = "2024-01-01"


def biz_days_between(d1, d2):
    """Business days in (d1, d2] — inverse of add_biz_days."""
    a = date.fromisoformat(d1)
    b = date.fromisoformat(d2)
    if b <= a:
        return 0
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in THAI_HOLIDAYS:
            n += 1
    return n


def _leg_units(amount, fund, strike_date, kind, snaps, nav_series):
    """Estimated units for one settlement leg = amount / strike price.

    Strike = offer for subscriptions (buy / switch-in), bid for
    redemptions (sell / switch-out), read off the daily NAV series at
    the modeled settle date (units are struck T+n); falls back to the
    statement NAV of that month, then the order-month statement NAV.
    """
    if not amount or not fund or not strike_date:
        return None
    px = daily_nav(nav_series, fund, strike_date, kind)
    if px:
        return amount / px
    s = snap_at(snaps, fund, yyyymm(strike_date)) or \
        snap_at(snaps, fund, yyyymm_prev(yyyymm(strike_date)))
    nav = s["nav"] if s else None
    return amount / nav if nav else None


def _confirm_match(o, fund, side_types, confirms, used, window_days=25):
    """First unused confirm matching fund+side+window(+amount)."""
    d0 = o.get("date")
    if not d0:
        return None
    end = (date.fromisoformat(d0) + timedelta(days=window_days)
           ).isoformat()
    best = None
    for i, c in enumerate(confirms):
        if i in used:
            continue
        cd = c.get("date") or ""
        if cd < d0 or cd > end:
            continue
        if norm_fund(c.get("fund")) != fund:
            continue
        if SIDE.get(c.get("type")) not in side_types:
            continue
        if o.get("amount") and c.get("amount") and \
                abs(c["amount"] - o["amount"]) / o["amount"] \
                > CONFIRM_AMOUNT_TOL:
            continue
        if best is None or cd < best[1].get("date", ""):
            best = (i, c)
    if best:
        used.add(best[0])
        return best[1]
    return None


def settlement_watch(orders, confirms, snaps, inflows, nav_series,
                     today=None):
    """Pending-settlement tracker over era-B order acks.

    Returns (records, stats): records = per-order dicts sorted by
    expected settle; stats = lag-distribution summary for the report.
    """
    today = today or date.today().isoformat()
    BUY_CONF = {"buy", "purchase", "subscription"}
    SELL_CONF = {"sell", "redemption", "auto_redeem"}

    tracked = []
    for o in orders:
        t = o.get("type")
        d0 = o.get("date") or ""
        if t not in ("buy", "sell", "switch") or d0 < ERA_B_WATCH_FROM:
            continue
        amt = o.get("amount")
        amount_est = False
        if t == "switch":
            fo = norm_fund(o.get("fund_out") or "")
            fi = norm_fund(o.get("fund_in") or "")
            if not fo or not fi:
                continue
            # Thai K PLUS switch acks state out-leg units but no baht
            # amount — estimate amount = units x order-date out-leg
            # bid so the in-leg unit estimate still works
            if amt is None and o.get("units"):
                px = daily_nav(nav_series, fo, d0, "bid")
                if px:
                    amt = o["units"] * px
                    amount_est = True
            so = add_biz_days(d0, settle_lag(fo, d0))
            si = add_biz_days(d0, settle_lag(fi, d0))
            legs = [dict(fund=fo, sign=-1, kind="bid", settle=so,
                         unit_month=yyyymm(so), est_units=None),
                    dict(fund=fi, sign=+1, kind="offer", settle=si,
                         unit_month=yyyymm(si), est_units=None)]
            expected, frm, to = max(so, si), fo, fi
        else:
            f = order_fund(o)
            if not f:
                continue
            es = add_biz_days(d0, settle_lag(f, d0))
            # statement month the leg's units appear in: buys strike
            # the order month unless it's a month-end order (units
            # land next month — see _straddle_months); sells deduct
            # ~trade month. Settlement-watch uses the stricter
            # last-biz-day rule — empirically only true month-end
            # orders straddle (2024-10-29, two biz days out, struck
            # the October snap).
            um = (_next_ym(yyyymm(d0))
                  if t == "buy" and date.fromisoformat(d0)
                  == _last_biz_day(yyyymm(d0)) else yyyymm(d0))
            legs = [dict(fund=f,
                         sign=1 if t == "buy" else -1,
                         kind="offer" if t == "buy" else "bid",
                         settle=es, unit_month=um, est_units=None)]
            expected = es
            frm, to = ("bank", f) if t == "buy" else (f, "bank")
        for leg in legs:
            leg["est_units"] = _leg_units(
                amt, leg["fund"], leg["settle"], leg["kind"],
                snaps, nav_series)
        # a switch ack's units field IS the out-leg fill quantity —
        # exact, better than any NAV estimate
        if t == "switch" and o.get("units"):
            legs[0]["est_units"] = o["units"]
        tracked.append(dict(
            order=o, type=t, amount=amt, amount_est=amount_est, legs=legs,
            expected=expected, from_fund=frm, to_fund=to,
            src_id=o.get("src_id"), txn_no=o.get("txn_no"),
            evidence=None, settled_date=None, settle_nav=None,
            used_confirm=False))

    used_conf = set()

    # ---- pass 1: confirm-email evidence (buys, sells, switch pairs)
    for tr in tracked:
        o, t = tr["order"], tr["type"]
        if t in ("buy", "sell"):
            f = tr["legs"][0]["fund"]
            cm = _confirm_match(o, f, BUY_CONF if t == "buy" else SELL_CONF,
                                confirms, used_conf)
            if cm:
                tr["evidence"] = "confirm"
                tr["settled_date"] = cm["date"]
                tr["settle_nav"] = cm.get("nav")
                tr["settle_units"] = cm.get("units")
                tr["used_confirm"] = True
        else:  # switch — era-A style confirm pairs (rare in era B)
            fo, fi = tr["from_fund"], tr["to_fund"]
            co = _confirm_match(o, fo, {"switch_out"}, confirms, used_conf,
                                window_days=40)
            ci = _confirm_match(o, fi, {"switch_in"}, confirms, used_conf,
                                window_days=40)
            if co and ci:
                tr["evidence"] = "confirm-pair"
                tr["settled_date"] = max(co["date"], ci["date"])
                tr["settle_nav"] = ci.get("nav") or co.get("nav")
                tr["settle_units"] = ci.get("units")
                tr["used_confirm"] = True
            elif co or ci:
                # single leg confirmed — keep hunting the other leg via
                # statements; remember the partial evidence
                tr["partial_confirm"] = co or ci

    # ---- pass 2: STM redemption credits for sells
    credits = sorted((c for c in inflows if c.get("dir") == "in"
                      and c.get("fund") and c.get("amount")),
                     key=lambda c: c["date"])
    for tr in tracked:
        if tr["type"] != "sell" or tr["evidence"]:
            continue
        o = tr["order"]
        f = tr["legs"][0]["fund"]
        d0 = o["date"]
        end = (date.fromisoformat(d0)
               + timedelta(days=SETTLE_EVIDENCE_DAYS)).isoformat()
        for c in credits:
            if not (d0 <= c["date"] <= end):
                continue
            if c["fund"] != f:
                continue
            if o.get("amount") and abs(c["amount"] - o["amount"]) \
                    / max(o["amount"], 1) > STM_AMOUNT_TOL:
                continue
            tr["evidence"] = ("confirm+bank-credit"
                              if tr.get("used_confirm") else "bank-credit")
            # cash credit date = true settlement; prefer confirm nav/units
            if not tr.get("used_confirm"):
                tr["settled_date"] = c["date"]
                px = daily_nav(nav_series, f,
                               tr["expected"], "bid")
                tr["settle_nav"] = px
            else:
                tr["settled_date"] = max(tr["settled_date"], c["date"])
            break

    # upgrade estimated leg units to actuals where evidence carried
    # them (confirm units), so the statement net-delta check compares
    # against real fills rather than NAV estimates
    for tr in tracked:
        if not tr.get("settle_units"):
            continue
        if tr["type"] == "switch":
            for leg in tr["legs"]:
                if leg["sign"] > 0:
                    leg["est_units"] = tr["settle_units"]
        elif len(tr["legs"]) == 1:
            tr["legs"][0]["est_units"] = tr["settle_units"]

    # ---- pass 3: monthly statement net unit deltas.
    #
    # For each (fund, unit_month) the legs' signed estimated units are
    # the expected net dUnits of that statement month — resolved legs
    # (confirm/credit) count too, their units are inside the delta.
    # When |observed du - expected net| is within tolerance the month's
    # flows are fully explained, so every still-unresolved leg in the
    # group flips to settled. This nets out same-month offsetting
    # flows (e.g. WPB Oct-2025: +140k switch-in vs -103k redemption
    # -> du ~ +37k) that a per-sign check can't see. Limits: the
    # first snap per fund has no baseline, and months with unmodeled
    # flows (auto-subscriptions, distributions) won't match — those
    # stay awaiting_evidence, which is the honest answer.
    SETTLE_NET_TOL = 0.30
    SETTLE_NET_FLOOR = 2000.0   # units — RESID_SINGLE_MIN noise floor
    legs_by_fm = defaultdict(list)   # (fund, unit_month) -> [(leg,tr)]
    for tr in tracked:
        for leg in tr["legs"]:
            if leg["est_units"]:
                legs_by_fm[(leg["fund"], leg["unit_month"])].append(
                    (leg, tr))
    for (f, ym), items in sorted(legs_by_fm.items()):
        ds = sorted((snaps.get(f) or {}).keys())
        cand = [d for d in ds if d[:6] >= ym]
        if not cand:
            continue
        sd = cand[0]
        i = ds.index(sd)
        if i == 0:
            continue                      # first snap: no baseline
        du = snaps[f][sd]["units"] - snaps[f][ds[i - 1]]["units"]
        exp_net = sum(l["sign"] * l["est_units"] for l, _ in items)
        if abs(du - exp_net) > max(SETTLE_NET_TOL * abs(exp_net),
                                   SETTLE_NET_FLOOR):
            continue
        sd_iso = f"{sd[:4]}-{sd[4:6]}-{sd[6:]}"
        nav_sd = snaps[f][sd]["nav"]
        for leg, tr in items:
            if tr["evidence"]:
                continue
            if tr["type"] == "switch":
                # a switch settles when its IN-leg lands; the
                # out-leg's snap is recorded as partial evidence
                tr.setdefault("leg_evidence", []).append(
                    dict(fund=leg["fund"], snap=sd, du=du))
                if leg["sign"] > 0:
                    tr["evidence"] = "statement"
                    tr["settled_date"] = sd_iso
                    tr["settle_nav"] = nav_sd
                    tr["settle_units"] = leg["est_units"]
            else:
                tr["evidence"] = "statement"
                tr["settled_date"] = sd_iso
                tr["settle_nav"] = nav_sd
                tr["settle_units"] = leg["est_units"]

    # ---- finalize records
    records = []
    for tr in tracked:
        o = tr["order"]
        if tr["evidence"]:
            status = "settled"
        elif today <= tr["expected"]:
            status = "pending"
        else:
            status = "awaiting_evidence"
        in_leg = next((l for l in tr["legs"] if l["sign"] > 0),
                      tr["legs"][0])
        rec = dict(
            order_date=o["date"], type=tr["type"],
            from_fund=tr["from_fund"], to_fund=tr["to_fund"],
            fund=in_leg["fund"], amount_thb=tr["amount"],
            amount_est=tr.get("amount_est") or False,
            est_units=(round(in_leg["est_units"], 2)
                       if in_leg["est_units"] else None),
            expected_settle=tr["expected"],
            status=status,
            settled_date=tr["settled_date"],
            settle_nav=tr["settle_nav"],
            evidence=tr["evidence"],
            src_id=tr["src_id"], txn_no=tr["txn_no"])
        if tr["type"] == "switch":
            rec["settle_out"] = tr["legs"][0]["settle"]
            rec["settle_in"] = tr["legs"][1]["settle"]
        try:
            rec["days_remaining"] = (biz_days_between(today,
                                                      tr["expected"])
                                     if tr["expected"] >= today else
                                     -biz_days_between(tr["expected"],
                                                       today))
        except (ValueError, TypeError):
            rec["days_remaining"] = None
        records.append(rec)

    records.sort(key=lambda r: (r["expected_settle"], r["order_date"]))

    # ---- lag stats: modeled T+n vs observed order->bank-credit lag
    # for sells resolved by bank credit (the only daily-resolution
    # settlement timestamp in the data).
    lag_obs = []
    for tr in tracked:
        if tr["type"] == "sell" and tr["evidence"] in (
                "bank-credit", "confirm+bank-credit") \
                and tr["settled_date"]:
            f = tr["legs"][0]["fund"]
            modeled = settle_lag(f, tr["order"]["date"])
            try:
                obs = biz_days_between(tr["order"]["date"],
                                       tr["settled_date"])
            except (ValueError, TypeError):
                continue
            lag_obs.append(dict(
                order_date=tr["order"]["date"], fund=f,
                amount=tr["amount"], modeled=modeled, observed=obs,
                credit_date=tr["settled_date"]))
    stats = dict(
        n_tracked=len(records),
        n_pending=sum(1 for r in records if r["status"] == "pending"),
        n_awaiting=sum(1 for r in records
                       if r["status"] == "awaiting_evidence"),
        n_settled=sum(1 for r in records if r["status"] == "settled"),
        in_transit_thb=round(sum(r["amount_thb"] or 0 for r in records
                                 if r["status"] == "pending"), 2),
        sell_credit_lags=lag_obs)
    return records, stats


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
    orders = load_orders()
    nav_series = load_nav_series()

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
        snaps, cashflows, confirms, switches, orders,
        nav_series=nav_series)
    resid_notes = explain_residuals(summB, orders, inflows, snaps,
                                    nav_series=nav_series)

    # settlement watch — pending in-transit orders (card
    # kasset-portfolio-settlement-watch)
    pending_settlements, settle_stats = settlement_watch(
        orders, confirms, snaps, inflows, nav_series)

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

    # daily marks: latest published NAV per fund -> near-real-time
    # value/unrealized vs the month-end statement figures
    mark = {}
    for f in FUND_ORDER:
        ent = (nav_series or {}).get(f)
        last = latest_pos(f)
        if not ent or not ent["dates"] or last is None:
            continue
        d = ent["dates"][-1]
        nav_d = ent["rows"][d][0]
        mark[f] = dict(
            date=d, nav=round(nav_d, 4),
            value=round(last["units"] * nav_d, 2),
            unrealized=round(last["units"] * (nav_d - last["cost"]), 2))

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
                fund=(None if c.get("fund_attr") in (None, "?")
                      else c.get("fund_attr")),
                attr_via=c.get("attr_via"), src="stm-debit"),
                ensure_ascii=False) + "\n")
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
    p("-- subscription payments (bank-verified, fund via order ack) --")
    tot_out = 0.0
    for c in outflows:
        tot_out += c["amount"]
        fa = c.get("fund_attr")
        tag = f" ->{fa}" if fa and fa != "?" else ""
        p(f"  {c['date']} {c['channel']:12s} {c['amount']:>12,.2f} "
          f"ref={c.get('ref') or '-'} acct={c.get('acct')}{tag}")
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
    p("-- residual explanations (order-ack verified) --")
    p("  resid = statement dUnits minus flows implied by bank cash +")
    p("  switches (units). Opposite-sign adjacent-month pairs = units")
    p("  and cash booked in different months; each is checked against")
    p("  K PLUS / Wealth PLUS order acks (date+fund+amount — no")
    p("  units/NAV). 'verified' = straddling orders' estimated units")
    p("  match the pair; 'no-order-evidence' = genuinely unexplained.")
    n_verified = n_partial = n_noev = n_single = 0
    for f in FUND_ORDER:
        for n in resid_notes.get(f, []):
            if n["kind"] == "pair":
                v = n["verdict"].upper()
                if n["verdict"] == "verified":
                    n_verified += 1
                elif n["verdict"] == "partial":
                    n_partial += 1
                else:
                    n_noev += 1
                p(f"  {f} {n['months'][0]}<->{n['months'][1]}: "
                  f"resid {n['resid'][0]:+,.0f}/{n['resid'][1]:+,.0f}u "
                  f"~{n['mag']:,.0f}u vs orders ~{n['est_units']:,.0f}u"
                  f" — {v}")
            else:
                n_single += 1
                p(f"  {f} {n['month']}: resid {n['resid']:+,.0f}u — "
                  f"{n['verdict'].upper()}")
            for o in n.get("orders", []):
                p(f"      {o['date']} {o['type']:4s} "
                  f"฿{o['amount']:>12,.2f} ~{o['est_units']:>10,.0f}u "
                  f"[{o.get('src', '')}]")
    p(f"  pairs: {n_verified} verified, {n_partial} partial, "
      f"{n_noev} no-order-evidence; singles flagged: {n_single}")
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
    if mark:
        p("")
        p("-- daily mark (latest published NAV — kasset-nav harvest) --")
        p("  statement figures above are month-end; marks revalue the")
        p("  same units/cost at the newest daily NAV.")
        tmv = tmu = 0.0
        for f in FUND_ORDER:
            m = mark.get(f)
            if not m:
                continue
            tmv += m["value"]
            tmu += m["unrealized"]
            p(f"  {f:15s} {m['date']} nav={m['nav']:>8.4f} "
              f"value={m['value']:>14,.2f} unrealized={m['unrealized']:>12,.2f}")
        p(f"  {'TOTAL':15s} {'':10s} {'':>9s} {tmv:>14,.2f} "
          f"{tmu:>12,.2f}")

    # ---- settlement watch
    p("")
    p("-- settlement watch (order -> settle tracker) --")
    p("  role=order acks tracked from order_date; expected settle =")
    p("  order + fund T+n business days (Thai holidays). Flips to")
    p("  'settled' on confirm email / STM redemption credit /")
    p("  statement unit delta. 'awaiting_evidence' = past expected")
    p("  settle with no confirmation yet — normal for weeks: the")
    p("  Dec statement publishes ~Jan and trade mail harvests")
    p("  weekly. Backfill: every settled row's [order_date ->")
    p("  settled_date] window is one the tracker would have flagged.")
    p(f"  tracked={settle_stats['n_tracked']} "
      f"pending={settle_stats['n_pending']} "
      f"awaiting={settle_stats['n_awaiting']} "
      f"settled={settle_stats['n_settled']} "
      f"in-transit=฿{settle_stats['in_transit_thb']:,.0f}")
    p(f"  {'order':10s} {'type':6s} {'route':24s} {'amount':>12s} "
      f"{'expected':10s} {'left':>4s} {'status':17s} {'settled':10s} "
      f"{'evidence':18s} fund")
    for r in pending_settlements:
        amt = (f"{r['amount_thb']:>12,.0f}"
               if r["amount_thb"] is not None else " " * 12)
        route = f"{r['from_fund']}→{r['to_fund']}"
        left = (f"{r['days_remaining']:+d}"
                if r["days_remaining"] is not None else "  ?")
        p(f"  {r['order_date']:10s} {r['type']:6s} {route:24s} {amt} "
          f"{r['expected_settle']:10s} {left:>4s} {r['status']:17s} "
          f"{r['settled_date'] or '-':10s} {r['evidence'] or '-':18s} "
          f"{r['fund']}")
    lags = settle_stats["sell_credit_lags"]
    if lags:
        p("")
        p("  observed sell cash lag (order -> STM credit, business")
        p("  days) vs modeled T+n — validates SETTLE_LAG/holidays:")
        for l in lags:
            p(f"    {l['order_date']} {l['fund']:15s} "
              f"฿{l['amount'] or 0:>12,.0f} model T+{l['modeled']} "
              f"observed T+{l['observed']} credit {l['credit_date']}")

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
            resid_explanations={
                f: [dict(kind=n["kind"],
                         months=n.get("months") or [n.get("month")],
                         resid=n.get("resid"),
                         verdict=n["verdict"],
                         est_units=round(n.get("est_units", 0), 1),
                         orders=[dict(date=o["date"], type=o["type"],
                                      amount=o["amount"])
                                 for o in n.get("orders", [])])
                    for n in resid_notes.get(f, [])]
                for f in FUND_ORDER if resid_notes.get(f)},
            as_of=latest_b_month,
            latest=era_b_latest,
            exited=era_b_exited,
            mark=mark),
        pending_settlements=pending_settlements,
        settlement_stats=dict(
            rule="expected_settle = order_date + fund T+n business "
                 "days (Thai holidays); SETTLE_LAG per fund, Wealth "
                 "PLUS FOF T+6->T+5 for orders from 2026-10-01",
            statuses="pending = within settle window; settled = "
                     "evidence found (confirm/bank-credit/statement); "
                     "awaiting_evidence = past expected settle, "
                     "confirmation pending",
            **{k: v for k, v in settle_stats.items()
               if k != "sell_credit_lags"},
            sell_credit_lags=settle_stats["sell_credit_lags"]),
        inputs=dict(trades_a=str(TRADES[0]), trades_b=str(TRADES[1]),
                    snaps=str(ERA_A_SNAPS), db=str(DB),
                    db_present=DB.exists(),
                    nav_series=sorted(nav_series)),
    ), ensure_ascii=False, indent=1) + "\n")

    print(f"wrote {LEDGER_OUT}, {REPORT} and {SUMMARY}")
    print(f"eraA realized total: {tot_real:,.2f}")
    print(f"eraB redemption proceeds: {tot_in:,.2f} realized~{tot_real_b:,.2f}")
    print(f"eraB subscriptions paid: {tot_out:,.2f}")


if __name__ == "__main__":
    main()
