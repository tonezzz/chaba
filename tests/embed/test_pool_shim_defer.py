"""Unit tests for embed-pool-shim's deferred tier (MEM-0805 lane B).
Local stub HTTP servers only — verifies deferred upstreams join the
/api/embed race after DEFER_AFTER_S and never before."""
import importlib.util
import json
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


shim = load("embed_pool_shim", "scripts/nest/embed-pool-shim.py")


def _stub(delay_s, tag):
    """Tiny ollama-shaped /api/embed stub; records hit times."""
    hits = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            hits.append(time.time())
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            time.sleep(delay_s)
            body = json.dumps({"embeddings": [[tag]]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass  # client (race loser) already hung up

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}", hits


class DeferTier(unittest.TestCase):
    def setUp(self):
        self._saved = {k: getattr(shim, k) for k in
                       ("UPSTREAMS", "DEFER_UPSTREAMS", "DEFER_AFTER_S",
                        "TIMEOUT", "DEAD_AFTER", "DEAD_COOLDOWN_S",
                        "ABORT_LOSERS")}
        self._stats_saved = dict(shim._stats)
        shim.TIMEOUT = 5
        shim.DEAD_AFTER = 99
        shim.DEAD_COOLDOWN_S = 60
        shim.DEFER_AFTER_S = 0.4
        shim.ABORT_LOSERS = False

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(shim, k, v)
        shim._stats.clear()
        shim._stats.update(self._stats_saved)

    def _wire(self, primaries, deferred):
        shim.UPSTREAMS = primaries
        shim.DEFER_UPSTREAMS = deferred
        shim._stats.clear()
        for u in primaries + deferred:
            shim._stats[u] = {"wins": 0, "fails": 0, "last_ms": 0,
                              "consec": 0, "dead_until": 0.0}

    def test_deferred_waits_for_primary(self):
        fast_p, hits_p = _stub(0.05, 1)
        slow_d, hits_d = _stub(0.05, 2)
        self._wire([fast_p], [slow_d])
        t0 = time.time()
        u, st, data = shim._race("/api/embed", b"{}")
        self.assertEqual(st, 200)
        self.assertEqual(u, fast_p)
        # primary won well before the defer window — deferred never fired
        self.assertLess(time.time() - t0, shim.DEFER_AFTER_S)
        self.assertEqual(hits_d, [])
        self.assertEqual(len(hits_p), 1)

    def test_deferred_joins_when_primaries_slow(self):
        slow_p, hits_p = _stub(3.0, 1)
        fast_d, hits_d = _stub(0.05, 2)
        self._wire([slow_p], [fast_d])
        t0 = time.time()
        u, st, data = shim._race("/api/embed", b"{}")
        elapsed = time.time() - t0
        self.assertEqual(st, 200)
        self.assertEqual(u, fast_d)
        self.assertGreaterEqual(elapsed, shim.DEFER_AFTER_S)
        self.assertEqual(len(hits_d), 1)

    def test_no_defer_config_races_primaries_only(self):
        fast_p, hits_p = _stub(0.05, 1)
        slow_p2, hits_p2 = _stub(3.0, 9)
        self._wire([fast_p, slow_p2], [])
        u, st, _ = shim._race("/api/embed", b"{}")
        self.assertEqual(st, 200)
        self.assertEqual(u, fast_p)

    def test_losing_call_is_cancelled_not_counted_as_failure(self):
        """A race loser must not burn TIMEOUT seconds of upstream CPU nor
        be recorded as a failed call (the latter tripped dead-cooldown on
        con01 after 3 lost races and took a healthy upstream out of the
        pool). Regression for the bge-m3 timeout storm."""
        fast_p, hits_p = _stub(0.05, 1)
        slow_p2, hits_p2 = _stub(3.0, 9)
        self._wire([fast_p, slow_p2], [])
        t0 = time.time()
        u, st, _ = shim._race("/api/embed", b"{}")
        elapsed = time.time() - t0
        self.assertEqual(st, 200)
        self.assertEqual(u, fast_p)
        self.assertLess(elapsed, 1.0, "race waited for the losing call")
        # Give the loser's worker a moment to unwind and record its result.
        time.sleep(0.3)
        self.assertEqual(shim._stats[slow_p2]["fails"], 0,
                         "cancelled loser was counted as an upstream failure")
        self.assertEqual(shim._stats[slow_p2]["consec"], 0)
        self.assertEqual(shim._stats[fast_p]["wins"], 1)

    def test_loser_sockets_not_shut_down_by_default(self):
        """Default (ABORT_LOSERS=False): losing requests are allowed to
        finish upstream instead of being cancelled by socket shutdown.
        Cancelling mid-compute embeds made ollama log 400 and could leave
        llama.cpp's embed runner spinning (2026-12-27 idc02 triage)."""
        calls = []
        real_abort = shim._abort_inflight
        shim._abort_inflight = lambda *a: calls.append(a)
        try:
            fast_p, _ = _stub(0.05, 1)
            slow_p2, _ = _stub(0.5, 9)
            self._wire([fast_p, slow_p2], [])
            u, st, _ = shim._race("/api/embed", b"{}")
            self.assertEqual(st, 200)
            self.assertEqual(u, fast_p)
            time.sleep(0.2)
            self.assertEqual(calls, [], "loser was aborted with ABORT_LOSERS off")
            self.assertEqual(shim._stats[slow_p2]["fails"], 0)
        finally:
            shim._abort_inflight = real_abort

    def test_loser_socket_shutdown_opt_in(self):
        """ABORT_LOSERS=True restores the old socket-level cancellation
        escape hatch (raw socket shutdown because ollama sends headers only
        AFTER computing; a response-handle close alone cannot unblock)."""
        captured = {}
        real_abort = shim._abort_inflight

        def spy(winner_sock, sockets):
            captured["winner"] = winner_sock
            captured["sockets"] = list(sockets)
            return real_abort(winner_sock, sockets)

        shim._abort_inflight = spy
        shim.ABORT_LOSERS = True
        try:
            fast_p, _ = _stub(0.05, 1)
            slow_p2, _ = _stub(3.0, 9)
            self._wire([fast_p, slow_p2], [])
            u, st, _ = shim._race("/api/embed", b"{}")
            self.assertEqual(st, 200)
            self.assertEqual(u, fast_p)
            time.sleep(0.2)
            self.assertGreaterEqual(len(captured["sockets"]), 1)
            losers = [s for s, _ in captured["sockets"]
                      if s is not captured["winner"]]
            self.assertTrue(losers, "no losing socket was captured")
            for s in losers:
                with self.assertRaises(OSError):
                    s.send(b"x")
        finally:
            shim._abort_inflight = real_abort


def _flaky_stub():
    """Ollama-shaped stub that 500s while state['fail'] is set and 200s
    after — exercises the dead-cooldown breaker without real network
    failures. Returns (url, state, server)."""
    state = {"fail": True, "hits": 0}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            state["hits"] += 1
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if state["fail"]:
                body, code = b'{"error":"boom"}', 500
            else:
                body = json.dumps({"embeddings": [[2]]}).encode()
                code = 200
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass  # client (race loser) already hung up

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}", state, srv


class DeadCooldown(unittest.TestCase):
    """Circuit breaker (card embed-pool-shim-fast-fail-for-dead-upstr,
    soak 2026-11-08): DEAD_AFTER consecutive failures parks an upstream
    for DEAD_COOLDOWN_S — it is excluded from races while parked, gets a
    half-open retry after the cooldown, and a win resets the streak."""

    def setUp(self):
        self._saved = {k: getattr(shim, k) for k in
                       ("UPSTREAMS", "DEFER_UPSTREAMS", "DEFER_AFTER_S",
                        "TIMEOUT", "DEAD_AFTER", "DEAD_COOLDOWN_S")}
        self._stats_saved = dict(shim._stats)
        shim.TIMEOUT = 5
        shim.DEFER_UPSTREAMS = []
        shim.DEFER_AFTER_S = 60
        shim.DEAD_AFTER = 2
        shim.DEAD_COOLDOWN_S = 0.4

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(shim, k, v)
        shim._stats.clear()
        shim._stats.update(self._stats_saved)

    def _wire(self, primaries, deferred):
        shim.UPSTREAMS = primaries
        shim.DEFER_UPSTREAMS = deferred
        shim._stats.clear()
        for u in primaries + deferred:
            shim._stats[u] = {"wins": 0, "fails": 0, "last_ms": 0,
                              "consec": 0, "dead_until": 0.0}

    def test_failing_upstream_parks_and_sits_out(self):
        flaky, state, srv = _flaky_stub()
        fast, _ = _stub(0.05, 1)
        self._wire([flaky, fast], [])
        try:
            for _ in range(shim.DEAD_AFTER):
                u, st, _ = shim._race("/api/embed", b"{}")
                self.assertEqual(st, 200)
                self.assertEqual(u, fast)  # 500s never win the race
            self.assertEqual(state["hits"], shim.DEAD_AFTER)
            self.assertGreater(shim._stats[flaky]["dead_until"],
                               time.time())
            # Parked: further races must not spawn it at all.
            for _ in range(3):
                shim._race("/api/embed", b"{}")
            self.assertEqual(state["hits"], shim.DEAD_AFTER)
            self.assertEqual(shim._stats[flaky]["fails"],
                             shim.DEAD_AFTER)
        finally:
            srv.shutdown()

    def test_parked_upstream_half_opens_and_recovers(self):
        flaky, state, srv = _flaky_stub()
        fast, _ = _stub(0.05, 1)
        self._wire([flaky, fast], [])
        try:
            for _ in range(shim.DEAD_AFTER):
                shim._race("/api/embed", b"{}")
            parked_hits = state["hits"]
            state["fail"] = False  # upstream recovers during cooldown
            time.sleep(shim.DEAD_COOLDOWN_S + 0.15)
            u, st, _ = shim._race("/api/embed", b"{}")
            self.assertEqual(st, 200)
            # Recovered upstream answers instantly — wins the half-open race.
            self.assertEqual(u, flaky)
            self.assertGreater(state["hits"], parked_hits)
            st_flaky = shim._stats[flaky]
            self.assertEqual(st_flaky["consec"], 0)
            self.assertEqual(st_flaky["dead_until"], 0.0)
            self.assertEqual(st_flaky["wins"], 1)
        finally:
            srv.shutdown()


class SaturatedPrimaryYield(unittest.TestCase):
    """2026-12-23 wedge: when capacity marks EVERY alive primary
    saturated/not-ready, the deferred overflow tier is the healthy path
    and must not wait out DEFER_AFTER_S behind doomed primaries."""

    def setUp(self):
        self._saved = {k: getattr(shim, k) for k in
                       ("UPSTREAMS", "DEFER_UPSTREAMS", "DEFER_AFTER_S",
                        "TIMEOUT", "DEAD_AFTER", "DEAD_COOLDOWN_S",
                        "CAP_URL")}
        self._stats_saved = dict(shim._stats)
        self._cap_saved = dict(shim._cap["by_upstream"])
        shim.TIMEOUT = 5
        shim.DEAD_AFTER = 99
        shim.DEAD_COOLDOWN_S = 60
        shim.DEFER_AFTER_S = 0.4
        shim.CAP_URL = "http://mddb/v1"
        shim._cap["by_upstream"] = {}

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(shim, k, v)
        shim._cap["by_upstream"] = self._cap_saved
        shim._stats.clear()
        shim._stats.update(self._stats_saved)

    def _wire(self, primaries, deferred):
        shim.UPSTREAMS = primaries
        shim.DEFER_UPSTREAMS = deferred
        shim._stats.clear()
        for u in primaries + deferred:
            shim._stats[u] = {"wins": 0, "fails": 0, "last_ms": 0,
                              "consec": 0, "slow": 0,
                              "dead_until": 0.0, "slow_until": 0.0}

    def _saturate(self, u):
        shim._cap["by_upstream"][u] = {
            "upstream": u, "embed_ready": True,
            "load_per_core": shim.SAT_LOAD_CORE + 1,
            "queue_depth": 0, "ts": time.time()}

    def test_all_primaries_penalized_fires_deferred_immediately(self):
        slow_p, hits_p = _stub(3.0, 1)
        fast_d, hits_d = _stub(0.05, 2)
        self._wire([slow_p], [fast_d])
        self._saturate(slow_p)
        t0 = time.time()
        u, st, _ = shim._race("/api/embed", b"{}")
        elapsed = time.time() - t0
        self.assertEqual(st, 200)
        self.assertEqual(u, fast_d)
        self.assertLess(elapsed, shim.DEFER_AFTER_S,
                        "deferred tier waited out the defer window "
                        "behind an all-penalized primary set")
        self.assertEqual(len(hits_d), 1)

    def test_preferred_primary_keeps_defer_window(self):
        fast_p, hits_p = _stub(0.05, 1)
        slow_p2, hits_p2 = _stub(3.0, 9)
        fast_d, hits_d = _stub(0.05, 2)
        self._wire([fast_p, slow_p2], [fast_d])
        self._saturate(slow_p2)  # one primary still preferred
        t0 = time.time()
        u, st, _ = shim._race("/api/embed", b"{}")
        self.assertEqual(st, 200)
        self.assertEqual(u, fast_p)
        self.assertLess(time.time() - t0, shim.DEFER_AFTER_S)
        self.assertEqual(hits_d, [])


class ProbeRecovery(unittest.TestCase):
    """Half-open prober (2026-12-23 wedge): park marks used to clear only
    by WINNING a race — a healthy-but-slower upstream is aborted by the
    faster winner before it can record, so its mark never cleared. The
    prober gives parked upstreams a direct tiny embed instead."""

    def setUp(self):
        self._saved = {k: getattr(shim, k) for k in
                       ("UPSTREAMS", "DEFER_UPSTREAMS", "DEFER_AFTER_S",
                        "TIMEOUT", "DEAD_AFTER", "DEAD_COOLDOWN_S")}
        self._stats_saved = dict(shim._stats)
        shim.TIMEOUT = 5
        shim.DEFER_UPSTREAMS = []
        shim.DEFER_AFTER_S = 60
        shim.DEAD_AFTER = 1
        shim.DEAD_COOLDOWN_S = 60

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(shim, k, v)
        shim._stats.clear()
        shim._stats.update(self._stats_saved)

    def _wire(self, primaries, deferred):
        shim.UPSTREAMS = primaries
        shim.DEFER_UPSTREAMS = deferred
        shim._stats.clear()
        for u in primaries + deferred:
            shim._stats[u] = {"wins": 0, "fails": 0, "last_ms": 0,
                              "consec": 0, "slow": 0,
                              "dead_until": 0.0, "slow_until": 0.0}

    def test_probe_clears_dead_and_slow_marks(self):
        parked, hits = _stub(0.05, 1)
        self._wire([parked], [])
        shim._stats[parked]["dead_until"] = time.time() + 60
        shim._stats[parked]["slow_until"] = time.time() + 60
        shim._stats[parked]["consec"] = 7
        shim._stats[parked]["slow"] = 3
        shim._probe_pass()
        self.assertEqual(len(hits), 1, "parked upstream was not probed")
        s = shim._stats[parked]
        self.assertEqual(s["dead_until"], 0.0)
        self.assertEqual(s["slow_until"], 0.0)
        self.assertEqual(s["consec"], 0)
        self.assertEqual(s["slow"], 0)
        self.assertEqual(s["wins"], 1)

    def test_probe_failure_reparks(self):
        flaky, state, srv = _flaky_stub()
        self._wire([flaky], [])
        try:
            shim._stats[flaky]["dead_until"] = time.time() + 60
            shim._probe_pass()
            self.assertEqual(state["hits"], 1)
            s = shim._stats[flaky]
            self.assertGreater(s["dead_until"], time.time(),
                               "failed probe did not re-park upstream")
            self.assertEqual(s["consec"], 1)
        finally:
            srv.shutdown()

    def test_no_parked_upstreams_means_no_probe(self):
        healthy, hits = _stub(0.05, 1)
        self._wire([healthy], [])
        shim._probe_pass()
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
