#!/usr/bin/env python3
"""nest_outbox.py — durable store-and-forward spool for nest-agent.py
(card chaba-phone-store-forward, OPS-3130).

Mirror of the Chaba App's Kotlin Outbox (dev.chaba.phone.agent.Outbox):
every board-bound POST is appended to ~/outbox.jsonl first, then flushed
in order. Termux dies far more often than the native FGS (CachedFreezer,
FBE boot gate, swipes), and each death used to lose in-flight
heartbeats/phone-cmd results. The spool survives kill -9 and replays on
next start-all.sh.

Integration (see docs/kb/chaba-phone-nest-outbox.md):

    from nest_outbox import Outbox
    outbox = Outbox()                      # spools to ~/outbox.jsonl
    outbox.start()                         # daemon flush thread

    # where nest-agent.py currently does  requests.post(url, json=body):
    outbox.enqueue("job-heartbeat", "/job", body)
    outbox.enqueue("phone-cmd-result", "/comment", body)

Kinds: job-heartbeat | location-ping | phone-cmd-result | board-event |
telemetry-batch. Cap 200 — evicts oldest telemetry->heartbeat->board-
event->location; phone-cmd-result is NEVER dropped. Idempotency: each
item's UUID is injected as request_id (/comment) or idem (/job) so
board-api dedupes replays. Flush defers while battery <15% and not
charging (termux-battery-status). Retry: enqueue kick + daemon loop,
30s -> x2 -> 30min cap.

Stdlib only — no pip installs on the phone.
"""

import json
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid

BASE_URL = "https://idc03.taila0626a.ts.net:10000"
SPOOL = os.path.expanduser("~/outbox.jsonl")
MAX_ITEMS = 200
BASE_BACKOFF_S = 30
MAX_BACKOFF_S = 1800
BATTERY_DEFER_PCT = 15
BATTERY_RECHECK_S = 300

# drop priority — lower evicts first; phone-cmd-result absent = never
DROP_PRIORITY = {
    "telemetry-batch": 0,
    "job-heartbeat": 1,
    "board-event": 2,
    "location-ping": 3,
}


def _post(path, payload):
    """Blocking POST; returns (ok, retryable, status)."""
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        BASE_URL + path, data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return True, False, r.status
    except urllib.error.HTTPError as e:
        retryable = e.code in (408, 429) or e.code >= 500
        return False, retryable, e.code
    except Exception:
        return False, True, 0


def _battery_deferred():
    """True when battery <15% and not charging. Fails open (flush) when
    termux-battery-status is unavailable — a missing API must not wedge
    the queue."""
    try:
        out = subprocess.run(
            ["termux-battery-status"], capture_output=True, text=True,
            timeout=5).stdout
        st = json.loads(out)
        pct = int(st.get("percentage", 100))
        if pct >= BATTERY_DEFER_PCT:
            return False
        return st.get("status") not in ("CHARGING", "FULL")
    except Exception:
        return False


def _net_up():
    try:
        socket.create_connection(
            ("idc03.taila0626a.ts.net", 443), timeout=5).close()
        return True
    except Exception:
        return False


class Outbox:
    """JSONL spool + ordered flush. Thread-safe; one flush at a time."""

    def __init__(self, path=SPOOL):
        self.path = path
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._backoff = BASE_BACKOFF_S
        self.items = self._load()
        self._tombstones = set()
        self.last_error = None
        self.last_flush_at = 0

    # ---------------------------------------------------------- spool io

    def _load(self):
        items = []
        try:
            with open(self.path) as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        items.append(json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass
        return items

    def _append(self, item):
        with open(self.path, "a") as f:
            f.write(json.dumps(item, separators=(",", ":")) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _sync(self):
        """Adopt on-disk items this process doesn't know about — lines
        appended by a second Outbox instance or by hand. Without this,
        the next _rewrite() would silently drop them (single-instance
        assumption). Tombstoned ids — items this process already
        flushed, evicted or coalesced away — are never re-adopted."""
        disk = [it for it in self._load()
                if isinstance(it, dict) and it.get("id")]
        if not disk:
            return
        known = {it.get("id") for it in self.items}
        extra = [it for it in disk
                 if it["id"] not in known
                 and it["id"] not in self._tombstones]
        if extra:
            self.items = sorted(self.items + extra,
                                key=lambda it: it.get("created_at") or 0)

    def _drop(self, item):
        """Tombstone an id this process removed, so _sync never
        resurrects its stale spool line."""
        self._tombstones.add(item.get("id"))
        if len(self._tombstones) > 2000:
            self._tombstones = set(list(self._tombstones)[-1000:])

    def _rewrite(self):
        self._sync()          # never clobber foreign appends
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            for it in self.items:
                f.write(json.dumps(it, separators=(",", ":")) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    # ------------------------------------------------------------ enqueue

    def enqueue(self, kind, path, payload, coalesce=False):
        """Append + kick a flush. Returns the item id (idempotency key).
        coalesce=True drops older queued items of the same kind+path —
        use for heartbeats (periodic state, newest wins)."""
        item = {
            "id": uuid.uuid4().hex,
            "kind": kind, "path": path, "payload": payload,
            "created_at": int(time.time() * 1000),
            "attempts": 0, "last_error": None,
        }
        with self._lock:
            if coalesce:
                dropped = [q for q in self.items
                           if q["kind"] == kind and q["path"] == path]
                for q in dropped:
                    self._drop(q)
                self.items = [q for q in self.items
                              if not (q["kind"] == kind
                                      and q["path"] == path)]
                self._rewrite()
            self.items.append(item)
            # append BEFORE cap: a cap eviction rewrites the whole file
            # (new item included) — appending after would duplicate it
            self._append(item)
            self._cap()
        self._wake.set()
        return item["id"]

    def _cap(self):
        dropped = False
        while len(self.items) > MAX_ITEMS:
            victim = None
            for q in self.items:          # oldest-first scan
                prio = DROP_PRIORITY.get(q["kind"])
                if prio is not None and (victim is None
                                         or prio < victim[0]):
                    victim = (prio, q)
            if victim is None:
                break                     # only phone-cmd-results left
            self._drop(victim[1])
            self.items.remove(victim[1])
            dropped = True
        if dropped:
            self._rewrite()

    # -------------------------------------------------------------- flush

    def _flush_pass(self):
        if _battery_deferred():
            return BASE_BACKOFF_S * 10    # recheck in ~5min
        if not _net_up():
            return self._bump_backoff()
        with self._lock:
            self._sync()                # adopt foreign appends first
        rotations = 0
        max_rot = max(1, len(self.items))
        while True:
            with self._lock:
                if not self.items:
                    self._backoff = BASE_BACKOFF_S
                    self.last_flush_at = int(time.time())
                    return 0
                item = self.items[0]
            body = dict(item["payload"])
            if item["path"] == "/comment":
                body["request_id"] = item["id"]
            else:
                body["idem"] = item["id"]
            ok, retryable, status = _post(item["path"], body)
            with self._lock:
                if ok:
                    self._drop(item)
                    if self.items and self.items[0]["id"] == item["id"]:
                        self.items.pop(0)
                    self._backoff = BASE_BACKOFF_S
                    self.last_flush_at = int(time.time())
                    self.last_error = None
                    self._rewrite()
                    continue
                item["attempts"] += 1
                item["last_error"] = f"http {status}" if status \
                    else "network"
                self.last_error = item["last_error"]
                if retryable:
                    self._rewrite()
                    return self._bump_backoff()
                # 4xx poison — rotate to back, never drop, don't jam
                if self.items and self.items[0]["id"] == item["id"]:
                    self.items.append(self.items.pop(0))
                self._rewrite()
                rotations += 1
                if rotations >= max_rot:
                    return self._bump_backoff()

    def _bump_backoff(self):
        b = self._backoff
        self._backoff = min(self._backoff * 2, MAX_BACKOFF_S)
        return b

    def flush_once(self):
        """Single pass; returns seconds until next retry (0 = drained)."""
        if not self._flush_lock.acquire(blocking=False):
            return 1
        try:
            return self._flush_pass()
        finally:
            self._flush_lock.release()

    def start(self):
        """Daemon thread: flush on enqueue wake or backoff expiry."""
        def loop():
            while not self._stop.is_set():
                wait = self.flush_once()
                self._wake.wait(timeout=max(1, wait))
                self._wake.clear()
        threading.Thread(target=loop, daemon=True,
                         name="nest-outbox").start()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def stats(self):
        with self._lock:
            by_kind = {}
            for q in self.items:
                by_kind[q["kind"]] = by_kind.get(q["kind"], 0) + 1
            return {"depth": len(self.items), "by_kind": by_kind,
                    "backoff_s": self._backoff,
                    "last_error": self.last_error,
                    "last_flush_at": self.last_flush_at}
