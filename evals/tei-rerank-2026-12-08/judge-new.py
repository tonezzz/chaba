#!/usr/bin/env python3
"""judge-new.py — Gemini-judge relevance for NEW Thai eval queries.

Grades docs in the union of each query's top-10 across all rerank arms
present in ranks-*.json (incremental: already-judged docids are skipped,
so it can be re-run as more arms land). Same rubric/prompt shape as
scripts/ada/bge-hybrid-judged.py. Runs where GEMINI_API_KEY[_FREE] set
(idc03: ~/.config/secrets/gemini-keys.env).

State files in WORK dir:
  qrels-new-th.json        — {qid: [relevant docids]}
  qrels-new-th-seen.json   — {qid: [all judged docids]}
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

WORK = Path(__file__).resolve().parent
ARMS = ["vector", "tei-bge", "tei-gte", "bge-server"]
TOPN = 10
CHAT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
CHAT_URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
            "{model}:generateContent?key={key}")
KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_FREE", "")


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
    if not KEY:
        sys.exit("need GEMINI_API_KEY[_FREE]")
    queries = []
    for l in open(WORK / "queries50.jsonl"):
        q = json.loads(l)
        if q.get("new"):
            queries.append(q)
    text_of, meta_of = {}, {}
    for l in open(WORK / "docs.jsonl"):
        d = json.loads(l)
        if d.get("status") != "retracted":
            text_of[d["id"]] = (d.get("text") or "")
            meta_of[d["id"]] = d
    ranks = {}
    for arm in ARMS:
        p = WORK / f"ranks-{arm}.json"
        if p.exists():
            ranks[arm] = json.load(open(p))
    rel_path = WORK / "qrels-new-th.json"
    seen_path = WORK / "qrels-new-th-seen.json"
    rel = json.load(open(rel_path)) if rel_path.exists() else {}
    seen = json.load(open(seen_path)) if seen_path.exists() else {}

    for n, q in enumerate(queries, 1):
        qid = q["qid"]
        union = []
        for arm in ARMS:
            for i in (ranks.get(arm) or {}).get(qid) or []:
                if i not in union:
                    union.append(i)
        union = union[:50]  # 4 arms x top-10 = max 40
        judged = set(seen.get(qid) or [])
        items = [i for i in union
                 if i in text_of and i not in judged]
        if not items:
            continue
        listing = "\n\n".join(
            f"[{j}] bank={meta_of[i].get('bank', '')} "
            f"key={meta_of[i].get('key', '')}\n{text_of[i][:700]}"
            for j, i in enumerate(items))
        prompt = (
            "You are labeling retrieval candidates for a recall "
            "benchmark. A household voice assistant ran a memory "
            "search. Decide which candidate memory docs would "
            "actually help answer the user's need — topically "
            "relevant, not just sharing a word. When in doubt about "
            "a stale or trivially related doc, leave it out.\n\n"
            f"Search query: {q['query']!r}\n"
            + (f"User said: {q['utterance']!r}\n"
               if q.get("utterance") else "")
            + f"\nCandidates:\n{listing}\n\n"
            'Output ONLY JSON: {"relevant": [<indices>]}')
        try:
            arr = extract_json(gemini_chat(prompt))
            picked = {items[j] for j in (arr.get("relevant") or [])
                      if isinstance(j, int) and 0 <= j < len(items)}
            rel.setdefault(qid, [])
            rel[qid] = sorted(set(rel[qid]) | picked)
            seen[qid] = sorted(judged | set(items))
            print(f"{n}/{len(queries)} {qid}: +{len(items)} judged, "
                  f"{len(picked)} relevant", flush=True)
        except Exception as e:
            print(f"{n}/{len(queries)} {qid} ERR {e}", flush=True)
        json.dump(rel, open(rel_path, "w"), ensure_ascii=False)
        json.dump(seen, open(seen_path, "w"), ensure_ascii=False)
        time.sleep(2)
    print("done")


if __name__ == "__main__":
    main()
