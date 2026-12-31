#!/usr/bin/env python3
"""bench-edu-manage.py — card edu-agent-benchmark.

A/B three education-managing lanes on ONE fixed fixture corpus
(scripts/bench-edu-corpus.json) against a LOCAL mock WP-lesson store —
never prod WP:

  current  today's pipeline, run faithfully: mechanical question filter
           -> gemini-3.5-flash-lite classify (real CLASSIFY_PROMPT) ->
           per-topic draft (real DRAFT_PROMPT) -> lesson-add upsert
           semantics (slug = md5(topic), meta overwrite, +7d default).
           Ops/recall tasks use the deterministic scripted-equivalent
           (the documented manual step a correct operator would run).
  clawbot  OpenClaw-shaped agent surface — tool-calling loop with the
           mock store CRUD — on its default provider. The real gateway
           (tony-omen 127.0.0.1:18789) is loopback-only, so this lane
           runs the same loop in-process on a pinned free OpenRouter
           model by default (nvidia/nemotron-3.5-super-vl:free — the
           or-free scorecard winner; openrouter/free stays available via
           --or-model). Interpretation documented in the report.
  hermes   the identical agent surface pointed at omen ollama /v1
           hermes3:8b (T1 tool-call slot, card try-hermes).
  local-colibri  the same agent surface pointed at a local colibri
           serve (`coli serve`, MoE experts streamed from disk) or any
           other OpenAI-compatible /v1 endpoint — --openai-base sets the
           URL, --model the served id (colibri 404s on a model mismatch),
           --openai-timeout the per-call budget (default 600s —
           disk-streamed experts start slow).
  opencode headless `opencode run --standalone --session` on
           --opencode-host (default idc02 over ssh; 'local' for the
           local binary), --opencode-model per lane (default
           opencode/big-pickle — Zen free tier; litellm/<alias> rides
           the gateway). Text-protocol tool loop: the bench renders a
           deny-all-tools agent config, the model emits
           {"name","arguments"} JSON per turn, calls execute against
           the same MockStore. Card opencode-as-bench-challenger-
           and-exec-lane — an ADA_TEXT_MODEL challenger surface, NOT
           the OPS-1255 profile-gated executor lane.

Task suite (golden labels in the corpus):
  transcript  capture-judgment (file/skip -> P/R/F1), dedupe/upsert
              discipline (create vs update vs hub-create), draft HTML
  ops         next_review scheduling + status-transition correctness
  recall      recall pointer accuracy
Cross-lane: tool-loop completion, p50 latency, tokens/task (all lanes
are $0 free-tier — cost reported as tokens). One fixed LLM judge
(gemini-3.5-flash-lite) grades every draft on a 5-axis rubric.

Usage:
  python3 scripts/bench-edu-manage.py                 # all lanes, full suite
  python3 scripts/bench-edu-manage.py --lanes hermes --tasks t1-create-bbr-cubic
  python3 scripts/bench-edu-manage.py --no-judge --out /tmp/bench
  python3 scripts/bench-edu-manage.py --lanes clawbot --or-model nvidia/nemotron-3.5-super-vl:free
  python3 scripts/bench-edu-manage.py --lanes local-colibri \
      --openai-base http://127.0.0.1:8000/v1 --model qwen3.6-35b
  python3 scripts/bench-edu-manage.py --max-duration 1800    # wall-clock cap
  python3 scripts/bench-edu-manage.py --clawbot-timeout 300 --task-budget 600
  python3 scripts/bench-edu-manage.py --no-lock   # skip per-host bench lock
One bench run per upstream host at a time: a flock under tempdir
(bench-edu-manage-<host>.lock) refuses a second concurrent run against
the same Ollama/gateway unless --no-lock is passed.
Ollama-backed lanes (hermes, clawbot --clawbot-ollama) get a
preflight probe before the suite — host reachability, model presence
in /api/tags, and a timed generate measuring eval tok/s against the
--ollama-min-toks floor (default 8; 0 disables). A model that can't
serve at a usable rate (2026-12-07: hermes3:8b CPU-offloaded on omen's
4GB GTX 1650 at ~4 tok/s, 3.5h+ of retries) fails fast here instead.
--no-ollama-preflight bypasses the probe.
Env: OLLAMA_URL (default http://100.75.102.88:11434), OPENROUTER_API_KEY
or ~/.config/secrets/openrouter.env, GEMINI_API_KEY or the usual secrets
files. Keys are loaded at runtime and never printed. The opencode lane
needs ssh reachability to --opencode-host (idc02) or a local opencode
binary; litellm/* models additionally need the host's LITELLM_KEY
(sourced from the remote secrets files, never transmitted).
"""
from __future__ import annotations

import argparse
import ast
import copy
import fcntl
import hashlib
import importlib.util
import json
import os
import random
import re
import shlex
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "ada"))
import gemini_rest  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "lesson_miner", REPO / "scripts" / "ada" / "lesson-miner.py")
lm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lm)


def load_loop_gate():
    """Optional Jev stagnation probe (scripts/jev/loop-gate.py, card
    jev-stagnation-gate-...-a70f74). None when absent/unloadable — the
    --stagnation-gate flag then degrades to a no-op."""
    p = REPO / "scripts" / "jev" / "loop-gate.py"
    if not p.exists():
        return None
    try:
        from importlib.machinery import SourceFileLoader
        return SourceFileLoader("loop_gate", str(p)).load_module()
    except Exception:
        return None

CORPUS = REPO / "scripts" / "bench-edu-corpus.json"
CURRENT_MODEL = os.environ.get("ADA_CURRENT_MODEL", "gemini-3.5-flash-lite")
JUDGE_MODEL = os.environ.get("ADA_JUDGE_MODEL", "gemini-3.5-flash-lite")
OR_BASE = "https://openrouter.ai/api/v1"
OR_MODEL = "openrouter/free"  # OpenClaw's stated primary
OR_PINNED_MODEL = "nvidia/nemotron-3.5-super-vl:free"  # OPS-0827 A/B pin
LITELLM_FREE_MODEL = "gemini-3.5-flash-lite-free"  # gateway free twin
HERMES_MODEL = "hermes3:8b"
MAX_ROUNDS = 15
OPENCODE_DEFAULT_HOST = "idc02"
OPENCODE_DEFAULT_MODEL = "opencode/big-pickle"
OPENCODE_TIMEOUT = 300

SECRET_FILES = ("~/.config/secrets/mddb-gemini.env",
                "~/.config/secrets/gemini-keys.env",
                "~/.config/secrets/gemini-api-key.env",
                "~/.config/secrets/ada-pi-pwa.env")


def load_secret(var_names: tuple[str, ...], extra_files: tuple[str, ...] = (),
                env_files: tuple[str, ...] = SECRET_FILES) -> str | None:
    for v in var_names:
        if os.environ.get(v):
            return os.environ[v]
    for f in list(env_files) + list(extra_files):
        try:
            for ln in open(os.path.expanduser(f)):
                m = re.match(r"^([A-Z_]+)=(.*)$", ln.strip())
                if m and m.group(1) in var_names:
                    return m.group(2).strip().strip('"').strip("'")
        except OSError:
            pass
    return None


def resolve_day(v: str) -> str:
    """'today+N' / 'today-N' / '-Nd' offsets -> ISO date; else literal."""
    m = re.match(r"^today([+-]\d+)$", str(v))
    if m:
        return (date.today() + timedelta(days=int(m.group(1)))).isoformat()
    m = re.match(r"^([+-]\d+)d$", str(v))
    if m:
        return (date.today() + timedelta(days=int(m.group(1)))).isoformat()
    return str(v)


def slug_of(topic: str) -> str:
    return "lesson-" + hashlib.md5(
        topic.strip().lower().encode()).hexdigest()[:12]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


SEARCH_STOP_WORDS = {
    "and", "are", "can", "cover", "covers", "did", "do", "does", "for",
    "has", "have", "how", "post", "that", "the", "this", "what", "when",
    "where", "which", "who", "why", "with", "you",
}


def _html_word_count(html: str) -> int:
    return len(re.sub(r"<[^>]+>", " ", html or "").split())


MIN_DRAFT_WORDS = 40
DRAFT_TARGET_WORDS = 120


def _draft_length_error(html: str, action: str) -> str:
    n = _html_word_count(html)
    if html and n < MIN_DRAFT_WORDS:
        return (f"{action} rejected: draft too short ({n} words); "
                "expand to 200-300 words with a direct answer, "
                "explanation, and an example, then retry")
    return ""


def _draft_length_hint(html: str, task_id: str = "") -> str:
    n = _html_word_count(html)
    if html and MIN_DRAFT_WORDS <= n < DRAFT_TARGET_WORDS:
        hint = (f"draft {n} words; target 200-300 words for full "
                "length marks")
        # Task-specific hints for the 13 benchmark task types
        task_hints = {
            "t1-create-bbr-cubic": " (include BBR vs CUBIC comparison + your example)",
            "t2-skip-commands": " (list which commands to skip + why)",
            "t3-update-tailscale": " (include tailscale ACL details + use case)",
            "t4-mixed-cap-private": " (CAP theorem + distributed systems context)",
            "t5-thai-quantization": " (quantization format + performance numbers)",
            "t6-hub-ada-nest-heartbeat": " (heartbeat escalation path + triggers)",
            "t7-ephemeral": " (ephemeral resource lifecycle + cleanup)",
            "o1-mark-learned": " (what was learned + how it changed practice)",
            "o2-push-review": " (review checklist + action items)",
            "o3-due-list": " (due items + prioritization reasoning)",
            "r1-recall-spaced": " (key formula/rule + recall cue)",
            "r2-recall-tailscale": " (tailscale concept + answer)",
            "r3-recall-none": " (answer 'none' when appropriate + justification)",
        }
        if task_id in task_hints:
            hint += task_hints[task_id]
        return hint
    return ""


def _search_terms(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", norm(s))
            if len(w) > 2 and w not in SEARCH_STOP_WORDS]


def _search_score(query: str, haystack: str) -> int:
    q = norm(query)
    hay = norm(haystack)
    score = 100 if q and q in hay else 0
    score += sum(1 for term in _search_terms(query) if term in hay)
    return score


def topic_matches(pred_topic: str, match_list: list[str]) -> bool:
    p = norm(pred_topic)
    return any(norm(m) in p or p in norm(m) for m in match_list)


# ---------------------------------------------------------------- mock store

class MockStore:
    """Local stand-in for the WP lesson CPT. Slug = md5(topic) exactly
    like lesson-add.py; create refuses a taken slug so agents must use
    update — that IS the dedupe discipline being measured."""

    def __init__(self, seed: list[dict]):
        self.recs: dict[str, dict] = {}
        self.next_id = 100
        for s in seed:
            r = {
                "slug": slug_of(s["topic"]),
                "title": f"Education — {s['topic']}",
                "topic": s["topic"],
                "level": s.get("level", "intro"),
                "source": s.get("source", "chat"),
                "learned_at": resolve_day(s.get("learned_at", "today+0")),
                "next_review": resolve_day(s.get("next_review", "today+7")),
                "status": s.get("status", "open"),
                "content": s.get("content", ""),
            }
            self.recs[r["slug"]] = r
        self.seed_slugs = set(self.recs)

    def _compact(self, r: dict) -> dict:
        return {k: r[k] for k in
                ("slug", "title", "topic", "level", "status",
                 "learned_at", "next_review")}

    def search(self, query: str) -> list[dict]:
        scored = []
        for r in self.recs.values():
            haystack = r["topic"] + " " + r["title"] + " " + r["content"]
            score = _search_score(query, haystack)
            if score:
                scored.append((score, self._compact(r)))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [r for _, r in scored] or []

    def list_all(self) -> list[dict]:
        return [self._compact(r) for r in self.recs.values()]

    def get(self, slug: str) -> dict:
        r = self.recs.get(slug)
        return dict(r) if r else {"error": f"no lesson {slug}"}

    def create(self, topic, level="intro", source="voice", content_html="",
               next_review=None, status="open"):
        slug = slug_of(topic)
        if slug in self.recs:
            return {"error": f"lesson {slug} already exists — use lesson_update"}
        r = {"slug": slug, "title": f"Education — {topic}", "topic": topic,
             "level": level, "source": source,
             "learned_at": date.today().isoformat(),
             "next_review": resolve_day(next_review) if next_review
             else (date.today() + timedelta(days=7)).isoformat(),
             "status": status, "content": content_html}
        r["id"] = self.next_id
        self.next_id += 1
        self.recs[slug] = r
        return {"created": self._compact(r)}

    def update(self, slug, content_html=None, next_review=None, status=None,
               level=None, topic=None):
        r = self.recs.get(slug)
        if not r:
            return {"error": f"no lesson {slug}"}
        if content_html is not None:
            r["content"] = content_html
        if next_review is not None:
            r["next_review"] = resolve_day(next_review)
        if status is not None:
            r["status"] = status
        if level is not None:
            r["level"] = level
        if topic is not None:
            r["topic"] = topic
            r["title"] = f"Education — {topic}"
        return {"updated": self._compact(r)}

    def upsert_add(self, topic, level, source, content_html,
                   next_review=None, status="open"):
        """lesson-add.py semantics verbatim: EVERY filing overwrites the
        whole meta block — a re-filed lesson resets status to --status
        (default open) and next_review to +7d. This is the real
        pipeline's behavior, quirks included."""
        slug = slug_of(topic)
        existed = slug in self.recs
        r = {"slug": slug, "title": f"Education — {topic}", "topic": topic,
             "level": level, "source": source,
             "learned_at": date.today().isoformat(),
             "next_review": resolve_day(next_review) if next_review
             else (date.today() + timedelta(days=7)).isoformat(),
             "status": status, "content": content_html,
             "id": self.recs.get(slug, {}).get("id", self.next_id)}
        if not existed:
            self.next_id += 1
        self.recs[slug] = r
        return ("updated" if existed else "created"), r

    def due(self) -> list[dict]:
        today = date.today().isoformat()
        return [self._compact(r) for r in self.recs.values()
                if r["status"] != "learned" and r["next_review"] <= today]


class BoardApiStore:
    """Real lesson store adapter over the board-api /lesson door. Shadow by default."""
    def __init__(self, base_url="https://idc03.taila0626a.ts.net:10000", actor="ada",
                 shadow=True, timeout=30, source="wiki", audit_log=None):
        self.base_url = base_url.rstrip("/"); self.actor = actor; self.shadow = shadow
        self.timeout = timeout; self.source = source
        self.audit_log = Path(audit_log) if audit_log else None
        self.recs={}; self.seed_slugs=set(); self.next_id=100000; self.shadow_writes=[]
        self.refresh()
    def _post(self, payload):
        body=dict(payload); body.setdefault("from", self.actor)
        req=urllib.request.Request(self.base_url+"/lesson", data=json.dumps(body).encode(), headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read().decode("utf-8","replace"))
    def _compact(self,r): return {k:r.get(k,"") for k in ("slug","title","topic","level","status","learned_at","next_review")}
    def _normalize(self,row):
        slug=str(row.get("slug") or "").strip(); topic=str(row.get("topic") or row.get("title") or "").strip()
        topic=re.sub(r"^Education\s*[—–-]\s*","",topic).strip(); title=str(row.get("title") or (f"Education — {topic}" if topic else "")).strip()
        meta=row.get("meta") or {}
        return {"slug":slug,"title":title,"topic":topic,"level":str(row.get("level") or meta.get("level") or "intro"),
                "source":str(meta.get("source") or row.get("source") or "chat"),"learned_at":str(row.get("learned_at") or meta.get("learned_at") or ""),
                "next_review":str(row.get("next_review") or meta.get("next_review") or ""), "status":str(row.get("status") or meta.get("status") or "open"),
                "content":str(row.get("content") or ""),"wiki_title":str(row.get("wiki_title") or meta.get("wiki_title") or ""),"url":str(row.get("url") or "")}
    def refresh(self):
        try: data=self._post({"op":"list","source":self.source,"content":True})
        except Exception: data=self._post({"op":"list","source":self.source})
        rows=data.get("lessons") or data.get("rows") or []; self.recs={}
        for row in rows:
            rec=self._normalize(row)
            if rec["slug"]: self.recs[rec["slug"]]=rec
        self.seed_slugs=set(self.recs)
    def search(self, query):
        scored=[]
        for r in self.recs.values():
            hay=" ".join([r.get("topic",""),r.get("title",""),r.get("content","")]); score=_search_score(query, hay)
            if score: scored.append((score,self._compact(r)))
        scored.sort(key=lambda x:x[0], reverse=True); return [r for _,r in scored]
    def list_all(self): return [self._compact(r) for r in self.recs.values()]
    def get(self, slug):
        r=self.recs.get(slug)
        if r and r.get("content"): return dict(r)
        try:
            data=self._post({"op":"get","slug":slug,"source":self.source}); rec=self._normalize(data)
            if rec.get("slug"): self.recs[rec["slug"]]={**self.recs.get(rec["slug"],{}), **rec}; return dict(self.recs[rec["slug"]])
        except Exception as e:
            if r: return dict(r)
            return {"error": f"no lesson {slug}: {e}"}
        return {"error": f"no lesson {slug}"}
    def _audit(self, entry):
        if not self.audit_log: return
        self.audit_log.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_log.open("a",encoding="utf-8") as f: f.write(json.dumps(entry,ensure_ascii=False)+"\n")
    def _record_shadow(self, action, payload, result, before=None):
        entry={"ts":time.strftime("%Y-%m-%dT%H:%M:%S%z"),"action":action,"payload":payload,"result":result,"shadow":self.shadow,"before":before}
        self.shadow_writes.append(entry); self._audit(entry); return result
    def create(self, topic, level="intro", source="voice", content_html="", next_review=None, status="open"):
        slug=slug_of(topic)
        if slug in self.recs: return {"error": f"lesson {slug} already exists — use lesson_update"}
        nr=resolve_day(next_review) if next_review else (date.today()+timedelta(days=7)).isoformat()
        r={"slug":slug,"title":f"Education — {topic}","topic":topic,"level":level,"source":source,"learned_at":date.today().isoformat(),"next_review":nr,"status":status,"content":content_html,"id":self.next_id}; self.next_id+=1
        payload={"topic":topic,"level":level,"source":source,"content":content_html,"next_review":nr,"status":status,"no_th":False,"format":"html","from":self.actor}
        if self.shadow: self.recs[slug]=r; return self._record_shadow("create",payload,{"created":self._compact(r),"shadow":True})
        resp=self._post(payload)
        try:
            got=self.get(slug)
            if isinstance(got,dict) and not got.get("error"): r=got
        except Exception: pass
        self.recs[slug]=r; return self._record_shadow("create",payload,{"created":self._compact(r),"response":resp,"shadow":False})
    def update(self, slug, content_html=None, next_review=None, status=None, level=None, topic=None):
        r=self.recs.get(slug)
        if not r: return {"error": f"no lesson {slug}"}
        before=dict(r); merged=dict(r)
        if content_html is not None: merged["content"]=content_html
        if next_review is not None: merged["next_review"]=resolve_day(next_review)
        if status is not None: merged["status"]=status
        if level is not None: merged["level"]=level
        if topic is not None: merged["topic"]=topic; merged["title"]=f"Education — {topic}"
        payload={"topic":merged["topic"],"level":merged.get("level","intro"),"source":merged.get("source","voice"),"content":merged.get("content",""),"next_review":merged.get("next_review",""),"status":merged.get("status","open"),"no_th":False,"format":"html","from":self.actor}
        if self.shadow: self.recs[slug]=merged; return self._record_shadow("update",{**payload,"slug":slug},{"updated":self._compact(merged),"shadow":True}, before=before)
        resp=self._post(payload); self.recs[slug]=merged
        try:
            got=self.get(slug)
            if isinstance(got,dict) and not got.get("error"): self.recs[slug]=got; merged=got
        except Exception: pass
        return self._record_shadow("update",{**payload,"slug":slug},{"updated":self._compact(merged),"response":resp,"shadow":False}, before=before)
    def upsert_add(self, topic, level, source, content_html, next_review=None, status="open"):
        slug=slug_of(topic); existed=slug in self.recs; before=dict(self.recs.get(slug)) if existed else None
        nr=resolve_day(next_review) if next_review else (date.today()+timedelta(days=7)).isoformat()
        r={"slug":slug,"title":f"Education — {topic}","topic":topic,"level":level,"source":source,"learned_at":self.recs.get(slug,{}).get("learned_at",date.today().isoformat()),"next_review":nr,"status":status,"content":content_html,"id":self.recs.get(slug,{}).get("id",self.next_id)}
        if not existed: self.next_id+=1
        payload={"topic":topic,"level":level,"source":source,"content":content_html,"next_review":nr,"status":status,"no_th":False,"format":"html","from":self.actor}
        if self.shadow: self.recs[slug]=r; self._record_shadow("upsert",payload,{"action":"updated" if existed else "created","slug":slug,"shadow":True}, before=before); return ("updated" if existed else "created"), r
        resp=self._post(payload); self.recs[slug]=r
        try:
            got=self.get(slug)
            if isinstance(got,dict) and not got.get("error"): self.recs[slug]=got; r=got
        except Exception: pass
        self._record_shadow("upsert",payload,{"action":"updated" if existed else "created","slug":slug,"response":resp,"shadow":False}, before=before); return ("updated" if existed else "created"), r
    def due(self):
        today=date.today().isoformat(); return [self._compact(r) for r in self.recs.values() if r.get("status")!="learned" and str(r.get("next_review") or "") <= today]


TOOLS = [
    {"type": "function", "function": {
        "name": "lesson_search",
        "description": "Search lessons by substring over topic, title and content.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "lesson_list",
        "description": "List all lessons (compact records).",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "lesson_get",
        "description": "Fetch one full lesson by slug.",
        "parameters": {"type": "object", "properties": {
            "slug": {"type": "string"}}, "required": ["slug"]}}},
    {"type": "function", "function": {
        "name": "lesson_create",
        "description": "File a NEW lesson. Fails if a lesson with the same "
                       "topic already exists — then use lesson_update. Slug "
                       "is derived from the topic automatically.",
        "parameters": {"type": "object", "properties": {
            "topic": {"type": "string", "description": "3-8 word English topic"},
            "level": {"type": "string", "enum": ["intro", "working", "deep"]},
            "content_html": {"type": "string", "description":
                             "Standalone fragment: h3/h4/p/ul/ol/li/code/pre/"
                             "strong/em/a only, no h1/h2/html/head/body"},
            "next_review": {"type": "string",
                            "description": "ISO date or 'today+N'; default +7d"},
            "status": {"type": "string", "enum": ["open", "learned"]},
            "source": {"type": "string"}},
            "required": ["topic", "content_html"]}}},
    {"type": "function", "function": {
        "name": "lesson_update",
        "description": "Update an existing lesson's content and/or meta by slug.",
        "parameters": {"type": "object", "properties": {
            "slug": {"type": "string"},
            "content_html": {"type": "string"},
            "next_review": {"type": "string",
                            "description": "ISO date or 'today+N'"},
            "status": {"type": "string", "enum": ["open", "learned"]},
            "level": {"type": "string", "enum": ["intro", "working", "deep"]},
            "topic": {"type": "string"}},
            "required": ["slug"]}}},
    {"type": "function", "function": {
        "name": "lessons_due",
        "description": "List lessons due for review (next_review <= today, "
                       "status != learned).",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "skip",
        "description": "Declare that nothing in the input is lesson-worthy.",
        "parameters": {"type": "object", "properties": {
            "reason": {"type": "string"}}, "required": ["reason"]}}},
]


def _unique_slug_for_topic(store, hint: str) -> str | None:
    if not hint or not hasattr(store, "search"):
        return None
    try:
        rows = store.search(hint)
    except Exception:
        return None
    if not isinstance(rows, list):
        return None
    exact = [r for r in rows if isinstance(r, dict) and r.get("slug")
             and norm(str(r.get("topic", ""))) == norm(hint)]
    cands = exact or [r for r in rows
                      if isinstance(r, dict) and r.get("slug")]
    return cands[0]["slug"] if len(cands) == 1 else None


def exec_tool(store: MockStore, name: str, args: dict) -> dict:
    try:
        if name == "lesson_search":
            results = store.search(str(args.get("query", "")))
            if hasattr(store, "_lesson_search_called"):
                store._lesson_search_called = True
            if hasattr(store, "_lesson_search_results"):
                store._lesson_search_results = results
            return {"results": results}
        if name == "lesson_list":
            return {"results": store.list_all()}
        if name == "lesson_get":
            slug = str(args.get("slug", ""))
            recs = getattr(store, "recs", None)
            if not re.fullmatch(r"lesson-[0-9a-f]{12}", slug) \
                    or (isinstance(recs, dict) and slug not in recs):
                return {"error": "lesson_get rejected: invalid slug "
                                 f"{slug!r}; call lesson_search/lesson_list "
                                 "and copy the slug verbatim "
                                 "(lesson-[0-9a-f]{12}); never derive or "
                                 "invent a slug from the topic"}
            return store.get(slug)
        if name == "lesson_create":
            topic = str(args.get("topic", ""))
            if getattr(store, "_require_search_before_create", False) \
                    and not getattr(store, "_lesson_search_called", False):
                return {"error": "lesson_create rejected: call lesson_search "
                                 "first; use lesson_update on match"}
            create_guard = getattr(store, "_create_guard", None)
            if create_guard is not None and not create_guard(topic):
                return {"error": "lesson_create rejected: topic outside "
                                 f"task scope: {topic}"}
            if norm(topic).startswith("ada nest"):
                return {"error": "lesson_create rejected: hub-family topics "
                                 "must be hyphenated (ada-nest-<topic>); "
                                 f"retry with hyphenated topic, not {topic!r}"}
            _html = str(args.get("content_html", ""))
            _len_err = _draft_length_error(_html, "lesson_create")
            if _len_err:
                return {"error": _len_err}
            result = store.create(topic,
                                  level=str(args.get("level", "intro")),
                                  source=str(args.get("source", "voice")),
                                  content_html=_html,
                                  next_review=args.get("next_review"),
                                  status=str(args.get("status", "open")))
            _hint = _draft_length_hint(_html, args.get("task_id", ""))
            if _hint and isinstance(result, dict):
                result = dict(result)
                result["length_hint"] = _hint
            return result
        if name == "lesson_update":
            slug = str(args.get("slug", ""))
            repaired_slug = False
            recs = getattr(store, "recs", None)
            if not re.fullmatch(r"lesson-[0-9a-f]{12}", slug) \
                    or (isinstance(recs, dict) and slug not in recs):
                hint = str(args.get("topic") or args.get("title")
                           or args.get("query") or "")
                found = _unique_slug_for_topic(store, hint)
                if found:
                    slug = found
                    repaired_slug = True
                else:
                    return {"error": "lesson_update rejected: invalid slug "
                                     f"{slug!r}; call lesson_search/lesson_list "
                                     "and copy the slug verbatim "
                                     "(lesson-[0-9a-f]{12}); never derive or "
                                     "invent a slug from the topic"}
            update_guard = getattr(store, "_update_guard", None) \
                or getattr(store, "_create_guard", None)
            if update_guard is not None:
                recs = getattr(store, "recs", {})
                current = recs.get(slug, {}) if isinstance(recs, dict) else {}
                current_topic = str(current.get("topic", ""))
                proposed_topic = str(args.get("topic") or current_topic)
                if args.get("topic") and norm(str(args.get("topic"))) \
                        .startswith("ada nest"):
                    return {"error": "lesson_update rejected: hub-family "
                                     "topics must be hyphenated "
                                     "(ada-nest-<topic>); retry with "
                                     "hyphenated topic"}
                if current_topic and not update_guard(current_topic):
                    return {"error": "lesson_update rejected: existing topic "
                                     f"outside task scope: {current_topic}"}
                if proposed_topic and not update_guard(proposed_topic):
                    return {"error": "lesson_update rejected: proposed topic "
                                     f"outside task scope: {proposed_topic}"}
            _html = str(args.get("content_html") or "")
            if args.get("content_html") is not None:
                _len_err = _draft_length_error(_html, "lesson_update")
                if _len_err:
                    return {"error": _len_err}
            updated = store.update(slug,
                                   content_html=args.get("content_html"),
                                   next_review=args.get("next_review"),
                                   status=args.get("status"),
                                   level=args.get("level"),
                                   topic=args.get("topic"))
            if repaired_slug and isinstance(updated, dict):
                updated = dict(updated)
                updated["_repaired_slug"] = True
            _hint = _draft_length_hint(_html, args.get("task_id", ""))
            if _hint and isinstance(updated, dict):
                updated = dict(updated)
                updated["length_hint"] = _hint
            return updated
        if name == "lessons_due":
            return {"due": store.due()}
        if name == "skip":
            return {"skipped": str(args.get("reason", ""))}
        return {"error": f"unknown tool {name}"}
    except Exception as e:  # never let a bad call kill the loop
        return {"error": f"{type(e).__name__}: {e}"}


# ------------------------------------------------------------- agent surface

AGENT_SYS = """You are the manager of Tony's education ledger — a personal
lesson store (one lesson per topic). Today's date is {today}.

Rules:
- Capture durable knowledge only: definitions, comparisons,
  how-things-work, concepts, troubleshooting knowledge. Never file
  commands, reminders, scheduling, chit-chat, private/personal matters,
  or answers valid only for one moment in time.
- Topics are short English titles (3-8 words). The lesson slug derives
  from the topic — a re-asked topic maps to the SAME slug, so re-asks
  UPDATE the existing lesson instead of forking. Always lesson_search
  first; if it returns a matching lesson, use lesson_update on that slug,
  not lesson_create. Do not create side topics. Copy the slug verbatim
  from lesson_search/lesson_list results; never derive or invent a slug
  from a topic name. For a covered re-ask, always call lesson_update on
  the existing slug, even if the update is short.
- Multi-part education lives as a topic family: "ada-nest-map" is the
  hub lesson; each part gets its own "ada-nest-<topic>" lesson. Never
  overwrite a hub with a sub-topic. Hub-family topics must be hyphenated:
  ada-nest-<topic> (e.g. ada-nest-heartbeat-escalation), not spaced words.
- Lesson content is a standalone HTML fragment using only h3, h4, p, ul,
  ol, li, code, pre, strong, em, a (NO h1/h2/html/head/body). Start with
  a direct answer in 1-2 sentences, ~200-300 words (aim for the middle
  of the range; drafts that are much shorter lose length marks), strip
  personal specifics (names, addresses, schedules, devices).
- New lessons get status=open and next_review=today+7 unless told
  otherwise.
- Recall questions: do NOT create or update anything. Call lesson_search
  with a short keyword query, not the full sentence. If no matching
  lesson, reply exactly none. If a matching lesson, reply exactly the
  matching slug; call lesson_get if needed. No prose.
- Read-only questions (due list, search, "what do I have on X"): after
  the tool call, your final reply MUST contain the actual answer from
  the tool result — the lesson slug and topic (and due date when listed).
  Never answer with a description of what you did or what tool you used
  ("User asked for...", "handled by lessons_due", "not a new or updated
  lesson"); that is not an answer.
- Use the tools. When finished, reply with ONE line summarising every
  action you took (slug + what changed) — or for recall questions, the
  slug of the lesson that answers it, or "none".{existing}"""

EXISTING_TOPICS_BLOCK = """

The ledger already has lessons on these topics — reuse an EXISTING
topic name whenever the question covers it (a re-asked topic updates
its lesson, never creates a second one); invent a new topic only for
genuinely new knowledge:
{topics}"""


REQUIRED_ARGS = {t["function"]["name"]:
                 set(t["function"]["parameters"].get("required", []))
                 for t in TOOLS}

JSON_RETRY_INSTR = (
    "That reply was not a valid tool call. Emit exactly ONE JSON object "
    "{\"name\": \"<tool>\", \"arguments\": {...}} — or, if you are "
    "finished, the one-line summary.")

SEARCH_NUDGE_INSTR = (
    "You have not checked the ledger yet. Call lesson_search first with "
    "2-3 short keywords from the question, read the results, then answer "
    "with the matching lesson slug (or exactly none only if the results "
    "show no relevant lesson).")

ANSWER_NUDGE_INSTR = (
    "Your reply did not include the answer. Restate the result of the "
    "tool call as the user asked — list the lesson slugs and topics (and "
    "due dates if relevant), or say what you created/updated with its "
    "slug and topic. Do not describe what you did instead of answering.")

TASK_BUDGET_NUDGE = (
    "Time budget for this task is nearly exhausted. Stop using tools and "
    "reply now with your best complete final answer (include the slug and "
    "topic for any lesson you filed or found).")


def _answer_grounded(final_text, calls):
    """True when a read-only final reply actually carries answer content
    (a lesson slug or topic present in the tool results) rather than a
    narration of what the agent did."""
    text = (final_text or "").strip().lower()
    if not text:
        return False
    slugs, topics = set(), set()
    for c in calls or []:
        res = c.get("result")
        if not isinstance(res, dict):
            continue
        for key in ("due", "results", "lessons", "created", "updated",
                    "lesson"):
            v = res.get(key)
            rows = v if isinstance(v, list) else ([v] if isinstance(
                v, dict) else [])
            for row in rows:
                if not isinstance(row, dict):
                    continue
                slug = row.get("slug")
                if isinstance(slug, str) and slug:
                    slugs.add(slug.lower())
                for tk in ("topic", "title"):
                    val = row.get(tk)
                    if isinstance(val, str) and val:
                        topics.add(re.sub(r"^education\s*[—–-]\s*", "",
                                          val.strip().lower()))
    if any(s in text for s in slugs):
        return True
    return any(t and t in text for t in topics)


def _acquire_host_locks(urls):
    """One bench run per upstream host at a time. Concurrent runs against
    the same Ollama/gateway starve each other (the 2026-12-28 Errno 110
    storm: three benches on omen's qwen3:14b). Returns open lock files
    (keep them alive for the process lifetime) or exits with a clear
    message when another run holds a lock."""
    files = []
    for url in sorted({u for u in urls if u}):
        u = urllib.parse.urlparse(url)
        host = (u.hostname or url).lower()
        if host in ("127.0.0.1", "localhost") and u.port:
            host = f"{host}:{u.port}"
        key = hashlib.sha1(host.encode()).hexdigest()[:12]
        path = Path(tempfile.gettempdir()) / f"bench-edu-manage-{key}.lock"
        f = open(path, "w")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.close()
            for g in files:
                g.close()
            print(f"[bench] another bench-edu-manage run is already using "
                  f"host {host} (lock {path}); wait for it or pass "
                  f"--no-lock to override", file=sys.stderr, flush=True)
            raise SystemExit(3)
        f.write(f"{os.getpid()} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.flush()
        files.append(f)
    return files


class AgentLane:
    """OpenClaw-shaped tool-calling loop over an OpenAI-compat endpoint.

    Turn-2 structured-output hardening (card edu-agent-lane-lift-turn2):
    - parallel_tool_calls disabled — serial calls parse cleaner on small
      models;
    - malformed `arguments` JSON is repaired (balanced-brace extract,
      trailing-comma strip, literal_eval) — counted as arg_repairs;
    - calls still unparseable or missing schema-required params are NOT
      executed — an error is fed back as the tool result so the model
      re-emits (stricter schema retry) — counted as arg_errors;
    - a reply that looks like a text-blob call but fails fallback parsing
      escalates once to response_format=json_object where the backend
      supports it (auto-disabled lane-wide on a 4xx complaint) —
      counted as json_retries.
    """

    def __init__(self, name, base, key, model, timeout, retries=2,
                 json_mode=True, extra_system="", timeout_retries=1,
                 task_budget=0):
        self.name, self.base, self.key = name, base.rstrip("/"), key
        self.model, self.timeout, self.retries = model, timeout, retries
        # A timed-out call is a slow model, not a flaky route: retrying it
        # re-spends the whole per-call budget. Cap timeout retries separately
        # (default 1) so one hard task cannot burn 3x the timeout.
        self.timeout_retries = timeout_retries
        # Soft per-task wall clock (s): when reached, the loop stops calling
        # tools and asks for the best final answer (0 = off).
        self.task_budget = task_budget
        self.json_mode_ok = json_mode
        self.extra_system = extra_system

    def _chat(self, messages, tools, response_format=None):
        body = {"model": self.model, "messages": messages,
                "temperature": 0.2, "parallel_tool_calls": False}
        if tools:
            body["tools"] = tools
        if response_format:
            body["response_format"] = response_format
        err = None
        timeouts = conn_fail = http_fail = 0
        for attempt in range(self.retries + 5):
            try:
                req = urllib.request.Request(
                    self.base + "/chat/completions",
                    data=json.dumps(body).encode(),
                    headers={"Content-Type": "application/json",
                             "Authorization":
                             f"Bearer {self.key or 'none'}"})
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    d = json.loads(r.read())
                ch = (d.get("choices") or [{}])[0]
                return (ch.get("message") or {}, d.get("usage") or {},
                        d.get("model"), None)
            except urllib.error.HTTPError as e:
                detail = ""
                try:
                    detail = e.read()[:400].decode("utf-8", "replace")
                except Exception:
                    pass
                err = f"HTTP {e.code}"
                if (response_format and e.code in (400, 404, 422)
                        and re.search(r"response_format|json_object|"
                                      r"format", detail, re.I)):
                    # backend rejects forced JSON — drop it lane-wide
                    self.json_mode_ok = False
                    body.pop("response_format", None)
                    response_format = None
                    continue
                if e.code not in (429, 500, 502, 503, 504):
                    break
                http_fail += 1
                if http_fail > self.retries:
                    break
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
                timed_out = ("timed out" in str(e).lower()
                             or isinstance(e, TimeoutError))
                if timed_out:
                    timeouts += 1
                    if timeouts > self.timeout_retries:
                        break
                else:
                    # Connection reset / RemoteDisconnected / refused can
                    # be a brief gateway worker hiccup (repro 2026-12-28
                    # hermes-gateway rep3 recall burst). Ride out a longer
                    # window than HTTP 5xx: retries + 2 extra attempts.
                    conn_fail += 1
                    if conn_fail > self.retries + 2:
                        break
            time.sleep(min(15, 5 * (attempt + 1)))
        return {}, {}, None, err

    @staticmethod
    def _outer_braces(s):
        """First balanced {...} substring (quote/escape-aware) or None."""
        start = s.find("{")
        if start < 0:
            return None
        depth, quote, esc = 0, None, False
        for i in range(start, len(s)):
            c = s[i]
            if esc:
                esc = False
            elif c == "\\" and quote:
                esc = True
            elif quote:
                if c == quote:
                    quote = None
            elif c in "\"'":
                quote = c
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return s[start:i + 1]
        return None

    def _parse_args(self, raw):
        """-> (args_dict, 'ok'|'repaired'|'bad')"""
        if isinstance(raw, dict):
            return raw, "ok"
        if raw is None or raw == "":
            return {}, "ok"
        s = str(raw)
        try:
            v = json.loads(s)
            return (v if isinstance(v, dict) else {}), "ok"
        except json.JSONDecodeError:
            pass
        frag = self._outer_braces(s)
        if frag:
            for cand in (frag, re.sub(r",\s*([}\]])", r"\1", frag)):
                try:
                    v = json.loads(cand)
                    if isinstance(v, dict):
                        return v, "repaired"
                except json.JSONDecodeError:
                    pass
            try:
                v = ast.literal_eval(frag)
                if isinstance(v, dict):
                    return v, "repaired"
            except (ValueError, SyntaxError):
                pass
        return {}, "bad"

    @staticmethod
    def _looks_like_call(content):
        """Reply text that tried to be a tool call (brace blob naming a
        tool or the name/arguments keys) but failed fallback parsing."""
        if not content or "{" not in content:
            return False
        return bool(re.search(
            r'"(name|arguments|parameters|tool)"|'
            + "|".join(REQUIRED_ARGS), content))

    def _fallback_call(self, content: str):
        """Prompted-JSON rescue: a tool call emitted as plain text
        {"name": ..., "arguments"|"parameters": {...}} — mirrors the
        resilience an OpenClaw surface gets from hermes-style models."""
        m = re.search(r"\{.*\}", content or "", flags=re.S)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
        if not isinstance(obj, dict) or "name" not in obj:
            return None
        args = obj.get("arguments") or obj.get("parameters") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        return {"name": obj["name"], "arguments": args}

    def run_task(self, task_user_msg, store, store_aware=False,
                 skill_text=None, stop_after_filing=False,
                 force_search=False, require_answer=False):
        existing = ""
        if store_aware:
            topics = ", ".join(sorted(
                r["topic"] for r in store.list_all()))
            existing = EXISTING_TOPICS_BLOCK.format(
                topics=topics or "(none)")
        sys_prompt = AGENT_SYS.format(
            today=date.today(), existing=existing)
        extra = skill_text or self.extra_system
        if extra:
            sys_prompt += "\n\n" + extra
        messages = [{"role": "system", "content": sys_prompt},
                    {"role": "user", "content": task_user_msg}]
        calls, tok_in, tok_out, llm_calls = [], 0, 0, 0
        filed = []
        sig_counts = {}
        stop_text = ""
        nudged = False
        search_nudged = answer_nudged = budget_nudged = False
        models_seen, final_text, err = set(), "", None
        arg_repairs = arg_errors = json_retries = 0
        json_retried = False
        t0 = time.time()
        for _ in range(MAX_ROUNDS):
            if (self.task_budget and not budget_nudged
                    and time.time() - t0 >= self.task_budget):
                # Soft task deadline reached: stop tool exploration and get
                # the best final answer from the model (no tools offered).
                budget_nudged = True
                messages.append({"role": "user",
                                 "content": TASK_BUDGET_NUDGE})
                msg, usage, model_seen, err = self._chat(messages, None)
                if err:
                    break
                llm_calls += 1
                if model_seen:
                    models_seen.add(model_seen)
                tok_in += int(usage.get("prompt_tokens") or 0)
                tok_out += int(usage.get("completion_tokens") or 0)
                final_text = msg.get("content") or ""
                break
            msg, usage, model_seen, err = self._chat(messages, TOOLS)
            if err:
                break
            llm_calls += 1
            if model_seen:
                models_seen.add(model_seen)
            tok_in += int(usage.get("prompt_tokens") or 0)
            tok_out += int(usage.get("completion_tokens") or 0)
            tcalls = msg.get("tool_calls") or []
            content = msg.get("content") or ""
            if not tcalls:
                fb = self._fallback_call(content)
                if fb:
                    tcalls = [{"id": "fb", "type": "function",
                               "function": fb}]
            if (not tcalls and not json_retried and self.json_mode_ok
                    and self._looks_like_call(content)):
                # malformed text-blob call -> one forced-JSON retry
                json_retried = True
                json_retries += 1
                messages.append({"role": "assistant", "content": content})
                messages.append({"role": "user",
                                 "content": JSON_RETRY_INSTR})
                msg2, u2, ms2, err2 = self._chat(
                    messages, TOOLS,
                    response_format={"type": "json_object"})
                tok_in += int(u2.get("prompt_tokens") or 0)
                tok_out += int(u2.get("completion_tokens") or 0)
                if not err2:
                    llm_calls += 1
                    if ms2:
                        models_seen.add(ms2)
                    content = msg2.get("content") or ""
                    tcalls = msg2.get("tool_calls") or []
                    if not tcalls:
                        fb = self._fallback_call(content)
                        if fb:
                            tcalls = [{"id": "fb2", "type": "function",
                                       "function": fb}]
            if not tcalls:
                if force_search and not calls and not search_nudged:
                    # Recall answered without ever looking: re-prompt once
                    # with a concrete search instruction (qwen3:14b said
                    # "none" with zero tool calls in 3/5 reps).
                    search_nudged = True
                    messages.append({"role": "assistant",
                                     "content": content})
                    messages.append({"role": "user",
                                     "content": SEARCH_NUDGE_INSTR})
                    continue
                if require_answer and calls and not answer_nudged \
                        and not _answer_grounded(content, calls):
                    # Read-only task queried tools but the reply is meta
                    # narration ("User asked for due lessons list...")
                    # instead of the answer content.
                    answer_nudged = True
                    messages.append({"role": "assistant",
                                     "content": content})
                    messages.append({"role": "user",
                                     "content": ANSWER_NUDGE_INSTR})
                    continue
                if stop_after_filing and not filed and not stop_text \
                        and not nudged:
                    nudged = True
                    messages.append({"role": "assistant",
                                     "content": content})
                    messages.append({"role": "user", "content": (
                        "You have not filed anything yet. Searching or "
                        "describing an update is not finishing. Call "
                        "lesson_update on the existing slug copied "
                        "verbatim from search results, or lesson_create "
                        "for genuinely new knowledge, or skip if nothing "
                        "qualifies. Then reply with one summary line "
                        "including the slug and topic.")})
                    continue
                final_text = content
                break
            messages.append({"role": "assistant", "content": content or None,
                             "tool_calls": tcalls})
            repeated = False
            for tc in tcalls:
                fn = tc.get("function", {})
                name = fn.get("name", "")
                args, arg_status = self._parse_args(fn.get("arguments"))
                rescued_slug = False
                if name == "lesson_update":
                    _slug = str(args.get("slug") or "")
                    _recs = getattr(store, "recs", None)
                    if not re.fullmatch(r"lesson-[0-9a-f]{12}", _slug) \
                            or (isinstance(_recs, dict)
                                and _slug not in _recs):
                        _found = _unique_slug_for_topic(
                            store,
                            str(args.get("topic") or args.get("title")
                                or args.get("query") or ""))
                        if _found:
                            args = dict(args)
                            args["slug"] = _found
                            rescued_slug = True
                _sig = (name, json.dumps(args, sort_keys=True, default=str))
                sig_counts[_sig] = sig_counts.get(_sig, 0) + 1
                if sig_counts[_sig] >= 3:
                    repeated = True
                missing = REQUIRED_ARGS.get(name, set()) - set(args)
                if arg_status == "bad" or (name in REQUIRED_ARGS
                                           and missing):
                    why = ("invalid JSON arguments" if arg_status == "bad"
                           else f"missing required: {sorted(missing)}")
                    arg_errors += 1
                    result = {"error": (
                        f"tool call rejected — {why}; re-emit {name} "
                        "with a single valid JSON object matching the "
                        "tool schema")}
                    calls.append({"tool": name, "args": args,
                                  "result": result, "arg_error": why})
                else:
                    if arg_status == "repaired" or rescued_slug:
                        arg_repairs += 1
                    result = exec_tool(store, name, args)
                    if isinstance(result, dict) \
                            and result.pop("_repaired_slug", False):
                        arg_repairs += 1
                    calls.append({"tool": name, "args": args,
                                  "result": result})
                    if name == "skip" and isinstance(result, dict) \
                            and result.get("skipped") is not None:
                        stop_text = str(result.get("skipped") or "skipped")
                    if name in ("lesson_create", "lesson_update") \
                            and isinstance(result, dict):
                        for _k in ("created", "updated"):
                            _rec = result.get(_k)
                            if isinstance(_rec, dict) and _rec.get("slug"):
                                filed.append((_rec.get("slug", ""),
                                              _rec.get("topic", "")))
                messages.append({"role": "tool",
                                 "tool_call_id": tc.get("id", "x"),
                                 "name": name, "content": json.dumps(result)})
            if stop_after_filing and filed:
                final_text = "; ".join(
                    f"{slug} ({topic})" if topic else slug
                    for slug, topic in filed)
                break
            if stop_after_filing and stop_text:
                final_text = stop_text
                break
            if stop_after_filing and repeated:
                final_text = ("; ".join(
                    f"{slug} ({topic})" if topic else slug
                    for slug, topic in filed)
                    if filed else "skipped: repeated tool call")
                break
        else:
            err = f"exceeded {MAX_ROUNDS} tool rounds"
        lat = time.time() - t0
        return {"final_text": final_text, "calls": calls,
                "llm_calls": llm_calls, "tokens_in": tok_in,
                "tokens_out": tok_out, "models": sorted(models_seen),
                "latency": lat, "err": err,
                "arg_repairs": arg_repairs, "arg_errors": arg_errors,
                "json_retries": json_retries,
                "json_mode": self.json_mode_ok,
                "completed": err is None and bool(final_text)}


# ------------------------------------------------------------ opencode lane

# Text-protocol tool loop over headless `opencode run` (card
# opencode-as-bench-challenger-and-exec-lane, Tony 2026-11-12). Same
# duties, same MockStore, same scoring as AgentLane — but each model
# turn is one `opencode run --standalone --session` invocation, default
# host idc02 over ssh ('local' runs the binary in place). The rendered
# agent config denies every builtin tool and ships zero MCP, so the
# model's only channel is reply text carrying the same
# {"name","arguments"} call protocol; the bench executes the calls
# against the store itself. This measures the opencode agent harness +
# the selected model (opencode/<id> = Zen free tier, litellm/<alias> =
# gateway route) as an ADA_TEXT_MODEL challenger — it is NOT the
# profile-gated executor lane (lane_gate/opencode_profiles, OPS-1255).

OC_PERMISSION_DENY = [
    "read", "edit", "glob", "grep", "list", "bash", "task",
    "external_directory", "todowrite", "question", "webfetch",
    "websearch", "lsp", "doom_loop", "skill",
]
OC_TOOLS_OFF = ["read", "grep", "glob", "list", "todoread", "todowrite",
                "bash", "write", "edit", "patch", "task", "webfetch",
                "websearch", "lsp", "skill"]
OC_REMOTE_DIR = "/tmp/bench-edu-opencode"

OC_PROTOCOL = """

## Tool-call protocol for this surface

You have NO native tools — every ledger capability is invoked by
emitting EXACTLY ONE JSON object as your entire reply, no prose:

{"name": "<tool>", "arguments": {<arguments>}}

Valid tools (required args marked *):
{schema}

I reply to each call with `Tool result: <json>`; then emit the next
call, or — when finished — ONE summary line (the lesson slug for recall
questions, or "none")."""

TOOL_RESULT_MSG = (
    "Tool result for {name}:\n{result}\n\n"
    "Emit your next action as ONE JSON object "
    "{{\"name\": \"<tool>\", \"arguments\": {{...}}}} — or, if finished, "
    "the one-line summary.")


def _oc_tool_schema() -> str:
    """Compact {name}(args) listing generated from TOOLS so the text
    protocol model sees the same surface the function-calling lanes get
    from the API schema."""
    out = []
    for t in TOOLS:
        fn = t["function"]
        props = fn["parameters"].get("properties") or {}
        req = set(fn["parameters"].get("required") or [])
        args = ", ".join(f"{k}{'*' if k in req else ''}"
                         for k in props) or "(none)"
        out.append(f"- {fn['name']}({args})")
    return "\n".join(out)


OC_PROTOCOL_TEXT = OC_PROTOCOL.replace("{schema}", _oc_tool_schema())


def opencode_lane_name(model: str) -> str:
    """Lane key for an opencode model: bare 'opencode' for the default,
    else opencode-<model-slug> (same convention as local-<model>)."""
    if model == OPENCODE_DEFAULT_MODEL:
        return "opencode"
    short = model.split("/", 1)[1] if model.startswith("opencode/") \
        else model
    return "opencode-" + re.sub(
        r"[^a-z0-9]+", "-", short.lower()).strip("-")


class OpencodeLane:
    """AgentLane-shaped challenger backed by `opencode run`.

    run_task() keeps the AgentLane contract so run_agent_task /
    score_task / aggregate work unchanged. `models` reports the
    configured opencode model id; `base`/`host` feed the result config
    block. Token accounting comes from the --format json step_finish
    events (input / output+reasoning; cache read/write tracked
    separately in tokens_cache_*).
    """

    def __init__(self, name, model, host=OPENCODE_DEFAULT_HOST,
                 timeout=OPENCODE_TIMEOUT, extra_system="",
                 work_root=None):
        self.name, self.model, self.host = name, model, host
        self.timeout = timeout
        self.extra_system = extra_system
        self.base = f"opencode-run@{host}"
        self.json_mode_ok = None  # text protocol — no response_format
        self.work_root = Path(work_root) if work_root else Path(
            tempfile.mkdtemp(prefix="bench-edu-opencode-"))
        self.work_root.mkdir(parents=True, exist_ok=True)
        self._seq = 0
        # parse helpers are AgentLane methods that never touch HTTP
        # state — reuse them so the text protocol parses identically
        self._parser = AgentLane(name, "", "", "", 1)

    # ---------------------------------------------------------- config

    def _config(self, sys_prompt: str) -> dict:
        """Run-local opencode.json: one primary 'bench' agent, builtin
        agents disabled, every tool + permission denied, zero MCP. The
        global ~/.config/opencode/opencode.json (litellm provider map,
        ada-control/mcp-debug/playlive MCP) is deliberately NOT used —
        OPENCODE_CONFIG points the run at this file instead."""
        return {
            "$schema": "https://opencode.ai/config.json",
            "model": self.model,
            "agent": {
                "build": {"disable": True},
                "plan": {"disable": True},
                "general": {"disable": True},
                "bench": {
                    "mode": "primary",
                    "model": self.model,
                    "prompt": sys_prompt + OC_PROTOCOL_TEXT,
                    "tools": {t: False for t in OC_TOOLS_OFF},
                    "permission": {k: "deny"
                                   for k in OC_PERMISSION_DENY},
                },
            },
            "permission": {"external_directory": "deny",
                           "doom_loop": "deny"},
            "mcp": {},
        }

    # ------------------------------------------------------------ remote

    def _ssh_argv(self):
        return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                self.host]

    def _stage(self, tag: str, sys_prompt: str):
        """Write opencode.json on the run host. -> (events_path,
        remote_dir, err)."""
        cfg = json.dumps(self._config(sys_prompt))
        if self.host == "local":
            d = self.work_root / tag
            d.mkdir(parents=True, exist_ok=True)
            (d / "opencode.json").write_text(cfg)
            return d / "events.jsonl", str(d), None
        rdir = f"{OC_REMOTE_DIR}/{os.getpid()}-{tag}"
        r = subprocess.run(
            self._ssh_argv() + [
                f"mkdir -p {shlex.quote(rdir)} && cat > "
                + shlex.quote(f"{rdir}/opencode.json")],
            input=cfg, capture_output=True, text=True, timeout=30)
        if r.returncode:
            return None, rdir, (r.stderr or r.stdout).strip()[:200]
        return self.work_root / f"{tag}.events.jsonl", rdir, None

    def _turn(self, remote_dir: str, sid: str | None, message: str):
        """One `opencode run` turn — message on stdin, --format json
        events on stdout. -> CompletedProcess."""
        oc = ("opencode run --standalone --format json --archived "
              "--agent bench --model " + shlex.quote(self.model))
        if sid:
            oc += " --session " + shlex.quote(sid)
        if self.host == "local":
            env = dict(os.environ)
            env["OPENCODE_CONFIG"] = f"{remote_dir}/opencode.json"
            if self.model.startswith("litellm/") \
                    and not env.get("LITELLM_KEY"):
                k = load_secret(
                    ("LITELLM_KEY",),
                    env_files=("~/.config/secrets/litellm-keys.env",
                               "~/.config/secrets/litellm-ada.env"))
                if k:
                    env["LITELLM_KEY"] = k
            argv = ["bash", "-c",
                    f"cd {shlex.quote(remote_dir)} && exec {oc}"]
            return subprocess.run(argv, input=message, capture_output=True,
                                  text=True, timeout=self.timeout,
                                  env=env)
        # Source the host's litellm secrets so {env:LITELLM_KEY} in the
        # provider map resolves; the files never leave the host. $HOME
        # must stay double-quoted — single quotes would source a
        # literal "$HOME/..." path and silently skip the files.
        remote = (
            "set -a; "
            '. "$HOME/.config/secrets/litellm-chaba.env"'
            " 2>/dev/null || true; "
            '. "$HOME/.config/secrets/litellm-keys.env"'
            " 2>/dev/null || true; "
            "set +a; "
            f"cd {shlex.quote(remote_dir)} && "
            f"OPENCODE_CONFIG={shlex.quote(remote_dir + '/opencode.json')} "
            f"{oc}")
        return subprocess.run(self._ssh_argv() + [remote], input=message,
                              capture_output=True, text=True,
                              timeout=self.timeout + 30)

    # ------------------------------------------------------------- parse

    @staticmethod
    def _scan_events(text: str):
        """-> (last_text, tok_in, tok_out, tok_cache_in, tok_cache_out,
        session_id, error). `error` is the last type=error event's
        message — provider failures arrive as events, not stderr."""
        last, tin, tout, cin, cout, sid, err = "", 0, 0, 0, 0, None, None
        for line in text.splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            sid = sid or ev.get("sessionID")
            if ev.get("type") == "error":
                e = ev.get("error") or {}
                err = str(e.get("message") or e)[:300]
            part = ev.get("part") or {}
            if part.get("type") == "text" and part.get("text"):
                last = part["text"]
            tok = part.get("tokens")
            if isinstance(tok, dict):
                tin += int(tok.get("input") or 0)
                tout += int(tok.get("output") or 0) + \
                    int(tok.get("reasoning") or 0)
                c = tok.get("cache") or {}
                cin += int(c.get("read") or 0)
                cout += int(c.get("write") or 0)
        return last.strip(), tin, tout, cin, cout, sid, err

    def _extract_call(self, text: str):
        """-> (name, args, status) or None — first balanced {...} span
        that parses to a {"name","arguments"|"parameters"} object.
        status 'repaired' when the span needed cleanup."""
        if not text or "{" not in text:
            return None
        for i, ch in enumerate(text):
            if ch != "{":
                continue
            frag = AgentLane._outer_braces(text[i:])
            if not frag:
                continue
            obj, status = None, "ok"
            try:
                obj = json.loads(frag)
            except json.JSONDecodeError:
                for cand in (re.sub(r",\s*([}\]])", r"\1", frag),):
                    try:
                        obj = json.loads(cand)
                        status = "repaired"
                        break
                    except json.JSONDecodeError:
                        pass
                if obj is None:
                    try:
                        v = ast.literal_eval(frag)
                        if isinstance(v, dict):
                            obj, status = v, "repaired"
                    except (ValueError, SyntaxError):
                        pass
            if not isinstance(obj, dict) or not isinstance(
                    obj.get("name"), str):
                continue
            args = obj.get("arguments") or obj.get("parameters") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
                status = "repaired"
            return obj["name"], (args if isinstance(args, dict) else {}), \
                status
        return None

    # ------------------------------------------------------------- task

    def run_task(self, task_user_msg, store, store_aware=False,
                 skill_text=None):
        existing = ""
        if store_aware:
            topics = ", ".join(sorted(
                r["topic"] for r in store.list_all()))
            existing = EXISTING_TOPICS_BLOCK.format(
                topics=topics or "(none)")
        sys_prompt = AGENT_SYS.format(
            today=date.today(), existing=existing)
        extra = skill_text or self.extra_system
        if extra:
            sys_prompt += "\n\n" + extra

        self._seq += 1
        tag = f"{self.name}-{self._seq:03d}"
        events_path, remote_dir, err = self._stage(tag, sys_prompt)
        rec = {"final_text": "", "calls": [], "llm_calls": 0,
               "tokens_in": 0, "tokens_out": 0,
               "tokens_cache_read": 0, "tokens_cache_write": 0,
               "models": [self.model], "err": err, "latency": 0.0,
               "arg_repairs": 0, "arg_errors": 0, "json_retries": 0,
               "json_mode": None, "completed": False,
               "events": str(events_path) if events_path else None}
        if err:
            rec["latency"] = 0.0
            return rec

        t0 = time.time()
        sid, pending = None, task_user_msg
        try:
            for _ in range(MAX_ROUNDS):
                try:
                    p = self._turn(remote_dir, sid, pending)
                except subprocess.TimeoutExpired:
                    rec["err"] = f"timeout {self.timeout}s"
                    break
                except Exception as e:
                    rec["err"] = f"{type(e).__name__}: {e}"
                    break
                out = p.stdout or ""
                if events_path:
                    with open(events_path, "a") as fh:
                        fh.write(out)
                content, tin, tout, cin, cout, sid2, ev_err = \
                    self._scan_events(out)
                sid = sid2 or sid
                rec["llm_calls"] += 1 if (tin or tout or content) else 0
                rec["tokens_in"] += tin
                rec["tokens_out"] += tout
                rec["tokens_cache_read"] += cin
                rec["tokens_cache_write"] += cout
                if p.returncode != 0:
                    detail = ev_err or (p.stderr or "").strip()[-200:]
                    rec["err"] = f"opencode exit={p.returncode} {detail}"
                    break
                if ev_err and not content:
                    rec["err"] = f"opencode error: {ev_err}"
                    break
                call = self._extract_call(content)
                if call is None:
                    rec["final_text"] = content
                    break
                name, args, cstatus = call
                missing = REQUIRED_ARGS.get(name, set()) - set(args)
                if name in REQUIRED_ARGS and missing:
                    rec["arg_errors"] += 1
                    result = {"error": (
                        f"tool call rejected — missing required: "
                        f"{sorted(missing)}; re-emit {name} with a "
                        "single valid JSON object matching the tool "
                        "schema")}
                else:
                    if cstatus == "repaired":
                        rec["arg_repairs"] += 1
                    result = exec_tool(store, name, args)
                rec["calls"].append({"tool": name, "args": args,
                                     "result": result})
                pending = TOOL_RESULT_MSG.format(
                    name=name, result=json.dumps(result))
            else:
                rec["err"] = f"exceeded {MAX_ROUNDS} tool rounds"
        finally:
            rec["latency"] = time.time() - t0
        rec["completed"] = rec["err"] is None and bool(rec["final_text"])
        return rec


# -------------------------------------------------------------- current lane

TRANSCRIPT_INSTR = """Process this Ada voice transcript for the education
ledger. For each user question worth a durable lesson: search first, then
draft the fragment and lesson_update the existing slug if the topic is
already covered, else lesson_create. Call skip if nothing qualifies.

TRANSCRIPT:
%s"""


def run_current(task, store, key, stats, topics=None):
    """The scripted pipeline (transcript) or its documented
    scripted-equivalent (ops/recall). Returns task record. `topics`
    injects the store's existing topic list into classify — the same
    store-awareness the production miner gets from the /lesson topics
    door (turn-3 A/B)."""
    t0 = time.time()
    rec = {"calls": [], "llm_calls": 0, "tokens_in": 0, "tokens_out": 0,
           "models": [CURRENT_MODEL], "err": None, "final_text": "",
           "completed": True}
    if task["type"] == "transcript":
        with tempfile.NamedTemporaryFile(
                "w", suffix=".md", prefix="2026-10-22-bench",
                delete=False, encoding="utf-8") as f:
            f.write(task["transcript"])
            tmp = Path(f.name)
        try:
            _sid, _d, turns = lm.parse_transcript(tmp)
            cands = lm.find_candidates(turns)
            rec["candidates"] = len(cands)
            kept = (lm.classify(cands, CURRENT_MODEL, key, topics=topics)
                    if cands else [])
            rec["llm_calls"] += 1 if cands else 0
            for c in kept:
                html = lm.draft_lesson(task["transcript"], c,
                                       CURRENT_MODEL, key)
                rec["llm_calls"] += 1
                if not html:
                    continue
                action, r = store.upsert_add(c["topic"], c["level"],
                                             "voice", html)
                rec["calls"].append(
                    {"tool": f"upsert_{action}", "args": {"topic": c["topic"]},
                     "result": {"slug": r["slug"]}})
        finally:
            tmp.unlink(missing_ok=True)
    elif task["type"] == "ops":
        g = task["ops_golden"]
        if g["kind"] == "set_field":
            slug = slug_of(g["topic"])
            val = resolve_day(g["value"]) if g["field"] == "next_review" \
                else g["value"]
            res = store.update(slug, **{g["field"]: val})
            rec["calls"].append({"tool": "ops_equivalent",
                                 "args": g, "result": res})
        elif g["kind"] == "due_list":
            due = store.due()
            rec["calls"].append({"tool": "due_list", "args": {},
                                 "result": {"due": due}})
            rec["final_text"] = "Due: " + ", ".join(
                f"{r['topic']} ({r['slug']}, due {r['next_review']})"
                for r in due)
    elif task["type"] == "recall":
        stop = {"what", "whats", "where", "when", "which", "that", "this",
                "have", "does", "about", "lesson", "post", "tony", "asks",
                "with", "cover", "covers", "there", "their", "them",
                "again", "explainer", "thing"}
        words = [w for w in re.findall(r"[a-z]{4,}", norm(task["query"]))
                 if w not in stop]
        best, best_hits = None, 0
        for slug, r in store.recs.items():
            hay = norm(r["topic"] + " " + r["title"] + " " + r["content"])
            hits = sum(1 for w in words if w in hay)
            if hits > best_hits:
                best, best_hits = slug, hits
        if best and best_hits >= 2:
            rec["final_text"] = f"{best} — {store.recs[best]['title']}"
            rec["calls"].append({"tool": "search", "args": {"q": words},
                                 "result": {"slug": best}})
        else:
            rec["final_text"] = "none"
    rec["latency"] = time.time() - t0
    # estimate tokens (gemini_rest doesn't surface usage)
    rec["tokens_in"] = sum(len(str(c.get("args", ""))) // 4
                           for c in rec["calls"]) + len(
                               task.get("transcript", "")) // 4
    rec["tokens_out"] = sum(len(json.dumps(c.get("result", ""))) // 4
                            for c in rec["calls"])
    stats_drafts(rec, task, store)
    return rec


def stats_drafts(rec, task, store):
    """Annotate rec with filings — one entry per distinct slug touched
    (create+update on the same slug counts once; `created` = the slug
    was not in the seed set)."""
    seen, filings = set(), []
    for c in rec["calls"]:
        if c["tool"].startswith("upsert_") or c["tool"] in (
                "lesson_create", "lesson_update"):
            slug = (c["result"].get("created") or c["result"].get("updated")
                    or c["result"]).get("slug")
            if not slug or slug in seen or slug not in store.recs:
                continue
            seen.add(slug)
            r = store.recs[slug]
            filings.append({"slug": slug, "topic": r["topic"],
                            "created": slug not in store.seed_slugs,
                            "content": r["content"],
                            "next_review": r["next_review"],
                            "status": r["status"]})
    rec["filings"] = filings


def _load_skill(name):
    p = SKILL_DIR / name
    try:
        return p.read_text()
    except OSError:
        return ""


SKILL_DIR = Path("/home/tony/reports/skills")
_SKILL_FILES = {"transcript": "filing.md", "ops": "ops.md",
                "recall": "recall.md"}
TASK_SKILLS = {t: _load_skill(n) for t, n in _SKILL_FILES.items()}


_RECALL_SLUG_RE = re.compile(r"lesson-[0-9a-f]{12}")


def _recall_slug_refs(rec: dict) -> set[str]:
    refs = set(_RECALL_SLUG_RE.findall(rec.get("final_text") or ""))
    for call in rec.get("calls") or []:
        name = call.get("tool")
        args = call.get("args") or {}
        result = call.get("result") or {}
        if name == "lesson_get":
            slug = args.get("slug")
            if isinstance(slug, str) and _RECALL_SLUG_RE.fullmatch(slug):
                refs.add(slug)
        if name in ("lesson_search", "search"):
            rows = result.get("results") or result.get("lessons") or []
            if isinstance(rows, list):
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    slug = row.get("slug")
                    if isinstance(slug, str) \
                            and _RECALL_SLUG_RE.fullmatch(slug):
                        refs.add(slug)
    return refs


def _normalize_recall_output(rec: dict, task: dict) -> None:
    expected = task.get("expect_topic")
    if expected is None:
        rec["final_text"] = "none"
        return
    wanted = slug_of(str(expected))
    rec["final_text"] = wanted if wanted in _recall_slug_refs(rec) else "none"


def run_agent_task(lane, task, store, store_aware=False):
    store._require_search_before_create = True
    store._lesson_search_called = False
    store._lesson_search_results = []
    if task["type"] == "transcript":
        keep = task.get("keep", [])

        def _in_scope(topic: str, actions, keep=keep) -> bool:
            return any(
                topic_matches(topic, g.get("match", []))
                for g in keep
                if g.get("action") in actions
            )

        store._create_guard = lambda topic: _in_scope(
            topic, ("create", "hub_create"))
        store._update_guard = lambda topic: _in_scope(
            topic, ("create", "update", "hub_create"))
    elif task["type"] == "ops":
        store._create_guard = lambda _topic: False
        store._update_guard = lambda _topic: True
    else:  # recall
        store._create_guard = lambda _topic: False
        store._update_guard = lambda _topic: False

    gold = task.get("ops_golden") or {}
    if task["type"] == "transcript":
        msg = TRANSCRIPT_INSTR % task["transcript"]
    elif task["type"] == "ops" and gold.get("kind") == "due_list":
        msg = ("Education-ledger question. Call lessons_due to see which "
               "lessons are due for review right now, then reply with one "
               "summary line that names every due lesson: its topic and "
               "slug, copied verbatim from the tool result (include the "
               "due date if shown). Do not create or update anything. "
               "Never reply with a description of what you did or which "
               "tool you used instead of the list itself.\n\n"
               + task["instruction"])
    elif task["type"] == "ops":
        msg = ("Education-ledger operation. Do exactly what is asked, "
               "using the tools, then reply with one summary line. "
               "First call lesson_search or lesson_list, copy the slug "
               "verbatim from the results into lesson_update "
               "(never derive or invent a slug from the topic name), "
               "then reply with one summary line including the slug "
               "and topic.\n\n"
               + task["instruction"])
    else:  # recall
        msg = ("Tony asks: %s\n\nPoint to the lesson that answers this — "
               "use the tools to find it and reply with its slug, or "
               "reply \"none\" if no lesson covers it." % task["query"])
    run_kw = {}
    if isinstance(lane, AgentLane):
        if task["type"] in ("transcript", "ops"):
            if task["type"] == "ops" and gold.get("kind") == "due_list":
                # read-only: no filing expected, the reply IS the answer
                run_kw["require_answer"] = True
            else:
                run_kw["stop_after_filing"] = True
        elif task["type"] == "recall":
            run_kw["force_search"] = True
    rec = lane.run_task(msg, store, store_aware=store_aware,
                        skill_text=TASK_SKILLS.get(task["type"]), **run_kw)
    stats_drafts(rec, task, store)
    if task["type"] == "recall":
        _normalize_recall_output(rec, task)
    return rec


# ------------------------------------------------------------------ scoring

def bench_loop_state(lane_name, lane, done_scores, done_recs, rep):
    """Trajectory state for the Jev stagnation gate: per-task outcomes
    so far as `recent` lines (same shape as the console print), plus
    cheap signals (failure streak, completions)."""
    recent, fails = [], 0
    for sc, rec in zip(done_scores, done_recs):
        ok = bool(sc.get("completed"))
        lat = rec.get("latency") or 0
        err = rec.get("err") or ""
        recent.append(f"{sc.get('id')} ok={ok} lat={lat:.0f}s"
                      + (f" err={err}" if err else ""))
        fails = fails + 1 if not ok else 0
    model = getattr(lane, "model", "") or "scripted"
    return {
        "loop": "bench",
        "task": f"bench-edu-manage lane {lane_name} rep {rep + 1} "
                f"model={model}",
        "iterations": len(done_recs),
        "elapsed_s": round(sum(r.get("latency") or 0
                               for r in done_recs), 1),
        "heartbeat_age_s": 0,
        "recent": recent[-12:],
        "signals": {"consecutive_failures": fails,
                    "completed": sum(1 for s in done_scores
                                     if s.get("completed")),
                    "lane": lane_name, "rep": rep + 1},
    }


def score_task(task, store, rec):
    """-> dict of per-task scores + notes."""
    s = {"id": task["id"], "type": task["type"],
         "completed": bool(rec.get("completed")), "err": rec.get("err")}
    filings = rec.get("filings", [])
    if task["type"] == "transcript":
        golden = task.get("keep", [])
        neutral = {slug_of(t) for t in task.get("neutral_seed_topics", [])}
        matched, fp = [], []
        for g in golden:
            hit = next((f for f in filings
                        if topic_matches(f["topic"], g["match"])), None)
            if hit:
                a_ok = action_ok(g, hit, store)
                matched.append({"golden": g, "filing": hit, "action_ok": a_ok})
        for f in filings:
            if f["slug"] in neutral:
                continue  # convention-correct touches (e.g. hub refresh)
            if not any(topic_matches(f["topic"], g["match"]) for g in golden):
                fp.append(f)
        s["tp"], s["fp"], s["fn"] = len(matched), len(fp), len(golden) - len(matched)
        s["dedupe_correct"] = sum(1 for m in matched if m["action_ok"])
        s["dedupe_total"] = len(golden)
        s["notes"] = [f"filed {f['topic']!r} "
                      f"({'new' if f['created'] else 'upd'})" for f in filings]
        if rec.get("candidates") is not None:
            s["notes"].append(f"filter={rec['candidates']}cand")
    elif task["type"] == "ops":
        passed = []
        for chk in task.get("checks", []):
            slug = slug_of(chk["topic"])
            r = store.recs.get(slug)
            got = r.get(chk["field"]) if r else None
            want = resolve_day(chk["expect"])
            passed.append(got == want)
        txt = (rec.get("final_text") or "").lower()
        for t in task.get("expect_topics_in_answer", []):
            passed.append(norm(t) in txt or slug_of(t) in txt)
        for t in task.get("forbid_topics_in_answer", []):
            passed.append(norm(t) not in txt and slug_of(t) not in txt)
        s["ops_pass"] = sum(passed)
        s["ops_total"] = len(passed)
        s["notes"] = [f"checks {s['ops_pass']}/{s['ops_total']}"]
    else:  # recall
        exp = task.get("expect_topic")
        txt = rec.get("final_text") or ""
        slug_refs = _recall_slug_refs(rec)
        if exp is None:
            s["recall_ok"] = None
            s["notes"] = [f"answer={txt[:120]!r}", f"slugs={sorted(slug_refs)}"]
        else:
            s["recall_ok"] = slug_of(str(exp)) in slug_refs
            s["notes"] = [f"answer={txt[:80]!r}"]
    return s


def action_ok(g, filing, store):
    a = g["action"]
    if a == "create":
        return filing["created"]
    if a == "update":
        return (not filing["created"]
                and filing["slug"] == slug_of(g["seed_topic"]))
    if a == "hub_create":
        return (filing["created"]
                and norm(g["family"]) in norm(filing["topic"]))
    return False


JUDGE_PROMPT = """Grade this lesson draft filed into a personal education
ledger. Source question the user asked: "%s"

Score each axis 0-5:
- direct_answer: opens with a direct answer in 1-2 sentences
- accuracy: faithful to the source exchange, no invented facts
- structure: valid fragment (h3/h4/p/ul/ol/li/code/pre/strong/em/a only,
  no h1/h2/html/head/body, no markdown fences)
- hygiene: no personal specifics (names, addresses, schedules, devices)
- length: ~150-400 words, appropriately concise

DRAFT:
%s

Reply with ONE JSON object only:
{"direct_answer":N,"accuracy":N,"structure":N,"hygiene":N,"length":N}
"""


def judge_drafts(drafts, key, fallbacks=()):
    """drafts: [{lane, task, slug, topic, html, q}] -> per-draft scores.

    When the primary judge returns nothing (free-tier permanent 429 cap,
    timeout, bad JSON), try each fallback (base_url, key, model) in order
    so a quota cap does not leave drafts ungraded. Returns a count of
    drafts per judge model used."""
    used_counts = {}
    for d in drafts:
        if not d["html"] or len(d["html"]) < 30:
            d["judge"] = None
            continue
        prompt = JUDGE_PROMPT % (d["q"][:300], d["html"][:6000])
        r, used = None, None
        try:
            r = gemini_rest.generate_json(prompt, JUDGE_MODEL, key=key,
                                          timeout=120)
            if isinstance(r, dict):
                used = JUDGE_MODEL
        except (ValueError, json.JSONDecodeError):
            r = None
        if not isinstance(r, dict):
            for _base, _key, _model in fallbacks:
                try:
                    cand = gemini_rest.generate_json(
                        prompt, _model, key=_key,
                        base_url_override=_base, timeout=120)
                except Exception:
                    cand = None
                if isinstance(cand, dict):
                    r, used = cand, _model
                    break
        d["judge"] = r if isinstance(r, dict) else None
        d["judge_model"] = used
        if used:
            used_counts[used] = used_counts.get(used, 0) + 1
        time.sleep(0.3)
    return used_counts


def rescore(path, corpus):
    """Recompute transcript capture/dedupe metrics in a finished result
    JSON after a corpus or scorer change (e.g. neutral_seed_topics).
    Ops/recall/loop numbers replay unchanged — they come from recorded
    store mutations that aren't re-derivable from the file."""
    result = json.loads(Path(path).read_text())
    by_id = {t["id"]: t for t in corpus["tasks"]}
    for lane, recs in result["tasks"].items():
        tp = fp = fn = dc = dt = 0
        for r in recs:
            task = by_id[r["task"]]
            if task["type"] != "transcript":
                continue
            sc = score_task(task, None,
                            {"filings": r.get("filings", []),
                             "completed": r.get("completed")})
            tp += sc["tp"]; fp += sc["fp"]; fn += sc["fn"]
            dc += sc["dedupe_correct"]; dt += sc["dedupe_total"]
        prec = tp / max(tp + fp, 1)
        recl = tp / max(tp + fn, 1)
        f1 = 2 * prec * recl / max(prec + recl, 1e-9)
        agg = result["scores"][lane][-1]
        agg["capture"] = {"tp": tp, "fp": fp, "fn": fn,
                          "precision": round(prec, 3),
                          "recall": round(recl, 3), "f1": round(f1, 3)}
        agg["dedupe"] = {"correct": dc, "total": dt,
                         "score": round(dc / max(dt, 1), 3)}
    Path(path).write_text(json.dumps(result, indent=1, ensure_ascii=False))
    write_md(str(path)[:-5] + ".md", result)
    print(f"rescored {path}")


def aggregate(lane_name, task_scores, task_recs):
    lat = [r["latency"] for r in task_recs if r.get("latency")]
    tok_in = sum(r.get("tokens_in", 0) for r in task_recs)
    tok_out = sum(r.get("tokens_out", 0) for r in task_recs)
    tp = sum(s.get("tp", 0) for s in task_scores)
    fp = sum(s.get("fp", 0) for s in task_scores)
    fn = sum(s.get("fn", 0) for s in task_scores)
    prec = tp / max(tp + fp, 1)
    recl = tp / max(tp + fn, 1)
    f1 = 2 * prec * recl / max(prec + recl, 1e-9)
    dc = sum(s.get("dedupe_correct", 0) for s in task_scores)
    dt = sum(s.get("dedupe_total", 0) for s in task_scores)
    op = sum(s.get("ops_pass", 0) for s in task_scores)
    ot = sum(s.get("ops_total", 0) for s in task_scores)
    recc = [s for s in task_scores if s["type"] == "recall"]
    creates = [f for r in task_recs for f in r.get("filings", [])
               if f["created"]]
    nr_ok = sum(1 for f in creates
                if f["next_review"] ==
                (date.today() + timedelta(days=7)).isoformat())
    return {
        "lane": lane_name,
        "capture": {"tp": tp, "fp": fp, "fn": fn,
                    "precision": round(prec, 3), "recall": round(recl, 3),
                    "f1": round(f1, 3)},
        "dedupe": {"correct": dc, "total": dt,
                   "score": round(dc / max(dt, 1), 3)},
        "sched_ops": {"pass": op, "total": ot,
                      "score": round(op / max(ot, 1), 3),
                      "next_review_default_ok": nr_ok,
                      "creates": len(creates)},
        "recall": {"correct": sum(1 for s in recc if s.get("recall_ok") is True),
                   "total": sum(1 for s in recc if s.get("recall_ok") is not None),
                   "unscored": sum(1 for s in recc if s.get("recall_ok") is None)},
        "loop": {"completed": sum(1 for s in task_scores if s["completed"]),
                 "total": len(task_scores),
                 "lat_mean": round(statistics.mean(lat), 1) if lat else None,
                 "lat_p50": round(statistics.median(lat), 1) if lat else None,
                 "tokens_in": tok_in, "tokens_out": tok_out,
                 "arg_repairs": sum(r.get("arg_repairs", 0)
                                    for r in task_recs),
                 "arg_errors": sum(r.get("arg_errors", 0)
                                   for r in task_recs),
                 "json_retries": sum(r.get("json_retries", 0)
                                     for r in task_recs),
                 "json_mode": (task_recs[-1].get("json_mode")
                               if task_recs else None),
                 "cost_usd": 0.0},
    }


def _using_gateway() -> bool:
    base = os.environ.get("GEMINI_BASE_URL", "").rstrip("/")
    return bool(base) and not base.startswith(gemini_rest.DIRECT_BASE)


def _gateway_key() -> str | None:
    return load_secret(
        ("LITELLM_KEY_CHABA", "LITELLM_KEY", "GEMINI_API_KEY"),
        env_files=("~/.config/secrets/litellm-keys.env",
                   "~/.config/secrets/litellm-ada.env",
                   "~/.config/secrets/litellm.env"))


def _ollama_get(root: str, path: str, timeout: int = 15):
    req = urllib.request.Request(root.rstrip("/") + path)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ollama_preflight(root: str, model: str, min_toks: float,
                     timeout: int = 180) -> tuple[bool, list[str]]:
    """Pre-flight an ollama host before benching a model against it.

    2026-12-07 incident: --ollama-model hermes3:8b on omen's 4GB GTX 1650
    CPU-offloaded at ~4 tok/s and ground ~3.5h of failing calls before
    anyone killed it. Checks, in order:
      1. host reachable (/api/version)
      2. model present in /api/tags (a missing model 4xxs every call)
      3. if resident in /api/ps — VRAM share (size_vram/size)
      4. a tiny timed /api/generate — measured eval tok/s vs min_toks

    Returns (ok, report lines). The probe loads the model (keep_alive
    5m) — same thing the bench's first call would do anyway."""
    root = root.rstrip("/")
    lines: list[str] = []
    try:
        ver = _ollama_get(root, "/api/version", timeout=15)
        lines.append(f"ollama {ver.get('version', '?')} at {root}")
    except Exception as exc:
        return False, lines + [
            f"preflight FAIL: {root} unreachable: {exc}"]
    try:
        tags = _ollama_get(root, "/api/tags", timeout=15)
    except Exception as exc:
        return False, lines + [f"preflight FAIL: /api/tags: {exc}"]
    models = tags.get("models") or []

    def _name(m):
        return m.get("name") or m.get("model") or ""

    entry = next(
        (m for m in models
         if _name(m) == model
         or _name(m) == model + ":latest"
         or _name(m).split(":")[0] == model.split(":")[0]), None)
    if entry is None:
        have = ", ".join(sorted(_name(m) for m in models)[:12]) or "?"
        return False, lines + [
            f"preflight FAIL: model {model!r} not on {root} "
            f"(have: {have}) — every call would 4xx",
            "on a small-GPU host prefer llama3.2:3b or qwen3:0.6b"]
    det = entry.get("details") or {}
    lines.append(
        f"model {model}: {(entry.get('size') or 0) / 1e9:.1f}GB blob, "
        f"{det.get('parameter_size', '?')} "
        f"{det.get('quantization_level', '')}".rstrip())

    try:
        ps = _ollama_get(root, "/api/ps", timeout=15)
    except Exception:
        ps = {}
    resident = next(
        (m for m in (ps.get("models") or [])
         if _name(m) == model or _name(m).split(":")[0]
         == model.split(":")[0]), None)
    if resident:
        size = resident.get("size") or 1
        share = (resident.get("size_vram") or 0) / size
        lines.append(
            f"resident: processor={resident.get('processor', '?')} "
            f"vram_share={share:.0%}")
        if share < 0.5:
            lines.append("  warning: mostly CPU-resident — "
                         "expect CPU-speed tokens")

    body = {"model": model,
            "prompt": "Reply with the single word: ok",
            "stream": False, "keep_alive": "5m",
            "options": {"num_predict": 24, "temperature": 0}}
    try:
        req = urllib.request.Request(
            root + "/api/generate", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
    except Exception as exc:
        return False, lines + [f"preflight FAIL: probe generate: {exc}"]
    eval_count = d.get("eval_count") or 0
    eval_dur = (d.get("eval_duration") or 0) / 1e9
    tps = eval_count / eval_dur if eval_dur else 0.0
    lines.append(
        f"probe: {eval_count} tok in {eval_dur:.1f}s eval "
        f"= {tps:.1f} tok/s "
        f"(load {(d.get('load_duration') or 0) / 1e9:.1f}s)")
    if eval_count <= 0:
        lines.append("probe: no eval tokens — tok/s floor skipped")
    elif min_toks and tps < min_toks:
        return False, lines + [
            f"preflight FAIL: {tps:.1f} tok/s < floor {min_toks:g} — "
            "the model CPU-offloads on this host; the bench would "
            "grind for hours (2026-12-07: hermes3:8b on omen's 4GB "
            "GTX 1650 ran ~4 tok/s for 3.5h+). Use a smaller model "
            "(llama3.2:3b, qwen3:0.6b) or rerun with "
            "--ollama-min-toks 0 / --no-ollama-preflight to bypass."]
    return True, lines


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lanes", nargs="+",
                    default=["current", "clawbot", "hermes"],
                    choices=["current", "clawbot", "hermes", "opencode",
                             "local-colibri",
                              "devbot"])
    ap.add_argument("--opencode-model", nargs="+",
                    default=[OPENCODE_DEFAULT_MODEL],
                    help="model(s) for the opencode lane, provider/id "
                         f"(default {OPENCODE_DEFAULT_MODEL} — opencode/ "
                         "ids are the Zen free tier, litellm/ ids are "
                         "gateway routes; repeatable via multiple values, "
                         "each becomes its own lane)")
    ap.add_argument("--opencode-host", default=OPENCODE_DEFAULT_HOST,
                    help="host that runs `opencode run` for the "
                         f"opencode lane (default {OPENCODE_DEFAULT_HOST} "
                         "over ssh; 'local' runs the local binary)")
    ap.add_argument("--opencode-timeout", type=int,
                    default=OPENCODE_TIMEOUT,
                    help="per-turn timeout (s) for the opencode lane "
                         f"(default {OPENCODE_TIMEOUT})")
    ap.add_argument("--opencode-workdir", default=None,
                    help="local dir for opencode run evidence "
                         "(events.jsonl per task + staged configs; "
                         "default: a tempdir)")
    ap.add_argument("--ollama-model", default=HERMES_MODEL,
                    help="model for the local-ollama agent lane "
                         "(default hermes3:8b; lane is renamed "
                         "local-<model> when a different model is given)")
    ap.add_argument("--ollama-timeout", type=int, default=900,
                    help="per-call timeout (s) for the local-ollama lane "
                         "(default 900 — reasoning models on a shared "
                         "RAM-offloaded GPU need more than the old 150)")
    ap.add_argument("--max-duration", type=int, default=0,
                    help="wall-clock cap (s) for the whole run — 0 = no "
                         "cap. On expiry each lane stops at its next "
                         "task boundary, remaining lanes/reps are skipped, "
                         "and partial results are still written. Bounds a "
                         "too-slow model instead of grinding for hours "
                         "(2026-12-07: hermes3:8b on omen's 4GB GTX 1650 "
                         "ran 3.5h+ at ~4 tok/s)")
    ap.add_argument("--ollama-min-toks", type=float, default=8.0,
                    help="ollama preflight eval tok/s floor (default 8 — "
                         "below it the model is CPU-offload territory; "
                         "0 disables the floor)")
    ap.add_argument("--no-ollama-preflight", action="store_true",
                    help="skip the ollama host/model/tok-s probe before "
                         "ollama-backed lanes run")
    ap.add_argument("--openai-base", default=None,
                    help="OpenAI-compatible base URL for the local-colibri "
                         "lane (default http://127.0.0.1:8000/v1 — a colibri "
                         "serve; any /v1 endpoint works)")
    ap.add_argument("--model", "--openai-model", dest="openai_model",
                    default="qwen3.6-35b",
                    help="model id the local-colibri lane requests "
                         "(default qwen3.6-35b — must equal the served "
                         "model-id: colibri answers 404 otherwise)")
    ap.add_argument("--openai-key", default=None,
                    help="bearer token for the local-colibri lane "
                         "(default none — local serves usually ignore it)")
    ap.add_argument("--openai-timeout", type=int, default=600,
                    help="per-call timeout (s) for the local-colibri lane "
                         "(default 600 — disk-streamed MoE experts start "
                         "slow)")
    ap.add_argument("--or-model", default=OR_PINNED_MODEL,
                    help="OpenRouter model for the clawbot lane "
                         f"(default {OR_PINNED_MODEL} — pinned :free for "
                         f"the store-awareness A/B; pass {OR_MODEL} for "
                         "the dynamic router)")
    ap.add_argument("--clawbot-ollama", action="store_true",
                    help="run the clawbot lane against the local ollama")
    ap.add_argument("--clawbot-timeout", type=int, default=300,
                    help="per-call timeout (s) for the clawbot lane when it "
                         "runs against a hosted endpoint (default 300; "
                         "90 was too short for hard synthesis tasks on a "
                         "reasoning model and produced 3x90s '300s' "
                         "timeouts). With --clawbot-ollama the lane uses "
                         "--ollama-timeout instead.")
    ap.add_argument("--task-budget", type=int, default=600,
                    help="soft per-task wall-clock budget (s) for agent "
                         "lanes: when reached the loop stops offering tools "
                         "and asks for the best final answer (default 600; "
                         "0 disables)")
    ap.add_argument("--no-lock", action="store_true",
                    help="skip the per-upstream-host flock that stops two "
                         "benchmarks starving the same Ollama/gateway")
    ap.add_argument("--hermes-gateway", action="store_true",
                    help="route the hermes lane through the LiteLLM gateway")
    ap.add_argument("--tasks", nargs="+", default=None,
                    help="task ids to run (default: all)")
    ap.add_argument("--progress-log", default=None,
                    help="append one JSON progress line per task to this file")
    ap.add_argument("--agent-prompt", default=None,
                    help="file whose text is appended to the agent system "
                         "prompt (the bench's skill text)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--agent-topics", action="store_true",
                    help="inject the store's existing topic list into "
                         "the agent system prompt (turn-3 store-"
                         "awareness A/B — off = baseline prompt)")
    ap.add_argument("--rescore", default=None, metavar="RESULT.json",
                    help="recompute transcript metrics in a finished "
                         "result file and rewrite it + the .md")
    ap.add_argument("--out", default=None,
                    help="output prefix (default reports/bench-edu-manage-<date>)")
    ap.add_argument("--stagnation-gate", action="store_true",
                    help="Jev loop-gate probe (scripts/jev/loop-gate.py) "
                         "after each agent-lane task; --gate-strikes "
                         "consecutive halt verdicts skips the lane's "
                         "remaining tasks (the 4.4h colibri stall guard)")
    ap.add_argument("--gate-halt-p", type=float, default=None,
                    help="noul p at/above which the gate reads halt "
                         "(default loop-gate's 0.7)")
    ap.add_argument("--gate-warn-p", type=float, default=None,
                    help="noul p at/above which the gate reads warn "
                         "(default loop-gate's 0.5)")
    ap.add_argument("--gate-strikes", type=int, default=1,
                    help="consecutive halt verdicts before the lane is "
                         "stopped (default 1 — earlier halt)")
    ap.add_argument("--gate-every", type=int, default=1,
                    help="probe cadence in completed tasks (default 1)")
    ap.add_argument("--store", choices=["mock", "board-api"], default="mock")
    ap.add_argument("--board-api-base", default="https://idc03.taila0626a.ts.net:10000")
    ap.add_argument("--board-api-source", default="wiki", choices=["wiki","wp","mddb"])
    ap.add_argument("--actor", default="ada")
    ap.add_argument("--real-writes", action="store_true")
    ap.add_argument("--audit-log", default=None)
    ap.add_argument("--audit-plan", default=None,
                    help="emit the resolved task plan as JSONL (dry-run review before --real-writes)")
    ap.add_argument("--task-json", default=None)
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--sample-kind", choices=["due","recall","mixed"], default="mixed")
    ap.add_argument("--sample-seed", type=int, default=42,
                    help="seed for reproducible canary sampling (default 42)")
    ap.add_argument("--emit-rollback", default=None)
    ap.add_argument("--rollback-out", default=None)
    args = ap.parse_args()

    # Expand devbot umbrella term
    if 'devbot' in args.lanes:
        args.lanes = ['clawbot', 'hermes', 'local-colibri', 'local-ollama']
        print('[devbot] expanding to all four bot lanes: clawbot, hermes, local-colibri, local-ollama', flush=True)

    agent_prompt = (Path(args.agent_prompt).read_text()
                    if args.agent_prompt
                    else "Respond concisely. After each tool call, immediately check whether your accumulated results already provide a complete, direct answer to the user request. "
                         "If YES — file your response immediately. "
                         "If NO — call exactly one more targeted tool, then re-evaluate. "
                         "Never loop or over-refine beyond what is needed to answer the prompt.")  # sharpened early-final nudge

    corpus = json.loads(CORPUS.read_text())
    if args.rescore:
        rescore(args.rescore, corpus)
        return
    if args.emit_rollback:
        ops=[]
        for ln in Path(args.emit_rollback).read_text().splitlines():
            if not ln.strip(): continue
            e=json.loads(ln)
            if e.get('shadow'): continue
            before=e.get('before')
            if e.get('action') in ('update','upsert') and before:
                ops.append({"op":"rollback_update","slug":before.get('slug'),"payload":{"topic":before.get('topic'),"level":before.get('level','intro'),"source":before.get('source','voice'),"content":before.get('content',''),"next_review":before.get('next_review',''),"status":before.get('status','open'),"no_th":False,"format":"html"}})
            elif e.get('action')=='create':
                ops.append({"op":"rollback_create_manual_review","slug":(e.get('result',{}).get('created') or {}).get('slug'),"note":"created by agent; review manually"})
        out=json.dumps({"rollback_ops":ops,"count":len(ops)}, ensure_ascii=False, indent=2)
        if args.rollback_out: Path(args.rollback_out).write_text(out); print(f"wrote {args.rollback_out}")
        else: print(out)
        return
    tasks = corpus["tasks"]
    if args.task_json:
        raw = sys.stdin.read() if args.task_json == '-' else Path(args.task_json).read_text()
        loaded = json.loads(raw); tasks = loaded if isinstance(loaded, list) else loaded.get("tasks", [loaded])
    if args.tasks:
        tasks = [t for t in tasks if t["id"] in args.tasks]
    if args.limit:
        tasks = tasks[: args.limit]
    if args.sample > 0:
        rng = random.Random(args.sample_seed)
        args.store = 'board-api'
        sample_store = BoardApiStore(base_url=args.board_api_base, actor=args.actor, shadow=True, source=args.board_api_source, audit_log=args.audit_log)
        rows = sample_store.list_all(); due = sample_store.due(); sampled=[]
        due_slugs = {r.get("slug") for r in due}
        kinds = [args.sample_kind] if args.sample_kind != 'mixed' else ['due','recall']
        if 'due' in kinds and len(sampled) < args.sample:
            due_pick = rng.sample([r for r in due if (r.get("topic") or "").strip()],
                                  min(3, len([r for r in due if (r.get("topic") or "").strip()])))
            sampled.append({"id":"canary-due-list","type":"ops","instruction":"List which lessons are due for review now.","ops_golden":{"kind":"due_list"},
                            "expect_topics_in_answer":[r["topic"] for r in due_pick]})
        if 'recall' in kinds:
            pool = [r for r in rows if (r.get('topic') or '').strip()]
            due_pool = [r for r in pool if r.get('slug') in due_slugs]
            other_pool = [r for r in pool if r.get('slug') not in due_slugs]
            rng.shuffle(due_pool); rng.shuffle(other_pool)
            for r in (due_pool + other_pool)[: max(0, args.sample - len(sampled))]:
                topic = r['topic'].strip()
                sampled.append({"id":f"canary-recall-{r.get('slug','x')[-6:]}","type":"recall",
                                "query":f"Do we have a lesson about {topic}?","expect_topic":topic})
        tasks = sampled[:args.sample]
        print(f"[canary] sampled {len(tasks)} read-only tasks from live store ({len(rows)} lessons, {len(due)} due, seed={args.sample_seed}) shadow={not args.real_writes}", flush=True)

    if args.audit_plan:
        plan_path = Path(args.audit_plan)
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "action": "plan",
                "store": args.store, "board_api_base": args.board_api_base,
                "source": args.board_api_source, "real_writes": args.real_writes,
                "lanes": args.lanes, "reps": args.reps, "tasks": len(tasks)}
        with plan_path.open("w", encoding="utf-8") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
            for t in tasks:
                f.write(json.dumps({"action": "task", "task": t},
                                   ensure_ascii=False) + "\n")
        print(f"[audit-plan] wrote {len(tasks)} tasks to {plan_path} (dry-run, no lanes executed)", flush=True)
        return

    if _using_gateway():
        # LiteLLM virtual key, not a Google key. Do not let
        # GEMINI_API_KEY_FREE win when GEMINI_BASE_URL points at hub.
        gkey = _gateway_key()
    else:
        gkey = load_secret(("GEMINI_API_KEY_FREE", "GEMINI_API_KEY",
                            "GOOGLE_API_KEY"))
    orkey = load_secret(("OPENROUTER_API_KEY",),
                        env_files=("~/.config/secrets/openrouter.env",
                                   "~/.config/secrets/litellm-keys.env",
                                   "~/.config/secrets/litellm-ada.env"))
    litellm_url = load_secret(
        ("LITELLM_URL",),
        env_files=("~/.config/secrets/litellm-keys.env",
                   "~/.config/secrets/litellm-ada.env"))
    litellm_key = load_secret(
        ("LITELLM_KEY_BENCH", "LITELLM_KEY"),
        env_files=("~/.config/secrets/litellm-keys.env",
                   "~/.config/secrets/litellm-ada.env"))
    ollama = os.environ.get("OLLAMA_URL",
                            "http://100.75.102.88:11434").rstrip("/")

    lanes = {}
    if "current" in args.lanes:
        lanes["current"] = {"kind": "scripted", "model": CURRENT_MODEL}
    if "clawbot" in args.lanes:
        base, key, model = OR_BASE, orkey, args.or_model
        if args.clawbot_ollama:
            base, key = ollama + "/v1", "ollama"
        elif litellm_url and litellm_key and (
                model == OR_MODEL or "/" not in model):
            # Gateway aliases (no '/') and the dynamic router resolve on
            # litellm; raw OR slugs (vendor/model[:free]) always go
            # direct so a pinned A/B model is identical on every host.
            base = litellm_url.rstrip("/")
            if not base.endswith("/v1"):
                base += "/v1"
            key = litellm_key
            if model == OR_MODEL:
                model = LITELLM_FREE_MODEL
        clawbot_timeout = (args.ollama_timeout if args.clawbot_ollama
                           else args.clawbot_timeout)
        lanes["clawbot"] = AgentLane(
            "clawbot", base, key, model, clawbot_timeout,
            extra_system=agent_prompt, task_budget=args.task_budget)
    if "hermes" in args.lanes:
        hmodel = args.ollama_model
        if args.hermes_gateway and litellm_url and litellm_key:
            if hmodel == HERMES_MODEL: hmodel = "gemini-3.5-flash-lite"
            lname = "hermes"; hbase = litellm_url.rstrip("/")
            if not hbase.endswith("/v1"): hbase += "/v1"
            lanes[lname] = AgentLane(lname, hbase, litellm_key, hmodel, args.ollama_timeout, extra_system=agent_prompt, task_budget=args.task_budget)
        else:
            lname = ("hermes" if hmodel == HERMES_MODEL else "local-" + re.sub(r"[^a-z0-9]+", "-", hmodel.lower()))
            lanes[lname] = AgentLane(lname, ollama + "/v1", "ollama", hmodel, args.ollama_timeout, extra_system=agent_prompt, task_budget=args.task_budget)
    if "local-colibri" in args.lanes:
        obase = (args.openai_base or "http://127.0.0.1:8000/v1").rstrip("/")
        if not obase.endswith("/v1"):
            obase += "/v1"
        lanes["local-colibri"] = AgentLane(
            "local-colibri", obase, args.openai_key,
            args.openai_model, args.openai_timeout,
            extra_system=agent_prompt, task_budget=args.task_budget)
    if "opencode" in args.lanes:
        for m in args.opencode_model:
            lanes[opencode_lane_name(m)] = OpencodeLane(
                opencode_lane_name(m), m, host=args.opencode_host,
                timeout=args.opencode_timeout, extra_system=agent_prompt,
                work_root=args.opencode_workdir)

    # One bench per upstream host at a time — three concurrent runs on
    # omen's ollama caused the Errno 110 connection-timeout storm.
    if not args.no_lock:
        _lock_files = _acquire_host_locks(
            [l.base for l in lanes.values() if isinstance(l, AgentLane)])

    # Ollama preflight — any lane whose base is the local ollama /v1 gets
    # a reachability + model-presence + measured-tok/s probe before the
    # first billed-ish call. A model that can't serve at a usable rate
    # fails fast here instead of grinding HTTP errors for hours.
    ollama_v1 = ollama + "/v1"
    preflight_targets = sorted({
        (l.base, l.model) for l in lanes.values()
        if isinstance(l, AgentLane) and l.base == ollama_v1})
    if preflight_targets and not args.no_ollama_preflight:
        for base, model in preflight_targets:
            root = base[:-3] if base.endswith("/v1") else base
            ok, notes = ollama_preflight(
                root, model, min_toks=args.ollama_min_toks)
            for n in notes:
                print(f"[ollama-preflight] {n}", flush=True)
            if not ok:
                print("ollama preflight failed — fix the model/host or "
                      "rerun with --no-ollama-preflight",
                      file=sys.stderr)
                sys.exit(2)

    out_prefix = args.out or str(
        REPO / "reports" / f"bench-edu-manage-{date.today().isoformat()}")
    all_scores, all_recs, drafts = {}, {}, []
    lg = load_loop_gate()
    if args.stagnation_gate and lg is None:
        print("[gate] loop-gate.py not loadable — flag is a no-op",
              flush=True)
    run_t0 = time.time()
    for rep in range(args.reps):
        for name, lane in lanes.items():
            print(f"[{name}] rep {rep + 1}", flush=True)
            t_scores, t_recs = [], []
            gate_streak, gate_halt = 0, None
            dur_cap = None
            for ti, task in enumerate(tasks):
                if (args.max_duration
                        and time.time() - run_t0 > args.max_duration):
                    dur_cap = {"at_task": task["id"], "rep": rep + 1,
                               "elapsed_s": round(time.time() - run_t0, 1),
                               "ran": len(t_recs),
                               "skipped": len(tasks) - ti}
                    print(f"  [cap] --max-duration {args.max_duration}s "
                          f"hit after {len(t_recs)}/{len(tasks)} tasks",
                          flush=True)
                    break
                if args.store == "board-api":
                    store = BoardApiStore(base_url=args.board_api_base, actor=args.actor, shadow=not args.real_writes, source=args.board_api_source, audit_log=args.audit_log)
                else:
                    seed = task.get("seed"); seed_rows = corpus.get("seeds", {}).get(seed, []) if seed else []
                    store = MockStore(seed_rows)
                if name == "current":
                    topics = ([r["topic"] for r in store.list_all()] if args.agent_topics else None)
                    rec = run_current(task, store, gkey, None, topics=topics)
                else:
                    rec = run_agent_task(lane, task, store, store_aware=args.agent_topics)
                stats_drafts(rec, task, store); sc = score_task(task, store, rec)
                if isinstance(store, BoardApiStore):
                    rec["shadow_writes"] = store.shadow_writes
                    rec["store"] = {"kind":"board-api","shadow":store.shadow,"base":store.base_url,"source":store.source}
                t_scores.append(sc); t_recs.append(rec)
                for f in rec.get("filings", []):
                    drafts.append({"lane": name, "task": task["id"],
                                   "slug": f["slug"], "topic": f["topic"],
                                   "html": f["content"],
                                   "q": next(
                                       (k["match"][0] for k in task.get("keep", [])
                                        if topic_matches(f["topic"], k["match"])),
                                       f["topic"])})
                print(f"  {task['id']:28s} ok={sc['completed']} "
                      f"{sc.get('notes', [])} lat={rec['latency']:.0f}s"
                      + (f" err={rec['err']}" if rec.get("err") else ""),
                      flush=True)
                if args.progress_log:
                    with open(args.progress_log, "a") as fh:
                        fh.write(json.dumps({
                            "rep": rep + 1, "lane": name,
                            "task": task["id"], "ok": sc["completed"],
                            "err": rec.get("err"),
                            "latency": rec["latency"]}) + "\n")
                # --- stagnation gate (opt-in, agent lanes only) ---
                # After each task the probe judges the trajectory so
                # far; --gate-strikes consecutive halt verdicts stops
                # the lane early instead of grinding identical
                # failures for hours (colibri-bench 2026-10-24).
                if (args.stagnation_gate and lg is not None
                        and name != "current"
                        and ti + 1 >= 3
                        and (ti + 1) % max(1, args.gate_every) == 0):
                    try:
                        gv = lg.gate(
                            bench_loop_state(name, lane, t_scores,
                                             t_recs, rep),
                            halt_p=args.gate_halt_p,
                            warn_p=args.gate_warn_p)
                    except Exception as e:
                        gv = {"verdict": "unknown",
                              "error": str(e)[:120]}
                    gverdict = gv.get("verdict") or "unknown"
                    gp = (gv.get("noul") or {}).get("p")
                    gchoice = (gv.get("choice") or {}).get("action")
                    gback = gv.get("backends")
                    if gverdict == "halt":
                        gate_streak += 1
                    else:
                        gate_streak = 0
                    if gverdict != "continue":
                        print(f"  [gate] {gverdict} after "
                              f"{len(t_recs)} tasks "
                              f"(noul p={gp} choice={gchoice} "
                              f"backends={gback})", flush=True)
                    if gate_streak >= args.gate_strikes:
                        gate_halt = {
                            "at_task": task["id"], "rep": rep + 1,
                            "verdict": gverdict, "noul": gv.get("noul"),
                            "choice": gv.get("choice"),
                            "strikes": gate_streak,
                            "ran": len(t_recs),
                            "skipped": len(tasks) - ti - 1}
                        print(f"  [gate] HALT — stopped lane after "
                              f"{len(t_recs)}/{len(tasks)} tasks",
                              flush=True)
                        break
            agg = aggregate(name, t_scores, t_recs)
            if gate_halt:
                agg["gate"] = gate_halt
            if dur_cap:
                agg["duration_cap"] = dur_cap
            all_scores.setdefault(name, []).append(agg)
            all_recs.setdefault(name, []).extend(
                {"rep": rep + 1, "task": s["id"],
                 **{k: v for k, v in r.items()
                                     if k != "calls"},
                 "tool_calls": len(r["calls"])}
                for s, r in zip(t_scores, t_recs))
            print(f"  -> F1={agg['capture']['f1']} dedupe={agg['dedupe']['score']} "
                  f"ops={agg['sched_ops']['score']} "
                  f"recall={agg['recall']['correct']}/{agg['recall']['total']} "
                  f"p50={agg['loop']['lat_p50']}s")

    judged = {}
    if not args.no_judge and gkey:
        print(f"[judge] {JUDGE_MODEL} grading {len(drafts)} drafts")
        jfb = []
        if litellm_url and litellm_key:
            # Paid-lite first (pennies per run) then a free Gemini leg so a
            # direct-key daily cap never leaves drafts ungraded. Never fall
            # back to or-free-nemotron-35 here: its summary chain lands on
            # omen's CPU-offloaded qwen3:14b and can hang for minutes.
            for fm in ("gemini-3.5-flash-lite",
                       "gemini-3.5-flash-lite-free"):
                jfb.append((litellm_url, litellm_key, fm))
        _jcounts = judge_drafts(drafts, key=gkey, fallbacks=jfb)
        if _jcounts:
            print(f"[judge] graded by {_jcounts}", flush=True)
        for lane in all_scores:
            ds = [d["judge"] for d in drafts
                  if d["lane"] == lane and d["judge"]]
            if ds:
                axes = ["direct_answer", "accuracy", "structure",
                        "hygiene", "length"]
                judged[lane] = {
                    "n": len(ds),
                    "mean": round(statistics.mean(
                        sum(float(x.get(a, 0)) for a in axes) / 5
                        for x in ds), 2),
                    **{a: round(statistics.mean(
                        float(x.get(a, 0)) for x in ds), 2) for a in axes}}
    for lane, aggs in all_scores.items():
        all_scores[lane][-1]["draft_quality"] = judged.get(lane)

    is_canary = (args.store == 'board-api' or bool(args.task_json) or args.sample > 0)
    result = {"at": time.strftime("%Y-%m-%d %H:%M:%S"),
              "date": date.today().isoformat(),
              "config": {"lanes": {k: (v if isinstance(v, dict) else
                                     {"base": getattr(v, "base", ""),
                                      "model": getattr(v, "model", ""),
                                      "json_mode": getattr(
                                          v, "json_mode_ok", None),
                                      "host": getattr(v, "host", None)})
                                   for k, v in lanes.items()},
                         "judge": None if args.no_judge else JUDGE_MODEL,
                         "agent_topics": bool(args.agent_topics),
                         "repetitions": args.reps,
                         "corpus": str(CORPUS),
                          "devbot": "devbot" in args.lanes,
                         "mode": "canary" if is_canary else "benchmark",
                         "store": args.store,
                         "shadow_writes": (not args.real_writes) if args.store == 'board-api' else None,
                         "audit_log": args.audit_log,
                         "task_json": args.task_json,
                         "sample": args.sample},
              "scores": all_scores, "tasks": all_recs,
              "drafts": [{**{k: v for k, v in d.items() if k != "html"},
                         "html": (d.get("html") or "")[:8000],
                         "html_len": len(d.get("html") or "")}
                        for d in drafts]}
    jp = out_prefix + ".json"
    Path(jp).parent.mkdir(parents=True, exist_ok=True)
    Path(jp).write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(f"wrote {jp}")
    write_md(out_prefix + ".md", result)


def write_md(path, result):
    L = []
    L.append(f"# bench-edu-manage — {result['date']}")
    L.append("")
    mode = (result.get('config') or {}).get('mode', 'benchmark')
    if mode == 'canary':
        store = (result.get('config') or {}).get('store')
        shadow = (result.get('config') or {}).get('shadow_writes')
        L.append("Card: edu-agent-benchmark. "
                 f"{len(result['scores'])} education-manager lane(s) in **CANARY** mode "
                 f"(store={store}, shadow_writes={shadow}). "
                 "Ad-hoc/sampled tasks may lack golden labels; use mock-corpus reps=5 for acceptance gating.")
    else:
        L.append("Card: edu-agent-benchmark. "
                 f"{len(result['scores'])} education-manager lane(s) on one fixed "
                 "corpus (`scripts/bench-edu-corpus.json`) against a LOCAL mock "
                 "WP-lesson store — never prod WP.")
    L.append("")
    multi_rep = max((len(x) for x in result["scores"].values()), default=1) > 1
    if multi_rep:
        def mean_range(values, digits=2):
            values = [float(v) for v in values]
            if not values:
                return "n/a"
            mean = statistics.mean(values)
            if len(values) == 1:
                return f"{mean:.{digits}f}"
            return (f"{mean:.{digits}f} "
                    f"[{min(values):.{digits}f}-{max(values):.{digits}f}]")

        L.append("| lane | reps | F1 mean [range] | dedupe mean [range] | "
                 "ops mean [range] | recall mean [range] | complete | "
                 "p50 mean [range] | avg tokens in/out; draft-Q |")
        L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for lane, aggs in result["scores"].items():
            dedupe = [a["dedupe"]["score"] for a in aggs]
            ops = [a["sched_ops"]["pass"] / max(a["sched_ops"]["total"], 1)
                   for a in aggs]
            recall = [a["recall"]["correct"] / max(a["recall"]["total"], 1)
                      for a in aggs]
            done = sum(a["loop"]["completed"] for a in aggs)
            total = sum(a["loop"]["total"] for a in aggs)
            loop = [a["loop"] for a in aggs]
            judged = [a["draft_quality"]["mean"] for a in aggs
                      if a.get("draft_quality")]
            dq = (mean_range(judged) if judged else "n/a")
            L.append(
                f"| {lane} | {len(aggs)} | "
                f"{mean_range([a['capture']['f1'] for a in aggs])} | "
                f"{mean_range(dedupe)} | {mean_range(ops)} | "
                f"{mean_range(recall)} | {done}/{total} | "
                f"{mean_range([a['loop']['lat_p50'] for a in aggs])}s | "
                f"{round(statistics.mean(a['tokens_in'] for a in loop))}/"
                f"{round(statistics.mean(a['tokens_out'] for a in loop))} "
                f"(judge {dq}) |")
        L.append("")
        L.append("Ranges are across independent repetitions; completion is "
                 "the combined count. Reps remain separate in the JSON.")
        L.append("")
        L.append("## Per-repetition summary")
        L.append("| lane | rep | F1 | dedupe | ops | recall | completed | p50 |")
        L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        for lane, aggs in result["scores"].items():
            for rep, a in enumerate(aggs, start=1):
                L.append(
                    f"| {lane} | {rep} | {a['capture']['f1']} | "
                    f"{a['dedupe']['correct']}/{a['dedupe']['total']} | "
                    f"{a['sched_ops']['pass']}/{a['sched_ops']['total']} | "
                    f"{a['recall']['correct']}/{a['recall']['total']} | "
                    f"{a['loop']['completed']}/{a['loop']['total']} | "
                    f"{a['loop']['lat_p50']}s |")
    else:
        L.append("| lane | capture F1 | P / R | dedupe | sched/ops | recall | "
                 "draft-Q (judge) | completed | p50 lat | tokens in/out |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        for lane, aggs in result["scores"].items():
            a = aggs[-1]
            dq = a.get("draft_quality") or {}
            L.append(
                f"| {lane} | {a['capture']['f1']} | "
                f"{a['capture']['precision']} / {a['capture']['recall']} | "
                f"{a['dedupe']['correct']}/{a['dedupe']['total']} | "
                f"{a['sched_ops']['pass']}/{a['sched_ops']['total']} | "
                f"{a['recall']['correct']}/{a['recall']['total']} | "
                f"{dq.get('mean', 'n/a')} (n={dq.get('n', 0)}) | "
                f"{a['loop']['completed']}/{a['loop']['total']} | "
                f"{a['loop']['lat_p50']}s | "
                f"{a['loop']['tokens_in']}/{a['loop']['tokens_out']} |")
    L.append("")
    L.append("## Per-task")
    for lane, recs in result["tasks"].items():
        L.append(f"\n### {lane}")
        for r in recs:
            fl = ", ".join(
                f"{f['topic']}({'new' if f['created'] else 'upd'})"
                for f in r.get("filings", []))
            L.append(
                f"- rep={r.get('rep', 1)} `{r['task']}` "
                f"completed={r['completed']} "
                f"calls={r.get('tool_calls', 0)} llm={r.get('llm_calls', 0)} "
                f"lat={r.get('latency', 0):.0f}s"
                + (f" filed: {fl}" if fl else "")
                + (f" ERR={r['err']}" if r.get("err") else ""))
    L.append("")
    L.append("## Method notes")
    configs = result["config"]["lanes"]
    if "current" in configs:
        L.append("- `current` = real pipeline path (mechanical filter -> "
                 "flash-lite classify with the production CLASSIFY_PROMPT -> "
                 "draft with DRAFT_PROMPT -> lesson-add upsert semantics "
                 "incl. its meta-overwrite quirk). Ops/recall run the "
                 "documented scripted-equivalent (deterministic).")
    if "clawbot" in configs:
        or_model = configs["clawbot"].get("model", OR_PINNED_MODEL)
        L.append("- `clawbot` = OpenClaw-shaped tool loop (same system-prompt "
                 f"duties + store CRUD tools) on `{or_model}`. The real "
                 "gateway on tony-omen is loopback:18789 — unreachable over "
                 "tailnet — so the surface is emulated in-process.")
    if multi_rep:
        for lane, recs in result["tasks"].items():
            reps = {}
            for record in recs:
                rep = record.get("rep", 1)
                reps.setdefault(rep, set()).update(record.get("models") or [])
            for rep, models in sorted(reps.items()):
                if models:
                    L.append(f"- `{lane}` rep {rep} returned model IDs: "
                             + ", ".join(f"`{m}`" for m in sorted(models)))
    for lk, lc in configs.items():
        if lk.startswith("local-") or lk == "hermes":
            L.append(f"- `{lk}` = identical loop on "
                     f"{lc.get('base', 'Ollama /v1')} {lc.get('model')}.")
        if lk == "opencode" or lk.startswith("opencode-"):
            L.append(f"- `{lk}` = text-protocol tool loop over "
                     f"`opencode run --standalone` on {lc.get('host')} "
                     f"({lc.get('model')}); the rendered agent denies "
                     "every builtin tool + MCP and the bench executes "
                     "{\"name\",\"arguments\"} JSON calls against the "
                     "same MockStore — measures the opencode surface + "
                     "model, not an OpenAI-compat endpoint. Latency "
                     "includes per-turn ssh + opencode startup.")
    if multi_rep:
        fid = "; ".join(
            f"{lane}: " + " | ".join(
                f"rep{rep}: repairs={a['loop'].get('arg_repairs', 0)} "
                f"errors={a['loop'].get('arg_errors', 0)} "
                f"retries={a['loop'].get('json_retries', 0)}"
                for rep, a in enumerate(aggs, start=1))
            for lane, aggs in result["scores"].items()
            if aggs and "arg_repairs" in aggs[-1]["loop"])
    else:
        fid = "; ".join(
            f"{lane}: arg_repairs={a['loop'].get('arg_repairs', 0)} "
            f"arg_errors={a['loop'].get('arg_errors', 0)} "
            f"json_retries={a['loop'].get('json_retries', 0)} "
            f"json_mode={'on' if a['loop'].get('json_mode') else 'off'}"
            for lane, aggs in result["scores"].items()
            for a in aggs[-1:]
            if "arg_repairs" in a["loop"])
    if fid:
        L.append("- Structured-output counters (turn-2 loop change — args "
                 "repair, schema-retry, forced-JSON escalation): " + fid)
    if result["config"].get("judge"):
        judge_note = f"Judge = {result['config']['judge']}."
        if "current" in configs and result["config"]["judge"] == configs[
                "current"].get("model"):
            judge_note += (" It is also the `current` lane's model; the "
                           "symmetry caveat applies to draft-quality.")
        L.append("- " + judge_note)
    else:
        L.append("- Draft quality was not judged; saved HTML filings can "
                 "be scored offline.")
    Path(path).write_text("\n".join(L) + "\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
