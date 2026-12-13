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
