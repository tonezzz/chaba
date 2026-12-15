#!/usr/bin/env python3
"""Candidate store for the news-event lane (OPS-2607).

Single implementation of the data/news_candidates.jsonl review state +
catalog/news_events_{market}.jsonl append used by BOTH:
  - news_event_promote.py  (CLI, any checkout/host)
  - board-api /news-candidates + /news-event (served checkout on idc03)

Layout (all under experiments/fdi-sector-impact/, data/ is gitignored):
  data/news_candidates.jsonl        append-only candidate records
  data/news_candidates_seen.txt     normalized-title dedupe (feeds)
  data/news_candidates_promoted.txt cids promoted -> catalog
  data/news_candidates_dismissed.txt cids reviewed-and-rejected

Candidate record (written by news_event_feeds.py):
  fetched_at, market, feed, tags_hint, ticker_hint, cid,
  title, url, pub, source
  cid = sha1("<market>|<norm(title)>")[:12] — stable for rows written
  before cid existed (computed on the fly).

Catalog row (news_events_{market}.jsonl, schema in
news_event_study.py docstring): id, date, headline, event_type,
direction, dir_map, sector_tags, baskets, source, note.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CATDIR = ROOT / "catalog"
CAND = DATA / "news_candidates.jsonl"
PROMOTED = DATA / "news_candidates_promoted.txt"
DISMISSED = DATA / "news_candidates_dismissed.txt"
INGESTED = DATA / "news_candidates_ingested.txt"

DIRECTIONS = {"bullish", "bearish", "neutral"}
MARKETS = {"th", "us"}

# Lane hub card — promote/digest audit comms land here by default.
AUDIT_CARD = "lab-news-event-stock-study"


def norm(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ก-๙ ]", " ",
                                      (title or "").lower())).strip()


def cid_of(rec: dict) -> str:
    """Stable candidate id — works for pre-cid rows too."""
    if rec.get("cid"):
        return str(rec["cid"])
    key = f"{rec.get('market', '')}|{norm(rec.get('title', ''))}"
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def iter_candidates(path: Path = CAND):
    """Yield candidate dicts with `cid` attached (computed if absent)."""
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            rec["cid"] = cid_of(rec)
            yield rec


def _read_ids(path: Path) -> set:
    if not path.exists():
        return set()
    return {l.strip() for l in path.read_text().splitlines() if l.strip()}


def state_map() -> dict:
    """{cid: 'promoted'|'dismissed'} — promoted wins on conflict."""
    out = {c: "dismissed" for c in _read_ids(DISMISSED)}
    out.update({c: "promoted" for c in _read_ids(PROMOTED)})
    return out


def mark(cid: str, state: str) -> None:
    assert state in ("promoted", "dismissed")
    path = PROMOTED if state == "promoted" else DISMISSED
    DATA.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(cid + "\n")


def find_candidate(cid: str):
    for rec in iter_candidates():
        if rec["cid"] == cid:
            return rec
    return None


def candidates_view(*, market: str = "", state: str = "unreviewed",
                    since: str = "", limit: int = 50,
                    offset: int = 0):
    """Filtered candidate list for the review surface.

    state: unreviewed (default) | promoted | dismissed | all
    since: YYYY-MM-DD — keep candidates whose pub or fetched_at date
           is >= since (either timestamp counts).
    """
    states = state_map()
    out = []
    total = 0
    for rec in iter_candidates():
        if market and rec.get("market") != market:
            continue
        st = states.get(rec["cid"], "unreviewed")
        if state != "all" and st != state:
            continue
        if since:
            d = (rec.get("date") or "")[:10] or _rec_date(rec)
            if d and d < since:
                continue
        total += 1
        if offset <= total - 1 < offset + limit:
            out.append(_slim(rec, st))
    return {"total": total, "offset": offset, "limit": limit,
            "candidates": out}


def _rec_date(rec: dict) -> str:
    """Best event date: RSS pubDate -> fetched_at -> today."""
    pub = (rec.get("pub") or "").strip()
    if pub:
        try:
            return parsedate_to_datetime(pub).date().isoformat()
        except (TypeError, ValueError):
            pass
    return (rec.get("fetched_at") or "")[:10] or \
        datetime.now(timezone.utc).date().isoformat()


def _slim(rec: dict, st: str) -> dict:
    return {"cid": rec["cid"], "market": rec.get("market"),
            "feed": rec.get("feed"), "state": st,
            "date": _rec_date(rec),
            "title": rec.get("title"), "source": rec.get("source"),
            "url": rec.get("url"), "pub": rec.get("pub"),
            "tags_hint": rec.get("tags_hint") or [],
            "ticker_hint": rec.get("ticker_hint") or [],
            "fetched_at": rec.get("fetched_at")}


def _slug(text: str, n: int = 6) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", norm(text)).strip("-")
    return s[:40].strip("-") or "item"


def build_catalog_row(rec: dict, *, market: str, direction: str = "",
                      baskets=None, dir_map=None, sector_tags=None,
                      date: str = "", event_type: str = "",
                      headline: str = "", note: str = "",
                      source: str = "") -> dict:
    """Candidate -> catalog/news_events_{market}.jsonl row.

    direction defaults to 'neutral' (the review placeholder — sign_hit
    simply won't score). baskets defaults to the candidate's
    ticker_hint. date = --date override else RSS pubDate else
    fetched_at date. note defaults to the headline text per OPS-2607.
    """
    market = (market or rec.get("market") or "").lower()
    if market not in MARKETS:
        raise ValueError(f"market must be one of {sorted(MARKETS)}")
    direction = (direction or "neutral").lower()
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {sorted(DIRECTIONS)}")
    title = headline or rec.get("title") or ""
    if not title:
        raise ValueError("candidate has no title")
    day = (date or "")[:10] or _rec_date(rec)
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"bad date {day!r} (want YYYY-MM-DD)")
    tick = rec.get("ticker_hint") or []
    bsk = list(baskets) if baskets is not None else list(tick)
    tags = list(sector_tags) if sector_tags is not None \
        else list(rec.get("tags_hint") or [])
    cid = cid_of(rec)
    return {
        "id": f"{market}-news-{day.replace('-', '')}-{cid}",
        "date": day,
        "headline": title,
        "event_type": event_type or "news",
        "direction": direction,
        "dir_map": dict(dir_map or {}),
        "sector_tags": tags,
        "baskets": bsk,
        "source": source or rec.get("url") or rec.get("source") or "",
        "note": note or title,
        "promoted_from": cid,
    }


def append_catalog(row: dict) -> Path:
    """Append a catalog row; returns the file written."""
    market = row.get("market") or \
        ("th" if row["id"].startswith("th-") else "us")
    # id prefix carries the market; keep an explicit field out of the
    # row (study schema has no 'market' key — baskets/dir decide).
    row = {k: v for k, v in row.items() if k != "market"}
    path = CATDIR / f"news_events_{market}.jsonl"
    CATDIR.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def promote(cid: str, **kw):
    """Full promote: find candidate -> catalog row -> mark promoted.
    Returns (row, catalog_path)."""
    rec = find_candidate(cid)
    if rec is None:
        raise ValueError(f"unknown candidate cid {cid!r}")
    st = state_map().get(cid)
    if st == "promoted":
        raise ValueError(f"candidate {cid} already promoted")
    market = kw.pop("market", "") or rec.get("market") or ""
    row = build_catalog_row(rec, market=market, **kw)
    path = append_catalog(row)
    mark(cid, "promoted")
    return row, path


def dismiss(cid: str) -> None:
    if find_candidate(cid) is None:
        raise ValueError(f"unknown candidate cid {cid!r}")
    mark(cid, "dismissed")


# --- ingest door (OPS-2616) -----------------------------------------
# Primary-source producers on other hosts (SET newswire via tony-dell
# playwright, etc.) can't write this gitignored file directly — they
# POST records to board-api /news-candidates which lands here. cid
# dedupe covers BOTH this ingest path and rows the idc03 RSS feeder
# appended directly, so replays never double-land.

_INGEST_SCAN = {"off": -1, "cids": set()}


def _pool_cids(path: Path = CAND) -> set:
    """Cids of every candidate already in the pool. The file is
    append-only, so we parse only bytes past the last offset — the
    first call scans once, later calls are incremental. A partial
    trailing line (mid-append read) is left for the next scan."""
    try:
        size = path.stat().st_size if path.exists() else 0
    except OSError:
        size = 0
    if _INGEST_SCAN["off"] == -1 or size < _INGEST_SCAN["off"]:
        _INGEST_SCAN["off"], _INGEST_SCAN["cids"] = 0, set()
    if size == _INGEST_SCAN["off"]:
        return _INGEST_SCAN["cids"]
    with open(path, "rb") as f:
        f.seek(_INGEST_SCAN["off"])
        blob = f.read()
    end = blob.rfind(b"\n")
    if end < 0:
        return _INGEST_SCAN["cids"]
    _INGEST_SCAN["off"] += end + 1
    for line in blob[:end + 1].splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            _INGEST_SCAN["cids"].add(cid_of(json.loads(line)))
        except (ValueError, AttributeError):
            continue
    return _INGEST_SCAN["cids"]


def ingest(records, path: Path = CAND) -> dict:
    """Validate + append candidate records; cid-deduped against the
    ingest-seen file AND every cid already in the pool.

    Each record needs at least `title`; `market` must be th|us when
    present (missing -> 'th'). cid is ALWAYS recomputed from
    market|norm(title) — a caller-supplied cid is ignored. Returns
    {"ingested": n, "skipped": m, "invalid": k, "cids": [...]}."""
    DATA.mkdir(parents=True, exist_ok=True)
    seen = _read_ids(INGESTED) | _pool_cids(path)
    added, cids, invalid = [], [], 0
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for rec in records or []:
        if not isinstance(rec, dict):
            invalid += 1
            continue
        title = str(rec.get("title") or "").strip()
        if not title:
            invalid += 1
            continue
        row = dict(rec)
        row.pop("cid", None)          # never trust a supplied cid
        row["title"] = title
        market = str(row.get("market") or "th").strip().lower()
        if market not in MARKETS:
            invalid += 1
            continue
        row["market"] = market
        row["fetched_at"] = str(row.get("fetched_at") or now)
        for k in ("tags_hint", "ticker_hint"):
            v = row.get(k)
            if v is None:
                row[k] = []
            elif not isinstance(v, list):
                row[k] = [str(v)]
        row["cid"] = cid_of(row)
        if row["cid"] in seen:
            continue
        seen.add(row["cid"])
        added.append(row)
        cids.append(row["cid"])
    if added:
        with open(path, "a", encoding="utf-8") as f:
            for row in added:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        with open(INGESTED, "a") as f:
            for c in cids:
                f.write(c + "\n")
    skipped = len(records or []) - len(added) - invalid
    return {"ingested": len(added), "skipped": max(0, skipped),
            "invalid": invalid, "cids": cids}
