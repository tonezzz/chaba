#!/usr/bin/env python3
"""embed-pool-shim — ollama-shaped /api/embed racing proxy (MEM-0805).

mddb embeds only through its configured EMBEDDING_API_URL; there is no
vector-ingest endpoint, so the only way to pool the fleet's embed capacity
is to front it with something that speaks the ollama HTTP API. This shim
accepts an ollama request and fans it out to every upstream in the pool
concurrently — the FIRST successful response wins (hedged requests; kills
tail latency on slow/loaded CPU boxes, the failure mode that 400'd bench
queries on a saturated idc03).

Config (env):
  EMBED_POOL_UPSTREAMS  comma list, e.g. http://idc03:11434,http://idc02:11434
  EMBED_POOL_DEFER_UPSTREAMS  comma list of deferred-tier upstreams —
                        join the /api/embed race only after
                        EMBED_POOL_DEFER_AFTER_MS (default 1500) with no
                        primary winner; for opportunistic workers like
                        browser/WebGPU nest workers behind
                        embed-nest-bridge. Also tried last by pass-
                        through GETs/POSTs.
  EMBED_POOL_ADDR       listen addr           (default 127.0.0.1:11436)
  EMBED_POOL_TIMEOUT_S  per-upstream timeout  (default 8 — must stay under
                        mddb's internal embed deadline ~10s)
  EMBED_POOL_DEAD_AFTER       consecutive failures before an upstream is
                        parked                          (default 3)
  EMBED_POOL_DEAD_COOLDOWN_S  park duration; half-open retry after
                                                          (default 60)
  EMBED_POOL_LANE       optional lane marker forwarded to upstreams as the
                        `x-embed-lane` header — set "bulk" on pool serving
                        backfill banks so gemini-ollama-proxy budgets can
                        protect the free lane (card
                        embed-free-lane-daily-budget). A caller-set
                        x-embed-lane header always wins.
  EMBED_POOL_CAPACITY_URL  MDDB base (…/v1) to read per-host capacity
                        records from (embed-pool-capacity collection,
                        written by scripts/embed/embed-pool-capacity-
                        producer.py on each enabled host — card
                        embed-pool-capacity-aware-racing, Phase 2).
                        Empty/unset = capacity weighting disabled.
  EMBED_POOL_CAPACITY_COLLECTION  default embed-pool-capacity
  EMBED_POOL_CAPACITY_TTL_S       refetch interval (default 30)
  EMBED_POOL_CAPACITY_STALE_S     record older than this is treated as
                        unknown — no penalty (default 600)
  EMBED_POOL_CAPACITY_DEFER_MS    saturated/not-ready upstreams join the
                        race this late instead of at t=0 (default 4000)
  EMBED_POOL_SAT_LOAD_CORE        load_per_core at/above = saturated
                                                          (default 2.0)
  EMBED_POOL_SAT_QUEUE_DEPTH      queue_depth at/above = saturated
                                                          (default 8)
  EMBED_POOL_SLOW_MS       a winning embed slower than this counts toward
                        slow-eviction                        (default 8000)
  EMBED_POOL_SLOW_AFTER    consecutive slow wins before the upstream is
                        parked like a failure — slow-not-dead eviction for
                        saturated providers that answer inside the timeout
                                                          (default 3)
  EMBED_POOL_PROBE_INTERVAL_S  half-open recovery probe cadence — one tiny
                        /api/embed per pass against a parked (dead- or
                        slow-evicted) upstream; a 2xx clears every park
                        mark. Needed because marks otherwise clear ONLY
                        by winning a race, which a healthy-but-slower
                        upstream can never do (2026-12-23 wedge: pool
                        504'd ~10h until restart; idc02 answered direct
                        embeds in <1s the whole time)  (default 30)
  EMBED_POOL_PROBE_TIMEOUT_S   per-probe timeout              (default 12)
  EMBED_POOL_PROBE_MODEL   model field for probe embeds       (default
                        bge-m3:latest — pool model_space)
  EMBED_POOL_ABORT_LOSERS   shut down in-flight loser sockets as soon as
                        a winner answers (default false). Aborting a loser
                        mid-compute makes ollama log 400 and has been
                        observed to leave llama.cpp's embed runner spinning
                        at 100% CPU with zero connections (2026-12-27 idc02
                        triage) — so losers finish and their responses are
                        discarded by default. Set 1/true to restore the old
                        CPU-saving cancel behavior.

Endpoints:
  POST /api/embed            raced across all upstreams, first 200 wins
  *    (anything else)       proxied to the first upstream that answers —
                             keeps /api/tags, /api/ps, /api/version healthy
  GET  /health               pool status + per-upstream win/fail stats
"""
import http.client
import json
import os
import socket
import threading
import time
import urllib.request
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAMS = [u.strip().rstrip("/") for u in
             os.environ.get("EMBED_POOL_UPSTREAMS", "").split(",") if u.strip()]
# Deferred tier (MEM-0805 lane B): upstreams that join the /api/embed race
# only after DEFER_AFTER_MS with no primary winner — browser/nest workers
# (e.g. the iPhone WebGPU page via embed-nest-bridge) burn phone cycles
# only when the fleet can't answer fast.
DEFER_UPSTREAMS = [u.strip().rstrip("/") for u in
                   os.environ.get("EMBED_POOL_DEFER_UPSTREAMS", "")
                   .split(",") if u.strip()]
DEFER_AFTER_S = float(os.environ.get("EMBED_POOL_DEFER_AFTER_MS", "1500")) / 1000
ADDR = os.environ.get("EMBED_POOL_ADDR", "127.0.0.1:11436")
TIMEOUT = float(os.environ.get("EMBED_POOL_TIMEOUT_S", "8"))
RACED = {"/api/embed", "/api/embeddings"}
DEAD_AFTER = int(os.environ.get("EMBED_POOL_DEAD_AFTER", "3"))
DEAD_COOLDOWN_S = float(os.environ.get("EMBED_POOL_DEAD_COOLDOWN_S", "60"))
# Optional lane marker stamped on upstream calls (gemini-ollama-proxy
# budgets bulk lanes; ollama upstreams ignore the header).
LANE = os.environ.get("EMBED_POOL_LANE", "").strip() or None

# Capacity weighting (Phase 2, card embed-pool-capacity-aware-racing):
# per-host producers publish {embed_ready, load_per_core, queue_depth}
# to MDDB; the shim deprioritizes saturated upstreams into a late-join
# tier. Dead-cooldown (_alive) stays the hard floor — capacity only
# reorders WITHIN the alive set, and unknown/stale/missing records
# never penalize (fetch failure = today's behavior).
CAP_URL = os.environ.get("EMBED_POOL_CAPACITY_URL", "").strip().rstrip("/")
CAP_COLLECTION = os.environ.get(
    "EMBED_POOL_CAPACITY_COLLECTION", "embed-pool-capacity")
CAP_TTL_S = float(os.environ.get("EMBED_POOL_CAPACITY_TTL_S", "30"))
CAP_STALE_S = float(os.environ.get("EMBED_POOL_CAPACITY_STALE_S", "600"))
CAP_DEFER_S = float(os.environ.get("EMBED_POOL_CAPACITY_DEFER_MS",
                                   "4000")) / 1000
SAT_LOAD_CORE = float(os.environ.get("EMBED_POOL_SAT_LOAD_CORE", "2.0"))
SAT_QUEUE_DEPTH = int(os.environ.get("EMBED_POOL_SAT_QUEUE_DEPTH", "8"))
# Slow-not-dead eviction (2026-12-18 storm): a saturated upstream keeps
# answering inside TIMEOUT — /api/version instant, /api/embed ~14s under
# load7.3 — so it never trips dead-cooldown yet every win costs the caller
# most of the timeout. SLOW_AFTER consecutive wins slower than SLOW_MS
# park it for DEAD_COOLDOWN_S like a failure streak; a fast win resets.
SLOW_MS = float(os.environ.get("EMBED_POOL_SLOW_MS", "8000"))
SLOW_AFTER = int(os.environ.get("EMBED_POOL_SLOW_AFTER", "3"))
# Half-open recovery (2026-12-23 wedge): dead/slow park marks used to
# clear ONLY when the upstream won a race — but a healthy upstream that
# is slower than the current winner gets aborted by _abort_inflight
# before it can record a win, so its mark never cleared and a single
# unlucky timeout re-parked it. The prober gives every parked upstream a
# direct, tiny embed once per interval, independent of race outcomes.
PROBE_INTERVAL_S = float(os.environ.get("EMBED_POOL_PROBE_INTERVAL_S",
                                        "30"))
PROBE_TIMEOUT_S = float(os.environ.get("EMBED_POOL_PROBE_TIMEOUT_S", "12"))
PROBE_MODEL = os.environ.get("EMBED_POOL_PROBE_MODEL", "bge-m3:latest")


def _env_bool(name, default=False):
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


# Default OFF — see docstring: only-closing-socket cancellation leaves
# llama.cpp embedding runners spinning after a cancelled task.
ABORT_LOSERS = _env_bool("EMBED_POOL_ABORT_LOSERS", False)
_PROBE_BODY = json.dumps({"model": PROBE_MODEL, "input": "ok"}).encode()
_probe_idx = [0]

_stats = {u: {"wins": 0, "fails": 0, "last_ms": 0, "consec": 0,
              "slow": 0, "dead_until": 0.0, "slow_until": 0.0}
          for u in UPSTREAMS + DEFER_UPSTREAMS}
_lock = threading.Lock()
_cap = {"fetched_at": 0.0, "by_upstream": {}}
_cap_lock = threading.Lock()


def _alive(urls):
    """Upstreams not currently in dead or slow-eviction cooldown; all if
    all are parked (a fully parked tier still races — never worse than
    no eviction)."""
    now = time.time()
    with _lock:
        live = [u for u in urls
                if _stats[u]["dead_until"] <= now
                and _stats[u].get("slow_until", 0.0) <= now]
    return live or list(urls)


def _alive_upstreams():
    return _alive(UPSTREAMS)


def _alive_deferred():
    return _alive(DEFER_UPSTREAMS)


def _record(u, ok):
    with _lock:
        st = _stats[u]
        if ok:
            st["wins"] += 1
            st["consec"] = 0
            st["dead_until"] = 0.0
        else:
            st["fails"] += 1
            st["consec"] += 1
            if st["consec"] >= DEAD_AFTER:
                st["dead_until"] = time.time() + DEAD_COOLDOWN_S


def _doc_capacity(doc):
    """Extract a capacity record from one MDDB search hit. The producer
    stores the record JSON as contentMd; meta is the fallback for docs
    written by hand."""
    raw = doc.get("contentMd") or doc.get("content_md") or ""
    rec = None
    if raw:
        try:
            rec = json.loads(raw)
        except Exception:
            rec = None
    if not isinstance(rec, dict):
        m = doc.get("meta") or {}

        def first(k):
            v = m.get(k)
            if isinstance(v, list):
                return v[0] if v else None
            return v
        rec = {"upstream": first("upstream"),
               "embed_ready": str(first("embed_ready")).lower() == "true",
               "load_per_core": first("load_per_core"),
               "queue_depth": first("queue_depth")}
    if not isinstance(rec, dict):
        return None
    up = rec.get("upstream")
    if not up:
        return None
    rec = dict(rec)
    rec["upstream"] = str(up).rstrip("/")
    if "embed_ready" in rec and not isinstance(rec["embed_ready"], bool):
        rec["embed_ready"] = str(rec["embed_ready"]).lower() == "true"
    return rec


def _refresh_capacity():
    """One MDDB search -> upstream->record map. Failures keep the last
    snapshot; records age out via CAP_STALE_S in _cap_ok."""
    if not CAP_URL:
        return
    try:
        payload = json.dumps(
            {"collection": CAP_COLLECTION, "limit": 200}).encode()
        req = urllib.request.Request(
            f"{CAP_URL}/search", data=payload,
            headers={"Content-Type": "application/json"})
        docs = json.loads(urllib.request.urlopen(req, timeout=8).read())
    except Exception:
        return
    if isinstance(docs, dict):
        docs = docs.get("documents") or docs.get("results") or []
    by = {}
    for d in docs or []:
        rec = _doc_capacity(d)
        if rec:
            by[rec["upstream"]] = rec
    with _cap_lock:
        _cap["by_upstream"] = by
        _cap["fetched_at"] = time.time()


def _capacity_loop():
    while True:
        _refresh_capacity()
        time.sleep(max(5.0, CAP_TTL_S))


def _cap_ok(u):
    """True when the upstream should join the race immediately:
    capacity unknown/stale/missing (no penalty), embed_ready, and under
    both saturation thresholds. embed_ready=false or saturated upstreams
    are not dropped — they join CAP_DEFER_S late, and if EVERY alive
    upstream is penalized the caller races them all anyway."""
    if not CAP_URL:
        return True
    with _cap_lock:
        rec = _cap["by_upstream"].get(u)
    if rec is None:
        return True
    ts = rec.get("ts")
    try:
        if ts is not None and time.time() - float(ts) > CAP_STALE_S:
            return True
    except (TypeError, ValueError):
        pass
    if rec.get("embed_ready") is False:
        return False
    try:
        if float(rec.get("load_per_core") or 0) >= SAT_LOAD_CORE:
            return False
        if int(rec.get("queue_depth") or 0) >= SAT_QUEUE_DEPTH:
            return False
    except (TypeError, ValueError):
        pass
    return True


def _split_by_capacity(urls):
    """(preferred, delayed) — delayed joins CAP_DEFER_S late. If nothing
    is preferred, everything races immediately (capacity must never be
    worse than no capacity)."""
    pref = [u for u in urls if _cap_ok(u)]
    if not pref:
        return list(urls), []
    return pref, [u for u in urls if not _cap_ok(u)]


def _call(upstream, path, body, lane=None, stop=None, sockets=None,
          timeout=None):
    """Call one upstream. In race mode, register the raw socket at connect
    time so the winner can shut it down immediately. ollama computes the
    whole embedding BEFORE sending response headers, so a losing thread is
    blocked in getresponse() with no response object to close. Shutting
    down its socket from another thread (a) unblocks the blocked read and
    (b) makes ollama cancel its in-flight task — visible as "stop: cancel
    task" in its log — freeing CPU. Without this, every loser burns the
    full TIMEOUT (~8s) on a response nobody uses, which saturated capped
    con01's bge-m3 and logged a 400 for each wasted call.

    Returns (status, data, ms, sock) on success, or None if cancelled.
    `sock` is the identity token the winner uses to skip our own socket."""
    headers = {"Content-Type": "application/json"}
    if lane:
        headers["x-embed-lane"] = lane
    u = urllib.parse.urlsplit(upstream)
    t0 = time.time()
    conn = http.client.HTTPConnection(u.hostname, u.port or 80,
                                      timeout=timeout or TIMEOUT)
    conn.connect()
    sock = conn.sock
    if sockets is not None:
        with _lock:
            sockets.append((sock, conn))
    try:
        # A winner may have been declared between connect() and here.
        if stop is not None and stop.is_set():
            return None
        conn.request("POST", path, body=body, headers=headers)
        if stop is not None and stop.is_set():
            return None
        r = conn.getresponse()
        data = r.read()
        return r.status, data, (time.time() - t0) * 1000, sock
    finally:
        if sockets is not None:
            with _lock:
                try:
                    sockets.remove((sock, conn))
                except ValueError:
                    pass
        try:
            conn.close()
        except Exception:
            pass


def _abort_inflight(winner_sock, sockets):
    """Shut down every socket in flight except the winner's own."""
    if not sockets:
        return
    with _lock:
        for sock, _conn in sockets:
            if sock is winner_sock:
                continue
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass


def _race(path, body, lane=None):
    """Fan out to primary upstreams; deferred upstreams join the race
    only after DEFER_AFTER_S with no winner yet. Within each tier,
    capacity-saturated/not-ready upstreams join CAP_DEFER_S after the
    tier's on-time members (Phase 2). First 2xx wins. Losing calls are
    cancelled immediately, not left to run into the timeout."""
    q = []
    threads = []
    sockets = []              # (socket, conn) registered at connect time
    stop = threading.Event()  # set by the winner to abort the other calls
    defer_fired = [False]
    pending = []              # [join_at, upstream] capacity-delayed joins
    t0 = time.time()
    deadline = t0 + TIMEOUT

    def worker(u):
        try:
            result = _call(u, path, body, lane, stop, sockets)
            if result is None:       # cancelled before we sent the request
                return
            st, data, ms, sock = result
            if stop.is_set():        # another upstream already won
                return
            if 200 <= st < 300:
                _record(u, True)
                with _lock:
                    _stats[u]["last_ms"] = int(ms)
                    slow = _stats[u].get("slow", 0)
                    if ms > SLOW_MS:
                        slow += 1
                        if slow >= SLOW_AFTER:
                            _stats[u]["slow_until"] = (time.time()
                                                       + DEAD_COOLDOWN_S)
                            slow = 0
                    else:
                        slow = 0
                        _stats[u]["slow_until"] = 0.0
                    _stats[u]["slow"] = slow
                stop.set()
                # Optionally cancel the losers NOW, not at the timeout.
                # Default is NOT to shut down sockets: a cancelled
                # mid-compute embed makes ollama log 400 and can leave
                # llama.cpp's runner spinning (2026-12-27 idc02 triage).
                # Losers finish and are discarded; stop-set workers never
                # record a win/fail after cancellation.
                if ABORT_LOSERS:
                    _abort_inflight(sock, sockets)
                q.append((u, st, data))
            else:
                _record(u, False)
        except Exception:
            if not stop.is_set():    # ignore cancellation-driven exceptions
                _record(u, False)

    def spawn(u):
        t = threading.Thread(target=worker, args=(u,), daemon=True)
        t.start()
        threads.append(t)

    alive_p = _alive(UPSTREAMS)
    pref, delayed = _split_by_capacity(alive_p)
    for u in pref:
        spawn(u)
    for u in delayed:
        pending.append([t0 + CAP_DEFER_S, u])
    # Saturated primary yields (2026-12-23): when capacity marks EVERY
    # alive primary penalized, the deferred overflow tier is the healthy
    # path — don't make it wait out DEFER_AFTER_S behind doomed primaries.
    # _cap_ok is side-effect free; CAP_URL unset => always False here.
    defer_after = (0.0 if DEFER_UPSTREAMS and alive_p
                   and all(not _cap_ok(u) for u in alive_p)
                   else DEFER_AFTER_S)
    while time.time() < deadline:
        if q:
            return q[0]
        now = time.time()
        if (DEFER_UPSTREAMS and not defer_fired[0]
                and now - t0 >= defer_after):
            defer_fired[0] = True
            d_pref, d_delayed = _split_by_capacity(_alive_deferred())
            for u in d_pref:
                spawn(u)
            for u in d_delayed:
                pending.append([now + CAP_DEFER_S, u])
        due = [p for p in pending if p[0] <= now]
        for p in due:
            pending.remove(p)
            spawn(p[1])
        time.sleep(0.02)
    # No winner: return 504. Callers that opted into ABORT_LOSERS also
    # shut down everything still in flight; by default sockets are left
    # to hit their own TIMEOUT and finish normally (no cancel-spin).
    stop.set()
    if ABORT_LOSERS:
        _abort_inflight(None, sockets)
    for t in threads:
        t.join(timeout=0.1)
    return (None, 504, b'{"error":"no upstream answered in time"}')


def _probe_pass():
    """One half-open recovery probe: pick the next parked upstream
    (dead_until or slow_until in the future) round-robin and hit it with
    a tiny /api/embed. A 2xx clears every park mark — the upstream proved
    it serves embeds, so dead/slow eviction no longer applies; if real
    workloads are still slow, slow-eviction re-parks it after
    SLOW_AFTER slow wins. A failure goes through _record() and re-parks
    for another DEAD_COOLDOWN_S. At most one probe per pass keeps the
    extra load negligible next to raced embeds."""
    now = time.time()
    with _lock:
        parked = [u for u in UPSTREAMS + DEFER_UPSTREAMS
                 if _stats[u]["dead_until"] > now
                 or _stats[u].get("slow_until", 0.0) > now]
    if not parked:
        return
    u = parked[_probe_idx[0] % len(parked)]
    _probe_idx[0] += 1
    try:
        st, _data, ms, _sock = _call(u, "/api/embed", _PROBE_BODY,
                                     lane=LANE, timeout=PROBE_TIMEOUT_S)
    except Exception:
        _record(u, False)
        return
    if 200 <= st < 300:
        with _lock:
            s = _stats[u]
            s["wins"] += 1
            s["last_ms"] = int(ms)
            s["consec"] = 0
            s["slow"] = 0
            s["dead_until"] = 0.0
            s["slow_until"] = 0.0
    else:
        _record(u, False)


def _probe_loop():
    while True:
        time.sleep(max(5.0, PROBE_INTERVAL_S))
        try:
            _probe_pass()
        except Exception:
            pass


def _first(path, body, lane=None):
    """Non-raced proxy: try each upstream in order (primaries, then
    deferred) until one answers. Capacity-saturated/not-ready upstreams
    sort last within their tier."""
    for tier in (_alive_upstreams(), _alive_deferred()):
        pref, delayed = _split_by_capacity(tier)
        for u in pref + delayed:
            try:
                st, data, _, _ = _call(u, path, body, lane)
                if 200 <= st < 400:
                    _record(u, True)
                    return u, st, data
                _record(u, False)
            except Exception:
                _record(u, False)
                continue
    return (None, 502, b'{"error":"no upstream available"}')


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, status, data):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _lane(self):
        return self.headers.get("x-embed-lane") or LANE

    def do_GET(self):
        if self.path == "/health":
            now = time.time()
            with _lock:
                st = {u: dict(s) for u, s in _stats.items()}
            for s in st.values():
                s["dead"] = s["dead_until"] > now
                s["slow_evicted"] = s.get("slow_until", 0.0) > now
            with _cap_lock:
                cap_fetched = _cap["fetched_at"]
                cap_map = {u: dict(_cap["by_upstream"].get(u) or {})
                           for u in UPSTREAMS + DEFER_UPSTREAMS
                           if u in _cap["by_upstream"]}
            for u, s in st.items():
                s["cap_ok"] = _cap_ok(u)
            return self._send(200, json.dumps(
                {"ok": True, "upstreams": UPSTREAMS,
                 "defer_upstreams": DEFER_UPSTREAMS,
                 "defer_after_ms": int(DEFER_AFTER_S * 1000),
                 "timeout_s": TIMEOUT, "lane": LANE,
                 "abort_losers": ABORT_LOSERS,
                 "slow_ms": SLOW_MS, "slow_after": SLOW_AFTER,
                 "probe_interval_s": PROBE_INTERVAL_S,
                 "probe_timeout_s": PROBE_TIMEOUT_S,
                 "probe_model": PROBE_MODEL,
                 "capacity": {"url": CAP_URL or None,
                              "collection": CAP_COLLECTION,
                              "fetched_at": cap_fetched or None,
                              "stale_s": CAP_STALE_S,
                              "defer_ms": int(CAP_DEFER_S * 1000),
                              "sat_load_core": SAT_LOAD_CORE,
                              "sat_queue_depth": SAT_QUEUE_DEPTH,
                              "records": cap_map},
                 "stats": st}).encode())
        # pass-through GETs (e.g. /api/tags, /api/ps, /api/version)
        _, st, data = _first(self.path, None, self._lane())
        self._send(st, data)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path in RACED:
            _, st, data = _race(self.path, body, self._lane())
        else:
            _, st, data = _first(self.path, body, self._lane())
        self._send(st, data)


def main():
    if not UPSTREAMS and not DEFER_UPSTREAMS:
        raise SystemExit("EMBED_POOL_UPSTREAMS and EMBED_POOL_DEFER_UPSTREAMS "
                         "are both empty — set at least one upstream")
    host, port = ADDR.rsplit(":", 1)
    srv = ThreadingHTTPServer((host, int(port)), H)
    threading.Thread(target=_probe_loop, daemon=True).start()
    if CAP_URL:
        threading.Thread(target=_capacity_loop, daemon=True).start()
        print(f"embed-pool-shim on {ADDR} racing {len(UPSTREAMS)} "
              f"primaries + {len(DEFER_UPSTREAMS)} deferred "
              f"(after {DEFER_AFTER_S}s), capacity-weighted via "
              f"{CAP_URL}/{CAP_COLLECTION}, probe every "
              f"{PROBE_INTERVAL_S}s, timeout {TIMEOUT}s")
    else:
        print(f"embed-pool-shim on {ADDR} racing {len(UPSTREAMS)} "
              f"primaries + {len(DEFER_UPSTREAMS)} deferred "
              f"(after {DEFER_AFTER_S}s), probe every "
              f"{PROBE_INTERVAL_S}s, timeout {TIMEOUT}s")
    srv.serve_forever()


if __name__ == "__main__":
    main()
