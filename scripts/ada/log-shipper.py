#!/usr/bin/env python3
"""Log shipper (L0.5): interesting journald lines -> MDDB host-logs.

Incremental, cursor-based: a cursor file per (host, journal) on the
REMOTE host holds the last SHIPPED position. journalctl is invoked with
--cursor (read-only — never --cursor-file, which would advance past
unshipped lines); after a run we write back the cursor of the last line
actually posted, so failures and dry runs replay cleanly next time.
Filtered server-side to warn-level-and-worse classes (error / oom / panic
/ failed / restart / killed) — the same families the digest collectors
use, so volume stays ~hundreds/day, not journal scale.

Docs land in collection "host-logs" as {contentMd: line, meta: {host,
journal, unit, ts, kind}}. Key = hostlog/<host>/<rt_us>-<hash8> (unique
per emission — never a re-add, so no HNSW tombstone churn).

Docs post in batches via /v1/ingest (~0.1s/doc vs 2-6s/doc for
individual /adds on a loaded 17GB ops bank — OPS-1153: the per-doc lane
could not drain idc03's ~1500 docs/h inside TimeoutStartSec=600 once
write latency crossed ~0.4s). The cursor checkpoints after EVERY
successful batch, so a SIGTERM kill at the systemd timeout loses at most
one batch of progress instead of the whole leg — the 2026-11-08 wedge
(sys cursor frozen 2 days, every run killed mid-leg) was this
granularity bug, not just slow writes.

MDDB-down tolerant: posts with a short timeout and stops at the first
failure (lines are ordered — a shipped-cursor gap would silently drop
lines); the remote cursor only advances past lines confirmed shipped.
That safety must not look like success: any failed /add (host-logs or
heartbeat) makes the process exit 1, so systemd, the SSOT audit and the
kanban judge can see it. Exit 0 means every attempted post landed (a
host that is merely unreachable still exits 0 — that is an offline
coverage gap, not a write failure).

Per-host model (2026-10-05): each fleet host runs this on its own
systemd user timer (`--self`, installed by install-log-shipper.sh) and
posts straight to MDDB — no ssh hop that can die silently on tailscale
auth expiry. The central tony-omen ada-review-refresh run stays as a
fallback lane over ssh. Both lanes share the same remote cursor files,
so whichever runs first ships, the other reports 0 (no double-posting —
keys are deterministic per line).

michael-ha can't host a local shipper (ssh lands in the Alpine core-ssh
addon — no python3/systemd/journalctl; supervisor only serves text
logs). It's pulled via `ha host logs` over key-auth ssh by a dedicated
timer on tony-dell; dedup is a collector-side ts+hash state file since
there's no journald cursor.

Usage:
  log-shipper.py                          # all hosts, user+system journals
  log-shipper.py --self                   # this host only (per-host timer)
  log-shipper.py --hosts idc01 --dry-run
  log-shipper.py --self --severe          # severe-kinds fast lane
  log-shipper.py --prune-days 14          # retention sweep (delete old docs)

Severe lane (2026-10-06, card logs-severe-hourly): `--severe` ships only
oom/panic/failed kinds on an INDEPENDENT tagged cursor + state file, so a
second per-host timer can run it hourly without disturbing the full
lane's cursor — a severe line never queues behind a capped backlog.
`--kinds`/`--cursor-tag` are the generic knobs underneath; `--severe` is
`--kinds oom,panic,failed --cursor-tag severe`. Severe runs post
`ship-severe/<host>` state docs; logs-kanban judges backlog/coverage on
`ship/<host>` but reads every lane's state for add failures.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_HOSTS = ["idc01", "idc02", "idc03", "con01", "mn01", "tony-dell",
                 "tony-omen", "michael-ha"]
LOCAL_NAMES = {"tony-omen", "localhost", ""}
# Hosts with no local runtime for the shipper — michael-ha ssh lands in
# the core-ssh addon container (Alpine, no python3/systemd/journalctl).
# Pulled via `ha host logs` text stream instead.
HA_CLI_HOSTS = {"michael-ha"}
# Non-default ssh targets — (target, extra ssh args). michael-ha needs
# the dedicated key + root (addon container); not tailscale-ssh auth, so
# a tailscale auth expiry can't break it.
SSH_TARGETS = {
    "michael-ha": ("root@michael-ha",
                   ["-i", os.path.expanduser(
                       os.environ.get("HA_SSH_KEY",
                                      "~/.ssh/michael-ha"))]),
}
# Ops telemetry goes to mddb-ops when configured — keeps host-logs
# (the largest collection) off the leader's vector index.
# Default = mddb-ops no-embed instance (idc03 :11026) — everything the
# shipper writes is ops telemetry per ssot.log-digest-standard.yml; raw
# journal lines must not burn embed quota on the leader. MDDB_BASE_URL
# is honoured as a local-dev fallback only when MDDB_OPS_URL is unset.
MDDB_URL = (os.environ.get("MDDB_OPS_URL")
            or os.environ.get("MDDB_BASE_URL",
                              "http://100.102.134.91:11026/v1")).rstrip("/")
COLLECTION = os.environ.get("LOG_COLLECTION", "host-logs")
# one doc per host in a sidecar collection — the ship heartbeat that
# logs-kanban judges silence/unreachable/backlog against. Same-key upsert
# keeps it at ~1 revision per host per run; not per-line bloat.
STATE_COLLECTION = os.environ.get("LOG_STATE_COLLECTION",
                                  "host-logs-state")

# Per-doc TTL written on every host-logs doc (mddb ExpiresAt, seconds from
# ingest). The declared retention for host-logs on mddb-ops is 3d
# (docs/ssot/infrastructure/ssot.mddb-retention.yml); TTL sits at 3d+1h so
# the daily prune-old-docs sweep (meta.ts < now-3d) stays the primary
# deleter and TTL is the backstop that still expires docs when the sweep
# cannot run (export timeouts, host down). Without it the collection only
# shrank via the sweep — and when the sweep's /v1/export began exceeding
# mddb-ops' write timeout the backlog fed itself (card
# timer-alert-idc03-prune-old-docs, 2026-12-13). TTL counts from ingest,
# not meta.ts, so a doc shipped late lives marginally longer — acceptable
# for a backstop. 0 disables.
HOST_LOGS_TTL = int(os.environ.get(
    "LOG_TTL_SECONDS", str(3 * 86400 + 3600)))

# server-side pre-filter (cheap, keeps ssh payload small)
GREP = ("error|fail|oom|kill|panic|warn|refus|restart|Started |Stopped |"
        "timeout|denied|critical|emerg|alert")
# remote-side drop (grep -vE after --grep, before the tail) — mirrors the
# top-volume DROP classes below so they never cross the wire. tony-omen's
# system journal matched ~117k GREP lines/day, ~83k of them session-scope
# churn; without this the `tail -3000` window drowned all real signal.
# Keep this a strict subset of DROP — an over-broad pattern silently
# loses signal nobody can see is missing.
GREP_DROP = ("Started session-[0-9]+\\.scope|Stopped session-[0-9]+\\.scope|"
             "Stopping session-[0-9]+\\.scope|"
             "Started server process|Stopped server process|"
             "Finished server process|"
             "Scheduled restart job, restart counter is at|"
             "scdaemon|"
             "Main process exited, code=exited|"
             "UNCHANGED timer-alert|"
             # card log-shipper-unit-description-keyword-selfmatch: pure
             # bookkeeping shapes that only cross GREP when the unit
             # name/description carries a keyword — drop them remote-side
             # too so they never cross the wire. Matches both the JSON
             # MESSAGE payload and ha-cli plain text.
             "Consumed [0-9.]+s CPU time|"
             "(Starting|Finished|Reached|Deactivated) "
             "\\S+\\.(service|timer|scope|socket|mount|path|slice|target|"
             "device|automount) - ")
# client-side classifier — ordered, first match wins
KINDS = [
    ("oom",    re.compile(r"oom[-_ ]?kill|Out of memory|Killed process|"
                          r"code=killed", re.I)),
    ("panic",  re.compile(r"panic", re.I)),
    ("failed", re.compile(r"Failed|failure|failed with result", re.I)),
    ("restart", re.compile(r"\b(Started|Stopped|Scheduled restart job)\b")),
    ("deny",   re.compile(r"denied|refused", re.I)),
    ("error",  re.compile(r"error|critical|alert|emerg", re.I)),
]
# Severe subset for the hourly fast lane — mirrors SEVERE in
# logs-report.py, keep in sync. "error" is deliberately excluded: it's
# the catch-all bucket and would make the lane noisy on spammy hosts.
SEVERE_KINDS = ("oom", "panic", "failed")
DROP = [
    "function_call result",          # transcript dumps, not real events
    "[RATELIMIT]",                   # tailscaled log-suppression noise
    "session opened", "session closed", "pam_",
    "remote-only, kept)", "voice, kept)",  # ada-memory-sync status lines —
    "remote-only, kept",                   # filenames in them (…-failed.yml)
    "kept)",                               # were being misclassified 'failed'
    "Started podman-", "Stopped podman-",  # per-transaction container scopes —
]                                          # podman churn is not a restart event
# high-volume bookkeeping with no independent signal (the matching
# failure lines still ship): login session-scope churn (~83k/day on
# tony-omen), uvicorn/hypercorn INFO lifecycle caught by "Started ",
# systemd restart-counter lines from crash loops.
DROP += [
    "Started session-", "Stopped session-", "Stopping session-",
    "Started server process", "Stopped server process",
    "Finished server process",
    "Scheduled restart job, restart counter is at",
]
# card logs-drain-rate (2026-10-08): two more bookkeeping classes with no
# independent signal, identified from the stored-collection facet audit —
# gpg-agent's smartcard-daemon connect failure is cosmetic on headless
# hosts (biggest single cross-fleet signature, ~12% of host-logs), and
# systemd's "code=exited" post-mortem restates what the paired
# "Failed with result" / "Failed to start" lines already record.
# "code=killed" stays — it's the unit-level OOM/signal record.
DROP += [
    "scdaemon",                          # gpg-agent smartcard spam
    "Main process exited, code=exited",  # redundant exit-status line
]
# card timer-sentinel-unchanged-log-spam-host-logs (2026-12-22):
# timer-sentinel prints "UNCHANGED timer-alert-<id>: <body>" every tick
# for each still-open alert card, and the body carries failure keywords
# (result=exit-code, failed, ...) so GREP matched ~7k docs/day on
# tony-omen — ~12% of that host's ship volume. UNCHANGED is the sentinel
# saying "nothing new"; the [still suspicious] COMMENT and CARD/REOPEN
# fire lines still ship. Covers every timer-alert-* id the sentinel
# prints (all start with timer-alert-).
DROP += [
    "UNCHANGED timer-alert",
]
# card log-shipper-unit-description-keyword-selfmatch (2026-12-22
# attribution, docs/ssot/jobs/mddb/2026-12-22-hostlogs-inflow-attribution.yml):
# remaining top noise signatures — correctable PCIe errors are hardware
# telemetry, not actionable signal (uncorrectable AER still ships: the
# patterns anchor on "Correctable" which "Uncorrectable" does not
# substring-match); tailscaled open-conn-track timeouts to offline
# tailnet nodes are routine churn (~2-3k/day fleet).
DROP += [
    "AER: Correctable",
    "PCIe Bus Error: severity=Correctable",
    "open-conn-track: timeout opening",
]
# systemd bookkeeping embeds the unit name AND its Description= text in
# MESSAGE: "Finished rika-wx-alert.service - RK600 weather alert poll
# (60s) ..." or "rika-wx-alert.service: Consumed 1.0s CPU time". Unit
# names/descriptions carry keywords ("alert", "watchdog", "restart",
# "fail") that made EVERY lifecycle line of keyword-named units
# shippable (~1.5-4k docs/day for rika-wx-alert alone on idc03). Score
# keywords against a stripped body: remove the "<unit>.<suffix>: "
# prefix and the " - <description>" trailer. Failure bodies ("Failed to
# start X.service", "Failed with result", "Main process exited")
# survive the strip and still classify.
RX_UNIT_PREFIX = re.compile(
    r"^\S+\.(?:service|timer|scope|socket|mount|automount|swap|path|"
    r"slice|target|device)\s*:\s*")
# The captured body is the verb phrase ONLY — the unit token is dropped
# too, because unit names themselves carry keywords (rika-wx-alert,
# timer-alert-*) that would re-self-match. "Started"/"Stopped" still
# yield the restart kind; "Failed to start" still yields failed.
RX_LIFECYCLE_TRAILER = re.compile(
    r"^(?P<body>(?:Starting|Started|Stopping|Stopped|Reloading|"
    r"Reloaded|Finished|Consumed|Reached|Removed|Deactivated|"
    r"Failed to (?:start|stop|reload|restart)))"
    r"\s+"
    r"\S+\.(?:service|timer|scope|socket|mount|automount|swap|path|"
    r"slice|target|device)(?:\s+-\s.*|\.)?$")
# repeat-cap: normalize a line the same way logs-report's RX_VOLATILE
# does so a crash loop shipping the same error N times only sends the
# first REPEAT_CAP copies; the last kept copy carries meta.suppressed =
# the withheld count, so digest xN stays truthful. KEEP IN SYNC with
# logs-report.py's RX_VOLATILE.
RX_VOLATILE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^ ]*|"
    r"\bpid[ =:]\d+|\b0x[0-9a-f]+\b|\b[0-9a-f]{8}\b|\b\d+\b", re.I)
REPEAT_CAP = 25  # docs per normalized (unit,line) signature per run


def _cap_repeats(rows: list[dict]) -> tuple[list[dict], int]:
    """Drop copies of a (unit,line) signature beyond REPEAT_CAP, in
    journal order. Suppressed counts and the first/last timestamp of the
    dropped copies accumulate onto the last kept row's `suppressed*` fields
    (posted as meta); rows are skipped entirely, so the cursor still
    advances past them — a deliberate drop, not a shipping failure."""
    kept: list[dict] = []
    counts: dict[str, int] = {}
    last_idx: dict[str, int] = {}
    span: dict[str, list[str]] = {}
    suppressed = 0
    for r in rows:
        sig = RX_VOLATILE.sub("#", f"{r['unit']}|{r['line']}")[:140]
        counts[sig] = counts.get(sig, 0) + 1
        if counts[sig] <= REPEAT_CAP:
            last_idx[sig] = len(kept)
            kept.append(r)
            continue
        suppressed += 1
        marker = kept[last_idx[sig]]
        marker["suppressed"] = marker.get("suppressed", 0) + 1
        # Keep the drop window so the digest can show when the crash loop
        # happened, without shipping every suppressed copy.
        lo, hi = span.setdefault(sig, [r.get("ts", ""), r.get("ts", "")])
        if r.get("ts"):
            lo = r["ts"] if not lo or r["ts"] < lo else lo
            hi = r["ts"] if not hi or r["ts"] > hi else hi
            span[sig] = [lo, hi]
        marker["suppressed_first_ts"] = span[sig][0]
        marker["suppressed_last_ts"] = span[sig][1]
    return kept, suppressed


# Container stderr→journald severity artifact (card
# mddb-stderr-severity-artifact, 2026-10-10): Go/structured loggers write
# every level to stderr, so journald marks them err and fd-based scoring
# scores INFO heartbeats as severe — on idc03 mddb alone shipped ~21k
# fake-severe/day. When a line is JSON with an explicit level field at
# info-or-lower, the fd verdict is wrong; demote it before KINDS regexes
# can substring-match noise like \"failed\":0 counters.
_JSON_LEVEL_RX = re.compile(
    r'"\s*(?:level|lvl|severity|sev|log\.level)"\s*:\s*"([A-Za-z]+)"')
_JSON_DEMOTE = frozenset({"trace", "debug", "info", "notice"})


def _signal_body(line: str) -> str:
    """Keyword-match surface: unit prefix and lifecycle description
    trailer removed (see RX_UNIT_PREFIX / RX_LIFECYCLE_TRAILER)."""
    return RX_UNIT_PREFIX.sub("", RX_LIFECYCLE_TRAILER.sub(r"\1", line))


def classify(line: str) -> str | None:
    if any(d in line for d in DROP):
        return None
    body = _signal_body(line)
    if not body.strip():
        return None
    if body.startswith("{"):
        m = _JSON_LEVEL_RX.search(body)
        if m and m.group(1).lower() in _JSON_DEMOTE:
            return None
    for kind, rx in KINDS:
        if rx.search(body):
            return kind
    return None


def _run(cmd: list[str], timeout: int) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout).stdout
    except Exception:
        return ""


def _local_name() -> str:
    """Fleet name of the machine we're running on — fleet hostnames
    already match (tony-dell, idc01, ...); LOG_SHIP_HOST overrides."""
    return os.environ.get("LOG_SHIP_HOST") or \
        socket.gethostname().split(".")[0]


def _is_local(host: str) -> bool:
    return host in LOCAL_NAMES or host == _local_name()


def _ssh(host: str, remote: str, timeout: int = 120) -> str:
    if _is_local(host):
        return _run(["bash", "-c", remote], timeout)
    target, extra = SSH_TARGETS.get(host, (host, []))
    return _run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                 *extra, target, remote], timeout)


def _cursor_path(user: bool, tag: str = "") -> str:
    t = f"{tag}-" if tag else ""
    return f"~/.cache/log-shipper-{t}{'user' if user else 'sys'}.cursor"


# `ha host logs` line: "2026-10-05 15:06:34.360 homeassistant systemd[1]: msg"
HA_LINE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) \S+ "
    r"([^:\[\s]+)(?:\[\d+\])?: (.*)$")


def _ha_state_file(host: str, tag: str = "") -> Path:
    t = f"{tag}-" if tag else ""
    return Path.home() / ".cache" / f"log-shipper-ha-{t}{host}.json"


def _journal_ha(host: str, kinds: set | None = None,
                tag: str = "") -> tuple[list[dict], int]:
    """ha-cli hosts: `ha host logs` text tail — the supervisor exposes no
    journald cursor protocol, so dedup is (ts watermark, boundary hashes)
    kept in a collector-side state file. Rows carry a JSON cursor
    snapshot so the write-back-after-post rule still holds.
    -> (rows, suppressed) where suppressed counts repeat-capped drops."""
    out = _ssh(host, "ha host logs -n 1500 --no-progress 2>/dev/null"
                     f" | grep -avE '{GREP_DROP}'",
               timeout=60)
    st = {}
    try:
        st = json.loads(_ha_state_file(host, tag).read_text())
    except Exception:
        pass
    last_ts = st.get("ts", "")
    max_ts = last_ts
    boundary = list(st.get("seen", []))
    rows = []
    for ln in out.splitlines():
        m = HA_LINE.match(ln.strip())
        if not m:
            continue
        raw_ts, ident, msg = m.groups()
        if not msg.strip():
            continue
        kind = classify(msg)
        if not kind or (kinds and kind not in kinds):
            continue
        # journal-gatewayd renders in the HAOS host's TZ (UTC)
        try:
            ts = datetime.datetime.fromisoformat(
                raw_ts.replace(" ", "T")).replace(
                    tzinfo=datetime.timezone.utc
                ).isoformat(timespec="seconds")
        except Exception:
            continue
        h = hashlib.sha1((ident + ts + msg).encode()).hexdigest()[:8]
        if ts < last_ts or (ts == last_ts and h in boundary):
            continue
        if ts > max_ts:
            max_ts, boundary = ts, []
        if ts == max_ts:
            boundary.append(h)
        try:
            rt = str(int(datetime.datetime.fromisoformat(ts)
                       .timestamp() * 1e6))
        except Exception:
            rt = ""
        rows.append({"key": f"hostlog/{host}/{rt[-12:]}-{h}",
                     "host": host, "journal": "sys",
                     "unit": ident, "ts": ts, "kind": kind,
                     "cursor": json.dumps({"ts": max_ts,
                                           "seen": boundary}),
                     "line": msg.strip()[:400]})
    return _cap_repeats(rows)


def _save_ha_state(host: str, cursor_json: str, tag: str = "") -> None:
    """Collector-side dedup file for ha-cli hosts (the remote addon has
    no persistent $HOME)."""
    try:
        _ha_state_file(host, tag).parent.mkdir(parents=True, exist_ok=True)
        _ha_state_file(host, tag).write_text(cursor_json)
    except Exception as e:
        print(f"warn: {host}: ha state save failed: {e}",
              file=sys.stderr)


def _journal(host: str, user: bool, kinds: set | None = None,
             tag: str = "") -> tuple[list[dict], int, str]:
    """json lines since last SHIPPED cursor; cursor file is read-only
    here — written back by ship() after posts succeed. -> (rows,
    suppressed, leg) where suppressed counts repeat-capped drops and
    leg is 'ok'|'denied'|'empty' — distinguishes "journal unreadable"
    (a real coverage gap) from "journal simply quiet" so logs-kanban
    doesn't flag healthy-but-silent hosts."""
    scope = "--user" if user else "--system"
    cur = _cursor_path(user, tag)
    # --grep filters at journal level — on noisy hosts (idc01's user
    # journal = days of uvicorn INFO spam) piping the full journal into
    # grep blew past the ssh timeout and silently yielded 0 rows, hiding
    # every user-unit log on the VPSes. Requires systemd >=243.
    out = _ssh(
        host,
        # leg probe FIRST: `journalctl -n 1` on a journal the caller
        # can't read prints the "not seeing messages" hint; an empty
        # journal prints "-- No entries --" — both exit 0, so the text
        # is the only reliable signal
        f"probe=$(journalctl {scope} -n 1 -o cat 2>&1 | head -3); "
        f"if echo \"$probe\" | grep -q 'not seeing messages'; then "
        f"echo '__LEGSTATUS=denied'; "
        f"elif echo \"$probe\" | grep -q 'No entries' "
        f"|| [ -z \"$probe\" ]; then echo '__LEGSTATUS=empty'; "
        f"else echo '__LEGSTATUS=ok'; fi; "
        f"mkdir -p ~/.cache; "
        f"if [ -s {cur} ]; then "
        f"journalctl {scope} -o json --no-pager --cursor=\"$(cat {cur})\" "
        f"--grep='{GREP}' --case-sensitive=false; "
        f"else journalctl {scope} -o json --no-pager --since '7 days ago' "
        f"--grep='{GREP}' --case-sensitive=false; "
        # grep -vE pre-drops the bookkeeping classes (see GREP_DROP) so
        # the tail window carries matched signal, not churn; 6000 covers
        # a crash-looping hour with headroom
        f"fi 2>/dev/null | grep -avE '{GREP_DROP}' | tail -6000",
        timeout=150)
    rows = []
    leg = "empty"  # probe line absent (ssh cut, old remote) -> assume
    #               empty not denied; a denied leg still scans 0 rows
    #               anyway so the kanban check errs toward silence
    for ln in out.splitlines():
        ln = ln.strip()
        if ln.startswith("__LEGSTATUS="):
            leg = ln.split("=", 1)[1]
            continue
        if not ln.startswith("{"):
            continue
        try:
            e = json.loads(ln)
        except Exception:
            continue
        msg = e.get("MESSAGE")
        if not isinstance(msg, str) or not msg.strip():
            continue
        kind = classify(msg)
        if not kind or (kinds and kind not in kinds):
            continue
        unit = (e.get("_SYSTEMD_USER_UNIT") or e.get("_SYSTEMD_UNIT")
                or e.get("UNIT") or e.get("SYSLOG_IDENTIFIER") or "?")
        rt = e.get("__REALTIME_TIMESTAMP")
        try:
            ts = datetime.datetime.fromtimestamp(
                int(rt) / 1e6, datetime.timezone.utc
            ).isoformat(timespec="seconds")
        except Exception:
            ts = ""
        cursor = e.get("__CURSOR", "")
        h = hashlib.sha1((unit + ts + msg).encode()).hexdigest()[:8]
        key = f"hostlog/{host}/{str(rt or cursor)[-12:]}-{h}"
        rows.append({"key": key, "host": host,
                     "journal": "user" if user else "sys",
                     "unit": unit, "ts": ts, "kind": kind,
                     "cursor": cursor,
                     "line": msg.strip()[:400]})
    rows, sup = _cap_repeats(rows)
    return rows, sup, leg


# /add write budget for the heartbeat and the per-doc fallback
# (OPS-1497, 2026-11-27): mddb-ops /add measured 8-30s under normal
# load, so the old 10s heartbeat / 15s fallback budgets false-failed
# every run while every journal line had shipped. The card spec said
# ~45s, but mddb-ops' own MDDB_HTTP_WRITE_TIMEOUT is 120s and its
# logs show /add//ingest handlers running 125-198s during congestion
# waves — a 45s budget would still false-fail every wave (the write
# lands server-side after the client gives up). 130s sits just above
# the server's own deadline so the client sees the server's verdict;
# handlers that blow even that still fail here — honest distress,
# not a hidden outage. 2 bounded attempts absorb transient transport
# errors; keys are deterministic upserts so a retried /add is
# idempotent. A genuine MDDB outage still fails the run:
# conn-refused returns fast on both attempts.
ADD_TIMEOUT = 130
ADD_ATTEMPTS = 2


def _post(path: str, payload: dict, timeout: int = 15,
          attempts: int = 1) -> bool:
    """POST one doc/delete. attempts>1 retries transport and 5xx
    failures; 4xx returns immediately (a retry can't fix a bad
    request). Safe to retry /add//delete — deterministic keys make
    the replayed write an idempotent upsert."""
    for _ in range(attempts):
        try:
            req = urllib.request.Request(
                f"{MDDB_URL}{path}", data=json.dumps(payload).encode(),
                headers={"content-type": "application/json"},
                method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                r.read()
            return True
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return False
        except Exception:
            pass
    return False


BATCH = 5  # docs per /v1/ingest call. mddb-ops closes the connection
           # at ~30s server-side regardless of our client timeout. 100
           # docs took ~35s and 20 took ~33s on a loaded host (idc03,
           # load 8+) -> RemoteDisconnected -> 'mddb add failed —
           # stopping' with zero progress. 10 docs still hit 32-79s
           # writes on 2026-11-26 (server logs 'response not delivered:
           # handler finished after the HTTP write timeout', observed
           # elapsed 32.7s/37.3s/42.3s/79.1s vs writeTimeout 30s).
           # 5 docs halves per-call size; mddb-ops' write timeout was
           # also raised to 120s in the same fix. Far cheaper than
           # per-doc /add (2-6s).

# Set on SIGTERM/SIGINT — systemd kills oneshot services with TERM at
# TimeoutStartSec; checking this between batches lets the loop stop
# cleanly AFTER the last batch's cursor checkpoint, instead of dying
# mid-leg and replaying everything next run.
_STOP = False


def _on_stop(_sig, _frm) -> None:
    global _STOP
    _STOP = True


signal.signal(signal.SIGTERM, _on_stop)
signal.signal(signal.SIGINT, _on_stop)


def _doc(r: dict) -> dict:
    meta = {"host": [r["host"]],
            "journal": [r["journal"]],
            "unit": [r["unit"]], "ts": [r["ts"]],
            "kind": [r["kind"]]}
    if r.get("suppressed"):
        meta["suppressed"] = [str(r["suppressed"])]
        for k in ("suppressed_first_ts", "suppressed_last_ts"):
            if r.get(k):
                meta[k] = [r[k]]
    doc = {"key": r["key"], "lang": "en",
           "contentMd": f"`{r['ts']}` [{r['unit']}] {r['line']}",
           "meta": meta}
    if HOST_LOGS_TTL > 0:
        doc["ttl"] = HOST_LOGS_TTL
    return doc


def _ingest(docs: list[dict], timeout: int = 320) -> bool | None:
    """Bulk-post one batch. True = all added; False = transport/server
    error or partial failure (caller stops — keys are deterministic, so
    replaying the batch upserts identical content); None = endpoint
    missing on this mddb (caller falls back to per-doc /add).

    timeout=320 (2026-12-04): mddb-ops' MDDB_HTTP_WRITE_TIMEOUT was
    raised 120s->300s after congestion waves showed handlers finishing
    the WRITE at 181-195s — past both the old server deadline (response
    never delivered) and this client's 130s budget. The write landed
    server-side but the client saw failure -> cursor held -> next run
    replayed the same docs = guaranteed duplicate-write churn exactly
    when the box could least afford it. Client must outlive the
    server's own deadline or the pair false-fails every wave. No
    retry: re-posting a timed-out batch would double-write load on an
    already congested server; a genuinely dead server fails here
    honestly."""
    try:
        req = urllib.request.Request(
            f"{MDDB_URL}/ingest",
            data=json.dumps({"collection": COLLECTION,
                             "documents": docs}).encode(),
            headers={"content-type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            res = json.loads(r.read())
        return not res.get("failed")
    except urllib.error.HTTPError as e:
        return None if e.code == 404 else False
    except Exception:
        return False


def _save_cursor(host: str, user: bool, cursor: str,
                 tag: str = "") -> None:
    _ssh(host, f"mkdir -p ~/.cache; printf '%s' '{cursor}' "
               f"> {_cursor_path(user, tag)}", timeout=30)


def _reachable(host: str) -> bool:
    """Cheap probe so a dead ssh hop (tailscale auth check, host down)
    is distinguishable from a healthy-but-quiet host in the state doc."""
    probe = ("ha host logs -n 1 --no-progress >/dev/null 2>&1 && echo ok"
             if host in HA_CLI_HOSTS else "echo ok")
    return "ok" in _ssh(host, probe, timeout=15)


def ship(host: str, dry: bool, max_docs: int, kinds: set | None = None,
         tag: str = "") -> dict:
    sent = fail = scanned = suppressed = 0
    journals = {"user": 0, "sys": 0}
    legs = {"user": "n/a", "sys": "n/a"}
    ha = host in HA_CLI_HOSTS
    lane = ("ha-cli-ssh" if ha else
            "local" if _is_local(host) else "ssh")
    if not _reachable(host):
        return {"host": host, "shipped": 0, "failed": 0, "scanned": 0,
                "suppressed": 0,
                "reachable": False, "journals": journals,
                "journal_legs": legs, "lane": lane,
                "run": tag or "full",
                "error": "ha-cli probe failed" if ha else
                         "ssh probe failed"}
    # ha-cli hosts have a single host journal; others run user+system.
    sides = [(False, (*_journal_ha(host, kinds, tag), "ok"))] if ha else \
            [(user, _journal(host, user, kinds, tag))
             for user in (True, False)]
    for user, (rows, sup, leg) in sides:
        scanned += len(rows)          # post-cap matched — keeps the
        suppressed += sup             # kanban backlog check honest
        journals["user" if user else "sys"] = len(rows)
        legs["user" if user else "sys"] = leg
        last_ok = ""
        i = 0
        while i < len(rows) and sent < max_docs and not _STOP:
            batch = rows[i:i + min(BATCH, max_docs - sent)]
            i += len(batch)
            if dry:
                sent += len(batch)
                last_ok = batch[-1]["cursor"]
                continue
            res = _ingest([_doc(r) for r in batch])
            if res is None:
                # mddb too old for /v1/ingest — per-doc fallback,
                # same stop-on-first-failure ordering rule
                res = True
                for r in batch:
                    if not _post("/add",
                                 {"collection": COLLECTION, **_doc(r)},
                                 timeout=ADD_TIMEOUT,
                                 attempts=ADD_ATTEMPTS):
                        res = False
                        break
                    sent += 1
                    last_ok = r["cursor"]
            elif res:
                sent += len(batch)
                last_ok = batch[-1]["cursor"]
            if not res:
                fail += 1
                # ordered lines — stop here; everything after last_ok
                # replays next run
                print(f"warn: {host}: mddb add failed — stopping "
                      f"(cursor replays unshipped)", file=sys.stderr)
                break
            # checkpoint after every batch — a kill at TimeoutStartSec
            # keeps all confirmed progress
            if last_ok:
                if ha:
                    _save_ha_state(host, last_ok, tag)
                else:
                    _save_cursor(host, user, last_ok, tag)
        if fail:
            break
    return {"host": host, "shipped": sent, "failed": fail,
            "scanned": scanned, "suppressed": suppressed,
            "reachable": True, "lane": lane,
            "journals": journals, "journal_legs": legs,
            "run": tag or "full",
            "error": "mddb add failed" if fail else ""}


def post_state(r: dict) -> bool:
    """Upsert the per-host ship heartbeat. Runs even when shipped=0 — a
    quiet host and a broken shipper must not look identical. Tagged lanes
    (e.g. severe) write `ship-<tag>/<host>` — separate key so the fast
    lane's counters never clobber the full lane's `ship/<host>` doc that
    logs-kanban judges backlog/coverage against. Returns the /add result:
    a failed heartbeat is itself a write failure (the judge cannot see
    this run at all), so main() counts it in the exit code."""
    run = r.get("run") or "full"
    key = f"ship/{r['host']}" if run == "full" else \
        f"ship-{run}/{r['host']}"
    return _post("/add", {
        "collection": STATE_COLLECTION, "key": key,
        "lang": "en",
        "contentMd": json.dumps(r),
        "meta": {"host": [r["host"]], "kind": ["ship-state"],
                 "ts": [datetime.datetime.now(datetime.timezone.utc)
                        .isoformat(timespec="seconds")]}},
        timeout=ADD_TIMEOUT, attempts=ADD_ATTEMPTS)


def prune(days: int) -> int:
    """Delete host-log docs older than N days (meta.ts < cutoff)."""
    cutoff = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(days=days)).isoformat()
    skip, deleted = 0, 0
    while True:
        try:
            req = urllib.request.Request(
                f"{MDDB_URL}/search",
                data=json.dumps({"collection": COLLECTION, "query": "",
                                 "limit": 100, "offset": skip}).encode(),
                headers={"content-type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=15) as r:
                page = json.loads(r.read())
        except Exception as e:
            print(f"warn: prune list failed: {e}", file=sys.stderr)
            return deleted
        if not page:
            break
        for d in page:
            ts = ((d.get("meta") or {}).get("ts") or [""])[0]
            if ts and ts < cutoff:
                if _post("/delete", {"collection": COLLECTION,
                                        "key": d["key"],
                                        "lang": d.get("lang", "en")}):
                    deleted += 1
        if len(page) < 100:
            break
        skip += 100
    return deleted


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hosts", default=",".join(DEFAULT_HOSTS))
    ap.add_argument("--self", dest="self_host", action="store_true",
                    help="ship only this machine's journals — fleet name "
                         "from LOG_SHIP_HOST or hostname (per-host timer "
                         "mode)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-docs", type=int, default=500,
                    help="cap docs shipped per host per run")
    ap.add_argument("--severe", action="store_true",
                    help="severe-kinds fast lane: "
                         f"--kinds {','.join(SEVERE_KINDS)} on an "
                         "independent 'severe' cursor/state — safe to run "
                         "hourly alongside the full sweep")
    ap.add_argument("--kinds", default="",
                    help="comma-separated kind allowlist (oom,panic,"
                         "failed,restart,deny,error)")
    ap.add_argument("--cursor-tag", default="",
                    help="separate cursor/state lane tag — keeps this "
                         "run from disturbing the full lane's cursor")
    ap.add_argument("--prune-days", type=int, default=0,
                    help="delete host-logs docs older than N days, then exit")
    args = ap.parse_args()

    if args.prune_days:
        print(f"pruned {prune(args.prune_days)} docs older than "
              f"{args.prune_days}d")
        return 0

    kinds = {k.strip() for k in args.kinds.split(",") if k.strip()}
    tag = args.cursor_tag
    if args.severe:
        kinds = kinds or set(SEVERE_KINDS)
        tag = tag or "severe"

    hosts = [_local_name()] if args.self_host else \
        [x.strip() for x in args.hosts.split(",") if x.strip()]
    add_failures = state_failures = 0
    for h in hosts:
        try:
            r = ship(h, args.dry_run, args.max_docs,
                     kinds or None, tag)
            print(f"{r['host']}: {r['shipped']} shipped "
                  f"({r['scanned']} lines matched"
                  + (f", {r.get('suppressed')} dups capped"
                     if r.get("suppressed") else "")
                  + f", {r['failed']} failed)"
                  + ("" if r.get("reachable") else " — unreachable"))
            add_failures += int(r.get("failed") or 0)
            if not args.dry_run and not post_state(r):
                state_failures += 1
        except Exception as e:
            print(f"warn: {h}: {e}", file=sys.stderr)
            if not args.dry_run:
                ok = post_state({"host": h, "shipped": 0, "failed": 0,
                                 "scanned": 0, "reachable": False,
                                 "journals": {}, "run": tag or "full",
                                 "error": str(e)[:200]})
                if not ok:
                    state_failures += 1
    if add_failures or state_failures:
        print(f"error: {add_failures} host-log add failure(s), "
              f"{state_failures} heartbeat write failure(s) — cursor "
              "held at last confirmed line", file=sys.stderr)
    return 1 if (add_failures or state_failures) else 0


if __name__ == "__main__":
    raise SystemExit(main())
