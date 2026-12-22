#!/usr/bin/env python3
"""news-feed-health.py — feed-health + source-diversity report.

Card news-feed-health-monitor. Nothing else watches whether the news
feeds actually return items — a dead feed dies silently and sentiment
quality decays invisibly. Two surfaces, one run:

1. FEED LIVENESS — for every feed in scripts/ada/news-feeds.json and
   every lab Google-News query in the gold lab's news_sentiment.py
   ASSETS, count RSS items published in the trailing --window-days
   (default 7). Per feed we report raw in-window items and "usable"
   items (post-`require` filter — what the pipeline actually
   consumes). Flags:
     - fetch-error: the feed URL failed/timed out (always flags)
     - low-yield:   usable items < floor. Active feeds default to
                    --floor (3); a feed may override with
                    "min_weekly" (0 disables) in news-feeds.json or in
                    the lab feed dict.
     - empty-feed:  feed parsed but returned 0 items TOTAL — a dead
                    query. Event-driven feeds ("event_driven": true,
                    the gn-flood-* set) skip the count floor because
                    zero recent items is normal in dry season; they
                    flag on fetch-error/empty-feed, or on a zero
                    streak when the feed sets "zero_flag_checks": N.

2. SOURCE DIVERSITY — per lab asset (xau/thb/set), from
   experiments/gold-thb-usd-causality/data/news_headlines_*.jsonl
   records dated inside the window: item count, distinct sources,
   top-1/top-3 source share, social-source share. Flags an asset
   when one source dominates (top1 >= 50% or <= 2 distinct sources
   with n >= 10) — relevance decay, not outage.

Output is a compact digest comment on the monitor card via board-api
/comment — a digest surface, NOT a new alert channel — plus the full
report on stdout (journald). Consecutive-zero streaks persist in
$NEWS_FEED_HEALTH_STATE (default ~/.local/state/news-feed-health/
state.json) so "zero for N checks" survives across weekly runs.

Usage:
    news-feed-health.py --dry-run     # report only, no card post
    news-feed-health.py               # report + card comment
    news-feed-health.py --feeds-json test.json --no-lab --no-jsonl

Env:
    BOARD_API               board-api base (default idc03 tailscale :10000)
    NEWS_FEED_HEALTH_CARD   card id for the digest comment
                            (default news-feed-health-monitor; empty disables)
    LAB_NEWS_DATA_DIR       override the lab JSONL data dir
    NEWS_FEED_HEALTH_STATE  override the streak state file
    NEWS_FEED_HEALTH_LAB    override the lab script path
"""
import argparse
import email.utils
import html
import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2] if len(HERE.parents) > 2 else HERE.parent
FEEDS_JSON = HERE.parent / "news-feeds.json"
LAB_SCRIPT = REPO / "experiments/gold-thb-usd-causality/news_sentiment.py"
LAB_DATA = Path(os.environ.get(
    "LAB_NEWS_DATA_DIR",
    REPO / "experiments/gold-thb-usd-causality/data"))
STATE_PATH = Path(os.environ.get(
    "NEWS_FEED_HEALTH_STATE",
    os.path.expanduser("~/.local/state/news-feed-health/state.json")))
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = os.environ.get("NEWS_FEED_HEALTH_CARD", "news-feed-health-monitor")
FETCH_TIMEOUT = 30
RETRY_BACKOFF = (6, 20)          # seconds between fetch retries
GN_MIN_INTERVAL = 0.8           # politeness delay for news.google.com
SOCIAL_SOURCES = {
    "facebook", "youtube", "tiktok", "instagram", "twitter", "x",
    "reddit", "threads", "pinterest", "telegram", "snapchat", "linkedin",
}
TAG_RE = re.compile(r"<[^>]+>")


def log(msg):
    print(msg, flush=True)


def _norm_title(title):
    return re.sub(r"\W+", " ", (title or "").lower())[:80]


# ---------------------------------------------------------------- fetching

_last_hit = {}  # host -> monotonic ts of last request (politeness)


def _throttle(url):
    host = urllib.parse.urlparse(url).netloc
    gap = GN_MIN_INTERVAL if "news.google.com" in host else 0.25
    last = _last_hit.get(host)
    if last is not None:
        wait = gap - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
    _last_hit[host] = time.monotonic()


def _get(url, timeout=FETCH_TIMEOUT):
    """GET with retry on transient errors (429/5xx/timeout). Returns
    bytes or raises the last error."""
    last_err = None
    for attempt in range(len(RETRY_BACKOFF) + 1):
        _throttle(url)
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "chaba-news-feed-health/1.0"})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code not in (408, 425, 429, 500, 502, 503, 504):
                raise
        except Exception as e:  # URLError, timeout, ssl — retryable
            last_err = e
        if attempt < len(RETRY_BACKOFF):
            time.sleep(RETRY_BACKOFF[attempt])
    raise last_err


def _parse_pub(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _strip(s):
    return re.sub(r"\s+", " ", html.unescape(TAG_RE.sub(" ", s or ""))).strip()


def fetch_items(url):
    """RSS/Atom -> (items, error). items: {title, link, pub, desc,
    source}; pub is a tz-aware datetime or None."""
    try:
        data = _get(url)
    except Exception as e:
        return [], str(e)[:160]
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        return [], f"parse: {e}"[:160]
    items = []
    for it in root.iter("item"):  # RSS
        src = it.find("source")
        items.append({
            "title": html.unescape((it.findtext("title") or "").strip()),
            "link": (it.findtext("link") or "").strip(),
            "pub": _parse_pub(it.findtext("pubDate")
                              or it.findtext("dc:date")),
            "desc": _strip(it.findtext("description")),
            "source": (src.text or "").strip() if src is not None else "",
        })
    ns = "{http://www.w3.org/2005/Atom}"
    for it in root.iter(f"{ns}entry"):  # Atom
        link = ""
        for l in it.findall(f"{ns}link"):
            if l.get("rel", "alternate") == "alternate" and l.get("href"):
                link = l["href"]
                break
        raw = (it.findtext(f"{ns}published")
               or it.findtext(f"{ns}updated") or "").strip()
        try:
            pub = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
        except ValueError:
            pub = None
        items.append({
            "title": html.unescape((it.findtext(f"{ns}title") or "").strip()),
            "link": link, "pub": pub,
            "desc": _strip(it.findtext(f"{ns}summary")
                           or it.findtext(f"{ns}content")),
            "source": "",
        })
    return items, None


# ---------------------------------------------------------------- registry feeds

def load_registry_feeds(path):
    try:
        cfg = json.load(open(path))
    except (OSError, json.JSONDecodeError) as e:
        raise SystemExit(f"error: cannot load feeds config {path}: {e}")
    return [f for f in cfg.get("feeds") or []
            if isinstance(f, dict) and f.get("name") and f.get("url")]


def check_registry_feed(f, cutoff, default_floor):
    """One news-feeds.json entry -> stats dict."""
    name = f["name"]
    rx = None
    if f.get("require"):
        try:
            rx = re.compile(f["require"], re.I)
        except re.error as e:
            return {"key": f"wp:{name}", "group": "registry", "name": name,
                    "url": f["url"], "total": 0, "n_window": 0,
                    "usable": 0, "err": f"bad require regex: {e}",
                    "event": bool(f.get("event_driven")), "floor": None,
                    "zero_flag": 0, "no_empty_check": False}
    items, err = fetch_items(f["url"])
    n_window = n_usable = 0
    for it in items:
        # pub-less items count as in-window (they are in the live
        # snapshot the feed is currently serving).
        if it["pub"] and it["pub"].astimezone(timezone.utc) < cutoff:
            continue
        n_window += 1
        if rx is None or rx.search(f"{it['title']} {it['desc']}"):
            n_usable += 1
    return {
        "key": f"wp:{name}", "group": "registry", "name": name,
        "url": f["url"], "total": len(items), "n_window": n_window,
        "usable": n_usable, "err": err,
        "event": bool(f.get("event_driven")),
        # event feeds skip the count floor unless min_weekly is set
        # explicitly; min_weekly: 0 disables the floor for any feed.
        "floor": (f["min_weekly"] if "min_weekly" in f
                  else (None if f.get("event_driven") else default_floor)),
        "zero_flag": f.get("zero_flag_checks") or 0,
    }


# ---------------------------------------------------------------- lab feeds

def load_lab_module(path):
    spec = importlib.util.spec_from_file_location("news_sentiment_lab", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def check_lab_feeds(ns, window_hours, default_floor):
    """One entry per (asset, feed) in the lab ASSETS config. Counts come
    from ns.fetch_feed at the full window — its require_any /
    require_re / drop_title_re gates already produce the usable set."""
    out = []
    for asset in sorted(ns.ASSETS):
        cfg = ns.ASSETS[asset]
        for i, feed in enumerate(cfg.get("feeds") or []):
            label = f"{asset}/{feed.get('lang', 'en')}[{i}]"
            key = f"lab:{asset}:{feed.get('lang', 'en')}:{i}"
            items, err = [], None
            for attempt in range(len(RETRY_BACKOFF) + 1):
                time.sleep(GN_MIN_INTERVAL)  # all lab feeds are GN RSS
                try:
                    items = ns.fetch_feed(feed, window_hours)
                    err = None
                    break
                except Exception as e:
                    err = str(e)[:160]
                    if attempt < len(RETRY_BACKOFF):
                        time.sleep(RETRY_BACKOFF[attempt])
            else:
                items = []
            out.append({
                "key": key, "group": "lab", "name": label,
                "url": ("gn:" + feed.get("query", ""))[:120],
                "total": len(items) if err is None else 0,
                "n_window": len(items) if err is None else 0,
                "usable": len(items) if err is None else 0,
                "err": err, "event": False,
                "floor": feed.get("min_weekly", default_floor),
                "zero_flag": feed.get("zero_flag_checks") or 0,
                # lab feeds window-filter server-side; total==window
                # here, empty-feed detection is not meaningful
                "no_empty_check": True,
            })
    return out


# ---------------------------------------------------------------- diversity

def diversity_stats(data_dir, window_days, norm=None):
    """Per-asset source stats from news_headlines_*.jsonl records whose
    `date` (scoring date, host-local) is inside the window. Dedupes on
    (asset, norm_title) keeping the newest record so an article scored
    on consecutive days counts once."""
    norm = norm or _norm_title
    cutoff = (datetime.now().astimezone().date()
              - timedelta(days=window_days)).isoformat()
    best = {}  # (asset, normtitle) -> record
    files = 0
    if data_dir and Path(data_dir).is_dir():
        for path in sorted(Path(data_dir).glob("news_headlines_*.jsonl")):
            files += 1
            try:
                for ln in path.read_text().splitlines():
                    try:
                        r = json.loads(ln)
                    except json.JSONDecodeError:
                        continue
                    d = str(r.get("date") or "")
                    if not d or d < cutoff:
                        continue
                    k = (r.get("asset") or "?", norm(r.get("title")))
                    if k not in best or d > str(best[k].get("date") or ""):
                        best[k] = r
            except OSError as e:
                log(f"  warn: cannot read {path}: {e}")
    by_asset = {}
    for (asset, _), r in best.items():
        by_asset.setdefault(asset, []).append(r)
    stats = {}
    for asset, recs in sorted(by_asset.items()):
        src = Counter((r.get("source") or "?").strip() or "?" for r in recs)
        n = len(recs)
        top = src.most_common()
        social = sum(c for s, c in src.items()
                     if s.lower() in SOCIAL_SOURCES)
        stats[asset] = {
            "n": n, "distinct": len(src),
            "top1": top[0] if top else ("-", 0),
            "top1_share": (top[0][1] / n) if n else 0.0,
            "top3_share": (sum(c for _, c in top[:3]) / n) if n else 0.0,
            "social_share": (social / n) if n else 0.0,
            "sources": src,
        }
    return {"files": files, "cutoff": cutoff, "assets": stats}


# ---------------------------------------------------------------- state + flags

def load_state(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return {}


def save_state(path, state):
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    except OSError as e:
        log(f"  warn: state write failed: {e}")


def evaluate(stats_list, state, now_iso):
    """Attach flags + streaks, update state in place."""
    for s in stats_list:
        flags = []
        if s["err"]:
            flags.append(f"fetch-error: {s['err']}")
        if not s["err"]:
            if s["floor"] is not None and s["usable"] < s["floor"]:
                flags.append(f"low-yield {s['usable']} < {s['floor']}/wk")
            if not s.get("no_empty_check") and s["total"] == 0:
                flags.append("empty-feed: 0 items total")
        st = state.setdefault(s["key"], {})
        zero = int(st.get("zero_streak") or 0)
        if not s["err"] and s["usable"] == 0:
            zero += 1
        else:
            zero = 0
        st["zero_streak"] = zero
        st["last_check"] = now_iso
        st["last_usable_7d"] = s["usable"]
        st["last_total"] = s["total"]
        s["zero_streak"] = zero
        if zero and s["zero_flag"] and zero >= s["zero_flag"]:
            flags.append(f"zero {zero} consecutive checks")
        s["flags"] = flags
    return stats_list


# ---------------------------------------------------------------- render

def _pct(x):
    return f"{x * 100:.0f}%"


def render_report(registry, lab, div, now_ict, window_days):
    L = []
    L.append(f"== news-feed-health {now_ict.strftime('%Y-%m-%d %H:%M')} ICT "
             f"(window {window_days}d) ==")
    for group, rows in (("registry news-feeds.json", registry),
                        ("lab news_sentiment.py", lab)):
        flagged = [r for r in rows if r["flags"]]
        L.append(f"{group}: {len(rows)} feeds, {len(flagged)} flagged")
        for r in rows:
            mark = " FLAG" if r["flags"] else ""
            note = ("event" if r["event"]
                    else (f"floor={r['floor']}" if r["floor"] is not None
                          else "floor=off"))
            L.append(f"  {r['name']:<28} win={r['usable']:<4} "
                     f"raw={r['n_window']:<4} tot={r['total']:<4} "
                     f"{note}{mark}")
            for fl in r["flags"]:
                L.append(f"      ! {fl}")
            if r["zero_streak"]:
                L.append(f"      ~ zero streak {r['zero_streak']} checks")
    L.append(f"source diversity (news_headlines_*.jsonl >= {div['cutoff']}):")
    if not div["assets"]:
        L.append("  (no records in window)")
    for asset, st in div["assets"].items():
        top_name, top_n = st["top1"]
        flag = ""
        if st["n"] >= 10 and (st["top1_share"] >= 0.5 or st["distinct"] <= 2):
            flag = " FLAG concentrated"
        L.append(f"  {asset}: n={st['n']} distinct={st['distinct']} "
                 f"top1={top_name} {_pct(st['top1_share'])} "
                 f"top3={_pct(st['top3_share'])} "
                 f"social={_pct(st['social_share'])}{flag}")
    all_flags = [r for r in registry + lab if r["flags"]]
    div_flags = [a for a, st in div["assets"].items()
                 if st["n"] >= 10
                 and (st["top1_share"] >= 0.5 or st["distinct"] <= 2)]
    L.append(f"summary: {len(all_flags)} feed flags, "
             f"{len(div_flags)} diversity flags "
             f"({'concerning' if all_flags or div_flags else 'clean'})")
    return "\n".join(L), all_flags, div_flags


def card_comment(registry, lab, div, window_days):
    """Compact digest line for the card — the standing output surface."""
    flagged = [r for r in registry + lab if r["flags"]]
    div_bits = []
    div_flagged = []
    for asset, st in sorted(div["assets"].items()):
        top_name, _ = st["top1"]
        bit = (f"{asset} n={st['n']} src={st['distinct']} "
               f"top1={top_name}:{_pct(st['top1_share'])}")
        div_bits.append(bit)
        if st["n"] >= 10 and (st["top1_share"] >= 0.5
                              or st["distinct"] <= 2):
            div_flagged.append(asset)
    head = (f"news-feed-health {datetime.now().astimezone():%Y-%m-%d}: "
            f"{len(registry) + len(lab)} feeds / {window_days}d — "
            f"{len(flagged)} flagged")
    lines = [head]
    for r in flagged[:8]:
        lines.append(f"  FLAG {r['name']}: {'; '.join(r['flags'])[:160]}")
    if len(flagged) > 8:
        lines.append(f"  … +{len(flagged) - 8} more (full report in "
                     f"news-feed-health.service journal)")
    if div_bits:
        lines.append("diversity: " + " · ".join(div_bits))
    if div_flagged:
        lines.append(f"  FLAG diversity concentrated: {', '.join(div_flagged)}")
    if not flagged and not div_flagged:
        lines.append("all feeds above floor; no source concentration.")
    return "\n".join(lines)[:1800]


def post_comment(text):
    if not CARD_ID:
        return
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/comment",
            data=json.dumps({"id": CARD_ID, "from": "chaba",
                             "text": text}).encode(),
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=20).read()
    except Exception as e:
        log(f"  ! card comment failed: {e}")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--feeds-json", default=str(FEEDS_JSON),
                    help="news-feeds.json path (default: repo registry)")
    ap.add_argument("--lab-script", default=str(LAB_SCRIPT),
                    help="news_sentiment.py path (default: gold lab)")
    ap.add_argument("--no-lab", action="store_true",
                    help="skip lab Google-News query checks")
    ap.add_argument("--no-jsonl", action="store_true",
                    help="skip source-diversity stats")
    ap.add_argument("--data-dir", help="override lab JSONL data dir")
    ap.add_argument("--window-days", type=int, default=7)
    ap.add_argument("--floor", type=int, default=3,
                    help="default usable-items floor per active feed "
                         "(per-feed min_weekly overrides; 0 disables)")
    ap.add_argument("--state", help="override streak state file path")
    ap.add_argument("--no-state", action="store_true",
                    help="don't read/write streak state")
    ap.add_argument("--dry-run", action="store_true",
                    help="report only — no card comment")
    args = ap.parse_args()

    now_utc = datetime.now(timezone.utc)
    now_ict = now_utc.astimezone(timezone(timedelta(hours=7)))
    cutoff = now_utc - timedelta(days=args.window_days)
    state_path = args.state or STATE_PATH
    state = {} if args.no_state else load_state(state_path)

    registry = [check_registry_feed(f, cutoff, args.floor)
                for f in load_registry_feeds(args.feeds_json)]
    lab = []
    if not args.no_lab:
        try:
            ns = load_lab_module(args.lab_script)
            lab = check_lab_feeds(ns, args.window_days * 24, args.floor)
        except Exception as e:
            log(f"  warn: lab feeds unavailable ({e}) — skipped")
    div = ({"files": 0, "cutoff": "-", "assets": {}} if args.no_jsonl
           else diversity_stats(args.data_dir or LAB_DATA,
                                args.window_days))

    evaluate(registry + lab, state, now_ict.isoformat(timespec="seconds"))
    report, all_flags, div_flags = render_report(
        registry, lab, div, now_ict, args.window_days)
    log(report)

    if args.dry_run:
        log("dry-run — card comment skipped")
        return 0
    if not args.no_state:
        save_state(state_path, state)
    comment = card_comment(registry, lab, div, args.window_days)
    log("\n--- card comment ---\n" + comment)
    post_comment(comment)
    return 0


if __name__ == "__main__":
    sys.exit(main())
