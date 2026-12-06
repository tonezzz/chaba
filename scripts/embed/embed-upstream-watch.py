#!/usr/bin/env python3
"""embed-upstream-watch — degrade detector for the embed pool shim (MEM-1887).

Fetches the shim's /health and fails (exit 2) when a PRIMARY upstream is
degraded, so the timer-alert -> card pipeline pages instead of the fleet
silently starving (the 2026-12-06 pattern: omen GPU driver mismatch went
unnoticed for days while embed queues pinned at crit).

Checks, per upstream listed in `upstreams` (primary tier only — defer-tier
hosts like kk-mac are explicitly deprioritized and excluded):
  - dead == true                          -> FAIL
  - consec >= CONSEC_FAILS (default 30)    -> FAIL  (kk-mac pattern: 1989 streak)
  - last_ms > SLOW_MS (default 8000)       -> FAIL  (idc02 saturation was 12.8s;
                                             healthy omen GPU is ~300ms)

Also fails when the shim itself is unreachable or reports ok:false.
Defer-tier upstreams are reported in output but never fail the check.

Env:
  EMBED_POOL_HEALTH_URL   default http://100.102.134.91:11436/health
  EMBED_WATCH_TIMEOUT_S   default 10
  EMBED_WATCH_SLOW_MS     default 8000
  EMBED_WATCH_CONSEC_FAILS default 30
"""
import json
import os
import sys
import urllib.request

HEALTH = os.environ.get("EMBED_POOL_HEALTH_URL", "http://100.102.134.91:11436/health")
TIMEOUT = float(os.environ.get("EMBED_WATCH_TIMEOUT_S", "10"))
SLOW_MS = float(os.environ.get("EMBED_WATCH_SLOW_MS", "8000"))
CONSEC_FAILS = int(os.environ.get("EMBED_WATCH_CONSEC_FAILS", "30"))


def fail(msg):
    print(f"embed-upstream-watch: FAIL {msg}")
    return 2


def main():
    try:
        with urllib.request.urlopen(HEALTH, timeout=TIMEOUT) as r:
            data = json.load(r)
    except Exception as e:
        return fail(f"shim unreachable at {HEALTH}: {e}")

    if not data.get("ok"):
        return fail(f"shim reports ok:false: {data}")

    stats = data.get("stats") or {}
    primary = set(data.get("upstreams") or [])
    defer = set(data.get("defer_upstreams") or [])
    problems = []

    for url in sorted(primary):
        s = stats.get(url)
        if s is None:
            problems.append(f"{url}: primary upstream missing from stats")
            continue
        if s.get("dead"):
            problems.append(f"{url}: dead=true (consec={s.get('consec')})")
        elif int(s.get("consec") or 0) >= CONSEC_FAILS:
            problems.append(f"{url}: consec={s.get('consec')} fails")
        elif float(s.get("last_ms") or 0) > SLOW_MS:
            problems.append(f"{url}: last_ms={s.get('last_ms')} > {SLOW_MS:.0f}")

    # Informational line for defer tier (known-offline hosts live here).
    notes = []
    for url in sorted(defer):
        s = stats.get(url) or {}
        if s.get("dead") or int(s.get("consec") or 0) >= CONSEC_FAILS:
            notes.append(f"{url}: degraded-but-deferred (consec={s.get('consec')})")

    summary = {
        "primary": {u: {"wins": (stats.get(u) or {}).get("wins"),
                        "last_ms": (stats.get(u) or {}).get("last_ms"),
                        "consec": (stats.get(u) or {}).get("consec")}
                    for u in sorted(primary)},
        "defer_notes": notes,
    }
    print("embed-upstream-watch: " + json.dumps(summary))

    if problems:
        return fail("; ".join(problems))
    return 0


if __name__ == "__main__":
    sys.exit(main())
