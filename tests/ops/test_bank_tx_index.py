"""bank-tx-index.py parser + dedupe contracts (OPS-2365).

Fixtures are synthetic/anonymized — no real names, accounts, or amounts.
Covers the kasikorn dispatch (legacy cyber / K-PLUS modern / generic),
the K-PLUS field extraction, and the cross-doc dedupe pass.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/ops/bank-tx-index.py"

spec = importlib.util.spec_from_file_location("bank_tx_index", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["bank_tx_index"] = mod
spec.loader.exec_module(mod)

MODERN_TRANSFER = {
    "subject": "Result of Funds Transfer (Success)",
    "date": "2016-03-27T05:03:26Z",
    "msgid": "AQMkTESTMSGID001",
    "text": """เรียน ผู้ใช้โทรศัพท์มือถือหมายเลข 08-XXXX-6872
เรื่อง แจ้งผลการทำรายการโอนเงิน (สำเร็จ)

ตามที่ ท่านได้ทำรายการโอนเงินผ่านบริการ K-Mobile Banking PLUS โดยมีรายละเอียด ดังนี้

     วันที่ทำรายการ: 27/03/2016  12:03:26
     เลขที่รายการ: 160327120384513
     โอนเงินจากบัญชี: XXX-2-76657-X
     ธนาคารผู้รับเงิน: ธนาคารทดสอบ
     เพื่อเข้าบัญชี: 999-9-99999-9
     ชื่อบัญชี: นายทดสอบ ระบบ
     จำนวนเงิน (บาท): 20,150.00
     ค่าธรรมเนียม (บาท): 35.00
     ยอดถอนได้ (บาท): 483.79
""",
}

MODERN_BILLPAY = {
    "subject": "Result of Bill Payment (Success)",
    "date": "2016-06-11T12:14:08Z",
    "msgid": "AQMkTESTMSGID002",
    "text": """เรื่อง แจ้งผลการทำรายการชำระค่าสินค้าและบริการ (สำเร็จ)

     วันที่ทำรายการ: 11/06/2016  19:14:08
     เลขที่รายการ: 160611191421865
     ชำระเงินจากบัญชี: xxx-x-x6657-x
     เพื่อเข้าบัญชีบริษัท: บริษัททดสอบ จำกัด
     จำนวนเงิน (บาท): 800.11
     ค่าธรรมเนียม (บาท): 10.00
     ยอดถอนได้ (บาท): 144,865.55
""",
}

MODERN_PROMPTPAY = {
    "subject": "Result of PromptPay Funds Transfer (Success)",
    "date": "2018-04-26T12:04:00Z",
    "msgid": "AQMkTESTMSGID003",
    "text": """เรื่อง แจ้งผลการทำรายการโอนเงินพร้อมเพย์ (สำเร็จ)

          วันที่ทำรายการ: 26/04/2018  19:04:00
          เลขที่รายการ: 180426190452471
          โอนเงินจากบัญชี: XXX-X-X6657-X
          ให้รหัสพร้อมเพย์: XXX-XXX-9999
          ชื่อผู้รับเงิน: นายทดสอบ รับเงิน
          จำนวนเงิน (บาท): 1,000.00
          ค่าธรรมเนียม (บาท): 0.00
          ยอดถอนได้ (บาท): 10,844.63
""",
}

MODERN_TOPUP_NEWACCT = {
    "subject": "Result of Top-up (Success)",
    "date": "2021-09-06T09:13:37Z",
    "msgid": "AQMkTESTMSGID004",
    "text": """เรื่อง  แจ้งผลการทำรายการเติมเงิน (สำเร็จ)

	วันที่ทำรายการ: 06/09/2021  16:13:37
	เลขที่รายการ: 011249161337891109
	เติมเงินจากบัญชี: xxx-x-x1705-x
	เพื่อเข้า Wallet ID: 006-XXXXXXXX-9999
	ชื่อ Wallet: ทดสอบ ระบบ
	จำนวนเงิน (บาท): 500.00
	ค่าธรรมเนียม (บาท): 0.00
	ยอดถอนได้ (บาท): 106,095.86
""",
}

MODERN_FAILURE = {
    "subject": "Result of Bill Payment (Failure)",
    "date": "2016-07-05T09:49:54Z",
    "msgid": "AQMkTESTMSGID005",
    "text": """เรื่อง แจ้งผลการทำรายการชำระค่าสินค้าและบริการ (ไม่สำเร็จ)

     วันที่ทำรายการ: 05/07/2016  16:49:54
     เลขที่รายการ: 160705164962015
     ชำระเงินจากบัญชี: XXX-2-76657-X
     เพื่อเข้าบัญชีบริษัท: บริษัททดสอบ
     จำนวนเงิน (บาท): 211,758.00
     ค่าธรรมเนียม (บาท): 0.00
""",
}

MODERN_REGISTRATION = {
    "subject": "Result of PromptPay registration with Citizen ID",
    "date": "2016-07-19T12:23:57Z",
    "msgid": "AQMkTESTMSGID006",
    "text": "เรื่อง แจ้งผลการลงทะเบียนใช้งานพร้อมเพย์\nเลขที่บัญชี: XXX-X-XX657-2\n",
}

LEGACY_CYBER = {
    "subject": "Result of Other's Account Funds Transfer (Success)",
    "date": "2013-04-26T11:27:37Z",
    "msgid": "AQMkTESTMSGID007",
    "text": """เรียน คุณ ทดสอบ ระบบ
เรื่อง แจ้งผลการทำรายการโอนเงินให้บุคคลอื่น (สำเร็จ)
ตามที่ ท่านได้ทำรายการโอนเงินให้บุคคลอื่นผ่านบริการ K-Cyber Banking โดยมีรายละเอียด ดังนี้

	วันที่ทำรายการ: 26/04/2013 06:27:37 PM.
	หมายเลขอ้างอิง: TRTR130426400573100
	โอนเงินจากบัญชี: ###-2-76657-#
	เพื่อเข้าบัญชี: 999-9-99999-9
	ชื่อบัญชี: นายทดสอบ ปลายทาง
	จำนวนเงิน (บาท): 15,990.00
	ค่าธรรมเนียม (บาท): 0.0
	บันทึกของท่าน: TEST MEMO
""",
}

ENQUIRY = {
    "subject": "RE: ข้อมูลทั่วไป/ อื่นๆ [T2013011500GPS010]",
    "date": "2013-01-15T03:00:00Z",
    "msgid": "AQMkTESTMSGID008",
    "text": "เรียน คุณทดสอบ\nขอบคุณที่สอบถาม ดอกเบี้ย 3.50% ต่อปี",
}


def _rows(*msgs):
    return [tx for m in msgs for tx in mod.parse_kbank_modern_alert(m)]


class TestKbankModernParser(unittest.TestCase):
    def test_transfer_fields(self):
        rows = _rows(MODERN_TRANSFER)
        self.assertEqual(len(rows), 1)
        tx = rows[0]
        self.assertEqual(tx["bank"], "kasikorn")
        self.assertEqual(tx["account"], "340-2-76657-2")
        self.assertEqual(tx["posted_date"], "2016-03-27")
        self.assertEqual(tx["debit"], 20185.0)  # amt + fee
        self.assertEqual(tx["credit"], 0.0)
        self.assertEqual(tx["balance"], 483.79)
        self.assertEqual(tx["doc"], "kplusref:160327120384513")
        self.assertIn("โอนเงิน", tx["description"])
        for frag in ("ธนาคารทดสอบ", "999-9-99999-9", "นายทดสอบ ระบบ"):
            self.assertIn(frag, tx["counterparty"])

    def test_billpay_company_counterparty(self):
        tx = _rows(MODERN_BILLPAY)[0]
        self.assertEqual(tx["account"], "340-2-76657-2")  # xxx-x-x6657-x mask
        self.assertEqual(tx["debit"], 810.11)
        self.assertIn("บริษัททดสอบ", tx["counterparty"])
        self.assertEqual(tx["doc"], "kplusref:160611191421865")

    def test_promptpay_mask_variant(self):
        tx = _rows(MODERN_PROMPTPAY)[0]
        self.assertEqual(tx["account"], "340-2-76657-2")  # XXX-X-X6657-X
        self.assertEqual(tx["debit"], 1000.0)
        self.assertIn("XXX-XXX-9999", tx["counterparty"])
        self.assertIn("นายทดสอบ รับเงิน", tx["counterparty"])

    def test_topup_new_account_21705(self):
        tx = _rows(MODERN_TOPUP_NEWACCT)[0]
        self.assertEqual(tx["account"], "686-2-21705-3")  # xxx-x-x1705-x
        self.assertEqual(tx["debit"], 500.0)
        self.assertIn("006-XXXXXXXX-9999", tx["counterparty"])

    def test_failure_produces_no_row(self):
        self.assertEqual(_rows(MODERN_FAILURE), [])

    def test_registration_produces_no_row(self):
        self.assertEqual(_rows(MODERN_REGISTRATION), [])

    def test_legacy_parser_unaffected(self):
        rows = mod.parse_kbank_legacy_alert(LEGACY_CYBER)
        self.assertEqual(len(rows), 1)
        tx = rows[0]
        self.assertEqual(tx["account"], "340-2-76657-2")
        self.assertEqual(tx["doc"], "kbref:TRTR130426400573100")
        self.assertEqual(tx["debit"], 15990.0)
        self.assertIn("TEST MEMO", tx["description"])


class TestAlertDispatch(unittest.TestCase):
    """parse_alerts() routing for kasikorn.jsonl: cyber->legacy,
    'Result of'->modern, other->generic."""

    def _dispatch(self, msg):
        with tempfile.TemporaryDirectory() as td:
            jf = Path(td) / "kasikorn.jsonl"
            jf.write_text(json.dumps(msg) + "\n")
            old = mod.ALERT_DIR
            mod.ALERT_DIR = Path(td)
            try:
                return list(mod.parse_alerts())
            finally:
                mod.ALERT_DIR = old

    def test_modern_routes_to_kplusref(self):
        rows = self._dispatch(MODERN_BILLPAY)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["doc"].startswith("kplusref:"))
        self.assertEqual(rows[0]["account"], "340-2-76657-2")

    def test_legacy_routes_to_kbref(self):
        rows = self._dispatch(LEGACY_CYBER)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["doc"].startswith("kbref:"))

    def test_failure_not_indexed_via_dispatch(self):
        # 'Result of' domain must not fall through to the generic parser,
        # which would index the failure amount as a phantom debit.
        self.assertEqual(self._dispatch(MODERN_FAILURE), [])

    def test_enquiry_not_indexed(self):
        self.assertEqual(self._dispatch(ENQUIRY), [])


class TestDedupeTxns(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.execute("""CREATE TABLE txns(
            id INTEGER PRIMARY KEY, bank TEXT, account TEXT, posted_date TEXT,
            value_date TEXT, description TEXT, channel TEXT, counterparty TEXT,
            debit REAL, credit REAL, balance REAL, source TEXT, doc TEXT,
            UNIQUE(bank, posted_date, debit, credit, balance, doc))""")

    def tearDown(self):
        self.con.close()

    def _ins(self, source, doc, debit=100.0, credit=0.0, balance=None,
             account="a1", posted="2020-01-01", desc="d", bank="b"):
        self.con.execute(
            "INSERT INTO txns(bank,account,posted_date,value_date,description,"
            "channel,counterparty,debit,credit,balance,source,doc)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (bank, account, posted, posted, desc, "x", "", debit, credit,
             balance, source, doc))

    def _count(self):
        return self.con.execute("SELECT COUNT(*) FROM txns").fetchone()[0]

    def test_statement_overlapping_docs_collapse(self):
        for doc in ("pdf-a", "pdf-b"):
            self._ins("statement", doc, debit=100.0, balance=500.0)
        mod._dedupe_txns(self.con)
        self.assertEqual(self._count(), 1)

    def test_statement_same_amount_diff_balance_survives(self):
        self._ins("statement", "pdf-a", debit=100.0, balance=500.0)
        self._ins("statement", "pdf-b", debit=100.0, balance=400.0)
        mod._dedupe_txns(self.con)
        self.assertEqual(self._count(), 2)

    def test_alert_redelivery_msgid_collapses(self):
        self._ins("alert", "AQMkAAA", debit=50.0)
        self._ins("alert", "AQMkBBB", debit=50.0)
        mod._dedupe_txns(self.con)
        self.assertEqual(self._count(), 1)

    def test_alert_same_econ_different_ref_survives(self):
        self._ins("alert", "kplusref:111", debit=50.0)
        self._ins("alert", "kplusref:222", debit=50.0)
        mod._dedupe_txns(self.con)
        self.assertEqual(self._count(), 2)

    def test_alert_same_ref_redelivery_collapses(self):
        self._ins("alert", "kplusref:111", debit=50.0)
        self._ins("alert", "kplusref:111", debit=50.0)
        mod._dedupe_txns(self.con)
        self.assertEqual(self._count(), 1)


# ---- statement-parser fixtures (synthetic/anonymized) ----

BBL_CREDIT_ADVICE = """วันที่   25/02/2021

The following transaction was made to your account via BIZ iBanking on behalf of TEST COMPANY LTD :-

Bank Reference No.:                 1234567
Sending Account No.:                 999-0-xxx000

Beneficiary Bank:                      KBANK - Test Bank
Receiving Account No.:           1234567890

Payment Date:                           25/02/2021
Net Amount (Bt.):                  1,234.00

Transfer Reference:                  T99 000001
"""

BBL_TERMS_DOC = """Terms and Conditions of Bualuang iBanking.
No transaction fields here — just legal text about fees and notices.
"""

KKP_DEP002 = """รายการเดินบัญชีเงินฝาก
STATEMENT OF DEPOSIT ACCOUNT
ประจำงวด / ณ วันที่                             01 MAY 2023
PERIOD / AS OF
เลขที่บัญชี                                      9998887777                                              สาขา                                         TEST
ACCOUNT NO.                                                                                              BRANCH
ชื่อบัญชี                                        นาย ทดสอบ ทดสอบ
ACCOUNT NAME
ยอดเงินคงเหลือ                                                                              0.00 ยอดเงินคงเหลือใช้ได้                                                          0.00
BALANCE AVAILABLE                                                                                BALANCE AVAILABLE NET
วันที่  รหัส รายการ เลขที่เช็ค รายการหัก บัญชี รายการเข้าบัญชี     ยอดเงินคงเหลือ     รหัสสาขา ช่องทาง/รหัสพนัก งาน
DATE     TRN. CODE CHEQUE NO.      DEBIT           CREDIT       OUTSTANDING BALANCE BR. CODE CHANNEL/TELLER ID.
01/04/2023     B/F                                                                   0.00     3
05/04/2023             XDN                                                            1,000.00                                1,000.00                     1               KKAPI
06/04/2023             XWN                                              400.00                                                             600.00                    1               KKAPI
30/04/2023              INT                                                                              0.50                                   600.50                  3              DD4400
"""

KKP_DEP008_NOTICE = """เรื่อง การแจ้งสถานะบัญชีเงินฝาก / การแจ้งหักค่าธรรมเนียมรักษาบัญชีเงินฝากออมทรัพย์
เรียน ท่านเจ้าของบัญชี
บัญชีเงินฝากออมทรัพย์  KKP Start Saving      9998887777          30/09/2024              14.51                 24/11/2024                   50                   30/11/2024
"""

TNS_CONFIRMATION = """Confirmation Note / Receipt / Tax Invoice                                                                 99-999999-9
Account No.
วันที่ซื้อ/ขาย                                                                        10/01/2014
วันที่ครบกำหนดชำระเงิน                                                                15/01/2014
Settlement Date
เลขที่เอกสาร
CN-20140110-00123
Document No.
Cash Balance B/F                                                       500.00
SE-00001               SE-ED                                      1,000                 1.0000               1,000.00      10.00          0.50         0.10          1.00                                                     1,011.60
Total                          1,000
Total Buy                     1,011.60
Cash Balance C/F                             511.60
ลูกค้ารับเงินสุทธิ               0.00
Net Customer Paid              1,011.60
"""

TNS_SLIP = """ใบรับฝาก / ใบถอนเงินหลักประกัน
Cash Deposit / Cash Withdrawal Slip
เลขที่บัญชี      ประเภทบัญชี                  ประเภทธุรกรรม                                             รายละเอียด                    วันที่มีผล              จำนวนเงิน
Account No.       Account Type                Transaction Type                                           Description                Effective Date              Amount
999999-9         Cash Balance            ฝาก / Deposit                        ATS Test Bank                                                          02/02/2017                  30,000.00
---------------------------------------------------------
วันที่ 02/02/2017
"""

TNS_MONTHLY = """For the Month of           05/2018
เลขที่บัญชี     99-999999-9                ประเภทบัญชี        Cash Balance                ผู้แนะนำการลงทุน Test
รายงานแสดงยอดคงเหลือหลักทรัพย์และสัญญาซื้อขายล่วงหน้า
Monthly Statement of Account
รายงานการเคลื่อนไหวเงินในบัญชีและยอดคงเหลือ / Cash Statement
สกุลเงิน                                    รายละเอียด                                           จำนวนเงิน / Cash Movement                                              ยอดคงเหลือ
Currency                                    Description                                             IN              OUT                                                   Balance
บาท           ยอดเงินยกมา                                                                                                                                                     100.00
Baht          Cash Balance B/F
รายการฝาก / ถอน                                                                        50,000.00                                         0.00                         50,000.00
Deposit / Withdrawal
ค่าขาย/ ค่าซื้อ                                                                          25,000.00               38,000.00                              -13,000.00
Sell / Buy
ดอกเบี้ยรับ / ภาษีหัก ณ ที่จ่าย                                                        0.00                                         0.00                         0.00
Interest Received / W/H Tax
ยอดเงินยกไป                                                                                                                                                     37,100.00
Cash Balance C/F
"""

TNS_WHT = """หนังสือรับรองการหักภาษี ณ ที่จ่าย ตามมาตรา 50 ทวิ แห่งประมวลรัษฎากร
เลขที่บัญชี XXX999-9
จำนวนเงินที่จ่าย 260.66   ภาษีที่หักและนำส่งไว้ 39.10
"""

TNS_LETTER = """หนังสือแจ้งเปลี่ยนแปลงข้อมูลส่วนบุคคล
เรียน    คุณ ทดสอบ ระบบ                                                                                    วันที่        15 มิถุนายน 2564
เลขที่บัญชี   999999
"""


def _pdf_db(tmpdir, docs):
    """docs: [(path, bank, text)] -> temp pdf-index.db; returns Path."""
    db = Path(tmpdir) / "pdf-index.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE docs(path TEXT PRIMARY KEY, bank TEXT,"
                " name TEXT, bytes INTEGER, status TEXT, textlen INTEGER)")
    con.execute("CREATE TABLE fts(path TEXT, text TEXT)")
    for path, bank, text in docs:
        con.execute("INSERT INTO docs VALUES(?,?,?,?,?,?)",
                    (path, bank, path.rsplit("/", 1)[-1], 0, "ok",
                     len(text)))
        con.execute("INSERT INTO fts VALUES(?,?)", (path, text))
    con.commit()
    con.close()
    return db


def _with_pdf_db(db, fn):
    old = mod.PDF_DB
    mod.PDF_DB = db
    try:
        return list(fn())
    finally:
        mod.PDF_DB = old


class TestBblStatements(unittest.TestCase):
    def test_credit_advice_yields_debit(self):
        with tempfile.TemporaryDirectory() as td:
            db = _pdf_db(td, [("bangkokbank/x-CreditAdvice.pdf",
                               "bangkokbank", BBL_CREDIT_ADVICE),
                              ("bangkokbank/x-TC.pdf", "bangkokbank",
                               BBL_TERMS_DOC)])
            rows = _with_pdf_db(db, mod.parse_bbl_statements)
        self.assertEqual(len(rows), 1)
        tx = rows[0]
        self.assertEqual(tx["bank"], "bangkokbank")
        self.assertEqual(tx["account"], "999-0-xxx000")
        self.assertEqual(tx["posted_date"], "2021-02-25")
        self.assertEqual(tx["debit"], 1234.0)
        self.assertEqual(tx["credit"], 0.0)
        self.assertEqual(tx["source"], "statement")
        self.assertEqual(tx["doc"], "bblref:1234567")
        self.assertIn("TEST COMPANY", tx["description"])
        self.assertEqual(tx["counterparty"], "kasikorn:1234567890")


class TestKkpStatements(unittest.TestCase):
    def test_dep002_rows_and_directions(self):
        with tempfile.TemporaryDirectory() as td:
            db = _pdf_db(td, [("kkp/x-DEP002.pdf", "kkp", KKP_DEP002),
                              ("kkp/x-DEP008.pdf", "kkp", KKP_DEP008_NOTICE)])
            rows = _with_pdf_db(db, mod.parse_kkp_statements)
        # DEP008 notice lacks the statement marker -> only DEP002 rows
        self.assertEqual(len(rows), 3)
        xdn, xwn, interest = rows
        self.assertEqual((xdn["credit"], xdn["debit"]), (1000.0, 0.0))
        self.assertEqual(xdn["balance"], 1000.0)
        self.assertEqual((xwn["debit"], xwn["credit"]), (400.0, 0.0))
        self.assertEqual(xwn["balance"], 600.0)
        self.assertEqual((interest["credit"], interest["debit"]),
                         (0.5, 0.0))
        self.assertEqual(interest["balance"], 600.5)
        for tx in rows:
            self.assertEqual(tx["bank"], "kkp")
            self.assertEqual(tx["account"], "9998887777")
            self.assertEqual(tx["period"], "2023-05")
            self.assertEqual(tx["source"], "statement")
        self.assertEqual(xdn["channel"], "KKAPI")
        self.assertEqual(interest["channel"], "DD4400")


class TestTnsSecStatements(unittest.TestCase):
    def _run(self, td, docs):
        db = _pdf_db(td, docs)
        return _with_pdf_db(db, mod.parse_tns_sec_statements)

    def test_confirmation_net_settlement(self):
        with tempfile.TemporaryDirectory() as td:
            rows = self._run(td, [("thanachart-sec/x-D008.pdf",
                                   "thanachart-sec", TNS_CONFIRMATION)])
        self.assertEqual(len(rows), 1)
        tx = rows[0]
        self.assertEqual(tx["bank"], "set")
        self.assertEqual(tx["account"], "99-999999-9")
        self.assertEqual(tx["posted_date"], "2014-01-15")  # settle date
        self.assertEqual(tx["debit"], 1011.6)
        self.assertEqual(tx["credit"], 0.0)
        self.assertEqual(tx["balance"], 511.6)
        self.assertEqual(tx["doc"], "tnsdoc:CN-20140110-00123")
        self.assertEqual(tx["period"], "2014-01")

    def test_slip_deposit_and_withdrawal(self):
        withdrawal = TNS_SLIP.replace("ฝาก / Deposit", "ถอน / Withdrawal")
        with tempfile.TemporaryDirectory() as td:
            rows = self._run(td, [("thanachart-sec/a-D021.pdf",
                                   "thanachart-sec", TNS_SLIP),
                                  ("thanachart-sec/b-D021.pdf",
                                   "thanachart-sec", withdrawal)])
        self.assertEqual(len(rows), 2)
        dep, wd = rows
        self.assertEqual((dep["credit"], dep["debit"]), (30000.0, 0.0))
        self.assertEqual(dep["account"], "999999-9")
        self.assertEqual(dep["posted_date"], "2017-02-02")
        self.assertIn("ATS Test Bank", dep["counterparty"])
        self.assertEqual((wd["debit"], wd["credit"]), (30000.0, 0.0))

    def test_monthly_cash_movements(self):
        with tempfile.TemporaryDirectory() as td:
            rows = self._run(td, [("thanachart-sec/x-M007.pdf",
                                   "thanachart-sec", TNS_MONTHLY)])
        # interest row is all-zero -> skipped; dep/wd + sell/buy remain
        self.assertEqual(len(rows), 2)
        dep, sb = rows
        self.assertEqual(dep["channel"], "monthly-statement")
        self.assertEqual((dep["credit"], dep["debit"]), (50000.0, 0.0))
        self.assertEqual((sb["credit"], sb["debit"]), (25000.0, 38000.0))
        for tx in rows:
            self.assertEqual(tx["account"], "99-999999-9")
            self.assertEqual(tx["posted_date"], "2018-05-31")
            self.assertEqual(tx["period"], "2018-05")
        self.assertIn("Deposit / Withdrawal", dep["description"])
        self.assertIn("Sell / Buy", sb["description"])

    def test_non_statement_docs_yield_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            rows = self._run(td, [
                ("thanachart-sec/x-M008.pdf", "thanachart-sec", TNS_WHT),
                ("thanachart-sec/x-D029.pdf", "thanachart-sec", TNS_LETTER),
                ("thanachartsec/x-factsheet.pdf", "thanachartsec",
                 "Factsheet research report. No statement markers.")])
        self.assertEqual(rows, [])

    def test_monthly_dedupes_same_statement_month(self):
        # hash-prefixed re-download of the same monthly statement
        dup = TNS_MONTHLY.replace("For the Month of           05/2018",
                                  "For the Month of           05/2018")
        with tempfile.TemporaryDirectory() as td:
            rows = self._run(td, [
                ("thanachart-sec/201806-TNS_M007_20180531_01_99_00.pdf",
                 "thanachart-sec", TNS_MONTHLY),
                ("thanachart-sec/201806-abcdef-TNS_M007_20180531_01_99_00.pdf",
                 "thanachart-sec", dup)])
        self.assertEqual(len(rows), 2)  # not 4


if __name__ == "__main__":
    unittest.main()
