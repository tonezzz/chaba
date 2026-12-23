#!/usr/bin/env python3
"""judge.py — Gemini-judge relevance for the dense top-50 pools.

Rebuilds the qrels half of the lost /tmp/embedeval fixture for card
prod-rerank-adoption-decision. Judges EVERY candidate in each query's
dense top-50 pool (the complete reachable space for any rerank depth
<=50) — ~48 x ~50 = ~2.4k candidates, chunked ~18 docs per call.

Same rubric/prompt shape as scripts/ada/bge-hybrid-judged.py and
evals/tei-rerank-2026-12-08/judge-new.py. Runs where GEMINI_API_KEY[_FREE]
is set (idc03: ~/.config/secrets/gemini-keys.env).

State files in WORK dir (incremental, resumable):
  qrels-dense.json      — {qid: [relevant docids]}
  qrels-dense-seen.json — {qid: [all judged docids]}

  python3 judge.py [--chunk 18]
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

WORK = Path(__file__).resolve().parent
CHAT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
CHAT_URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
            "{model}:generateContent?key={key}")
KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get(
    "GEMINI_API_KEY_FREE", "")


def post(url, payload, timeout=90):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def gemini_chat(prompt, tries=4):
    err = None
    for model in CHAT_MODELS:
        for attempt in range(tries):
            try:
                d = post(CHAT_URL.format(model=model, key=KEY),
                         {"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {
                              "responseMimeType": "application/json"}},
                         timeout=90)
                parts = (d.get("candidates") or [{}])[0] \
                    .get("content", {}).get("parts") or []
                txt = "".join(p.get("text", "") for p in parts)
                if txt.strip():
                    return txt
                err = f"{model}: empty"
            except Exception as e:
                err = f"{model}: {e}"
                if "429" in str(e) or "503" in str(e):
                    time.sleep(5 * (attempt + 1))
                    continue
                break
        else:
            continue
    raise RuntimeError(f"gemini_chat failed: {err}")


def extract_json(txt):
    txt = txt.strip()
    if txt.startswith("```"):
        txt = txt.strip("`")
        if txt.lower().startswith("json"):
            txt = txt[4:]
    try:
        return json.loads(txt)
    except Exception:
        i, j = txt.find("{"), txt.rfind("}")
        if i >= 0 and j > i:
            return json.loads(txt[i:j + 1])
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunk", type=int, default=18)
    a = ap.parse_args()
    if not KEY:
        sys.exit("need GEMINI_API_KEY[_FREE]")

    queries = {q["qid"]: q for q in
               (json.loads(l) for l in open(WORK / "queries.jsonl")
                if l.strip())}
    text_of, meta_of = {}, {}
    for l in open(WORK / "docs.jsonl"):
        d = json.loads(l)
        if d.get("status") != "retracted":
            text_of[d["id"]] = (d.get("text") or "")
            meta_of[d["id"]] = d
    pools = json.load(open(WORK / "pools-dense.json"))

    rel_path = WORK / "qrels-dense.json"
    seen_path = WORK / "qrels-dense-seen.json"
    rel = json.load(open(rel_path)) if rel_path.exists() else {}
    seen = json.load(open(seen_path)) if seen_path.exists() else {}

    total_judged = 0
    for n, (qid, _pool) in enumerate(sorted(pools.items()), 1):
        q = queries[qid]
        pool_ids = [i for i, _s in _pool["dense"]]
        judged = set(seen.get(qid) or [])
        items = [i for i in pool_ids
                 if i in text_of and i not in judged]
        if not items:
            continue
        picked_all = []
        # chunk the unjudged candidates; indices restart per chunk
        for c0 in range(0, len(items), a.chunk):
            chunk = items[c0:c0 + a.chunk]
            listing = "\n\n".join(
                f"[{j}] bank={meta_of[i].get('collection', '')} "
                f"key={meta_of[i].get('key', '')}\n{text_of[i][:700]}"
                for j, i in enumerate(chunk))
            prompt = (
                "You are labeling retrieval candidates for a recall "
                "benchmark. A household voice assistant ran a memory "
                "search. Decide which candidate memory docs would "
                "actually help answer the user's need — topically "
                "relevant, not just sharing a word. When in doubt about "
                "a stale or trivially related doc, leave it out.\n\n"
                f"Search query: {q['query']!r}\n"
                + (f"User said: {q.get('utterance')!r}\n"
                   if q.get("utterance") else "")
                + f"\nCandidates:\n{listing}\n\n"
                'Output ONLY JSON: {"relevant": [<indices>]}')
            try:
                arr = extract_json(gemini_chat(prompt))
                picked_all += [chunk[j] for j in
                               (arr.get("relevant") or [])
                               if isinstance(j, int)
                               and 0 <= j < len(chunk)]
            except Exception as e:
                print(f"{n}/48 {qid} chunk@{c0} ERR {e}", flush=True)
                # leave chunk unjudged — rerun resumes it
                break
            time.sleep(1.5)
        else:
            rel.setdefault(qid, [])
            rel[qid] = sorted(set(rel[qid]) | set(picked_all))
            seen[qid] = sorted(judged | set(items))
            total_judged += len(items)
            print(f"{n}/48 {qid}: +{len(items)} judged, "
                  f"{len(picked_all)} relevant", flush=True)
        json.dump(rel, open(rel_path, "w"), ensure_ascii=False)
        json.dump(seen, open(seen_path, "w"), ensure_ascii=False)
    print(f"done, {total_judged} new judgments")


if __name__ == "__main__":
    main()
