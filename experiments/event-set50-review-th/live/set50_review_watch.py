#!/usr/bin/env python3
"""SET50/SET100 index-review watcher + live CAR tracker (BEN-2588).

Detects new semi-annual roster publications on the SET
constituents-list page, downloads + parses the review file, diffs
added/dropped constituents vs the prior roster, seeds a live event,
and tracks basket excess returns (vs SET index) through the
announcement -> effective runup window and ~60d post-announcement.

Study basis: experiments/event-set50-review-th — the announcement-leg
analysis found paired added-minus-dropped excess of ~+5% between
announcement (~2wk before effective) and the effective date, then
reversion. This job turns that into a live cohort.

Detection surface: https://www.set.or.th is Incapsula-walled, so the
page is fetched through a warmed Chrome session via
experiments/fdi-sector-impact/primary_source_feeds.py (same machinery
as the 15-min primary-source-set job). Runs daily on tony-dell; the
page poll is gated to the publication windows (Dec / Jun ICT) —
announcements land ~2wk before the Jan/Jul effective dates. CAR
tracking runs every day while events are open.

Run:  python3 set50_review_watch.py [--force] [--dry-run] [--no-notify]

State (under --state-dir, default ~/gold-eval/forecast/set50_review_live):
  events.jsonl    one record per detected review file/period
  car_state.json  event_id -> {groups:{name:{window:val}}, resolved}
  seen_docs.json  roster doc names already processed
  state.json      {last_scan, last_poll, n_events}
  latest.md       human-readable summary
"""
import argparse
import csv
import importlib.util
import json
import math
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone

# --- paths -----------------------------------------------------------------
REPO = os.path.expanduser("~/CascadeProjects/chaba")
GOLD_EXP = os.path.join(REPO, "experiments", "gold-thb-usd-causality")
FEEDS_DIR = os.path.join(REPO, "experiments", "fdi-sector-impact")
PARSE_PY = os.path.join(GOLD_EXP, "live", "parse_set_index_reviews.py")
MANIFEST = os.path.join(GOLD_EXP, "live", "set_index_review_files.json")

DATA = os.path.join(GOLD_EXP, "data")
DATA_ALT = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data")
if os.path.isdir(os.path.join(DATA_ALT, "set_pit_stocks")):
    DATA = DATA_ALT
PIT_DIR = os.path.join(DATA, "set_pit_stocks")
INDEX_CSV = os.path.join(DATA, "set.csv")
REV_DIR = os.path.join(DATA, "set_index_reviews")
FILES_DIR = os.path.join(REV_DIR, "files")
ROSTERS = os.path.join(REV_DIR, "rosters.jsonl")

DEFAULT_STATE = os.path.expanduser("~/gold-eval/forecast/set50_review_live")
DEFAULT_BOARD_API = "https://idc03.taila0626a.ts.net:10000"
NOTIFY_CARD = os.environ.get("SET50_WATCH_CARD", "BEN-2588")

PAGE_PATH = ("/en/market/information/securities-list/"
             "constituents-list-set50-set100")
DOC_RE = re.compile(
    r"url=(https://media\.set\.or\.th[^&\"]+)[^\"]*?name="
    r"([A-Za-z0-9_\-]+)")
MEDIA_RE = re.compile(r"https://media\.set\.or\.th/\S+")

# publication windows (ICT months) — announcements ~2wk before the
# Jan/Jul effective dates land mid-Dec / mid-Jun.
POLL_MONTHS = {6, 12}
INDEXES = ("SET50", "SET100")

# study-consistent windows around the announcement anchor
WINDOWS = {"pre10": (-10, -1), "day0": (0, 0), "m5p5": (-5, 5),
           "m5p10": (-5, 10), "m5p20": (-5, 20), "m5p60": (-5, 60)}
SPLIT_SCREEN = 0.6
ICT = timezone(timedelta(hours=7))


# --- board-api ---------------------------------------------------------------
def post_comment(board_api, card, text):
    url = f"{board_api.rstrip('/')}/comment"
    body = json.dumps({"id": card, "from": "chaba",
                       "text": text}).encode()
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except Exception as e:  # notification must never kill the run
        print(f"[notify] comment failed: {e}", file=sys.stderr)
        return None


# --- state -------------------------------------------------------------------
def load_state(state_dir):
    os.makedirs(state_dir, exist_ok=True)
    events = []
    ev_path = os.path.join(state_dir, "events.jsonl")
    if os.path.exists(ev_path):
        with open(ev_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except ValueError:
                    continue
    seen = set()
    seen_path = os.path.join(state_dir, "seen_docs.json")
    if os.path.exists(seen_path):
        try:
            seen = set(json.load(open(seen_path)))
        except ValueError:
            seen = set()
    else:
        # first run: seed from the study manifest + parsed roster files
        try:
            for name, _url in json.load(open(MANIFEST)):
                seen.add(name)
        except Exception:
            pass
        if os.path.exists(ROSTERS):
            for line in open(ROSTERS):
                try:
                    fn = json.loads(line).get("file", "")
                except ValueError:
                    continue
                if fn:
                    seen.add(re.sub(r"\.(pdf|xlsx?)$", "", fn, flags=re.I))
    st = {"last_scan": "", "last_poll": "", "n_events": len(events)}
    st_path = os.path.join(state_dir, "state.json")
    if os.path.exists(st_path):
        try:
            st.update(json.load(open(st_path)))
        except ValueError:
            pass
    return events, seen, st


def save_state(state_dir, events, seen, st):
    with open(os.path.join(state_dir, "seen_docs.json"), "w") as f:
        json.dump(sorted(seen), f, indent=0)
    with open(os.path.join(state_dir, "state.json"), "w") as f:
        json.dump(st, f, indent=1)


# --- detection: fetch constituents-list page via warmed Chrome ---------------
def fetch_page_docs():
    """Return {doc_name: file_url} from the live constituents-list page.

    Requires playwright + google-chrome (Incapsula warm-up) — run under
    the gold-thb-usd-causality venv on tony-dell.
    """
    if FEEDS_DIR not in sys.path:
        sys.path.insert(0, FEEDS_DIR)
    import primary_source_feeds as psf  # noqa: E402
    from playwright.sync_api import sync_playwright  # noqa: E402

    docs = {}
    with sync_playwright() as p:
        b = p.chromium.launch(
            executable_path="/usr/bin/google-chrome", headless=False,
            args=["--no-sandbox"])
        try:
            ctx = b.new_context(locale="th-TH")
            pg = ctx.new_page()
            psf._warm(pg)
            status, body = psf._api_get(pg, PAGE_PATH)
            if status != 200:
                print(f"[detect] page http {status}")
                return docs
            for url, name in DOC_RE.findall(body):
                docs[name] = url
        finally:
            b.close()
    return docs


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        f.write(r.read())


# --- parse + roster diff ------------------------------------------------------
def load_parse_module():
    spec = importlib.util.spec_from_file_location("psir", PARSE_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def latest_prior_roster(idx, period_start):
    """Roster record in effect just before period_start for index idx."""
    best = None
    if not os.path.exists(ROSTERS):
        return None
    for line in open(ROSTERS):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("index") != idx:
            continue
        ps = r.get("period_start") or ""
        if not ps or ps >= period_start:
            continue
        key = (ps, r.get("published") or "")
        if best is None or key > (best.get("period_start") or "",
                                  best.get("published") or ""):
            best = r
    return best


def process_new_doc(name, url, events):
    """Download + parse a new roster doc; returns event dict or None."""
    m = MEDIA_RE.search(url)
    file_url = m.group(0) if m else url
    ext = ".pdf" if ".pdf" in file_url.lower() else ".xls"
    fname = name + ext
    os.makedirs(FILES_DIR, exist_ok=True)
    dest = os.path.join(FILES_DIR, fname)
    if not os.path.exists(dest):
        download(file_url, dest)
    print(f"[detect] new doc {fname} <- {file_url}")

    mod = load_parse_module()
    try:
        res, _period, _pub = (
            mod.parse_pdf(dest) if ext == ".pdf" else mod.parse_xls(dest))
    except Exception as e:  # noqa: BLE001
        print(f"[detect] parse failed {fname}: {e}")
        return None

    # append parsed records to rosters.jsonl (canonical roster store)
    new_recs = []
    for idx, ent in res.items():
        period = ent.get("period") or (None, None)
        rec = {"file": fname, "index": idx,
               "format": ext.lstrip("."),
               "period_start": period[0], "period_end": period[1],
               "published": ent.get("published"),
               "symbols": ent.get("symbols", []),
               "note": "live-watch detection"}
        new_recs.append(rec)
    with open(ROSTERS, "a") as f:
        for rec in new_recs:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # one event per (period_start); both indexes inside
    period_start = next((r["period_start"] for r in new_recs
                         if r.get("period_start")), None)
    if not period_start:
        print(f"[detect] {fname}: no period_start parsed")
        return None
    eff_tag = ("H1" if int(period_start[5:7]) <= 6 else "H2")
    eid = f"SETREV-{period_start[:4]}{eff_tag}"
    if any(e.get("id") == eid for e in events):
        print(f"[detect] {eid} already tracked — roster updated only")
        return None

    groups = {}
    for idx in INDEXES:
        rec = next((r for r in new_recs if r["index"] == idx), None)
        if not rec:
            continue
        prior = latest_prior_roster(idx, period_start)
        old = set(prior["symbols"]) if prior else set()
        new = set(rec["symbols"])
        groups[f"{idx}_added"] = sorted(new - old)
        groups[f"{idx}_dropped"] = sorted(old - new)

    published = next((r.get("published") for r in new_recs
                      if r.get("published")), None)
    return {
        "id": eid, "detected_at": datetime.now(ICT).isoformat(
            timespec="seconds"),
        "file": fname, "url": file_url, "published": published,
        "period_start": period_start,
        "period_end": next((r.get("period_end") for r in new_recs
                            if r.get("period_end")), None),
        "groups": groups, "status": "open", "resolved": False,
        "note": "detected by set50-review-watch",
    }


# --- CAR engine (mirrors analyze_ann.py / buyback_watch.py) -------------------
def load_index():
    dates, closes = [], []
    with open(INDEX_CSV) as f:
        for r in csv.DictReader(f):
            try:
                dates.append(r["date"])
                closes.append(float(r["close"]))
            except (KeyError, ValueError):
                continue
    rets = [None] + [math.log(closes[i] / closes[i - 1])
                     for i in range(1, len(closes))]
    return dates, rets


def stock_rets(ticker):
    path = os.path.join(PIT_DIR, ticker + ".csv")
    if not os.path.exists(path):
        return {}
    out = {}
    prev = None
    with open(path) as f:
        for r in csv.DictReader(f):
            try:
                c = float(r["close"])
            except (KeyError, ValueError):
                continue
            d = (r.get("date") or "")[:10]
            if prev is not None and c > 0 and prev > 0:
                ret = math.log(c / prev)
                if abs(ret) <= SPLIT_SCREEN:
                    out[d] = ret
            prev = c
    return out


def group_xs(dates, irets, members_rets):
    xs = []
    for i, d in enumerate(dates):
        vals = [mr.get(d) for mr in members_rets]
        vals = [v for v in vals if v is not None]
        if not vals or irets[i] is None:
            xs.append(None)
        else:
            xs.append(sum(vals) / len(vals) - irets[i])
    return xs


def window_sum(xs, a, b):
    if a < 0 or b >= len(xs):
        return None
    seg = xs[a:b + 1]
    if any(v is None for v in seg):
        return None
    return sum(seg)


def update_cars(events, state_dir):
    dates, irets = load_index()
    n = len(dates)
    ret_cache = {}
    car_path = os.path.join(state_dir, "car_state.json")
    car_state = {}
    if os.path.exists(car_path):
        try:
            car_state = json.load(open(car_path))
        except ValueError:
            car_state = {}

    changed = False
    for e in events:
        eid = e.get("id")
        if not eid or e.get("status") != "open":
            continue
        anchor = e.get("published") or e.get("period_start")
        fut = [i for i, d in enumerate(dates) if d >= anchor]
        if not fut:
            continue
        ta = fut[0]
        fe = [i for i, d in enumerate(dates)
              if d >= (e.get("period_start") or "9999")]
        te = fe[0] if fe else None
        entry = car_state.setdefault(eid, {"groups": {},
                                           "resolved": False})
        entry["t0_date"] = dates[ta]
        entry["te_date"] = dates[te] if te is not None else None
        entry["last_date"] = dates[-1]
        for gname, tickers in (e.get("groups") or {}).items():
            if not tickers:
                continue
            mrets = []
            for t in tickers:
                if t not in ret_cache:
                    ret_cache[t] = stock_rets(t)
                if ret_cache[t]:
                    mrets.append(ret_cache[t])
            if not mrets:
                continue
            xs = group_xs(dates, irets, mrets)
            g = entry["groups"].setdefault(gname, {})
            g["n_tickers"] = len(mrets)
            for w, (lo, hi) in WINDOWS.items():
                key = w
                if g.get(key) is not None:
                    continue
                val = window_sum(xs, ta + lo, ta + hi)
                if val is not None:
                    g[key] = round(val, 6)
                    changed = True
            # cumulative measures, refreshed every run
            cum = window_sum(xs, ta, n - 1)
            if cum is not None:
                g["cum"] = round(cum, 6)
            if te is not None:
                runup = window_sum(xs, ta, te - 1)
                if runup is not None:
                    g["runup"] = round(runup, 6)
                post = window_sum(xs, te, n - 1)
                if post is not None:
                    g["posteff_cum"] = round(post, 6)
            changed = True
        # resolved once the longest study window has matured
        if ta + 60 < n:
            entry["resolved"] = True
            e["resolved"] = True
        entry["updated"] = datetime.now(ICT).isoformat(timespec="seconds")

    tmp = car_path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(car_state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, car_path)
    return car_state


def summarize(events, car_state, new_events):
    lines = ["# set50-review-watch run", ""]
    open_ev = [e for e in events if e.get("status") == "open"]
    lines.append(f"events tracked: {len(events)} "
                 f"(open {len(open_ev)}, new {len(new_events)})")
    lines.append("")
    for e in events[-5:]:
        c = car_state.get(e.get("id"), {})
        lines.append(f"## {e.get('id')}  pub={e.get('published')}  "
                     f"eff={e.get('period_start')}  file={e.get('file')}")
        lines.append("")
        lines.append("| group | n | day0 | m5p10 | m5p20 | m5p60 | "
                     "runup | cum |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for gname in sorted((e.get("groups") or {})):
            g = c.get("groups", {}).get(gname, {})

            def f(k):
                v = g.get(k)
                return f"{v*100:+.2f}%" if isinstance(v, (int, float)) \
                    else "—"
            lines.append(
                f"| {gname} | {g.get('n_tickers','—')} | {f('day0')} | "
                f"{f('m5p10')} | {f('m5p20')} | {f('m5p60')} | "
                f"{f('runup')} | {f('cum')} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def notify_new(events_new, board_api):
    card = os.environ.get("SET50_WATCH_CARD", NOTIFY_CARD)
    if not card:
        return
    for e in events_new:
        parts = []
        for idx in INDEXES:
            a = e["groups"].get(f"{idx}_added") or []
            d = e["groups"].get(f"{idx}_dropped") or []
            parts.append(f"{idx} +{'/'.join(a) or '-'} "
                         f"-{'/'.join(d) or '-'}")
        txt = (f"set50-review-watch: NEW roster {e['id']} — "
               f"{e['file']} published {e.get('published')}, "
               f"effective {e.get('period_start')}. "
               + "; ".join(parts)
               + f". Tracking announcement->effective runup vs SET.")
        post_comment(board_api, card, txt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state-dir", default=DEFAULT_STATE)
    ap.add_argument("--board-api",
                    default=os.environ.get(
                        "BOARD_API", DEFAULT_BOARD_API))
    ap.add_argument("--force", action="store_true",
                    help="poll the page regardless of month gate")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-notify", action="store_true")
    args = ap.parse_args()

    events, seen, st = load_state(args.state_dir)
    now = datetime.now(ICT)
    in_window = now.month in POLL_MONTHS or args.force

    new_events = []
    if in_window:
        try:
            docs = fetch_page_docs()
        except Exception as e:  # noqa: BLE001
            print(f"[detect] page fetch failed: {e}")
            docs = {}
        st["last_poll"] = now.date().isoformat()
        new_names = sorted(n for n in docs if n not in seen)
        print(f"[scan] page docs={len(docs)} new={len(new_names)}")
        for name in new_names:
            ev = process_new_doc(name, docs[name], events)
            if ev is not None:
                # rewrite events.jsonl with the new event appended
                new_events.append(ev)
            seen.add(name)
    else:
        print(f"[scan] outside poll window (month={now.month}); "
              "CAR tracking only")

    if args.dry_run:
        for e in new_events:
            print("NEW", e["id"], e.get("published"),
                  {k: len(v) for k, v in e["groups"].items()})
        print("[dry-run] no writes")
        return

    if new_events:
        ev_path = os.path.join(args.state_dir, "events.jsonl")
        with open(ev_path, "a") as f:
            for e in new_events:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        events.extend(new_events)
        print(f"[events] +{len(new_events)} appended")
        if not args.no_notify:
            notify_new(new_events, args.board_api)

    car_state = update_cars(events, args.state_dir)

    st["last_scan"] = now.date().isoformat()
    st["n_events"] = len(events)
    save_state(args.state_dir, events, seen, st)

    summary = summarize(events, car_state, new_events)
    with open(os.path.join(args.state_dir, "latest.md"), "w") as f:
        f.write(summary)
    print(summary)


if __name__ == "__main__":
    main()
