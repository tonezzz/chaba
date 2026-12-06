#!/usr/bin/env python3
"""embed-upstream-watch — per-upstream flatline probe for embed-pool-shim.

card embed-upstream-health-watch (MEM-1887, 2026-12-06): the shim's
/health exposes per-upstream wins/fails/last_ms/consec/dead, but nothing
watched a PRIMARY upstream silently stop contributing. The omen GPU sat
dead for days behind an NVIDIA driver mismatch (OPS-1882) while the pool
kept answering on the remaining legs — mddb-embed-probe only watches
aggregate queue/embed health, never per-upstream contribution.

Each tick (systemd job on idc03, ~15min):

  1. GET the shim /health (EMBED_SHIM_HEALTH_URL).
  2. For every PRIMARY upstream (the `upstreams` race list — deferred
     overflow legs are excluded: they are opportunistic by design and
     legitimately win ~nothing, e.g. kk-mac's admission shim):
       a. wins==0 over the sample window — the upstream won none of the
          pool's served requests while total wins >= MIN_WINS. Needs
          >=2 ring samples; counter resets (shim restart) skip the leg.
       b. last_ms > SLOW_MULTIPLIER x fleet median — median over PRIMARY
          upstreams with last_ms>0 (deferred legs like con01 run ~10s
          by design and would poison a whole-fleet median).
       c. dead==true while the host is reachable — TCP connect to the
          upstream host:port succeeds but the shim has it in dead
          cooldown: the box is up, ollama is failing (the GPU/driver
          regression signature). dead + unreachable host = host-down,
          a different class (netdata-nodes-watch territory), not flagged.
  3. Findings -> deduped board-api /inbox entries (never Telegram),
     at most once per ALERT_REPEAT_H per condition. Recovery is silent
     + journaled, matching inbox semantics.

Exit 0 on a completed check — findings ride the inbox, not the exit
code (OPS-0581 contract; same as retry-storm-watch). Nonzero only when
an alert FAILED to file, or under --no-alert with findings (dry run).

Env (thresholds kept env-tunable for MEM-1881 capacity work):
  EMBED_SHIM_HEALTH_URL     default http://100.102.134.91:11436/health
  EMBED_WATCH_WINDOW_TICKS  ring depth for the wins window (default 8
                            ~= 2h at the 15min cadence)
  EMBED_WATCH_MIN_WINS      min pool wins inside the window before the
                            wins==0 leg can fire (default 30)
  EMBED_WATCH_SLOW_MULTIPLIER  last_ms flag multiple of primary median
                            (default 3)
  EMBED_WATCH_TCP_TIMEOUT_S host-reachability connect timeout (default 3)
  EMBED_WATCH_HTTP_TIMEOUT_S /api/version probe timeout (default 5)
  EMBED_WATCH_ALERT_REPEAT_H  inbox dedup window per condition (default 12)
  EMBED_WATCH_STATE         state file (default
                            ~/.local/state/embed-upstream-watch.json)
  BOARD_API                 board-api base (default
                            https://idc03.taila0626a.ts.net:10000)
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
STATE = Path(os.environ.get(
    "EMBED_WATCH_STATE",
    HOME / ".local/state/embed-upstream-watch.json"))
HEALTH_URL = os.environ.get(
    "EMBED_SHIM_HEALTH_URL", "http://100.102.134.91:11436/health")
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
WINDOW_TICKS = int(os.environ.get("EMBED_WATCH_WINDOW_TICKS", "8"))
MIN_WINS = int(os.environ.get("EMBED_WATCH_MIN_WINS", "30"))
SLOW_MULTIPLIER = float(os.environ.get("EMBED_WATCH_SLOW_MULTIPLIER", "3"))
TCP_TIMEOUT_S = float(os.environ.get("EMBED_WATCH_TCP_TIMEOUT_S", "3"))
HTTP_TIMEOUT_S = float(os.environ.get("EMBED_WATCH_HTTP_TIMEOUT_S", "5"))
ALERT_REPEAT_H = float(os.environ.get("EMBED_WATCH_ALERT_REPEAT_H", "12"))
LABEL = "Embed pool upstream flatline/slow/dead"
TAGS = ["ops", "monitor", "embed-pool", "embed-upstream-watch"]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def parse_ts(s: str):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def load_state() -> dict:
    try:
        st = json.loads(STATE.read_text())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st))
    tmp.replace(STATE)


def fetch_health(url: str) -> dict:
    req = urllib.request.Request(
        url, headers={"User-Agent": "embed-upstream-watch/1.0"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as r:
        return json.loads(r.read())


def tcp_reachable(url: str, timeout: float = TCP_TIMEOUT_S) -> bool:
    """Bare TCP connect to the upstream's host:port."""
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port or (443 if u.scheme == "https" else 80)
        with socket.create_connection((u.hostname, port), timeout=timeout):
            return True
    except Exception:
        return False


def ollama_version(url: str) -> str:
    """Best-effort GET {url}/api/version — 'up' when ollama answers."""
    try:
        base = url.rstrip("/")
        with urllib.request.urlopen(
                base + "/api/version", timeout=HTTP_TIMEOUT_S) as r:
            data = json.loads(r.read())
        return f"ollama {data.get('version', '?')}"
    except Exception:
        return "no /api/version"


def snapshot_stats(health: dict) -> dict:
    """Trim /health stats to the fields the window math needs."""
    out = {}
    for url, s in (health.get("stats") or {}).items():
        if not isinstance(s, dict):
            continue
        out[url] = {k: s.get(k, 0) for k in ("wins", "fails", "last_ms")}
        out[url]["dead"] = bool(s.get("dead"))
    return out


def push_sample(st: dict, stats: dict) -> list:
    """Append the current stats snapshot to the ring; returns the ring."""
    samples = st.setdefault("samples", [])
    samples.append({"ts": iso(now_utc()), "stats": stats})
    del samples[:-WINDOW_TICKS]
    return samples


def window_deltas(samples: list) -> "tuple[dict, dict, bool]":
    """(per-url {wins, fails} deltas, total wins delta, counters_reset).

    Deltas are newest-minus-oldest across the ring. A counter that went
    backwards means the shim restarted and reset _stats — the whole
    window baseline is then unreliable, flagged via counters_reset.
    """
    if len(samples) < 2:
        return {}, 0, False
    old, new = samples[0]["stats"], samples[-1]["stats"]
    per_url, total_wins, reset = {}, 0, False
    for url, cur in new.items():
        prev = old.get(url) or {}
        pw, cw = int(prev.get("wins", 0)), int(cur.get("wins", 0))
        pf, cf = int(prev.get("fails", 0)), int(cur.get("fails", 0))
        if cw < pw or cf < pf:
            reset = True
        per_url[url] = {"wins": max(0, cw - pw),
                        "fails": max(0, cf - pf)}
        total_wins += per_url[url]["wins"]
    return per_url, total_wins, reset


def upstream_host(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).hostname or url
    except Exception:
        return url


def file_inbox(text: str, priority: str = "high") -> bool:
    body = {"text": text, "label": LABEL, "priority": priority,
            "tags": TAGS, "owner": "tony"}
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        sys.stderr.write(f"embed-upstream-watch: inbox post failed: {e}\n")
        return False


def recently_alerted(st: dict, cond: str) -> bool:
    try:
        at = parse_ts((st.get("alerts") or {}).get(cond, ""))
        return bool(at) and (
            now_utc() - at).total_seconds() < ALERT_REPEAT_H * 3600
    except Exception:
        return False


def check(health: dict, st: dict) -> list:
    """Return [(cond, priority, text)] findings for this tick."""
    findings = []
    primaries = [u for u in (health.get("upstreams") or []) if u]
    stats = health.get("stats") or {}
    samples = push_sample(st, snapshot_stats(health))
    deltas, total_wins, reset = window_deltas(samples)

    span_min = 0
    if len(samples) >= 2:
        t0 = parse_ts(samples[0]["ts"])
        t1 = parse_ts(samples[-1]["ts"])
        if t0 and t1:
            span_min = int((t1 - t0).total_seconds() // 60)

    # Point-in-time legs first — they don't need window history.
    last_ms = {u: int((stats.get(u) or {}).get("last_ms", 0))
               for u in primaries}
    fleet = [v for v in last_ms.values() if v > 0]
    median_ms = statistics.median(fleet) if fleet else 0

    for u in primaries:
        host = upstream_host(u)
        s = stats.get(u) or {}
        lm = last_ms.get(u, 0)

        # (b) slow leg: last_ms > multiplier x primary median.
        if (median_ms > 0 and lm > 0
                and lm > SLOW_MULTIPLIER * median_ms):
            findings.append((
                f"slow:{host}", "medium",
                f"embed-pool primary {u} last_ms={lm} > "
                f"{SLOW_MULTIPLIER:g}x fleet median {int(median_ms)}ms "
                f"(primaries: {', '.join(f'{upstream_host(x)}={last_ms[x]}' for x in primaries)})"))

        # (c) dead while reachable.
        if s.get("dead"):
            if tcp_reachable(u):
                ver = ollama_version(u)
                findings.append((
                    f"dead-reachable:{host}", "high",
                    f"embed-pool primary {u} is dead-cooldown in the shim "
                    f"but host:port accepts TCP and {ver} — ollama is up "
                    f"yet embed calls fail (GPU/driver regression "
                    f"signature, OPS-1882 class). consec="
                    f"{s.get('consec', '?')}", ))
            else:
                print(f"{host}: dead-cooldown and host unreachable — "
                      "host-down class, not flagged")

        # (a) wins==0 over window — needs >=2 samples and a traffic floor.
        if len(samples) >= 2 and not reset:
            dw = deltas.get(u, {}).get("wins")
            in_baseline = u in (samples[0]["stats"] or {})
            if (in_baseline and dw == 0 and total_wins >= MIN_WINS):
                findings.append((
                    f"wins-zero:{host}", "high",
                    f"embed-pool primary {u} won 0 of {total_wins} pool "
                    f"requests over ~{span_min}min (window "
                    f"{WINDOW_TICKS} ticks) — flatline; for tony-omen "
                    f"this is the GPU/driver regression signature. "
                    f"dead={s.get('dead')} last_ms={lm}"))

    if reset:
        print("shim stats counters reset inside the window (restart?) — "
              "wins==0 leg skipped this tick")
    return findings


def main() -> int:
    global STATE, BOARD_API, HEALTH_URL
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-alert", action="store_true",
                    help="check only, print verdict")
    ap.add_argument("--health-url", default=HEALTH_URL)
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--board-api", default=BOARD_API)
    args = ap.parse_args()
    STATE = Path(args.state)
    BOARD_API = args.board_api.rstrip("/")

    st = load_state()
    try:
        health = fetch_health(args.health_url)
    except Exception as exc:
        findings = [("shim-unreachable", "high",
                     f"embed-pool-shim /health unreachable at "
                     f"{args.health_url}: {exc} — per-upstream watch is "
                     "blind; embed-probe covers aggregate health")]
        health = None
    else:
        findings = check(health, st)

    rc = 0
    alerts = st.setdefault("alerts", {})
    for cond, priority, text in findings:
        if args.no_alert:
            rc = 1
            print(f"ALERT {cond}: {text}")
            continue
        if recently_alerted(st, cond):
            print(f"alert muted (deduped): {cond}")
            continue
        if file_inbox(text, priority):
            alerts[cond] = iso(now_utc())
            print(f"alert filed: {cond}")
        else:
            rc = 1
            print(f"alert FAILED to file: {cond}", file=sys.stderr)

    # Cleared conditions leave the dedup map so a relapse re-alerts.
    active = {c for c, _, _ in findings}
    for cond in list(alerts):
        if cond not in active:
            alerts.pop(cond, None)
            print(f"recovered (silent): {cond}")

    if health is not None:
        n = len(health.get("upstreams") or [])
        print(f"ok — {n} primary upstream(s) checked, "
              f"{len(findings)} finding(s)")
    save_state(st)
    return rc


if __name__ == "__main__":
    sys.exit(main())
