#!/usr/bin/env python3
"""fleet-status.py — fleet health rollup for chaba memory (L0 section).

Renders ~/.local/share/chaba/fleet-status.md — one bounded, worst-first
'## Fleet status' snapshot consumed by the devin profile's fleet-status
section (docs/ssot/chaba/ssot.chaba.memory.yml via render-memory.py,
kind: rolling-log). Card chaba-memory-fleet-status-section (MEM-2011):
without this, every session starts blind to open drift / dead lanes /
failing audits and must know to query.

Sources are latest-known-good STATE FILES plus two live fail-soft
probes added for card fleet-status-host-vitals-heartbeat
(2026-12-18 systemwide assessment — the idc03 disk-full incident had
27 job timeouts + cross-host 500s with no host-level cause visible):

  * host-vitals         ONE ssh per host (parallel, fail-soft) ->
                       uptime/load/mem/disk/failed-units; snapshots
                       append to ~/.local/state/fleet-vitals.jsonl
                       (30d) for a linear disk-full forecast
  * phone                chaba-phone lane (card fleet-status-phone-
                       vitals-lane): phoneapp :8000/status.json
                       telemetry snapshot + board-api /phone-status
                       live app-heartbeat/watchdog — one '- phone:'
                       line; unreachable/stale is data, never a crash
  * mddb stores         idc03's three mddb instances' /v1/stats
                       databaseSize (parallel HTTP, fail-soft); sizes
                       ride the same jsonl snapshot ('m' key) and a
                       least-squares weekly rate flags >5G/wk or
                       >20%/wk growth (card fleet-vitals-mddb-
                       collection-growth)
  * heartbeat           per-writer pulse stored on tony_dell + mn01
                       (~/.local/state/fleet-heartbeat.json) — never
                       idc03, whose board-api is the shared-fate blind
                       spot; render flags any expected pulser stale
  * job-health-sweep   ~/.local/state/job-health-sweep.json
                       (hosts con01 idc02 idc03 mn01 tony_dell — the
                       ssot.jobs.yml dispatch:systemd sweep entries)
  * config-drift-audit ~/.local/state/config-drift-audit.json (tony-dell)
  * mcp-fleet          reports/mcp-fleet/{meta.yml,MCP-FLEET-REPORT.md}
                       under the idc03 exec checkout (mcp-fleet-report job)
  * nesttools-audit    newest reports/ansible-benchmark/nesttools-audit/
                       <ts>/summary.yml under the tony-dell exec checkout
                       (weekly nesttools-efficiency-audit playbook)
  * backups            board-api /backup-heartbeat verdicts evaluated
                       by backup-freshness-watch's own load_repos/
                       evaluate (>stale_after_h = finding), plus the
                       omen chaba-backup state file (pre-registry
                       producer) — card fleet-status-data-quality

The jobs block age-classes failures (card
fleet-jobs-chronic-failure-triage): 'chronic' (>7d failing or
consec>=20 — job-health-sweep pins these as job-chronic-* cards)
renders first and stands out, then 'new (<24h)', then the 'aging'
middle tier — chronic offenders must not drown in per-host noise.

Runs on each memory-render host (tony_dell, tony_omen, idc03 — the
chaba-render-memory job set). Reads locally when the source lives on
this host, else fetches over tailnet ssh via scripts/lib/ssh_route.py
(direct route first, operator ssh config fallback). A missing or
unreachable source degrades to a one-line note — the snapshot still
renders. Exit 1 only when EVERY source group came back empty (the
producer itself is blind — job-health-sweep surfaces that) or the
output file cannot be written.

Usage:
  fleet-status.py              # collect + write ~/.local/share/chaba/fleet-status.md
  fleet-status.py --check      # print the snapshot, write nothing
  fleet-status.py --out PATH   # override output path
  fleet-status.py --vitals-only  # probe vitals + append the jsonl only
                               # (chaba-fleet-vitals freshness lane)
"""
from __future__ import annotations

import argparse
import concurrent.futures
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
try:
    from lib.ssh_route import ssh_run
except ImportError:  # stale checkout mid-sync — plain ssh fallback
    def ssh_run(target, remote, *, opts=None, input=None,
                capture_output=True, text=False, timeout=60):
        remote = [remote] if isinstance(remote, str) else list(remote)
        return subprocess.run(
            ["ssh", *(opts or ["-o", "BatchMode=yes"]), target, *remote],
            input=input, capture_output=capture_output, text=text,
            timeout=timeout)

ICT = timezone(timedelta(hours=7))
OUT_DEFAULT = Path.home() / ".local/share/chaba/fleet-status.md"
# Canonical job-exec checkout on the source hosts (ssot.jobs.yml repo map).
EXEC = "~/CascadeProjects/chaba"

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
SSH_TIMEOUT = 25

JHS_HOSTS = ["con01", "idc02", "idc03", "mn01", "tony_dell"]  # state 'host' form
DRIFT_HOST = "tony_dell"
MCP_HOST = "idc03"
NEST_HOST = "tony_dell"

# ---- host-vitals (live probe, fail-soft) -------------------------------
# ssh aliases (dash form). Superset of JHS_HOSTS + portable/asleep hosts;
# unreachable is data, never a crash.
VITALS_HOSTS = ["tony-dell", "tony-omen", "con01", "idc02", "idc03",
                "michael-ha", "mn01", "kk-mac", "tony-macbook"]
VITALS_SNAP = Path.home() / ".local/state/fleet-vitals.jsonl"
VITALS_KEEP_DAYS = 30     # snapshot retention
FORECAST_DAYS = 14        # regression window for days-until-full
VITALS_TIMEOUT = 15       # per-host ssh budget (parallel)
DISK_WARN, DISK_CRIT = 85, 95        # disk %
MEM_WARN_AVAIL, MEM_CRIT_AVAIL = 10, 5  # mem available %
OS_UPGRADE_WARN = 50                 # upgradable-pkg backlog -> warn

# One remote command, sectioned so linux+macOS both parse. Emits raw
# command output; parsing happens locally.
VITALS_CMD = (
    "echo '@@UPTIME@@'; uptime; "
    "echo '@@MEM@@'; free -m 2>/dev/null || vm_stat; "
    "echo '@@MEMTOTAL@@'; sysctl -n hw.memsize 2>/dev/null; "
    "echo '@@PAGESIZE@@'; sysctl -n vm.pagesize 2>/dev/null; "
    "echo '@@DF@@'; df -k / 2>/dev/null; "
    "df -k /System/Volumes/Data 2>/dev/null | tail -n +2; "
    "echo '@@FAILED@@'; systemctl --failed --no-legend 2>/dev/null | wc -l; "
    # OS-update vitals (card fleet-status-os-update-vitals-20261222 /
    # OPS-2974): upgradable backlog + reboot-required so host-status
    # answers carry update freshness alongside load/mem/disk. Linux-only
    # section — guarded by apt-get presence; macOS emits 'unsupported'.
    # 'last_update' reads the one-line state file os-update.yml writes
    # (/var/lib/chaba/os-update-last: '<iso-utc> ok|fail').
    "echo '@@OS@@'; "
    "if command -v apt-get >/dev/null 2>&1; then "
    "printf 'upgradable=%s ' \"$(apt list --upgradable 2>/dev/null "
    "| tail -n +2 | wc -l | tr -d ' ')\"; "
    "if [ -f /var/run/reboot-required ]; then "
    "printf 'reboot=1 reboot_age_h=%s ' \"$(( ($(date +%s) - "
    "$(stat -c %Y /var/run/reboot-required 2>/dev/null || echo 0)) "
    "/ 3600 ))\"; "
    "else printf 'reboot=0 '; fi; "
    "printf 'reboot_pkgs=%s ' \"$(wc -l < /var/run/reboot-required.pkgs "
    "2>/dev/null | tr -d ' ')\"; "
    "printf 'last_update=%s' \"$(cat /var/lib/chaba/os-update-last "
    "2>/dev/null)\"; "
    "else echo 'unsupported=1'; fi"
)


# ---- software versions (card automated-update-loop-20261222 / OPS-3049) --
# @@SW@@ section is BUILT from ssot.software-versions.yml remote_probe
# snippets — the same probes ansible tool-versions-probe.yml runs, so the
# live vitals warn path and the MDDB digest can never drift on data.
# Each probe is wrapped in a subshell so its `exit 0` guards skip only
# that tool. Latest-version resolution + policy lives in sw_versions.py
# (shared with tool-versions-report.py / software-update.yml).
try:
    import sw_versions
except ImportError:  # stale checkout mid-sync — SW section degrades off
    sw_versions = None

_SW_MANIFEST_PATH = (REPO / "docs" / "ssot" / "infrastructure"
                     / "ssot.software-versions.yml")


def _sw_probe_section() -> str:
    if sw_versions is None:
        return ""
    try:
        manifest = sw_versions.load_manifest(_SW_MANIFEST_PATH)
    except Exception:  # noqa: BLE001 — vitals must never crash on this
        return ""
    parts = []
    for spec in (manifest.get("tools") or {}).values():
        probe = (spec.get("remote_probe") or "").strip()
        if probe:
            parts.append(f"( {probe} ) 2>/dev/null")
    if not parts:
        return ""
    # trailing `true`: the remote command's rc is its LAST command's —
    # a probe that finds nothing exits 1 and would mark the host down.
    return "; echo '@@SW@@'; " + "; ".join(parts) + "; true; "


VITALS_CMD = VITALS_CMD + _sw_probe_section()

# ---- mddb store sizes (card fleet-vitals-mddb-collection-growth) ------
# idc03 runs three mddb wr instances (mddb, mddb-ops, mddb-cms
# quadlets); each is ONE bbolt file, so per-collection bytes are not
# measurable — /v1/stats databaseSize is the accurate per-store size
# (cheaper than ssh+du: ~100ms HTTP GET vs a remote stat walk, and it
# excludes stale precompact residue). Ports from the *.container units.
MDDB_BASE = os.environ.get("MDDB_FLEET_BASE", "http://100.102.134.91")
MDDB_STORES = [("mddb", 11023), ("ops", 11026), ("cms", 11027)]
MDDB_TIMEOUT = 12
MDDB_GROWTH_PCT_WEEK = 20.0    # flag when weekly growth exceeds either
MDDB_GROWTH_ABS_WEEK_GIB = 5.0
GIB = 1024 ** 3

# ---- chaba-phone vitals lane (card fleet-status-phone-vitals-lane) -----
# The Honor phone can't join the ssh VITALS_HOSTS lane. Two fail-soft
# HTTP probes, rendered as ONE '- phone:' line under host-vitals:
#   * PHONE_STATUS_URL — phoneapp :8000/status.json, the spec endpoint.
#     NOTE (verified 2026-12-30): telemetry.py was retired 2026-12-23
#     (OPS-3149) so this file is a FROZEN snapshot — the requested
#     fields (battery_temp_c, wifi_rssi, mem_avail_mb, storage_free,
#     net_type) only exist as stale data; telemetry age is rendered so
#     the staleness is explicit, never hidden. CachedFreezerManager
#     blackholes the endpoint when locked+asleep — unreachable is data.
#   * board-api /phone-status — the LIVE channel: app{} = Chaba App
#     /phone-heartbeat (5min: battery_pct/net/ws_state/uptime_s/age_s),
#     watchdog{} = freeze-recovery state (observability only — the
#     idc03 watchdog owns alerting/recovery).
PHONE_STATUS_URL = os.environ.get(
    "PHONE_STATUS_URL", "http://100.92.65.6:8000/status.json")
PHONE_TIMEOUT = 8          # per-probe budget; blackhole -> connect timeout
PHONE_STALE_H = 26         # status.json older than a day = frozen snapshot


def _http_json(url: str, timeout: float):
    """(doc, err) — one fail-soft JSON GET."""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "fleet-status/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}"), ""
    except Exception as e:  # noqa: BLE001 - unreachable is data
        return None, f"{type(e).__name__}: {e}"[:100]


# status.json timestamp candidates — telemetry.py is on-device only, so
# accept epoch (s/ms) or ISO under any of these keys, top level or one
# dict deep (telemetry/status/sensors wrappers).
_PHONE_TS_KEYS = ("ts", "at", "timestamp", "time", "updated", "date")
_PHONE_NEST = ("telemetry", "status", "sensors", "vitals")


def _phone_ts_candidates(doc: dict):
    yield doc
    for k in _PHONE_NEST:
        v = doc.get(k)
        if isinstance(v, dict):
            yield v


def _parse_phone_ts(v) -> float | None:
    """epoch seconds or None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        ts = float(v)
        if ts > 1e12:      # ms epoch
            ts /= 1000.0
        return ts if ts > 1e9 else None
    s = str(v).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ICT)
    return dt.timestamp()


def _phone_field(doc: dict, *names):
    """First present field across top level + one dict deep."""
    for c in _phone_ts_candidates(doc):
        for n in names:
            v = c.get(n)
            if v is not None and not isinstance(v, (dict, list)):
                return v
    return None


def _phone_tel_age_h(doc: dict) -> float | None:
    now = datetime.now(ICT).timestamp()
    for c in _phone_ts_candidates(doc):
        for k in _PHONE_TS_KEYS:
            ts = _parse_phone_ts(c.get(k))
            if ts is not None:
                return max(0.0, (now - ts) / 3600.0)
    return None


def collect_phone() -> dict:
    """Fail-soft phone lane: status.json snapshot + live /phone-status.
    Every failure lands in an 'err'-style key — the render degrades to
    a one-line note, never a crash."""
    out = {"host": "chaba-phone"}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_tel = ex.submit(_http_json, PHONE_STATUS_URL, PHONE_TIMEOUT)
        f_ps = ex.submit(_http_json, f"{BACKUP_API}/phone-status",
                         BACKUP_TIMEOUT)
        tel, tel_err = f_tel.result()
        ps, ps_err = f_ps.result()
    if tel_err:
        out["tel_err"] = tel_err
    elif isinstance(tel, dict):
        out["tel"] = tel
        out["tel_age_h"] = _phone_tel_age_h(tel)
    else:
        out["tel_err"] = "not a json object"
    if ps_err:
        out["ps_err"] = ps_err
    elif isinstance(ps, dict):
        app = ps.get("app")
        if isinstance(app, dict):
            out["app"] = app
        wd = ps.get("watchdog")
        if isinstance(wd, dict):
            out["watchdog"] = wd
    else:
        out["ps_err"] = "not a json object"
    return out


def _fmt_age_h(h: float | None) -> str:
    if h is None:
        return "?"
    if h * 3600 < 60:
        return "<1m"
    if h < 1:
        return f"{h * 60:.0f}m"
    if h < 48:
        return f"{h:.1f}h"
    return f"{h / 24:.1f}d"


def _fmt_uptime_s(s) -> str:
    try:
        sec = int(s)
    except (TypeError, ValueError):
        return ""
    if sec < 0:
        return ""
    d, rem = divmod(sec, 86400)
    hh, rem = divmod(rem, 3600)
    mm = rem // 60
    if d:
        return f"{d}d{hh}h"
    if hh:
        return f"{hh}h{mm}m"
    return f"{mm}m"


def _fmt_phone_gb(v) -> str:
    """storage_free is unit-ambiguous on-device — bytes/MB/GB/human."""
    if isinstance(v, str):
        return v.strip()
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    if f >= 1e9:
        return f"{f / 1e9:.1f}G".replace(".0G", "G")
    if f >= 1e6:
        return f"{f / 1e6:.1f}G".replace(".0G", "G")
    return f"{int(f)}"


def render_phone(p: dict) -> list[str]:
    """One '- phone:' summary line (plus a wrapped fields line when the
    status.json snapshot carries vitals). Fail-soft: missing pieces
    render as 'unreachable'/'?' — never raise."""
    if not p:
        return []
    parts = []
    # live app heartbeat (board-api /phone-status app{})
    app = p.get("app") or {}
    if app.get("available"):
        age_s = app.get("age_s")
        age = (_fmt_age_h(age_s / 3600.0) if isinstance(age_s, (int, float))
               else "?")
        seg = f"app hb {age} ago"
        bp = app.get("battery_pct")
        if bp is not None:
            seg += f" batt {bp}%"
            if app.get("battery_status"):
                seg += f" {app['battery_status']}"
        if app.get("net"):
            seg += f" net {app['net']}"
        if app.get("ws_state"):
            seg += f" ws {app['ws_state']}"
        up = _fmt_uptime_s(app.get("uptime_s"))
        if up:
            seg += f" up {up}"
        parts.append(seg)
    elif app:
        parts.append("app hb unavailable"
                     + (f" ({app.get('note') or app.get('error')})"
                        if (app.get("note") or app.get("error")) else ""))
    # status.json telemetry snapshot (spec fields; age exposes freeze)
    if p.get("tel_err"):
        parts.append(f"status.json unreachable ({p['tel_err']})")
    else:
        tel = p.get("tel") or {}
        seg = f"status.json {_fmt_age_h(p.get('tel_age_h'))} old"
        fields = []
        bp = _phone_field(tel, "battery_pct", "batt_pct")
        if bp is not None:
            fields.append(f"batt {bp}%")
        bt = _phone_field(tel, "battery_temp_c", "batt_temp_c")
        if bt is not None:
            fields.append(f"{bt}°C")
        rssi = _phone_field(tel, "wifi_rssi", "rssi")
        if rssi is not None:
            fields.append(f"rssi {rssi}")
        mem = _phone_field(tel, "mem_avail_mb", "mem_free_mb")
        if mem is not None:
            fields.append(f"mem {mem}MB")
        free = _phone_field(tel, "storage_free", "disk_free")
        fg = _fmt_phone_gb(free)
        if fg:
            fields.append(f"free {fg}")
        nt = _phone_field(tel, "net_type", "net")
        if nt is not None:
            fields.append(str(nt))
        if fields:
            seg += " — " + ", ".join(str(f) for f in fields)
        parts.append(seg)
    if p.get("ps_err") and not p.get("app"):
        parts.append(f"/phone-status unreachable ({p['ps_err']})")
    # watchdog clause only when degraded — healthy state needs no noise
    wd = p.get("watchdog") or {}
    wd_bits = []
    ssh = str(wd.get("ssh") or "")
    if ssh and ssh != "ok":
        age_s = wd.get("ssh_fail_age_s")
        wd_bits.append(f"ssh {ssh}"
                       + (f" {_fmt_age_h(age_s / 3600.0)}"
                          if isinstance(age_s, (int, float)) else ""))
    if wd.get("outage_active"):
        wd_bits.append("outage")
    if str(wd.get("locked") or "") == "yes":
        wd_bits.append("locked")
    if wd_bits:
        parts.append("watchdog: " + ", ".join(wd_bits))
    if not parts:
        return []
    return ["- phone chaba-phone: " + " · ".join(parts)]


# ---- dead-man heartbeat (independent of idc03) --------------------------
# Each render host merges its own pulse entry into a shared doc stored on
# BOTH heartbeat hosts (never idc03 — board-api lives there and dies with
# it). Render flags any expected pulser whose entry is stale: if idc03
# stops rendering, the other hosts say so instead of going quiet.
HB_HOSTS = ["tony_dell", "mn01"]       # heartbeat stores (underscore form)
HB_FILE = "~/.local/state/fleet-heartbeat.json"
EXPECTED_PULSERS = ["tony_dell", "tony_omen", "idc03"]  # chaba-fleet-status job hosts
PULSE_STALE_H = 30                     # daily 07:35 + slack

# ---- backup freshness (board-api /backup-heartbeat) --------------------
# Push-model registry (card backup-freshness-heartbeat): producers POST
# after each run; verdict logic is single-sourced in
# scripts/ops/backup-freshness-watch.py — importing it keeps this digest
# and the 30-min watcher from ever disagreeing on what is stale.
BACKUP_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
              or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
BACKUP_TIMEOUT = 15
BACKUP_STALE_H = 26.0    # mirrors DEFAULT_STALE_H for the omen state file
MAX_BACKUP_LINES = 6     # individual failing repos listed

# per-source staleness budget (expected cadence + slack)
STALE_H = {"jobs": 6, "drift": 30, "mcp-fleet": 30, "nesttools": 24 * 9}

# jobs section age classes (card fleet-jobs-chronic-failure-triage) —
# thresholds mirror job-health-sweep.py's chronic pin-card trigger.
CHRONIC_CONSEC = 20
CHRONIC_AGE_H = 24 * 7
NEW_AGE_H = 24
MAX_CHRONIC_LINES = 8      # chronic offenders listed individually
MAX_NEW_LINES = 4          # fresh failures listed individually
MAX_AGING_LINES = 2        # mid-tier worst-first tail
MAX_DRIFT_LINES = 5        # individual drift/error verdicts shown
MAX_FINDING_LINES = 3      # open mcp-fleet findings shown
MAX_CHARS = 3400           # producer-side cap; section soft budget ~2400
                           # + vitals table/heartbeat headroom


def this_host() -> str:
    """Local hostname in state-file form (underscores)."""
    return (socket.gethostname().split(".")[0].strip().lower()
            .replace("-", "_"))


def ssh_alias(host_key: str) -> str:
    return host_key.replace("_", "-")


def fetch(alias: str | None, remote_cmd: str) -> tuple[str, str]:
    """(text, err). alias None = read via local shell (still a subprocess
    so quoting stays identical to the remote path)."""
    if alias is None:
        try:
            p = subprocess.run(["/bin/bash", "-lc", remote_cmd],
                               capture_output=True, text=True,
                               timeout=SSH_TIMEOUT)
            return (p.stdout if p.returncode == 0 else "",
                    "" if p.returncode == 0 else
                    (p.stderr or "").strip()[:120] or f"rc={p.returncode}")
        except Exception as e:  # noqa: BLE001
            return "", f"{type(e).__name__}: {e}"
    try:
        r = ssh_run(alias, remote_cmd, opts=SSH_OPTS, timeout=SSH_TIMEOUT,
                    text=True)
    except Exception as e:  # noqa: BLE001 - unreachable is data, not crash
        return "", f"{type(e).__name__}: {e}"
    if r is None or r.returncode != 0:
        err = ((r.stderr or "") if r is not None else "")
        return "", (err.strip()[:120] or f"rc={getattr(r, 'returncode', '?')}")
    return r.stdout or "", ""


def read_source(host_key: str, remote_cmd: str):
    """Local read when host_key is this host, else ssh."""
    alias = None if this_host() == host_key else ssh_alias(host_key)
    return fetch(alias, remote_cmd)


# ------------------------------------------------------------- collectors

def collect_jhs() -> list[dict]:
    """Per-host job-health-sweep verdicts (rows carry 'err' when dark)."""
    rows = []
    for hk in JHS_HOSTS:
        text, err = read_source(
            hk, "cat ~/.local/state/job-health-sweep.json 2>/dev/null")
        if err or not text.strip():
            rows.append({"host": hk, "err": err or "no state file"})
            continue
        try:
            doc = json.loads(text)
        except Exception as e:  # noqa: BLE001
            rows.append({"host": hk, "err": f"bad json: {e}"})
            continue
        failing = []
        for key, v in (doc.get("jobs") or {}).items():
            if not isinstance(v, dict) or v.get("state") != "failing":
                continue
            failing.append({
                "id": key, "host": hk, "reasons": v.get("reasons") or [],
                "consec": int(v.get("consec") or 0),
                "attempts": int(v.get("attempts") or 0),
                "last_error": str(v.get("last_error") or "")[:80],
                "first_seen": str(v.get("first_seen") or ""),
            })
        failing.sort(key=lambda f: (-f["consec"], -f["attempts"], f["id"]))
        rows.append({"host": hk, "doc": doc, "failing": failing,
                     "n_jobs": len(doc.get("jobs") or {})})
    return rows


def collect_drift():
    text, err = read_source(
        DRIFT_HOST, "cat ~/.local/state/config-drift-audit.json 2>/dev/null")
    if err or not text.strip():
        return {"err": err or "no state file"}
    try:
        doc = json.loads(text)
    except Exception as e:  # noqa: BLE001
        return {"err": f"bad json: {e}"}
    bad = [v for v in (doc.get("verdicts") or [])
           if isinstance(v, dict) and v.get("status") in ("drift", "error")]
    unreachable = sum(1 for v in (doc.get("verdicts") or [])
                      if isinstance(v, dict)
                      and v.get("status") == "unreachable")
    return {"doc": doc, "bad": bad, "unreachable": unreachable}


def collect_mcp():
    base = f"{EXEC}/reports/mcp-fleet"
    meta_text, meta_err = read_source(MCP_HOST, f"cat {base}/meta.yml")
    if meta_err or not meta_text.strip():
        return {"err": meta_err or "no meta.yml"}
    try:
        meta = yaml.safe_load(meta_text) or {}
    except Exception as e:  # noqa: BLE001
        return {"err": f"bad meta.yml: {e}"}
    # finding detail lines live only in the rendered report
    rep_text, _ = read_source(
        MCP_HOST,
        f"grep '^- `' {base}/MCP-FLEET-REPORT.md 2>/dev/null | head -15")
    findings = [l.strip() for l in (rep_text or "").splitlines()
                if l.strip().startswith("- `")]
    return {"meta": meta, "findings": findings}


def collect_nest():
    cmd = ("f=$(ls -t " + EXEC + "/reports/ansible-benchmark/"
           "nesttools-audit/*/summary.yml 2>/dev/null | head -1); "
           'if [ -n "$f" ]; then echo "FILE:$f"; cat "$f"; fi')
    text, err = read_source(NEST_HOST, cmd)
    if err:
        return {"err": err}
    if "FILE:" not in text:
        return {"missing": True}
    yml = text.split("FILE:", 1)[1].split("\n", 1)[-1]
    try:
        return {"doc": yaml.safe_load(yml) or {}}
    except Exception as e:  # noqa: BLE001
        return {"err": f"bad summary.yml: {e}"}


def collect_ansible_gate():
    """OPS-3150 ansible-gate trend: board-invariants.py appends
    {at,a1,a2} to ~/.local/state/board-invariants/gate-history.jsonl on
    its host (idc03) every scan; read the tail — local on idc03, ssh
    elsewhere. Returns {"rows": [...oldest->newest]} or {"err": ...}."""
    text, err = read_source(
        "idc03",
        "tail -n 500 ~/.local/state/board-invariants/"
        "gate-history.jsonl 2>/dev/null")
    if err or not text.strip():
        return {"err": err or "no gate history"}
    rows = []
    for line in text.splitlines():
        try:
            r = json.loads(line)
            rows.append({"at": str(r.get("at") or ""),
                         "a1": int(r.get("a1") or 0),
                         "a2": int(r.get("a2") or 0)})
        except Exception:  # noqa: BLE001 - a bad row never kills the digest
            continue
    if not rows:
        return {"err": "no parseable rows"}
    return {"rows": rows}


def _iso_ts(s: str):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        return None


def ansible_gate_line(g: dict) -> str | None:
    """One digest line: latest A1/A2 + previous run + ~7d baseline
    arrow. None when there's no usable history."""
    rows = (g or {}).get("rows") or []
    if not rows:
        return None
    latest = rows[-1]
    prev = rows[-2] if len(rows) > 1 else None
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=7)
    base = rows[0]
    for r in rows[:-1]:
        t = _iso_ts(r["at"])
        if t is not None and t <= cutoff:
            base = r          # newest row at least ~7d old
        elif t is not None:
            break             # first row inside the window — stop
    line = f"- ansible-gate: A1={latest['a1']} A2={latest['a2']}"
    if prev:
        line += f" (prev {prev['a1']}/{prev['a2']})"
    if base is not latest:
        tot_b, tot_l = base["a1"] + base["a2"], latest["a1"] + latest["a2"]
        arrow = "↓" if tot_l < tot_b else "↑" if tot_l > tot_b else "→"
        line += f", 7d {tot_b}→{tot_l} {arrow}"
    ts = fmt_ts(latest["at"]) or latest["at"][:10]
    return line + f" ({ts})"


# ------------------------------------------------------- host-vitals

def _section(text: str, mark: str) -> str:
    """Body between '@@MARK@@' and the next '@@' marker (or EOF)."""
    m = re.search(rf"@@{mark}@@\n?(.*?)(?=@@[A-Z]+@@|\Z)", text, re.S)
    return m.group(1) if m else ""


def _uptime_human(raw: str) -> str:
    """'up 12 days, 3:04' / 'up 2:15' / 'up 5 mins' -> '12d'/'3h'/'5m'."""
    m = re.search(r"up\s+(?:(\d+)\s+days?[^,]*,?\s*)?(?:(\d+):(\d+))?"
                  r"(?:(\d+)\s+(mins?|minutes?|hours?|hrs?|secs?|seconds?))?",
                  raw)
    if not m:
        return "?"
    d, hh, n, unit = m.group(1), m.group(2), m.group(4), m.group(5) or ""
    if d:
        return f"{d}d"
    if hh:
        return f"{int(hh)}h"
    if n:
        if unit.startswith(("min", "minute")):
            return f"{n}m"
        if unit.startswith(("hour", "hr")):
            return f"{n}h"
        return f"{n}s"
    return "?"


def parse_vitals(text: str) -> dict:
    """Parse the @@ sectioned VITALS_CMD output into a vitals dict.
    Missing pieces stay None — partial data still renders."""
    v = {"ok": True, "up": "?", "load": None, "mem_used": None,
         "mem_avail": None, "disk": None, "failed": None,
         "upd": None, "reboot": None, "reboot_age_h": None,
         "reboot_pkgs": None, "last_update": None,
         "last_update_status": None}

    up_raw = _section(text, "UPTIME")
    v["up"] = _uptime_human(up_raw)
    lm = re.search(r"load averages?:\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)",
                   up_raw)
    if lm:
        v["load"] = float(lm.group(1))

    mem = _section(text, "MEM")
    fl = next((l for l in mem.splitlines() if l.startswith("Mem:")), "")
    if fl:
        # free -m: total used free shared buff/cache available (MiB)
        p = fl.split()
        if len(p) >= 7:
            total, used, avail = int(p[1]), int(p[2]), int(p[6])
            if total:
                v["mem_used"] = round(used / total * 100)
                v["mem_avail"] = round(avail / total * 100)
    elif "Pages free:" in mem:
        # macOS vm_stat: page counts x pagesize vs hw.memsize
        pages = {}
        for l in mem.splitlines():
            pm = re.match(r"Pages (\w[\w ]*?):\s+(\d+)\.", l)
            if pm:
                pages[pm.group(1).strip().lower()] = int(pm.group(2))
        mt = _section(text, "MEMTOTAL").strip()
        ps = _section(text, "PAGESIZE").strip()
        try:
            total_b = int(mt) if mt else 0
            psz = int(ps) if ps else 0
        except ValueError:
            total_b = psz = 0
        if total_b and psz:
            free_p = (pages.get("free", 0) + pages.get("inactive", 0)
                      + pages.get("speculative", 0) + pages.get("purgeable", 0))
            avail_b = free_p * psz
            v["mem_avail"] = round(avail_b / total_b * 100)
            v["mem_used"] = round(100 - avail_b / total_b * 100)

    disk = None
    for l in _section(text, "DF").splitlines():
        for tok in l.split():
            if tok.endswith("%"):
                try:
                    pct = int(tok.rstrip("%"))
                except ValueError:
                    continue
                disk = pct if disk is None else max(disk, pct)
    if disk is not None:
        v["disk"] = disk

    fm = re.search(r"@@FAILED@@\s*(\d+)", text)
    if fm:
        v["failed"] = int(fm.group(1))

    # @@OS@@ — 'key=value' tokens on one line; 'unsupported=1' on macOS.
    os_raw = _section(text, "OS")
    if os_raw and "unsupported" not in os_raw:
        um = re.search(r"upgradable=(\d+)", os_raw)
        if um:
            v["upd"] = int(um.group(1))
        rm = re.search(r"reboot=(\d)", os_raw)
        if rm:
            v["reboot"] = bool(int(rm.group(1)))
        am = re.search(r"reboot_age_h=(\d+)", os_raw)
        if am:
            v["reboot_age_h"] = int(am.group(1))
        pm = re.search(r"reboot_pkgs=(\d+)", os_raw)
        if pm:
            v["reboot_pkgs"] = int(pm.group(1))
        lu = re.search(r"last_update=(\S+)(?:\s+(ok|fail))?", os_raw)
        if lu:
            v["last_update"] = lu.group(1)
            if lu.group(2):
                v["last_update_status"] = lu.group(2)

    # @@SW@@ — `key=x.y.z` lines from the manifest remote_probe batch.
    sw_raw = _section(text, "SW")
    if sw_raw and sw_versions is not None:
        v["sw"] = sw_versions.parse_probe_lines(sw_raw)
    return v


_SW_CTX = None  # (latest_map, tools_dict) — resolved once per render


def _sw_context():
    """Latest versions + tool specs from the manifest, memoized."""
    global _SW_CTX
    if _SW_CTX is not None:
        return _SW_CTX
    if sw_versions is None:
        _SW_CTX = ({}, {})
        return _SW_CTX
    try:
        manifest = sw_versions.load_manifest(_SW_MANIFEST_PATH)
        latest = sw_versions.resolve_latest(manifest)
        _SW_CTX = (latest, manifest.get("tools") or {})
    except Exception:  # noqa: BLE001 — vitals must never crash on this
        _SW_CTX = ({}, {})
    return _SW_CTX


def _sw_behind(v: dict, latest_map: dict, tools: dict) -> list[str]:
    """Warn strings for installed<latest on non-report policy tools."""
    out = []
    for key, inst in sorted((v.get("sw") or {}).items()):
        spec = tools.get(key) or {}
        if spec.get("policy", "report") == "report":
            continue
        lat = (latest_map.get(key) or {}).get("latest")
        if lat and sw_versions is not None and sw_versions.semver_lt(inst, lat):
            out.append(f"sw {key} {inst}->{lat}")
    return out


def vital_level(v: dict, sw_ctx: tuple | None = None) -> tuple[str, list[str]]:
    """(level, reasons) — crit/warn/ok/down."""
    if not v.get("ok"):
        return "down", ["unreachable"]
    crit, warn = [], []
    d = v.get("disk")
    if d is not None:
        if d > DISK_CRIT:
            crit.append(f"disk {d}%")
        elif d > DISK_WARN:
            warn.append(f"disk {d}%")
    ma = v.get("mem_avail")
    if ma is not None:
        if ma < MEM_CRIT_AVAIL:
            crit.append(f"mem avail {ma}%")
        elif ma < MEM_WARN_AVAIL:
            warn.append(f"mem avail {ma}%")
    f = v.get("failed")
    if f:
        warn.append(f"{f} failed units")
    u = v.get("upd")
    if u is not None and u >= OS_UPGRADE_WARN:
        warn.append(f"{u} upgradable")
    if v.get("reboot"):
        warn.append("reboot required")
    if sw_ctx and v.get("sw"):
        sw_latest_map, sw_tools = sw_ctx
        behind = _sw_behind(v, sw_latest_map, sw_tools)
        v["sw_behind"] = len(behind)
        if len(behind) > 3:
            warn.append(f"{len(behind)} sw tools outdated")
        else:
            warn.extend(behind)
    if crit:
        return "crit", crit + warn
    if warn:
        return "warn", warn
    return "ok", []


def _probe_host(alias: str, sw_ctx: tuple | None = None) -> dict:
    """One fail-soft vitals probe; local read when alias is this host."""
    hk = alias.replace("-", "_")
    row = {"host": alias, "hk": hk}
    if hk == this_host():
        text, err = fetch(None, VITALS_CMD)
    else:
        try:
            r = ssh_run(alias, VITALS_CMD, opts=SSH_OPTS,
                        timeout=VITALS_TIMEOUT, text=True)
            text = (r.stdout or "") if r is not None and r.returncode == 0 else ""
            err = "" if text else (
                ((r.stderr or "").strip()[:120] if r is not None else "")
                or f"rc={getattr(r, 'returncode', '?')}")
        except Exception as e:  # noqa: BLE001
            text, err = "", f"{type(e).__name__}: {e}"
    if err or not text.strip():
        row.update({"ok": False, "err": err or "no output",
                    "level": "down", "reasons": ["unreachable"]})
        return row
    v = parse_vitals(text)
    v["ok"] = bool(v.get("disk") is not None or v.get("load") is not None
                   or v.get("mem_avail") is not None)
    level, reasons = vital_level(v, sw_ctx)
    row.update(v)
    row["level"], row["reasons"] = level, reasons
    return row


def collect_vitals() -> list[dict]:
    """Parallel fail-soft probe of every VITALS_HOSTS alias."""
    sw_ctx = _sw_context()
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=len(VITALS_HOSTS)) as ex:
        return list(ex.map(lambda a: _probe_host(a, sw_ctx), VITALS_HOSTS))


def record_vitals_snapshot(vitals: list[dict],
                           mddb: list[dict] | None = None) -> None:
    """Append one jsonl line (all reachable hosts + mddb store sizes)
    + prune to KEEP_DAYS."""
    live = {r["host"]: {"d": r.get("disk"), "m": r.get("mem_avail"),
                        "l": r.get("load"), "f": r.get("failed"),
                        "u": r.get("up"), "o": r.get("upd"),
                        "rb": 1 if r.get("reboot") else 0,
                        "s": r.get("sw_behind") or 0}
            for r in vitals if r.get("ok")}
    mddb_sz = {r["name"]: r["bytes"] for r in (mddb or [])
               if r.get("bytes")}
    if not live and not mddb_sz:
        return
    snap = {"at": datetime.now(ICT).isoformat(timespec="seconds"),
            "v": live}
    if mddb_sz:
        snap["m"] = mddb_sz
    try:
        VITALS_SNAP.parent.mkdir(parents=True, exist_ok=True)
        with VITALS_SNAP.open("a") as fh:
            fh.write(json.dumps(snap) + "\n")
        cutoff = datetime.now(ICT) - timedelta(days=VITALS_KEEP_DAYS)
        keep = []
        for line in VITALS_SNAP.read_text().splitlines():
            try:
                ts = datetime.fromisoformat(
                    json.loads(line).get("at", ""))
            except Exception:  # noqa: BLE001
                continue
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=ICT)
            if ts >= cutoff:
                keep.append(line)
        VITALS_SNAP.write_text("\n".join(keep) + ("\n" if keep else ""))
    except Exception:  # noqa: BLE001 - snapshot is best-effort
        pass


def disk_forecast() -> dict:
    """{alias: days_until_full} from snapshot history (linear disk%).
    Needs >=3 points spanning >=1d with positive slope."""
    out = {}
    try:
        lines = VITALS_SNAP.read_text().splitlines()
    except Exception:  # noqa: BLE001
        return out
    cutoff = datetime.now(ICT) - timedelta(days=FORECAST_DAYS)
    series: dict[str, list[tuple[float, float]]] = {}
    for line in lines:
        try:
            snap = json.loads(line)
            ts = datetime.fromisoformat(snap["at"])
        except Exception:  # noqa: BLE001
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=ICT)
        if ts < cutoff:
            continue
        t = ts.timestamp()
        for alias, m in (snap.get("v") or {}).items():
            d = (m or {}).get("d")
            if isinstance(d, (int, float)):
                series.setdefault(alias, []).append((t, float(d)))
    for alias, pts in series.items():
        pts.sort()
        if len(pts) < 3 or pts[-1][0] - pts[0][0] < 86400:
            continue
        n = len(pts)
        sx = sum(p[0] for p in pts) / n
        sy = sum(p[1] for p in pts) / n
        sxx = sum((p[0] - sx) ** 2 for p in pts)
        if not sxx:
            continue
        slope_day = sum((p[0] - sx) * (p[1] - sy) for p in pts) / sxx * 86400
        if slope_day <= 0.02:  # <0.02 pct/day -> effectively flat
            continue
        days = (100 - pts[-1][1]) / slope_day
        if 0 < days < 3650:
            out[alias] = round(days)
    return out


def collect_mddb() -> list[dict]:
    """Per-store mddb databaseSize (bytes) from each idc03 instance's
    /v1/stats. Parallel fail-soft — an unreachable/wedged instance
    yields err, never a crash (mddb-cms wedges are a known mode)."""
    def probe(item):
        name, port = item
        row = {"name": name}
        try:
            req = urllib.request.Request(f"{MDDB_BASE}:{port}/v1/stats")
            with urllib.request.urlopen(req, timeout=MDDB_TIMEOUT) as r:
                size = json.loads(r.read()).get("databaseSize")
            if not size:
                raise ValueError("no databaseSize in /v1/stats")
            row["bytes"] = int(size)
        except Exception as e:  # noqa: BLE001
            row["err"] = f"{type(e).__name__}: {e}"[:120]
        return row
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=len(MDDB_STORES)) as ex:
        return list(ex.map(probe, MDDB_STORES))


def mddb_growth() -> dict:
    """{store: {week_gib, week_pct}} — least-squares bytes/day over the
    snapshot 'm' map in fleet-vitals.jsonl, extrapolated to a week.
    Needs >=2 points spanning >=18h (two daily renders); below that the
    store renders size-only until history accumulates."""
    series: dict[str, list[tuple[float, float]]] = {}
    try:
        lines = VITALS_SNAP.read_text().splitlines()
    except Exception:  # noqa: BLE001
        return {}
    cutoff = datetime.now(ICT) - timedelta(days=FORECAST_DAYS)
    for line in lines:
        try:
            snap = json.loads(line)
            ts = datetime.fromisoformat(snap["at"])
        except Exception:  # noqa: BLE001
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=ICT)
        if ts < cutoff:
            continue
        t = ts.timestamp()
        for name, b in (snap.get("m") or {}).items():
            if isinstance(b, (int, float)) and b > 0:
                series.setdefault(name, []).append((t, float(b)))
    out = {}
    for name, pts in series.items():
        pts.sort()
        # Compaction discontinuity: mddb compact rewrites the db file
        # offline, so databaseSize drops ~80-95% in one step. A least-
        # squares slope across that boundary is meaningless (the
        # 2026-12-30 cms "+72G/wk" false alarm, OPS-3753). Treat a
        # >50% single-step drop as a new epoch and regress only the
        # post-compaction points; the epoch still needs its own
        # >=2 points / >=18h span below.
        epoch_start = 0
        for i in range(1, len(pts)):
            if pts[i][1] < pts[i - 1][1] * 0.5:
                epoch_start = i
        pts = pts[epoch_start:]
        if len(pts) < 2 or pts[-1][0] - pts[0][0] < 18 * 3600:
            continue
        n = len(pts)
        sx = sum(p[0] for p in pts) / n
        sy = sum(p[1] for p in pts) / n
        sxx = sum((p[0] - sx) ** 2 for p in pts)
        if not sxx:
            continue
        slope_day = sum((p[0] - sx) * (p[1] - sy) for p in pts) / sxx * 86400
        week_b = slope_day * 7
        latest = pts[-1][1]
        out[name] = {"week_gib": week_b / GIB,
                     "week_pct": week_b / latest * 100 if latest else None}
    return out


# ------------------------------------------------------------- backups

_BFW = None
_BFW_TRIED = False


def _backup_watch():
    """Import scripts/ops/backup-freshness-watch.py for its pure
    load_repos/evaluate — single-sourced verdict logic (the 30-min
    watcher and this digest must never disagree)."""
    global _BFW, _BFW_TRIED
    if _BFW_TRIED:
        return _BFW
    _BFW_TRIED = True
    try:
        spec = importlib.util.spec_from_file_location(
            "backup_freshness_watch",
            REPO / "scripts" / "ops" / "backup-freshness-watch.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _BFW = mod
    except Exception:  # noqa: BLE001 - degrade to err, never crash
        _BFW = None
    return _BFW


def _omen_backup_verdict() -> dict:
    """chaba-backup (tony-omen SYSTEM units) predates the heartbeat
    registry — its producer writes ~/var/chaba/backup-state.json
    instead of POSTing /backup-heartbeat. Surface it as a synthetic
    verdict so the digest covers the card's named job (fleet-status-
    data-quality item F). Returns {} when unreadable."""
    text, err = read_source(
        "tony_omen", "cat ~/var/chaba/backup-state.json 2>/dev/null")
    if err or not text.strip():
        return {}
    try:
        doc = json.loads(text)
        ts = datetime.fromisoformat(str(doc.get("timestamp") or ""))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=ICT)
    except Exception:  # noqa: BLE001
        return {}
    now = datetime.now().astimezone()
    age_h = max(0.0, (now - ts).total_seconds() / 3600.0)
    ok = str(doc.get("status") or "") == "success"
    reasons = []
    if not ok:
        reasons.append(f"reported-failure — last run status "
                       f"'{doc.get('status')}'")
    elif age_h > BACKUP_STALE_H:
        reasons.append(f"stale — last success {age_h:.1f}h ago > "
                       f"{BACKUP_STALE_H:g}h limit")
    return {"chaba-backup-omen": {
        "id": "chaba-backup-omen", "host": "tony-omen",
        "unit": "chaba-backup.service", "kind": "gdrive",
        "stale_after_h": BACKUP_STALE_H, "reasons": reasons,
        "age_h": round(age_h, 2),
        "beat_at": ts.timestamp(), "beat_ok": ok,
        "backup_id": str(doc.get("backup_id") or "")}}


def collect_backup():
    """Declared backup-repo freshness verdicts from board-api
    /backup-heartbeat, evaluated with backup-freshness-watch's own
    load_repos/evaluate (>stale_after_h is a finding — 26h daily),
    plus the omen chaba-backup state-file verdict."""
    bfw = _backup_watch()
    if bfw is None:
        return {"err": "backup-freshness-watch import failed"}
    try:
        repos, _excluded = bfw.load_repos(bfw.REPOS_YML)
    except Exception as e:  # noqa: BLE001
        return {"err": f"repos manifest: {e}"}
    if not repos:
        return {"err": "no enabled repos declared"}
    try:
        req = urllib.request.Request(
            f"{BACKUP_API}/backup-heartbeat",
            headers={"User-Agent": "fleet-status/1.0"})
        with urllib.request.urlopen(req, timeout=BACKUP_TIMEOUT) as r:
            payload = json.loads(r.read() or b"{}")
    except Exception as e:  # noqa: BLE001
        return {"err": f"board-api: {type(e).__name__}: {e}"[:120]}
    beats = (payload or {}).get("repos") or {}
    verdicts = bfw.evaluate(repos, beats,
                            datetime.now(timezone.utc).timestamp())
    verdicts.update(_omen_backup_verdict())
    bfw.apply_shed_verdicts(verdicts)  # OPS-3874 shed vs stale
    failing = {k: v for k, v in verdicts.items() if v["reasons"]}
    standby = {str(r["id"]) for r in repos if r.get("standby")}
    return {"repos": verdicts, "failing": failing, "standby": standby,
            "n": len(verdicts)}


# ------------------------------------------------------------- heartbeat

def _hb_read(hk: str):
    """(doc_dict, err) for one heartbeat store. A missing file is an
    empty doc, not an error — only transport/parse failure is err."""
    text, err = read_source(
        hk, f"if [ -f {HB_FILE} ]; then cat {HB_FILE}; else echo '{{}}'; fi")
    if err:
        return {}, err
    try:
        doc = json.loads(text.strip() or "{}")
        return (doc if isinstance(doc, dict) else {}), ""
    except Exception as e:  # noqa: BLE001
        return {}, f"bad json: {e}"


def _hb_write(hk: str, doc: dict) -> str:
    payload = json.dumps(doc)
    cmd = (f"mkdir -p ~/.local/state && cat > {HB_FILE}.new && "
           f"mv {HB_FILE}.new {HB_FILE}")
    if hk == this_host():
        text, err = "", ""
        try:
            Path(HB_FILE).expanduser().parent.mkdir(
                parents=True, exist_ok=True)
            Path(HB_FILE).expanduser().write_text(payload)
        except Exception as e:  # noqa: BLE001
            err = str(e)
        return err
    try:
        r = ssh_run(ssh_alias(hk), cmd, opts=SSH_OPTS,
                    input=payload, timeout=SSH_TIMEOUT, text=True)
        if r is None or r.returncode != 0:
            return ((r.stderr or "").strip()[:120]
                    if r is not None else "no result")
        return ""
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"


def update_heartbeat(vitals: list[dict],
                     write: bool = True) -> tuple[dict, list[str], int]:
    """Merge this host's pulse into the shared heartbeat doc and push to
    every reachable store. Returns (merged doc, per-store write errors,
    number of stores successfully read)."""
    merged: dict = {}
    store_errs = []
    n_read = 0
    for hk in HB_HOSTS:
        doc, err = _hb_read(hk)
        if not err:
            n_read += 1
        merged.update(doc)
    n_crit = sum(1 for r in vitals if r.get("level") == "crit")
    n_warn = sum(1 for r in vitals if r.get("level") == "warn")
    n_down = sum(1 for r in vitals if r.get("level") == "down")
    merged[this_host()] = {
        "at": datetime.now(ICT).isoformat(timespec="seconds"),
        "crit": n_crit, "warn": n_warn, "down": n_down,
        "v": {r["host"]: {"d": r.get("disk"), "m": r.get("mem_avail"),
                          "l": r.get("load")}
              for r in vitals if r.get("ok")}}
    store_errs = []
    if write:
        for hk in HB_HOSTS:
            err = _hb_write(hk, merged)
            if err:
                store_errs.append(f"{hk}: {err}")
    return merged, store_errs, n_read


def heartbeat_status(merged: dict, n_read: int) -> tuple[str, list[str]]:
    """Render heartbeat freshness for EXPECTED_PULSERS.
    Returns (summary_text, stale_writer_list)."""
    now = datetime.now(ICT)
    fresh, stale = [], []
    for w in EXPECTED_PULSERS:
        ent = merged.get(w)
        if not ent:
            continue  # never pulsed (pre-deploy) — absence is not death
        try:
            ts = datetime.fromisoformat(str(ent.get("at", "")))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=ICT)
            age_h = (now - ts.astimezone(ICT)).total_seconds() / 3600
        except Exception:  # noqa: BLE001
            age_h = None
        if age_h is None or age_h > PULSE_STALE_H:
            stale.append(w.replace("_", "-")
                         + (f" {age_h:.0f}h" if age_h is not None else " never"))
        else:
            fresh.append(f"{w.replace('_', '-')}")
    if n_read == 0:
        return "heartbeat stores unreachable (tony-dell, mn01)", []
    if not merged:
        return "no pulse data on any store", stale
    seen = len(fresh) + len(stale)
    if stale:
        return (f"STALE pulse: {', '.join(stale)} "
                f"(>{PULSE_STALE_H}h) — host may be down; "
                f"fresh: {', '.join(fresh) or 'none'}"), stale
    if not seen:
        return "no expected pulses yet (pre-deploy)", []
    return f"{len(fresh)}/{seen} pulsing fresh", stale


# --------------------------------------------------------------- render

def fmt_ts(raw: str) -> str:
    """'2026-12-07T11:23:05+07:00' / '2026-12-07 06:47' / '20261206T112310Z'
    -> '12-07 11:23' (ICT). '' when unparseable."""
    s = (raw or "").strip()
    if not s:
        return ""
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M",
                "%Y%m%dT%H%M%SZ"):
        try:
            dt = datetime.strptime(s[:25], fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ICT)
            return dt.astimezone(ICT).strftime("%m-%d %H:%M")
        except ValueError:
            continue
    return s[:16]


def age_h(ts_str: str) -> float | None:
    """Hours since an ISO/naive timestamp; None when unparseable."""
    s = (ts_str or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ICT)
    return (datetime.now(ICT) - dt.astimezone(ICT)).total_seconds() / 3600


def job_age_class(f: dict) -> str:
    """'chronic' | 'new' | 'aging' for one failing-job row.
    chronic = consec>=CHRONIC_CONSEC or first_seen older than
    CHRONIC_AGE_H; new = first_seen younger than NEW_AGE_H; aging is
    the remainder (incl. unparseable first_seen — no benefit of the
    doubt). Thresholds mirror job-health-sweep.py's pin trigger."""
    age = age_h(f.get("first_seen") or "")
    if f["consec"] >= CHRONIC_CONSEC or (
            age is not None and age > CHRONIC_AGE_H):
        return "chronic"
    if age is not None and age < NEW_AGE_H:
        return "new"
    return "aging"


def stale_mark(ts_str: str, kind: str) -> str:
    h = age_h(ts_str)
    if h is None:
        return ""
    return " (stale)" if h > STALE_H[kind] else ""


def render(jhs, drift, mcp, nest, vitals=None, forecast=None,
           hb=None, mddb=None, mddb_growth=None, backup=None,
           phone=None, ansible_gate=None) -> str:
    vitals = vitals or []
    forecast = forecast or {}
    hb = hb or {}
    mddb = mddb or []
    mddb_growth = mddb_growth or {}
    backup = backup or {}
    phone = phone or {}
    ansible_gate = ansible_gate or {}
    now = datetime.now(ICT).strftime("%Y-%m-%d %H:%M")
    lines = [f"## Fleet status — {now} +07", ""]

    # common-cause rollup: crit/down host vitals -> suspected cause for
    # that host's job failures (2026-12-18: 27 idc03 timeouts were one
    # disk-full host, not 27 job bugs).
    causes = {}
    for r in vitals:
        if r.get("level") in ("crit", "down"):
            why = "; ".join(r.get("reasons") or ["critical vital"])
            causes[r["hk"]] = f"host {why}"

    # ---- host-vitals (live probe)
    if vitals:
        n_crit = sum(1 for r in vitals if r.get("level") == "crit")
        n_warn = sum(1 for r in vitals if r.get("level") == "warn")
        n_down = sum(1 for r in vitals if r.get("level") == "down")
        bits = [f"{len(vitals)} probed"]
        if n_crit:
            bits.append(f"{n_crit} crit")
        if n_warn:
            bits.append(f"{n_warn} warn")
        if n_down:
            bits.append(f"{n_down} down")
        lines.append(f"- host-vitals: {', '.join(bits)}")
        rank = {"crit": 0, "down": 1, "warn": 2, "ok": 3}
        rows = sorted(vitals, key=lambda r: rank.get(r.get("level"), 4))
        lines.append("  | host | up | load | mem% | disk% | fail | upd | lvl |")
        lines.append("  |---|---|---|---|---|---|---|---|")
        for r in rows:
            if r.get("ok"):
                mem = (f"{r['mem_used']}" if r.get("mem_used") is not None
                       else "-")
                disk = (f"{r['disk']}%" if r.get("disk") is not None
                        else "-")
                fc = f"{r['failed']}" if r.get("failed") else "0"
                load = f"{r['load']:.1f}" if r.get("load") is not None else "-"
                lvl = r.get("level") or "?"
                if lvl != "ok":
                    lvl += " " + ",".join(
                        (r.get("reasons") or [""])[:1])[:18]
                if r["host"] in forecast:
                    disk += f"(~{forecast[r['host']]}d)"
                # OS-update cell: upgradable count, '+rb' when a reboot
                # is pending, '-' when unsupported/unknown (macOS).
                if r.get("upd") is not None:
                    upd = str(r["upd"]) + ("+rb" if r.get("reboot") else "")
                else:
                    upd = "-"
            else:
                mem = load = disk = upd = "-"
                fc = "-"
                lvl = "down"
            lines.append(f"  | {r['host']} | {r.get('up', '?')} | {load} "
                         f"| {mem} | {disk} | {fc} | {upd} | {lvl} |")

    # ---- chaba-phone vitals lane (card fleet-status-phone-vitals-lane)
    # One informational line — observability, not alerting (the idc03
    # phone-watchdog owns freeze recovery). Unreachable/stale is data.
    lines.extend(render_phone(phone))

    # ---- mddb store sizes (idc03; card fleet-vitals-mddb-collection-
    # growth). One line under host-vitals: 'mddb: cms 24G (+12G/wk!)
    # ops 8G mddb 8G' — size always, (+/-NG/wk) once >=2 daily
    # snapshots exist, '!' + a warn line when a store exceeds
    # MDDB_GROWTH_ABS_WEEK_GIB or MDDB_GROWTH_PCT_WEEK.
    if mddb:
        cells, trips = [], []
        for r in mddb:
            if r.get("err") or not r.get("bytes"):
                continue
            gib = r["bytes"] / GIB
            size = (f"{gib:.1f}G" if gib < 10 else f"{gib:.0f}G"
                    ).replace(".0G", "G")
            g = mddb_growth.get(r["name"]) or {}
            wg, wp = g.get("week_gib"), g.get("week_pct")
            if wg is None:
                cells.append((gib, f"{r['name']} {size}"))
                continue
            over = (wg > MDDB_GROWTH_ABS_WEEK_GIB
                    or (wp is not None
                        and wp > MDDB_GROWTH_PCT_WEEK))
            if over:
                pct = f" ({wp:.0f}%/wk)" if wp is not None else ""
                trips.append(f"{r['name']} +{wg:.1f}G/wk{pct}")
            ann = (f" ({wg:+.0f}G/wk{'!' if over else ''})"
                   if abs(wg) >= 0.5 else "")
            cells.append((gib, f"{r['name']} {size}{ann}"))
        if cells:
            cells.sort(key=lambda c: -c[0])
            lines.append("- mddb: " + " ".join(c[1] for c in cells))
        elif any(r.get("err") for r in mddb):
            lines.append("- mddb: unreachable "
                         f"({next(r['err'] for r in mddb if r.get('err'))})")
        for t in trips:
            lines.append(f"  ! mddb growth warn: {t} exceeds "
                         f"{MDDB_GROWTH_ABS_WEEK_GIB:.0f}G/wk / "
                         f"{MDDB_GROWTH_PCT_WEEK:.0f}%/wk")

    # ---- heartbeat (dead-man, stores on tony-dell + mn01 — not idc03)
    if hb.get("summary"):
        line = f"- heartbeat: {hb['summary']}"
        if hb.get("store_errs"):
            line += f" (write fail: {'; '.join(hb['store_errs'])[:80]})"
        lines.append(line)

    # ---- jobs (job-health-sweep) — worst-first individual failures
    live = [r for r in jhs if "failing" in r]
    dark = [r for r in jhs if "err" in r]
    n_fail = sum(len(r["failing"]) for r in live)
    if live:
        stamps = [fmt_ts((r["doc"] or {}).get("last_run", ""))
                  for r in live]
        stamps = [s for s in stamps if s]
        span = f"{min(stamps)}–{max(stamps)}" if stamps else "?"
        per_host = ", ".join(
            f"{r['host'].replace('_', '-')}:{len(r['failing'])}"
            + ("*" if r["host"] in causes else "")
            for r in live if r["failing"])
        head = (f"- jobs: {n_fail} failing"
                + (f" ({per_host})" if per_host else " — all green")
                + f" — swept {span}")
        lines.append(head)
        if causes:
            culprits = sorted(
                {r["host"] for r in live if r["host"] in causes})
            if culprits:
                bits = "; ".join(
                    f"{h.replace('_', '-')} {causes[h]}" for h in culprits)
                lines.append(f"  - suspected host cause: {bits} "
                             f"(* = failures may be collateral, not job bugs)")
        # age-classed groups (card fleet-jobs-chronic-failure-triage):
        # chronic (>7d or consec>=20) renders first and stands out —
        # job-health-sweep pins these as job-chronic-* cards. 'new' is
        # the <24h fresh-failure window; 'aging' is everything between
        # (incl. unparseable first_seen — no benefit of the doubt).
        groups = {"chronic": [], "new": [], "aging": []}
        for r in live:
            for f in r["failing"]:
                f["_age_h"] = age_h(f.get("first_seen") or "")
                groups[job_age_class(f)].append(f)
        for g in groups.values():
            g.sort(key=lambda f: (-f["consec"],
                                  f.get("first_seen") or "9999",
                                  f["id"]))

        def job_line(f: dict, mark: str = "-") -> str:
            reasons = ",".join(r.split(":", 1)[0] for r in f["reasons"])
            err = f["last_error"]
            if len(err) > 60:
                err = err[:57].rstrip() + "…"
            tail = f" '{err}'" if err else ""
            sus = (f" — suspected: {causes[f['host']]}"
                   if f["host"] in causes else "")
            age = f.get("_age_h")
            seen = ""
            if f.get("first_seen"):
                seen = f" since {f['first_seen'][:10]}"
                if age is not None:
                    seen += (f" ({age / 24:.0f}d)" if age >= 48
                             else f" ({age:.0f}h)")
            return (f"  {mark} {f['id']}@{f['host'].replace('_', '-')} "
                    f"[{reasons}] consec={f['consec']}{seen}{tail}{sus}")

        ch, nw, ag = groups["chronic"], groups["new"], groups["aging"]
        if ch:
            lines.append(f"  !! chronic ({len(ch)}) — pinned "
                         f"job-chronic-<job>-<host> cards:")
            for f in ch[:MAX_CHRONIC_LINES]:
                lines.append(job_line(f, mark="!!"))
            if len(ch) > MAX_CHRONIC_LINES:
                lines.append(f"    …+{len(ch) - MAX_CHRONIC_LINES} "
                             f"more chronic")
        if nw:
            lines.append(f"  new (<{NEW_AGE_H}h) ({len(nw)}):")
            for f in nw[:MAX_NEW_LINES]:
                lines.append(job_line(f))
            if len(nw) > MAX_NEW_LINES:
                lines.append(f"    …+{len(nw) - MAX_NEW_LINES} more new")
        if ag:
            lines.append(f"  aging ({NEW_AGE_H}h-{CHRONIC_AGE_H // 24}d "
                         f"or age n/a) ({len(ag)}), worst-first:")
            for f in ag[:MAX_AGING_LINES]:
                lines.append(job_line(f))
            if len(ag) > MAX_AGING_LINES:
                lines.append(f"    …+{len(ag) - MAX_AGING_LINES} more "
                             f"aging")
        lines.append("  (per-host detail: cards job-auto-health-<host>)")
    else:
        lines.append("- jobs: no sweep data")
    for r in dark:
        sus = (f" — suspected: {causes[r['host']]}"
               if r["host"] in causes else "")
        lines.append(f"  - jhs {r['host']}: unreachable "
                     f"({r['err'] or 'no data'}){sus}")

    # ---- ansible-gate trend (OPS-3150): A1 queued offenders / A2
    # backlog debt from board-invariants' gate-history.jsonl on idc03 —
    # regression visibility without running the scan by hand.
    if ansible_gate.get("err"):
        lines.append(f"- ansible-gate: no history "
                     f"({ansible_gate['err']})")
    else:
        agl = ansible_gate_line(ansible_gate)
        if agl:
            lines.append(agl + " — board-invariants@idc03")

    # ---- backups (board-api /backup-heartbeat freshness — card
    # fleet-status-data-quality item F). Verdicts come from
    # backup-freshness-watch's own evaluate(): last success older than
    # stale_after_h (26h daily / 190h weekly) is a finding, already
    # carded on backup-auto-freshness; the digest just surfaces it.
    if backup.get("err"):
        lines.append(f"- backups: unreachable ({backup['err']})")
    elif backup.get("repos"):
        verdicts = backup["repos"]
        failing = backup["failing"]
        standby = backup.get("standby") or set()
        green = [v for k, v in verdicts.items()
                 if k not in failing and k not in standby
                 and not v.get("shed")]
        worst = max(green, key=lambda v: v.get("age_h") or 0,
                    default=None)
        n_fail = len(failing)
        n_shed = sum(1 for v in verdicts.values() if v.get("shed"))
        head = (f"- backups: {len(verdicts) - n_fail - n_shed}/"
                f"{len(verdicts)} fresh")
        if worst is not None and worst.get("age_h") is not None:
            head += (f" — oldest last-success {worst['age_h']:.0f}h ago "
                     f"({worst['id']})")
        if n_fail:
            head += (f", {n_fail} need attention "
                     "— card backup-auto-freshness")
        if n_shed:
            head += f", {n_shed} shed-deferred (OPS-3874)"
        lines.append(head)
        ordered = sorted(
            failing,
            key=lambda k: (-(failing[k].get("age_h") or 0), k))
        for k in ordered[:MAX_BACKUP_LINES]:
            v = failing[k]
            reasons = "; ".join(v["reasons"])
            if len(reasons) > 90:
                reasons = reasons[:87].rstrip() + "…"
            age = v.get("age_h")
            age_s = f", beat {age:.1f}h ago" if age is not None else ""
            snap = v.get("snapshot_age_h")
            snap_s = (f", artifact {snap:.1f}h"
                      if snap is not None else "")
            lines.append(f"  - {v['id']} ({v.get('kind', '?')}"
                         f"@{v.get('host', '?')}): {reasons}"
                         f"{age_s}{snap_s}")
        if n_fail > MAX_BACKUP_LINES:
            lines.append(f"    …+{n_fail - MAX_BACKUP_LINES} more")

    # ---- config-drift-audit
    if "err" in drift:
        lines.append(f"- drift-audit: unreachable ({drift['err']})")
    else:
        doc = drift["doc"] or {}
        ts = fmt_ts(str(doc.get("last_run", "")))
        bad = drift["bad"]
        if not bad:
            lines.append(f"- drift-audit: clean ({ts})"
                         + stale_mark(str(doc.get("last_run", "")), "drift"))
        else:
            lines.append(f"- drift-audit: {len(bad)} drifted/error "
                         f"({ts}) — card config-drift-audit")
            for v in bad[:MAX_DRIFT_LINES]:
                det = str(v.get("detail") or "")[:70]
                lines.append(f"  - {v.get('playbook')}@{v.get('host')} "
                             f"{v.get('status')}: {det}")
            if len(bad) > MAX_DRIFT_LINES:
                lines.append(f"  - …+{len(bad) - MAX_DRIFT_LINES} more")
            if drift.get("unreachable"):
                lines.append(f"  ({drift['unreachable']} audit(s) "
                             f"unreachable — portable hosts asleep?)")

    # ---- mcp-fleet
    if "err" in mcp:
        lines.append(f"- mcp-fleet: unreachable ({mcp['err']})")
    else:
        meta = mcp["meta"] or {}
        extra = meta.get("extra") or {}
        ts = fmt_ts(str(meta.get("generated_at", "")))
        status = meta.get("status") or "?"
        tri = extra.get("triage_counts") or {}
        open_n = int(tri.get("open") or 0)
        lanes = extra.get("lanes") or {}
        lane_bits = ", ".join(
            f"{k} {v.get('coverage_pct')}%"
            for k, v in lanes.items()
            if isinstance(v, dict) and v.get("coverage_pct") is not None)
        head = (f"- mcp-fleet: {status} — {open_n} open finding(s)"
                + (f"; lanes {lane_bits}" if lane_bits else "")
                + f" ({ts})"
                + stale_mark(str(meta.get("generated_at", "")), "mcp-fleet"))
        lines.append(head)
        shown = 0
        for fl in mcp.get("findings") or []:
            if "**open**" not in fl and "**carded**" not in fl:
                continue  # suppressed/info-only findings stay out of L0
            lines.append("  " + (fl if len(fl) <= 110
                                 else fl[:107].rstrip() + "…"))
            shown += 1
            if shown >= MAX_FINDING_LINES:
                break
        if not shown and open_n:
            lines.append(f"  ({open_n} open — see "
                         f"reports/mcp-fleet/MCP-FLEET-REPORT.md)")

    # ---- nesttools-audit (weekly, tony-dell controller)
    if "err" in nest:
        lines.append(f"- nesttools-audit: unreachable ({nest['err']})")
    elif nest.get("missing"):
        lines.append("- nesttools-audit: no summary yet (weekly Sun 06:00 "
                     "on tony_dell)")
    else:
        doc = nest.get("doc") or {}
        ts = fmt_ts(str(doc.get("run_ts", "")))
        un = doc.get("unreachable_hosts") or []
        er = doc.get("error_hosts") or []
        probed = len(doc.get("probed") or [])
        if un or er:
            lines.append(f"- nesttools-audit: {ts} — {probed} probed, "
                         f"unreachable={','.join(un) or '-'}, "
                         f"errors={','.join(er) or '-'}")
        else:
            lines.append(f"- nesttools-audit: {ts} — {probed} probed, "
                         "all reachable")

    text = "\n".join(lines).rstrip() + "\n"
    if len(text) > MAX_CHARS:
        text = text[: MAX_CHARS - 60].rstrip() \
            + "\n…(truncated — full detail in source cards/reports)\n"
    return text


def vitals_only() -> int:
    """--vitals-only lane (card fleet-dock-vitals-fresher-than-daily):
    probe host vitals + append the snapshot, nothing else. The fleet
    dock's /fleet-vitals tails this jsonl and the daily render can't
    keep it decision-grade, so chaba-fleet-vitals runs this every ~30min
    on idc03. Deliberately NO heartbeat pulse — update_heartbeat's
    per-writer stamp is the dead-renderer detector, and a fresh pulse
    from a lane that skips the render would mask a dead daily run.
    Exit 1 only when zero hosts answered (same blind-producer rule as
    the full render)."""
    vitals = collect_vitals()
    mddb = collect_mddb()
    record_vitals_snapshot(vitals, mddb=mddb)
    ok = sum(1 for r in vitals if r.get("ok"))
    print(f"fleet-status: vitals-only snapshot — {ok}/{len(vitals)} "
          f"hosts reachable")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--check", action="store_true",
                    help="print snapshot, write nothing")
    ap.add_argument("--vitals-only", action="store_true",
                    help="probe host vitals + append fleet-vitals.jsonl "
                         "only — no render, no heartbeat, no other "
                         "collectors (chaba-fleet-vitals lane)")
    args = ap.parse_args()
    if args.vitals_only:
        return vitals_only()

    jhs = collect_jhs()
    drift = collect_drift()
    mcp = collect_mcp()
    nest = collect_nest()
    backup = collect_backup()
    vitals = collect_vitals()
    mddb = collect_mddb()
    phone = collect_phone()
    forecast = disk_forecast()
    mddb_g = mddb_growth()
    ansible_gate = collect_ansible_gate()
    hb_merged, hb_errs, hb_nread = update_heartbeat(
        vitals, write=not args.check)
    hb_summary, hb_stale = heartbeat_status(hb_merged, hb_nread)
    if not args.check:
        record_vitals_snapshot(vitals, mddb=mddb)

    # "got" = at least one source group returned real payload data;
    # zero means the producer itself is blind (exit 1 -> job-health-sweep).
    got = (sum(1 for r in jhs if "failing" in r)
           + (0 if "err" in drift else 1)
           + (0 if "err" in mcp else 1)
           + (1 if isinstance(nest, dict) and "doc" in nest else 0)
           + (1 if backup.get("repos") else 0)
           + sum(1 for r in vitals if r.get("ok"))
           + (1 if any(r.get("bytes") for r in mddb) else 0)
           + (1 if phone.get("tel") or phone.get("app") else 0))
    text = render(jhs, drift, mcp, nest, vitals=vitals,
                  forecast=forecast,
                  hb={"summary": hb_summary, "stale": hb_stale,
                      "store_errs": hb_errs},
                  mddb=mddb, mddb_growth=mddb_g, backup=backup,
                  phone=phone, ansible_gate=ansible_gate)

    if args.check:
        sys.stdout.write(text)
    else:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        print(f"fleet-status: wrote {args.out} ({len(text)} chars, "
              f"{got} source groups)")
    return 0 if got else 1


if __name__ == "__main__":
    sys.exit(main())
