#!/usr/bin/env python3
"""Shared Gemini generateContent caller for the chaba batch chain
(report/extract/distill scripts).

Default is a direct call to Google. Opting the whole chain onto the
LiteLLM gateway on idc03 is a pure env change — no code:

  GEMINI_BASE_URL  default https://generativelanguage.googleapis.com
                   set to the gateway base (http://100.102.134.91:4000)
                   or the routed path (.../v1beta) — both normalize the
                   same. Model-name aliases, ordered fallbacks, and the
                   per-key spend ledger then apply.
  GEMINI_API_KEY   Google AI key for direct calls; a LITELLM_KEY_*
                   virtual key (e.g. LITELLM_KEY_CHABA) when BASE_URL
                   points at the gateway.
  base_url_override  per-call gateway override for services that must not
                     change the process-wide GEMINI_BASE_URL.

Routing table / budgets: docs/ssot/infrastructure/ssot.llm-gateway.yml.
"""
from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.request

DIRECT_BASE = "https://generativelanguage.googleapis.com"

# 429s that are *not* transient. Retrying these just burns quota and hides
# the real operational fix (raise paid cap, wait for daily reset, fix key).
PERMANENT_429_MARKERS = (
    "monthly spending cap",
    "project spend cap",
    "spend cap",
    "exceeded its monthly",
    "billing",
    "insufficient quota",
    "free-models-per-day",
    "free-models-per-day-high-balance",
)


def _header(exc, name: str) -> str | None:
    h = exc.headers or {}
    return h.get(name) or h.get(name.lower())


def _error_body(exc) -> str:
    try:
        return exc.read().decode("utf-8", "replace")
    except Exception:
        return ""


def _permanent_429(code: int, body: str, exc) -> bool:
    if code != 429:
        return False
    low = body.lower()
    if any(m in low for m in PERMANENT_429_MARKERS):
        return True
    if _header(exc, "X-RateLimit-Remaining") == "0":
        return True
    # Bare RESOURCE_EXHAUSTED can be RPM/RPD; only treat explicit
    # permanent-cap markers / daily reset above as non-retryable.
    return False


def _retry_after_seconds(exc, attempt: int, base: float, cap: float) -> float:
    ra = _header(exc, "Retry-After")
    if ra:
        try:
            return max(0.0, float(ra))
        except ValueError:
            pass
    return min(cap, base * (2 ** attempt)) + random.uniform(0.0, base / 4)


def _is_gateway(base: str) -> bool:
    return not base.startswith(DIRECT_BASE)


def _gateway_api_key(key, base: str, gateway_key: str | None) -> str | None:
    if gateway_key:
        return gateway_key
    if key:
        return key
    if _is_gateway(base):
        return (os.environ.get("GEMINI_API_KEY_GATEWAY")
                or os.environ.get("LITELLM_KEY_CHABA")
                or os.environ.get("LITELLM_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY"))
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


def base_url() -> str:
    return os.environ.get("GEMINI_BASE_URL", DIRECT_BASE).rstrip("/")


def via_gateway() -> bool:
    return _is_gateway(base_url())


def endpoint(model: str, base_url_override: str | None = None) -> str:
    base = (base_url_override or base_url()).rstrip("/")
    if not base.endswith("/v1beta"):
        base += "/v1beta"
    return f"{base}/models/{model}:generateContent"


def _litellm_headers(base: str, tags, metadata) -> dict:
    """x-litellm-tags / x-litellm-metadata headers for gateway calls —
    how SpendLogs rows get lane/tool/job attribution (same header
    contract ada gemini_pool uses). Direct Google calls never see them."""
    if not _is_gateway(base.rstrip("/")):
        return {}
    h = {}
    if tags:
        h["x-litellm-tags"] = (tags if isinstance(tags, str)
                               else ",".join(str(t) for t in tags))
    if metadata:
        h["x-litellm-metadata"] = json.dumps(metadata)
    return h


def generate(prompt: str, model: str, *, key: str | None = None,
             generation_config: dict | None = None,
             timeout: int = 120, label: str = "gemini",
             base_url_override: str | None = None,
             max_attempts: int = 4,
             tags: str | list | None = None,
             litellm_metadata: dict | None = None,
             gateway_key: str | None = None) -> str | None:
    """One generateContent call -> text or None. Retries transient
    429/5xx with exponential backoff + jitter; permanent caps and budget
    errors fail fast with a printed reason.

    tags/litellm_metadata only take effect against a LiteLLM gateway
    base (env GEMINI_BASE_URL or base_url_override) — e.g.
    tags="service=news-digest,job=wp-news-digest,route=brief_th"."""
    base = (base_url_override or base_url()).rstrip("/")
    key = _gateway_api_key(key, base, gateway_key)
    if not key:
        print("GEMINI_API_KEY not set — cannot call model")
        return None
    body: dict = {"contents": [{"parts": [{"text": prompt}]}]}
    if generation_config:
        body["generationConfig"] = generation_config
    data = json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "x-goog-api-key": key,
               **_litellm_headers(base, tags, litellm_metadata)}
    if _is_gateway(base):
        headers["Authorization"] = f"Bearer {key}"
    attempts = max(1, int(max_attempts))
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(
                endpoint(model, base_url_override), data=data,
                headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                payload = json.loads(r.read())
            parts = (payload.get("candidates") or [{}])[0].get(
                "content", {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts).strip()
            return text or None
        except urllib.error.HTTPError as exc:
            code = exc.code
            detail = _error_body(exc)

            # Permanent caps are not retryable. Do not spam Google/OR/LiteLLM.
            if _permanent_429(code, detail, exc):
                print(f"  {label} HTTP {code} permanent cap — "
                      f"NOT retrying: {detail[:300]}")
                return None
            if code == 422 and ("budget" in detail.lower()
                               or "Budget" in detail):
                print(f"  {label} HTTP {code} budget exceeded — "
                      f"NOT retrying: {detail[:300]}")
                return None

            if (code == 429 or code in (500, 502, 503, 504)) \
                    and attempt + 1 < attempts:
                wait = _retry_after_seconds(exc, attempt, base=5.0, cap=120.0)
                print(f"  {label} HTTP {code} transient — "
                      f"retrying in {wait:.1f}s")
                time.sleep(wait)
                continue

            print(f"  {label} call failed: HTTP {code} {detail[:300]}")
            return None
        except (urllib.error.URLError, TimeoutError, OSError,
                ValueError) as exc:
            if attempt + 1 < attempts:
                wait = (min(120.0, 5.0 * (2 ** attempt))
                        + random.uniform(0.0, 1.25))
                print(f"  {label} {type(exc).__name__} — "
                      f"retrying in {wait:.1f}s")
                time.sleep(wait)
                continue
            print(f"  {label} call failed after {attempts} attempts: {exc}")
            return None
    return None


def generate_json(prompt: str, model: str, *, key: str | None = None,
                  timeout: int = 120, **kw) -> dict | None:
    """JSON-mode variant — asks for application/json and parses the
    reply. Raises ValueError on unparseable output (same failure surface
    as the callers this replaces). Extra kwargs (tags,
    litellm_metadata, ...) forward to generate()."""
    text = generate(
        prompt, model, key=key, timeout=timeout, **kw,
        generation_config={"response_mime_type": "application/json",
                           "temperature": 0.2})
    if text is None:
        return None
    return json.loads(text)
