#!/usr/bin/env python3
"""GDELT DOC 2.0 backfill for the news-window event study
(card lab-gdelt-news-backfill).

Fills the pre-2026-10 coverage gap in data/news_candidates.jsonl (Google
News RSS pool only exists since ~2026-10) by querying the GDELT DOC 2.0
API artlist mode around every catalog event date, normalizing hits into
the candidate schema so research/event_news_study.py consumes them
without changes.

IMPORTANT correction to the card premise (verified 2026-12-18): the
"artlist only reaches ~3 months" finding from the 2026-10 OPS-2290
backfill was WRONG for narrow windows. GDELT's own docs are
self-contradictory; empirically artlist returns articles for explicit
start/end windows years in the past (verified 2020-09 on tony-dell +
idc03). The real constraint is that artlist caps at 250 records/call
and considers at most ~3 months of a WIDE window — per-event +-20d
windows are far below that, so full window coverage applies. What IS
true: artlist records carry NO tone field (url,url_mobile,title,
seendate,socialimage,domain,language,sourcecountry) -> sentiment stays
with the lexicon scorer, exactly as the card allows.

Modes:
  --make-plan   (repo context) build data/gdelt_plan.jsonl — one row
                per unique fetch unit {key,market,query,start,end,
                tags_hint,ticker_hint,event_ids[]}
  --fetch       (STANDALONE — no repo imports; ship plan+script to any
                host) pull units into data/gdelt_raw/<key>.json and
                append normalized candidates to --out
  --merge       fold fetched candidates into data/news_candidates.jsonl
                with URL+cid+normtitle dedupe vs the existing pool
  --status      plan progress report

Rate discipline: >= --interval s between request starts (default 6s),
heavy backoff on the "Please limit"/HTTP-429 throttle, per-unit retry
cap, --budget-min wall-clock stop. Resumable via the raw cache.

Run (local):
  python3 research/gdelt_event_backfill.py --make-plan
  python3 research/gdelt_event_backfill.py --fetch --shard 0/1 \
      --budget-min 80
  python3 research/gdelt_event_backfill.py --merge
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path

try:
    import yaml
except ImportError:          # fetch mode doesn't need it
    yaml = None

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
OUT = os.path.join(EXP, "data")
CATDIR = os.path.join(EXP, "catalog")
PLAN = os.path.join(OUT, "gdelt_plan.jsonl")
RAW = os.path.join(OUT, "gdelt_raw")
POOL = os.path.join(OUT, "news_candidates.jsonl")
FETCH_OUT = os.path.join(OUT, "gdelt_candidates.jsonl")

API = "https://api.gdeltproject.org/api/v2/doc/doc"
UA = {"User-Agent": "chaba-research/1.0 (event-news GDELT backfill)"}
GDELT_DT = "%Y%m%d%H%M%S"
WINDOW_DAYS = 16          # calendar days each side of event date
MAX_ARTICLES = 250        # artlist hard cap -> bisect trigger
MIN_CHUNK_DAYS = 4        # don't bisect below ~4-day spans
MAX_DEPTH = 1           # cap bisect fan-out — under the observed
                        # ~1req/few-min/IP throttle, breadth (more units)
                        # beats depth; accept truncated 16d leaves
MAX_TERMS = 12

# Country clause per market. GDELT's parser accepts at most ONE
# parenthesized OR-block per query — "(a OR b) (c OR d)" is rejected
# with "Parentheses may only be used around OR'd statements" (verified
# live 2026-12-18), and a lone "(x)" is rejected too. So the body OR
# block gets the parens and the country filter stays a bare term.
# Trade-off vs the original plan: wire domains (reuters/bloomberg)
# can't be OR'd in without a second block, so TH events rely on
# sourcecountry:TH (Thai outlets + wires filed from TH bureaus).
COUNTRY_CLAUSE = {
    "th": "sourcecountry:TH",
    "us": "sourcecountry:US",
}

# moc_trade_monthly events are scheduled data prints — the record text is
# about the data, not the news, so content_terms produce an unmatchable
# generic query AND would burn chunks on a saturated window. Curated
# trade-news query instead (documented in the report). Single OR-block:
# two AND'd blocks are rejected by GDELT, so direction words are left
# out — the study measures direction itself, recall just needs the
# trade-print vocabulary.
MOC_QUERY = ('(exports OR imports OR "trade balance" OR customs OR '
             '"trade surplus" OR "trade deficit" OR '
             '"customs data")')


# ------------------------------------------------------------------
# plan mode (needs repo modules)
# ------------------------------------------------------------------

def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def norm_text(t):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ก-๙ ]", " ",
                                      (t or "").lower())).strip()


def cid_of(market, title):
    key = f"{market}|{norm_text(title)}"
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def qterm(t):
    """One matcher term -> GDELT query atom (quote multiword)."""
    n = norm_text(t)
    if not n:
        return None
    if " " in n:
        return '"%s"' % n.replace('"', "")
    return n


# Terms that survive content_terms' STOP list but are pure query noise
# for recall purposes (lifecycle/editorial words from catalog notes,
# generic deal vocabulary). Keeps GDELT windows under the 250 cap.
GDELT_GENERIC = set("""announced announce announcement later largely kept
honest control scaled back project projects investment investments planned
plan new news report said say according company companies billion million
versus vs per over under between into about after before more most other
some such only also just get got make made take year years day days week
weeks month months today tomorrow said says would could should
tech industrials materials consumer discretionary staples financials
energy health care healthcare utilities real estate communication
services manufacturing sector industry industries market markets
thailand thai america american china chinese japan japanese korea
korean taiwan taiwanese bangkok""".split())


def build_query(ev, ens):
    """GDELT boolean query for one study event."""
    rec = ev.get("rec") or {}
    # moc_trade_monthly: curated trade-news query (see MOC_QUERY note)
    if (rec.get("event_class") == "moc_trade_monthly"
            or ev.get("cls") == "moc_trade_monthly"):
        body = MOC_QUERY
        # Thai trade prints are covered well by domestic outlets; skip
        # the wire domains here — the query is already broad and wire
        # ORs push windows into the 250 cap -> extra chunks.
        clause = "sourcecountry:TH"
    else:
        terms = []
        # 1. investor brand phrase — strongest entity signal (FDI)
        inv = rec.get("investor")
        inv_words = []
        if inv:
            core = re.split(r"[(/,]| via | JV", str(inv))[0].strip()
            inv_words = [w for w in re.findall(
                r"[A-Za-z][A-Za-z0-9&.'-]*", core) if len(w) > 1]
            if len(inv_words) >= 2:
                terms.append(" ".join(inv_words[:3]))
        # 2. class keywords (news_events with a known event_type)
        cls = ev.get("cls") or ""
        for t in (ens.CLASS_KWS.get(cls) or []):
            terms.append(t)
        # 3. sector keywords for the event's tags (1st kw per tag —
        #    SECTOR_KWS lists are already ordered by distinctiveness)
        for tg in ev.get("sector_tags") or []:
            kws = ens.SECTOR_KWS.get(tg) or []
            if kws:
                terms.append(kws[0])
        # 4. investor words (len>=4, non-generic)
        for w in inv_words:
            if len(w) >= 4 and w.lower() not in ens.STOP \
                    and w.lower() not in GDELT_GENERIC:
                terms.append(w)
        # 5. content terms from label/headline/investor/sector text —
        #    NOTE excluded on purpose: catalog notes are editorial
        #    lifecycle prose, not news vocabulary
        txt = " ".join(x for x in [
            ev.get("label") or "",
            rec.get("headline") or "", str(inv or ""),
            " ".join(ev.get("sector_tags") or [])] if x)
        for t in ens.content_terms(txt, max_terms=5):
            if norm_text(t) not in GDELT_GENERIC:
                terms.append(t)
        seen, atoms = set(), []
        for t in terms:
            a = qterm(t)
            if not a:
                continue
            k = norm_text(t)
            if k in seen:
                continue
            seen.add(k)
            atoms.append(a)
            if len(atoms) >= MAX_TERMS:
                break
        if not atoms:
            return None
        # GDELT rejects "(x)" — parens only around OR'd statements.
        body = atoms[0] if len(atoms) == 1 else \
            "(" + " OR ".join(atoms) + ")"
        clause = COUNTRY_CLAUSE.get(ev["market"])
    if not clause:
        return None
    return body + " " + clause


def event_fetch_units(ev, ens):
    """One event -> [(query,start,end)] (single unit; chunking happens
    at fetch time and caches sub-windows separately)."""
    q = build_query(ev, ens)
    if not q:
        return []
    d = datetime.strptime(ev["date"], "%Y-%m-%d")
    start = (d - timedelta(days=WINDOW_DAYS)).strftime(GDELT_DT)
    end = (d + timedelta(days=WINDOW_DAYS)).strftime(GDELT_DT)
    # end at 23:59:59 of the +WINDOW_DAYS date
    end = end[:8] + "235959"
    return [(q, start, end)]


def load_catalog_events(ens, include_classes=False):
    """Events from the catalog files named in the card spec
    (news_events + events + macro_events). Class-archive dates are
    excluded by default — they are mostly recent and already covered
    by the live pool; --include-classes adds them."""
    events = []
    for mkt in ("th", "us"):
        for fn in (f"news_events_{mkt}.jsonl", f"events_{mkt}.jsonl",
                   f"macro_events_{mkt}.jsonl"):
            p = os.path.join(CATDIR, fn)
            if not os.path.exists(p):
                continue
            for line in open(p, encoding="utf-8"):
                if not line.strip():
                    continue
                r = json.loads(line)
                if fn.startswith("news_events"):
                    ev = ens.build_event(
                        r["id"], mkt.lower(), r["date"],
                        cls=r.get("event_type") or "news", rec=r,
                        label=r.get("headline") or "",
                        sector_tags=r.get("sector_tags") or [],
                        baskets=r.get("baskets") or [],
                        expected_dir=r.get("direction"),
                        event_type=r.get("event_type") or "news",
                        source="news_catalog",
                        note=r.get("note") or "")
                elif fn.startswith("events"):
                    ev = ens.build_event(
                        r["id"], mkt.lower(), r["date"], cls="fdi_catalog",
                        rec=r,
                        label=(r.get("investor") or "") + " " +
                        (r.get("target_sector") or ""),
                        sector_tags=r.get("sector_tags") or [],
                        baskets=r.get("baskets") or [],
                        expected_dir="bullish",
                        event_type=r.get("project_type") or "fdi",
                        source="fdi_catalog",
                        note=r.get("note") or "")
                else:  # macro_events
                    ev = ens.build_event(
                        r.get("id") or f"{mkt}-macro-{r['date']}",
                        mkt.lower(), r["date"],
                        cls=r.get("event_type") or "macro", rec=r,
                        label=r.get("headline") or r.get("label") or "",
                        sector_tags=r.get("sector_tags") or [],
                        baskets=r.get("baskets") or [],
                        expected_dir=r.get("direction"),
                        event_type=r.get("event_type") or "macro",
                        source="macro_catalog",
                        note=r.get("note") or "")
                events.append(ev)
    if include_classes:
        if yaml is None:
            raise RuntimeError("pyyaml needed for --include-classes")
        spec = yaml.safe_load(open(ens.CLASSES_YML))
        for cls in spec.get("classes") or []:
            for d in cls.get("dates") or []:
                events.append(ens.build_event(
                    f"{cls['id']}:{d['date']}", cls["market"],
                    d["date"], cls=cls["id"],
                    label=cls.get("label") or cls["id"],
                    sector_tags=[], baskets=cls.get("baskets") or [],
                    expected_dir=cls.get("expected_dir"),
                    event_type=cls["id"], source="class_archive",
                    note=d.get("note") or ""))
    return events


def make_plan(args):
    ens = _load("event_news_study",
                os.path.join(ROOT, "event_news_study.py"))
    events = load_catalog_events(ens, include_classes=args.include_classes)
    units = {}   # key -> unit dict
    skipped = []
    # fetch-cost rank: catalog/news events have narrow entity queries
    # (1-2 requests); macro + class-archive queries are broad and
    # saturate the 250 cap -> bisect fan-out (5-7 requests). Under the
    # observed ~1req/few-min/IP throttle, order = catalog first.
    SRC_RANK = {"fdi_catalog": 0, "news_catalog": 0,
                "macro_catalog": 1, "class_archive": 2}
    for ev in events:
        for q, start, end in event_fetch_units(ev, ens):
            key = hashlib.sha1(
                f"{ev['market']}|{q}|{start}|{end}".encode()
            ).hexdigest()[:16]
            u = units.get(key)
            if u is None:
                # tags/tickers = union over serving events (feed-level
                # hints, same role as RSS feed tags_hint/ticker_hint)
                tags = sorted(set(ev.get("sector_tags") or []))[:4]
                ticks = sorted(ev.get("tickers") or set())[:6]
                u = {"key": key, "market": ev["market"], "query": q,
                     "start": start, "end": end,
                     "tags_hint": tags, "ticker_hint": ticks,
                     "event_ids": [],
                     "_rank": SRC_RANK.get(ev.get("source"), 1)}
                units[key] = u
            u["_rank"] = min(u["_rank"],
                             SRC_RANK.get(ev.get("source"), 1))
            if ev["eid"] not in u["event_ids"]:
                u["event_ids"].append(ev["eid"])
            # widen hints as more events share the unit
            for t in ev.get("sector_tags") or []:
                if t not in u["tags_hint"] and len(u["tags_hint"]) < 4:
                    u["tags_hint"].append(t)
            for t in sorted(ev.get("tickers") or set()):
                if t not in u["ticker_hint"] and \
                        len(u["ticker_hint"]) < 6:
                    u["ticker_hint"].append(t)
    # priority: cheap narrow queries first (catalog/news), then macro,
    # then broad class-archive queries that bisect into many requests
    def prio(u):
        return (u["_rank"], u["start"])
    rows = sorted(units.values(), key=prio)
    os.makedirs(OUT, exist_ok=True)
    with open(PLAN, "w", encoding="utf-8") as f:
        for u in rows:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    n_ev = len(events)
    n_nq = sum(1 for e in events
               if build_query(e, ens) is None)
    print(f"events={n_ev} units={len(rows)} no-query={n_nq}")
    print(f"-> {PLAN}")
    for u in rows[:5]:
        print("  ", u["key"], u["market"], u["start"], u["end"],
              u["query"][:110])


# ------------------------------------------------------------------
# fetch mode (standalone)
# ------------------------------------------------------------------

def gdelt_get(params, interval, state):
    """One DOC API call with rate discipline + 429 backoff.
    Returns parsed JSON dict or None."""
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(14):
        wait = interval - (time.time() - state["last"])
        if wait > 0:
            time.sleep(wait)
        state["last"] = time.time()
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 429:
                state["n429"] += 1
                nap = min(90 + 30 * attempt, 360)
                print(f"    429 #{state['n429']} sleep {nap}s",
                      flush=True)
                time.sleep(nap)
                continue
            print(f"    HTTP {e.code}", flush=True)
            return None
        except Exception as e:
            print(f"    err {type(e).__name__} {e} sleep 45s",
                  flush=True)
            time.sleep(45)
            continue
        if body.lstrip().startswith("Please limit"):
            state["n429"] += 1
            nap = min(90 + 30 * attempt, 360)
            print(f"    429(body) #{state['n429']} sleep {nap}s",
                  flush=True)
            time.sleep(nap)
            continue
        try:
            return json.loads(body)
        except ValueError:
            print(f"    bad json ({body[:80]!r})", flush=True)
            return None
    return None


def fetch_span(query, start, end, rawdir, state, interval, depth=0):
    """Fetch [start,end]; on 250-cap bisect. Returns article list."""
    key = hashlib.sha1(f"{query}|{start}|{end}".encode()).hexdigest()[:16]
    cpath = os.path.join(rawdir, key + ".json")
    arts = None
    if os.path.exists(cpath):
        try:
            d = json.load(open(cpath, encoding="utf-8"))
            arts = d.get("articles") or []
            print(f"    cache {key} ({len(arts)})", flush=True)
        except Exception:
            arts = None
    if arts is None:
        d = gdelt_get({"query": query, "mode": "artlist",
                       "format": "json", "maxrecords": MAX_ARTICLES,
                       "sort": "dateAsc",
                       "startdatetime": start, "enddatetime": end},
                      interval, state)
        if d is None:
            return []
        arts = d.get("articles") or []
        os.makedirs(rawdir, exist_ok=True)
        with open(cpath, "w", encoding="utf-8") as f:
            json.dump(d, f)
        print(f"    fetch {key} -> {len(arts)} arts", flush=True)
    # bisect on suspected cap
    if len(arts) >= MAX_ARTICLES and depth < MAX_DEPTH:
        s = datetime.strptime(start, GDELT_DT)
        e = datetime.strptime(end, GDELT_DT)
        span_d = (e - s).days
        if span_d > MIN_CHUNK_DAYS * 2:
            mid = s + (e - s) / 2
            ms = mid.strftime(GDELT_DT)
            me = mid.strftime(GDELT_DT)
            # halves: [start,mid) [mid,end] — keep end inclusive-ish
            left = fetch_span(query, start, ms, rawdir, state, interval,
                              depth + 1)
            right = fetch_span(query, me, end, rawdir, state, interval,
                               depth + 1)
            return left + right
        else:
            print(f"    !! {key} still {len(arts)} at min chunk "
                  "(truncated)", flush=True)
    return arts


def seendate_to_pub(sd):
    try:
        dt = datetime.strptime(sd, "%Y%m%dT%H%M%SZ") \
            .replace(tzinfo=timezone.utc)
        return format_datetime(dt)
    except Exception:
        return ""


def seendate_to_iso(sd):
    try:
        dt = datetime.strptime(sd, "%Y%m%dT%H%M%SZ") \
            .replace(tzinfo=timezone.utc)
        return dt.isoformat(timespec="seconds")
    except Exception:
        return ""


def normalize(arts, unit):
    """GDELT articles -> candidate records (pool schema + gdelt_* extras).
    tags_hint/ticker_hint come from the fetch unit (feed-level scope)."""
    out, seen = [], set()
    for a in arts:
        title = (a.get("title") or "").strip()
        url = (a.get("url") or "").strip()
        if not title or not url:
            continue
        if url in seen:
            continue
        seen.add(url)
        cid = cid_of(unit["market"], title)
        sd = a.get("seendate") or ""
        out.append({
            "fetched_at": seendate_to_iso(sd) or
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "market": unit["market"], "feed": "gdelt",
            "tags_hint": list(unit.get("tags_hint") or []),
            "ticker_hint": list(unit.get("ticker_hint") or []),
            "cid": cid, "title": title, "url": url,
            "pub": seendate_to_pub(sd),
            "source": a.get("domain") or "",
            "language": a.get("language") or "",
            "sourcecountry": a.get("sourcecountry") or "",
            "gdelt_seendate": sd,
            "gdelt_events": list(unit.get("event_ids") or [])[:20],
        })
    return out


def fetch_mode(args):
    units = []
    for line in open(args.plan, encoding="utf-8"):
        line = line.strip()
        if line:
            units.append(json.loads(line))
    if args.shard:
        i, n = (int(x) for x in args.shard.split("/"))
        units = [u for j, u in enumerate(units) if j % n == i]
    # skip units whose top-level cache already exists
    state = {"last": 0.0, "n429": 0}
    t0 = time.time()
    budget = args.budget_min * 60
    n_done = n_art = 0
    outpath = args.out
    out_exists = os.path.exists(outpath)
    for ui, u in enumerate(units):
        if budget and (time.time() - t0) > budget:
            print(f"budget {args.budget_min}min reached at unit "
                  f"{ui}/{len(units)}", flush=True)
            break
        arts = fetch_span(u["query"], u["start"], u["end"],
                          args.rawdir, state, args.interval)
        recs = normalize(arts, u)
        if recs:
            with open(outpath, "a", encoding="utf-8") as f:
                for r in recs:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        n_done += 1
        n_art += len(recs)
        print(f"[{ui+1}/{len(units)}] {u['key']} {u['market']} "
              f"arts={len(arts)} recs={len(recs)} "
              f"elapsed={int(time.time()-t0)}s", flush=True)
    print(f"FETCH DONE units={n_done}/{len(units)} recs={n_art} "
          f"429s={state['n429']} elapsed={int(time.time()-t0)}s",
          flush=True)


# ------------------------------------------------------------------
# merge mode (local, repo context)
# ------------------------------------------------------------------

def pool_keys(path):
    """url set + cid set + normtitle set of existing pool."""
    urls, cids, titles = set(), set(), set()
    if not os.path.exists(path):
        return urls, cids, titles
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("url"):
            urls.add(r["url"].strip())
        if r.get("cid"):
            cids.add(r["cid"])
        nt = norm_text(r.get("title"))
        if nt:
            titles.add(nt)
    return urls, cids, titles


def merge_mode(args):
    """Append gdelt candidates (from --src files, default FETCH_OUT)
    into POOL with URL+cid+normtitle dedupe."""
    srcs = args.src or [FETCH_OUT]
    urls, cids, titles = pool_keys(POOL)
    added = skipped = 0
    seen_local = set()
    with open(POOL, "a", encoding="utf-8") as out:
        for sp in srcs:
            if not os.path.exists(sp):
                print(f"!! missing {sp}")
                continue
            for line in open(sp, encoding="utf-8"):
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                u = (r.get("url") or "").strip()
                c = r.get("cid") or cid_of(r.get("market", "th"),
                                           r.get("title", ""))
                nt = norm_text(r.get("title"))
                key = u or ("cid:" + c)
                if (u and u in urls) or c in cids or \
                        (nt and nt in titles) or key in seen_local:
                    skipped += 1
                    continue
                seen_local.add(key)
                if u:
                    urls.add(u)
                cids.add(c)
                if nt:
                    titles.add(nt)
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
                added += 1
    print(f"merge: +{added} candidates -> {POOL} "
          f"({skipped} deduped/skipped)")


def status_mode(args):
    units = [json.loads(l) for l in open(args.plan)
             if l.strip()] if os.path.exists(args.plan) else []
    done = set()
    if os.path.isdir(args.rawdir):
        for fn in os.listdir(args.rawdir):
            if fn.endswith(".json"):
                done.add(fn[:-5])
    # a unit is 'covered' when its top-level key cached (bisections add
    # more keys but top-level presence means the fetch ran)
    n_cov = 0
    for u in units:
        k = hashlib.sha1(f"{u['query']}|{u['start']}|{u['end']}"
                         .encode()).hexdigest()[:16]
        if k in done:
            n_cov += 1
    print(f"units={len(units)} top-level-cached={n_cov} "
          f"remaining={len(units)-n_cov} rawfiles={len(done)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--make-plan", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--include-classes", action="store_true",
                    help="also backfill event_classes.yml dates")
    ap.add_argument("--plan", default=PLAN)
    ap.add_argument("--rawdir", default=RAW)
    ap.add_argument("--out", default=FETCH_OUT)
    ap.add_argument("--src", nargs="*", default=None,
                    help="merge inputs (default gdelt_candidates.jsonl)")
    ap.add_argument("--shard", default="",
                    help="i/N — fetch only units where idx%%N==i")
    ap.add_argument("--interval", type=float, default=6.0,
                    help="min seconds between request starts")
    ap.add_argument("--budget-min", type=float, default=0,
                    help="stop launching new units after N minutes")
    args = ap.parse_args()
    if args.make_plan:
        make_plan(args)
    elif args.fetch:
        fetch_mode(args)
    elif args.merge:
        merge_mode(args)
    elif args.status:
        status_mode(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
