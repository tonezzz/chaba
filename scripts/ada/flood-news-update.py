#!/usr/bin/env python3
"""Flood-news automation — pull current flood news from RSS feeds and
update the `flood-report` CMS page (ada-cms-pages) with a timestamped
auto-news block.

Implements the RSS-ingestion recommendation from the news-source-assessment
page (replaces the web_search dependency for this page — feeds need no
API key). Stdlib only: no feedparser/requests required on the host.

Each run:
  1. Fetch the configured Google News RSS feeds (Thai + English queries for
     Bang Phli / Samut Prakan / Bangkok flooding).
  2. Keep items published within --since-hours, dedup by normalized title,
     newest first, cap at --max-items.
  3. Rewrite the managed block between <!-- flood-news:auto --> markers in
     each language variant of the target page (inserted before the first
     "##" heading when markers are absent). Existing dated log sections
     below are preserved.
  4. Skip the MDDB write entirely when the item set is unchanged (the
     fetch-stamp is ignored in the comparison) — safe to run on a timer
     without churning revisions.

Usage:
    flood-news-update.py --dry-run            # show block, no write
    flood-news-update.py                      # update flood-report (all langs)
    flood-news-update.py --all                # every page in the feeds config
    flood-news-update.py --page flood-report-nongdon --lang th
    flood-news-update.py --since-hours 96 --max-items 8

Feeds come from flood-news-feeds.json (next to this script): a map of
page slug -> [[name, rss-url], ...]. Override with --config or env
FLOOD_NEWS_FEEDS. --feed name=url can be repeated for ad-hoc runs.

Env:
    MDDB_BASE_URL     default http://100.102.134.91:11027/v1
    FLOOD_NEWS_FEEDS  path to the feeds config
"""
import argparse
import email.utils
import html
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

MDDB = os.environ.get("MDDB_BASE_URL", "http://100.102.134.91:11027/v1").rstrip("/")
COLLECTION = "ada-cms-pages"
REGISTRY = "ada-cms-automation"  # per-page switches/knobs + worker state
BLOCK_BEGIN = "<!-- flood-news:auto -->"
BLOCK_END = "<!-- /flood-news:auto -->"
HUB_BEGIN = "<!-- flood-hub:auto -->"
HUB_END = "<!-- /flood-hub:auto -->"
HUB_STATUS_KEY = "flood-hub-status"  # ada-cms-automation doc written by flood-hub-poll.py (idc01)
HUB_MAX_AGE_H = 36  # Flood Hub forecasts are daily; older than this = stale, drop the block
ICT = timezone(timedelta(hours=7))
FEEDS_CONFIG = os.environ.get(
    "FLOOD_NEWS_FEEDS",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "flood-news-feeds.json"))


def _post(path, payload, timeout=60):
    req = urllib.request.Request(
        f"{MDDB}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def _search_all(collection, page_size=500):
    """Paginated collection scan — a fixed limit silently drops docs once
    the collection outgrows it."""
    docs, offset = [], 0
    while True:
        page = _post("search", {"collection": collection, "query": "",
                                "limit": page_size, "offset": offset})
        docs += page
        if len(page) < page_size:
            return docs
        offset += page_size


def list_registry():
    """Registry docs keyed by page slug. MDDB down -> {} (seed-only mode)."""
    try:
        docs = _search_all(REGISTRY)
    except Exception as e:
        print(f"warn: automation registry unreachable ({e}) — seed config only",
              file=sys.stderr)
        return {}, False
    out = {}
    for d in docs:
        try:
            out[d["key"]] = json.loads(d.get("contentMd") or "{}")
        except (KeyError, json.JSONDecodeError) as e:
            print(f"warn: bad registry doc {d.get('id')}: {e}", file=sys.stderr)
    return out, True


def save_registry_doc(page, cfg):
    body = json.dumps(cfg, ensure_ascii=False, indent=2)
    now = datetime.now(timezone.utc)
    meta = {"kind": ["automation-config"], "bank": ["cms"], "scope": ["tony"],
            "status": ["active"], "source": ["api"],
            "written_by": ["flood-news-update"], "subject": [page],
            "attribute": ["automation"], "slug": [page],
            "title": [f"CMS automation: {page}"], "format": ["json"],
            "lang": ["en"], "updated": [now.isoformat(timespec="seconds")],
            "last_verified": [now.date().isoformat()]}
    _post("add", {"collection": REGISTRY, "key": page, "lang": "en",
                  "contentMd": body, "meta": meta}, timeout=120)


def seed_entry(config, page):
    entry = config.get(page)
    if isinstance(entry, dict):
        return dict(entry)
    if isinstance(entry, list):
        return {"feeds": entry}
    return {}


def normalize_feed_pairs(feeds):
    """Keep only well-formed (name, url) feed entries."""
    out = []
    for f in feeds or []:
        if isinstance(f, (list, tuple)) and len(f) == 2 and all(
                isinstance(x, str) and x for x in f):
            out.append((f[0], f[1]))
        elif isinstance(f, dict) and f.get("name") and f.get("url"):
            out.append((f["name"], f["url"]))
        else:
            print(f"warn: bad feed entry {f!r} — skipped", file=sys.stderr)
    return out


def effective_config(page, seed, reg, overrides):
    """Merged switches/knobs for one page — registry wins over seed.
    Returns (cfg, ok) — ok=False when no feeds resolve."""
    cfg = {"enabled": True, "interval_min": 0, "run_now": False}
    cfg.update(seed)
    if reg:
        cfg.update(reg)
    if overrides is not None:
        cfg["feeds"] = overrides
    feeds = cfg.get("feeds")
    if not feeds or not isinstance(feeds, list):
        return cfg, False
    cfg["feeds"] = normalize_feed_pairs(feeds)
    return cfg, bool(cfg["feeds"])


def fetch_feed(name, url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "chaba-flood-news/1.0"})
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


def render_block(items, now_ict, since_hours, cfg=None):
    stamp = now_ict.strftime("%Y-%m-%d %H:%M")
    feed_names = [n for n, _ in (cfg or {}).get("feeds") or []]
    lines = [BLOCK_BEGIN,
             f"## ข่าวน้ำท่วมอัตโนมัติ — ดึงเมื่อ {stamp} น. (ICT)",
             ""]
    for i in items:
        pub = i["pub"].astimezone(ICT).strftime("%Y-%m-%d %H:%M") if i["pub"] else "ไม่ทราบเวลา"
        title = i["title"] if len(i["title"]) <= 140 else i["title"][:137].rstrip() + "…"
        lines.append(f"*   **[{title}]({i['link']})** — {i['source']} · เผยแพร่ {pub}")
    footer = (f"รวบรวมอัตโนมัติจาก Google News RSS · {len(items)} รายการใน "
              f"{since_hours} ชม.ล่าสุด · สคริปต์ scripts/ada/flood-news-update.py")
    if feed_names:
        footer += f" · feeds: {', '.join(feed_names)}"
    parent = (cfg or {}).get("parent")
    children = (cfg or {}).get("children") or []
    if parent:
        footer += f" · parent: `{parent}`"
    if children:
        footer += " · children: " + ", ".join(f"`{c}`" for c in children)
    lines += ["", f"*{footer}*", BLOCK_END]
    return "\n".join(lines)


BLOCK_RE = re.compile(
    re.escape(BLOCK_BEGIN) + r".*?" + re.escape(BLOCK_END), re.S)
HUB_RE = re.compile(
    re.escape(HUB_BEGIN) + r".*?" + re.escape(HUB_END), re.S)


# --- flood-hub gauge block -------------------------------------------------
# The Google Flood Hub API key is IP-restricted to idc01, so this generator
# never calls the API — it reads the 'flood-hub-status' doc that
# scripts/ada/flood-hub-poll.py publishes on idc01. Pages opt in with
# "hub": true in feeds.json (registry doc can override).

_HUB_SEV_TH = {
    "NO_FLOODING": "ปกติ",
    "UNKNOWN": "ไม่ทราบ",
    "SEVERITY_UNSPECIFIED": "ไม่ทราบ",
    "ABOVE_NORMAL": "เฝ้าระวัง",
    "SEVERE": "วิกฤต",
    "EXTREME": "วิกฤตสูงสุด",
}
_HUB_SEV_RANK = {"ABOVE_NORMAL": 1, "SEVERE": 2, "EXTREME": 3}


def get_hub_status(now=None):
    """Parsed flood-hub-status doc, or None when missing/stale/unreachable."""
    try:
        doc = _post("get", {"collection": REGISTRY, "key": HUB_STATUS_KEY,
                            "lang": "en"}, timeout=30)
    except Exception as e:
        print(f"warn: flood-hub-status doc unreachable ({e})", file=sys.stderr)
        return None
    if not isinstance(doc, dict):
        return None
    try:
        status = json.loads(doc.get("contentMd") or "{}")
    except json.JSONDecodeError:
        return None
    gen = status.get("generated_at")
    if gen:
        try:
            gen_dt = datetime.fromisoformat(gen)
            if gen_dt.tzinfo is None:
                gen_dt = gen_dt.replace(tzinfo=timezone.utc)
            if now and now - gen_dt > timedelta(hours=HUB_MAX_AGE_H):
                print(f"warn: flood-hub-status stale ({gen}) — block skipped",
                      file=sys.stderr)
                return None
        except ValueError:
            pass
    return status


def render_hub_block(status, now_ict):
    """Thai summary block from the poll doc. None-safe: caller checks."""
    stamp = now_ict.strftime("%Y-%m-%d %H:%M")
    lines = [HUB_BEGIN,
             f"## Google Flood Hub — อัปเดต {stamp} น. (ICT)",
             ""]
    areas = status.get("areas") or {}
    alertable = status.get("alertable") or []
    if not alertable:
        lines.append("*   ไม่พบเกจที่มีสถานะเฝ้าระวังขึ้นไปในพื้นที่ที่เฝ้าระวัง")
    else:
        for rec in alertable[:10]:
            sev = rec.get("severity", "?")
            label = (rec.get("siteName") or rec.get("river")
                     or rec.get("gaugeId", "?"))
            area_names = ", ".join(
                (areas.get(a) or {}).get("label", a)
                for a in rec.get("areas") or [])
            trend = rec.get("trend") or ""
            lines.append(
                f"*   **{_HUB_SEV_TH.get(sev, sev)}** — {label}"
                + (f" ({area_names})" if area_names else "")
                + (f" · แนวโน้ม {trend}" if trend else ""))
        if len(alertable) > 10:
            lines.append(f"*   … และอีก {len(alertable) - 10} เกจ")
    gen = status.get("generated_at", "")
    lines += ["",
              f"*ข้อมูล Google Flood Hub (CC BY 4.0) · ผลสำรวจเมื่อ {gen} · "
              f"สคริปต์ scripts/ada/flood-hub-poll.py บน idc01*",
              HUB_END]
    return "\n".join(lines)


def _hub_lines(block):
    """Alertable-gauge bullets only — header stamp and footer timestamp
    excluded so an unchanged status doesn't churn page revisions."""
    return [l for l in block.splitlines()
            if l.startswith("*   **") or l.startswith("*   …")
            or "ไม่พบเกจ" in l]


def apply_hub_block(body, block):
    """Replace the managed hub block. Insert after the flood-news block
    when present, else before the first ## heading, else append."""
    if HUB_RE.search(body):
        return HUB_RE.sub(lambda m: block, body, count=1)
    m = BLOCK_RE.search(body)
    if m:
        return body[:m.end()] + "\n\n" + block + body[m.end():]
    m = re.search(r"^## ", body, re.M)
    if m:
        return body[:m.start()] + block + "\n\n" + body[m.start():]
    return body.rstrip() + "\n\n" + block + "\n"


def strip_hub_block(body):
    """Remove the hub block entirely (used when the status doc is gone)."""
    if not HUB_RE.search(body):
        return body
    return HUB_RE.sub("", body, count=1).replace("\n\n\n", "\n\n").strip() + "\n"


def _item_lines(block):
    """Item bullets only — the header fetch-stamp is excluded so an
    unchanged item set is treated as no-change even when run later."""
    return [l for l in block.splitlines() if l.lstrip().startswith("*")]


# Matches both **อัปเดตล่าสุด:** ... and **อัปเดตล่าสุด: <text>** styles.
UPDATED_RE = re.compile(r"^\*\*(อัปเดตล่าสุด|Updated)\s*:?.*$", re.M)


def apply_block(body, block, now_ict):
    """Replace the managed block, or insert it before the first ## heading.
    Also refresh the **อัปเดตล่าสุด:** line when present."""
    new = UPDATED_RE.sub(f"**อัปเดตล่าสุด:** {now_ict.strftime('%Y-%m-%d %H:%M')}", body, count=1)
    if BLOCK_RE.search(new):
        return BLOCK_RE.sub(lambda m: block, new, count=1)
    m = re.search(r"^## ", new, re.M)
    if m:
        return new[:m.start()] + block + "\n\n" + new[m.start():]
    return new.rstrip() + "\n\n" + block + "\n"


def get_page(key, lang):
    docs = _search_all(COLLECTION)
    return [d for d in docs if d.get("key") == key and (lang is None or d.get("lang") == lang)]


def publish(doc, body, now, cfg):
    meta = {k: (v if isinstance(v, list) else [str(v)])
            for k, v in (doc.get("meta") or {}).items()}
    meta["updated"] = [now.isoformat(timespec="seconds")]
    meta["last_verified"] = [now.date().isoformat()]
    meta["lang"] = [doc.get("lang") or "en"]
    # Provenance per ssot.apps.cms-reports.yml — replayable recipe + lineage.
    meta["generated_by"] = [f"flood-news-update.py --page {doc['key']}"]
    meta["sources"] = [n for n, _ in cfg.get("feeds") or []]
    meta["report_role"] = ["rollup" if cfg.get("children") else "leaf"]
    if cfg.get("parent"):
        meta["parent"] = [cfg["parent"]]
    else:
        meta.pop("parent", None)
    if cfg.get("children"):
        meta["children"] = list(cfg["children"])
    else:
        meta.pop("children", None)
    payload = {"collection": COLLECTION, "key": doc["key"],
               "lang": doc.get("lang") or "en", "contentMd": body, "meta": meta}
    req = urllib.request.Request(
        f"{MDDB}/add",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=120)


def load_config():
    try:
        return json.load(open(FEEDS_CONFIG))
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as e:
        raise SystemExit(f"error: cannot load feeds config {FEEDS_CONFIG}: {e}")


def _as_int(v, default, name, page=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        print(f"warn: {page + ': ' if page else ''}bad {name}={v!r} — using {default}",
              file=sys.stderr)
        return default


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
            # 30s early tolerance — the hourly timer can fire a second
            # before last_run+interval, which would otherwise skip the run
            # and idle a whole extra cycle.
            if now < last_dt + timedelta(minutes=interval, seconds=-30):
                return f"interval (last run {last})"
        except ValueError:
            pass
    return None


def update_page(page, cfg, args, now, now_ict, registry_up, require_default):
    why = _gated(cfg, now, args.force, page)
    if why:
        print(f"== {page}: skipped ({why})")
        return 0

    started = time.monotonic()

    def write_state(status, count, error=None):
        if args.dry_run or not registry_up:
            return
        st = dict(cfg)
        st.update({"run_now": False, "last_run": now.isoformat(timespec="seconds"),
                   "last_status": status, "last_count": count,
                   "last_duration_s": round(time.monotonic() - started, 1)})
        if error:
            st["last_error"] = str(error)[:500]
        else:
            st.pop("last_error", None)
        try:
            save_registry_doc(page, st)
        except Exception as e:
            print(f"  warn: registry write-back failed: {e}", file=sys.stderr)

    try:
        since = _as_int(cfg.get("since_hours") or args.since_hours,
                        args.since_hours, "since_hours", page)
        limit = _as_int(cfg.get("max_items") or args.max_items,
                        args.max_items, "max_items", page)
        items = collect(cfg["feeds"], since, limit,
                        cfg.get("require") or require_default)
        print(f"== {page}: {len(items)} flood items within {since}h"
              + (" [run_now]" if cfg.get("run_now") else ""))
        for i in items:
            pub = i["pub"].astimezone(ICT).strftime("%m-%d %H:%M") if i["pub"] else "?"
            print(f"  [{pub}] {i['title'][:90]} ({i['source']})")
    except Exception as e:
        print(f"== {page}: error {e}", file=sys.stderr)
        write_state("error", 0, e)
        return 2

    hub_status = get_hub_status(now) if cfg.get("hub") else None
    hub_block = render_hub_block(hub_status, now_ict) if hub_status else None
    hub_strip = bool(cfg.get("hub")) and hub_status is None

    if not items and not hub_block and not hub_strip:
        print("  nothing new — page left untouched")
        write_state("no-items", 0)
        return 0

    if items:
        block = render_block(items, now_ict, since, cfg)
    if args.dry_run:
        if items:
            print("\n" + block + "\n")
        if hub_block:
            print("\n" + hub_block + "\n")
        elif hub_strip:
            print("  hub: enabled but no fresh status doc — block would be stripped")
        return 0

    docs = get_page(page, args.lang)
    langs = cfg.get("langs")
    if isinstance(langs, list) and langs:
        docs = [d for d in docs if (d.get("lang") or "en") in langs]
    if not docs:
        print(f"  error: no {COLLECTION} docs for key={page} lang={args.lang}", file=sys.stderr)
        write_state("error", 0, "page missing")
        return 2
    try:
        for doc in docs:
            body = doc.get("contentMd") or ""
            new_body = body
            if items:
                existing = BLOCK_RE.search(new_body)
                if not (existing
                        and _item_lines(existing.group(0)) == _item_lines(block)):
                    new_body = apply_block(new_body, block, now_ict)
            if hub_block:
                existing = HUB_RE.search(new_body)
                if not (existing
                        and _hub_lines(existing.group(0)) == _hub_lines(hub_block)):
                    new_body = apply_hub_block(new_body, hub_block)
            elif hub_strip:
                new_body = strip_hub_block(new_body)
            if new_body == body:
                print(f"  skip {doc['id']} — blocks unchanged")
                continue
            publish(doc, new_body, now, cfg)
            print(f"  updated {doc['id']} ({len(new_body) - len(body):+d}c)")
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
    ap = argparse.ArgumentParser(description="Fetch flood news RSS and update CMS flood pages")
    ap.add_argument("--page", default="flood-report", help="CMS page slug (default flood-report)")
    ap.add_argument("--all", action="store_true",
                    help="update every page configured in the feeds file")
    ap.add_argument("--lang", default=None, help="only update this lang variant (default: all)")
    ap.add_argument("--since-hours", type=int, default=72)
    ap.add_argument("--max-items", type=int, default=6)
    ap.add_argument("--feed", action="append", default=[],
                    help="ad-hoc feed as name=url (repeatable; overrides config)")
    ap.add_argument("--config", help="feeds JSON path (default: flood-news-feeds.json)")
    ap.add_argument("--force", action="store_true",
                    help="ignore interval_min gating (still honors enabled)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    global FEEDS_CONFIG
    if args.config:
        FEEDS_CONFIG = args.config
    config = load_config()
    overrides = [parse_feed_override(f) for f in args.feed] or None
    registry, registry_up = list_registry()

    now = datetime.now(timezone.utc)
    now_ict = now.astimezone(ICT)
    if args.all:
        pages = sorted({k for k in config if not k.startswith("_")} | set(registry))
    else:
        pages = [args.page]
    rc = 0
    for page in pages:
        cfg, ok = effective_config(
            page, seed_entry(config, page), registry.get(page), overrides)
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
