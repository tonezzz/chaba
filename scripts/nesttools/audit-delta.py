#!/usr/bin/env python3
"""audit-delta.py — nesttools-audit run delta -> deduped board-api findings.

Consumer for the weekly nesttools-efficiency-audit job (card
nesttools-audit-findings-consumer, AUD-2009). Loads the two newest
reports/ansible-benchmark/nesttools-audit/<ts>/ runs — per-host <host>.yml
snapshots plus summary.yml — and emits ONE deduped board-api /inbox note
only when the finding set changes. Same signature-state pattern as
scripts/nesttools/parity-delta.py and podman-census-audit.py.

Run layout: <ts> = %Y%m%dT%H%M%SZ (UTC). A run dir is eligible when it
holds at least one parseable <host>.yml — the per-host files are the
primary evidence; summary.yml is a convenience rollup parsed
best-effort (pre-fix runs render it as invalid YAML — the consumer
falls back to the host files rather than dropping the run).

snapshot:no hosts (--limit partial runs) map to state 'unprobed' and
never produce findings — a coverage gap is not a host fact.

Findings are run-over-run transitions:

  host_dark          host ok -> unreachable/error/missing-artifact
                     (warning; info for EXPECTED_DARK portable/member
                     hosts — sleep/off-net is normal per
                     ansible/inventory/hosts.yml)
  hosts_dark         >= half of previously-ok managed hosts newly dark
                     at once — severity=critical, supersedes host_dark
  host_recovered     dark -> ok (info)
  host_joined        host appears that wasn't in the previous run's
                     inventory (info); host_missing = dropped (info)
  backend_lost       per-host backend reachable->unreachable or
                     route_ok true->false (warning)
  backend_back       backend down -> ok (info)
  backend_fleet_down same backend not-ok on EVERY reporter — critical,
                     supersedes that backend's backend_lost findings
  agent_surface_lost agent client config present->absent (warning)
  agent_surface_up   absent->present (info)
  agent_servers_changed MCP server-name set changed while present
                     (info — names only; the playbook never collects
                     config bodies, they can carry tokens)
  util_stale         utilization source fresh -> >7d old (warning,
                     bucketed by weeks-stale so deeper staleness re-pages)
  util_lost          utilization source existed -> gone (warning)
  util_back          stale/lost -> fresh/existing (info)

Baseline: with a single eligible run on disk there is no delta — the
consumer posts ONE baseline note of current-state findings (host_dark,
backend_lost, util_stale, fleet aggregates; agent-surface and util_lost
need a previous run to mean anything) so the first scheduled run proves
the pipe end-to-end. State dedupe keeps it to once per artifact
history; --no-baseline-note suppresses.

severity=critical findings additionally auto-file a kanban card via
board-api /card with a deterministic id; a later run finds the card and
comments (or reopens it from done) instead of duplicating.

Producer boundary: reads artifacts only — never writes triage state,
card workflow fields it did not create, or playbook output.

Usage:
  audit-delta.py [--run TS] [--runs-dir DIR] [--state PATH]
                 [--dry-run] [--no-card] [--no-baseline-note] [--json]

Env: BOARD_API (default https://idc03.taila0626a.ts.net:10000),
     AUDIT_DELTA_STATE (default ~/var/chaba/nesttools-audit-delta.json)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
RUNS_DIR = REPO / "reports" / "ansible-benchmark" / "nesttools-audit"
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
STATE = Path(os.environ.get(
    "AUDIT_DELTA_STATE",
    str(Path.home() / "var/chaba/nesttools-audit-delta.json")))

TS_RE = re.compile(r"^(\d{8}T\d{6}Z)$")
STALE_HOURS = 168  # 7d — "utilization source gone stale"

# Hosts whose dark state is expected, not signal: kk-mac is a member
# device with ssh disabled (ansible/inventory/hosts.yml host_vars +
# nesttools-audit.yml header note); tony-macbook/mn01 are the portable
# group — "sleep/off-net is normal". Their host_dark findings are
# info-level and they are excluded from the hosts_dark aggregate.
EXPECTED_DARK = {"kk-mac", "tony-macbook", "mn01"}

OK_STATE = "ok"
DARK_STATES = ("unreachable", "error")
UNPROBED = "unprobed"

SEV_RANK = {"critical": 0, "warning": 1, "info": 2}


# ---------------------------------------------------------------- helpers

def http_json(method: str, url: str, body: dict | None = None,
              timeout: int = 30) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {"http": r.status, "ok": 200 <= r.status < 300,
                    "body": json.loads(r.read() or b"{}")}
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return {"http": e.code, "ok": False, "body": payload}
    except Exception as exc:
        return {"http": 0, "ok": False, "body": {}, "error": str(exc)}


def _yaml_load(path: Path):
    try:
        return yaml.safe_load(path.read_text())
    except Exception as exc:
        print(f"[!] unreadable {path}: {exc}", file=sys.stderr)
        return None


def list_runs(runs_dir: Path) -> list[tuple[str, Path]]:
    """Eligible run dirs, newest first. Eligibility = at least one
    parseable <host>.yml (summary.yml is auxiliary — pre-fix runs render
    it as invalid YAML)."""
    out = []
    if not runs_dir.is_dir():
        return out
    for p in runs_dir.iterdir():
        if not (p.is_dir() and TS_RE.match(p.name)):
            continue
        host_files = [f for f in p.glob("*.yml") if f.name != "summary.yml"]
        if not host_files:
            continue
        out.append((p.name, p))
    return sorted(out, reverse=True)


def _host_state(snap: dict) -> str:
    """ok | unreachable | error from one per-host snapshot doc."""
    if not isinstance(snap, dict):
        return "error"
    if snap.get("unreachable"):
        return "unreachable"
    err = snap.get("error")
    if isinstance(err, str) and err.strip().strip('"').strip():
        return "error"
    return OK_STATE


def load_run(run_dir: Path) -> dict:
    """{ts, hosts: {name: {state, snap}}, summary}.

    hosts covers every name seen in a <host>.yml plus every host the
    summary declares — summary 'snapshot: no' (--limit runs) maps to
    'unprobed' so partial runs never page as missing hosts."""
    summary = _yaml_load(run_dir / "summary.yml")
    if not isinstance(summary, dict):
        summary = {}
    hosts: dict[str, dict] = {}
    for p in sorted(run_dir.glob("*.yml")):
        if p.name == "summary.yml":
            continue
        snap = _yaml_load(p)
        if not isinstance(snap, dict):
            continue
        name = snap.get("host") or snap.get("inventory_host") or p.stem
        hosts[name] = {"state": _host_state(snap), "snap": snap}
    # summary-declared hosts without a snapshot file: snapshot:yes means
    # the host WAS probed but its <host>.yml never rendered — an
    # artifact anomaly, treat as error; snapshot:no is a --limit
    # exclusion -> unprobed (coverage gap, never a finding).
    for h, meta in (summary.get("hosts") or {}).items():
        if h in hosts or not isinstance(meta, dict):
            continue
        flag = str(meta.get("snapshot")).lower()
        hosts[h] = {"state": "error" if flag in ("yes", "true")
                    else UNPROBED, "snap": {}}
    return {"ts": run_dir.name, "hosts": hosts, "summary": summary}


def _snap_of(run_hosts: dict, host: str) -> dict:
    e = run_hosts.get(host)
    return (e or {}).get("snap") or {}


# ---------------------------------------------------------------- findings

def _f(kind: str, severity: str, **kw) -> dict:
    f = {"kind": kind, "severity": severity}
    f.update({k: v for k, v in kw.items() if v is not None})
    return f


def _err_hint(snap: dict) -> str:
    err = snap.get("error")
    if isinstance(err, str) and err.strip():
        return err.strip().strip('"')[:80]
    return ""


def _host_dark_detail(state: str, snap: dict) -> str:
    hint = _err_hint(snap)
    return f"{state}" + (f": {hint}" if hint else "")


def _backend_ok(entry) -> bool | None:
    """None = no data; else reachable and route semantics ok."""
    if not isinstance(entry, dict) or "reachable" not in entry:
        return None
    if not entry.get("reachable"):
        return False
    return entry.get("route_ok") is not False


def _backend_down_detail(entry) -> str:
    if isinstance(entry, dict) and entry.get("reachable"):
        return f"route_ok=false http={entry.get('http', '?')}"
    hint = ""
    if isinstance(entry, dict):
        hint = str(entry.get("error") or "")[:60]
    return "unreachable" + (f" ({hint})" if hint else "")


def _agent_surface_findings(p_hosts: dict, c_hosts: dict,
                            findings: list) -> None:
    """agent_configs present flips + server-name set changes."""
    for h in sorted(set(p_hosts) | set(c_hosts)):
        pa = _snap_of(p_hosts, h).get("agent_configs")
        ca = _snap_of(c_hosts, h).get("agent_configs")
        if not isinstance(pa, dict) or not isinstance(ca, dict):
            continue
        for label in sorted(set(pa) | set(ca)):
            pp, cp = pa.get(label) or {}, ca.get(label) or {}
            p_pres, c_pres = pp.get("present"), cp.get("present")
            if p_pres is None or c_pres is None:
                continue
            if c_pres and not p_pres:
                n = len(cp.get("servers") or [])
                findings.append(_f(
                    "agent_surface_up", "info", host=h, surface=label,
                    detail=f"{label} config appeared ({n} servers)"))
            elif p_pres and not c_pres:
                findings.append(_f(
                    "agent_surface_lost", "warning", host=h,
                    surface=label,
                    detail=f"{label} agent config lost"))
            elif p_pres and c_pres:
                ps = set(pp.get("servers") or [])
                cs = set(cp.get("servers") or [])
                if ps != cs:
                    added = sorted(cs - ps)[:6]
                    removed = sorted(ps - cs)[:6]
                    findings.append(_f(
                        "agent_servers_changed", "info", host=h,
                        surface=label,
                        detail=(f"{label} servers "
                                f"+{','.join(added) or '-'} "
                                f"-{','.join(removed) or '-'}")))


def _util_state(entry):
    """(state, age_hours): lost | unknown | fresh | stale."""
    if not isinstance(entry, dict) or not entry.get("exists"):
        return "lost", None
    age = entry.get("newest_age_hours")
    if age is None:
        age = entry.get("age_hours")
    if age is None:
        return "unknown", None
    try:
        age = float(age)
    except (TypeError, ValueError):
        return "unknown", None
    return ("stale" if age > STALE_HOURS else "fresh"), age


def _util_findings(p_hosts: dict, c_hosts: dict,
                   findings: list) -> None:
    for h in sorted(set(p_hosts) | set(c_hosts)):
        pu = _snap_of(p_hosts, h).get("utilization")
        cu = _snap_of(c_hosts, h).get("utilization")
        if not isinstance(pu, dict) or not isinstance(cu, dict):
            continue
        for key in sorted(set(pu) & set(cu)):
            # key absent on either side = probe surface changed, not a
            # staleness transition — skip
            ps, _ = _util_state(pu[key])
            cs, cage = _util_state(cu[key])
            if "unknown" in (ps, cs):
                continue
            if ps == "fresh" and cs == "stale":
                findings.append(_f(
                    "util_stale", "warning", host=h, source=key,
                    bucket=int((cage or 0) // STALE_HOURS),
                    detail=(f"{key} newest data "
                            f"{round(cage or 0, 1)}h old (>7d)")))
            elif ps in ("fresh", "stale") and cs == "lost":
                findings.append(_f(
                    "util_lost", "warning", host=h, source=key,
                    detail=f"{key} utilization source gone"))
            elif (ps == "stale" and cs == "fresh") or \
                    (ps == "lost" and cs in ("fresh", "stale")):
                # genuine recovery only — stale->stale is no change
                findings.append(_f(
                    "util_back", "info", host=h, source=key,
                    detail=f"{key} utilization source back ({ps}->{cs})"))


def _backend_findings(p_hosts: dict, c_hosts: dict,
                      findings: list) -> None:
    """Per-(host,backend) transitions + fleet-wide outage aggregate."""
    all_labels = set()
    for h in sorted(set(p_hosts) | set(c_hosts)):
        pb = _snap_of(p_hosts, h).get("backends")
        cb = _snap_of(c_hosts, h).get("backends")
        if not isinstance(pb, dict) or not isinstance(cb, dict):
            continue
        for label in sorted(set(pb) | set(cb)):
            all_labels.add(label)
            pok, cok = _backend_ok(pb.get(label)), _backend_ok(cb.get(label))
            if pok is None or cok is None:
                continue
            if pok and not cok:
                findings.append(_f(
                    "backend_lost", "warning", host=h, backend=label,
                    detail=f"{label} {_backend_down_detail(cb.get(label))}"))
            elif not pok and cok:
                findings.append(_f(
                    "backend_back", "info", host=h, backend=label,
                    detail=f"{label} reachable/route_ok again"))
    # fleet aggregate: same backend down on EVERY current reporter,
    # and at least one of those reporters had it ok last run (a real
    # transition, not persistent darkness — dedupe covers repeats).
    fleet_labels = set()
    for label in sorted(all_labels):
        reporters = []
        for h in sorted(set(p_hosts) | set(c_hosts)):
            cok = _backend_ok(_snap_of(c_hosts, h).get("backends", {})
                              .get(label))
            if cok is not None:
                reporters.append((h, cok))
        if len(reporters) < 2 or not all(not ok for _, ok in reporters):
            continue
        prev_had_ok = any(
            _backend_ok(_snap_of(p_hosts, h).get("backends", {})
                        .get(label)) is True for h, _ in reporters)
        if prev_had_ok:
            fleet_labels.add(label)
            findings.append(_f(
                "backend_fleet_down", "critical", backend=label,
                detail=(f"{label} not-ok on all {len(reporters)} "
                        f"reporters: "
                        + ", ".join(h for h, _ in reporters[:8]))))
    if fleet_labels:
        findings[:] = [x for x in findings
                       if not (x["kind"] == "backend_lost"
                               and x.get("backend") in fleet_labels)]


def _state_findings(c_hosts: dict, findings: list) -> None:
    """Baseline mode: current-state findings (no previous run)."""
    dark_managed, ok_managed = [], []
    for h in sorted(c_hosts):
        e = c_hosts[h]
        st = e["state"]
        if st in DARK_STATES:
            sev = "info" if h in EXPECTED_DARK else "warning"
            findings.append(_f(
                "host_dark", sev, host=h, to=st,
                detail=_host_dark_detail(st, e.get("snap") or {})))
            if h not in EXPECTED_DARK:
                dark_managed.append(h)
        elif st == OK_STATE and h not in EXPECTED_DARK:
            ok_managed.append(h)
    total_managed = len(dark_managed) + len(ok_managed)
    if (total_managed >= 2 and dark_managed
            and len(dark_managed) >= max(2, math.ceil(total_managed / 2))):
        findings.append(_f(
            "hosts_dark", "critical",
            detail=(f"{len(dark_managed)}/{total_managed} managed hosts "
                    f"dark at baseline: {', '.join(dark_managed[:8])}")))
        findings[:] = [x for x in findings
                       if not (x["kind"] == "host_dark"
                               and x.get("host") in dark_managed)]
    # backends currently down per host + fleet aggregate
    cur_down: dict[str, list] = {}
    for h in sorted(c_hosts):
        cb = _snap_of(c_hosts, h).get("backends")
        if not isinstance(cb, dict):
            continue
        for label, entry in cb.items():
            if _backend_ok(entry) is False:
                findings.append(_f(
                    "backend_lost", "warning", host=h, backend=label,
                    detail=f"{label} {_backend_down_detail(entry)}"))
                cur_down.setdefault(label, []).append(h)
    for label in sorted(cur_down):
        reporters = [h for h in c_hosts
                     if _backend_ok(_snap_of(c_hosts, h)
                                    .get("backends", {}).get(label))
                     is not None]
        if len(reporters) >= 2 and len(cur_down[label]) == len(reporters):
            findings.append(_f(
                "backend_fleet_down", "critical", backend=label,
                detail=(f"{label} not-ok on all {len(reporters)} "
                        f"reporters at baseline")))
            findings[:] = [x for x in findings
                           if not (x["kind"] == "backend_lost"
                                   and x.get("backend") == label)]
    # utilization currently stale (>7d) — 'lost' needs a previous run
    # to mean anything (never-existed vs lost is indistinguishable)
    for h in sorted(c_hosts):
        cu = _snap_of(c_hosts, h).get("utilization")
        if not isinstance(cu, dict):
            continue
        for key, entry in cu.items():
            st, age = _util_state(entry)
            if st == "stale":
                findings.append(_f(
                    "util_stale", "warning", host=h, source=key,
                    bucket=int((age or 0) // STALE_HOURS),
                    detail=(f"{key} newest data "
                            f"{round(age or 0, 1)}h old (>7d)")))


def _delta_findings(prev: dict, cur: dict) -> list[dict]:
    findings: list[dict] = []
    p_hosts, c_hosts = prev["hosts"], cur["hosts"]
    all_hosts = sorted(set(p_hosts) | set(c_hosts))

    def state(run_hosts, h):
        e = run_hosts.get(h)
        return e["state"] if e else None

    newly_dark_managed: list[str] = []
    prev_ok_managed = 0
    for h in all_hosts:
        ps, cs = state(p_hosts, h), state(c_hosts, h)
        if ps is None:
            if cs is not None and cs != UNPROBED:
                findings.append(_f(
                    "host_joined", "info", host=h,
                    detail=f"{h} newly audited ({cs})"))
            continue
        if cs is None:
            if ps != UNPROBED:
                findings.append(_f(
                    "host_missing", "info", host=h,
                    detail=f"{h} absent from run {cur['ts']}"))
            continue
        if ps == UNPROBED or cs == UNPROBED:
            continue  # coverage gap on either side — not a host fact
        p_ok = ps == OK_STATE
        c_ok = cs == OK_STATE
        # denominator for hosts_dark: every previously-ok managed host
        # with a definitive current state (ok or dark)
        if p_ok and h not in EXPECTED_DARK:
            prev_ok_managed += 1
        if p_ok and not c_ok:
            sev = "info" if h in EXPECTED_DARK else "warning"
            snap = _snap_of(c_hosts, h)
            findings.append(_f(
                "host_dark", sev, host=h, **{"from": ps, "to": cs},
                detail=_host_dark_detail(cs, snap)))
            if h not in EXPECTED_DARK:
                newly_dark_managed.append(h)
        elif not p_ok and c_ok:
            findings.append(_f(
                "host_recovered", "info", host=h,
                **{"from": ps, "to": cs},
                detail=f"{h} reachable again"))
    # aggregate: half or more of previously-ok managed hosts dark at
    # once — supersedes the individual host_dark warnings
    if (prev_ok_managed >= 2
            and len(newly_dark_managed)
            >= max(2, math.ceil(prev_ok_managed / 2))):
        findings.append(_f(
            "hosts_dark", "critical",
            detail=(f"{len(newly_dark_managed)}/{prev_ok_managed} "
                    f"managed hosts newly dark: "
                    f"{', '.join(newly_dark_managed[:8])}")))
        dark_set = set(newly_dark_managed)
        findings[:] = [x for x in findings
                       if not (x["kind"] == "host_dark"
                               and x.get("host") in dark_set)]

    _backend_findings(p_hosts, c_hosts, findings)
    _agent_surface_findings(p_hosts, c_hosts, findings)
    _util_findings(p_hosts, c_hosts, findings)
    return findings


def compute_findings(prev: dict | None, cur: dict) -> list[dict]:
    """prev=None -> baseline current-state findings; else transitions."""
    if prev is None:
        findings: list[dict] = []
        _state_findings(cur["hosts"], findings)
        return findings
    return _delta_findings(prev, cur)


# ---------------------------------------------------------------- dedupe

def _sig_item(f: dict) -> dict:
    """Canonical identity for dedupe — volatile detail text excluded;
    util_stale keeps a weeks-stale bucket so deeper staleness re-pages
    while sub-week jitter dedupes."""
    item = {"kind": f["kind"], "severity": f["severity"]}
    for k in ("host", "backend", "surface", "source"):
        if f.get(k):
            item[k] = f[k]
    if f.get("bucket") is not None:
        item["bucket"] = f["bucket"]
    return item


def signature(findings: list[dict]) -> str:
    slim = sorted((_sig_item(f) for f in findings),
                  key=lambda d: json.dumps(d, sort_keys=True))
    return hashlib.sha256(
        json.dumps(slim, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- output

def note_text(cur_ts: str, prev_ts: str | None, findings: list[dict],
              baseline: bool) -> str:
    if baseline:
        lines = [f"nesttools-audit baseline {cur_ts} — consumer live, "
                 f"{len(findings)} current-state finding(s)"]
    else:
        lines = [f"nesttools-audit delta {cur_ts} vs {prev_ts} — "
                 f"{len(findings)} finding(s)"]
    ordered = sorted(findings, key=lambda f: (
        SEV_RANK.get(f["severity"], 9), f["kind"]))
    for i, f in enumerate(ordered[:6], 1):
        target = (f.get("host") or f.get("backend")
                  or f.get("surface") or f.get("source") or "fleet")
        lines.append(f"{i}. [{f['severity']}] {f['kind']} "
                     f"{target}: {f['detail'][:180]}")
    if len(ordered) > 6:
        lines.append(f"… +{len(ordered) - 6} more — see "
                     f"reports/ansible-benchmark/nesttools-audit/{cur_ts}/ "
                     "on the controller (tony-dell)")
    elif baseline and not findings:
        lines.append("fleet clean — no unreachable hosts, backend "
                     "outages, or stale utilization sources")
    return "\n".join(lines)[:3900]


def post_inbox(text: str, priority: str) -> bool:
    body = {"text": text, "label": "nesttools-audit-delta",
            "priority": priority,
            "tags": ["nesttools", "audit", "ansible", "observability"],
            "owner": "tony", "session": "nesttools-efficiency-audit"}
    res = http_json("POST", f"{BOARD_API}/inbox", body, timeout=30)
    if res.get("ok"):
        print(f"[+] inbox note posted (http {res.get('http')})",
              file=sys.stderr)
        return True
    print(f"[!] inbox post failed: http={res.get('http')} "
          f"{res.get('error') or res.get('body')}", file=sys.stderr)
    return False


# ---------------------------------------------------------------- auto-card

def _card_id(f: dict) -> str:
    if f["kind"] == "hosts_dark":
        return "nesttools-audit-hosts-dark"
    if f["kind"] == "backend_fleet_down":
        return "nesttools-audit-backend-fleet-" + _slug(
            f.get("backend") or "backend")
    return ""


def _slug(text: str, maxlen: int = 48) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s[:maxlen].strip("-") or "x"


def _card_body(f: dict, cur_ts: str, prev_ts: str | None) -> dict:
    crit = f["severity"] == "critical"
    title = ("NestTools audit: fleet backend down "
             f"({f.get('backend')})" if f["kind"] == "backend_fleet_down"
             else "NestTools audit: half+ of managed hosts dark")
    base = (prev_ts or "baseline")
    return {
        "id": _card_id(f),
        "title": title[:120],
        "column": "backlog",
        "priority": "high" if crit else "medium",
        "tags": ["nesttools", "audit", "ansible"],
        "brief": ("Auto-filed by scripts/nesttools/audit-delta.py from "
                  f"the nesttools-audit run {cur_ts} (vs {base}). "
                  f"{f['detail']}. Evidence: "
                  f"reports/ansible-benchmark/nesttools-audit/{cur_ts}/ "
                  "on the controller (tony-dell exec checkout). "
                  "Investigate reachability/backends; close when a "
                  "later run is clean."),
        "note": f"delta finding {f['kind']} sev={f['severity']}",
        "text": "auto-card from audit-delta",
        "from": "chaba",
    }


def card_state(card_id: str) -> str:
    """'missing'|'open'|'done'|'error'."""
    res = http_json("GET", f"{BOARD_API}/card/{card_id}", timeout=20)
    if res.get("http") == 404:
        return "missing"
    card = (res.get("body") or {}).get("card") or {}
    if res.get("ok") and card:
        return "done" if card.get("column") == "done" else "open"
    return "error"


def post_card_action(path: str, body: dict) -> tuple[bool, str]:
    res = http_json("POST", f"{BOARD_API}{path}", body, timeout=30)
    ok = bool(res.get("ok")) or res.get("http") == 200
    msg = str((res.get("body") or {}).get("message")
              or res.get("error") or res.get("http"))
    return ok, msg


def ensure_critical_card(f: dict, cur_ts: str,
                         prev_ts: str | None) -> str:
    """Create-or-update the auto card for one critical finding.
    Returns a short status string for the run log."""
    cid = _card_id(f)
    if not cid:
        return "no-card-id"
    state = card_state(cid)
    if state == "missing":
        ok, msg = post_card_action("/card", _card_body(f, cur_ts,
                                                       prev_ts))
        if ok:
            return f"carded {cid}"
        if "exists" not in msg:
            return f"card-failed {cid}: {msg}"
        state = card_state(cid)  # raced — card appeared between GET/POST
    text = (f"[audit-delta] still failing — nesttools-audit {cur_ts} "
            f"(vs {prev_ts or 'baseline'}): {f['detail'][:300]}")
    if state == "done":
        ok, msg = post_card_action(
            "/action", {"id": cid, "do": "move", "column": "backlog",
                        "from": "chaba",
                        "reason": "audit-delta recurrence"})
        if ok:
            post_card_action("/comment", {"id": cid, "from": "chaba",
                                          "text": text[:500]})
            return f"reopened+commented {cid}"
        return f"reopen-failed {cid}: {msg}"
    if state == "open" or state == "error":
        ok, msg = post_card_action("/comment", {"id": cid, "from": "chaba",
                                                "text": text[:500]})
        return (f"commented {cid}" if ok
                else f"comment-failed {cid}: {msg}")
    return f"unknown-state {cid}: {state}"


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", default=None,
                    help="run ts to evaluate (default: newest)")
    ap.add_argument("--runs-dir", default=str(RUNS_DIR))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--dry-run", action="store_true",
                    help="compute + print; no posts, no state write")
    ap.add_argument("--no-card", action="store_true",
                    help="skip auto-card even for critical findings")
    ap.add_argument("--no-baseline-note", action="store_true",
                    help="suppress the one-time baseline inbox note")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    runs = list_runs(Path(args.runs_dir))
    if not runs:
        print(f"[!] no nesttools-audit runs under {args.runs_dir} — "
              "run playbooks/nesttools-audit.yml first", file=sys.stderr)
        return 1

    cur_i = 0
    if args.run:
        for i, (ts, _) in enumerate(runs):
            if ts == args.run:
                cur_i = i
                break
        else:
            print(f"[!] run {args.run} not found under {args.runs_dir}",
                  file=sys.stderr)
            return 1
    cur_ts, cur_dir = runs[cur_i]
    cur = load_run(cur_dir)

    prev = None
    prev_ts = None
    if cur_i + 1 < len(runs):
        prev_ts, prev_dir = runs[cur_i + 1]
        prev = load_run(prev_dir)
    baseline = prev is None

    findings = compute_findings(prev, cur)
    sig = signature(findings)
    critical = [f for f in findings if f["severity"] == "critical"]

    state_path = Path(args.state)
    prev_state = {}
    if state_path.exists():
        try:
            prev_state = json.loads(state_path.read_text())
        except Exception:
            prev_state = {}
    dup = prev_state.get("sig") == sig and bool(findings)
    # baseline notes dedupe on an empty finding set too — a clean
    # baseline still proves the pipe once, then stays silent
    baseline_dup = (baseline and prev_state.get("baseline_for") == cur_ts)

    result = {
        "run": cur_ts, "prev_run": prev_ts, "baseline": baseline,
        "findings": len(findings), "critical": len(critical),
        "signature": sig, "deduped": dup or baseline_dup,
        "posted": False, "carded": [],
        "findings_detail": findings,
    }

    if not args.json:
        mode = "baseline" if baseline else f"delta vs {prev_ts}"
        print(f"[*] {mode} {cur_ts}: {len(findings)} finding(s), "
              f"{len(critical)} critical, sig={sig}"
              + (" (dup — suppressed)" if result["deduped"] else ""))
        for f in findings:
            print(f"    [{f['severity']}] {f['kind']} "
                  f"{f.get('host') or f.get('backend') or f.get('surface') or f.get('source') or ''}: "
                  f"{f['detail'][:140]}")

    if args.dry_run:
        result["dry_run"] = True
        return 0

    # persist evaluation artifact inside the run dir (local, gitignored)
    try:
        (cur_dir / "delta.json").write_text(json.dumps(
            {"run": cur_ts, "prev_run": prev_ts, "baseline": baseline,
             "generated_at": datetime.now(timezone.utc).isoformat(
                 timespec="seconds"),
             "signature": sig, "findings": findings},
            indent=2, default=str))
    except OSError as exc:
        print(f"[!] delta artifact write failed: {exc}", file=sys.stderr)

    post = False
    if baseline:
        post = not (args.no_baseline_note or baseline_dup)
    else:
        post = bool(findings) and not dup

    if post:
        priority = "high" if critical else "medium"
        result["posted"] = post_inbox(
            note_text(cur_ts, prev_ts, findings, baseline), priority)
        if critical and not args.no_card:
            for f in critical:
                result["carded"].append(
                    ensure_critical_card(f, cur_ts, prev_ts))
                if not args.json:
                    print(f"    card: {result['carded'][-1]}")

    # always record the signature — resolved findings still advance
    # state so a regression re-pages correctly
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "sig": sig, "at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"),
            "run": cur_ts, "prev_run": prev_ts, "baseline": baseline,
            "baseline_for": cur_ts if baseline else prev_state.get(
                "baseline_for"),
            "findings": len(findings),
            "critical": len(critical),
            "posted": result["posted"],
            "carded": result["carded"],
        }, indent=1))
        tmp.replace(state_path)
    except OSError as exc:
        print(f"[!] state write failed: {exc}", file=sys.stderr)

    if args.json:
        print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
