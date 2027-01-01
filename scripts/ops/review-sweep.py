#!/usr/bin/env python3
"""review-sweep — re-verify mechanical review-column cards, close proven ones.

The verify-closeout pipeline (OPS-1893) only covers dispatch cards carrying a
structured verify: block. Alert/digest cards sit in review forever because
nothing re-checks whether their condition still holds. This job is the
missing adjudication layer for the mechanical subset — it re-runs each
card class's own probe and closes with a [verify] evidence comm when the
condition is gone, or posts a still-failing summary when the verdict set
changed (no daily nagging).

Card classes (matched on id prefix; column must be 'review'):

  disk-auto-<host>-<mount>     df -Pk probe (local on this host, ssh
                               BatchMode elsewhere); clear = used% <
                               REVIEW_SWEEP_CLEAR_PCT AND avail >
                               REVIEW_SWEEP_MIN_FREE_GIB.
  timer-alert-<host>-<unit>    systemctl --user on the host: timer
                               is-active AND service Result=success ->
                               clear; still failing -> annotate.
                               timer-alert-collector / -host-* /
                               non-fleet ids have no probe -> skipped.
  job-auto-health-<host>       reads the host's own
                               ~/.local/state/job-health-sweep.json
                               (refreshed hourly by the per-host sweep);
                               clear = 0 failing entries and last_run
                               fresher than REVIEW_SWEEP_JHS_MAX_AGE_H.
  backup-auto-freshness        re-runs backup-freshness-watch's own
                               evaluate()+drift_verdicts() against
                               GET /backup-heartbeat; clear = 0 findings.
  runner-auto-<host>           re-runs runner-fleet-health's probe()+
                               judge() for that host; clear = 0
                               bootstrap violations. runner-auto-queue
                               and non-fleet hosts -> skipped.

Close = board-api do=close (column done) preceded by a [verify] comm
naming the probe and the values seen. Anything unparsable or without a
clear probe -> skipped, counted. spec-gap/dispatch/feature cards are
never touched — they belong to merge-sweep/verify-closeout.

Auto-stop TTL: a card that stays 'bad' longer than its TTL stops being
re-verified — one expiry comm is posted, the card stays in review for
humans, and the sweep goes quiet until the failure signature (sig)
changes, which resets the TTL. bad_since survives 'unreachable' runs so
probe flapping can't extend the fuse. TTL = card field `auto_ttl_days`
(int, per-card override) else REVIEW_SWEEP_BAD_TTL_DAYS (default 7).

State: ~/.local/state/review-sweep.json  {card_id: {verdict, sig, at,
       bad_since, expired, ...}}
Env:   BOARD_API (default http://127.0.0.1:8787), REVIEW_SWEEP_DRY_RUN=1,
       REVIEW_SWEEP_CLEAR_PCT, REVIEW_SWEEP_MIN_FREE_GIB,
       REVIEW_SWEEP_JHS_MAX_AGE_H (default 3),
       REVIEW_SWEEP_BAD_TTL_DAYS (default 7),
       REVIEW_SWEEP_CARD_GLOB (override; default = the class globs below)

Runs from the exec checkout on idc03 (review-sweep.timer, daily 12:00) so
card files reflect the served tree after kanban-commit/repo-sync.
"""
from __future__ import annotations

import glob
import hashlib
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
STATE = Path(os.environ.get(
    "REVIEW_SWEEP_STATE",
    str(Path.home() / ".local" / "state" / "review-sweep.json")))
DRY = os.environ.get("REVIEW_SWEEP_DRY_RUN") == "1"
CLEAR_PCT = float(os.environ.get("REVIEW_SWEEP_CLEAR_PCT", "85"))
MIN_FREE_GIB = float(os.environ.get("REVIEW_SWEEP_MIN_FREE_GIB", "15"))
JHS_MAX_AGE_H = float(os.environ.get("REVIEW_SWEEP_JHS_MAX_AGE_H", "3"))
BAD_TTL_DAYS = float(os.environ.get("REVIEW_SWEEP_BAD_TTL_DAYS", "7"))
SSH_TIMEOUT = "5"
CARDS_DIR = REPO / "docs/ssot/kanban/cards"
DEFAULT_GLOBS = [
    "disk-auto-*.yml",
    "timer-alert-*.yml",
    "job-auto-health-*.yml",
    "backup-auto-freshness*.yml",
    "runner-auto-*.yml",
]
# The job runs on idc03 — probe locally only when the card's host IS this
# machine (runtime hostname), via ssh everywhere else. A static allowlist
# would let a dry-run from another host mistake the controller's disk for
# the card host's (false-clear risk).
LOCAL_NAMES = {socket.gethostname().split(".")[0]}
# timer-alert-<host>-<unit>: host names contain dashes, so the host/timer
# split needs the known fleet set (longest prefix wins). Mirrors the
# dispatch fleet; unknown prefixes stay skipped.
KNOWN_HOSTS = sorted(
    {"tony-dell", "tony-omen", "tony-macbook", "idc02", "idc03",
     "mn01", "con01", "kk-mac"},  # idc01 retired 2026-11-14
    key=len, reverse=True)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def api_post(path: str, payload: dict):
    req = urllib.request.Request(
        f"{API}{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(state: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True))


def card_paths() -> list[str]:
    pat = os.environ.get("REVIEW_SWEEP_CARD_GLOB")
    if pat:
        return sorted(glob.glob(pat))
    out = []
    for g in DEFAULT_GLOBS:
        out.extend(glob.glob(str(CARDS_DIR / g)))
    return sorted(set(out))


def parse_disk_card(cid: str, card: dict):
    """-> (host, mount) or None. Mount comes from the brief's parens
    '(<mount>)'; host is the id middle with the mount slug stripped."""
    text = " ".join(str(card.get(k) or "")
                    for k in ("title", "brief"))
    m = re.search(r"\((/[^)]*)\)", text)
    if not m:
        return None
    mount = m.group(1)
    slug = "root" if mount == "/" else mount.strip("/").replace("/", "-")
    prefix = "disk-auto-"
    suffix = f"-{slug}"
    if not (cid.startswith(prefix) and cid.endswith(suffix)):
        return None
    host = cid[len(prefix):-len(suffix)]
    return host, mount


def probe_df(host: str, mount: str):
    """-> (used_pct:int, avail_gib:float) or None on failure."""
    if host in LOCAL_NAMES:
        cmd = ["df", "-Pk", mount]
    else:
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={SSH_TIMEOUT}",
               host, f"df -Pk {mount}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if r.returncode != 0 or len(r.stdout.splitlines()) < 2:
        return None
    parts = r.stdout.splitlines()[1].split()
    # df -Pk cols: Filesystem 1024-blocks Used Available Capacity Mounted
    try:
        used_pct = int(parts[4].rstrip("%"))
        avail_gib = round(int(parts[3]) / 1048576, 1)
    except (IndexError, ValueError):
        return None
    return used_pct, avail_gib


def verdict(used_pct: int, avail_gib: float) -> str:
    return "clear" if (used_pct < CLEAR_PCT
                       and avail_gib > MIN_FREE_GIB) else "bad"


# ------------------------------------------------------------- ssh helper

def ssh_out(host: str, remote: str, timeout: int = 30):
    """-> stdout str, or None on ssh/transport failure. Local host runs
    the command through the local shell."""
    if host in LOCAL_NAMES:
        cmd = ["sh", "-c", remote]
    else:
        cmd = ["ssh", "-o", "BatchMode=yes",
               "-o", f"ConnectTimeout={SSH_TIMEOUT}", host, remote]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    return r.stdout


# ---------------------------------------------------------- timer-alert

def parse_timer_alert(cid: str):
    """-> (host, unit) or None. Host names contain dashes — match the
    longest known-host prefix; collector/host-*/misc ids return None."""
    for host in KNOWN_HOSTS:
        prefix = f"timer-alert-{host}-"
        if cid.startswith(prefix):
            name = cid[len(prefix):]
            if name and re.fullmatch(r"[a-z0-9_.@-]+", name):
                return host, name
    return None


def probe_timer(host: str, name: str):
    """-> (verdict, detail). clear = timer active + last service result
    success + timer enabled; bad = still failing; unreachable = probe
    failed."""
    out = ssh_out(
        host,
        f"echo \"R=$(systemctl --user show {name}.service "
        f"-p Result --value 2>/dev/null)\"; "
        f"echo \"A=$(systemctl --user is-active {name}.timer "
        f"2>/dev/null)\"; "
        f"echo \"E=$(systemctl --user is-enabled {name}.timer "
        f"2>/dev/null)\"",
        timeout=30)
    if out is None:
        return "unreachable", f"ssh probe failed on {host}"
    fields = {}
    for line in out.splitlines():
        line = line.strip()
        if len(line) > 2 and line[1] == "=":
            fields[line[0]] = line[2:].strip()
    if not {"R", "A", "E"} <= set(fields):
        return "unreachable", \
            f"unparsable systemctl output: {out[:120]!r}"
    result, active, enabled = fields["R"], fields["A"], fields["E"]
    detail = (f"{name}.service Result={result}, "
              f"{name}.timer active={active} enabled={enabled}")
    if active == "active" and enabled not in ("disabled", "masked") \
            and result == "success":
        return "clear", detail
    return "bad", detail


# --------------------------------------------------------- job-auto-health

def parse_job_health(cid: str):
    prefix = "job-auto-health-"
    if not cid.startswith(prefix):
        return None
    host = cid[len(prefix):]
    return host or None


def probe_job_health(host: str):
    """Read the host's job-health-sweep state file (the sweep refreshes
    it hourly). -> (verdict, detail, failing_keys)."""
    remote = "cat ~/.local/state/job-health-sweep.json"
    out = ssh_out(host, remote, timeout=20)
    if out is None:
        return "unreachable", f"cannot read job-health-sweep state on {host}", []
    try:
        st = json.loads(out)
    except Exception:
        return "unreachable", f"unparsable sweep state on {host}", []
    last_run = str(st.get("last_run") or "")
    try:
        age_h = (time.time() - datetime.fromisoformat(
            last_run).timestamp()) / 3600.0
    except Exception:
        age_h = None
    if age_h is None or age_h > JHS_MAX_AGE_H:
        return ("unreachable",
                f"sweep state on {host} stale/missing "
                f"(last_run={last_run or '?'})", [])
    jobs = st.get("jobs") or {}
    failing = sorted(k for k, v in jobs.items()
                     if isinstance(v, dict) and v.get("state") == "failing")
    detail = (f"job-health-sweep @{host} last_run={last_run} "
              f"{len(jobs)} job(s), {len(failing)} failing")
    if failing:
        detail += ": " + ", ".join(failing[:10])
    return ("bad" if failing else "clear"), detail, failing


# ------------------------------------------------------- backup-auto-*

_BFW = None


def _bfw_module():
    """Import backup-freshness-watch.py once (dash in filename)."""
    global _BFW
    if _BFW is None:
        path = REPO / "scripts" / "ops" / "backup-freshness-watch.py"
        spec = importlib.util.spec_from_file_location(
            "backup_freshness_watch", path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["backup_freshness_watch"] = mod
        spec.loader.exec_module(mod)
        mod.BOARD_API = API  # same board-api review-sweep closes through
        _BFW = mod
    return _BFW


def probe_backup():
    """-> (verdict, detail). Re-runs the watch's own evaluate()+drift
    pass against live /backup-heartbeat."""
    try:
        bfw = _bfw_module()
        repos, excluded = bfw.load_repos(bfw.REPOS_YML)
        st, payload, err = bfw.api_get("/backup-heartbeat")
        if st != 200 or not isinstance(payload, dict):
            return "unreachable", \
                f"/backup-heartbeat http {st}: {err or payload}"
        beats = payload.get("repos") or {}
        verdicts = bfw.evaluate(repos, beats, time.time())
        verdicts.update(bfw.drift_verdicts(
            repos, beats, bfw.JOBS_YML, excluded))
        bfw.apply_shed_verdicts(verdicts)  # OPS-3874 shed vs stale
    except Exception as e:
        return "unreachable", f"probe error: {type(e).__name__}: {e}"
    failing = {k: v for k, v in verdicts.items() if v["reasons"]}
    detail = (f"backup-heartbeat: {len(verdicts)} repo(s) checked, "
              f"{len(failing)} failing")
    if failing:
        detail += " — " + "; ".join(
            f"{k}: {v['reasons'][0][:80]}"
            for k, v in sorted(failing.items())[:8])
    return ("bad" if failing else "clear"), detail


# ------------------------------------------------------------- runner-auto

_RF = None
_RF_FLEET = None


def _rf_module():
    """Import runner-fleet-health.py once (dash in filename)."""
    global _RF
    if _RF is None:
        path = REPO / "scripts" / "board" / "runner-fleet-health.py"
        spec = importlib.util.spec_from_file_location(
            "runner_fleet_health", path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["runner_fleet_health"] = mod
        spec.loader.exec_module(mod)
        _RF = mod
    return _RF


def probe_runner(host: str):
    """-> (verdict, detail). Re-runs the fleet audit's probe()+judge()
    for this one host."""
    global _RF_FLEET
    try:
        rfh = _rf_module()
        if _RF_FLEET is None:
            _RF_FLEET = set(rfh.fleet())
    except Exception as e:
        return "unreachable", f"runner-fleet-health import failed: {e}"
    if host not in _RF_FLEET:
        return None, ""  # not a dispatch host (e.g. runner-auto-queue)
    try:
        d = rfh.probe(host)
        if d is None or d.get("_error"):
            err = (d or {}).get("_error") or "no probe output"
            return "unreachable", f"bootstrap probe failed: {err}"
        refsha = {k: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
                  if p.exists() else None
                  for k, p in rfh.REFS.items()}
        violations, _notes = rfh.judge(host, d, refsha)
    except Exception as e:
        return "unreachable", f"probe error: {type(e).__name__}: {e}"
    if not violations:
        return "clear", f"runner bootstrap checks pass on {host}"
    detail = f"{len(violations)} bootstrap violation(s) on {host}: " + \
        "; ".join(f"{k}: {det[:80]}" for k, det in violations[:5])
    return "bad", detail


# ------------------------------------------------------------------ main

def comment(card_id: str, text: str):
    # board-api ACTORS = {devin, ada, chaba, tony} — 'review-sweep' is not a
    # valid from; the sweep prefix in the text carries attribution.
    if DRY:
        print(f"  [dry] comment {card_id}: {text[:90]}")
        return
    try:
        api_post("/comment", {"id": card_id, "from": "chaba",
                              "text": text})
    except Exception as e:
        print(f"  comment failed {card_id}: {e}", file=sys.stderr)


def close_card(card_id: str) -> bool:
    if DRY:
        print(f"  [dry] close {card_id} -> done")
        return True
    try:
        api_post("/action", {"id": card_id, "from": "chaba",
                             "do": "close", "column": "done"})
        return True
    except Exception as e:
        print(f"  close failed {card_id}: {e}", file=sys.stderr)
        return False


def card_ttl_days(card: dict) -> float:
    """Per-card override `auto_ttl_days:` (int/float days); else env
    default. Non-positive/missing -> default."""
    try:
        v = float(card.get("auto_ttl_days"))
        return v if v > 0 else BAD_TTL_DAYS
    except (TypeError, ValueError):
        return BAD_TTL_DAYS


def _age_days(iso: str):
    try:
        return (datetime.now(timezone.utc)
                - datetime.fromisoformat(str(iso))).total_seconds() / 86400
    except Exception:
        return None


def evaluate_card(cid: str, card: dict):
    """-> (klass, verdict, detail, sig) or (None, ...) when no probe."""
    if cid.startswith("disk-auto-"):
        parsed = parse_disk_card(cid, card)
        if not parsed:
            return None, "", "", ""
        host, mount = parsed
        probe = probe_df(host, mount)
        if probe is None:
            return "disk", "unreachable", f"df probe failed on {host}:{mount}", ""
        used_pct, avail_gib = probe
        v = verdict(used_pct, avail_gib)
        return "disk", v, f"{mount} {used_pct}% used, {avail_gib}GiB free", \
            f"{used_pct}/{avail_gib}"
    if cid.startswith("timer-alert-"):
        parsed = parse_timer_alert(cid)
        if not parsed:
            return None, "", "", ""
        host, name = parsed
        v, detail = probe_timer(host, name)
        return "timer-alert", v, detail, detail
    if cid.startswith("job-auto-health-"):
        host = parse_job_health(cid)
        if not host:
            return None, "", "", ""
        v, detail, failing = probe_job_health(host)
        return "job-auto-health", v, detail, ",".join(failing)
    if cid.startswith("backup-auto-freshness"):
        v, detail = probe_backup()
        return "backup-auto-freshness", v, detail, detail
    if cid.startswith("runner-auto-"):
        host = cid[len("runner-auto-"):]
        v, detail = probe_runner(host)
        if v is None:
            return None, "", "", ""
        return "runner-auto", v, detail, detail
    return None, "", "", ""


def main() -> int:
    state = load_state()
    results = {"scanned": 0, "clear_closed": 0, "annotated": 0,
               "bad": 0, "unreachable": 0, "skipped": 0, "expired": 0,
               "by_class": {}}
    changed = False

    for path in card_paths():
        try:
            card = yaml.safe_load(open(path))
        except Exception:
            results["skipped"] += 1
            continue
        if not isinstance(card, dict) or card.get("column") != "review":
            continue
        cid = card.get("id") or Path(path).stem
        results["scanned"] += 1

        klass, v, detail, sig = evaluate_card(cid, card)
        if klass is None:
            results["skipped"] += 1
            continue
        bc = results["by_class"].setdefault(
            klass, {"clear_closed": 0, "annotated": 0, "bad": 0,
                    "unreachable": 0, "skipped": 0, "expired": 0})

        prev = state.get(cid, {})
        now_iso = _now()
        entry = {"verdict": v, "sig": sig, "klass": klass, "at": now_iso}
        # TTL bookkeeping: bad_since = first continuous 'bad' (survives
        # 'unreachable' so probe flapping can't extend the fuse);
        # expired latches silently until the failure sig changes.
        for k in ("bad_since", "expired"):
            if prev.get(k):
                entry[k] = prev[k]
        if v == "unreachable" and prev.get("sig"):
            entry["sig"] = prev["sig"]  # keep last-known failure sig
        if v == "bad":
            if entry.get("expired") and prev.get("sig") != sig:
                # new failure signature -> fresh fuse
                entry.pop("expired", None)
                entry["bad_since"] = now_iso
            if not entry.get("bad_since"):
                entry["bad_since"] = now_iso
        elif v == "clear":
            entry.pop("bad_since", None)
            entry.pop("expired", None)
        state[cid] = entry
        changed = True

        if v == "clear":
            # [verify] evidence comm first — it must name the probe and
            # the values even if the close call races.
            comment(cid, f"[verify] review-sweep({klass}): {detail} — "
                         f"condition cleared; closing.")
            if close_card(cid):
                results["clear_closed"] += 1
                bc["clear_closed"] += 1
            else:
                results["bad"] += 1
                bc["bad"] += 1
        elif v == "bad":
            results["bad"] += 1
            bc["bad"] += 1
            if entry.get("expired"):
                results["expired"] += 1
                bc["expired"] += 1
            else:
                ttl = card_ttl_days(card)
                age = _age_days(entry.get("bad_since") or now_iso)
                if age is not None and age >= ttl:
                    comment(cid, f"review-sweep({klass}): still failing — "
                                 f"{detail}. Auto-stop TTL {ttl:g}d reached "
                                 f"(bad since "
                                 f"{str(entry.get('bad_since'))[:10]}) — "
                                 "sweep stops re-verifying; card stays in "
                                 "review for humans. Fresh TTL if the "
                                 "failure signature changes.")
                    entry["expired"] = True
                    results["expired"] += 1
                    bc["expired"] += 1
                elif prev.get("verdict") != "bad" \
                        or prev.get("sig") != sig:
                    comment(cid, f"review-sweep({klass}): still failing — "
                                 f"{detail}. Card stays in review.")
                    results["annotated"] += 1
                    bc["annotated"] += 1
        else:  # unreachable
            results["unreachable"] += 1
            bc["unreachable"] += 1
            if prev.get("verdict") != "unreachable":
                comment(cid, f"review-sweep({klass}): cannot probe "
                             f"({detail}) — leaving in review.")
                results["annotated"] += 1
                bc["annotated"] += 1

    if changed and not DRY:
        save_state(state)
    print("review-sweep:", json.dumps(results, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
