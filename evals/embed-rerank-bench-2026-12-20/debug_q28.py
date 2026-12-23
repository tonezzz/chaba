#!/usr/bin/env python3
"""debug_q28.py — dump the raw Gemini response for q28 chunk 0."""
import importlib.util
import json
import sys
from pathlib import Path

WORK = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("j", WORK / "judge.py")
j = importlib.util.module_from_spec(spec)
spec.loader.exec_module(j)

queries = {q["qid"]: q for q in
           (json.loads(l) for l in open(WORK / "queries.jsonl")
            if l.strip())}
text_of, meta = {}, {}
for l in open(WORK / "docs.jsonl"):
    d = json.loads(l)
    if d.get("status") != "retracted":
        text_of[d["id"]] = d.get("text") or ""
        meta[d["id"]] = d
pools = json.load(open(WORK / "pools-dense.json"))

qid = sys.argv[1] if len(sys.argv) > 1 else "q28"
start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
chunk_n = int(sys.argv[3]) if len(sys.argv) > 3 else 18
q = queries[qid]
ids = [i for i, _ in pools[qid]["dense"]][start:start + chunk_n]
listing = "\n\n".join(
    f"[{n}] bank={meta[i].get('collection', '')} "
    f"key={meta[i].get('key', '')}\n{text_of[i][:700]}"
    for n, i in enumerate(ids))
prompt = (
    "You are labeling retrieval candidates for a recall benchmark. "
    "A household voice assistant ran a memory search. Decide which "
    "candidate memory docs would actually help answer the user's "
    "need — topically relevant, not just sharing a word. When in "
    "doubt about a stale or trivially related doc, leave it out.\n\n"
    f"Search query: {q['query']!r}\n"
    + (f"User said: {q.get('utterance')!r}\n"
       if q.get("utterance") else "")
    + f"\nCandidates:\n{listing}\n\n"
    'Output ONLY JSON: {"relevant": [<indices>]}')
txt = j.gemini_chat(prompt)
print("=== RAW RESPONSE ===")
print(txt[:4000])
