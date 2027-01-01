#!/usr/bin/env python3
"""dispatch_repos — shared repo/session resolution for the dispatch loop.

Implements the kanban merge guard (card dispatch-merge-guard):

  * repo table: ``$DISPATCH_DIR/repos.conf`` — one ``name path
    default_branch`` triple per line (# comments, blank lines ok). This is
    the same file devin-dispatch reads; when absent the built-in table
    below applies (keep both in sync).
  * session record: ``$DISPATCH_DIR/tasks/<task_id>/meta.json`` written by
    devin-dispatch — {repo, worktree, branch, default_branch, base}.

Consumers:
  scripts/board/board-api.py       — blocks review->done while session
                                     commits are non-ancestors of the
                                     default branch
  scripts/board/kanban-dispatch.py — session-end comms (dirty worktree /
                                     unmerged commit counts), claim
                                     order, close-out worktree GC
  scripts/board/runner-agent.py    — close_out merge + worktree GC at
                                     card close + the same claim order
                                     via dr_module()

close_out also banks each session outcome doc's ``lessons:`` lines into
the mddb devin-handoff collection (cross-repo-lesson-harvest) — the
repo-agnostic corpus lesson_primer reads back over /v1/search.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

def _act(card: dict) -> dict:
    """card['action'] read accessor — schema says dict, but marker cards
    carry scalars ('spec-review'). Returns {} for non-dict WITHOUT
    writing, so read-only passes don't stamp action:{} onto cards."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}


def dispatch_attempt_cap(card: dict) -> int:
    """Total dispatch attempts allowed before a human re-arms.

    action.max_attempts/KANBAN_MAX_ATTEMPTS is the generic cap; a typed
    lane_envelope may only tighten it. escalation.max_retries is the
    lane's own retry budget, so board re-dispatch stops at 1+retries —
    max_retries:0 means one shot (the ADA-0242 pilot contract)."""
    a = _act(card)
    try:
        cap = int(a.get("max_attempts")
                  or os.environ.get("KANBAN_MAX_ATTEMPTS", "2"))
    except (TypeError, ValueError):
        cap = 2
    env = a.get("lane_envelope")
    if isinstance(env, dict):
        esc = env.get("escalation")
        if isinstance(esc, dict) and "max_retries" in esc:
            try:
                retries = int(esc.get("max_retries"))
            except (TypeError, ValueError):
                retries = 0
            cap = min(cap, retries + 1)
    return max(1, cap)


# --- answer-sweep-consume-gap: spec-less dead-letter queue guard ------
# A dispatch card armed while answered-but-unexecuted asks sit on it
# AND spec: is empty re-runs the title+note fallback prompt — the exact
# failure the spec-compose guard exists to prevent (mcp-devin-lane-
# coverage burned its attempt budget on it 2026-12-12). Every queue door
# (board-api do_action, answer-sweep apply_verb) refuses; answer-sweep
# composes the spec mechanically from the answers first.

# Request-id prefixes whose answers another component executes — same
# ownership split as answer-sweep.OWNED_PREFIXES: they count toward the
# gap only when their options declare an explicit board action.
OWNED_ASK_PREFIXES = ("lab-review", "merge-conflict")

# Option action values that make an owned-prefix ask executable.
_ASK_ACTIONS = {"queue", "retry", "close", "hold", "none"}


def answered_unexecuted_asks(card: dict) -> list:
    """requests[] dicts + the card-level `ask` with status 'answered' and
    no `executed` stamp — the dead letters. Mirrors answer-sweep.pending():
    owned prefixes count only when an option declares an explicit board
    action (merge-conflict dict options execute; lab-review legacy and
    string-option asks stay owned by their sweeps)."""
    out = []
    reqs = card.get("requests")
    asks = [r for r in reqs if isinstance(r, dict)] \
        if isinstance(reqs, list) else []
    ask = card.get("ask")
    if isinstance(ask, dict):
        asks.append(ask)
    for r in asks:
        rid = str(r.get("id") or "")
        owned = any(rid.startswith(p) for p in OWNED_ASK_PREFIXES)
        explicit = any(
            isinstance(o, dict)
            and str(o.get("action") or "").strip().lower() in _ASK_ACTIONS
            for o in (r.get("options") or []))
        if owned and not explicit:
            continue
        if r.get("status") == "answered" and not r.get("executed"):
            out.append(r)
    return out


def specless_answer_gap(card: dict) -> str:
    """'' when arming the card is safe; else the refusal reason.

    Fires only for dispatch-typed cards (type unset counts — the queue
    doors setdefault type=dispatch) with an empty `spec:` and at least
    one answered-but-unexecuted ask. spec: is the dispatch-prompt
    source; arming without it builds the prompt from title+note while
    the decision answers sit unexecuted — the consume gap."""
    a = _act(card)
    typ = str(a.get("type") or "dispatch")
    if typ != "dispatch":
        return ""
    if str(card.get("spec") or "").strip():
        return ""
    dead = answered_unexecuted_asks(card)
    if not dead:
        return ""
    ids = ", ".join(str(r.get("id") or "?") for r in dead[:5])
    return (f"spec: is empty with {len(dead)} answered-but-unexecuted "
            f"ask(s) ({ids}) — answer-sweep auto-composes spec: from "
            "the answers; a human can also write spec: directly "
            "(answer-sweep-consume-gap)")


sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
try:
    import goals as goallib  # scripts/lib/goals.py — expected_goals exec
except Exception:  # executor optional — a declared goal set then blocks
    goallib = None
try:
    import memory_door  # scripts/lib/memory_door.py — /memory write door
except Exception:  # lib copy missing on a stripped runner — bank warns
    memory_door = None

# name -> (path, default_branch). Fallback whitelist — canonical table is
# $DISPATCH_DIR/repos.conf (repo copy: scripts/devin/dispatch-repos.conf).
BUILTIN_REPOS = {
    "chaba": ("~/CascadeProjects/chaba", "master"),
    "ada-voice": ("~/CascadeProjects/ada-voice", "main"),
    "sunsynk-card": ("~/CascadeProjects/sunsynk-power-flow-card", "main"),
    "mddb-fork": ("~/CascadeProjects/mddb-fork", "main"),
    "gods-eye-view": ("~/gods-eye-view", "main"),
}

# repo name -> canonical name, for surfaces that name capabilities
# (the push:<repo> runner label) — aliased repos share one credential.
REPO_ALIASES = {"ada-pi": "ada-voice"}


def canon_repo(name: str) -> str:
    return REPO_ALIASES.get(name or "", name or "")


# --- repo domain registry (dispatch-repos-ownership-and-routing-ssot) --
# One-line domain + keyword routing hints per whitelisted repo so spec
# writers (backlog-spec-enrich) and humans pick the right repo instead
# of asking "which repo?". Keys cover BUILTIN_REPOS + the canonical
# scripts/devin/dispatch-repos.conf names — tests assert the three stay
# in sync. Human/SSOT mirror: docs/ssot/infrastructure/ssot.repos.yml.
# REPO_TESTS stays the merge-gate table; REPO_ALIASES the name-alias
# table — this registry is routing metadata only, it grants nothing.
REPO_META = {
    "chaba": {
        "domain": "fleet ops — kanban board, dispatch runners, SSOT "
                  "docs, ansible, dashboards, host services, scripts",
        "keywords": ["kanban", "card", "board", "dispatch", "runner",
                     "ssot", "host", "service", "timer", "ansible",
                     "deploy", "dashboard", "caddy", "tailscale",
                     "systemd", "journal", "log shipper", "backup",
                     "worktree", "merge", "job", "cron", "mn01",
                     "idc02", "idc03", "tony-dell", "tony-omen"],
        "description": "Chaba — the personal infra repo: kanban cards "
                       "and board-api, dispatch/runner tooling, SSOT "
                       "registry, ansible fleet config, web apps.",
    },
    "ada-voice": {
        "domain": "Ada voice assistant — realtime voice backend, PWA, "
                  "tools, memory banks, voice benchmarks",
        "keywords": ["ada", "voice", "pwa", "realtime", "gemini live",
                     "transcript", "tool call", "backend", "wake word",
                     "tts", "stt", "session", "ada-cms", "lesson",
                     "education", "bench"],
        "description": "ada-voice — Ada's voice assistant: realtime "
                       "speech backend, browser PWA, tool surface, "
                       "session/transcript pipeline.",
    },
    "mddb-fork": {
        "domain": "MDDB — memory/document database fork powering "
                  "collections, search, CMS content plane",
        "keywords": ["mddb", "memory", "collection", "embed",
                     "vector", "search", "cms page", "report",
                     "chaba-lessons", "devin-handoff", "ingest",
                     "corpus"],
        "description": "mddb-fork — the MDDB fork: document/memory "
                       "store with collections and /v1/search that "
                       "backs ada-cms-pages, chaba-lessons, and the "
                       "lesson/handoff mirrors.",
    },
    "sunsynk-card": {
        "domain": "Home Assistant — Sunsynk inverter power-flow "
                  "Lovelace card",
        "keywords": ["sunsynk", "inverter", "solar", "power flow",
                     "home assistant", "lovelace", "ha card", "pv",
                     "battery", "grid"],
        "description": "sunsynk-card — Home Assistant custom card "
                       "rendering Sunsynk inverter power-flow data.",
    },
    "gods-eye-view": {
        "domain": "GEV — globe/map visualization app (map, voice, "
                  "tours lanes)",
        "keywords": ["gev", "gods-eye", "globe", "map", "3d",
                     "visualization", "tour", "flyover", "cesium",
                     "leaflet", "layers"],
        "description": "gods-eye-view — the GEV map/globe app; work "
                       "lands in gev-map/gev-voice/gev-tours lanes.",
    },
}


def repo_domain(name: str) -> dict:
    """Routing metadata for one repo ({} when unregistered)."""
    return REPO_META.get(canon_repo(name) or "", {})


def repo_domains() -> dict:
    """name -> {path, default_branch, domain, keywords, description}
    for every repo the dispatch layer knows — repos.conf ∪ BUILTIN_REPOS
    ∪ REPO_META. The clean repo-domain map spec writers route on."""
    out = {}
    for name, ent in repos().items():
        meta = REPO_META.get(canon_repo(name) or "", {})
        out[name] = {
            "path": str(ent.get("path") or ""),
            "default_branch": ent.get("default_branch") or "",
            "domain": meta.get("domain", ""),
            "keywords": list(meta.get("keywords") or []),
            "description": meta.get("description", ""),
        }
    for name, meta in REPO_META.items():
        out.setdefault(name, {
            "path": "",
            "default_branch": "",
            "domain": meta.get("domain", ""),
            "keywords": list(meta.get("keywords") or []),
            "description": meta.get("description", ""),
        })
    return out


def canon_host(name) -> str:
    """Canonical host key — SSOT/card pins use `tony_omen` while
    nodename/RUNNER_HOST use `tony-omen`; compare in one form."""
    return str(name or "").strip().lower().replace("-", "_")


DEFAULT_BOARD_API = "https://idc03.taila0626a.ts.net:10000"


def board_api_base() -> str:
    """Where relay/patch posts go — BOARD_API (kanban-dispatch,
    merge-sweep) or RUNNER_API (runner-agent); the tailnet route is the
    same default both use."""
    return (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
            or DEFAULT_BOARD_API).rstrip("/")


def dispatch_dir() -> Path:
    return Path(os.environ.get(
        "DISPATCH_DIR", str(Path.home() / ".local/share/devin-dispatch")))


# --- provider rate-limit signature (dispatch-runner-resilience) -------
# Canonical scan shared by kanban-dispatch's finish survey; runner-agent
# carries a lockstep vendored copy (single-file deploys). A lane model
# that 429s is a shared resource — a failed unit whose output carries
# one of these arms the host's claim cooldown instead of burning the
# next card's attempts into the same wall.
RATE_LIMIT_PAT = re.compile(
    r"(rate[ _-]?limit(?:ed|_error| error)?|too many requests|"
    r"\b429\b|\b529\b|resource.?exhaust|quota (?:exceeded|exhausted)|"
    r"exceed\w*.{0,25}quota|insufficient.?quota|overloaded_error|"
    r"throttl)", re.I)


def rate_limit_hit(text: str) -> str:
    """Provider throttle signature found in `text`, else ''."""
    if not text:
        return ""
    m = RATE_LIMIT_PAT.search(text)
    return (m.group(0)[:80] if m else "")


# Dispatch result strings that report a CLEAN run. collect()
# (runner-agent) and unit_exit_evidence format these 'exit=0 …' /
# 'journal=success …'; lane closeouts may PREPEND a {"tokens":…} frag
# ahead of the verdict token, so the match is unanchored. Anything
# else — 'exit=N', 'no exit record', free-text failure notes — is
# failure evidence.
RESULT_OK_RE = re.compile(r"(?:^|\s)(?:exit=0|journal=success)(?=\s|$)")


def result_is_failure(text) -> bool:
    """True when a dispatch `action.result` string is failure evidence.

    do=retry promotes result -> last_failure for RETRY_RAILS; promoting
    an 'exit=0 …' success fabricates a 'prior failure' on re-runs of
    cards whose last attempt actually passed (kanban-selftest-71c594
    run-5: 'Prior failure: exit=0 licenses=MIT…' — journal noise, not a
    failure)."""
    s = str(text or "")
    return bool(s.strip()) and not RESULT_OK_RE.search(s)


# --- lane -> cheapest-executor routing (jev-pilot Phase 2, 2026-10-25) --
# Canonical home for the lane tables + classifier so a queued card's lane
# resolves to DISPATCH_MODEL identically whichever claimer wins the race —
# kanban-dispatch (served host) or runner-agent (a remote host). codemod
# -> script executor, manual -> Tony's hands (never dispatched).
# jev-model-chain-probe found this gap: the wiring originally lived only
# in kanban-dispatch, so cards claimed by runner-agent always launched on
# the devin default model.
#
# Executor-aware model ids (devin-executor-model-routing, DEV-0958; Tony
# answer executor-split-no-paid 2026-10-28): LANE_MODELS holds
# LiteLLM-proxy aliases — they resolve ONLY on executors that speak
# provider/model ids (the opencode lane). The devin CLI accepts only ids
# from `devin models list`; DEVIN_LANE_MODELS holds the devin-native pick
# per lane and every entry MUST be one (devin-dispatch.sh's model
# preflight re-validates against the live list before systemd-run). A
# litellm/* id handed to `devin --model` exits 'Unknown model' inside
# the unit — the 2026-10-28 tony-macbook Cline/Nest dispatch died that
# way pre-inference. paid_frontier is deliberately ABSENT from
# DEVIN_LANE_MODELS: the paid route requires explicit budget approval,
# so the lane keeps the devin default rather than silently mapping to a
# billable model. For the Cline pilot the no-token-cost route is local
# qwen3:4b via the Nest adapter (PR #45), not a dispatch lane.
LANE_MODELS = {
    # OPS-1363 2026-11-26: free_lane offloaded to the $0 agent-local alias
    # (S1 gate PASS 16/16, 80.9s, $0.00). Was litellm/gemini-3.5-flash-lite;
    # before that or-claude-fable-5.1 (never deployed — OPS-1021).
    "free_lane": "litellm/agent-local",
    # 2026-12-01: repointed off litellm/gemini-2.5-flash — Google retired
    # the 2.5 family upstream 2026-10-11 (ssot.llm-gateway.yml); the route
    # only 200'd via LiteLLM fallback and is not in STRONG_MODELS, so
    # every profile denied it (paid_frontier was dead in the water).
    # or-claude-fable-5.1 is deployed on the gateway (OPS-1021 stale),
    # in STRONG_MODELS, and allowed by branch-code-supervised-pilot.
    "paid_frontier": "litellm/or-claude-fable-5.1",
}
# devin-native lane picks — every id MUST appear in `devin models list`
# (the preflight in devin-dispatch.sh enforces it at launch).
# paid_frontier has no entry on purpose: see the block comment above.
DEVIN_LANE_MODELS = {
    "free_lane": "swe-2-flash-medium",
}
LANE_EXECUTORS = {"codemod": "script", "manual": None,
                "nlm_batch": "nlm_batch", "hermes": "hermes"}
JEVOS = os.environ.get("JEVOS_URL", "http://100.102.134.91:8017")

# The jevos lane question + state shape, shared verbatim with
# scripts/jev/lane-classify-probe.py — the hourly drift probe replays
# labeled cards through the SAME payload production sends, so a wording
# change here must land in the probe too (it imports these names).
LANE_QUESTIONS = {"lane": {"type": "choice",
    "instructions": "Choose the cheapest lane that can complete this card's work class.",
    "criteria": {"codemod": "deterministic pattern change, known transform, no judgment",
                 "free_lane": "single-step chore, verification exists, no long horizon",
                 "paid_frontier": "contained code task needing strong reasoning",
                 "devin": "multi-step, remote diagnosis, ambiguous, or no-gate work",
                 "manual": "needs Tony's hands (hardware, accounts, physical)"}}}


def lane_state(card: dict) -> dict:
    """The `state` object classify_lane sends to /v1/systemone."""
    return {"card": card.get("id"), "title": card.get("title", ""),
            "brief": (card.get("brief") or card.get("spec") or "")[:250]}


def jevos_lane(state: dict, base: str = None, timeout: int = 30):
    """One /v1/systemone lane call. Returns the raw `answers.lane` dict
    or raises — callers own fallback policy (classify_lane -> devin,
    lane-classify-probe -> recorded miss)."""
    payload = {"model": "jev-latest", "state": state,
               "questions": LANE_QUESTIONS}
    req = urllib.request.Request(
        (base or JEVOS) + "/v1/systemone",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    r = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())
    return (r.get("answers") or {}).get("lane") or {}

# ------------------------------------------------- executor contract
#
# Card opencode-explicit-executor-routing: `action.executor` is the
# card's DECLARED executor — who the work must run under:
#
#   opencode — the profile-scoped OpenCode lane (runner-agent
#              start_opencode_lane). Requires OPENCODE_LANES=1 on the
#              claiming host, an opencode binary, and a resolvable task
#              profile (action.agent_profile — action.profile accepted
#              as the pre-contract alias — else the LANE_PROFILES map).
#              A card that can't get all three must NEVER fall back to
#              devin: it stays queued with a defer note, or the claim
#              fails closed with the reason recorded.
#   kk_mac_local — the bounded read-only LLM lane on KKs-Mac-Studio
#              (card kk-mac-jev-adapter-integration). The OPPORTUNISTIC
#              executor: cards carry action.task_class in
#              KK_MAC_TASK_CLASSES (+ optional action.prompt /
#              action.expect / action.artifact), execute through
#              scripts/devnest/kk_mac_executor.py, and the run is
#              verified only after its usage/admission/response artifact
#              lands AND the independent verifier passes. Unlike the
#              strict executors this one is try-first: when KK-Mac is
#              stale/unavailable/overloaded or returns invalid output it
#              fails closed and the SAME claim falls back to the normal
#              lane — it never starves the card and never runs outside
#              the admitted task classes. Serving requires KK_MAC_LANES=1
#              on the runner (off by default until the supervised
#              dispatch passes).
#   jules    — REMOVED 2026-11-20 (provider EOL, OPS-0156): no lane,
#              no executor, no client, no key. A stale pin fails closed.
#   claude   — the claude-dispatch sibling lane (2026-11-18 eval:
#              sonnet best tokens-per-verified-fix). Same contract as
#              devin-dispatch — shared task dirs, devin-task-<id>
#              units, dispatch-wt worktrees — so close-out is
#              unchanged. Serving requires CLAUDE_LANES=1 on the
#              runner plus an authed claude install; declared = fail
#              closed like opencode, never falls back to devin.
#   antigravity — the agy-dispatch sibling lane (headless official `agy`
#              CLI with --no-server and modelProvider=gemini via
#              GEMINI_API_KEY file, or account mode). Same contract as
#              claude-dispatch/devin-dispatch — shared task dirs,
#              devin-task-<id> units, dispatch-wt worktrees — so
#              close-out is unchanged. Serving requires AGY_LANES=1 on
#              the runner plus agy-dispatch; declared = fail closed,
#              never falls back to devin.
#   hermes   — bounded non-git Hermes Agent runner (scripts/hermes/
#              hermes_lesson_polish_runner.py). Serving requires
#              HERMES_LANES=1 + hermes CLI; defaults to shadow-only
#              (HERMES_LIVE_UPSERT=0); declared = fail closed, never
#              falls back to devin.
#   devin    — devin-dispatch, regardless of lane tables/env.
#   script   — the action.script block via the runner's script path.
#   manual   — Tony's hands; automation never claims it.
#
# Unset = pre-contract behavior: the lane classifier decides (the safe
# classifier fallback — devin when nothing cheaper resolves). An
# executor value outside EXECUTORS is unintelligible — claimants fail
# closed rather than guess.
EXECUTORS = {"opencode", "devin", "script", "manual", "kk_mac_local",
            "nlm_batch", "claude", "antigravity", "hermes"}
# Bounded task classes the kk_mac_local executor may ever run — mirrors
# scripts/devnest/kk_mac_llm.py ALLOWED_TASKS (kept local: board-api
# validates the contract without importing the devnest package).
# operator_brief/safe_route held unadmitted pending re-eval — card
# kk-mac-admitted-classes-narrow (2026-11-19 class eval).
KK_MAC_TASK_CLASSES = {
    "summary", "structured_extract"}
# roots the kk_mac_local persisted artifact may land under — mirrors
# kk_mac_executor.ARTIFACT_ROOTS
KK_MAC_ARTIFACT_ROOTS = ("evals/kk-mac-lane/out/", "reports/",
                         "docs/reports/")
# Bounded task classes the hermes executor may ever run — mirrors
# scripts/hermes/hermes_lesson_polish_runner.py ALLOWED_TASKS.
# summary/structured_extract are the bounded zero-toolset text classes
# (hermes-lane-expansion-eval-admit-bounded-e4923a); lesson_polish is
# the original MCP-tool class.
HERMES_TASK_CLASSES = {"lesson_polish", "summary", "structured_extract"}
MODEL_ID_RE = re.compile(r"^[a-zA-Z0-9._/-]{1,80}$")
PROFILE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
HOST_ID_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,62}$")


def card_executor(card: dict) -> str:
    """Declared executor contract, '' when the card carries none."""
    return str((_act(card)).get("executor") or "").strip()


def card_profile(card: dict) -> str:
    """Declared OpenCode task profile: action.agent_profile (the
    contract name) wins; action.profile is the pre-contract alias."""
    a = _act(card)
    return str(a.get("agent_profile") or a.get("profile") or "").strip()


def card_target_host(card: dict) -> str:
    """Declared executor host pin (action.target_host) — independent of
    action.host; both must be satisfied for a claim."""
    return str((_act(card)).get("target_host") or "").strip()


def pin_is_soft(card: dict) -> bool:
    """True when action.target_host is an advisory pin rather than a
    hard locality contract. board-api stamps action.pin_soft=true at
    queue time for spec-derived 'Runs on: <host>' pins whose spec
    carries no host-local data signal (spec_data_local); author-declared
    target_host pins and opencode lane_envelope cards never get the
    stamp. Claim gates (runner-agent, board-api /claim) treat soft pins
    as preference-only: any capable host may claim when the pinned
    host can't serve — the repo exists fleet-wide, so a convenience
    pin must not dead-letter the card."""
    a = _act(card)
    if a.get("pin_soft") is not True:
        return False
    if isinstance(a.get("lane_envelope"), dict):
        return False
    return bool(str(a.get("target_host") or "").strip())


def card_subject_host(card: dict) -> str:
    """Declared diagnosis SUBJECT (action.subject_host) — the host the
    task inspects, distinct from where it executes (OPS-1025: remote-read
    profiles diagnose a remote host while running locally; hijacking
    target_host for that collided with the claim pin and made the card
    unclaimable fleet-wide)."""
    return str((_act(card)).get("subject_host") or "").strip()


def card_task_class(card: dict) -> str:
    """Declared bounded task class (action.task_class) — required when
    executor=kk_mac_local; ignored by every other executor."""
    return str((_act(card)).get("task_class") or "").strip()


def model_provider(model: str) -> str:
    """Provider prefix of a model id — 'litellm/x' -> 'litellm';
    a bare id ('swe-2-high') -> 'devin'; '' for no model."""
    m = (model or "").strip()
    if not m:
        return ""
    return m.split("/", 1)[0] if "/" in m else "devin"


def model_valid_for_executor(model: str, executor: str) -> bool:
    """Provider/executor namespace contract
    (dispatch-model-pick-executor-mismatch 2026-11-08 +
    devin-executor-model-routing 2026-11-24): `executor` is the
    RESOLVED executor ('' resolves to devin). An empty model is always
    valid — it means the executor default. The opencode lane takes
    provider/model ids ('litellm/x'); the devin path takes bare devin
    ids only — a 'litellm/...' pick exits 'Unknown model' inside the
    unit. claude-dispatch and agy-dispatch self-validate their own id
    spaces, so the bare-id pass-through is safe there."""
    m = (model or "").strip()
    if not m:
        return True
    if (executor or "devin") == "opencode":
        return "/" in m
    return model_provider(m) == "devin"


def lane_model(lane: str, executor: str) -> str:
    """Lane -> model pick for `executor` ('' resolves to devin).
    opencode/proxy executors take LANE_MODELS (litellm ids); devin
    takes DEVIN_LANE_MODELS (devin-native ids — free_lane only;
    paid_frontier has no pick, the paid route stays gated on explicit
    budget approval). Other executors get '' — their launch path owns
    model selection (claude-dispatch/agy-dispatch self-validate,
    script/nlm run no model)."""
    ex = executor or "devin"
    if ex == "opencode":
        return LANE_MODELS.get(lane or "", "")
    if ex == "devin":
        return DEVIN_LANE_MODELS.get(lane or "", "")
    return ""


def executor_blurb(card: dict) -> str:
    """Short executor/provider/model/profile phrase for comms lines —
    'executor=opencode provider=litellm model=litellm/g-3.5 profile=ops'
    or '' when nothing is declared."""
    a = _act(card)
    bits = []
    ex = card_executor(card)
    if ex:
        bits.append(f"executor={ex}")
    model = str(a.get("model") or "").strip()
    prov = model_provider(model)
    if prov:
        bits.append(f"provider={prov}")
    if model:
        bits.append(f"model={model}")
    prof = card_profile(card)
    if prof:
        bits.append(f"profile={prof}")
    tc = card_task_class(card)
    if tc:
        bits.append(f"task={tc}")
    return " ".join(bits)

# Keyword lane classifier — deterministic, validated on the lane corpus
# (evals/results/jev/). Keyword hits run first; jevos is the fallback.
LANE_KW = {
    # Bare "spend" removed (dispatch-lane-classifier-spend-false-manual,
    # 2026-11-17): context-free spend mentions in spec bodies — "costs
    # money (Tony decision)", "uncontrolled spend", "zero paid spend" —
    # stuck dispatchable cards on the manual lane. Only phrases that
    # name an actual spend action stay; manual kws match the TITLE only
    # (see classify_lane) so spec discussion can't force Tony's hands.
    # Matching is word-boundary via _manual_kw_hit (ops-loop-closure-
    # batch FIX 3 / OPS-2691): 'buy' substring-hit 'gold-BUYING' and
    # routed a read-only event study to manual at conf 1.00. Entries
    # with regex wildcards ('restore.*macbook') keep pattern semantics.
    "manual": ["hardware", "buy", "usb cam", "camera", "cameras",
               "physical", "spend money", "paid compute", "real spend",
               "costs money", "order the", "blocked on tony", "rotation",
               "rekey", "lease teardown", "sudo-gated",
               "restore.*macbook", "enroll.*macbook",
               "macbook.*restore", "macbook.*enroll"],
    # codemod = deterministic pattern change, known transform, no
    # judgment (OPS-0028, 2026-11-20). Entries are TITLE-scoped
    # word-boundary matches — 'lock' no longer substring-hits
    # block/clock/unlock (ADA-1285 routed codemod on "tools block" in
    # its spec). Bare 'config'/'lock'/'script'/'raise ' dropped or
    # qualified: any spec discussing a script or config matched.
    # "codemod_body" holds the strong multi-word phrases that may also
    # match the spec body; classify_lane picks codemod only on a title
    # hit OR >=2 distinct hits — a lone body mention is context, not a
    # known transform.
    "codemod": ["retire", "remove", "bump", "deprecate", "purge",
                "cap", "flag", "inject", "drift", "parallelism",
                "raise", "schedule", "recurring", "change the"],
    "codemod_body": ["delete old", "copies task tests", "nest job"],
    # DEV-0045 reroute (2026-11-23): the broad standalone "host"
    # keyword was removed. The devin keyword audit found 5 devin-lane
    # cards routed purely by it (disk/storage/report-graph/render-job/
    # ansible ops), all with bounded deterministic or read-only surfaces;
    # because devin was evaluated BEFORE free_lane, one host mention
    # pre-empted the cheaper lane. Ambiguous host work still fails
    # through to devin via the jevos fallback.
    "devin": ["shims", "wiring", "multi-repo", "backfill*", "re-embed*",
              "roster*", "protocol*", "provision*", "feature*",
              "automation*", "experiment*", "pipeline*",
              "end-to-end", "quadlet*", "warm standby", "repoint*",
              "failing", "dep fix", "dependency"],
    # free_lane/devin entries match via _kw_hit (word-boundary) since
    # ops-loop-closure-batch FIX 3 — bare substrings used to hit inside
    # unrelated words ('gui'->guide, 'plan'->airplane/explanation,
    # 'try'->country/poetry, 'install'->installed). A trailing '*'
    # keeps deliberate word-prefix stems ('diagnos*' -> diagnose/
    # diagnosis); exact words stay exact so 'install' no longer hits
    # 'installed' (the same FP class the manual fix closed).
    "free_lane": ["install", "installs", "installing", "installation",
                  "try*", "launch*", "write the", "design doc",
                  "docs-only", "documentation", "docs/", "checklist*",
                  "testable", "unit test", "unit tests", "python helper",
                  "small code", "plan*", "evaluat*", "gui", "probe*",
                  "report*", "fixture*"],
}
# Research-tag exemption (ops-loop-closure-batch FIX 3, OPS-2691): a
# card tagged lab|research|event-study|anomaly is a study — spend/
# hardware keywords in its title are research subject matter
# ('central-bank gold-buying regime'), never a purchase request, so
# the manual lane can't claim it. Explicit action.lane pins still win.
RESEARCH_LANE_EXEMPT_TAGS = frozenset(
    {"lab", "research", "event-study", "anomaly"})
LANE_COMPARE = r"\b(vs|versus)\s+(\w+\s+)?(lane|option|choice|path|approach)\b"

# Read-only audit-class lead-in (classifier-readonly-audit-class-
# reroute, parent devin-usage-reduction DEV-0044 lever 1): titles that
# LEAD with an audit/assessment/review/investigate/sweep marker are
# bounded read-only triage — free_lane's ops-readonly contract covers
# them (kanban-free-lane-routing-contract §3). Title-scoped ONLY: the
# spec body is never scanned here, and a mutation verb anywhere in the
# TITLE vetoes the reroute ('audit X then fix Y' stays on the normal
# path). The bare keyword must be followed by space/punctuation, and
# the hyphenated-slug form needs >=2 hyphens — component names like
# 'audit-cast' (vcast-audit-cast) are not audit tasks. Explicit
# action.lane and the timer-alert pin still win (both evaluated
# earlier). Deliberately NOT a LANE_KW entry: a raw 'audit' substring
# would match spec bodies fleet-wide.
_AUDIT_RO_STEM = r"(?:audit|assess|review|investigat|sweep)"
AUDIT_RO_TITLE_RE = re.compile(
    r"^\s*(?:\[[^\]\n]*\]\s*)*(?:"
    r"\[[^\]\n]*\b" + _AUDIT_RO_STEM + r"\w*\b[^\]\n]*\]"
    r"|\b" + _AUDIT_RO_STEM + r"\w*(?=[\s:;,.!?)\]]|$)"
    r"|\b" + _AUDIT_RO_STEM + r"\w*(?:-\w+){2,}(?=[\s:;,.!?)\]]|$))",
    re.I)
AUDIT_RO_MUTATION_RE = re.compile(
    r"\b(?:fix(?:es|ed|ing)?|implement\w*|deploy\w*|migrat\w*|"
    r"merg\w*|repair\w*|patch\w*|clean[\s-]?up\w*|build\w*|creat\w*)\b",
    re.I)


def _kw_hit(kw: str, text: str) -> bool:
    """Word-boundary keyword match — 'lock' hits 'lock' but not
    block/clock/unlock; phrase words may span any whitespace run.
    A trailing '*' marks a deliberate word-prefix stem ('diagnos*' ->
    diagnose/diagnosis/diagnostic, 'report*' -> reports/reporting) —
    left-anchored, so 'gui' still can't hit 'guide'. A kw ending in a
    non-word char ('docs/') drops the trailing boundary so the prefix
    keeps matching paths."""
    stem = kw.endswith("*")
    body = kw[:-1] if stem else kw
    pat = r"\b" + r"\s+".join(re.escape(w) for w in body.split())
    if stem:
        pat += r"\w*"
    elif re.search(r"\w$", kw):
        pat += r"\b"
    return re.search(pat, text) is not None


def _manual_kw_hit(kw: str, title: str) -> bool:
    """Manual-lane (spend/hardware) keyword match — word-boundary via
    _kw_hit so 'buy' hits 'buy' but not 'buying'/'buyback' (OPS-2691:
    'central-bank gold-BUYING' routed a read-only event study to
    manual at conf 1.00). Entries carrying regex wildcards
    ('restore.*macbook') keep pattern semantics — authored as regexes
    but dead under the old substring check."""
    if re.search(r"[\\.^$*+?{}\[\]|()]", kw):
        return re.search(r"\b" + kw + r"\b", title) is not None
    return _kw_hit(kw, title)


def _codemod_hit(title: str, text: str):
    """Codemod gate (OPS-0028): a TITLE hit on any codemod keyword is
    decisive; the spec body counts only through the LANE_KW
    ['codemod_body'] multi-word phrases, and codemod still needs >=2
    distinct hits when the title says nothing — a lone body mention is
    context, not a known transform. Returns the first matched keyword
    (LANE_KW order) or None."""
    title_hits = [k for k in LANE_KW["codemod"] + LANE_KW["codemod_body"]
                  if _kw_hit(k, title)]
    body_hits = [k for k in LANE_KW["codemod_body"]
                 if k not in title_hits and _kw_hit(k, text)]
    hits = title_hits + body_hits
    return hits[0] if title_hits or len(hits) >= 2 else None


def classify_lane(card: dict, with_detail: bool = False,
                  use_jevos: bool = True):
    """Cheapest lane for this card: keyword-first, jevos gated fallback.
    with_detail=True returns (lane, source, conf) for audit comms;
    source is 'explicit', 'kw:<matched keyword>', 'jevos', or
    'fallback'.

    An explicit action.lane (no lane_source provenance) is the author's
    own routing and always wins. A lane stamped BY the classifier
    carries action.lane_source and is re-evaluated, so a fixed
    classifier unsticks cards it previously misrouted.

    Manual-lane keywords match the TITLE only — a spec body that
    discusses spend or hardware as decision context must not force the
    card onto Tony's hands (dispatch-lane-classifier-spend-false-manual
    false positives, 2026-11-17) — and now word-boundary via
    _manual_kw_hit plus a lab|research|event-study|anomaly tag
    exemption (ops-loop-closure-batch FIX 3 / OPS-2691). Codemod
    keywords are word-boundary TITLE hits, or >=2 distinct hits
    counting codemod_body phrases in the spec (OPS-0028 — see
    _codemod_hit). Audit-class lead-in titles route to free_lane
    unless the title carries a mutation verb
    (classifier-readonly-audit-class-reroute — see AUDIT_RO_TITLE_RE).
    free_lane/devin keywords match title+brief+spec via _kw_hit —
    word-boundary with '*' word-prefix stems (same FIX 3 substring-
    hazard sweep: 'gui'->guide, 'install'->installed, 'plan'->
    airplane are gone)."""
    a = _act(card)
    declared = str(a.get("lane") or "").strip()
    if declared and not a.get("lane_source"):
        return (declared, "explicit", 1.0) if with_detail else declared
    # DEV-0045 chosen slice (Tony 2026-11-23): timer-sentinel alert cards
    # are bounded, auto-generated ops diagnoses ("investigate journal"),
    # never mutation work. Pin them to the cheapest lane before keyword
    # classification — the generic "failing" keyword was sending every
    # new sentinel alert to devin. Narrow tag match only: an explicitly
    # declared lane above still wins, and ordinary failing tasks keep
    # their normal routing.
    tags = {str(t) for t in (card.get("tags") or [])}
    if {"timer-alert", "by:timer-sentinel"} <= tags:
        # Mutation-intent carve-out (2026-12-28): the pin assumes bounded
        # read-only diagnosis, but some sentinel alerts carry a concrete
        # fix in spec (e.g. repo-sync-recover's orphaned-array-lines
        # repair) that ops-readonly can analyze yet never commit — the
        # run ends 'done, no diff' and the card needs a manual re-queue.
        # 'strong' repo-work = unambiguous mutation intent; those fall
        # through to normal classification where the free_lane_blocked
        # mutation veto routes them to devin. 'weak'/'' stay pinned —
        # a path mention without a change verb is still diagnosis work.
        if repo_work_strength(card) != "strong":
            return ("free_lane", "timer-alert", 1.0) if with_detail \
                else "free_lane"
    title = card.get("title", "").lower()
    text = (card.get("title", "") + " " +
            (card.get("brief") or card.get("spec") or "")).lower()
    # research-tag exemption (OPS-2691): lab/research/event-study/
    # anomaly cards can't spend — 'gold-buying' in a study title is
    # subject matter, not a purchase. Word-boundary matching via
    # _manual_kw_hit is the second layer ('buy' != 'buying').
    kw = None if tags & RESEARCH_LANE_EXEMPT_TAGS else next(
        (k for k in LANE_KW["manual"] if _manual_kw_hit(k, title)),
        None)
    if kw:
        return ("manual", f"kw:{kw}", 1.0) if with_detail else "manual"
    codemod_kw = _codemod_hit(title, text)
    # Read-only audit-class lead-in — evaluated at the free_lane slot
    # of the lane loop below (after manual/compare/paid_frontier/
    # codemod, before devin) so every earlier gate keeps precedence.
    audit_ro = bool(AUDIT_RO_TITLE_RE.search(title)
                    and not AUDIT_RO_MUTATION_RE.search(title))
    # Data-locality veto (OPS-2612): a spec Runs-on host pin away from
    # the staged lane host, or host-local repo data / repo-code compute
    # the ops-readonly lane can't serve, keeps free_lane from winning —
    # keyword hits AND the audit-ro shortcut AND the jevos fallback all
    # yield to it. Explicit action.lane pins and timer-alerts already
    # returned above (author/ops intent wins).
    fl_block = free_lane_blocked(card)
    # DEV-0045 reroute: free_lane is evaluated BEFORE devin, matching
    # the lane catalog's cheapest-capable-first entry rule. The old
    # order let one broad devin keyword pre-empt a cheaper lane on
    # bounded ops/data cards; gate failure still escalates one lane.
    # OPS-2555: paid_frontier removed from auto classification — the
    # lane is explicit action.lane pin + action.paid_approved only.
    for lane, kws in (("codemod", LANE_KW["codemod"]),
                      ("free_lane", LANE_KW["free_lane"]),
                      ("devin", LANE_KW["devin"])):
        if lane == "free_lane" and fl_block:
            continue
        if lane == "free_lane" and audit_ro:
            return ("free_lane", "kw:audit-ro", 1.0) if with_detail \
                else "free_lane"
        kw = codemod_kw if lane == "codemod" else next(
            (k for k in kws if _kw_hit(k, text)), None)
        if kw:
            return (lane, f"kw:{kw}", 1.0) if with_detail else lane
    if re.search(LANE_COMPARE, text):
        return ("devin", "kw:compare", 1.0) if with_detail else "devin"
    if not use_jevos:
        # keyword-only mode (dispatch-iteration shadow tick): the jevos
        # fallback is a 30s HTTP call per card — far too slow inside a
        # collect->decide->ledger pass. Misses fall back to devin,
        # same as jevos-down policy.
        return ("devin", "fallback", 0.0) if with_detail else "devin"
    state = lane_state(card)
    try:
        ans = jevos_lane(state)
        lane = ans.get("choice")
        conf = float(ans.get("confidence") or 0.0)
        if conf < float(os.environ.get("JEV_LANE_MIN_CONF", "0.5")):
            return ("devin", "fallback", conf) if with_detail \
                else "devin"  # safe multi-step default when unsure
        lane = lane if lane in LANE_MODELS or lane in LANE_EXECUTORS \
            else "devin"
        if lane == "paid_frontier":
            lane = "devin"  # OPS-2555: JEV never auto-spends
        if lane == "free_lane" and fl_block:
            lane = "devin"  # OPS-2612 data-locality veto
        return (lane, "jevos", conf) if with_detail else lane
    except Exception:
        return ("devin", "fallback", 0.0) if with_detail \
            else "devin"  # jevos down -> safe default, not None


# --- queue-time lane envelope staging (card
# kanban-free-lane-routing-contract, DECISION 2026-11-26 Tony: adopt) ---
# When a queued card's lane resolves to the opencode executor, the board
# stages action.lane_envelope at queue time so runner-agent's claim gate
# sees the complete contract instead of holding the card for a manual
# staging edit or an executor=devin pin. The shape mirrors the
# hand-declared pilot envelope (ada-ocb-free-lane-workflow-pilot) with
# every field derived from the card + the task profile's own contract —
# profile-bound fields (verifier, artifact schema, model allowlist,
# stage/class ceilings) are read from profile.yml so a profile edit
# can't silently drift the staged copy.
#
# The staged window is deliberately narrow — it replicates exactly what
# runner-agent.prepare_profile_dispatch admits at start: unattended S3
# read-only/report jobs on the one qualified host. Cards that don't fit
# (mutation intent, declared foreign host pin, unadmitted task_class,
# remote-read profiles needing a subject_host) return None and keep the
# existing claim hold — the executor=devin pin stays the override.

# lane -> task profile, mirror of runner-agent.LANE_PROFILES — keep in
# lockstep (runner-agent deploys single-file; this copy is canonical
# for queue-time staging).
LANE_PROFILES = {
    "free_lane": "ops-readonly",
    # OPS-2555: paid_frontier -> billable report profile. Reachable ONLY
    # via explicit action.lane=paid_frontier + action.paid_approved —
    # classify_lane never emits the lane from keywords/JEV, and
    # _lane_envelope_plan refuses to stage without the approval flag.
    "paid_frontier": "paid-frontier-report",
}
# The admitted staged-dispatch window (runner-agent
# prepare_profile_dispatch hard-requires a pool host + an envelope
# stage the profile declares + profile in its staged set). Queue-time
# staging no longer pins action.target_host — the card is claimable by
# ANY pool host and the per-host lane_gate.admit probe at claim gates
# admission (KNB-2727 / opencode-lane-generalize-staged-dispatch:
# con01 joined the pool 2026-12-19 via OPENCODE_LANES=1, and the
# idc02-only pin kept free_lane capacity single-runner). The envelope
# still records a pool member as target_host — the primary unless the
# card carries an explicit pool pin — which runner-agent rebinds to
# the serving host at start.
# Pool members: idc02 + con01 serving at S3; mn01 + tony-omen joined
# and fast-tracked to S3 on 2026-12-28 (OPS-3530, operator attestation);
# tony-dell joined and fast-tracked to S3 on 2026-12-29 — all five carry
# OPENCODE_LANES=1 + OPENCODE_BIN + litellm-chaba.env and
# OPENCODE_STAGED_LANE_HOSTS=idc02,con01,mn01,tony-omen,tony-dell in the
# runner-agent env (staged-lane-pool.conf drop-in, codified in
# ansible/inventory/host_vars/*/vars.yml).
STAGED_LANE_HOST = "idc02"          # pool primary / envelope default
STAGED_LANE_HOSTS = frozenset({"idc02", "con01", "mn01", "tony-omen", "tony-dell", "tony-macbook", "idc03"})
# OPENCODE_STAGED_LANE_HOSTS override: comma-separated host ids replace
# the compiled pool — rollback to idc02-only is env-only, no code push.
# runner-agent carries a lockstep mirror (_staged_lane_hosts).
STAGED_LANE_HOSTS_ENV = "OPENCODE_STAGED_LANE_HOSTS"


def staged_lane_hosts() -> frozenset:
    """Canon host keys allowed to serve a staged lane_envelope."""
    raw = os.environ.get(STAGED_LANE_HOSTS_ENV, "")
    hosts = frozenset(canon_host(h) for h in raw.split(",")
                      if str(h).strip())
    # canon the compiled defaults too — callers always probe with
    # canon_host() (hyphen->underscore), so returning the raw
    # hyphenated ids made tony-dell/tony-omen/tony-macbook
    # unmatchable: every staged-envelope admission check failed them
    # closed (found live: S5 branch-code card refused
    # 'executor=opencode requires ... S5 branch-code envelope').
    return hosts or frozenset(canon_host(h) for h in STAGED_LANE_HOSTS)


def staged_lane_primary() -> str:
    """The host id queue staging writes as envelope.target_host when
    the card carries no explicit pool pin — the pool's primary member
    (or the lexically first member when the primary left the pool)."""
    pool = staged_lane_hosts()
    return STAGED_LANE_HOST if canon_host(STAGED_LANE_HOST) in pool \
        else sorted(pool)[0]


# lane_gate.STAGE_ORDER mirror — envelope stage is a FLOOR (OPS-2626):
# queue-staging writes the profile's minimum declared stage and
# lane_gate.admit() accepts any envelope stage <= the lane's current
# stage, so staged cards survive lane demotions instead of pinning to
# whatever stage happened to be current at queue time.
STAGED_STAGE_ORDER = ["S0", "S1", "S2", "S3", "S4", "S5"]
# lane_gate.LANE_MCP_TOOLS mirror (scripts/devnest/lane_gate.py) —
# the read-only + gs-eval ceiling every stage S1+ permits; S0's
# mcp_tools is [] (fixture shadow only). The staged envelope's
# mcp_allowlist is the profile's mcp.allowed narrowed to this set for
# the declared stage — admit() denied_tool-checks the same list.
STAGED_LANE_MCP_TOOLS = [
    "mcp_debug", "mcp_health", "mcp_get_file", "mcp_read_ssot",
    "mcp_search_ssot", "mcp_ssot_query", "mcp_ssot_get", "mcp_mddb_doc",
    "mcp_files_list", "mcp_files_stat", "mcp_files_search",
    "mcp_files_tree",
    "inspect_image_set", "match_views", "propose_foreground_masks",
    "score_capture_manifest", "compare_gs_runs",
]


def _staged_stage_mcp_tools(stage: str) -> list:
    """lane_gate.STAGES[stage].mcp_tools mirror — S0 admits no MCP."""
    return [] if str(stage) == "S0" else list(STAGED_LANE_MCP_TOOLS)


# task classes the standard (non-remote-read) staged window admits —
# mirror of prepare_profile_dispatch's `classes` for non-remote-read.
STAGED_LANE_CLASSES = ("read_only", "report")
# Profiles prepare_profile_dispatch admits under the staged pool
# window — mirror of runner-agent.S3_STAGED_PROFILES. doc-draft joined
# 2026-12-28 (OPS-3530): read-only tools, empty mcp allowlist, artifact
# dirs cover the staged out/ root, cheap tier. info-find /
# mddb-sequence / gs-capture-eval joined the same day under the OPS-3530
# capacity card — each verified against every queue+claim gate: enabled
# + unattended, task_classes ⊆ (read_only, report), stages reach the
# floor the envelope declares, mcp.allowed ⊆ the stage tool ceiling,
# artifact dirs inside STAGED_LANE_ROOTS, held_out_py verifier +
# schema, cheap-tier model admitted by the profile. gs-capture-eval's
# target_host.allowed=[idc02] is honored by the profile-host pin in
# _lane_envelope_plan (its kornia MCP upstream only exists on idc02).
# ops-remote-read stays OUT: it needs a declared REMOTE subject_host +
# mcp_debug allowlist the pool staging can't derive (it has its own
# S3_REMOTE_READ_PROFILES admission + author-staged door). proposal-only
# / plan-route-only are S0 shadow_replay pilots; branch-code is
# disabled below S5; artifact-write is S4-only — none fit this window.
# ops-bounded-run joined 2026-12-30 (OPS-3770): ops-readonly plus a
# verified read-only script-runner allowlist (host_snapshot /
# video_queue_status / mddb_probe) and class_map report_triage->report
# — the queue-class shape ops-readonly's host-facts ceiling can't
# serve. Verified against every queue+claim gate: enabled+unattended,
# task_classes ⊆ (read_only,report), stages reach S1 floor, mcp.allowed
# ⊆ stage ceiling, artifact dirs inside STAGED_LANE_ROOTS, held_out_py
# verifier + schema, cheap-tier model.
# ops-bounded-report joined same day (KNB-3778): same surface, but the
# artifact contract is the generic report shape (card/host/summary/
# findings/evidence/recommendation/confidence) verified by the shared
# contract_check.py — and per_card_contract lets a card ADD required
# fields via action.artifact_contract. This is the profile real
# report_triage cards can actually satisfy; ops-bounded-run stays the
# host-snapshot contract it was built for.
STAGED_LANE_PROFILES = {"ops-readonly", "ssot-research", "storage-dryrun",
                        "paid-frontier-report", "doc-draft", "info-find",
                        "mddb-sequence", "gs-capture-eval",
                        "ops-bounded-run", "ops-bounded-report"}
# lane_gate.STAGE_ALLOWED_ROOTS[S3] mirror — allowed_paths entries must
# sit under these for admit() to pass.
STAGED_LANE_ROOTS = ["evals/opencode-lane/out/", "reports/"]
OPENCODE_ARTIFACT_DIR = "evals/opencode-lane/out/"

# Work-type gate (classifier-staging-impossible-envelopes, OPS-2338):
# the staged window only admits read_only/report — the lane's writable
# roots are evals/opencode-lane/out/ + reports/ and branch-code is
# status:disabled until S5, so a card whose deliverable mutates a code
# surface can NEVER be served by this envelope at any current stage.
# KK_MAC_MUTATING_RE catches imperative verbs globally, but code work
# phrased around nouns ("edit the classifier", "update board-api",
# "change scripts/x.py") slips it — those verbs only mean mutation
# when they touch a code surface, and "write the report" must stay
# admissible (authoring the artifact IS the lane's job). Detection is
# deliberately recall-biased: a false positive costs one executor=devin
# fallback (the safe executor); a false negative stages an envelope
# that burns admission retries (the 2026-12-12/13 wrong_stage plague).
STAGED_CODE_CLASS_RE = re.compile(
    r"\b(?:branch[\s_-]?code|branch_code|code[\s_-]?(?:change|class|"
    r"work)|source\s+code|codebase|task_class\s*[:=]\s*branch_code|"
    r"writ\w*\s+(?:to|outside|under|in)\s+"
    r"(?:scripts|tests|systemd|ansible|evals/(?!opencode-lane/out/)|"
    r"docs/(?!reports/))|outside\s+"
    r"(?:evals/opencode-lane/out/?|reports/?))", re.I)
# Change-verbs KK_MAC_MUTATING_RE does NOT carry — write/edit/produce
# stay out on purpose (report authoring is the lane's own output), so
# this list covers only the nouns-gated gap verbs. Inflected forms are
# spelled out: 'chang' would hit the NOUN 'changelog', 'edit' would
# hit 'editor', 'creat' would hit 'creation'.
STAGED_CODE_VERB_RE = re.compile(
    r"(?<![\w.-])(?:edit(?:s|ed|ing)?|updat(?:e|es|ed|ing)|"
    r"chang(?:e|es|ed|ing)(?!\s+(?:procedure|policy|process|request|"
    r"management|window|set|log|history|control|freeze|advisory|"
    r"order|sheet)\b)|revis(?:e|es|ed|ing)|"
    r"amend(?:s|ed|ing)?|correct(?:s|ed|ing)?|repair(?:s|ed|ing)?|"
    r"rebuild\w*|extend(?:s|ed|ing)?|adjust(?:s|ed|ing)?|"
    r"tweak(?:s|ed|ing)?|rewrit(?:e|es|ing|ten)|"
    r"creat(?:e|es|ed|ing)|build(?:s|ing)?)\b(?!\.\w)", re.I)
# Code surfaces — repo paths a read-only/report job never writes. A
# bare mention is context ("read scripts/x.py and report"), so it only
# counts inside a verb's window. 'repo'/'job'/'card'/'lane' stay out —
# they appear in card metadata ("host/repo: idc02, repo chaba") on
# pure report cards.
STAGED_CODE_SURFACE_RE = re.compile(
    r"\b(?:code|script|file|module|function|classifier|board-api|"
    r"runner-agent|kanban-dispatch|unit|service|config|pipeline|hook|"
    r"regex|endpoint|api|playbook|ansible|systemd|timer|profile|"
    r"envelope|schema|migration|database|test|fixture|"
    r"[\w.-]+\.(?:py|sh|ya?ml|js|ts))\b", re.I)
STAGED_CODE_PATH_RE = re.compile(
    r"(?<![\w/.-])(?:scripts|tests|systemd|ansible|evals|docs|infra|"
    r"playbooks|deploy|configs?)/[\w./-]+", re.I)
# "no service changes" / "no production agent changes" are the lane's
# own constraints, not work intent — a negation in the same clause
# (no sentence punctuation between) cancels the verb hit.
STAGED_CODE_NEG_TAIL_RE = re.compile(
    r"\b(?:no|not|never|without|don't|doesn't|won't|mustn't|"
    r"avoid\w*|prohibit\w*|forbid\w*|deny|denied)\b"
    r"(?:\s+[\w'./-]+){0,4}\s*$")
STAGED_CODE_WINDOW = 60
# Wide enough to reach the clause start — the {0,4}-word tail bound in
# STAGED_CODE_NEG_TAIL_RE is what actually keeps this from over-firing.
STAGED_CODE_NEG_WINDOW = 120


def _verb_code_surface_hit(t: str, verb_re, surfaces: bool = True) -> bool:
    """Shared verb+surface/path proximity check — the body of
    lane_code_intent parameterized on the verb regex so the executor
    capability floor can run the same vetted window logic with its own
    verb set (write-family verbs lane_code_intent deliberately omits).
    surfaces=False restricts the hit to real code PATHS — a write verb
    near 'classifier'/'board-api' is report-about-code subject matter,
    not a deliverable, while 'write scripts/x.py' is repo work."""
    code_paths = [(m.start(), m.end())
                  for m in STAGED_CODE_PATH_RE.finditer(t)
                  if not _path_under_roots(
                      m.group(0).lstrip("/."), STAGED_LANE_ROOTS)]
    for m in verb_re.finditer(t):
        prefix = t[max(0, m.start() - STAGED_CODE_NEG_WINDOW):m.start()]
        clause = re.split(r"[.!?;\n]", prefix)[-1]
        if STAGED_CODE_NEG_TAIL_RE.search(clause):
            continue
        lo = max(0, m.start() - STAGED_CODE_WINDOW)
        hi = min(len(t), m.end() + STAGED_CODE_WINDOW)
        if surfaces and STAGED_CODE_SURFACE_RE.search(t[lo:hi]):
            return True
        if any(ps < hi and pe > lo for ps, pe in code_paths):
            return True
    return False


def lane_code_intent(text: str) -> bool:
    """True when card text asks for branch/code-class work — the
    deliverable mutates a code surface rather than producing a
    read_only/report artifact under the lane's writable roots. See the
    STAGED_CODE_* block above for the recall-over-precision rationale."""
    t = str(text or "").lower()
    if not t:
        return False
    if STAGED_CODE_CLASS_RE.search(t):
        return True
    return _verb_code_surface_hit(t, STAGED_CODE_VERB_RE)


def _path_under_roots(path: str, roots) -> bool:
    """lane_gate._path_under semantics: p equals a root or sits under
    it (roots keep their trailing slash so 'out-evil' can't prefix-hit
    'out/')."""
    p = str(path or "").lstrip("/")
    return any(p == str(r).rstrip("/") or p.startswith(str(r))
               for r in roots)


ARTIFACT_CONTRACT_FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")


def validate_artifact_contract(raw) -> tuple:
    """action.artifact_contract -> (clean dict, "") or (None, err).

    Card-declared EXTRA required artifact fields for profiles that
    opt in via artifact.per_card_contract (KNB-3778). Narrowing only:
    the profile's fixture contract is the floor, these fields are
    added on top — a card can demand more, never less. v1 admits
    JSON artifacts only."""
    if not isinstance(raw, dict):
        return None, "artifact_contract must be an object"
    fields = raw.get("required_fields")
    if not isinstance(fields, list) or not fields \
            or len(fields) > 20:
        return None, ("artifact_contract.required_fields must be a "
                      "non-empty list of <=20 field names")
    clean = []
    for f in fields:
        if not isinstance(f, str) or not ARTIFACT_CONTRACT_FIELD_RE.match(f):
            return None, (f"artifact_contract field {f!r} must match "
                          "^[a-z][a-z0-9_]{0,59}$")
        if f not in clean:
            clean.append(f)
    fmt = str(raw.get("format") or "json")
    if fmt != "json":
        return None, "artifact_contract.format must be 'json'"
    return {"format": "json", "required_fields": clean}, ""


def _lane_profile_yaml(repo_root, pid: str):
    """Parsed evals/opencode-lane/profiles/<pid>/profile.yml, or None.
    Returns the raw mapping — the same shape lane_gate._load_yaml_min
    hands to prepare/check_envelope comparisons."""
    if not repo_root:
        return None
    p = Path(repo_root) / "evals" / "opencode-lane" / "profiles" \
        / pid / "profile.yml"
    if not p.is_file():
        return None
    try:
        import yaml  # lazy — runner hosts may lack it
        data = yaml.safe_load(p.read_text())
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _profile_lane_model(prof: dict, lane: str) -> str:
    """profile.yml model.default_for_lane — a per-lane model pick that
    outranks the lane table (opencode-lane-profile-model-routing): a
    profile whose lane-table model is too weak for its artifact
    contract (doc-draft on free_lane: agent-local -> missing_artifact)
    declares the stronger lane pick here instead of making every card
    pin action.model. Accepts a {lane: model} map or a bare model id
    applying to every lane. Mirror of runner-agent._profile_lane_model —
    keep the two in lockstep."""
    dl = ((prof or {}).get("model") or {}).get("default_for_lane")
    if isinstance(dl, dict):
        return str(dl.get(lane) or "").strip()
    return str(dl or "").strip()


def _paid_approved(action: dict) -> bool:
    """OPS-2555 spend gate, part 1: the billable lane requires an
    explicit budget-approval flag on the card action —
    action.paid_approved truthy (true/yes/1). Anything else keeps the
    paid route closed."""
    v = (action or {}).get("paid_approved")
    if v is True:
        return True
    return str(v or "").strip().lower() in ("true", "yes", "1")


def lane_class_for(prof: dict, tc_decl: str) -> str:
    """Queue class -> lane class via the profile's class_map — the
    single resolution _lane_envelope_plan and claim-time checks share
    (OPS-3770). The envelope carries the LANE class; the author's
    queue class survives on action.task_class as provenance, so any
    check comparing envelope.task_class to the raw action class must
    resolve through here first. '' when tc_decl is empty."""
    tc_decl = str(tc_decl or "").strip()
    if not tc_decl:
        return ""
    class_map = (prof or {}).get("class_map") or {}
    return str(class_map.get(tc_decl, tc_decl))


def _lane_envelope_plan(card: dict, lane: str,
                        repo_root=None) -> tuple:
    """lane_envelope_plan + the None-reason slug.

    Returns (plan, "") on success — plan is {"envelope", "action"} —
    or (None, reason) where reason names the guard that refused
    (lane-not-opencode, author-envelope, foreign-host-pin,
    foreign-subject-host, foreign-repo, profile-not-staged,
    profile-unavailable, stage-not-admitted, task-class-rejected,
    no-task-class, mutating-intent, code-intent, artifact-rejected,
    artifact-contract-invalid, artifact-contract-unsupported,
    no-model, model-not-admitted, verifier-missing,
    escalation-missing, bad-max-retries, no-allowed-paths). The reason
    feeds lane_envelope_fallback's hold-vs-devin decision and the queue
    comms line.
    """
    a = _act(card)
    lane = str(lane or a.get("lane") or "").strip()
    if not lane or lane == "manual" or lane not in LANE_MODELS:
        return None, "lane-not-opencode"
    if lane == "paid_frontier" and not _paid_approved(a):
        return None, "paid-unapproved"  # OPS-2555: no spend without flag
    if a.get("lane_envelope"):
        return None, "author-envelope"  # author-staged wins
    # Declared host pins win: a card pinned outside the staged-lane
    # pool can't be served by this envelope — leave it for its own
    # route. A pin to a pool member is honored: it becomes the
    # envelope's target_host and narrows the claim to that host (the
    # action pin itself already restricts _claimable).
    pool = staged_lane_hosts()
    pins = [canon_host(p) for p in (a.get("target_host"), a.get("host"))
            if canon_host(p)]
    if any(p not in pool for p in pins):
        return None, "foreign-host-pin"
    # subject_host is the remote-read contract's field — for a staged
    # non-remote profile it must be absent or name a pool host, or
    # prepare_profile_dispatch's subject_ok check fails at claim. When
    # it names a pool host the claim narrows to it via action.
    # target_host (subject_ok requires subject == serving host).
    subj = canon_host(a.get("subject_host"))
    if subj and subj not in pool:
        return None, "foreign-subject-host"
    if subj and pins and subj not in pins:
        return None, "foreign-subject-host"
    env_host = pins[0] if pins else (subj or staged_lane_primary())
    # The lane's verifier ref, artifact dirs and allowed roots are all
    # chaba-checkout-relative — resolved inside the card repo's
    # dispatch worktree, so a foreign-repo card can never satisfy them.
    if canon_repo(str(a.get("repo") or "chaba")) != "chaba":
        return None, "foreign-repo"
    prof_id = card_profile(card)
    if not prof_id:
        if lane == "free_lane" \
                and str(a.get("task_class") or "").strip() == "report_triage":
            prof_id = "ops-bounded-report"
        else:
            prof_id = LANE_PROFILES.get(lane)
    if not prof_id or not PROFILE_ID_RE.match(prof_id) \
            or prof_id not in STAGED_LANE_PROFILES:
        return None, "profile-not-staged"
    prof = _lane_profile_yaml(repo_root, prof_id)
    if not prof or prof.get("status") != "enabled":
        return None, "profile-unavailable"
    prof_stages = [s for s in (prof.get("stages") or [])
                   if s in STAGED_STAGE_ORDER]
    if not prof_stages:
        return None, "stage-not-admitted"
    # Floor staging (OPS-2626): the envelope declares the profile's
    # minimum admitted stage; lane_gate.admit() treats it as a floor
    # and validates everything else against the lane's CURRENT stage.
    env_stage = min(prof_stages, key=STAGED_STAGE_ORDER.index)
    # task_class: a declared class must already fit the staged window;
    # undeclared defaults to report (the lane's own output class).
    # Queue-side executor classes (report_triage/verify_only/... stamped
    # by claude_route/kk_mac_route) are routing vocabulary, not lane
    # vocabulary — lane_gate only admits STAGED_LANE_CLASSES. A profile
    # may declare class_map translating the queue classes it honestly
    # serves into lane classes (OPS-3770); unmapped classes still
    # reject. action.task_class keeps the author's declared class
    # (provenance) — only the envelope declares the lane class the job
    # actually runs as.
    tc_decl = str(a.get("task_class") or "").strip()
    pclasses = prof.get("task_classes") or []
    tc = lane_class_for(prof, tc_decl)
    if tc:
        if tc not in STAGED_LANE_CLASSES or tc not in pclasses:
            return None, "task-class-rejected"
    else:
        # default to the lane's own output class — a report artifact —
        # before the generic read_only floor
        tc = next((c for c in ("report", "read_only")
                   if c in STAGED_LANE_CLASSES and c in pclasses), "")
        if not tc:
            return None, "no-task-class"
    # Mutation/side-effect intent keeps the card OFF the read-only lane
    # — the same guard kk_mac_route applies before self-routing bounded
    # classes. Without it a mutation card classified free_lane would
    # "succeed" as a read-only report and close with the wrong artifact.
    text = " ".join(str(x) for x in
                    (card.get("title"), card.get("brief"),
                     card.get("spec"), card.get("note"),
                     a.get("prompt")) if x).lower()
    if KK_MAC_MUTATING_RE.search(text):
        return None, "mutating-intent"
    # Work-type gate (classifier-staging-impossible-envelopes): code
    # work the flat mutating regex misses must never get an envelope —
    # the lane cannot write outside evals/opencode-lane/out/ +
    # reports/ below S5, and branch-code envelopes are never
    # auto-staged by the classifier even after the 2027-01-01
    # unattended flip — code-writing dispatch stays a deliberate
    # human-staged envelope, so code-intent is impossible here at ANY
    # current stage. The devin fallback then pins executor=devin with
    # this reason in comms.
    if lane_code_intent(text):
        return None, "code-intent"
    # artifact: declared path wins (must already sit inside the
    # profile's artifact dirs); undeclared derives a per-card report
    # under the lane's out/ root.
    art_dirs = [str(d) for d in
                ((prof.get("artifact") or {}).get("dirs") or [])]
    art = str(a.get("artifact") or "").strip()
    if not art:
        slug = re.sub(r"[^a-z0-9-]+", "-",
                      str(card.get("id") or "card").lower()
                      ).strip("-") or "card"
        art = f"{OPENCODE_ARTIFACT_DIR}{slug}.json"
    if not art or art.startswith("/") or ".." in Path(art).parts \
            or not _path_under_roots(art, art_dirs):
        return None, "artifact-rejected"
    # model: identical precedence to runner-agent._start_opencode_lane
    # (action.model > profile default_for_lane > lane table > profile
    # default, first id valid for the opencode executor) so env.model
    # always equals the model the claim resolves — then the profile's
    # own ceilings must admit it.
    model = ""
    for cand in (str(a.get("model") or "").strip(),
                 _profile_lane_model(prof, lane),
                 str(LANE_MODELS.get(lane) or ""),
                 str(((prof.get("model") or {}).get("default")) or "")):
        if cand and model_valid_for_executor(cand, "opencode"):
            model = cand
            break
    if not model:
        return None, "no-model"
    m_allowed = (prof.get("model") or {}).get("allowed") or []
    if (m_allowed and model not in m_allowed) \
            or model_provider(model) not in (prof.get("providers") or []):
        return None, "model-not-admitted"
    verifier = prof.get("verifier")
    art_schema = str((prof.get("artifact") or {}).get("schema") or "")
    if not isinstance(verifier, dict) or not verifier.get("ref") \
            or not art_schema:
        return None, "verifier-missing"
    # per-card artifact contract (KNB-3778): a card may demand EXTRA
    # required artifact fields — narrowing only, honored solely by
    # profiles that opt in via artifact.per_card_contract (the shared
    # contract_check verifier unions them over the fixture contract).
    # A contract on a non-opted-in profile would be silently
    # unverifiable — refuse so the card takes the devin fallback
    # instead of 'passing' a contract nobody checks.
    art_contract = None
    if a.get("artifact_contract") is not None:
        art_contract, cerr = validate_artifact_contract(
            a.get("artifact_contract"))
        if cerr:
            return None, "artifact-contract-invalid"
        if not ((prof.get("artifact") or {})
                .get("per_card_contract")):
            return None, "artifact-contract-unsupported"
    esc_prof = prof.get("escalation") or {}
    esc_allowed = [str(f) for f in (esc_prof.get("allowed_on_fail")
                                    or [])]
    # the profile's declared on_fail wins when the ceiling admits it
    # (retry_stronger etc.); manual stays the fallback preference so
    # profiles that only declare the ceiling keep today's behavior.
    declared_fail = str(esc_prof.get("on_fail") or "")
    on_fail = declared_fail if declared_fail in esc_allowed else ""
    if not on_fail:
        on_fail = "manual" if "manual" in esc_allowed else ""
    if not on_fail:
        on_fail = esc_allowed[0] if esc_allowed else ""
    if not on_fail:
        return None, "escalation-missing"
    # mcp_allowlist (OPS-3530 ph.3): the profile's own mcp.allowed
    # ceiling narrowed to the tools the envelope's declared stage
    # permits — replaces the Phase-2 hardcoded []. prepare_profile_
    # dispatch's mcp_ok + check_envelope re-verify the profile bound;
    # lane_gate.admit() denied_tool-checks the stage bound at claim.
    stage_mcp = set(_staged_stage_mcp_tools(env_stage))
    raw_mcp = (prof.get("mcp") or {}).get("allowed")
    mcp_allow = ([str(t) for t in raw_mcp if str(t) in stage_mcp]
                 if isinstance(raw_mcp, list) else [])
    try:
        max_retries = max(0, min(1, int(esc_prof.get("max_retries")
                                    if esc_prof.get("max_retries") is not None
                                    else 0)))
    except (TypeError, ValueError):
        return None, "bad-max-retries"
    rb_kind = str((prof.get("rollback") or {}).get("kind") or "none")
    # Profile-declared target_host.allowed (gs-capture-eval is
    # idc02-only — its kornia MCP upstream exists only there;
    # paid-frontier-report is idc02/con01): an unpinned card must not
    # be claimed by a pool host the profile refuses — prepare's
    # check_envelope would fail profile_wrong_host at start and burn
    # the attempt. Pin the claim to an allowed pool member; a declared
    # pin outside the allowed set refuses (the devin fallback takes it).
    th_allowed = [canon_host(h) for h in
                  ((prof.get("target_host") or {}).get("allowed") or [])
                  if canon_host(h)]
    if th_allowed:
        if any(p not in th_allowed for p in pins) \
                or (subj and subj not in th_allowed):
            return None, "profile-host-conflict"
        ok_hosts = [h for h in th_allowed if h in pool]
        if not ok_hosts:
            return None, "profile-host-unavailable"
        if env_host not in th_allowed:
            env_host = ok_hosts[0]
    cid = str(card.get("id") or "")
    env = {
        "id": cid,
        "card": cid,
        "task_class": tc,
        "stage": env_stage,
        "target_host": env_host,
        "executor": "opencode",
        "profile": prof_id,
        "model": model,
        "provider": model_provider(model),
        "unattended": True,
        "mcp_allowlist": mcp_allow,
        "allowed_paths": [d for d in art_dirs
                          if _path_under_roots(d, STAGED_LANE_ROOTS)],
        "artifact": {"path": art, "schema": art_schema,
                     **({"contract": art_contract}
                        if art_contract else {})},
        "verifier": dict(verifier),
        "escalation": {"on_fail": on_fail,
                       "allowed_on_fail": [on_fail],
                       "max_retries": max_retries},
        "rollback": {"kind": rb_kind},
        "heartbeat": {"required": True, "stale_s": 300},
        "timeout_s": 420,
    }
    if not env["allowed_paths"]:
        return None, "no-allowed-paths"
    act = {"executor": "opencode",
           "agent_profile": prof_id,
           # author-declared queue class survives (provenance); only an
           # undeclared card gets the resolved default stamped
           "task_class": tc_decl or tc,
           "artifact": art,
           "lane_envelope": env}
    if subj or th_allowed:
        # subject_ok at start requires action.subject_host == the
        # serving host — pin claims to it (pool members only, checked
        # above). A restrictive profile target_host.allowed pins the
        # same way so only hosts check_envelope admits can claim.
        # Unpinned pool cards carry NO target_host: any pool host may
        # claim and the admit probe gates admission.
        act["target_host"] = env_host
    return {"envelope": env, "action": act}, ""


def lane_envelope_plan(card: dict, lane: str, repo_root=None) -> dict | None:
    """Queue-time lane_envelope staging plan for a card whose lane
    resolves to the opencode executor.

    Returns {"envelope": <lane_envelope dict>, "action": <fields to
    merge into action>} or None when the card can't carry a valid
    staged envelope. Never overwrites an author-staged lane_envelope
    and never overrides declared pins. The refusal reason is available
    from _lane_envelope_plan / lane_envelope_fallback.
    """
    return _lane_envelope_plan(card, lane, repo_root)[0]


def lane_envelope_fallback(card: dict, lane: str,
                           repo_root=None,
                           default_executor: str = "devin") -> dict | None:
    """Executor fallback for a free_lane card whose lane_envelope
    could not be staged (queue-lane-envelope-devin-fallback).

    A queued card that classifies free_lane but fails every staging
    guard used to sit HELD at claim forever ('lane free_lane resolves
    to the opencode executor but action.lane_envelope is not staged')
    until someone hand-pinned executor=devin. This returns that pin
    automatically: {"executor": <declared executor or target_ex>,
    "reason": <plan refusal slug>} or None when
    the card carries other lane evidence and must keep the hold.

    The fallback fires ONLY when all hold:
      - type is dispatch (the only type the hold applies to);
      - the resolved lane is free_lane — paid_frontier and unmapped
        lanes keep their own routing (the paid route needs a human);
      - no author-staged lane_envelope (that is the author's contract);
      - no declared agent_profile/profile outside the staged set —
        an exotic profile pin (ops-remote-read, supervised pilots) is
        lane evidence the fallback executor would silently void;
      - no declared action.model the target executor can't validate —
        a litellm/* pin is opencode-namespace evidence and would fail
        devin's model preflight if carried over.

    When default_executor == "antigravity", it is chosen only for
    single-repo, non-deploy cards (same scope guards as claude_route);
    otherwise the target reverts to "devin".

    Host pins (target_host/host/runner), subject_host, repo, task_class
    and artifact are NOT lane evidence: the fallback executor honors
    the host pins and ignores the lane-contract fields, so the card
    keeps its constraints and simply runs on the general executor
    instead of starving.
    """
    a = _act(card)
    if str(a.get("type") or "dispatch") != "dispatch":
        return None
    resolved = str(lane or a.get("lane") or "").strip()
    if resolved != "free_lane":
        return None
    plan, reason = _lane_envelope_plan(card, lane, repo_root)
    if plan:
        return None                       # staged — no fallback needed
    if a.get("lane_envelope"):
        return None                       # author-staged contract
    prof = card_profile(card)
    if prof and prof not in STAGED_LANE_PROFILES:
        return None                       # declared exotic opencode
                                           # profile — lane evidence
    declared_ex = card_executor(card)
    target_ex = declared_ex or str(default_executor or "devin")
    if not declared_ex and target_ex == "antigravity":
        low = " ".join(str(x) for x in
                       (card.get("title"), card.get("brief"),
                        card.get("spec"), card.get("note"),
                        a.get("prompt")) if x).lower()
        if CLAUDE_SCOPE_RE.search(low) or _claude_cross_repo(card, a, low):
            target_ex = "devin"
    model = str(a.get("model") or "").strip()
    if model and not model_valid_for_executor(model, target_ex):
        return None                       # opencode-namespace model pin
    return {"executor": target_ex,
            "reason": reason or "unstaged"}


def lane_envelope_queue_staged(card: dict) -> bool:
    """True when action.lane_envelope carries the queue-time staging
    signature (kanban-free-lane-routing-contract) — the classifier's
    own output, distinguishable from an author-staged contract.

    Signature — every field _lane_envelope_plan's plan["action"] writes:
      - action.executor == 'opencode' AND action.target_host absent or
        canon inside the staged-lane pool (the queue leaves unpinned
        pool cards open to every pool host; a pool member named here
        is an explicit narrowing pin — e.g. the subject_host case);
      - envelope.executor == 'opencode', envelope.target_host canon
        inside the pool, unattended is True, mcp_allowlist equal to
        the queue-staged derivation (prof.mcp.allowed narrowed to the
        declared stage's permitted tools — [] for mcp-less profiles);
      - envelope.profile inside STAGED_LANE_PROFILES.

    An author envelope deviates on at least one of these; the stall
    sweep (kanban-dispatch lane_stall_check) must not void it — same
    hold set lane_envelope_fallback keeps at queue time."""
    a = _act(card)
    env = a.get("lane_envelope")
    if not isinstance(env, dict):
        return False
    if str(a.get("executor") or "") != "opencode":
        return False
    pool = staged_lane_hosts()
    th = canon_host(a.get("target_host"))
    if th and th not in pool:
        return False
    if str(env.get("executor") or "opencode") != "opencode":
        return False
    if canon_host(env.get("target_host")) not in pool:
        return False
    if env.get("unattended") is not True:
        return False
    allow = env.get("mcp_allowlist")
    if not isinstance(allow, list):
        return False
    # Recompute the queue-staged derivation — prof.mcp.allowed
    # narrowed to the declared stage's permitted tools — so a
    # hand-narrowed author allowlist can't inherit the classifier
    # signature. When the profile yaml can't be read (stripped runner
    # trees) fall back to the lane ceiling: every entry must still be
    # a lane_gate-permitted tool.
    prof = _lane_profile_yaml(
        Path(__file__).resolve().parents[2],
        str(env.get("profile") or ""))
    if prof is None:
        if any(str(t) not in STAGED_LANE_MCP_TOOLS for t in allow):
            return False
    else:
        stage_tools = set(_staged_stage_mcp_tools(
            str(env.get("stage") or "")))
        raw = (prof.get("mcp") or {}).get("allowed")
        want = ([str(t) for t in raw if str(t) in stage_tools]
                if isinstance(raw, list) else [])
        if [str(t) for t in allow] != want:
            return False
    return str(env.get("profile") or "") in STAGED_LANE_PROFILES


def drop_stale_lane_envelope(a: dict) -> list:
    """Remove a classifier-staged lane_envelope after an author routing
    edit (OPS-2612). The envelope is classifier OUTPUT, not author
    intent — same provenance rule as lane_source — so an edit to
    action.lane/action.executor must drop it or the stale envelope
    silently overrides the new pin (OPS-2601: executor=devin card-set
    left an opencode/idc02 envelope that could still claim the card).

    Fields the staging wrote alongside the envelope
    (agent_profile/task_class/target_host/artifact) drop too — but
    only while they still equal the envelope's values, so a pin the
    author set independently survives. Returns the dropped field names
    for the audit comms. Canonical home: board-api's /card-set and
    kanban-dispatch's lane-stall fallback share this."""
    env = a.pop("lane_envelope", None)
    if not isinstance(env, dict):
        return []
    dropped = ["lane_envelope"]
    for ak, ek in (("agent_profile", "profile"),
                   ("task_class", "task_class"),
                   ("target_host", "target_host")):
        if a.get(ak) and a.get(ak) == env.get(ek):
            a.pop(ak)
            dropped.append(ak)
    art = env.get("artifact")
    ap = art.get("path") if isinstance(art, dict) else art
    if ap and a.get("artifact") == ap:
        a.pop("artifact")
        dropped.append("artifact")
    return dropped


# --- data-locality routing (lane-routing-consistency-fixes-stale-lan,
# OPS-2612) ---------------------------------------------------------
# classify_lane is keyword-blind to WHERE a card's data lives. The
# OPS-2601 miss: a SET daily-gainer eval needing the tony-dell PIT
# stock panel classified free_lane -> opencode/idc02 ops-readonly,
# which can never compute on host-local repo data (gitignored
# experiments/ trees live on the producer host, not in the checkout).
# Two spec-level signals close the gap:
#
#   spec_host_pin — the 'Runs on: <host>' / 'host: <host>' convention.
#     board-api stamps action.target_host from it at queue time
#     (_apply_classify_at_queue) so the claim lands on the host that
#     holds the data; here it vetoes lanes that can't serve that host
#     (the staged opencode window is the lane pool — see
#     staged_lane_hosts).
#
#   spec_data_local — the spec references host-local repo data
#     surfaces (experiments/, set_pit_*, backtest, PIT panels) or an
#     eval that must run repo code. The ops-readonly lane's
#     allowed_paths whitelists can't compute on repo data, so
#     free_lane must not win; the card falls through to devin.
SPEC_HOST_PIN_RES = (
    re.compile(r"\bruns?\s+on:?\s*([a-zA-Z0-9][a-zA-Z0-9._-]{0,62})",
               re.I),
    # '(?<![\w.-])' keeps target_host:/subject_host:/runner_host:-style
    # field names from matching — those are different pin semantics.
    re.compile(r"(?<![\w.-])hosts?:?\s+([a-zA-Z0-9]"
               r"[a-zA-Z0-9._-]{0,62})", re.I),
)
SPEC_DATA_LOCAL_RE = re.compile(
    r"(?:experiments/|set_pit[_-]|gold[-_]thb|"
    r"\bbacktests?\b|\bbacktesting\b|\bpoint[-\s]?in[-\s]?time\b|"
    r"\bpit\b[^.\n]{0,80}?\b(?:panel|stock|eval|data|csv|parquet)\b|"
    r"\b(?:panel|eval|scanner|screener)\b[^.\n]{0,80}?\bpit\b|"
    r"\bstock\s+panel\b|\btrading\s+(?:eval|backtest|panel|data)\b|"
    r"\b(?:run|compute|score|re-?eval\w*)\b[^.\n]{0,60}?"
    r"\b(?:experiments/|set_pit|backtest|panel)\b)",
    re.I)
_SPEC_HOSTS_CACHE: dict = {"mtime": -1.0, "value": None}
_SPEC_HOSTS_FALLBACK = {"tony_dell", "tony_omen", "idc01", "idc02",
                        "idc03", "con01", "mn01", "macbook"}


def _spec_text(card: dict) -> str:
    return " ".join(str(x) for x in
                    (card.get("title"), card.get("brief"),
                     card.get("spec"), card.get("note")) if x)


def spec_hosts() -> set:
    """Fleet host ids (canon_host form) — ssot.jobs.yml config.repo is
    the repo->host checkout map the card spec points at. Cached on the
    manifest mtime; the builtin fleet covers hosts where the file
    can't be read (stripped runner trees)."""
    p = Path(__file__).resolve().parents[2] / "docs" / "ssot" / \
        "infrastructure" / "ssot.jobs.yml"
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0.0
    if _SPEC_HOSTS_CACHE["value"] is not None and \
            _SPEC_HOSTS_CACHE["mtime"] == mtime:
        return _SPEC_HOSTS_CACHE["value"]
    hosts = set()
    try:
        import yaml  # lazy — runner hosts may lack it
        data = yaml.safe_load(p.read_text()) or {}
        for k in ((data.get("config") or {}).get("repo") or {}):
            hosts.add(canon_host(k))
    except Exception:
        pass
    if not hosts:
        hosts = set(_SPEC_HOSTS_FALLBACK)
    _SPEC_HOSTS_CACHE["mtime"] = mtime
    _SPEC_HOSTS_CACHE["value"] = hosts
    return hosts


def spec_host_pin(card: dict) -> str:
    """'Runs on: <host>'/'host: <host>' spec convention -> the pinned
    host id in HOST_ID_RE-safe dashed form (tony_dell -> tony-dell),
    or '' when no declared fleet host is named. Prose 'host:' mentions
    of non-hosts are ignored — only ssot.jobs.yml config.repo keys
    validate."""
    text = _spec_text(card)
    if not text:
        return ""
    hosts = spec_hosts()
    hits = []
    for rx in SPEC_HOST_PIN_RES:
        hits += [(m.start(), m.group(1)) for m in rx.finditer(text)]
    for _pos, cand in sorted(hits):
        c = canon_host(cand)
        if c in hosts:
            return c.replace("_", "-")
    return ""


def spec_data_local(card: dict) -> bool:
    """True when the spec references host-local repo data surfaces or
    an eval that must execute repo code — work the ops-readonly
    lane's allowed_paths whitelists structurally cannot serve."""
    return bool(SPEC_DATA_LOCAL_RE.search(_spec_text(card)))


def free_lane_blocked(card: dict) -> str:
    """'' when free_lane may win this card, else the veto reason:
    'host-pin:<h>' (spec Runs-on pin outside the staged lane pool —
    pool members like con01 are servable now) or 'data-local' (spec
    needs host-local repo data / repo-code compute the read-only lane
    can't do). classify_lane skips free_lane on either; queue-time
    staging independently refuses via lane_envelope_plan's own
    guards."""
    pin = spec_host_pin(card)
    if pin and canon_host(pin) not in staged_lane_hosts():
        return f"host-pin:{pin}"
    if spec_data_local(card):
        return "data-local"
    # Mutation veto (2026-12-28): ops-readonly's writable roots are
    # reports/+evals out dirs — a spec with unambiguous repo-mutation
    # intent can never be served by the staged envelope. Without this
    # veto such cards classify free_lane, then lane_envelope_plan
    # refuses staging and the claim hold stalls them until the
    # lane-stall sweep. Vetoing here routes them to devin at classify
    # time instead. 'weak' signals (path mention, no change verb) stay
    # eligible — bounded read-only work.
    if repo_work_strength(card) == "strong":
        return "mutation-intent"
    return ""


def lane_envelope_conflict(card: dict) -> str:
    """'' when action.lane_envelope agrees with the card's routing, else
    the conflict reason (lane-routing-consistency OPS-2612).

    A staged envelope is classifier OUTPUT, not author intent — a
    later routing edit (manual /card-set executor=devin on OPS-2601)
    leaves it stale and two contradictory routing decisions coexist.
    Claim paths call this before claiming: mismatch -> skip + 'routing
    conflict, needs requeue' instead of executing the wrong profile.

    Comparison is envelope.executor vs the RESOLVED executor: a
    declared action.executor wins outright; unset resolves through the
    lane tables (LANE_MODELS -> opencode, LANE_EXECUTORS map, lane
    'devin' -> devin). Unresolvable routing ('' — lane unset and no
    executor) can't prove a conflict; the claim path's own opencode
    routing decides there."""
    a = _act(card)
    env = a.get("lane_envelope")
    if not isinstance(env, dict):
        return ""
    env_ex = str(env.get("executor") or "opencode").strip() or "opencode"
    ex = card_executor(card)
    if ex:
        resolved = ex
    else:
        lane = str(a.get("lane") or "").strip()
        if lane in LANE_MODELS:
            resolved = "opencode"
        elif lane == "devin":
            resolved = "devin"
        elif lane in LANE_EXECUTORS:
            resolved = LANE_EXECUTORS[lane] or ""
        else:
            resolved = ""
    if resolved and resolved != env_ex:
        return (f"routing conflict, needs requeue: "
                f"lane_envelope.executor={env_ex} vs "
                f"action.executor={resolved}")
    return ""


# --- kk_mac auto-route (card kk-mac-auto-lane-classifier, OPS-0079
# follow-up; decision standard rank 3 in ssot.repo-decision.yml) -------
# Bounded read-only task classes self-route to executor=kk_mac_local at
# queue time instead of needing an author pin. The lane contract is the
# safety surface (bounded class + prompt cap + no shell/publish), so the
# keyword map stays narrow: only unambiguous asks infer a class; every
# other card keeps the normal lane classifier. Try-first keeps this
# safe — a wrong route costs one admission probe, then the claim runs
# the next lane.
KK_MAC_MAX_PROMPT_CHARS = 6000  # mirrors kk_mac_llm.MAX_PROMPT_CHARS
KK_MAC_ROUTE_KW = {
    "summary": ("summar", "recap", "tl;dr", "tl dr"),
    # held classes (operator_brief, safe_route) carry no keywords while
    # unadmitted — an inferred class must stay inside
    # KK_MAC_TASK_CLASSES or queue-time validation would refuse it
    "structured_extract": ("structured_extract", "extract the",
                           "extract a ", "extract key", "pull out"),
}
# mutation/side-effect intent — any hit keeps the card off the
# read-only lane no matter which class matched. Deliberately not in
# the list: write/edit/produce (authoring a report artifact is the
# lane's own output) and bare service/code mentions (a summary ABOUT
# a service is read-only).
KK_MAC_MUTATING_RE = re.compile(
    r"\b(push|deploy|commit|merges?\b|merged\b|merging\b|restart|"
    r"systemctl|install|uninstall|delete|remove|purge|refactor|"
    r"implement|modify|patch|migrat\w*|kill|reboot|shutdown|chmod|"
    r"chown|ssh|scp|rsync|podman|docker|sudo|git\s+(push|commit|"
    r"merge)|fix|add|upgrade)\b")


def kk_mac_prompt(card: dict) -> str:
    """The prompt the kk_mac lane would run — same resolution order as
    runner-agent.start_kk_mac_lane: action.prompt, then spec, then
    title+note."""
    a = _act(card)
    return (str(a.get("prompt") or "").strip()
            or str(card.get("spec") or "").strip()
            or f"{card.get('title', '')}\n\n{card.get('note', '')}"
            .strip())


def _kk_mac_route_impl(card: dict) -> str:
    """Bounded-lane auto-route admission rule BEFORE the capability
    floor — kk_mac_route wraps this. Kept separate so
    executor_floor_reason can ask 'would this route absent the floor'
    without recursing. A card routes only when ALL hold:

      - nothing is already routed: no action.executor, no action.lane
        (any declaration is the author's own routing and wins);
      - no host pin: action.host/target_host/runner all unset — a
        pinned card must run where it says;
      - dispatch-typed (the only type the lane serves);
      - an admitted task class — action.task_class when declared, else
        inferred from unambiguous prompt keywords;
      - no mutation/side-effect intent in the card text;
      - the resolved prompt fits the lane's 6000-char budget.
    """
    a = _act(card)
    if str(a.get("type") or "dispatch") != "dispatch":
        return ""
    if a.get("executor") or a.get("lane"):
        return ""
    if a.get("host") or a.get("target_host") or a.get("runner"):
        return ""
    tc = str(a.get("task_class") or "").strip()
    if tc and tc not in KK_MAC_TASK_CLASSES:
        return ""  # declared but unadmitted — never guess a route
    text = " ".join(str(x) for x in
                    (card.get("title"), card.get("brief"),
                     card.get("spec"), card.get("note"),
                     a.get("prompt")) if x).lower()
    if KK_MAC_MUTATING_RE.search(text):
        return ""
    if not tc:
        for cls, kws in KK_MAC_ROUTE_KW.items():
            if any(k in text for k in kws):
                tc = cls
                break
        if not tc or tc not in KK_MAC_TASK_CLASSES:
            return ""  # keyword drift must never route a held class
    prompt = kk_mac_prompt(card)
    if not prompt or len(prompt) > KK_MAC_MAX_PROMPT_CHARS:
        return ""
    return tc


# --- claude auto-route (card auto-route-bounded-card-classes-to-execu,
# follow-up to PR #187 claude executor lane, 2026-11-26) -------------
# Bounded card classes self-route to executor=claude at queue time so
# cheap verifiable work stops spending Devin tokens. Unlike kk_mac —
# a bounded read-only LLM call — the claude lane runs the FULL dispatch
# lifecycle (worktree, branch push, close-out), so "bounded" constrains
# the CARD CLASS, not the executor: verify-only runs, small repo-local
# fixes that name a verify command, and report/triage generation.
#
# The route is try-first like kk_mac: the pin is stamped with
# action.executor_source so a host that can't serve the lane falls
# back to normal lane classification — only an author-declared
# executor=claude (no executor_source) stays fail-closed. Serving
# requires CLAUDE_LANES=1 + claude-dispatch + an authed claude install
# on the claiming runner (runner-agent.claude_lane_ready).
CLAUDE_TASK_CLASSES = {"verify_only", "repo_fix", "report_triage"}

# deploy/push/prod/cross-repo intent — any hit keeps the card off the
# auto-route no matter which class matched. Broader than
# KK_MAC_MUTATING_RE on purpose: the claude lane runs the full
# lifecycle, so "deploy/push to prod" is a hard exclusion here even
# though it merely keeps kk_mac cards off its read-only lane. The
# dispatch close-out push every card does is infrastructure, not a
# card requirement — these patterns target the TASK being deploy/push.
CLAUDE_SCOPE_RE = re.compile(
    r"\b(?:deploy\w*|provision\w*|publish\w*|release[sd]?\b|"
    r"goes?\s+live|production\w*|\bprod\b|"
    r"systemctl|service\s+restarts?|restart\w*\s+(?:the\s+)?"
    r"(?:service|unit|timer|daemon|host)s?|"
    r"git\s+push|push\s+(?:to|origin)|push\s+(?:the\s+)?"
    r"(?:branch|pr|pull\s+request|commit)s?\b|"
    r"merge[sd]?\s+(?:the\s+)?(?:pr|pull\s+request|mr|branch)\b|"
    r"merge[sd]?\s+(?:to|into|on)\s+(?:master|main|production|prod)\b|"
    r"cross[-\s]repo|multi[-\s]repo|across\s+\w+\s+repos?)\b", re.I)

# verify-command evidence for repo_fix — a runnable check named in the
# card text or a declared verify_* contract field. "Small repo-local
# fix" without one stays on the normal lanes: the verify step is what
# makes the class bounded.
_CLAUDE_VERIFY_CMD_RE = re.compile(
    r"\b(?:py\.?test|pytest|unittest|vitest|jest|go\s+test|"
    r"cargo\s+test|npm\s+(?:run\s+)?(?:test|check|verify)|"
    r"pnpm\s+(?:run\s+)?(?:test|check)|yarn\s+test|"
    r"make\s+(?:test|check|verify)|just\s+(?:test|check)|ctest|"
    r"rspec|phpunit|tox|nox|verify[_-][a-z0-9_.-]*|"
    r"scripts/[^\s'\"]*verif[a-z0-9_.-]*)\b", re.I)

# class markers — inference is deliberately narrow like
# KK_MAC_ROUTE_KW: only unambiguous asks infer a class; the declared
# action.task_class is the precise route when an author sets one.
_CLAUDE_VERIFY_ONLY_RE = re.compile(
    r"\b(?:verify[-\s]?only|do\s+not\s+(?:modify|change|edit|touch)|"
    r"no\s+code\s+changes?|read[-\s]?only|without\s+(?:modifying|"
    r"changing|editing)|confirm\s+(?:that|the|whether)|"
    r"check\s+that|validate\s+(?:that|the|whether))\b", re.I)
_CLAUDE_FIX_RE = re.compile(
    r"\b(?:fix(?:es|ed|ing)?|bugs?|broken|failing|failures?|"
    r"regressions?|typos?|incorrect|flaky|patch(?:es|ed|ing)?|"
    r"repair\w*|defects?|hotfix(?:es)?)\b", re.I)
_CLAUDE_REPORT_RE = re.compile(
    r"\b(?:triage|write[-\s]?ups?|postmortems?|digests?|assessments?|"
    r"summari[sz]\w*|recaps?|document\s+(?:the|this|a|an)\b|"
    r"(?:write|draft|produce|generate|create|compile|prepare)\s+"
    r"(?:a|an|the|up\s+a|up\s+the)\s+[\w-]*\s*"
    r"(?:report|summary|digest|assessment|write[-\s]?up|"
    r"postmortem|triage)\b)", re.I)


def _claude_has_verify(a: dict, low: str) -> bool:
    """Verify-command evidence: a verify_* contract field on the
    action, or a runnable check named in the card text."""
    if any(a.get(k) for k in
           ("verify_contains", "verify_sections", "verify_regex",
            "verify_min_terms")):
        return True
    return bool(_CLAUDE_VERIFY_CMD_RE.search(low))


def _claude_cross_repo(card: dict, a: dict, low: str) -> bool:
    """True when the card text names a repo other than its own —
    cross-repo work stays on the normal lanes. Mentions of the card's
    own repo (action.repo, default chaba) don't count."""
    own = canon_repo(str(a.get("repo") or "chaba"))
    for name in list(BUILTIN_REPOS) + list(REPO_ALIASES):
        if canon_repo(name) == own:
            continue
        if _kw_hit(name, low):
            return True
    return False


def _claude_route_impl(card: dict) -> str:
    """Bounded-class auto-route admission rule BEFORE the capability
    floor — claude_route wraps this (same split as _kk_mac_route_impl).
    A card routes only when ALL hold:

      - dispatch-typed and nothing already routed: no action.executor,
        no action.lane (any declaration is the author's own routing);
      - no host pin: action.host/target_host/runner unset;
      - no capability labels: action.labels non-empty keeps the card —
        there is no declared claude-capable host set to satisfy them
        (spec: labels outside the host set never auto-route);
      - single-repo scope: the text names no repo other than
        action.repo, and no deploy/push/prod/cross-repo phrasing;
      - an admitted task class — action.task_class when declared
        (must be in CLAUDE_TASK_CLASSES), else inferred from
        verify-only / fix-with-verify / report-triage markers.
    """
    a = _act(card)
    if str(a.get("type") or "dispatch") != "dispatch":
        return ""
    if a.get("executor") or a.get("lane"):
        return ""
    if a.get("host") or a.get("target_host") or a.get("runner"):
        return ""
    if a.get("labels"):
        return ""
    text = " ".join(str(x) for x in
                    (card.get("title"), card.get("brief"),
                     card.get("spec"), card.get("note"),
                     a.get("prompt")) if x)
    low = text.lower()
    if CLAUDE_SCOPE_RE.search(low):
        return ""
    if _claude_cross_repo(card, a, low):
        return ""
    tc = str(a.get("task_class") or "").strip()
    if tc and tc not in CLAUDE_TASK_CLASSES:
        return ""  # declared but unadmitted — never guess a route
    if tc == "repo_fix" and not _claude_has_verify(a, low):
        return ""  # the verify command is what makes the class bounded
    if not tc:
        if _CLAUDE_VERIFY_ONLY_RE.search(low):
            tc = "verify_only"
        elif _CLAUDE_FIX_RE.search(low) and _claude_has_verify(a, low):
            tc = "repo_fix"
        elif _CLAUDE_REPORT_RE.search(low):
            tc = "report_triage"
        elif _claude_has_verify(a, low):
            tc = "verify_only"
        else:
            return ""
    return tc


# --- executor capability floor (card ops-executor-capability-floor,
# 2026-12-19; the OPS-2658 miss) --------------------------------------
# Evidence: lab-database-catalog self-routed to
# kk_mac_local/qwen3:8b because 'cash_summary.json' substring-matched
# the 'summar' class keyword — a ~2min/1951-token run that committed
# nothing, and OPS-1741's zero-commit retry re-ran the SAME executor
# (a deterministic re-failure for a capability mismatch). Two guards
# close the loop:
#
#   classify-time — executor_floor_reason() vetoes EXECUTOR_FLOOR_EXCLUDE
#     executors (small local-model lanes) on repo-work specs. It runs
#     inside kk_mac_route/claude_route, so BOTH stamping doors inherit
#     it: board-api's queue-time classify and runner-agent's claim
#     backstop. Explicitly read-only/probe/report-only specs stay
#     eligible — bounded text work IS their lane (the mirror guard).
#   retry-time — zero_commit_reroute() classifies a zero-commit finish
#     as capability_mismatch vs provider_flake; merge-sweep bumps the
#     executor one tier (EXECUTOR_TIER_UP) before re-queue.
#
# The floor only gates CLASSIFIER output — an author-declared
# action.executor is never vetoed (same provenance rule as
# lane_source), and a host pin/label keeps its own routing anyway.
EXECUTOR_FLOOR_EXCLUDE = frozenset(
    s.strip() for s in os.environ.get(
        "EXECUTOR_FLOOR_EXCLUDE", "kk_mac_local").split(",")
    if s.strip())

# Repo-work signals, recall-biased like the STAGED_CODE_* block (a
# false positive costs one executor=devin fallback — the safe executor;
# a false negative burns a bounded lane on work it can't do). Two
# strengths: 'strong' = unambiguous mutation intent and always floors;
# 'weak' = a repo path/surface mention with no change verb — subject
# matter that only floors when the spec isn't marked read-only.
EXECUTOR_FLOOR_PATH_RE = re.compile(
    r"(?<![\w.-])(?:scripts|tests|experiments|ansible|systemd|"
    r"playbooks|deploy)/[\w./-]*"
    r"|\bdocs/(?:ssot|kb|infrastructure|jobs|templates)(?:/[\w./-]*)?"
    r"|[\w.-]+\.(?:py|sh|ya?ml|js|ts)\b", re.I)
# Bare build/implement — code-authoring verbs that need no surface
# proximity to mean repo work in this corpus.
EXECUTOR_FLOOR_STRONG_VERB_RE = re.compile(
    r"\b(?:build\w*|implement\w*)\b", re.I)
# The write family lane_code_intent deliberately omits (report
# authoring is the bounded lane's own output) — for the floor it counts
# ONLY aimed at a code surface via the shared window check, so
# 'write the report' stays off the floor while 'write scripts/x.py'
# doesn't.
EXECUTOR_FLOOR_WRITE_VERB_RE = re.compile(
    r"\b(?:re)?writ\w*\b", re.I)
# A report-noun between the write verb and the code path means the
# write targets the REPORT about the path, not the path itself —
# 'write a report about scripts/x.py' is bounded-lane work.
EXECUTOR_FLOOR_REPORT_NOUN_RE = re.compile(
    r"\b(?:report|summary|digest|write[-\s]?up|recap|assessment|"
    r"postmortem|triage|findings?)\b", re.I)

# Mirror-image guard: an explicitly read-only/probe/report-only spec
# keeps floored executors eligible. Consulted ONLY for weak repo-work
# signals — a spec that says 'Extend scripts/x.py' floors even when a
# method note says 'psql read-only' (the OPS-2658 card did exactly
# that: read-only was a query METHOD, the deliverable was a BUILD).
# The report-authoring alternative keeps 'write a report about
# scripts/x.py' on the bounded lane — producing text IS its job.
EXECUTOR_FLOOR_RO_RE = re.compile(
    r"\b(?:read[-\s]?only|probes?|probing|report[-\s]?only|"
    r"reports?\s+only|verify[-\s]?only)\b"
    r"|\bno[-\s]?(?:code|file|repo)[-\s]?changes?\b"
    r"|\bdo\s+not\s+(?:modify|change|edit|write|touch|commit|push)"
    r"\w*\b"
    r"|\bwithout\s+(?:modifying|changing|editing|committing)\w*\b"
    r"|\b(?:write|draft|produce|generate|compile|summari[sz]\w*|"
    r"recap)\s+(?:a|an|the|up\s+a|up\s+the)\s+[\w-]*\s*"
    r"(?:report|summary|digest|write[-\s]?up|recap|assessment|"
    r"postmortem|triage)\b", re.I)


def _floor_text(card: dict) -> str:
    """Lowercased spec text the floor scans — _spec_text (title+brief+
    spec+note) plus action.prompt, the bounded lane's actual input."""
    return " ".join(str(x) for x in
                    (_spec_text(card),
                     _act(card).get("prompt")) if x).lower()


def repo_work_strength(card: dict) -> str:
    """'' | 'weak' | 'strong' — how clearly the spec asks for repo-code
    work. 'strong' is unambiguous mutation intent (bare build/implement,
    lane_code_intent's vetted verb+surface hits); 'weak' is a repo
    path/surface mention without a change verb — possibly subject
    matter rather than deliverable, so the read-only guard can still
    exempt it."""
    text = _floor_text(card)
    if not text:
        return ""
    if EXECUTOR_FLOOR_STRONG_VERB_RE.search(text):
        return "strong"
    if lane_code_intent(text):
        return "strong"
    # write/create-family verbs count as strong only with a real code
    # path in the window AND no report-noun between them — 'write
    # scripts/x.py' floors even under a read-only marker, 'write a
    # report about scripts/x.py' is bounded-lane work.
    code_paths = [(m.start(), m.end())
                  for m in STAGED_CODE_PATH_RE.finditer(text)
                  if not _path_under_roots(
                      m.group(0).lstrip("/."), STAGED_LANE_ROOTS)]
    for m in EXECUTOR_FLOOR_WRITE_VERB_RE.finditer(text):
        prefix = text[max(0, m.start() - STAGED_CODE_NEG_WINDOW):
                      m.start()]
        clause = re.split(r"[.!?;\n]", prefix)[-1]
        if STAGED_CODE_NEG_TAIL_RE.search(clause):
            continue
        lo = max(0, m.start() - STAGED_CODE_WINDOW)
        hi = min(len(text), m.end() + STAGED_CODE_WINDOW)
        for ps, pe in code_paths:
            if ps < hi and pe > lo and \
                    not EXECUTOR_FLOOR_REPORT_NOUN_RE.search(
                        text[m.end():ps]):
                return "strong"
    if EXECUTOR_FLOOR_PATH_RE.search(text):
        return "weak"
    return ""


def _executor_would_route(card: dict, executor: str) -> bool:
    """Would `executor`'s auto-route admit this card absent the floor?
    Unknown floored executors (future small-local lanes with no route
    fn yet) return True — the floor decides on the spec alone."""
    if executor == "kk_mac_local":
        return bool(_kk_mac_route_impl(card))
    if executor == "claude":
        return bool(_claude_route_impl(card))
    return True


def executor_floor_reason(card: dict, executor: str) -> str:
    """'' when `executor` may take this card's auto-route, else the floor
    reason slug ('repo-code spec'). See the capability-floor block
    above — EXECUTOR_FLOOR_EXCLUDE members lose repo-work specs; the
    read-only/probe/report-only mirror guard keeps bounded text work
    eligible, and the veto only fires on a route the executor would
    otherwise win (a class-miss isn't a floor event)."""
    ex = str(executor or "").strip()
    if ex not in EXECUTOR_FLOOR_EXCLUDE:
        return ""
    if not _executor_would_route(card, ex):
        return ""
    strength = repo_work_strength(card)
    if not strength:
        return ""
    if strength == "weak" and EXECUTOR_FLOOR_RO_RE.search(
            _floor_text(card)):
        return ""
    return "repo-code spec"


def kk_mac_route(card: dict) -> str:
    """Bounded-lane auto-route: the kk_mac_local task class this card
    should pin at queue time, or "" to leave routing alone — '' also
    when the capability floor vetoes a repo-code spec (see
    executor_floor_reason; both board-api's queue classify and
    runner-agent's claim backstop inherit the floor through this fn)."""
    tc = _kk_mac_route_impl(card)
    if tc and executor_floor_reason(card, "kk_mac_local"):
        return ""
    return tc


def claude_route(card: dict) -> str:
    """Bounded-class auto-route to executor=claude: the claude task
    class this card should pin at queue time, or "" to leave routing
    alone — '' also when the capability floor vetoes (off by default:
    claude isn't in EXECUTOR_FLOOR_EXCLUDE, but a configured floor
    applies symmetrically)."""
    tc = _claude_route_impl(card)
    if tc and executor_floor_reason(card, "claude"):
        return ""
    return tc


def agy_route(card: dict) -> str:
    """Bounded-class auto-route to executor=antigravity: reuses the
    same single-repo / verify-cmd / non-deploy / non-cross-repo guards
    as claude_route so bounded code/verify/triage work shifts onto the
    BYOK Antigravity lane when Claude is unavailable or braked."""
    tc = _claude_route_impl(card)
    if tc and executor_floor_reason(card, "antigravity"):
        return ""
    return tc


# --- zero-commit retry re-route (POINT 2 of the same card) -----------
# OPS-1741 retries a zero-commit dispatch on the SAME executor — right
# for a provider flake, a deterministic re-failure for a capability
# mismatch. zero_commit_reroute classifies which: a floored (small)
# executor + repo-touching spec + a trivially-small session (tokens <
# EXECUTOR_FLOOR_TOKEN_CAP or duration < EXECUTOR_FLOOR_SESSION_S) is
# capability_mismatch -> bump one tier via EXECUTOR_TIER_UP before
# re-queue; anything else — including missing evidence — is
# provider_flake and merge-sweep keeps the same executor.
EXECUTOR_TIER_UP = {"kk_mac_local": "devin", "opencode-lite": "devin",
                    "antigravity": "devin"}
EXECUTOR_FLOOR_TOKEN_CAP = 10000
EXECUTOR_FLOOR_SESSION_S = 600.0


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except (TypeError, ValueError):
        return float(default)


def _iso_ts_epoch(s) -> float:
    """ISO-8601 timestamp (meta.json started_at/finished_at) -> epoch;
    0.0 when absent/unparseable."""
    s = str(s or "").strip()
    if not s:
        return 0.0
    try:
        return datetime.fromisoformat(
            s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _comm_ts_epoch(s) -> float:
    """Card comms `at` stamp ('YYYY-MM-DD HH:MM' in CARD_TZ) -> epoch;
    0.0 when absent/unparseable."""
    try:
        return datetime.strptime(str(s or ""), "%Y-%m-%d %H:%M").replace(
            tzinfo=CARD_TZ).timestamp()
    except Exception:
        return 0.0


def session_duration_s(card: dict, probe: dict | None = None) -> float | None:
    """Seconds the card's latest dispatch session ran — None when no
    evidence survives. Sources: meta.started_at -> meta.finished_at
    (devin-dispatch-watch stamps it), the taskdir exit_code mtime the
    probes carry as exit_mtime (the finish moment even before the
    watch stamps), then the card's own comms 'started devin-task-' /
    'finished' stamps (minute resolution)."""
    probe = probe or {}
    meta = probe.get("meta") or {}
    start = _iso_ts_epoch(meta.get("started_at"))
    end = (_iso_ts_epoch(meta.get("finished_at"))
           or float(probe.get("exit_mtime") or 0))
    if start and end and end >= start:
        return end - start
    # comms fallback — the newest 'started devin-task-' launch line
    # brackets the latest attempt; the first 'finished' report after
    # it is the end. Both stamps are minute-resolution ICT.
    start_e = end_e = 0.0
    for m in card.get("comms") or []:
        if not isinstance(m, dict):
            continue
        text = str(m.get("text") or "")
        at = _comm_ts_epoch(m.get("at"))
        if not at:
            continue
        if "started devin-task-" in text:
            start_e, end_e = at, 0.0
        elif re.search(r"\bfinished\b", text) and start_e:
            end_e = at
    if start_e and end_e and end_e >= start_e:
        return end_e - start_e
    return None


_TOKENS_FRAGMENT_RE = re.compile(
    r'"tokens":\{"total":(\d+),"input":\d+,"output":\d+')


def session_tokens_total(card: dict,
                         probe: dict | None = None) -> int | None:
    """Total tokens the latest session consumed — None when no source
    survives. Sources: the taskdir usage.json the probes carry
    (probe.usage — opencode input/output fields or the kk_mac ollama
    prompt_eval_count/eval_count pair, cache fields excluded: re-reads
    aren't generation work), the devin transcript final_metrics the
    probe carries as probe.transcript, the lane-savings token fragment
    prepended to action.result ('{"tokens":{"total":N,...}}'), then
    meta token fields if a runner stamps them."""
    probe = probe or {}
    usage = probe.get("usage") or {}
    total = 0
    found = False
    for k in ("input_tokens", "output_tokens",
              "prompt_eval_count", "eval_count"):
        try:
            v = int(usage.get(k) or 0)
        except (TypeError, ValueError):
            v = 0
        if v:
            total += v
            found = True
    if not found:
        # kk_mac nests its ollama counts under usage.usage
        u2 = usage.get("usage") or {}
        for k in ("prompt_eval_count", "eval_count"):
            try:
                v = int(u2.get(k) or 0)
            except (TypeError, ValueError):
                v = 0
            if v:
                total += v
                found = True
    if found:
        return total
    tr = probe.get("transcript") or {}
    try:
        p = int(tr.get("total_prompt_tokens") or 0)
        c = int(tr.get("total_completion_tokens") or 0)
    except (TypeError, ValueError):
        p = c = 0
    if p or c:
        return p + c
    m = _TOKENS_FRAGMENT_RE.search(str(_act(card).get("result") or ""))
    if m:
        return int(m.group(1))
    meta = probe.get("meta") or {}
    for k in ("tokens_total", "total_tokens", "tokens"):
        try:
            v = int(meta.get(k) or 0)
        except (TypeError, ValueError):
            v = 0
        if v:
            return v
    return None


def zero_commit_reroute(card: dict,
                        probe: dict | None = None) -> dict | None:
    """Retry-time executor re-route for a zero-commit dispatch
    (ops-executor-capability-floor POINT 2). Returns
    {"from","to","cause","reason","tokens","duration_s"} when the empty
    run looks like a capability mismatch — the resolved executor is a
    small/bounded lane (EXECUTOR_FLOOR_EXCLUDE or EXECUTOR_TIER_UP
    member) AND the spec is repo-touching AND the session was
    trivially small (tokens < EXECUTOR_FLOOR_TOKEN_CAP or duration <
    EXECUTOR_FLOOR_SESSION_S, both env-overridable) — else None
    (provider_flake: merge-sweep keeps the same executor). `to` is
    EXECUTOR_TIER_UP[frm] (default 'devin' for floored executors
    without a map entry); 'devin' maps to itself — the caller notes
    'already top tier' rather than changing anything."""
    probe = probe or {}
    meta = probe.get("meta") or {}
    frm = str(meta.get("executor") or card_executor(card) or "").strip()
    if not frm:
        frm = "devin"
    small = frm in EXECUTOR_FLOOR_EXCLUDE or frm in EXECUTOR_TIER_UP
    if not small or frm == "devin":
        return None
    if not repo_work_strength(card):
        return None
    tokens = session_tokens_total(card, probe)
    dur = session_duration_s(card, probe)
    cap = _env_float("EXECUTOR_FLOOR_TOKEN_CAP",
                     EXECUTOR_FLOOR_TOKEN_CAP)
    scap = _env_float("EXECUTOR_FLOOR_SESSION_S",
                      EXECUTOR_FLOOR_SESSION_S)
    tiny = (tokens is not None and tokens < cap) or \
        (dur is not None and dur < scap)
    if not tiny:
        return None
    to = str(EXECUTOR_TIER_UP.get(frm) or "devin")
    return {"from": frm, "to": to,
            "cause": "capability_mismatch",
            "reason": (f"small executor {frm} + repo-code spec + "
                       f"tiny session (tokens={tokens} "
                       f"dur_s={None if dur is None else round(dur)})"),
            "tokens": tokens,
            "duration_s": dur}


def apply_executor_reroute(a: dict, to: str) -> list:
    """Stamp the tier-up executor on a re-queued card's action dict —
    returns the dropped field names for the audit comm. Contract
    fields of the OLD executor must not survive the re-route: a stale
    lane_envelope whose executor disagrees holds the claim as
    'routing conflict' forever (lane_envelope_conflict), task_class
    validates only with kk_mac_local/claude, and an opencode-namespace
    model pin exits 'Unknown model' on the devin path."""
    dropped = []
    frm = str(a.get("executor") or "")
    if frm == to:
        return dropped
    a["executor"] = to
    a.pop("executor_source", None)   # old route's provenance
    tc = str(a.get("task_class") or "")
    pair_ok = ((to == "kk_mac_local" and tc in KK_MAC_TASK_CLASSES)
               or (to == "claude" and tc in CLAUDE_TASK_CLASSES))
    if tc and not pair_ok:
        a.pop("task_class", None)
        dropped.append("task_class")
    env = a.get("lane_envelope")
    if isinstance(env, dict) and \
            str(env.get("executor") or "opencode") != to:
        a.pop("lane_envelope", None)
        dropped.append("lane_envelope")
    if to != "opencode":
        for k in ("agent_profile", "profile"):
            if a.get(k):
                a.pop(k, None)
                dropped.append(k)
    model = str(a.get("model") or "")
    if model and not model_valid_for_executor(model, to):
        a.pop("model", None)
        dropped.append("model")
    return dropped


def repos() -> dict:
    """{name: {"path": Path, "default_branch": str}} — repos.conf wins."""
    table = {k: {"path": Path(v[0]).expanduser(), "default_branch": v[1]}
             for k, v in BUILTIN_REPOS.items()}
    conf = dispatch_dir() / "repos.conf"
    if conf.exists():
        for ln in conf.read_text().splitlines():
            ln = ln.split("#", 1)[0].strip()
            if not ln:
                continue
            parts = ln.split()
            name, path = parts[0], Path(parts[1]).expanduser()
            table[name] = {"path": path,
                           "default_branch": parts[2] if len(parts) > 2
                           else "master"}
    return table


def sh(cmd: list, timeout: int = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
    except Exception as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


def task_meta(task_id: str) -> dict:
    p = dispatch_dir() / "tasks" / task_id / "meta.json"
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def _rev_parse(repo: Path, rev: str) -> str:
    r = sh(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", rev])
    return r.stdout.strip() if r.returncode == 0 else ""


def _repo_root(worktree: Path) -> Path | None:
    """Main checkout root for a linked worktree (the .git common parent)."""
    r = sh(["git", "-C", str(worktree), "rev-parse",
            "--path-format=absolute", "--git-common-dir"])
    if r.returncode != 0 or not r.stdout.strip():
        return None
    return Path(r.stdout.strip()).parent


def _default_branch(repo_root: Path, meta: dict, repo_name: str) -> str:
    """origin/<default> selector: meta -> repos.conf -> origin/HEAD -> probe."""
    if meta.get("default_branch"):
        return meta["default_branch"]
    ent = repos().get(repo_name)
    if ent and ent.get("default_branch"):
        return ent["default_branch"]
    r = sh(["git", "-C", str(repo_root), "symbolic-ref", "--quiet",
            "--short", "refs/remotes/origin/HEAD"])
    if r.returncode == 0 and r.stdout.strip().startswith("origin/"):
        return r.stdout.strip()[len("origin/"):]
    for cand in ("master", "main"):
        if _rev_parse(repo_root, f"refs/remotes/origin/{cand}"):
            return cand
    return ""


def session(card: dict) -> dict:
    """Resolve a card's dispatch session to git refs.

    Returns {task_id, branch, worktree, repo_root, head, default_branch,
    base_ref}; fields are None when unresolvable."""
    a = _act(card)
    tid = a.get("task_id") or ""
    out = {"task_id": tid, "branch": None, "worktree": None,
           "repo_root": None, "head": None, "default_branch": None,
           "base_ref": None, "repo_name": None}
    if a.get("type") != "dispatch" or not tid:
        return out
    meta = task_meta(tid)
    # executor contract fields the launcher stamped into meta.json
    # (devin-dispatch.sh _meta_write / runner-agent start_opencode_lane)
    # — rides the session record so close-out notes and reviewers can
    # see who actually ran the work.
    for k in ("executor", "provider", "model", "profile", "card"):
        out[k] = str(meta.get(k) or "")
    out["repo_name"] = meta.get("repo") or a.get("repo") or ""
    out["branch"] = meta.get("branch") or f"dispatch/{tid}"
    wt = Path(meta.get("worktree") or
              Path.home() / f"CascadeProjects/dispatch-wt-{tid}")
    out["worktree"] = wt if wt.is_dir() else None

    root = _repo_root(wt) if out["worktree"] else None
    if root is None:
        # worktree gone — the session branch may still live in its repo
        ent = repos().get(out["repo_name"] or "")
        roots = [ent["path"]] if ent else [e["path"] for e in repos().values()]
        for cand in roots:
            if Path(cand).is_dir() and _rev_parse(
                    Path(cand), f"refs/heads/{out['branch']}"):
                root = Path(cand)
                break
    out["repo_root"] = root
    if root is None:
        return out

    if out["worktree"]:
        out["head"] = _rev_parse(out["worktree"], "HEAD") or None
    if not out["head"]:
        out["head"] = _rev_parse(root, out["branch"]) or None
    out["default_branch"] = _default_branch(
        root, meta, out["repo_name"] or "") or None
    if out["default_branch"]:
        base = f"origin/{out['default_branch']}"
        if _rev_parse(root, base):
            out["base_ref"] = base
    return out


# --- dispatch session task-id resolution -------------------------------
# board-api-session-delivery-task-id: ONE parser + ONE probe order for
# recovering a card's dispatch session id. merge-sweep.task_id_for,
# render-board._task_id_for and board-api session delivery all resolve
# the same run ids; divergent copies drifted (OPS-1898 prefix-extension
# bug). The 'devin-task-<id>' comms shape covers devin-dispatch tids
# (YYYYMMDD-HHMMSS-slug) and runner-agent lane tids (<card-id>-<epoch>).
TASK_ID_RE = re.compile(
    r"devin-task-((?:[0-9]{8}-[0-9]{6}|[a-z0-9][a-z0-9-]*?[0-9]{9,})"
    r"[a-z0-9-]*)")

# Launch-marker variant: only the 'started devin-task-<id>' comms line
# every lane posts at claim — session DELIVERY wants the running
# session, not merely the newest mention (a comment quoting a foreign
# or dead-attempt tid must not reroute the answer into that taskdir).
STARTED_TASK_ID_RE = re.compile(
    r"started devin-task-((?:[0-9]{8}-[0-9]{6}"
    r"|[a-z0-9][a-z0-9-]*?[0-9]{9,})[a-z0-9-]*)")


def claim_session(card: dict) -> str:
    """card['claim']['session'] read accessor — scalar-tolerant like
    _act: marker cards can carry non-dict claim blocks."""
    c = card.get("claim")
    return str(c.get("session") or "").strip() \
        if isinstance(c, dict) else ""


def comms_task_id(card: dict, launched_only: bool = False) -> str:
    """Newest devin-task-<id> mentioned in card comms, extended to the
    full run id when the newest mention is a comms-truncated prefix of
    it. '' when no comms carry an id. launched_only=True restricts the
    scan to 'started devin-task-<id>' launch lines — the running
    session marker (board-api session delivery); merge-sweep's wider
    any-mention scan stays the default for branch/session resolution.

    finish/sweep comms are text-capped, so the newest mention can be a
    strict prefix of the same run's full id that its 'started
    devin-task-<id>' line recorded (OPS-1898: the sweep probed
    '...nesttoo' forever while '...nesttools-parit' sat merged on
    master). Different attempts differ at the timestamp/epoch and
    never prefix-match — render-board._task_id_for parity."""
    rx = STARTED_TASK_ID_RE if launched_only else TASK_ID_RE
    tids = []
    for m in reversed([m for m in (card.get("comms") or [])
                       if isinstance(m, dict)]):
        hit = rx.search(str(m.get("text") or ""))
        if hit and hit.group(1) not in tids:
            tids.append(hit.group(1))
    if not tids:
        return ""
    best = tids[0]
    for t in tids:
        if len(t) > len(best) and t.startswith(best):
            best = t
    return best


def runner_task_ids(host: str, self_host: str = "") -> dict:
    """card_id -> task_id from a runner's runner-agent state.json —
    local read when `host` is unset or this host, ssh cat otherwise.
    self_host lets callers pass their own HOST constant; the canon
    compare keeps tony_omen/tony-omen pins resolving local. The host
    name is validated before it becomes an ssh argv element (a card's
    runner field is semi-trusted — '-o…' must never parse as an ssh
    option; same guard board-api's delivery door applies)."""
    host = str(host or "").strip()
    if not host or (self_host
                    and canon_host(host) == canon_host(self_host)):
        p = Path.home() / ".local/share/runner-agent/state.json"
        try:
            st = json.loads(p.read_text())
        except Exception:
            return {}
    else:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", host):
            return {}
        r = sh(["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes",
                host, "cat",
                "~/.local/share/runner-agent/state.json"], timeout=20)
        try:
            st = json.loads(r.stdout)
        except Exception:
            return {}
    return {cid: ent.get("tid") for cid, ent in st.items()
            if isinstance(ent, dict) and ent.get("tid")}


def session_task_id(card: dict, runner: str = "", self_host: str = "",
                    accept=None, launched_only: bool = False) -> str:
    """action.task_id -> claim.session -> comms 'devin-task-<id>' line
    -> runner-agent state.json on the runner host — merge-sweep's
    task_id_for order, shared by board-api session delivery
    (board-api-session-delivery-task-id).

    `accept` is an optional per-candidate predicate: board-api passes
    its task-id charset gate so a corrupt action.task_id can't shadow a
    valid claim.session/comms leg. `launched_only` narrows the comms
    leg to 'started devin-task-<id>' launch lines — delivery wants the
    running session, merge-sweep keeps the wider any-mention scan.
    Legs stay lazy — the state.json ssh probe only runs when every
    card-local leg misses."""
    ok = accept or (lambda _t: True)
    a = _act(card)
    tid = str(a.get("task_id") or "").strip()
    if tid and ok(tid):
        return tid
    tid = claim_session(card)
    if tid and ok(tid):
        return tid
    # newest comms first — a retried card's earlier attempt ids are
    # dead; the latest devin-task line is the live session (ADA-0242:
    # the sweep kept probing attempt-1's dirty worktree after
    # attempt-2 landed)
    tid = comms_task_id(card, launched_only=launched_only)
    if tid and ok(tid):
        return tid
    tid = str(runner_task_ids(runner, self_host)
              .get(str(card.get("id") or ""), "") or "").strip()
    return tid if tid and ok(tid) else ""


def merge_state(repo_root: Path, head: str, base_ref: str) -> dict:
    """Ancestry of the session head vs the default-branch ref."""
    base_tip = _rev_parse(repo_root, base_ref)
    if not base_tip:
        return {"checked": False, "error": f"no {base_ref} ref in {repo_root}"}
    r = sh(["git", "-C", str(repo_root), "merge-base", "--is-ancestor",
            head, base_ref])
    if r.returncode == 0:
        # head is an ancestor of base — but so is the tip of an EMPTY
        # session branch (the task died before committing; its head is
        # just an old base commit). Real merged work reaches base through
        # the --no-ff merge's second parent, i.e. it is NOT on base's
        # first-parent chain; an old base commit IS. Flag that so the
        # caller can refuse to stamp "verified" on work that never
        # happened (idc01 hollow-dispatch incident 2026-10-09).
        fp = sh(["git", "-C", str(repo_root), "rev-list", "--first-parent",
                 "--max-count=5000", base_ref])
        on_fp = head in (fp.stdout or "").splitlines()
        return {"checked": True, "ancestor": True, "unmerged": 0,
                "on_first_parent": on_fp, "empty_session": on_fp and head != base_tip}
    if r.returncode != 1:
        return {"checked": False,
                "error": (r.stderr or r.stdout).strip() or "merge-base failed"}
    n = sh(["git", "-C", str(repo_root), "rev-list", "--count",
            f"{base_ref}..{head}"])
    subs = sh(["git", "-C", str(repo_root), "log", "--format=%s",
               "--max-count=3", f"{base_ref}..{head}"])
    return {"checked": True, "ancestor": False,
            "unmerged": int(n.stdout.strip() or 0),
            "subjects": [s for s in subs.stdout.splitlines() if s][:3]}


def dirty_count(worktree: Path) -> int | None:
    """Uncommitted path count; None when the worktree can't be checked."""
    if not worktree or not Path(worktree).is_dir():
        return None
    r = sh(["git", "-C", str(worktree), "status", "--porcelain=v1",
            "--untracked-files=normal"])
    if r.returncode != 0:
        return None
    return sum(1 for ln in r.stdout.splitlines() if ln.strip())


def unit_exit_evidence(task_id: str) -> tuple:
    """(True|False|None, detail) — did devin-task-<task_id> exit 0.

    Evidence precedence (the same order merge-sweep's verified gate
    uses; this is the local side — merge-sweep collects the same
    fields over ssh in REMOTE_SESSION_PROBE):

      1. <task_dir>/exit_code — written by the devin-dispatch wrapper
         for every run incl. followups; survives systemd --collect GC
      2. meta.json result — devin-dispatch-watch's stamp
      3. the unit's ExecMainStatus/Result — ONLY while LoadState is
         'loaded'. A --collect'ed or never-loaded unit reports
         ExecMainStatus=0/Result=success defaults: reading those as
         'ok' is exactly how 2026-10-25/26 'Failed with result
         exit-code' sessions recorded 'finished (ok)'
         (dispatch-empty-closeout-verification-gap)
      4. journal Succeeded/Failed lines — outlive --collect, not
         rotation

    None = no usable record: unproven, NOT a success. Callers must
    never treat it as ok — a session whose exit cannot be proven is a
    human-look case, not a clean finish."""
    if not task_id:
        return None, "no task_id"
    td = dispatch_dir() / "tasks" / task_id
    try:
        ecp = td / "exit_code"
        if ecp.is_file():
            ec = ecp.read_text().strip()
            if ec:
                return (ec == "0"), f"exit_code={ec}"
    except Exception:
        pass
    meta = task_meta(task_id)
    mres = str(meta.get("result") or "").strip()
    if mres and mres != "unknown":
        return (mres == "success"), f"meta.result={mres}"
    unit = str(meta.get("unit") or f"devin-task-{task_id}")
    if not unit.endswith(".service"):
        unit += ".service"
    r = sh(["systemctl", "--user", "show", unit,
            "-p", "ExecMainStatus", "-p", "Result", "-p", "LoadState"],
           timeout=15)
    kv = dict(ln.split("=", 1) for ln in (r.stdout or "").splitlines()
              if "=" in ln)
    if kv.get("LoadState") == "loaded":
        ok = kv.get("Result") == "success" \
            and str(kv.get("ExecMainStatus")) == "0"
        return ok, (f"unit ExecMainStatus={kv.get('ExecMainStatus') or '?'} "
                    f"Result={kv.get('Result') or '?'}")
    # journal covers the base unit AND followups (devin-task-<id>-fuN):
    # --user-unit takes a unit-name glob
    j = sh(["journalctl", "--user-unit", f"devin-task-{task_id}*",
            "--no-pager", "-o", "cat"], timeout=20)
    hits = re.findall(r"Succeeded\.|Failed with result '[a-z-]+'",
                      j.stdout or "")
    if hits:
        jr = ("success" if hits[-1] == "Succeeded."
              else hits[-1].split("'")[1])
        return (jr == "success"), f"journal={jr}"
    return None, "no exit record"


def guard(card: dict) -> dict:
    """review->done gate. {allowed, summary, note} — note is comms-worthy."""
    a = _act(card)
    if a.get("type") != "dispatch" or not a.get("task_id"):
        return {"allowed": True, "summary": "", "note": ""}
    s = session(card)
    tid = s["task_id"]
    if not s.get("head") or not s.get("repo_root"):
        return {"allowed": True, "summary": "",
                "note": f"merge guard: no session branch/worktree for {tid} "
                        f"— nothing to verify"}
    dirty = dirty_count(s["worktree"]) if s["worktree"] else None
    dirty_txt = f"; worktree still dirty: {dirty} uncommitted file(s)" \
        if dirty else ""
    if not s.get("base_ref"):
        return {"allowed": True, "summary": "",
                "note": f"merge guard: no origin default branch resolvable "
                        f"for {tid} — check skipped{dirty_txt}"}
    m = merge_state(s["repo_root"], s["head"], s["base_ref"])
    if not m["checked"]:
        return {"allowed": True, "summary": "",
                "note": f"merge guard: {m['error']} — check skipped{dirty_txt}"}
    if not m["ancestor"]:
        subs = "; ".join(m.get("subjects") or [])
        note = (f"unmerged commits remain on {s['branch']} — "
                f"{m['unmerged']} commit(s) not in {s['base_ref']}"
                f"{': ' + subs if subs else ''}{dirty_txt}")
        try:
            shad = shadow_paths(s["repo_root"], s["base_ref"], s["head"],
                                cwd=s["worktree"] or s["repo_root"])
            if shad:
                note += ("; gitignored-dir shadow path(s): "
                         + ", ".join(shad[:5]))
        except Exception:
            pass
        return {"allowed": False,
                "summary": (f"unmerged commits remain on {s['branch']} "
                            f"({m['unmerged']} not in {s['base_ref']})"),
                "note": note}
    return {"allowed": True,
            "summary": "",
            "note": f"merge guard: {s['branch']} merged into "
                    f"{s['base_ref']}{dirty_txt}"}


# -------------------------------------------------------- claim ordering
#
# Priority-aware drain order for queued cards (card
# dispatch-priority-order). Shared by BOTH claim paths —
# kanban-dispatch's local drain and runner-agent's remote claim — so a
# card's position doesn't depend on which host picks it up:
#
#   1. starvation tier — a card whose queue-entry stamp
#      (action.queued_at, else `updated` for pre-stamp cards) is
#      >= starve_hours old claims ahead of every fresh card regardless
#      of priority (priority is a bias, not a ban; starve_hours <= 0
#      disables)
#   2. priority rank — high > medium > absent/unknown > low (the map
#      render-board.py uses for the board's "next-up" column order)
#   3. `updated` oldest-first
#
# Pure ordering — no preemption and no eligibility relaxation: labels,
# caps, blocked_by, autonomy tier and the load gate still run per card.

PRIORITY_RANK = {"high": 0, "medium": 1, "low": 3}  # absent/unknown -> 2
CARD_TZ = timezone(timedelta(hours=7))  # card `updated` stamps this zone


def card_updated_ts(card: dict) -> float:
    """epoch of card['updated'] ('YYYY-MM-DD[ HH:MM]' in CARD_TZ); 0 when
    absent/unparseable — sorts oldest inside its rank rather than
    sinking forever."""
    s = str(card.get("updated") or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(
                tzinfo=CARD_TZ).timestamp()
        except ValueError:
            pass
    return 0.0


def stamp_queued(action: dict) -> None:
    """action.queued_at = epoch of the transition INTO status=queued.
    claim_sort_key's starvation tier measures queue age from this
    stamp, not card.updated — every defer-note/comms write bumps
    `updated` and used to reset the starvation clock, so
    chronically-deferred cards never reached the starve tier
    (audit 2026-12-15 S5). Every status->queued writer calls this."""
    action["queued_at"] = int(time.time())


def _queued_ts(value) -> float:
    """action.queued_at as epoch seconds; 0 when absent/unparseable."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def claim_sort_key(card: dict, starve_hours: float = 12.0,
                   now_ts: float | None = None) -> tuple:
    """(starved?, priority rank, updated) — smaller claims first. Starve
    age measures action.queued_at (queue-entry epoch) when present,
    falling back to `updated` for cards queued before the stamp
    existed; a card that can't prove its age never takes the
    starvation tier (it still wins its own rank's oldest-first)."""
    upd = card_updated_ts(card)
    a = card.get("action")
    qts = _queued_ts(a.get("queued_at")) if isinstance(a, dict) else 0.0
    age_ts = qts or upd
    starved = (starve_hours > 0 and age_ts > 0 and
               (time.time() if now_ts is None else now_ts) - age_ts
               >= starve_hours * 3600)
    rank = PRIORITY_RANK.get(
        str(card.get("priority") or "").strip().lower(), 2)
    return (0 if starved else 1, rank, upd)


def sort_claimable(cards: list, starve_hours: float = 12.0,
                   now_ts: float | None = None) -> list:
    """Cards in claim-drain order. Stable — equal keys keep input order
    (API order for runner-agent, filename order for kanban-dispatch)."""
    now = time.time() if now_ts is None else now_ts
    return sorted(cards,
                  key=lambda c: claim_sort_key(c, starve_hours, now))


# ------------------------------------------------- fleet claim surface
#
# Card dispatch-claim-eligibility-visibility (OPS-1097): a queued card
# whose labels/pins/repo-push no declared runner can satisfy starves
# invisibly — every host just skips it (the 2026-11-07 ops0790-rollout-*
# cards sat ~3h on labels:[exec] before a manual run). The runner_fleet
# prose in ssot.kanban.yml is the declared claim surface
# ('<host>: ... labels a,b (dispatch+container+script)'). The queue-time
# warning (board-api queue_unclaimable_warn) and the eval-time flags
# (kanban-dispatch _flag_unclaimable, runner-agent note_defer
# kind=unclaimable) share these helpers so a card is judged by the same
# table everywhere. Live per-host truth (push probes, caps, load) stays
# with the runners' /ready verdicts and '<host> defers:' notes — this is
# the *declared* floor: a gap here is fixed by editing the card or the
# fleet, never by waiting.

SERVED_TYPES = {"dispatch", "container", "script"}

# kk-* hosts join the declared fleet (OPS-0220: kk-mac runner provisioned
# and e2e-verified 2026-11-19, but host:kk-mac pins were invisible here and
# produced "pins naming no declared runner" defers fleet-wide).
# con01 joined the declared fleet 2026-11-24; without con\d+ its labels
# and push:chaba capability were invisible to every claim gate (OPS-1406).
_FLEET_HOST_RE = re.compile(
    r"\b(tony-[\w-]+|idc\d+|mn\d+|con\d+|kk-[\w-]+)\s*:")
_FLEET_LABELS_RE = re.compile(
    r"\blabels\s+([A-Za-z0-9_:.\-]+(?:\s*,\s*[A-Za-z0-9_:.\-]+)*)")
_FLEET_TYPES_RE = re.compile(r"\(\s*([a-z_]+(?:\s*\+\s*[a-z_]+)*)")
_FLEET_CACHE: dict = {}


def kanban_ssot_path() -> Path:
    return Path(os.environ.get(
        "KANBAN_SSOT",
        str(Path(os.environ.get(
            "CHABA_REPO",
            str(Path(__file__).resolve().parents[2])))
            / "docs" / "ssot" / "kanban" / "ssot.kanban.yml")))


def _find_key(d, key):
    if isinstance(d, dict):
        for k, v in d.items():
            if k == key:
                return v
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


def fleet_capabilities(ssot: Path | None = None) -> dict:
    """{host: {"labels": set, "types": set}} from the runner_fleet prose —
    the declared claim surface every claimer gates on. mtime-cached; {}
    when the file or section is unreadable — callers must treat unknown
    as 'cannot prove unclaimable', never as 'unclaimable'."""
    path = ssot or kanban_ssot_path()
    try:
        mtime = path.stat().st_mtime
        import yaml  # lazy — runner hosts may lack it; {} = no evidence
        text = str(_find_key(yaml.safe_load(path.read_text()) or {},
                             "runner_fleet") or "")
    except Exception:
        return {}
    if not text:
        return {}
    hit = _FLEET_CACHE.get(str(path))
    if hit and hit[0] == (mtime, text):
        return hit[1]
    fleet: dict = {}
    marks = list(_FLEET_HOST_RE.finditer(text))
    for i, m in enumerate(marks):
        host = m.group(1)
        seg = text[m.end():marks[i + 1].start() if i + 1 < len(marks)
                   else len(text)]
        ent = fleet.setdefault(host, {"labels": set(), "types": set()})
        lm = _FLEET_LABELS_RE.search(seg)
        if lm:
            ent["labels"] |= {x.strip() for x in lm.group(1).split(",")
                              if x.strip()}
        tm = _FLEET_TYPES_RE.search(seg)
        if tm:
            ent["types"] |= ({x.strip() for x in tm.group(1).split("+")
                              if x.strip()} & SERVED_TYPES)
    for ent in fleet.values():
        if not ent["types"]:
            ent["types"] = {"dispatch"}  # every runner serves dispatch
    _FLEET_CACHE[str(path)] = ((mtime, text), fleet)
    return fleet


_CLAIM_DENY_CACHE: dict = {}
_CLAIM_SUSPEND_CACHE: dict = {}


def _host_reason_map(key: str, cache: dict, ssot: Path | None = None) -> dict:
    path = ssot or kanban_ssot_path()
    try:
        mtime = path.stat().st_mtime
        import yaml  # lazy — same constraint as fleet_capabilities
        raw = _find_key(yaml.safe_load(path.read_text()) or {}, key)
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    sig = tuple(sorted((str(k), str(v)) for k, v in raw.items()))
    hit = cache.get(str(path))
    if hit and hit[0] == (mtime, sig):
        return hit[1]
    out = {canon_host(h): str(r) for h, r in raw.items() if str(h).strip()}
    cache[str(path)] = ((mtime, sig), out)
    return out


def claim_denied_hosts(ssot: Path | None = None) -> dict:
    """{canon_host: reason} from execution.concurrency.runner_claim_deny
    in ssot.kanban.yml — hosts whose claims the board refuses outright.

    For runners that can't be fixed remotely (member devices with no
    ssh/deploy path, e.g. kk-mac's stale launchd runner-agent): the
    deny is enforced at the atomic /claim door in board-api do_claim
    and mirrored client-side in runner-agent._claimable so a current
    runner defers with a board-visible note instead of hammering.
    mtime+signature-cached like fleet_capabilities; {} on any
    read/parse failure or a non-dict value — a schema hiccup must
    never wedge the claim fleet."""
    return _host_reason_map("runner_claim_deny", _CLAIM_DENY_CACHE, ssot)


def claim_suspended_hosts(ssot: Path | None = None) -> dict:
    """{canon_host: reason} from execution.concurrency.runner_suspend
    in ssot.kanban.yml — hosts whose runner is intentionally inactive
    (dispatch suspended by policy, not broken). Unlike runner_claim_deny
    nothing is refused at the claim door; the map exists so read
    surfaces (/queue, fleet dock) stop counting the host's stale
    verdicts as live claim capacity. Same caching/fail-soft contract
    as claim_denied_hosts."""
    return _host_reason_map("runner_suspend", _CLAIM_SUSPEND_CACHE, ssot)


def blocker_released(card: dict | None) -> bool:
    """blocked_by release predicate shared by every claim gate —
    kanban-dispatch._blocker_released, runner-agent.blocker_released
    and board-api do_claim all mean the same thing: the blocker
    finished without a failed merge (dependents need its code on
    origin), or a manual blocker was closed (column=done). A blocker
    that resolves to no card releases too (KNB-2104) — callers pass
    None/{} for the missing case."""
    if not card:
        return True
    if card.get("column") == "done":
        return True
    a = _act(card)
    return a.get("status") == "done" and a.get("verified") is not False


def ansible_disposition_gap(card: dict) -> str:
    """OPS-3150 ansible-first gate predicate — delegates to
    card_schema (INFRA_RE + the `ansible:` field live there; single
    source shared by the write-door warnings and every claim gate).
    Fail-open: '' when card_schema can't be imported — a schema bug
    must not brick the claim fleet."""
    try:
        import card_schema as cs
        return cs.ansible_disposition_gap(card)
    except Exception:
        return ""


def unsatisfiable_reasons(card: dict, fleet: dict | None = None,
                          local_host: str = "",
                          push_probe=None) -> list:
    """Deterministic claim gaps for a queued card — [] when the declared
    fleet might still serve it. Labels, host pins and served types are
    the same hard gates in every claimer; push creds count when declared
    (push:<repo> label in the fleet prose) or probed on the local host —
    remote probe results are the runners' /ready verdicts and defer
    notes, not knowable here, so 'unproven' push never flags alone
    unless the card has exactly one eligible runner."""
    a = _act(card)
    typ = str(a.get("type") or "dispatch")
    if typ not in SERVED_TYPES:
        return []                # the type warn / manual lane owns this
    ex = str(a.get("executor") or "").strip()
    if ex and ex not in EXECUTORS:
        return [f"action.executor={ex!r} names no known executor"]
    if ex == "manual" or str(a.get("lane") or "") == "manual":
        return []                # Tony's hands — deliberate, not a gap
    # OPS-3150 ansible-first gate: a queued card whose spec cites live
    # infra must carry an `ansible:` disposition before any runner
    # claims it. Spec evidence, not fleet evidence — it surfaces even
    # with no declared fleet, and joins the reasons list so
    # _flag_unclaimable / /queue wait-reason / runner /ready all say
    # WHY the card waits.
    agap = ansible_disposition_gap(card)
    fleet = fleet_capabilities() if fleet is None else fleet
    if not fleet:
        return [agap] if agap else []
    needs = set(a.get("labels") or [])
    reasons = [agap] if agap else []
    fleet_canon = {canon_host(h): h for h in fleet}
    cands = set(fleet)
    for pin_key in ("host", "target_host", "runner"):
        pin = str(a.get(pin_key) or "").strip()
        if not pin:
            continue
        fh = fleet_canon.get(canon_host(pin))
        if fh is None:
            reasons.append(f"action.{pin_key}={pin} names no declared "
                           "runner")
            cands.clear()
            break
        cands &= {fh}
    pin_host = str(a.get("host") or "").strip()
    pin_th = str(a.get("target_host") or "").strip()
    if pin_host and pin_th and canon_host(pin_host) != canon_host(pin_th):
        reasons.append(f"action.host={pin_host} conflicts "
                       f"target_host={pin_th}")
        cands.clear()
    if not cands:
        return reasons

    def _serves(h: str) -> bool:
        ent = fleet[h]
        return typ in (ent.get("types") or {"dispatch"}) and \
            needs <= (ent.get("labels") or set())

    ok = [h for h in sorted(cands) if _serves(h)]
    if not ok:
        if len(cands) == 1:
            h = next(iter(cands))
            ent = fleet[h]
            bits = []
            miss = sorted(needs - (ent.get("labels") or set()))
            if miss:
                bits.append(f"lacks labels {miss}")
            types = ent.get("types") or {"dispatch"}
            if typ not in types:
                bits.append(f"serves {sorted(types)}, not {typ}")
            reasons.append(f"{h} " + " and ".join(bits))
        else:
            union = sorted(set().union(
                *(fleet[h].get("labels") or set() for h in cands)))
            reasons.append(
                f"labels {sorted(needs)} satisfied by no declared "
                f"runner (fleet advertises {union})")
        return reasons
    if typ == "dispatch" and len(ok) == 1:
        # one eligible runner: its push creds decide the claim. Only
        # the LOCAL host's probe is real evidence here — a remote
        # runner's `git push --dry-run` is its own business (live
        # '<host> defers: push guard' notes already say when it fails),
        # and an absent push:<repo> declaration is unproven, not failed.
        h = ok[0]
        repo = canon_repo(str(a.get("repo") or "chaba"))
        labels = fleet[h].get("labels") or set()
        declared = f"push:{repo}" in labels or \
            f"push:{a.get('repo') or 'chaba'}" in labels
        if not declared and h == local_host and push_probe is not None:
            try:
                if not push_probe(repo):
                    reasons.append(
                        "push guard: `git push --dry-run` fails on the "
                        f"only eligible runner ({h}) — it needs "
                        f"push:{repo} creds or the card needs re-routing")
            except Exception:
                pass                 # probe error = unproven, not failed
    return reasons


# ------------------------------------------------------------- close-out
#
# Dispatch merge step (card dispatch-auto-merge). Pipeline at session end:
#   checkpoint leftover worktree files -> push the session branch to origin
#   (always — a branch left local-only is how work strands) -> merge
#   --no-ff into origin/<default_branch> behind an expected_goals gate.
# Conflict policy follows scripts/git-safe-pull.sh conventions: paths under
# SAFE_PULL_GENERATED_RE (default ^docs/ssot/) resolve upstream-wins — the
# default branch carries the served/generated state; the per-session
# dispatch-outcome*.md scratch resolves session-wins; anything else aborts
# and is reported for a human (not everything merges — that is correct).

GENERATED_RE = re.compile(
    os.environ.get("SAFE_PULL_GENERATED_RE", r"^docs/ssot/"))
SESSION_SCRATCH_RE = re.compile(r"^dispatch-outcome.*\.md$")

# Merge-push race (card dispatch-auto-merge-fetch-retry): kanban-commit
# and merge-sweep move origin/<base> constantly, so a merge that passed
# every gate can still lose the HEAD:<base> push to a non-FF rejection
# (OPS-1803/MEM-1812/OPS-1825, 2026-12-05 — cards sat 'done' with
# unmerged branches until merge-sweep rescued them). close_out retries
# the fetch+merge+push on the fresh tip up to this many total attempts —
# attempt 1 runs the full gate (merge guards + pytest), later attempts
# rebuild via _merge_and_guard only: the test verdict stands and each
# retry's race window shrinks from ~gate-length to ~seconds
# (dispatch-merge-reconcile: re-running the suite per retry is what kept
# losing the non-FF race — OPS-2291 burned all 3 attempts that way).
# A still-rejected push or a non-trivial conflict falls back to the
# leave-for-merge-sweep path with the reason in the card comms.
AUTO_MERGE_PUSH_ATTEMPTS = max(
    1, int(os.environ.get("KANBAN_MERGE_PUSH_ATTEMPTS", "5")))


def checkpoint(worktree: Path, label: str = "") -> dict:
    """Commit uncommitted leftovers in the session worktree as a
    checkpoint commit. {"committed", "files", "sha", "skipped"|"error"}."""
    if not worktree or not Path(worktree).is_dir():
        return {"committed": False, "skipped": "no worktree"}
    dirty = dirty_count(worktree)
    if not dirty:
        return {"committed": False}
    r = sh(["git", "-C", str(worktree), "add", "-A"], timeout=60)
    if r.returncode != 0:
        return {"committed": False, "error":
                f"add: {(r.stderr or r.stdout).strip()[:160]}"}
    msg = (f"dispatch checkpoint: {dirty} leftover file(s) at session end"
           + (f" [{label}]" if label else ""))
    r = sh(["git", "-C", str(worktree), "commit", "-q", "-m", msg],
           timeout=60)
    if r.returncode != 0:
        return {"committed": False, "error":
                f"commit: {(r.stderr or r.stdout).strip()[:160]}"}
    return {"committed": True, "files": dirty,
            "sha": _rev_parse(Path(worktree), "HEAD")}


def push_branch(repo: Path, branch: str) -> dict:
    """Push the session branch to origin. {"pushed": bool, "error"?}."""
    r = sh(["git", "-C", str(repo), "push", "-q", "-u", "origin", branch],
           timeout=90)
    if r.returncode == 0:
        return {"pushed": True}
    return {"pushed": False,
            "error": (r.stderr or r.stdout).strip()[:200]}


# ----------------------------------------------------- push credential
#
# Card runner-push-cred-gap (the 2026-10-14 ADA-0673 incident): a runner
# whose repo creds are fetch-only or scoped to a different repo finishes
# a dispatch, commits the checkpoint, and pushes nothing — the branch
# strands on the remote host while the card still read done+verified.
# The URL shape cannot detect this (macbook's ada-voice clone had a
# git@ remote AND core.sshCommand — the deploy key was chaba-only), so
# the capability is probed for real: `git push --dry-run` exercises the
# auth path without touching a ref.
#
# Two mechanisms share it:
#   * claim guard — runner-agent/kanban-dispatch only claim dispatch
#     cards for repos the host can push (declared `push:<repo>` label
#     fast-path, live probe otherwise; RUNNER_/KANBAN_PUSH_GUARD=0 off)
#   * bundle relay — when a push still fails at close-out, the session
#     head is exported as a `git bundle` (shas preserved, unlike
#     format-patch) and POSTed to board-api /patch-relay; merge-sweep
#     fetches it from $DISPATCH_DIR/patch-inbox like any other head.

PUSH_PROBE_REF = "refs/heads/__runner-push-probe"


def push_probe(repo_name: str) -> dict:
    """{"pushable": bool, "detail"} — dry-run push against this host's
    checkout of repo_name. False also when the checkout is absent —
    such a host can't run the dispatch at all."""
    ent = repos().get(repo_name) or repos().get(canon_repo(repo_name))
    if not ent:
        return {"pushable": False, "detail": f"no repo '{repo_name}'"}
    p = Path(ent["path"])
    if not (p / ".git").exists():
        return {"pushable": False, "detail": f"no checkout at {p}"}
    r = sh(["git", "-C", str(p), "push", "--dry-run", "origin",
            f"HEAD:{PUSH_PROBE_REF}"], timeout=45)
    if r.returncode == 0:
        return {"pushable": True, "detail": "dry-run push ok"}
    return {"pushable": False,
            "detail": (r.stderr or r.stdout).strip()[:200]
            or "push --dry-run failed"}


def branch_on_origin(repo: Path, branch: str, head: str) -> bool:
    """ls-remote truth: origin's refs/heads/<branch> == head."""
    if not branch or not head:
        return False
    r = sh(["git", "-C", str(repo), "ls-remote", "origin",
            f"refs/heads/{branch}"], timeout=45)
    if r.returncode != 0:
        return False
    got = (r.stdout.split() or [""])[0]
    return bool(got) and got == head


def head_on_origin(repo: Path, head: str, base_ref: str,
                   branch: str = "") -> tuple:
    """(bool, how) — is the session head provably on origin? Either an
    ancestor of the fetched origin/<base> ref (work merged/landed), or
    the session branch ref itself resolves to head. 'verified' may only
    be stamped when this holds — a head that lives only on the runner
    is stranded, not delivered (runner-push-cred-gap)."""
    if not head:
        return False, "no head"
    if base_ref and sh(["git", "-C", str(repo), "merge-base",
                        "--is-ancestor", head, base_ref],
                       timeout=30).returncode == 0:
        return True, f"ancestor of {base_ref}"
    if branch_on_origin(repo, branch, head):
        return True, f"origin refs/heads/{branch}"
    return False, f"not in {base_ref or 'origin/<base>'} and " \
                  f"{('refs/heads/' + branch) if branch else 'no branch'} " \
                  "not at head on origin"


RELAY_MAX_BYTES = int(os.environ.get(
    "PATCH_RELAY_MAX_BYTES", str(8 * 1024 * 1024)))


def export_bundle(repo: Path, base_ref: str | None, head: str,
                  ref: str = "",
                  out_dir: Path | None = None) -> dict:
    """git bundle of base_ref..head (whole history when base_ref is
    unresolvable) -> {"path", "bytes", "head"} or {"error"}.
    A bundle preserves commit shas — the receiver fetches it like the
    runner's own remote and every downstream check (ancestry, verify
    gate, GC) works unchanged. `ref` names the positive rev recorded in
    the bundle (HEAD in a session worktree, refs/heads/<branch> when
    only the repo survives) — a bare sha records no ref and git refuses
    the bundle; when nothing resolves to head a transient ref is pinned
    for the duration."""
    if not head:
        return {"error": "no head"}
    repo = Path(repo)
    tmpref = ""
    if not ref or _rev_parse(repo, ref) != head:
        tmpref = f"refs/dispatch-relay/{head[:12]}"
        if sh(["git", "-C", str(repo), "update-ref", tmpref, head],
              timeout=30).returncode != 0:
            return {"error": "cannot pin session head to a ref"}
        ref = tmpref
    try:
        d = out_dir or Path(tempfile.mkdtemp(prefix="dispatch-bundle-"))
        f = d / f"dispatch-{head[:10]}.bundle"
        r = None
        if base_ref and _rev_parse(repo, base_ref):
            r = sh(["git", "-C", str(repo), "bundle", "create", str(f),
                    ref, f"^{base_ref}"], timeout=120)
        if r is None or r.returncode != 0:
            r = sh(["git", "-C", str(repo), "bundle", "create", str(f),
                    ref], timeout=300)
        if r.returncode != 0:
            return {"error": (r.stderr or r.stdout).strip()[:200]}
        size = f.stat().st_size
        if size > RELAY_MAX_BYTES:
            try:
                f.unlink()
            except OSError:
                pass
            return {"error": f"bundle too large ({size}B > "
                             f"{RELAY_MAX_BYTES}B)"}
        return {"path": f, "bytes": size, "head": head}
    finally:
        if tmpref:
            sh(["git", "-C", str(repo), "update-ref", "-d", tmpref],
               timeout=30)


def relay_session(card: dict, s: dict, api_base: str = "") -> dict:
    """Close-out safety net: the push failed, so export the session head
    as a bundle and POST it to board-api /patch-relay — dell-side
    merge-sweep lands it. {relayed, file|bytes|error}."""
    head = s.get("head") or ""
    repo = s.get("repo_root")
    if not repo or not head:
        return {"relayed": False, "error": "no repo/head to relay"}
    # the ref recorded in the bundle: HEAD inside the session worktree,
    # the branch ref when only the repo survives
    wt = s.get("worktree")
    b = export_bundle(Path(wt or repo), s.get("base_ref"), head,
                      ref=("HEAD" if wt else
                           f"refs/heads/{s.get('branch') or ''}"))
    if b.get("error"):
        return {"relayed": False, "error": f"bundle: {b['error']}"}
    tid = s.get("task_id") or ""
    exit_code = None
    try:
        ecp = dispatch_dir() / "tasks" / tid / "exit_code"
        exit_code = ecp.read_text().strip() if ecp.is_file() else None
    except Exception:
        pass
    body = {"id": card.get("id"), "host": os.uname().nodename,
            "repo": s.get("repo_name"), "branch": s.get("branch"),
            "base": s.get("default_branch"), "head": head,
            "task_id": tid, "exit_code": exit_code,
            "bundle": base64.b64encode(b["path"].read_bytes()).decode()}
    try:
        req = urllib.request.Request(
            (api_base or board_api_base()) + "/patch-relay",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=90) as r:
            resp = json.loads(r.read())
    except Exception as e:
        return {"relayed": False,
                "error": f"{type(e).__name__}: {e}"}
    finally:
        try:
            b["path"].unlink()
        except (OSError, KeyError):
            pass
    if resp.get("error"):
        return {"relayed": False, "error": str(resp["error"])[:200]}
    return {"relayed": True, "file": resp.get("file"),
            "bytes": b["bytes"]}


def goals_gate(card: dict, worktree: Path | None) -> dict:
    """expected_goals executor for the merge precondition.

    {"ran", "ok", "results", "bad", "errors"}. A declared-but-unverifiable
    goal set (parse errors, missing executor, gone worktree) blocks the
    merge — the plan gate rejects prose, so a bad goal here means a
    hand-edited card a human should look at."""
    declared = bool(card.get("expected_goals"))
    if goallib is None:
        return {"ran": False, "ok": not declared,
                "errors": ["goals executor unavailable on this host"]
                if declared else []}
    goals, errors = goallib.validate_goals(card)
    if errors:
        return {"ran": False, "ok": False, "errors": errors}
    if not goals:
        return {"ran": False, "ok": True, "results": []}
    if not worktree or not Path(worktree).is_dir():
        return {"ran": False, "ok": False,
                "errors": [f"{len(goals)} goal(s) declared but the "
                           "worktree is gone — cannot verify"]}
    results = goallib.run_goals(goals, worktree)
    bad = [r for r in results if r["ok"] is not True]
    return {"ran": True, "ok": not bad, "results": results,
            "bad": [r["id"] for r in bad]}


def _resolve_side(wt: Path, path: str, side: str) -> bool:
    """checkout --ours/--theirs + stage; `git rm` when the side deleted
    the file."""
    if sh(["git", "-C", str(wt), "checkout", f"--{side}", "--", path],
          timeout=30).returncode == 0:
        return sh(["git", "-C", str(wt), "add", "--", path],
                  timeout=30).returncode == 0
    return sh(["git", "-C", str(wt), "rm", "-qf", "--", path],
              timeout=30).returncode == 0


# ---------------------------------------------------------- test gate
#
# Per-repo fast test gate (card ci-test-gate): after a clean merge in the
# throwaway worktree the repo's test command runs there BEFORE the result
# pushes to origin — a red suite holds the merge exactly like a conflict
# (close_out returns test_failures; kanban-dispatch requeues with
# action.last_failure carrying the failing test names). Fail-open on
# missing pytest (same convention as the merge guard); a suite timeout
# counts as a failure — the alternative is merging a tree the suite can't
# even finish on. KANBAN_TESTGATE=0 disables the gate entirely.
#
# Interpreter resolution (card dispatch-test-gate-venv — the 2026-10-13
# line-multihome incident: ada-voice's suite needs google.genai from its
# .venv, system python3 lacks it, the gate went red 42/42-green-under-
# venv and held a good merge). A command that starts with `python`/
# `python3` gets that token replaced with the resolved interpreter —
# the first candidate that can actually `import pytest`:
#
#   1. REPO_TESTS[repo]["python"] — explicit pin (escape hatch)
#   2. <tree under test>/{.venv,venv}/bin/python[3]
#   3. <canonical checkout>/{.venv,venv}/bin/python[3] — the linked
#      worktree's git-common parent; dispatch worktrees carry no .venv
#      of their own, this is where ada-voice's lives
#   4. <repos.conf path>/{.venv,venv}/bin/python[3]
#   5. uv run --with pytest (when ambient python3 lacks pytest but a uv
#      binary exists — mn01-class runners; see _uv_pytest_prefix)
#   6. "" — command keeps system python3
#
# The probe is `import pytest`, not mere existence: chaba's venv/ has
# no pytest and must NOT win over a pytest-capable system python, else
# the gate silently fail-opens there. Non-python commands (make, npm)
# are left untouched.
DEFAULT_TEST_CMD = "python3 -m pytest tests -x -q"
DEFAULT_TEST_TIMEOUT = 240
# A suite timeout is infra flake, not a test verdict — the 240s smoke
# set times out on a loaded merge host even for doc-only diffs
# (OPS-0200/ADA-0201/KNB-0212 held merges, card
# board-api-queue-write-verify-lost-race-f85f2f). The gate retries a
# timed-out run once before reporting; a second timeout is reported
# with timeout:true so callers can tell flake from a red suite.
TEST_TIMEOUT_RETRIES = int(
    os.environ.get("KANBAN_TESTGATE_TIMEOUT_RETRIES", "1"))
# The configured timeout is a budget for an UNLOADED host — the same
# suite takes proportionally longer under load (the 240s 'suite
# timeout' holds on idc03 at load 6-8 on 4 cores were budget
# exhaustion, not red tests — card merge-test-gate-timeout). The gate
# scales the budget by loadavg(1m)/ncpu, clamped to
# [timeout, min(timeout*KANBAN_TESTGATE_LOAD_MAX,
# KANBAN_TESTGATE_TIMEOUT_MAX)]: a host at 2x oversubscription
# gets double the wall clock, a runaway load can't stall a merge
# forever. Budgets under a minute are probe/fixture scale (the gate
# tests pin timeout=1) and pass through unscaled.
GATE_LOAD_MAX = float(os.environ.get("KANBAN_TESTGATE_LOAD_MAX", "3"))
GATE_TIMEOUT_MAX = int(
    os.environ.get("KANBAN_TESTGATE_TIMEOUT_MAX", "600"))
VENV_DIRS = (".venv", "venv")  # checkout venv conventions in use


def gate_timeout_s(cfg_timeout) -> int:
    """Effective suite budget on THIS host — configured timeout scaled
    by current load (loadavg1/ncpu), clamped; see GATE_LOAD_MAX."""
    base = int(cfg_timeout or 0)
    if base < 60:
        return base
    try:
        factor = os.getloadavg()[0] / max(os.cpu_count() or 1, 1)
    except (AttributeError, OSError):
        return base
    factor = max(1.0, min(factor, GATE_LOAD_MAX))
    return min(int(base * factor), GATE_TIMEOUT_MAX)


REPO_TESTS = {
    # chaba's full suite (~3k tests, ~1h) can never fit the merge
    # gate, so every dispatch merge held on "suite timeout" (OPS-0127,
    # first victim ncm-jev-p0 2026-11-13). The gate runs a merge-critical
    # core instead — the files covering the merge path itself: dispatch
    # close-out (incl. the gate's own timeout/retry/baseline tests),
    # merge-sweep, worktree GC, push guard, claim order, the repo
    # registry the gate resolves against, board-api mutations (the
    # comms/request write door merges report through), ssot refs.
    #
    # 2026-12-14 prune (card merge-test-gate-timeout, option b+c): the
    # set accreted to 21 files / 539 tests / ~175s on idc02 (load ~3)
    # — at idc03's load 6-8 on 4 cores that is over the 240s budget,
    # so merges held on 'suite timeout' flake. Runtime was concentrated
    # in four files (close_out 60s, queue_time_classify 41s — one
    # 40s do_action probe, merge_sweep 36s, stalled_claim_lifecycle
    # 19s); the other 17 cost ~16s combined. The core keeps the merge
    # path; queue/claim-lifecycle, lane-envelope, answer-sweep, wiki,
    # conformance and spec-enrich coverage moved to the scheduled
    # full-suite runner (chaba-pytest-suite, nightly on tony-omen —
    # ssot.jobs.yml). Excluded as too slow for ANY merge gate:
    #   test_kanban_dispatch_rails.py (~300s), test_queue_starvation.py
    #   (~370s), test_executor_contract.py (>300s) — real
    #   network/subprocess probes; full suite needs the scheduled runner.
    "chaba": {"command": "python3 -m pytest "
              "tests/board/test_dispatch_close_out.py "
              "tests/board/test_merge_sweep.py "
              "tests/board/test_executor_capability_floor.py "
              "tests/board/test_dispatch_repos_registry.py "
              "tests/board/test_claim_order.py "
              "tests/board/test_claim_cycle_races.py "
              "tests/board/test_runner_push_guard.py "
              "tests/board/test_worktree_gc.py "
              "tests/board/test_board_api_mutations.py "
              "tests/test_ssot_validate_refs.py "
              "-x -q",
              "timeout": 240,
              # uv fallback deps — the smoke set's only third-party
              # imports are pytest + yaml
              "uv_with": ["pytest", "pyyaml"]},
    "ada-voice": {"command": "python3 -m pytest tests -k 'not slow' -x -q",
               "timeout": 300},
    # Unlisted repos get the default command — but only when the merged
    # tree actually carries a tests/ dir (run_test_gate skips otherwise),
    # so "others: none" holds in practice. {"command": None} opts a repo
    # out explicitly; {"python": <path>} pins the interpreter.
}

# pytest failure names: `FAILED tests/x.py::test_y - ...` (-r summary) or
# the `____ test_y ____` traceback headers a plain -x -q run prints.
_FAILED_SUMMARY_RE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+)", re.M)
_FAILED_HEADER_RE = re.compile(r"^_{3,}\s+(.+?)\s+_{3,}\s*$", re.M)


def test_gate_config(repo_name: str) -> dict:
    """Resolved {command, timeout, python?} for a repo's merge test gate;
    {} when the repo is opted out (command: None)."""
    ent = REPO_TESTS.get(repo_name or "")
    if ent is None:
        ent = {"command": DEFAULT_TEST_CMD,
               "timeout": DEFAULT_TEST_TIMEOUT}
    if not ent.get("command"):
        return {}
    cfg = {"command": ent["command"],
           "timeout": int(ent.get("timeout") or DEFAULT_TEST_TIMEOUT)}
    if ent.get("python"):
        cfg["python"] = ent["python"]
    return cfg


# Served-checkout venvs — last-resort interpreter sources for repos
# whose dispatch checkout carries no pytest-capable venv. Mirrors
# merge-sweep.SERVED's built-in default (the writer/mirror tree merges
# land in): on idc03 the exec checkout ~/CascadeProjects/chaba has no
# .venv and system python3 lacks pytest AND uv is absent, while the
# served tree's .venv has both — without this leg every chaba gate
# there resolves unrunnable and holds the merge (OPS-1191 fail-closed)
# even though a capable interpreter sits one directory over. A missing
# dir or pytest-less venv simply never qualifies; merge-sweep's
# MERGE_SWEEP_TARGETS overrides live in its own unit env and are not
# visible here, so only the built-in default is mirrored.
SERVED_VENV_CHECKOUTS = {"chaba": "~/CascadeProjects/chaba-tony-dell"}


def _venv_python_candidates(wt: Path, repo_name: str):
    """Checkout venv pythons that could own the repo's test deps,
    best-first: the tree under test, the canonical checkout (a linked
    worktree's git-common parent — dispatch worktrees have no .venv of
    their own), then the repos.conf-declared path, then the repo's
    served checkout (SERVED_VENV_CHECKOUTS — runner hosts whose exec
    checkout has no venv, e.g. idc03)."""
    dirs: list[Path] = []
    for d in (wt, _repo_root(Path(wt)),
              (repos().get(repo_name or "") or {}).get("path")):
        if d:
            d = Path(d)
            if d not in dirs:
                dirs.append(d)
    served = SERVED_VENV_CHECKOUTS.get(repo_name or "")
    if served:
        d = Path(served).expanduser()
        if d not in dirs:
            dirs.append(d)
    for d in dirs:
        for vd in VENV_DIRS:
            for bn in ("python", "python3"):
                p = d / vd / "bin" / bn
                if p.is_file() and os.access(p, os.X_OK):
                    yield p


def _has_pytest(py: Path) -> bool:
    return sh([str(py), "-c", "import pytest"],
              timeout=20).returncode == 0


def gate_python(wt: Path, repo_name: str, cfg: dict) -> str:
    """Interpreter for a `python3 -m pytest` test command; "" keeps the
    system python3 already in the command. An explicit REPO_TESTS
    "python" pin wins when it exists; otherwise the first checkout venv
    whose python can import pytest."""
    pin = cfg.get("python")
    if pin:
        p = Path(pin).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    for p in _venv_python_candidates(wt, repo_name):
        if _has_pytest(p):
            return str(p)
    return ""


_PY_LEAD_RE = re.compile(r"^\s*python[\d.]*(?=\s)")  # python, python3, python3.11
_TEST_PATH_RE = re.compile(r"(^|/)tests?/|test_[\w.-]*\.py$")


def _uv_bin() -> str:
    """uv binary for the gate's interpreter fallback; "" when absent."""
    return shutil.which("uv") or ""


def _uv_pytest_prefix(repo_name: str) -> str:
    """`uv run ... python` argv-lead for a pytest gate on a host with no
    pytest-capable interpreter — "" when uv itself is missing.

    mn01-class runners: system python3 has no pytest and no checkout
    venv does either, but uv is on PATH — every mn01 dispatch merge was
    held 'pytest unavailable — no test evidence' (38 holds
    2026-12-01→10) until merge-sweep rescued it minutes later. uv run
    --with supplies an ephemeral env; --no-project keeps it from
    syncing the repo's own project env; deps come from
    REPO_TESTS[repo]["uv_with"] (default pytest+pyyaml — the smoke
    gate's only third-party imports)."""
    uv = _uv_bin()
    if not uv:
        return ""
    ent = REPO_TESTS.get(repo_name or "") or {}
    deps = ent.get("uv_with") or ["pytest", "pyyaml"]
    return " ".join([shlex.quote(uv), "run", "--quiet", "--no-project"]
                    + [f"--with={d}" for d in deps] + ["python"])


def _needs_uv_gate(cmd: str, py: str) -> bool:
    """True when the resolved gate still leads with bare python3, no
    venv/pin interpreter qualified, and ambient python3 can't import
    pytest — the uv fallback's exact niche. A pytest-capable system
    python keeps the plain command; a missing uv leaves the
    fail-closed unrunnable path untouched."""
    return (not py and bool(_PY_LEAD_RE.match(cmd))
            and not _has_pytest(Path("python3")))


def _uv_gate_cmd(cmd: str, repo_name: str) -> str:
    """Rewrite a python-led gate command onto the uv runner; "" when no
    uv prefix applies (non-python command or uv absent)."""
    prefix = _uv_pytest_prefix(repo_name)
    lead = _PY_LEAD_RE.match(cmd)
    if not prefix or not lead:
        return ""
    return f"{prefix}{cmd[lead.end():]}"


def _prune_missing_test_paths(cmd: str, wt: Path) -> str:
    """Drop pytest path args that don't exist in the merged tree.

    Repo gates may name explicit test files (chaba's merge-smoke set);
    fixture/minimal repos and future file moves must not turn a missing
    path into a pytest usage error. When every named path is missing the
    command falls back to `tests` — the same collect-everything semantics
    a bare `pytest tests` gate always had."""
    parts = shlex.split(cmd)

    def _is_test_path(p: str) -> bool:
        return not p.startswith("-") and bool(_TEST_PATH_RE.search(p))

    test_paths = [p for p in parts if _is_test_path(p)]
    if not test_paths:
        return cmd
    kept = [p for p in parts
            if not _is_test_path(p) or (wt / p).exists()]
    if len(kept) == len(parts) - len(test_paths):
        # every named test path was missing — fall back to the tests dir
        kept.append("tests")
    return " ".join(shlex.quote(p) for p in kept)


def _resolve_gate_cmd(cmd: str, wt: Path, repo_name: str,
                      cfg: dict) -> tuple:
    """Swap the command's leading python token for the resolved
    interpreter. (resolved_cmd, python) — python is "" when the command
    isn't python-led or no venv qualified."""
    if not _PY_LEAD_RE.match(cmd):
        return cmd, ""
    py = gate_python(wt, repo_name, cfg)
    if not py:
        return cmd, ""
    return _PY_LEAD_RE.sub(shlex.quote(py), cmd, count=1), py


def run_test_gate(wt: Path, repo_name: str) -> dict:
    """Run the repo's fast test step inside the merged worktree.

    {ran, ok, failed?, skipped?, command?, elapsed?, error?,
     unrunnable?} — ok=False for red tests, suite timeout, or an
    unrunnable gate. Missing pytest is FAIL-CLOSED (OPS-1191): a merge
    with no test evidence is held, never landed as "verified". A tree
    without tests/ still skips (nothing to run)."""
    if os.environ.get("KANBAN_TESTGATE", "1") == "0":
        return {"ran": False, "ok": True, "skipped": "KANBAN_TESTGATE=0"}
    cfg = test_gate_config(repo_name)
    cmd = cfg.get("command")
    if not cmd or not wt or not Path(wt).is_dir():
        return {"ran": False, "ok": True, "skipped": "no test config"}
    if not (Path(wt) / "tests").is_dir():
        return {"ran": False, "ok": True,
                "skipped": "no tests/ dir in merged tree"}
    cmd, py = _resolve_gate_cmd(cmd, wt, repo_name, cfg)
    if _needs_uv_gate(cmd, py):
        uvc = _uv_gate_cmd(cmd, repo_name)
        if uvc:
            cmd, py = uvc, "uv"
    cmd = _prune_missing_test_paths(cmd, wt)
    interp = py or ("python3" if _PY_LEAD_RE.match(cmd) else None)
    timeout = gate_timeout_s(cfg["timeout"])
    t0 = time.time()
    attempts = 0
    while True:
        attempts += 1
        try:
            r = subprocess.run(["bash", "-c", cmd], cwd=str(wt),
                               capture_output=True, text=True,
                               timeout=timeout)
            break
        except subprocess.TimeoutExpired:
            if attempts > TEST_TIMEOUT_RETRIES:
                return {"ran": True, "ok": False, "command": cmd,
                        "python": interp,
                        "failed": [f"suite timeout ({timeout}s)"],
                        "error": f"test gate timed out after {timeout}s",
                        "timeout": True, "attempts": attempts}
            print(f"test gate attempt {attempts}/{TEST_TIMEOUT_RETRIES + 1} "
                  f"timed out after {timeout}s — retrying "
                  f"({repo_name or '?'} merge gate)", file=sys.stderr)
            time.sleep(2)
    out = f"{r.stdout or ''}\n{r.stderr or ''}"
    if r.returncode != 0 and re.search(
            r"No module named .?pytest|command not found", out):
        # OPS-1191: "test gate skipped: pytest unavailable — fail-open"
        # let tony-macbook merges land with ZERO test evidence. Hold the
        # merge instead. Runners advertise a `pytest` claim label so a
        # testable card can be routed to a host that can actually run it;
        # a repo .venv with pytest is preferred by _resolve_gate_cmd.
        return {"ran": False, "ok": False, "command": cmd, "python": interp,
                "unrunnable": True,
                "failed": ["pytest unavailable — no test evidence"],
                "error": "test gate unrunnable: pytest unavailable "
                         "(fail-closed; use a pytest-capable runner or "
                         "repo .venv)"}
    if r.returncode == 5:
        return {"ran": False, "ok": True, "command": cmd, "python": interp,
                "skipped": "no tests collected"}
    if r.returncode == 0:
        res = {"ran": True, "ok": True, "command": cmd, "python": interp,
               "elapsed": round(time.time() - t0, 1)}
        if attempts > 1:
            res["attempts"] = attempts   # recovered after a timeout
        return res
    failed = _FAILED_SUMMARY_RE.findall(out) or _FAILED_HEADER_RE.findall(out)
    tail = [ln for ln in out.splitlines() if ln.strip()][-2:]
    res = {"ran": True, "ok": False, "command": cmd, "python": interp,
           "failed": failed[:8] or tail or ["pytest exited nonzero"]}
    if attempts > 1:
        res["attempts"] = attempts
    return res


def _gate_failfast_strip(cmd: str) -> str:
    """The gate command without -x/--exitfast so a red suite enumerates
    EVERY failure, not just the first. -rf is appended when the command
    carries no -r summary flag — without it pytest may not print the
    FAILED nodeid lines the parser reads."""
    parts = [p for p in shlex.split(cmd)
             if p not in ("-x", "--exitfirst")]
    if not any(re.fullmatch(r"-r[A-Za-z]*", p) for p in parts):
        parts.append("-rf")
    return " ".join(shlex.quote(p) for p in parts)


def _gate_failures(wt: Path, repo_name: str) -> tuple:
    """Complete failing-nodeid set under the repo's gate command
    (failfast stripped). (set, meta) — set() only when the run actually
    proved emptiness (suite green); None when it can't prove anything
    (timeout, pytest missing, infra) and the caller must keep the hold.
    """
    cfg = test_gate_config(repo_name)
    cmd = cfg.get("command")
    if not cmd:
        return None, {"skipped": "no test config"}
    if not _PY_LEAD_RE.match(cmd):
        # enumeration is pytest-shaped — a make/npm/custom gate gets no
        # baseline compare; the branch result stands
        return None, {"command": cmd, "skipped": "non-pytest gate"}
    cmd, py = _resolve_gate_cmd(cmd, wt, repo_name, cfg)
    if _needs_uv_gate(cmd, py):
        uvc = _uv_gate_cmd(cmd, repo_name)
        if uvc:
            cmd, py = uvc, "uv"
    cmd = _prune_missing_test_paths(cmd, wt)
    cmd = _gate_failfast_strip(cmd)
    try:
        r = subprocess.run(["bash", "-c", cmd], cwd=str(wt),
                           capture_output=True, text=True,
                           timeout=gate_timeout_s(cfg["timeout"]))
    except subprocess.TimeoutExpired:
        return None, {"command": cmd,
                      "error": f"enumeration timed out after "
                               f"{gate_timeout_s(cfg['timeout'])}s"}
    out = f"{r.stdout or ''}\n{r.stderr or ''}"
    if r.returncode != 0 and re.search(
            r"No module named .?pytest|command not found", out):
        return None, {"command": cmd, "skipped": "pytest unavailable"}
    return set(_FAILED_SUMMARY_RE.findall(out)), {
        "command": cmd, "python": py or "python3", "rc": r.returncode}


def _baseline_failures(base_wt: Path, repo_name: str,
                       nodeids: list) -> "set | None":
    """Which of the branch's failing `nodeids` also fail on the
    baseline tree — the same focused failures run against base. A
    nodeid pytest can't collect there (new test file, renamed case) is
    absent from the result and therefore counts as NEW. None = can't
    prove (timeout / pytest missing) — the hold must stand."""
    if not nodeids:
        return set()
    cfg = test_gate_config(repo_name)
    if not cfg.get("command") or \
            not _PY_LEAD_RE.match(cfg["command"]):
        return None
    _, py = _resolve_gate_cmd(cfg["command"], base_wt, repo_name, cfg)
    lead = shlex.quote(py) if py else "python3"
    if not py and _PY_LEAD_RE.match(cfg["command"]) \
            and not _has_pytest(Path("python3")):
        up = _uv_pytest_prefix(repo_name)
        if up:
            lead = up
    # nodeids run ONE PER pytest call: a single missing pathspec (a
    # branch-only test file) makes pytest exit 4 and run nothing,
    # which would misclassify every pre-existing failure as new.
    failed = set()
    deadline = time.time() + gate_timeout_s(cfg["timeout"])
    for nodeid in nodeids[:48]:      # beyond this the suite is red
        if time.time() > deadline:   # enough that no compare is safe
            return None
        cmd = (f"{lead} -m pytest -q -rf --tb=no "
               f"{shlex.quote(nodeid)}")
        try:
            r = subprocess.run(["bash", "-c", cmd], cwd=str(base_wt),
                               capture_output=True, text=True,
                               timeout=120)
        except subprocess.TimeoutExpired:
            return None
        out = f"{r.stdout or ''}\n{r.stderr or ''}"
        if r.returncode != 0 and re.search(
                r"No module named .?pytest|command not found", out):
            return None
        if nodeid in _FAILED_SUMMARY_RE.findall(out):
            failed.add(nodeid)
    return failed


def baseline_aware_test_gate(wt: Path, repo_name: str, base_ref: str) -> dict:
    """Do not blame a change for failures already present on base —
    and never let a pre-existing failure hide a new one.

    The -x gate reports only the FIRST failure, so a red branch run is
    re-enumerated without failfast (a new failure sorting after a
    pre-existing one would otherwise ride in unseen — the 2026-10-26
    OpenCode README-marker incident class). The same focused nodeids
    then run on a detached baseline worktree: failures identical to
    base are classified pre-existing; anything absent on base still
    holds the merge. Any comparison step that can't prove its set
    leaves the hold in place — suppression needs evidence, not doubt.
    """
    branch = run_test_gate(wt, repo_name)
    if branch.get("ok") or not branch.get("ran") or not base_ref:
        return branch
    if branch.get("timeout"):
        # a suite that can't finish can't enumerate a failure set
        # either — the baseline compare would just burn another full
        # timeout and return None anyway
        return branch
    enum, meta = _gate_failures(wt, repo_name)
    if not enum:
        return branch
    root = _repo_root(Path(wt))
    if root is None:
        return branch
    base_wt = Path(tempfile.mkdtemp(prefix="dispatch-baseline-"))
    try:
        r = sh(["git", "-C", str(root), "worktree", "add", "--detach",
                str(base_wt), base_ref], timeout=120)
        if r.returncode:
            return branch
        base_failed = _baseline_failures(base_wt, repo_name,
                                         sorted(enum))
    finally:
        sh(["git", "-C", str(root), "worktree", "remove", "--force",
            str(base_wt)], timeout=60)
        if base_wt.exists():
            # remove refused or the dir never registered — rmtree is
            # the guaranteed cleanup (card
            # merge-sweep-leaks-tmp-workdirs-85-stale-2a503f: leaked
            # temp worktrees filled idc03 /tmp to 100%)
            try:
                shutil.rmtree(base_wt, ignore_errors=True)
            except Exception:
                pass
        sh(["git", "-C", str(root), "worktree", "prune"], timeout=30)
    if base_failed is None:
        return branch
    new = sorted(enum - base_failed)
    out = dict(branch)
    out.update(command=meta.get("command") or branch.get("command"),
               baseline_failed=sorted(enum & base_failed))
    if new:
        out["failed"] = new[:8]
        out["error"] = (f"{len(new)} new failure(s) vs base "
                        f"({len(enum & base_failed)} pre-existing)")
    else:
        out.update(ok=True,
                   skipped="pre-existing baseline test failure")
    return out


# ---------------------------------------------------------- shadow guard
#
# Pre-merge guard (card dispatch-gitignore-shadow-guard — the 2026-10-10
# .venv incident: a worktree `.venv` SYMLINK rode a merge into main while
# .gitignore only carried `.venv/`, a dir-only pattern that never matches
# a file/symlink of that name; deploy-ada.sh then replaced the production
# venv with a dangling link). Paths `head` adds vs `base` are flagged when:
#
#   (a) the entry is a symlink (mode 120000) — every added symlink gets a
#       human look; they routinely point outside the repo, or
#   (b) `git check-ignore --no-index` would ignore a DIR of the same name
#       (the matched pattern ends in `/`) while the blob itself is
#       trackable — i.e. the name is reserved for an ignored directory
#       and a checked-in file now sits where the runtime recreates it.
#
# check-ignore runs in `cwd`, the checkout whose ignore rules apply —
# the merged worktree on merge paths (the union .gitignore governs the
# result), the session worktree for pre-merge notes. Fail-open: any
# plumbing error yields [] rather than a phantom block.

def shadow_paths(repo: Path, base: str, head: str,
                 cwd: Path | None = None) -> list:
    """Annotated shadow-path list for `head`'s net additions vs `base`."""
    r = sh(["git", "-C", str(repo), "diff", "--raw", "-r",
            "--no-renames", "--diff-filter=A", "-z", base, head],
           timeout=60)
    if r.returncode != 0 or not r.stdout:
        return []
    # -z raw records: ":<srcmode> <dstmode> <sha> <sha> <status>\0<path>\0"
    fields = r.stdout.split("\0")
    entries = []  # (path, dstmode)
    i = 0
    while i + 1 < len(fields):
        meta, path = fields[i], fields[i + 1]
        i += 2
        parts = meta.lstrip(":").split()
        if len(parts) < 5:
            continue
        entries.append((path, parts[1]))
    if not entries:
        return []
    out = [f"{p} (symlink)" for p, m in entries if m == "120000"]
    # check-ignore is only needed for blobs/gitlinks — a `P/` probe on a
    # symlink is FATAL ("pathspec is beyond a symbolic link") and would
    # kill the whole --stdin batch.
    rest = [(p, m) for p, m in entries if m != "120000"]
    if not rest:
        return out
    probe = "".join(f"{p}\n{p}/\n" for p, _ in rest)
    try:
        r = subprocess.run(
            ["git", "-C", str(cwd or repo), "check-ignore",
             "-v", "-n", "--no-index", "--stdin"],
            input=probe, capture_output=True, text=True, timeout=60)
        lines = (r.stdout or "").splitlines()
    except Exception:
        lines = []
    for idx, (path, mode) in enumerate(rest):
        fprobe = lines[2 * idx] if 2 * idx < len(lines) else "::"
        dprobe = lines[2 * idx + 1] if 2 * idx + 1 < len(lines) else "::"
        # verbose match shape: "<source>:<linenum>:<pattern>\t<path>";
        # "::\t<path>" for non-matches (-n keeps output aligned 1:1).
        pat = ""
        if not dprobe.startswith("::") and "\t" in dprobe:
            seg = dprobe.split("\t", 1)[0].split(":", 2)
            pat = seg[2] if len(seg) == 3 else ""
        if pat.endswith("/") and fprobe.startswith("::"):
            out.append(f"{path} (file shadows ignored dir "
                       f"— pattern '{pat}')")
    return out


def _merge_in(wt: Path, ref: str) -> tuple:
    """merge --no-ff ref inside wt -> (ok, unresolved_conflict_paths, err).

    Generated paths resolve --ours (default branch = served state, the
    safe-pull upstream-wins convention); dispatch-outcome*.md resolves
    --theirs (session scratch). Kanban cards never reach the conflict
    loop when the card-union merge driver is bound (incident 2026-10-23,
    card kanban-commit-reconcile-rebase-deadlocks-4d95a9): they union-
    merge inline via merge_cards, so a session's card writes and the
    live board's writes both survive. Any other conflict aborts. A merge
    that fails without conflicted paths (e.g. missing git identity)
    surfaces as err, not an empty conflict list."""
    cmd = ["git", "-C", str(wt)]
    driver = wt / "scripts/board/merge-card-yaml.py"
    if driver.exists():
        cmd += ["-c",
                f"merge.card-union.driver=python3 {driver} %O %A %B"]
    r = sh(cmd + ["merge", "--no-ff", "--no-edit", ref], timeout=90)
    if r.returncode == 0:
        return True, [], ""
    conflicted = sh(["git", "-C", str(wt), "diff", "--name-only",
                     "--diff-filter=U"]).stdout.split()
    if not conflicted:
        # merge died before conflict stage (missing ident, bad ref, ...)
        err = (r.stderr or r.stdout).strip()[:200] or "merge failed"
        sh(["git", "-C", str(wt), "merge", "--abort"], timeout=30)
        return False, [], err
    unresolved = []
    for p in conflicted:
        if SESSION_SCRATCH_RE.match(p):
            _resolve_side(wt, p, "theirs")
        elif GENERATED_RE.search(p):
            _resolve_side(wt, p, "ours")
        else:
            unresolved.append(p)
    if unresolved:
        sh(["git", "-C", str(wt), "merge", "--abort"], timeout=30)
        return False, unresolved, ""
    if sh(["git", "-C", str(wt), "commit", "--no-edit"],
          timeout=30).returncode == 0:
        return True, [], ""
    sh(["git", "-C", str(wt), "merge", "--abort"], timeout=30)
    return False, [], "commit after conflict resolution failed"


# Docs-only allowlist for the test-gate timeout override (card
# board-api-queue-write-verify-lost-race-f85f2f): a diff touching only
# docs/, stacks/, or *.md files cannot change pytest outcomes, so a
# suite TIMEOUT on it is infra flake — merge anyway, flagged. Assertion
# failures still hold regardless of paths.
DOCS_ONLY_PATH_RE = re.compile(r"^(?:docs/|stacks/)|\.md$")


def _docs_only_paths(wt: Path, base: str) -> bool:
    """True when every path the merge adds vs `base` is docs/, stacks/,
    or *.md. Conservative: an unreadable diff or an empty path list is
    NOT docs-only."""
    r = sh(["git", "-C", str(wt), "diff", "--name-only", base, "HEAD"],
           timeout=30)
    if r.returncode != 0:
        return False
    paths = [p for p in (r.stdout or "").splitlines() if p.strip()]
    return bool(paths) and all(
        DOCS_ONLY_PATH_RE.search(p) for p in paths)


PIN_MANIFEST = "scripts/devin/runner-tooling.manifest.json"
PIN_CONTRACT_TEST = ("python3 -m unittest discover -s tests/board "
                     "-p test_runner_tooling_contract.py")


def pin_contract_gate(wt: Path, base: str) -> dict:
    """OPS-1326: run the tooling-pin contract test when this merge touched
    a pinned source or the manifest; hold the merge on failure.

    The 2026-11-24 ops-1036 conflict resolution took sources from one
    parent and pins from the other — it merged cleanly and the fast test
    gate does not carry tests/board, so all six hosts drifted before CI
    noticed. This gate is path-conditional (no cost on unrelated merges)
    and fail-closed: an unreadable manifest or a missing test holds the
    merge rather than silently passing.

    {ran, ok, paths?, command?, failed?, error?, skipped?}.
    Opt out with KANBAN_PIN_GATE=0 (mirrors CHABA_PRECOMMIT_PINS)."""
    if os.environ.get("KANBAN_PIN_GATE", "1") == "0":
        return {"ran": False, "ok": True, "skipped": "KANBAN_PIN_GATE=0"}
    manifest_path = Path(wt) / PIN_MANIFEST
    if not manifest_path.exists():
        # Repos without a tooling manifest (test fixtures, other repos)
        # have nothing to gate — but a merge that DELETES a previously
        # declared manifest must not slip past the check.
        had = sh(["git", "-C", str(wt), "cat-file", "-e",
                  f"{base}:{PIN_MANIFEST}"])
        if had.returncode == 0:
            return {"ran": True, "ok": False,
                    "error": f"{PIN_MANIFEST} deleted by merge — "
                             "pin gate cannot verify"}
        return {"ran": False, "ok": True,
                "skipped": "no tooling manifest in tree"}
    try:
        doc = json.loads(manifest_path.read_text())
        tools = doc.get("tools") if isinstance(doc, dict) else None
        sources = {val.get("source") for val in (tools or {}).values()
                   if isinstance(val, dict) and val.get("source")}
    except Exception as exc:
        return {"ran": True, "ok": False,
                "error": f"cannot read {PIN_MANIFEST}: {exc}"}
    r = sh(["git", "-C", str(wt), "diff", "--name-only", base, "HEAD"])
    if r.returncode != 0:
        return {"ran": True, "ok": False,
                "error": (r.stderr or r.stdout).strip()[:160] or "git diff failed"}
    changed = {path for path in (r.stdout or "").splitlines() if path.strip()}
    touched = sorted(changed & (sources | {PIN_MANIFEST}))
    if not touched:
        return {"ran": False, "ok": True, "skipped": "no pinned paths"}
    proc = subprocess.run(["bash", "-c", PIN_CONTRACT_TEST], cwd=str(wt),
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        out = f"{proc.stdout or ''}\n{proc.stderr or ''}"
        failed = _FAILED_SUMMARY_RE.findall(out) or [f"exit {proc.returncode}"]
        return {"ran": True, "ok": False, "paths": touched,
                "command": PIN_CONTRACT_TEST, "failed": failed[:10]}
    return {"ran": True, "ok": True, "paths": touched,
            "command": PIN_CONTRACT_TEST}


def _merge_and_guard(mwt: Path, mref: str, base: str) -> tuple:
    """_merge_in + shadow guard + pin contract gate (NO pytest) ->
    (ok, conflicts, err, shadows, pins).

    This is the cheap half of _merge_and_gate — merge-sweep's push
    retries and close_out's non-FF retries rebuild the merge on a fresh
    base without re-running the minute-scale test suite whose window is
    what keeps losing the race (OPS-2291/dispatch-merge-reconcile: 3
    straight non-FF rejections, each after a full gate). pins is the
    pin_contract_gate() result ({} when the merge never reached it)."""
    ok, conflicts, merr = _merge_in(mwt, mref)
    if not ok:
        return False, conflicts, merr, [], {}
    shadows = shadow_paths(mwt, base, "HEAD")
    if shadows:
        return False, [], "", shadows, {}
    pins = pin_contract_gate(mwt, base)
    if not pins.get("ok"):
        detail = "; ".join(pins.get("failed") or [])
        detail = detail or pins.get("error") or "contract test failed"
        return False, [], (f"runner-tooling pin contract gate blocked: "
                           f"{detail}"), [], pins
    return True, [], "", [], pins


def _merge_and_gate(mwt: Path, mref: str, repo_name: str,
                    base: str) -> tuple:
    """_merge_and_guard + the post-merge test gate ->
    (ok, conflicts, err, tests, shadows).

    tests is the run_test_gate() result ({} when the merge never got
    that far); shadows is the shadow_paths() flag list ([] likewise).
    ok=False means do NOT push the merged tree."""
    ok, conflicts, err, shadows, pins = _merge_and_guard(mwt, mref, base)
    if not ok:
        # pins rides the tests slot on a pin-gate failure (it carries
        # ran/ok/failed detail) — same shape the pre-split code returned
        tests = pins if pins and not pins.get("ok") else {}
        return False, conflicts, err, tests, shadows
    tests = baseline_aware_test_gate(mwt, repo_name, base)
    if not tests.get("ok") and tests.get("timeout") \
            and _docs_only_paths(mwt, base):
        # suite-timeout flake on a docs-only diff — land it flagged
        # (gate: timeout-override) instead of holding for a human
        tests = dict(tests, ok=True, timeout_override=True)
    if not tests.get("ok"):
        return False, [], "", tests, []
    return True, [], "", tests, []


# ------------------------------------------------------- lesson bank
#
# cross-repo-lesson-harvest: lesson_primer's outcome-doc corpus was a
# chaba-checkout glob — dispatch-outcome-*.md written inside ada-voice /
# sunsynk-card / mddb-fork worktrees never reached it. close_out is the
# one place every dispatch passes with task_id + worktree both in scope
# (runner-agent runs it on the runner before reporting finish;
# kanban-dispatch runs it for local claims), so this is where the
# `lessons:` list gets banked: each line goes through the board-api
# /memory write door (card migrate-agent-lane-mddb-writes-to-board,
# SEC-2236 — devin-lesson-bank is door:required in
# ssot.mddb-write-door.yml) as lesson/<task_id>/<n> (kind=lesson) and
# the primer reads the corpus back over /v1/search. Upsert-by-key
# dedupes re-runs. Best-effort, same posture as the old direct mddb
# write: a bank write must NEVER block or fail the merge — every error
# is a stderr warn riding the result as lesson_bank.error.
# LESSON_BANK=0 disables.
#
# The lesson corpus lives in its OWN collection (devin-lesson-bank),
# NOT ada-ha-bank-devin-handoff: sharing it let the corpus flood the
# handoff bank to ~252k docs (2026-12-07) and keep growing, which made
# every full-collection /v1/search (render-handoff-inbox, embed-lane)
# a multi-minute bolt scan that starved mddb search slots and timed out
# ada_memory_search (card ada-memory-search-mddb-timeout, 2026-12-09).

LESSON_BANK = os.environ.get(
    "LESSON_BANK_COLLECTION", "devin-lesson-bank")


def _outcome_lesson_lines(text: str) -> list:
    """`lessons:` list items out of a dispatch-outcome doc — the parse
    lesson_primer._outcome_candidates applies (kept local: this module
    is imported by runners where the primer may not exist)."""
    lines = text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if not re.match(r"^\s*lessons:\s*$", ln):
            continue
        for item in lines[i + 1:]:
            m = re.match(r"^\s*-\s+(.+)$", item)
            if not m:
                break
            line = m.group(1).strip()
            if line:
                out.append(line)
    return out


# spec_coverage status vocabulary (card dispatch-closeout-spec-coverage-
# gate): the outcome doc declares each spec item done|partial|not-done.
# Anything not in the done-set counts as uncovered — an unknown or
# missing status fails toward holding the card, never toward closing.
_COV_DONE = {"done", "complete", "completed", "finished", "yes",
             "true", "ok", "delivered"}
_COV_PARTIAL = {"partial", "wip", "in-progress", "in_progress",
                "started"}


def _cov_status(raw) -> str:
    s = str(raw or "").strip().lower().replace("_", "-")
    if s in _COV_DONE:
        return "done"
    if s in _COV_PARTIAL:
        return "partial"
    return "not-done"


def outcome_spec_coverage(text: str) -> dict | None:
    """Parse the `spec_coverage:` block of a dispatch-outcome doc.

    Contract (TASK_RAILS): the doc carries a YAML block

        spec_coverage:
          - item: "<spec requirement>"
            status: done|partial|not-done
            note: "<evidence / why not>"

    before the trailing `lessons:` list. The markdown-heading variant

        ## spec_coverage

        - item: "<spec requirement>"
          status: done|partial|not-done

    is accepted too — ~90 outcome docs on master use it (the heading
    line itself parses as a YAML comment, so the following '- ' items
    load as the same list). For a heading-started block the section
    ends at the next heading of the SAME OR HIGHER level (## spec_coverage
    is not ended by a ### subsection — those lines are YAML comments);
    for the bare-key form any markdown heading still ends the block.
    Returns {"items": [{item,status,note}], "uncovered": [item,...]}
    or None when the doc declares no coverage (missing/empty/malformed
    block — callers decide whether an undeclared spec needs coverage).
    String list items get a last-':' status split so `- "equity funnel:
    not-done"` degrades gracefully; items with no recognizable status
    count as not-done."""
    if not text:
        return None
    lines = text.splitlines()
    start = -1
    cov_level = 6  # bare-key form: any markdown heading ends the block
    # Pass 1 — the contract form `spec_coverage:` (a doc may also carry a
    # narrative '## Spec coverage' section; the key block wins).
    for i, ln in enumerate(lines):
        if re.match(r"^\s*spec[_ -]?coverage\s*:\s*(?:#.*)?$",
                    ln, re.I):
            start = i
            break
    # Pass 2 — the markdown-heading variant '## spec_coverage' (~90 docs
    # on master): the heading line parses as a YAML comment, so the '- '
    # items below it load as the same list.
    if start < 0:
        for i, ln in enumerate(lines):
            m = re.match(
                r"^\s*(#{1,6})\s*spec[_ -]?coverage\s*:?\s*(?:#.*)?$",
                ln, re.I)
            if m:
                start = i
                cov_level = len(m.group(1))
                break
    if start < 0:
        return None
    block = []
    for ln in lines[start:]:
        if block and re.match(r"^\s*```", ln):
            break
        # a new top-level key (lessons:) or a markdown heading ends the
        # block; '- ' items and indented lines continue it
        if block and re.match(r"^[A-Za-z_][\w.-]*\s*:", ln):
            break
        hm = re.match(r"^(#{1,6})\s", ln)
        if block and hm and len(hm.group(1)) <= cov_level:
            break
        block.append(ln)
    try:
        import yaml as _yaml
        data = _yaml.safe_load("\n".join(block)) or {}
    except Exception:
        return None
    raw = data.get("spec_coverage") if isinstance(data, dict) else None
    if raw is None and isinstance(data, list):
        # doc fragment started mid-block — treat the list itself as items
        raw = data
    if not isinstance(raw, list) or not raw:
        return None
    items = []
    for ent in raw:
        if isinstance(ent, dict):
            item = str(ent.get("item") or ent.get("spec")
                       or ent.get("name") or "").strip()
            status = _cov_status(ent.get("status"))
            note = str(ent.get("note") or ent.get("evidence") or "")
        elif isinstance(ent, str):
            item, _, st = ent.rpartition(":")
            item, st = item.strip(), st.strip()
            if not st or not item:
                item, st = ent.strip(), ""
            status = _cov_status(st)
            note = ""
        else:
            continue
        if item:
            items.append({"item": item[:300], "status": status,
                          "note": note[:300]})
    if not items:
        return None
    return {"items": items,
            "uncovered": [i["item"] for i in items
                          if i["status"] != "done"]}


def _session_outcome_texts(s: dict) -> list:
    """dispatch-outcome*.md content belonging to THIS session only —
    untracked files in a live worktree plus names the session's own
    commits added vs the base ref (three-dot diff, so merge-ins from
    master don't count). Master carries ~1k committed outcome docs;
    the old worktree-wide glob harvested ALL of them under every tid
    (~1.5k bank docs per close-out — the 2026-12-07
    ada-ha-bank-devin-handoff flood: 235k lesson/ docs, ~99%
    re-banked duplicates)."""
    wt = s.get("worktree")
    repo_root = s.get("repo_root")
    branch = s.get("branch")
    default = s.get("default_branch") or "master"
    names: set = set()
    root = None
    rev = "HEAD"

    def _is_ancestor(r: Path, a: str, b: str) -> bool:
        return sh(["git", "-C", str(r), "merge-base", "--is-ancestor",
                   a, b], timeout=20).returncode == 0

    def _merge_delta_names(r: Path, ref_rev: str, base: str) -> set:
        """Outcome-doc names a landed session added — recovered from
        the merge commit that carried ref_rev into base. Once the
        branch tip IS the merge-base the three-dot diff is empty, so
        a re-run close_out (or a GC'd-worktree fallback) found nothing
        and re-banked zero lessons (test_lessons_banked_at_close_out,
        red on master 2026-12-10)."""
        lg = sh(["git", "-C", str(r), "log", "--merges", "-n", "50",
                 "--format=%H %P", base], timeout=30)
        if lg.returncode != 0:
            return set()
        for ln in (lg.stdout or "").splitlines():
            parts = ln.split()
            if len(parts) < 3:
                continue
            m, first, others = parts[0], parts[1], parts[2:]
            # carried = reachable from a non-first parent but NOT from
            # the first — an already-on-master commit (empty-session
            # head, old base) is an ancestor of BOTH and would
            # misattribute every merge's outcome docs to this session
            if _is_ancestor(r, ref_rev, first):
                continue
            if not any(_is_ancestor(r, ref_rev, p) for p in others):
                continue
            d = sh(["git", "-C", str(r), "diff", "--name-only",
                    "--diff-filter=ACMR", f"{m}^1", m, "--",
                    "dispatch-outcome*.md"], timeout=30)
            if d.returncode == 0:
                return set((d.stdout or "").split())
        return set()

    def _diff_names(r: Path, ref_rev: str) -> set:
        names: set = set()
        for base in (f"origin/{default}", default):
            d = sh(["git", "-C", str(r), "diff", "--name-only",
                    "--diff-filter=ACMR", f"{base}...{ref_rev}", "--",
                    "dispatch-outcome*.md"], timeout=30)
            if d.returncode != 0:
                continue
            got = set((d.stdout or "").split())
            if got:
                return got
            names |= _merge_delta_names(r, ref_rev, base)
        return names

    via_show = False
    if wt:
        root = Path(wt)
        st = sh(["git", "-C", str(root), "status", "--porcelain",
                 "--", "dispatch-outcome*.md"], timeout=30)
        for ln in (st.stdout or "").splitlines():
            if ln.startswith("?? "):
                names.add(ln[3:].strip().strip('"'))
        names |= _diff_names(root, "HEAD")
    if not names and repo_root and branch:
        # worktree gone (or yielded nothing) — outcome docs ride the
        # session branch; read them off the ref.
        root = Path(repo_root)
        rev = branch
        via_show = True
        names = _diff_names(root, rev)
    if root is None:
        return []
    out = []
    for name in sorted(names):
        try:
            if not via_show:
                out.append((root / name).read_text(errors="replace"))
            else:
                rr = sh(["git", "-C", str(root), "show",
                         f"{rev}:{name}"], timeout=30)
                if rr.returncode == 0:
                    out.append(rr.stdout or "")
        except Exception:
            continue
    return out


def bank_outcome_lessons(card: dict, s: dict) -> dict:
    """Bank the session outcome doc's `lessons:` lines into the
    devin-lesson-bank collection via the board-api /memory write door —
    one doc per line keyed lesson/<task_id>/<n>, so re-runs upsert
    instead of duplicating.

    Result: {ran, docs, error?}. Never raises, never blocks: the bank
    write is advisory like mddb_job — close-out goes on without it."""
    if os.environ.get("LESSON_BANK", "1") == "0":
        return {"ran": False}
    tid = str(s.get("task_id") or "")
    if not tid:
        return {"ran": False}
    try:
        texts = _session_outcome_texts(s)
        lines = []
        for t in texts:
            lines += _outcome_lesson_lines(t)
        # guard rail: a malformed lessons: block (or several session
        # outcome docs) must not turn one close-out into hundreds of
        # bank writes — the primer only reads the newest ~500 anyway.
        lines = lines[:50]
        if not lines:
            return {"ran": True, "docs": 0}
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        repo = str(s.get("repo_name") or
                   (_act(card)).get("repo") or "")
        cid = str(card.get("id") or "")
        if memory_door is None:
            return {"ran": True, "docs": 0,
                    "error": "memory_door lib unavailable"}
        posted = 0
        for n, line in enumerate(lines):
            meta = {"kind": ["lesson"], "job_id": [tid], "ts": [now],
                    "source": ["dispatch-outcome"],
                    "written_by": ["dispatch-close-out"]}
            if repo:
                meta["repo"] = [repo]
            if cid:
                meta["card"] = [cid]
            try:
                memory_door.put(
                    collection=LESSON_BANK, key=f"lesson/{tid}/{n}",
                    content_md=line[:500], meta=meta,
                    tool="dispatch-close-out", frm="chaba", timeout=10)
                posted += 1
            except Exception as e:
                print(f"warn: lesson bank write failed "
                      f"(lesson/{tid}/{n}): {e}", file=sys.stderr)
                return {"ran": True, "docs": posted,
                        "error": str(e)[:160]}
        return {"ran": True, "docs": posted}
    except Exception as e:
        print(f"warn: lesson bank harvest failed: {e}", file=sys.stderr)
        return {"ran": True, "docs": 0, "error": str(e)[:160]}


def _landed_result(out: dict, m: dict, branch: str,
                   base_ref: str) -> dict:
    """close_out verdict for a head already on origin/<base>.

    A head that reached base through a merge's non-first parent is
    delivered work -> merged+noop. A head still on base's first-parent
    chain is the tip itself or an old base commit — zero commits ahead
    of merge-base, i.e. the session produced nothing; that is NOT
    merged work (returning merged=True here stamped verified on empty
    dispatches and auto-closed them —
    dispatch-empty-closeout-verification-gap, 2026-10-25/26: 'Failed
    with result exit-code' + head == master base still auto-closed).
    Only a head that entered base through a merge's second parent
    counts as landed work."""
    if m.get("on_first_parent"):
        out.update(noop=True, empty_session=True,
                   skipped="session produced no commits")
    else:
        out.update(merged=True, noop=True,
                   note=f"{branch or '?'} already in {base_ref}")
    return out


def _gc_landed_verdict(s: dict) -> tuple:
    """(verdict, base_ref) — did a ref-GC'd session's work reach
    origin/<base>? Returns 'merged' | 'unlanded' | 'unknown'.

    merge-sweep can land the branch and collect worktree+branch before
    close-out runs (kanban-selftest-71c594 run 9, 2026-12-05: exit=0,
    'no session repo … close will block until merged', yet the merge
    was already on origin/master). session() then resolves no
    repo_root, so the durable landed signals that survive ref GC are
    checked instead: the per-session outcome doc on base, or a base
    commit whose message names the task id (every merge path embeds
    the branch name, which contains the tid).

    'unlanded' requires the unit's exit_code == 0 — a clean exit with
    no landed evidence means the work is genuinely gone. A missing
    exit_code (killed unit, non-devin executor) stays 'unknown' so the
    caller keeps the old benign skip rather than crying wolf."""
    tid = s.get("task_id") or ""
    if not tid:
        return "unknown", None
    meta = task_meta(tid)
    repo_name = s.get("repo_name") or str(meta.get("repo") or "")
    ent = repos().get(canon_repo(repo_name))
    cands = [ent["path"]] if ent else [e["path"] for e in repos().values()]
    default = (s.get("default_branch") or meta.get("default_branch")
               or (ent or {}).get("default_branch") or "master")
    doc = f"dispatch-outcome-{tid}.md"
    branch = s.get("branch") or f"dispatch/{tid}"
    saw_base = None
    for cand in cands:
        root = Path(cand)
        if not root.is_dir():
            continue
        base_ref = f"origin/{default}"
        # freshen — merge-sweep lands on origin and the local
        # remote-tracking ref can lag the repo-sync cadence
        f = sh(["git", "-C", str(root), "fetch", "-q", "origin", default],
               timeout=45)
        if f.returncode != 0 or not _rev_parse(root, base_ref):
            continue
        saw_base = base_ref
        if _rev_parse(root, f"{base_ref}:{doc}"):
            return "merged", base_ref
        # merge commits embed the branch name ("Merge branch
        # 'dispatch/<tid>'") — grep the full branch, never the bare
        # tid: a short/absent tid like 'gone' substring-matches
        # unrelated history
        r = sh(["git", "-C", str(root), "log", "-1", "--format=%H",
                f"--grep={branch}", base_ref], timeout=30)
        if r.returncode == 0 and r.stdout.strip():
            return "merged", base_ref
    if saw_base is None:
        return "unknown", None
    try:
        exited_zero = (dispatch_dir() / "tasks" / tid / "exit_code") \
            .read_text().strip() == "0"
    except Exception:
        exited_zero = False
    return ("unlanded" if exited_zero else "unknown"), saw_base


def _post_merge_failure_state(repo: Path, s: dict, base: str,
                              base_ref: str) -> dict:
    """Re-prove where the session's work stands AFTER a merge/push
    failure, judged on a freshly fetched base — the OPS-2438 fix
    (card merge-sweep-check-ancestry-before-declar-e9c2ee): merge-sweep
    or a sibling close-out can land the branch while this merge was in
    flight — after which the local branch ref may be GC'd mid-merge
    ('merge: dispatch/<tid> - not something we can merge' on work
    already on master, which nearly caused a duplicate re-dispatch).

    Every rev that can carry the session's work is checked — recorded
    head, local branch, freshly-fetched origin branch — plus the
    per-session outcome doc on base (the durable landed signal
    _gc_landed_verdict uses once refs are gone). Returns
    {"landed": <merge_state dict>, "sha": str} when a rev is an
    ancestor of base, {"doc_landed": True} when only the outcome doc
    proves it, else {"landed": None, "unmerged": int|None} — the
    commit count still outside base (the genuinely stranded signal a
    merge-failure comm must name honestly)."""
    sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
       timeout=45)
    branch = str(s.get("branch") or "")
    if branch:
        sh(["git", "-C", str(repo), "fetch", "-q", "origin",
            f"+refs/heads/{branch}:refs/remotes/origin/{branch}"],
           timeout=45)
    seen, revs = set(), []
    for rev in (s.get("head"), branch,
                f"refs/heads/{branch}" if branch else "",
                f"refs/remotes/origin/{branch}" if branch else ""):
        if not rev:
            continue
        sha = _rev_parse(repo, rev)
        if sha and sha not in seen:
            seen.add(sha)
            revs.append(sha)
    unmerged = None
    for sha in revs:
        m = merge_state(repo, sha, base_ref)
        if not m.get("checked"):
            continue
        if m.get("ancestor"):
            return {"landed": m, "sha": sha, "unmerged": 0}
        if unmerged is None:
            unmerged = m.get("unmerged")
    if unmerged is not None:
        # commits provably outside base — stranded beats any doc
        # evidence (a cherry-picked outcome doc can't cover a branch
        # tip that never landed)
        return {"landed": None, "unmerged": unmerged}
    tid = str(s.get("task_id") or "")
    if tid and _rev_parse(repo, f"{base_ref}:dispatch-outcome-{tid}.md"):
        return {"doc_landed": True}
    return {"landed": None, "unmerged": unmerged}


def close_out(card: dict) -> dict:
    """Dispatch close-out merge step. Consumed by close_out_notes().

    Result keys: merged, noop (silent skip — no commits produced),
    checkpoint, pushed/push_error, gate, conflicts, shadows (pre-push
    gitignored-dir shadow guard), merged_sha,
    tests/test_failures (post-merge test gate), skipped|error, note,
    session, executor/provider/model/profile (from task meta),
    lesson_bank (best-effort mddb harvest of the outcome doc's
    lessons: lines — advisory, never gates the merge)."""
    out: dict = {"merged": False}
    s = session(card)
    out["session"] = s
    for k in ("executor", "provider", "model", "profile"):
        if s.get(k):
            out[k] = s[k]
    if not s.get("task_id") and not s.get("branch"):
        out.update(noop=True, skipped="not a dispatch session")
        return out
    # Bank the outcome doc's lessons: lines while the worktree is still
    # reachable — repo-agnostic corpus, best-effort, never gates.
    out["lesson_bank"] = bank_outcome_lessons(card, s)
    if not s.get("repo_root"):
        # refs may be GC'd because merge-sweep already landed the work —
        # check origin/<base> evidence before declaring it unmerged
        verdict, vbase = _gc_landed_verdict(s)
        if verdict == "merged":
            out.update(merged=True, noop=True,
                       note=f"session refs GC'd — landed work already on "
                            f"{vbase}")
        elif verdict == "unlanded":
            out.update(skipped="session refs gone (worktree+branch) and "
                                f"no merge/outcome-doc evidence on {vbase}"
                                " — exited 0 but work may be unmerged")
        else:
            out.update(skipped=f"no session repo for {s['task_id'] or '?'}")
        return out
    # 1. checkpoint — enforce the session-end commit sessions half-do
    wt = s["worktree"]
    cp = checkpoint(wt, s["task_id"])
    out["checkpoint"] = cp
    if cp.get("committed"):
        s["head"] = _rev_parse(wt, "HEAD") or s["head"]
    if not s.get("base_ref"):
        out.update(skipped="no origin default branch")
        return out
    repo, branch, base = s["repo_root"], s["branch"], s["default_branch"]
    # Freshen origin/<base> and check for an already-landed head BEFORE
    # the push/relay/merge steps: merge-sweep on the board host can land
    # this head while close-out is still running (lesson banking alone
    # can take minutes). Judging ancestry on the stale remote-tracking
    # ref then sends the merge step into a re-merge whose post-gate push
    # loses the non-FF race — 'auto-merge not done: push rejected' noise
    # on work already on origin, plus push/relay failures against a
    # worktree merge-sweep already GC'd (kanban-selftest-71c594,
    # 2026-12-04). An already-landed head needs no branch push either.
    if s.get("head") and base:
        sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
           timeout=45)
        m = merge_state(repo, s["head"], s["base_ref"])
        if m.get("checked") and m.get("ancestor"):
            return _landed_result(out, m, branch, s["base_ref"])
    # 2. push the branch always — strand-proof even if the merge bails.
    #    When the host can't push (fetch-only clone, wrong-repo deploy
    #    key — card runner-push-cred-gap) relay the head as a bundle so
    #    merge-sweep on the board host can land it anyway.
    if s.get("head"):
        pr = push_branch(wt or repo, branch)
        out["pushed"] = pr.get("pushed")
        if pr.get("error"):
            # push_error (not 'error') so the merge step's own errors
            # don't mask the branch push failure — and so the comms
            # note below actually fires
            out["push_error"] = pr["error"]
        if not out.get("pushed") and \
                os.environ.get("KANBAN_PATCH_RELAY", "1") != "0":
            out["relay"] = relay_session(card, s)
    # 3. nothing produced → silent no-op
    if not s.get("head"):
        out.update(noop=True, skipped="no session head")
        return out
    m = merge_state(repo, s["head"], s["base_ref"])
    if not m["checked"]:
        out.update(skipped=m["error"])
        return out
    if m["ancestor"]:
        return _landed_result(out, m, branch, s["base_ref"])
    # 4. expected_goals gate (merge precondition)
    gate = goals_gate(card, wt)
    out["gate"] = gate
    if not gate["ok"]:
        return out
    # 5. merge into origin/<default> in a throwaway detached worktree,
    #    then the fast test gate runs on the merged tree before it pushes.
    #    kanban-commit/merge-sweep move origin/<base> constantly — a push
    #    rejected non-FF resyncs to the new tip (fetch + reset --hard +
    #    rebuild the merge, same _merge_in conflict policy so the
    #    card-union driver still applies) and retries up to
    #    AUTO_MERGE_PUSH_ATTEMPTS total tries. A still-rejected push or a
    #    non-trivial conflict falls back to the leave-for-merge-sweep
    #    path with the reason in card comms (dispatch-auto-merge-
    #    fetch-retry; OPS-1803/MEM-1812/OPS-1825, 2026-12-05).
    sh(["git", "-C", str(repo), "fetch", "-q", "origin", base], timeout=45)
    mwt = Path(tempfile.mkdtemp(prefix="dispatch-merge-"))

    def _gate_fail(conflicts, merr, tests, shadows) -> None:
        """Map a failed _merge_and_gate into out's reason keys."""
        if shadows:
            out["shadows"] = shadows
        elif merr:
            out["error"] = f"merge: {merr}"
        elif tests and not tests.get("ok"):
            out["test_failures"] = tests.get("failed") or ["?"]
        else:
            out["conflicts"] = conflicts

    def _failure_recheck() -> dict | None:
        """Ancestry re-check after a merge/push failure (OPS-2438):
        returns the landed close_out result when the work provably
        reached origin/<base> mid-flight — 'already merged (ancestor
        check)' instead of a false merge-failure comm — else None with
        out['stranded'] set to the commit count still outside base."""
        post = _post_merge_failure_state(repo, s, base, s["base_ref"])
        if post.get("doc_landed"):
            for k in ("error", "conflicts", "test_failures", "shadows",
                      "tests", "merge_attempts"):
                out.pop(k, None)
            out.update(merged=True, noop=True, already_merged=True,
                       note=f"{branch or '?'} already in {s['base_ref']} "
                            "(ancestor check — outcome doc on base)")
            return out
        if post.get("landed") is None:
            if post.get("unmerged"):
                out["stranded"] = post["unmerged"]
                out["stranded_base"] = base
            return None
        for k in ("error", "conflicts", "test_failures", "shadows",
                  "tests", "merge_attempts"):
            out.pop(k, None)
        res = _landed_result(out, post["landed"], branch, s["base_ref"])
        if res.get("merged"):
            res["already_merged"] = True
            res["note"] = (f"{branch or '?'} already in {s['base_ref']} "
                           "(ancestor check after merge failure)")
        return res

    try:
        r = sh(["git", "-C", str(repo), "worktree", "add", "--detach",
                str(mwt), s["base_ref"]], timeout=60)
        if r.returncode != 0:
            out["error"] = f"worktree add: {r.stderr.strip()[:200]}"
            return _failure_recheck() or out
        mref = branch if _rev_parse(repo, f"refs/heads/{branch}") \
            else s["head"]
        push_err = ""
        gate_tests = None
        for attempt in range(1, AUTO_MERGE_PUSH_ATTEMPTS + 1):
            if attempt > 1:
                # remote moved between fetch and push — resync and
                # rebuild the merge on the new tip
                sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
                   timeout=45)
                sh(["git", "-C", str(mwt), "reset", "-q", "--hard",
                    s["base_ref"]], timeout=30)
            if gate_tests is None:
                ok, conflicts, merr, tests, shadows = _merge_and_gate(
                    mwt, mref, s.get("repo_name") or "", s["base_ref"])
                if ok:
                    gate_tests = tests
            else:
                # push-rejection retry: the pytest gate already passed
                # on this branch's diff — re-running the ~minute-scale
                # suite inside every retry is what kept losing the
                # non-FF race (each gate window gives kanban-commit
                # time to move master again; OPS-2291 lost 3 straight,
                # dispatch-merge-reconcile). Rebuild + cheap guards
                # only; the attempt-1 gate verdict stands.
                ok, conflicts, merr, shadows, _pins = _merge_and_guard(
                    mwt, mref, s["base_ref"])
                tests = dict(gate_tests, merge_retry=attempt)
            if tests:
                out["tests"] = tests
            if not ok:
                _gate_fail(conflicts, merr, tests, shadows)
                return _failure_recheck() or out
            out["merged_sha"] = _rev_parse(mwt, "HEAD")
            r = sh(["git", "-C", str(mwt), "push", "-q", "origin",
                    f"HEAD:{base}"], timeout=60)
            if r.returncode == 0:
                if attempt > 1:
                    out["merge_attempts"] = attempt
                out.update(merged=True,
                           note=f"auto-merged {out['merged_sha'][:8]} "
                                f"({branch}) → origin/{base}")
                return out
            push_err = (r.stderr or r.stdout).strip()[:200]
        out["merge_attempts"] = AUTO_MERGE_PUSH_ATTEMPTS
        out["error"] = (f"push rejected after {AUTO_MERGE_PUSH_ATTEMPTS} "
                        f"attempt(s) — left for merge-sweep: {push_err}")
        return _failure_recheck() or out
    finally:
        sh(["git", "-C", str(repo), "worktree", "remove", "--force",
            str(mwt)], timeout=30)
        if mwt.exists():
            # remove refused (ignored files in the tree) or the dir
            # never registered as a worktree (add failed) — rmtree is
            # the guaranteed cleanup; prune then drops the stale
            # admin entry (card merge-sweep-leaks-tmp-workdirs-85-
            # stale-2a503f)
            try:
                shutil.rmtree(mwt, ignore_errors=True)
            except Exception:
                pass
        sh(["git", "-C", str(repo), "worktree", "prune"], timeout=30)


def _nondevin_artifact_summary(res: dict, card: dict | None = None) -> str:
    """Summarize durable artifacts produced by a non-Devin session
    (opencode / antigravity / etc.) for card comms and focus-inbox.
    Pairs with OPS-3732 (mddb-ref-artifact-landing-audit) as the
    detection net when no repo artifact landed."""
    se = res.get("session") or {}
    ex = str(se.get("executor") or res.get("executor") or "").strip()
    if not ex or ex == "devin":
        return ""
    if not (ex.startswith("opencode") or ex in {"antigravity", "claude", "hermes"}):
        return ""
    parts = []
    if res.get("merged_sha"):
        parts.append(f"merged={str(res['merged_sha'])[:8]}")
    elif res.get("pushed") and se.get("branch"):
        parts.append(f"branch={se['branch']}")
    tid = se.get("task_id") or ""
    if tid:
        parts.append(f"outcome=dispatch-outcome-{tid}.md")
    art = str(((card or {}).get("action") or {}).get("artifact") or "").strip()
    if art:
        parts.append(f"artifact={art}")
    if not parts or res.get("empty_session"):
        return (f"session-end artifact summary ({ex}): no durable repo "
                "artifact landed (OPS-3732 landing audit covers any "
                "unlanded mddb ref)")
    return f"session-end artifact summary ({ex}): " + ", ".join(parts)


def emit_nondevin_inbox_summary(card: dict, res: dict,
                                api_url: str | None = None) -> bool:
    """Best-effort POST /inbox summary for non-Devin session close-out.
    Fail-soft: never blocks close_out."""
    summary = _nondevin_artifact_summary(res, card)
    if not summary:
        return False
    base = (api_url or os.environ.get("DEVIN_BOARD_API")
            or os.environ.get("BOARD_API") or "").strip().rstrip("/")
    if not base:
        return False
    cid = str((card or {}).get("id") or "unknown")
    se = res.get("session") or {}
    payload = json.dumps({
        "label": f"session-end:{cid}",
        "text": f"[{cid}] {summary}",
        "tags": ["session-end", str(se.get("executor") or "non-devin")],
        "owner": "devin",
    }).encode()
    try:
        import urllib.request
        req = urllib.request.Request(
            f"{base}/inbox", data=payload,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except Exception:
        return False


def close_out_notes(res: dict) -> list:
    """Comms lines for a close_out() result — shared by kanban-dispatch
    (local cards) and runner-agent (remote cards)."""
    notes = []
    # executor contract audit line (opencode-explicit-executor-routing):
    # the run's real executor/provider/model/profile rides the close-out
    # so the card trail proves who did the work — never silent on this.
    se = res.get("session") or {}
    if se.get("executor"):
        bits = [f"executor={se['executor']}"]
        if se.get("provider"):
            bits.append(f"provider={se['provider']}")
        if se.get("model"):
            bits.append(f"model={se['model']}")
        if se.get("profile"):
            bits.append(f"profile={se['profile']}")
        notes.append("ran under " + " ".join(bits))
    nd_summary = _nondevin_artifact_summary(res)
    if nd_summary:
        notes.append(nd_summary)
    cp = res.get("checkpoint") or {}
    if cp.get("committed"):
        notes.append(f"session-end checkpoint {cp['sha'][:8]}: "
                     f"{cp['files']} leftover file(s) committed")
    elif cp.get("error"):
        notes.append(f"checkpoint failed: {cp['error']}")
    lb = res.get("lesson_bank") or {}
    if lb.get("docs"):
        notes.append(f"banked {lb['docs']} outcome lesson(s) → "
                     "devin-handoff bank")
    if res.get("push_error"):
        notes.append(f"branch push failed: {res['push_error']}")
    elif res.get("pushed") and (res.get("session") or {}).get("branch"):
        notes.append(f"pushed {res['session']['branch']} to origin")
    rl = res.get("relay") or {}
    if rl.get("relayed"):
        notes.append(f"push failed → session head relayed to the board "
                     f"host as a bundle ({rl.get('file') or '?'}, "
                     f"{rl.get('bytes', '?')}B) — merge-sweep will land "
                     f"it from patch-inbox")
    elif rl.get("error"):
        notes.append(f"push failed AND patch-relay failed: "
                     f"{rl['error']} — rescue the branch by hand")
    if res.get("empty_session"):
        # an EMPTY dispatch is not a silent no-op — it is the failure
        # mode that used to auto-close invisible
        # (dispatch-empty-closeout-verification-gap): say it plainly so
        # the card trail shows the session delivered nothing.
        notes.append("session produced no commits — the branch head is "
                     "just an old base commit; NOT verified (merge-sweep "
                     "counts this a failed dispatch attempt)")
    if res.get("already_merged"):
        # OPS-2438: the merge step failed but the ancestry re-check
        # proved the work already on origin/<base> — say so plainly
        # instead of the false 'auto-merge not done' alarm
        notes.append(res.get("note") or "already merged (ancestor check)")
    if res.get("noop"):
        return notes  # no commits to merge — silent per spec
    gate = res.get("gate") or {}
    if not res.get("merged") and gate and not gate["ok"]:
        bad = gate.get("bad") or gate.get("errors") or ["?"]
        notes.append("auto-merge held — expected_goals not met: "
                     + "; ".join(str(b)[:80] for b in bad[:4]))
        return notes
    if res.get("shadows"):
        notes.append("merge held — gitignored-dir shadow path(s): "
                     + ", ".join(str(s) for s in res["shadows"][:8])
                     + " — untrack/rename them or add the bare ignore "
                       "name (the 2026-10-10 .venv incident class)")
        return notes
    if res.get("conflicts"):
        notes.append("auto-merge conflicts: "
                     + ", ".join(res["conflicts"][:8])
                     + " — card stays in review for manual resolution")
        return notes
    tests = res.get("tests") or {}
    if res.get("test_failures"):
        # names ride this note into action.last_failure via the caller —
        # the retry session starts knowing exactly what broke
        names = ", ".join(str(f) for f in res["test_failures"][:6])
        pre = len(tests.get("baseline_failed") or [])
        notes.append(f"test gate failed — merge held: {names}"
                     + (f" (+{pre} pre-existing baseline failure(s))"
                        if pre else ""))
        return notes
    if tests.get("skipped"):
        notes.append(f"test gate skipped: {tests['skipped']}")
    if res.get("merged"):
        if (res.get("merge_attempts") or 1) > 1:
            notes.append(f"merge push needed {res['merge_attempts']} "
                         "attempts — origin/<base> moved during the "
                         "gate (fetch+rebase retry)")
        if tests.get("timeout_override"):
            notes.append("test gate timed out — docs-only diff merged "
                         "anyway (gate: timeout-override)")
        elif tests.get("baseline_failed"):
            notes.append("test gate: failure(s) identical to base "
                         "(pre-existing) — not blocking: "
                         + ", ".join(tests["baseline_failed"][:6]))
        elif tests.get("ran"):
            notes.append(f"test gate passed ({tests['command']}, "
                         f"{tests.get('elapsed', '?')}s)")
        notes.append(res.get("note") or "auto-merged")
    elif res.get("error") or res.get("skipped"):
        why = res.get("error") or res.get("skipped")
        if res.get("stranded"):
            # the reverse trap: commits provably NOT in origin/<base>
            # and the merge failed — this is the real stranded case,
            # name it so nobody mistakes it for already-landed work
            notes.append(
                f"auto-merge not done: {why} — {res['stranded']} "
                f"commit(s) not in origin/{res.get('stranded_base') or '?'}"
                ": work is STRANDED, not merged — merge-sweep picks up "
                "pushed dispatch branches; rescue by hand if it stays")
        else:
            notes.append(f"auto-merge not done: {why} — close will block "
                         "until merged")
    return notes


# -------------------------------------------------------- worktree GC
#
# Card dispatch-worktree-gc: dispatch worktrees and dispatch/<id>
# branches accumulate forever (the 2026-10-11 tony-dell disk pressure —
# manual sweep freed 10%). devin-dispatch-prune.sh is the weekly
# backstop; gc_worktree() is the close-path GC — once the merge step has
# PROVEN the session head is on origin/<default>, the worktree goes now
# instead of lingering a week. Guards mirror the prune script — removal
# only when ALL hold:
#
#   * worktree exists and `git status --porcelain` is empty (dirty
#     worktrees are NEVER touched — uncommitted work has no backup)
#   * no devin-task-<tid>* unit is active/activating for it
#   * HEAD is an ancestor of `merged_into` — a local rev the caller
#     already proved carries the work: close_out's pushed merge sha, or
#     a fetched origin/<base> (merge-sweep hands the runner the sha it
#     merged, via its own probe — same check, other side of the ssh)
#
# `git worktree remove` (never --force) re-refuses dirty/locked trees —
# our porcelain check is a pre-check for a readable skip reason, git is
# the second opinion. Branch delete tries -d, falls back to -D only
# after re-proving ancestry (the -d refusal case: branch pushed without
# upstream reachability — commits are already on origin, the local ref
# loses nothing; prune.sh's branch_delete uses the same escape).
# KANBAN_WTGC=0 disables both this and the merge-sweep probe call.

def gc_worktree(worktree: Path, merged_into: str, branch: str = "",
                task_id: str = "") -> dict:
    """{"removed": [str], ...} — "skipped" (nothing done, reason) or
    "error" (removal attempted, git refused), "kept_branch" when the
    worktree went but the branch delete failed."""
    out: dict = {"removed": []}
    if os.environ.get("KANBAN_WTGC", "1") == "0":
        out["skipped"] = "KANBAN_WTGC=0"
        return out
    wt = Path(worktree) if worktree else None
    if not wt or not wt.is_dir():
        out["skipped"] = "worktree gone"
        return out
    dirty = dirty_count(wt)
    if dirty is None:
        out["skipped"] = "worktree unreadable"
        return out
    if dirty:
        out["skipped"] = f"dirty — {dirty} uncommitted file(s)"
        return out
    if task_id and sh(["systemctl", "--user", "list-units",
                       f"devin-task-{task_id}*",
                       "--state=active,activating",
                       "--no-legend", "--plain"], timeout=15
                      ).stdout.strip():
        out["skipped"] = f"devin-task-{task_id}* still active"
        return out
    head = _rev_parse(wt, "HEAD")
    if not head:
        out["skipped"] = "no HEAD"
        return out
    if not merged_into or not _rev_parse(wt, merged_into):
        out["skipped"] = f"merged-ref {merged_into or '?'} not present"
        return out
    if sh(["git", "-C", str(wt), "merge-base", "--is-ancestor",
           head, merged_into]).returncode != 0:
        out["skipped"] = f"unmerged commits — HEAD not in {merged_into}"
        return out
    root = _repo_root(wt)
    if root is None:
        out["skipped"] = "no repo root"
        return out
    r = sh(["git", "-C", str(root), "worktree", "remove", str(wt)],
           timeout=60)
    if r.returncode != 0:
        out["error"] = ("worktree remove: "
                        + (r.stderr or r.stdout).strip()[:160])
        return out
    out["removed"].append(f"worktree {wt}")
    if branch:
        r = sh(["git", "-C", str(root), "branch", "-d", branch],
               timeout=30)
        if r.returncode != 0:
            # -d can refuse when the branch has no upstream and the
            # checkout's HEAD doesn't contain it — the ancestry gate
            # already proved the commits are in merged_into.
            anc = sh(["git", "-C", str(root), "merge-base",
                      "--is-ancestor", branch, merged_into])
            if anc.returncode == 0:
                r = sh(["git", "-C", str(root), "branch", "-D", branch],
                       timeout=30)
        if r.returncode == 0:
            out["removed"].append(f"branch {branch}")
        else:
            out["kept_branch"] = branch
    sh(["git", "-C", str(root), "worktree", "prune"], timeout=30)
    return out


def gc_session(res: dict) -> list:
    """Post-merge worktree GC for a close_out() result -> comms lines.

    Self-gating: runs only when the session left a worktree whose head is
    provably inside merged_into (the pushed merge sha, else the fetched
    origin/<base> — the ancestry check inside gc_worktree is the real
    gate, so an unmerged/conflicted result simply skips). One line lists
    what was removed; a kept-for-a-reason tree gets one line explaining
    (silent when the worktree was already gone)."""
    s = res.get("session") or {}
    wt = s.get("worktree")
    if not wt or not s.get("head"):
        return []
    merged_into = res.get("merged_sha") or s.get("base_ref") or ""
    try:
        r = gc_worktree(wt, merged_into, s.get("branch") or "",
                        s.get("task_id") or "")
    except Exception as e:
        return [f"worktree GC failed: {type(e).__name__}: {e}"]
    if r.get("removed"):
        kept = (f"; kept branch {r['kept_branch']}"
                if r.get("kept_branch") else "")
        return ["worktree GC: removed "
                + ", ".join(str(x) for x in r["removed"]) + kept]
    skip = str(r.get("skipped") or r.get("error") or "")
    if skip and "gone" not in skip:
        return [f"worktree kept: {skip}"]
    return []


def try_merge(card: dict) -> dict:
    """Back-compat shim — close_out() subsumes the old best-effort merge."""
    return close_out(card)
