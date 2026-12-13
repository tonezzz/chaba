#!/usr/bin/env python3
"""market-news-update.py — finance news RSS -> market-report CMS block.

Card market-news-feeds-collect (part B). Pulls the finance feeds named in
market-news-feeds.json (a page->feed-name map; URLs resolve against the
canonical registry news-feeds.json — the same feeds that feed the WP
`news` CPT via its fin-* entries), dedups by normalized title, and renders
a <!-- market:news --> managed block into the ada-cms-pages `market-report`
page (en+th).

Sibling blocks on the same page: <!-- market:auto --> owned by
market-report-update.py (daily snapshot) and <!-- market:research -->
owned by market-research-update.py (broker research mail). All three
marker pairs are disjoint and insertion is managed-block-aware
(mru.first_heading_pos), so the jobs never clobber each other.

The block embeds an md5 of the item set (<!-- market:news-md5:... -->);
when the digest is unchanged the MDDB write is skipped entirely — safe
to run on an hourly timer without churning page revisions.

Run by the market-news-refresh timer on idc03 (hourly at :05 — clear of
the market-report-update 06:45 and market-research-ingest 14:45 windows).

Usage:
    market-news-update.py --dry-run           # render + print, write nothing
    market-news-update.py --force             # ignore interval gating
    market-news-update.py --page market-report --lang th
    market-news-update.py --since-hours 72 --max-items 8
    market-news-update.py --feed name=url     # ad-hoc feed (repeatable)

Env:
    MDDB_BASE_URL      default http://100.102.134.91:11027/v1
    MARKET_NEWS_FEEDS  path to page->feed config (default: market-news-feeds.json)
    NEWS_FEEDS         path to the canonical feed registry (default: news-feeds.json)
"""
import argparse
import email.utils
import hashlib
import html
import importlib.util
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

# Reuse the market-report MDDB/publish helpers — same collection, same
# registry, same insertion contract (market-research-update.py does the
# same import).
MRU_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "market-report-update.py")
_spec = importlib.util.spec_from_file_location("mru", MRU_PATH)
mru = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mru)

MDDB = mru.MDDB
COLLECTION = mru.COLLECTION            # ada-cms-pages
REGISTRY = mru.REGISTRY                # ada-cms-automation
ICT = mru.ICT
PAGE = "market-report"
BLOCK_BEGIN = "<!-- market:news -->"
BLOCK_END = "<!-- /market:news -->"
MD5_RE = re.compile(r"<!--\s*market:news-md5:([0-9a-f]{8,32})\s*-->")
FEEDS_CONFIG = os.environ.get(
    "MARKET_NEWS_FEEDS",
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 "market-news-feeds.json"))
FEED_REGISTRY = os.environ.get(
    "NEWS_FEEDS",
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 "news-feeds.json"))
BLOCK_RE = re.compile(
    re.escape(BLOCK_BEGIN) + r".*?" + re.escape(BLOCK_END), re.S)


def _as_int(v, default, name, page=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        print(f"warn: {page + ': ' if page else ''}bad {name}={v!r} — using {default}",
              file=sys.stderr)
        return default


# ---------- feeds ----------

def load_feed_registry(path=None):
    """Canonical feed registry (news-feeds.json) -> {name: url}.

    Feeds flagged "market": true are the finance desk shared with the WP
    news CPT; name resolution accepts any entry so a page config can
    legitimately point at a non-market feed."""
    path = path or FEED_REGISTRY
    try:
        cfg = json.load(open(path))
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as e:
        raise SystemExit(f"error: cannot load feed registry {path}: {e}")
    return {f["name"]: f["url"] for f in cfg.get("feeds") or []
            if isinstance(f, dict) and f.get("name") and f.get("url")}


def resolve_feeds(feeds, feed_urls):
    """Normalize a feeds list to [(name, url), ...].

    Entries may be a bare feed name (resolved via the news-feeds.json
    registry), a legacy [name, url] pair, or a {name, url} dict — the
    latter two cover old configs, MDDB registry overrides, and --feed."""
    out = []
    for f in feeds or []:
        if isinstance(f, str):
            url = feed_urls.get(f)
            if url:
                out.append((f, url))
            else:
                print(f"warn: unknown feed name {f!r} — not in {FEED_REGISTRY}",
                      file=sys.stderr)
        elif isinstance(f, dict):
            if f.get("name") and f.get("url"):
                out.append((f["name"], f["url"]))
            else:
                print(f"warn: bad feed entry {f!r}", file=sys.stderr)
        elif isinstance(f, (list, tuple)) and len(f) == 2:
            out.append((f[0], f[1]))
        else:
            print(f"warn: bad feed entry {f!r}", file=sys.stderr)
    return out


def canonical_declared(resolved, feed_urls):
    """Write-back form of resolved feeds for the MDDB registry doc:
    entries matching a registry feed collapse to its bare name so the
    doc stores names, not frozen URLs — news-feeds.json edits keep
    propagating. True ad-hoc pairs stay pairs."""
    url2name = {u: n for n, u in feed_urls.items()}
    out = []
    for name, url in resolved:
        canon = name if feed_urls.get(name) == url else url2name.get(url)
        out.append(canon if canon else [name, url])
    return out


def fetch_feed(name, url, timeout=20):
    """RSS items -> [{title, link, pub, source, desc}] (flood-news shape)."""
    req = urllib.request.Request(url, headers={"User-Agent": "chaba-market-news/1.0"})
    try:
        data = urllib.request.urlopen(req, timeout=timeout).read()
    except Exception as e:
        print(f"warn: feed {name} fetch failed: {e}", file=sys.stderr)
        return []
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        print(f"warn: feed {name} parse failed: {e}", file=sys.stderr)
        return []
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub_raw = (it.findtext("pubDate") or "").strip()
        desc_raw = (it.findtext("description") or "")
        desc = html.unescape(re.sub(r"<[^>]+>", " ", desc_raw))
        src = it.find("source")
        source = (src.text or "").strip() if src is not None else ""
        try:
            pub = email.utils.parsedate_to_datetime(pub_raw)
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            pub = None
        if title and link:
            items.append({"title": html.unescape(title), "link": link,
                          "pub": pub, "source": html.unescape(source) or name,
                          "desc": desc})
    return items


def dedup_key(title):
    # Google News titles end with " - <publisher>"; drop it for dedup.
    t = re.sub(r"\s+-\s+[^-]+$", "", title)
    return re.sub(r"[^0-9a-z\u0e00-\u0e7f]+", "", t.lower())


def collect(feeds, since_hours, max_items, require=None):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=since_hours)
    req_re = re.compile(require, re.I) if require else None
    seen = {}
    for name, url in feeds:
        for item in fetch_feed(name, url):
            if item["pub"] and item["pub"] < cutoff:
                continue
            if req_re and not req_re.search(item["title"] + " " + item["desc"]):
                continue
            key = dedup_key(item["title"])
            if not key:
                continue
            prev = seen.get(key)
            if prev is None or ((item["pub"] or datetime.min.replace(tzinfo=timezone.utc))
                                > (prev["pub"] or datetime.min.replace(tzinfo=timezone.utc))):
                seen[key] = item
    items = sorted(seen.values(),
                   key=lambda i: i["pub"] or datetime.min.replace(tzinfo=timezone.utc),
                   reverse=True)
    return items[:max_items]


def items_md5(items):
    """Content digest of the item set — lang-neutral, order-stable."""
    h = hashlib.md5()
    for i in items:
        h.update(f"{i['link']}|{i['title']}|{i['source']}\n".encode())
    return h.hexdigest()[:12]


# ---------- render ----------

def render_block(items, now_ict, since_hours, cfg, lang, digest):
    stamp = now_ict.strftime("%Y-%m-%d %H:%M")
    feed_names = [n for n, _ in (cfg or {}).get("feeds") or []]
    th = lang == "th"
    lines = [BLOCK_BEGIN,
             f"<!-- market:news-md5:{digest} -->",
             (f"## ข่าวตลาด — ดึงเมื่อ {stamp} น. (ICT)" if th
              else f"## Market news — fetched {stamp} ICT"),
             ""]
    for i in items:
        pub = (i["pub"].astimezone(ICT).strftime("%Y-%m-%d %H:%M") if i["pub"]
               else ("ไม่ทราบเวลา" if th else "unknown time"))
        title = i["title"] if len(i["title"]) <= 140 else i["title"][:137].rstrip() + "…"
        tail = f" — {i['source']} · {('เผยแพร่ ' if th else '')}{pub}"
        lines.append(f"*   **[{title}]({i['link']})**{tail}")
    footer = ((f"รวบรวมอัตโนมัติจาก RSS ข่าวการเงิน · {len(items)} รายการใน "
               f"{since_hours} ชม.ล่าสุด · scripts/ada/market-news-update.py")
              if th else
              (f"Auto-collected from finance RSS feeds · {len(items)} items in "
               f"the last {since_hours}h · scripts/ada/market-news-update.py"))
    if feed_names:
        footer += f" · feeds: {', '.join(feed_names)}"
    lines += ["", f"*{footer}*", BLOCK_END]
    return "\n".join(lines)


def apply_block(body, block):
    """Replace the managed block, else insert before the first '## '
    heading OUTSIDE any managed block (mru.first_heading_pos) so a fresh
    insert can't land inside market:auto / market:research / market:news.
    """
    if BLOCK_RE.search(body or ""):
        return BLOCK_RE.sub(lambda m: block, body, count=1)
    pos = mru.first_heading_pos(body or "")
    if pos >= 0:
        return body[:pos] + block + "\n\n" + body[pos:]
    return (body or "").rstrip() + "\n\n" + block + "\n"


def block_digest(body):
    m = MD5_RE.search(body or "")
    return m.group(1) if m else None


# ---------- MDDB / registry ----------

def list_registry():
    """Automation registry docs keyed '<page>:news'. MDDB down -> {}."""
    try:
        docs = mru._search_all(REGISTRY)
    except Exception as e:
        print(f"warn: automation registry unreachable ({e}) — seed config only",
              file=sys.stderr)
        return {}, False
    out = {}
    for d in docs:
        key = d.get("key") or ""
        if not key.endswith(":news"):
            continue
        try:
            out[key] = json.loads(d.get("contentMd") or "{}")
        except json.JSONDecodeError as e:
            print(f"warn: bad registry doc {d.get('id')}: {e}", file=sys.stderr)
    return out, True


def save_registry_doc(registry_key, cfg):
    body = json.dumps(cfg, ensure_ascii=False, indent=2)
    now = datetime.now(timezone.utc)
    meta = {"kind": ["automation-config"], "bank": ["cms"], "scope": ["tony"],
            "status": ["active"], "source": ["api"],
            "written_by": ["market-news-update"], "subject": [registry_key],
            "attribute": ["automation"], "slug": [registry_key],
            "title": [f"CMS automation: {registry_key}"], "format": ["json"],
            "lang": ["en"], "updated": [now.isoformat(timespec="seconds")],
            "last_verified": [now.date().isoformat()]}
    mru._post("add", {"collection": REGISTRY, "key": registry_key, "lang": "en",
                      "contentMd": body, "meta": meta}, timeout=120)


def get_page_docs(page, lang=None):
    docs = mru._search_all(COLLECTION)
    return [d for d in docs
            if d.get("key") == page
            and (lang is None or (d.get("lang") or "en") == lang)]


def publish(doc, body, now):
    """Preserve existing meta; refresh timestamps + the shared static
    fields only — generated_by/sources/written_by stay owned by
    market-report-update.py (block markers carry per-job ownership, same
    convention as market-research-update.publish_page)."""
    lang = doc.get("lang") or "en"
    meta = {k: (v if isinstance(v, list) else [str(v)])
            for k, v in (doc.get("meta") or {}).items()}
    meta.update({
        "updated": [now.isoformat(timespec="seconds")],
        "last_verified": [now.date().isoformat()],
        "lang": [lang], "kind": ["report"], "attribute": ["report"],
        "report_role": ["rollup"], "domain": ["finance"], "fresh_for": ["1d"],
        "title": ["Market Report" if lang == "en" else "รายงานตลาด"],
    })
    mru._post("add", {"collection": COLLECTION, "key": doc["key"],
                      "lang": lang, "contentMd": body, "meta": meta},
              timeout=120)


# ---------- config / gating ----------

def load_config():
    try:
        return json.load(open(FEEDS_CONFIG))
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as e:
        raise SystemExit(f"error: cannot load feeds config {FEEDS_CONFIG}: {e}")


def seed_entry(config, page):
    entry = config.get(page)
    if isinstance(entry, dict):
        return dict(entry)
    if isinstance(entry, list):
        return {"feeds": entry}
    return {}


def effective_config(page, seed, reg, overrides, feed_urls):
    """Merged switches/knobs for one page — registry wins over seed.
    Feed entries resolve to (name, url) pairs via the news-feeds.json
    registry; bare names, legacy pairs, and {name,url} dicts all work."""
    cfg = {"enabled": True, "interval_min": 0, "run_now": False}
    cfg.update(seed)
    if reg:
        cfg.update(reg)
    if overrides is not None:
        cfg["feeds"] = overrides
    feeds = cfg.get("feeds")
    if not feeds or not isinstance(feeds, list):
        return cfg, False
    cfg["feeds"] = resolve_feeds(feeds, feed_urls)
    if not cfg["feeds"]:
        return cfg, False
    cfg["_feeds_declared"] = canonical_declared(cfg["feeds"], feed_urls)
    return cfg, True


def _gated(cfg, now, force, page):
    """(skip_reason or None). enabled and interval_min gate auto runs;
    run_now and --force bypass interval_min but never 'enabled'."""
    if not cfg.get("enabled", True):
        return "disabled"
    if force or cfg.get("run_now"):
        return None
    interval = _as_int(cfg.get("interval_min") or 0, 0, "interval_min", page)
    last = cfg.get("last_run")
    if interval and last:
        try:
            last_dt = datetime.fromisoformat(last)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            if now < last_dt + timedelta(minutes=interval, seconds=-30):
                return f"interval (last run {last})"
        except ValueError:
            pass
    return None


def update_page(page, cfg, args, now, now_ict, registry_up, require_default):
    registry_key = f"{page}:news"
    why = _gated(cfg, now, args.force, page)
    if why:
        print(f"== {page}: skipped ({why})")
        return 0

    started = time.monotonic()

    def write_state(status, count, error=None):
        if args.dry_run or not registry_up:
            return
        st = dict(cfg)
        # Persist declared feed names (not resolved URL pairs) so the
        # registry doc never freezes URLs — see canonical_declared.
        st["feeds"] = st.pop("_feeds_declared", st.get("feeds"))
        st.update({"run_now": False, "last_run": now.isoformat(timespec="seconds"),
                   "last_status": status, "last_count": count,
                   "last_duration_s": round(time.monotonic() - started, 1)})
        if error:
            st["last_error"] = str(error)[:500]
        else:
            st.pop("last_error", None)
        try:
            save_registry_doc(registry_key, st)
        except Exception as e:
            print(f"  warn: registry write-back failed: {e}", file=sys.stderr)

    try:
        since = _as_int(cfg.get("since_hours") or args.since_hours,
                        args.since_hours, "since_hours", page)
        limit = _as_int(cfg.get("max_items") or args.max_items,
                        args.max_items, "max_items", page)
        items = collect(cfg["feeds"], since, limit,
                        cfg.get("require") or require_default)
        digest = items_md5(items)
        print(f"== {page}: {len(items)} finance items within {since}h "
              f"(md5 {digest})" + (" [run_now]" if cfg.get("run_now") else ""))
        for i in items:
            pub = i["pub"].astimezone(ICT).strftime("%m-%d %H:%M") if i["pub"] else "?"
            print(f"  [{pub}] {i['title'][:90]} ({i['source']})")
    except Exception as e:
        print(f"== {page}: error {e}", file=sys.stderr)
        write_state("error", 0, e)
        return 2

    if not items:
        print("  nothing new — page left untouched")
        write_state("no-items", 0)
        return 0

    docs = get_page_docs(page, args.lang)
    langs = cfg.get("langs")
    if isinstance(langs, list) and langs:
        docs = [d for d in docs if (d.get("lang") or "en") in langs]
    if not docs:
        print(f"  error: no {COLLECTION} docs for key={page} lang={args.lang}",
              file=sys.stderr)
        write_state("error", 0, "page missing")
        return 2

    if args.dry_run:
        for doc in docs:
            lang = doc.get("lang") or "en"
            print(f"\n--- {page} [{lang}] ---")
            print(render_block(items, now_ict, since, cfg, lang, digest))
        return 0

    try:
        for doc in docs:
            body = doc.get("contentMd") or ""
            lang = doc.get("lang") or "en"
            existing = BLOCK_RE.search(body)
            if existing and block_digest(existing.group(0)) == digest:
                print(f"  skip {doc.get('id') or doc.get('key')} — block unchanged")
                continue
            new_body = apply_block(body, render_block(
                items, now_ict, since, cfg, lang, digest))
            if new_body == body:
                print(f"  skip {doc.get('id') or doc.get('key')} — body unchanged")
                continue
            publish(doc, new_body, now)
            print(f"  updated {doc.get('id') or doc.get('key')} "
                  f"({len(new_body) - len(body):+d}c)")
    except Exception as e:
        print(f"== {page}: error {e}", file=sys.stderr)
        write_state("error", 0, e)
        return 2
    write_state("ok", len(items))
    return 0


def parse_feed_override(raw):
    name, _, url = raw.partition("=")
    if not name or not url:
        raise SystemExit(f"error: --feed expects name=url, got '{raw}'")
    return name, url


def main():
    ap = argparse.ArgumentParser(
        description="Fetch finance news RSS and update the CMS market-report news block")
    ap.add_argument("--page", default=PAGE, help="CMS page slug (default market-report)")
    ap.add_argument("--all", action="store_true",
                    help="update every page configured in the feeds file")
    ap.add_argument("--lang", default=None, help="only update this lang variant (default: all)")
    ap.add_argument("--since-hours", type=int, default=48)
    ap.add_argument("--max-items", type=int, default=10)
    ap.add_argument("--feed", action="append", default=[],
                    help="ad-hoc feed as name=url (repeatable; overrides config)")
    ap.add_argument("--config", help="feeds JSON path (default: market-news-feeds.json)")
    ap.add_argument("--force", action="store_true",
                    help="ignore interval_min gating (still honors enabled)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    global FEEDS_CONFIG
    if args.config:
        FEEDS_CONFIG = args.config
    config = load_config()
    feed_urls = load_feed_registry()
    overrides = [parse_feed_override(f) for f in args.feed] or None
    registry, registry_up = list_registry()

    now = datetime.now(timezone.utc)
    now_ict = now.astimezone(ICT)
    if args.all:
        pages = sorted(k for k in config if not k.startswith("_"))
    else:
        pages = [args.page]
    rc = 0
    for page in pages:
        reg_key = f"{page}:news"
        cfg, ok = effective_config(
            page, seed_entry(config, page), registry.get(reg_key), overrides,
            feed_urls)
        if not ok:
            print(f"== {page}: skipped (no feeds configured)")
            continue
        try:
            rc = update_page(page, cfg, args, now, now_ict, registry_up,
                             config.get("_require_default")) or rc
        except SystemExit:
            raise
        except Exception as e:
            print(f"== {page}: error {e}", file=sys.stderr)
            rc = 2
    return rc


if __name__ == "__main__":
    sys.exit(main())
