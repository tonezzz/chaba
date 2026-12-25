#!/usr/bin/env python3
"""market-research-update.py — broker research mail -> market-report block.

Card market-report-research-ingest (KNB-2210). Polls Hotmail for broker
research newsletters, extracts the report PDF link from the mail body,
fetches the PDF, parses key fields with pdftotext, stores a per-issue
doc in MDDB collection `ada-market-research`, and renders the newest
issue into a <!-- market:research --> managed block inside the
ada-cms-pages `market-report` page (en+th) — sibling of the
<!-- market:auto --> snapshot block owned by market-report-update.py,
so either job can fail without clobbering the other.

Run by the market-research-ingest timer on tony_dell (~14:45/15:45 ICT;
ttb wealth P.M. Strategy lands ~14:25). No new research mail -> no
writes, no stale-block churn. Research mail is filed to
Archive/Finance/Investments after 7d (OPS-2211), so the poll uses
mailbox-wide $search per sender — inbox-only polling would miss it.

Env:
    CHABA_REPO            default ~/CascadeProjects/chaba
    HOTMAIL_GRAPH_PY      default $CHABA_REPO/scripts/hotmail-graph.py
    MDDB_BASE_URL         default http://100.102.134.91:11027/v1
    MARKET_RESEARCH_STATE default ~/.local/state/market-research-ingest.json
    MARKET_RESEARCH_OFF   default ~/.config/market-research-ingest.off
    RESEARCH_FETCH_N      per-folder listing cap (default 100)
    RESEARCH_MAX_ISSUES   max new issues processed per run (default 3)
    RESEARCH_MAX_FAILS    per-message failure cap before giving up (3)

Usage:
    market-research-update.py            # normal run (timer mode)
    market-research-update.py --dry-run  # fetch+parse+render, write nothing
    market-research-update.py --force    # ignore state, reprocess window
"""
from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.cookiejar import CookieJar
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GRAPH_PY = Path(os.environ.get(
    "HOTMAIL_GRAPH_PY", REPO / "scripts" / "hotmail-graph.py"))
STATE = Path(os.environ.get(
    "MARKET_RESEARCH_STATE",
    HOME / ".local/state/market-research-ingest.json"))
OFF_FILE = Path(os.environ.get(
    "MARKET_RESEARCH_OFF",
    HOME / ".config/market-research-ingest.off"))
FETCH_N = int(os.environ.get("RESEARCH_FETCH_N", "100"))
MAX_ISSUES = int(os.environ.get("RESEARCH_MAX_ISSUES", "3"))
MAX_FAILS = int(os.environ.get("RESEARCH_MAX_FAILS", "3"))
SUBPROCESS_TIMEOUT = 120
PDF_TIMEOUT = 60
ICT = timezone(timedelta(hours=7))

MRU_PATH = Path(__file__).resolve().parent / "market-report-update.py"
_spec = importlib.util.spec_from_file_location("mru", MRU_PATH)
mru = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mru)

BLOCK_BEGIN = "<!-- market:research -->"
BLOCK_END = "<!-- /market:research -->"
COLLECTION = "ada-market-research"
PAGE = "market-report"

# (sender-substring, report-PDF-URL regex). First match wins; the regex
# runs against the mail's HTML body. Generic .pdf fallback per sender so
# a CDN path change degrades to "some pdf" rather than nothing.
SENDER_RULES = [
    ("researchttbw",
     r'https://cdn\.ttbwealth\.co\.th/research/[A-Za-z0-9_\-]+\.pdf'),
    ("thanachartsec_research",
     r'https?://[^\s"\'<>]+\.pdf'),
    ("research@thanachartsec",
     r'https?://[^\s"\'<>]+\.pdf'),
    ("ka.enews@kasikornasset",
     r'https?://[^\s"\'<>]+\.pdf'),
]
SENDER_SLUGS = [s for s, _ in SENDER_RULES]

# Website sources — reports published on the web rather than by mail.
# KAsset's Investment Weekly email stream died Aug-2024 but the report
# still publishes every Monday at a predictable .aspx URL embedding a
# SiteCollectionImages JPG. Each entry is config-only; {yyyymmdd} and
# {iso} are strftime/iso date placeholders. `img_path_re` extracts
# candidate image paths from the page HTML, `img_name_re` picks the
# report image out of promos/banners.
WEB_SOURCES = [
    {
        "name": "kasset-weekly",
        "weekday": 0,                    # Monday
        "lookback_days": 21,
        "page_fmt": ("https://www.kasikornasset.com/th/market-update/"
                     "Pages/Investment-Weekly-{yyyymmdd}.aspx"),
        "img_path_re": r'"(/?SiteCollectionImages/[^"]+?\.(?:jpg|jpeg))"',
        "img_name_re": r"Weekly|Investment",
        "store_key_fmt": "kasset-weekly-{iso}",
        "sender": "kasikornasset.com",
        "title_fmt": "KAsset Investment Weekly {iso}",
    },
]
WEB_MAX_ISSUES = int(os.environ.get("RESEARCH_WEB_MAX", "5"))
GEMINI_ENV = HOME / ".config/secrets/gemini-api-key.env"

BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")


# ---------- mail ----------

def graph(args, timeout=SUBPROCESS_TIMEOUT):
    r = subprocess.run([sys.executable, str(GRAPH_PY), *args],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(
            f"hotmail-graph.py {' '.join(args[:1])} rc={r.returncode}: "
            f"{(r.stderr or r.stdout).strip()[-300:]}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def sender_of(msg):
    return (((msg.get("from") or {}).get("emailAddress") or {})
            .get("address") or "").lower()


def is_research_sender(sender):
    return any(s in sender for s in SENDER_SLUGS)


def search_mail(term):
    """Mailbox-wide $search (covers inbox AND Archive/*) for a sender
    substring — research mail is filed to Archive/Finance/Investments
    after 7d (OPS-2211), so inbox-only polling would miss it."""
    try:
        return graph(["mail-search", f"from:{term}", "-n", str(FETCH_N),
                      "--json"]) or []
    except Exception as e:
        print(f"warn: mail-search {term}: {e}", file=sys.stderr)
        return []


def read_body(msg_id):
    msg = graph(["mail-read", msg_id, "--json"])
    return msg.get("body", {}).get("content") or "", msg


def pdf_urls_for(sender, html, subject, received):
    """Report PDF URLs for one mail, deduped, capped.

    P.M. Strategy mails link the PDF directly in the body. Daily
    Research mails only link EmailWeb.html (a CDN index page) — for
    those, resolve per-stock notes as Data/<TICKER><yymmdd>.pdf built
    from the subject's ticker list + report date.
    """
    urls = []
    for sub, pattern in SENDER_RULES:
        if sub in sender:
            urls = re.findall(pattern, html)
            break
    seen = set()
    urls = [u for u in urls if not (u in seen or seen.add(u))]
    if urls or "researchttbw" not in sender:
        return urls[:3]

    tail = (subject or "").split(":")[-1]
    tickers = [t for t in re.findall(r"\b[A-Z]{2,6}\b", tail)
               if t not in ("SET", "GO", "S50")][:4]
    ymd = _yymmdd(subject, received)
    if not tickers or not ymd:
        return []
    return [f"https://cdn.ttbwealth.co.th/research/Data/{t}{ymd}.pdf"
            for t in tickers]


def _yymmdd(subject, received):
    m = re.search(r"\((\w+ \d{1,2}, \d{4})\)", subject or "")
    d = None
    if m:
        try:
            d = datetime.strptime(m.group(1), "%B %d, %Y")
        except ValueError:
            pass
    if d is None and received:
        try:
            d = datetime.fromisoformat(
                received.replace("Z", "+00:00")).astimezone(ICT)
        except ValueError:
            pass
    return d.strftime("%y%m%d") if d else None


# ---------- pdf fetch + parse ----------

PDF_ATTEMPTS = 4
CHALLENGE_MARKERS = (b"Incapsula", b"incap_ses_", b"_Incapsula_Resource")


def _is_challenge(data):
    head = data[:8192]
    return any(m in head for m in CHALLENGE_MARKERS)


def fetch_pdf(url):
    """-> pdf bytes or None. Browser UA + cookie jar for Incapsula.

    cdn.ttbwealth.co.th intermittently answers the first hit with a
    503 + retry-after iframe challenge (cookies set); a retry with the
    same jar clears it ~6s later (con01 re-verify 2026-12-12). Bounded
    retry, then skip-with-warning — never crash the job.
    """
    cj = CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cj))
    for attempt in range(PDF_ATTEMPTS):
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
        try:
            with opener.open(req, timeout=PDF_TIMEOUT) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            # keep challenge cookies for the retry
            try:
                cj.extract_cookies(e, req)
            except Exception:
                pass
            if e.code in (403, 429, 500, 502, 503, 504) \
                    and attempt < PDF_ATTEMPTS - 1:
                wait = 6.0
                try:
                    wait = float(e.headers.get("Retry-After") or 6)
                except (TypeError, ValueError):
                    pass
                print(f"  ~ pdf {e.code} challenge, retry in {wait:.0f}s",
                      file=sys.stderr)
                time.sleep(min(wait, 30))
                continue
            print(f"warn: pdf fetch {url}: HTTP {e.code}", file=sys.stderr)
            return None
        except Exception as e:
            print(f"warn: pdf fetch {url}: {e}", file=sys.stderr)
            return None
        if data[:5] == b"%PDF-":
            return data
        if _is_challenge(data) and attempt < PDF_ATTEMPTS - 1:
            print(f"  ~ pdf challenge page, retry "
                  f"({attempt + 1}/{PDF_ATTEMPTS})", file=sys.stderr)
            time.sleep(6)
            continue
        print(f"warn: {url} -> non-PDF response "
              f"({len(data)}B)", file=sys.stderr)
        return None
    return None


def pdf_text(pdf_bytes):
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(pdf_bytes)
        path = f.name
    try:
        r = subprocess.run(["pdftotext", path, "-"],
                           capture_output=True, text=True,
                           timeout=SUBPROCESS_TIMEOUT)
        return r.stdout if r.returncode == 0 else ""
    except Exception as e:
        print(f"warn: pdftotext: {e}", file=sys.stderr)
        return ""
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _nums(blob):
    return [float(x.replace(",", ""))
            for x in re.findall(r"\d{1,3}(?:,\d{3})*(?:\.\d+)?", blob or "")]


def parse_report(text, source_url, mail_date):
    """Best-effort field extraction from pdftotext output."""
    issue = {"source_url": source_url, "report_date": None,
             "set_level": None, "set_change": None, "set_pct": None,
             "bias": None, "support": [], "resistance": [], "picks": []}

    m = re.search(r"([A-Z][a-z]+day, [A-Z][a-z]+ \d{1,2}, \d{4})", text)
    if m:
        try:
            issue["report_date"] = datetime.strptime(
                m.group(1), "%A, %B %d, %Y").date().isoformat()
        except ValueError:
            pass
    if not issue["report_date"]:
        # single-stock notes date as "10 DECEMBER 2026"
        m = re.search(r"\b(\d{1,2})\s+([A-Z]{3,9})\s+(\d{4})\b", text)
        if m:
            try:
                issue["report_date"] = datetime.strptime(
                    f"{m.group(1)} {m.group(2)} {m.group(3)}",
                    "%d %B %Y").date().isoformat()
            except ValueError:
                pass
    if not issue["report_date"] and mail_date:
        issue["report_date"] = mail_date[:10]

    m = re.search(
        r"ดัชนี\s*SET\s*อยู่ที่\s*([\d,]+\.\d+)\s*จุด\s*"
        r"([+-][\d,]+\.\d+)\s*จุด\s*([+-][\d.]+%)", text)
    if m:
        issue["set_level"] = float(m.group(1).replace(",", ""))
        issue["set_change"] = float(m.group(2).replace(",", ""))
        issue["set_pct"] = m.group(3)
    else:
        m = re.search(r"SET\s*อยู่ที่\s*([\d,]+\.?\d*)", text)
        if m:
            issue["set_level"] = float(m.group(1).replace(",", ""))

    # market bias — quoted call nearest SET/ตลาด context
    for pat in (r"เน้น\s*[“\"]([^”\"]{2,30})[”\"]",
                r"[“\"]((?:Selective|Risk-On|Risk-Off|Risk On|Risk Off|"
                r"ซื้อ|ขาย|ถือ|Buy|Sell|Hold)[^”\"]{0,20})[”\"]"):
        m = re.search(pat, text)
        if m:
            issue["bias"] = m.group(1).strip()
            break

    # levels live in the headline block right after the SET line:
    #   แนวรับ :\n\n1,432 / 1,420\n\nแนวต้าน :\n\n1,445 / 1,452
    # The digit/slash char class stops at Thai text, so the first
    # occurrence wins and the Most-Active table later in the doc
    # (which also has แนวรับ/แนวต้าน columns) is never reached.
    m = re.search(r"แนวรับ\s*:?\s*\n+\s*([0-9][0-9,./\s]{1,60})", text)
    if m:
        issue["support"] = _nums(m.group(1))[:4]
    m = re.search(r"แนวต้าน\s*:?\s*\n+\s*([0-9][0-9,./\s]{1,60})", text)
    if m:
        issue["resistance"] = _nums(m.group(1))[:4]

    # per-stock calls: “ซื้อ” TICKER ... target N บาท. The target can
    # sit on the next line (pdftotext wraps) and the same call is
    # repeated several times in the doc — merge occurrences and keep
    # the first target found for each (ticker, call) pair.
    picks, order = {}, []
    for m in re.finditer(
            r"[“\"]\s*(Selective|ซื้อ|ขาย|ถือ|Buy|Sell|Hold)\s*[”\"]"
            r"\s+([A-Z]{2,6})\b", text):
        call, ticker = m.group(1), m.group(2)
        if ticker in ("SET", "GO", "S50"):
            continue
        key = (ticker, call)
        window = text[m.end():m.end() + 200]
        nxt = re.search(r"[“\"]\s*(?:Selective|ซื้อ|ขาย|ถือ|Buy|Sell|Hold)"
                        r"\s*[”\"]", window)
        if nxt:
            window = window[:nxt.start()]
        tgt = re.search(r"([\d,]+(?:\.\d+)?)\s*บาท", window)
        tgt_val = (float(tgt.group(1).replace(",", "")) if tgt else None)
        if key not in picks:
            picks[key] = {"ticker": ticker, "call": call,
                          "target": tgt_val}
            order.append(key)
        elif picks[key]["target"] is None and tgt_val is not None:
            picks[key]["target"] = tgt_val
    issue["picks"] = [picks[k] for k in order[:8]]
    return issue


# ---------- website sources ----------

_VLM_PROMPT = """This is a Thai mutual-fund weekly market report image.
Extract ALL text content: market overview, SET index view, sector
views, fund/product highlights, and any specific calls or numbers.
Output in English, structured markdown, concise but complete.
Preserve dates and index levels exactly."""


def _load_env_file(path):
    env = {}
    try:
        for line in open(path):
            if "=" in line and not line.startswith("#"):
                k, v = line.strip().split("=", 1)
                env[k] = v.strip().strip('"')
    except OSError:
        pass
    return env


def _vlm_image_text(img_path):
    """Gemini vision extraction of a report image -> markdown or None.
    Needs GEMINI_ENV; returns None quietly when unconfigured so web
    sources degrade to a warning instead of killing the mail path."""
    env = _load_env_file(GEMINI_ENV)
    if not env.get("GEMINI_API_KEY") or not env.get("GEMINI_BASE_URL"):
        print("warn: web sources need GEMINI_API_KEY/GEMINI_BASE_URL "
              f"in {GEMINI_ENV}", file=sys.stderr)
        return None
    model = env.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    b64 = base64.b64encode(Path(img_path).read_bytes()).decode()
    url = env["GEMINI_BASE_URL"].rstrip("/") + "/v1/chat/completions"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": _VLM_PROMPT},
            {"type": "image_url",
             "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}],
        "temperature": 0.1, "max_tokens": 4000}).encode()
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=body, headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + env["GEMINI_API_KEY"]})
            d = json.loads(urllib.request.urlopen(
                req, timeout=300).read())
            return d["choices"][0]["message"]["content"]
        except Exception as e:
            if attempt == 2:
                print(f"warn: vlm extract: {e}", file=sys.stderr)
                return None
            time.sleep(5 * (attempt + 1))


def _http_get(url, timeout=45, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def web_candidates(state):
    """Unseen report pages for each WEB_SOURCES entry, newest first.

    state["web_seen"][key] is "ok" (issue queued), "none" (page/image
    permanently absent — holiday week, report pulled) or a fail count.
    """
    seen = state.setdefault("web_seen", {})
    today = datetime.now(ICT).date()
    out = []
    for src in WEB_SOURCES:
        for i in range(src["lookback_days"]):
            d = today - timedelta(days=i)
            if d.weekday() != src["weekday"]:
                continue
            key = f"{src['name']}-{d.isoformat()}"
            mark = seen.get(key)
            if mark in ("ok", "none"):
                continue
            if isinstance(mark, int) and mark >= MAX_FAILS:
                continue
            page = src["page_fmt"].format(
                yyyymmdd=d.strftime("%Y%m%d"), iso=d.isoformat())
            out.append((key, src, d, page))
    return out


def web_issue(src, d, page):
    """-> (issue, mark). mark: "ok" issue built, "none" no report on
    page, int = transient fail count."""
    try:
        html = _http_get(page).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None, "none"
        return None, 1
    except Exception as e:
        print(f"  ! web page {page}: {e}", file=sys.stderr)
        return None, 1
    name_re = re.compile(src["img_name_re"], re.I)
    cands = [u for u in re.findall(src["img_path_re"], html)
             if name_re.search(u)]
    if not cands:
        return None, "none"
    img_url = urllib.parse.urljoin(
        page, cands[-1] if cands[-1].startswith("/")
        else "/" + cands[-1].lstrip("/"))
    try:
        data = _http_get(img_url, timeout=60)
    except Exception as e:
        print(f"  ! web image {img_url}: {e}", file=sys.stderr)
        return None, 1
    if len(data) < 50_000 or not data[:3] == b"\xff\xd8\xff":
        print(f"  ! web image {img_url}: bad payload "
              f"({len(data)}B)", file=sys.stderr)
        return None, 1
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
        f.write(data)
        img_path = f.name
    try:
        text = _vlm_image_text(img_path)
    finally:
        try:
            os.unlink(img_path)
        except OSError:
            pass
    if not text:
        return None, 1
    iso = d.isoformat()
    raw = (f"# {src['title_fmt'].format(iso=iso, yyyymmdd=d.strftime('%Y%m%d'))}"
           f"\n\nSource: {page} | {img_url}\n\n{text}")
    return {"source_url": page,
            "store_key": src["store_key_fmt"].format(
                iso=iso, yyyymmdd=d.strftime("%Y%m%d")),
            "report_date": iso,
            "set_level": None, "set_change": None, "set_pct": None,
            "bias": None, "support": [], "resistance": [], "picks": [],
            "raw_md": raw}, "ok"


# ---------- state ----------

def load_state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"seen": {}, "failed": {}}


def save_state(st):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, ensure_ascii=False))
    except Exception as e:
        print(f"warn: state write: {e}", file=sys.stderr)


# ---------- render + publish ----------

def _fmt_level(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".") if v is not None else "—"


def _join_levels(vals):
    return " / ".join(_fmt_level(v) for v in vals) if vals else "—"


def render_block(issue, lang="en"):
    d = issue.get("report_date") or "unknown date"
    bias = issue.get("bias") or "—"
    L = [BLOCK_BEGIN, ""]
    if lang == "en":
        L.append(f"### Broker research — {d}")
        L.append("")
        if issue.get("set_level") is not None:
            chg = issue.get("set_change")
            pct = issue.get("set_pct") or ""
            line = f"- SET {_fmt_level(issue['set_level'])}"
            if chg is not None:
                line += f" ({chg:+,.2f}, {pct})"
            L.append(line)
        L.append(f"- Bias: {bias}")
        L.append(f"- Support: {_join_levels(issue.get('support'))} · "
                 f"Resistance: {_join_levels(issue.get('resistance'))}")
        picks = issue.get("picks") or []
        if picks:
            L.append("- Picks: " + ", ".join(
                f"{p['ticker']} {p['call']}"
                + (f" → {p['target']:g}" if p.get("target") else "")
                for p in picks[:8]))
        L.append(f"- Source: {issue.get('source_url')}")
    else:
        L.append(f"### งานวิจัยโบรกเกอร์ — {d}")
        L.append("")
        if issue.get("set_level") is not None:
            chg = issue.get("set_change")
            pct = issue.get("set_pct") or ""
            line = f"- SET {_fmt_level(issue['set_level'])}"
            if chg is not None:
                line += f" ({chg:+,.2f}, {pct})"
            L.append(line)
        L.append(f"- มุมมอง: {bias}")
        L.append(f"- แนวรับ: {_join_levels(issue.get('support'))} · "
                 f"แนวต้าน: {_join_levels(issue.get('resistance'))}")
        picks = issue.get("picks") or []
        if picks:
            L.append("- หุ้นที่แนะนำ: " + ", ".join(
                f"{p['ticker']} {p['call']}"
                + (f" → {p['target']:g}" if p.get("target") else "")
                for p in picks[:8]))
        L.append(f"- แหล่งที่มา: {issue.get('source_url')}")
    L += ["", f"*broker research ingest · ttbwealth/thanachartsec/kasset*",
          BLOCK_END]
    return "\n".join(L)


def issue_markdown(issue):
    if issue.get("raw_md"):
        return issue["raw_md"]
    return (f"# Broker research — {issue.get('report_date') or 'unknown'}\n\n"
            + render_block(issue, "en") + "\n")


def store_issue(issue, sender, subject, now):
    # unique per report: date + PDF basename (T261211-1) — a P.M.
    # Strategy and a same-day Daily Research share date+sender
    stem = Path(urllib.parse.urlparse(
        issue.get("source_url") or "").path).stem or sender.split("@")[0][:20]
    key = issue.get("store_key") or (
        f"{issue.get('report_date') or 'undated'}-{stem}")
    meta = {k: [str(v)] for k, v in {
        "kind": "report", "domain": "finance", "report_role": "leaf",
        "attribute": "report", "lang": "en",
        "title": (subject or f"Broker research "
                  f"{issue.get('report_date')}"),
        "source": sender, "generated_by": "market-research-update.py",
        "updated": now.isoformat(timespec="seconds"),
        "last_verified": now.date().isoformat(),
        "written_by": "market-research-update",
    }.items()}
    mru._post("add", {"collection": COLLECTION, "key": key, "lang": "en",
                      "contentMd": issue_markdown(issue), "meta": meta},
              timeout=60)
    return key


BLOCK_RE = re.compile(
    re.escape(BLOCK_BEGIN) + r".*?" + re.escape(BLOCK_END), re.S)


def apply_block(body, block):
    """Same insertion contract as market-report-update.apply_block but
    for the <!-- market:research --> marker pair — the two jobs own
    disjoint regions of the same page. Heading search is
    managed-block-aware (mru.first_heading_pos) so a fresh insert can't
    land inside a sibling block (market:auto / market:news)."""
    if BLOCK_RE.search(body or ""):
        return BLOCK_RE.sub(lambda m: block, body, count=1)
    pos = mru.first_heading_pos(body or "")
    if pos >= 0:
        return body[:pos] + block + "\n\n" + body[pos:]
    return (body or "").rstrip() + "\n\n" + block + "\n"


def _page_docs():
    docs = mru._search_all(mru.COLLECTION)
    return {d.get("lang"): d for d in docs
            if d.get("key") == PAGE and d.get("lang") in ("en", "th")}


def _block_date(markdown):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", markdown or "")
    return m.group(1) if m else None


def publish_page(en_block, th_block, now):
    pages = _page_docs()
    # regression guard: a catch-up/backfill run must never roll the
    # block back to an older issue than the one already published
    cur = ((pages.get("en") or {}).get("contentMd")) or ""
    m = re.search(re.escape(BLOCK_BEGIN) + r"(.*?)"
                  + re.escape(BLOCK_END), cur, re.S)
    if m:
        d_cur, d_new = _block_date(m.group(1)), _block_date(en_block)
        if d_cur and d_new and d_cur >= d_new:
            print(f"research block already at {d_cur} "
                  f"(new {d_new}) — skipping page publish")
            return False
    for lang, block in (("en", en_block), ("th", th_block)):
        doc = pages.get(lang) or {}
        body = apply_block((doc.get("contentMd") or
                            ("# Market Report\n" if lang == "en"
                             else "# รายงานตลาด\n")), block)
        # preserve existing meta; only refresh timestamps + the shared
        # static fields (same values market-report-update.py writes, so
        # the two jobs don't flap job-identity fields like sources /
        # generated_by / written_by — the block markers carry ownership)
        meta = {k: (v if isinstance(v, list) else [str(v)])
                for k, v in (doc.get("meta") or {}).items()}
        meta.update({
            "updated": [now.isoformat(timespec="seconds")],
            "last_verified": [now.date().isoformat()],
            "lang": [lang], "kind": ["report"], "attribute": ["report"],
            "report_role": ["rollup"],
            "domain": ["finance"], "fresh_for": ["1d"],
            "title": ["Market Report" if lang == "en" else "รายงานตลาด"],
        })
        mru._post("add", {"collection": mru.COLLECTION, "key": PAGE,
                          "lang": lang, "contentMd": body, "meta": meta},
                  timeout=120)
    return True


# ---------- main ----------

def candidates(state, force):
    """Unseen research messages, newest first.

    $search per sender substring covers the whole mailbox (inbox +
    Archive/*) — required because OPS-2211 files research mail out of
    the inbox after 7d.
    """
    seen, failed = state.get("seen", {}), state.get("failed", {})
    out = {}
    for term in SENDER_SLUGS:
        for m in search_mail(term):
            mid = m.get("id")
            if not mid or mid in out:
                continue
            if mid in seen and not force:
                continue
            if (failed.get(mid) or 0) >= MAX_FAILS:
                continue
            if is_research_sender(sender_of(m)):
                out[mid] = m
    return sorted(out.values(),
                  key=lambda m: m.get("receivedDateTime") or "",
                  reverse=True)[:MAX_ISSUES * 3 if not force else FETCH_N]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if OFF_FILE.exists():
        print(f"off switch present: {OFF_FILE} — exiting")
        return 0
    if not GRAPH_PY.is_file():
        print(f"hotmail-graph.py not found at {GRAPH_PY}", file=sys.stderr)
        return 1

    state = load_state()
    cands = candidates(state, args.force)
    if cands:
        print(f"candidates: {len(cands)}")

    issues = []
    processed = []
    for meta in cands:
        mid = meta.get("id")
        if len(issues) >= MAX_ISSUES and not args.dry_run:
            break
        try:
            html, full = read_body(mid)
        except Exception as e:
            print(f"  ! mail-read {mid[:20]}: {e}", file=sys.stderr)
            state.setdefault("failed", {})[mid] = \
                state.get("failed", {}).get(mid, 0) + 1
            continue
        sender = sender_of(full)
        received = full.get("receivedDateTime") or ""
        subject = meta.get("subject") or ""
        urls = pdf_urls_for(sender, html, subject, received)
        if not urls:
            print(f"  ! no PDF link in {sender} {mid[:20]}",
                  file=sys.stderr)
            state.setdefault("failed", {})[mid] = \
                state.get("failed", {}).get(mid, 0) + 1
            continue
        got = False
        for url in urls[:3]:
            pdf = fetch_pdf(url)
            text = pdf_text(pdf) if pdf else ""
            issue = parse_report(text, url, received)
            if not issue["report_date"] and not issue["set_level"]:
                continue
            issues.append((issue, sender, mid, subject))
            processed.append(mid)
            got = True
            print(f"  + {sender} {issue['report_date']} SET="
                  f"{issue['set_level']} bias={issue['bias']} "
                  f"picks={len(issue['picks'])} {url.rsplit('/', 1)[-1]}")
            time.sleep(0.5)
        if not got:
            state.setdefault("failed", {})[mid] = \
                state.get("failed", {}).get(mid, 0) + 1

    # Website sources (KAsset weekly etc.) — runs even when no new
    # research mail arrived; independent seen-state so a mail outage
    # doesn't stall web ingest and vice versa.
    wdone = 0
    for key, src, d, page in web_candidates(state):
        if wdone >= WEB_MAX_ISSUES:
            break
        issue, mark = web_issue(src, d, page)
        if mark == "ok" and issue:
            state["web_seen"][key] = "ok"
            issues.append((issue, src["sender"], None,
                           src["title_fmt"].format(
                               iso=d.isoformat(),
                               yyyymmdd=d.strftime("%Y%m%d"))))
            wdone += 1
            print(f"  + web {src['name']} {d} -> {page}")
        elif mark == "none":
            state["web_seen"][key] = "none"
            print(f"  - web {src['name']} {d}: no report")
        else:
            state["web_seen"][key] = int(state["web_seen"].get(key) or 0) + 1
            print(f"  ! web {src['name']} {d}: fetch/extract failed")

    # Parsed issues queue into state["pending"] BEFORE any publish
    # attempt, and processed mail is marked seen up front — an MDDB
    # outage must not cause daily PDF re-fetches of the same mail.
    # Pending entries flush (store + page publish) on the first
    # successful run after the sink recovers.
    pend = state.setdefault("pending", [])
    for issue, sender, _mid, subject in issues:
        pend.append({"issue": issue, "sender": sender, "subject": subject})

    def _rank(it):
        i = it["issue"]
        return (i.get("set_level") is not None, i.get("report_date") or "")

    best = {}
    for it in pend:
        k = (it["issue"].get("report_date"),
             it["issue"].get("source_url"))
        if k not in best or _rank(it) > _rank(best[k]):
            best[k] = it
    pend = state["pending"] = sorted(
        best.values(), key=_rank, reverse=True)[:30]

    if args.dry_run:
        if pend:
            newest = pend[0]["issue"]
            print(render_block(newest, "en"))
            print("---")
            print(render_block(newest, "th"))
            for it in pend[:10]:
                i = it["issue"]
                print(f"issue: {i.get('report_date')} {it['sender']} -> "
                      f"{i.get('source_url')}")
        else:
            print("no issues (dry-run)")
        return 0

    if not pend:
        if not cands:
            print("no new research mail")
        state["last_run"] = datetime.now(timezone.utc)\
            .isoformat(timespec="seconds")
        save_state(state)
        return 0

    for mid in processed:
        state.setdefault("seen", {})[mid] = "ok"
    save_state(state)

    newest = pend[0]["issue"]
    now = datetime.now(timezone.utc)
    try:
        for it in pend:
            key = store_issue(it["issue"], it["sender"], it["subject"], now)
            print(f"  stored {COLLECTION}/{key}")
        if publish_page(render_block(newest, "en"),
                        render_block(newest, "th"), now):
            print(f"published {PAGE} research block — "
                  f"{newest.get('report_date')} SET={newest.get('set_level')}")
        else:
            print("page publish skipped (block guard)")
        state["pending"] = []
        state["publish_failures"] = 0
    except Exception as e:
        n = int(state.get("publish_failures") or 0) + 1
        state["publish_failures"] = n
        print(f"error: publish failed ({n} consecutive): {e}",
              file=sys.stderr)
        save_state(state)
        return 1

    state["last_run"] = now.isoformat(timespec="seconds")
    # bound state growth
    for k in ("seen", "failed", "web_seen"):
        d = state.get(k) or {}
        if len(d) > 500:
            state[k] = dict(list(d.items())[-500:])
    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
