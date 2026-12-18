#!/usr/bin/env python3
"""wiki-market-news-digest.py — daily curated market-news digest -> wiki.

Card wiki-market-news-digest (OPS-2332). Compiles the day's finance
items — the market RSS feeds named in market-news-feeds.json (URLs
resolved against the canonical registry news-feeds.json, the same
registry market-news-update.py uses) plus WP news CPT items in the
finance/gold/markets categories — dedups across both pools, sections
per market desk, and publishes ONE canonical PublicationEvent via
board-api POST /publish (kind=news, visibility=public,
confidence=verified, idempotency_key=news-digest-YYYY-MM-DD).
MediaWikiSink writes the leaf News/Desks/Markets/<YYYY-MM-DD>; the job
then refreshes the desk rollup News/Desks/Markets via POST /wiki/page.

Curated, not a firehose (docs/ssot/apps/ssot.mediawiki-news.yml): top
--max-items items with per-item source links carried as event evidence.
Standard forbids unverified RSS mirroring — every line links its source.

Run by the wiki-market-news-digest timer on idc03 (daily 07:30 ICT —
after wp-news-fetch :00 has landed the day's CPT items, clear of the
market-report-update 06:45 and market-research-ingest 14:45 windows).

Usage:
    wiki-market-news-digest.py --dry-run     # compile + render, no writes
    wiki-market-news-digest.py               # publish leaf + rollup
    wiki-market-news-digest.py --hours 24 --max-items 10

Env:
    BOARD_API        board-api base (default http://127.0.0.1:8787 —
                     loopback on idc03; tailnet URL elsewhere)
    WP_BOARDS_ENV    path to wp-boards.env (parsed, never sourced)
    WIKI_API_URL     public api.php for the desk-leaf enumeration
                     (default https://wiki.h3.gizmo-thailand.com/api.php)
    MARKET_NEWS_FEEDS / NEWS_FEEDS  registry overrides (same as
                     market-news-update.py)
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load_mod(name, fname):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mnu = _load_mod("market_news_update", "market-news-update.py")
nf = _load_mod("news_fetch", "news-fetch.py")

BOARD_API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
WIKI_API = os.environ.get(
    "WIKI_API_URL", "https://wiki.h3.gizmo-thailand.com/api.php")
DESK = "Markets"
DESK_ROOT = "News/Desks/Markets"
STATE = os.environ.get(
    "WIKI_DIGEST_STATE",
    os.path.expanduser("~/.local/state/wiki-market-news-digest.json"))

# feed name -> desk section (branches per ssot.mediawiki-news.yml
# markets_desk). WP items carry meta.source_feed so they land in the
# same sections; finance items with no fin-* feed fall to Macro.
SECTIONS = [
    ("Gold", {"gn-fin-gold-en"}),
    ("FX-THB", {"gn-fin-thb-en"}),
    ("SET", {"gn-fin-set-en"}),
    ("Oil", {"gn-fin-oil-en"}),
    ("Macro", {"gn-fin-dollar-en", "gn-fin-th-th", "kaohoon-finance"}),
]
FEED_SECTION = {f: s for s, feeds in SECTIONS for f in feeds}
WP_CATEGORIES = ["finance", "gold", "markets"]

ICT = timezone(timedelta(hours=7))


def _post_json(url, payload, timeout=60):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{url} -> {e.code}: {e.read()[:500].decode('utf-8','replace')}")


def market_feed_names():
    """Feed names declared across every page in market-news-feeds.json
    (the page->feed-name map; URLs resolve via news-feeds.json)."""
    cfg = mnu.load_config()
    names = []
    for entry in cfg.values():
        if isinstance(entry, dict):
            for f in entry.get("feeds") or []:
                name = f if isinstance(f, str) else (
                    f.get("name") if isinstance(f, dict) else None)
                if name and name not in names:
                    names.append(name)
    return cfg, names


def collect_rss(since_hours, pool_size):
    """Items from every market feed, deduped by mnu.dedup_key and capped
    at pool_size — same window/require rules as the CMS market:news
    block. Each item keeps its feed name for section mapping (mnu.collect
    aggregates feeds and would drop that provenance)."""
    cfg, feed_names = market_feed_names()
    urls = mnu.load_feed_registry()
    feeds = mnu.resolve_feeds(feed_names, urls)
    if not feeds:
        print("warn: no market feeds resolved", file=sys.stderr)
        return []
    require = cfg.get("_require_default")
    req_re = re.compile(require, re.I) if require else None
    cutoff = datetime.now(timezone.utc) - timedelta(hours=since_hours)
    min_dt = datetime.min.replace(tzinfo=timezone.utc)
    seen = {}
    for name, url in feeds:
        for item in mnu.fetch_feed(name, url):
            if item["pub"] and item["pub"] < cutoff:
                continue
            if req_re and not req_re.search(item["title"] + " " + item["desc"]):
                continue
            item["feed"] = name
            item["via"] = "rss"
            key = mnu.dedup_key(item["title"]) or item["link"]
            prev = seen.get(key)
            if prev is None or (item["pub"] or min_dt) > (prev["pub"] or min_dt):
                seen[key] = item
    items = sorted(seen.values(),
                   key=lambda i: i["pub"] or min_dt, reverse=True)
    return items[:pool_size]


def _wp_category_ids(wp):
    ids = []
    for slug in WP_CATEGORIES:
        try:
            rows = wp.api(f"/wp/v2/categories&slug={slug}")
            if rows:
                ids.append(rows[0]["id"])
        except Exception as e:
            print(f"warn: category {slug!r} lookup failed: {e}",
                  file=sys.stderr)
    return ids


def collect_wp(wp, since_hours):
    """WP news CPT items in the finance desk categories, last
    since_hours — the curated pool news-fetch.py already imported."""
    cat_ids = _wp_category_ids(wp)
    if not cat_ids:
        return []
    after = (datetime.now(timezone.utc)
             - timedelta(hours=since_hours)).isoformat(timespec="seconds")
    try:
        posts = wp.api(
            f"/wp/v2/news&after={after}&categories={','.join(map(str, cat_ids))}"
            f"&per_page=100&orderby=date&order=desc")
    except Exception as e:
        print(f"warn: WP news query failed: {e}", file=sys.stderr)
        return []
    out = []
    for p in posts if isinstance(posts, list) else []:
        if str(p.get("slug") or "").startswith("d-"):
            continue  # news-digest.py synthesis parents, not source items
        meta = p.get("meta") or {}
        title = nf.strip_html((p.get("title") or {}).get("rendered", ""))
        link = str(meta.get("source_url") or "").strip() or p.get("link") or ""
        if not title or not link:
            continue
        raw = str(p.get("date_gmt") or p.get("date") or "")
        try:
            pub = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
        except ValueError:
            pub = None
        out.append({
            "title": title, "link": link, "pub": pub,
            "source": meta.get("source_feed") or "wp-news",
            "desc": nf.strip_html(
                (p.get("excerpt") or {}).get("rendered", "")),
            "feed": meta.get("source_feed") or "",
            "via": "wp",
        })
    return out


def section_of(item):
    # RSS items carry feed=<registry name>; WP items carry
    # feed=meta.source_feed — both are news-feeds.json names.
    return FEED_SECTION.get(item.get("feed") or "") or "Macro"


def merge_pools(rss_items, wp_items):
    """Dedupe by source link (WP meta.source_url == RSS link), prefer
    the WP row (it carries feed provenance), then section + cap."""
    by_link = {}
    for it in rss_items:
        by_link.setdefault(it["link"], it)
    for it in wp_items:
        prev = by_link.get(it["link"])
        if prev is None or prev.get("via") == "rss":
            by_link[it["link"]] = it
    return list(by_link.values())


def select_items(items, max_items):
    """Per-section sections; newest item per section always kept, then
    remaining slots by global recency up to max_items."""
    sections = {}
    for it in items:
        sections.setdefault(section_of(it), []).append(it)
    for lst in sections.values():
        lst.sort(key=lambda i: i.get("pub") or datetime.min.replace(
            tzinfo=timezone.utc), reverse=True)
    picked = []
    seen = set()
    for name, _ in SECTIONS:
        lst = sections.get(name) or []
        if lst:
            it = lst[0]
            picked.append((name, it))
            seen.add(it["link"])
    rest = sorted(
        (it for lst in sections.values() for it in lst
         if it["link"] not in seen),
        key=lambda i: i.get("pub") or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True)
    for it in rest:
        if len(picked) >= max_items:
            break
        picked.append((section_of(it), it))
        seen.add(it["link"])
    # stable section order for rendering
    order = {name: i for i, (name, _) in enumerate(SECTIONS)}
    picked.sort(key=lambda p: (order.get(p[0], 99),
                               -(p[1].get("pub") or datetime.min.replace(
                                   tzinfo=timezone.utc)).timestamp()))
    return picked


def _esc(s):
    return (str(s or "").replace("[", "(").replace("]", ")")
            .replace("|", "/").replace("\n", " ").strip())


def render_body(picked, date_s, since_hours):
    lines = [
        f"Curated daily digest of finance and market news — compiled "
        f"{date_s} (ICT) from public RSS feeds and the WP news desk "
        f"(last {since_hours}h). Top {len(picked)} items, each linking "
        f"its source; this is a selection, not a full feed mirror.",
        ""]
    cur = None
    for section, it in picked:
        if section != cur:
            cur = section
            lines += [f"=== {section} ===", ""]
        pub = ""
        if it.get("pub"):
            pub = it["pub"].astimezone(ICT).strftime("%Y-%m-%d %H:%M ICT")
        tail = f" — {it.get('source') or 'source'}"
        if pub:
            tail += f" · {pub}"
        lines.append(f"* [{_esc(it['link'])} {_esc(it['title'])}]{tail}")
    lines += ["", "----",
              "*Compiled by scripts/ada/wiki-market-news-digest.py "
              f"(job wiki-market-news-digest) · desk rollup: "
              f"[[{DESK_ROOT}]]*"]
    return "\n".join(lines)


def desk_leaves():
    """Existing News/Desks/Markets/* leaf titles — the public api.php
    allpages listing needs no credentials (read surface)."""
    try:
        q = urllib.parse.urlencode({
            "action": "query", "list": "allpages",
            "apprefix": DESK_ROOT + "/", "apnamespace": "0",
            "aplimit": "500", "format": "json"})
        d = json.loads(urllib.request.urlopen(
            WIKI_API + "?" + q, timeout=30).read())
        return [p["title"] for p in
                (d.get("query", {}).get("allpages") or [])]
    except Exception as e:
        print(f"warn: desk leaf enumeration failed: {e}", file=sys.stderr)
        return []


def render_desk_index(leaves):
    lines = [
        "= Markets =",
        "",
        "Editorial desk for finance and market news — the Markets lens "
        "of DevNest News. Daily curated digests land at "
        "News/Desks/Markets/<date>; each leaf links its sources. "
        "Geography stays on the story (Thailand, world) — this desk is "
        "the editorial view, not a place.",
        ""]
    for title in sorted(leaves, reverse=True)[:60]:
        leaf = title.rsplit("/", 1)[-1]
        lines.append(f"* [[{title}|{leaf}]]")
    lines += ["", "[[Category:News]]", "[[Category:News/Desks/Markets]]"]
    return "\n".join(lines)


def publish_desk_index(board_api, leaf_title):
    leaves = desk_leaves()
    if leaf_title and leaf_title not in leaves:
        leaves.append(leaf_title)
    if not leaves:
        print("warn: no desk leaves — skipping rollup", file=sys.stderr)
        return None
    wikitext = render_desk_index(leaves)
    try:
        r = _post_json(board_api + "/wiki/page", {
            "title": DESK_ROOT, "wikitext": wikitext, "from": "wiki-market-news-digest",
            "summary": "Markets desk rollup (wiki-market-news-digest)",
            # OPS-2450: door-side readback markers — a stored revision
            # missing these fails the write loudly.
            "markers": ["= Markets =", "Category:News/Desks/Markets"]})
        print(f"desk rollup {DESK_ROOT}: {r.get('message')}")
        return r
    except Exception as e:
        print(f"warn: desk rollup write failed: {e}", file=sys.stderr)
        return None


def main():
    ap = argparse.ArgumentParser(
        description="Compile the daily market-news digest and publish "
                    "it to the wiki News/Desks/Markets desk")
    ap.add_argument("--hours", type=float, default=24,
                    help="lookback window for source items")
    ap.add_argument("--max-items", type=int, default=10,
                    help="cap on digest line items")
    ap.add_argument("--pool", type=int, default=40,
                    help="pre-section candidate pool size")
    ap.add_argument("--board-api", default=BOARD_API)
    ap.add_argument("--no-wp", action="store_true",
                    help="RSS feeds only (skip the WP news CPT pool)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    today = datetime.now(ICT).date().isoformat()
    leaf_title = f"{DESK_ROOT}/{today}"

    rss_items = collect_rss(args.hours, args.pool)
    wp_items = []
    if not args.no_wp:
        try:
            env = nf.load_wp_env(nf.ENV_PATH)
            wp = nf.WP(env["WP_SITE_URL"], env["WP_APP_USER"],
                       env["WP_APP_PASSWORD"])
            wp_items = collect_wp(wp, args.hours)
        except Exception as e:
            print(f"warn: WP pool unavailable ({e}) — RSS only",
                  file=sys.stderr)
    print(f"pool: {len(rss_items)} rss + {len(wp_items)} wp items "
          f"(last {args.hours}h)")

    picked = select_items(merge_pools(rss_items, wp_items), args.max_items)
    if not picked:
        print("no items in window — nothing published")
        return 0
    sections = sorted({s for s, _ in picked})
    print(f"digest: {len(picked)} items across {', '.join(sections)}")
    for s, it in picked:
        pub = it["pub"].astimezone(ICT).strftime("%m-%d %H:%M") \
            if it.get("pub") else "?"
        print(f"  [{s}] {pub} {it['title'][:80]} ({it.get('source')})")

    body = render_body(picked, today, args.hours)
    evidence = [it["link"] for _, it in picked][:20]
    pubs = [it["pub"] for _, it in picked if it.get("pub")]
    latest = max(pubs).isoformat(timespec="seconds") if pubs else ""
    event = {
        "kind": "news",
        "from": "wiki-market-news-digest",
        "title": f"Markets digest — {today}",
        "body": body,
        "source": "market-news-digest",
        "confidence": "verified",
        "visibility": "public",
        "evidence": evidence,
        "occurred_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "idempotency_key": f"news-digest-{today}",
        "sinks": ["wiki", "json"],
        "meta": {
            "wiki_title": leaf_title,
            "summary": (f"Market news digest {today}: {len(picked)} items "
                        f"({', '.join(sections[:3])}).")[:80],
            "desk": DESK,
            "geo_scope": "world",
            "topic": "markets",
            "parent": DESK_ROOT,
            "source_name": "market-news-digest",
            "source_published_at": latest,
            "published_at": today,
            "generated_by": "wiki-market-news-digest.py",
        },
    }
    if args.dry_run:
        print("\n--- event (dry-run) ---")
        print(json.dumps({k: v for k, v in event.items() if k != "body"},
                         indent=2, ensure_ascii=False))
        print("\n--- wikitext body ---\n" + body)
        return 0

    r = _post_json(args.board_api + "/publish", event)
    print("publish:", json.dumps(r, ensure_ascii=False)[:800])
    receipts = r.get("receipts") or {}
    wiki = receipts.get("wiki") or {}
    if wiki.get("status") != "delivered":
        print(f"error: wiki sink not delivered: {wiki}", file=sys.stderr)
        return 2
    print(f"leaf: {wiki.get('ref')} pageid={wiki.get('pageid')} "
          f"revid={wiki.get('revid')} action={wiki.get('action')}")

    publish_desk_index(args.board_api, leaf_title)
    _save_state(today, leaf_title)
    return 0


def _save_state(today, leaf_title):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        st = {}
        try:
            st = json.load(open(STATE))
        except (OSError, ValueError):
            pass
        leaves = st.get("leaves") or []
        if leaf_title not in leaves:
            leaves.append(leaf_title)
        st["leaves"] = leaves[-120:]
        st["last_run"] = {"date": today, "leaf": leaf_title,
                          "at": datetime.now(timezone.utc).isoformat(
                              timespec="seconds")}
        tmp = STATE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(st, f, indent=2)
        os.replace(tmp, STATE)
    except OSError as e:
        print(f"warn: state write failed: {e}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
