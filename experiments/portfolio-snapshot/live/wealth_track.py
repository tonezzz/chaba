#!/usr/bin/env python3
"""Wealth tracker — monthly net-worth history + missing-asset audit
(card OPS-3604, Tony 2026-12-29).

Builds ~/bank-harvest/wealth_history.jsonl — one record per month-end —
from every local source, then emits a monthly report (board-api /report
CMS page + Telegram digest) and an audit section that flags what is
MISSING: statement coverage gaps, accounts with flows but no balances,
unexplained third-party credits, stale balances, counterparty totals.

Collectors (all read-only, all degrade to flags never crashes):

  cash       txns.db `balance` column — last balance <= month-end per
             (bank, account). Real statement balances where they exist
             (Kasikorn 2008+, KKP 2023-24, SET cash acct 2014-21);
             manual_accounts.json overlays flow-only banks (TTB).
  funds      kasset_ledger.jsonl unit history x kasset-nav/<FUND>.csv
             daily NAV -> month-end value per fund (era-B funds only:
             K-FIXED-A, K-FIXEDPRO, K-TREASURY, K-WPBALANCED).
  gold       ylg_ledger.jsonl BG position x GC futures USD/oz
             (gold-eval/data/gc_f_daily_vol.csv) x USDTHB
             (thb_x_1h.csv; pre-coverage months flagged fx_est).
  securities gdrive:bank-statements/thanachart-sec/*M007* monthly
             statements — "รวม / Total" market value + cash C/F per
             account-month (latest file wins).
  property   ~/bank-harvest/wealth_manual.json — Tony-edited line items
             (Bangna View units, land, receivables). Value null =
             tracked-but-unpriced, counted in coverage not totals.

Usage:
  wealth_track.py                 # snapshot current month + audit -> report
  wealth_track.py --backfill      # rebuild all history, no report
  wealth_track.py --month 2025-08 # one month only
  wealth_track.py --audit-only    # print audit, no writes
"""
import csv
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BANK = Path(os.environ.get("BANK_HARVEST_DIR", Path.home() / "bank-harvest"))
TXNS_DB = BANK / "txns.db"
LEDGER = BANK / "kasset_ledger.jsonl"
NAV_DIR = BANK / "kasset-nav"
HISTORY = BANK / "wealth_history.jsonl"
MANUAL = BANK / "wealth_manual.json"
GOLD_DIR = Path(os.environ.get(
    "GOLD_EVAL_DIR", Path.home() / "gold-eval"))
YLG_LEDGER = GOLD_DIR / "ylg_ledger.jsonl"
GC_F = GOLD_DIR / "data" / "gc_f_daily_vol.csv"
THB_X = GOLD_DIR / "data" / "thb_x_1h.csv"
TNS_DIR = Path.home() / "GoogleDrive" / "bank-statements" / "thanachart-sec"
CASH_SUMMARY = BANK / "cash_summary.json"
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000")
STATE = BANK / "wealth_track_state.json"

SELF_RE = re.compile(r"CHIRAWAT|KOEICHAI|KEAYC|KEICHA|จิรวัฒน์|เกยชัย",
                     re.IGNORECASE)
# own fund redemptions land as credits from X-refs / กองทุน names
FUND_RE = re.compile(r"กองทุน|K-FIXED|K-TREASURY|WPBALANCED|K-MONEY|"
                     r"K-GOLD|K-OIL", re.IGNORECASE)
# counterparties Tony has already identified — audit lists NEW names only
KNOWN_COUNTERPARTIES = {
    "worapat", "bangna view", "พงศกร", "karkk", "bbl", " own",
}
BIG_CREDIT = 50000.0
STALE_DAYS = 120


# ------------------------------------------------------------------ utils
def months_between(d1, d2):
    """'YYYY-MM' list from d1's month through d2's month inclusive."""
    y, m = int(d1[:4]), int(d1[5:7])
    ey, em = int(d2[:4]), int(d2[5:7])
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def month_end(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    if m == 12:
        return date(y, 12, 31)
    return date(y, m + 1, 1) - timedelta(days=1)


def _j(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def _num(s):
    try:
        return float(str(s).replace(",", ""))
    except Exception:
        return None


# ------------------------------------------------------------------ cash
def cash_monthly():
    """{ym: {bank: {acct: {balance, as_of}}}} from txns.db balances."""
    if not TXNS_DB.exists():
        return {}, ["txns.db missing"]
    con = sqlite3.connect(TXNS_DB)
    rows = con.execute(
        "SELECT bank, account, posted_date, balance FROM txns "
        "WHERE balance IS NOT NULL ORDER BY posted_date").fetchall()
    con.close()
    # per account: sorted (date, balance); binary-search month ends
    per = {}
    for bank, acct, pd_, bal in rows:
        per.setdefault((bank, acct or "?"), []).append((pd_, bal))
    all_months = sorted({pd_[:7] for _, _, pd_, _ in rows})
    out = {}
    for ym in all_months:
        end = month_end(ym).isoformat()
        snap = {}
        for (bank, acct), series in per.items():
            # last balance on/before month end
            bal = None
            as_of = None
            for d, b in reversed(series):
                if d <= end:
                    bal, as_of = b, d
                    break
            if bal is not None:
                snap.setdefault(bank, {})[acct] = {
                    "balance": round(bal, 2), "as_of": as_of}
        if snap:
            out[ym] = snap
    return out, []


# ----------------------------------------------------------------- funds
KASIKORN_DIR = Path.home() / "GoogleDrive" / "bank-statements" / "kasikorn"


def _nav_series():
    """{fund: [(date, nav)]} from kasset-nav CSVs."""
    per = {}
    if not NAV_DIR.is_dir():
        return per
    for csvf in NAV_DIR.glob("*.csv"):
        pts = []
        for row in csv.DictReader(open(csvf)):
            try:
                pts.append((row["date"], float(row["nav"])))
            except Exception:
                continue
        if pts:
            per[csvf.stem] = sorted(pts)
    return per
FUND_ROW = re.compile(
    r"^\s*(KBANK-[x\d]+)\s+(K-[A-Z0-9-]+(?:PRO)?)\s+"
    r"([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+"
    r"(\d{2}/\d{2}/\d{4})\s+([\d,]+\.\d+)")


def funds_from_consolidated(months):
    """{ym: {fund: {units, nav, value_thb, nav_as_of}}} parsed from the
    monthly K-ConsolidatedStatement PDFs (fund table: Outstanding Units,
    Average Cost, NAV, NAV date, Outstanding Value)."""
    out = {}
    flags = []
    if not KASIKORN_DIR.is_dir():
        return out, ["kasikorn statements dir missing"]
    want = set(months)
    files = sorted(KASIKORN_DIR.glob("*ConsolidateStatement_*.pdf"))
    for f in files:
        m = re.search(r"_(\d{4})(\d{2})(\d{2})\.pdf$", f.name)
        if not m:
            continue
        ym = f"{m.group(1)}-{m.group(2)}"
        if ym not in want:
            continue
        txt = _pdftotext(f)
        if txt is None:
            flags.append(f"{f.name}: pdftotext failed")
            continue
        snap = {}
        for line in txt.splitlines():
            fm = FUND_ROW.match(line)
            if not fm:
                continue
            acct, fund, units, cost, nav, nav_date, value = fm.groups()
            snap[fund] = {
                "units": _num(units), "avg_cost": _num(cost),
                "nav": _num(nav), "nav_as_of": nav_date,
                "value_thb": _num(value)}
        if snap:
            out[ym] = snap
    return out, flags


def funds_monthly(months):
    """Consolidated statements primary; for months after the newest
    statement, mark kasset_summary's latest units at that month's NAV
    (flagged est — units are current, not historical)."""
    out, flags = funds_from_consolidated(months)
    covered = set(out)
    latest_stmt_ym = max(covered) if covered else None
    ks = _j(BANK / "kasset_summary.json") or {}
    cur_units = {}
    for f, d in ((ks.get("era_b") or {}).get("latest") or {}).items():
        if d.get("units") is not None:
            cur_units[f] = d["units"]
    navs = _nav_series()
    for fund, u in cur_units.items():
        nav_pts = navs.get(fund)
        if not nav_pts:
            continue
        for ym in months:
            if ym in covered or (latest_stmt_ym and ym <= latest_stmt_ym):
                continue
            end = month_end(ym).isoformat()
            nav = nav_d = None
            for d, n in reversed(nav_pts):
                if d <= end:
                    nav, nav_d = n, d
                    break
            if nav is None:
                continue
            out.setdefault(ym, {})[fund] = {
                "units": round(u, 4), "nav": nav, "nav_as_of": nav_d,
                "value_thb": round(u * nav, 2), "est": True}
    return out, flags


# ------------------------------------------------------------------ gold
def _gold_fx_daily():
    """{date: usdthb} resampled from thb_x_1h.csv (last close per day)."""
    fx = {}
    if not THB_X.exists():
        return fx
    for row in csv.DictReader(open(THB_X)):
        try:
            d = datetime.fromtimestamp(int(row["ts"]), timezone.utc).date().isoformat()
            fx[d] = float(row["close"])
        except Exception:
            continue
    return fx


def _gold_usd_oz():
    px = []
    if GC_F.exists():
        for row in csv.DictReader(open(GC_F)):
            try:
                px.append((row["date"], float(row["close"])))
            except Exception:
                continue
    return sorted(px)


def gold_monthly(months):
    """{ym: {bg, price_thb_per_bg, value_thb, fx_est}} from ylg_ledger."""
    if not YLG_LEDGER.exists():
        return {}, ["ylg_ledger.jsonl missing"]
    ev = []
    for line in open(YLG_LEDGER, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get("side") in ("buy", "sell") and d.get("bg"):
            ev.append((d.get("date", ""),
                       float(d["bg"]) * (1 if d["side"] == "buy" else -1)))
    ev.sort()
    px = _gold_usd_oz()
    fx = _gold_fx_daily()
    fx_days = sorted(fx)
    out = {}
    flags = []
    # 1 BG (baht) = 15.244 g = 0.4901 oz; YLG trades ~3.5% under
    # GC-futures-equivalent (watch_state XAU-THB vs spot check)
    OZ_PER_BG = 15.244 / 31.1035
    YLG_VS_SPOT = 0.965
    for ym in months:
        end = month_end(ym).isoformat()
        bg = sum(b for d, b in ev if d <= end)
        if bg <= 0:
            continue
        # gold USD/oz: last GC futures close <= end
        usd_oz = None
        for d, p in reversed(px):
            if d <= end:
                usd_oz = p
                break
        if usd_oz is None:
            continue
        # USDTHB: last fx day <= end, else flat estimate
        fx_est = False
        rate = None
        for d in reversed(fx_days):
            if d <= end:
                rate = fx[d]
                break
        if rate is None:
            rate, fx_est = 33.8, True
        per_bg = usd_oz * OZ_PER_BG * rate * YLG_VS_SPOT
        out[ym] = {"bg": round(bg, 2),
                   "usd_oz": usd_oz, "usdthb": round(rate, 2),
                   "fx_est": fx_est,
                   "price_thb_per_bg": round(per_bg, 0),
                   "value_thb": round(bg * per_bg, 0)}
    if fx_est:
        flags.append("gold USDTHB estimated 33.8 for months before "
                     "thb_x coverage (~2026-05)")
    return out, flags


# ------------------------------------------------------------ securities
def securities_monthly(months):
    """{ym: {acct: {market_value, cash, source_file}}} from TNS M007s.
    Each PDF covers both sub-accounts (01-203979-0/-1) as repeated
    sections — split on the account header and parse each chunk."""
    out = {}
    flags = []
    if not TNS_DIR.is_dir():
        return out, ["thanachart-sec dir missing"]
    want = set(months)
    files = sorted(TNS_DIR.glob("*TNS_M007_*.pdf"))
    for f in files:
        m = re.search(r"TNS_M007_(\d{4})(\d{2})\d{2}", f.name)
        if not m:
            continue
        ym = f"{m.group(1)}-{m.group(2)}"
        if ym not in want:
            continue
        txt = _pdftotext(f)
        if txt is None:
            flags.append(f"{f.name}: pdftotext failed")
            continue
        # split into per-account chunks at each 'เลขที่บัญชี' header
        chunks = re.split(r"(?=เลขที่บัญชี)", txt)
        for ch in chunks:
            am = re.search(r"01-203979-(\d)", ch)
            if not am:
                continue
            acct = "01-203979-" + am.group(1)
            mv = re.search(r"รวม\s*/\s*Total\s+([\d,]+\.\d+)", ch)
            cm = re.search(r"ยอดเงินยกไป\s+([\d,]+\.\d+)", ch)
            rec = {
                "market_value": _num(mv.group(1)) if mv else None,
                "cash": _num(cm.group(1)) if cm else None,
                "file": f.name}
            prev = out.get(ym, {}).get(acct)
            # prefer the chunk with a nonzero market value on ties
            if prev is None or (
                    (rec["market_value"] or 0)
                    >= (prev["market_value"] or 0)):
                out.setdefault(ym, {})[acct] = rec
    return out, flags


def _pdftotext(path):
    r = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                       capture_output=True, text=True, timeout=60)
    return r.stdout if r.returncode == 0 and r.stdout.strip() else None


# --------------------------------------------------------------- property
def property_monthly():
    """Manual line items -> {ym: {label: {value_thb, priced}}} (flat)."""
    man = _j(MANUAL, {}) or {}
    items = man.get("items") or []
    out = {}
    for it in items:
        ym_key = it.get("from") or "0000-01"
        val = it.get("value_thb")
        out.setdefault(ym_key, {})[it.get("label", "?")] = {
            "value_thb": val, "priced": val is not None,
            "as_of": it.get("as_of"), "note": it.get("note", "")}
    return out, [f"{len(items)} manual property item(s)"]


# ------------------------------------------------------------- assemble
def build_history(months=None, upto=None):
    """Return {ym: record} for every month with any data."""
    cash, fl1 = cash_monthly()
    all_cash_months = sorted(cash)
    if months is None:
        months = all_cash_months
    if upto:
        months = [m for m in months if m <= upto]
    funds, fl2 = funds_monthly(months)
    gold, fl3 = gold_monthly(months)
    secs, fl4 = securities_monthly(months)
    prop, fl5 = property_monthly()
    recs = {}
    flags = fl1 + fl2 + fl3 + fl4 + fl5
    for ym in months:
        c = cash.get(ym, {})
        cash_total = sum(a["balance"] for bank in c.values()
                         for a in bank.values())
        f_total = sum(d["value_thb"] for d in funds.get(ym, {}).values())
        g = gold.get(ym, {})
        s_total = sum((a.get("market_value") or 0) + (a.get("cash") or 0)
                      for a in secs.get(ym, {}).values())
        p_items = prop.get(ym, {}) or prop.get("0000-01", {})
        p_total = sum(i["value_thb"] or 0 for i in p_items.values()
                      if i["priced"])
        rec = {
            "month": ym,
            "cash_thb": round(cash_total, 2),
            "cash_accounts": {f"{b}/{a}": v["balance"]
                              for b, accts in c.items()
                              for a, v in accts.items()},
            "funds_thb": round(f_total, 2),
            "funds": funds.get(ym, {}),
            "gold_thb": g.get("value_thb"),
            "gold_bg": g.get("bg"),
            "securities_thb": round(s_total, 2) if secs.get(ym) else None,
            "securities": secs.get(ym, {}),
            "property_thb": round(p_total, 2) if p_items else None,
            "property_unpriced": [k for k, v in p_items.items()
                                  if not v["priced"]],
        }
        parts = [rec["cash_thb"], rec["funds_thb"]]
        if rec["gold_thb"] is not None:
            parts.append(rec["gold_thb"])
        if rec["securities_thb"] is not None:
            parts.append(rec["securities_thb"])
        if rec["property_thb"] is not None:
            parts.append(rec["property_thb"])
        rec["net_worth_thb"] = round(sum(parts), 2)
        rec["partial"] = bool(
            rec["securities_thb"] is None or rec["gold_thb"] is None)
        recs[ym] = rec
    return recs, flags


def load_history():
    out = {}
    if HISTORY.exists():
        for line in open(HISTORY, encoding="utf-8", errors="replace"):
            try:
                d = json.loads(line)
                out[d["month"]] = d
            except Exception:
                continue
    return out


def save_history(recs):
    old = load_history()
    old.update(recs)
    tmp = HISTORY.with_suffix(".tmp")
    with open(tmp, "w") as f:
        for ym in sorted(old):
            f.write(json.dumps(old[ym], ensure_ascii=False) + "\n")
    os.replace(tmp, HISTORY)


# ------------------------------------------------------------------ audit
def audit(months_back=12):
    """Missing-asset checks. Returns list of finding strings."""
    findings = []
    con = sqlite3.connect(TXNS_DB)
    # 1. accounts with flows but no balance data, still active
    rows = con.execute(
        "SELECT bank, COALESCE(NULLIF(account,''),'?'), COUNT(*), "
        "MIN(posted_date), MAX(posted_date), "
        "SUM(balance IS NOT NULL) FROM txns GROUP BY 1,2").fetchall()
    con.close()
    today = date.today().isoformat()
    for bank, acct, n, d0, d1, nb in rows:
        if nb == 0 and d1 > (date.today() - timedelta(days=180)).isoformat():
            findings.append(
                f"NO-BALANCE {bank}/{acct}: {n} txns {d0}..{d1} — flows "
                f"only, no statement balances (coverage hole)")
    # 2. stale balances
    cash, _ = cash_monthly()
    latest = {}
    for ym, snap in cash.items():
        for bank, accts in snap.items():
            for a, v in accts.items():
                k = f"{bank}/{a}"
                if k not in latest or v["as_of"] > latest[k]["as_of"]:
                    latest[k] = v
    for k, v in sorted(latest.items()):
        try:
            age = (date.today()
                   - date.fromisoformat(v["as_of"])).days
        except Exception:
            continue
        if age > STALE_DAYS:
            findings.append(
                f"STALE {k}: balance as of {v['as_of']} ({age}d old)")
    # 3. unexplained third-party credits, last N months
    con = sqlite3.connect(TXNS_DB)
    since = (date.today().replace(day=1)
             - timedelta(days=32 * months_back)).isoformat()[:7]
    rows = con.execute(
        "SELECT posted_date, bank, account, credit, counterparty, "
        "description FROM txns WHERE credit >= ? AND posted_date >= ? "
        "ORDER BY credit DESC", (BIG_CREDIT, since)).fetchall()
    con.close()
    unexplained = []
    for pd_, bank, acct, credit, cp, desc in rows:
        text = f"{cp or ''} {desc or ''}"
        if SELF_RE.search(text) or FUND_RE.search(text):
            continue
        unexplained.append(
            f"{pd_} {bank}/{acct or '?'} +{credit:,.0f} "
            f"{(cp or desc or '')[:60]}")
    if unexplained:
        findings.append("UNEXPLAINED-CREDITS (>50k, non-self, "
                        f"last ~{months_back}m):")
        findings += ["  " + u for u in unexplained[:15]]
    # 4. counterparty watchlist — monthly debit totals, last 12m
    con = sqlite3.connect(TXNS_DB)
    wl = ["worapat", "bangna view", "พงศกร", "kaisak", "pheet", "เพชร",
          "chett", "เศรษฐ์", "ระวีวรรณ", "prajin", "nitchin"]
    for name in wl:
        tot = con.execute(
            "SELECT COALESCE(SUM(debit),0) FROM txns WHERE "
            "posted_date >= ? AND (LOWER(COALESCE(counterparty,'')) "
            "LIKE ? OR LOWER(COALESCE(description,'')) LIKE ?)",
            (since, f"%{name}%", f"%{name}%")).fetchone()[0]
        if tot:
            findings.append(
                f"WATCH {name}: ฿{tot:,.0f} debits since {since}")
    con.close()
    # 5. coverage matrix summary — months with txns but no balance
    if cash:
        cov_months = sorted(cash)
        findings.append(
            f"COVERAGE cash balances: {cov_months[0]}..{cov_months[-1]} "
            f"({len(cov_months)} months with balances)")
    return findings


# ----------------------------------------------------------------- report
def _baht(v):
    return f"฿{v:,.0f}" if isinstance(v, (int, float)) else "n/a"


def build_report(recs, findings, ym):
    """Markdown for one month + trailing-12m context."""
    cur = recs.get(ym)
    L = [f"# Wealth report — {ym}", ""]
    if not cur:
        L.append("_No data for this month._")
        return "\n".join(L)
    prev_ym = None
    for m in sorted(recs):
        if m < ym:
            prev_ym = m
        else:
            break
    prev = recs.get(prev_ym) if prev_ym else None
    nw = cur["net_worth_thb"]
    L.append(f"**Net worth: {_baht(nw)}**"
             + (f" ({(nw - prev['net_worth_thb']) / prev['net_worth_thb'] * 100:+.1f}% vs {prev_ym})"
                if prev and prev.get("net_worth_thb") else ""))
    L.append("")
    L.append("| component | value |")
    L.append("|---|---:|")
    L.append(f"| cash (statement balances) | {_baht(cur['cash_thb'])} |")
    L.append(f"| funds (units × NAV) | {_baht(cur['funds_thb'])} |")
    L.append(f"| gold (YLG BG × spot) | {_baht(cur['gold_thb'])} |")
    L.append(f"| securities (TNS M007) | {_baht(cur['securities_thb'])} |")
    L.append(f"| property (manual) | {_baht(cur['property_thb'])} |")
    L.append("")
    if cur.get("funds"):
        L.append("**Funds:** " + ", ".join(
            f"{f} {_baht(d['value_thb'])}" for f, d in
            sorted(cur["funds"].items())))
        L.append("")
    if cur.get("property_unpriced"):
        L.append("_Unpriced property items:_ "
                 + ", ".join(cur["property_unpriced"]))
        L.append("")
    # 12m table
    L.append("## Last 12 months")
    L.append("")
    L.append("| month | net worth | cash | funds | gold | securities |")
    L.append("|---|---:|---:|---:|---:|---:|")
    hist = load_history()
    hist.update(recs)
    tail = [m for m in sorted(hist) if m <= ym][-13:]
    for m in tail:
        r = hist[m]
        L.append(f"| {m} | {_baht(r.get('net_worth_thb'))} "
                 f"| {_baht(r.get('cash_thb'))} "
                 f"| {_baht(r.get('funds_thb'))} "
                 f"| {_baht(r.get('gold_thb'))} "
                 f"| {_baht(r.get('securities_thb'))} |")
    L.append("")
    if findings:
        L.append("## Missing / audit findings")
        L.append("")
        L += [f"- {f}" for f in findings]
        L.append("")
    L.append("_Sources: txns.db balances, kasset_ledger×NAV, YLG ledger "
             "×GC-futures×USDTHB, TNS M007 statements, wealth_manual.json._")
    return "\n".join(L)


def post_report(title, content_md, slug):
    body = json.dumps({"title": title, "content_md": content_md,
                       "slug": slug}).encode()
    req = urllib.request.Request(
        f"{BOARD_API}/report", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def tg_digest(cur, prev):
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                               / "gold-thb-usd-causality" / "live"))
        import tg_send  # noqa
    except Exception as e:
        return f"tg unavailable: {e}"
    nw = cur.get("net_worth_thb")
    d = ""
    if prev and prev.get("net_worth_thb"):
        d = (f" ({(nw - prev['net_worth_thb']) / prev['net_worth_thb'] * 100:+.1f}%"
             f" vs {prev['month']})")
    msg = (f"Wealth {cur['month']} — {_baht(nw)} net worth{d}\n"
           f"cash {_baht(cur.get('cash_thb'))} · "
           f"funds {_baht(cur.get('funds_thb'))} · "
           f"gold {_baht(cur.get('gold_thb'))} · "
           f"securities {_baht(cur.get('securities_thb'))}")
    try:
        resp = tg_send.send_gold_bot(msg)
        if not resp or not getattr(resp, "ok", True):
            resp = tg_send.send_relay(8919, msg, project_id="portfolio")
        return "sent"
    except Exception as e:
        return f"tg fail: {e}"


# -------------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    backfill = "--backfill" in args
    audit_only = "--audit-only" in args
    month = None
    if "--month" in args:
        month = args[args.index("--month") + 1]

    findings = audit()
    if audit_only:
        print("\n".join(findings))
        return

    recs, flags = build_history()
    findings += [f for f in flags if f not in findings]

    if backfill:
        save_history(recs)
        print(f"backfilled {len(recs)} months -> {HISTORY}")
        return

    ym = month or max(recs) if recs else None
    if not ym:
        print("no data")
        return
    # persist this month (and any rebuilt neighbors cheaply)
    save_history({ym: recs[ym]})
    hist = load_history()
    prev = None
    for m in sorted(hist):
        if m < ym:
            prev = hist[m]
        else:
            break
    report = build_report(recs, findings, ym)
    slug = f"wealth-report-{ym}"
    try:
        resp = post_report(f"Wealth report {ym}", report, slug)
        print("report:", str(resp)[:200])
    except Exception as e:
        print("report post failed:", e)
        Path(BANK / f"wealth_report_{ym}.md").write_text(report)
    print("tg:", tg_digest(recs[ym], prev))
    print(f"done {ym}: net_worth={recs[ym]['net_worth_thb']:,.0f} "
          f"findings={len(findings)}")


if __name__ == "__main__":
    main()
