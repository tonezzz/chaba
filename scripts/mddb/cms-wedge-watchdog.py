#!/usr/bin/env python3
"""cms-wedge-watchdog.py — probe mddb-cms :11027, alert + gated auto-restart.

Incident class 2026-12-14 (card mddb-cms-wedge-healthcheck, ref MEM-2364):
mddb-cms.service on idc03 stayed active(running) ~28h while its TCP accept
queue filled — every client (fleet MDDB_BASE_URL default
http://100.102.134.91:11027, board-api mirrors, market-sentiment publish
path) timed out. Detected only via job mddb_error URLError timeouts; the
02:30 mddb-backup cms leg burned 3h20m and the unit hit its 4h cap.
Manual `systemctl --user restart` recovered in <1min (bbolt replay +
vector rebuild ~30-170s). A 2-min probe catches this class in minutes.

2026-12-19 write-canary follow-up (card ops-mddb-watchdog-write-probe,
ref MEM-2549 / incident ops-mddb-write-storm): the 2026-12-15 write
storm wedged /v1/add for ~5h (handlers 18-32min, embed queue 4000/4000)
while GET /health stayed 200 — the health-only probe stayed green the
whole time. Each run now ALSO:

  - POSTs a tiny /v1/add canary to a dedicated probe collection
    (MDDB_CMS_PROBE_COLLECTION, default mddb-cms-wedge-watchdog; fixed
    key upserted every run) with curl --max-time
    MDDB_CMS_WRITE_TIMEOUT_S (default 10s — TOTAL wall time; urllib's
    timeout is per-read and a trickling wedged handler never trips it).
    No skipEmbeddings: the canary must measure the real write path,
    embed-queue wait included — that wait IS the wedge signal.
  - GETs /v1/vector-stats (same endpoint scripts/ada/embed-probe.py
    reads) and surfaces the cms embed-queue depth/size/dropped in state,
    --check, and every alert comment. Depth >= MDDB_CMS_QUEUE_ALERT_DEPTH
    (default 3000, embed-probe's crit threshold) posts a deduped
    EMBED QUEUE SATURATED comment on the alert card; draining below
    MDDB_CMS_QUEUE_OK_DEPTH (default 500) posts EMBED QUEUE DRAINED.
    Queue stats are observational — a stats timeout never counts as a
    probe failure (vector-stats legitimately runs >10s under load).

A run FAILS when EITHER probe fails, so write-only wedges now drive the
same consecutive-failure -> alert -> gated auto-restart episode as a
health wedge (restart is the documented recovery for this class; the
backup/cooldown/daily-cap/activating gates are unchanged). Post-restart
wait requires BOTH /health 200 and a successful canary write.

Runs ON idc03 via the ssot.jobs.yml timer (job mddb-cms-wedge-watchdog).
Each run:

  1. GETs http://100.102.134.91:11027/health with a short curl timeout
     (MDDB_CMS_HEALTH_URL / --url override; MDDB_CMS_PROBE_TIMEOUT_S).
  2. POSTs the /v1/add write canary (URL derived from the health URL's
     base — MDDB_CMS_WRITE_URL overrides; MDDB_CMS_VECTOR_STATS_URL for
     the stats read).
  3. Tracks consecutive failures in
     ~/.local/state/mddb-cms-wedge-watchdog/state.json.
  4. After MDDB_CMS_ALERT_AFTER (default 2, ~4min at the 2min cadence)
     posts ONE deduped alert: ensure/reopen the board-api card
     `mddb-cms-wedge-alert` and comment the probe detail.
  5. After MDDB_CMS_RESTART_AFTER (default 3, ~6min) restarts
     mddb-cms.service — gated: skipped while mddb-backup.service is
     active/activating/reloading (same guard as restart-with-health.sh /
     ops-daily-restart.sh), while the target unit itself is
     activating/reloading (mid bbolt replay / vector rebuild), inside the
     restart cooldown (MDDB_CMS_RESTART_COOLDOWN_S, default 20min), or
     past the daily budget (MDDB_CMS_MAX_RESTARTS_PER_DAY, default 12 —
     raised from 6 on 2026-12-21 after a multi-episode day exhausted the
     budget by ~01:50 and left a live wedge un-restarted for ~25min;
     cooldown + backup/activating guards remain the loop bound).
  6. Post-restart it polls health+canary for
     MDDB_CMS_POST_RESTART_WAIT_S (default 120s — /health returns 503
     through the bbolt replay + vector-index rebuild, ~60-110s observed)
     and comments the outcome; a later ok probe posts
     RECOVERED, closes the episode, and moves the alert card to done
     (close_pending retries the close on later ok runs if the board
     flaps; the card is shared with the embed-queue saturation alert,
     so it closes only when BOTH conditions are clear).

2026-12-19 warmup-grace follow-up (card
mddb-cms-compaction-ops-gaps-wedge-watch-8a66ff, ref the manual
mddb-cms compact on idc03-disk-full-mddb-growth): 6min after the
compact+swap restart, /health answered 200 while API routes were still
unregistered — the write canary 404'd, consecutive_failures hit
RESTART_AFTER, and the watchdog SIGTERM->SIGKILLed a healthy-starting
instance (~40s extra downtime; vector indexes finished rebuilding ~2min
later). A run now computes a WARMUP signal and suppresses the alert +
restart + milestone actions while it holds (probe failures still count,
so a genuinely broken post-warmup service restarts on the first failing
run after warmup ends — no added detection latency):

  - unit age < MDDB_CMS_WARMUP_GRACE_S (default 900s): covers the
    pre-route-registration window where every /v1/* 404s. Age comes
    from `systemctl --user show` start timestamps (USec / Monotonic /
    formatted, whichever the host's systemd exposes) — the unit reads
    'active' long before routes serve, so is-active alone cannot see
    this phase.
  - /v1/vector-stats still reporting index progress (indexProgress /
    vectorIndex.ready==false), bounded by MDDB_CMS_WARMUP_MAX_S
    (default 5400s): covers long rebuilds past the grace — checkpoint-
    less banks rebuild 45-60min (docs/ssot/jobs/mddb/
    2026-12-08-follower-warmup-health-eval.yml). The max bound keeps a
    stuck loader from suppressing restart forever; stats being
    unreachable (early warmup) simply falls through to the age grace.

2026-12-22 maintenance-flag follow-up (card
mddb-wedge-watchdog-canary-io-false-positive, ref the 23:06 false
restart that killed fts-reindex attempt 1): planned heavy IO on
mddb-cms (fts-reindex scans, compact lanes, backup-adjacent ops)
stalls the write canary past its 10s max-time while the service is
healthy — indistinguishable from a real wedge by probe results alone.
IO-pressure/load heuristics were rejected: the 2026-12-22 12:18 REAL
wedge (search concurrency saturated, one /v1/add handler 2m20s) looks
identical under load, so automatic suppression would delay exactly the
detection this watchdog exists for. Instead the operator DECLARES the
window: while the flag file
~/.local/state/mddb-ops-maintenance/active (MDDB_CMS_MAINTENANCE_FLAG)
exists and is younger than MDDB_CMS_MAINTENANCE_FLAG_MAX_AGE_S
(default 6h — a forgotten flag cannot suppress forever), runs suppress
the alert/restart/milestone actions exactly like WARMUP does: probe
failures still count toward consecutive_failures, so the first failing
run after the flag clears restarts immediately if the service is
genuinely wedged — zero added detection latency for undeclared wedges.
One deduped MAINTENANCE SUPPRESSION comment is posted per suppressed
episode for the audit trail. The mddb-ops-maintenance playbook's
compact lane creates/removes the flag itself; manual heavy-IO ops
(fts-reindex etc.) must `touch` it for the op window and remove it
after (or let the max-age bound it).

Unlike scripts/litellm/liveliness-watchdog.py (alert-only — auto-
remediation was gated behind a card decision there), this watchdog DOES
auto-restart: the card's done-when requires auto-recovery, and restart is
bounded by cooldown + daily cap + the backup/activating guards. A wedge
overlapping the 02:30->~06:30 backup window alerts immediately but defers
restart until the backup unit exits (worst case its 4h cap) — same
deference contract as every other mddb restart path.

Board: BOARD_API env or https://idc03.taila0626a.ts.net:10000 (the job
pins http://127.0.0.1:8787 — board-api's localhost listener on idc03).
Usage: cms-wedge-watchdog.py [--url URL] [--dry-run] [--check]
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

STATE = Path(os.environ.get(
    "MDDB_CMS_WATCHDOG_STATE",
    os.path.expanduser("~/.local/state/mddb-cms-wedge-watchdog/state.json")))
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = "mddb-cms-wedge-alert"
URL = os.environ.get(
    "MDDB_CMS_HEALTH_URL", "http://100.102.134.91:11027/health")
UNIT = os.environ.get("MDDB_CMS_WATCHDOG_UNIT", "mddb-cms.service")
BACKUP_UNIT = os.environ.get("MDDB_CMS_BACKUP_UNIT", "mddb-backup.service")
PROBE_TIMEOUT_S = int(os.environ.get("MDDB_CMS_PROBE_TIMEOUT_S", "8"))
WRITE_TIMEOUT_S = int(os.environ.get("MDDB_CMS_WRITE_TIMEOUT_S", "10"))
STATS_TIMEOUT_S = int(os.environ.get("MDDB_CMS_STATS_TIMEOUT_S", "10"))
PROBE_COLLECTION = os.environ.get(
    "MDDB_CMS_PROBE_COLLECTION", "mddb-cms-wedge-watchdog")
PROBE_KEY = os.environ.get("MDDB_CMS_PROBE_KEY", "canary")
QUEUE_ALERT_DEPTH = int(os.environ.get("MDDB_CMS_QUEUE_ALERT_DEPTH", "3000"))
QUEUE_OK_DEPTH = int(os.environ.get("MDDB_CMS_QUEUE_OK_DEPTH", "500"))
ALERT_AFTER = int(os.environ.get("MDDB_CMS_ALERT_AFTER", "2"))
RESTART_AFTER = int(os.environ.get("MDDB_CMS_RESTART_AFTER", "3"))
RESTART_COOLDOWN_S = int(os.environ.get("MDDB_CMS_RESTART_COOLDOWN_S", "1200"))
MAX_RESTARTS_PER_DAY = int(os.environ.get("MDDB_CMS_MAX_RESTARTS_PER_DAY", "12"))
POST_RESTART_WAIT_S = int(os.environ.get("MDDB_CMS_POST_RESTART_WAIT_S", "120"))
RESTART_SUBPROC_TIMEOUT_S = int(
    os.environ.get("MDDB_CMS_RESTART_SUBPROC_TIMEOUT_S", "150"))
WARMUP_GRACE_S = int(os.environ.get("MDDB_CMS_WARMUP_GRACE_S", "900"))
WARMUP_MAX_S = int(os.environ.get("MDDB_CMS_WARMUP_MAX_S", "5400"))
MAINT_FLAG = Path(os.environ.get(
    "MDDB_CMS_MAINTENANCE_FLAG",
    os.path.expanduser("~/.local/state/mddb-ops-maintenance/active")))
MAINT_FLAG_MAX_AGE_S = int(os.environ.get(
    "MDDB_CMS_MAINTENANCE_FLAG_MAX_AGE_S", "21600"))
ICT = timezone(timedelta(hours=7))


def now_iso() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d %H:%M")


def now_epoch() -> float:
    return datetime.now(tz=timezone.utc).timestamp()


# ------------------------------------------------------------------ probe
def probe(url: str, timeout_s: int) -> dict:
    """Returns {ok, status, detail}. ok = HTTP 200 within timeout."""
    try:
        r = subprocess.run(
            ["curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
             "--max-time", str(timeout_s), url],
            capture_output=True, text=True, timeout=timeout_s + 5)
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": 0, "detail": "curl timeout"}
    except Exception as e:
        return {"ok": False, "status": 0,
                "detail": f"{type(e).__name__}: {e}"}
    code = (r.stdout or "").strip()
    if r.returncode != 0:
        err = (r.stderr or "").strip().splitlines()
        return {"ok": False, "status": 0,
                "detail": f"curl rc={r.returncode} {err[-1] if err else ''}"[:200]}
    try:
        status = int(code)
    except ValueError:
        return {"ok": False, "status": 0, "detail": f"bad http_code {code!r}"}
    return {"ok": status == 200, "status": status,
            "detail": "" if status == 200 else f"http {status}"}


def write_probe(url: str, timeout_s: int) -> dict:
    """POST a tiny /v1/add canary doc; ok = HTTP 200 within --max-time.

    curl --max-time bounds TOTAL wall time — urllib's timeout is per-read,
    so a wedged handler trickling bytes would never trip it. The canary
    deliberately does NOT pass skipEmbeddings: the embed-queue wait inside
    /v1/add is exactly the signal this probe exists to catch (the
    2026-12-15 write storm held adds 18-32min at queue 4000/4000 while
    /health stayed 200). Fixed key -> upsert, one doc total; ~720 tiny
    embed jobs/day is negligible against the 4000-deep queue.
    """
    body = json.dumps({
        "collection": PROBE_COLLECTION,
        "key": PROBE_KEY,
        "lang": "en",
        "contentMd": f"cms-wedge-watchdog write canary — {now_iso()} ICT",
        "meta": {"kind": ["ops-probe"], "source": ["cms-wedge-watchdog"],
                 "ts": [datetime.now(timezone.utc)
                        .isoformat(timespec="seconds")]},
    })
    try:
        r = subprocess.run(
            ["curl", "-sS", "-X", "POST",
             "-H", "content-type: application/json",
             "--data-binary", "@-", "--max-time", str(timeout_s),
             "-w", "\n%{http_code} %{time_total}", url],
            input=body, capture_output=True, text=True,
            timeout=timeout_s + 5)
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": 0, "detail": "curl timeout",
                "elapsed_s": float(timeout_s)}
    except Exception as e:
        return {"ok": False, "status": 0,
                "detail": f"{type(e).__name__}: {e}", "elapsed_s": 0.0}
    parts = (r.stdout or "").rsplit("\n", 1)
    resp_body = parts[0] if len(parts) > 1 else ""
    tail = parts[-1].split()
    try:
        status = int(tail[0])
        elapsed = float(tail[1]) if len(tail) > 1 else 0.0
    except (IndexError, ValueError):
        status, elapsed = 0, 0.0
    if r.returncode != 0:
        err = (r.stderr or "").strip().splitlines()
        return {"ok": False, "status": status,
                "detail": f"curl rc={r.returncode} "
                          f"{err[-1] if err else ''}"[:200],
                "elapsed_s": elapsed}
    api_err = ""
    try:
        j = json.loads(resp_body)
        if isinstance(j, dict) and j.get("error"):
            api_err = str(j["error"])[:160]
    except Exception:
        pass
    ok = status == 200 and not api_err
    return {"ok": ok, "status": status,
            "detail": "" if ok else (api_err or f"http {status}"),
            "elapsed_s": elapsed}


def vector_stats(url: str, timeout_s: int) -> "dict | None":
    """GET /v1/vector-stats -> full JSON dict; None on any failure.
    Observational only — never a probe failure (vector-stats legitimately
    runs >10s under load, per archive/mddb-stats-o1-counts). Callers read
    the `queue` block for embed depth and the index-progress fields for
    warmup detection."""
    try:
        r = subprocess.run(
            ["curl", "-sS", "--max-time", str(timeout_s), url],
            capture_output=True, text=True, timeout=timeout_s + 5)
        if r.returncode != 0:
            return None
        j = json.loads(r.stdout or "{}")
        return j if isinstance(j, dict) else None
    except Exception:
        return None


def vector_index_loading(stats: "dict | None") -> bool:
    """True while /v1/vector-stats reports the vector index still loading.
    mddb exposes the load as `indexProgress` (collectionsDone/Total,
    vectorsDone/Total, percent — present only while loading) and/or
    `vectorIndex.ready == false`; see
    docs/ssot/jobs/mddb/2026-12-08-follower-warmup-health-eval.yml.
    Absent fields (older mddb, unreachable stats) -> False."""
    if not isinstance(stats, dict):
        return False
    vi = stats.get("vectorIndex")
    if isinstance(vi, dict):
        if vi.get("ready") is False:
            return True
        prog = vi.get("progress")
        if isinstance(prog, dict) and prog:
            return True
    prog = stats.get("indexProgress")
    if isinstance(prog, dict) and prog:
        return True
    return False


def unit_start_age_s(unit: str) -> "float | None":
    """Seconds since the unit's main process started (None on error).
    The unit reads 'active' via is-active long before API routes
    register, so unit_state() alone cannot see the warmup window
    (2026-12-19 post-compact restart). systemd exposes the start time
    three ways across versions — try each:
      ExecMainStartTimestampUSec       (epoch µs; newer systemd)
      ExecMainStartTimestampMonotonic  (boot-relative µs + /proc/uptime;
                                        systemd 255 on con01 lacks USec)
      ExecMainStartTimestamp           (formatted wall clock, last resort)
    """
    try:
        r = subprocess.run(
            ["systemctl", "--user", "show", unit, "-p",
             "ExecMainStartTimestampUSec,ExecMainStartTimestampMonotonic,"
             "ExecMainStartTimestamp"],
            capture_output=True, text=True, timeout=15)
        props = {}
        for line in (r.stdout or "").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                props[k.strip()] = v.strip()
    except Exception:
        return None
    try:
        usec = int(props.get("ExecMainStartTimestampUSec") or 0)
        if usec > 0:
            return max(0.0, now_epoch() - usec / 1e6)
        mono = int(props.get("ExecMainStartTimestampMonotonic") or 0)
        if mono > 0:
            with open("/proc/uptime") as f:
                uptime_s = float(f.read().split()[0])
            return max(0.0, uptime_s - mono / 1e6)
        ts = props.get("ExecMainStartTimestamp") or ""
        if ts:
            # "Sat 2026-12-19 10:38:15 +07" — strip the weekday, %z eats tz
            dt = datetime.strptime(" ".join(ts.split()[1:]),
                                   "%Y-%m-%d %H:%M:%S %z")
            return max(0.0, now_epoch() - dt.timestamp())
    except Exception:
        return None
    return None


def warmup_status(age_s: "float | None", stats: "dict | None"
                  ) -> "tuple[bool, str]":
    """(warming, detail) — True while the service is in a known-startup
    transient where probe failures must not drive alert/restart:
      1. unit age < WARMUP_GRACE_S — covers bbolt replay + route
         registration (every /v1/* 404s while /health already 200s).
      2. vector-index load still reported by /v1/vector-stats, bounded
         by WARMUP_MAX_S so a stuck loader cannot suppress forever.
    stats=None (early warmup, routes not yet registered) falls through
    to the age grace — exactly the gap that caused the 2026-12-19
    false restart."""
    if age_s is not None and age_s < WARMUP_GRACE_S:
        return True, (f"unit up {int(age_s)}s < warmup grace "
                      f"{WARMUP_GRACE_S}s")
    if (age_s is None or age_s < WARMUP_MAX_S) \
            and vector_index_loading(stats):
        return True, (f"vector index load in progress "
                      f"(unit age {int(age_s) if age_s is not None else '?'}s)")
    return False, ""


def maintenance_active() -> "tuple[bool, str]":
    """(active, detail) — operator-declared maintenance kill-switch
    (card mddb-wedge-watchdog-canary-io-false-positive): planned heavy
    IO on mddb-cms stalls the write canary while the service is healthy
    (2026-12-22 23:06 false restart killed fts-reindex attempt 1).
    Flag file presence suppresses alert/restart/milestone actions;
    probe failures still count so post-flag breakage restarts on the
    first failing run — no added detection latency. A flag older than
    MAINT_FLAG_MAX_AGE_S is ignored so a forgotten flag cannot
    suppress forever; first line of the file is echoed into alerts."""
    try:
        mtime = MAINT_FLAG.stat().st_mtime
    except Exception:
        return False, ""
    age = now_epoch() - mtime
    if age > MAINT_FLAG_MAX_AGE_S:
        return False, (f"stale flag ignored ({int(age)}s > "
                       f"{MAINT_FLAG_MAX_AGE_S}s)")
    note = ""
    try:
        lines = MAINT_FLAG.read_text().splitlines()
        note = lines[0].strip()[:120] if lines else ""
    except Exception:
        pass
    detail = f"maintenance flag {MAINT_FLAG} ({int(age)}s old)"
    if note:
        detail += f" — {note}"
    return True, detail


def wait_ready(health_url: str, write_url: str, timeout_s: int,
               interval_s: int = 5) -> tuple[bool, str]:
    """Poll /health AND the write canary until both pass or timeout.
    Used post-restart — health 200 alone no longer proves the write path
    recovered (the 2026-12-15 wedge). Write probe skipped while health is
    still down (bbolt replay window) to keep polls fast."""
    deadline = now_epoch() + timeout_s
    last = "no probe yet"
    while now_epoch() < deadline:
        h = probe(health_url, min(PROBE_TIMEOUT_S, 10))
        if not h["ok"]:
            last = f"health {h['detail'] or h['status']}"
        else:
            w = write_probe(write_url, WRITE_TIMEOUT_S)
            if w["ok"]:
                return True, "health+write ok"
            last = (f"health ok, write "
                    f"{w['detail'] or w['status']} "
                    f"({w.get('elapsed_s', 0):.1f}s)")
        time.sleep(interval_s)
    return False, last


# ------------------------------------------------------------ systemd bits
def unit_state(unit: str) -> str:
    """systemctl --user is-active -> state text ('' on error)."""
    try:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True, text=True, timeout=15)
        return (r.stdout or "").strip() or (r.stderr or "").strip()
    except Exception:
        return ""


def backup_active() -> bool:
    """Same guard as restart-with-health.sh / ops-daily-restart.sh:
    is-active exits non-zero on 'activating' (the whole run for a
    oneshot) — match the state text so a running backup defers restart."""
    return unit_state(BACKUP_UNIT) in ("active", "activating", "reloading")


def restart_unit() -> tuple[bool, str]:
    """systemctl --user restart <UNIT>; bounded by subproc timeout."""
    try:
        r = subprocess.run(
            ["systemctl", "--user", "restart", UNIT],
            capture_output=True, text=True,
            timeout=RESTART_SUBPROC_TIMEOUT_S)
        if r.returncode == 0:
            return True, "restart ok"
        err = (r.stderr or r.stdout or "").strip().splitlines()
        return False, f"rc={r.returncode} {err[-1] if err else ''}"[:200]
    except subprocess.TimeoutExpired:
        # systemctl can block until the unit's own TimeoutStartUSec; a
        # timeout here usually still means the restart job is running.
        return True, (f"restart issued (systemctl still waiting after "
                      f"{RESTART_SUBPROC_TIMEOUT_S}s)")
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


# ----------------------------------------------------------------- state
def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, indent=1))
    except Exception as e:
        sys.stderr.write(f"cms-wedge-watchdog: state write failed: {e}\n")


def today() -> str:
    return datetime.now(ICT).strftime("%Y-%m-%d")


# -------------------------------------------------------------- board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "cms-wedge-watchdog/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "cms-wedge-watchdog/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}"), ""
            except Exception:
                return r.status, {}, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def post(path: str, body: dict) -> tuple[bool, str]:
    st, payload, err = api(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    return False, f"http {st}: {err or payload}"


def comment(text: str) -> bool:
    ok, msg = post("/comment", {"id": CARD_ID, "from": "chaba",
                                "text": text[:900]})
    if not ok:
        sys.stderr.write(f"cms-wedge-watchdog: comment failed: {msg}\n")
    return ok


def card_state() -> str:
    st, payload, _ = api(f"/card/{CARD_ID}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def close_card() -> bool:
    """Close the alert card at episode end — the RECOVERED comment is
    the record; column:done keeps review for real work (card
    review-heap-tranche-2-machine-alert-producers: the watchdog used
    to comment 'episode closed' but leave the card in review forever).
    True when the card is already done/missing or the close landed;
    False on board errors so close_pending retries next run."""
    exists = card_state()
    if exists in ("done", "missing"):
        return True
    if exists != "open":
        return False
    ok, msg = post("/action", {"id": CARD_ID, "do": "close",
                               "from": "chaba"})
    if not ok:
        sys.stderr.write(f"cms-wedge-watchdog: card close failed: "
                         f"{msg}\n")
    return ok


def ensure_card() -> bool:
    """Create or reopen the auto card. Returns True when known-open."""
    exists = card_state()
    if exists == "missing":
        body = {
            "id": CARD_ID,
            "title": "mddb-cms wedge watchdog — :11027 health alert log",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "high",
            "tags": ["ops", "mddb", "idc03", "self-heal", "watchdog"],
            "brief": ("Auto card from scripts/mddb/cms-wedge-watchdog.py "
                      "(card mddb-cms-wedge-healthcheck, incident "
                      "2026-12-14 MEM-2364: mddb-cms.service active(running) "
                      "~28h with a full TCP accept queue — every :11027 "
                      "client timed out; manual restart recovered <1min). "
                      "Each comment is one wedge episode: probe failures, "
                      "auto-restart attempts (cooldown + daily cap + "
                      "mddb-backup guard), recovery result."),
            "note": "Generated by cms-wedge-watchdog — do not dispatch.",
            "help": ("Manual check: curl -m8 "
                     "http://100.102.134.91:11027/health. "
                     "Remediate: ssh idc03 'systemctl --user restart "
                     "mddb-cms.service' (bbolt replay + vector rebuild "
                     "~1-3min)."),
            "text": "auto-card from cms-wedge-watchdog",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"cms-wedge-watchdog: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": CARD_ID, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment("[cms-wedge-watchdog] wedge reappeared — card reopened.")
            return True
        sys.stderr.write(f"cms-wedge-watchdog: reopen failed: {msg}\n")
        return False
    return exists == "open"


# ------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=URL)
    ap.add_argument("--dry-run", action="store_true",
                    help="probe and print only — no state, no board writes")
    ap.add_argument("--check", action="store_true",
                    help="print state and exit")
    a = ap.parse_args()

    state = load_state()
    fails = int(state.get("consecutive_failures") or 0)

    # Write canary + queue stats derive their base from the health URL so
    # --url / MDDB_CMS_HEALTH_URL drills (dead port etc.) shift all probes
    # together; explicit *_URL env vars win.
    base = a.url.removesuffix("/health").rstrip("/")
    write_url = (os.environ.get("MDDB_CMS_WRITE_URL")
                 or f"{base}/v1/add")
    stats_url = (os.environ.get("MDDB_CMS_VECTOR_STATS_URL")
                 or f"{base}/v1/vector-stats")

    if a.check:
        print(json.dumps({"url": a.url, "write_url": write_url,
                          "stats_url": stats_url, "unit": UNIT,
                          "consecutive_failures": fails,
                          "alerted": bool(state.get("alerted")),
                          "queue_alerted": bool(state.get("queue_alerted")),
                          "last_queue": state.get("last_queue"),
                          "warming": state.get("warming"),
                          "warmup_grace_s": WARMUP_GRACE_S,
                          "warmup_max_s": WARMUP_MAX_S,
                          "maintenance_flag": str(MAINT_FLAG),
                          "maintenance_flag_max_age_s":
                              MAINT_FLAG_MAX_AGE_S,
                          "maintenance": state.get("maintenance"),
                          "episode_restarts": int(
                              state.get("episode_restarts") or 0),
                          "restarts_today": int(
                              state.get("restarts_today") or 0),
                          "last_restart_at": state.get("last_restart_at")},
                         indent=1))
        return 0

    res = probe(a.url, PROBE_TIMEOUT_S)
    wres = write_probe(write_url, WRITE_TIMEOUT_S)
    stats = vector_stats(stats_url, STATS_TIMEOUT_S)
    q = stats.get("queue") if isinstance(stats, dict) else None
    if not isinstance(q, dict):
        q = None

    print(f"{now_iso()} {a.url} -> "
          f"{'ok' if res['ok'] else 'FAIL'} http={res['status']} "
          f"{res['detail']}")
    print(f"{now_iso()} {write_url} -> "
          f"{'ok' if wres['ok'] else 'FAIL'} http={wres['status']} "
          f"{wres.get('elapsed_s', 0):.1f}s {wres['detail']}")

    qnote = ""
    qdepth = -1
    if q is not None:
        try:
            qdepth = int(q.get("depth", -1))
            qsize = int(q.get("size", 0))
            qdrop = int(q.get("dropped", 0))
        except (TypeError, ValueError):
            qdepth = -1
        if qdepth >= 0:
            qnote = (f" | cms embed queue depth={qdepth}/{qsize} "
                     f"dropped={qdrop}")
            state["last_queue"] = {"depth": qdepth, "size": qsize,
                                   "dropped": qdrop, "at": now_iso()}
            state.pop("last_queue_error", None)
    else:
        state["last_queue_error"] = now_iso()
        state.pop("last_queue", None)
    if qnote:
        print(f"{now_iso()} {stats_url} ->{qnote}")

    # Embed-queue saturation alert — observational, independent of the
    # health/write episode. embed-probe owns the ops-event + reindex-kick
    # lane; this surfaces the same depth on the board card so a pinned
    # 4000/4000 queue can't hide behind a green /health again.
    queue_was_alerted = bool(state.get("queue_alerted"))
    if qdepth >= QUEUE_ALERT_DEPTH and not state.get("queue_alerted"):
        if not ensure_card():
            sys.stderr.write("cms-wedge-watchdog: queue-alert card "
                             "unavailable — will retry next run\n")
        else:
            comment(f"[{now_iso()}] EMBED QUEUE SATURATED — cms "
                    f"/v1/vector-stats queue depth={qdepth}/{qsize} "
                    f"dropped={qdrop}. At the 4000 cap, /v1/add handlers "
                    f"stall (2026-12-15 MEM-2549 write wedge: adds "
                    f"18-32min while /health stayed 200). embed-probe "
                    f"owns reindex kicks; the write canary confirms "
                    f"client-visible impact.{qnote}")
            state["queue_alerted"] = True
    elif 0 <= qdepth < QUEUE_OK_DEPTH and state.get("queue_alerted"):
        if ensure_card():
            comment(f"[{now_iso()}] EMBED QUEUE DRAINED — cms queue "
                    f"depth={qdepth}/{qsize} dropped={qdrop}.")
            state["queue_alerted"] = False
    queue_cleared = queue_was_alerted and not state.get("queue_alerted")

    ok = res["ok"] and wres["ok"]
    # Which probe(s) failed — alert text must say, a write-only wedge
    # looks identical to a health wedge otherwise.
    why = "; ".join(
        p for p, bad in (
            (f"/health {res['detail'] or f'http {res['status']}'}",
             not res["ok"]),
            (f"write-canary {wres['detail'] or f'http {wres['status']}'} "
             f"({wres.get('elapsed_s', 0):.1f}s)", not wres["ok"]),
        ) if bad) or "unknown"

    # Warmup grace (2026-12-19 post-compact false restart): while the
    # unit is inside its startup transient, probe failures still count
    # toward consecutive_failures but must NOT drive the alert, restart,
    # or milestone actions — a healthy-starting instance reads as
    # wedged because /health 200s before API routes register.
    warming, warm_detail = warmup_status(unit_start_age_s(UNIT), stats)
    if warming:
        print(f"{now_iso()} WARMUP — {warm_detail}; "
              f"alert/restart suppressed this run")
        state["warming"] = f"{now_iso()} {warm_detail}"
    else:
        state.pop("warming", None)

    # Operator-declared maintenance window (planned heavy IO — fts-
    # reindex, compact lane): suppresses the same episode actions as
    # warmup. Failures still count, so the first failing run after the
    # flag clears restarts immediately if the wedge is real.
    maint, maint_detail = maintenance_active()
    if maint:
        print(f"{now_iso()} MAINTENANCE — {maint_detail}; "
              f"alert/restart suppressed this run")
        state["maintenance"] = f"{now_iso()} {maint_detail}"
    else:
        state.pop("maintenance", None)
        if maint_detail:
            print(f"{now_iso()} {maint_detail}", file=sys.stderr)
    suppressed = warming or maint

    if a.dry_run:
        return 0 if ok else 1

    if ok:
        episode_restarts = int(state.get("episode_restarts") or 0)
        wedge_ended = bool(state.get("alerted") or episode_restarts)
        if wedge_ended:
            if ensure_card():
                comment(f"[{now_iso()}] RECOVERED — /health + write "
                        f"canary back to ok after {fails} consecutive "
                        f"failure(s)"
                        + (f"; {episode_restarts} auto-restart(s) this "
                           f"episode." if episode_restarts else
                           " (no restart needed).")
                        + qnote)
            state["alerted"] = False
            state["episode_restarts"] = 0
        # the card is a shared alert log (wedge episode + embed-queue
        # saturation) — close it only when BOTH conditions are clear,
        # and retry the close on later ok runs via close_pending
        alerts_clear = not (state.get("alerted")
                            or state.get("queue_alerted"))
        if (wedge_ended or queue_cleared) and alerts_clear:
            state["close_pending"] = True
        if state.get("close_pending") and alerts_clear \
                and close_card():
            state["close_pending"] = False
        state["consecutive_failures"] = 0
        state["last_ok_at"] = now_iso()
        state["last_status"] = "ok"
        state.pop("restart_deferred", None)
        state.pop("maint_alerted", None)
    else:
        fails += 1
        state["consecutive_failures"] = fails
        state["last_status"] = "fail"
        state["last_error"] = why[:200]
        state["last_fail_at"] = now_iso()
        episode_restarts = int(state.get("episode_restarts") or 0)
        restarted_this_run = False

        # One deduped audit comment per suppressed maintenance episode —
        # the alert card is the record of why no WEDGE SUSPECTED /
        # AUTO-RESTART fired while probes were failing.
        if maint and fails >= ALERT_AFTER \
                and not state.get("maint_alerted"):
            if ensure_card():
                comment(f"[{now_iso()}] MAINTENANCE SUPPRESSION — "
                        f"{UNIT} probes failing {fails} consecutive "
                        f"runs ({why[:120]}{qnote}) but the operator "
                        f"maintenance flag is active ({maint_detail}). "
                        f"Alert/restart/milestone actions suppressed; "
                        f"failures still count, so a real wedge "
                        f"restarts on the first run after the flag "
                        f"clears. Flag auto-expires after "
                        f"{MAINT_FLAG_MAX_AGE_S}s.")
                state["maint_alerted"] = True

        if not suppressed and fails >= ALERT_AFTER \
                and not state.get("alerted"):
            if not ensure_card():
                sys.stderr.write("cms-wedge-watchdog: alert card "
                                 "unavailable — will retry next run\n")
            else:
                comment(f"[{now_iso()}] WEDGE SUSPECTED — "
                        f"{UNIT} probes failing {fails} consecutive "
                        f"runs ({why}, ~{fails * 2}min at 2min cadence)"
                        f"{qnote}. Signature of the 2026-12-14 incident: "
                        f"process alive but TCP accept queue full — "
                        f"every :11027 client times out while systemd "
                        f"shows active(running). The 2026-12-15 variant "
                        f"(MEM-2549): /health 200 while /v1/add wedged "
                        f"— the write canary exists for exactly that. "
                        f"Auto-restart armed at {RESTART_AFTER} "
                        f"consecutive failures (gated: mddb-backup "
                        f"guard, {RESTART_COOLDOWN_S}s cooldown, "
                        f"{MAX_RESTARTS_PER_DAY}/day cap). Verify: ssh "
                        f"idc03 'systemctl --user status {UNIT}; "
                        f"ss -ltn | grep 11027'.")
                state["alerted"] = True

        if not suppressed and fails >= RESTART_AFTER:
            # ---- restart gates -------------------------------------
            if backup_active():
                state["restart_deferred"] = "backup-active"
                print(f"{now_iso()} restart deferred — {BACKUP_UNIT} "
                      f"active/activating", file=sys.stderr)
            else:
                state.pop("restart_deferred", None)
                last_restart = state.get("last_restart_at_epoch") or 0
                in_cooldown = (now_epoch() - float(last_restart)
                               < RESTART_COOLDOWN_S)
                rdate = state.get("restarts_date") or ""
                rcount = (int(state.get("restarts_today") or 0)
                          if rdate == today() else 0)
                ustate = unit_state(UNIT)
                if ustate in ("activating", "reloading"):
                    print(f"{now_iso()} restart skipped — {UNIT} is "
                          f"{ustate} (mid startup)", file=sys.stderr)
                elif in_cooldown:
                    print(f"{now_iso()} restart skipped — cooldown "
                          f"({RESTART_COOLDOWN_S}s)", file=sys.stderr)
                elif rcount >= MAX_RESTARTS_PER_DAY:
                    if not state.get("cap_notified") and ensure_card():
                        comment(f"[{now_iso()}] RESTART BUDGET EXHAUSTED "
                                f"— {rcount} auto-restarts today "
                                f"(cap {MAX_RESTARTS_PER_DAY}). {UNIT} "
                                f"still failing {fails} consecutive "
                                f"probes; manual intervention needed. "
                                f"Verify: ssh idc03 'systemctl --user "
                                f"status {UNIT}; journalctl --user -u "
                                f"{UNIT} -n 100'.")
                        state["cap_notified"] = True
                else:
                    restarted_this_run = True
                    ok, detail = restart_unit()
                    state["last_restart_at"] = now_iso()
                    state["last_restart_at_epoch"] = now_epoch()
                    state["restarts_date"] = today()
                    state["restarts_today"] = rcount + 1
                    state["episode_restarts"] = episode_restarts + 1
                    state["cap_notified"] = False
                    print(f"{now_iso()} restart {UNIT}: {detail}",
                          file=sys.stderr)
                    if ensure_card():
                        comment(f"[{now_iso()}] AUTO-RESTART — {fails} "
                                f"consecutive probe failures "
                                f"({why[:120]}{qnote}). Issued "
                                f"'systemctl --user restart {UNIT}' "
                                f"({detail}; restart #{rcount + 1} "
                                f"today, cap {MAX_RESTARTS_PER_DAY}). "
                                f"Polling /health + write canary for "
                                f"{POST_RESTART_WAIT_S}s…")
                    healthy, last = wait_ready(
                        a.url, write_url, POST_RESTART_WAIT_S)
                    if healthy:
                        if ensure_card():
                            comment(f"[{now_iso()}] POST-RESTART OK — "
                                    f"/health 200 AND write canary "
                                    f"ok within {POST_RESTART_WAIT_S}s "
                                    f"of the restart ({last}). bbolt "
                                    f"replay + vector rebuild window "
                                    f"(~1-3min) is expected; episode "
                                    f"closes on the next ok probe.")
                        state["alerted"] = False
                        state["episode_restarts"] = 0
                        state["consecutive_failures"] = 0
                        state["last_ok_at"] = now_iso()
                        state["last_status"] = "ok"
                        if not state.get("queue_alerted"):
                            state["close_pending"] = True
                    else:
                        if ensure_card():
                            comment(f"[{now_iso()}] POST-RESTART STILL "
                                    f"FAILING — probes not green within "
                                    f"{POST_RESTART_WAIT_S}s (last: "
                                    f"{last}). Cooldown "
                                    f"{RESTART_COOLDOWN_S}s + daily cap "
                                    f"{MAX_RESTARTS_PER_DAY} bound further "
                                    f"attempts; check journalctl --user -u "
                                    f"{UNIT} on idc03.")

        # milestone pings inside a long open episode (skipped on runs that
        # just fired a restart — those already commented)
        if not suppressed and fails in (8, 16, 32) \
                and not restarted_this_run:
            if ensure_card():
                comment(f"[{now_iso()}] still failing — {fails} "
                        f"consecutive probe runs "
                        f"({why[:120]}{qnote}).")

    save_state(state)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
