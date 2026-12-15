#!/usr/bin/env python3
"""idea-crosscheck — cross a new idea against everything already recorded.

Idea-evaluation pipeline v1 (card OPS-2448 / docs/ssot/idea-register.yml).
Run at idea intake BEFORE building: does this overlap, contradict, or
re-test something we already know?

Sources (all read-only, stdlib + PyYAML):
  register  docs/ssot/idea-register.yml — the idea registry itself
  board     live board-api GET /cards (default tailnet endpoint), with
            local docs/ssot/kanban/cards/*.yml fallback when unreachable
            (--local forces the checkout scan)
  mddb      MDDB chaba-lessons via cross-search on the CMS plane
            (env MDDB_CMS_URL, default http://100.102.134.91:11027/v1);
            skipped silently-ish (stderr warn) when unreachable
  reports   docs/reports/** filenames + first heading — "already tested?"

Output buckets:
  contradicts:      register verdict-dead matches + findings that
                    contradict/invalidates artifacts matching the idea
  already-tested:   register ideas at verdict-survives/ledger/promoted,
                    done/verified cards, matching report files
  related:          everything else — active ideas, open cards, lessons,
                    tangential reports

Usage:
  idea-crosscheck.py "does sector momentum predict forward returns"
  idea-crosscheck.py "..." --json        # machine-readable
  idea-crosscheck.py "..." --no-net      # skip board-api + MDDB
  idea-crosscheck.py "..." --local       # cards from this checkout only

Exit code is always 0 — this is an intake aid, not a gate. A
contradicts:/already-tested: hit means "read the prior verdict first",
not "stop".
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
REGISTER = REPO / "docs/ssot/idea-register.yml"
CARD_DIR = REPO / "docs/ssot/kanban/cards"
REPORTS_DIR = REPO / "docs" / "reports"
API = os.environ.get("BOARD_API_URL",
                     "https://idc03.taila0626a.ts.net:10000").rstrip("/")
MDDB_CMS = os.environ.get("MDDB_CMS_URL",
                          "http://100.102.134.91:11027/v1").rstrip("/")

STOP = {
    "the", "and", "for", "are", "but", "not", "you", "all", "can", "had",
    "her", "was", "one", "our", "out", "has", "his", "how", "its", "may",
    "new", "now", "old", "see", "two", "who", "did", "get", "let", "put",
    "say", "she", "too", "use", "way", "what", "when", "where", "which",
    "why", "will", "with", "would", "could", "should", "does", "into",
    "than", "them", "then", "that", "this", "these", "those", "have",
    "from", "they", "been", "were", "said", "each", "about", "over",
    "such", "only", "very", "just", "also", "back", "after", "most",
    "idea", "test", "does", "predict", "using", "use",
}

TESTED_STAGES = {"verdict-survives", "ledger", "promoted"}
DEAD_STAGES = {"verdict-dead"}
ACTIVE_STAGES = {"captured", "data-audit", "screening", "parked"}
DONE_COLS = {"done", "review"}


def terms_of(text):
    toks = re.findall(r"[a-z0-9][a-z0-9_\-]{2,}", text.lower())
    return [t for t in toks if t not in STOP]


def coverage(terms, blob):
    """Fraction of query terms present in blob (lowercased)."""
    if not terms:
        return 0.0
    low = blob.lower()
    return sum(1 for t in terms if t in low) / len(terms)


def hit_ok(terms, blob, min_cov=0.3, min_terms=2):
    low = blob.lower()
    n = sum(1 for t in terms if t in low)
    cov = coverage(terms, blob)
    return (n >= min_terms and cov >= min_cov) \
        or (len(terms) <= 3 and n >= 1) or cov >= 0.5


def load_register():
    if not REGISTER.exists():
        return {"ideas": []}
    try:
        return yaml.safe_load(REGISTER.read_text()) or {"ideas": []}
    except Exception as e:
        print(f"warn: register unreadable: {e}", file=sys.stderr)
        return {"ideas": []}


def _get_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _post_json(url, payload, timeout=15):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def board_cards(live=True):
    """Return list of card dicts {id,title,column,text}. Live API first,
    local *.yml fallback."""
    if live:
        try:
            data = _get_json(f"{API}/cards")
            cards = data.get("cards") or []
            return [{
                "id": c.get("id") or "",
                "title": c.get("title") or "",
                "column": c.get("column") or "",
                "text": " ".join(str(c.get(k) or "") for k in
                                 ("id", "title", "brief", "spec", "note")),
                "src": "board-api",
            } for c in cards]
        except Exception as e:
            print(f"warn: board-api unreachable ({e}); using local cards",
                  file=sys.stderr)
    out = []
    for p in sorted(CARD_DIR.glob("*.yml")):
        try:
            txt = p.read_text(errors="replace")
            d = yaml.safe_load(txt) or {}
        except Exception:
            txt, d = p.read_text(errors="replace"), {}
        out.append({
            "id": d.get("id") or p.stem,
            "title": d.get("title") or p.stem,
            "column": d.get("column") or "",
            "text": f"{p.stem} {d.get('title') or ''} {d.get('brief') or ''} "
                    f"{d.get('spec') or ''} {txt[:4000]}",
            "src": "local",
        })
    return out


def mddb_lessons(query, limit=5):
    """chaba-lessons hits via CMS-plane cross-search; [] on any failure."""
    try:
        data = _post_json(f"{MDDB_CMS}/cross-search",
                          {"targetCollections": ["chaba-lessons"],
                           "query": query, "limit": limit}, timeout=20)
    except Exception as e:
        print(f"warn: mddb chaba-lessons unreachable ({e})",
              file=sys.stderr)
        return []
    hits = []
    for it in data.get("results") or []:
        doc = it.get("document") or {}
        meta = doc.get("meta") or {}
        title = meta.get("title")
        if isinstance(title, list):
            title = title[0] if title else ""
        hits.append({
            "ref": f"{it.get('collection')}:{doc.get('key')}",
            "title": title or "",
            "snippet": re.sub(r"\s+", " ",
                              (doc.get("contentMd") or "")[:200]),
            "score": round(it.get("score") or 0, 3),
        })
    return hits


def report_hits(terms):
    """docs/reports/** filename + first-heading matches."""
    hits = []
    if not REPORTS_DIR.is_dir():
        return hits
    for p in sorted(REPORTS_DIR.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in (
                ".md", ".json", ".csv", ".yml"):
            continue
        rel = str(p.relative_to(REPO))
        stem = p.stem.lower().replace("-", " ").replace("_", " ")
        score = coverage(terms, stem)
        title = ""
        head = ""
        if p.suffix == ".md":
            try:
                lines = p.read_text(errors="replace").splitlines()[:30]
                for line in lines:
                    if line.startswith("# ") and not title:
                        title = line[2:].strip()
                head = " ".join(
                    l for l in lines if l.strip()
                    and not l.startswith(("#", "|", "-", "*")))[:600]
            except OSError:
                pass
        blob = f"{stem} {title} {head}"
        if hit_ok(terms, blob):
            hits.append({"ref": rel, "title": title or stem.strip(),
                         "score": round(max(score,
                                            coverage(terms, blob)), 2)})
    hits.sort(key=lambda h: -h["score"])
    return hits[:15]


def classify(idea_text, terms, no_net=False, local=False):
    reg = load_register()
    ideas = reg.get("ideas") or []
    buckets = {"contradicts": [], "already-tested": [], "related": []}

    # --- register ideas ---
    reg_ideas = []
    for it in ideas:
        blob = " ".join(str(it.get(k) or "") for k in
                        ("id", "idea", "hypothesis"))
        if not hit_ok(terms, blob):
            continue
        stage = it.get("stage") or "captured"
        entry = {
            "ref": f"register:{it.get('id')}",
            "stage": stage,
            "idea": (it.get("idea") or "")[:160],
        }
        if stage in DEAD_STAGES:
            buckets["contradicts"].append(entry)
        elif stage in TESTED_STAGES:
            buckets["already-tested"].append(entry)
        else:
            buckets["related"].append(entry)
        reg_ideas.append(it)

    # --- findings that contradict/invalidates matching artifacts ---
    # A finding's contradicts/invalidates text matching the idea means a
    # prior result bears directly on it.
    for it in ideas:
        for f in it.get("findings") or []:
            fblob = " ".join(str(f.get(k) or "") for k in
                             ("summary", "ref"))
            marks = (f.get("contradicts") or []) + \
                    (f.get("invalidates") or [])
            markblob = " ".join(str(m) for m in marks)
            if not marks:
                continue
            if hit_ok(terms, markblob) or hit_ok(terms, fblob):
                buckets["contradicts"].append({
                    "ref": f"finding:{it.get('id')} -> {f.get('ref')}",
                    "stage": "finding",
                    "idea": (f.get("summary") or "")[:160],
                })

    # --- board cards ---
    for c in board_cards(live=not (no_net or local)):
        if c["id"].startswith("idea-evaluation-pipeline"):
            continue
        if not hit_ok(terms, c["text"]):
            continue
        col = c["column"]
        entry = {"ref": f"card:{c['id']}", "stage": col or "?",
                 "idea": (c["title"] or c["id"])[:160]}
        if col in DONE_COLS:
            buckets["already-tested"].append(entry)
        else:
            buckets["related"].append(entry)

    # --- reports ---
    for h in report_hits(terms):
        buckets["already-tested"].append(
            {"ref": h["ref"], "stage": "report",
             "idea": h["title"] or h["ref"]})

    # --- MDDB lessons ---
    if not no_net:
        for h in mddb_lessons(idea_text):
            buckets["related"].append(
                {"ref": h["ref"], "stage": "lesson",
                 "idea": f"{h['title']} — {h['snippet']}"[:160]})

    # dedupe by ref, cap each bucket
    for b in buckets.values():
        seen, ded = set(), []
        for e in b:
            if e["ref"] in seen:
                continue
            seen.add(e["ref"])
            ded.append(e)
        del ded[12:]
        b[:] = ded
    return buckets


def fmt(buckets, idea_text):
    out = [f'idea-crosscheck: "{idea_text}"', ""]
    for key, label in (("contradicts", "CONTRADICTS — prior negative/"
                                       "conflicting evidence"),
                       ("already-tested", "ALREADY-TESTED — verdict or "
                                          "artifact exists"),
                       ("related", "RELATED — active ideas/cards/lessons")):
        out.append(f"{label}:")
        items = buckets[key]
        if not items:
            out.append("  (none)")
        for e in items:
            out.append(f"  - [{e['stage']}] {e['ref']} — {e['idea']}")
        out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("idea", help="idea text (Tony's words work best)")
    ap.add_argument("--json", action="store_true", help="JSON output")
    ap.add_argument("--no-net", action="store_true",
                    help="skip board-api + MDDB (offline)")
    ap.add_argument("--local", action="store_true",
                    help="scan this checkout's cards only, no API")
    a = ap.parse_args()

    terms = terms_of(a.idea)
    if not terms:
        print("idea-crosscheck: no usable terms in query", file=sys.stderr)
        return 2
    buckets = classify(a.idea, terms, no_net=a.no_net, local=a.local)
    if a.json:
        print(json.dumps({"idea": a.idea, **buckets}, indent=2))
    else:
        print(fmt(buckets, a.idea))
    return 0


if __name__ == "__main__":
    sys.exit(main())
