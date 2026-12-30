#!/usr/bin/env python3
"""report-ledger.py — index every report request Tony has made into one
ledger. Card lab-report-request-ledger; capture rule:
docs/kb/report-request-ledger.md.

Guardrail (card spec): NO hand-maintained parallel registry — this job
AGGREGATES the existing sinks (kanban cards, focus-inbox, ada-cms-pages,
WP report CPT, docs/reports/) into a generated view. Requests are
discovered heuristically and flagged `match:` (tagged|heuristic) so the
ledger stays honest about confidence.

Sources
  cards    docs/ssot/kanban/cards/*.yml (+ archive/ with --include-archive)
           tagged `report-request`, or brief/title/spec matching a
           report-ask heuristic (Tony question/ask + analysis verbs, or
           explicit "make/write/produce ... report" phrasing).
  focus    docs/ssot/focus-inbox/*.yml tagged report-request or matching
           the same heuristic; automated producer noise (report-watch-*,
           gh-run-*, job-fail-*, monitor-*, timer-*, ...) excluded.
  artifacts (link targets, not request rows):
    docs/reports/*.md            -> docs/reports/<name>
    ada-cms-pages (MDDB)         -> cms:<slug>   (--mddb, default on)
    WP report CPT (board-api)    -> wp:<slug>    (--api URL)

Status: open | candidate (heuristic artifact match, unverified)
| produced (explicit artifact_link, request not closed)
| delivered (card column done / focus status done-ish).

Usage:
  report-ledger.py                      # full ledger -> generated yml
  report-ledger.py --query status=open --min-age 14
  report-ledger.py --days 30 --json
  report-ledger.py --no-mddb --no-api    # offline, repo files only

Env: MDDB_BASE_URL (default http://100.102.134.91:11027/v1),
     BOARD_API_URL  (default https://idc03.taila0626a.ts.net:10000).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
CARDS_DIR = REPO / "docs/ssot/kanban/cards"
CARDS_ARCHIVE = CARDS_DIR / "archive"
FOCUS_DIR = REPO / "docs/ssot/focus-inbox"
REPORTS_DIR = REPO / "docs/reports"
OUT_YML = REPO / "docs/ssot/generated/report-ledger.yml"

MDDB = os.environ.get("MDDB_BASE_URL",
                      "http://100.102.134.91:11027/v1").rstrip("/")
API = os.environ.get("BOARD_API_URL",
                     "https://idc03.taila0626a.ts.net:10000").rstrip("/")
MDDB_PAGES = "ada-cms-pages"

STOP = {
    "the", "and", "for", "with", "from", "that", "this", "have", "has",
    "are", "was", "were", "will", "would", "could", "should", "about",
    "into", "over", "under", "between", "report", "reports", "tony",
    "card", "cards", "https", "http", "www", "com",
}

# Ask verbs — a card/focus entry is a *report request* when one of these
# appears near a Tony-attribution or report noun.
ASK_VERB = re.compile(
    r"\b(make me a report|report on|write[- ]?up|status report|"
    r"did we miss|what do we know|summari[sz]e|"
    r"assess\w*|analy[sz]\w*|evaluat\w*|investigat\w*|explain\w*|"
    r"stud(y|ies|ied)|explor\w+|review|audit|benchmark|backtest|"
    r"forecast\w*|predict\w*|diagnos\w+|compar\w+|measur\w+|"
    r"impulse response|event[- ]study|event calendar)\b", re.I)
TONY_ATTR = re.compile(r"\btony\b", re.I)
REPORT_NOUN = re.compile(r"\breports?\b|\bassessment\b|\banalysis\b", re.I)
REPORT_PHRASE = re.compile(
    r"\b(make|write|produce|generate|build|run|pull|need|want|give me|"
    r"show me|create|draft|send me)\b[^.\n]{0,60}\breports?\b|"
    r"\breports?\b[^.\n]{0,40}\b(on|about|for|of|covering)\b", re.I)

TAG = "report-request"

# Automated producer noise — these are scheduled report *outputs*, not
# asks. Kept out of the request rows but counted in sources.
NOISE_NAME = re.compile(
    r"(report-watch-|gh-run-|job-fail-|monitor-red|dev-system-|"
    r"ssot-optim|timer-|host-ready-|backup-|disk-|"
    r"service-log-errors|arp-inventory|session-handoff|handoff-|"
    r"system-report|audit-hosts|kanban-cards-archive|"
    r"kanban-cards-[a-z0-9-]+-ssot-optimization)", re.I)

# Content markers of automated inbox producers (name-independent —
# several write date-prefixed stems that defeat NOISE_NAME).
NOISE_CONTENT = re.compile(
    r"SSOT optimization (detected|finding)|Report node `|"
    r"System-report red nodes|ARP inventory scan|"
    r"session handoff|Devin handoff spec", re.I)

CARD_ID_NOISE = re.compile(
    r"^(conformance-sweep|timer-alert|job-fail|gh-run|monitor|"
    r"dev-system|ssot-optimization|mail-ci|disk-|runner-auto|"
    r"jobrun-regress|deploy-prove|declare-|hardware-census|"
    r"config-drift-audit)", re.I)
CARD_ID_AUTO_AUDIT = re.compile(
    r"^ansible-.*-(alert|drift|audit)$|^ansible-(runner-tools|"
    r"host-software|worktree|repo-sync-recover)", re.I)

DONE_COLS = {"done", "archived"}
DONE_FOCUS = {"done", "completed", "delivered", "closed", "processed"}

# artifact_link is heuristic token overlap; an artifact claimed by more
# than this many requests is a hub, not a deliverable.
HUB_MAX = 6


def _parse_dt(s) -> dt.datetime | None:
    if not s:
        return None
    if isinstance(s, dt.datetime):
        return s
    if isinstance(s, dt.date):
        return dt.datetime(s.year, s.month, s.day)
    s = str(s).strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _tokens(text: str) -> set:
    return {t for t in re.findall(r"[a-z0-9][a-z0-9_-]{2,}",
                                  text.lower())
            if t not in STOP and not t.isdigit()}


def _ask_text(card: dict) -> str:
    parts = [str(card.get(k) or "") for k in ("title", "brief", "spec")]
    return "\n".join(p for p in parts if p)[:4000]


def _match_card(card: dict) -> str | None:
    """Return match kind or None."""
    tags = card.get("tags") or []
    tags = [tags] if isinstance(tags, str) else tags
    if TAG in [str(t).strip() for t in tags]:
        return "tagged"
    text = _ask_text(card)
    if REPORT_PHRASE.search(text):
        return "heuristic-report"
    if ASK_VERB.search(text) and (TONY_ATTR.search(text)
                                  or REPORT_NOUN.search(text)):
        return "heuristic"
    return None


def _requester_card(card: dict) -> str:
    for c in card.get("comms") or []:
        if isinstance(c, dict) and str(c.get("from", "")).lower() in (
                "tony", "ada"):
            return str(c["from"]).lower()
    return "unknown"


def _card_date(card: dict, path: Path) -> dt.datetime:
    # requested_at ≈ when the ask was captured: earliest comm ('card
    # captured via board-api' lands first) beats `updated`, which is
    # last-touch and would make old asks look fresh.
    d = _parse_dt(card.get("created"))
    if d:
        return d
    ats = [_parse_dt(c.get("at")) for c in (card.get("comms") or [])
           if isinstance(c, dict)]
    ats = [a for a in ats if a]
    if ats:
        return min(ats)
    d = _parse_dt(card.get("updated"))
    if d:
        return d
    try:
        return dt.datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return dt.datetime.now()


def _direct_artifact(card: dict) -> str | None:
    rep = str(card.get("report") or "").strip()
    if rep:
        return f"cms:{rep}"
    for c in (card.get("comms") or [])[-30:]:
        if not isinstance(c, dict):
            continue
        t = str(c.get("text") or "")
        m = re.search(r"docs/reports/[\w./-]+\.md", t)
        if m:
            return m.group(0)
    return None


def iter_cards(include_archive: bool):
    files = sorted(CARDS_DIR.glob("*.yml"))
    if include_archive and CARDS_ARCHIVE.is_dir():
        files += sorted(CARDS_ARCHIVE.glob("*.yml"))
    for p in files:
        try:
            card = yaml.safe_load(p.read_text()) or {}
        except Exception:
            continue
        if not isinstance(card, dict) or not card.get("id"):
            continue
        yield p, card


def scan_cards(include_archive: bool, now: dt.datetime) -> tuple[list, dict]:
    rows, stats = [], {"scanned": 0, "matched": 0, "noise_skipped": 0}
    for p, card in iter_cards(include_archive):
        stats["scanned"] += 1
        cid = str(card.get("id") or p.stem)
        if CARD_ID_NOISE.match(cid) or CARD_ID_AUTO_AUDIT.match(cid):
            stats["noise_skipped"] += 1
            continue
        kind = _match_card(card)
        if not kind:
            continue
        stats["matched"] += 1
        col = str(card.get("column") or "").lower()
        ask = _ask_text(card)
        rows.append({
            "request_id": f"card:{cid}",
            "source_sink": "kanban-card",
            "match": kind,
            "ask": (str(card.get("brief") or card.get("title")
                        or "")[:400]),
            "requester": _requester_card(card),
            "requested_at": _card_date(card, p),
            "column": col or None,
            "artifact_link": _direct_artifact(card),
            "artifact_match": "direct" if _direct_artifact(card) else None,
            "_tokens": _tokens(ask),
        })
    return rows, stats


def _focus_text(path: Path) -> str:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


def _focus_field(d: dict, *names):
    for n in names:
        v = d.get(n)
        if isinstance(v, dict):
            for k in ("text", "label", "value", "title"):
                if v.get(k):
                    return str(v[k])
        elif v:
            return str(v)
    return ""


def scan_focus(now: dt.datetime) -> tuple[list, dict]:
    rows, stats = [], {"scanned": 0, "preaimed": 0, "matched": 0,
                       "noise_skipped": 0}
    if not FOCUS_DIR.is_dir():
        return rows, stats
    all_files = sorted(FOCUS_DIR.glob("*.yml"))
    stats["scanned"] = len(all_files)
    for p in all_files:
        raw = _focus_text(p)
        stats["preaimed"] += 1
        stem = p.stem
        # date-prefixed stems (2026-12-04-2014-<slug>) hide the producer
        # name from NOISE_NAME — strip the prefix before matching.
        bare = re.sub(r"^\d{4}-\d{2}-\d{2}-\d{4,6}-", "", stem)
        focus = {}
        d = {}
        try:
            d = yaml.safe_load(raw) or {}
            focus = d.get("focus") or {}
        except Exception:
            d = {}
        if not isinstance(d, dict):
            d = {}
        ftext = _focus_field(focus, "text", "label") or _focus_field(
            d, "title")
        tags = focus.get("tags") or d.get("tags") or []
        tags = [str(t) for t in (tags if isinstance(tags, list)
                                 else [tags])]
        kind = None
        if TAG in tags or TAG in raw:
            kind = "tagged"
        elif (NOISE_NAME.search(bare) or NOISE_NAME.search(stem)
              or NOISE_CONTENT.search(raw[:4000])):
            stats["noise_skipped"] += 1
            continue
        elif REPORT_PHRASE.search(ftext or "") or (
                ASK_VERB.search(ftext or "")
                and REPORT_NOUN.search(ftext or "")):
            # Untagged focus entries are almost all automated producer
            # output (the inbox predates the report-request tag). Count
            # them as candidates for transparency but do NOT emit rows —
            # the capture rule (docs/kb/report-request-ledger.md) is what
            # makes future asks first-class ledger entries.
            stats["untagged_candidates"] = \
                stats.get("untagged_candidates", 0) + 1
            continue
        if not kind:
            continue
        stats["matched"] += 1
        src = d.get("source") or {}
        own = d.get("ownership") or {}
        status = str(focus.get("status") or d.get("status") or "").lower()
        m = re.match(r"(\d{4}-\d{2}-\d{2})", stem)
        fdate = _parse_dt(m.group(1)) if m else None
        fdate = fdate or _parse_dt(src.get("date")) or \
            dt.datetime.fromtimestamp(p.stat().st_mtime)
        rows.append({
            "request_id": f"focus:{stem}",
            "source_sink": "focus-inbox",
            "match": kind,
            "ask": (ftext or str(d.get("title") or ""))[:400],
            "requester": str(own.get("owner") or src.get("session")
                             or "unknown"),
            "requested_at": fdate,
            "column": status or None,
            "artifact_link": None,
            "artifact_match": None,
            "_tokens": _tokens(ftext or raw[:2000]),
        })
    return rows, stats


def _rust_bin() -> str | None:
    env = os.environ.get("REPORT_LEDGER_RS")
    if env:
        return env
    import shutil
    found = shutil.which("report-ledger-rs")
    if found:
        return found
    target = REPO / "rust" / "board-scan"
    # dist/ holds the committed prebuilt binaries (also installed to
    # ~/.local/bin by sync-runner-tools) — present in every checkout the
    # moment repo-sync lands, no cargo build needed.
    dist_bin = target / "dist" / "report-ledger-rs"
    if dist_bin.exists():
        return str(dist_bin)
    for profile in ("release", "debug"):
        for cand in sorted(target.glob(f"target/*/{profile}/report-ledger-rs")) + [
                target / "target" / profile / "report-ledger-rs"]:
            if cand.exists():
                return str(cand)
    return None


def _rust_scan(include_archive: bool):
    """Rows + stats + docs/reports artifacts from report-ledger-rs
    (KNB-3144: Rust does the YAML-parse-heavy scan; this shim keeps the
    MDDB/WP network tail, artifact matching on the combined pool, hub
    suppression, finalize and YAML output). Returns
    (rows, card_stats, focus_stats, arts) or None — caller falls back
    to the pure-Python scans on any failure."""
    import subprocess
    if os.environ.get("REPORT_LEDGER_SCAN", "1").lower() in (
            "0", "off", "false"):
        return None
    binary = _rust_bin()
    if not binary:
        return None
    cmd = [binary, "--repo", str(REPO), "--rows-json"]
    if include_archive:
        cmd.append("--include-archive")
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        if r.returncode != 0:
            return None
        doc = json.loads(r.stdout)
    except Exception:
        return None
    rows = []
    for r_ in doc.get("rows") or []:
        if not isinstance(r_, dict):
            continue
        rows.append({
            "request_id": r_.get("request_id"),
            "source_sink": r_.get("source_sink"),
            "match": r_.get("match"),
            "ask": r_.get("ask"),
            "requester": r_.get("requester"),
            "requested_at": _parse_dt(r_.get("requested_at")),
            "column": r_.get("column"),
            "artifact_link": r_.get("artifact_link"),
            "artifact_match": r_.get("artifact_match"),
            "_tokens": set(r_.get("tokens") or []),
        })
    arts = [{"link": a.get("link"), "title": "", "date": None,
             "tokens": set(a.get("tokens") or [])}
            for a in doc.get("arts") or [] if isinstance(a, dict)]
    st = doc.get("stats") or {}
    return (rows, st.get("kanban_cards") or {},
            st.get("focus_inbox") or {}, arts)


def scan_reports_dir() -> list[dict]:
    arts = []
    if not REPORTS_DIR.is_dir():
        return arts
    for p in sorted(REPORTS_DIR.glob("*.md")):
        stem = p.stem
        title = re.sub(r"^\d{4}-\d{2}-\d{2}-?", "", stem).replace("-", " ")
        d = _parse_dt(stem[:10])
        arts.append({"link": f"docs/reports/{p.name}",
                     "title": title.strip() or stem,
                     "date": d, "tokens": _tokens(title + " " + stem)})
    return arts


def _mddb_post(path: str, payload: dict, timeout: int = 30):
    req = urllib.request.Request(
        f"{MDDB}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def scan_cms_pages() -> tuple[list[dict], dict]:
    """ada-cms-pages via MDDB /v1/search pagination (empty query lists)."""
    arts, stats = [], {"status": "ok", "count": 0}
    offset = 0
    try:
        while True:
            page = _mddb_post("search", {
                "collection": MDDB_PAGES, "query": "", "limit": 500,
                "offset": offset}, timeout=60)
            if not isinstance(page, list) or not page:
                break
            for doc in page:
                meta = doc.get("meta") or {}
                title = ""
                for k in ("title", "summary", "slug"):
                    v = meta.get(k)
                    if isinstance(v, list):
                        v = v[0] if v else ""
                    if v:
                        title = str(v)
                        break
                slug = str(doc.get("key") or "")
                upd = ""
                v = meta.get("updated")
                if isinstance(v, list):
                    v = v[0] if v else ""
                upd = str(v or "")
                arts.append({
                    "link": f"cms:{slug}",
                    "title": title or slug.replace("-", " "),
                    "date": _parse_dt(upd),
                    "tokens": _tokens(f"{title} {slug}".replace("-", " ")),
                })
            stats["count"] += len(page)
            if len(page) < 500:
                break
            offset += 500
    except Exception as e:  # noqa: BLE001 — degrade, never kill the run
        stats["status"] = f"error: {e}"
    return arts, stats


def scan_wp_reports(api: str) -> tuple[list[dict], dict]:
    arts, stats = [], {"status": "ok", "count": 0}
    try:
        req = urllib.request.Request(
            f"{api}/report",
            data=json.dumps({"mode": "wp-list"}).encode(),
            headers={"Content-Type": "application/json"})
        res = json.load(urllib.request.urlopen(req, timeout=30))
        for r in res.get("reports") or []:
            slug = str(r.get("slug") or "")
            title = str(r.get("title") or slug.replace("-", " "))
            arts.append({
                "link": f"wp:{slug}", "title": title,
                "date": _parse_dt(r.get("modified")),
                "tokens": _tokens(f"{title} {slug}".replace("-", " ")),
            })
        stats["count"] = len(arts)
    except Exception as e:  # noqa: BLE001
        stats["status"] = f"error: {e}"
    return arts, stats


def match_artifact(row: dict, pool: list[dict]) -> dict | None:
    """Best token-overlap artifact for an unmatched request row."""
    if row.get("artifact_link"):
        return None
    toks = row.get("_tokens") or set()
    if not toks:
        return None
    best, best_score = None, 0
    for a in pool:
        inter = toks & (a.get("tokens") or set())
        score = len(inter)
        # a single distinctive long token can be enough (e.g. 'impulse')
        if score == 1 and any(len(t) >= 7 for t in inter):
            score = 1.5
        if score > best_score:
            best, best_score = a, score
    if best and best_score >= 2:
        return best
    return None


def finalize(row: dict, now: dt.datetime) -> dict:
    req_at = row["requested_at"]
    age = (now - req_at).days if req_at else None
    col = str(row.get("column") or "").lower()
    status = "open"
    if col in DONE_COLS or col in DONE_FOCUS:
        status = "delivered"
    elif row.get("artifact_link"):
        # Only an explicit artifact reference (card report: field / comms
        # URL) counts as produced. Heuristic token-overlap matches are
        # candidates — they flooded produced_undelivered with false
        # positives (KNB-3761: 89/94 rows were heuristic).
        status = ("produced" if row.get("artifact_match") == "direct"
                  else "candidate")
    out = {
        "request_id": row["request_id"],
        "source_sink": row["source_sink"],
        "match": row.get("match"),
        "ask": row.get("ask"),
        "requester": row.get("requester"),
        "requested_at": req_at.date().isoformat() if req_at else None,
        "age_days": age,
        "artifact_link": row.get("artifact_link"),
        "artifact_match": row.get("artifact_match"),
        "status": status,
    }
    if row.get("column"):
        out["column_or_status"] = row["column"]
    return out


def build(args) -> dict:
    now = dt.datetime.now()
    rust = _rust_scan(args.include_archive)
    if rust is not None:
        rows, card_stats, focus_stats, arts = rust
    else:
        card_rows, card_stats = scan_cards(args.include_archive, now)
        focus_rows, focus_stats = scan_focus(now)
        rows = card_rows + focus_rows
        arts = scan_reports_dir()
    arts = list(arts)
    src_stats = {"docs_reports": {"status": "ok", "count": len(arts)}}
    if args.mddb:
        cms, st = scan_cms_pages()
        src_stats["ada_cms_pages"] = st
        arts += cms
    else:
        src_stats["ada_cms_pages"] = {"status": "skipped (--no-mddb)",
                                      "count": 0}
    if args.api:
        wp, st = scan_wp_reports(args.api)
        src_stats["wp_report_cpt"] = st
        arts += wp
    else:
        src_stats["wp_report_cpt"] = {"status": "skipped (--no-api)",
                                      "count": 0}

    for r in rows:
        hit = match_artifact(r, arts)
        if hit:
            r["artifact_link"] = hit["link"]
            r["artifact_match"] = "heuristic"

    # Hub suppression: a single artifact token-matching dozens of
    # distinct asks is a catch-all doc (design pages, datasets, recurring
    # fleet reports), not each ask's deliverable. Direct links (card
    # report: field / comms URL) are explicit and always kept.
    usage = {}
    for r in rows:
        if r.get("artifact_link") and r.get("artifact_match") == "heuristic":
            usage[r["artifact_link"]] = usage.get(r["artifact_link"], 0) + 1
    hubs = {k for k, v in usage.items() if v > HUB_MAX}
    for r in rows:
        if (r.get("artifact_link") in hubs
                and r.get("artifact_match") == "heuristic"):
            r["artifact_link"] = None
            r["artifact_match"] = "hub-suppressed"

    if args.days:
        cutoff = now - dt.timedelta(days=args.days)
        rows = [r for r in rows
                if not r["requested_at"] or r["requested_at"] >= cutoff
                or str(r.get("column") or "").lower() not in DONE_COLS]

    entries = [finalize(r, now) for r in rows]
    entries.sort(key=lambda e: (e["requested_at"] or "", e["request_id"]),
                 reverse=True)

    by_status = {}
    for e in entries:
        by_status[e["status"]] = by_status.get(e["status"], 0) + 1
    open_old = [e for e in entries
                if e["status"] == "open" and (e["age_days"] or 0) >= 14]
    produced = [e for e in entries if e["status"] == "produced"]

    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "window_days": args.days or None,
        "guardrail": "generated index over existing sinks — no "
                     "hand-maintained registry; capture rule: "
                     "docs/kb/report-request-ledger.md",
        "sources": {
            "kanban_cards": card_stats,
            "focus_inbox": focus_stats,
            **src_stats,
        },
        "summary": {
            "total": len(entries),
            "by_status": by_status,
            "open_over_14d": len(open_old),
            "produced_undelivered": len(produced),
            "heuristic_matches": sum(
                1 for e in entries if str(e.get("match", "")).startswith(
                    "heuristic")),
        },
        "requests": entries,
    }


def query_view(ledger: dict, args) -> dict:
    reqs = ledger.get("requests") or []
    if args.query:
        reqs = [r for r in reqs
                if str(r.get("status", "")).lower()
                == args.query.lower()]
    if args.source:
        reqs = [r for r in reqs if r.get("source_sink") == args.source]
    if args.min_age is not None:
        reqs = [r for r in reqs
                if (r.get("age_days") or 0) >= args.min_age]
    lim = args.limit or len(reqs)
    return {"ok": True, "generated_at": ledger.get("generated_at"),
            "summary": ledger.get("summary"),
            "count": len(reqs), "requests": reqs[:lim]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=0,
                    help="only requests requested within N days "
                         "(default 0 = all history; the ledger is an "
                         "index — age_days carries staleness)")
    ap.add_argument("--out", default=str(OUT_YML))
    ap.add_argument("--include-archive", action="store_true")
    ap.add_argument("--mddb", dest="mddb", action="store_true",
                    default=True)
    ap.add_argument("--no-mddb", dest="mddb", action="store_false")
    ap.add_argument("--api", default=API,
                    help="board-api base for WP report CPT "
                         "(empty string disables)")
    ap.add_argument("--no-api", dest="api", action="store_const",
                    const="")
    ap.add_argument("--query", help="filter status=open|produced|"
                    "delivered")
    ap.add_argument("--source", help="filter source_sink")
    ap.add_argument("--min-age", type=int, default=None,
                    help="only rows with age_days >= N")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--json", action="store_true",
                    help="print JSON view instead of writing yml")
    args = ap.parse_args()

    ledger = build(args)
    if args.json or args.query or args.source or args.min_age is not None:
        print(json.dumps(query_view(ledger, args), ensure_ascii=False,
                         indent=2, default=str))
        return 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # strip private helper keys already removed in finalize(); dump stable
    out.write_text(yaml.safe_dump(ledger, allow_unicode=True,
                                  sort_keys=False, width=110))
    s = ledger["summary"]
    print(f"wrote {out}: {s['total']} requests "
          f"(open={s['by_status'].get('open', 0)} "
          f"produced={s['by_status'].get('produced', 0)} "
          f"delivered={s['by_status'].get('delivered', 0)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
