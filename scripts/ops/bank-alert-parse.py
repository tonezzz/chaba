#!/usr/bin/env python3
"""bank-alert-parse — extract structured transactions from bank-alert JSONL.

Input : ~/bank-alerts/<domain>.jsonl  (rows: msgid,from,subject,date,text)
Output: ~/bank-alerts/txns/<domain>.jsonl  + gdrive:bank-alerts/txns/<domain>.jsonl

v1 covers Kasikornbank sender family (kplus/cyberbanking/kpowerpay/mobilebanking
share the K-Cyber template). Type classification + Thai field regexes.
"""
import json, re, sys, unicodedata
from pathlib import Path

WORK = Path.home() / "bank-alerts"
OUT = WORK / "txns"

THAI_MONTH = {"ม.ค.":1,"ก.พ.":2,"มี.ค.":3,"เม.ย.":4,"พ.ค.":5,"มิ.ย.":6,
              "ก.ค.":7,"ส.ค.":8,"ก.ย.":9,"ต.ค.":10,"พ.ย.":11,"ธ.ค.":12}

RE_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AP]\.?M\.?)?", re.I)
RE_REF = re.compile(r"หมายเลขอ้างอิง[:：]?\s*([A-Z0-9]+)", re.I)
RE_AMT = re.compile(r"จำนวนเงิน\s*\(บาท\)[:：]?\s*([\d,]+(?:\.\d+)?)|จำนวน\s*บาท\s*([\d,]+(?:\.\d+)?)|(?:THB|บาท)\s*([\d,]+(?:\.\d+)?)", re.I)
RE_FEE = re.compile(r"ค่าธรรมเนียม\s*\(บาท\)[:：]?\s*([\d,]+(?:\.\d+)?)", re.I)
RE_FROM = re.compile(r"(?:โอนเงินจากบัญชี|จากบัญชี|From account)[:：]?\s*(#+[-\d#]+#?)", re.I)
RE_TO = re.compile(r"(?:เพื่อเข้าบัญชี|เข้า|To account)[:：]?\s*(#+[-\d#]+#?)", re.I)
RE_MEMO = re.compile(r"บันทึกของท่าน[:：]?\s*(.+)", re.I)
RE_CARD = re.compile(r"หมายเลขลงท้าย\s*(\d{4})|last four digits of\s*(\d{4})", re.I)
RE_MERCHANT = re.compile(r"ที่ร้านค้า\s+(.+?)(?:\s+จำนวน|$)|from\s+([A-Z][A-Z0-9 &'.-]{2,})", re.I)
RE_CARD_DATE = re.compile(r"เมื่อวันที่\s*(\d{1,2})/(\d{1,2})/(\d{4})", re.I)

def iso_date(m):
    if not m: return None
    d, mo, y, h, mi, s, ap = m.groups()
    h = int(h)
    if ap and ap.upper().startswith("P") and h != 12: h += 12
    if ap and ap.upper().startswith("A") and h == 12: h = 0
    return f"{y}-{int(mo):02d}-{int(d):02d}T{h:02d}:{int(mi):02d}:{int(s or 0):02d}"

def amount(m):
    if not m: return None
    for g in m.groups():
        if g:
            v = g.replace(",", "").strip()
            if v: return float(v)
    return None

def classify(text, sender):
    t = text
    if re.search(r"Log-in|เข้าสู่ระบบ|login", t, re.I): return "login"
    if re.search(r"ระหว่างบัญชีตนเอง|between.*own account", t, re.I): return "own_transfer"
    if re.search(r"ชำระบิล|Bill Payment|bill payment", t, re.I): return "bill_pay"
    if re.search(r"ใช้จ่าย|K-PowerP|mPOS|สลิป", t, re.I): return "card_spend"
    if re.search(r"โอนเงิน|Funds Transfer|transfer", t, re.I): return "transfer"
    if re.search(r"เงินเดือน|salary", t, re.I): return "salary"
    if re.search(r"ดอกเบี้ย|interest", t, re.I): return "interest"
    return "other"

def parse_row(r):
    text = r.get("text", "")
    sender = r.get("from", "")
    tx = {
        "msgid": r.get("msgid"), "from": sender, "subject": r.get("subject"),
        "date": r.get("date"), "type": classify(text, sender),
    }
    m = RE_DATE.search(text)
    if m: tx["txn_datetime"] = iso_date(m)
    m = RE_REF.search(text)
    if m: tx["ref"] = m.group(1)
    m = RE_AMT.search(text)
    if m: tx["amount"] = amount(m)
    m = RE_FEE.search(text)
    if m: tx["fee"] = float(m.group(1).replace(",", ""))
    m = RE_FROM.search(text)
    if m: tx["from_account"] = m.group(1)
    m = RE_TO.search(text)
    if m: tx["to_account"] = m.group(1)
    m = RE_CARD.search(text)
    if m: tx["card_last4"] = m.group(1) or m.group(2)
    m = RE_MEMO.search(text)
    if m: tx["memo"] = m.group(1).strip()[:120]
    m = RE_MERCHANT.search(text)
    if m: tx["merchant"] = (m.group(1) or m.group(2) or "").strip()[:120]
    return tx

def main():
    OUT.mkdir(exist_ok=True)
    for f in sorted(WORK.glob("*.jsonl")):
        rows = [json.loads(l) for l in open(f)]
        txns = [parse_row(r) for r in rows]
        out = OUT / f.name
        with open(out, "w") as w:
            for t in txns:
                w.write(json.dumps(t, ensure_ascii=False) + "\n")
        types = {}
        for t in txns: types[t["type"]] = types.get(t["type"], 0) + 1
        with_amt = sum(1 for t in txns if t.get("amount"))
        print(f"{f.name}: {len(txns)} rows -> {with_amt} with amount | {types}")

if __name__ == "__main__":
    main()
