#!/usr/bin/env python3
"""ylg-email-sync — YLG Gold Wallet Hotmail -> ~/gold-eval/gold_position.json

Card ylg-email-gold-position-sync (OPS-2201). Replaces the ~30min manual
reconciliation Tony did on 2026-12-12: scans tonezzz@hotmail.com via
scripts/hotmail-graph.py (Graph OAuth2, ~/.config/secrets/hotmail-graph.env)
for YLG Gold Wallet mail and keeps gold_position.json honest.

Signals (sender ylggoldwallet@*, both ylgcorporation.co.th and legacy
ylgbullion.co.th):

  Daily Statement   subject "YLG Gold Wallet : Daily Statement <thai date>"
                    PDF attachment daily_YYYYMMDD_00231489.pdf — per-order
                    rows (txn id == order id, e.g. S-20261211-18956) plus
                    closing BG balance. AUTHORITATIVE for position_bg.
                    NOTE: statements only appear for some trade days
                    (observed gaps Dec-9/10/12-2026) — newest wins, gaps
                    are normal, not an error.
  Monthly Statement subject "YLG Gold Wallet :Monthly Statement ..."
                    PDF monthly_YYYYMM_00231489.pdf — B/F balance, BUY/SELL
                    aggregates (avg USD/BG, USD total, BG qty), closing
                    balance. Fallback position source + provenance.
  Order confirms    subject "[YLG Gold Wallet] ยืนยันคำสั่งซื้อ/ขายทองคำ
                    ผ่านระบบเป๋าตัง" — NO attachment; inline Thai body has
                    หมายเลขคำสั่งซื้อขาย B-/S-YYYYMMDD-NNNN, จำนวนทอง BG,
                    ราคาต่อหน่วย USD/BG, จำนวนเงิน USD. Confirm mail ==
                    executed trade (failed/expired orders produce none —
                    verified against Dec-2026 flow).

Merge contract (merge-not-overwrite — manual edits survive):

  position_bg            sync-owned: closing YLGBGUSD (BG) of the NEWEST
                         daily statement (monthly close as fallback).
                         Skip when gold_position.json sets
                         "ylg_sync": {"freeze_position": true}.
  buy_lots               sync APPENDS confirmed buys it has not seen
                         (dedup by order id against order_id field AND
                         evidence text). Entries it creates carry
                         src="ylg-email-sync" + order_id. It flips
                         held -> "sold-<date>" ONLY on its own entries,
                         LIFO vs confirmed sells (lot.date <= sell.date);
                         manual entries' status is never touched.
                         Sells beyond sync-owned lots are reported as
                         unmatched_sell_bg, not applied.
  recent_bg /            recomputed as the newest buy_lots entry whose
  recent_cost_usd_bg     status == "held" (any src — file status is the
                         contract for manual rows).
  usd_lots               UNTOUCHED by default: observed Dec-2026 flow
                         settles THB-direct via Paotang (no USD held ->
                         21d tracker N/A). Opt in per-file with
                         "ylg_sync": {"usd_lots_from_sells": true} — then
                         each confirmed sell appends {usd, at, oid}.
  asks / floor_thb_bg /  never touched.
  note / unknown keys    never touched.

Also appends every newly-seen event to ~/gold-eval/ylg_email_events.jsonl
(sync-owned ledger; trades.jsonl is NOT written — its monthly-aggregate
rows would double-count per-order email rows).

State: ~/.local/state/ylg-email-sync/state.json — scan watermark,
processed message ids, accumulated events/statements (survives restarts
and mail aging out of the scan window).

Off switch: touch ~/.config/ylg-email-sync.off
Env: YLG_GRAPH_PY, YLG_GOLD_EVAL, YLG_STATE_DIR, YLG_SCAN_DAYS (bootstrap
window, default 45), YLG_OVERLAP_H (default 48), YLG_MAX_PAGES (default 40).

Runs on tony-dell via ylg-email-sync.timer (ssot.jobs.yml). Stdlib only;
pdftotext (poppler-utils) preferred for PDFs, pypdf fallback.
"""
from __future__ import annotations

import argparse
import base64
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GRAPH_PY = Path(os.environ.get(
    "YLG_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
GOLD_EVAL = Path(os.environ.get("YLG_GOLD_EVAL", HOME / "gold-eval"))
POS_PATH = GOLD_EVAL / "gold_position.json"
EVENTS_PATH = GOLD_EVAL / "ylg_email_events.jsonl"
STATE_DIR = Path(os.environ.get(
    "YLG_STATE_DIR", HOME / ".local/state/ylg-email-sync"))
STATE_PATH = STATE_DIR / "state.json"
OFF_FILE = Path(os.environ.get(
    "YLG_OFF_FILE", HOME / ".config/ylg-email-sync.off"))

ICT = timezone(timedelta(hours=7))
BOOTSTRAP_DAYS = int(os.environ.get("YLG_SCAN_DAYS", "45"))
OVERLAP_H = float(os.environ.get("YLG_OVERLAP_H", "48"))
MAX_PAGES = int(os.environ.get("YLG_MAX_PAGES", "40"))   # x $top=50
PAGE_SIZE = 50
MAX_PROCESSED = 2000
MAX_RETRIES = 5
EPS = 1e-6

SENDER_RE = re.compile(r"^ylggoldwallet@", re.I)
SUBJ_DAILY = re.compile(r"daily\s+statement", re.I)
SUBJ_MONTHLY = re.compile(r"monthly\s+statement", re.I)
SUBJ_BUY = re.compile("ยืนยันคำสั่งซื้อ")
SUBJ_SELL = re.compile("ยืนยันคำสั่งขาย")

TXN_RE = re.compile(
    r"^\s*([A-Z]-\d{8}-\d+)\s+([\d,]+(?:\.\d+)?)\s+"
    r"([\d,]+(?:\.\d+)?)\s+([\d,]+(?:\.\d+)?)\s*$")
AGG_RE = re.compile(r"^\s*(B/F|BUY|SELL)\b(.*)$")
NUM_RE = re.compile(r"[\d,]+(?:\.\d+)?")
PROD_RE = re.compile(r"(YLGOZUSD|YLGKGUSD|YLGBGUSD)\s*\((OZ|KG|BG)\)")
BAL_RE = re.compile(
    r"(YLGOZUSD|YLGKGUSD|YLGBGUSD)\s*\((OZ|KG|BG)\)\s+([\d,]+(?:\.\d+)?)\s*$")
ATT_PDF_RE = re.compile(r"\.pdf$", re.I)

CONF_ORDER_RE = re.compile(r"หมายเลขคำสั่งซื้อขาย\s*:\s*([A-Z]-\d{8}-\d+)")
CONF_QTY_RE = re.compile(r"จำนวนทอง[^\n:]*:\s*([\d,]+(?:\.\d+)?)\s*BG", re.I)
CONF_PRICE_RE = re.compile(r"ราคาต่อหน่วย[^\n:]*:\s*([\d,]+(?:\.\d+)?)")
CONF_TOTAL_RE = re.compile(r"จำนวนเงิน\s*:\s*([\d,]+(?:\.\d+)?)\s*USD")
CONF_PRODUCT_RE = re.compile(r"รหัสสินค้า\s*:\s*([A-Za-z0-9]+)")


def say(msg):
    print(f"{datetime.now(ICT):%Y-%m-%d %H:%M} {msg}", flush=True)


def load_graph():
    """Import scripts/hotmail-graph.py as a module (dash in filename)."""
    if not GRAPH_PY.exists():
        raise SystemExit(f"FATAL: hotmail-graph.py not found at {GRAPH_PY}")
    spec = importlib.util.spec_from_file_location("hotmail_graph", GRAPH_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- mail scan ------------------------------------------------------------

def _graph_get(hg, env, url):
    """GET a Graph URL — relative paths go through hg.graph (base
    prepended); @odata.nextLink pages are absolute and must not be."""
    if url.startswith("http"):
        return hg._get_json(url, hg.get_access_token(env))
    return hg.graph(env, url)


def scan_inbox(hg, env, since_iso, max_pages=MAX_PAGES):
    """Page inbox newest->oldest from `since_iso`.

    Returns (msgs, covered_from): covered_from is the oldest
    receivedDateTime listed when the page cap cut the scan short, else
    None (window fully covered -> caller may advance watermark to now)."""
    params = urllib.parse.urlencode({
        "$filter": f"receivedDateTime ge {since_iso}",
        "$orderby": "receivedDateTime desc",
        "$top": str(PAGE_SIZE),
        "$select": "id,subject,from,receivedDateTime,hasAttachments"})
    url = "me/mailFolders/inbox/messages?" + params
    msgs, covered_from, pages = [], None, 0
    while url and pages < max_pages:
        data = _graph_get(hg, env, url)
        val = data.get("value", [])
        if val:
            covered_from = val[-1].get("receivedDateTime") or covered_from
        msgs.extend(val)
        pages += 1
        url = data.get("@odata.nextLink")
    return msgs, (covered_from if url else None)


def sender_of(m):
    return (((m.get("from") or {}).get("emailAddress") or {})
            .get("address") or "").lower()


def classify(subject):
    s = subject or ""
    if SUBJ_DAILY.search(s):
        return "daily"
    if SUBJ_MONTHLY.search(s):
        return "monthly"
    if SUBJ_BUY.search(s):
        return "buy"
    if SUBJ_SELL.search(s):
        return "sell"
    return "other"


# ---- body / pdf helpers ---------------------------------------------------

def html_to_text(body_html):
    t = re.sub(r"<br\s*/?>", "\n", body_html or "", flags=re.I)
    t = re.sub(r"</(p|div|tr|li|table|h\d)>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in t.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def pdf_text(data: bytes):
    """PDF bytes -> text. pdftotext -layout primary, pypdf fallback."""
    if shutil.which("pdftotext"):
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
            tf.write(data)
            tmp = tf.name
        try:
            r = subprocess.run(
                ["pdftotext", "-layout", tmp, "-"],
                capture_output=True, timeout=60)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.decode("utf-8", errors="replace")
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    try:
        import io
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    except Exception as e:
        raise RuntimeError(f"pdf text extraction failed: {e}")


def fetch_attachment_bytes(hg, env, msg_id, att_id):
    """Raw bytes for one attachment via the $value endpoint."""
    base = hg.env_get(env, "HOTMAIL_GRAPH_BASE",
                      hg.GRAPH_BASE).rstrip("/")
    token = hg.get_access_token(env)
    url = (f"{base}/me/messages/{urllib.parse.quote(msg_id)}"
           f"/attachments/{urllib.parse.quote(att_id)}/$value")
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}", "User-Agent": hg.UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def fetch_attachments(hg, env, msg_id):
    """Return list of (name, bytes) for file attachments on a message."""
    # NB: contentBytes is returned by default but is NOT $select-able —
    # requesting it explicitly 400s ("Could not find a property named
    # 'contentBytes'").
    atts = hg.graph(
        env, "me/messages/" + urllib.parse.quote(msg_id) + "/attachments"
        + "?$select=id,name,size,contentType,isInline")
    out = []
    for a in atts.get("value", []):
        if "fileAttachment" not in (a.get("@odata.type") or ""):
            continue
        name = a.get("name") or "att"
        data = None
        if a.get("contentBytes"):
            try:
                data = base64.b64decode(a["contentBytes"])
            except Exception:
                data = None
        if data is None and a.get("id"):
            try:
                data = fetch_attachment_bytes(hg, env, msg_id, a["id"])
            except Exception as e:
                say(f"  attachment {name} $value failed: {e}")
        if data:
            out.append((name, bytes(data)))
    return out


def fetch_body(hg, env, msg_id):
    m = hg.graph(env, "me/messages/" + urllib.parse.quote(msg_id)
                 + "?$select=body")
    return (m.get("body") or {}).get("content", "")


# ---- parsers --------------------------------------------------------------

def _num(s):
    try:
        return float(str(s).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_statement_pdf(text):
    """Parse daily_/monthly_ statement text.

    Sections are per-product (YLGOZUSD/YLGKGUSD/YLGBGUSD). Returns
    {"products": {sym: {"close": bg_or_none}}, "txns": [...], "aggs": [...]}.
    """
    products, txns, aggs = {}, [], []
    cur = None
    for raw in text.splitlines():
        line = raw.rstrip()
        pm = PROD_RE.search(line)
        if pm:
            cur = f"{pm.group(1)}({pm.group(2)})"
            products.setdefault(cur, {"close": None})
            # no continue: balance lines "YLGBGUSD (BG)  51.00" also
            # match PROD_RE — BAL_RE below must still see them.
        bm = BAL_RE.search(line)
        if bm:
            sym = f"{bm.group(1)}({bm.group(2)})"
            products.setdefault(sym, {"close": None})
            products[sym]["close"] = _num(bm.group(3))
            continue
        tm = TXN_RE.match(line)
        if tm:
            oid, price, total, qty = tm.groups()
            side = {"B": "buy", "S": "sell", "R": "withdraw"}.get(
                oid[0], oid[0].lower())
            txns.append({
                "order_id": oid, "side": side,
                "date": f"{oid[2:6]}-{oid[6:8]}-{oid[8:10]}",
                "usd_bg": _num(price), "usd_total": _num(total),
                "bg": _num(qty), "product": cur,
            })
            continue
        am = AGG_RE.match(line)
        if am and cur:
            nums = [n for n in (_num(x) for x in NUM_RE.findall(am.group(2)))
                    if n is not None]
            row = {"kind": am.group(1), "product": cur}
            if am.group(1) == "B/F":
                row["bg"] = nums[-1] if nums else None
            elif len(nums) >= 3:
                row["usd_bg"], row["usd_total"], row["bg"] = nums[-3:]
            aggs.append(row)
    return {"products": products, "txns": txns, "aggs": aggs}


def stmt_key(kind, name):
    m = re.search(r"(daily|monthly)_(\d+)_", name or "", re.I)
    if not m:
        return None
    digits = m.group(2)
    if m.group(1).lower() == "daily" and len(digits) == 8:
        return f"daily:{digits}"
    if m.group(1).lower() == "monthly" and len(digits) == 6:
        return f"monthly:{digits}"
    return None


def parse_confirm_body(text, subject):
    """Inline order-confirmation body -> event dict or None."""
    om = CONF_ORDER_RE.search(text)
    if not om:
        return None
    order_id = om.group(1)
    side = ("buy" if SUBJ_BUY.search(subject or "")
            else "sell" if SUBJ_SELL.search(subject or "")
            else {"B": "buy", "S": "sell"}.get(order_id[0]))
    if side is None:
        return None
    pm = CONF_PRODUCT_RE.search(text)
    qty_m = CONF_QTY_RE.search(text)
    if not qty_m:
        return None
    price_m = CONF_PRICE_RE.search(text)
    total_m = CONF_TOTAL_RE.search(text)
    return {
        "order_id": order_id, "side": side,
        "date": f"{order_id[2:6]}-{order_id[6:8]}-{order_id[8:10]}",
        "product": pm.group(1) if pm else None,
        "bg": _num(qty_m.group(1)),
        "usd_bg": _num(price_m.group(1)) if price_m else None,
        "usd_total": _num(total_m.group(1)) if total_m else None,
    }


# ---- state ----------------------------------------------------------------

def load_state():
    try:
        return json.loads(STATE_PATH.read_text())
    except Exception:
        return {}


def save_state(st):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1))
    os.replace(tmp, STATE_PATH)


def trim_processed(st):
    proc = st.get("processed") or {}
    if len(proc) > MAX_PROCESSED:
        items = sorted(proc.items(),
                       key=lambda kv: (kv[1] or {}).get("at", ""))
        st["processed"] = dict(items[-MAX_PROCESSED:])


# ---- gold_position.json merge --------------------------------------------

def load_pos():
    try:
        return json.loads(POS_PATH.read_text())
    except Exception:
        return {}


def write_pos(pos):
    GOLD_EVAL.mkdir(parents=True, exist_ok=True)
    tmp = POS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(pos, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, POS_PATH)


def bg_product(product):
    return product is None or str(product).startswith("YLGBGUSD")


def bg_close(statement):
    return (statement.get("products") or {}).get(
        "YLGBGUSD(BG)", {}).get("close")


def desired_position_bg(st):
    """Newest authoritative BG balance: daily stmt by stmt date, else
    monthly by period."""
    stmts = st.get("statements") or {}
    for prefix in ("daily:", "monthly:"):
        keys = sorted((k for k in stmts if k.startswith(prefix)),
                      reverse=True)
        for k in keys:
            c = bg_close(stmts[k].get("parsed") or {})
            if c is not None:
                return c, stmts[k]
    return None, None


def collect_events(st):
    """All known trade events, deduped by order id."""
    evs = st.get("events") or {}
    buys = sorted((e for e in evs.values()
                   if e.get("side") == "buy" and bg_product(e.get("product"))),
                  key=lambda e: (e.get("date") or "",
                                 e.get("order_id") or ""))
    sells = sorted((e for e in evs.values()
                    if e.get("side") == "sell"
                    and bg_product(e.get("product"))),
                   key=lambda e: (e.get("date") or "",
                                  e.get("order_id") or ""))
    return buys, sells


def merge_position(pos, st, changes):
    """Apply sync-owned fields to pos (mutated). Returns pos."""
    sync_cfg = pos.get("ylg_sync") or {}

    # --- position_bg from newest authoritative statement ---
    want_bg, src_stmt = desired_position_bg(st)
    if want_bg is not None and not sync_cfg.get("freeze_position"):
        cur = pos.get("position_bg")
        try:
            cur_f = float(cur) if cur is not None else None
        except (TypeError, ValueError):
            cur_f = None
        if cur_f is None or abs(cur_f - want_bg) > EPS:
            changes.append(f"position_bg {cur} -> {want_bg} "
                           f"({src_stmt.get('key')})")
            pos["position_bg"] = want_bg

    buys, sells = collect_events(st)

    # --- buy_lots: append unseen confirmed buys ---
    # Dedup: (1) order id substring anywhere in existing entries, and
    # (2) (date, bg, usd_bg) tuple — manual entries often lack order_id
    # (evidence is a slip filename) but always carry the trade facts.
    lots = pos.get("buy_lots")
    lots_existed = isinstance(lots, list)
    if not lots_existed:
        lots = []

    def _lot_matches(l, ev):
        if not isinstance(l, dict):
            return False
        if ev["order_id"] in json.dumps(l, ensure_ascii=False):
            return True
        try:
            return (l.get("date") == ev.get("date")
                    and abs(float(l.get("bg") or -1)
                            - float(ev.get("bg") or -2)) < EPS
                    and l.get("usd_bg") is not None
                    and ev.get("usd_bg") is not None
                    and abs(float(l["usd_bg"]) - float(ev["usd_bg"])) < 0.01)
        except (TypeError, ValueError):
            return False

    for ev in buys:
        oid = ev.get("order_id")
        if not oid or any(_lot_matches(l, ev) for l in lots):
            continue
        lots.append({
            "date": ev.get("date"),
            "order_id": oid,
            "bg": ev.get("bg"),
            "usd_bg": ev.get("usd_bg"),
            "usd_total": ev.get("usd_total"),
            "status": "held",
            "src": "ylg-email-sync",
            "evidence": f"{ev.get('kind', 'order')} mail "
                        f"{(ev.get('msg_at') or '')[:10]}",
        })
        changes.append(f"buy_lot += {oid} {ev.get('bg')}BG "
                       f"@{ev.get('usd_bg')}")
    if lots_existed or lots:
        pos["buy_lots"] = lots

    # --- LIFO sell matching against sync-owned held lots only ---
    sync_lots = [l for l in lots
                 if isinstance(l, dict)
                 and l.get("src") == "ylg-email-sync"]
    owned = [l for l in sync_lots if l.get("status") == "held"]
    owned.sort(key=lambda l: (l.get("date") or "",
                              l.get("order_id") or ""), reverse=True)
    for sev in sells:
        rem = float(sev.get("bg") or 0) - float(
            sev.get("consumed_bg") or 0)
        if rem <= EPS:
            continue
        sdate = sev.get("date") or ""
        for lot in list(owned):
            if rem <= EPS:
                break
            ldate = lot.get("date") or ""
            if ldate and sdate and ldate > sdate:
                continue          # can't sell a future lot
            take = min(rem, float(lot.get("bg") or 0))
            if take <= EPS:
                continue
            lot["bg"] = round(float(lot["bg"]) - take, 6)
            rem -= take
            sev["consumed_bg"] = round(
                float(sev.get("consumed_bg") or 0) + take, 6)
            if lot["bg"] <= EPS:
                lot["status"] = f"sold-{sdate}"
                lot["sold_order_id"] = sev.get("order_id")
                owned.remove(lot)
                changes.append(f"lot {lot.get('order_id')} -> "
                               f"sold-{sdate} ({sev.get('order_id')})")
            else:
                changes.append(f"lot {lot.get('order_id')} bg -> "
                               f"{lot['bg']} (partial sell "
                               f"{sev.get('order_id')})")

    # unmatched = unconsumed sell bg in the sync-managed era only (sells
    # dated before the first sync-owned lot are pre-sync history — the
    # manual file already accounts for them; warning on them forever
    # would be alert fatigue).
    sync_dates = [l.get("date") for l in sync_lots if l.get("date")]
    era_start = min(sync_dates) if sync_dates else None
    unmatched = 0.0
    if sync_lots:
        for s in sells:
            sd = s.get("date") or ""
            if era_start and sd and sd < era_start:
                continue
            unmatched += max(0.0, float(s.get("bg") or 0)
                             - float(s.get("consumed_bg") or 0))
    if unmatched > EPS:
        st["unmatched_sell_bg"] = round(unmatched, 6)
        changes.append(f"WARN unmatched sell bg {unmatched:.2f} "
                       "(exceeds sync-owned lots; manual lots untouched)")
    elif st.get("unmatched_sell_bg"):
        st.pop("unmatched_sell_bg", None)

    # --- recent_bg / recent_cost_usd_bg = newest held lot ---
    held = [l for l in lots if isinstance(l, dict)
            and l.get("status") == "held" and l.get("bg")]
    if held:
        held.sort(key=lambda l: (l.get("date") or "",
                                 l.get("order_id") or ""))
        newest = held[-1]
        rec_bg = float(newest["bg"])
        rec_cost = newest.get("usd_bg")
        if rec_cost is None and newest.get("usd_total") and rec_bg:
            rec_cost = float(newest["usd_total"]) / rec_bg
        for key, val in (("recent_bg", rec_bg),
                         ("recent_cost_usd_bg", rec_cost)):
            cur = pos.get(key)
            try:
                cur_f = float(cur) if cur is not None else None
            except (TypeError, ValueError):
                cur_f = None
            new_f = float(val) if val is not None else None
            if (cur_f is None) != (new_f is None) or (
                    cur_f is not None and new_f is not None
                    and abs(cur_f - new_f) > EPS):
                changes.append(f"{key} {cur} -> {val}")
                pos[key] = val
    elif lots:
        for key in ("recent_bg", "recent_cost_usd_bg"):
            if pos.get(key) is not None:
                changes.append(f"{key} {pos.get(key)} -> None")
                pos[key] = None

    # --- usd_lots (opt-in only) ---
    if sync_cfg.get("usd_lots_from_sells"):
        lots_u = pos.get("usd_lots")
        if not isinstance(lots_u, list):
            lots_u = []
            pos["usd_lots"] = lots_u
        have = {l.get("oid") for l in lots_u if isinstance(l, dict)}
        for sev in sells:
            oid = sev.get("order_id")
            usd = sev.get("usd_total")
            sdate = sev.get("date")
            if oid and usd and oid not in have and sdate:
                lots_u.append({"usd": usd, "at": sdate, "oid": oid})
                have.add(oid)
                changes.append(f"usd_lot += ${usd} @ {sdate} ({oid})")

    return pos


# ---- main -----------------------------------------------------------------

def process_message(hg, env, st, m):
    """Fetch + parse one YLG message into state facts. Returns kind."""
    mid = m["id"]
    kind = classify(m.get("subject") or "")
    rec = m.get("receivedDateTime") or ""
    proc = st.setdefault("processed", {})
    if kind == "other":
        proc[mid] = {"kind": "other", "at": rec}
        return "other"

    if kind in ("daily", "monthly"):
        atts = fetch_attachments(hg, env, mid)
        pdfs = [(n, d) for n, d in atts
                if ATT_PDF_RE.search(n) and d[:5] == b"%PDF-"]
        if not pdfs:
            raise RuntimeError(f"{kind} mail has no PDF attachment")
        name, data = pdfs[0]
        key = stmt_key(kind, name)
        parsed = parse_statement_pdf(pdf_text(data))
        if key:
            st.setdefault("statements", {})[key] = {
                "kind": kind, "key": key, "name": name,
                "msg_at": rec, "msg_id": mid, "parsed": parsed}
        for tx in parsed.get("txns", []):
            oid = tx.get("order_id")
            if not oid:
                continue
            ev = dict(tx)
            ev.update({"kind": kind, "msg_id": mid, "msg_at": rec})
            st.setdefault("events", {}).setdefault(oid, ev)
        proc[mid] = {"kind": kind, "at": rec, "stmt": key,
                     "txns": len(parsed.get("txns", []))}
        return f"{kind}:{key or name}"

    # inline order confirmation
    text = html_to_text(fetch_body(hg, env, mid))
    ev = parse_confirm_body(text, m.get("subject") or "")
    if not ev:
        # terminal skip (no "error" key -> not retried): the body either
        # parses or the format changed — a changed format shows once in
        # the run log as '<kind>:unparsed' for a human to notice.
        proc[mid] = {"kind": kind, "at": rec, "unparsed": True}
        return f"{kind}:unparsed"
    ev.update({"kind": kind, "msg_id": mid, "msg_at": rec})
    st.setdefault("events", {}).setdefault(ev["order_id"], ev)
    proc[mid] = {"kind": kind, "at": rec, "order": ev["order_id"]}
    return f"{kind}:{ev['order_id']}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true",
                    help="scan+parse+report; write nothing")
    ap.add_argument("--since-days", type=int, default=0,
                    help="force scan window to last N days (ignores "
                         f"watermark; default bootstrap {BOOTSTRAP_DAYS}d)")
    ap.add_argument("--max-pages", type=int, default=MAX_PAGES)
    args = ap.parse_args()

    if OFF_FILE.exists():
        say("off-switch present — exit")
        return 0

    st = load_state()
    now = datetime.now(timezone.utc)

    floor = now - timedelta(days=args.since_days or BOOTSTRAP_DAYS)
    wm_dt = None
    if st.get("watermark") and not args.since_days:
        try:
            wm_dt = datetime.fromisoformat(
                st["watermark"].replace("Z", "+00:00"))
        except ValueError:
            wm_dt = None
    if wm_dt is not None:
        since_dt = wm_dt - timedelta(hours=OVERLAP_H)
    else:
        since_dt = floor
    since_iso = since_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    hg = load_graph()
    env = hg.load_env()
    msgs, covered_from = scan_inbox(hg, env, since_iso, args.max_pages)
    ylg = [m for m in msgs if SENDER_RE.match(sender_of(m))]
    say(f"scan since={since_iso} msgs={len(msgs)} ylg={len(ylg)}")

    proc = st.setdefault("processed", {})
    known_oids = set((st.get("events") or {}).keys())
    results, errors = [], []
    for m in sorted(ylg, key=lambda x: x.get("receivedDateTime") or ""):
        mid = m["id"]
        prev = proc.get(mid) or {}
        if prev.get("kind") and prev.get("kind") != "error" \
                and "error" not in prev:
            continue
        retries = int(prev.get("retries") or 0)
        if retries >= MAX_RETRIES:
            continue
        try:
            kind = process_message(hg, env, st, m)
            results.append(f"{(m.get('receivedDateTime') or '')[:16]} "
                           f"{(m.get('subject') or '')[:42]} -> {kind}")
        except Exception as e:
            proc[mid] = {**prev, "kind": "error",
                         "error": str(e)[:200],
                         "retries": retries + 1,
                         "at": m.get("receivedDateTime")}
            errors.append(f"{(m.get('subject') or '')[:40]}: {str(e)[:120]}")

    # watermark: full window covered -> now; page-cap hit -> oldest fetched
    if covered_from is None:
        new_wm = now
    elif msgs:
        try:
            new_wm = datetime.fromisoformat(
                covered_from.replace("Z", "+00:00"))
        except ValueError:
            new_wm = wm_dt or now
    else:
        new_wm = wm_dt or now
    st["watermark"] = new_wm.strftime("%Y-%m-%dT%H:%M:%SZ")
    st["last_run"] = now.isoformat(timespec="seconds")
    trim_processed(st)

    # merge into gold_position.json
    pos = load_pos()
    had_pos = bool(pos)
    changes = []
    merge_position(pos, st, changes)

    for line in results:
        say("  " + line)
    for line in changes:
        say("  pos: " + line)
    for line in errors:
        say("  ERR " + line)
    if st.get("unmatched_sell_bg"):
        say(f"  unmatched_sell_bg={st['unmatched_sell_bg']}")

    if args.dry_run:
        say("dry-run — nothing written")
        return 0

    if had_pos or pos:
        if POS_PATH.exists():
            try:
                shutil.copy2(POS_PATH, POS_PATH.with_name(
                    POS_PATH.name + ".bak-ylg-sync"))
            except OSError:
                pass
        if changes or not POS_PATH.exists():
            write_pos(pos)

    # ledger rows for events first seen this run
    new_events = st.get("events") or {}
    ledger_rows = [
        {"at": now.isoformat(timespec="seconds"),
         **{k: ev.get(k) for k in (
             "order_id", "side", "date", "product", "bg", "usd_bg",
             "usd_total", "kind", "msg_id", "msg_at")}}
        for oid, ev in sorted(new_events.items()) if oid not in known_oids]
    if ledger_rows:
        GOLD_EVAL.mkdir(parents=True, exist_ok=True)
        with open(EVENTS_PATH, "a") as f:
            for rec in ledger_rows:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    save_state(st)
    say(f"done: events={len(new_events)} "
        f"stmts={len(st.get('statements') or {})} "
        f"changes={len(changes)} errors={len(errors)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
