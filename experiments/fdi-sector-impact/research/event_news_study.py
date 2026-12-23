#!/usr/bin/env python3
"""News-window event study — does aggregated news chatter around catalog
events carry signal beyond the CARs alone? (card lab-event-news-window-study)

Builds on three merged lanes:
  news_event_feeds.py   candidate pool data/news_candidates.jsonl
                        (gitignored; lives in the served checkout — pull
                        via GET /news-candidates or rsync, see report)
  news_event_study.py   market-model CAR engine (event_study.car)
  news_sentiment.py     lexicon scorer (BULL/BEAR_* + BULL/BEAR_*_TH)

DESIGN (card spec):
  1. Events: catalog/news_events_{th,us}.jsonl (spec primary) +
     catalog/events_{th,us}.jsonl (FDI catalog) + curated macro dates in
     research/event_classes.yml (bot_mpc / set_index_review / motor_show /
     fomc — the de-facto macro_events until OPS-2642 lands a
     catalog/macro_events_*.jsonl, which this script picks up if present).
     Per event: pre window = 10 trading days [t0-10, t0-1], post =
     [t0, t0+10] trading days; t0 = first bench trading day >= date
     (same convention as the CAR engine).
  2. Matching candidate->event: sector_tags intersection, entity regex
     (class/entity terms), ticker hints (explicit single-ticker baskets
     + ticker->basket reverse map), keyword overlap (en+th substring on
     normalized title). Matches -> data/event_news_links.jsonl
     {event_id, candidate_id, window, offset, matched_terms, score}.
  3. Aggregates per event x window: n_items (url-deduped), unique
     sources, mean lexicon sentiment (per asset-domain), sentiment
     slope, first-seen lead vs t0, burst (max items/day).
  4. Hypotheses (falsifiable, mirrored into idea-register.yml):
     a. pre-window volume/sentiment ~ |CAR| and sign_hit (crowd
        anticipates)
     b. post-window sentiment drift ~ p5/p20 CAR continuation
        (news momentum)
     c. rumor intensity >> event-day spike = informed positioning
        (OPS-2617 BOI calm pre-window finding)
     d. placebo control: same windows on non-event trading days — if
        real events don't beat placebo on pre-window chatter metrics,
        the chatter is noise.
  5. Outputs: per-event table + report; feeds the 'opportunity early'
     goal (high-confidence pre-event signal = watchlist trigger).

Constraints honored: stdlib+pandas/numpy/scipy/pyyaml; NO auto-promotion
of candidates (review gate untouched); URL dedupe; Thai via existing
BEAR/BULL_TH lexicon sets (asset-domain mapping below).

Run: .venv/bin/python research/event_news_study.py [--placebo 30]
     [--boot 2000] [--seed 7] [--match-horizon 30]
Outputs (data/, gitignored):
  event_news_links.jsonl      event<->candidate matches in windows
  event_news_windows.csv      per event x {pre,post} aggregates
  event_news_cars.csv         per event x basket x window CARs
  event_news_events.csv       per-event feature table (hypothesis input)
  event_news_study.json       hypothesis test results + verdict
"""
import importlib.util
import json
import os
import re
import sys
from datetime import timezone
from email.utils import parsedate_to_datetime

import numpy as np
import pandas as pd
import yaml
from scipy import stats as sstats

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)                       # experiments/fdi-sector-impact
GOLD = os.path.join(os.path.dirname(EXP),
                    "gold-thb-usd-causality")
sys.path.insert(0, EXP)
sys.path.insert(0, GOLD)

OUT = os.path.join(EXP, "data")
CATDIR = os.path.join(EXP, "catalog")
CAND_FILE = os.path.join(OUT, "news_candidates.jsonl")
CLASSES_YML = os.path.join(ROOT, "event_classes.yml")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


es = _load("event_study", os.path.join(EXP, "event_study.py"))
nes = _load("news_event_study", os.path.join(EXP, "news_event_study.py"))
ns = _load("news_sentiment", os.path.join(GOLD, "news_sentiment.py"))
ec = _load("event_calendar", os.path.join(ROOT, "event_calendar.py"))

# event_calendar import narrows es.WINDOWS to its FOCUS_WINDOWS —
# restore the full CAR window set this study needs (m5_0 pre-drift,
# d0/p5/p20 continuation; keep the m20/m60 anticipation family too).
es.WINDOWS.update({
    "d0": (0, 0), "p5": (0, 5), "p20": (0, 20), "p63": (0, 63),
    "m5p20": (-5, 20), "m5p63": (-5, 63), "m5p126": (-5, 126),
})
CAR_WINDOWS = ["m5_0", "d0", "p5", "p20"]

MATCH_MIN = 3            # match score threshold
MATCH_HORIZON_PRE = 30   # trading days before t0 eligible for matching
MATCH_HORIZON_POST = 15  # trading days after t0
WINDOW_PRE = (-10, -1)   # spec: pre [t-10, t-1] trading days
WINDOW_POST = (0, 10)    # spec: post [t0, t0+10]
PLACEBO_EXCL = 15        # trading days around any real event t0

# ------------------------------------------------------------------
# small utils
# ------------------------------------------------------------------

def norm_text(t):
    """lowercase, [a-z0-9 thai] kept, everything else -> space."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ก-๙ ]", " ",
                                      (t or "").lower())).strip()


def pub_datetime(rec):
    p = (rec.get("pub") or "").strip()
    if p:
        try:
            dt = parsedate_to_datetime(p)
            if dt is not None:
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
        except (TypeError, ValueError):
            pass
    fa = (rec.get("fetched_at") or "").strip()
    if fa:
        try:
            dt = pd.Timestamp(fa).to_pydatetime()
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except (TypeError, ValueError):
            pass
    return None


STOP = set("""the a an and or of for to in on at by with from as is are was
were be been has have had will would can could shall should may might not
no but if then than that this these those it its his her their our your my
we you he she they i us new say says said report reports over after before
than into about more most other some such only also just like get got make
made take takes year years day days week weeks month months today tomorrow
""".split())

THAI_RE = re.compile(r"[ก-๙]")


def content_terms(text, max_terms=10):
    """Distinctive content terms from free text: latin words len>=4 and
    Thai runs len>=4 chars, minus stopwords. Returns list of raw terms."""
    t = norm_text(text)
    out = []
    for tok in t.split():
        if THAI_RE.search(tok):
            # Thai 'words' are space-separated phrases already
            if len(tok) >= 4 and tok not in STOP:
                out.append(tok)
        elif len(tok) >= 4 and tok not in STOP and tok.isalpha():
            out.append(tok)
    # dedupe preserving order
    seen, res = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            res.append(x)
    return res[:max_terms]


# ------------------------------------------------------------------
# candidates
# ------------------------------------------------------------------

def load_candidates():
    """Read pool, compute pub date/dt, dedupe by URL (keep earliest pub)."""
    recs = []
    seen_url = {}   # key -> index into recs
    if not os.path.exists(CAND_FILE):
        print(f"!! {CAND_FILE} missing — pull the pool from the served "
              "checkout (rsync idc03:.../data/ or GET /news-candidates)")
        return []
    for line in open(CAND_FILE, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        dt = pub_datetime(r)
        if dt is None:
            continue
        r["_dt"] = dt
        r["_date"] = dt.date().isoformat()
        url = (r.get("url") or "").strip()
        key = url or ("cid:" + str(r.get("cid") or ""))
        prev_i = seen_url.get(key)
        if prev_i is not None:
            if dt < recs[prev_i]["_dt"]:
                # keep earliest publication
                recs[prev_i] = r
            continue
        seen_url[key] = len(recs)
        recs.append(r)
    return recs


def index_candidates(recs, bench_by_mkt):
    """Attach _tdx = trading-day index of first bench date >= pub date."""
    for r in recs:
        m = r.get("market")
        bench = bench_by_mkt.get(m)
        if bench is None:
            r["_tdx"] = None
            continue
        d = np.datetime64(pd.Timestamp(r["_date"]))
        i = int(np.searchsorted(bench["date"].values, d, side="left"))
        r["_tdx"] = i if i < len(bench) else None
    return recs


# ------------------------------------------------------------------
# events
# ------------------------------------------------------------------

# pseudo sector-tags contributed by explicit single-ticker baskets so
# theme-feed tags_hint can intersect them (GLD -> gold feed tag etc.)
BASKET_TAGS = {
    "GLD": ["gold"], "XAUUSD=X": ["gold"],
    "AUDUSD=X": ["fx_us"], "USDTHB=X": ["fx_thb"],
    "THB=X": ["fx_thb"], "SET50": ["set_index"],
    "SPY": ["macro_us"],
}
US_ETF_TAGS = {"XLK": ["tech"], "XLE": ["energy"], "XLF": ["financials"],
               "XLI": ["industrials"], "XLY": ["consumer"],
               "XLP": ["consumer"], "XLV": ["healthcare"],
               "XLB": ["materials"], "XLU": ["utilities"],
               "XLRE": ["real_estate"], "XLC": ["tech"]}

# entity regexes for curated class dates (matched on norm_text title)
CLASS_ENTITIES = {
    "bot_mpc": [r"ธนาคารแห่งประเทศไทย", r"กนง", r"ดอกเบี้ยนโยบาย",
                r"\bbot\b", r"monetary policy", r"policy rate",
                r"interest rate decision", r"\bmpc\b"],
    "set_index_review": [r"set index", r"set50", r"set100",
                         r"index review", r"index series",
                         r"ทบทวนดัชนี", r"ปรับดัชนี", r"set\.co\.th",
                         r"market capitalization"],
    "motor_show": [r"motor ?expo", r"motor show", r"มอเตอร์",
                   r"motor expo", r"auto show"],
    "fomc": [r"\bfomc\b", r"federal reserve", r"\bfed\b", r"powell",
             r"fomc statement", r"interest rate decision",
             r"rate decision", r"federal open market"],
}
CLASS_KWS = {
    "bot_mpc": ["ดอกเบี้ย", "กนง", "แบงก์ชาติ", "ธนาคารแห่งประเทศไทย",
                "interest rate", "monetary policy", "policy rate",
                "rate decision", "bot ", "mpc"],
    "set_index_review": ["set index", "set50", "set100", "index review",
                         "ดัชนี", "ทบทวน", "set.co.th"],
    "motor_show": ["motor expo", "motor show", "มอเตอร์", "รถยนต์",
                   "booking", "ยอดจอง"],
    "fomc": ["federal reserve", "fomc", "fed", "interest rate",
             "rate decision", "powell", "inflation"],
}

SECTOR_KWS = {
    "data_center": ["data center", "data centre", "cloud", "hyperscale",
                    "ศูนย์ข้อมูล"],
    "ev_battery": ["ev battery", "battery", "electric vehicle",
                   "รถยนต์ไฟฟ้า"],
    "ev_battery_cells": ["battery cell", "lithium", "ev battery"],
    "ev_inverters": ["inverter", "power electronics"],
    "semiconductor_fab": ["semiconductor", "chip", "wafer", "fab"],
    "semiconductor_packaging": ["semiconductor", "packaging", "chip"],
    "auto_assembly": ["automobile", "auto", "car", "vehicle",
                      "รถยนต์", "ยอดจอง"],
    "ev_parts": ["ev", "electric vehicle", "ชิ้นส่วน"],
    "power_generation": ["power plant", "electricity", "generation"],
    "power": ["power", "electricity", "พลังงาน"],
    "construction": ["construction", "ก่อสร้าง", "contractor"],
    "estates": ["property", "real estate", "อสังหา", "land"],
    "tourism": ["tourism", "tourist", "hotel", "การท่องเที่ยว"],
    "petrochemical": ["petrochemical", "oil", "gas", "ปิโตรเคมี"],
    "utilities": ["utility", "utilities", "water", "ไฟฟ้า"],
    "telecom": ["telecom", "telecommunication", "5g"],
    "healthcare": ["health", "hospital", "pharma", "สุขภาพ"],
}

# sentiment domain per event — 'lexicon per asset-domain' from spec.
# TH equity/sector events -> 'set' (en+th lexicons); FX -> 'thb';
# gold -> 'xau'; US -> 'us_eq' (reuses the equity English lists — the
# SET-anchored phrases simply never fire on US titles).
def event_sentiment_domain(ev):
    tags = set(ev.get("sector_tags") or [])
    baskets = set(ev.get("baskets") or [])
    et = (ev.get("event_type") or "").lower()
    if "gold" in tags or "gold_thb" in tags or "GLD" in baskets \
            or "gold" in et:
        return "xau"
    if "fx_thb" in tags or "AUDUSD=X" in baskets or "USDTHB=X" in baskets:
        return "thb" if ev["market"] == "th" else "us_eq"
    if ev["market"] == "th":
        return "set"
    return "us_eq"


def sent_cfg(domain):
    """lexicon_scores-compatible cfg for a domain."""
    if domain == "us_eq":
        a = ns.ASSETS["set"]
        return {"bull": a["bull"], "bear": a["bear"],
                "bull_th": [], "bear_th": [], "th_rules": []}
    a = ns.ASSETS[domain]
    return {"bull": a["bull"], "bear": a["bear"],
            "bull_th": a.get("bull_th") or [],
            "bear_th": a.get("bear_th") or [],
            "th_rules": a.get("th_rules") or []}


# ticker -> baskets it belongs to (TH sector_map reverse; US ETF tickers
# are themselves baskets)
TICKER2BASKETS = {}
for b, ts in (es.SMAP["th"] or {}).items():
    for t in ts:
        TICKER2BASKETS.setdefault(t, set()).add(b)
for t in es.SMAP.get("us", {}):
    TICKER2BASKETS.setdefault(t, set()).add(t)


def compile_entity(pats):
    res = []
    for p in pats or []:
        try:
            res.append(re.compile(p))
        except re.error:
            continue
    return res


def kw_patterns(terms):
    """terms -> list of (label, regex-or-substring-checker)."""
    out = []
    for t in terms or []:
        n = norm_text(t)
        if not n:
            continue
        if THAI_RE.search(n):
            out.append((t, ("sub", n)))
        else:
            out.append((t, ("re", re.compile(r"\b" + re.escape(n) + r"\b"))))
    return out


def kw_hit(pat, norm_title):
    kind, obj = pat[1]
    if kind == "sub":
        return obj in norm_title
    return obj.search(norm_title) is not None


def build_event(eid, market, date_s, *, cls=None, rec=None, label="",
                sector_tags=None, baskets=None, expected_dir=None,
                event_type="", source="", note=""):
    """Normalize one event instance."""
    ev = {"eid": eid, "market": market, "date": date_s,
          "cls": cls or "", "label": label or event_type or eid,
          "event_type": event_type or "", "source": source,
          "rec": rec, "note": note or "",
          "sector_tags": list(sector_tags or []),
          "baskets_hint": list(baskets or []),
          "expected_dir": expected_dir}
    # --- match surface -------------------------------------------------
    tags = set(ev["sector_tags"])
    for b in ev["baskets_hint"]:
        tags.update(BASKET_TAGS.get(b, []))
        tags.update(US_ETF_TAGS.get(b, []))
    ev["tags_set"] = tags
    # explicit single tickers = baskets that look like instruments
    ev["tickers"] = {b for b in ev["baskets_hint"]
                     if b in TICKER2BASKETS or "=" in b or b.isupper()}
    ev["entity_res"] = []
    ev["kw_pats"] = []
    ev["kw_labels"] = []
    if cls and cls in CLASS_ENTITIES:
        ev["entity_res"] = compile_entity(CLASS_ENTITIES[cls])
        ev["kw_pats"] = kw_patterns(CLASS_KWS.get(cls, []))
        ev["kw_labels"] = list(CLASS_KWS.get(cls, []))
    # free-text terms from label/headline/note/investor
    txt = " ".join(x for x in [label, note,
                               (rec or {}).get("headline", ""),
                               (rec or {}).get("investor", ""),
                               " ".join(ev["sector_tags"])] if x)
    terms = content_terms(txt, max_terms=12)
    # sector-keyword expansion
    for tg in ev["sector_tags"]:
        terms += SECTOR_KWS.get(tg, [])
    # dedupe
    seen, tl = set(), []
    for t in terms:
        n = norm_text(t)
        if n and n not in seen:
            seen.add(n)
            tl.append(t)
    ev["kw_pats"] += kw_patterns(tl)
    ev["kw_labels"] += tl
    # FDI investor names -> entity-grade patterns (multiword brands)
    inv = (rec or {}).get("investor")
    if inv:
        inv_core = re.split(r"[(/,]| via | JV", str(inv))[0].strip()
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9&.'-]*",
                                       inv_core) if len(w) > 1]
        if len(words) >= 2:
            phrase = " ".join(words[:3])
            ev["entity_res"] += compile_entity(
                [re.escape(phrase.lower())])
        for w in words:
            if len(w) >= 4 and w.lower() not in STOP:
                ev["kw_pats"] += kw_patterns([w])
                ev["kw_labels"].append(w)
    ev["sent_domain"] = event_sentiment_domain(ev)
    return ev


def load_events():
    """Union of news_events + FDI catalog + curated class dates (+
    macro_events file if OPS-2642 has landed it)."""
    events = []
    # 1. spec primary: news_events_{th,us}.jsonl
    for mkt in ("th", "us"):
        p = os.path.join(CATDIR, f"news_events_{mkt}.jsonl")
        if not os.path.exists(p):
            continue
        for line in open(p, encoding="utf-8"):
            if not line.strip():
                continue
            r = json.loads(line)
            ev = build_event(
                r["id"], mkt, r["date"], cls=r.get("event_type") or "news",
                rec=r, label=r.get("headline") or "",
                sector_tags=r.get("sector_tags") or [],
                baskets=r.get("baskets") or [],
                expected_dir=r.get("direction"),
                event_type=r.get("event_type") or "news",
                source="news_catalog",
                note=r.get("note") or "")
            events.append(ev)
        # 2. FDI catalog events_{th,us}.jsonl
        p = os.path.join(CATDIR, f"events_{mkt}.jsonl")
        if os.path.exists(p):
            for line in open(p, encoding="utf-8"):
                if not line.strip():
                    continue
                r = json.loads(line)
                ev = build_event(
                    r["id"], mkt, r["date"], cls="fdi_catalog",
                    rec=r, label=(r.get("investor") or "") + " " +
                    (r.get("target_sector") or ""),
                    sector_tags=r.get("sector_tags") or [],
                    baskets=r.get("baskets") or [],
                    expected_dir="bullish",
                    event_type=r.get("project_type") or "fdi",
                    source="fdi_catalog",
                    note=r.get("note") or "")
                events.append(ev)
        # 3. OPS-2642 hook: catalog/macro_events_{mkt}.jsonl if present
        p = os.path.join(CATDIR, f"macro_events_{mkt}.jsonl")
        if os.path.exists(p):
            for line in open(p, encoding="utf-8"):
                if not line.strip():
                    continue
                r = json.loads(line)
                ev = build_event(
                    r.get("id") or f"{mkt}-macro-{r['date']}", mkt,
                    r["date"], cls=r.get("event_type") or "macro",
                    rec=r, label=r.get("headline") or r.get("label") or "",
                    sector_tags=r.get("sector_tags") or [],
                    baskets=r.get("baskets") or [],
                    expected_dir=r.get("direction"),
                    event_type=r.get("event_type") or "macro",
                    source="macro_catalog",
                    note=r.get("note") or "")
                events.append(ev)
    # 4. curated class dates from event_classes.yml
    spec = yaml.safe_load(open(CLASSES_YML))
    for cls in spec.get("classes") or []:
        for d in cls.get("dates") or []:
            events.append(build_event(
                f"{cls['id']}:{d['date']}", cls["market"], d["date"],
                cls=cls["id"], label=cls.get("label") or cls["id"],
                sector_tags=[], baskets=cls.get("baskets") or [],
                expected_dir=cls.get("expected_dir"),
                event_type=cls["id"], source="class_archive",
                note=d.get("note") or ""))
    return events


# ------------------------------------------------------------------
# matching
# ------------------------------------------------------------------

def match_candidate(ev, c):
    """Return (score, matched_terms) or (0, [])."""
    if c.get("market") != ev["market"] or c.get("_tdx") is None:
        return 0, []
    score, terms = 0, []
    # entity regexes (class dates / FDI investor brands)
    nt = " " + norm_text(c.get("title")) + " "
    for rx in ev["entity_res"]:
        if rx.search(nt):
            score += 3
            terms.append("entity:" + rx.pattern[:40])
            break
    # ticker signals
    thint = set(c.get("ticker_hint") or [])
    if thint & ev["tickers"]:
        score += 3
        terms.append("ticker:" + ",".join(sorted(thint & ev["tickers"])))
    else:
        ev_b = set(ev["baskets_hint"])
        tb = set().union(*(TICKER2BASKETS.get(t, set())
                           for t in thint)) if thint else set()
        if tb & ev_b:
            score += 2
            terms.append("ticker_basket:" +
                         ",".join(sorted(tb & ev_b)))
    # tags_hint intersection
    tg = set(c.get("tags_hint") or [])
    hit_tags = tg & ev["tags_set"]
    if hit_tags:
        score += min(2, len(hit_tags))
        terms.append("tag:" + ",".join(sorted(hit_tags)))
    # keyword overlap (cap +3)
    kw_hits = [lab for lab, pat in zip(ev["kw_labels"], ev["kw_pats"])
               if kw_hit(pat, nt)]
    if kw_hits:
        score += min(3, len(kw_hits))
        terms.append("kw:" + ",".join(kw_hits[:6]))
    return (score, terms) if score >= MATCH_MIN else (0, [])


# ------------------------------------------------------------------
# windows / aggregates
# ------------------------------------------------------------------

def window_label(off):
    if WINDOW_PRE[0] <= off <= WINDOW_PRE[1]:
        return "pre"
    if WINDOW_POST[0] <= off <= WINDOW_POST[1]:
        return "post"
    if off < WINDOW_PRE[0]:
        return "early"
    return "late"


def event_windows(ev, bench, bench_ret, panels):
    """t0i + baskets + CARs for one event."""
    dates = bench["date"].values
    ed = np.datetime64(pd.Timestamp(ev["date"]))
    fut = dates[dates >= ed]
    if len(fut) == 0:
        return None
    t0i = int(np.where(dates == fut[0])[0][0])
    # baskets: explicit hint + catalog/news expansion
    if ev["rec"] is not None and "event_type" in ev["rec"]:
        baskets = nes.news_baskets(ev["rec"], ev["market"])
    elif ev["cls"] in ("bot_mpc", "set_index_review", "motor_show",
                       "fomc"):
        baskets = list(ev["baskets_hint"]) or \
            es.event_baskets({"sector_tags": []}, ev["market"])
    else:
        baskets = es.event_baskets(
            {"sector_tags": ev["sector_tags"],
             "baskets": ev["baskets_hint"]}, ev["market"])
    # expected sign per basket
    exp = {}
    if ev["rec"] is not None and "event_type" in ev["rec"]:
        for b in baskets:
            exp[b] = nes.expected_sign(ev["rec"], b)
    else:
        s = {"bullish": 1, "bearish": -1}.get(ev.get("expected_dir"), 0)
        for b in baskets:
            exp[b] = s
    cars = {}
    for b in baskets:
        if b not in panels:
            continue
        try:
            cars[b] = es.car(panels[b].reset_index(drop=True),
                             bench_ret, t0i)
        except Exception:
            cars[b] = None
    return {"t0i": t0i, "baskets": baskets, "cars": cars,
            "expected": exp, "t0_date": str(pd.Timestamp(fut[0])
                                            .date())}


def car_row(ev, w, t0i, panels, bench_ret):
    """CARs at arbitrary t0i (placebo support)."""
    out = {}
    for b, p in panels.items():
        try:
            c = es.car(p.reset_index(drop=True), bench_ret, t0i)
        except Exception:
            c = None
        out[b] = c
    return out


def mean_car(cars_by_basket, window):
    vals = [c.get(window, np.nan) for c in cars_by_basket.values()
            if c]
    vals = [v for v in vals if v is not None
            and not (isinstance(v, float) and np.isnan(v))]
    return float(np.mean(vals)) if vals else np.nan


def sign_hit_rate(cars_by_basket, expected, window):
    hits, n = 0, 0
    for b, c in cars_by_basket.items():
        e = expected.get(b, 0)
        if not e or not c:
            continue
        v = c.get(window, np.nan)
        if v is None or (isinstance(v, float) and np.isnan(v)):
            continue
        n += 1
        if int(np.sign(v)) == e:
            hits += 1
    return (hits / n if n else np.nan), n


# ------------------------------------------------------------------
# sentiment
# ------------------------------------------------------------------

def score_titles(domain, titles):
    """lexicon_scores over a list of titles -> list of scores."""
    if not titles:
        return []
    cfg = sent_cfg(domain)
    h = [{"title": t} for t in titles]
    return ns.lexicon_scores(cfg, h)


# ------------------------------------------------------------------
# aggregates
# ------------------------------------------------------------------

def window_agg(items, domain, t0i):
    """items: list of candidate dicts already window-filtered.
    Returns aggregate dict."""
    if not items:
        return {"n_items": 0, "n_sources": 0, "mean_sent": np.nan,
                "sent_slope": np.nan, "burst": 0, "lead_td": np.nan,
                "detect_lag_h": np.nan, "days_covered": 0}
    # url dedupe already global; dedupe again defensively per window
    seen, uniq = set(), []
    for c in items:
        u = c.get("url") or c.get("cid")
        if u in seen:
            continue
        seen.add(u)
        uniq.append(c)
    items = uniq
    titles = [c.get("title") or "" for c in items]
    scores = score_titles(domain, titles)
    # per trading-day buckets
    by_day = {}
    for c, s in zip(items, scores):
        by_day.setdefault(c["_tdx"], []).append(s)
    days = sorted(by_day)
    day_mean = {d: float(np.mean(by_day[d])) for d in days}
    counts = {d: len(by_day[d]) for d in days}
    # sentiment slope vs offset from t0
    slope = np.nan
    if len(days) >= 3:
        x = np.array([d - t0i for d in days], dtype=float)
        y = np.array([day_mean[d] for d in days])
        if np.ptp(x) > 0:
            slope = float(sstats.linregress(x, y).slope)
    # first-seen lead: trading days from earliest item to t0
    lead = float(t0i - min(c["_tdx"] for c in items))
    # detection lag fetched_at - pub (hours); disclosure only
    lags = []
    for c in items:
        try:
            fa = pd.Timestamp(c.get("fetched_at"))
            lags.append((fa - pd.Timestamp(c["_dt"])).total_seconds()
                        / 3600.0)
        except Exception:
            pass
    return {"n_items": len(items),
            "n_sources": len({c.get("source") for c in items}),
            "mean_sent": float(np.mean([s for s in scores
                                        if s is not None]))
            if any(s is not None for s in scores) else np.nan,
            "sent_slope": slope,
            "burst": int(max(counts.values())),
            "lead_td": lead,
            "detect_lag_h": float(np.median(lags)) if lags else np.nan,
            "days_covered": len(days)}


# ------------------------------------------------------------------
# main
# ------------------------------------------------------------------

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--placebo", type=int, default=30,
                    help="placebo t0s per event")
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--match-horizon", type=int, default=MATCH_HORIZON_PRE)
    ap.add_argument("--rescore", action="store_true",
                    help="monthly accumulation mode: after the normal "
                         "run, append a dated snapshot (pool size, "
                         "coverage, hypothesis stats, verdict) to "
                         "data/event_news_study_history.jsonl so the "
                         "OPS-2643 hypotheses auto-accumulate as the "
                         "candidate pool matures")
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    os.makedirs(OUT, exist_ok=True)

    # ---- load candidates + benches -----------------------------------
    cands = load_candidates()
    print(f"candidates: {len(cands)} (url-deduped)")
    benches, panels = {}, {}
    for mkt in ("th", "us"):
        try:
            b, p = es.build_panels(mkt)
            benches[mkt] = b.reset_index(drop=True)
            panels[mkt] = p
            print(f"[{mkt}] bench={len(b)} panels={len(p)}")
        except Exception as ex:
            print(f"[{mkt}] panel build failed: {ex}")
    bench_by_mkt = {m: b for m, b in benches.items()}
    cands = index_candidates(cands, bench_by_mkt)
    cov = {}
    for mkt, b in benches.items():
        tdx = [c["_tdx"] for c in cands
               if c.get("market") == mkt and c.get("_tdx") is not None]
        cov[mkt] = (min(tdx), max(tdx)) if tdx else (None, None)
        print(f"[{mkt}] candidate td coverage {cov[mkt]}")

    # ---- load events --------------------------------------------------
    events = load_events()
    today_idx = {m: len(b) - 1 for m, b in benches.items()}
    kept = []
    for ev in events:
        m = ev["market"]
        if m not in benches:
            continue
        w = event_windows(ev, benches[m], benches[m]["ret"], panels[m])
        if w is None:
            continue
        ev["_w"] = w
        # skip events whose whole window is beyond candidate coverage
        lo = cov[m][0]
        hi = cov[m][1]
        if lo is None or w["t0i"] + WINDOW_POST[1] < lo or \
                w["t0i"] + WINDOW_PRE[0] > hi:
            ev["_covered"] = False
        else:
            ev["_covered"] = True
        kept.append(ev)
    print(f"events loaded: {len(kept)} "
          f"(covered-by-pool: {sum(1 for e in kept if e['_covered'])})")

    # augment panels for needed single tickers (GLD, AUDUSD=X, ...)
    for mkt in ("th", "us"):
        needed = set()
        for ev in kept:
            if ev["market"] != mkt:
                continue
            for b in ev["_w"]["baskets"]:
                needed.add(b)
        before = len(panels[mkt])
        nes.augment_panels(mkt, benches[mkt], panels[mkt], needed)
        if len(panels[mkt]) != before:
            print(f"[{mkt}] panels {before} -> {len(panels[mkt])}")
        # recompute cars now that panels may have grown
        for ev in kept:
            if ev["market"] == mkt:
                ev["_w"]["cars"] = {
                    b: (es.car(panels[mkt][b].reset_index(drop=True),
                               benches[mkt]["ret"], ev["_w"]["t0i"])
                        if b in panels[mkt] else None)
                    for b in ev["_w"]["baskets"]}

    # ---- match candidates -> events ------------------------------------
    links_path = os.path.join(OUT, "event_news_links.jsonl")
    n_links = 0
    ev_matches = {}   # eid -> list of (cand, off, score, terms)
    with open(links_path, "w", encoding="utf-8") as lf:
        for ev in kept:
            if not ev["_covered"]:
                continue
            m = ev["market"]
            t0i = ev["_w"]["t0i"]
            mkt_cands = [c for c in cands
                         if c.get("market") == m
                         and c.get("_tdx") is not None
                         and -MATCH_HORIZON_PRE <= c["_tdx"] - t0i
                         <= MATCH_HORIZON_POST]
            hits = []
            for c in mkt_cands:
                sc, terms = match_candidate(ev, c)
                if not sc:
                    continue
                off = c["_tdx"] - t0i
                w = window_label(off)
                hits.append((c, off, sc, terms))
                lf.write(json.dumps({
                    "event_id": ev["eid"], "candidate_id": c.get("cid"),
                    "window": w, "offset": off, "score": sc,
                    "matched_terms": terms, "market": m,
                    "pub_date": c["_date"], "title": c.get("title"),
                    "url": c.get("url"), "source": c.get("source"),
                }, ensure_ascii=False) + "\n")
            ev_matches[ev["eid"]] = hits
            n_links += len(hits)
    print(f"links written: {n_links} "
          f"({sum(1 for e in kept if ev_matches.get(e['eid']))} events "
          "with >=1 match)")

    # ---- per-event window aggregates + CARs ----------------------------
    win_rows, car_rows, feat_rows = [], [], []
    for ev in kept:
        m = ev["market"]
        t0i = ev["_w"]["t0i"]
        hits = ev_matches.get(ev["eid"], [])
        domain = ev["sent_domain"]
        for wname, (lo, hi) in (("pre", WINDOW_PRE), ("post", WINDOW_POST)):
            items = [c for c, off, sc, t in hits if lo <= off <= hi]
            agg = window_agg(items, domain, t0i)
            win_rows.append({"event_id": ev["eid"], "market": m,
                             "date": ev["date"], "cls": ev["cls"],
                             "source": ev["source"], "window": wname,
                             "t0i": t0i, "sent_domain": domain, **agg})
        # CARs
        cars = ev["_w"]["cars"]
        exp = ev["_w"]["expected"]
        car_feat = {}
        for w in CAR_WINDOWS:
            cm = mean_car(cars, w)
            sh, nsh = sign_hit_rate(cars, exp, w)
            car_feat[w] = cm
            car_feat[w + "_signhit"] = sh
            for b, c in cars.items():
                if not c:
                    continue
                v = c.get(w, np.nan)
                if v is None or (isinstance(v, float) and np.isnan(v)):
                    continue
                car_rows.append({"event_id": ev["eid"], "market": m,
                                 "date": ev["date"], "basket": b,
                                 "window": w, "car": float(v),
                                 "expected_sign": exp.get(b, 0)})
        # feature row
        pre = [r for r in win_rows if r["event_id"] == ev["eid"]
               and r["window"] == "pre"]
        post = [r for r in win_rows if r["event_id"] == ev["eid"]
                and r["window"] == "post"]
        pre = pre[-1] if pre else {}
        post = post[-1] if post else {}
        # event-day (offset 0) item count for hypothesis c
        day0 = sum(1 for c, off, sc, t in hits if off == 0)
        feat_rows.append({
            "event_id": ev["eid"], "market": m, "date": ev["date"],
            "cls": ev["cls"], "source": ev["source"],
            "event_type": ev["event_type"], "label": ev["label"],
            "n_match_total": len(hits),
            "pre_n": pre.get("n_items", 0), "pre_sources":
            pre.get("n_sources", 0), "pre_sent": pre.get("mean_sent"),
            "pre_slope": pre.get("sent_slope"), "pre_burst":
            pre.get("burst", 0), "pre_lead_td": pre.get("lead_td"),
            "post_n": post.get("n_items", 0), "post_sent":
            post.get("mean_sent"), "post_slope": post.get("sent_slope"),
            "post_burst": post.get("burst", 0),
            "day0_n": day0,
            "car_m5_0": car_feat.get("m5_0"),
            "car_m5_0_signhit": car_feat.get("m5_0_signhit"),
            "car_d0": car_feat.get("d0"),
            "car_p5": car_feat.get("p5"), "car_p20": car_feat.get("p20"),
            "car_p5_signhit": car_feat.get("p5_signhit"),
            "car_p20_signhit": car_feat.get("p20_signhit"),
            "n_baskets": len([c for c in cars.values() if c]),
            "sent_domain": domain,
        })

    win_df = pd.DataFrame(win_rows)
    car_df = pd.DataFrame(car_rows)
    feat_df = pd.DataFrame(feat_rows)
    win_df.to_csv(os.path.join(OUT, "event_news_windows.csv"),
                  index=False)
    car_df.to_csv(os.path.join(OUT, "event_news_cars.csv"), index=False)
    feat_df.to_csv(os.path.join(OUT, "event_news_events.csv"),
                   index=False)

    # ---- hypothesis tests ----------------------------------------------
    scored = feat_df[(feat_df.pre_n + feat_df.post_n > 0)
                     & feat_df.car_m5_0.notna()].copy()
    print(f"\nscored events (>=1 match & CAR): {len(scored)}")
    res = {"n_events_total": len(kept),
           "n_events_covered": int(sum(1 for e in kept
                                       if e["_covered"])),
           "n_events_matched": int(sum(1 for v in ev_matches.values()
                                       if v)),
           "n_links": n_links,
           "n_scored": int(len(scored)),
           "hypotheses": {}}

    def corr(x, y):
        d = pd.DataFrame({"x": x, "y": y}).dropna()
        if len(d) < 5:
            return {"n": int(len(d)), "spearman": None, "pearson": None}
        return {"n": int(len(d)),
                "spearman": float(sstats.spearmanr(d.x, d.y).statistic),
                "spearman_p": float(sstats.spearmanr(d.x, d.y).pvalue),
                "pearson": float(sstats.pearsonr(d.x, d.y).statistic),
                "pearson_p": float(sstats.pearsonr(d.x, d.y).pvalue)}

    if len(scored):
        abs_m5 = scored.car_m5_0.abs()
        res["hypotheses"]["a_anticipation"] = {
            "pre_n_vs_absCAR_m5_0": corr(scored.pre_n, abs_m5),
            "pre_burst_vs_absCAR_m5_0":
                corr(scored.pre_burst, abs_m5),
            "pre_sent_vs_car_m5_0": corr(scored.pre_sent,
                                        scored.car_m5_0),
            "pre_sent_vs_absCAR_m5_0": corr(scored.pre_sent, abs_m5),
            "pre_n_vs_signhit_m5_0": corr(
                scored.pre_n, scored.car_m5_0_signhit),
            "pre_sent_vs_signhit_m5_0": corr(
                scored.pre_sent, scored.car_m5_0_signhit),
        }
        drift = (scored.post_sent - scored.pre_sent)
        res["hypotheses"]["b_momentum"] = {
            "drift_vs_car_p20": corr(drift, scored.car_p20),
            "drift_vs_car_p5": corr(drift, scored.car_p5),
            "post_slope_vs_car_p20": corr(scored.post_slope,
                                         scored.car_p20),
        }
        # sign agreement: does sentiment drift direction match p20 CAR?
        d = pd.DataFrame({"drift": drift, "car": scored.car_p20}) \
            .dropna()
        d = d[(d.drift != 0) & (d.car != 0)]
        if len(d):
            agree = int((np.sign(d.drift) == np.sign(d.car)).sum())
            p = float(sstats.binomtest(agree, len(d), 0.5).pvalue)
            res["hypotheses"]["b_momentum"]["sign_agree_p20"] = {
                "n": int(len(d)), "agree": agree,
                "rate": agree / len(d), "binom_p": p}
        # c: rumor intensity vs event-day spike
        ratio = np.log1p(scored.pre_n) - np.log1p(scored.day0_n)
        res["hypotheses"]["c_informed"] = {
            "log_pre_minus_day0_vs_absCAR_m5_0":
                corr(ratio, abs_m5),
            "pre_n_vs_day0_n": corr(scored.pre_n, scored.day0_n),
        }
        rumor_led = scored[scored.pre_n > 2 * (scored.day0_n + 1)]
        event_led = scored[scored.pre_n <= (scored.day0_n + 1)]
        res["hypotheses"]["c_informed"]["rumor_led"] = {
            "n": int(len(rumor_led)),
            "mean_absCAR_m5_0": float(abs_m5[
                rumor_led.index].mean()) if len(rumor_led) else None}
        res["hypotheses"]["c_informed"]["event_led"] = {
            "n": int(len(event_led)),
            "mean_absCAR_m5_0": float(abs_m5[
                event_led.index].mean()) if len(event_led) else None}

    # robustness: restrict to adequately-covered events (>=8 matches) —
    # thin-coverage events contribute noise to the correlations
    adeq = scored[scored.n_match_total >= 8] if len(scored) else scored
    res["n_scored_adequate"] = int(len(adeq))
    if len(adeq) >= 5:
        res["hypotheses"]["robust_adequate"] = {
            "note": "same tests on events with >=8 total matches",
            "a_pre_n_vs_absCAR": corr(adeq.pre_n, adeq.car_m5_0.abs()),
            "a_pre_sent_vs_car": corr(adeq.pre_sent, adeq.car_m5_0),
            "b_drift_vs_p20": corr(adeq.post_sent - adeq.pre_sent,
                                   adeq.car_p20),
        }

    # ---- placebo: same windows on non-event trading days ---------------
    plac_rows = []
    for mkt in ("th", "us"):
        b = benches.get(mkt)
        if b is None:
            continue
        n = len(b)
        ev_t0 = sorted(ev["_w"]["t0i"] for ev in kept
                       if ev["market"] == mkt)
        lo_cov, hi_cov = cov[mkt]
        if lo_cov is None:
            continue
        valid = []
        for i in range(70, n - 21):
            if i < lo_cov - 5 or i > hi_cov + 5:
                continue
            if all(abs(i - t) > PLACEBO_EXCL for t in ev_t0):
                valid.append(i)
        for ev in kept:
            if ev["market"] != mkt or not ev["_covered"]:
                continue
            hits = ev_matches.get(ev["eid"], [])
            if not hits:
                continue
            cand_idx = np.array([c["_tdx"] for c, off, sc, t in hits])
            # sentiment per matched candidate (event domain)
            domain = ev["sent_domain"]
            titles = [c.get("title") or "" for c, off, sc, t in hits]
            scores = score_titles(domain, titles)
            k = min(args.placebo, len(valid))
            if k < 5:
                continue
            pick = rng.choice(valid, size=k, replace=False)
            for pi in pick:
                pi = int(pi)
                offs = cand_idx - pi
                pre_items = [(c, s) for (c, off, sc, t), s, o in
                             zip(hits, scores, offs)
                             if WINDOW_PRE[0] <= o <= WINDOW_PRE[1]]
                post_items = [(c, s) for (c, off, sc, t), s, o in
                              zip(hits, scores, offs)
                              if WINDOW_POST[0] <= o <= WINDOW_POST[1]]
                pre_n = len({(c.get("url") or c.get("cid"))
                             for c, s in pre_items})
                post_n = len({(c.get("url") or c.get("cid"))
                              for c, s in post_items})
                pre_sent = float(np.mean([s for c, s in pre_items
                                          if s is not None])) \
                    if pre_items else np.nan
                post_sent = float(np.mean([s for c, s in post_items
                                           if s is not None])) \
                    if post_items else np.nan
                # CARs at placebo t0 for the event's baskets
                cars_p = {}
                for bb in ev["_w"]["baskets"]:
                    if bb not in panels[mkt]:
                        continue
                    try:
                        cars_p[bb] = es.car(
                            panels[mkt][bb].reset_index(drop=True),
                            b["ret"], pi)
                    except Exception:
                        cars_p[bb] = None
                plac_rows.append({
                    "event_id": ev["eid"], "market": mkt,
                    "placebo_t0i": pi, "pre_n": pre_n, "post_n": post_n,
                    "pre_sent": pre_sent, "post_sent": post_sent,
                    "car_m5_0": mean_car(cars_p, "m5_0"),
                    "car_p5": mean_car(cars_p, "p5"),
                    "car_p20": mean_car(cars_p, "p20")})
    plac_df = pd.DataFrame(plac_rows)
    plac_df.to_csv(os.path.join(OUT, "event_news_placebo.csv"),
                   index=False)
    print(f"placebo rows: {len(plac_df)}")

    # real-vs-placebo comparisons per metric
    def plac_cmp(real_series, plac_series, label):
        real = np.asarray([v for v in real_series
                           if v is not None
                           and not (isinstance(v, float) and np.isnan(v))])
        plac = np.asarray([v for v in plac_series
                           if v is not None
                           and not (isinstance(v, float) and np.isnan(v))])
        if len(real) < 3 or len(plac) < 10:
            return {"metric": label, "n_real": int(len(real)),
                    "n_plac": int(len(plac)), "note": "underpowered"}
        p, rm, pm = ec.bootstrap_p(list(real), list(plac), args.boot, rng)
        pct = float((plac < np.mean(real)).mean()) \
            if len(plac) else np.nan
        return {"metric": label, "n_real": int(len(real)),
                "n_plac": int(len(plac)), "real_mean": float(rm),
                "plac_mean": float(pm), "boot_p": p,
                "real_pct_vs_plac": pct}

    if len(plac_df) and len(scored):
        real_pre = scored.set_index("event_id")
        pl = plac_df.groupby("event_id")
        # per-event real vs its own placebo pool
        detail = []
        for eid, g in pl:
            if eid not in set(scored.event_id):
                continue
            r = real_pre.loc[eid]
            detail.append({
                "event_id": eid,
                "pre_n_real": r.pre_n,
                "pre_n_plac_mean": float(g.pre_n.mean()),
                "pre_n_plac_p90": float(g.pre_n.quantile(0.9)),
                "pre_sent_real": r.pre_sent,
                "pre_sent_plac_mean": float(g.pre_sent.mean()),
                "absCAR_m5_0_real": abs(r.car_m5_0)
                if pd.notna(r.car_m5_0) else np.nan,
                "absCAR_m5_0_plac_mean": float(g.car_m5_0.abs().mean()),
                "car_p20_real": r.car_p20,
                "car_p20_plac_mean": float(g.car_p20.mean()),
            })
        det = pd.DataFrame(detail)
        det.to_csv(os.path.join(OUT, "event_news_placebo_detail.csv"),
                   index=False)
        res["hypotheses"]["d_placebo"] = {
            "pre_n": plac_cmp(scored.pre_n,
                              plac_df.pre_n, "pre_n"),
            "pre_sent": plac_cmp(scored.pre_sent,
                                 plac_df.pre_sent, "pre_sent"),
            "post_sent": plac_cmp(scored.post_sent,
                                  plac_df.post_sent, "post_sent"),
            "absCAR_m5_0": plac_cmp(
                scored.car_m5_0.abs(), plac_df.car_m5_0.abs(),
                "absCAR_m5_0"),
            "car_p20": plac_cmp(scored.car_p20, plac_df.car_p20,
                                "car_p20"),
        }
        # does real pre_n beat its OWN placebo pool? (per-event pct)
        if len(det):
            exceed = (det.pre_n_real > det.pre_n_plac_p90).mean()
            res["hypotheses"]["d_placebo"]["frac_pre_n_gt_own_p90"] = \
                float(exceed)
            res["hypotheses"]["d_placebo"]["n_detail"] = int(len(det))

    # ---- verdict --------------------------------------------------------
    h = res["hypotheses"]
    def sig(c):
        return c and c.get("spearman_p") is not None \
            and c["spearman_p"] < 0.10
    a_hit = any(sig(h.get("a_anticipation", {}).get(k))
                for k in ("pre_n_vs_absCAR_m5_0",
                          "pre_burst_vs_absCAR_m5_0",
                          "pre_sent_vs_car_m5_0",
                          "pre_sent_vs_signhit_m5_0"))
    b_hit = sig(h.get("b_momentum", {}).get("drift_vs_car_p20")) or \
        sig(h.get("b_momentum", {}).get("post_slope_vs_car_p20"))
    d_pre_n = h.get("d_placebo", {}).get("pre_n", {})
    plac_beats = (d_pre_n.get("boot_p") is not None
                  and d_pre_n["boot_p"] < 0.10
                  and (d_pre_n.get("real_mean") or 0)
                  > (d_pre_n.get("plac_mean") or 0))
    if (a_hit or b_hit) and plac_beats:
        verdict = "weak-positive: chatter correlates with CARs AND " \
                  "concentrates on real events vs placebo"
    elif a_hit or b_hit:
        verdict = "mixed: correlation present but chatter does NOT " \
                  "concentrate on real events vs placebo — likely noise"
    else:
        verdict = "null: aggregated chatter adds no measurable " \
                  "predictive power over CARs alone at this coverage"
    res["verdict"] = verdict

    json.dump(res, open(os.path.join(OUT, "event_news_study.json"),
                        "w"), indent=1, default=str)

    if args.rescore:
        def _jdefault(o):
            if isinstance(o, (np.integer,)):
                return int(o)
            if isinstance(o, (np.floating,)):
                return None if np.isnan(o) else float(o)
            if isinstance(o, (np.bool_,)):
                return bool(o)
            return str(o)
        hist = {
            "at": str(pd.Timestamp.now()),
            "n_candidates": len(cands),
            "candidate_td_coverage": {m: [None if v is None else int(v)
                                          for v in cov[m]]
                                      for m in cov},
            "n_events_total": res["n_events_total"],
            "n_events_covered": res["n_events_covered"],
            "n_events_matched": res["n_events_matched"],
            "n_links": res["n_links"],
            "n_scored": res["n_scored"],
            "verdict": res["verdict"],
            "hypotheses": res["hypotheses"],
        }
        hp = os.path.join(OUT, "event_news_study_history.jsonl")
        with open(hp, "a", encoding="utf-8") as hf:
            hf.write(json.dumps(hist, default=_jdefault) + "\n")
        print(f"rescore: appended snapshot -> {hp}")

    print("\n=== VERDICT ===")
    print(verdict)
    print(json.dumps(res["hypotheses"], indent=1, default=str)[:4000])


if __name__ == "__main__":
    main()
