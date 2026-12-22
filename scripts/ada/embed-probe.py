#!/usr/bin/env python3
"""mddb embed-path probe — POSTs /v1/vector-search every run and writes an
ops-event doc to ada-ha-events-tony on state TRANSITIONS (up->down, or
down->up recovery). The probe itself targets the leader :11023 — that's
where the vector index lives (mddb-ops has embeddings OFF); only the
ops-event docs go to mddb-ops :11025. Catches the silent-quota failure
class: 2026-09-28
the OpenRouter key hit its spend limit (403) while the Gemini fallback
429'd — the vector index was loaded and healthy, only query embedding
was dead, so nothing noticed until a manual benchmark.

Also runs the embed-queue saturation tripwire each run: reads the
`queue` block from /v1/vector-stats on BOTH mddb planes (leader :11023
and CMS :11027) and emits ops-events when depth crosses
EMBED_QUEUE_WARN_DEPTH / EMBED_QUEUE_CRIT_DEPTH, when the queue drains
again, and (rate-limited) whenever droppedTotal grows — each dropped
job is a doc with no vector until reindexed. The CMS plane got its own
check after the 2026-11-19 incident: its queue pinned at 4000 while the
leader-side tripwire only watched :11023. Added after the 2026-10-05
incident: queue pinned at 4000/4000 for ~15h dropped 3,160 embed jobs
silently (card mddb-embed-queue-recovery).

State: ~/.local/share/ada/embed-probe.state ("up" | "down"),
       ~/.local/share/ada/embed-queue.state (JSON: level/dropped/alert ts)
Usage: python3 embed-probe.py          # probe once (systemd oneshot)
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

# Probe target stays the leader — the vector index/queue only exists
# there (mddb-ops is no-embed by design). Ops-event emits go to mddb-ops.
MDDB = os.environ.get("MDDB_BASE_URL", "http://100.102.134.91:11023")
MDDB = MDDB.removesuffix("/v1").removesuffix("/")
# CMS content plane — separate mddbd instance with its own embed queue
# (bge-m3 via embed-pool-shim). Empty string disables the second check.
MDDB_CMS = os.environ.get("MDDB_CMS_URL", "http://100.102.134.91:11027")
MDDB_CMS = MDDB_CMS.removesuffix("/v1").removesuffix("/")
MDDB_OPS = os.environ.get("MDDB_OPS_URL", "http://100.123.163.11:11025")
MDDB_OPS = MDDB_OPS.removesuffix("/v1").removesuffix("/")
PROBE_COLLECTION = "ada-ha-bank-general"
PROBE_QUERY = "ada memory recall probe"
EVENTS_COLLECTION = os.environ.get("ADA_OPS_COLLECTION", "ada-ha-events-tony")
STATE = os.path.expanduser("~/.local/share/ada/embed-probe.state")
QUEUE_STATE = os.path.expanduser("~/.local/share/ada/embed-queue.state")
DOWN_STATE = os.path.expanduser("~/.local/share/ada/embed-probe-down.json")
# MEM-2986 (2026-12-22): transition ops-events fire once, then silence —
# the idc03 reboot left the embed path dead ~30min with only a single
# embed_shim_degraded event and no card. After ALERT_AFTER_FAILS
# consecutive downs (~45min at the 15min cadence) file ONE board card;
# the flag resets on recovery so a new outage re-alerts.
BOARD_API = os.environ.get("BOARD_API_URL", "http://127.0.0.1:8787")
ALERT_AFTER_FAILS = int(os.environ.get("EMBED_PROBE_ALERT_FAILS", "2"))
REINDEX_SERVICE = os.environ.get("MDDB_REINDEX_SERVICE", "mddb-vector-reindex.service")
# Queue tripwire thresholds. Queue size is 4000 (MDDB_EMBEDDING_QUEUE_SIZE);
# log-shipper bursts of ~2000/hr are routine, so warn below that and
# critical near the cap where drops start.
QUEUE_WARN_DEPTH = int(os.environ.get("EMBED_QUEUE_WARN_DEPTH", "500"))
QUEUE_CRIT_DEPTH = int(os.environ.get("EMBED_QUEUE_CRIT_DEPTH", "3000"))
QUEUE_DROP_ALERT_MIN_S = int(os.environ.get("EMBED_QUEUE_DROP_ALERT_MIN_S", "1800"))


def _post(path: str, payload: dict, timeout: int = 30,
          base: str = MDDB) -> dict:
    req = urllib.request.Request(
        base + path, data=json.dumps(payload).encode(),
        headers={"content-type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def _get(path: str, timeout: int = 30, base: str = MDDB) -> dict:
    return json.loads(urllib.request.urlopen(base + path, timeout=timeout).read())


def _emit(ev_type: str, detail: str) -> None:
    now = datetime.now(timezone.utc).astimezone()
    try:
        _post("/v1/add", {
            "collection": EVENTS_COLLECTION,
            "key": f"ops-embed-probe-{ev_type}-{now:%Y%m%d%H%M%S}",
            "lang": "en", "contentMd": detail,
            "meta": {"kind": ["ops-event"], "type": [ev_type],
                     "instance": ["tony"], "session_id": ["embed-probe"],
                     "ts": [now.isoformat(timespec="seconds")]},
        }, base=MDDB_OPS)
    except Exception as exc:  # emit must never kill the probe
        print(f"ops event write failed: {exc}", file=sys.stderr)


def _load_queue_state() -> dict:
    try:
        st = json.loads(open(QUEUE_STATE).read())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def _kick_reindex(why: str, degraded: bool) -> None:
    """Start the reindex oneshot — non-blocking so the probe isn't killed
    by the unit's runtime budget while a full re-embed runs.

    Two suppression gates (2026-12-06 self-DoS): never kick while the
    embed path is degraded (jobs would fail and re-churn the queue), and
    never kick more often than REINDEX_MIN_INTERVAL_S — a flap storm must
    not self-extend the sweep. last_reindex_kick lives in QUEUE_STATE.
    """
    if degraded:
        print(f"reindex suppressed ({why}): embed path degraded")
        return
    state = _load_queue_state()
    last = float(state.get("last_reindex_kick") or 0)
    wait = REINDEX_MIN_INTERVAL_S - (time.time() - last)
    if wait > 0:
        print(f"reindex suppressed ({why}): last kick "
              f"{int(time.time() - last)}s ago < {REINDEX_MIN_INTERVAL_S}s")
        return
    try:
        subprocess.run(
            ["systemctl", "--user", "start", "--no-block", REINDEX_SERVICE],
            timeout=10, check=False)
        state["last_reindex_kick"] = time.time()
        os.makedirs(os.path.dirname(QUEUE_STATE), exist_ok=True)
        open(QUEUE_STATE, "w").write(json.dumps(state))
        print(f"reindex triggered ({why})")
    except Exception as exc:
        print(f"reindex trigger failed: {exc}", file=sys.stderr)


def check_queue(plane: str = "leader", base: str = MDDB) -> str:
    """Embed-queue saturation tripwire for one mddb plane. Returns a short
    "queue ..." note for the probe event detail; emits ops-events on
    transitions:
      embed_queue_saturated — depth crossed warn/crit threshold (rising edge)
      embed_queue_drops     — droppedTotal grew since last run (rate-limited)
      embed_queue_drained   — depth fell back under the warn threshold
    Per-plane state lives under "planes" in QUEUE_STATE; the legacy flat
    keys are read once as the leader plane for backward compatibility.
    """
    try:
        q = _get("/v1/vector-stats", timeout=15, base=base).get("queue") or {}
    except Exception as exc:
        print(f"{plane} queue stats unavailable: {exc}", file=sys.stderr)
        return ""
    depth = int(q.get("depth", -1))
    dropped = int(q.get("dropped", 0))
    size = int(q.get("size", 0))
    note = f"{plane} queue depth={depth}/{size} dropped={dropped}"
    print(note)
    if depth < 0:
        return note

    try:
        state = json.loads(open(QUEUE_STATE).read())
    except Exception:
        state = {}
    if not isinstance(state, dict):
        state = {}
    planes = state.get("planes")
    if not isinstance(planes, dict):
        # Legacy flat schema — {"level","dropped","last_drop_alert"} plus
        # unrelated top-level keys (proxy_degraded) that must survive.
        planes = {"leader": {k: state.pop(k) for k in
                             ("level", "dropped", "last_drop_alert")
                             if k in state}}
    prev = planes.get(plane) or {}
    prev_level = prev.get("level", "ok")
    prev_dropped = int(prev.get("dropped", 0))
    last_drop_alert = float(prev.get("last_drop_alert", 0))
    now = time.time()

    level = "crit" if depth >= QUEUE_CRIT_DEPTH else (
        "warn" if depth >= QUEUE_WARN_DEPTH else "ok")

    if dropped > prev_dropped and now - last_drop_alert >= QUEUE_DROP_ALERT_MIN_S:
        # mddb-vector-reindex.service is pinned to the leader (:11023);
        # the CMS plane needs a manual run with MDDB_BASE_URL=:11027.
        remedy = (REINDEX_SERVICE if plane == "leader"
                  else "vector-reindex with MDDB_BASE_URL=" + MDDB_CMS)
        _emit("embed_queue_drops",
              f"{plane} embed queue droppedTotal {prev_dropped}->{dropped} "
              f"(+{dropped - prev_dropped} docs lost vectors); {note} — "
              f"run {remedy} after the queue drains to backfill")
        last_drop_alert = now

    if level != prev_level:
        if level == "ok":
            _emit("embed_queue_drained",
                  f"{plane} embed queue drained — {note} (was {prev_level})")
        else:
            _emit("embed_queue_saturated",
                  f"{plane} embed queue {level.upper()} — {note} "
                  f"(warn>={QUEUE_WARN_DEPTH} crit>={QUEUE_CRIT_DEPTH})")

    prev.update({"level": level, "dropped": dropped,
                 "last_drop_alert": last_drop_alert})
    planes[plane] = prev
    state["planes"] = planes
    # Keep the legacy flat keys mirroring the leader plane — older readers
    # (and this file pre-migration) only understand the flat schema.
    if plane == "leader":
        state.update(prev)
    os.makedirs(os.path.dirname(QUEUE_STATE), exist_ok=True)
    open(QUEUE_STATE, "w").write(json.dumps(state))
    return note


PROXY_HEALTH = os.environ.get(
    "EMBED_PROXY_HEALTH_URL", "http://127.0.0.1:11435/health")
# Mirror of the proxy's EMBED_FAIL_ALERT_AFTER — this many consecutive
# embed failures visible in /health counts as provider-down even if no
# circuit reports open yet.
EMBED_PROXY_FAIL_ALERT = int(os.environ.get("EMBED_PROXY_FAIL_ALERT", "3"))

# embed-pool-shim — the pool BOTH mddb planes actually embed through since
# the 2026-11-28 bge-m3 migration (leader :11023 AND CMS :11027 ->
# 100.102.134.91:11436 — the shim binds its tailnet IP only, NOT loopback;
# the old 127.0.0.1 defaults here left shim_degraded stuck true from
# 2026-12-06, permanently suppressing _kick_reindex). The proxy /health
# above watches gemini-ollama-proxy :11435, which is no longer in the
# embed path — its circuits read clean while the shim 504s every batch
# (the 2026-12-06 self-DoS: probe saw providers_degraded=False and kicked
# a 242k-doc reindex into dead upstreams).
EMBED_SHIM_HEALTH = os.environ.get(
    "EMBED_SHIM_HEALTH_URL", "http://100.102.134.91:11436/health")
EMBED_SHIM_ADDR = os.environ.get("EMBED_SHIM_ADDR", "100.102.134.91:11436")
EMBED_SHIM_MODEL = os.environ.get("EMBED_SHIM_MODEL", "bge-m3")
# Must exceed the shim's own race timeout (deployed EMBED_POOL_TIMEOUT_S=16)
# or a slow-but-successful embed reads as a false FAIL.
EMBED_SHIM_TIMEOUT = int(os.environ.get("EMBED_SHIM_TIMEOUT_S", "20"))
# Minimum interval between probe-triggered reindex kicks. The 2026-11-18
# flap loop kicked ~6x/day while providers stayed degraded; the degraded
# gate catches that case, this catches everything else (transient
# vector-search flaps waking the sweep on weak upstreams).
REINDEX_MIN_INTERVAL_S = int(
    os.environ.get("MDDB_REINDEX_MIN_INTERVAL_S", "21600"))


def check_provider_health() -> "tuple[str, bool]":
    """Embed-provider degradation tripwire. Reads the gemini-ollama-proxy
    /health and emits ops-events on transitions:
      embed_provider_degraded — a provider circuit opened (paid fallback
        active, or a leg dead while another still serves)
      embed_provider_restored — all circuits closed again
    Catches the silent mode the vector-search probe can't see: serving
    "up" on a paid/fallback leg while the primary is circuit-open.
    Also treats the proxy's own consecutive-failure counter (added
    2026-11-12, card mddb-circuit-open-page) as degraded — backstop for
    the proxy-side embed_providers_down emit in case it can't reach the
    ops collection.
    """
    try:
        h = json.loads(urllib.request.urlopen(PROXY_HEALTH, timeout=10).read())
    except Exception as exc:
        print(f"proxy health unavailable: {exc}", file=sys.stderr)
        return "", True
    circuit = h.get("circuit") or {}
    consec_fail = int((h.get("embed") or {}).get("consecutive_failures", 0))
    degraded = (circuit.get("or_open") or circuit.get("gemini_open")
                or consec_fail >= EMBED_PROXY_FAIL_ALERT)
    # Only boolean *_open flags are circuits; the proxy's /health also
    # carries int cap/config values (free_keys, *_daily_cap, *_hourly_cap)
    # and usage counters that are always truthy and must not be listed
    # as "open" (they made every note read as all-circuits-open).
    which = ",".join(k for k, v in circuit.items()
                     if v is True or k.endswith("_open") and v) or "none"
    note = (f"provider_mode={h.get('provider_mode','?')} "
            f"circuits_open={which} consec_fail={consec_fail} "
            f"last_backup={h.get('last_backup_provider')}")
    print(note)
    try:
        prev = json.loads(open(QUEUE_STATE).read())
    except Exception:
        prev = {}
    was_degraded = bool(prev.get("proxy_degraded", False))
    if bool(degraded) != was_degraded:
        _emit("embed_provider_degraded" if degraded else "embed_provider_restored",
              f"embed provider {'DEGRADED' if degraded else 'restored'} — {note}")
        prev["proxy_degraded"] = bool(degraded)
        os.makedirs(os.path.dirname(QUEUE_STATE), exist_ok=True)
        open(QUEUE_STATE, "w").write(json.dumps(prev))
    return note, degraded


def check_embed_shim() -> "tuple[str, bool]":
    """Real embed-path health via embed-pool-shim — the pool mddb actually
    calls since the 2026-11-28 bge-m3 migration. Two signals:
      1. GET /health — per-upstream wins/fails + live `dead` cooldown flags.
         Degraded when unreachable, or when EVERY primary upstream is in
         dead-cooldown (deferred-tier workers don't count — they're for
         opportunistic trickle, not bulk reindex traffic).
      2. One real POST /api/embed with a tiny input — the ground truth the
         circuits can't fake: cold/weak upstreams 504 here even while
         /health stats look plausible.
    Emits embed_shim_degraded / embed_shim_restored ops-events on
    transitions (state key "shim_degraded" in QUEUE_STATE).
    """
    degraded = False
    parts = []
    try:
        h = json.loads(urllib.request.urlopen(
            EMBED_SHIM_HEALTH, timeout=10).read())
    except Exception as exc:
        degraded = True
        parts.append(f"shim health unavailable: {exc}")
        h = None
    if h is not None:
        stats = h.get("stats") or {}
        primaries = h.get("upstreams") or []
        deferred = h.get("defer_upstreams") or []
        alive_p = sum(1 for u in primaries
                      if not (stats.get(u) or {}).get("dead"))
        alive_d = sum(1 for u in deferred
                      if not (stats.get(u) or {}).get("dead"))
        parts.append(f"upstreams={alive_p}/{len(primaries)}alive"
                     f" defer={alive_d}/{len(deferred)}")
        if primaries and alive_p == 0:
            degraded = True
    # Real embed probe — only when the shim answered /health (a dead shim
    # is already degraded; no point adding an 8s-timeout call on top).
    if h is not None:
        t0 = time.time()
        try:
            req = urllib.request.Request(
                f"http://{EMBED_SHIM_ADDR}/api/embed",
                data=json.dumps({"model": EMBED_SHIM_MODEL,
                                 "input": "embed-probe health check"}
                                ).encode(),
                headers={"content-type": "application/json"})
            r = urllib.request.urlopen(req, timeout=EMBED_SHIM_TIMEOUT)
            ok_embed = 200 <= r.status < 300
        except Exception as exc:
            ok_embed = False
            parts.append(f"embed probe error: {exc}")
        parts.append(f"embed_probe={'ok' if ok_embed else 'FAIL'}"
                     f" {int((time.time() - t0) * 1000)}ms")
        if not ok_embed:
            degraded = True
    note = "shim " + " ".join(parts)
    print(note)
    prev = _load_queue_state()
    was = bool(prev.get("shim_degraded", False))
    if degraded != was:
        _emit("embed_shim_degraded" if degraded else "embed_shim_restored",
              f"embed-pool-shim {'DEGRADED' if degraded else 'restored'} — {note}")
        prev["shim_degraded"] = degraded
        os.makedirs(os.path.dirname(QUEUE_STATE), exist_ok=True)
        open(QUEUE_STATE, "w").write(json.dumps(prev))
    return note, degraded


def _load_down_state() -> dict:
    try:
        st = json.loads(open(DOWN_STATE).read())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def _file_outage_card(detail: str, streak: int) -> bool:
    """Escalate a sustained embed outage to the board — ops-events alone
    don't page anyone. Returns True when the card write succeeded."""
    try:
        req = urllib.request.Request(
            BOARD_API + "/card",
            data=json.dumps({
                "title": "embed-path outage: mddb vector-search failing",
                "priority": "high",
                "tags": ["mddb", "embed-pool", "ops-event"],
                "spec": (
                    f"embed-probe has seen {streak} consecutive vector-search "
                    f"failures (~{streak * 15}min at the 15min cadence).\n\n"
                    f"Last detail: {detail}\n\n"
                    "Probe target: " + MDDB + " collection "
                    + PROBE_COLLECTION + ". Embed path: embed-pool-shim "
                    + EMBED_SHIM_ADDR + " (both mddb planes embed through "
                    "it). Check: systemctl --user status "
                    "embed-pool-shim on idc03; curl " + EMBED_SHIM_HEALTH
                    + "; journalctl --user -u embed-pool-shim -u mddb-cms "
                    "-u mddb. Auto-filed by scripts/ada/embed-probe.py "
                    "(MEM-2986) — dedupes until the probe sees a recovery."),
            }).encode(),
            headers={"content-type": "application/json"})
        resp = json.loads(urllib.request.urlopen(req, timeout=15).read())
        print(f"outage card filed: {resp.get('ref') or resp}")
        return bool(resp.get("ok"))
    except Exception as exc:
        print(f"outage card write failed: {exc}", file=sys.stderr)
        return False


def _track_outage(ok: bool, detail: str) -> None:
    st = _load_down_state()
    if ok:
        if st.get("streak"):
            st.update({"streak": 0, "alerted": False})
            os.makedirs(os.path.dirname(DOWN_STATE), exist_ok=True)
            open(DOWN_STATE, "w").write(json.dumps(st))
        return
    st["streak"] = int(st.get("streak", 0)) + 1
    if st["streak"] >= ALERT_AFTER_FAILS and not st.get("alerted"):
        if _file_outage_card(detail, st["streak"]):
            st["alerted"] = True
    os.makedirs(os.path.dirname(DOWN_STATE), exist_ok=True)
    open(DOWN_STATE, "w").write(json.dumps(st))


def probe() -> tuple[bool, str, int, bool]:
    """Returns (embed_path_ok, detail, index_size, index_wiped)."""
    try:
        res = _post("/v1/vector-search", {
            "collection": PROBE_COLLECTION, "query": PROBE_QUERY,
            "topK": 3, "includeContent": False}, timeout=60)
    except Exception as exc:
        return False, f"request failed: {exc}", -1, False
    if isinstance(res, dict) and res.get("error"):
        return False, str(res["error"])[:300], -1, False
    index_size = -1
    if isinstance(res, dict):
        index_size = int((res.get("searchStats") or {}).get("indexSize", -1))
    hits = res.get("results") or res.get("documents") or (
        res if isinstance(res, list) else [])
    # Embed path answered fine but the RAM index is empty — a wiped-index
    # event, not an embed outage. Distinguish so we don't page a fake
    # embed outage and so the recovery path triggers the right remediation.
    wiped = index_size == 0
    if not hits:
        if wiped:
            return True, "0 hits — index wiped (indexSize=0)", index_size, True
        return False, "vector-search returned 0 hits", index_size, False
    return True, f"{len(hits)} hits (indexSize={index_size})", index_size, wiped


def main() -> int:
    ok, detail, index_size, wiped = probe()
    qnotes = [check_queue("leader", MDDB)]
    if MDDB_CMS:
        qnotes.append(check_queue("cms", MDDB_CMS))
    qnote = " | ".join(n for n in qnotes if n)
    pnote, proxy_degraded = check_provider_health()
    snote, shim_degraded = check_embed_shim()
    # The reindex gate needs the REAL embed path: proxy circuits AND shim
    # pool health. Since 2026-11-28 both mddb planes embed via the shim, so
    # proxy_degraded alone reads clean during shim 504 storms.
    providers_degraded = proxy_degraded or shim_degraded
    for n in (qnote, pnote, snote):
        if n:
            detail = f"{detail} | {n}"
    try:
        prev = open(STATE).read().strip()
    except OSError:
        prev = "unknown"
    cur = "up" if ok else "down"
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    open(STATE, "w").write(cur)

    if prev != cur:
        ev_type = "embed_recovered" if ok else "embed_outage"
        _emit(ev_type,
              f"vector-search {'recovered' if ok else 'FAILING'} — {detail}")
        print(f"transition {prev}->{cur}: {ev_type}: {detail}")
        if ok:
            # docs written during the outage had their embed jobs dropped;
            # reindex backfills them (content-hash skip keeps it cheap).
            # _kick_reindex suppresses the kick while the embed path is
            # degraded (proxy circuits OR shim pool — the 2026-11-18 flap
            # loop and the 2026-12-06 self-DoS both came through here) and
            # rate-limits kicks to REINDEX_MIN_INTERVAL_S.
            _kick_reindex(f"recovery {prev}->up", providers_degraded)
    else:
        print(f"{cur} (unchanged): {detail}")

    _track_outage(ok, detail)

    if wiped:
        # RAM index empty while docs exist — 2026-09-30 restart came up with
        # indexSize=0 despite persisted data. Reindex repopulates it.
        print("index wiped: indexSize=0 — triggering reindex")
        _emit("vector_index_wiped",
              f"vector-search healthy but {PROBE_COLLECTION} indexSize=0 — reindex triggered")
        _kick_reindex("indexSize=0", providers_degraded)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
