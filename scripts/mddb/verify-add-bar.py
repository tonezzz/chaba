#!/usr/bin/env python3
"""verify-add-bar.py — measure the mddb-embed-throughput-idc03 verify bar.

Spec item (card mddb-embed-throughput-idc03): "sustained /v1/add p95 < 5s
over 24h with queue depth < 100, zero wedge-watchdog restarts".

Data sources (all live on the mddb-cms host, default idc03):

  - journalctl --user -u mddb-cms-wedge-watchdog.service — the watchdog's
    own ~2min probe stream is the p95 proxy: each run POSTs a real
    /v1/add canary (embed-queue wait included, 10s curl bound) and GETs
    /v1/vector-stats for the embed queue depth. Lines look like:
      "<ts> http://...:11027/v1/add -> ok http=200 1.4s"
      "<ts> http://...:11027/v1/add -> FAIL http=0 10.0s curl rc=28 ..."
      "<ts> http://...:11027/v1/vector-stats -> | cms embed queue depth=63/4000 dropped=0"
    A FAIL is a censored latency (>=10s; the handler often runs far
    longer — the 2026-12-19/20 wedge saw 20-50min handler elapsed vs the
    120s MDDB_HTTP_WRITE_TIMEOUT). For p95 purposes a FAIL counts as
    10.0s, a LOWER bound — so a computed p95 >= 5s is a definite fail
    and < 5s is strong evidence of pass.
  - journalctl --user -u mddb-cms.service — "Started mddb-cms.service"
    count (any restart breaks the sustained window; reported as context)
    and "handler finished after the HTTP write timeout" warnings (the
    incident signature; reported as context).
  - journalctl --user -u mddb-cms-wedge-watchdog.service restart lines
    ("restart mddb-cms.service: ...") — watchdog-issued restarts, the
    literal spec axis.
  - ~/.local/state/mddb-cms-wedge-watchdog/state.json — live watchdog
    verdict (consecutive_failures, last_ok_at, restarts_today).

Verdict axes (all must pass for exit 0):
  p95_add_under_5s     canary p95 over ALL probes in window < 5.0s
                       (FAIL probes count as 10.0s floor)
  queue_depth_under_100 every queue-depth sample in window < 100
                       (strictest reading of "sustained < 100")
  zero_watchdog_restarts no "restart <unit>:" lines in watchdog journal
                       over the window

Usage:
  scripts/mddb/verify-add-bar.py [--host idc03] [--since "24 hours ago"]
  [--json]

Exit: 0 = bar met, 1 = bar failed, 2 = inconclusive (no probe data —
watchdog down or wrong host/unit names).

Runs the remote commands over ssh when --host is not localhost; the
vector-stats/canary HTTP endpoints need no host access (tailnet).
"""

import argparse
import json
import re
import shlex
import subprocess
import sys

WATCHDOG_UNIT = "mddb-cms-wedge-watchdog.service"
CMS_UNIT = "mddb-cms.service"
STATE_PATH = "~/.local/state/mddb-cms-wedge-watchdog/state.json"

ADD_RE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d) http://\S+/(\S+) -> (.*)")
OK_RE = re.compile(r"^ok http=\d+ ([0-9.]+)(ms|s)")
QUEUE_RE = re.compile(r"queue depth=(\d+)/(\d+) dropped=(\d+)")
RESTART_RE = re.compile(r"restart \S+?:")


def run(cmd: list[str], host: str) -> str:
    """Run cmd locally or via ssh <host>; return stdout ('' on failure)."""
    if host in ("", "localhost", "local"):
        argv = cmd
    else:
        argv = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                host, shlex.join(cmd)]
    try:
        r = subprocess.run(argv, capture_output=True, text=True,
                           timeout=120)
        return r.stdout or ""
    except Exception:
        return ""


def pct(sorted_vals: list[float], p: float) -> float | None:
    if not sorted_vals:
        return None
    return sorted_vals[min(len(sorted_vals) - 1,
                           int(round(p / 100 * (len(sorted_vals) - 1))))]


def gather(host: str, since: str) -> dict:
    wd = run(["journalctl", "--user", "-u", WATCHDOG_UNIT,
              "--since", since, "--no-pager"], host)
    cms = run(["journalctl", "--user", "-u", CMS_UNIT,
               "--since", since, "--no-pager"], host)
    state_raw = run(["cat", STATE_PATH], host)

    # --- watchdog probe stream -------------------------------------
    runs: dict[str, dict] = {}
    watchdog_restarts = 0
    for ln in wd.splitlines():
        if RESTART_RE.search(ln):
            watchdog_restarts += 1
        m = ADD_RE.search(ln)
        if not m:
            continue
        ts, path, res = m.groups()
        r = runs.setdefault(ts, {})
        if path == "add":
            r["add"] = res
        elif path == "vector-stats":
            q = QUEUE_RE.search(res)
            if q:
                r["queue"] = int(q.group(1))

    probes = []  # (ts, latency_seconds_or_None_for_fail)
    ok_lat = []
    fails = 0
    for ts, r in sorted(runs.items()):
        res = r.get("add")
        if res is None:
            continue
        m = OK_RE.match(res)
        if m:
            v = float(m.group(1)) * (0.001 if m.group(2) == "ms" else 1.0)
            ok_lat.append(v)
            probes.append((ts, v))
        else:
            fails += 1
            probes.append((ts, 10.0))  # censored floor: curl --max-time 10s

    depths = sorted(r["queue"] for r in runs.values() if "queue" in r)

    # --- cms service journal ----------------------------------------
    cms_starts = len(re.findall(r"Started " + re.escape(CMS_UNIT), cms))
    write_timeouts = cms.count("handler finished after the HTTP write timeout")

    state = {}
    try:
        state = json.loads(state_raw)
    except Exception:
        pass

    return {
        "window": since,
        "probes_total": len(probes),
        "probes_ok": len(ok_lat),
        "probes_fail": fails,
        "ok_latency_s": {
            "min": min(ok_lat) if ok_lat else None,
            "p50": pct(sorted(ok_lat), 50),
            "p90": pct(sorted(ok_lat), 90),
            "p95": pct(sorted(ok_lat), 95),
            "p99": pct(sorted(ok_lat), 99),
            "max": max(ok_lat) if ok_lat else None,
        },
        "all_probe_p95_s": pct(sorted(v for _, v in probes), 95),
        "queue_samples": len(depths),
        "queue_min": depths[0] if depths else None,
        "queue_p50": pct(depths, 50),
        "queue_p95": pct(depths, 95),
        "queue_max": depths[-1] if depths else None,
        "queue_violations": sum(1 for d in depths if d >= 100),
        "cms_starts": cms_starts,
        "write_timeout_warnings": write_timeouts,
        "watchdog_restarts": watchdog_restarts,
        "watchdog_state": {
            "last_status": state.get("last_status"),
            "consecutive_failures": state.get("consecutive_failures"),
            "last_ok_at": state.get("last_ok_at"),
            "last_fail_at": state.get("last_fail_at"),
            "restarts_today": state.get("restarts_today"),
        } if state else None,
    }


def verdict(d: dict) -> dict:
    axes = {}
    if d["probes_total"] == 0:
        axes["p95_add_under_5s"] = {
            "result": "inconclusive",
            "note": "no watchdog canary probes in window"}
    else:
        p95 = d["all_probe_p95_s"]
        axes["p95_add_under_5s"] = {
            "result": "pass" if p95 is not None and p95 < 5.0 else "fail",
            "p95_s": p95,
            "fail_fraction": round(d["probes_fail"] / d["probes_total"], 4),
            "note": ("FAIL probes counted as 10.0s floor (censored; true "
                     "handler elapsed often minutes) — p95 >= 5s is a "
                     "definite fail" if p95 is not None and p95 >= 5.0
                     else "")}
    if d["queue_samples"] == 0:
        axes["queue_depth_under_100"] = {
            "result": "inconclusive",
            "note": "no vector-stats queue samples in window"}
    else:
        axes["queue_depth_under_100"] = {
            "result": "pass" if d["queue_max"] is not None
                      and d["queue_max"] < 100 else "fail",
            "max": d["queue_max"], "p95": d["queue_p95"],
            "samples": d["queue_samples"],
            "violations": d["queue_violations"],
            "note": "strictest reading: every sample must be < 100"}
    axes["zero_watchdog_restarts"] = {
        "result": "pass" if d["watchdog_restarts"] == 0 else "fail",
        "watchdog_restarts": d["watchdog_restarts"],
        "cms_service_starts_context": d["cms_starts"],
        "note": "spec axis is watchdog-issued restarts; total service "
                "starts shown for context (any restart breaks the "
                "sustained window via probe failures)"}

    results = [a["result"] for a in axes.values()]
    if "inconclusive" in results:
        overall = "inconclusive"
    elif all(r == "pass" for r in results):
        overall = "pass"
    else:
        overall = "fail"
    return {"overall": overall, "axes": axes}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="idc03",
                    help="ssh host running mddb-cms + watchdog "
                         "(default idc03; 'localhost' runs locally)")
    ap.add_argument("--since", default="24 hours ago",
                    help="journalctl --since window (default '24 hours ago')")
    ap.add_argument("--json", action="store_true", help="emit JSON only")
    a = ap.parse_args()

    d = gather(a.host, a.since)
    v = verdict(d)
    out = {"host": a.host, "window": a.since,
           "measured": {k: d[k] for k in
                        ("probes_total", "probes_ok", "probes_fail",
                         "ok_latency_s", "all_probe_p95_s",
                         "queue_samples", "queue_p50", "queue_p95",
                         "queue_max", "queue_violations", "cms_starts",
                         "write_timeout_warnings", "watchdog_restarts",
                         "watchdog_state")},
           "verdict": v}
    if a.json:
        print(json.dumps(out, indent=1))
    else:
        m = out["measured"]
        print(f"verify-add-bar host={a.host} window={a.since!r}")
        print(f"  canary probes: {m['probes_total']} "
              f"(ok={m['probes_ok']} fail={m['probes_fail']})")
        ol = m["ok_latency_s"]
        print(f"  ok latency s: p50={ol['p50']} p95={ol['p95']} "
              f"max={ol['max']}  | all-probe p95={m['all_probe_p95_s']}")
        print(f"  queue depth: n={m['queue_samples']} p50={m['queue_p50']} "
              f"p95={m['queue_p95']} max={m['queue_max']} "
              f"violations(>=100)={m['queue_violations']}")
        print(f"  watchdog restarts={m['watchdog_restarts']} "
              f"cms starts={m['cms_starts']} "
              f"write-timeout warnings={m['write_timeout_warnings']}")
        if m["watchdog_state"]:
            ws = m["watchdog_state"]
            print(f"  watchdog state: status={ws['last_status']} "
                  f"consec_fail={ws['consecutive_failures']} "
                  f"last_ok={ws['last_ok_at']} restarts_today="
                  f"{ws['restarts_today']}")
        print(f"  VERDICT: {v['overall'].upper()}")
        for name, ax in v["axes"].items():
            print(f"    {name}: {ax['result']}")
    return {"pass": 0, "fail": 1, "inconclusive": 2}[v["overall"]]


if __name__ == "__main__":
    sys.exit(main())
