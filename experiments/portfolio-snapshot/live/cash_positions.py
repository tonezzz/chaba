#!/usr/bin/env python3
"""Cash & wallet positions collector -> ~/bank-harvest/cash_summary.json.

Sources (all live on tony-dell):

  KBank savings   — txns.db latest running balance per account (fresh to
                    the newest monthly e-statement), overlaid on the
                    account list parsed from the latest Consolidated
                    Statement in pdf-index.db (FTS) — the consolidated
                    also carries the credit-card debt total.
  KTB savings     — latest encrypted e-statement under
                    gdrive:bank-statements/krungthai/ (rclone download,
                    pypdf decrypt via ~/.config/secrets/ktb.txt|dob.txt,
                    pdftotext -layout, closing balance = last Balance
                    column value).
  KTB WealthFolio — latest *KTBStatement_*.pdf aggregate. Its "Deposits
                    and Wallets" THB total covers ALL KTB deposit accounts
                    + Paotang wallets; subtracting the itemized KTB
                    savings balance yields the unitemized remainder.
  TTB Wealth      — latest thanachart-sec TNS_M007 monthly statement
                    (plain PDF, pdftotext -layout): securities positions
                    + cash for accounts 01-203979-0/-1.
  TTB bank        — transfer-confirmation alert emails -> txns.db
                    (bank='ttb'); flow summary only, balances unknown.

Requires: rclone remote `gdrive:`, pdftotext, pypdf (bank-harvest venv),
secrets ~/.config/secrets/{ktb.txt,dob.txt}. Every source is wrapped —
a failure drops that source with a note in `gaps`, never kills the run.

Output schema:
  {generated, accounts[], debts[], securities[], unitemized[], gaps[],
   totals{cash_thb,debt_thb,net_cash_thb,securities_thb,securities_cost_thb}}
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

BANK = Path(os.environ.get(
    "BANK_HARVEST_DIR", Path.home() / "bank-harvest"))
TXNS_DB = BANK / "txns.db"
PDF_DB = BANK / "pdf-index.db"
OUT = BANK / "cash_summary.json"
MANUAL = BANK / "manual_accounts.json"
GDRIVE = "gdrive:bank-statements"
SECRETS = Path.home() / ".config/secrets"
NUM = r"[\d,]+\.\d{2}"


def _num(s):
    return float(str(s).replace(",", ""))


def _sh(args, timeout=120):
    return subprocess.run(args, capture_output=True, text=True,
                          timeout=timeout)


# ------------------------------------------------------------ gdrive/pdf io
def _list(folder):
    r = _sh(["rclone", "lsf", f"{GDRIVE}/{folder}/"])
    return [n for n in r.stdout.split() if n]


def _fetch(folder, name, tmp):
    """Download one gdrive object; returns local PDF path or None.
    Some objects are Drive folders named *.pdf containing the real file —
    rglob handles both shapes."""
    import shutil
    dst = Path(tmp) / "dl"
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(exist_ok=True)
    _sh(["rclone", "copy", f"{GDRIVE}/{folder}/{name}", str(dst) + "/"])
    pdfs = sorted(dst.rglob("*.pdf"))
    return pdfs[0] if pdfs else None


def _decrypt_pdf_bytes(path):
    """pypdf-decrypt -> raw bytes, or None. Passwords: empty, dob.txt,
    ktb.txt (Krungthai e-doc scheme)."""
    from pypdf import PdfReader, PdfWriter
    from io import BytesIO
    data = Path(path).read_bytes()
    rdr = PdfReader(BytesIO(data))
    if not rdr.is_encrypted:
        return data
    cands = [""]
    for fn in ("dob.txt", "ktb.txt"):
        p = SECRETS / fn
        if p.exists():
            cands.append(p.read_text().strip())
    for pw in cands:
        try:
            if rdr.decrypt(pw):
                out = BytesIO()
                w = PdfWriter()
                w.append(rdr)
                w.write(out)
                return out.getvalue()
        except Exception:
            continue
    return None


def _pdf_text(path, layout=True):
    """Decrypt (if needed) then pdftotext. Returns text or None."""
    raw = _decrypt_pdf_bytes(path)
    if raw is None:
        return None
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as t:
        t.write(raw)
        tmp = t.name
    try:
        args = ["pdftotext"] + (["-layout"] if layout else []) + \
               [tmp, "-"]
        r = _sh(args, timeout=60)
        return r.stdout if r.returncode == 0 and r.stdout.strip() else None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


# ------------------------------------------------------------ KBank
def kbank_savings(txns_path=TXNS_DB):
    """Latest balance per KBank savings account from txns.db running
    balances. -> {last4: {acct, balance, as_of}}"""
    out = {}
    if not Path(txns_path).exists():
        return out
    con = sqlite3.connect(f"file:{txns_path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT account, posted_date, balance FROM txns t "
            "WHERE bank='kasikorn' AND account != '' "
            "AND balance IS NOT NULL "
            "AND posted_date = (SELECT MAX(posted_date) FROM txns t2 "
            " WHERE t2.bank=t.bank AND t2.account=t.account "
            " AND t2.balance IS NOT NULL)").fetchall()
    finally:
        con.close()
    # normalize txns acct (340-2-08270-5) to the consolidated mask key
    # (xxx-x-x8270-x): last-4 of the account stem
    norm = {}
    for acct, dt, bal in rows:
        parts = acct.split("-")
        stem = parts[2] if len(parts) >= 3 else acct
        norm[stem[-4:]] = {"acct": acct, "balance": bal, "as_of": dt}
    return norm


def kbank_consolidated(pdf_path=PDF_DB):
    """Latest ok Consolidated Statement -> {as_of, card_debt,
    deposit_rows{last4: balance}}. Text lives in the FTS table."""
    res = {}
    if not Path(pdf_path).exists():
        return res
    con = sqlite3.connect(f"file:{pdf_path}?mode=ro", uri=True)
    try:
        row = con.execute(
            "SELECT path FROM docs WHERE path LIKE '%ConsolidateStatement%' "
            "AND status='ok' ORDER BY path DESC LIMIT 1").fetchone()
        if not row:
            return res
        text = con.execute(
            "SELECT text FROM fts WHERE path=?", (row[0],)).fetchone()
    finally:
        con.close()
    if not text or not text[0]:
        return res
    t = text[0]
    m = re.search(r"ConsolidateStatement_(\d{4})(\d{2})(\d{2})", row[0])
    res["as_of"] = (f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                    if m else None)
    res["doc"] = row[0]
    # deposit account rows: masked acct + name + balance + interest
    deps = {}
    for line in t.splitlines():
        mm = re.search(r"xxx-x-x(\d+)-x", line)
        if not mm:
            continue
        nums = re.findall(NUM, line)
        if len(nums) >= 2:
            deps[mm.group(1)] = _num(nums[-2])  # balance, interest last
    res["deposit_rows"] = deps
    # credit-card section: first 'ยอดรวม Total' after the Credit Card
    # header carries the outstanding total
    i = t.find("Credit Card")
    if i >= 0:
        seg = t[i:i + 3000]
        m2 = re.search(r"Total[^\d]*(" + NUM + ")", seg)
        if m2:
            res["card_debt"] = _num(m2.group(1))
    return res


# ------------------------------------------------------------ KTB
def _latest_pdf(folder, pattern):
    names = [n for n in _list(folder) if re.search(pattern, n)]
    return sorted(names)[-1] if names else None


def ktb_savings(tmp):
    """Latest KTB savings e-statement -> {balance, as_of, acct}."""
    name = _latest_pdf("krungthai", r"^\d{6}-Statement_")
    if not name:
        return {}
    pdf = _fetch("krungthai", name, tmp)
    if not pdf:
        return {}
    text = _pdf_text(pdf)
    if not text:
        return {}
    m = re.search(r"to\s+(\d{2})/(\d{2})/(\d{2})", text)
    as_of = (f"20{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None)
    acct = re.search(r"Account Number\s+(\d+)", text)
    # closing balance = last '<amount> <4-digit branch>' row
    bal = None
    for line in text.splitlines():
        mm = re.search(r"(" + NUM + r")\s+(\d{4})\s*$", line.strip())
        if mm:
            bal = _num(mm.group(1))
    if bal is None:
        return {}
    return {"balance": bal, "as_of": as_of,
            "acct": acct.group(1) if acct else None, "doc": name}


def ktb_wealthfolio(tmp):
    """Latest KTB WealthFolio consolidated -> deposits+wallets THB."""
    name = _latest_pdf("krungthai", r"KTBStatement")
    if not name:
        return {}
    pdf = _fetch("krungthai", name, tmp)
    if not pdf:
        return {}
    text = _pdf_text(pdf)
    if not text:
        return {}
    m = re.search(r"Last updated:\s*(\d{1,2})\s+(\w+)\s+(\d{4})", text)
    as_of = None
    if m:
        mon = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
               "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11,
               "Dec": 12}.get(m.group(2)[:3])
        if mon:
            as_of = f"{m.group(3)}-{mon:02d}-{int(m.group(1)):02d}"
    # currency table: THB row is '<amount> THB' on ONE line (the USD
    # row's THB-equivalent sits on the next line — a \s+ regex would
    # wrongly grab it)
    dep = re.search(r"(" + NUM + r") THB", text)
    tot = re.search(r"Total Assets Value[^\d]*(" + NUM + ")", text)
    out = {"doc": name}
    if dep:
        out["deposits_wallets_thb"] = _num(dep.group(1))
    if tot:
        out["total_assets_thb"] = _num(tot.group(1))
    if as_of:
        out["as_of"] = as_of
    return out


# ------------------------------------------------------------ TTB Wealth
def ttb_wealth(tmp):
    """Latest TNS_M007 monthly statement -> per-account cash + securities.

    Layout: account sections introduced by 'เลขที่บัญชี  01-203979-X';
    securities rows 'TICKER S|NS bf in out cf cost price value';
    section total 'รวม / Total <value>'; cash C/F on the 'ยอดเงินยกไป'
    line."""
    names = [n for n in _list("thanachart-sec") if "TNS_M007_" in n]
    if not names:
        return {}
    def stmt_date(n):
        m = re.search(r"TNS_M007_(\d{8})", n)
        return m.group(1) if m else ""
    name = sorted(names, key=stmt_date)[-1]
    pdf = _fetch("thanachart-sec", name, tmp)
    if not pdf:
        return {}
    text = _pdf_text(pdf)
    if not text:
        return {}
    m = re.search(r"TNS_M007_(\d{4})(\d{2})(\d{2})", name)
    as_of = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
    # split into account sections
    marks = [(mm.start(), mm.group(1), mm.group(2))
             for mm in re.finditer(r"เลขที่บัญชี\s+01-(\d+)-(\d)", text)]
    accts = []
    for i, (pos, cust, sub) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        seg = text[pos:end]
        acct = {"acct": f"01-{cust}-{sub}", "positions": [],
                "cash": None, "securities_value": None}
        # securities rows: latin ticker + S/NS + 7 numeric cols
        for line in seg.splitlines():
            rm = re.match(r"\s*([A-Z]{2,6})\s+(S|NS)\s+(.*)$", line)
            if not rm:
                continue
            # 7 numeric cols: bf in out cf cost price value — quantities
            # are integers (no decimal point), so allow optional .dd
            nums = re.findall(r"[\d,]+(?:\.\d+)?", rm.group(3))
            if len(nums) < 7:
                continue
            cf, cost, price, value = (_num(nums[-4]), _num(nums[-3]),
                                      _num(nums[-2]), _num(nums[-1]))
            if value <= 0 and cf <= 0:
                continue
            acct["positions"].append(
                {"ticker": rm.group(1), "qty": cf, "cost": cost,
                 "price": price, "value": value})
        tv = re.search(r"รวม\s*/\s*Total\s+(" + NUM + ")", seg)
        if tv:
            acct["securities_value"] = _num(tv.group(1))
        elif acct["positions"]:
            acct["securities_value"] = sum(
                p["value"] for p in acct["positions"])
        cf_m = re.findall(r"ยอดเงินยกไป\s+(" + NUM + ")", seg)
        if cf_m:
            acct["cash"] = _num(cf_m[-1])
        at = re.search(r"ประเภทบัญชี\s+(Cash Balance|Cash Collateral)",
                       seg)
        if at:
            acct["type"] = at.group(1)
        accts.append(acct)
    if not accts:
        return {}
    return {"as_of": as_of, "doc": name, "accounts": accts}


# TTB alert mails mask accounts as XX####; Tony verified the real
# numbers via TTB Touch on 2026-12-13 (last-4 digits match).
TTB_ACCT_MAP = {"XX1049": "126-2-51104-9", "XX2043": "272-2-40204-3"}


# ------------------------------------------------------------ TTB bank flow
def ttb_bank_flow(txns_path=TXNS_DB):
    """TTB bank transfer flow from txns.db alert rows — bank='ttb'
    (post-merger) plus bank='thanachart' (legacy Thanachart Bank,
    merged into TTB 2021). Balances unknown (no e-statements) but the
    flow shows account activity: per-account debit/credit/net + range."""
    out = {"accounts": [], "txns": 0}
    if not Path(txns_path).exists():
        return out
    con = sqlite3.connect(f"file:{txns_path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT bank, account, posted_date, debit, credit FROM txns "
            "WHERE bank IN ('ttb','thanachart')").fetchall()
    finally:
        con.close()
    agg = {}
    for bank, acct, dt, dr, cr in rows:
        key = f"{bank}:{acct or '?'}"
        a = agg.setdefault(key,
                           {"bank": bank, "acct": acct or "?",
                            "debit": 0.0, "credit": 0.0,
                            "first": dt, "last": dt})
        a["debit"] += dr or 0.0
        a["credit"] += cr or 0.0
        a["first"] = min(a["first"], dt)
        a["last"] = max(a["last"], dt)
    for key, a in sorted(agg.items()):
        out["accounts"].append({
            "bank": a["bank"], "acct": a["acct"],
            "resolved_acct": TTB_ACCT_MAP.get(a["acct"]),
            "debit_thb": round(a["debit"], 2),
            "credit_thb": round(a["credit"], 2),
            "net_thb": round(a["credit"] - a["debit"], 2),
            "first": a["first"], "last": a["last"]})
    out["txns"] = len(rows)
    return out


def load_manual():
    """~/bank-harvest/manual_accounts.json — Tony-verified balances for
    accounts with no harvestable statement (e.g. TTB Touch). List of
    {bank, kind, label, acct, balance_thb, as_of, note}."""
    if not MANUAL.exists():
        return []
    try:
        data = json.loads(MANUAL.read_text())
        return data if isinstance(data, list) else []
    except Exception:
        return []


# ------------------------------------------------------------ assemble
def main():
    tmp = tempfile.mkdtemp(prefix="cashpos-")
    out = {"generated": datetime.now().isoformat(timespec="seconds"),
           "accounts": [], "debts": [], "securities": [],
           "unitemized": [], "gaps": [], "totals": {}}
    manual = load_manual()
    try:
        cons = kbank_consolidated()
        sav = kbank_savings()
        # KBank savings: txns.db fresh balances, consolidated fills gaps
        cons_rows = cons.get("deposit_rows") or {}
        keys = sorted(set(sav) | set(cons_rows))
        kbank_total = 0.0
        for k in keys:
            s = sav.get(k)
            c = cons_rows.get(k)
            if s:
                bal, as_of, src = s["balance"], s["as_of"], "stm"
                acct = s["acct"]
            elif c is not None:
                bal, as_of, src = c, cons.get("as_of"), "consolidated"
                acct = f"…{k}"
            else:
                continue
            kbank_total += bal
            out["accounts"].append({
                "bank": "KBank", "kind": "savings",
                "label": f"Savings …{k}", "acct": acct,
                "balance_thb": round(bal, 2), "as_of": as_of,
                "src": src})
        if cons.get("card_debt") is not None:
            out["debts"].append({
                "bank": "KBank", "label": "Credit cards (2)",
                "balance_thb": -round(cons["card_debt"], 2),
                "as_of": cons.get("as_of"), "src": "consolidated"})
        if not sav and not cons_rows:
            out["gaps"].append("KBank: no txns.db balances and no "
                               "consolidated statement parsed")

        # KTB savings e-statement
        ks = ktb_savings(tmp)
        if ks:
            out["accounts"].append({
                "bank": "KTB", "kind": "savings",
                "label": f"Savings {ks.get('acct') or ''}".strip(),
                "acct": ks.get("acct"),
                "balance_thb": round(ks["balance"], 2),
                "as_of": ks.get("as_of"), "src": "e-statement",
                "note": "yearly on-request statement — stale"})
        else:
            out["gaps"].append("KTB savings: no decryptable e-statement")

        # KTB WealthFolio aggregate -> unitemized remainder
        wf = ktb_wealthfolio(tmp)
        if wf.get("deposits_wallets_thb") is not None:
            rem = wf["deposits_wallets_thb"]
            note = ("KTB deposits+wallets total minus itemized KTB "
                    "savings — Paotang wallets & other KTB accounts "
                    "(per-account detail only in Krungthai NEXT app)")
            if ks and ks.get("as_of") == wf.get("as_of"):
                rem -= ks["balance"]
            elif ks:
                note += ("; KTB savings stmt is a different date so "
                         "remainder is approximate")
            out["unitemized"].append({
                "label": "KTB/Paotang other deposits & wallets",
                "value_thb": round(rem, 2), "as_of": wf.get("as_of"),
                "note": note})
            out["gaps"].append(
                f"KTB WealthFolio data as of {wf.get('as_of')} — "
                "request a fresh consolidated statement in Krungthai "
                "NEXT for current totals")
        else:
            out["gaps"].append("KTB WealthFolio: statement missing/unparsed")

        # TTB Wealth securities + cash
        tw = ttb_wealth(tmp)
        if tw:
            for a in tw["accounts"]:
                cash = a.get("cash") or 0.0
                if cash:
                    out["accounts"].append({
                        "bank": "TTB Wealth", "kind": "cash",
                        "label": f"Acct {a['acct']} "
                                 f"({a.get('type') or 'securities'})",
                        "acct": a["acct"],
                        "balance_thb": round(cash, 2),
                        "as_of": tw.get("as_of"), "src": "e-statement"})
                if a.get("positions"):
                    cost = sum(p["qty"] * p["cost"] for p in a["positions"])
                    val = a.get("securities_value") or sum(
                        p["value"] for p in a["positions"])
                    out["securities"].append({
                        "broker": "TTB Wealth", "acct": a["acct"],
                        "as_of": tw.get("as_of"),
                        "value_thb": round(val, 2),
                        "cost_thb": round(cost, 2),
                        "unrealized_thb": round(val - cost, 2),
                        "positions": a["positions"]})
            if not any(s["positions"] for s in out["securities"]):
                out["gaps"].append(
                    "TTB Wealth: no open securities positions in latest "
                    "statement")
        else:
            out["gaps"].append("TTB Wealth: latest M007 statement "
                               "missing/unparsed")
        # M007 is monthly — a stale latest statement means newer ones
        # were never pulled to gdrive (app-side download on TTB Wealth)
        if tw.get("as_of"):
            age = (datetime.now().date() - datetime.strptime(
                tw["as_of"], "%Y-%m-%d").date()).days
            if age > 45:
                out["gaps"].append(
                    f"TTB Wealth: latest statement {tw['as_of']} is "
                    f"{age}d old — newer M007s not on gdrive; "
                    "download from TTB Wealth online")
        # TTB bank: balances unknown (no e-statements) but transfer
        # flow is tracked in txns.db from bank alert emails — ttb
        # (post-merger) + thanachart (legacy, merged 2021)
        tflow = ttb_bank_flow()
        if tflow["txns"]:
            out["ttb_flow"] = tflow
            def _alabel(a):
                digs = re.sub(r"\D", "", a["acct"])
                tag = digs[-4:] if digs else a["acct"]
                return f"{a['bank']}/…{tag}"
            nets = ", ".join(
                f"{_alabel(a)} net {a['net_thb']:+,.0f}"
                for a in tflow["accounts"])
            bal_note = ("balances manual via TTB Touch entry"
                        if any(a.get("bank") == "TTB" for a in manual)
                        else "check TTB Touch for current balance")
            out["gaps"].append(
                f"TTB bank: no e-statements — transfer flow in "
                f"txns.db: {tflow['txns']} txns ({nets}); {bal_note}")
        else:
            out["gaps"].append(
                "TTB bank (ttb.co.th): no e-statements harvested — "
                "check app for deposit accounts")
        out["gaps"].append("eToro: newsletters only, holdings not tracked")

        # manual balance entries (Tony-verified, no statement source)
        for a in manual:
            if not a.get("balance_thb"):
                continue
            out["accounts"].append({
                "bank": a.get("bank", "manual"),
                "kind": a.get("kind", "savings"),
                "label": a.get("label") or f"Acct {a.get('acct', '')}",
                "acct": a.get("acct"),
                "balance_thb": round(float(a["balance_thb"]), 2),
                "as_of": a.get("as_of"), "src": "manual",
                "note": a.get("note")})

        # totals
        cash = sum(a["balance_thb"] for a in out["accounts"])
        un = sum(u["value_thb"] for u in out["unitemized"])
        debt = sum(-d["balance_thb"] for d in out["debts"])
        sec_val = sum(s["value_thb"] for s in out["securities"])
        sec_cost = sum(s["cost_thb"] for s in out["securities"])
        out["totals"] = {
            "cash_thb": round(cash + un, 2),
            "debt_thb": round(debt, 2),
            "net_cash_thb": round(cash + un - debt, 2),
            "securities_thb": round(sec_val, 2),
            "securities_cost_thb": round(sec_cost, 2)}
    except Exception as e:
        out["gaps"].append(f"collector error: {type(e).__name__}: {e}")
    finally:
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1)
                       + "\n")
    print(f"cash_summary: {len(out['accounts'])} accounts, "
          f"{len(out['securities'])} sec-brokers, "
          f"net_cash={out['totals'].get('net_cash_thb')}")


if __name__ == "__main__":
    main()
