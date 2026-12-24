#!/usr/bin/env python3
"""Research wiki digest — layered Reports:Research-* pages over all
trading simulation/prediction/research artifacts (card
research-wiki-layers, Tony ask 2026-12-24).

Layers:
  Reports:Research-Index   — master map: every tracked book/sim +
                             status + link (always current)
  Reports:Research-Daily   — rolling daily digest: P&L snapshot,
                             verdict deltas, freshness
  Reports:Research-Books/<Slug> — per-book detail pages
  Reports:Research-Queue   — exploration pipeline: registry stages +
                             open trading cards

Machine-owned blocks are spliced between <!-- CHABA-GEN:BEGIN/END
name --> markers; hand-written content outside markers is preserved
verbatim (same convention as wiki_benchmark_refresh.py). First run on
a missing page bootstraps title + intro + markers.

Reads: api.php (env creds, Reports: is Lockdown-protected).
Writes: board-api POST /wiki/page (loopback on idc03; remote via
BOARD_API tailnet URL) — full-page write with server-side readback
verify (OPS-2450). Unchanged payload fingerprint -> no write (no
revid churn). Stdlib only; no network beyond wiki + board-api.

Sources (all local on tony-dell unless noted):
  ~/set-eval/paper/summary_*.json + ledger_*.csv   book sim P&L
  <repo>/docs/reports/picks-tracker-*.json         picks basket (KNB-3201)
  <repo>/docs/reports/vi-rank-pilot-ledger.json    VI pilot book
  <repo>/experiments/trading-strategy-eval/strategy-registry.json
  ~/gold-eval/gold_position.json                   gold book (live)
  ~/gold-eval/forecast/buyback_live/*.json         buyback cohort CARs
  BOARD_API GET /cards                             queue (best effort)
"""

import csv
import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

REPO = Path(os.environ.get("CHABA_REPO", Path.home() / "CascadeProjects/chaba"))
PAPER = Path(os.environ.get("SET_EVAL_PAPER", Path.home() / "set-eval/paper"))
GOLD_EVAL = Path(os.environ.get("GOLD_EVAL", Path.home() / "gold-eval"))
STATE_DIR = Path(os.environ.get(
    "RESEARCH_WIKI_STATE",
    Path.home() / ".local/state/research-wiki-digest"))
BOARD_API = (os.environ.get("BOARD_API")
             or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
ACTOR = "research-wiki-digest"
WIKI_ENV = Path(os.environ.get(
    "WIKI_ENV_FILE",
    Path.home() / ".config/secrets/wiki-h3-gizmo.env"))

BEGIN = "<!-- CHABA-GEN:BEGIN {name} -->"
END = "<!-- CHABA-GEN:END {name} -->"
BLOCK_RE = re.compile(r"<!-- CHABA-GEN:BEGIN (\S+) -->")

INDEX_TITLE = "Reports:Research-Index"
DAILY_TITLE = "Reports:Research-Daily"
QUEUE_TITLE = "Reports:Research-Queue"
BOOKS_PREFIX = "Reports:Research-Books/"

TRADING_CARD_RE = re.compile(
    r"trading|strategy|stock|set50|sector|momentum|gold|buyback|"
    r"vi-|picks|anomaly|settle|paper-trade|bookmark", re.I)


class WikiError(Exception):
    pass


# ---------------------------------------------------------------- env/io

def load_env_file(path: Path) -> dict:
    env = {}
    try:
        for ln in path.read_text().splitlines():
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return env


def load_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _pct(v, digits=2):
    if v is None:
        return "—"
    try:
        return f"{float(v) * 100:+.{digits}f}%"
    except (TypeError, ValueError):
        return "—"


def _num(v, digits=2):
    if v is None:
        return "—"
    try:
        return f"{float(v):+.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def _cell(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


# ---------------------------------------------------------------- wiki io

def wiki_api_url(env_path: Path) -> str:
    url = os.environ.get("WIKI_API_URL") or os.environ.get("WIKI_TALK_API")
    if url:
        return url.rstrip("/")
    host = (os.environ.get("WIKI_HOST")
            or load_env_file(env_path).get("WIKI_HOST", ""))
    host = host.rstrip("/")
    if host.endswith("/v0"):
        host = host[:-3]
    if host.endswith("/api.php"):
        return host
    if host:
        return f"{host}/api.php"
    return ""


def api_call(opener, api: str, params: dict, post: bool = False) -> dict:
    params = dict(params, format="json", formatversion="2")
    data = urllib.parse.urlencode(params).encode() if post else None
    url = api if post else api + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url, data=data,
        headers={"User-Agent": "chaba-research-wiki-digest/1.0"})
    try:
        return json.loads(opener.open(req, timeout=30).read())
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        raise WikiError(f"mediawiki -> {e.code}: {detail}")
    except (OSError, ValueError) as e:
        raise WikiError(f"mediawiki -> {e}")


def wiki_login(opener, api: str, env: dict) -> bool:
    user = env.get("WIKI_USER") or ""
    password = env.get("WIKI_PASSWORD") or ""
    if not user or not password:
        return False
    try:
        tok = api_call(opener, api,
                       {"action": "query", "meta": "tokens", "type": "login"})
        login_token = tok["query"]["tokens"]["logintoken"]
        res = api_call(opener, api,
                       {"action": "login", "lgname": user,
                        "lgpassword": password, "lgtoken": login_token},
                       post=True).get("login", {})
        return res.get("result") == "Success"
    except (WikiError, KeyError, TypeError):
        return False


def fetch_page(opener, api: str, title: str):
    """-> (wikitext, revid). Missing page -> ('', None)."""
    res = api_call(opener, api, {
        "action": "query", "titles": title, "prop": "revisions",
        "rvprop": "content", "rvslots": "main"})
    pages = res.get("query", {}).get("pages", [])
    if not pages or "missing" in pages[0]:
        return "", None
    page = pages[0]
    revs = page.get("revisions") or []
    content = (revs[0].get("slots", {}).get("main", {})
               .get("content") if revs else "") or ""
    return content, page.get("pageid")


def splice_block(page_text: str, name: str, body: str) -> str:
    """Replace (or append) the named CHABA-GEN block. Content outside
    markers is preserved verbatim."""
    begin = BEGIN.format(name=name)
    end = END.format(name=name)
    block = f"{begin}\n{body.rstrip()}\n{end}"
    if begin in page_text and end in page_text:
        i = page_text.index(begin)
        j = page_text.index(end, i) + len(end)
        return page_text[:i] + block + page_text[j:]
    marker = f"== {name} =="
    if marker in page_text:
        # keep hand-written section, append generated block after it
        return page_text.rstrip() + "\n\n" + block + "\n"
    return page_text.rstrip() + "\n\n" + marker + "\n\n" + block + "\n"


def meta_line(note: str = "") -> str:
    import datetime
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M %Z")
    return ("<small>''Auto-generated by "
            "<code>research-wiki-digest</code>"
            f" — verified {ts}"
            + (f" · {note}" if note else "")
            + ". Machine-owned blocks regenerate from local sources;"
            " hand-written text outside the CHABA-GEN markers is"
            " preserved. Do not hand-edit inside markers.''</small>")


def push_page(title: str, text: str, summary: str) -> dict:
    body = json.dumps({
        "from": ACTOR,
        "title": title, "wikitext": text, "summary": summary[:200],
        "markers": re.findall(r"CHABA-GEN:BEGIN (\S+)", text)}).encode()
    req = urllib.request.Request(
        f"{BOARD_API}/wiki/page", data=body,
        headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=60).read())
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        raise WikiError(f"board-api /wiki/page -> {e.code}: {detail}")
    except (OSError, ValueError) as e:
        raise WikiError(f"board-api /wiki/page -> {e}")


def fingerprint(payloads: dict) -> str:
    h = hashlib.sha256()
    for name in sorted(payloads):
        h.update(name.encode()); h.update(b"\0")
        h.update(payloads[name].encode()); h.update(b"\0")
    return h.hexdigest()[:12]


# ---------------------------------------------------------------- sources

def latest_picks_tracker() -> dict:
    pats = sorted((REPO / "docs/reports").glob("picks-tracker-*.json"))
    if not pats:
        return {}
    return load_json(pats[-1]) or {}


def ledger_tail(path: Path, n: int = 5) -> tuple[list[dict], float | None]:
    """Last n rows + nav of the row before them (for first-row day Δ)."""
    try:
        with path.open(newline="") as f:
            rows = list(csv.DictReader(f))
    except (OSError, csv.Error):
        return [], None
    tail = rows[-(n + 1):]
    prev = None
    if len(tail) > n:
        try:
            prev = float(tail[0].get("eq") or tail[0].get("nav") or 0)
        except (TypeError, ValueError):
            prev = None
        tail = tail[1:]
    return tail, prev


def load_registry() -> dict:
    return load_json(REPO / "experiments/trading-strategy-eval/"
                           "strategy-registry.json") or {}


def fetch_cards() -> list[dict]:
    try:
        req = urllib.request.Request(f"{BOARD_API}/cards")
        d = json.loads(urllib.request.urlopen(req, timeout=20).read())
        return d.get("cards") or []
    except Exception:
        return []


# ---------------------------------------------------------------- books

def book_picks(d: dict) -> dict:
    t = d.get("totals_pct") or {}
    ld = d.get("last_day") or {}
    daily = d.get("daily") or []
    return {
        "slug": "Picks-Basket", "title": "Picks basket (10 equities + gold/USD)",
        "kind": "live-tracked basket",
        "status": (f"since {d.get('inception','?')}: eq "
                   f"{_pct(t.get('eq'))} vs SET {_pct(t.get('set'))} "
                   f"({_num(d.get('excess_vs_set_pp'),1)}pp)"),
        "as_of": d.get("as_of") or (daily[-1].get("date") if daily else ""),
        "analysis": (d.get("explanation")
                     or "Equal-weight 10-name basket (momentum5 + VI5) "
                        "plus synthetic gold_THB and USDTHB legs, marked "
                        "daily vs SET and the near52w paper book. ~0.7% "
                        "round-trip cost hair-cut applied once."),
        "metrics": t, "last_day": ld, "daily": daily,
        "source": "picks-tracker job (tony_dell 21:00) → "
                  "docs/reports/picks-tracker-*.json",
    }


def book_from_summary(summary_name: str, ledger_name: str,
                      slug: str, title: str, kind: str,
                      bench_key: str = "bench_ret_pct") -> dict:
    s = load_json(PAPER / f"summary_{summary_name}.json") or {}
    rows, prev_nav = ledger_tail(PAPER / ledger_name) \
        if ledger_name else ([], None)
    win = s.get("window") or []
    return {
        "ledger_tail_full": rows, "ledger_prev_nav": prev_nav,
        "slug": slug, "title": title, "kind": kind,
        "status": (f"window {win[0] if win else '?'}→{win[-1] if win else '?'}: "
                   f"{_pct(s.get('total_ret_pct'))} "
                   f"Sharpe {_num(s.get('sharpe'),2)} "
                   f"maxDD {_pct(s.get('maxdd_pct'))}"),
        "as_of": win[-1] if win else "",
        "analysis": _summary_analysis(s),
        "metrics": s,
        "source": f"~/set-eval/paper/summary_{summary_name}.json",
    }


def _summary_analysis(s: dict) -> str:
    parts = []
    if s.get("total_ret_pct") is not None:
        parts.append(f"total return {_pct(s.get('total_ret_pct'))}")
    for k in ("bench_ret_pct", "buyhold_ret_pct", "ew_ret_pct"):
        v = s.get(k)
        if isinstance(v, (int, float)):
            parts.append(f"{k.replace('_pct','').replace('_',' ')} {_pct(v)}")
    ex = s.get("excess_pp")
    if isinstance(ex, (int, float)):
        parts.append(f"excess {_num(ex,2)}pp vs bench")
    if s.get("sharpe") is not None:
        parts.append(f"Sharpe {_num(s.get('sharpe'),2)}")
    if s.get("maxdd_pct") is not None:
        parts.append(f"maxDD {_pct(s.get('maxdd_pct'))}")
    if s.get("n_rebalances") is not None:
        parts.append(f"{s.get('n_rebalances')} rebalance(s), "
                     f"median {s.get('n_pick_median','?')} names")
    return ("; ".join(parts) + ".") if parts else "No metrics parsed."



def book_gold() -> dict:
    d = load_json(GOLD_EVAL / "gold_position.json") or {}
    lots = d.get("buy_lots") or []
    last = lots[-1] if lots else {}
    return {
        "slug": "Gold-Book", "title": "Gold book (physical, YLG)",
        "kind": "live position",
        "status": (f"{d.get('position_bg','?')} BG held · "
                   f"floor {_num(d.get('floor_thb_bg'),0)} THB · "
                   f"recent {_num(d.get('recent_bg'),1)} BG "
                   f"@ {_num(d.get('recent_cost_usd_bg'),0)} USD"),
        "as_of": last.get("date") if isinstance(last, dict) else "",
        "analysis": ("Physical gold position reconciled vs YLG emails. "
                     "P&L marked via gold_trail_index / XAUUSD feeds; "
                     "see forecast/report.md for the trail book."),
        "metrics": {"position_bg": d.get("position_bg"),
                    "floor_thb_bg": d.get("floor_thb_bg"),
                    "recent_bg": d.get("recent_bg")},
        "source": "~/gold-eval/gold_position.json",
    }


def book_vi_pilot() -> dict:
    d = load_json(REPO / "docs/reports/vi-rank-pilot-ledger.json") or {}
    sel = d.get("selection") or {}
    return {
        "slug": "VI-Pilot", "title": "VI rank pilot (~300k THB live)",
        "kind": "live pilot book",
        "status": (f"{d.get('pilot_budget_thb','?')} THB budget · "
                   f"top-quintile {sel.get('n_names','?')} names @ "
                   f"{sel.get('score_date','?')}"),
        "as_of": sel.get("sim_entry_date") or d.get("created_at") or "",
        "analysis": ("Stage-1 boil-into-real-trade pilot of the pit:rank "
                     "book. Ledger rows track fills vs sim entry; see "
                     "docs/reports/vi-rank-pilot-ledger.json."),
        "metrics": {"budget_thb": d.get("pilot_budget_thb"),
                    "n_names": sel.get("n_names")},
        "source": "docs/reports/vi-rank-pilot-ledger.json",
    }


def book_buyback() -> dict:
    st = load_json(GOLD_EVAL / "forecast/buyback_live/state.json") or {}
    cars = load_json(GOLD_EVAL / "forecast/buyback_live/car_state.json") or {}
    n_ev = st.get("n_events", 0)
    resolved = sum(1 for v in cars.values()
                   if isinstance(v, dict) and v.get("resolved"))
    return {
        "slug": "Buyback-Cohort", "title": "Buyback-watch forward cohort",
        "kind": "forward event study",
        "status": (f"{n_ev} events tracked · {resolved} CAR windows "
                   "resolved · last scan "
                   f"{st.get('last_scan','?')}"),
        "as_of": st.get("last_scan") or "",
        "analysis": ("KEEP-grade buyback signals (paired-vs-peers "
                     "+4.77%, n=36 in-sample) tracked forward as daily "
                     "CARs vs sector peers. First live forward cohort "
                     "launched 2026-12-24."),
        "metrics": {"events": n_ev, "resolved": resolved},
        "source": "~/gold-eval/forecast/buyback_live/",
    }


def collect_books() -> list[dict]:
    books = []
    pt = latest_picks_tracker()
    if pt:
        books.append(book_picks(pt))
    books.append(book_from_summary(
        "oos_near52w", "oos_near52w", "Near52w-Book",
        "Near-52w PIT book (23-name OOS)", "paper book"))
    books.append(book_from_summary(
        "sector_sector-mom12_mom12_regime6m",
        "sector_sector-mom12_mom12_regime6m", "Sector-Mom12",
        "Fine-sector momentum-12 (regime-gated)", "research book"))
    books.append(book_from_summary(
        "oos", "oos", "Dual-Mom-MAI", "MAI dual-momentum (timing)",
        "timing sleeve"))
    books.append(book_gold())
    books.append(book_vi_pilot())
    books.append(book_buyback())
    return books


# ---------------------------------------------------------------- render

def render_book_block(b: dict) -> str:
    lines = [f"'''{b['title']}''' ({b['kind']})", ""]
    lines.append(f"**Status:** {_cell(b['status'])}")
    lines.append(f"**As of:** {b.get('as_of') or '—'}")
    lines.append(f"**Read:** {_cell(b.get('analysis',''))}")
    lines.append(f"<small>Source: <code>{_cell(b.get('source',''))}</code></small>")
    ld = b.get("last_day") or {}
    if ld:
        lines += ["", "{| class=wikitable", "! metric !! value", "|-",
                  f"| eq close→close || {_pct(ld.get('eq_cc'))}",
                  f"| eq open→close || {_pct(ld.get('eq_oc'))}",
                  f"| gold_THB || {_pct(ld.get('gold_thb'))}",
                  f"| USDTHB || {_pct(ld.get('usdthb'))}",
                  f"| SET || {_pct(ld.get('set'))}",
                  f"| book || {_pct(ld.get('book'))}", "|}"]
    tail = b.get("ledger_tail_full") or []
    if tail:
        lines += ["", "{| class=wikitable", "! date !! nav !! bench !! day Δ",
                  "|-"]
        prev_nav = b.get("ledger_prev_nav")
        for r in tail:
            try:
                nav = float(r.get("eq") or r.get("nav") or 0)
                bench = float(r.get("bench_eq") or r.get("bench") or 0)
            except (TypeError, ValueError):
                continue
            day = (f"{(nav / prev_nav - 1) * 100:+.2f}%"
                   if prev_nav else "—")
            prev_nav = nav or prev_nav
            lines.append(
                f"| {r.get('date','')} || {nav:.4f} || {bench:.4f} ||"
                f" {day}")
        lines.append("|}")
    daily = b.get("daily") or []
    if daily:
        lines += ["", "{| class=wikitable",
                  "! date !! eq cc !! eq oc !! gold !! usd !! set !! book",
                  "|-"]
        for r in daily[-10:]:
            lines.append(
                "| " + " || ".join([
                    r.get("date", ""), _pct(r.get("eq_cc")),
                    _pct(r.get("eq_oc")), _pct(r.get("gold_thb")),
                    _pct(r.get("usdthb")), _pct(r.get("set")),
                    _pct(r.get("book"))]) + "\n|-")
        lines.append("|}")
    return "\n".join(lines)


def render_index(books: list[dict], reg: dict, queue_rows: list[str]) -> str:
    counts = {}
    for s in reg.get("strategies", []):
        st = s.get("status") or "?"
        counts[st] = counts.get(st, 0) + 1
    L = ["'''Layer map''' — this page is the always-current index of the",
         "research-tracking wiki. Layers:",
         "* <code>Reports:Research-Daily</code> — rolling daily digest",
         "  (P&L snapshot + verdict deltas)",
         "* <code>Reports:Research-Books/&lt;Slug&gt;</code> — one page per",
         "  tracked book/simulation (generated blocks below link there)",
         "* <code>Reports:Research-Queue</code> — exploration pipeline",
         "  (registry stages + open cards)", "",
         "'''Tracked books & simulations'''", "",
         "{| class=wikitable", "! book !! kind !! status !! as of !! page",
         "|-"]
    for b in books:
        L.append("| " + " || ".join([
            _cell(b["title"]), _cell(b["kind"]), _cell(b["status"]),
            str(b.get("as_of") or "—"),
            f"[[{BOOKS_PREFIX}{b['slug']}|open]]"]) + "\n|-")
    L.append("|}")
    L += ["", "'''Registry verdicts''' — "
          + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
          + f" (N={sum(counts.values())} scored variants)", ""]
    if queue_rows:
        L += ["'''Open exploration (top items)'''", ""] + queue_rows[:10]
    return "\n".join(L)


def render_daily(books: list[dict], reg: dict,
                 verdict_deltas: list[str]) -> str:
    import datetime
    today = datetime.date.today().isoformat()
    L = [f"Daily research digest — {today}. Snapshot of every tracked",
         "book/simulation plus verdict changes since the last run.", ""]
    L += ["'''P&L snapshot'''", "",
          "{| class=wikitable", "! book !! kind !! status !! as of",
          "|-"]
    for b in books:
        L.append("| " + " || ".join([
            f"[[{BOOKS_PREFIX}{b['slug']}|{_cell(b['title'])}]]",
            _cell(b["kind"]), _cell(b["status"]),
            str(b.get("as_of") or "—")]) + "\n|-")
    L.append("|}")
    L += ["", "'''Verdict deltas since last digest'''", ""]
    L += ([f"* {_cell(x)}" for x in verdict_deltas]
          if verdict_deltas else ["* none — registry statuses unchanged"])
    L += ["", "Full per-book tables live on the linked "
          "<code>Research-Books</code> pages; the queue is on "
          "<code>Reports:Research-Queue</code>."]
    return "\n".join(L)


def render_queue(books: list[dict], reg: dict,
                 cards: list[dict]) -> str:
    counts = {}
    for s in reg.get("strategies", []):
        st = s.get("status") or "?"
        counts[st] = counts.get(st, 0) + 1
    L = ["'''Exploration pipeline''' — everything being simulated,",
         "predicted, or researched, grouped by stage.", "",
         "== Registry stages ==", "",
         "{| class=wikitable", "! stage !! count !! notes", "|-"]
    stage_notes = {
        "candidate": "passed screen, awaiting paper/OOS evidence",
        "incubate": "forward holdout running — calendar time is the gate",
        "incubate-paper": "paper-forward tracking live",
        "reject": "falsified — evidence recorded",
        "dead": "superseded/abandoned",
        "retire": "retired from active tracking",
    }
    for st in ("candidate", "incubate", "incubate-paper", "reject",
               "dead", "retire"):
        if counts.get(st):
            L.append(f"| {st} || {counts[st]} || "
                     f"{stage_notes.get(st,'')}\n|-")
    L.append("|}")
    inc = [s for s in reg.get("strategies", [])
           if (s.get("status") or "") in ("incubate", "incubate-paper",
                                          "candidate")]
    if inc:
        L += ["", "== Active incubation / candidates ==", "",
              "{| class=wikitable", "! id !! status !! note", "|-"]
        for s in inc[:20]:
            L.append("| " + " || ".join([
                _cell(s.get("id", "?")), _cell(s.get("status", "?")),
                _cell(str(s.get("note") or s.get("verdict") or "")
                      [:120])]) + "\n|-")
        L.append("|}")
    kw = [c for c in cards
          if c.get("column") in ("backlog", "doing", "review")
          and TRADING_CARD_RE.search(
              " ".join(str(c.get(k) or "")
                       for k in ("id", "title", "spec")))]
    if kw:
        L += ["", "== Open cards (trading-related, best-effort match) ==",
              "", "{| class=wikitable", "! card !! column !! title",
              "|-"]
        for c in kw[:25]:
            L.append("| " + " || ".join([
                _cell(c.get("id", "?")), _cell(c.get("column", "?")),
                _cell(str(c.get("title") or "")[:90])]) + "\n|-")
        L.append("|}")
    return "\n".join(L)


# ---------------------------------------------------------------- state

def load_state() -> dict:
    return load_json(STATE_DIR / "state.json") or {}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    (STATE_DIR / "state.json").write_text(
        json.dumps(state, indent=1, ensure_ascii=False))


def verdict_deltas(reg: dict, prev_statuses: dict) -> list[str]:
    out = []
    cur = {s.get("id"): s.get("status") for s in reg.get("strategies", [])
           if s.get("id")}
    for sid, st in sorted(cur.items()):
        old = prev_statuses.get(sid)
        if old and old != st:
            out.append(f"{sid}: {old} → {st}")
        elif not old:
            out.append(f"{sid}: new ({st})")
    for sid, old in prev_statuses.items():
        if sid not in cur:
            out.append(f"{sid}: removed (was {old})")
    return out


# ---------------------------------------------------------------- main

def main() -> int:
    env = load_env_file(WIKI_ENV)
    api = wiki_api_url(WIKI_ENV)
    if not api:
        print("research-wiki-digest: no WIKI_HOST/api url — skipping",
              file=sys.stderr)
        return 0
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar()))
    if not wiki_login(opener, api, env):
        print("research-wiki-digest: wiki login failed — skipping",
              file=sys.stderr)
        return 0

    books = collect_books()
    reg = load_registry()
    state = load_state()
    fps = state.get("fps") or {}
    prev_statuses = state.get("registry_statuses") or {}

    # ---- per-book pages
    for b in books:
        title = f"{BOOKS_PREFIX}{b['slug']}"
        body = render_book_block(b)
        payload = {"block": body}
        fp = fingerprint(payload)
        if fps.get(title) == fp:
            continue
        try:
            old_text, _ = fetch_page(opener, api, title)
        except WikiError as e:
            print(f"fetch {title}: {e}", file=sys.stderr)
            old_text = ""
        if not old_text.strip():
            page = (f"= {b['title']} =\n\n"
                    "Per-book machine-owned detail page. Hand-written "
                    "notes may be added outside the generated markers.\n\n"
                    + splice_block("", "book", body)
                    + "\n" + meta_line())
        else:
            page = splice_block(old_text, "book", body)
            if meta_line() not in page:
                page = page.rstrip() + "\n\n" + meta_line() + "\n"
        try:
            r = push_page(title, page,
                          f"research digest: {b['title']}")
            fps[title] = fp
            print(f"pushed {title}: {r.get('action','?')}")
        except WikiError as e:
            print(f"push {title}: {e}", file=sys.stderr)

    # ---- index / daily / queue
    cards = fetch_cards()
    deltas = verdict_deltas(reg, prev_statuses)
    pages = {
        INDEX_TITLE: render_index(books, reg, []),
        DAILY_TITLE: render_daily(books, reg, deltas),
        QUEUE_TITLE: render_queue(books, reg, cards),
    }
    intros = {
        INDEX_TITLE: ("= Research Index =\n\nMaster map of the trading "
                      "research-tracking wiki — every book, simulation, "
                      "and exploration stream with its current status.\n"),
        DAILY_TITLE: ("= Research Daily =\n\nRolling daily digest — "
                      "regenerated each evening; the date in the block "
                      "is the snapshot date.\n"),
        QUEUE_TITLE: ("= Research Queue =\n\nExploration pipeline — "
                      "registry stages plus open trading cards.\n"),
    }
    block_names = {INDEX_TITLE: "index", DAILY_TITLE: "daily",
                   QUEUE_TITLE: "queue"}
    all_fps = dict(fps)
    for title, body in pages.items():
        all_fps[title] = fingerprint({"block": body})
    for title, body in pages.items():
            fp = fingerprint({"block": body})
            if fps.get(title) == fp:
                continue
            try:
                old_text, _ = fetch_page(opener, api, title)
            except WikiError as e:
                print(f"fetch {title}: {e}", file=sys.stderr)
                old_text = ""
            if not old_text.strip():
                page = (intros[title] + "\n"
                        + splice_block("", block_names[title], body)
                        + "\n" + meta_line())
            else:
                page = splice_block(old_text, block_names[title], body)
                if meta_line() not in page:
                    page = page.rstrip() + "\n\n" + meta_line() + "\n"
            try:
                r = push_page(title, page,
                              f"research digest: {block_names[title]}")
                fps[title] = fp
                print(f"pushed {title}: {r.get('action','?')}")
            except WikiError as e:
                print(f"push {title}: {e}", file=sys.stderr)

    save_state({"fps": fps,
                "registry_statuses": {s.get("id"): s.get("status")
                                      for s in reg.get("strategies", [])
                                      if s.get("id")},
                "books": [b["slug"] for b in books],
                "ran_at": __import__("datetime").datetime.now()
                .isoformat(timespec="seconds")})
    print(f"research-wiki-digest: {len(books)} books, "
          f"{len(reg.get('strategies', []))} registry strategies, "
          f"{len(cards)} cards scanned, {len(deltas)} verdict deltas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
