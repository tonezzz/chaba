#!/usr/bin/env python3
"""Proof: implicit vs explicit context caching on Gemini generateContent.

Read-only, synthetic text only. No keys printed. No files uploaded.
Demonstrates:
  1) Implicit caching (default, Gemini 2.5+ generateContent): repeated identical
     prefix -> observe usage_metadata.cached_content_token_count / prompt_token_count.
  2) Explicit caching (Gemini 3/2.5 generateContent only, NOT Gemini 4/Interactions):
     client.caches.create -> generate_content with cached_content -> observe hit,
     then delete cache.

Env:
  GEMINI_API_KEY          required (or GOOGLE_API_KEY via SDK default)
  MODEL_IMPLICIT          default: gemini-3.8-flash
  MODEL_EXPLICIT          default: gemini-3.8-flash  (must support explicit caching)
  OUT                     default: /tmp/opencode/g4-context-cache-proof.json

Usage:
  PYTHONPATH=/tmp/opencode/ggenai GEMINI_API_KEY=... python3 scripts/voice-bench/g4-context-cache-proof.py
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

from google import genai
from google.genai import types

MODEL_IMPLICIT = os.environ.get("MODEL_IMPLICIT", "gemini-3.8-flash")

import re as _re
def _redact_err(x):
    s = str(x)
    s = _re.sub(r'AIza[0-9A-Za-z_\-]{20,}', '[REDACTED_KEY]', s)
    s = _re.sub(r'sk-[0-9A-Za-z_\-]{10,}', '[REDACTED_KEY]', s)
    s = _re.sub(r'AQ\.[0-9A-Za-z_\-]{10,}', '[REDACTED_KEY]', s)
    s = _re.sub(r'(GEMINI_API_KEY|GOOGLE_API_KEY)=[^\s\'"\\]+', r'\1=[REDACTED]', s)
    return s

MODEL_EXPLICIT = os.environ.get("MODEL_EXPLICIT", "gemini-3.8-flash")
OUT = os.environ.get("OUT", "/tmp/opencode/g4-context-cache-proof.json")

# Large stable prefix (>4096 tokens on Gemini 3/4 floors; keep synthetic/small).
SHARED_PREFIX = "\n".join(
    f"Policy {i}: Standard SLA response time is 4 hours for tier {i % 3 + 1} accounts. "
    "Escalate billing disputes above $5,000 to regional finance. "
    "All responses must cite the policy number."
    for i in range(1, 351)
)
SYSTEM_INSTRUCTION = "Answer policy questions concisely using only the manual."
QUESTIONS = [
    "What is the SLA response time? Cite policy number.",
    "Where do billing disputes above $5,000 go? Cite policy number.",
    "Which tier gets 4 hours? Cite policy number.",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def usage_dict(resp) -> dict:
    u = getattr(resp, "usage_metadata", None)
    if not u:
        return {}
    # generateContent fields
    return {
        "prompt_token_count": getattr(u, "prompt_token_count", None),
        "cached_content_token_count": getattr(u, "cached_content_token_count", None),
        "candidates_token_count": getattr(u, "candidates_token_count", None),
        "thoughts_token_count": getattr(u, "thoughts_token_count", None),
        "total_token_count": getattr(u, "total_token_count", None),
    }


def hit_rate(usage: dict) -> float | None:
    total = usage.get("prompt_token_count") or 0
    cached = usage.get("cached_content_token_count") or 0
    if not total:
        return None
    return round(cached / total, 4)


def run_implicit(client: genai.Client) -> dict:
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        temperature=0,
    )
    calls = []
    for i, q in enumerate(QUESTIONS, 1):
        t0 = time.monotonic()
        resp = client.models.generate_content(
            model=MODEL_IMPLICIT,
            contents=f"{SHARED_PREFIX}\n\nQuestion: {q}",
            config=config,
        )
        u = usage_dict(resp)
        calls.append({
            "call": i,
            "question": q,
            "elapsed_s": round(time.monotonic() - t0, 2),
            "text_preview": (resp.text or "")[:160],
            "usage": u,
            "cache_hit_rate": hit_rate(u),
        })
    return {
        "mode": "implicit_generate_content",
        "model": MODEL_IMPLICIT,
        "prefix_chars": len(SHARED_PREFIX),
        "calls": calls,
    }


def run_explicit(client: genai.Client) -> dict:
    result = {
        "mode": "explicit_generate_content",
        "model": MODEL_EXPLICIT,
        "prefix_chars": len(SHARED_PREFIX),
    }
    cache = None
    t0 = time.monotonic()
    try:
        cache = client.caches.create(
            model=MODEL_EXPLICIT,
            config=types.CreateCachedContentConfig(
                display_name="g4-context-cache-proof",
                system_instruction=SYSTEM_INSTRUCTION,
                contents=[SHARED_PREFIX],
                ttl="300s",
            ),
        )
        result["cache_create_elapsed_s"] = round(time.monotonic() - t0, 2)
        result["cache"] = {
            "name": cache.name,
            "model": getattr(cache, "model", None),
            "display_name": getattr(cache, "display_name", None),
            "expire_time": str(getattr(cache, "expire_time", None)),
            "usage_metadata": {
                "total_token_count": getattr(getattr(cache, "usage_metadata", None), "total_token_count", None),
            },
        }
        calls = []
        for i, q in enumerate(QUESTIONS, 1):
            t1 = time.monotonic()
            resp = client.models.generate_content(
                model=MODEL_EXPLICIT,
                contents=f"Question: {q}",
                config=types.GenerateContentConfig(cached_content=cache.name, temperature=0),
            )
            u = usage_dict(resp)
            calls.append({
                "call": i,
                "question": q,
                "elapsed_s": round(time.monotonic() - t1, 2),
                "text_preview": (resp.text or "")[:160],
                "usage": u,
                "cache_hit_rate": hit_rate(u),
            })
        result["calls"] = calls
        result["ok"] = True
    except Exception as e:
        result["ok"] = False
        result["error"] = f"{type(e).__name__}: {_redact_err(e)[:500]}"
    finally:
        if cache is not None:
            try:
                client.caches.delete(name=cache.name)
                result["cache_deleted"] = True
            except Exception as e:
                result["cache_deleted"] = False
                result["cache_delete_error"] = f"{type(e).__name__}: {_redact_err(e)[:200]}"
    return result


def main() -> None:
    client = genai.Client()
    report = {
        "schema": "g4-context-cache-proof",
        "schema_version": 1,
        "date": now_iso(),
        "key_printed": False,
        "notes": [
            "Implicit caching is default on Gemini 2.5+; explicit createCachedContent is Gemini 3/2.5 generateContent only.",
            "Gemini 4 / Interactions API: implicit only, no explicit cache objects.",
            "Check usage_metadata.cached_content_token_count vs prompt_token_count for hit evidence.",
        ],
        "implicit": None,
        "explicit": None,
    }
    try:
        report["implicit"] = run_implicit(client)
    except Exception as e:
        report["implicit"] = {"ok": False, "error": f"{type(e).__name__}: {_redact_err(e)[:500]}"}
    try:
        report["explicit"] = run_explicit(client)
    except Exception as e:
        report["explicit"] = {"ok": False, "error": f"{type(e).__name__}: {_redact_err(e)[:500]}"}

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {OUT}")
    for label in ("implicit", "explicit"):
        section = report.get(label) or {}
        calls = section.get("calls") or []
        rates = [c.get("cache_hit_rate") for c in calls]
        print(f"{label}: model={section.get('model')} ok={section.get('ok', bool(calls))} hit_rates={rates}")
        if section.get("error"):
            print(f"  error={section['error'][:200]}")


if __name__ == "__main__":
    main()
