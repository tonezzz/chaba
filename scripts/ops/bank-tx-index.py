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
import calendar, json, re, sqlite3, sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
PDF_DB = HOME / "bank-harvest" / "pdf-index.db"
ALERT_DIR = HOME / "bank-alerts"
OUT_DB = HOME / "bank-harvest" / "txns.db"

#  DD-MM-YY or DD-MM-YYYY [HH:MM] <thai desc> <amount> <balance> <channel> <details>
ROW_RE = re.compile(
    r"^\s*(\d{2})-(\d{2})-(\d{2,4})\s+(?:(\d{1,2}):(\d{2})\s+)?"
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


# Tony's known TTB accounts (verified via TTB Touch 2026-12-13). A
# 'ttb: XX####' counterparty outside this set is a third party's TTB
# account — debit only, no phantom credit leg.
TTB_OWN = {"XX1049", "XX2043"}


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
            posted = (f"{yy}-{mm}-{dd}" if len(yy) == 4
                      else f"20{yy}-{mm}-{dd}")
            yield {
                "bank": "kasikorn", "account": acct, "posted_date": posted,
                "value_date": posted, "description": desc.strip(),
                "channel": chan.strip(), "counterparty": det.strip()[:200],
                "debit": debit, "credit": credit, "balance": bal,
                "source": "statement", "doc": f"{path}#L{ln}",
                "period": period}
            prev_bal = bal


# ---- KBank e-Mail Statements 2008-2012 (gmail harvest, bank=
# 'kasikorn-legacy'): layout 'DD Mon YYYY  desc  amt  bal  channel refs'.
# Account masked XXX-2-#####-X in PDF; canonical full accts recovered
# from K-CyberBanking alert mails (xxx-x-#####-N reveals last digit).
KB_LEG_ACCT_RE = re.compile(r"เลขที่บัญชีเงินฝาก\s+XXX-2-(\d{5})-X")
KB_LEG_ACCT_MAP = {"76657": "340-2-76657-2", "08270": "340-2-08270-5",
                   "01396": "340-2-01396-2", "21705": "686-2-21705-3"}
KB_LEG_PERIOD_RE = re.compile(
    r"รอบระหว่างวันที่\s+(\d{2}\s+\w{3}\s+\d{4})\s*-\s*"
    r"(\d{2}\s+\w{3}\s+\d{4})")
KB_LEG_BFWD_RE = re.compile(r"ยอดยกมา/Beginning Balance\s+([\d,]+\.\d{2})")
KB_LEG_ROW_RE = re.compile(
    r"^\s*(\d{1,2}\s+[A-Z][a-z]{2}\s+\d{4})\s+(.*\S)\s+"
    r"([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s*(.*)$")
KB_LEG_MONTH = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
                "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}
KB_LEG_SKIP_RE = re.compile(
    r"Total|รวมรายการ|ขอบคุณ|Thank|ข้อมูลรายการ|Period|Account Type|"
    r"Statement of Account|Description|Withdrawal|Deposit|Outstanding|"
    r"Channel|Bank Use|Beginning Balance|ยอดยกมา|วัน เดือน|รายการ|"
    r"K-eMail|e-Maill?|Copyright|Page|^\s*\d+/\d+\s*$", re.I)


def _kb_leg_date(s):
    m = re.match(r"(\d{1,2})\s+(\w{3})\s+(\d{4})", s.strip())
    if not m:
        return s.strip()[:10]
    d, mon, y = m.groups()
    mo = KB_LEG_MONTH.get(mon)
    return f"{y}-{mo:02d}-{int(d):02d}" if mo else s.strip()[:10]


def parse_kbank_legacy_statements():
    """Yield txn dicts from legacy-layout K-eMail Statement docs inside
    bank='kasikorn' (2008-2012, acct masked XXX-2-#####-X). The current
    kasikorn parser's ROW_RE can't match 'DD Mon YYYY' rows so the two
    passes are disjoint. Direction from running-balance delta."""
    if not PDF_DB.exists():
        return
    con = sqlite3.connect(PDF_DB)
    rows = con.execute(
        "SELECT f.path, f.text FROM fts f JOIN docs d ON f.path=d.path "
        "WHERE d.bank IN ('kasikorn','kasikorn-legacy') "
        "AND d.status='ok' ORDER BY f.path").fetchall()
    con.close()
    seen_stmt = set()  # gdrive holds duplicate downloads of the same
    # statement period (suffix variants like -1w/-2Q/-zA) — same rows,
    # different doc key, so dedupe on (acct, period) here
    for path, text in rows:
        am = KB_LEG_ACCT_RE.search(text)
        if not am:
            continue  # not a legacy-layout doc
        acct = KB_LEG_ACCT_MAP.get(am.group(1), "")
        pm = KB_LEG_PERIOD_RE.search(text)
        period = (f"{_kb_leg_date(pm.group(1))}..{_kb_leg_date(pm.group(2))}"
                  if pm else "")
        skey = (acct, period or path.rsplit("/", 1)[-1][:6])
        if skey in seen_stmt:
            continue
        seen_stmt.add(skey)
        bf = KB_LEG_BFWD_RE.search(text)
        prev_bal = num(bf.group(1)) if bf else None
        # row blocks: dated line + short non-footer continuation lines
        # (pdftotext wraps long channel/description text onto next line)
        blocks = []  # [lineno, date, desc, amt, bal, extra]
        for ln, line in enumerate(text.splitlines()):
            r = KB_LEG_ROW_RE.match(line)
            if r:
                blocks.append([ln, r.group(1), r.group(2),
                               r.group(3), r.group(4), r.group(5)])
            elif blocks and line.strip() and \
                    not KB_LEG_SKIP_RE.search(line) and \
                    len(line.strip()) < 80:
                blocks[-1][5] += " " + line.strip()
        for ln, dts, desc, amt_s, bal_s, extra in blocks:
            amt, bal = num(amt_s), num(bal_s)
            debit = credit = 0.0
            if prev_bal is not None:
                delta = round(bal - prev_bal, 2)
                if delta >= 0:
                    credit = amt
                else:
                    debit = amt
            yield {
                "bank": "kasikorn", "account": acct,
                "posted_date": _kb_leg_date(dts),
                "value_date": _kb_leg_date(dts),
                "description": re.sub(r"\s+", " ", desc).strip()[:200],
                "channel": "K-eMail Statement",
                "counterparty": re.sub(r"\s+", " ", extra).strip()[:200],
                "debit": debit, "credit": credit, "balance": bal,
                "source": "statement", "doc": f"{path}#L{ln}",
                "period": period}
            prev_bal = bal


# ---- Bangkok Bank CreditAdvice (BIZ iBanking transfer advices) ----
# One txn per PDF: money OUT of the masked BBL sending account to an
# external receiving account. English field labels survive pdftotext;
# the Thai labels are font-mojibake and unused. The TC_* terms docs in
# the same bank bucket lack the field block -> yield nothing.
BBL_STMT_REF = re.compile(r"Bank Reference No\.\s*:?\s*(\d+)")
BBL_STMT_SEND = re.compile(r"Sending Account No\.\s*:?\s*(\S+)")
BBL_STMT_RECV = re.compile(r"Receiving Account No\.\s*:?\s*(\S+)")
BBL_STMT_BANK = re.compile(r"Beneficiary Bank\s*:\s*(\S+)")
BBL_STMT_DATE = re.compile(r"Payment Date\s*:\s*(\d{2}/\d{2}/\d{4})")
BBL_STMT_AMT = re.compile(r"Net Amount[^:\n]*:\s*([\d,]+\.\d{2})")
BBL_STMT_BEHALF = re.compile(r"on behalf of\s+(.+?)\s*:-", re.I)


def parse_bbl_statements():
    """Yield txn dicts from bangkokbank CreditAdvice PDFs (one outbound
    BIZ iBanking transfer per doc)."""
    if not PDF_DB.exists():
        return
    con = sqlite3.connect(PDF_DB)
    rows = con.execute(
        "SELECT f.path, f.text FROM fts f JOIN docs d ON f.path=d.path "
        "WHERE d.bank='bangkokbank' AND d.status='ok'").fetchall()
    con.close()
    for path, text in rows:
        if "Bank Reference No." not in text:
            continue
        ref_m = BBL_STMT_REF.search(text)
        send_m = BBL_STMT_SEND.search(text)
        amt_m = BBL_STMT_AMT.search(text)
        date_m = BBL_STMT_DATE.search(text)
        if not (ref_m and send_m and amt_m and date_m):
            continue
        recv_m = BBL_STMT_RECV.search(text)
        bank_m = BBL_STMT_BANK.search(text)
        bank_tok = bank_m.group(1).strip() if bank_m else ""
        bank_slug = TC_BANK_NORM.get(bank_tok.lower(), bank_tok)
        cp = f"{bank_slug}:{recv_m.group(1)}" if recv_m else bank_slug
        behalf = BBL_STMT_BEHALF.search(text)
        who = re.sub(r"\s+", " ", behalf.group(1)).strip() if behalf else ""
        desc = "BIZ iBanking transfer" + \
            (f" on behalf of {who}" if who else "")
        d, mo, y = date_m.group(1).split("/")
        yield {
            "bank": "bangkokbank", "account": send_m.group(1)[:60],
            "posted_date": f"{y}-{mo}-{d}", "value_date": f"{y}-{mo}-{d}",
            "description": desc[:200], "channel": "CreditAdvice",
            "counterparty": cp[:200], "debit": num(amt_m.group(1)),
            "credit": 0.0, "balance": None, "source": "statement",
            "doc": f"bblref:{ref_m.group(1)}", "period": ""}


# ---- KKP (Kiatnakin Phatra) DEP002 deposit-account statements ----
# 'STATEMENT OF DEPOSIT ACCOUNT': one row per TRN-code entry —
#   DD/MM/YYYY  CODE  [debit] [credit] balance br-code channel
# The amount sits in either the debit or credit column; direction is
# resolved by running-balance delta like the kasikorn parser. DEP008
# (dormant-fee notice), ICARDPR and account-form docs lack the
# statement marker -> skipped.
KKP_STMT_GATE = "STATEMENT OF DEPOSIT ACCOUNT"
KKP_ACCT_RE = re.compile(r"เลขที่บัญชี\s+(\d{6,})")
KKP_ACCT_RE_EN = re.compile(r"\b(\d{10})\b")
KKP_PERIOD_RE = re.compile(
    r"\b(\d{1,2})\s+(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)"
    r"\s+(\d{4})\b")
KKP_ROW_RE = re.compile(r"^\s*(\d{1,2}/\d{1,2}/\d{4})\s+([A-Z/]{1,4})\s*(.*)$")
KKP_NUM_RE = re.compile(r"(-?[\d,]+\.\d{2})")
KKP_MONTH = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
             "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
KKP_TRN_DESC = {
    "B/F": "Balance Forward", "INT": "Interest", "ADJ": "Adjustment",
    "CDP": "Cash Deposit", "TRF": "Inward Fund Transfer",
    "BAJ": "Backdate Adjustment", "XDP": "Deposit by Transfer",
    "XWD": "Withdrawal by Transfer", "COR": "Error Correction",
    "HQD": "House Cheque Deposit", "QWD": "Withdrawal by Cash/Cheque",
    "XWC": "Closing by Transfer", "CQD": "Local Cheque Deposit",
    "RTC": "Cheque Return", "CWC": "Closing by Cash",
    "XDN": "Deposit by Transfer (No Book)",
    "XWN": "Withdrawal by Transfer (No Book)", "COM": "Fee Charge",
    "REV": "Void Bill Payment", "TAX": "Tax", "PPI": "PromptPay In"}
# codes that move money OUT when the balance delta can't decide
KKP_TRN_DEBIT = {"COM", "TAX", "XWN", "XWD", "QWD", "RTC", "XWC",
                 "CWC", "REV"}


def parse_kkp_statements():
    """Yield txn dicts from kkp DEP002 'Statement of Deposit Account'
    PDFs (bank='kkp', status='ok')."""
    if not PDF_DB.exists():
        return
    con = sqlite3.connect(PDF_DB)
    rows = con.execute(
        "SELECT f.path, f.text FROM fts f JOIN docs d ON f.path=d.path "
        "WHERE d.bank='kkp' AND d.status='ok'").fetchall()
    con.close()
    for path, text in rows:
        if KKP_STMT_GATE not in text:
            continue
        acct = ""
        am = KKP_ACCT_RE.search(text)
        if am:
            acct = am.group(1)
        else:
            am = KKP_ACCT_RE_EN.search(text[:4000])
            if am:
                acct = am.group(1)
        pm = KKP_PERIOD_RE.search(text)
        period = (f"{pm.group(3)}-{KKP_MONTH[pm.group(2)]:02d}"
                  if pm else "")
        prev_bal = None
        for ln, line in enumerate(text.splitlines()):
            r = KKP_ROW_RE.match(line)
            if not r:
                continue
            dts, code, rest = r.groups()
            nums = KKP_NUM_RE.findall(rest)
            if code == "B/F":
                if nums:
                    prev_bal = num(nums[-1])
                continue
            if len(nums) < 2:
                continue  # zero-amount rows carry only the balance
            bal = num(nums[-1])
            amounts = [num(x) for x in nums[:-1]]
            amt = amounts[0]
            if len(amounts) > 1 and prev_bal is not None:
                # both debit+credit columns filled — pick the leg that
                # explains the balance delta
                delta = round(bal - prev_bal, 2)
                amt = min(amounts, key=lambda a: abs(abs(delta) - a))
            debit = credit = 0.0
            if prev_bal is not None:
                delta = round(bal - prev_bal, 2)
                if delta > 0:
                    credit = amt
                elif delta < 0:
                    debit = amt
                else:
                    if code in KKP_TRN_DEBIT:
                        debit = amt
                    else:
                        credit = amt
            else:
                if code in KKP_TRN_DEBIT:
                    debit = amt
                else:
                    credit = amt
            d, mo, y = dts.split("/")
            posted = f"{y}-{int(mo):02d}-{int(d):02d}"
            desc = f"{code} {KKP_TRN_DESC.get(code, '')}".strip()
            chan = rest.split()[-1] if rest.split() else ""
            yield {
                "bank": "kkp", "account": acct,
                "posted_date": posted, "value_date": posted,
                "description": desc[:200], "channel": chan[:60],
                "counterparty": "", "debit": debit, "credit": credit,
                "balance": bal, "source": "statement",
                "doc": f"{path}#L{ln}", "period": period}
            prev_bal = bal


# ---- Thanachart Securities (TNS) statement docs ----
# bank='thanachart-sec'/'thanachartsec' ok-docs triage:
#   'Monthly Statement of Account' (M007)         -> cash-movement
#     aggregates per account (deposit/withdrawal, sell/buy, interest,
#     lending/borrowing fees)
#   'Cash Deposit / Cash Withdrawal Slip' (D021)  -> single cash txn
#   'Confirmation Note / Receipt / Tax Invoice'
#     (D007/D008)                                 -> net cash settlement
# Skipped as non-statement: M008 WHT certificates (ภ.ง.ด.), D024
# securities transfer slips (shares, no cash), D029 personal-data
# change notices, TSD_* letters, thanachartsec research/factsheet docs.
TNS_ACCT_RE = re.compile(r"เลขที่บัญชี\s+(\d{2}-\d{6}-\d)")
# confirmation/slip docs put the account on the 'Account No.' line;
# the oldest D007s put it beside the Confirmation Note title instead
TNS_ACCT_RE_EN = re.compile(r"Account No\.?\s+(\d{2}-\d{6}-\d|\d{6}-\d)")
TNS_ACCT_RE_ANY = re.compile(r"\b(\d{2}-\d{6}-\d)\b")
TNS_DOCNO_RE = re.compile(r"\b((?:CN|DN)-20\d{6}-\d+)\b")
TNS_SETTLE_DATE = re.compile(r"วันที่ครบกำหนดชำระเงิน\s+(\d{2}/\d{2}/\d{4})")
TNS_TRADE_DATE = re.compile(r"วันที่ซื้อ/ขาย\s+(\d{2}/\d{2}/\d{4})")
TNS_NET_PAID = re.compile(r"ลูกค้าจ่ายเงินสุทธิ\s+(-?[\d,]+\.\d{2})")
TNS_NET_PAID_EN = re.compile(r"Net Customer Paid\s+(-?[\d,]+\.\d{2})")
TNS_NET_RECV = re.compile(r"ลูกค้ารับเงินสุทธิ\s+(-?[\d,]+\.\d{2})")
TNS_NET_RECV_EN = re.compile(r"Net Customer Received\s+(-?[\d,]+\.\d{2})")
TNS_CASH_CF = re.compile(r"Cash Balance C/F\s+(-?[\d,]+\.\d{2})")
TNS_SLIP_RE = re.compile(
    r"(\d{2}-\d{6}-\d|\d{6}-\d)\s+.*?(ฝาก\s*/\s*Deposit|ถอน\s*/\s*Withdrawal)"
    r"\s+(.*?)\s+(\d{2}/\d{2}/\d{4})\s+(-?[\d,]+\.\d{2})\s*$")
TNS_MONTH_RE = re.compile(r"For the Month of\s+(\d{2})/(\d{4})")
TNS_NUM3_RE = re.compile(
    r"(-?[\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s*$")
TNS_EN_LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z /&()+\-']{2,70}$")


def _dmy_d(s):
    """'DD/MM/YYYY' -> 'YYYY-MM-DD'."""
    d, mo, y = s.split("/")
    return f"{y}-{int(mo):02d}-{int(d):02d}"


def _tns_doc_period(iso):
    return iso[:7] if iso else ""


def _parse_tns_confirmation(path, text):
    """D007/D008 trade confirmation -> one row: net cash settlement."""
    am = (TNS_ACCT_RE.search(text) or TNS_ACCT_RE_EN.search(text)
          or TNS_ACCT_RE_ANY.search(text))
    if not am:
        return []
    acct = am.group(1)
    nm = TNS_DOCNO_RE.search(text)
    doc = f"tnsdoc:{nm.group(1)}" if nm else path
    dm = TNS_SETTLE_DATE.search(text) or TNS_TRADE_DATE.search(text)
    if not dm:
        return []
    posted = _dmy_d(dm.group(1))
    paid_m = TNS_NET_PAID.search(text) or TNS_NET_PAID_EN.search(text)
    recv_m = TNS_NET_RECV.search(text) or TNS_NET_RECV_EN.search(text)
    paid = num(paid_m.group(1)) if paid_m else 0.0
    recv = num(recv_m.group(1)) if recv_m else 0.0
    if paid <= 0 and recv <= 0:
        return []
    cf = TNS_CASH_CF.search(text)
    bal = num(cf.group(1)) if cf else None
    return [{
        "bank": "set", "account": acct, "posted_date": posted,
        "value_date": posted,
        "description": f"TNS trade confirmation {nm.group(1)}"
                       if nm else "TNS trade confirmation",
        "channel": "confirmation",
        "counterparty": "", "debit": paid, "credit": recv,
        "balance": bal, "source": "statement", "doc": doc,
        "period": _tns_doc_period(posted)}]


def _parse_tns_slip(path, text):
    """D021 cash deposit/withdrawal slip -> one row."""
    for line in text.splitlines():
        m = TNS_SLIP_RE.search(line)
        if not m:
            continue
        acct, ttype, detail, dts, amt_s = m.groups()
        incoming = "Deposit" in ttype
        amt = num(amt_s)
        posted = _dmy_d(dts)
        return [{
            "bank": "set", "account": acct, "posted_date": posted,
            "value_date": posted,
            "description": ("Cash Deposit" if incoming
                            else "Cash Withdrawal") + " slip",
            "channel": "slip",
            "counterparty": re.sub(r"\s+", " ", detail).strip()[:200],
            "debit": 0.0 if incoming else amt,
            "credit": amt if incoming else 0.0,
            "balance": None, "source": "statement", "doc": path,
            "period": _tns_doc_period(posted)}]
    return []


def _parse_tns_monthly(path, text):
    """M007 Monthly Statement of Account -> one row per nonzero
    cash-movement category per account (aggregates, not per-txn)."""
    pm = TNS_MONTH_RE.search(text)
    if not pm:
        return []
    period = f"{pm.group(2)}-{int(pm.group(1)):02d}"
    last = calendar.monthrange(int(pm.group(2)), int(pm.group(1)))[1]
    posted = f"{pm.group(2)}-{pm.group(1)}-{last:02d}"
    out = []
    acct = ""
    in_cash = False
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        am = TNS_ACCT_RE.search(line)
        if am:
            acct = am.group(1)
            in_cash = False
        if "Cash Statement" in line:
            in_cash = True
        if in_cash and ("Cash Balance C/F" in line or "ยอดเงินยกไป" in line):
            in_cash = False
        if in_cash and "ยอดเงินยกมา" not in line and "B/F" not in line:
            nm = TNS_NUM3_RE.search(line)
            if nm:
                in_v, out_v, _net = (num(x) for x in nm.groups())
                if in_v or out_v:
                    row_i = i
                    desc = re.sub(r"\s+", " ",
                                  line[:nm.start()]).strip(" /")
                    j = i + 1
                    if j < len(lines):
                        nxt = lines[j].strip()
                        if TNS_EN_LABEL_RE.match(nxt) and \
                                not TNS_NUM3_RE.search(nxt):
                            desc = f"{desc} / {nxt}".strip(" /")
                            i = j
                    out.append({
                        "bank": "set", "account": acct,
                        "posted_date": posted, "value_date": posted,
                        "description": desc[:200],
                        "channel": "monthly-statement",
                        "counterparty": "",
                        "debit": out_v, "credit": in_v,
                        "balance": None, "source": "statement",
                        "doc": f"{path}#L{row_i}", "period": period})
        i += 1
    return out


def parse_tns_sec_statements():
    """Yield txn dicts from statement-bearing thanachart-sec PDFs.

    Content-gated per doc: monthly statements, cash deposit/withdrawal
    slips and trade confirmations parse; WHT certificates, securities
    transfer slips, data-change notices, letters and research docs
    yield nothing."""
    if not PDF_DB.exists():
        return
    con = sqlite3.connect(PDF_DB)
    rows = con.execute(
        "SELECT f.path, f.text FROM fts f JOIN docs d ON f.path=d.path "
        "WHERE d.bank IN ('thanachart-sec','thanachartsec') "
        "AND d.status='ok' ORDER BY f.path").fetchall()
    con.close()
    seen_docs = set()    # tnsdoc: numbers — re-downloads of same slip
    seen_periods = set()  # M007 monthly statements dedupe on stmt month
    for path, text in rows:
        if "Monthly Statement of Account" in text:
            got = _parse_tns_monthly(path, text)
            # dedupe on the statement month (parsed period, else the
            # YYYYMMDD embedded in the TNS_M007_ filename)
            mk = got[0]["period"] if got else ""
            if not mk:
                fm = re.search(r"TNS_M007_(\d{4})(\d{2})\d{2}",
                               path.rsplit("/", 1)[-1])
                if fm:
                    mk = f"{fm.group(1)}-{fm.group(2)}"
            if mk:
                if mk in seen_periods:
                    continue
                seen_periods.add(mk)
            for tx in got:
                yield tx
        elif "Cash Deposit / Cash Withdrawal Slip" in text:
            for tx in _parse_tns_slip(path, text):
                if tx["doc"] in seen_docs:
                    continue
                seen_docs.add(tx["doc"])
                yield tx
        elif "Confirmation Note / Receipt / Tax Invoice" in text:
            for tx in _parse_tns_confirmation(path, text):
                if tx["doc"] in seen_docs:
                    continue
                seen_docs.add(tx["doc"])
                yield tx


# ---- K-CyberBanking alerts 2009-2011 (gmail harvest -> kbank-legacy.jsonl)
# TH label/value lines, values may sit on the next line after ':'.
#   วันที่ทำรายการ(โอน): DD/MM/YYYY HH:MM:SS AM|PM.
#   หมายเลขอ้างอิง: TRTR…/BILR…/KBKR…
#   โอนเงินจากบัญชี|ชำระเงินจากบัญชี|จากบัญชี: <acct> [nickname]
#   เพื่อเข้าบัญชี(?!บริษัท): <acct> [payee name]
#   เพื่อเข้าบัญชีบริษัท: <biller>   /   เพื่อชำระบัตรเครดิตเลขที่: <card>
#   บัญชีผู้รับโอน: <full acct> + ชื่อผู้โอน: <sender>  -> incoming
#   จำนวนเงิน (บาท): N  /  ค่าธรรมเนียม (บาท): N  /  บันทึก(ของท่าน|ช่วยจำ)
KB_AL_DATE = re.compile(
    r"วันที่(?:ทำรายการโอน|ทำรายการ|กำหนดชำระเงิน)\s*:?\s*"
    r"(\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}:\d{2}\s*[AP]\.?M\.?|"
    r"\d{1,2}/\d{1,2}/\d{4})")
KB_AL_AMT = re.compile(r"จำนวนเงิน\s*\(บาท\)\s*:?\s*([\d,]+\.\d{2})")
KB_AL_FEE = re.compile(r"ค่าธรรมเนียม\s*\(บาท\)\s*:?\s*([\d,]+\.\d{2})")
KB_AL_REF = re.compile(r"หมายเลขอ้างอิง\s*:?\s*([A-Z0-9]+)")
KB_AL_TH_SUBJ = re.compile(r"เรื่อง\s+(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_FROM = re.compile(
    r"(?:โอนเงินจากบัญชี|ชำระเงินจากบัญชี|จากบัญชี)\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_TO = re.compile(r"เพื่อเข้าบัญชี(?!บริษัท)\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_BILLTO = re.compile(r"เพื่อเข้าบัญชีบริษัท\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_CARD = re.compile(r"เพื่อชำระบัตรเครดิตเลขที่\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_RECV = re.compile(r"บัญชีผู้รับโอน\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_SENDER = re.compile(r"ชื่อผู้โอน\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_RECV_MEMO = re.compile(r"ข้อความจากผู้โอน\s*:?\s*(?![^\n:]{2,40}:)([^\n:]*)")
KB_AL_PAYEE = re.compile(r"ชื่อบัญชี\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_IBANK = re.compile(r"ธนาคารของบัญชีผู้รับโอน\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_REGNAME = re.compile(r"ชื่อเจ้าของบัญชีในฐานข้อมูล\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_AL_MEMO = re.compile(r"บันทึก(?:ของท่าน|ช่วยจำ)\s*:?\s*(?![^\n:]{2,40}:)([^\n:]*)")
KB_AL_PAYDATE = re.compile(r"วันที่กำหนดชำระเงิน\s*:?\s*(\d{1,2}/\d{1,2}/\d{4})")
# masked/partial accts seen in alerts -> canonical full acct
KB_AL_ACCT_NORM = {
    "###-2-76657-#": "340-2-76657-2", "xxx-x-76657-2": "340-2-76657-2",
    "###-2-08270-#": "340-2-08270-5", "xxx-x-08270-5": "340-2-08270-5",
    "###-2-01396-#": "340-2-01396-2", "xxx-x-01396-2": "340-2-01396-2",
}
KB_AL_OWN = set(KB_AL_ACCT_NORM.values())


def _kb_al_acct(val):
    """'###-2-76657-#', 'xxx-x-76657-2 Salary', '340-2-85414-5 Name'
    -> (canonical_acct, alias_or_name)."""
    s = (val or "").strip()
    parts = s.split(None, 1)
    acct = parts[0] if parts else ""
    alias = parts[1].strip() if len(parts) > 1 else ""
    return KB_AL_ACCT_NORM.get(acct, acct), alias


def _kb_al_dt(s):
    """'13/12/2011 05:49:31 PM.' or '25/7/2011' -> ISO."""
    s = (s or "").strip().rstrip(".")
    m = re.match(
        r"(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2}):(\d{2})\s*"
        r"([AP])\.?M?", s, re.I)
    if m:
        d, mo, y, hh, mi, ss, ap = m.groups()
        h = int(hh) % 12 + (12 if ap.upper() == "P" else 0)
        return f"{y}-{int(mo):02d}-{int(d):02d} {h:02d}:{mi}:{ss}"
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        d, mo, y = m.groups()
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    return s[:10]


def parse_kbank_legacy_alert(m):
    """K-CyberBanking 2009-2011 alert body -> txn dicts.

    Direction: 'บัญชีผู้รับโอน'+'ชื่อผู้โอน' = incoming credit; own-xfer
    (masked to-acct in own set) emits debit+credit legs; everything else
    with a from-account = debit amt+fee."""
    t = m.get("text") or m.get("body") or ""
    subj = m.get("subject") or ""
    if "cyber" not in t.lower():
        return []
    am = KB_AL_AMT.search(t)
    if not am:
        return []
    amt = num(am.group(1))
    fee_m = KB_AL_FEE.search(t)
    fee = num(fee_m.group(1)) if fee_m else 0.0
    ref_m = KB_AL_REF.search(t)
    doc = f"kbref:{ref_m.group(1)}" if ref_m else \
        (m.get("msgid") or m.get("id") or "")
    th = KB_AL_TH_SUBJ.search(t)
    desc = re.sub(r"\s+", " ", th.group(1)).strip()[:200] if th else subj[:200]
    memo_m = KB_AL_MEMO.search(t)
    memo = memo_m.group(1).strip() if memo_m else ""
    if memo and memo not in ("-", "''", '""'):
        desc += f" — {memo[:80]}"

    def _row(acct, dts, debit, credit, counter):
        return {"bank": "kasikorn", "account": acct[:60],
                "posted_date": dts[:10], "value_date": dts[:10],
                "description": desc, "channel": "alert",
                "counterparty": counter[:200], "debit": debit,
                "credit": credit, "balance": None, "source": "alert",
                "doc": doc, "period": ""}

    # ---- incoming: money TO Tony's account ----
    recv_m = KB_AL_RECV.search(t)
    sender_m = KB_AL_SENDER.search(t)
    if recv_m and sender_m:
        acct, _ = _kb_al_acct(recv_m.group(1))
        sender = sender_m.group(1).strip()
        rm = KB_AL_RECV_MEMO.search(t)
        rmemo = rm.group(1).strip() if rm else ""
        cp = sender + (f" — {rmemo}" if rmemo else "")
        d_m = KB_AL_DATE.search(t)
        dts = _kb_al_dt(d_m.group(1)) if d_m else (m.get("date") or "")[:10]
        return [_row(acct, dts, 0.0, amt, cp)]

    # ---- own fields ----
    from_m = KB_AL_FROM.search(t)
    if not from_m:
        return []
    from_acct, from_alias = _kb_al_acct(from_m.group(1))

    # scheduled KBank credit-card payment -> use scheduled pay date
    if KB_AL_CARD.search(t):
        card, _ = _kb_al_acct(KB_AL_CARD.search(t).group(1))
        d_m = KB_AL_PAYDATE.search(t) or KB_AL_DATE.search(t)
        dts = _kb_al_dt(d_m.group(1)) if d_m else (m.get("date") or "")[:10]
        return [_row(from_acct, dts, amt + fee, 0.0,
                     f"KBank card {card} {from_alias}".strip())]

    # interbank: has receiving-bank label
    ib_m = KB_AL_IBANK.search(t)
    if ib_m:
        to_m = KB_AL_TO.search(t)
        to_val = to_m.group(1).strip() if to_m else ""
        to_tok = to_val.split(None, 1)
        to_acct = to_tok[0] if to_tok else ""
        to_name = to_tok[1].strip() if len(to_tok) > 1 else ""
        rn_m = KB_AL_REGNAME.search(t)
        rn = rn_m.group(1).strip() if rn_m else ""
        bank = ib_m.group(1).strip()
        cp = " ".join(x for x in (bank, to_acct, to_name, rn) if x)
        d_m = KB_AL_DATE.search(t)
        dts = _kb_al_dt(d_m.group(1)) if d_m else (m.get("date") or "")[:10]
        return [_row(from_acct, dts, amt + fee, 0.0, cp)]

    # bill payment to a company
    bill_m = KB_AL_BILLTO.search(t)
    if bill_m:
        d_m = KB_AL_DATE.search(t)
        dts = _kb_al_dt(d_m.group(1)) if d_m else (m.get("date") or "")[:10]
        return [_row(from_acct, dts, amt + fee, 0.0,
                     bill_m.group(1).strip()[:200])]

    # own<->own or third-party transfer
    to_m = KB_AL_TO.search(t)
    if to_m:
        to_acct, to_alias = _kb_al_acct(to_m.group(1))
        payee_m = KB_AL_PAYEE.search(t)
        payee = payee_m.group(1).strip() if payee_m else ""
        d_m = KB_AL_DATE.search(t)
        dts = _kb_al_dt(d_m.group(1)) if d_m else (m.get("date") or "")[:10]
        if to_acct in KB_AL_OWN or "#" in to_m.group(1) or \
                to_m.group(1).strip().startswith("x"):
            # own->own: debit on source, credit on dest
            cp_to = f"{to_acct} {payee or to_alias}".strip()
            cp_from = f"{from_acct} {from_alias}".strip()
            return [_row(from_acct, dts, amt + fee, 0.0, cp_to),
                    _row(to_acct, dts, 0.0, amt, cp_from)]
        cp = " ".join(x for x in (to_acct, payee or to_alias) if x)
        return [_row(from_acct, dts, amt + fee, 0.0, cp)]
    return []


# ---- modern K-PLUS / K-Mobile Banking PLUS alerts (2013+) ----
# Same bilingual Thai+English layout as the legacy cyber alerts but
# different labels: ref = เลขที่รายการ / Transaction Number, balance =
# ยอดถอนได้ / Available Balance (THB), masked accts like 'xxx-x-x6657-x'
# or 'XXX-2-76657-X'. All observed modern alerts are outbound (debit) —
# K-PLUS only mails Tony about actions he initiated.
KB_PLUS_AMT = re.compile(
    r"(?:จำนวนเงิน\s*\(บาท\)|Amount\s*\(THB\))\s*:?\s*([\d,]+\.\d{2})")
KB_PLUS_FEE = re.compile(
    r"(?:ค่าธรรมเนียม\s*\(บาท\)|Fee\s*\(THB\))\s*:?\s*([\d,]+\.\d{2})")
KB_PLUS_BAL = re.compile(
    r"(?:ยอดถอนได้\s*\(บาท\)|Available Balance\s*\(THB\))\s*:?\s*"
    r"([\d,]+\.\d{2})")
KB_PLUS_REF = re.compile(
    r"(?:เลขที่รายการ|Transaction Number)\s*:?\s*([A-Z0-9]+)", re.I)
KB_PLUS_DATE = re.compile(
    r"(?:วันที่ทำรายการ|Transaction Date)\s*:?\s*"
    r"(\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2}:\d{2})?)")
KB_PLUS_FROM = re.compile(
    r"(?:โอนเงินจากบัญชี|ชำระเงินจากบัญชี|เติมเงินจากบัญชี|"
    r"Paid From Account|From Account)\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_PLUS_TOBANK = re.compile(
    r"(?:ธนาคารผู้รับเงิน|To Bank)\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_PLUS_COMPANY = re.compile(
    r"(?:เพื่อเข้าบัญชีบริษัท|Company Name)\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_PLUS_TOACCT = re.compile(
    r"(?:เพื่อเข้าบัญชี(?!บริษัท)|To Account)\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_PLUS_PAYEE = re.compile(
    r"(?:ชื่อบัญชี|ชื่อผู้รับเงิน|ชื่อ Wallet|Account Name)"
    r"\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
KB_PLUS_PP = re.compile(r"ให้รหัสพร้อมเพย์\s*:?\s*([^\n:]+)")
KB_PLUS_WALLET = re.compile(r"Wallet ID\s*:?\s*(?![^\n:]{2,40}:)([^\n:]+)")
# masked acct -> canonical account number. K-PLUS masks reveal only
# trailing digits (xxx-x-x6657-x, XXX-2-76657-X), so match by suffix.
KB_PLUS_ACCTS = {"76657": "340-2-76657-2", "08270": "340-2-08270-5",
                 "21705": "686-2-21705-3", "01396": "340-2-01396-2"}


def _kb_plus_acct(val):
    """'xxx-x-x6657-x Name', 'XXX-2-76657-X', '340-2-76657-2 Name'
    -> (canonical_acct, alias)."""
    s = (val or "").strip()
    parts = s.split(None, 1)
    tok = parts[0] if parts else ""
    alias = parts[1].strip() if len(parts) > 1 else ""
    if re.fullmatch(r"\d+(?:-\d+)*", tok):
        return tok, alias
    vis = re.sub(r"\D", "", tok)
    if vis:
        for num, canon in KB_PLUS_ACCTS.items():
            if num.endswith(vis) or vis.endswith(num):
                return canon, alias
    return tok, alias


def parse_kbank_modern_alert(m):
    """K-PLUS transaction alert -> txn dict (outbound debit only).

    '(Success)' subjects only — failures moved no money, and non-txn
    'Result of' mail (registrations, profile updates) lacks the required
    date/ref/account/amount fields."""
    subj = m.get("subject") or ""
    if "Result of" not in subj or "Success" not in subj:
        return []
    t = m.get("text") or m.get("body") or ""
    am = KB_PLUS_AMT.search(t)
    rm = KB_PLUS_REF.search(t)
    fm = KB_PLUS_FROM.search(t)
    dm = KB_PLUS_DATE.search(t)
    if not (am and rm and fm and dm):
        return []
    amt = num(am.group(1))
    fee_m = KB_PLUS_FEE.search(t)
    fee = num(fee_m.group(1)) if fee_m else 0.0
    bal_m = KB_PLUS_BAL.search(t)
    bal = num(bal_m.group(1)) if bal_m else None
    acct, _alias = _kb_plus_acct(fm.group(1))
    dts = _kb_al_dt(dm.group(1))
    th = KB_AL_TH_SUBJ.search(t)
    desc = re.sub(r"\s+", " ", th.group(1)).strip()[:200] if th else subj[:200]

    def _fld(pat):
        mm = pat.search(t)
        return re.sub(r"\s+", " ", mm.group(1)).strip() if mm else ""

    cp = " ".join(x for x in (
        _fld(KB_PLUS_COMPANY), _fld(KB_PLUS_TOBANK), _fld(KB_PLUS_TOACCT),
        _fld(KB_PLUS_PAYEE), _fld(KB_PLUS_PP), _fld(KB_PLUS_WALLET)) if x)
    doc = f"kplusref:{rm.group(1)}" if rm else (m.get("msgid") or "")
    return [{"bank": "kasikorn", "account": acct[:60],
             "posted_date": dts[:10], "value_date": dts[:10],
             "description": desc, "channel": "alert",
             "counterparty": cp[:200], "debit": amt + fee,
             "credit": 0.0, "balance": bal, "source": "alert",
             "doc": doc, "period": ""}]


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
    from_own = _ttb_own(frm)
    to_own = _ttb_acct(to) in TTB_OWN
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


# Tony's only observed Thanachart account (full number in alert
# bodies). Other 239- accounts — his unknown seconds or third parties'
# — are counterparties, not own.
TC_OWN = {"239-2-70438-8"}


def _tc_own(acct):
    return (acct or "").strip() in TC_OWN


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


# Krungthai NEXT alerts (internet@krungthai.com etc). Modern English
# template:
#   Transaction date : 03/11/2026 14:41:10   (DD/MM/YYYY)
#   Reference no. : A42b7d2ca101b4838        (unique per txn)
#   From : NAME / Account number : Krungthai XXX-X-XX353-6   (own)
#   To   : NAME / Account number : Krungsri XXX-X-XX607-4   (counterparty)
#   or   : NAME / PromptPay number : XXXXXX2772
#   Amount : 200,000.00 THB / Fee : 0.00 THB / Note : memo
# Bills-payment variant has To : <merchant> with no account line.
# Older Thai template (label/value on separate lines):
#   บัญชีที่โอน/บัญชีที่ใช้ชำระ : name \n A/C No. : 9844XXXXX2   (own)
#   บัญชีผู้รับโอน/บัญชีที่รับชำระ : payee ...                (counterparty)
#   จำนวนเงินที่โอน|ที่ชำระ : THB N / ค่าธรรมเนียม : THB N
#   หมายเลขอ้างอิง : ref / วันที่ทำการโอนเงิน|วันที่จ่าย : D/M/YYYY
KTB_DATE_EN = re.compile(
    r"Transaction date\s*:\s*(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})")
KTB_REF = re.compile(r"Reference no\.?\s*:\s*([0-9A-Za-z]+)")
KTB_AMT_EN = re.compile(r"Amount\s*:\s*([\d,]+\.\d{2})\s*THB", re.I)
KTB_FEE_EN = re.compile(r"Fee\s*:\s*([\d,]+\.\d{2})", re.I)
KTB_NOTE_EN = re.compile(r"^Note\s*:\s*(.+)$", re.M | re.I)
KTB_PAIR = re.compile(
    r"(From|To)\s*:\s*([^\n]+?)\s*\n\s*"
    r"(?:Account number|PromptPay number)\s*:\s*([^\n]+)", re.I)
KTB_TO_NAME = re.compile(r"^To\s*:\s*([^\n]+)", re.M)
# Thai old format — labels and values sit on separate lines
KTB_TH_REF = re.compile(r"หมายเลขอ้างอิง\s*:\s*([0-9A-Za-z]+)")
KTB_TH_DATE = re.compile(
    r"วันที่(?:ทำการโอนเงิน|จ่าย|โอน)\s*:\s*(\d{1,2}/\d{1,2}/\d{4})")
KTB_TH_AMT = re.compile(
    r"จำนวนเงินที่(?:โอน|ชำระ)\s*:\s*THB\s*([\d,]+\.\d{2})")
KTB_TH_AMT2 = re.compile(r"จำนวนเงิน\s*:\s*THB\s*([\d,]+\.\d{2})")
KTB_TH_FEE = re.compile(r"ค่าธรรมเนียม\s*:\s*THB\s*([\d,]+\.\d{2})")
KTB_TH_OWN = re.compile(
    r"บัญชีที่(?:โอน|ใช้ชำระ)\s*:\s*([^\n]+?)\s*A/C\s*No\.?\s*:\s*([^\n]+)")
KTB_TH_CP = re.compile(
    r"บัญชี(?:ผู้รับโอน|ที่รับชำระ)\s*:\s*([^\n]+?)(?=\s*(?:เลขที่บัตร|"
    r"A/C\s*No|จำนวนเงิน|$))", re.S)
KTB_TH_IN = re.compile(r"เข้าบัญชี\s*:\s*(\S+)")

# KTB own-account universe is built per-file by _ktb_own_accounts():
# an account seen in From position is controlled by Tony; a Krungthai-
# prefixed To account NOT in that set is a third party's KTB account
# (e.g. Advance Margin Corp …511-9 — CCTV job payments, NOT own).


def _dmy(s):
    """'03/11/2026 14:41:10', '8/8/2017', '07-12-2016 15:50' or
    '04/01/2564 21:02:38' (Buddhist yr) -> ISO string."""
    s = s.strip()
    s = re.sub(r"\b(2[4-9]\d{2})\b",
               lambda m: str(int(m.group(1)) - 543), s)
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
                "%d-%m-%Y %H:%M", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).strftime(
                "%Y-%m-%d %H:%M:%S" if "%H" in fmt else "%Y-%m-%d")
        except ValueError:
            continue
    return s


def _ktb_acct_norm(acctline):
    """'Krungthai XXX-X-XX823-2' -> 'XXX-X-XX823-2'; other banks keep
    their full 'Bank mask' string (they're counterparties anyway)."""
    s = (acctline or "").strip()
    return re.sub(r"(?i)^krungthai\s+", "", s)


def _ktb_own_accounts(path):
    """Scan a krungthai.jsonl once: accounts appearing in From position
    (EN template) or as บัญชีที่โอน/ใช้ชำระ owner (TH template) are
    Tony's. Returns a set of normalized account masks."""
    own = set()
    try:
        fh = open(path, errors="replace")
    except OSError:
        return own
    with fh:
        for line in fh:
            try:
                m = json.loads(line)
            except Exception:
                continue
            t = m.get("text") or ""
            for role, _name, acct in KTB_PAIR.findall(t):
                if role.lower() == "from":
                    own.add(_ktb_acct_norm(acct))
            om = KTB_TH_OWN.search(t)
            if om:
                own.add(om.group(2).strip())
            # legacy EN templates: 'From\n:\nname ,\nA/C No.\n:\n9844XXXXX2'
            for lm in re.finditer(
                    r"From\s*:\s*(.+?)\s*A/C\s*No\.?\s*:\s*(\S+)", t, re.S):
                own.add(lm.group(2).strip())
            for lm in re.finditer(
                    r"From\s*:\s*-?\s*A/C\s*No\.?\s*:\s*(\d+)", t):
                own.add(lm.group(1).strip())
    return own


def parse_ktb_alert(m, own_accts=None):
    """Krungthai NEXT transfer / PromptPay / bill-pay result -> txns.

    own_accts: set from _ktb_own_accounts (None = legacy lenient mode).
    Direction: own on From -> debit, own on To -> credit; BOTH own ->
    own->own transfer emits debit+credit legs; a Krungthai-prefixed To
    account outside own_accts is a third-party KTB account -> debit only.
    """
    t = m.get("text") or ""
    subj = (m.get("subject") or "")
    ref_m = KTB_REF.search(t) or KTB_TH_REF.search(t)
    doc = f"ktbref:{ref_m.group(1)}" if ref_m else \
        (m.get("msgid") or "")
    rows = []
    # ---- modern English template ----
    if KTB_DATE_EN.search(t) and KTB_AMT_EN.search(t):
        dts = _dmy(KTB_DATE_EN.search(t).group(1))
        amt = num(KTB_AMT_EN.search(t).group(1))
        fee_m = KTB_FEE_EN.search(t)
        fee = num(fee_m.group(1)) if fee_m else 0.0
        pairs = KTB_PAIR.findall(t)
        own_pairs, cp = [], None
        for role, name, acct in pairs:
            an = acct.strip()
            anorm = _ktb_acct_norm(an)
            is_own = (anorm in own_accts) if own_accts is not None \
                else bool(re.match(r"(?i)^krungthai\b", an))
            if is_own:
                own_pairs.append((role.lower(), name.strip(), anorm))
            elif cp is None:
                cp = (name.strip(), an)
        if not own_pairs and pairs:
            # fallback: no known own acct — To-side Krungthai = incoming
            # to Tony, otherwise first pair is the source account
            to_pair = next((p for p in pairs if p[0].lower() == "to"),
                           None)
            if to_pair and re.match(r"(?i)^krungthai\b",
                                    to_pair[2].strip()):
                own_pairs = [("to", to_pair[1].strip(),
                              _ktb_acct_norm(to_pair[2]))]
                cp = None
            else:
                own_pairs = [(pairs[0][0].lower(), pairs[0][1].strip(),
                              _ktb_acct_norm(pairs[0][2]))]
        if not own_pairs:
            return []
        desc = subj[:200]
        note_m = KTB_NOTE_EN.search(t)
        if note_m and note_m.group(1).strip() not in ("-", ""):
            desc += " — " + note_m.group(1).strip()[:100]

        def _emit(role, name, acct_norm, counter):
            direction_out = role == "from"
            return {"bank": "krungthai", "account": acct_norm[:60],
                    "posted_date": dts[:10], "value_date": dts[:10],
                    "description": desc, "channel": "alert",
                    "counterparty": counter,
                    "debit": (amt + fee) if direction_out else 0.0,
                    "credit": 0.0 if direction_out else amt,
                    "balance": None, "source": "alert", "doc": doc,
                    "period": ""}

        from_own = [p for p in own_pairs if p[0] == "from"]
        to_own = [p for p in own_pairs if p[0] == "to"]
        if from_own and to_own:
            # own->own: debit leg on source, credit leg on dest
            f, tt = from_own[0], to_own[0]
            rows.append(_emit("from", f[1], f[2],
                              f"{tt[2]} {tt[1]}"[:200]))
            rows.append(_emit("to", tt[1], tt[2],
                              f"{f[2]} {f[1]}"[:200]))
        elif from_own:
            counter = f"{cp[1]} {cp[0]}"[:200] if cp else ""
            if not cp and not any(p[0] == "to" for p in pairs):
                tn = KTB_TO_NAME.search(t)
                if tn:
                    counter = tn.group(1).strip()[:200]
            rows.append(_emit("from", from_own[0][1], from_own[0][2],
                              counter))
        else:
            counter = f"{cp[1]} {cp[0]}"[:200] if cp else ""
            rows.append(_emit("to", to_own[0][1], to_own[0][2],
                              counter))
        return rows
    # ---- legacy EN bill-pay (~2013-2017): card payment via KTB netbank --
    #   From : name , A/C No. : 9844XXXXX2
    #   To : KTC Card / Credit Card No. 16 Digits : XXXX
    #   Payment Date : D/M/YYYY / Payment Amount : THB N / Fee : THB N
    bp_amt = re.search(r"Payment Amount\s*:\s*THB\s*([\d,]+\.\d{2})", t)
    if bp_amt and re.search(r"Credit Card No\.?\s*16 Digits", t):
        d_m = re.search(r"Payment Date\s*:\s*(\d{2}/\d{2}/\d{4})", t)
        frm = re.search(r"From\s*:\s*(.+?)\s*A/C\s*No\.?\s*:\s*(\S+)",
                        t, re.S)
        to_m = re.search(r"To\s*:\s*(.+?)\s*Payment References", t, re.S)
        card = re.search(
            r"Credit Card No\.?\s*16 Digits\s*:\s*(\S+)", t)
        if d_m and frm:
            amt = num(bp_amt.group(1))
            fee_m = re.search(r"Fee\s*:\s*THB\s*([\d,]+\.\d{2})", t)
            fee = num(fee_m.group(1)) if fee_m else 0.0
            acct = _ktb_acct_norm(frm.group(2).strip())[:60]
            cp = ((to_m.group(1).strip() if to_m else "") +
                  (" card " + card.group(1).strip() if card else ""))[:200]
            rows.append({
                "bank": "krungthai", "account": acct,
                "posted_date": _dmy(d_m.group(1))[:10],
                "value_date": _dmy(d_m.group(1))[:10],
                "description": subj[:200], "channel": "alert",
                "counterparty": cp.strip(), "debit": amt + fee,
                "credit": 0.0, "balance": None, "source": "alert",
                "doc": doc, "period": ""})
            return rows
    # ---- legacy EN interbank transfer (~2016): 'TO : name A/C No. : mask'
    ib_amt = re.search(r"Transfer Amount\s*:\s*THB\s*([\d,]+\.\d{2})", t)
    if ib_amt:
        d_m = re.search(r"Transfer DATE\s*:\s*(\d{1,2}/\d{1,2}/\d{4})", t)
        frm = re.search(r"From\s*:\s*(.+?)\s*A/C\s*No\.?\s*:\s*(\S+)",
                        t, re.S)
        to_m = re.search(
            r"\bTO\s*:\s*(.+?)\s*A/C\s*No\.?\s*:\s*(\S+)", t, re.S)
        if d_m and frm and to_m:
            amt = num(ib_amt.group(1))
            fee_m = re.search(r"Fee\s*:\s*THB\s*([\d,]+\.\d{2})", t)
            fee = num(fee_m.group(1)) if fee_m else 0.0
            from_acct = _ktb_acct_norm(frm.group(2).strip())[:60]
            to_acct = _ktb_acct_norm(to_m.group(2).strip())[:60]
            cp = f"{to_acct} {to_m.group(1).strip()}"[:200]
            dts = _dmy(d_m.group(1))[:10]
            rows.append({
                "bank": "krungthai", "account": from_acct,
                "posted_date": dts, "value_date": dts,
                "description": subj[:200], "channel": "alert",
                "counterparty": cp, "debit": amt + fee,
                "credit": 0.0, "balance": None, "source": "alert",
                "doc": doc, "period": ""})
            if own_accts is not None and to_acct in own_accts:
                rows.append({
                    "bank": "krungthai", "account": to_acct,
                    "posted_date": dts, "value_date": dts,
                    "description": subj[:200], "channel": "alert",
                    "counterparty": f"{from_acct} "
                                    f"{frm.group(1).strip()}"[:200],
                    "debit": 0.0, "credit": amt,
                    "balance": None, "source": "alert",
                    "doc": doc, "period": ""})
            return rows
    # ---- 'Other Bank Fund Transfer' (~2017): full acct numbers, 'Baht' --
    ob_amt = re.search(r"Transfer Amount\s*:\s*([\d,]+\.\d{2})\s*Baht", t)
    if ob_amt and re.search(r"To Bank\s*:", t):
        d_m = re.search(r"Transfer Date\s*:\s*(\d{2}/\d{2}/\d{4})", t)
        frm = re.search(r"From\s*:\s*-?\s*A/C\s*No\.?\s*:\s*(\d+)", t)
        to_m = re.search(r"To\s*:\s*-?\s*A/C\s*No\.?\s*:\s*(\d+)", t)
        bank = re.search(r"To Bank\s*:\s*(.+?)\s*,", t)
        if d_m and frm and to_m:
            amt = num(ob_amt.group(1))
            fee_m = re.search(r"Fee\s*:\s*([\d,]+\.\d{2})\s*Baht", t)
            fee = num(fee_m.group(1)) if fee_m else 0.0
            from_acct = frm.group(1).strip()[:60]
            to_acct = to_m.group(1).strip()[:60]
            bname = bank.group(1).strip() if bank else ""
            dts = _dmy(d_m.group(1))[:10]
            rows.append({
                "bank": "krungthai", "account": from_acct,
                "posted_date": dts, "value_date": dts,
                "description": subj[:200], "channel": "alert",
                "counterparty": f"{bname} {to_acct}"[:200],
                "debit": amt + fee, "credit": 0.0, "balance": None,
                "source": "alert", "doc": doc, "period": ""})
            if own_accts is not None and to_acct in own_accts:
                rows.append({
                    "bank": "krungthai", "account": to_acct,
                    "posted_date": dts, "value_date": dts,
                    "description": subj[:200], "channel": "alert",
                    "counterparty": from_acct[:200],
                    "debit": 0.0, "credit": amt,
                    "balance": None, "source": "alert",
                    "doc": doc, "period": ""})
            return rows
    # ---- Krungthai NEXT TH bill-pay variant (~2021): บาท + พ.ศ. date --
    #   จากบัญชี : name / เลขที่บัญชี : กรุงไทย XXX-X-XX823-2
    #   ไปยังผู้ให้บริการ : KTC / เลขที่บัตรเครดิต 16 หลัก : FULLCARD
    #   จำนวนเงินที่ชำระ : N บาท / ค่าธรรมเนียม : N บาท
    nx_amt = re.search(r"จำนวนเงินที่ชำระ\s*:\s*([\d,]+\.\d{2})\s*บาท", t)
    if nx_amt and re.search(r"ไปยังผู้ให้บริการ\s*:", t):
        d_m = re.search(
            r"วันที่ทำรายการ\s*:\s*(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})",
            t)
        own_m = re.search(r"เลขที่บัญชี\s*:\s*(?:กรุงไทย\s+)?(\S+)", t)
        pay_m = re.search(r"ไปยังผู้ให้บริการ\s*:\s*([^\n]+)", t)
        card = re.search(r"เลขที่บัตรเครดิต\s*16\s*หลัก\s*:\s*(\S+)", t)
        if d_m and own_m:
            amt = num(nx_amt.group(1))
            fee_m = re.search(r"ค่าธรรมเนียม\s*:\s*([\d,]+\.\d{2})\s*บาท",
                              t)
            fee = num(fee_m.group(1)) if fee_m else 0.0
            cp = ((pay_m.group(1).strip() if pay_m else "") +
                  (" card " + card.group(1).strip() if card else ""))[:200]
            dts = _dmy(d_m.group(1))
            rows.append({
                "bank": "krungthai", "account": own_m.group(1).strip()[:60],
                "posted_date": dts[:10], "value_date": dts[:10],
                "description": subj[:200], "channel": "alert",
                "counterparty": cp.strip(), "debit": amt + fee,
                "credit": 0.0, "balance": None, "source": "alert",
                "doc": doc, "period": ""})
            return rows
    # ---- old Thai template ----
    am = KTB_TH_AMT.search(t) or KTB_TH_AMT2.search(t)
    if not am:
        return []
    amt = num(am.group(1))
    fee_m = KTB_TH_FEE.search(t)
    fee = num(fee_m.group(1)) if fee_m else 0.0
    dt_m = KTB_TH_DATE.search(t)
    dts = _dmy(dt_m.group(1)) if dt_m else (m.get("date") or "")[:10]
    own_m = KTB_TH_OWN.search(t)
    own_acct = own_m.group(2).strip()[:60] if own_m else ""
    cp_m = KTB_TH_CP.search(t)
    counter = re.sub(r"\s+", " ", cp_m.group(1)).strip()[:200] \
        if cp_m else ""
    incoming = bool(KTB_TH_IN.search(t)) and not own_m
    rows.append({
        "bank": "krungthai", "account": own_acct,
        "posted_date": dts[:10], "value_date": dts[:10],
        "description": subj[:200], "channel": "alert",
        "counterparty": counter,
        "debit": 0.0 if incoming else amt + fee,
        "credit": amt if incoming else 0.0,
        "balance": None, "source": "alert", "doc": doc,
        "period": ""})
    return rows


# Bangkok Bank / Bualuang iBanking — "Funds Transfer Confirmation"
# notifies money OUT of the BBL account; the account number shown is
# the interbank DESTINATION (e.g. KBank …6572), source acct not shown.
#   Date: 5 August 2016 at 12:59:37 (Thailand time)
#   Account Number: 3402XXX572 / Amount (Baht): 9,500.00
BBL_DATE = re.compile(
    r"Date:\s*(\d{1,2}\s+\w+\s+\d{4})\s+at\s+(\d{2}):(\d{2}):(\d{2})")
BBL_AMT = re.compile(r"Amount \(Baht\)\s*([\d,]+\.\d{2})")
BBL_ACCT = re.compile(r"Account Number:\s*(\S+)")


def parse_bbl_alert(m):
    t = m.get("text") or ""
    subj = m.get("subject") or ""
    if "Funds Transfer Confirmation" not in subj and \
            "ยืนยันการโอนเงิน" not in subj:
        return []
    am = BBL_AMT.search(t)
    dm = BBL_DATE.search(t)
    if not am or not dm:
        return []
    amt = num(am.group(1))
    try:
        dts = datetime.strptime(
            f"{dm.group(1)} {dm.group(2)}:{dm.group(3)}:{dm.group(4)}",
            "%d %B %Y %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        dts = (m.get("date") or "")[:10]
    acct_m = BBL_ACCT.search(t)
    counter = acct_m.group(1).strip()[:60] if acct_m else ""
    return [{"bank": "bangkokbank", "account": "",
             "posted_date": dts[:10], "value_date": dts[:10],
             "description": subj[:200], "channel": "alert",
             "counterparty": counter, "debit": amt, "credit": 0.0,
             "balance": None, "source": "alert",
             "doc": (m.get("msgid") or ""), "period": ""}]


# Kiatnakin Phatra Bank (KKP) — bilingual one-line fields:
#   Into account : X4950 Amount (THB) : 1,700.00
#   Transaction date : 22/04/2023 - 14:01        -> credit
#   From Account : X4950 Amount (THB) : 1,655.82 -> debit
# Thai mirrors: เข้าบัญชี/จากบัญชี + จำนวนเงิน (บาท) + วันที่…
KKP_PAIR_EN = re.compile(
    r"(Into account|From Account)\s*:\s*(\S+)\s*"
    r"Amount \(THB\)\s*:\s*([\d,]+\.\d{2})\s*"
    r"Transaction date\s*:\s*(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}:\d{2})",
    re.I)
KKP_PAIR_TH_IN = re.compile(
    r"เข้าบัญชี\s*:\s*(\S+?)\s*จำนวนเงิน \(บาท\)\s*:\s*([\d,]+\.\d{2})"
    r"\s*วันที่เงินเข้าบัญชี\s*:\s*(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}:\d{2})")
KKP_PAIR_TH_OUT = re.compile(
    r"จากบัญชี\s*:\s*(\S+?)\s*จำนวนเงินโอน \(บาท\)\s*:\s*([\d,]+\.\d{2})"
    r"\s*วันที่ทำรายการ\s*:\s*(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}:\d{2})")


def parse_kkp_alert(m):
    t = m.get("text") or ""
    subj = (m.get("subject") or "")[:200]
    doc = (m.get("msgid") or "")
    cands = []
    for mm in KKP_PAIR_EN.finditer(t):
        role, acct, amt_s, d, tm = mm.groups()
        cands.append((acct, num(amt_s), _dmy(f"{d} {tm}"),
                      role.lower().startswith("into")))
    for mm in KKP_PAIR_TH_IN.finditer(t):
        acct, amt_s, d, tm = mm.groups()
        cands.append((acct, num(amt_s), _dmy(f"{d} {tm}"), True))
    for mm in KKP_PAIR_TH_OUT.finditer(t):
        acct, amt_s, d, tm = mm.groups()
        cands.append((acct, num(amt_s), _dmy(f"{d} {tm}"), False))
    out = []
    for acct, amt, dts, incoming in cands:
        out.append({
            "bank": "kkp", "account": acct[:60],
            "posted_date": dts[:10], "value_date": dts[:10],
            "description": subj, "channel": "alert",
            "counterparty": "", "debit": 0.0 if incoming else amt,
            "credit": amt if incoming else 0.0,
            "balance": None, "source": "alert", "doc": doc,
            "period": ""})
    return out


# TNS / Thanachart Nakorn Securities settlement alerts (set.jsonl) —
# the OLD brokerage feeding today's TTB Wealth acct 01-203979-0
# (settlement acct 2039791 / cash acct 2039790). Two txn shapes:
#   "TNS Trade Settlement Alert" — cell-per-line table:
#     DN2013011001715 / 10/01/2013 / 15/01/2013 / 48,858.40 / D / UNPAID
#     cols: doc, trade date, settlement date, net amount, Dr/Cr, status
#   "Cash Deposit" slip — Account No. / Deposit Date / Deposit Amount
TNS_SETTLE = re.compile(
    r"\b([A-Z]{2}\d{9,})\s+(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})"
    r"\s+([\d,]+\.\d{2})\s+([DC])\b")
TNS_ACCT = re.compile(r"ATS Account[^\d]{0,60}(\d{6,})", re.I)
TNS_DEP_ACCT = re.compile(r"Account No\.[^\d]{0,40}(\d{6,})", re.I)
TNS_DEP_DATE = re.compile(r"Deposit Date[^\d]{0,40}(\d{2}/\d{2}/\d{2,4})",
                          re.I)
TNS_DEP_AMT = re.compile(r"Deposit Amount[^\d]{0,40}([\d,]+)", re.I)
TNS_DEP_BANK = re.compile(r"Bank Name\s*:?\s*([^\n]+)", re.I)


def parse_tns_alert(m):
    t = m.get("text") or ""
    subj = (m.get("subject") or "")[:200]
    doc = (m.get("msgid") or "")
    out = []
    if "Settlement" in subj:
        acct_m = TNS_ACCT.search(t)
        acct = acct_m.group(1) if acct_m else "2039791"
        for sm in TNS_SETTLE.finditer(t):
            docno, tdate, sdate, amt_s, dc = sm.groups()
            dts = _dmy(sdate)
            amt = num(amt_s)
            out.append({
                "bank": "set", "account": acct,
                "posted_date": dts[:10], "value_date": dts[:10],
                "description": f"{subj} {docno}",
                "channel": "alert", "counterparty": "",
                "debit": amt if dc == "D" else 0.0,
                "credit": 0.0 if dc == "D" else amt,
                "balance": None, "source": "alert",
                "doc": f"{doc}|{docno}", "period": ""})
        return out
    if "Cash Deposit" in subj or "ฝากเงิน" in subj:
        am = TNS_DEP_AMT.search(t)
        dm = TNS_DEP_DATE.search(t)
        if not am or not dm:
            return []
        acct_m = TNS_DEP_ACCT.search(t)
        bm = TNS_DEP_BANK.search(t)
        bank_name = re.sub(r"\s+", " ", bm.group(1)).strip()[:60] \
            if bm else ""
        amt = num(am.group(1))
        dts = _dmy(dm.group(1))
        out.append({
            "bank": "set", "account": acct_m.group(1) if acct_m else "",
            "posted_date": dts[:10], "value_date": dts[:10],
            "description": subj, "channel": "alert",
            "counterparty": bank_name,
            "debit": 0.0, "credit": amt, "balance": None,
            "source": "alert", "doc": doc, "period": ""})
    return out


# ---- KTC (Krungthai Card) alerts — onlineservice@ktc.co.th (~350 msgs).
# Most mail is noise (app logins, due-date reminders, marketing); three
# subjects carry money movement:
#   card spend    "แจ้งยืนยันรายการใช้จ่าย(ออนไลน์)?ผ่านบัตรเครดิต KTC (สำเร็จ)"
#                 masked card + merchant + amount — THB or foreign ccy
#                 (USD/ZAR observed). No txn datetime in body: the email
#                 date IS the posting date.
#   bill payment  "แจ้งผลการชำระค่าบัตร KTC ... (สำเร็จ)"
#                 bank acct -> KTC card. When paid via KBank the KPLUS
#                 alert already indexes the bank-side debit, so this
#                 records the card-side CREDIT only (no double-count).
#   cash advance  "แจ้งผลการทำรายการเบิกถอนเงินสด (สำเร็จ)"
#                 KTC card charged, cash lands in a bank account ->
#                 debit leg on the card + credit leg on the bank acct.
KTC_SPEND_SUBJ = re.compile(r"ใช้จ่าย(?:ออนไลน์)?ผ่านบัตรเครดิต")
KTC_BILLPAY_SUBJ = re.compile(r"ชำระค่าบัตร")
KTC_CASHW_SUBJ = re.compile(r"เบิกถอนเงินสด")
KTC_CARD = re.compile(
    r"หมายเลขบัตรเครดิต KTC\s*:?\s*([^\n]+)|"
    r"KTC Credit Card Number\s*:?\s*([^\n]+)", re.I)
KTC_BILL_CARD = re.compile(
    r"หมายเลขบัตร\s*:?\s*(\S+)|Card no\.?\s*:?\s*(\S+)", re.I)
KTC_CASH_CARD = re.compile(
    r"หมายเลขบัตร\s*:?\s*(\S+)|Card Number\s*:?\s*(\S+)", re.I)
KTC_MERCH = re.compile(
    r"ร้านค้า\s*:\s*([^\n]+)|Merchant Name\s*:?\s*([^\n]+)", re.I)
KTC_AMT = re.compile(
    r"จำนวน\s*:\s*([\d,]+(?:\.\d+)?)\s*([A-Z]{3})|"
    r"Amount\s*:\s*([\d,]+(?:\.\d+)?)\s*([A-Z]{3})", re.I)
KTC_PAY_AMT = re.compile(
    r"จำนวนเงินที่ชำระ\s*:?\s*([\d,]+(?:\.\d+)?)|"
    r"Payment amount\s*:?\s*([\d,]+(?:\.\d+)?)", re.I)
KTC_CASH_AMT = re.compile(
    r"จำนวนเงิน\s*\(บาท\)\s*:?\s*([\d,]+(?:\.\d+)?)|"
    r"Amount\s*\(Baht\)\s*:?\s*([\d,]+(?:\.\d+)?)", re.I)
KTC_DATE = re.compile(
    r"วันที่ทำรายการ\s*:?\s*(\d{1,2}/\d{1,2}/\d{4})(?:\s+"
    r"(?:เวลา(?:ที่ทำรายการ)?|at)\s*:?\s*(\d{1,2}:\d{2}:\d{2}))?|"
    r"Transaction [Dd]ate\s*:?\s*(\d{1,2}/\d{1,2}/\d{4})\s+at\s+"
    r"(\d{1,2}:\d{2}:\d{2})")
KTC_REF = re.compile(
    r"รหัสอ้างอิง\s*:?\s*(\S+)|Reference [Cc]ode\s*:?\s*(\S+)")
KTC_BANK = re.compile(r"ธนาคาร\s*:?\s*([^\n]+)|Bank\s*:?\s*([^\n]+)", re.I)
KTC_ACCT = re.compile(
    r"หมายเลขบัญชี\s*:?\s*(\S+)|Account no\.?\s*:?\s*(\S+)|"
    r"Account Number\s*:?\s*(\S+)", re.I)
KTC_CASH_ACCT = re.compile(
    r"โอนเงินเข้าเลขที่บัญชี\s*:?\s*(\S+)|"
    r"Transfer to Account Number\s*:?\s*(\S+)")
KTC_CASH_NAME = re.compile(
    r"โอนเงินเข้าชื่อบัญชี\s*:?\s*([^\n]+)|"
    r"Transfer to Account Name\s*:?\s*([^\n]+)")


def _ktc_last4(s):
    """'XX-2339', '421668XXXXXX5958', '4391 37XX XXXX 5819', '2339'
    -> last-4 digit string for the card-XXXX account id."""
    digs = re.sub(r"\D", "", s or "")
    return digs[-4:] if len(digs) >= 4 else (s or "").strip()


def _ktc_clean(s):
    return re.sub(r"\s+", " ", (s or "")).replace("\xa0", " ").strip()


def parse_ktc_alert(m):
    """KTC card/bill alert -> txn dicts (0-2 rows).

    Card spend is a debit on the card-XXXX pseudo-account; bill payment
    is a credit on it (card debt paid — the bank-side debit is KPLUS's
    job when the payer bank is KBank); cash advance emits a debit on
    the card plus a credit on the destination bank account."""
    subj = m.get("subject") or ""
    t = m.get("text") or m.get("body") or ""
    doc = (m.get("msgid") or "")
    fb = (m.get("date") or "")[:10]
    out = []

    def _d():
        dm = KTC_DATE.search(t)
        if dm:
            d = dm.group(1) or dm.group(3)
            tm = dm.group(2) or dm.group(4) or ""
            iso = _dmy(f"{d} {tm}".strip())
            return iso[:10]
        return fb

    if KTC_SPEND_SUBJ.search(subj):
        am = KTC_AMT.search(t)
        cm = KTC_CARD.search(t)
        mm = KTC_MERCH.search(t)
        if not (am and cm):
            return []
        amt = num(am.group(1) or am.group(3))
        ccy = (am.group(2) or am.group(4) or "THB").upper()
        merch = _ktc_clean(mm.group(1) or mm.group(2))[:200] \
            if mm else ""
        last4 = _ktc_last4(cm.group(1) or cm.group(2))
        return [{"bank": "ktc", "account": f"card-{last4}"[:60],
                 "posted_date": fb, "value_date": fb,
                 "description": subj[:200], "channel": "alert",
                 "counterparty": merch, "debit": amt, "credit": 0.0,
                 "balance": None, "source": "alert",
                 "doc": f"ktc:{doc}", "period": "", "currency": ccy}]

    if KTC_BILLPAY_SUBJ.search(subj):
        am = KTC_PAY_AMT.search(t)
        cm = KTC_BILL_CARD.search(t) or KTC_CARD.search(t)
        if not am:
            return []
        amt = num(am.group(1) or am.group(2))
        last4 = _ktc_last4(cm.group(1) or cm.group(2) or "") \
            if cm else ""
        bm = KTC_BANK.search(t)
        am2 = KTC_ACCT.search(t)
        bank = _ktc_clean(bm.group(1) or bm.group(2))[:40] if bm else ""
        acct = (am2.group(1) or am2.group(2) or am2.group(3)).strip() \
            if am2 else ""
        rm = KTC_REF.search(t)
        ref = rm.group(1) or rm.group(2) if rm else ""
        cp = " ".join(x for x in (bank, acct, f"card {last4}") if x)
        return [{"bank": "ktc",
                 "account": f"card-{last4}"[:60] if last4 else "",
                 "posted_date": _d(), "value_date": _d(),
                 "description": subj[:200], "channel": "alert",
                 "counterparty": cp[:200], "debit": 0.0, "credit": amt,
                 "balance": None, "source": "alert",
                 "doc": f"ktc:{ref or doc}", "period": "",
                 "currency": "THB"}]

    if KTC_CASHW_SUBJ.search(subj):
        am = KTC_CASH_AMT.search(t)
        cm = KTC_CASH_CARD.search(t) or KTC_BILL_CARD.search(t)
        if not am:
            return []
        amt = num(am.group(1) or am.group(2))
        last4 = _ktc_last4(cm.group(1) or cm.group(2) or "") \
            if cm else ""
        bm = KTC_BANK.search(t)
        am2 = KTC_CASH_ACCT.search(t) or KTC_ACCT.search(t)
        nm = KTC_CASH_NAME.search(t)
        bank = _ktc_clean(bm.group(1) or bm.group(2))[:40] if bm else ""
        acct = (am2.group(1) or "").strip() if am2 else ""
        who = _ktc_clean(nm.group(1) or nm.group(2))[:60] if nm else ""
        rm = KTC_REF.search(t)
        ref = rm.group(1) or rm.group(2) if rm else ""
        dts = _d()
        cp = " ".join(x for x in (bank, acct, who) if x)
        base = {"posted_date": dts, "value_date": dts,
                "description": subj[:200], "channel": "alert",
                "source": "alert", "doc": f"ktc:{ref or doc}",
                "period": "", "currency": "THB"}
        rows = [{**base, "bank": "ktc",
                 "account": f"card-{last4}"[:60] if last4 else "",
                 "counterparty": cp[:200], "debit": amt, "credit": 0.0,
                 "balance": None}]
        # destination is a bank account (Krungthai in all observed mail) —
        # emit the receiving-side credit leg when we can name the bank
        if acct:
            dbank = "krungthai" if re.search(r"กรุงไทย|Krung ?Thai", bank,
                                             re.I) else ""
            rows.append({**base, "bank": dbank or "ktc",
                         "account": acct[:60],
                         "counterparty": ("KTC card " + last4 + " " + who)
                                        .strip()[:200],
                         "debit": 0.0, "credit": amt, "balance": None})
        return rows
    return []


# ---- PayPal alerts (service@intl.paypal.com). ~273 msgs: payment
# receipts are the only money movement; invoices sent, auto-pay setup,
# legal/security mail are skipped. Amounts are multi-currency (USD/THB/
# EUR/JPY observed) — the recorded figure is "You paid <amt> <ccy>"
# (the balance/card outflow, fee included) when present, else the sent
# amount + same-ccy fee. bank='paypal', doc=ppay:<Transaction ID>.
PP_TXID = re.compile(r"Transaction ID\s*:?\s*([0-9A-Za-z]+)", re.I)
PP_NUM = (r"([$€£¥฿])?\s*([\d,]+(?:\.\d+)?)\s*([A-Z]{3})\b")
PP_SENT_TOTAL = re.compile(r"You paid\s+" + PP_NUM, re.I)
PP_SENT_AMT = re.compile(r"Payment amount sent\s+" + PP_NUM, re.I)
PP_SENT_FEE = re.compile(r"^Fee\s+" + PP_NUM, re.I | re.M)
PP_SENT_PHRASE = re.compile(
    r"sent (?:a payment|an automatic payment) of\s+" + PP_NUM + "|"
    r"You'?ve sent\s+" + PP_NUM + "|"
    r"Amount\s*:\s*\n?\s*" + PP_NUM, re.I)
PP_RECV_AMT = re.compile(r"Payment amount received\s+" + PP_NUM, re.I)
PP_RECV_SENTYOU = re.compile(r"sent you\s+" + PP_NUM, re.I)
PP_RECV_PHRASE = re.compile(
    r"received a payment of\s+" + PP_NUM + "|"
    r"received\s+" + PP_NUM + "|"
    r"(?:full |partial )?refund of\s+" + PP_NUM + "|"
    r"Refund to PayPal Balance\s*:?\s*" + PP_NUM + "|"
    r"\bTotal\s*:?\s*\n?\s*" + PP_NUM, re.I)
PP_OUT_SUBJ = re.compile(
    r"Receipt for Your Payment|sent an automatic payment|"
    r"You'?ve sent a payment|contributed to a Pool", re.I)
PP_IN_SUBJ = re.compile(
    r"sent you|received a payment|just paid for your invoice|"
    r"[Rr]efund from|Payment received|has sent you", re.I)
PP_OUT_BODY = re.compile(
    r"You sent a payment of|You'?ve sent|sent an automatic payment|"
    r"Payment amount sent|You paid\b", re.I)
PP_IN_BODY = re.compile(
    r"Payment amount received|sent you|received a payment|refund|"
    r"just paid for your invoice", re.I)
# counterparty extraction — first match wins
PP_CP_OUT = [
    re.compile(r"payment of\s+" + PP_NUM + r"\s+to\s+([^\n(]+?)\s*\n?\s*"
               r"\(([^)\n]+)\)", re.I),          # name + (email)
    re.compile(r"You'?ve sent\s+" + PP_NUM + r"\s+to\s+([^\n.]+)", re.I),
    re.compile(r"automatic payment to\s+([^\n.]+)", re.I),
    re.compile(r"sent (?:a payment|an automatic payment) of\s+" + PP_NUM +
               r"\s+to\s+([^\n(]+)", re.I),
]
PP_CP_IN = [
    re.compile(r"^(.+?)\s+(?:has\s+)?sent you\s+" + PP_NUM, re.I | re.M),
    re.compile(r"Customer\s*\n\s*([^\n]+)\n\s*([^\n@\n]+@[^\n]+)", re.I),
    re.compile(r"Buyer information\s*\n\s*([^\n]+)", re.I),
    re.compile(r"received a payment of\s+" + PP_NUM + r"\s+from\s+"
               r"\(?([^)\n]+)\)?", re.I),
    re.compile(r"(.+?)\s+just sent you\s+(?:a )?(?:full |partial )?"
               r"refund", re.I | re.M),
]


def _pp_num(m):
    """regex match with PP_NUM groups -> (amount, currency)."""
    if not m:
        return None
    g = m.groups()
    # groups arrive in triples per PP_NUM occurrence; find first
    # (digits, ccy) pair
    for i in range(0, len(g) - 1, 3):
        if g[i + 1] and g[i + 2]:
            return num(g[i + 1]), g[i + 2].upper()
    return None


def _pp_clean(s):
    return re.sub(r"[\s\xa0\u200b]+", " ", s or "").strip(" .")


_PP_DROP = re.compile(r"^([$€£¥฿]|[\d,]+(?:\.\d+)?|[A-Z]{3})$")


def _pp_counterparty(t, subj, direction):
    pats = PP_CP_OUT if direction == "out" else PP_CP_IN
    for pat in pats:
        mm = pat.search(t)
        if not mm:
            continue
        # drop the PP_NUM triple fragments (symbol / digits / ccy),
        # keep name + email captures
        named = [x for x in mm.groups() if x and
                 not _PP_DROP.match(x.strip())]
        if named:
            return _pp_clean(" ".join(named[-2:]))[:200]
    # subject-derived sender/recipient
    if direction == "in":
        sm = re.match(r"(.+?)\s+(?:has\s+)?sent you", subj)
        if sm:
            return _pp_clean(sm.group(1))[:200]
        sm = re.search(r"[Rr]efund from\s+(.+)$", subj)
        if sm:
            return _pp_clean(sm.group(1))[:200]
        sm = re.search(r"Payment received from\s+(.+)$", subj)
        if sm:
            return _pp_clean(sm.group(1))[:200]
    else:
        sm = re.search(r"Payment to\s+(.+)$", subj)
        if sm:
            return _pp_clean(sm.group(1))[:200]
    return ""


def parse_paypal_alert(m):
    """PayPal receipt -> txn dict (0 or 1).

    Direction from subject class first, body phrases as fallback.
    Recorded amount prefers 'You paid <amt> <ccy>' (definitive outflow,
    fee included, in the funding currency) then 'Payment amount sent'
    + same-ccy fee, then the sent/refund phrase. Inbound uses
    'Payment amount received', 'sent you', refund phrases, then the
    invoice-payment 'Total'."""
    subj = (m.get("subject") or "")
    t = m.get("text") or m.get("body") or ""
    if PP_OUT_SUBJ.search(subj):
        direction = "out"
    elif PP_IN_SUBJ.search(subj):
        direction = "in"
    elif PP_OUT_BODY.search(t):
        direction = "out"
    elif PP_IN_BODY.search(t):
        direction = "in"
    else:
        return []
    amt = ccy = None
    sent_note = ""
    if direction == "out":
        got = _pp_num(PP_SENT_TOTAL.search(t))
        if not got:
            got = _pp_num(PP_SENT_AMT.search(t))
            if got:
                fm = PP_SENT_FEE.search(t)
                fg = _pp_num(fm) if fm else None
                if fg and fg[1] == got[1]:
                    got = (got[0] + fg[0], got[1])
        if not got:
            got = _pp_num(PP_SENT_PHRASE.search(t))
        if not got:
            # last resort: subject "... for $X USD" / "of $X USD"
            sm = re.search(r"(?:of|for)\s+" + PP_NUM, subj, re.I)
            got = _pp_num(sm) if sm else None
        if not got:
            return []
        amt, ccy = got
        # preserve the merchant-facing amount when it differs (FX case)
        sa = _pp_num(PP_SENT_AMT.search(t))
        if sa and sa != got:
            sent_note = f" — sent {sa[0]:,.2f} {sa[1]}"
    else:
        for pat in (PP_RECV_AMT, PP_RECV_SENTYOU, PP_RECV_PHRASE):
            got = _pp_num(pat.search(t))
            if got:
                amt, ccy = got
                break
        if amt is None:
            sm = re.search(r"sent you\s+" + PP_NUM, subj, re.I)
            got = _pp_num(sm) if sm else None
            if got:
                amt, ccy = got
        if amt is None:
            return []
    txid_m = PP_TXID.search(t)
    doc = f"ppay:{txid_m.group(1)}" if txid_m else \
        f"ppay:{m.get('msgid') or ''}"
    desc = subj[:200] + sent_note
    return [{"bank": "paypal",
             "account": "paypal-balance",
             "posted_date": (m.get("date") or "")[:10],
             "value_date": (m.get("date") or "")[:10],
             "description": desc[:250], "channel": "alert",
             "counterparty": _pp_counterparty(t, subj, direction),
             "debit": amt if direction == "out" else 0.0,
             "credit": 0.0 if direction == "out" else amt,
             "balance": None, "source": "alert", "doc": doc,
             "period": "", "currency": ccy}]


# ---- Kasikorn Asset Management (K-Cyber Invest / K-My Funds)
# kasikornasset.jsonl — "Confirming investment unit transactions"
# mails carry a bilingual TH+EN table of SETTLED unit txns (the
# order-ack mails ตอบรับคำสั่ง* are pending orders — skipped, the
# confirm is authoritative). Each section repeats the same rows, so
# only the Thai section (before คำเตือน) is parsed; English is the
# fallback. Cells are one-per-line; a row = date line + type + fund +
# channel + account + units + amount + NAV + optional extras.
# Direction follows the brokerage convention (same as TNS 'set'):
# buy/switch-in = debit (cash into the fund), sell/switch-out =
# credit (cash back). Account = the fund account number.
KA_TYPE = {
    "ซื้อ": "buy", "purchase": "buy", "buy": "buy",
    "ขายคืน": "sell", "ขายคืนอัตโนมัติ": "sell", "redemption": "sell",
    "auto redeem": "sell", "auto redemption": "sell",
    "สับเปลี่ยนเข้า": "switch_in", "switching in": "switch_in",
    "switch in": "switch_in",
    "สับเปลี่ยนออก": "switch_out", "switching out": "switch_out",
    "switch out": "switch_out",
}
KA_DATE_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
KA_ACCT_RE = re.compile(r"^[0-9Xx*]+(?:-[0-9Xx*]+){2,}(?:/\d+)?$")
KA_NUM_RE = re.compile(r"^[\d,]+\.\d+$")
KA_STOP = re.compile(r"คำเตือน|Warning|ขอบคุณ|Thank|Subject:|Dear|เรียน")
KA_SECTION_END = re.compile(r"คำเตือน|Warning")


def _ka_date(s):
    """'11/01/2556' (BE) or '11/01/2013' (CE) -> ISO date."""
    d, mo, y = s.split("/")
    y = int(y)
    if y >= 2400:
        y -= 543
    return f"{y:04d}-{int(mo):02d}-{int(d):02d}"


def _ka_rows(lines):
    """Parse date-anchored cell groups from a list of body lines.
    Row layout (cells are one-per-line, date excluded):
      type, fund, channel, account, units, amount, nav, *extras
    units/amount/nav are the 3 consecutive numerics right after the
    account cell. Returns dicts: date,type,fund,channel,account,
    units,amount,nav,extras."""
    rows = []
    i = 0
    while i < len(lines):
        if not KA_DATE_RE.match(lines[i].strip()):
            i += 1
            continue
        cells = []
        j = i + 1
        while j < len(lines) and not KA_DATE_RE.match(lines[j].strip()) \
                and not KA_SECTION_END.search(lines[j]) \
                and not KA_STOP.match(lines[j].strip()):
            c = lines[j].strip()
            if c:
                cells.append(c)
            j += 1
        # need at least type,fund,channel,account,u,a,n = 7 cells
        if len(cells) >= 7:
            ai = next((k for k, c in enumerate(cells)
                       if KA_ACCT_RE.match(c)), -1)
            u_i = ai + 1 if ai > 0 else -1
            if 0 < ai and u_i + 2 < len(cells) and all(
                    KA_NUM_RE.match(cells[u_i + k]) for k in range(3)):
                mid = cells[1:ai]
                rows.append({
                    "date": _ka_date(lines[i].strip()),
                    "type_raw": cells[0],
                    "fund": mid[0] if mid else "",
                    "channel": " ".join(mid[1:]),
                    "account": cells[ai],
                    "units": num(cells[u_i]),
                    "amount": num(cells[u_i + 1]),
                    "nav": num(cells[u_i + 2]),
                    "extras": cells[u_i + 3:]})
        i = j if j > i else i + 1
    return rows


def parse_kasset_alert(m):
    """K-Cyber Invest / K-My Funds unit confirmation -> txn dicts.

    Only 'Confirming investment unit transactions' subjects yield rows —
    the ตอบรับคำสั่ง* order acks are pending orders superseded by the
    confirm mail. Thai section preferred (identical to the EN echo);
    EN section is the fallback for TH-less layouts."""
    subj = m.get("subject") or ""
    if "Confirming investment" not in subj:
        return []
    t = m.get("text") or m.get("body") or ""
    lines = t.splitlines()
    # Thai section = everything before the bilingual 'Subject:' echo
    cut = next((k for k, ln in enumerate(lines)
                if ln.strip().startswith("Subject:")), len(lines))
    rows = _ka_rows(lines[:cut])
    if not rows:
        rows = _ka_rows(lines[cut:])
    msgid = m.get("msgid") or ""
    out = []
    for idx, r in enumerate(rows):
        tr = re.sub(r"\s+", " ", r["type_raw"]).strip().lower()
        ktype = KA_TYPE.get(tr) or next(
            (v for k, v in KA_TYPE.items() if tr.endswith(k)), None)
        if not ktype:
            continue
        # brokerage convention (same as TNS 'set'): buy/switch-in debits
        # the position (cash into the fund), sell/switch-out credits it
        debit = r["amount"] if ktype in ("buy", "switch_in") else 0.0
        credit = 0.0 if ktype in ("buy", "switch_in") else r["amount"]
        chan = " ".join(x for x in (r["channel"],) +
                        tuple(r["extras"][:2]) if x and x != "-")
        cp = f"{r['fund']} {chan}".strip()[:200]
        desc = (f"{subj[:120]} — {tr} "
                f"{r['units']:,.4f}u @ {r['nav']:,.4f}")[:200]
        out.append({
            "bank": "kasikornasset", "account": r["account"][:60],
            "posted_date": r["date"], "value_date": r["date"],
            "description": desc, "channel": "alert",
            "counterparty": cp, "debit": debit, "credit": credit,
            "balance": None, "source": "alert",
            "doc": f"kasset:{msgid}:{idx}", "period": "",
            "currency": "THB"})
    return out


def _parse_generic_alert(m, bank):
    """Fallback alert parser for banks without a dedicated one."""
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
    return cands


def parse_alerts():
    """Yield txn dicts from ~/bank-alerts/*.jsonl bodies (outgoing txns)."""
    if not ALERT_DIR.exists():
        return
    for jf in ALERT_DIR.glob("*.jsonl"):
        bank = jf.stem
        seen = set()  # jsonl can hold the same email 2-3x; UNIQUE can't
        # dedupe because alert rows carry balance=NULL — dedupe on
        # (doc, account, debit, credit) so own->own double legs survive
        ktb_own = _ktb_own_accounts(jf) if bank == "krungthai" else None
        for line in open(jf, errors="replace"):
            try:
                m = json.loads(line)
            except Exception:
                continue
            if bank == "ttb":
                cands = parse_ttb_alert(m)
            elif bank == "thanachart":
                cands = parse_thanachart_alert(m)
            elif bank == "krungthai":
                cands = parse_ktb_alert(m, ktb_own)
            elif bank == "bangkokbank":
                cands = parse_bbl_alert(m)
            elif bank == "kkp":
                cands = parse_kkp_alert(m)
            elif bank == "set":
                cands = parse_tns_alert(m)
            elif bank == "kbank-legacy":
                cands = parse_kbank_legacy_alert(m)
            elif bank == "ktc":
                cands = parse_ktc_alert(m)
            elif bank == "paypal":
                cands = parse_paypal_alert(m)
            elif bank == "kasikornasset":
                cands = parse_kasset_alert(m)
            elif bank == "kasikorn":
                # kasikorn.jsonl mixes K-Cyber legacy alerts (2013+),
                # K-PLUS transaction alerts ('Result of ...'), and
                # non-transactional mail — route each to its parser.
                _subj = m.get("subject") or ""
                if "cyber" in (m.get("text") or "").lower():
                    cands = parse_kbank_legacy_alert(m)
                elif "Result of" in _subj:
                    cands = parse_kbank_modern_alert(m)
                else:
                    cands = _parse_generic_alert(m, bank)
            else:
                cands = _parse_generic_alert(m, bank)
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


def _dedupe_txns(con):
    """OPS-2365: collapse cross-doc duplicates — the same economic tx can be
    indexed from overlapping statement PDFs or re-delivered alert emails.
    Statements dedupe on the full tuple incl. balance (running balance keeps
    legit same-day same-amount pairs distinct). Alerts carry no balance and
    merge on the econ tuple, except rows with a bank reference
    (kbref:/ktbref:/kplusref:/ref:/ktc:/ppay:/kasset:) which only merge
    when the ref also matches — different refs mean different txns.
    MIN(id) keeps the earliest doc; statements insert before alerts so a
    statement row wins any tie."""
    con.execute("""DELETE FROM txns WHERE source='statement' AND id NOT IN (
        SELECT MIN(id) FROM txns WHERE source='statement'
        GROUP BY bank, account, posted_date, value_date, debit, credit,
                 balance, description, currency)""")
    con.execute("""DELETE FROM txns WHERE source='alert' AND id NOT IN (
        SELECT MIN(id) FROM txns WHERE source='alert'
        GROUP BY bank, account, posted_date, value_date, debit, credit,
                 description, currency,
                 CASE WHEN doc LIKE 'kbref:%' OR doc LIKE 'ktbref:%'
                           OR doc LIKE 'kplusref:%' OR doc LIKE 'ref:%'
                           OR doc LIKE 'ktc:%' OR doc LIKE 'ppay:%'
                           OR doc LIKE 'kasset:%'
                      THEN doc ELSE '' END)""")


def main():
    alerts_only = "--alerts-only" in sys.argv
    stmts_only = "--statements-only" in sys.argv
    if alerts_only and stmts_only:
        sys.exit("bank-tx-index: --alerts-only and --statements-only "
                 "are mutually exclusive")
    OUT_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(OUT_DB)
    con.execute("""CREATE TABLE IF NOT EXISTS txns(
        id INTEGER PRIMARY KEY, bank TEXT, account TEXT, posted_date TEXT,
        value_date TEXT, description TEXT, channel TEXT, counterparty TEXT,
        debit REAL, credit REAL, balance REAL, source TEXT, doc TEXT,
        currency TEXT NOT NULL DEFAULT 'THB',
        UNIQUE(bank, posted_date, debit, credit, balance, doc))""")
    # OPS-2422: currency column added for multi-ccy sources (ktc card
    # spend, paypal, kasset). Existing DBs get it via guarded ALTER —
    # backfills 'THB' on all pre-existing rows.
    if "currency" not in [r[1] for r in
                          con.execute("PRAGMA table_info(txns)")]:
        con.execute("ALTER TABLE txns ADD COLUMN currency TEXT "
                    "NOT NULL DEFAULT 'THB'")
    # partial rebuilds delete only the source they rebuild — the other
    # source's rows survive (previously --*-only wiped the whole table)
    to_rebuild = ([s for s, skip in (("statement", alerts_only),
                                     ("alert", stmts_only)) if not skip])
    prev = {}
    if to_rebuild:
        q = ",".join("?" * len(to_rebuild))
        prev = dict(con.execute(
            f"SELECT source, COUNT(*) FROM txns WHERE source IN ({q}) "
            "GROUP BY source", to_rebuild).fetchall())
        for src in to_rebuild:
            con.execute("DELETE FROM txns WHERE source=?", (src,))
    n_s = n_a = 0
    if not alerts_only:
        stmt_iter = list(parse_statements() or [])
        stmt_iter += list(parse_kbank_legacy_statements() or [])
        stmt_iter += list(parse_bbl_statements() or [])
        stmt_iter += list(parse_kkp_statements() or [])
        stmt_iter += list(parse_tns_sec_statements() or [])
        for tx in stmt_iter:
            con.execute(
                "INSERT OR IGNORE INTO txns(bank,account,posted_date,value_date,"
                "description,channel,counterparty,debit,credit,balance,source,doc,"
                "currency) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tx["bank"], tx["account"], tx["posted_date"], tx["value_date"],
                 tx["description"], tx["channel"], tx["counterparty"],
                 tx["debit"], tx["credit"], tx["balance"], tx["source"],
                 tx["doc"], tx.get("currency", "THB")))
            n_s += 1
    if not stmts_only:
        for tx in parse_alerts() or []:
            con.execute(
                "INSERT OR IGNORE INTO txns(bank,account,posted_date,value_date,"
                "description,channel,counterparty,debit,credit,balance,source,doc,"
                "currency) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tx["bank"], tx["account"], tx["posted_date"], tx["value_date"],
                 tx["description"], tx["channel"], tx["counterparty"],
                 tx["debit"], tx["credit"], tx["balance"], tx["source"],
                 tx["doc"], tx.get("currency", "THB")))
            n_a += 1
    _dedupe_txns(con)
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM txns").fetchone()[0]
    print(f"txns.db: {n_s} statement rows + {n_a} alert rows -> {total} total")
    # regression guard: a parser silently yielding nothing (the kasikorn
    # generic-fallback bug went unnoticed for years) shows up as a source
    # count collapse. Warn only for sources with real prior data.
    for src in to_rebuild:
        was = prev.get(src, 0)
        now = con.execute(
            "SELECT COUNT(*) FROM txns WHERE source=?", (src,)).fetchone()[0]
        if was >= 50 and now < was * 0.7:
            print(f"WARNING: {src} rows collapsed {was} -> {now} — "
                  f"possible parser regression", file=sys.stderr)
    # cross-source dup watch: same economic tx in both a statement and an
    # alert row double-counts for SUM consumers. Not auto-deduped — source
    # provenance is kept — but surfaced for review.
    cross = con.execute("""SELECT COUNT(*) FROM txns a JOIN txns s
        ON s.bank=a.bank AND s.posted_date=a.posted_date
        AND s.debit=a.debit AND s.credit=a.credit
        AND s.description=a.description
        AND s.source='statement' AND a.source='alert'
        AND (s.account=a.account OR s.account='' OR a.account='')"""
        ).fetchone()[0]
    if cross:
        print(f"WARNING: {cross} cross-source duplicate pairs "
              f"(statement+alert same tx) — review dedupe policy",
              file=sys.stderr)


if __name__ == "__main__":
    main()
