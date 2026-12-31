#!/usr/bin/env python3
"""lane-reclass-sweep — recurring non-devin lane drain (OPS-3632).

The manual 2026-12-29 sweep proved the constraint was routing, not
capacity: ~180 backlog cards sat idle while opencode/claude pool hosts
were free, because nothing queued them and the devin lane is capped.
This job re-runs that sweep on a cadence: pick backlog cards whose
queue-time routing WOULD resolve to a non-devin executor, and POST
/action do=queue for a bounded wave. Queue-time classification
(board-api _apply_classify_at_queue) still owns the actual lane stamp —
this script only selects; it never writes card fields itself.

Selection mirrors the queue-time precedence read-only:
  executor pin (author-staged, executor_source set)  -> keep, queue it
  kk_mac_route / claude_route task-class pins        -> queue it
  classify_lane -> free_lane + staged envelope       -> opencode, queue
  classify_lane -> free_lane + devin fallback/none   -> skip
  classify_lane -> codemod/nlm_batch                 -> script lanes, queue
  classify_lane -> devin/manual/paid_frontier        -> skip (devin cap
                                                       and Tony's lane
                                                       are not ours to
                                                       spend)

Guardrails (card spec): never queue cards with open requests, declared
R3/R4 recoverability, awaiting_action, or a bare executor pin; honor
the fleet /brake circuit breakers per executor family; bounded wave +
wall-clock budget; idempotent via a durable attempt ledger (a card the
API refused is not re-tried for RETRY_S).

Run: python3 scripts/board/lane-reclass-sweep.py [--dry-run] [--wave N]
"""
import fcntl
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402

API = os.environ.get("BOARD_API", "http://127.0.0.1:8787")
STATE = Path(os.environ.get(
    "LANE_RECLASS_STATE",
    Path.home() / ".local" / "state" / "lane-reclass-sweep"))
LEDGER = STATE / "ledger.json"
LOCK = Path("/tmp/lane-reclass-sweep.lock")

WAVE = int(os.environ.get("LANE_RECLASS_WAVE", "20"))
RETRY_S = int(os.environ.get("LANE_RECLASS_RETRY_S", str(24 * 3600)))
TIME_BUDGET_S = int(os.environ.get("LANE_RECLASS_BUDGET_S", "240"))
MAX_CLASSIFY = int(os.environ.get("LANE_RECLASS_MAX_CLASSIFY", "400"))
AGY_AUTO = os.environ.get("LANE_RECLASS_AGY_AUTO", "0") == "1"
# executors this sweep may queue — devin is deliberately absent (the
# devin cap belongs to auto_dispatch_batch / kanban-dispatch)
POOL_EXECUTORS = {"opencode", "claude", "antigravity", "kk_mac_local",
                  "script", "nlm_batch", "opencode-lite"}
FIELDS = ("id,ref,title,column,action,requests,recoverability,tags,"
          "priority,updated,brief,spec,awaiting_action")


def now_str() -> str:
    return datetime.now(timezone.utc).astimezone().strftime(
        "%Y-%m-%d %H:%M")


def api_get(path: str) -> dict:
    with urllib.request.urlopen(API + path, timeout=30) as r:
        return json.load(r)


def api_post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        API + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def load_ledger() -> dict:
    try:
        return json.loads(LEDGER.read_text())
    except Exception:
        return {"attempts": {}}


def save_ledger(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(d))


def open_requests(card: dict) -> bool:
    for r in card.get("requests") or []:
        if not isinstance(r, dict):
            continue
        if str(r.get("status") or "open") not in ("answered", "closed"):
            return True
    return False


def recoverability_r34(card: dict) -> bool:
    raw = str(card.get("recoverability")
              or (card.get("action") or {}).get("recoverability") or "")
    return raw.strip().upper() in ("R3", "R4")


def active_brakes() -> set:
    """Executor families under an active fleet brake. '*' = all."""
    try:
        d = api_get("/brake")
    except Exception:
        return set()
    fams = (d.get("families") or {})
    now = time.time()
    out = set()
    for fam, e in fams.items():
        try:
            if now < float((e or {}).get("until") or 0):
                out.add(str(fam))
        except (TypeError, ValueError):
            continue
    return out


def ready_lane_pools() -> dict:
    """Executor -> count of non-stale, claim-available hosts reporting
    meta.lanes.<ex>.ok == True from GET /queue. Returns {} if no host
    has reported meta.lanes yet (fail-open for legacy/test APIs)."""
    try:
        q = api_get("/queue")
    except Exception:
        return {}
    hosts = q.get("hosts") or {}
    counts: dict = {}
    saw_meta = False
    for hb in hosts.values():
        if not isinstance(hb, dict) or hb.get("stale"):
            continue
        if hb.get("avail") and hb.get("avail") != "ok":
            continue
        mlanes = ((hb.get("meta") or {}).get("lanes") or {})
        if not isinstance(mlanes, dict) or not mlanes:
            continue
        saw_meta = True
        for ex, info in mlanes.items():
            if isinstance(info, dict) and info.get("ok") is True:
                counts[str(ex)] = counts.get(str(ex), 0) + 1
    return counts if saw_meta else {}


def _pool_ready(ex: str, ready_pools: dict | None,
                brakes: set | None = None) -> bool:
    if brakes and ({ex, "*"} & brakes):
        return False
    if not ready_pools:
        return ex != "antigravity"
    return ready_pools.get(ex, 0) > 0


def _act(card: dict) -> dict:
    a = card.get("action")
    return a if isinstance(a, dict) else {}


def resolved_executor(card: dict, budget: list | None = None,
                      ready_pools: dict | None = None,
                      brakes: set | None = None):
    """Read-only mirror of board-api's queue-time routing. Returns
    (executor, why) or (None, reason) when the card can't/shouldn't be
    queued by this sweep. Never mutates the card. `budget` (single-
    element list) caps classify_lane calls — the jevos fallback is a
    network round-trip per unclassified card."""
    a = _act(card)
    if a.get("type") not in (None, "", "dispatch"):
        return None, "action.type!=dispatch"
    # author-staged executor pin (executor_source marks classifier-owned
    # pins, which queue-time may re-resolve — treat as routable only if
    # it lands in the pool)
    ex = str(a.get("executor") or "").strip()
    if ex:
        if a.get("executor_source"):
            return (ex, "staged") if ex in POOL_EXECUTORS \
                else (None, f"executor={ex} not pool")
        return None, f"executor pin {ex}"
    lane = str(a.get("lane") or "")
    lane_owned = bool(lane) and not a.get("lane_source")
    if not lane_owned:
        # classifier-owned or unset — replay queue-time precedence
        tc = dr.kk_mac_route(card)
        if tc:
            return "kk_mac_local", f"task_class={tc}"
        ct = dr.claude_route(card) if hasattr(dr, "claude_route") else ""
        if ct:
            if _pool_ready("claude", ready_pools, brakes):
                return "claude", f"task_class={ct}"
            if AGY_AUTO and _pool_ready("antigravity", ready_pools, brakes):
                return "antigravity", f"task_class={ct} (claude-divert)"
        at = dr.agy_route(card) if hasattr(dr, "agy_route") else ""
        if AGY_AUTO and at and _pool_ready("antigravity", ready_pools, brakes):
            return "antigravity", f"task_class={at}"
        if budget is not None:
            if budget[0] >= MAX_CLASSIFY:
                return None, "classify-budget"
            budget[0] += 1
        lane, source, conf = dr.classify_lane(card, with_detail=True)
        if lane == "manual":
            return None, f"manual ({source})"
        why = f"lane={lane} ({source} conf {conf:.2f})"
    else:
        why = f"lane={lane} (author)"
    if lane == "free_lane":
        if dr.lane_envelope_plan(card, lane, REPO):
            return "opencode", why + " +envelope"
        fb_fn = getattr(dr, "lane_envelope_fallback", None)
        def_ex = "antigravity" \
            if (AGY_AUTO and _pool_ready("antigravity", ready_pools, brakes)) \
            else "devin"
        try:
            fb = fb_fn(card, lane, REPO,
                       default_executor=def_ex) if fb_fn else None
        except TypeError:
            fb = fb_fn(card, lane, REPO) if fb_fn else None
        fex = str((fb or {}).get("executor") or "")
        # carry the plan refusal slug (task-class-rejected, mutating-
        # intent, ...) — without it every fallback reads identically
        # and the lane's real blocker is invisible in the ledger
        fb_why = str((fb or {}).get("reason") or "")
        ftag = f"({fb_why})" if fb_why else ""
        if fex in POOL_EXECUTORS:
            return fex, why + f" fallback->{fex}{ftag}"
        return None, why + (f" fallback->{fex or 'held'}{ftag}" if fb
                            else " no-envelope")
    lex = dr.LANE_EXECUTORS.get(lane)
    if lex in POOL_EXECUTORS:
        return lex, why
    return None, why + " ->devin"


def eligible(card: dict, budget: list | None = None,
             ready_pools: dict | None = None,
             brakes: set | None = None) -> tuple:
    """(queue?, executor|None, reason) for one backlog card."""
    a = _act(card)
    st = str(a.get("status") or "idle")
    if card.get("column") != "backlog":
        return False, None, "not-backlog"
    if st not in ("", "idle"):
        return False, None, f"status={st}"
    if card.get("awaiting_action"):
        return False, None, "awaiting_action"
    if open_requests(card):
        return False, None, "open-request"
    if recoverability_r34(card):
        return False, None, "recoverability R3/R4"
    if not (card.get("spec") or card.get("brief") or card.get("title")):
        return False, None, "no-spec"
    ex, why = resolved_executor(card, budget, ready_pools, brakes)
    return (ex is not None), ex, why


def main() -> int:
    dry = "--dry-run" in sys.argv
    wave = WAVE
    for i, x in enumerate(sys.argv):
        if x == "--wave" and i + 1 < len(sys.argv):
            wave = int(sys.argv[i + 1])
    STATE.mkdir(parents=True, exist_ok=True)
    try:
        lock = LOCK.open("w")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("lane-reclass-sweep: another run holds the lock — exit")
        return 0

    d = load_ledger()
    attempts = d.setdefault("attempts", {})
    now = time.time()

    try:
        cards = api_get(f"/cards?limit=5000&fields={FIELDS}")["cards"]
    except Exception as e:
        print(f"lane-reclass-sweep: /cards failed: {e}")
        return 1
    brakes = active_brakes()
    ready_pools = ready_lane_pools()

    queued, skipped = [], {}
    fallback_hist = {}   # lane-envelope refusal slugs -> count (OPS-3770)
    budget = [0]   # classify_lane calls (jevos fallback is network I/O)
    t0 = time.time()
    for c in cards:
        if len(queued) >= wave or time.time() - t0 > TIME_BUDGET_S:
            break
        cid = c.get("id") or ""
        if not cid:
            continue
        prev = attempts.get(cid)
        if prev and now - float(prev.get("at") or 0) < RETRY_S \
                and prev.get("result") != "queued":
            continue  # recently refused — don't churn the API
        ok, ex, why = eligible(c, budget, ready_pools, brakes)
        fb_m = re.search(r"fallback->\S+\(([^)]+)\)", why or "")
        if fb_m:
            fallback_hist[fb_m.group(1)] = \
                fallback_hist.get(fb_m.group(1), 0) + 1
        if not ok:
            skipped[why.split(" ")[0]] = skipped.get(why.split(" ")[0], 0) + 1
            continue
        # circuit breakers: '*' holds everything; family keys match
        # executor names (ratelimit_family) — 'devin' covers '' too
        fams = {ex or "devin", "*"}
        if fams & brakes:
            skipped["brake"] = skipped.get("brake", 0) + 1
            continue
        if dry:
            queued.append((cid, ex, why))
            continue
        try:
            r = api_post("/action", {"id": cid, "do": "queue",
                                     "from": "chaba"})
            msg = str(r.get("message") or "")
        except Exception as e:
            msg = f"error: {e}"
        hit = "queued" in msg and "not queued" not in msg
        attempts[cid] = {"at": now, "result": "queued" if hit else msg[:120],
                         "executor": ex}
        if hit:
            queued.append((cid, ex, why))
            time.sleep(0.4)
        else:
            skipped["api:" + msg[:40]] = skipped.get("api", 0) + 1

    d["last_run"] = now_str()
    d["last_summary"] = {"queued": len(queued), "skipped": skipped,
                         "fallback_reasons": fallback_hist,
                         "dry": dry}
    # prune stale attempt entries (>7d)
    cutoff = now - 7 * 86400
    attempts = {k: v for k, v in attempts.items()
                if float((v or {}).get("at") or 0) > cutoff}
    d["attempts"] = attempts
    save_ledger(d)

    by_ex = {}
    for cid, ex, _ in queued:
        by_ex[ex] = by_ex.get(ex, 0) + 1
    mode = "DRY-RUN" if dry else "live"
    print(f"lane-reclass-sweep {mode}: queued={len(queued)} "
          f"by_executor={by_ex} skipped={skipped}")
    for cid, ex, why in queued[:10]:
        print(f"  + {cid} -> {ex} ({why})")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"lane-reclass-sweep FATAL: {e!r}")
        sys.exit(1)
