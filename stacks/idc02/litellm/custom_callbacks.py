"""Pre-call hooks for LiteLLM proxy on idc03.

1. Groq rejects reasoning_content/reasoning echoed back in assistant messages
   (upstream bug BerriAI/litellm#47931 — strip on request side for groq-* groups).
2. Cloudflare Workers AI chat-completions only accepts `content` as a plain
   string (or legacy `prompt`), while OpenAI-compatible clients (opencode,
   @ai-sdk) send content as an array of parts. For `cf-*` model groups we
   flatten all-text part arrays into a single string and ensure every message
   carries a `content` field. Non-text parts are left untouched.
3. Response-cache gate (cards litellm-response-cache-pilot,
   litellm-cache-prod-enable, litellm-cache-stage2-chat-local): with
   litellm_settings.cache enabled the router injects caching=True into
   every call, so this hook strips cache read AND write for every model
   outside the staged _CACHEABLE_MODELS set (cache-pilot pilot alias +
   classify/summary job classes + chat-local batch lane).
"""
from litellm.integrations.custom_logger import CustomLogger

_TEXT_PART_TYPES = {"text", "input_text", "output_text"}


def _flatten_content(content):
    """Return flattened string for all-text part lists, else original value."""
    if not isinstance(content, list):
        return content
    texts = []
    for part in content:
        if isinstance(part, dict):
            ptype = part.get("type")
            if ptype in _TEXT_PART_TYPES and isinstance(part.get("text"), str):
                texts.append(part["text"])
                continue
            if ptype is None and isinstance(part.get("text"), str):
                texts.append(part["text"])
                continue
        # non-text part (image, tool_use, ...) — cannot flatten safely
        return content
    return "\n".join(texts)


class _GroqReasoningStrip(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        if "groq" not in str(data.get("model", "")):
            return data
        for m in data.get("messages") or []:
            if isinstance(m, dict):
                m.pop("reasoning_content", None)
                m.pop("reasoning", None)
        return data


class _CFContentFlatten(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        if call_type != "acompletion":
            return data
        if not str(data.get("model", "")).startswith("cf-"):
            return data
        for m in data.get("messages") or []:
            if not isinstance(m, dict):
                continue
            m["content"] = _flatten_content(m.get("content"))
            if m.get("content") is None:
                m["content"] = ""
        return data


class _ResponseCacheGate(CustomLogger):
    """Per-model response-cache gate for the staged cache rollout.

    litellm_settings.cache: true makes litellm.cache exist, which flips the
    router's cache_responses=True and injects caching=True into EVERY routed
    call (litellm 1.112.x router_rust sets "caching" before **kwargs, so a
    request-level caching:false wins). Job classes are session- or
    judge-sensitive and must never serve a stale response, so this hook
    forces caching off for every model outside _CACHEABLE_MODELS:

    - data["caching"] = False        -> _caching_requested() is False -> no read
    - data["cache"] = {no-cache,no-store} -> also blocks the write path
      (should_store_result_in_cache only honors cache.no-store, NOT
      caching:false — without it every fleet response would still be
      stored in the in-memory cache and waste the bounded 200-slot budget)

    Cacheable requests pass through untouched: the router's injected
    caching=True applies and a caller may still opt out per-request.
    Staged order per ssot.llm-gateway.yml response_cache: classify+summary
    enabled 2026-12-07 (card litellm-cache-prod-enable); chat-local
    enabled 2026-12-09 stage-2 (card litellm-cache-stage2-chat-local)
    after the 24-48h readout approved it; bench stays OUT — benchmark
    probe duplicates would contaminate latency/quality measurement;
    chat/tool-call/agent-local/eval-judge/voice-aux are NEVER cacheable
    without a per-request opt-in design (session corruption / judge
    independence).
    """

    _CACHEABLE_MODELS = frozenset({"cache-pilot", "classify", "summary", "chat-local"})

    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        if str(data.get("model", "")) in self._CACHEABLE_MODELS:
            return data
        data["caching"] = False
        data["cache"] = {"no-cache": True, "no-store": True}
        return data


proxy_handler_instance = _GroqReasoningStrip()
cf_content_handler_instance = _CFContentFlatten()
cache_gate_handler_instance = _ResponseCacheGate()
