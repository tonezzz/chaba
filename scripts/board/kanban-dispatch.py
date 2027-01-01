#!/usr/bin/env python3
"""kanban-dispatch — drain cards whose action.status is 'queued'.

Runs from kanban-dispatch.timer every 2 min on tony-dell, in the
chaba-tony-dell checkout (the web-served tree). For each queued card:

  1. builds the task text (card.spec, else title+note) with standard
     rails (worktree already handled by devin-dispatch; report back via
     the board API so the card's comms log stays live)
  2. devin-dispatch start <repo> "<task>"  -> action.task_id
  3. claims the card for this dispatch session, status -> running

Answers to a running card's requests are pushed into the session task
dir by board-api ($TASK_DIR/answers.jsonl); the rails below tell the
session to poll it.

For cards already 'running', polls `devin-dispatch status <task_id>`;
when the unit finishes, marks action.status done, moves the card to
review, writes a comms entry, and runs the close-out merge step
(dispatch_repos.close_out — card dispatch-auto-merge): leftover
worktree files are committed as a checkpoint, the session branch is
pushed to origin, the card's expected_goals gate is run, and the
branch is merged --no-ff into origin/<default_branch> in a throwaway
detached worktree — where the repo's fast test step then runs before
the merge pushes (dispatch_repos.REPO_TESTS; KANBAN_TESTGATE=0
disables). Unresolved conflicts, failed goals, or a red test suite
leave the card in review with a comms note for human resolution —
conflicts and test failures also requeue via auto-retry with the
evidence in action.last_failure (KANBAN_AUTOMERGE=0 disables the
whole step). Session-end notes report leftover dirty/unmerged state.
Tony reviews then presses Close.
"""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

import yaml

# libyaml when present — same reason as board-api/render-board: pure
# parses of the ~1000-card corpus inside the card flock were the 2026-11
# lock-convoy tax (board-api-lock-contention).
_YAML_LOAD = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import card_io
import dispatch_repos as dr
import dispatch_task as dt
import lesson_primer as lp
import waiting_cards as wc

def _act(card: dict) -> dict:
    """card['action'] read accessor — schema says dict, but marker cards
    carry scalars ('spec-review'). Returns {} for non-dict WITHOUT
    writing, so read-only passes don't stamp action:{} onto cards."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}


def _ensure_act(card: dict) -> dict:
    """Write-path twin of _act: materializes action as a dict (scalar
    marker replaced) so mutations persist."""
    a = _act(card)
    if a is not card.get("action"):
        card["action"] = a
    return a


def _ensure_claim(card: dict) -> dict:
    """Same normalization for card['claim'] — a scalar here used to
    TypeError every session-pop (2026-11-17 marker-card audit)."""
    c = card.get("claim")
    if not isinstance(c, dict):
        card["claim"] = c = {}
    return c

REPO = Path(__file__).resolve().parent.parent.parent
CARD_DIR = REPO / "docs/ssot/kanban/cards"
RENDER = REPO / "scripts/render-board.py"
LOCK = Path("/tmp/board-api.lock")
DISPATCH = os.environ.get("DEVIN_DISPATCH",
                          str(Path.home() / ".local/bin/devin-dispatch"))
# Unattended sessions die on permission rejection — 'smart' auto-rejects
# curl/systemctl and the rails ask agents to curl /comment. Worktree
# isolation + the no-push rails are the guardrail (same reasoning as
# dispatch-queue.sh's dangerous default).
os.environ.setdefault("DISPATCH_PERMISSION_MODE", "dangerous")
API = os.environ.get("BOARD_API", "http://127.0.0.1:8787")
HOST = os.uname().nodename
SESSION = f"kanban-dispatch@{HOST}"
# Whole-run mutex path (audit S10) — _run_mutex() explains the race.
RUN_LOCK = Path(os.environ.get(
    "KANBAN_DISPATCH_RUN_LOCK",
    f"/tmp/kanban-dispatch-run-{os.getuid()}-{HOST}.lock"))
INDEX_FILE = Path(os.environ.get(
    "KANBAN_DISPATCH_INDEX",
    f"/tmp/kanban-dispatch-index-{os.getuid()}-{HOST}.json"))
# Per-host concurrency: count of active devin-task-* units we won't exceed.
# tony-dell is RAM-tight (dispatch-queue.sh used CAP=3); other hosts raise it
# via env until a per-host table lands in ssot.kanban.yml rules.
HOST_CAP = int(os.environ.get("KANBAN_HOST_CAP", "3"))
# Load gate: stop claiming new cards when 5-min load per core exceeds this
# (a loaded host yields the queue to idle runners). 0 disables.
MAX_LOAD_PC = float(os.environ.get("KANBAN_MAX_LOAD_PC", "1.0"))
# Capability labels this host satisfies (runner-agent parity). A card with
# action.labels only runs where every label is satisfied — e.g.
# labels: [gpu] won't be grabbed by a label-less host.
MY_LABELS = {x.strip() for x in
             os.environ.get("KANBAN_HOST_LABELS", "").split(",")
             if x.strip()}
# Push-credential claim guard (runner-push-cred-gap): same rule as
# runner-agent — a dispatch card is only claimable when this host can
# actually push the card's repo. A `push:<repo>` label in
# KANBAN_HOST_LABELS is the declared fast path; otherwise
# dr.push_probe() runs a real `git push --dry-run` (a git@ remote is no
# proof — ADA-0673's chaba-only deploy key looked ssh-capable).
PUSH_GUARD = os.environ.get("KANBAN_PUSH_GUARD", "1") != "0"
# Lane -> cheapest executor mapping (jev-pilot Phase 2, 2026-10-25) —
# canonical tables live in dispatch_repos so runner-agent claims route
# identically; module aliases kept for external importers.
LANE_MODELS = dr.LANE_MODELS
LANE_EXECUTORS = dr.LANE_EXECUTORS
JEVOS = dr.JEVOS
JEV_LANE = os.environ.get("JEV_LANE", "0") == "1"

PUSH_PROBE_TTL = int(os.environ.get("KANBAN_PUSH_PROBE_TTL", "300"))
_PUSH_PROBE_CACHE: dict = {}

# Provider rate-limit claim cooldown (dispatch-runner-resilience — the
# served-side twin of runner-agent's): a devin-task unit whose journal
# shows a provider 429 arms a host-local cooldown so the NEXT claim
# doesn't burn its attempts into the same wall. The signature table is
# dr.rate_limit_hit; detection runs in the phase-A0 survey (journalctl
# stays OUT of the card flock — the 2026-11-17 convoy rule).
RATELIMIT_FILE = Path(os.environ.get(
    "KANBAN_RATELIMIT_FILE",
    f"/tmp/kanban-dispatch-ratelimit-{os.getuid()}-{HOST}.json"))
RATELIMIT_COOLDOWN_S = int(os.environ.get(
    "KANBAN_RATELIMIT_COOLDOWN_S", "1800"))

# /ready reports are debounced by payload hash; a forced refresh every
# READY_FORCE_S keeps 'stale' detection honest on quiet boards (same
# contract as runner-agent's verdict_pass — KNB-1007 follow-up: this
# lane claims on tony-dell but never posted, so GET /queue omitted the
# fleet's highest-cap claimer).
READY_REPORT = Path(os.environ.get(
    "KANBAN_DISPATCH_READY_FILE",
    str(Path.home() / ".local/state/kanban-dispatch"
        / "ready-verdicts.json")))
READY_FORCE_S = int(os.environ.get("KANBAN_DISPATCH_READY_FORCE_S",
                                   "900"))

# Fleet devin-lane semaphore (OPS-2527, card
# devins-lane-serialization-global-concurr-9b0ff1) — every claim this
# dispatcher makes launches devin-dispatch, so the fleet-shared Devin
# API quota is exactly its lane. board-api /devin-lane is the
# authority: a global cap on live devin sessions, the mirrored devin
# brake (fleet holds bind even after this host's LOCAL cooldown
# expires — the thundering-herd fix), a deterministic per-host
# staggered release, and per-day metrics. Advisory by contract —
# unreachable/404/error fails OPEN (today's behavior);
# KANBAN_DEVIN_LANE=0 opts this host out. Non-devin claims never
# reach this file (executor!=devin and staged lane_envelopes are
# skipped before mark_start).
DEVIN_LANE_ON = os.environ.get("KANBAN_DEVIN_LANE", "1") != "0"
DEVIN_LANE_TIMEOUT_S = int(os.environ.get(
    "KANBAN_DEVIN_LANE_TIMEOUT_S", "10"))
DEVIN_LANE_TTL_S = int(os.environ.get("KANBAN_DEVIN_LANE_TTL_S", "900"))

# Bounded auto re-arm for retry-cap parks (OPS-2463 evidence
# 2026-12-15): a card parked at its attempt cap — action.status
# failed/held, written by board-api do_claim/do_finish/do_action-queue
# or this dispatcher's own _fail_or_requeue/claim-loop park — used to
# sit frozen until a human noticed (OPS-2463 ~11h, OPS-2439 ~11h).
# After KANBAN_REARM_COOLDOWN_S the pass re-arms it with do=retry
# semantics (attempts reset, queued) up to KANBAN_REARM_MAX times per
# human re-arm window, then escalates once: awaiting_action + a
# lifecycle alert, still parked. Manual do=retry is unchanged and
# refreshes the budget — its 'retry requested'/'queued for processing'/
# 're-queued' comms close the re-arm window (runner-agent
# RETRY_REARM_TEXTS parity).
REARM_COOLDOWN_S = int(os.environ.get("KANBAN_REARM_COOLDOWN_S", "10800"))
REARM_MAX = int(os.environ.get("KANBAN_REARM_MAX", "2"))
REARM_REARM_TEXTS = ("retry requested", "queued for processing",
                     "re-queued")
REARM_MARK = "auto re-arm"
REARM_ESC_MARK = "retry-cap auto re-arms exhausted"

# Lane-health stall sweep + classifier-manual escape (card
# ops-dispatch-lane-health — OPS-0138/OPS-0133 evidence 2026-12-19):
#
# OPS-0138: a queue-staged lane_envelope (executor=opencode,
# target_host=idc02) sat queued ~1h unclaimed — the opencode lane was
# unserved — until a manual /card-set executor=devin dropped the stale
# envelope by hand. lane_stall_check automates that repair inside the
# phase-A flock: a queued card whose staged envelope has waited past
# KANBAN_LANE_STALL_MIN gets 'lane stall' comms + ONE fallback
# re-resolve per queue epoch (the classifier envelope drops,
# executor pins devin — the same end-state /card-set produces). A
# second stall on the fallback route parks awaiting_action instead of
# looping. Only the queue-staged classifier contract auto-falls-back
# (dr.lane_envelope_queue_staged) — paid_frontier is spend routing and
# author envelopes are author contracts; both park for a human, the
# same hold set lane_envelope_fallback keeps at queue time. KANBAN_
# LANE_STALL_MIN=0 disables the detector.
#
# OPS-0133: a queue=true create that classifies manual lands
# action.status=idle + lane=manual + lane_source — invisible to
# load_dispatch_cards' tracked set, so it sat until a human noticed.
# _idle_manual_candidates + auto_queue_fire give it ONE do=queue
# through the real /action door after KANBAN_MANUAL_QUEUE_MIN —
# board-api re-classifies under its flock and every refusal
# (_refuse_human_queue, attempt cap, specless gap) still applies.
# The spend is durable on the card comms (AUTO_QUEUE_MARK), once per
# classify epoch; KANBAN_MANUAL_QUEUE_MIN=0 disables the escape.
LANE_STALL_MIN = int(os.environ.get("KANBAN_LANE_STALL_MIN", "30")) * 60
MANUAL_QUEUE_MIN = int(os.environ.get(
    "KANBAN_MANUAL_QUEUE_MIN", "15")) * 60
AUTO_QUEUE_MAX = int(os.environ.get("KANBAN_AUTO_QUEUE_MAX", "1"))
AUTO_QUEUE_MARK = "lane-health auto do=queue"
# Comms that supersede the classifier-manual verdict — a deliberate
# act newer than 'classified as manual' means the escape no longer
# owns the card (held, re-queued, author-rerouted, or our own fire).
_MANUAL_ESCAPE_BLOCKS = ("put on hold", "queued for processing",
                         "retry requested", "re-queued",
                         "routing edited", "re-spawn",
                         AUTO_QUEUE_MARK)


def ratelimit_record(unit: str, sig: str) -> None:
    try:
        log = json.loads(RATELIMIT_FILE.read_text())
    except Exception:
        log = {}
    log.update(until=time.time() + RATELIMIT_COOLDOWN_S,
               hits=int(log.get("hits") or 0) + 1, last=unit, sig=sig,
               at=int(time.time()))
    try:
        RATELIMIT_FILE.write_text(json.dumps(log))
    except OSError:
        pass
    # OPS-2527: this dispatcher only runs devin units, so every local
    # cooldown is a devin-family event — share it on the fleet brake
    # (runner-agent parity). The /devin-lane gate mirrors it, so every
    # host holds devin claims for the SAME window instead of each
    # local cooldown expiring into a thundering herd. Best-effort —
    # failure degrades to local-only.
    fleet_brake_post("devin", sig, unit)


def fleet_brake_post(family: str, sig: str, unit: str) -> None:
    """Best-effort POST to board-api /brake (advisory). Never raises,
    never blocks the survey/finish path — mirrors runner-agent."""
    body = {"host": HOST, "family": family, "sig": str(sig)[:120],
            "ttl_s": RATELIMIT_COOLDOWN_S}
    try:
        req = urllib.request.Request(
            API + "/brake", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(
                req, timeout=DEVIN_LANE_TIMEOUT_S) as r:
            res = json.loads(r.read())
        if not res.get("ok"):
            print(f"warn: fleet brake POST rejected: "
                  f"{str(res.get('error') or res)[:200]}")
    except Exception as e:
        print(f"warn: fleet brake POST failed "
              f"({type(e).__name__}: {e}) — local brake still active")


def _devin_lane_post(op: str, body: dict | None = None) -> dict | None:
    """Best-effort POST to board-api /devin-lane — the fleet
    devin-session semaphore (OPS-2527). Never raises: transport
    error, non-200, or a pre-endpoint board-api (404) returns None and
    the caller behaves exactly as today. Advisory — a dead semaphore
    must not stall the fleet."""
    if not DEVIN_LANE_ON:
        return None
    payload = {"op": op, "host": HOST, "owner": "kanban-dispatch"}
    payload.update(body or {})
    try:
        req = urllib.request.Request(
            API + "/devin-lane", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(
                req, timeout=DEVIN_LANE_TIMEOUT_S) as r:
            res = json.loads(r.read())
        if not isinstance(res, dict):
            return None
        if res.get("error"):
            print(f"warn: devin-lane {op} rejected: "
                  f"{str(res['error'])[:160]}")
            return None
        return res
    except Exception as e:
        if "404" not in str(e):
            print(f"warn: devin-lane {op} failed "
                  f"({type(e).__name__}: {e}) — lane ungated")
        return None


DEVIN_LANE_CACHE_ENV = os.environ.get("KANBAN_DEVIN_LANE_CACHE", "")
DEVIN_LANE_STATUS_FLOOR_S = int(os.environ.get(
    "KANBAN_DEVIN_LANE_STATUS_FLOOR_S", "60"))
DEVIN_LANE_DENY_CACHE_MAX_S = int(os.environ.get(
    "KANBAN_DEVIN_LANE_DENY_CACHE_MAX_S", "300"))
_DEVIN_LANE_LAST_POST_FN = None


def _devin_lane_cache_path() -> Path:
    if DEVIN_LANE_CACHE_ENV:
        return Path(DEVIN_LANE_CACHE_ENV)
    return LOCK.parent / f"kanban-dispatch-devin-lane-{os.getuid()}-{HOST}.json"


def _devin_lane_cache_load() -> dict:
    global _DEVIN_LANE_LAST_POST_FN
    if _devin_lane_post is not _DEVIN_LANE_LAST_POST_FN:
        _DEVIN_LANE_LAST_POST_FN = _devin_lane_post
        try:
            _devin_lane_cache_path().unlink()
        except OSError:
            pass
        return {}
    try:
        d = json.loads(_devin_lane_cache_path().read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _devin_lane_cache_save(cache: dict) -> None:
    try:
        p = _devin_lane_cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(cache))
        tmp.replace(p)
    except Exception:
        pass


def devin_lane_cache_clear(only_reason: str | None = None) -> None:
    cache = _devin_lane_cache_load()
    changed = False
    if only_reason is None:
        if HOST in cache:
            cache.pop(HOST, None)
            changed = True
    else:
        ent = cache.get(HOST)
        if isinstance(ent, dict):
            deny = ent.get("deny")
            if isinstance(deny, dict) and deny.get("reason") == only_reason:
                ent.pop("deny", None)
                ent.pop("status", None)
                changed = True
    if changed:
        _devin_lane_cache_save(cache)


def _devin_lane_deny_msg(reason: str, retry: int) -> str:
    return {"rate_limit_hold":
            f"fleet devin rate-limit hold active "
            f"(~{max(1, retry // 60)}m left)",
            "stagger":
            f"staggered release window (~{max(1, retry)}s left)",
            "daily_cap":
            f"fleet devin daily completed cap reached — lane "
            f"trickles 1 session, slot busy "
            f"(~{max(1, retry)}s)",
            "day_cap":
            f"fleet devin daily claim budget reached "
            f"(~{max(1, retry // 60)}m until ICT reset)",
            "cap": "fleet devin concurrency cap reached — "
                   "another session holds the slot"}.get(
                       reason, f"devin-lane gate: {reason}")


def devin_lane_status() -> dict | None:
    """GET-side snapshot of the fleet semaphore for this host:
    {gate, cap, inflight, would_deny, retry_after_s}. Cached for
    at least KANBAN_DEVIN_LANE_STATUS_FLOOR_S to prevent poll storms.
    None on any failure — callers fail open."""
    now_ts = time.time()
    cache = _devin_lane_cache_load()
    hent = cache.get(HOST) if isinstance(cache.get(HOST), dict) else {}
    sent = hent.get("status") if isinstance(hent.get("status"), dict) else None
    if sent:
        try:
            not_before = float(sent.get("not_before") or 0)
            raw_until = float(sent.get("raw_until") or 0)
        except (TypeError, ValueError):
            not_before = raw_until = 0.0
        if not_before > now_ts and isinstance(sent.get("data"), dict):
            data = dict(sent["data"])
            if raw_until > 0:
                data["retry_after_s"] = max(1, int(raw_until - now_ts))
            return data
    st = _devin_lane_post("status")
    if st is None:
        return None
    why = str(st.get("would_deny") or "")
    retry = int(st.get("retry_after_s") or 0)
    hent = dict(hent)
    if why:
        ttl = min(max(DEVIN_LANE_STATUS_FLOOR_S, retry),
                  DEVIN_LANE_DENY_CACHE_MAX_S)
        hent["status"] = {
            "not_before": now_ts + ttl,
            "raw_until": (now_ts + retry) if retry > 0 else 0,
            "data": st,
        }
        if retry > 0 and DEVIN_LANE_DENY_CACHE_MAX_S > 0:
            hent["deny"] = {
                "not_before": now_ts + min(retry, DEVIN_LANE_DENY_CACHE_MAX_S),
                "raw_until": now_ts + retry,
                "reason": why,
                "at": now_ts,
            }
    else:
        hent["status"] = {
            "not_before": now_ts + max(0, DEVIN_LANE_STATUS_FLOOR_S),
            "raw_until": 0,
            "data": st,
        }
        hent.pop("deny", None)
    cache[HOST] = hent
    _devin_lane_cache_save(cache)
    return st


def devin_lane_gate_reason() -> str:
    """'' when the fleet semaphore would grant THIS host a new devin
    claim now, else the deny reason — the claim_pass_gate/verdict
    projection of /devin-lane (hold -> stagger -> daily -> cap)."""
    st = devin_lane_status()
    if not st:
        return ""
    if not st.get("gate"):
        return ""
    why = str(st.get("would_deny") or "")
    if not why:
        return ""
    retry = int(st.get("retry_after_s") or 0)
    return _devin_lane_deny_msg(why, retry)


def devin_lane_slots() -> int | None:
    """New devin leases this pass may still win fleet-wide, or None
    when ungated (disabled/cap-less/unreachable — today's behavior).
    would_deny already folds hold+stagger+cap, so a nonzero answer
    means the gate granted this host and cap-inflight slots remain."""
    st = devin_lane_status()
    if not st or not st.get("gate"):
        return None
    try:
        # claim_cap is the cap the gate enforces for NEW leases — it
        # folds in the adaptive effective_cap and the daily-spend
        # trickle (1 while throttled); pre-soft-throttle servers only
        # send the static cap.
        _cc = st.get("claim_cap")
        cap = int(_cc) if _cc is not None else int(st.get("cap") or 0)
        inflight = int(st.get("inflight") or 0)
    except (TypeError, ValueError):
        return None
    if cap <= 0 or st.get("would_deny"):
        return 0
    return max(0, cap - inflight)


def devin_lane_acquire(cid: str) -> tuple[bool, str]:
    """Atomic grant for a NEW devin claim before devin-dispatch start.
    (True, '') = proceed — granted, refresh, gate disabled, or
    fail-open. (False, reason) = the fleet semaphore denied."""
    now_ts = time.time()
    cache = _devin_lane_cache_load()
    hent = cache.get(HOST) if isinstance(cache.get(HOST), dict) else {}
    dent = hent.get("deny") if isinstance(hent.get("deny"), dict) else None
    if dent:
        try:
            not_before = float(dent.get("not_before") or 0)
            raw_until = float(dent.get("raw_until") or not_before)
        except (TypeError, ValueError):
            not_before = raw_until = 0.0
        if not_before > now_ts:
            rem = max(1, int(raw_until - now_ts))
            return False, _devin_lane_deny_msg(
                str(dent.get("reason") or "cap"), rem)
    res = _devin_lane_post("acquire",
                           {"key": cid, "ttl_s": DEVIN_LANE_TTL_S,
                            "card": cid})
    if res is None:
        devin_lane_cache_clear()
        return True, ""
    if res.get("granted"):
        devin_lane_cache_clear()
        return True, ""
    reason = str(res.get("reason") or "cap")
    retry = int(res.get("retry_after_s") or 0)
    if retry > 0 and DEVIN_LANE_DENY_CACHE_MAX_S > 0:
        hent = dict(hent)
        hent["deny"] = {
            "not_before": now_ts + min(retry, DEVIN_LANE_DENY_CACHE_MAX_S),
            "raw_until": now_ts + retry,
            "reason": reason,
            "at": now_ts,
        }
        cache[HOST] = hent
        _devin_lane_cache_save(cache)
    return False, _devin_lane_deny_msg(reason, retry)


def devin_lane_release(cid: str, ok: bool | None = None) -> None:
    """Free the fleet lease for a finished/abandoned devin claim.
    ok feeds completed/failed counters; None = ended without a
    verdict. Idempotent server-side — safe on every terminal path."""
    devin_lane_cache_clear(only_reason="cap")
    _devin_lane_post("release", {"key": cid, "ok": ok})


def devin_lane_presence(active: list) -> None:
    """Heartbeat the semaphore with this host's live devin claims —
    [{key: cid, card: cid, unit: task_id}]. Refreshes lease TTLs and
    adopts sessions that predate the gate; the server drops leases
    this owner stops reporting. Only RUNNING claims with a task_id
    are reported: a 'starting' card has no session yet and must not
    hold a lease its own acquire would then refresh past the gate."""
    if not DEVIN_LANE_ON:
        return
    _devin_lane_post("presence",
                     {"active": active, "ttl_s": DEVIN_LANE_TTL_S})


def ratelimit_reason() -> str:
    """'' when claims may proceed, else the active cooldown reason."""
    try:
        log = json.loads(RATELIMIT_FILE.read_text())
    except Exception:
        return ""
    until = float(log.get("until") or 0)
    if time.time() >= until:
        return ""
    mins = max(1, int((until - time.time()) / 60))
    return (f"provider rate-limited ({log.get('sig') or '?'} on "
            f"{log.get('last') or '?'}) — claims held ~{mins}m")


def ratelimit_scan_task(tid: str) -> None:
    """Survey-side scan of a finished task's lane logs/journal for
    provider throttle signatures — runs lock-free, so the journalctl
    cost never extends the card flock. opencode/profile runs redirect
    provider errors to the taskdir (stderr.log/events.jsonl), not the
    unit journal, so those are checked first."""
    tdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    for name in ("stderr.log", "events.jsonl", "run.json",
                 "usage.json", "verdict.json"):
        try:
            tail = (tdir / name).read_text(errors="replace")[-8000:]
        except OSError:
            continue
        sig = dr.rate_limit_hit(tail)
        if sig:
            ratelimit_record(f"devin-task-{tid}", sig)
            return
    tail = (sh(["journalctl", "--user", "-u", f"devin-task-{tid}",
                "-n", "80", "--no-pager", "-o", "cat"],
               timeout=15).stdout or "")[-8000:]
    sig = dr.rate_limit_hit(tail)
    if sig:
        ratelimit_record(f"devin-task-{tid}", sig)

# Hands-off waiting-card gate (KNB-0928,
# docs/ssot/infrastructure/ssot.devin-autonomy.yml waiting_cards):
# queue EXECUTION is gated separately from kanban-act's auto-close.
# KANBAN_WAITING_GATE=off disables; warn (default) logs verdicts but
# still claims — except declared R3/R4 cards, which are NEVER claimed
# unattended in any mode; strict defers every ineligible card. Flip to
# strict only after the readiness checklist (job
# 2026-11-08-hands-off-waiting-cards) passes.
WAITING_GATE = os.environ.get("KANBAN_WAITING_GATE", "warn")
# OPS-3150 ansible-first gate (card ansible-gate-enforcement): a spec
# citing live infra must record its ansible triage in a top-level
# `ansible:` field (playbook path or `na: <reason>`) before claim.
# KANBAN_ANSIBLE_GATE=off disables; warn (default, burn-in — the live
# backlog predates the field) logs the gap at claim time; strict
# defers the claim with a per-host note until the field lands.
# Predicate: dispatch_repos.ansible_disposition_gap -> card_schema.
ANSIBLE_GATE = os.environ.get("KANBAN_ANSIBLE_GATE", "warn")
# Board-api base for lifecycle Telegram summaries (/publish fan-out —
# noise policy lives server-side). Loopback on the writer host.
PUBLISH_API = os.environ.get(
    "KANBAN_PUBLISH_API", "http://127.0.0.1:8787").rstrip("/")


def push_capable(repo: str) -> bool:
    if not PUSH_GUARD:
        return True
    canon = dr.canon_repo(repo)
    if f"push:{canon}" in MY_LABELS or f"push:{repo}" in MY_LABELS:
        return True
    now = time.time()
    hit = _PUSH_PROBE_CACHE.get(canon)
    if hit and now - hit[0] < PUSH_PROBE_TTL:
        return hit[1]
    ok = bool(dr.push_probe(canon).get("pushable"))
    _PUSH_PROBE_CACHE[canon] = (now, ok)
    return ok


def push_capable_locked(repo: str):
    """push_capable for callers INSIDE the card flock (audit S9): the
    ~45s `git push --dry-run` probe is network+git — under the flock a
    cache miss (TTL expiry mid-pass, repo outside the prescan warm set)
    rebuilt the 2026-11-17 lock convoy. -> True/False from a declared
    label or a FRESH cache entry; None on miss — the caller must defer
    the claim, never probe."""
    if not PUSH_GUARD:
        return True
    canon = dr.canon_repo(repo)
    if f"push:{canon}" in MY_LABELS or f"push:{repo}" in MY_LABELS:
        return True
    hit = _PUSH_PROBE_CACHE.get(canon)
    if hit and time.time() - hit[0] < PUSH_PROBE_TTL:
        return hit[1]
    return None


def _push_probe_cache_only(repo: str) -> bool:
    """bool push_probe for wc.evaluate()/dr.unsatisfiable_reasons()
    under the flock: a cache miss is 'unproven', not 'failed' — True
    keeps absent evidence from flagging a card unclaimable (the claim
    path's own tri-state check is what defers)."""
    v = push_capable_locked(repo)
    return True if v is None else bool(v)


# Dead-runner sweep: a card 'running' on a remote runner-agent host that
# stops answering ssh gets requeued after this many consecutive misses
# (~2min cadence — 3 misses ≈ 6min down before requeue).
REQUEUE_AFTER = int(os.environ.get("KANBAN_REQUEUE_MISSES", "3"))
MISS_FILE = Path("/tmp/kanban-runner-misses.json")
# Starvation guard for the shared claim order (dr.claim_sort_key — card
# dispatch-priority-order): a queued card this many hours old outranks
# fresh higher-priority cards. 0 disables — priority is a bias, not a ban.
STARVE_HOURS = float(os.environ.get("KANBAN_STARVE_HOURS", "12"))

# Autonomy contract (docs/ssot/infrastructure/ssot.devin-autonomy.yml) —
# declarative envelope around claims: kill switch, quiet hours, daily
# budget, retry cap, autonomy ceiling. Tony owns this file; the
# dispatcher may read it, never edit it.
POLICY_FILE = REPO / "docs/ssot/infrastructure/ssot.devin-autonomy.yml"
TIER_ORDER = {"t0": 0, "t1": 1, "t2": 2, "t3": 3, "t4": 4}


def load_policy() -> dict:
    try:
        p = yaml.safe_load(POLICY_FILE.read_text()) or {}
        return p.get("dispatch") or {}
    except Exception:
        return {}


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def in_quiet_hours(win: str) -> bool:
    m = re.match(r"^\s*(\d\d:\d\d)\s*-\s*(\d\d:\d\d)\s*$", win or "")
    if not m:
        return False
    lo, hi = _hm(m.group(1)), _hm(m.group(2))
    cur = datetime.now(timezone(timedelta(hours=7)))
    t = cur.hour * 60 + cur.minute
    return lo <= t < hi if lo < hi else (t >= lo or t < hi)


def claims_today(state_file: Path) -> int:
    try:
        st = json.loads(state_file.read_text())
    except Exception:
        return 0
    today = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")
    return int(st.get(today, 0))


def bump_claims(state_file: Path) -> None:
    try:
        st = json.loads(state_file.read_text())
    except Exception:
        st = {}
    today = datetime.now(timezone(timedelta(hours=7))).date()
    key = today.strftime("%Y-%m-%d")
    st[key] = int(st.get(key, 0)) + 1
    # prune old dates
    for k in list(st):
        if k != key:
            try:
                if (today - datetime.strptime(k, "%Y-%m-%d").date()).days > 7:
                    st.pop(k)
            except ValueError:
                st.pop(k)
    state_file.write_text(json.dumps(st))


def runner_reachable(host: str) -> bool:
    r = sh(["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes",
            host, "true"], timeout=15)
    return r.returncode == 0


def requeue_dead(path: Path, host: str) -> str:
    """Locked re-check + requeue: only flip if the card is still running
    on the same (dead) runner — a fresh claim or manual move wins."""
    with LOCK.open("w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        card = load_card(path)
        a = _act(card)
        if a.get("status") != "running" or a.get("runner") != host:
            return "resolved itself"
        a["status"] = "queued"
        dr.stamp_queued(a)
        a.pop("runner", None)
        a.pop("task_id", None)
        _ensure_claim(card).pop("session", None)
        if card.get("column") == "doing":
            card["column"] = "backlog"
        comms_add(card, "chaba",
                  f"runner {host} unreachable {REQUEUE_AFTER} passes "
                  f"— requeued")
        _notify("stalled", card.get("id") or path.stem,
                f"runner {host} unreachable — requeued")
        card["updated"] = now()
        save_card(path, card)
        return "requeued"


def sweep_dead_runners(remote: list) -> bool:
    """remote = [(path, card_id, runner)] seen running on other hosts.
    Probes each runner (lock-free); requeues cards whose runner has been
    unreachable REQUEUE_AFTER consecutive passes. True if cards changed."""
    try:
        misses = json.loads(MISS_FILE.read_text())
    except Exception:
        misses = {}
    up: dict = {}
    changed = False
    seen = set()
    for p, cid, host in remote:
        seen.add(cid)
        if host not in up:
            up[host] = runner_reachable(host)
        if up[host]:
            misses.pop(cid, None)
            continue
        misses[cid] = misses.get(cid, 0) + 1
        if misses[cid] >= REQUEUE_AFTER:
            misses.pop(cid, None)
            print(f"{cid}: runner {host} down — {requeue_dead(p, host)}")
            changed = True
        else:
            print(f"{cid}: runner {host} unreachable "
                  f"({misses[cid]}/{REQUEUE_AFTER})")
    # forget counters for cards no longer remotely running
    for cid in [c for c in misses if c not in seen]:
        misses.pop(cid, None)
    try:
        MISS_FILE.write_text(json.dumps(misses))
    except Exception:
        pass
    return changed


def active_tasks() -> int:
    r = sh(["systemctl", "--user", "list-units", "devin-task-*",
            "--state=active", "--no-legend"])
    return sum(1 for ln in r.stdout.splitlines() if ln.strip())

# The rail text + task composition live in dispatch_task.py — shared
# with runner-agent's devin path (runner-agent-primer-coverage) so a
# future rail lands in both lanes. The names stay bound here for the
# regression tests (and any reader that imported them).
TASK_RAILS = dt.TASK_RAILS
RETRY_RAILS = dt.RETRY_RAILS
REPORT_RAILS = dt.REPORT_RAILS


# Lesson/good lines injected into the most recent build_task call — read
# by start_pending so the card comms logs exactly what the primer added.
LAST_PRIMER_LINES: list = []
LAST_GOOD_LINES: list = []


def build_task(card: dict) -> str:
    """The text handed to `devin-dispatch start` — card spec (or
    title+note) plus TASK_RAILS, a KNOWN_PITFALLS primer block when past
    lessons match, a KNOWN_GOOD block when first-try-verified work
    matches, RETRY_RAILS on requeue, plus REPORT_RAILS when
    report-linked. The composition itself is dispatch_task's — the
    runner-agent devin lane renders the identical prompt."""
    task, primer, good = dt.build_task_text(card, HOST, API, root=REPO)
    LAST_PRIMER_LINES[:] = primer
    LAST_GOOD_LINES[:] = good
    return task


def now() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M")


# ops-event docs go to mddb-ops — ada-ha-events-* moved off the leader
# in the mddb-ops split (:11023 is pre-split residue only).
MDDB = os.environ.get(
    "MDDB_OPS_URL", "http://100.123.163.11:11025/v1").rstrip("/")


def ops_event(detail: str) -> None:
    """kanban_retry audit line — lands in the ada ops digest, same
    collection/shape kanban-act uses (ops-event kind)."""
    try:
        now = datetime.now(timezone.utc)
        req = urllib.request.Request(
            f"{MDDB}/add",
            data=json.dumps({
                "collection": "ada-ha-events-tony",
                "key": f"ops-kanban-retry-{now:%Y%m%d%H%M%S%f}",
                "lang": "en", "contentMd": detail,
                "meta": {"kind": ["ops-event"], "type": ["kanban_retry"],
                         "instance": ["tony"],
                         "ts": [now.isoformat(timespec="seconds")],
                         "written_by": ["kanban-dispatch"]}}).encode(),
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as e:
        print(f"warn: ops event failed: {e}", file=sys.stderr)


def comms_add(card: dict, frm: str, text: str) -> None:
    comms = card.get("comms")
    if not isinstance(comms, list):
        card["comms"] = comms = []
    comms.append({"at": now(), "from": frm, "text": text[:500]})


def sh(cmd: list, timeout=60, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, **kw)


def api(path: str, body: dict | None = None) -> dict:
    """Board-api call — read or write. Same shape as runner-agent's api():
    errors come back as {"error": ...} so advisory paths degrade instead
    of raising."""
    url = API + path
    try:
        if body is None:
            with urllib.request.urlopen(url, timeout=20) as r:
                return json.loads(r.read())
        req = urllib.request.Request(
            url, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=75) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode()[:300] or str(e)}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def unit_state(task_id: str) -> str:
    """devin-dispatch tasks run as devin-task-<id>.service user units."""
    r = sh(["systemctl", "--user", "is-active", f"devin-task-{task_id}.service"])
    return r.stdout.strip() or "unknown"


def overloaded() -> bool:
    """5-min load per core above MAX_LOAD_PC → don't claim new work."""
    if MAX_LOAD_PC <= 0:
        return False
    try:
        return os.getloadavg()[1] / (os.cpu_count() or 1) > MAX_LOAD_PC
    except OSError:
        return False


def load_card(path: Path) -> dict:
    card = yaml.load(path.read_text(), Loader=_YAML_LOAD) or {}
    card.setdefault("id", path.stem)
    return card


def _blocker_released(blocker_id: str) -> bool:
    """blocked_by gate: released when the blocker card finished without
    a failed merge (dependents need its code on origin), or when a
    manual blocker was closed (column=done). Missing file = released
    (KNB-2104). The release predicate itself lives in
    dispatch_repos.blocker_released — shared with runner-agent and
    board-api do_claim so the three gates can't drift."""
    bp = CARD_DIR / f"{blocker_id}.yml"
    if not bp.exists():
        return True
    return dr.blocker_released(load_card(bp))


def load_dispatch_cards(card_dir: Path | None = None,
                        cache_path: Path | None = None) -> list:
    if card_dir is None:
        card_dir = CARD_DIR
    if cache_path is None:
        cache_path = INDEX_FILE
    root = str(card_dir.resolve())
    try:
        payload = json.loads(cache_path.read_text())
        previous = (payload.get("cards") if payload.get("version") == 1
                    and payload.get("root") == root else {})
        if not isinstance(previous, dict):
            previous = {}
    except (OSError, ValueError, AttributeError):
        previous = {}
    current = {}
    loaded = []
    for path in sorted(card_dir.glob("*.yml")):
        stat = path.stat()
        signature = [stat.st_mtime_ns, stat.st_ctime_ns,
                     stat.st_ino, stat.st_size]
        cached = previous.get(path.name) or {}
        if not isinstance(cached, dict):
            cached = {}
        card = None
        if cached.get("signature") == signature and "status" in cached:
            status = cached["status"]
        else:
            card = load_card(path)
            status = _act(card).get("status")
        current[path.name] = {"signature": signature, "status": status}
        # held/failed ride along so the retry-cap auto re-arm sweep
        # (maybe_auto_rearm) can see parked cards — they were invisible
        # here before, which is what let capped cards freeze silently
        # (OPS-2463/OPS-2439, ~11h each).
        if status in ("queued", "starting", "running",
                      "held", "failed"):
            if card is None:
                card = load_card(path)
            loaded.append((path, card))
    if current != previous:
        temp_path = cache_path.with_name(
            f"{cache_path.name}.{os.getpid()}.tmp")
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path.write_text(json.dumps(
                {"version": 1, "root": root, "cards": current},
                separators=(",", ":")))
            os.replace(temp_path, cache_path)
        except OSError as exc:
            print(f"warn: dispatch card index write failed: {exc}",
                  file=sys.stderr)
            try:
                temp_path.unlink()
            except OSError:
                pass
    return loaded


def save_card(path: Path, card: dict) -> None:
    card["updated"] = now()
    card_io.atomic_dump_card(path, card)


def mark_start(path: Path, card: dict) -> None:
    """Phase-A claim (under the lock): transient 'starting' state keeps the
    card out of other dispatchers' reach; phase B runs the slow start."""
    a = _ensure_act(card)
    card.pop("awaiting_action", None)  # being dispatched = triaged
    a["status"] = "starting"
    a["runner"] = HOST
    # action.repo is merge-sweep's landing key — dispatch defaults it to
    # chaba but never wrote it back, stranding repo-less cards' branches
    # behind 'no served checkout for repo ?'
    # (merge-sweep-repo-field-unknown-no-land). Persist with the claim.
    if not str(a.get("repo") or "").strip():
        a["repo"] = "chaba"
    a["attempts"] = int(a.get("attempts") or 0) + 1
    _ensure_claim(card)["since"] = now()
    # honest columns: a live claim means doing — this dispatcher's claims
    # used to leave the card in backlog/review while the unit ran
    # (dispatch-failed-cards-park-in-doing)
    if card.get("column") not in ("doing", "done"):
        card["column"] = "doing"


def _fail_or_requeue(card: dict, why: str) -> str:
    """Stalled-claim lifecycle for a dead run (card
    dispatch-failed-cards-park-in-doing): the claim is over, so the card
    leaves doing — queued in backlog for another claim while attempts <
    max_attempts (KANBAN_AUTORETRY=0 disables), else parked there as
    failed. A manual /action do=retry resets attempts and re-arms it.
    Returns the verdict text for the caller's comms line."""
    a = _ensure_act(card)
    a["last_failure"] = why[:280]
    a.pop("merge_pending", None)  # the dead attempt's merge state is moot
    _ensure_claim(card).pop("session", None)
    att = int(a.get("attempts") or 0)
    max_att = dr.dispatch_attempt_cap(card)
    if os.environ.get("KANBAN_AUTORETRY", "1") != "0" and att < max_att:
        a["status"] = "queued"
        dr.stamp_queued(a)
        a.pop("runner", None)
        a.pop("task_id", None)
        if card.get("column") != "done":
            card["column"] = "backlog"
        return (f"auto-retry queued (attempt {att + 1}/{max_att}) "
                "(column -> backlog)")
    a["status"] = "failed"
    if card.get("column") == "doing":
        card["column"] = "backlog"
    _stamp_cap_park(card)
    return (f"attempt cap {max_att} reached — moved doing -> backlog; "
            "a manual retry re-arms it")


def _stamp_cap_park(card: dict) -> None:
    """Mark the moment a card parked at its attempt cap — the auto
    re-arm cooldown (maybe_auto_rearm) counts from here. board-api's
    own park doors don't stamp it; the sweep falls back to the newest
    comms timestamp, which IS the park note for those cards."""
    a = _ensure_act(card)
    a["cap_parked_at"] = int(time.time())


def _last_comm_epoch(card: dict) -> int:
    """Epoch of the card's newest parseable comms `at` ('%Y-%m-%d %H:%M'
    ICT) — fallback park-time estimate for cards parked before
    cap_parked_at existed. 0 when nothing parses (treated as
    cooldown-already-served: those cards sat frozen for hours already).
    """
    for c in reversed(card.get("comms") or []):
        s = str((c or {}).get("at") or "")
        try:
            return int(datetime.strptime(
                s, "%Y-%m-%d %H:%M")
                .replace(tzinfo=timezone(timedelta(hours=7)))
                .timestamp())
        except Exception:
            continue
    return 0


def _rearm_window(card: dict) -> tuple:
    """(auto_rearms, escalated) counted from comms NEWER than the last
    deliberate re-arm — 'retry requested'/'queued for processing'/
    're-queued' are the do=retry/do=queue human doors
    (runner-agent RETRY_REARM_TEXTS parity). A human re-arm closes the
    window and refreshes the auto budget; our own auto re-arm and
    escalation notes deliberately don't match."""
    auto = esc = 0
    for c in reversed(card.get("comms") or []):
        t = str((c or {}).get("text") or "")
        if t in REARM_REARM_TEXTS:
            break
        if REARM_ESC_MARK in t:
            esc += 1
        elif REARM_MARK in t:
            auto += 1
    return auto, esc


def maybe_auto_rearm(path: Path, card: dict, retry_cap: int) -> str:
    """One pass over a retry-cap-parked card (action.status held or
    failed with attempts >= the claim-loop cap). Returns a short
    verdict for the pass log, '' when the card is untouched.

    Semantics mirror board-api do=retry: status -> queued, attempts
    reset, runner/task_id/verified/merge_pending/session cleared,
    column -> backlog — minus the queue-time re-classify (do=retry
    doesn't re-classify either). Bounded by REARM_MAX auto re-arms per
    human re-arm window; past that the card escalates once
    (awaiting_action + lifecycle alert) and stays parked for a human.
    """
    a = _act(card)
    if a.get("status") not in ("held", "failed"):
        return ""
    if os.environ.get("KANBAN_AUTORETRY", "1") == "0":
        return ""
    attempt_cap = min(retry_cap, dr.dispatch_attempt_cap(card))
    att = int(a.get("attempts") or 0)
    if attempt_cap <= 0 or att < attempt_cap:
        return ""
    parked = int(a.get("cap_parked_at") or 0) or _last_comm_epoch(card)
    if parked and time.time() - parked < REARM_COOLDOWN_S:
        return ""  # cooldown still running
    auto, esc = _rearm_window(card)
    cid = card.get("id") or path.stem
    if auto >= REARM_MAX:
        if esc:
            return ""  # already escalated this window — stay quiet
        comms_add(card, "chaba",
                  f"{REARM_ESC_MARK} ({auto}/{REARM_MAX}) — the card "
                  "keeps failing after bounded auto re-arms; needs "
                  "human review. /action do=retry re-arms it.")
        card["awaiting_action"] = True
        _notify("fail", cid,
                f"retry-cap auto re-arms exhausted ({auto}/{REARM_MAX})"
                " — needs human review")
        return "escalated (auto re-arms exhausted)"
    # auto re-arm — the do=retry mutation set, verbatim
    a["status"] = "queued"
    prev = a.pop("result", None)
    if dr.result_is_failure(prev):
        a["last_failure"] = str(prev)[:300]
    elif prev and not dr.result_is_failure(
            str(a.get("last_failure") or "")):
        a.pop("last_failure", None)
    a["attempts"] = 0
    a.pop("runner", None)
    a.pop("task_id", None)
    a.pop("verified", None)
    a.pop("merge_pending", None)
    a.pop("cap_parked_at", None)
    dr.stamp_queued(a)
    _ensure_claim(card).pop("session", None)
    if card.get("column") in ("done", "review", "doing"):
        card["column"] = "backlog"
    comms_add(card, "chaba",
              f"{HOST} auto re-arm {auto + 1}/{REARM_MAX} after "
              f"{REARM_COOLDOWN_S // 3600}h retry-cap cooldown — "
              "attempts reset (do=retry semantics); the card gets a "
              "fresh failure budget")
    return f"auto re-arm {auto + 1}/{REARM_MAX} (attempts reset)"


def _at_epoch(s) -> float:
    """'%Y-%m-%d %H:%M' ICT stamp (comms `at`, card.updated) -> epoch;
    0.0 when absent/unparseable."""
    try:
        return datetime.strptime(str(s or ""), "%Y-%m-%d %H:%M").replace(
            tzinfo=timezone(timedelta(hours=7))).timestamp()
    except Exception:
        return 0.0


def _queue_wait_epoch(card: dict) -> float:
    """Epoch the card entered its current queued wait —
    action.queued_at (dr.stamp_queued: every ->queued writer stamps
    it) else card.updated. 0.0 when neither parses — callers treat an
    unprovable age as 'not stalled' (never auto-mutate on unknown
    age)."""
    try:
        q = float(_act(card).get("queued_at") or 0)
        if q:
            return q
    except (TypeError, ValueError):
        pass
    return _at_epoch(card.get("updated"))


def lane_stall_check(path: Path, card: dict, retry_cap: int) -> str:
    """Queued-card lane-stall sweep (ops-dispatch-lane-health — the
    OPS-0138 stall class). Returns a short verdict for the pass log,
    '' when the card is untouched — the caller saves on a verdict.

    Phase-A only (under the card flock, cheap mutations — the same
    contract as maybe_auto_rearm): detection is action.queued_at age,
    the fallback is the /card-set executor=devin end-state done by
    hand on OPS-0138. Runs even when claim gates are closed — it
    repairs routing, it never claims anything."""
    a = _act(card)
    if a.get("status") != "queued" or a.get("runner"):
        return ""
    if card.get("column") not in ("backlog", "doing"):
        return ""   # off-queue queued flag — not the claim queue
    attempt_cap = min(retry_cap, dr.dispatch_attempt_cap(card))
    if int(a.get("attempts") or 0) >= attempt_cap:
        return ""   # the cap park owns this card — don't touch it
    now_ts = time.time()
    # Stall epoch = the current queued_at stamp: every ->queued writer
    # re-stamps it, so a re-queued card re-arms the sweep. The marker
    # records the stamp it fired under — a stale marker can't suppress
    # a new epoch, and queued_at=None cards get once-per-card semantics
    # (legacy rows only; stamp_queued is universal now).
    qts = a.get("queued_at")
    stall = a.get("lane_stall")
    if isinstance(stall, dict) and stall.get("qts") != qts:
        stall = None
    env = a.get("lane_envelope")
    if isinstance(env, dict):
        qep = _queue_wait_epoch(card)
        if LANE_STALL_MIN <= 0 or not qep \
                or now_ts - qep < LANE_STALL_MIN:
            return ""
        if isinstance(stall, dict) and (
                stall.get("fb_at") or stall.get("parked")):
            return ""   # this epoch already handled
        return _lane_stall_fire(path, card)
    # No envelope — the post-fallback second stall parks once. The
    # marker only exists because _lane_stall_fire wrote it this epoch.
    if not isinstance(stall, dict):
        return ""
    fb_at = int(stall.get("fb_at") or 0)
    if not fb_at or stall.get("parked") \
            or now_ts - fb_at < LANE_STALL_MIN:
        return ""
    stall["parked"] = True
    card["awaiting_action"] = True
    comms_add(card, "chaba",
              f"lane stall: executor=devin fallback also unserved "
              f">{max(1, LANE_STALL_MIN // 60)}m — parked for triage "
              "(card stays claimable; /action do=retry re-arms, "
              "/card-set re-routes)")
    _notify("stalled", card.get("id") or path.stem,
            "lane stall: fallback route unserved — parked")
    return "lane stall fallback parked"


def _lane_stall_fire(path: Path, card: dict) -> str:
    """The once-per-epoch stall repair: 'lane stall' comms, then
    either the executor=devin fallback (queue-staged free_lane
    contract only) or a triage park. Mutates the card; the caller
    saves."""
    a = _ensure_act(card)
    cid = card.get("id") or path.stem
    env = a.get("lane_envelope") or {}
    env_id = str(env.get("id") or env.get("card") or "?")
    mins = max(1, LANE_STALL_MIN // 60)
    host = str(env.get("target_host") or a.get("target_host") or "?")
    ex = str(env.get("executor") or a.get("executor") or "?")
    comms_add(card, "chaba",
              f"lane stall: envelope {env_id} unserved — queued "
              f">{mins}m targeting {host} executor={ex}")
    now_ts = int(time.time())
    qts = a.get("queued_at")

    def park(why: str) -> str:
        a["lane_stall"] = {"qts": qts, "parked": True, "at": now_ts}
        card["awaiting_action"] = True
        comms_add(card, "chaba",
                  f"lane stall: {why} — parked for triage "
                  "(/action do=retry re-arms; /card-set re-routes)")
        _notify("stalled", cid, f"lane stall parked — {why[:120]}")
        return f"lane stall parked ({why[:80]})"

    # The auto fallback fires ONLY for the queue-staged free_lane
    # contract — the classifier's own output. Same hold set
    # lane_envelope_fallback keeps at queue time: paid_frontier is
    # spend routing (human), an author envelope is an author contract
    # (human), an exotic profile or opencode-namespace model pin is
    # lane evidence a devin executor would silently void.
    # _refuse_human_queue's human-owned classes can't reach here —
    # lane must be free_lane and type dispatch for the signature to
    # match, and running/claimed cards are frozen routing (status
    # gate above).
    if str(a.get("type") or "dispatch") != "dispatch":
        return park(f"action.type={a.get('type')!r} not dispatch")
    if str(a.get("lane") or "") != "free_lane":
        return park(f"lane={a.get('lane') or '?'} has no auto fallback")
    if not dr.lane_envelope_queue_staged(card):
        return park("envelope is not queue-staged classifier output")
    prof = dr.card_profile(card)
    if prof and prof not in dr.STAGED_LANE_PROFILES:
        return park(f"agent_profile={prof} is lane evidence")
    model = str(a.get("model") or "").strip()
    if model and not dr.model_valid_for_executor(model, "devin"):
        return park(f"model={model} is opencode-namespace evidence")
    dropped = dr.drop_stale_lane_envelope(a)
    a["executor"] = "devin"
    a["lane_stall"] = {"qts": qts, "fb_at": now_ts}
    comms_add(card, "chaba",
              "lane stall fallback: dropped staged envelope "
              f"({', '.join(dropped) or 'lane_envelope'}) — "
              "executor=devin; the card rejoins the devin claim queue")
    return "lane stall -> executor=devin fallback"


def _manual_escape_epoch(card: dict) -> float:
    """Epoch of the 'classified as manual' comms when it is still the
    newest lifecycle event — 0.0 when a deliberate act (hold, re-queue,
    routing edit, respawn, our own auto-fire) superseded it or no
    classify verdict exists. The OPS-0133 escape only owns a card whose
    queue-time classify is the last word."""
    for c in reversed(card.get("comms") or []):
        t = str((c or {}).get("text") or "")
        if "classified as manual" in t:
            return _at_epoch((c or {}).get("at"))
        if any(m in t for m in _MANUAL_ESCAPE_BLOCKS):
            return 0.0
    return 0.0


def _auto_queue_fires(card: dict) -> int:
    """Auto do=queue attempts this card already spent — the
    AUTO_QUEUE_MARK comms are the durable count (KANBAN_AUTO_QUEUE_MAX
    bounds it; a human re-queue earns a fresh classify epoch)."""
    return sum(1 for c in (card.get("comms") or [])
               if AUTO_QUEUE_MARK in str((c or {}).get("text") or ""))


def _idle_manual_candidates(card_dir: Path | None = None,
                            index_file: Path | None = None) -> list:
    """(path, card) for classifier-manual idle cards — the OPS-0133
    escape cohort: action.status=idle + lane=manual + lane_source
    (classifier-stamped, so re-queue re-classifies instead of hitting
    _refuse_human_queue's author-manual refusal) + the
    'classified as manual' comms still the newest lifecycle event.

    idle isn't in load_dispatch_cards' tracked set, so the dispatch
    index's cached statuses pick the few idle files worth parsing —
    the ~900-file corpus is never re-scanned for this. Index
    unreadable -> [] (the next pass retries; never guess)."""
    card_dir = card_dir or CARD_DIR
    index_file = index_file or INDEX_FILE
    try:
        payload = json.loads(index_file.read_text())
        cards = payload.get("cards") or {}
    except Exception:
        return []
    out = []
    for name, meta in cards.items():
        if not isinstance(meta, dict) or meta.get("status") != "idle":
            continue
        p = card_dir / name
        try:
            card = load_card(p)
        except Exception:
            continue
        a = _act(card)
        if str(a.get("lane") or "") != "manual" \
                or not str(a.get("lane_source") or "").strip() \
                or a.get("runner"):
            continue
        if not _manual_escape_epoch(card):
            continue
        out.append((p, card))
    return out


def auto_queue_fire(cid: str) -> str:
    """Classifier-manual escape shot: POST /action do=queue through the
    REAL door — board-api re-classifies under its flock and every
    guard still applies (_refuse_human_queue, attempt cap, specless
    gap). The AUTO_QUEUE_MARK comment makes the spend durable on the
    card comms. Phase B only — this is network. A transport error or
    an 'already *' race never reached the door — no marker, so the
    next pass retries instead of burning the single shot."""
    resp = api("/action", {"id": cid, "do": "queue", "from": "chaba"})
    if resp.get("error"):
        return f"action failed: {resp['error']}"
    msg = str(resp.get("message") or "?")
    if msg.lower().startswith("already"):
        return msg   # raced a human queue — not our spend, no marker
    api("/comment", {"id": cid, "from": "chaba",
                     "text": f"{AUTO_QUEUE_MARK} — {msg[:300]}"})
    return msg


def finish_one(path: Path, card: dict,
               probe: tuple | None = None) -> str:
    """Phase-A finish (under the lock): cheap status flip only. A clean
    finish defers the git merge to phase B (merge_pending flag).

    `probe` = the phase-A0 survey's (task_id, unit_state, ex_ok, ex_ev,
    session_probe) for this card — systemctl/journalctl/git calls run
    BEFORE the flock so a slow systemd or fat journal never extends the
    hold (2026-11-17 convoy: these probes were the >25s lock holds,
    OPS-0725)."""
    a = _ensure_act(card)
    tid = str(a.get("task_id") or "")
    sess_probe = None
    if probe and probe[0] == tid:
        state, ex_ok, ex_ev = probe[1], probe[2], probe[3]
        sess_probe = probe[4] if len(probe) > 4 else None
    else:
        # card flipped to running between survey and lock — probe now;
        # rare enough to keep inside the lock
        state = unit_state(tid) if tid else "unknown"
        ex_ok = ex_ev = None
    if state in ("active", "activating"):
        return "still running"
    if state == "failed":
        # crashed unit — do NOT mark done or auto-merge: the branch may
        # hold partial work. The dead claim leaves doing: requeue under
        # the attempts cap, else park failed in backlog.
        why = f"{tid} FAILED — see `devin-dispatch logs {tid}`"
        a["result"] = why
        verdict = _fail_or_requeue(card, why)
        comms_add(card, "chaba", f"run failed — {verdict}")
        _notify("fail", card.get("id") or path.stem,
                f"unit failed — {verdict}")
        return "failed"
    # Executor-owned closeout (OPS-1066): tasks run by runner-agent's
    # non-devin executors (jules, opencode, kk_mac_local) own their finish
    # path — the runner's finish_pass calls finish_<executor>_lane for
    # the artifact/verified evidence. This sweeper knows none of that;
    # it used to finish the card first ("no exit record") and the real
    # closeout then bounced off status=done. Defer when the task meta
    # names a runner-owned executor so the claiming runner reports.
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        meta_ex = str(json.loads(
            (taskdir / "meta.json").read_text()).get("executor") or "")
    except Exception:
        meta_ex = ""
    if meta_ex and meta_ex not in ("devin", "devin-dispatch"):
        return f"deferred — executor={meta_ex} closeout is the runner's"
    # Units run under systemd-run --collect: a failed unit is unloaded
    # and is-active can no longer see Result=exit-code — so 'not active'
    # alone is NOT proof of success (the 2026-10-25/26
    # dispatch-empty-closeout-verification-gap burns: 'Failed with
    # result' sessions still recorded 'finished (ok)'). Check the real
    # exit evidence before calling anything finished.
    if ex_ok is None and ex_ev is None:
        ex_ok, ex_ev = (dr.unit_exit_evidence(tid) if tid
                        else (None, "no task_id"))
    if ex_ok is False:
        why = (f"{tid} FAILED ({ex_ev}) — see "
               f"`devin-dispatch logs {tid}`")
        a["result"] = why
        verdict = _fail_or_requeue(card, why)
        comms_add(card, "chaba",
                  f"run failed ({ex_ev}) — {verdict}")
        return "failed"
    if ex_ok is None:
        # unproven exit — not 'ok', but not provably failed either:
        # finish to review and let the close-out/merge-sweep verified
        # gate weigh the deliverable (a killed session can still leave
        # real, mergeable work; verified stays withheld either way —
        # merge_pending_one requires a proven exit for the stamp).
        comms_add(card, "chaba",
                  f"run ended with no exit record ({ex_ev}) — the "
                  "verified gate decides from the deliverable")
    # unit left the active state — treat as finished
    a["status"] = "done"
    a["result"] = f"{tid} finished ({state}) — see `devin-dispatch logs {tid}`"
    card["column"] = "review"
    card.setdefault("review_kind", "verify")  # close-out contract — without it the ssot-optimize gate fails commits repo-wide
    _ensure_claim(card).pop("session", None)
    comms_add(card, "chaba", f"run finished ({state}) → review")
    _notify("finish", card.get("id") or path.stem,
            f"finished ({state}) → review")
    if os.environ.get("KANBAN_AUTOMERGE", "1") != "0":
        a["merge_pending"] = True  # merged outside the lock in phase B
    else:
        for n in session_end_notes(card, sess_probe):
            comms_add(card, "chaba", n)
    return "finished"


def session_probe(card: dict) -> dict:
    """Git-side session facts for session_end_notes — resolved OUTSIDE
    the card flock (session()/dirty_count()/merge_state() are several
    git subprocesses each; the merge_pending_one write-back used to run
    them under the lock, 2026-11-17 convoy)."""
    out = {"session": {}, "dirty": None, "merge": {}}
    try:
        s = dr.session(card)
        out["session"] = s
        if s.get("worktree"):
            out["dirty"] = dr.dirty_count(s["worktree"])
        if s.get("head") and s.get("base_ref"):
            out["merge"] = dr.merge_state(
                s["repo_root"], s["head"], s["base_ref"])
    except Exception:
        pass
    return out


def session_end_notes(card: dict, probe: dict | None = None) -> list:
    """Comms lines for leftover work at session end (merge-guard spec c):
    dirty worktree file count, plus commits not yet in the default branch
    (the same condition the board-api close gate blocks on). `probe` is
    the pre-lock session_probe() result; absent → probed inline (only
    callers already outside the flock should rely on that)."""
    notes = []
    try:
        probe = probe or session_probe(card)
        s = probe.get("session") or {}
        dirty = probe.get("dirty")
        if s.get("worktree") and dirty:
            notes.append(
                f"session end: worktree {s['worktree'].name} dirty — "
                f"{dirty} uncommitted file(s); commit or clean before "
                f"pruning")
        m = probe.get("merge") or {}
        if s.get("head") and s.get("base_ref") \
                and m.get("checked") and not m["ancestor"]:
            notes.append(
                f"session end: {m['unmerged']} commit(s) on "
                f"{s['branch']} not in {s['base_ref']} — close will "
                f"block until merged")
    except Exception:
        pass
    return notes


def _with_lock(fn):
    with LOCK.open("w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        return fn()


def _persist_lane_classification(path: Path, lane: str, lsrc: str,
                                 pick: str | None) -> str:
    """JEV_LANE classification write-back (audit S7): start_pending's
    card was loaded lock-free, so the lane/lane_source/model stamp goes
    through the card flock on a FRESH re-read — a board-api write that
    landed during the unlocked window (author lane/model pin) wins;
    only a still-empty lane is filled."""
    def apply():
        card = load_card(path)
        a = _ensure_act(card)
        if str(a.get("lane") or "").strip():
            return "lane already set — classification not persisted"
        a["lane"] = lane
        a["lane_source"] = str(lsrc or "").split(":", 1)[0] or "claim"
        if pick:
            a["model"] = pick
        save_card(path, card)
        return "lane classification persisted"
    return _with_lock(apply)


UNCLAIM_MARK = "unclaimable by the declared runner fleet"

# Lifecycle Telegram summaries (waiting_cards.reporting): collected
# under the card lock, flushed to board-api /publish in phase B — the
# server-side noise policy debounces; a dead relay never blocks a claim.
_NOTIFY: list = []


def _notify(event: str, cid: str, detail: str = "") -> None:
    _NOTIFY.append((event, cid, detail[:200]))


def _flush_notify() -> None:
    pending, _NOTIFY[:] = _NOTIFY[:], []
    for event, cid, detail in pending:
        wc.notify_lifecycle(PUBLISH_API, cid, event, detail, host=HOST)


def _last_chaba_flag(card: dict, mark: str) -> str:
    """Most recent chaba comms line containing `mark`, '' when none —
    the card's comms are the debounce store for flag/defer notes."""
    c = _last_chaba_flag_comm(card, mark)
    return str(c.get("text") or "") if c else ""


def _last_chaba_flag_comm(card: dict, mark: str) -> dict | None:
    """Most recent chaba comms entry containing `mark` — callers that
    need the `at` age (defer debounce) use this; text-only callers keep
    _last_chaba_flag."""
    for c in reversed(card.get("comms") or []):
        if c.get("from") == "chaba" and mark in (c.get("text") or ""):
            return c
    return None


DEFER_NOTE_SECS = int(os.environ.get("KANBAN_DEFER_NOTE_SECS", "21600"))


def _defer_norm(text: str) -> str:
    """Volatile metrics stripped for defer debounce — 'load/core 1.38'
    vs '2.76' is the same defer (OPS-1314)."""
    return re.sub(r"\d+(?:\.\d+)?", "#", text)


def _defer_note(path: Path, card: dict, reason: str) -> bool:
    """Per-host defer comms — the served-side twin of runner-agent's
    note_defer: 'this host saw it and declined' lands on the card, not
    just in the unit journal (the 2026-11-07 ops0790 starve was
    invisible for ~3h because skips lived only in logs). Debounced on
    the card's own comms: an unchanged reason is not re-logged. Comms
    only — one host's refusal is not a fleet verdict, so no
    awaiting_action."""
    text = f"{HOST} defers: {reason}"[:500]
    last = _last_chaba_flag_comm(card, f"{HOST} defers:")
    if last:
        try:
            age = (datetime.now() - datetime.strptime(
                str(last.get("at") or ""),
                "%Y-%m-%d %H:%M")).total_seconds()
        except Exception:
            age = DEFER_NOTE_SECS + 1
        if _defer_norm(str(last.get("text") or "")) == _defer_norm(text) \
                and age < DEFER_NOTE_SECS:
            return False
    comms_add(card, "chaba", text)
    save_card(path, card)
    return True


def _flag_unclaimable(path: Path, card: dict, fleet: dict) -> str:
    """Fleet-level starvation flag (dispatch-claim-eligibility-
    visibility): a queued card no declared runner can serve writes WHY
    to the card — chaba comms + awaiting_action — so Ada/triage sees
    it and fixes labels or re-routes instead of the queue starving
    silently. -> 'new' (flag written this pass), 'present' (same flag
    already on the card — debounced), '' (declared fleet may serve it).
    A cleared flag with unchanged reasons stays cleared (triage
    dismissed it)."""
    reasons = dr.unsatisfiable_reasons(card, fleet=fleet,
                                       local_host=HOST,
                                       push_probe=_push_probe_cache_only)
    if not reasons:
        return ""
    text = (f"{UNCLAIM_MARK}: " + "; ".join(reasons)
            + " — fix action.labels/host pins or teach a runner the "
              "capability (card dispatch-claim-eligibility-visibility)"
            )[:500]
    if _last_chaba_flag(card, UNCLAIM_MARK) == text:
        return "present"
    comms_add(card, "chaba", text)
    card["awaiting_action"] = True
    save_card(path, card)
    print(f"{card['id']}: UNCLAIMABLE — {'; '.join(reasons)}")
    return "new"


# Keyword lane classifier (jev-pilot Phase 2, 2026-10-25). Deterministic,
# validated 23/23 on corpus + held-out cards (evals/results/jev/).
# Canonical copy lives in dispatch_repos — aliases kept for importlib
# consumers (tests, evals scripts).
LANE_KW = dr.LANE_KW
LANE_COMPARE = dr.LANE_COMPARE
classify_lane = dr.classify_lane

def start_pending(path: Path) -> str:
    """Phase B: devin-dispatch start (slow, no lock), then write back."""
    card = load_card(path)  # read-only peek for spec/task build
    a = _ensure_act(card)
    repo = str(a.get("repo") or "chaba")
    task = build_task(card)
    ex = str(a.get("executor") or "").strip()
    lane = str(a.get("lane") or "")
    # An explicit executor is itself the routing decision — lane
    # classification stays out (executor=devin pins the devin path and
    # keeps action.model as the native devin id it declared).
    cls = None
    if not lane and JEV_LANE and not ex:
        lane, lsrc, _conf = classify_lane(card, with_detail=True)
        if lane:
            a["lane"] = lane
            # classifier output carries provenance so a re-queue
            # re-evaluates it — a bare stamp reads as an author pin
            # forever (devin-lane-cheap-ops-reroute)
            a["lane_source"] = str(lsrc or "").split(":", 1)[0] or "claim"
            # Persist the executor-aware cheapest model too, so ANY
            # claimer (runner-agent reads action.model) routes to the
            # right lane — the env-only path never reached remote
            # runner-agents (model-chain probe OPS-0836, 2026-10-25).
            # This dispatcher only launches devin, so the pick is the
            # devin-native id — litellm/* aliases belong to the
            # opencode/proxy executor and never reach action.model here
            # (devin-executor-model-routing; paid_frontier has no devin
            # pick -> stays gated, executor default).
            pick = dr.lane_model(lane, "devin")
            if pick:
                a["model"] = pick
            cls = (lane, lsrc, pick)
    if cls:
        # Audit S7: the card above was loaded lock-free — persisting
        # the classification here must go through the card flock on a
        # fresh re-read, or it is a read-modify-write stomp vs
        # board-api writes that landed during the unlocked window.
        _persist_lane_classification(path, *cls)
    if lane == "manual":
        return "manual lane — not dispatched (Tony's hands)"
    env = dict(os.environ)
    # Provider/executor namespaces must match
    # (dispatch-model-pick-executor-mismatch + devin-executor-model-
    # routing): a litellm/* model id on the devin CLI is a guaranteed
    # 'Unknown model' exit — drop it to the executor default rather
    # than launch a dead session. This dispatcher only serves devin.
    exr = ex or "devin"
    model = str(a.get("model") or "")
    if model and not dr.model_valid_for_executor(model, exr):
        model = ""
    if not model:
        model = dr.lane_model(lane, exr)  # cheapest lane, ns-aware
    if model:
        env["DISPATCH_MODEL"] = model  # -> devin --model
    # Executor-contract context for the launcher's task meta + usage:
    # the card that declared it, the resolved executor/provider, and the
    # profile id — devin-dispatch._meta_write persists them.
    env["DISPATCH_CARD"] = card.get("id") or path.stem
    env["DISPATCH_EXECUTOR"] = exr
    env["DISPATCH_PROVIDER"] = dr.model_provider(model) or "devin"
    if dr.card_profile(card):
        env["DISPATCH_PROFILE"] = dr.card_profile(card)
    if a.get("target_host"):
        env["DISPATCH_TARGET_HOST"] = str(a["target_host"])
    # OPS-2527 fleet devin semaphore: acquire the lease BEFORE the
    # devin-dispatch launch — the card is already marked 'starting'
    # (phase A burned its attempt under the lock where no network is
    # allowed), so a deny reverts it honestly in _lane_defer_revert:
    # attempts -1, status re-queued, no retry budget spent on a gate
    # that never launched anything. The A0 slot pre-filter makes this
    # the rare race path (another host took the last slot meanwhile).
    cid = card.get("id") or path.stem
    granted, why = devin_lane_acquire(cid)
    if not granted:
        return _lane_defer_revert(path, cid, why)
    started = time.time()
    launch_err = ""
    try:
        r = sh([DISPATCH, "start", repo, task], timeout=120, env=env)
    except Exception as e:
        # timeout/OSError — cmd_start systemd-runs the unit BEFORE it
        # echoes the task id, so a slow fetch/worktree/preflight can
        # strand a LIVE session whose id we never saw (audit S2). An
        # uncaught raise here used to kill the whole drain pass.
        r = None
        launch_err = f"{type(e).__name__}: {e}"
    if r is None or r.returncode != 0 or not (r.stdout or "").strip():
        # Recover the task id from the task dir before failing the
        # claim — requeueing a card whose session is actually running
        # double-launches it on the next pass. Any post-mkdir crash
        # leaves prompt.txt ('kanban card <cid>' rail) or meta.json
        # (card field) naming this card; a pre-mkdir crash left
        # nothing and is safe to requeue.
        tid = _recover_task_id(cid, started)
        if tid:
            r = subprocess.CompletedProcess(
                DISPATCH, 0, stdout=tid + "\n", stderr="")
            launch_err = ""
        elif r is None:
            # nothing launched that we can find — free the lease
            # (network stays outside the card flock) and run the
            # dead-claim lifecycle instead of dying mid-'starting'.
            devin_lane_release(cid, ok=False)
            return _start_crash_revert(path, cid, launch_err)
        # rc!=0 / empty-stdout with no recoverable task dir: the failed
        # result stands — apply() fails the claim honestly (no more
        # IndexError on stdout[-1]).

    def apply():
        card = load_card(path)  # re-read — API may have touched the card
        a = _ensure_act(card)
        # Ownership guard (audit S1): devin-dispatch start ran ~120s
        # unlocked — a held/retried/reclaimed card must not be
        # overwritten with this attempt's running stamp. Same rule
        # _lane_defer_revert already applies.
        if a.get("status") != "starting" or a.get("runner") != HOST:
            return "claim moved on — write-back skipped"
        out_lines = r.stdout.strip().splitlines()
        task_id = out_lines[-1].strip() if out_lines else ""
        if r.returncode != 0 or not task_id:
            detail = (r.stderr or r.stdout or "").strip()[:300]
            why = (f"dispatch failed: {detail}" if detail
                   else "dispatch failed: empty output")
            a["result"] = why
            verdict = _fail_or_requeue(card, why)
            comms_add(card, "chaba",
                      f"dispatch failed — {verdict}: {why[:160]}")
            save_card(path, card)
            return "dispatch failed"
        a["status"] = "running"
        a["task_id"] = task_id
        a["runner"] = HOST
        _ensure_claim(card)["session"] = task_id
        card["claim"]["since"] = now()
        blurb = dr.executor_blurb(card)
        comms_add(card, "chaba",
                  f"dispatched {task_id} on {repo}"
                  + (f" ({blurb})" if blurb else ""))
        _notify("start", card.get("id") or path.stem,
                f"dispatched {task_id} on {repo}")
        if LAST_PRIMER_LINES or LAST_GOOD_LINES:
            msg = f"primer injected {len(LAST_PRIMER_LINES)} lesson(s)"
            if LAST_PRIMER_LINES:
                msg += ": " + "; ".join(
                    l[:80] for l in LAST_PRIMER_LINES)
            if LAST_GOOD_LINES:
                msg += (" | good: " + "; ".join(
                    l[:80] for l in LAST_GOOD_LINES))
            comms_add(card, "chaba", msg)
        save_card(path, card)
        return f"dispatched {task_id}"
    out = _with_lock(apply)
    if out == "dispatch failed" or (
            out == "claim moved on — write-back skipped"
            and r is not None and r.returncode != 0):
        # lease release stays OUTSIDE the card flock — the semaphore
        # POST is network, and network under the lock is the 2026-11-17
        # convoy rule. Idempotent/no-op when acquire failed open.
        # 'claim moved on' + rc==0 means a session DID launch for a
        # card another owner now manages — the lease stays (TTL-bound)
        # rather than freeing a slot a live session still occupies.
        devin_lane_release(cid, ok=False)
    return out


def _recover_task_id(cid: str, since: float) -> str:
    """Task id for a devin-dispatch start that crashed/timed out AFTER
    cmd_start created the task dir — prompt.txt carries the
    'kanban card <cid>' rail, meta.json the card field. Returns ''
    when nothing new claims this card (the safe requeue case)."""
    root = Path(os.environ.get(
        "DISPATCH_DIR",
        str(Path.home() / ".local/share/devin-dispatch"))) / "tasks"
    try:
        dirs = [d for d in root.iterdir() if d.is_dir()]
    except OSError:
        return ""
    for d in dirs:
        for probe in (d / "meta.json", d / "prompt.txt"):
            try:
                if probe.stat().st_mtime < since - 1:
                    continue
                text = probe.read_text(errors="replace")
            except (OSError, ValueError):
                continue
            if probe.name == "meta.json":
                try:
                    if str(json.loads(text).get("card") or "") == cid:
                        return d.name
                except Exception:
                    pass
            elif f"kanban card '{cid}'" in text:
                return d.name
    return ""


def _start_crash_revert(path: Path, cid: str, err: str) -> str:
    """Phase-B launch crash (devin-dispatch start raised — timeout,
    OSError, audit S2): the card sits 'starting' with its attempt
    already burned. Route it through the standard dead-claim lifecycle
    — _fail_or_requeue requeues under the cap or parks failed — instead
    of leaving 'starting' for the next pass to burn attempts+1 and
    possibly double-launch."""
    def apply():
        card = load_card(path)  # re-read — API may have touched it
        a = _ensure_act(card)
        if a.get("status") != "starting" or a.get("runner") != HOST:
            return "claim moved on — nothing to revert"
        why = f"dispatch start crashed: {err[:200]}"
        a["result"] = why
        verdict = _fail_or_requeue(card, why)
        comms_add(card, "chaba",
                  f"dispatch start crashed — {verdict}: {err[:160]}")
        save_card(path, card)
        return "dispatch start crashed"
    return _with_lock(apply)


def _lane_defer_revert(path: Path, cid: str, why: str) -> str:
    """Phase-B devin-lane deny (OPS-2527): phase A already mark_start'ed
    the card — attempt burned, status 'starting', runner=HOST. Hand it
    back honestly instead of launching anyway or failing the claim:
    attempts -1 (the gate never ran a session, so it isn't an attempt),
    status re-queued, claim fields cleared, column back to backlog,
    debounced defer note for the board. Next pass re-claims when the
    semaphore grants — hold/stagger/cap all self-expire."""
    def apply():
        card = load_card(path)  # re-read — API may have touched it
        a = _ensure_act(card)
        if a.get("status") != "starting" or a.get("runner") != HOST:
            return "claim moved on — nothing to revert"
        a["attempts"] = max(0, int(a.get("attempts") or 0) - 1)
        a["status"] = "queued"
        dr.stamp_queued(a)
        a.pop("runner", None)
        a.pop("task_id", None)
        _ensure_claim(card).pop("session", None)
        if card.get("column") == "doing":
            card["column"] = "backlog"
        _defer_note(path, card, f"fleet devin-lane gate: {why}")
        save_card(path, card)
        return f"devin-lane deferred — {why[:120]}"
    return _with_lock(apply)


def merge_pending_one(path: Path) -> str:
    """Phase B: close-out (checkpoint + push + goals gate + auto-merge;
    slow, no lock), then write back."""
    try:
        res = dr.close_out(load_card(path))
    except Exception as e:
        res = {"merged": False, "error": str(e)}
    # card dispatch-worktree-gc — remove the session worktree+branch once
    # the head is provably on origin (never dirty/unmerged; runs outside
    # the card lock like the merge itself)
    gc_notes = dr.gc_session(res)
    # exit evidence for the verified stamp — probed OUTSIDE the lock
    # (systemctl/journalctl are the slow part, same rule as the merge).
    ex_ok, ex_ev = dr.unit_exit_evidence(
        str(((res.get("session") or {}).get("task_id")) or ""))
    # session_end_notes' git probes — likewise surveyed before the
    # write-back lock, not inside it.
    sess_probe = session_probe(load_card(path))

    def apply():
        card = load_card(path)
        a = _act(card)
        # Ownership guard (audit S4): close_out ran for minutes
        # unlocked — a mid-merge do=retry/hold re-queued the card and
        # cleared merge_pending; stamping this attempt's verified/merge
        # state onto the NEW cycle would corrupt it. Only the
        # done+merge_pending state this pass set may be written back
        # (merge-sweep's own stamp/requeue clears the marker first and
        # correctly bails here too).
        if a.get("status") != "done" or not a.get("merge_pending"):
            return "claim moved on — merge write-back skipped"
        a.pop("merge_pending", None)
        if res.get("merged"):
            # verified = "the dispatch delivered": a merge whose session
            # FAILED or left no exit record still withholds the stamp —
            # merge-sweep's gate then holds it for a human instead of
            # auto-closing (dispatch-empty-closeout-verification-gap).
            if ex_ok is True:
                a["verified"] = True
                # close-the-loop (ada-dispatch-approve-button): the
                # verdict Tony approved for must reach him — milestone
                # routes to Telegram via /publish
                _notify("verified", card.get("id") or path.stem,
                        "merged + verified — auto-close follows")
            else:
                comms_add(
                    card, "chaba",
                    f"merged but verified withheld — unit exit "
                    f"{'failed' if ex_ok is False else 'unproven'} "
                    f"({ex_ev}); merge-sweep's gate will review")
                _notify("unverified", card.get("id") or path.stem,
                        f"merged but verified withheld "
                        f"({'failed' if ex_ok is False else 'unproven'} "
                        f"exit) — held for review")
        elif res.get("conflicts") or res.get("test_failures") \
                or res.get("shadows") or (
                res.get("gate") and not res["gate"]["ok"]):
            a["verified"] = False  # checked and NOT verified
            # Review feedback loop: conflicts/goal-failures requeue the
            # card with the failure evidence (RETRY_RAILS carries it into
            # the next session) until action.max_attempts is reached.
            # attempts is counted at claim time (mark_start) — requeue
            # while attempts_used < max_attempts (max_attempts = total
            # dispatches incl. retries; mirrors merge-sweep fail_attempt).
            att = int(a.get("attempts") or 0)
            max_att = dr.dispatch_attempt_cap(card)
            if (os.environ.get("KANBAN_AUTORETRY", "1") != "0"
                    and att < max_att):
                why = ("; ".join(dr.close_out_notes(res)) or
                       "merge/goals failed")[:280]
                a["last_failure"] = why
                a["status"] = "queued"
                dr.stamp_queued(a)
                a.pop("runner", None)
                a.pop("task_id", None)
                # requeued = claimable, not in-flight — the card goes
                # back to backlog, not sitting in doing/review
                if card.get("column") in ("doing", "review"):
                    card["column"] = "backlog"
                comms_add(card, "chaba",
                          f"auto-retry queued (attempt {att + 1}/"
                          f"{max_att}): {why} (column -> backlog)")
                _notify("fail", card.get("id") or path.stem,
                        f"merge/goals failed — auto-retry "
                        f"{att + 1}/{max_att}")
                ops_event(
                    f"kanban-dispatch auto-retry `{card.get('id') or path.stem}` "
                    f"(attempt {att + 1}/{max_att}) on {HOST}: {why}")
        elif not res.get("noop"):
            # transient close-out outcome — push race exhausted, fetch
            # error, session refs gone. The session branch may sit
            # unmerged on origin; merge_pending STAYS SET as the
            # durable 'merge not confirmed' marker. merge-sweep's
            # verified stamp / requeue clears it and its origin
            # dispatch/* reconcile owns the landing
            # (dispatch-merge-reconcile). noop sessions produced
            # nothing to merge — no marker.
            a["merge_pending"] = True
        for n in dr.close_out_notes(res):
            comms_add(card, "chaba", n)
        for n in gc_notes:
            comms_add(card, "chaba", n)
        for n in session_end_notes(card, sess_probe):
            comms_add(card, "chaba", n)
        if not res.get("merged") and not res.get("noop"):
            _notify("fail", card.get("id") or path.stem,
                    f"close-out merge failed: "
                    f"{str(res.get('error') or res.get('skipped') or '')[:120]}")
        save_card(path, card)
        if res.get("noop"):
            return "noop"
        return ("merged" if res.get("merged")
                else f"merge: {res.get('error') or res.get('skipped') or res}")
    return _with_lock(apply)


def claim_pass_gate(pol: dict, pf_env: dict) -> str:
    """'' when this pass may claim, else the blocking gate's reason —
    load, kill switch, quiet hours, waiting-cards preflight, provider
    rate-limit cooldown, in main()'s order. Shared with verdict_pass()
    so /ready reports the same pass-level reason a claim would hit."""
    if overloaded():
        return f"load gate: load5/cpu > {MAX_LOAD_PC}"
    kill = Path(pol.get("kill_switch") or "/tmp/no-kanban-dispatch")
    if kill.exists():
        return f"kill switch {kill} present"
    if in_quiet_hours(pol.get("quiet_hours") or ""):
        return f"quiet hours {pol.get('quiet_hours') or ''}"
    pf_fails = wc.preflight({"recoverability": "R0"}, pf_env)
    if pf_fails:
        return "waiting-cards preflight: " + "; ".join(pf_fails)
    rl = ratelimit_reason()
    if rl:
        return rl
    # OPS-2527: the fleet devin semaphore is the pass-level gate for
    # the hold/stagger/cap reasons the local cooldown can't see — a
    # fleet brake armed by ANY host binds here even after this host's
    # local window expired, and the staggered release keeps the whole
    # queue from claiming in the same second. Advisory/fail-open.
    return devin_lane_gate_reason()


def _claim_epoch(card: dict) -> int:
    """claim.since ('%Y-%m-%d %H:%M' ICT) -> epoch for the /ready active
    list; 0 when absent/unparseable (board-api stamps receipt time)."""
    c = card.get("claim")
    s = str(c.get("since") or "") if isinstance(c, dict) else ""
    try:
        return int(datetime.strptime(
            s, "%Y-%m-%d %H:%M")
            .replace(tzinfo=timezone(timedelta(hours=7))).timestamp())
    except Exception:
        return 0


def _verdict_reason(card: dict, ctx: dict) -> str:
    """'' when this dispatcher would claim `card` now, else the gate that
    stops it. Mirrors the queued-card gate order in main() (pass gates
    -> autonomy -> retry cap -> pins -> type/lane/executor -> labels ->
    push guard -> waiting-cards -> foreign claim -> host cap) so /queue's
    blocked projection matches what a pass would do. Read-only: none of
    the claim loop's flag/defer/save side effects run here."""
    a = _act(card)
    # mirrors the claim loop's column scope (KNB-0036): a stale queued
    # flag on a done/review card is off-queue, whatever else passes
    if card.get("column") not in ("backlog", "doing"):
        return (f"column {card.get('column') or '(unset)'} — "
                "off the claim queue")
    if ctx["pass_reason"]:
        return ctx["pass_reason"]
    ctier = TIER_ORDER.get(str(card.get("autonomy") or ""), -1)
    if ctier > ctx["max_tier"]:
        return f"autonomy t{ctier} > policy max t{ctx['max_tier']}"
    attempt_cap = min(ctx["retry_cap"], dr.dispatch_attempt_cap(card))
    if int(a.get("attempts") or 0) >= attempt_cap:
        return f"retry cap {attempt_cap} reached"
    pinned = a.get("host")
    if pinned and dr.canon_host(pinned) != dr.canon_host(HOST):
        return f"host-pinned to {pinned}"
    blocker_id = card.get("blocked_by")
    if blocker_id and not _blocker_released(blocker_id):
        return f"blocked_by {blocker_id}"
    if (a.get("type") or "dispatch") != "dispatch":
        return f"action.type {a.get('type')!r} not dispatchable"
    lane = str(a.get("lane") or "").strip()
    if lane == "manual":
        return "lane=manual (Tony's hands)"
    if lane in ("jules", "nlm_batch", "hermes"):
        return f"remote lane {lane} — not a devin claim"
    ex = str(a.get("executor") or "").strip()
    if ex and ex != "devin":
        why = ("not a known executor" if ex not in dr.EXECUTORS
               else "Tony's hands — never claimed" if ex == "manual"
               else f"routes to the {ex} executor, not devin")
        return f"executor={ex} ({why})"
    # OPS-2612: a staged lane_envelope whose executor disagrees with the
    # card's routing is stale classifier output — check BEFORE the
    # opencode-bound skip so a contradictory card reports the real
    # reason (executor=devin + opencode envelope = routing conflict).
    conflict = dr.lane_envelope_conflict(card)
    if conflict:
        return conflict
    if not ex and isinstance(a.get("lane_envelope"), dict):
        # a staged lane_envelope is opencode-bound by definition
        # (kanban-free-lane-routing-contract) — this dispatcher only
        # runs devin claims, so it must not steal the card even when
        # the author left executor unset
        return "staged lane_envelope — routes to the opencode executor"
    th = str(a.get("target_host") or "").strip()
    if th and th != HOST:
        return f"target_host={th}"
    needs = set(a.get("labels") or [])
    if needs and not needs <= MY_LABELS:
        return f"missing labels {sorted(needs - MY_LABELS)}"
    repo = str(a.get("repo") or "chaba")
    if not push_capable(repo):
        return (f"push guard: cannot push {dr.canon_repo(repo)} "
                "from this host")
    env = dict(ctx["pf_env"], claimed=ctx["inflight"], cap=HOST_CAP)
    wv = wc.evaluate(card, env=env, push_probe=push_capable)
    if wv["never"] or (WAITING_GATE == "strict" and not wv["eligible"]):
        return ("waiting-cards gate: "
                + ("; ".join(wv["reasons"])[:200] or "ineligible"))
    if a.get("runner") and a["runner"] != HOST:
        return f"claimed on {a['runner']}"
    if ctx["inflight"] >= HOST_CAP:
        return f"host cap {HOST_CAP} ({ctx['inflight']} in flight)"
    return ""


def verdict_pass() -> None:
    """/ready report — this dispatcher's claimability verdict for every
    queued card plus its in-flight claims (KNB-1007 follow-up: tony-dell
    claims via kanban-dispatch, which never posted, so GET /queue's
    hosts map omitted the fleet's highest-cap claimer and queued cards
    showed 'unreported'). Runs every pass, even when gates block
    claiming — the projection needs 'why waiting' exactly then.
    Debounced by payload hash, forced every READY_FORCE_S; never fails
    the claim pass."""
    try:
        pol = load_policy()
        pf_env = wc.local_env(host=HOST, path=REPO)
        pass_reason = claim_pass_gate(pol, pf_env)
        loaded = load_dispatch_cards()
        # verdicts cover every queued card — a foreign-runner claim gets
        # its 'claimed on <host>' reason, matching the claim loop; only
        # the active list is host-scoped.
        queued = [(p, c) for p, c in loaded
                  if _act(c).get("status") == "queued"]
        active_cards = [(p, c) for p, c in loaded
                        if _act(c).get("status") in ("starting",
                                                     "running")
                        and _act(c).get("runner") in (None, "", HOST)]
        # fresh unit count — phase A0's active_base predates this pass's
        # own starts, so it would undercount inflight at verdict time
        inflight = active_tasks() + sum(
            1 for _p, c in active_cards
            if _act(c).get("status") == "starting")
        ctx = {"pass_reason": pass_reason,
               "max_tier": TIER_ORDER.get(
                   str(pol.get("max_autonomy") or "t3"), 3),
               "retry_cap": int(pol.get("retries_per_card") or 2),
               "pf_env": pf_env, "inflight": inflight}
        verdicts = {}
        for _p, c in queued:
            cid = c.get("id")
            if not cid:
                continue
            reason = _verdict_reason(c, ctx)
            verdicts[cid] = {"ok": not reason, "reason": reason}
        active = [{"id": c.get("id") or p.stem,
                   "unit": str(_act(c).get("task_id") or ""),
                   "at": _claim_epoch(c)}
                  for p, c in active_cards]
        h = hashlib.sha1(json.dumps(
            {"v": verdicts,
             "a": sorted(x["id"] for x in active)},
            sort_keys=True).encode()).hexdigest()
        last = {}
        try:
            last = json.loads(READY_REPORT.read_text())
        except Exception:
            pass
        if last.get("hash") == h and \
                time.time() - (last.get("at") or 0) < READY_FORCE_S:
            return
        resp = api("/ready",
                   {"host": HOST, "verdicts": verdicts,
                    "active": active})
        if resp.get("error"):
            print(f"warn: /ready report failed: {resp['error']}")
            return
        READY_REPORT.parent.mkdir(parents=True, exist_ok=True)
        READY_REPORT.write_text(
            json.dumps({"hash": h, "at": time.time()}))
    except Exception as e:
        print(f"warn: verdict_pass failed: {e}")


def _run_mutex():
    """Whole-run mutex (audit S10): a manual `kanban-dispatch.py`
    overlapping the timer pass can both phase-A claim the same
    'starting' card — mark_start is not idempotent across processes
    (attempts+1, two devin-dispatch starts; the unit-id differs so
    systemd's same-unit skip doesn't help). Non-blocking flock: the
    loser gets None and exits; the winner's pass covers the queue.
    Caller holds the returned file for the run's duration."""
    lf = RUN_LOCK.open("w")
    try:
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lf.close()
        return None
    return lf


def main() -> int:
    # S10 run mutex — held for the whole pass (phase A claim + phase B
    # starts/merges); released when this frame's local drops at return.
    run_lf = _run_mutex()
    if run_lf is None:
        print("another kanban-dispatch pass holds the run lock — exiting")
        return 0
    starts, merges, remote = [], [], []
    lane_releases = []  # (cid, ok) — devin-lane lease frees, flushed
                        # in phase B: the release POST is network and
                        # network under the card flock is the convoy
                        # rule (finish_one runs inside it)
    changed = False
    # Phase A0 — lock-free: every probe that used to run under the card
    # flock (systemctl/journalctl per running card, git push --dry-run,
    # SSOT fleet parse, env preflight). Stacked across cards they were
    # the >25s holds that 503'd board-api writes (2026-11-17 convoy,
    # OPS-0725). Everything below is read-only on shared state.
    pol = load_policy()
    budget = int(pol.get("sessions_per_day") or 0)
    state_file = Path(pol.get("state_file")
                      or "/tmp/kanban-dispatch-state.json")
    max_tier = TIER_ORDER.get(str(pol.get("max_autonomy") or "t3"), 3)
    retry_cap = int(pol.get("retries_per_card") or 2)
    # Pass-level claim gates (load, kill switch, quiet hours,
    # waiting-cards preflight, provider rate-limit) — shared with
    # verdict_pass() so /ready reports the same reason.
    pf_env = wc.local_env(host=HOST, path=REPO)
    pass_reason = claim_pass_gate(pol, pf_env)
    can_claim = not pass_reason
    if pass_reason:
        print(f"{pass_reason} — not claiming")
    # Declared fleet claim surface for the unclaimable flag — parsed
    # once per pass; {} when the SSOT is unreadable (never flags).
    try:
        fleet = dr.fleet_capabilities()
    except Exception:
        fleet = {}
    active_base = active_tasks()
    # OPS-2527: fleet devin-lane slots for this pass — how many NEW
    # leases the semaphore will still grant (None = ungated). The
    # per-claim acquire in start_pending stays authoritative; this is
    # the pre-filter that keeps mark_start from burning attempts on
    # cards the cap would deny a moment later.
    lane_slots = devin_lane_slots()
    # Probe survey for cards currently 'running' on THIS host:
    # unit_state (systemctl is-active), exit evidence (systemctl show /
    # journalctl) and the git session probe — finish_one consumes them
    # inside the flock instead of spawning under it. Cards that flip to
    # running between survey and lock take the inline fallback.
    prescan = load_dispatch_cards()
    unit_survey = {}
    for _p, _c in prescan:
        _a = _act(_c)
        if _a.get("status") != "running" \
                or (_a.get("runner") and _a["runner"] != HOST):
            continue
        _tid = str(_a.get("task_id") or "")
        _st = unit_state(_tid) if _tid else "unknown"
        _ex = (dr.unit_exit_evidence(_tid)
               if _tid and _st not in ("active", "activating")
               else (None, "not surveyed"))
        # rate-limit survey (dispatch-runner-resilience): a unit that
        # just died on a provider 429 arms the claim cooldown — lock-
        # free here, never inside the card flock.
        if _tid and _st not in ("active", "activating") \
                and _ex[0] is not True:
            try:
                ratelimit_scan_task(_tid)
            except Exception:
                pass  # a journal hiccup must not break the survey
        # session_end_notes git probes — only needed on the no-automerge
        # finish path (merge_pending_one surveys its own)
        _sess = session_probe(_c) \
            if os.environ.get("KANBAN_AUTOMERGE", "1") == "0" else None
        unit_survey[_tid] = (_tid, _st, _ex[0], _ex[1], _sess)
    # OPS-2527 presence heartbeat: report this host's RUNNING devin
    # claims (task_id stamped = a session actually launched) so the
    # fleet semaphore refreshes their leases and counts them against
    # the cap. 'starting' cards are deliberately excluded — no session
    # exists yet and a presence-created lease would let their own
    # acquire refresh past the gate. Same host+runner filter as the
    # /ready active list; lease keys are (host,cid) so a session also
    # claimed via runner-agent counts once, not twice.
    try:
        _lane_active = []
        for _p2, _c2 in prescan:
            _a2 = _act(_c2)
            if _a2.get("status") != "running":
                continue
            if _a2.get("runner") not in (None, "", HOST):
                continue
            _tid2 = str(_a2.get("task_id") or "")
            if not _tid2:
                continue
            _cid2 = _c2.get("id") or _p2.stem
            _lane_active.append({"key": _cid2, "card": _cid2,
                                 "unit": _tid2[:160]})
        devin_lane_presence(_lane_active)
    except Exception as e:
        print(f"warn: devin-lane presence failed: {e}")
    # Warm the push-probe cache for every repo in play — the claim gates
    # inside the lock then read cache, never the 45s network probe.
    for _p, _c in prescan:
        push_capable(str((_act(_c)).get("repo") or "chaba"))
    # Classifier-manual escape candidates (OPS-0133, ops-dispatch-
    # lane-health): idle cards aren't in load_dispatch_cards' tracked
    # set, so the index's cached statuses pick the few idle files worth
    # parsing — lock-free reads only; the /action fires are phase B.
    manual_cands = _idle_manual_candidates() \
        if MANUAL_QUEUE_MIN > 0 else []
    # Phase A — under the lock: cheap card mutations only (no network/git).
    with LOCK.open("w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        claimed = 0
        # Priority-aware drain (card dispatch-priority-order): claimable
        # queued cards are visited starved-first -> priority rank ->
        # oldest `updated`; all other cards keep filename order. The
        # gates below still filter per card — order never overrides
        # eligibility.
        loaded = load_dispatch_cards()
        # KNB-0036 follow-through: the claim queue is column-scoped — a
        # stale queued/starting flag on a done/review card is off-queue
        # (no claim, no fleet-gap flag, no defer note). 'doing' stays
        # in: a re-queued card can sit there between claim and finish.
        queued = [pc for pc in loaded if (
            (_act(pc[1])).get("status") in ("queued", "starting")
            and pc[1].get("column") in ("backlog", "doing"))]
        queued.sort(key=lambda pc: dr.claim_sort_key(
            pc[1], starve_hours=STARVE_HOURS))
        rest = [pc for pc in loaded if (
            (_act(pc[1])).get("status")
            not in ("queued", "starting"))]
        for p, card in queued + rest:
            a = _act(card)
            st = a.get("status")
            if st == "queued":
                # lane-health stall sweep (ops-dispatch-lane-health):
                # staged-envelope stalls get their one-per-epoch
                # executor=devin fallback here — routing repair runs
                # even when claim gates are closed and never claims.
                msg = lane_stall_check(p, card, retry_cap)
                if msg:
                    save_card(p, card)
                    changed = True
                    print(f"{card.get('id') or p.stem}: {msg}")
                    a = _act(card)
                    st = a.get("status")
            if st in ("queued", "starting"):  # 'starting' = crashed mid-start
                if not can_claim:
                    continue
                ctier = TIER_ORDER.get(str(card.get("autonomy") or ""), -1)
                if ctier > max_tier:
                    print(f"{card['id']}: autonomy t{ctier} > policy max "
                          f"t{max_tier} — never claimed")
                    continue
                if budget and claims_today(state_file) + claimed >= budget:
                    print(f"{card['id']}: daily session budget {budget} hit")
                    continue
                attempt_cap = min(retry_cap, dr.dispatch_attempt_cap(card))
                if int(a.get("attempts") or 0) >= attempt_cap:
                    a["status"] = "held"
                    if card.get("column") == "doing":
                        card["column"] = "backlog"
                    comms_add(card, "chaba",
                              f"dispatch parked after {a['attempts']} attempts "
                              f"(cap {attempt_cap}) — "
                              "/action do=retry re-arms it")
                    _stamp_cap_park(card)
                    save_card(p, card)
                    changed = True
                    print(f"{card['id']}: parked (retry cap)")
                    continue
                pinned = a.get("host")
                if pinned and dr.canon_host(pinned) != dr.canon_host(HOST):
                    if _flag_unclaimable(p, card, fleet) == "new":
                        changed = True
                    else:
                        print(f"{card['id']}: skipped — host-pinned to "
                              f"{pinned}")
                    continue  # pinned to another host's dispatcher
                blocker_id = card.get("blocked_by")
                if blocker_id and not _blocker_released(blocker_id):
                    continue  # dependency not done yet
                if (a.get("type") or "dispatch") != "dispatch":
                    # queue-type-starvation-guard: a queued card we can
                    # never claim must say so in the log — the 2026-10-13
                    # zombie-sweep found 6 of these silently starved for
                    # days (board-invariants Q1 alerts the persistent ones)
                    if _flag_unclaimable(p, card, fleet) == "new":
                        changed = True
                    print(f"{card['id']}: skipped — action.type "
                          f"{a.get('type')!r} is not dispatchable "
                          "(claims are type=dispatch only)")
                    continue
                # Executor contract (opencode-explicit-executor-routing):
                # this dispatcher's only executor is devin. A declared
                # executor other than devin routes elsewhere — opencode/
                # script cards are runner-agent territory, manual is
                # Tony's hands, anything unknown fails closed. Never
                # silently run them on devin.
                ex = str(a.get("executor") or "").strip()
                if str(a.get("lane") or "").strip() == "manual":
                    # lane=manual is Tony's hands even when a classifier
                    # stamped it — never a devin claim, never a fleet gap
                    print(f"{card['id']}: skipped — lane=manual "
                          "(Tony's hands — never claimed)")
                    continue
                if str(a.get("lane") or "").strip() in ("jules", "nlm_batch", "hermes"):
                    # stale jules pins (lane retired 2026-11-20) and
                    # nlm_batch/hermes pins route to a remote runner —
                    # this dispatcher only runs devin claims
                    print(f"{card['id']}: skipped — remote lane "
                          "(jules retired / nlm_batch / hermes)")
                    continue
                if ex and ex != "devin":
                    why = ("not a known executor"
                           if ex not in dr.EXECUTORS
                           else "Tony's hands — never claimed"
                           if ex == "manual"
                           else f"routes to the {ex} executor, not devin")
                    if _flag_unclaimable(p, card, fleet) == "new":
                        changed = True
                    print(f"{card['id']}: skipped — executor={ex} "
                          f"({why})")
                    continue
                # OPS-2612: stale lane_envelope vs the card's routing —
                # a devin claim off a contradictory envelope executes
                # the wrong profile; hold + board note, no attempt.
                conflict = dr.lane_envelope_conflict(card)
                if conflict:
                    changed |= _defer_note(p, card, conflict)
                    print(f"{card['id']}: skipped — {conflict}")
                    continue
                if not ex and isinstance(a.get("lane_envelope"), dict):
                    # staged lane_envelope = opencode-bound
                    # (kanban-free-lane-routing-contract) — never a
                    # devin claim even with executor unset
                    print(f"{card['id']}: skipped — staged "
                          "lane_envelope (opencode executor)")
                    continue
                th = str(a.get("target_host") or "").strip()
                if th and th != HOST:
                    if _flag_unclaimable(p, card, fleet) == "new":
                        changed = True
                    print(f"{card['id']}: skipped — target_host={th}")
                    continue
                needs = set(a.get("labels") or [])
                if needs and not needs <= MY_LABELS:
                    # label skips used to be log-silent — the exact
                    # ops0790 starve. Per-host defer lands on the card;
                    # fleet-unclaimable additionally raises the flag
                    # (and suppresses the noisier per-host note).
                    miss = sorted(needs - MY_LABELS)
                    fl = _flag_unclaimable(p, card, fleet)
                    if fl == "new":
                        changed = True
                    elif not fl:
                        changed |= _defer_note(
                            p, card, f"missing labels {miss}")
                    print(f"{card['id']}: skipped — missing labels "
                          f"{miss}")
                    continue  # needs capabilities this host lacks
                # runner-push-cred-gap: claiming a repo this host can't
                # push strands the finished branch (ADA-0673, idc03
                # daa0e0a) — leave it queued for a host that can
                repo = str(a.get("repo") or "chaba")
                pc = push_capable_locked(repo)
                if pc is None:
                    # audit S9: cache miss under the flock — a live
                    # `git push --dry-run` probe here is the ~45s
                    # network+git hold that rebuilt the 2026-11-17
                    # lock convoy. Fail closed: defer the claim; the
                    # next pass's phase-A0 prescan re-warms the cache.
                    changed |= _defer_note(
                        p, card,
                        "push-guard probe cache miss — deferred "
                        "(no network probe under the card flock)")
                    print(f"{card['id']}: deferred — push probe "
                          "cache miss under lock")
                    continue
                if not pc:
                    fl = _flag_unclaimable(p, card, fleet)
                    if fl == "new":
                        changed = True
                    elif not fl:
                        changed |= _defer_note(
                            p, card,
                            f"push guard: no push:{dr.canon_repo(repo)} "
                            "label and `git push --dry-run` fails — "
                            "this host can't land the branch")
                    print(f"{card['id']}: skipped — cannot push "
                          f"{dr.canon_repo(repo)} (no push: label and "
                          "`git push --dry-run` fails)")
                    continue
                # OPS-3150 ansible-first gate: infra-touching specs
                # must carry an `ansible:` disposition before claim.
                # warn logs; strict holds via defer note — reversible,
                # the next pass claims once the field lands.
                if ANSIBLE_GATE != "off":
                    agap = dr.ansible_disposition_gap(card)
                    if agap:
                        if ANSIBLE_GATE == "strict":
                            changed |= _defer_note(
                                p, card,
                                f"ansible-first gate: {agap[:300]}")
                            print(f"{card['id']}: deferred — "
                                  "ansible-first gate")
                            continue
                        print(f"{card['id']}: ansible-first warn — "
                              f"{agap[:160]}")
                # waiting_cards eligibility gate (KNB-0928): R3/R4
                # declared cards are NEVER claimed unattended; other
                # ineligible cards defer only in strict mode (warn mode
                # logs the verdict — the undeclared backlog predates
                # the contract).
                if WAITING_GATE != "off":
                    env = dict(pf_env, claimed=active_base + claimed,
                               cap=HOST_CAP)
                    verdict = wc.evaluate(card, env=env,
                                          push_probe=_push_probe_cache_only)
                    if verdict["never"] or (
                            WAITING_GATE == "strict"
                            and not verdict["eligible"]):
                        why = "; ".join(verdict["reasons"])[:200] \
                            or "ineligible"
                        changed |= _defer_note(
                            p, card, f"waiting-cards gate: {why}")
                        print(f"{card['id']}: deferred — waiting-cards "
                              f"gate ({why})")
                        continue
                    if not verdict["eligible"]:
                        print(f"{card['id']}: waiting-cards warn — "
                              f"{'; '.join(verdict['reasons'])[:160]}")
                if a.get("runner") and a["runner"] != HOST:
                    if _flag_unclaimable(p, card, fleet) == "new":
                        changed = True
                    continue  # claimed/starting on another host
                if active_base + claimed >= HOST_CAP:
                    print(f"{card['id']}: skipped — host cap {HOST_CAP}")
                    continue
                if lane_slots is not None and claimed >= lane_slots:
                    # OPS-2527: the fleet semaphore has no slot left
                    # for another NEW devin claim this pass — defer
                    # BEFORE mark_start so no attempt is burned. The
                    # pass-level gate already cleared hold/stagger;
                    # this is the cap-slot remainder.
                    changed |= _defer_note(
                        p, card,
                        f"fleet devin-lane cap — {lane_slots} slot(s) "
                        "left this pass (global semaphore, OPS-2527)")
                    print(f"{card['id']}: skipped — devin-lane "
                          f"slots {lane_slots}")
                    continue
                mark_start(p, card)
                bump_claims(state_file)
                save_card(p, card)
                starts.append(p)
                claimed += 1
                changed = True
                print(f"{card['id']}: claimed")
            elif st == "running":
                if a.get("runner") and a["runner"] != HOST:
                    remote.append((p, card.get("id") or p.stem,
                                   a["runner"]))
                    continue  # runs on another host — don't touch its unit
                msg = finish_one(
                    p, card,
                    probe=unit_survey.get(str(a.get("task_id") or "")))
                if msg == "still running":
                    continue
                save_card(p, card)
                changed = True
                # OPS-2527: the session ended — free its fleet lease.
                # ok mirrors the card's post-finish status (done =
                # completed; queued/failed requeue = failed; a
                # runner-owned deferred closeout = ended, no verdict).
                _fst = _act(card).get("status")
                lane_releases.append(
                    (card.get("id") or p.stem,
                     True if _fst == "done"
                     else False if _fst in ("queued", "failed")
                     else None))
                if (_act(card)).get("merge_pending"):
                    merges.append(p)
                print(f"{card['id']}: {msg}")
            elif st in ("held", "failed"):
                # retry-cap park sweep — bounded auto re-arm after the
                # cooldown, then visible escalation (OPS-2463)
                msg = maybe_auto_rearm(p, card, retry_cap)
                if msg:
                    save_card(p, card)
                    changed = True
                    print(f"{card['id']}: {msg}")
    # Phase B — lock released: slow ops (devin-dispatch start, git merge,
    # runner liveness probes, semaphore lease frees).
    for _rcid, _rok in lane_releases:
        devin_lane_release(_rcid, ok=_rok)
    if remote:
        changed |= sweep_dead_runners(remote)
    for p in starts:
        print(f"{p.stem}: {start_pending(p)}")
    for p in merges:
        print(f"{p.stem}: {merge_pending_one(p)}")
    # Classifier-manual escape (OPS-0133): idle+manual cards detected
    # lock-free in phase A0 get ONE auto do=queue through the real
    # /action door — board-api re-classifies under its flock and every
    # refusal still applies. Network — phase B only, after the card
    # flock is released.
    for _p2, _c2 in manual_cands:
        _cid2 = _c2.get("id") or _p2.stem
        _mem = _manual_escape_epoch(_c2)
        if not _mem or time.time() - _mem < MANUAL_QUEUE_MIN:
            continue
        if _auto_queue_fires(_c2) >= AUTO_QUEUE_MAX:
            continue
        _msg = auto_queue_fire(_cid2)
        print(f"{_cid2}: auto do=queue — {_msg[:120]}")
    verdict_pass()
    _flush_notify()
    if changed or starts or merges:
        subprocess.run([sys.executable, str(RENDER)], cwd=REPO, check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
