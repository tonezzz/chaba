#!/usr/bin/env python3
"""settrade_account_events.py — classify + parse SET-family account emails
into account-events.jsonl.

Card: settrade-email-ingestion-extract-tns-tra-d10bbc (OPS-2209).
Companion to settrade_email_ingest.py (which extracts trade fills).

Input: per-mailbox event indexes + raw bodies produced by one-time fetches
(hotmail-graph.py / gmail.py mail-read --full):

  <out>/events-index.jsonl          hotmail rows {id,subject,date,from,file}
  <out>/gmail-events-index.jsonl    gmail rows  {id,subject,date,from,file}
  <out>/raw/hotmail-events/<file>   saved bodies
  <out>/raw/gmail-events/<file>

Output: <out>/account-events.jsonl — one record per email:

  pdf_doc            TNS e-doc cover mail; real data is a password-locked PDF
                     attachment (password = tns + last4 national ID + *).
                     doc_kind: e_statement|balance_confirm|collateral_*|
                     tax_slip|transfer_slip|pdf_doc. Already harvested to
                     gdrive:bank-statements/ by bank-harvest.py (enc=locked).
  cash_deposit       setitpadmin slip — account, event_date, amount_thb,
                     channel, purpose (cash|collateral)
  cash_withdrawal    setitpadmin slip — amount_thb, cash_balance_thb, method
  securities_withdrawal  setitpadmin slip — securities[{symbol,quantity}]
  dividend_notice    TSD Investor Portal — dividends[{symbol,ex_date,
                     record_date,kind,rate_thb}] (BE years converted)
  account_admin      suitability/KYC/personal-data/login/OTP/notices
  other              unclassified

Financial events are deduped on (type,event_date,amount,account,securities);
duplicates are kept with "dup": true rather than dropped.

Usage:
  python3 scripts/lab/settrade_account_events.py [--dir ~/gold-eval/imports/settrade-email]
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path


def text_of(path):
    h = Path(path).read_text(errors="replace")
    t = re.sub(r"<br\s*/?>", " ", h, flags=re.I)
    t = re.sub(r"</(p|div|tr|td|table|li|h\d)>", " ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace("&nbsp;", " ").replace("&quot;", '"')
    return re.sub(r"\s+", " ", t)


def dmy(s):
    m = re.match(r"(\d{2})/(\d{2})/(\d{2,4})", s or "")
    if not m:
        return None
    y = int(m.group(3))
    if y < 100:
        y += 2000
    if y >= 2400:
        y -= 543  # Buddhist era
    return "%04d-%02d-%02d" % (y, int(m.group(2)), int(m.group(1)))


def baht(s):
    m = re.search(r"([\d,]+(?:\.\d+)?)", s or "")
    return float(m.group(1).replace(",", "")) if m else None


def is_pdf_cover(t):
    return "PDF" in t and bool(
        re.search(r"รหัส\s*\(password\)|ไฟล์แนบ|ไฟล์ที่แนบ", t))


def doc_kind(subject):
    s = subject or ""
    if "Statement" in s:
        return "e_statement"
    if "Transfer Slip" in s or "โอนหลักทรัพย์" in s:
        return "transfer_slip"
    if "หลักประกัน" in s:
        return "collateral_slip"
    if "Withholding" in s:
        return "tax_slip"
    if "Confirm" in s and "Balance" in s:
        return "balance_confirm"
    if "Confirm" in s:
        return "collateral_confirm"
    return "pdf_doc"


ADMIN_KEYS = ["Suitability", "Know Your Customer", "เปลี่ยนแปลงข้อมูลส่วนบุคคล",
              "เข้าสู่ระบบ", "OTP", "Terms & Conditions", "Change Address",
              "Electronic Mail Service", "already added"]


def parse_record(r, rawdir):
    s = r.get("subject") or ""
    fr = r.get("from") or ""
    t = text_of(Path(rawdir) / r["file"]) if r.get("file") else ""
    ev = {"mail_id": r.get("id"), "email_date": r.get("date"),
          "from": fr, "subject": s}
    if is_pdf_cover(t):
        ev["type"] = "pdf_doc"
        ev["doc_kind"] = doc_kind(s)
        ev["pdf_locked"] = True
    elif s == "Cash Deposit":
        ev["type"] = "cash_deposit"
        m = re.search(r"Account No\.[^\d]*(\d+)", t)
        ev["account"] = m.group(1) if m else None
        m = re.search(r"Deposit Date[^\d]*(\d{2}/\d{2}/\d{2,4})", t)
        ev["event_date"] = dmy(m.group(1)) if m else None
        m = re.search(r"Deposit Amount[^\d]*([\d,]+)", t)
        ev["amount_thb"] = baht(m.group(1)) if m else None
        m = (re.search(r"Channel\s*-\s*(\w+)", t)
             or re.search(r"ช่องทาง\s*-\s*(\w+)", t))
        ev["channel"] = m.group(1) if m else None
        ev["purpose"] = "collateral" if "Collateral deposit" in t else "cash"
    elif s.startswith(("Cash Withdraw", "Cash Withdrawal")):
        ev["type"] = "cash_withdrawal"
        m = re.search(r"Account No\.[^\d]*(\d+)", t)
        ev["account"] = m.group(1) if m else None
        m = re.search(r"Withdrawal Date[^\d]*(\d{2}/\d{2}/\d{2,4})", t)
        ev["event_date"] = dmy(m.group(1)) if m else None
        m = re.search(r"Cash Balance[^\d]{0,80}?([\d,]{4,}\.\d{2})", t)
        ev["cash_balance_thb"] = baht(m.group(1)) if m else None
        m = re.search(r"Withdrawal Amount[^\d]*([\d,]+(?:\.\d+)?)", t)
        ev["amount_thb"] = baht(m.group(1)) if m else None
        ev["method"] = "ATS" if "Transfer to ATS" in t else None
    elif "Stock Withdraw" in s:
        ev["type"] = "securities_withdrawal"
        m = re.search(r"Account No\.[^\d]*(\d+)", t)
        ev["account"] = m.group(1) if m else None
        m = re.search(r"Withdrawal Date[^\d]*(\d{2}/\d{2}/\d{2,4})", t)
        ev["event_date"] = dmy(m.group(1)) if m else None
        secs = re.findall(r"No\.\d+\s+([A-Z][A-Z0-9\-&]*?)\s+([\d,]+)", t)
        ev["securities"] = [{"symbol": a,
                             "quantity": float(b.replace(",", ""))}
                            for a, b in secs]
        m = re.search(r"transferee[^\d]*(\d+)", t, re.I)
        ev["transferee_account"] = m.group(1) if m else None
    elif "tsd_investorservice" in fr.lower() and (
            "ปันผล" in s or "Dividend" in s or "ดอกเบี้ย" in s):
        ev["type"] = "dividend_notice"
        i = t.find("ชื่อย่อหลักทรัพย์")
        seg = (t[i:] if i > 0 else t).split("ทั้งนี้")[0]
        divs = []
        for m in re.finditer(
                r"([A-Z][A-Z0-9]{1,7})\s+[^\d]{2,90}?"
                r"(\d{2}/\d{2}/\d{4})\s*[-–]?\s*(\d{2}/\d{2}/\d{4})"
                r"[^\d]{0,60}?(เงินปันผล|ดอกเบี้ย)[^\d]{0,40}?"
                r"([\d,]+(?:\.\d+)?)", seg):
            divs.append({
                "symbol": m.group(1),
                "ex_date": dmy(m.group(2)),
                "record_date": dmy(m.group(3)),
                "kind": "dividend" if m.group(4) == "เงินปันผล" else "interest",
                "rate_thb": float(m.group(5).replace(",", ""))})
        if divs:
            ev["dividends"] = divs
        else:
            ev["type"] = "other"
    else:
        if any(k in s for k in ADMIN_KEYS):
            ev["type"] = "account_admin"
        else:
            ev["type"] = "other"
    return ev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(
        Path.home() / "gold-eval/imports/settrade-email"))
    args = ap.parse_args()
    outdir = Path(args.dir)

    jobs = [
        ("hotmail", outdir / "events-index.jsonl",
         outdir / "raw/hotmail-events"),
        ("gmail", outdir / "gmail-events-index.jsonl",
         outdir / "raw/gmail-events"),
    ]
    events = []
    stats = Counter()
    for source, index, rawdir in jobs:
        if not index.exists():
            continue
        for line in index.open():
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("fetch") == "FAIL" or not r.get("file"):
                continue
            ev = parse_record(r, rawdir)
            ev["source"] = source
            events.append(ev)
            stats[ev["type"]] += 1

    seen = set()
    dup = 0
    with open(outdir / "account-events.jsonl", "w") as w:
        for e in events:
            if e["type"] in ("cash_deposit", "cash_withdrawal",
                             "securities_withdrawal"):
                key = (e["type"], e.get("event_date"), e.get("amount_thb"),
                       e.get("account"),
                       json.dumps(e.get("securities"), sort_keys=True))
                if key in seen:
                    e["dup"] = True
                    dup += 1
                seen.add(key)
            w.write(json.dumps(e, ensure_ascii=False) + "\n")
    print("events:", len(events), "dups:", dup)
    print(stats)


if __name__ == "__main__":
    main()
