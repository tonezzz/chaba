#!/usr/bin/env python3
"""Scaffold: uncached vs explicit-cached A/B for repeated-prefix generateContent.

Read-only, synthetic by default. No keys printed. For supported Gemini 3/2.5
generateContent models only (explicit cache not supported on Gemini 4/Interactions).

Input JSONL rows: {"id":"...", "suffix":"..."}  (suffix appended after stable prefix)
Env: GEMINI_API_KEY, MODEL (default gemini-3.8-flash), OUT, INPUT, TTL_SECONDS.
"""
from __future__ import annotations

import json, os, time
from datetime import datetime, timezone
from google import genai
from google.genai import types

MODEL = os.environ.get("MODEL", "gemini-3.8-flash")

import re as _re
def _redact_err(x):
    s = str(x)
    s = _re.sub(r'AIza[0-9A-Za-z_\-]{20,}', '[REDACTED_KEY]', s)
    s = _re.sub(r'sk-[0-9A-Za-z_\-]{10,}', '[REDACTED_KEY]', s)
    s = _re.sub(r'AQ\.[0-9A-Za-z_\-]{10,}', '[REDACTED_KEY]', s)
    s = _re.sub(r'(GEMINI_API_KEY|GOOGLE_API_KEY)=[^\s\'"\\]+', r'\1=[REDACTED]', s)
    return s

OUT = os.environ.get("OUT", "/tmp/opencode/g4-context-cache-ab.json")
INPUT = os.environ.get("INPUT", "")
TTL_SECONDS = int(os.environ.get("TTL_SECONDS", "300"))
SYSTEM = "Answer concisely using only the provided manual. Cite policy number."
PREFIX = "\n".join(
    f"Policy {i}: SLA 4h for tier {i%3+1}. Escalate billing disputes above $5000 to regional finance."
    for i in range(1, 351)
)
DEFAULT_ITEMS = [
    {"id": "q1", "suffix": "Question: What is the SLA response time? Cite policy number."},
    {"id": "q2", "suffix": "Question: Where do billing disputes above $5000 go? Cite policy number."},
    {"id": "q3", "suffix": "Question: Which tier gets 4 hours? Cite policy number."},
]


def load_items():
    if not INPUT:
        return DEFAULT_ITEMS
    items = []
    with open(INPUT, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def usage(resp):
    u = getattr(resp, "usage_metadata", None)
    return {
        "prompt_token_count": getattr(u, "prompt_token_count", None),
        "cached_content_token_count": getattr(u, "cached_content_token_count", None),
        "candidates_token_count": getattr(u, "candidates_token_count", None),
        "total_token_count": getattr(u, "total_token_count", None),
    } if u else {}


def call_uncached(client, item):
    t0 = time.monotonic()
    r = client.models.generate_content(
        model=MODEL,
        contents=f"{PREFIX}\n\n{item['suffix']}",
        config=types.GenerateContentConfig(system_instruction=SYSTEM, temperature=0),
    )
    return {"id": item["id"], "elapsed_s": round(time.monotonic()-t0,2), "usage": usage(r), "text": (r.text or "")[:200]}


def run(client, items):
    report = {"schema":"g4-context-cache-ab","date":datetime.now(timezone.utc).isoformat(),"model":MODEL,"key_printed":False,"items":len(items),"uncached":[],"explicit":[]}
    for it in items:
        try: report["uncached"].append(call_uncached(client, it))
        except Exception as e: report["uncached"].append({"id":it["id"],"error":f"{type(e).__name__}:{_redact_err(e)[:300]}"})
    cache = None
    try:
        cache = client.caches.create(model=MODEL, config=types.CreateCachedContentConfig(display_name="g4-context-cache-ab", system_instruction=SYSTEM, contents=[PREFIX], ttl=f"{TTL_SECONDS}s"))
        report["cache_name"] = cache.name
        for it in items:
            t0 = time.monotonic()
            try:
                r = client.models.generate_content(model=MODEL, contents=item["suffix"], config=types.GenerateContentConfig(cached_content=cache.name, temperature=0))
                report["explicit"].append({"id":it["id"],"elapsed_s":round(time.monotonic()-t0,2),"usage":usage(r),"text":(r.text or "")[:200]})
            except Exception as e:
                report["explicit"].append({"id":it["id"],"error":f"{type(e).__name__}:{_redact_err(e)[:300]}"})
    except Exception as e:
        report["explicit_error"] = f"{type(e).__name__}:{_redact_err(e)[:400]}"
    finally:
        if cache:
            try: client.caches.delete(name=cache.name); report["cache_deleted"]=True
            except Exception as e: report["cache_deleted"]=False; report["cache_delete_error"]=_redact_err(e)[:200]
    return report


def main():
    items = load_items()
    report = run(genai.Client(), items)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT,"w",encoding="utf-8") as f: json.dump(report,f,indent=2)
    print("wrote", OUT)
    for arm in ("uncached","explicit"):
        rows = report.get(arm,[])
        hits = [r.get("usage",{}).get("cached_content_token_count") for r in rows]
        print(arm, "cached_tokens", hits)

if __name__ == "__main__":
    main()
