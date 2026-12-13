#!/usr/bin/env python3
"""bank-tx-index — parse bank statement text + alert bodies into txns.db.

Sources (all on tony-dell):
  ~/bank-harvest/pdf-index.db   — FTS text of decrypted statement PDFs
  ~/bank-alerts/<bank>.jsonl    — alert email bodies (KPLUS etc, near-real-time)

Output: ~/bank-harvest/txns.db
  txns(id, bank, account, posted_date, value_date, description, channel,
       counterparty, debit, credit, balance, source, doc)

KBank e-statement row shape (pdftotext):
  01-11-26 11:50 หักบัญชี        2,967.41   2,338.29 Online Direct Debit  รายละเอียด...
Direction is resolved by balance delta (robust vs Thai keyword variants);
first row of a doc is anchored on the ยอดยกมา brought-forward balance.

Idempotent: rebuilds the txns table each run (docs are few thousand rows).
Usage: bank-tx-index.py [--alerts-only|--statements-only]
"""
import json, re, sqlite3, sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
PDF_DB = HOME / "bank-harvest" / "pdf-index.db"
ALERT_DIR = HOME / "bank-alerts"
OUT_DB = HOME / "bank-harvest" / "txns.db"

#  DD-MM-YY [HH:MM] <thai desc> <amount> <balance> <channel> <details>
ROW_RE = re.compile(
    r"^\s*(\d{2})-(\d{2})-(\d{2})\s+(?:(\d{1,2}):(\d{2})\s+)?"
    r"(.+?)\s{2,}([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+(\S.*?)\s{2,}(.*)$")
ACCT_RE = re.compile(r"เลขที่บัญชีเงินฝาก\s+([\d-]+)")
PERIOD_RE = re.compile(r"รอบระหว่างวันที่\s+(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})")
BFWD_RE = re.compile(r"ยอดยกมา\s+([\d,]+\.\d{2})")
# KPLUS/alert bodies: "Amount (THB): 26,750.00" + "Account Name: X"
AMT_RE = re.compile(r"Amount \(THB\):\s*([\d,]+\.\d{2})")
AMT_TH_RE = re.compile(r"จำนวนเงิน \(บาท\):\s*([\d,]+\.\d{2})")
NAME_RE = re.compile(r"Account Name:\s*(.{0,60}?)\s*(?:Amount|We wish|$)", re.S)
NAME_TH_RE = re.compile(r"ชื่อบัญชี:\s*(\S(?:[^\d]{0,50}))")
DATE_RE = re.compile(r"Transaction Date:\s*(\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})")
DATE_TH_RE = re.compile(r"วันที่ทำรายการ:\s*(\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})")

# TTB bank alert bodies (noreply@ttbbank.com) — different template:
#   จากบัญชี: XX1049              own acct = bare X-mask, no bank prefix
#   ไปยังบัญชี: KBANK: XX6572      counterparty carries BANK: prefix
#   ไปยังบัญชี: ttb: XX2043        own OTHER TTB account (ttb: prefix)
#   จำนวนเงิน: 8,000.00  /  ค่าธรรมเนียม: 0.00
#   วันที่ทำรายการ: 25 พ.ค. 65 - 18:58 น.   (Thai month + Buddhist yr)
TTB_FROM = re.compile(r"จากบัญชี\s*[:：]\s*([^\n]+)")
TTB_TO = re.compile(r"ไปยังบัญชี\s*[:：]\s*([^\n]+)")
TTB_AMT = re.compile(r"จำนวนเงิน\s*[:：]\s*([\d,]+\.\d{2})")
TTB_FEE = re.compile(r"ค่าธรรมเนียม\s*[:：]\s*([\d,]+\.\d{2})")
TTB_MEMO = re.compile(r"บันทึกช่วยจำ\s*[:：]\s*(.*)")
TTB_DATE = re.compile(
    r"วันที่ทำรายการ\s*[:：]\s*(\d{1,2})\s+(\S+?)\s+(\d{2})\s*-\s*"
    r"(\d{1,2}):(\d{2})")
TTB_MONTH = {"ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4, "พ.ค.": 5,
             "มิ.ย.": 6, "ก.ค.": 7, "ส.ค.": 8, "ก.ย.": 9, "ต.ค.": 10,
             "พ.ย.": 11, "ธ.ค.": 12}


def _ttb_own(ref):
    """True when a TTB alert account ref is one of Tony's own TTB
    accounts: bare 'XX####' or 'ttb: XX####'. Bank-prefixed refs
    (KBANK:/BAY:/etc.) are counterparties."""
    s = (ref or "").strip()
    s = re.sub(r"(?i)^ttb\s*:\s*", "", s)
    return re.match(r"^X{2}\d+$", s) is not None


def _ttb_acct(ref):
    s = (ref or "").strip()
    return re.sub(r"(?i)^ttb\s*:\s*", "", s)


def _ttb_date(text, fallback):
    m = TTB_DATE.search(text)
    if m:
        d, mon, yy, hh, mi = m.groups()
        mo = TTB_MONTH.get(mon.strip())
        if mo:
            be = int(yy) + 2500 if int(yy) < 100 else int(yy)
            return (f"{be - 543}-{mo:02d}-{int(d):02d} "
                    f"{int(hh):02d}:{mi}:00")
    return fallback

DEBIT_HINT = re.compile(r"หักบัญชี|ถอน|โอนออก|ชำระ|payment|debit", re.I)
CREDIT_HINT = re.compile(r"ฝาก|โอนเข้า|รับโอน|credit", re.I)


def num(s):
    return float(s.replace(",", ""))


def parse_statements():
    """Yield txn dicts from kasikorn FTS docs in pdf-index.db."""
    if not PDF_DB.exists():
        return
    con = sqlite3.connect(PDF_DB)
    rows = con.execute(
        "SELECT f.path, f.text FROM fts f JOIN docs d ON f.path=d.path "
        "WHERE d.bank='kasikorn' AND d.status='ok'").fetchall()
    con.close()
    for path, text in rows:
        acct = (ACCT_RE.search(text) or [None, ""])[1] if ACCT_RE.search(text) else ""
        per = PERIOD_RE.search(text)
        period = f"{per.group(1)}..{per.group(2)}" if per else ""
        prev_bal = None
        for m in BFWD_RE.finditer(text):
            prev_bal = num(m.group(1))
            break
        for ln, line in enumerate(text.splitlines()):
            r = ROW_RE.match(line)
            if not r:
                continue
            dd, mm, yy, hh, mi, desc, amt_s, bal_s, chan, det = r.groups()
            amt, bal = num(amt_s), num(bal_s)
            debit = credit = 0.0
            if prev_bal is not None:
                delta = round(bal - prev_bal, 2)
                if abs(delta - amt) < 0.02:
                    if delta >= 0:
                        credit = amt
                    else:
                        debit = amt
                elif delta >= 0:
                    credit = amt
                else:
                    debit = amt
            else:
                if CREDIT_HINT.search(desc) and not DEBIT_HINT.search(desc):
                    credit = amt
                else:
                    debit = amt
            posted = f"20{yy}-{mm}-{dd}"
            yield {
                "bank": "kasikorn", "account": acct, "posted_date": posted,
                "value_date": posted, "description": desc.strip(),
                "channel": chan.strip(), "counterparty": det.strip()[:200],
                "debit": debit, "credit": credit, "balance": bal,
                "source": "statement", "doc": f"{path}#L{ln}",
                "period": period}
            prev_bal = bal


def parse_ttb_alert(m):
    """TTB bank transfer-confirmation -> txn dicts (1 or 2 rows).

    Own accounts appear as bare 'XX####' masks (XX1049 primary,
    XX2043 secondary); counterparties carry a BANK: prefix. Internal
    own->own transfers emit a debit + a credit row so per-account flow
    stays balanced."""
    t = m.get("text") or ""
    am = TTB_AMT.search(t)
    if not am:
        return []
    amt = num(am.group(1))
    fee_m = TTB_FEE.search(t)
    fee = num(fee_m.group(1)) if fee_m else 0.0
    frm = (TTB_FROM.search(t) or [None, ""])[1].strip()
    to = (TTB_TO.search(t) or [None, ""])[1].strip()
    memo_m = TTB_MEMO.search(t)
    memo = (memo_m.group(1).strip() if memo_m else "")
    if memo in ("", "-"):
        memo = ""
    fb = (m.get("date") or "")[:10]
    dts = _ttb_date(t, fb)
    posted = dts[:10]
    subj = m.get("subject") or ""
    desc = subj[:200] + (f" — {memo[:120]}" if memo else "")
    doc = m.get("msgid", "")
    from_own, to_own = _ttb_own(frm), _ttb_own(to)
    rows = []
    base = {"bank": "ttb", "posted_date": posted, "value_date": posted,
            "description": desc, "channel": "alert",
            "source": "alert", "doc": doc}
    if from_own and to_own:
        rows.append({**base, "account": _ttb_acct(frm),
                     "counterparty": _ttb_acct(to),
                     "debit": amt, "credit": 0.0, "balance": None})
        rows.append({**base, "account": _ttb_acct(to),
                     "counterparty": _ttb_acct(frm),
                     "debit": 0.0, "credit": amt, "balance": None})
    elif from_own:
        rows.append({**base, "account": _ttb_acct(frm),
                     "counterparty": to[:200],
                     "debit": amt + fee, "credit": 0.0, "balance": None})
    elif to_own:
        rows.append({**base, "account": _ttb_acct(to),
                     "counterparty": frm[:200],
                     "debit": 0.0, "credit": amt, "balance": None})
    return rows


# Legacy Thanachart Bank alerts (onlinebanking@thanachart.co.th,
# pre-2021 merger into TMBThanachart -> ttb). Bilingual body; the
# English section carries full account numbers + a unique reference:
#   From account: 239-2-70438-8   (own — bank code 239 = Thanachart)
#   To account: 3402766572  /  To Bank: Kasikorn Bank PCL.
#   Amount: 5,000.00 THB  /  Fee/Commission: 0.00 THB
#   Transaction Date: 23 Apr 2019 3:35:36 PM
#   Reference no.: 1904230001961   <- unique per txn, use as doc
TC_FROM = re.compile(r"From account:\s*(\S+)", re.I)
TC_TO = re.compile(r"To account:\s*(\S+)", re.I)
TC_TOBANK = re.compile(r"To Bank:\s*(.+)", re.I)
TC_AMT = re.compile(r"Amount:\s*([\d,]+\.\d{2})", re.I)
TC_FEE = re.compile(r"Fee/Commission:\s*([\d,]+\.\d{2})", re.I)
TC_DATE = re.compile(
    r"Transaction Date:\s*(\d{1,2}\s+\w{3}\s+\d{4}\s+"
    r"\d{1,2}:\d{2}:\d{2}\s*[AP]M)", re.I)
TC_REF = re.compile(r"Reference no\.?[:：]?\s*([0-9A-Za-z-]+)", re.I)
# Thai fallbacks (same labels, Thai values)
TC_FROM_TH = re.compile(r"โอนเงินจากบัญชีเลขที่[:：]?\s*(\S+)")
TC_TO_TH = re.compile(r"เพื่อเข้าบัญชีเลขที่[:：]?\s*(\S+)")
TC_TOBANK_TH = re.compile(r"ธนาคารผู้รับโอน[:：]?\s*(.+)")
TC_AMT_TH = re.compile(r"จำนวนเงิน[:：]?\s*([\d,]+\.\d{2})")
TC_DATE_TH = re.compile(
    r"วันที่ทำรายการ[:：]?\s*(\d{1,2})\s+(\S+?)\s+(\d{4})\s+"
    r"(\d{1,2}):(\d{2}):(\d{2})\s*([AP]M)")
TC_BANK_NORM = {"kasikorn bank pcl.": "kasikorn", "kbank": "kasikorn",
                "krungthai bank": "ktb", "ktb": "ktb",
                "bangkok bank": "bangkokbank", "bbl": "bangkokbank",
                "siam commercial bank": "scb", "scb": "scb"}


def _tc_own(acct):
    """Own Thanachart account = bank code 239 prefix."""
    return bool(re.match(r"^239-", (acct or "").strip()))


def _tc_date(text, fallback):
    m = TC_DATE.search(text)
    if m:
        try:
            return datetime.strptime(m.group(1), "%d %b %Y %I:%M:%S %p") \
                .strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    m = TC_DATE_TH.search(text)
    if m:
        d, mon, yy, hh, mi, ss, ap = m.groups()
        mo = TTB_MONTH.get(mon.strip())
        if mo:
            be = int(yy)
            ce = be - 543 if be >= 2400 else be
            h = int(hh) % 12 + (12 if ap.upper() == "PM" else 0)
            return f"{ce}-{mo:02d}-{int(d):02d} {h:02d}:{mi}:{ss}"
    return fallback


def parse_thanachart_alert(m):
    """Legacy Thanachart Bank transfer result -> txn dict (0 or 1).

    All observed emails are outgoing from own acct 239-2-70438-8, but
    direction is resolved generically: a 239- account on the 'to' side
    flips it to a credit."""
    t = m.get("text") or ""
    if "โอนเงิน" not in (m.get("subject") or "") and \
            "Money Transfer" not in (m.get("subject") or ""):
        return []
    am = TC_AMT.search(t) or TC_AMT_TH.search(t)
    if not am:
        return []
    amt = num(am.group(1))
    fee_m = TC_FEE.search(t)
    fee = num(fee_m.group(1)) if fee_m else 0.0
    frm = ((TC_FROM.search(t) or TC_FROM_TH.search(t)) or
           [None, ""])[1].strip()
    to = ((TC_TO.search(t) or TC_TO_TH.search(t)) or
          [None, ""])[1].strip()
    tb_m = TC_TOBANK.search(t) or TC_TOBANK_TH.search(t)
    tobank = (tb_m.group(1).strip() if tb_m else "")
    bank_code = TC_BANK_NORM.get(tobank.lower(), tobank[:30])
    ref_m = TC_REF.search(t)
    ref = ref_m.group(1) if ref_m else ""
    fb = (m.get("date") or "")[:10]
    dts = _tc_date(t, fb)
    posted = dts[:10]
    subj = (m.get("subject") or "")[:200]

    def _cp(bank_, acct_):
        return (f"{bank_}:{acct_}" if bank_ else acct_ or "")[:200]

    counter = _cp(bank_code, to)
    doc = f"ref:{ref}" if ref else (m.get("msgid") or "")
    # direction: own acct on the FROM side -> debit; on TO side -> credit
    if _tc_own(to) and not _tc_own(frm):
        return [{"bank": "thanachart", "account": to,
                 "posted_date": posted, "value_date": posted,
                 "description": subj, "channel": "alert",
                 "counterparty": _cp(bank_code, frm),
                 "debit": 0.0, "credit": amt, "balance": None,
                 "source": "alert", "doc": doc, "period": ""}]
    return [{"bank": "thanachart", "account": frm or to,
             "posted_date": posted, "value_date": posted,
             "description": subj, "channel": "alert",
             "counterparty": counter[:200],
             "debit": amt + fee, "credit": 0.0, "balance": None,
             "source": "alert", "doc": doc, "period": ""}]


def parse_alerts():
    """Yield txn dicts from ~/bank-alerts/*.jsonl bodies (outgoing txns)."""
    if not ALERT_DIR.exists():
        return
    for jf in ALERT_DIR.glob("*.jsonl"):
        bank = jf.stem
        seen = set()  # jsonl can hold the same email 2-3x; UNIQUE can't
        # dedupe because alert rows carry balance=NULL — dedupe on
        # (doc, account, debit, credit) so own->own double legs survive
        for line in open(jf, errors="replace"):
            try:
                m = json.loads(line)
            except Exception:
                continue
            if bank == "ttb":
                cands = parse_ttb_alert(m)
            elif bank == "thanachart":
                cands = parse_thanachart_alert(m)
            else:
                cands = []
                t = m.get("text") or ""
                am = AMT_RE.search(t) or AMT_TH_RE.search(t)
                if am:
                    amt = num(am.group(1))
                    dt = DATE_RE.search(t) or DATE_TH_RE.search(t)
                    dts = dt.group(1) if dt else (m.get("date") or "")[:10]
                    if not re.match(r"\d{4}-\d{2}-\d{2}", dts):
                        dts = (m.get("date") or "")[:10]
                    nm = NAME_RE.search(t) or NAME_TH_RE.search(t)
                    counter = (nm.group(1).strip()[:200] if nm else "")
                    subj = m.get("subject") or ""
                    # KPLUS/alert confirmations are actions Tony initiated
                    # = money OUT
                    cands = [{
                        "bank": bank, "account": "",
                        "posted_date": dts[:10], "value_date": dts[:10],
                        "description": subj[:200], "channel": "alert",
                        "counterparty": counter, "debit": amt,
                        "credit": 0.0, "balance": None, "source": "alert",
                        "doc": m.get("msgid", ""), "period": ""}]
            for tx in cands:
                doc = tx.get("doc")
                if not doc:
                    yield tx
                    continue
                key = (doc, tx.get("account"),
                       tx.get("debit"), tx.get("credit"))
                if key in seen:
                    continue
                seen.add(key)
                yield tx


def main():
    alerts_only = "--alerts-only" in sys.argv
    stmts_only = "--statements-only" in sys.argv
    OUT_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(OUT_DB)
    con.execute("""CREATE TABLE IF NOT EXISTS txns(
        id INTEGER PRIMARY KEY, bank TEXT, account TEXT, posted_date TEXT,
        value_date TEXT, description TEXT, channel TEXT, counterparty TEXT,
        debit REAL, credit REAL, balance REAL, source TEXT, doc TEXT,
        UNIQUE(bank, posted_date, debit, credit, balance, doc))""")
    con.execute("DELETE FROM txns")
    n_s = n_a = 0
    if not alerts_only:
        for tx in parse_statements() or []:
            con.execute(
                "INSERT OR IGNORE INTO txns(bank,account,posted_date,value_date,"
                "description,channel,counterparty,debit,credit,balance,source,doc)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (tx["bank"], tx["account"], tx["posted_date"], tx["value_date"],
                 tx["description"], tx["channel"], tx["counterparty"],
                 tx["debit"], tx["credit"], tx["balance"], tx["source"],
                 tx["doc"]))
            n_s += 1
    if not stmts_only:
        for tx in parse_alerts() or []:
            con.execute(
                "INSERT OR IGNORE INTO txns(bank,account,posted_date,value_date,"
                "description,channel,counterparty,debit,credit,balance,source,doc)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (tx["bank"], tx["account"], tx["posted_date"], tx["value_date"],
                 tx["description"], tx["channel"], tx["counterparty"],
                 tx["debit"], tx["credit"], tx["balance"], tx["source"],
                 tx["doc"]))
            n_a += 1
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM txns").fetchone()[0]
    print(f"txns.db: {n_s} statement rows + {n_a} alert rows -> {total} total")


if __name__ == "__main__":
    main()
