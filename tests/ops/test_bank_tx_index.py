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


KTC_SPEND = {
    "subject": "แจ้งยืนยันรายการใช้จ่ายออนไลน์ผ่านบัตรเครดิต KTC (สำเร็จ)",
    "date": "2024-03-15T09:30:00Z",
    "msgid": "ktc-msg-001",
    "text": """เรียน คุณลูกค้าทดสอบ
เรื่อง แจ้งยืนยันรายการใช้จ่ายออนไลน์ผ่านบัตรเครดิต KTC (สำเร็จ)

หมายเลขบัตรเครดิต KTC : 4216 68XX XXXX 5819
ร้านค้า : ร้านค้าทดสอบออนไลน์
จำนวน : 1,234.56 THB
วันที่ทำรายการ : 15/03/2024 เวลา 16:30:00
รหัสอ้างอิง : KTC20240315001
""",
}

KTC_SPEND_USD = {
    "subject": "แจ้งยืนยันรายการใช้จ่ายผ่านบัตรเครดิต KTC (สำเร็จ)",
    "date": "2024-06-01T02:00:00Z",
    "msgid": "ktc-msg-002",
    "text": """หมายเลขบัตรเครดิต KTC : XXXX-XXXX-XXXX-2339
ร้านค้า : OVERSEAS SHOP TEST
จำนวน : 45.67 USD
วันที่ทำรายการ : 01/06/2024 เวลา 09:00:00
""",
}

KTC_BILLPAY = {
    "subject": "แจ้งผลการชำระค่าบัตร KTC (สำเร็จ)",
    "date": "2024-01-05T03:00:00Z",
    "msgid": "ktc-msg-003",
    "text": """เรื่อง แจ้งผลการชำระค่าบัตร KTC (สำเร็จ)

หมายเลขบัตร : XXXX-XXXX-XXXX-4391
ธนาคาร : ธนาคารกรุงไทย
หมายเลขบัญชี : 123-4-56789-0
จำนวนเงินที่ชำระ : 2,404.21
วันที่ทำรายการ : 05/01/2024 เวลา 10:15:00
รหัสอ้างอิง : PAY20240105001
""",
}

KTC_CASHW = {
    "subject": "แจ้งผลการทำรายการเบิกถอนเงินสด (สำเร็จ)",
    "date": "2016-12-07T05:00:00Z",
    "msgid": "ktc-msg-004",
    "text": """เรื่อง แจ้งผลการทำรายการเบิกถอนเงินสด (สำเร็จ)

หมายเลขบัตร : XXXX-XXXX-XXXX-5958
จำนวนเงิน(บาท) : 30,000.00
ธนาคาร : ธนาคารกรุงไทย
โอนเงินเข้าเลขที่บัญชี : 123-4-56789-0
โอนเงินเข้าชื่อบัญชี : นายทดสอบ ระบบ
วันที่ทำรายการ : 07/12/2016 เวลา 12:00:00
""",
}

KTC_LOGIN = {
    "subject": "แจ้งการเข้าสู่ระบบ KTC Online",
    "date": "2024-03-15T09:00:00Z",
    "msgid": "ktc-msg-005",
    "text": "มีการเข้าสู่ระบบเมื่อ 15/03/2024 16:00:00",
}

PP_RECEIPT = {
    "subject": "Receipt for Your Payment to Example Hosting",
    "date": "2020-05-01T10:00:00Z",
    "msgid": "pp-msg-001",
    "text": """You paid $29.99 USD
Transaction ID: ABC123XYZ456
Payment amount sent $29.99 USD
Fee $0.00 USD
You sent a payment of $29.99 USD to Example Hosting (billing@example.com)
""",
}

PP_RECEIPT_SUBTOTAL = {
    "subject": "Jean Doe just paid for your invoice 0001",
    "date": "2012-10-18T10:00:00Z",
    "msgid": "pp-msg-002",
    "text": """You received a payment
Transaction ID: 66T00000TEST0000
Dear Test User
Customer
Jean Doe
jean@example.com
Description
Unit price
Qty
Amount
Web design service
$15.00
1.000
$15.00
Subtotal
$15.00
Postage and packaging
$0.00
Total
$15.00 USD
Payment
$15.00 USD
Invoice ID 0001
""",
}

PP_REFUND_IN = {
    "subject": "Refund from Example Vendor",
    "date": "2021-03-01T10:00:00Z",
    "msgid": "pp-msg-003",
    "text": """Example Vendor just sent you a refund of $10.00 USD
Transaction ID: REF000999
""",
}

PP_NEWSLETTER = {
    "subject": "Stay logged in on this trusted device",
    "date": "2020-01-01T10:00:00Z",
    "msgid": "pp-msg-004",
    "text": "security notice, no money movement",
}

KA_CONFIRM = {
    "subject": "K-Cyber Invest : Confirming investment unit transactions",
    "date": "2020-06-15T10:00:00Z",
    "msgid": "ka-msg-001",
    "text": """เรียน คุณลูกค้าทดสอบ
เรื่อง Confirming investment unit transactions

รายการซื้อขายหน่วยลงทุนที่ทำรายการสำเร็จแล้ว มีดังนี้

12/06/2020
ขายคืน
กองทุนทดสอบ
K-Cyber Invest
0000-686-5-05195-4/01
8,999.6850
100,000.00
11.1111

Subject: Confirming investment unit transactions

Investment unit transactions confirmed:

12/06/2020
Redemption
Test Fund
K-Cyber Invest
0000-686-5-05195-4/01
8,999.6850
100,000.00
11.1111

คำเตือน
Warning: do not reply
""",
}

KA_ORDER_ACK = {
    "subject": "ตอบรับคำสั่งซื้อหน่วยลงทุน (K-Cyber Invest)",
    "date": "2020-06-15T09:00:00Z",
    "msgid": "ka-msg-002",
    "text": "คำสั่งซื้อที่ท่านส่งได้รับการตอบรับแล้ว",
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
            currency TEXT NOT NULL DEFAULT 'THB',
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


class TestKtcParser(unittest.TestCase):
    def test_online_spend_thb(self):
        rows = mod.parse_ktc_alert(KTC_SPEND)
        self.assertEqual(len(rows), 1)
        tx = rows[0]
        self.assertEqual(tx["bank"], "ktc")
        self.assertEqual(tx["account"], "card-5819")
        self.assertEqual(tx["posted_date"], "2024-03-15")  # email date
        self.assertEqual(tx["debit"], 1234.56)
        self.assertEqual(tx["credit"], 0.0)
        self.assertEqual(tx["currency"], "THB")
        self.assertIn("ร้านค้าทดสอบ", tx["counterparty"])
        self.assertEqual(tx["doc"], "ktc:ktc-msg-001")

    def test_spend_foreign_currency(self):
        tx = mod.parse_ktc_alert(KTC_SPEND_USD)[0]
        self.assertEqual(tx["account"], "card-2339")
        self.assertEqual(tx["debit"], 45.67)
        self.assertEqual(tx["currency"], "USD")

    def test_billpay_is_card_credit_only(self):
        rows = mod.parse_ktc_alert(KTC_BILLPAY)
        self.assertEqual(len(rows), 1)
        tx = rows[0]
        self.assertEqual(tx["account"], "card-4391")
        self.assertEqual(tx["credit"], 2404.21)
        self.assertEqual(tx["debit"], 0.0)
        self.assertEqual(tx["posted_date"], "2024-01-05")
        self.assertEqual(tx["doc"], "ktc:PAY20240105001")
        self.assertIn("กรุงไทย", tx["counterparty"])

    def test_cash_advance_emits_two_legs(self):
        rows = mod.parse_ktc_alert(KTC_CASHW)
        self.assertEqual(len(rows), 2)
        card_leg, bank_leg = rows
        self.assertEqual(card_leg["bank"], "ktc")
        self.assertEqual(card_leg["account"], "card-5958")
        self.assertEqual(card_leg["debit"], 30000.0)
        self.assertEqual(bank_leg["bank"], "krungthai")
        self.assertEqual(bank_leg["account"], "123-4-56789-0")
        self.assertEqual(bank_leg["credit"], 30000.0)
        self.assertEqual(bank_leg["doc"], card_leg["doc"])

    def test_login_alert_skipped(self):
        self.assertEqual(mod.parse_ktc_alert(KTC_LOGIN), [])


class TestPaypalParser(unittest.TestCase):
    def test_receipt_out_usd(self):
        rows = mod.parse_paypal_alert(PP_RECEIPT)
        self.assertEqual(len(rows), 1)
        tx = rows[0]
        self.assertEqual(tx["bank"], "paypal")
        self.assertEqual(tx["account"], "paypal-balance")
        self.assertEqual(tx["debit"], 29.99)
        self.assertEqual(tx["credit"], 0.0)
        self.assertEqual(tx["currency"], "USD")
        self.assertEqual(tx["doc"], "ppay:ABC123XYZ456")
        self.assertIn("Example Hosting", tx["counterparty"])
        self.assertIn("billing@example.com", tx["counterparty"])

    def test_invoice_payment_subtotal_not_currency(self):
        # regression: 'Subtotal\n$15.00\nPostage' must not yield ccy=POS
        tx = mod.parse_paypal_alert(PP_RECEIPT_SUBTOTAL)[0]
        self.assertEqual(tx["credit"], 15.0)
        self.assertEqual(tx["currency"], "USD")
        self.assertIn("Jean Doe", tx["counterparty"])

    def test_refund_is_credit(self):
        tx = mod.parse_paypal_alert(PP_REFUND_IN)[0]
        self.assertEqual(tx["credit"], 10.0)
        self.assertEqual(tx["debit"], 0.0)
        self.assertEqual(tx["doc"], "ppay:REF000999")
        self.assertEqual(tx["counterparty"], "Example Vendor")

    def test_newsletter_skipped(self):
        self.assertEqual(mod.parse_paypal_alert(PP_NEWSLETTER), [])


class TestKassetParser(unittest.TestCase):
    def test_confirm_yields_one_row_thai_wins(self):
        rows = mod.parse_kasset_alert(KA_CONFIRM)
        self.assertEqual(len(rows), 1)  # EN echo not double-counted
        tx = rows[0]
        self.assertEqual(tx["bank"], "kasikornasset")
        self.assertEqual(tx["account"], "0000-686-5-05195-4/01")
        self.assertEqual(tx["posted_date"], "2020-06-12")
        self.assertEqual(tx["credit"], 100000.0)   # sell = proceeds in
        self.assertEqual(tx["debit"], 0.0)
        self.assertEqual(tx["currency"], "THB")
        self.assertTrue(tx["doc"].startswith("kasset:ka-msg-001:"))
        self.assertIn("ขายคืน", tx["description"])

    def test_order_ack_skipped(self):
        self.assertEqual(mod.parse_kasset_alert(KA_ORDER_ACK), [])


class TestNewSourceDispatch(unittest.TestCase):
    """parse_alerts() routing for ktc/paypal/kasikornasset.jsonl."""

    def _dispatch(self, fname, msg):
        with tempfile.TemporaryDirectory() as td:
            jf = Path(td) / fname
            jf.write_text(json.dumps(msg) + "\n")
            old = mod.ALERT_DIR
            mod.ALERT_DIR = Path(td)
            try:
                return list(mod.parse_alerts())
            finally:
                mod.ALERT_DIR = old

    def test_ktc_dispatch(self):
        rows = self._dispatch("ktc.jsonl", KTC_SPEND_USD)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["bank"], "ktc")
        self.assertEqual(rows[0]["currency"], "USD")

    def test_paypal_dispatch(self):
        rows = self._dispatch("paypal.jsonl", PP_RECEIPT)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["doc"], "ppay:ABC123XYZ456")

    def test_kasset_dispatch(self):
        rows = self._dispatch("kasikornasset.jsonl", KA_CONFIRM)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["bank"], "kasikornasset")

    def test_etoro_marketing_yields_nothing(self):
        rows = self._dispatch("etoro.jsonl", {
            "subject": "Weekly market newsletter",
            "date": "2024-01-01T00:00:00Z",
            "msgid": "et-1",
            "text": "market update, no transactions"})
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
