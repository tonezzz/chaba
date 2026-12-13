#!/usr/bin/env bash
# backup-heartbeat-watchdog.sh — dead-man switch for the backup
# heartbeat pipeline (card backup-alerting-blind-spots, FIX 1).
#
# backup-freshness-watch on idc03 is the aggregation/alerting point, but
# it can only read state board-api serves: if idc03 (or board-api) dies,
# producers' POSTs fail silently and the watcher cannot run — total
# blindness exactly when idc03-hosted backups matter most. This watchdog
# runs on tony_dell, an always-on LAN host independent of idc03, and
# FAILS the unit when the heartbeat pipeline looks dead. A failed oneshot
# surfaces through tony-dell's own job-health-sweep (hourly, :23) ->
# board card job-auto-health-tony-dell, so the alert path does not
# depend on idc03 either — sweep state queues locally until board-api
# returns.
#
# Checks (exit 1 = pipeline suspect, 0 = healthy):
#   a. board-api /backup-heartbeat unreachable or non-2xx (also
#      non-JSON / missing repos map — a 200 with garbage is still dead)
#   b. the single freshest heartbeat (any repo, ok or fail) is older
#      than WATCHDOG_FRESH_H — nobody has reported at all (card
#      condition c; checked before c below because any fresh ok beat
#      would satisfy it — this ordering keeps the "silent pipeline"
#      vs "fleet-wide failure" diagnostics distinct)
#   c. zero repos fleet-wide with a fresh ok heartbeat in the last
#      WATCHDOG_FRESH_H hours while beats DO arrive — every producer
#      reporting failure or stale (card condition b)
#
# Per-repo staleness/failure verdicts stay with backup-freshness-watch
# on idc03 — this is only the dead-man floor.
#
# Mutual monitoring (card backup-resilience-gap-closure, FIX 1,
# 2026-12-13): this unit ALSO reports its own liveness to board-api
# /backup-heartbeat as repo `monitor-backup-heartbeat-watchdog` via the
# standard ExecStartPost/ExecStopPost drop-in installed by
# ansible/playbooks/backup-heartbeat-converge.yml (declared in
# ssot.backup-repos.yml — no longer in excluded_jobs). A dead or
# failing watchdog is then a backup-freshness-watch finding even when
# tony-dell's job-health-sweep — this unit's OTHER alert path — is
# itself dead. The script excludes its own repo id from the freshness
# aggregation below: a self-posted ok beat every 30min would otherwise
# keep `freshest`/`fresh_ok` permanently green and mask total pipeline
# silence (checks b/c).
#
# Residual boundary: if tony-dell's job-health-sweep dies, the
# unit-fail -> sweep -> card path is gone but the heartbeat path above
# still works (it does not depend on the sweep). If idc03/board-api is
# down, heartbeats cannot be POSTed or read — the sweep path queues
# locally until board-api returns. Only a SIMULTANEOUS loss of
# board-api AND the tony-dell sweep leaves a watchdog failure silent
# until one side recovers — the accepted last unmonitored link.
#
# Env: BOARD_API        board-api base (default the idc03 tailnet
#                       endpoint, same as backup-heartbeat-report.sh)
#      WATCHDOG_FRESH_H freshness bound in hours (default 26 — one
#                       missed daily run + jitter; matches the
#                       freshness watcher's DEFAULT_STALE_H)
#      WATCHDOG_TIMEOUT curl max seconds (default 20)
#      WATCHDOG_SELF_REPO  heartbeat repo id to exclude from the
#                       aggregation (default
#                       monitor-backup-heartbeat-watchdog)
set -uo pipefail

API="${BOARD_API:-https://idc03.taila0626a.ts.net:10000}"
FRESH_H="${WATCHDOG_FRESH_H:-26}"
TIMEOUT="${WATCHDOG_TIMEOUT:-20}"
SELF_REPO="${WATCHDOG_SELF_REPO:-monitor-backup-heartbeat-watchdog}"

body="$(mktemp /tmp/backup-heartbeat-watchdog.XXXXXX)"
trap 'rm -f "$body"' EXIT

code="$(curl -sS -o "$body" -w '%{http_code}' --max-time "$TIMEOUT" \
  -H 'User-Agent: backup-heartbeat-watchdog/1.0' \
  "$API/backup-heartbeat" 2>/dev/null)" || code="000"

python3 - "$body" "$code" "$FRESH_H" "$SELF_REPO" <<'PY'
import json, sys, time

path, code, fresh_h = sys.argv[1], sys.argv[2], float(sys.argv[3])
self_repo = sys.argv[4] if len(sys.argv) > 4 else ""
now = time.time()

def fail(msg):
    print(f"backup-heartbeat-watchdog: FAIL — {msg}")
    sys.exit(1)

if not code.startswith("2"):
    fail(f"board-api /backup-heartbeat http={code or '000'} "
         f"(unreachable or error — heartbeat pipeline state unreadable)")

try:
    payload = json.load(open(path))
except Exception as e:
    fail(f"board-api /backup-heartbeat returned non-JSON ({e})")

repos = payload.get("repos") if isinstance(payload, dict) else None
if not isinstance(repos, dict):
    fail("board-api /backup-heartbeat payload has no repos map")

# Exclude this watchdog's own liveness heartbeat — it posts every 30min
# via the ExecStartPost drop-in, so counting it would keep freshest/
# fresh_ok permanently green and mask a dead producer pipeline.
if self_repo:
    repos = {k: v for k, v in repos.items() if k != self_repo}

fresh_ok = 0
freshest = 0.0
stale_ok = 0
for rid, rec in repos.items():
    if not isinstance(rec, dict):
        continue
    at = float(rec.get("at") or 0)
    freshest = max(freshest, at)
    if rec.get("ok") and now - at <= fresh_h * 3600:
        fresh_ok += 1
    elif rec.get("ok"):
        stale_ok += 1

freshest_age_h = (now - freshest) / 3600.0 if freshest else None
if freshest_age_h is None:
    fail("no heartbeats on record at all — producer pipeline never "
         "reported or state was wiped")
if freshest_age_h > fresh_h:
    fail(f"freshest heartbeat is {freshest_age_h:.1f}h old > "
         f"{fresh_h:g}h — no producer has reported at all")

if fresh_ok == 0:
    fail(f"zero repos with a fresh ok heartbeat in the last "
         f"{fresh_h:g}h ({len(repos)} repo(s) reporting, all failing or "
         "stale) — fleet-wide backup failure")

print(f"backup-heartbeat-watchdog: ok — {len(repos)} repos, "
      f"{fresh_ok} fresh-ok (<{fresh_h:g}h), freshest "
      f"{freshest_age_h:.1f}h ago"
      + (f", {stale_ok} stale-ok" if stale_ok else ""))
PY
