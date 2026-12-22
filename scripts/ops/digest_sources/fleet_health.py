#!/usr/bin/env python3
"""fleet-health — daily 'what broke / what recovered' digest.

Card digest-engine-multi-source tenant 1. Sources:

  job-runs    MDDB collection `job-runs` (fleet-shared mirror of every
              host's ~/var/chaba/reports/job-runs.jsonl, written by
              scripts/ops/job-emit.py ExecStopPost) via scripts/lib/
              jobruns.py — the same primary surface fleet-jobs-report
              uses. Window: last WINDOW_H hours (default 24) for the day
              digest; a 48h fetch gives recovery context.
  timers      MDDB ada-cms-pages doc `timer-timeline` (produced by
              scripts/ada/timer-timeline-update.py) — declared-vs-
              observed timer states fleet-wide, diffed run-over-run so
              NEW failures / recoveries surface.
  units       `systemctl --user list-units --failed` on the host the
              engine runs on (idc03) — local crashed units the job-run
              plane can't see (non-emit jobs, manual units).

Cadences: day (daily pulse, always sends — all-clear included),
week (Sun), month (1st), year (Jan 1) — rollups read persisted per-day
buckets in state, never re-scan MDDB.

State: ~/.local/state/digest-engine/fleet-health/state.json
  daily       {YYYY-MM-DD: aggregate} — complete days, recomputed each
              run while inside the 48h fetch window (idempotent,
              self-heals late MDDB mirrors); "partial" holds today
  timers      {<host>/<timer>: state} — last rollup snapshot for diff
  last_sent / channels / _email_to — engine-owned

Env: FLEET_HEALTH_WINDOW_H (24), FLEET_HEALTH_FETCH_H (48),
     FLEET_HEALTH_LOCAL_UNITS (1), FLEET_HEALTH_MAX_JOBS (15).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

NAME = "fleet-health"
TITLE = "Fleet health"
CADENCES = ("day", "week", "month", "year")
CHANNELS = ("email", "tg")

HERE = Path(__file__).resolve()
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "scripts"))
from lib import jobruns  # noqa: E402

WINDOW_H = float(os.environ.get("FLEET_HEALTH_WINDOW_H", "24"))
FETCH_H = float(os.environ.get("FLEET_HEALTH_FETCH_H", "48"))
LOCAL_UNITS = os.environ.get("FLEET_HEALTH_LOCAL_UNITS", "1") == "1"
MAX_JOBS = int(os.environ.get("FLEET_HEALTH_MAX_JOBS", "15"))
MAX_DAILY_DAYS = 400
STORM_MIN = 3

MDDB = (os.environ.get("MDDB_BASE_URL")
        or os.environ.get("MDDB_CMS_URL")
        or os.environ.get("MDDB_BASE")
        or "http://100.102.134.91:11027/v1").rstrip("/")
if not MDDB.endswith("/v1"):
    MDDB += "/v1"

# timer-timeline rollup glyphs -> bucket (same mapping as
# fleet-jobs-report.py STATE_MARKS)
STATE_MARKS = {"🟢": "ok", "🟡": "late", "🔴": "failing",
               "⬛": "off"}
ROLLUP_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|(.*)$")
WORST = {"ok": 0, "unknown": 1, "off": 2, "late": 3, "failing": 4,
         "unreachable": 5}


def _post_json(url: str, payload: dict, timeout: int = 30) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def fetch_timer_rollup():
    """-> (rows {host/timer: state}, updated_iso, error|None)."""
    try:
        doc = _post_json(f"{MDDB}/get", {
            "collection": "ada-cms-pages", "key": "timer-timeline",
            "lang": "en"}, timeout=30)
    except Exception as e:
        return {}, "", f"timer-timeline fetch failed: {e}"
    content = doc.get("contentMd") or ""
    updated = ""
    for v in ((doc.get("meta") or {}).get("updated") or []):
        updated = str(v)
        break
    rows, rows_seen = {}, 0
    for line in content.splitlines():
        m = ROLLUP_ROW.match(line)
        if not m:
            if rows_seen:
                break
            continue
        rows_seen += 1
        name = m.group(1).strip()
        cells = [c.strip() for c in
                 m.group(2).rstrip().rstrip("|").split("|")]
        joined = " ".join(cells)
        if "unreachable" in joined or "⚠️" in joined:
            rows[f"{name}/*"] = "unreachable"
            continue
        host = cells[0] if cells else "?"
        state = ""
        for glyph, bucket in STATE_MARKS.items():
            if glyph in cells[-1]:
                state = bucket
                break
        rows[f"{host}/{name}"] = state or "unknown"
    return rows, updated, None


def local_failed_units():
    """systemctl --user failed units on this host -> [names]."""
    if not LOCAL_UNITS:
        return []
    try:
        r = subprocess.run(
            ["systemctl", "--user", "list-units", "--failed",
             "--no-legend", "--plain"],
            capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            return []
        out = []
        for line in r.stdout.splitlines():
            parts = line.split()
            if parts:
                out.append(parts[0])
        return out
    except Exception:
        return []


def _job_key(env: dict) -> str:
    return f"{env.get('host') or '?'}/{env.get('job_id') or '?'}"


def _is_fail(env: dict) -> bool:
    return jobruns.is_failure(env)


def _bucket_day(state: dict, env: dict) -> None:
    """Fold one envelope into state['daily'][<local date>]. Envelopes
    are re-aggregated wholesale per date each run, so reprocessing the
    same run is idempotent."""
    ts = env.get("_ts")
    if ts is None:
        return
    d = ts.astimezone().date().isoformat()
    daily = state.setdefault("daily", {})
    day = daily.get(d)
    if day is None:
        day = daily[d] = {"runs": 0, "failures": 0, "jobs": {}}
    key = _job_key(env)
    j = day["jobs"].setdefault(
        key, {"runs": 0, "failures": 0, "last_rc": None,
              "last_ts": "", "last_fail": False})
    day["runs"] += 1
    j["runs"] += 1
    if _is_fail(env):
        day["failures"] += 1
        j["failures"] += 1
    j["last_rc"] = env.get("rc")
    j["last_ts"] = env.get("ts_end") or ""
    j["last_fail"] = _is_fail(env)


def _prune_daily(state: dict) -> None:
    daily = state.get("daily") or {}
    if len(daily) > MAX_DAILY_DAYS:
        for k in sorted(daily)[:-MAX_DAILY_DAYS]:
            daily.pop(k, None)


def _fetch_runs_retry(since, attempts=5, base_delay=20):
    """jobruns.fetch_runs with 503 SEARCH_BUSY backoff — the CMS bank
    sheds load under fleet congestion (retryAfterSeconds ~1s) and
    mddb_http deliberately keeps HTTPError loud. Bounded: ~2min worst
    case inside the 10m unit timeout. fetch_runs strips the parsed
    instant (_ts) from returned envelopes, so it is re-attached from
    ts_end/ts_start here — the window filter, daily buckets and
    partial-rollup code all key on env["_ts"]."""
    import urllib.error
    last = None
    for i in range(attempts):
        try:
            runs = jobruns.fetch_runs(since=since)
            for env in runs:
                env["_ts"] = jobruns._parse_ts(
                    env.get("ts_end") or env.get("ts_start"))
            return runs
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 503 or i == attempts - 1:
                raise
            delay = base_delay * (i + 1)
            print(f"fleet-health: job-runs 503 (attempt {i + 1}/"
                  f"{attempts}) — retry in {delay}s", file=sys.stderr)
            time.sleep(delay)
        except Exception:
            raise
    raise last


def prepare(now: datetime, state: dict, dry_run: bool) -> None:
    """Fetch job-runs + timer rollup once per run; refresh daily buckets
    and the timer snapshot used for diffing."""
    since = now - timedelta(hours=FETCH_H)
    try:
        runs = _fetch_runs_retry(since)
        state.pop("fetch_error", None)
    except Exception as e:
        state["fetch_error"] = f"{now.isoformat()} job-runs: {e}"
        runs = []
    state["_runs"] = runs  # consumed by collect() same run

    # daily buckets — recompute every complete date present in the fetch
    # (idempotent; rolling 48h window self-heals late MDDB mirrors).
    # The oldest fetched date is only partially covered (window starts
    # mid-day) — rebuilding it would corrupt a previously complete
    # bucket, so dates <= since's date keep their existing bucket.
    today = now.date().isoformat()
    since_d = since.astimezone().date().isoformat()
    cov = [e["_ts"] for e in runs if e.get("_ts")]
    if cov:
        # fetch_runs caps at MAX_PAGES keeping the NEWEST docs — on
        # busy windows (job-runs passed 70k docs/48h 2026-12-22) the
        # oldest tail is dropped, so the real coverage edge is the
        # oldest fetched envelope. Its date is only partially covered
        # for the same reason and must keep its existing bucket.
        since_d = max(since_d,
                      min(cov).astimezone().date().isoformat())
    seen_dates = set()
    for env in runs:
        ts = env.get("_ts")
        if ts is None:
            continue
        d = ts.astimezone().date().isoformat()
        if d == today or d <= since_d:
            continue
        seen_dates.add(d)
    # rebuild those dates from scratch
    daily = state.setdefault("daily", {})
    for d in seen_dates:
        daily.pop(d, None)
    for env in runs:
        ts = env.get("_ts")
        if ts is None:
            continue
        d = ts.astimezone().date().isoformat()
        if d == today or d <= since_d:
            continue
        _bucket_day(state, env)
    # today-so-far partial, recomputed wholesale each run
    partial = {"runs": 0, "failures": 0, "jobs": {}}
    for env in runs:
        ts = env.get("_ts")
        if ts is None:
            continue
        if ts.astimezone().date().isoformat() != today:
            continue
        key = _job_key(env)
        j = partial["jobs"].setdefault(
            key, {"runs": 0, "failures": 0, "last_rc": None,
                  "last_ts": "", "last_fail": False})
        partial["runs"] += 1
        j["runs"] += 1
        if _is_fail(env):
            partial["failures"] += 1
            j["failures"] += 1
        j["last_rc"] = env.get("rc")
        j["last_ts"] = env.get("ts_end") or ""
        j["last_fail"] = _is_fail(env)
    state["partial"] = partial
    _prune_daily(state)

    rows, updated, err = fetch_timer_rollup()
    if err:
        # keep the last good snapshot as "current" so the diff doesn't
        # report every previously-bad timer as recovered on a fetch gap
        state["_timer_rows"] = dict(state.get("timer_prev") or {})
        state["_timer_error"] = err
        state.setdefault("errors", []).append(f"{now.isoformat()} {err}")
    else:
        state["_timer_rows"] = rows
        state["_timer_updated"] = updated
        state.pop("_timer_error", None)
    state["_local_units"] = local_failed_units()


def _window_runs(state: dict, now: datetime, hours: float):
    """Envelopes from the prepare() fetch inside the trailing `hours`."""
    cutoff = now - timedelta(hours=hours)
    return [e for e in (state.get("_runs") or [])
            if (e.get("_ts") or datetime.min.replace(
                tzinfo=timezone.utc)) >= cutoff]


def _job_stats(runs):
    """Per (job,host): runs/failures/latest status over `runs`."""
    jobs = {}
    for e in runs:
        k = _job_key(e)
        j = jobs.setdefault(k, {"runs": 0, "failures": 0,
                                "last": None, "last_fail_ts": "",
                                "fail_ts": []})
        j["runs"] += 1
        if _is_fail(e):
            j["failures"] += 1
            j["fail_ts"].append(e.get("ts_end") or "")
        if j["last"] is None or str(e.get("ts_end") or "") >= str(
                j["last"].get("ts_end") or ""):
            j["last"] = e
    return jobs


def _transitions(jobs):
    """fail->ok ordering proxy: count alternations by ts_end sequence is
    overkill — flap = >=STORM_MIN failures AND >=1 success in window."""
    out = set()
    for k, j in jobs.items():
        if j["failures"] >= STORM_MIN and j["runs"] > j["failures"]:
            out.add(k)
    return out


def _merge_day_agg(state: dict, days: int, now: datetime):
    """Aggregate persisted daily buckets + today's partial over `days`."""
    cutoff = (now.date() - timedelta(days=days - 1)).isoformat()
    agg = {"runs": 0, "failures": 0, "jobs": {}}
    srcs = [(d, b) for d, b in (state.get("daily") or {}).items()
            if d >= cutoff]
    if (state.get("partial") or {}).get("runs"):
        srcs.append(("partial", state["partial"]))
    for _d, b in srcs:
        agg["runs"] += b.get("runs", 0)
        agg["failures"] += b.get("failures", 0)
        for k, j in (b.get("jobs") or {}).items():
            aj = agg["jobs"].setdefault(
                k, {"runs": 0, "failures": 0, "last_fail": False,
                    "last_ts": ""})
            aj["runs"] += j.get("runs", 0)
            aj["failures"] += j.get("failures", 0)
            if str(j.get("last_ts") or "") >= str(aj.get("last_ts") or ""):
                aj["last_ts"] = j.get("last_ts") or ""
                aj["last_fail"] = bool(j.get("last_fail"))
    return agg


def _fmt_ago(iso: str, now: datetime) -> str:
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        secs = max(0, (now - dt.astimezone(timezone.utc)).total_seconds())
        if secs < 3600:
            return f"{int(secs // 60)}m ago"
        if secs < 86400:
            return f"{secs / 3600:.1f}h ago"
        return f"{secs / 86400:.1f}d ago"
    except Exception:
        return (iso or "?")[:16]


def _timer_section(state: dict, now: datetime) -> list[str]:
    terr = state.get("_timer_error")
    if terr:
        return [f"\nTimers: fetch failed — {terr} (diff suppressed, "
                "baseline kept)"]
    rows = state.get("_timer_rows") or {}
    updated = state.get("_timer_updated") or "?"
    prev = state.get("timer_prev") or {}
    bad_now = {k: v for k, v in rows.items()
               if v in ("failing", "late", "unreachable")}
    bad_prev = {k for k, v in prev.items()
                if v in ("failing", "late", "unreachable")}
    new, still, recovered = [], [], []
    for k, v in sorted(bad_now.items()):
        if k in bad_prev and prev.get(k) == v:
            still.append((k, v))
        else:
            new.append((k, v))
    for k, pv in sorted(prev.items()):
        if k in bad_prev and rows.get(k) not in (
                "failing", "late", "unreachable"):
            recovered.append((k, pv))
    lines = [f"\nTimers (timer-timeline @ {updated[:16]}): "
             f"{len(bad_now)} attention / {len(rows)} tracked"]
    if new:
        lines.append("  NEW/changed:")
        for k, v in new[:MAX_JOBS]:
            lines.append(f"    {v:12s} {k}")
    if still:
        lines.append(f"  still failing/late ({len(still)}): "
                     + ", ".join(k for k, _ in still[:8]))
    if recovered:
        lines.append("  recovered: " + ", ".join(
            f"{k} (was {pv})" for k, pv in recovered[:8]))
    return lines


def _units_section(state: dict) -> list[str]:
    units = state.get("_local_units") or []
    if not units:
        return []
    return ["\nFailed systemd --user units on this host:",
            *[f"  {u}" for u in units[:10]]]


def _render_day(now: datetime, state: dict) -> tuple:
    runs = _window_runs(state, now, WINDOW_H)
    fetch_err = state.get("fetch_error")
    jobs = _job_stats(runs)
    broken, recovered, flaky = [], [], []
    for k, j in jobs.items():
        last = j["last"]
        if last is None:
            continue
        last_fail = _is_fail(last)
        had_fail = j["failures"] > 0
        if last_fail:
            broken.append((k, j))
        elif had_fail:
            recovered.append((k, j))
        if k in _transitions(jobs):
            flaky.append(k)
    broken.sort(key=lambda kv: -kv[1]["failures"])
    recovered.sort(key=lambda kv: -(kv[1]["runs"] - kv[1]["failures"]))

    hosts = {e.get("host") for e in runs}
    nfail = sum(1 for e in runs if _is_fail(e))
    title = (f"Fleet health {now.date().isoformat()}: "
             f"{len(broken)} broken · {len(recovered)} recovered · "
             f"{nfail} failed runs / {len(runs)} total")
    lines = [title,
             f"window {WINDOW_H:.0f}h · {len(runs)} job-runs across "
             f"{len(hosts)} hosts · {len(jobs)} job/host pairs"]
    if fetch_err:
        lines.append(f"DATA GAP: {fetch_err}")
    if not runs and not fetch_err:
        lines.append("No job-run envelopes in window (emit_run "
                     "coverage or MDDB gap?).")
    if broken:
        lines.append(f"\nBROKEN/FAILING ({len(broken)}):")
        for k, j in broken[:MAX_JOBS]:
            e = j["last"]
            lines.append(
                f"  {k} — rc={e.get('rc')} {e.get('service_result')} "
                f"{_fmt_ago(e.get('ts_end'), now)} "
                f"({j['failures']}/{j['runs']} runs failed, "
                f"unit {e.get('unit') or '?'})")
        if len(broken) > MAX_JOBS:
            lines.append(f"  … +{len(broken) - MAX_JOBS} more")
    if recovered:
        lines.append(f"\nRECOVERED ({len(recovered)}):")
        for k, j in recovered[:MAX_JOBS]:
            lines.append(
                f"  {k} — {j['failures']} fail then ok "
                f"(last {_fmt_ago(j['last'].get('ts_end'), now)})")
        if len(recovered) > MAX_JOBS:
            lines.append(f"  … +{len(recovered) - MAX_JOBS} more")
    if flaky:
        lines.append(f"\nFLAKY >= {STORM_MIN}x fail+success ({len(flaky)}): "
                     + ", ".join(sorted(flaky)[:8]))
    lines += _timer_section(state, now)
    lines += _units_section(state)
    return title, "\n".join(lines), len(broken) + len(recovered) + nfail


def _render_rollup(cad: str, now: datetime, state: dict) -> tuple:
    days = {"week": 7, "month": 30, "year": 365}[cad]
    agg = _merge_day_agg(state, days, now)
    label = cad
    span = (f"{(now.date() - timedelta(days=days - 1)).isoformat()} → "
            f"{now.date().isoformat()}")
    top = sorted(agg["jobs"].items(),
                 key=lambda kv: -kv[1]["failures"])[:10]
    broken = sum(1 for j in agg["jobs"].values() if j["last_fail"])
    title = (f"Fleet health — {label} rollup ({span}): "
             f"{agg['runs']} runs · {agg['failures']} failures · "
             f"{broken} jobs last-failed")
    lines = [title,
             f"{agg['runs']} job-runs · {agg['failures']} failures "
             f"({agg['failures'] / max(agg['runs'], 1) * 100:.1f}%) · "
             f"{len(agg['jobs'])} job/host pairs · {broken} currently "
             "failing"]
    if top and top[0][1]["failures"]:
        lines.append("\nTop failing jobs:")
        for k, j in top:
            if not j["failures"]:
                break
            lines.append(f"  {k} — {j['failures']}/{j['runs']} failed"
                         + (" · LAST RUN FAILED" if j["last_fail"]
                            else ""))
    return title, "\n".join(lines), 1 if agg["runs"] else 0


def collect(cadence: str, now: datetime, state: dict,
            dry_run: bool):
    if state.get("fetch_error") and cadence == "day":
        title = f"Fleet health {now.date().isoformat()}: DATA GAP — " \
                "job-runs fetch failed"
        return {"subject": title,
                "body": title + "\n" + state["fetch_error"],
                "count": 1, "send_empty": True}
    if cadence == "day":
        title, body, n = _render_day(now, state)
        return {"subject": title, "body": body, "count": n,
                "send_empty": True}
    title, body, n = _render_rollup(cadence, now, state)
    return {"subject": title, "body": body, "count": n,
            "send_empty": False}


def after_run(now: datetime, state: dict, completed: dict,
              dry_run: bool) -> None:
    """Promote the timer observation to the diff baseline, then drop the
    bulky per-run keys — in a finally so a crash can't leak _runs into
    the saved state."""
    try:
        if (not dry_run and state.get("_timer_rows") is not None
                and not state.get("_timer_error")):
            state["timer_prev"] = dict(state["_timer_rows"])
        state.pop("_timer_error", None)
    finally:
        for k in ("_runs", "_timer_rows", "_local_units"):
            state.pop(k, None)
