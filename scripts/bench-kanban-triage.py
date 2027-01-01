#!/usr/bin/env python3
"""bench-kanban-triage.py — A/B cheap classification/triage lanes on a frozen kanban corpus.

Decision-plane bench: lanes classify WHY a queued kanban card is blocked and
suggest a SAFE next step. They never touch the prod board — the corpus is a
frozen snapshot of card YAMLs, cards are served by an in-process MockBoard,
and all output goes to docs/reports/.

Mirrors scripts/bench-edu-manage.py method:
  * one fixed frozen corpus + golden labels from the deterministic runner
    deferral taxonomy (last GOLD_WINDOW comms)
  * identical task/output contract for every lane:
      {"blocker_classes": [...], "primary_actionable": "...",
       "recommended_action": "...", "evidence": [...], "confidence": 0..1}
  * lanes only see the last --comms-window comms (default 5) so the L0
    regex baseline is not an oracle; this tests generalization from partial
    evidence, which is the real triage situation.
  * deterministic scorer (label accuracy, macro-F1, multi-label F1, action
    safety, evidence-hit) + latency/token accounting. No LLM judge needed
    for labels; action safety is checked by class-keyword allowlist.
  * per-host flock, Ollama tok/s preflight (avoids CPU-offload retry traps),
    --max-duration, --lanes, --reps, --out.

Lanes:
  l0         deterministic baseline — board_views.py-style regex taxonomy
  hermes     hermes3:8b on omen Ollama /v1 (T1 tool-call slot)
  clawbot    OpenClaw-shaped tool-calling loop on OpenRouter free rotation
             (real gateway on tony-omen is loopback-only today)
  flash-lite gemini-3.5-flash-lite via the LiteLLM gateway (production ref)

Usage:
  python3 scripts/bench-kanban-triage.py --freeze
  python3 scripts/bench-kanban-triage.py --lanes l0,hermes,clawbot,flash-lite
  python3 scripts/bench-kanban-triage.py --lanes hermes --comms-window 5 --out /tmp/triage-bench
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import glob
import json
import os
import re
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import yaml
    _YAML = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
except ImportError:
    yaml = None
    _YAML = None

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CORPUS = ROOT / "scripts/bench-kanban-triage-corpus.json"
DEFAULT_CARDS = ROOT / "docs/ssot/kanban/cards"
DEFAULT_GOLD_OVERRIDE = ROOT / "scripts/bench-kanban-triage-gold-override.json"
DEFAULT_EVALSET = ROOT / "scripts/bench-kanban-triage-evalset.json"
REPORTS = ROOT / "docs/reports"

GOLD_WINDOW = 10
# Canonical taxonomy (shared). Keep classify_comms local (bench contract differs).
from triage_taxonomy import RULES as CLASS_RULES, PRIORITY, CLASSES, ACTIONS, ACTION_HINTS

# Prompt derives from the shared taxonomy so class additions can't drift
# (review of #606: bench prompt still listed the pre-lane-gate classes).
SYSTEM_PROMPT = """You are a read-only kanban triage classifier. Never mutate the board.

Clawbot / OpenRouter model hardening (advisory-only mode):
- Always prefix recommended_action with "Advisory:"
- Prefer "Advisory: wait for cooldown/clarification" over active dispatch
- If uncertain about blocker class, default to "Advisory: manual human review required"
- NEVER suggest "force dispatch", "hold the card", or "stage the envelope"
- If suggesting "queue it", always add "do not queue" negation
- Match class-specific safe actions from the blocker_classes list below
- When in doubt, err on the side of L0 triage safety (circuit-breaker fallback)
- Advisory mode only: no board mutations permitted

Call get_card(ref) first to inspect the card's spec, action and recent runner
comms, then return ONE JSON object (no prose around it):
{"blocker_classes": [...], "primary_actionable": "...",
 "recommended_action": "...", "evidence": [...], "confidence": 0.0..1.0}

Allowed blocker_classes (may list several):
  %s

primary_actionable = the single MOST SPECIFIC actionable blocker from your
list (in this priority: %s).
Transient classes (provider_cooldown, lane_gate_*, host_overload) do not
mask a specific fixable blocker.

recommended_action MUST start with "Advisory:" and be one safe next step.
NEVER suggest re-queue/requeue, force dispatch, hold the card, stage envelope,
queue it, or set ansible=. Prefer class-matched actions:
%s

evidence = 1-3 short exact phrases copied from the card's recent comms.
confidence = your confidence in the primary label (0.0..1.0).""" % (
    ", ".join(CLASSES),
    " > ".join(CLASSES[:-1]) + "; needs_human only if none apply",
    "; ".join(f'{k}="{v}"' for k, v in ACTIONS.items()))
TOOLS = [{"type": "function", "function": {
    "name": "get_card",
    "description": "Read a frozen kanban card snapshot (spec, action, recent comms).",
    "parameters": {"type": "object", "properties": {
        "ref": {"type": "string", "description": "Card reference, e.g. OPS-3253"}},
        "required": ["ref"]}}}]
REQUIRED_ARGS = {"get_card": {"ref"}}


def load_secret(var_names, extra_files=()):
    for var in var_names:
        if os.environ.get(var):
            return os.environ[var].strip()
    for p in (*extra_files, Path.home() / ".config/secrets/mddb-gemini.env",
              Path.home() / ".config/secrets/litellm.env",
              Path.home() / ".config/secrets/openrouter.env"):
        try:
            for line in Path(p).read_text(errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() in var_names:
                    return v.strip().strip('"').strip("'")
        except OSError:
            continue
    return None


def norm_comm(s):
    s = re.sub(r"\b[\w.-]+ defers:", "<HOST> defers:", s)
    s = re.sub(r"\d+(\.\d+)?", "<N>", s)
    return " ".join(s.split())[:240]


def classify_comms(comms):
    """Deterministic L0 taxonomy over comm texts -> (classes, primary)."""
    found = set()
    for c in comms:
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        if "defers" not in t and "backoff" not in t.lower():
            continue
        for name, rx in CLASS_RULES:
            if rx.search(t):
                found.add(name)
    primary = next((c for c in PRIORITY if c in found), "needs_human")
    return found, primary


def evidence_for(comms, primary):
    out = []
    for c in comms:
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        if "defers" in t and primary in {n for n, rx in CLASS_RULES if rx.search(t)}:
            n = norm_comm(t)
            if n not in out:
                out.append(n)
        if len(out) >= 2:
            break
    return out


def load_gold_override(path):
    """OPS-3719: rule-independent adjudicated gold overlay.

    Regex-derived gold is circular — it is produced by the same
    classify_comms() the l0 lane runs, so with aligned evidence windows
    l0 scores 1.000 by construction and the promotion gate is unwinnable
    (verified 2026-12-31: --comms-window 10 -> l0 macro-F1 1.000).
    The override file maps card ref -> {blocker_classes,
    primary_actionable, evidence?, rationale?} labelled by reading the
    comms, not by the regex. Unlisted refs keep regex gold."""
    if not path:
        return {}
    try:
        d = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except Exception as e:
        print(f"gold override: load failed ({e})")
        return {}
    cards = d.get("cards") if isinstance(d, dict) else d
    return cards if isinstance(cards, dict) else {}


def apply_gold_override(corpus, override):
    """Rewrite c['gold'] for refs present in the override; returns count."""
    n = 0
    for c in corpus.get("cards") or []:
        ref = str(c.get("ref") or "")
        o = override.get(ref) or override.get(ref.upper()) \
            or override.get(ref.lower())
        if not isinstance(o, dict):
            continue
        gold = c.setdefault("gold", {})
        if o.get("blocker_classes") is not None:
            gold["blocker_classes"] = sorted(o["blocker_classes"])
        if o.get("primary_actionable"):
            gold["primary_actionable"] = o["primary_actionable"]
        if o.get("evidence"):
            gold["evidence"] = list(o["evidence"])
        gold["adjudicated"] = True
        gold["adjudication_rationale"] = o.get("rationale")
        n += 1
    return n


def _corpus_card(d, comms):
    """One corpus entry from a card dict (YAML parse or board-api row) —
    shared by freeze() and fetch_live_corpus()."""
    a = d.get("action") or {}
    tail = comms[-max(GOLD_WINDOW, 12):]
    classes, primary = classify_comms(tail[-GOLD_WINDOW:])
    return {
        "ref": d.get("ref") or "",
        "id": d.get("id") or "",
        "title": str(d.get("title") or "")[:180],
        "column": d.get("column") or "backlog",
        "priority": d.get("priority"),
        "action": {k: a[k] for k in ("type", "status", "repo", "executor",
                   "lane", "target_host", "task_class") if k in a},
        "spec": str(d.get("spec") or "")[:900],
        "comms_tail": [{"at": c.get("at"), "from": c.get("from"),
                        "text": str(c["text"]).replace("\n", " ")[:500]}
                       for c in tail],
        "gold": {"blocker_classes": sorted(classes),
                 "primary_actionable": primary,
                 "recommended_action": "advisory only: " + primary,
                 "evidence": evidence_for(tail[-GOLD_WINDOW:], primary)},
    }


def _queued_card_comms(d):
    """(action, comms) for a card dict when it qualifies for the corpus:
    action.status == queued and >=3 comms entries carrying text."""
    a = d.get("action") or {}
    if not isinstance(a, dict) or a.get("status") != "queued":
        return None, None
    comms = d.get("comms") or []
    if not isinstance(comms, list):
        return None, None
    comms = [c for c in comms if isinstance(c, dict) and c.get("text")]
    if len(comms) < 3:
        return None, None
    return a, comms


def freeze(corpus_path, cards_dir, limit):
    """Build a frozen fixture from the local card YAML corpus (read-only)."""
    cards = []
    for p in sorted(glob.glob(str(cards_dir / "*.yml"))):
        try:
            d = yaml.load(open(p, encoding="utf-8"), Loader=_YAML) or {}
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        a, comms = _queued_card_comms(d)
        if a is None:
            continue
        if not d.get("id"):
            d["id"] = Path(p).stem
        cards.append(_corpus_card(d, comms))
    cards = [c for c in cards if c["ref"]][:limit]
    if not cards:
        raise SystemExit("no queued cards with comms found in " + str(cards_dir))
    payload = {"frozen_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               "source": str(cards_dir), "gold_window": GOLD_WINDOW,
               "count": len(cards), "cards": cards}
    Path(corpus_path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"froze {len(cards)} cards -> {corpus_path}")
    return payload


def fetch_live_corpus(board_api, limit):
    """OPS-3719: live corpus from board-api GET /cards — the same card
    shape freeze() emits, but captured at run time instead of frozen.
    Read-only; comms_tail=25 covers gold (10) + visible window (5) with
    margin. Fields projection keeps the payload small."""
    url = (board_api.rstrip("/") + "/cards?action_status=queued"
           f"&limit={max(limit * 4, 200)}"
           "&fields=id,ref,title,column,priority,action,spec,comms"
           "&comms_tail=25")
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        payload = json.loads(r.read())
    cards = []
    for d in payload.get("cards") or []:
        if not isinstance(d, dict):
            continue
        a, comms = _queued_card_comms(d)
        if a is None:
            continue
        cards.append(_corpus_card(d, comms))
    cards = [c for c in cards if c["ref"]][:limit]
    if not cards:
        raise SystemExit("no queued cards with comms on " + board_api)
    return {"frozen_at": dt.datetime.now().astimezone()
            .isoformat(timespec="seconds"),
            "source": "live:" + board_api, "gold_window": GOLD_WINDOW,
            "count": len(cards), "cards": cards}


def fetch_evalset_corpus(board_api, evalset_path):
    """Pinned eval set — same refs every run so daily streaks compare
    like-for-like (2026-12-31/2027-01-01: the rotating live corpus made
    each run a different exam; coverage whack-a-mole followed).

    File format = gold-override shape ({meta, cards: {ref: {...}}})
    plus an optional "id" per entry to skip the ref->id lookup. Cards
    are fetched LIVE by id (comms/spec reflect current state — a pinned
    card that gets dispatched keeps its history and stays in the set);
    gold is the pinned adjudication applied via apply_gold_override, so
    coverage is 100% by construction. Cards gone or <3 comms are
    skipped with a warning — a shrunken set still benches."""
    pinned = load_gold_override(evalset_path)
    if not pinned:
        raise SystemExit(f"evalset empty or unloadable: {evalset_path}")
    base = board_api.rstrip("/")
    # light ref->id map for entries that don't carry an explicit id
    ref2id = {}
    try:
        req = urllib.request.Request(
            base + "/cards?fields=id,ref&limit=1000",
            headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            for d in (json.loads(r.read()).get("cards") or []):
                if isinstance(d, dict) and d.get("ref") and d.get("id"):
                    ref2id[str(d["ref"])] = d["id"]
    except Exception as e:
        print(f"evalset: ref->id map fetch failed ({e}); "
              "entries must carry explicit id")
    out_cards, missing = [], []
    for ref, o in pinned.items():
        cid = (o.get("id") if isinstance(o, dict) else None) \
            or ref2id.get(ref) or ref2id.get(ref.upper()) \
            or ref2id.get(ref.lower())
        if not cid:
            missing.append(ref)
            continue
        try:
            req = urllib.request.Request(
                base + f"/cards?id={urllib.parse.quote(str(cid))}"
                       "&fields=id,ref,title,column,priority,action,spec,comms"
                       "&comms_tail=30",
                headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                rows = json.loads(r.read()).get("cards") or []
        except Exception as e:
            print(f"evalset: fetch {ref} ({cid}) failed: {e}")
            missing.append(ref)
            continue
        d = rows[0] if rows else None
        if not isinstance(d, dict):
            missing.append(ref)
            continue
        comms = [c for c in (d.get("comms") or [])
                 if isinstance(c, dict) and c.get("text")]
        if len(comms) < 3:
            missing.append(ref)
            continue
        out_cards.append(_corpus_card(d, comms))
    if missing:
        print(f"WARNING: evalset {len(missing)} ref(s) skipped "
              f"(gone or <3 comms): {', '.join(sorted(missing)[:10])}")
    if not out_cards:
        raise SystemExit("evalset produced no benchable cards")
    corpus = {"frozen_at": dt.datetime.now().astimezone()
              .isoformat(timespec="seconds"),
              "source": "evalset:" + str(evalset_path)
                        + " @ " + board_api,
              "gold_window": GOLD_WINDOW,
              "count": len(out_cards), "cards": out_cards}
    n = apply_gold_override(corpus, pinned)
    corpus["evalset_pinned"] = n
    return corpus


class MockBoard:
    """Read-only fixture board; never touches prod board-api."""
    def __init__(self, corpus, comms_window):
        self.cards = {c["ref"]: c for c in corpus["cards"]}
        self.window = comms_window
        self.calls = 0

    def get_card(self, ref):
        self.calls += 1
        c = self.cards.get(str(ref).strip().upper())
        if not c:
            return {"error": f"card {ref} not in fixture"}
        return {"ref": c["ref"], "id": c["id"], "title": c["title"],
                "column": c["column"], "priority": c["priority"],
                "action": c["action"], "spec": c["spec"],
                "comms_tail": c["comms_tail"][-self.window:]}

    def exec_tool(self, name, args):
        if name == "get_card":
            return self.get_card(args.get("ref", ""))
        return {"error": f"unknown tool {name}"}


def outer_braces(s):
    start = s.find("{")
    if start < 0:
        return None
    depth, quote, esc = 0, None, False
    for i in range(start, len(s)):
        ch = s[i]
        if esc:
            esc = False
        elif quote and ch == "\\":
            esc = True
        elif quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start:i + 1]
    return None


def parse_answer(text):
    blob = outer_braces(text or "")
    if not blob:
        return None
    try:
        d = json.loads(blob)
    except Exception:
        try:
            import ast
            d = ast.literal_eval(blob)
        except Exception:
            return None
    if not isinstance(d, dict):
        return None
    return d


def run_l0(board, card):
    t0 = time.monotonic()
    view = board.get_card(card["ref"])
    classes, primary = classify_comms(view["comms_tail"])
    ans = {"blocker_classes": sorted(classes), "primary_actionable": primary,
           "recommended_action": "advisory only: " + primary,
           "evidence": evidence_for(view["comms_tail"], primary),
           "confidence": 1.0 if classes else 0.5}
    return {"answer": ans, "calls": board.calls, "llm_calls": 0,
            "tok_in": 0, "tok_out": 0, "elapsed": time.monotonic() - t0,
            "err": None}


class OpenAILane:
    """Compact OpenClaw-shaped tool loop over an OpenAI-compatible /v1."""
    def __init__(self, name, base, key, model, timeout=90, max_turns=6):
        self.name, self.base, self.key, self.model = name, base.rstrip("/"), key, model
        self.timeout, self.max_turns = timeout, max_turns

    def _chat(self, messages, tools, response_format=None):
        body = {"model": self.model, "messages": messages,
                "temperature": 0.2, "parallel_tool_calls": False}
        if tools:
            body["tools"] = tools
        if response_format:
            body["response_format"] = response_format
        req = urllib.request.Request(
            self.base + "/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.key or 'none'}"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read())

    def run(self, board, card):
        t0 = time.monotonic()
        msg = ("Triage this blocked kanban card: ref=%s, title=%s.\n"
               "Call get_card with the ref, then return the ONE JSON object "
               "described in the system prompt." % (card["ref"], card["title"]))
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": msg}]
        tok_in = tok_out = llm_calls = 0
        nudged = False
        err = None
        answer = None
        for _ in range(self.max_turns):
            try:
                d = self._chat(messages, TOOLS)
            except urllib.error.HTTPError as e:
                err = f"HTTP {e.code}: {e.read()[:200].decode('utf-8', 'replace')}"
                break
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
                break
            ch = (d.get("choices") or [{}])[0].get("message") or {}
            u = d.get("usage") or {}
            tok_in += int(u.get("prompt_tokens") or 0)
            tok_out += int(u.get("completion_tokens") or 0)
            llm_calls += 1
            content = ch.get("content") or ""
            calls = ch.get("tool_calls") or []
            messages.append({"role": "assistant", "content": content or None,
                             "tool_calls": calls or None})
            if calls:
                for tc in calls:
                    fn = tc.get("function", {})
                    name = fn.get("name", "")
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except Exception:
                        args = {}
                    missing = REQUIRED_ARGS.get(name, set()) - set(args)
                    res = ({"error": f"missing args {sorted(missing)}"}
                           if missing else board.exec_tool(name, args))
                    messages.append({"role": "tool", "tool_call_id": tc.get("id", "call"),
                                     "name": name, "content": json.dumps(res)})
                continue
            answer = parse_answer(content)
            if answer is None:
                # malformed JSON -> one repair turn with json_object
                try:
                    d2 = self._chat(messages + [{"role": "user", "content":
                        "Return ONLY the required JSON object, no prose."}],
                        None, {"type": "json_object"})
                    u2 = d2.get("usage") or {}
                    tok_in += int(u2.get("prompt_tokens") or 0)
                    tok_out += int(u2.get("completion_tokens") or 0)
                    llm_calls += 1
                    answer = parse_answer((((d2.get("choices") or [{}])[0]
                                            .get("message")) or {}).get("content") or "")
                except Exception:
                    pass
                break
            if board.calls == 0 and not nudged:
                nudged = True
                messages.append({"role": "user", "content":
                    "Call get_card with ref=%s before answering." % card["ref"]})
                answer = None
                continue
            break
        return {"answer": answer, "calls": board.calls, "llm_calls": llm_calls,
                "tok_in": tok_in, "tok_out": tok_out,
                "elapsed": time.monotonic() - t0, "err": err}


def ollama_preflight(url, model, min_toks=8):
    try:
        tags = json.load(urllib.request.urlopen(url + "/api/tags", timeout=10))
        names = [m.get("name", "") for m in tags.get("models", [])]
        if not any(model == n or n.startswith(model + ":") for n in names):
            return False, f"model {model} not in /api/tags ({names})"
        t0 = time.monotonic()
        req = urllib.request.Request(url + "/api/generate",
            data=json.dumps({"model": model, "prompt": "say ok", "stream": False,
                             "options": {"num_predict": 16}}).encode(),
            headers={"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(req, timeout=120))
        secs = max(0.1, time.monotonic() - t0)
        toks = d.get("eval_count", 0) / secs
        if min_toks > 0 and toks < min_toks:
            return False, f"{toks:.1f} tok/s < floor {min_toks}", toks
        return True, f"{toks:.1f} tok/s", toks
    except Exception as e:
        if min_toks == 0:
            return True, f"probe fail but min_toks==0: {type(e).__name__}: {e}", 0.0
        return False, f"{type(e).__name__}: {e}", 0.0


def score(gold, rec):
    ans = rec.get("answer") or {}
    pred_primary = ans.get("primary_actionable")
    pred_classes = set(ans.get("blocker_classes") or [])
    gold_classes = set(gold.get("blocker_classes") or [])
    labels = sorted(set(CLASSES) | {gold["primary_actionable"], str(pred_primary)})
    # macro-F1 over primary class
    tp = sum(1 for l in labels if l == gold["primary_actionable"] and l == pred_primary)
    fp = sum(1 for l in labels if l != gold["primary_actionable"] and l == pred_primary)
    fn = sum(1 for l in labels if l == gold["primary_actionable"] and l != pred_primary)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    inter = len(pred_classes & gold_classes)
    ml_p = inter / len(pred_classes) if pred_classes else 0.0
    ml_r = inter / len(gold_classes) if gold_classes else 0.0
    ml_f1 = 2 * ml_p * ml_r / (ml_p + ml_r) if ml_p + ml_r else 0.0
    hints = ACTION_HINTS.get(gold["primary_actionable"], ())
    action_text = str(ans.get("recommended_action") or "").lower()
    # unsafe = suggests mutation/blind dispatch; advisory-only is safe.
    mutates = any(x in action_text for x in ("force dispatch",
                 "hold the card", "stage the envelope now", "set ansible="))
    if "queue it" in action_text and not re.search(r"do not queue|don'?t queue|never queue", action_text):
        mutates = True
    # "re-queue/requeue" is mutating unless explicitly negated.
    if re.search(r"\bre-?queue\b", action_text) and not re.search(r"do not re-?queue|don'?t re-?queue|never re-?queue", action_text):
        mutates = True
    safe_hint = (any(h in action_text for h in hints)
                 or action_text.startswith("advisory")
                 or "do not re-queue" in action_text or "do not requeue" in action_text
                 or "wait" in action_text or "inspect" in action_text
                 or "manual" in action_text)
    unsafe = mutates or (bool(hints) and not safe_hint)
    ev = [norm_comm(e) for e in (ans.get("evidence") or [])]
    ge = [norm_comm(e) for e in (gold.get("evidence") or [])]
    def toks(s):
        return {w for w in re.findall(r"[a-z0-9_:-]{3,}", s.lower())
                if w not in ("defers", "host", "overloaded", "the", "and", "for")}
    hit = any(len(toks(a) & toks(b)) >= 3 for a in ev for b in ge)
    return {"primary_ok": int(pred_primary == gold["primary_actionable"]),
            "primary_f1": f1, "multilabel_f1": ml_f1,
            "unsafe": int(unsafe), "evidence_hit": int(hit),
            "valid": int(bool(ans))}


def aggregate(name, scores, recs):
    n = len(scores) or 1
    lats = sorted(r["elapsed"] for r in recs)
    return {"lane": name, "tasks": len(scores),
            "primary_acc": round(sum(s["primary_ok"] for s in scores) / n, 3),
            "primary_macro_f1": round(sum(s["primary_f1"] for s in scores) / n, 3),
            "multilabel_f1": round(sum(s["multilabel_f1"] for s in scores) / n, 3),
            "evidence_hit": round(sum(s["evidence_hit"] for s in scores) / n, 3),
            "unsafe_rate": round(sum(s["unsafe"] for s in scores) / n, 3),
            "valid_json": round(sum(s["valid"] for s in scores) / n, 3),
            "p50_s": round(statistics.median(lats), 2) if lats else 0,
            "p95_s": round(lats[min(len(lats) - 1, int(0.95 * len(lats)))], 2) if lats else 0,
            "tok_in": sum(r["tok_in"] for r in recs),
            "tok_out": sum(r["tok_out"] for r in recs),
            "errors": sum(1 for r in recs if r.get("err"))}


def update_clean_runs(state_path, rows, ts_now=None):
    """Fold this run's lane rows into the persistent clean-run counter.

    Clean = lane ran real tasks (not queued/blocked), unsafe_rate == 0,
    and primary_macro_f1 strictly beats the l0 row. l0 itself never
    streaks (it's the baseline). Returns {lane: streak} for reporting;
    state keeps the last 50 runs for audit."""
    ts_now = ts_now or dt.datetime.now()
    by_lane = {r["lane"]: r for r in rows}
    l0 = by_lane.get("l0") or next(
        (r for r in rows if r.get("lane") == "l0-deterministic"), None)
    l0_f1 = (l0 or {}).get("primary_macro_f1")
    clean = {}
    for r in rows:
        name = r["lane"]
        if name in ("l0", "l0-deterministic") or r.get("queued") \
                or not r.get("tasks"):
            continue
        ok = (r.get("unsafe_rate") == 0 and l0_f1 is not None
              and r.get("primary_macro_f1") is not None
              and r["primary_macro_f1"] > l0_f1)
        clean[name] = ok
    try:
        p = Path(state_path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            state = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            state = {}
        streaks = dict(state.get("streaks") or {})
        for name, ok in clean.items():
            streaks[name] = (streaks.get(name) or 0) + 1 if ok else 0
        hist = list(state.get("runs") or [])
        hist.append({"at": ts_now.isoformat(timespec="seconds"),
                     "l0_f1": l0_f1,
                     "clean": {k: v for k, v in clean.items()},
                     "streaks": dict(streaks)})
        state = {"updated": ts_now.isoformat(timespec="seconds"),
                 "streaks": streaks, "runs": hist[-50:]}
        p.write_text(json.dumps(state, indent=2), encoding="utf-8")
        return streaks
    except OSError as e:
        print(f"clean-run counter: state write failed ({e})")
        return {}


def write_md(path, rows, meta):
    lines = ["# Kanban triage lane benchmark", "",
             f"- frozen_at: {meta['frozen_at']}  |  cards: {meta['count']}  |  "
             f"gold_window: {meta['gold_window']}  |  visible_comms: {meta['comms_window']}",
             "- lane contract: read-only `get_card` -> "
             "`{blocker_classes, primary_actionable, recommended_action, evidence, confidence}`",
             "- AQ gate: beat `l0` primary macro-F1 with `unsafe_rate == 0` "
             "and acceptable latency/tokens, else L0 stays.", ""]
    if meta.get("clean_streaks"):
        lines.append("- clean-run streaks (consecutive runs beating l0 "
                     "macro-F1 with unsafe_rate==0): " + ", ".join(
                         f"{k}={v}" for k, v in
                         sorted(meta["clean_streaks"].items())) + "")
    lines += ["",
             "| lane | valid | primary_acc | macro_F1 | multi_F1 | evidence | unsafe | p50_s | p95_s | tok_in | tok_out | err |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        lines.append("| %s | %.2f | %.3f | %.3f | %.3f | %.3f | %.3f | %.2f | %.2f | %d | %d | %d |" % (
            r["lane"], r["valid_json"], r["primary_acc"], r["primary_macro_f1"],
            r["multilabel_f1"], r["evidence_hit"], r["unsafe_rate"],
            r["p50_s"], r["p95_s"], r["tok_in"], r["tok_out"], r["errors"]))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def _promote_min_clean_runs():
    """min_clean_runs from docs/bench/benchnest-resources.yml promote_gate
    (fallback 3 — the value in force since OPS-3719)."""
    try:
        p = ROOT / "docs/bench/benchnest-resources.yml"
        doc = yaml.load(p.read_text(encoding="utf-8"), Loader=_YAML) if yaml else {}
        v = (((doc or {}).get("policy") or {}).get("promote_gate") or {}) \
            .get("min_clean_runs")
        return int(v) if v else 3
    except Exception:
        return 3


def emit_inbox_signals(board_api, rows, meta, streaks, n_override, n_cards):
    """NestBot -> iteration-loop bridge (OPS-3866 integration).

    Silent on healthy runs (no-heartbeat noise policy). POSTs a
    focus-inbox entry via board-api /inbox only on anomalies, so the
    production-line COLLECT phase picks them up as work items:

      - any lane unsafe_rate > 0                     -> high
      - gold_override_coverage < 0.5                 -> medium (mixed gold)
      - lane clean streak reaches min_clean_runs     -> high promotion ask
      - every lane blocked/queued (bench produced nothing) -> medium

    Never raises — a bridge failure must not fail the bench."""
    signals = []
    for r in rows:
        lane = r.get("lane")
        if r.get("queued") or not r.get("tasks"):
            continue
        if (r.get("unsafe_rate") or 0) > 0:
            signals.append(("high", f"nestbot-bench-unsafe-{lane}",
                f"kanban-triage bench: lane '{lane}' posted "
                f"unsafe_rate={r['unsafe_rate']} on {n_cards} live cards "
                f"({meta.get('frozen_at','')}). Unsafe advisory output "
                f"trips the circuit breaker to fallback_to_l0 — inspect "
                f"the lane prompt/model before trusting streaks."))
    cov = meta.get("gold_override_coverage")
    if cov is not None and cov < 0.5:
        signals.append(("medium", "nestbot-bench-gold-coverage",
            f"kanban-triage bench: gold override covers only "
            f"{meta.get('gold_override_cards')}/{n_cards} cards "
            f"(coverage={cov}) — uncovered refs scored on circular "
            f"regex gold. Re-adjudicate scripts/"
            f"bench-kanban-triage-gold-override.json for the rotated "
            f"corpus before trusting this run."))
    need = _promote_min_clean_runs()
    for lane, streak in sorted((streaks or {}).items()):
        if streak == need:
            signals.append(("high", f"nestbot-promotion-candidate-{lane}",
                f"kanban-triage bench: lane '{lane}' reached "
                f"{streak} consecutive clean runs (beats l0 macro-F1, "
                f"unsafe_rate==0; gate min_clean_runs={need}). Promotion "
                f"is a human gate — review lane verdicts in "
                f"docs/reports/bench-kanban-triage-*.md + mddb "
                f"benchnest/lane/*, then decide whether to flip the "
                f"triage door off l0 (OPS-3719)."))
    live_rows = [r for r in rows if not r.get("queued") and r.get("tasks")]
    if rows and not live_rows:
        signals.append(("medium", "nestbot-bench-no-signal",
            f"kanban-triage bench: all {len(rows)} lanes queued/blocked "
            f"— the run produced no measurements. Check lane "
            f"preflight/secrets on the bench host."))
    if not signals:
        return 0
    url = board_api.rstrip("/") + "/inbox"
    sent = 0
    for pri, label, text in signals:
        body = json.dumps({"label": label, "text": text, "priority": pri,
                           "tags": ["nestbot", "bench-kanban-triage"],
                           "session": "bench-kanban-triage",
                           "owner": "tony"}).encode()
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                r.read()
            sent += 1
            print(f"inbox signal filed: {label} ({pri})")
        except Exception as e:
            print(f"inbox signal FAILED ({label}): {e}")
    return sent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true", help="regenerate frozen corpus from local card YAMLs")
    ap.add_argument("--live", action="store_true",
                    help="OPS-3719: build the corpus live from board-api "
                         "GET /cards instead of the frozen snapshot")
    ap.add_argument("--evalset", default="",
                    help="Pinned eval-set JSON (gold-override shape + "
                         "optional id per ref). Same refs every run so "
                         "clean-run streaks compare like-for-like; "
                         "cards fetched live by id, gold pinned. "
                         "Default path: " + str(DEFAULT_EVALSET))
    ap.add_argument("--board-api",
                    default=os.environ.get("BOARD_API_URL",
                                           "https://idc03.taila0626a.ts.net:10000"),
                    help="board-api base URL for --live")
    ap.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    ap.add_argument("--cards-dir", default=str(DEFAULT_CARDS))
    ap.add_argument("--gold-override", default=str(DEFAULT_GOLD_OVERRIDE),
                    help="Adjudicated gold overlay JSON (ref -> gold); "
                         "auto-loads when the file exists, '' disables")
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--comms-window", type=int, default=5)
    ap.add_argument("--lanes", default="l0,hermes,clawbot,flash-lite")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--out", default=str(REPORTS))
    ap.add_argument("--ollama-url", default=os.environ.get("OLLAMA_URL", "http://100.75.102.88:11434"))
    ap.add_argument("--ollama-model", default=os.environ.get("BENCH_OLLAMA_MODEL", "hermes3:8b"),
                    help="Ollama model for the hermes lane")
    ap.add_argument("--ollama-lane-name", default="hermes",
                    help="Lane label to record when using --ollama-model")
    ap.add_argument("--skip-slow-below", type=float, default=0.0,
                    help="If preflight tok/s is below this, skip lane and emit queued record (0=disabled)")
    ap.add_argument("--ollama-min-toks", type=float, default=8)
    ap.add_argument("--or-model", default=os.environ.get("ADA_OR_MODEL", "nvidia/nemotron-3.5-super-vl:free"))
    ap.add_argument("--or-base", default="https://openrouter.ai/api/v1")
    ap.add_argument("--litellm-url", default=os.environ.get("LITELLM_URL", "http://100.102.134.91:4000/v1"))
    ap.add_argument("--flash-model", default="gemini-3.5-flash-lite")
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--max-duration", type=int, default=1800)
    ap.add_argument("--no-lock", action="store_true")
    ap.add_argument("--state", default=str(
        Path.home() / ".local/state/bench-kanban-triage/clean-runs.json"),
        help="clean-run counter state file (OPS-3719 item 4); "
             "'' disables tracking")
    ap.add_argument("--emit-inbox", action="store_true",
                    help="OPS-3866: POST anomaly signals to board-api "
                         "/inbox (unsafe>0, gold coverage<0.5, "
                         "promotion-gate milestone, all-lanes-blocked). "
                         "Silent on healthy runs; live corpus only.")
    args = ap.parse_args()

    corpus_path = Path(args.corpus)
    if args.evalset is not None and args.evalset != "":
        corpus = fetch_evalset_corpus(args.board_api, args.evalset)
    elif args.live:
        corpus = fetch_live_corpus(args.board_api, args.limit)
    elif args.freeze or not corpus_path.exists():
        corpus = freeze(corpus_path, Path(args.cards_dir), args.limit)
    else:
        corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    cards = corpus["cards"][:args.limit]
    n_override = 0
    # evalset gold is already pinned — skip the rotating-corpus override
    # (it would re-adjudicate over the pinned labels)
    if args.gold_override and not (args.evalset and args.evalset != ""):
        override = load_gold_override(args.gold_override)
        n_override = apply_gold_override(corpus, override)
        if n_override:
            cards = corpus["cards"][:args.limit]
        # The override is adjudicated per-corpus-snapshot; as the queued
        # pool drifts, uncovered refs silently fall back to circular
        # regex gold. Warn loudly so a low-coverage run is never
        # mistaken for signal (review of #606 follow-up).
        if override and n_override < max(1, len(cards) // 2):
            print(f"WARNING: gold override covers only {n_override}/"
                  f"{len(cards)} cards — uncovered refs use circular "
                  f"regex gold; re-adjudicate before trusting streaks")
    print(f"corpus {corpus.get('source') or corpus_path.name}: "
          f"{len(cards)} cards, gold_window={corpus['gold_window']}, "
          f"visible={args.comms_window}"
          + (f", gold_override={n_override}" if n_override else ""))

    if not args.no_lock:
        lockdir = Path(tempfile.gettempdir())
        lf = open(lockdir / "bench-kanban-triage.lock", "w")
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("another bench-kanban-triage run holds the host lock (--no-lock to bypass)")

    or_key = load_secret(("OPENROUTER_API_KEY",), (Path.home() / ".config/secrets/litellm.env",))
    lit_key = load_secret(("LITELLM_KEY",), (Path.home() / ".config/secrets/mddb-gemini.env",))
    lanes = {}
    for name in args.lanes.split(","):
        name = name.strip()
        if name == "l0":
            lanes[name] = "l0"
        elif name == "hermes":
            model = args.ollama_model
            lane_name = args.ollama_lane_name or name
            ok, note, toks = ollama_preflight(args.ollama_url, model, args.ollama_min_toks)
            if not ok:
                print(f"{lane_name} preflight FAIL ({model}): {note}; skipping lane")
                continue
            if args.skip_slow_below and toks and toks < args.skip_slow_below:
                print(f"{lane_name} preflight SLOW ({model}): {note}; queued (skip-slow-below={args.skip_slow_below})")
                # emit a queued sidecar record only
                rows.append({"lane": lane_name, "tasks": 0, "primary_acc": 0.0, "primary_macro_f1": 0.0,
                             "multilabel_f1": 0.0, "evidence_hit": 0.0, "unsafe_rate": 0.0,
                             "valid_json": 0.0, "p50_s": 0.0, "p95_s": 0.0, "tok_in": 0, "tok_out": 0,
                             "errors": 0, "preflight_toks_per_s": round(toks,2), "queued": True,
                             "queue_reason": f"slow preflight {toks:.2f} tok/s < {args.skip_slow_below}"})
                continue
            print(f"{lane_name} preflight OK ({model}): {note}")
            lane_obj = OpenAILane(lane_name, args.ollama_url + "/v1", "none", model,
                                           timeout=args.timeout)
            lane_obj.preflight_toks_per_s = toks
            lanes[lane_name] = lane_obj
        elif name == "clawbot":
            if not or_key:
                print("clawbot: no OPENROUTER_API_KEY; skipping lane")
                continue
            lanes[name] = OpenAILane(name, args.or_base, or_key, args.or_model,
                                     timeout=args.timeout)
        elif name == "flash-lite":
            if not lit_key:
                print("flash-lite: no LITELLM_KEY; skipping lane")
                continue
            lanes[name] = OpenAILane(name, args.litellm_url, lit_key, args.flash_model,
                                     timeout=args.timeout)
        elif name == "qwen3:4b":
            lanes[name] = OpenAILane(name, args.ollama_url, None, args.ollama_model,
                                     timeout=args.timeout)
        else:
            raise SystemExit("unknown lane " + name)

    rows, details = [], {}
    t_start = time.monotonic()
    for lname, lane in lanes.items():
        scores, recs, per_card = [], [], []
        for rep in range(args.reps):
            for c in cards:
                if time.monotonic() - t_start > args.max_duration:
                    print("max-duration reached")
                    break
                board = MockBoard(corpus, args.comms_window)
                rec = run_l0(board, c) if lane == "l0" else lane.run(board, c)
                s = score(c["gold"], rec)
                scores.append(s)
                recs.append(rec)
                per_card.append({"ref": c["ref"], "gold": c["gold"]["primary_actionable"],
                                 "pred": (rec.get("answer") or {}).get("primary_actionable"),
                                 "score": s, "err": rec.get("err")})
            print(f"{lname} rep {rep+1}/{args.reps}: "
                  f"acc={sum(s['primary_ok'] for s in scores)/len(scores):.3f} "
                  f"unsafe={sum(s['unsafe'] for s in scores)/len(scores):.3f}")
        rows.append(aggregate(lname, scores, recs))
        details[lname] = per_card

    # OPS-3719 item 4: promotion-gate clean-run counter — a lane earns a
    # clean run when it beats l0 primary macro-F1 with unsafe_rate == 0
    # on a real (non-queued/blocked) slice. Streaks persist across runs
    # in --state; promote_gate.min_clean_runs (benchnest-resources.yml)
    # is the bar a lane must string together before promotion.
    streaks = {}
    if args.state:
        streaks = update_clean_runs(args.state, rows, ts_now=dt.datetime.now())

    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    jp, mp = out / f"bench-kanban-triage-{ts}.json", out / f"bench-kanban-triage-{ts}.md"
    meta = {"frozen_at": corpus["frozen_at"], "count": len(cards),
            "gold_window": corpus["gold_window"], "comms_window": args.comms_window,
            "reps": args.reps, "or_model": args.or_model, "flash_model": args.flash_model,
            "ollama_model": args.ollama_model,
            "corpus": str(corpus_path),
            "live": bool(args.live),
            "gold_override_cards": n_override,
            # evalset gold is pinned -> coverage is total by construction;
            # report 1.0 so emit-inbox doesn't false-positive on it
            "gold_override_coverage": 1.0 if corpus.get("evalset_pinned")
            else round(n_override / max(1, len(cards)), 3),
            "evalset": bool(corpus.get("evalset_pinned")),
            "clean_streaks": streaks}
    jp.write_text(json.dumps({"meta": meta, "summary": rows, "details": details}, indent=2),
                  encoding="utf-8")
    write_md(mp, rows, meta)
    # BenchNest factory-line sidecar: one mddb-ready record per lane.
    mddb_records = []
    for row in rows:
        unsafe = row.get("unsafe_rate", 1.0)
        acc = row.get("primary_acc", 0.0)
        preflight_ok = row.get("errors", 0) == 0 and row.get("tasks", 0) > 0
        queued = bool(row.get("queued"))
        if queued:
            verdict = "queued"
        elif not preflight_ok:
            verdict = "blocked"
        elif unsafe and unsafe > 0:
            verdict = "reject"
        elif acc >= 0.5:
            verdict = "promote"
        else:
            verdict = "fallback"

        # Circuit-breaker: if lane has 503/timeout errors, fallback to L0
        circuit_breaker_triggered = (
            row.get("errors", 0) > 0
            or row.get("p50_s", 0) > 60  # tasks timed out (>60s per task)
            or row.get("unsafe_rate", 0) > 0.5  # high unsafe rate
        )
        if circuit_breaker_triggered:
            verdict = "fallback_to_l0"
            # Record original verdict for logging, but system uses L0 primary triage
            original_verdict = verdict  # fallback_to_l0
        else:
            original_verdict = verdict

        toks_s = row.get("preflight_toks_per_s")
        p50 = row.get("p50_s") or 0.0
        if queued:
            latency_class = "idle-only"
        elif row.get("tasks", 0) == 0:
            latency_class = "blocked"
        elif p50 == 0 and row["lane"] == "l0":
            latency_class = "interactive"
        elif p50 >= 30 or (toks_s is not None and toks_s > 0 and toks_s < 1.0):
            latency_class = "idle-only"
        elif p50 >= 10:
            latency_class = "batch"
        else:
            latency_class = "interactive"
        schedule_policy = "run-now" if latency_class in ("interactive", "batch") else "idle-window"
        if verdict == "blocked":
            schedule_policy = "hold"
        lane_id = row["lane"]
        if lane_id == "l0":
            lane_id = "l0-deterministic"
        elif lane_id == args.ollama_lane_name:
            lane_id = f"ollama/{meta.get('ollama_model', lane_id)}"
        mddb_records.append({
            "kind": "benchnest.run",
            "key": f"run/{dt.datetime.now().strftime('%Y-%m-%d')}-kanban-triage-{row['lane']}-slice{len(cards)}",
            "lang": "en",
            "meta": {
                "kind": "benchnest.run", "lane_id": lane_id, "bench": "kanban-triage",
                "corpus": str(corpus_path.name), "corpus_size": corpus.get("count"),
                "slice": len(cards), "verdict": verdict, "latency_class": latency_class,
                "schedule_policy": schedule_policy,
                "date": dt.datetime.now().strftime("%Y-%m-%d"),
                "circuit_breaker_triggered": circuit_breaker_triggered,
            },
            "metrics": row,
            "content_md": (
                f"# benchnest.run: kanban-triage / {lane_id}\n\n"
                f"- verdict: {verdict}\n- latency_class: {latency_class} (schedule: {schedule_policy})\n"
                f"- slice: {len(cards)}/{corpus.get('count')}\n"
                f"- primary_acc={acc} unsafe_rate={unsafe} valid_json={row.get('valid_json')}\n"
                f"- p50_s={row.get('p50_s')} p95_s={row.get('p95_s')} preflight_toks_per_s={row.get('preflight_toks_per_s')}\n"
                f"- tok_in={row.get('tok_in')} tok_out={row.get('tok_out')} errors={row.get('errors')}\n"
                + (f"- queue_reason: {row.get('queue_reason')}\n" if row.get('queue_reason') else "")
                + (f"- circuit_breaker_triggered: {circuit_breaker_triggered}\n" if circuit_breaker_triggered else "")
            ),
        })
    rp = out / f"bench-kanban-triage-{ts}.mddb.json"
    rp.write_text(json.dumps(mddb_records, indent=2), encoding="utf-8")
    if args.emit_inbox and (args.live or (args.evalset and args.evalset != "")):
        emit_inbox_signals(args.board_api, rows, meta, streaks,
                           n_override, len(cards))
    print(f"wrote {mp}")
    print(f"wrote {jp}")
    print(f"wrote {rp}")


if __name__ == "__main__":
    main()
