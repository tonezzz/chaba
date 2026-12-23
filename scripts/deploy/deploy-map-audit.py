#!/usr/bin/env python3
"""deploy-map-audit.py — daily READ-ONLY deploy-map conformance audit.

Answers: "would a deploy silently skip or corrupt a service on this host?"

Background (card deploy-map-conformance-report / OPS-2485, incident
2026-12-14): deploy-ada.sh's idc03 unit map named ada-ha-michael.service
(LoadState=not-found there) and omitted ada-ai-kraut (:8003), ada-ha-ada
(:8006), ada-chaba (:8008) and ada-tg-relay-mn — two deploys exited 0
while skipping the real Michael backend. audit-hosts.py cannot see this:
every involved unit was declared AND running. What was missing is a diff
between each deploy path's declared unit map and systemctl reality.

Map sources parsed (tolerant — comments/heredocs/guards ignored):
  deploy-ada       scripts/deploy-ada.sh host_config() case arms
  deploy-diff      scripts/ops/deploy-diff.sh DEPLOY_POINTS rows
  deploy-mn-ha-dev scripts/home-assistant/deploy-mn-ha-dev.sh DEV_SERVICE
                   default + host resolved via ssot.services.yml
  promote-lane     scripts/home-assistant/promote-lane.sh scope vocabulary
                   + ssot.home-assistant.lanes.yml prod instances resolved
                   to systemd units via ssot.services.yml quadlets
  ssot-jobs        docs/ssot/infrastructure/ssot.jobs.yml declared jobs ->
                   rendered <id>.service/.timer names (coverage only —
                   jobs-render-drift.py owns declared-vs-installed; we do
                   NOT re-report that verdict)

Findings (owned here — live-vs-SSOT drift stays with audit-hosts.py):
  MAPPED-MISSING   a deploy map claims a unit the host does not have
                   (LoadState=not-found, or masked) — the deploy would
                   print MISSING or silently skip it
  LIVE-UNMAPPED    a live/enabled fleet unit inside a mapped namespace
                   that NO deploy map mentions — deploys neither update
                   nor verify it (the ada-tg-relay-mn incident class)
  MAP-UNPARSEABLE  a map source changed shape and the parser is stale

Quiet on clean. With --cards, per-host drift upserts board card
`deploymap-auto-<host>` via board-api (create/reopen/comment/close —
same lifecycle as converge-check.py / audit-hosts emit_audit_card).

Read-only: only ssh `systemctl --user list-unit-files/show` probes and
board-api writes. No host is mutated.

Usage:
  python3 scripts/deploy/deploy-map-audit.py            # report only
  python3 scripts/deploy/deploy-map-audit.py --cards    # + board cards
  python3 scripts/deploy/deploy-map-audit.py --host idc03   # probe one
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

REPO = Path(os.environ.get(
    "CHABA_REPO", Path(__file__).resolve().parents[2])).expanduser()
REPORTS_DIR = REPO / "reports" / "deploy-map-audit"
META_PATH = REPORTS_DIR / "meta.deploy-map-audit.yml"
JOBS_YML = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"
SERVICES_YML = REPO / "docs/ssot/infrastructure/ssot.services.yml"
INSTANCES_YML = (REPO / "docs/ssot/infrastructure"
                 "/ssot.home-assistant.instances.yml")
LANES_YML = (REPO / "docs/ssot/infrastructure"
             "/ssot.home-assistant.lanes.yml")
DEPLOY_ADA = REPO / "scripts/deploy-ada.sh"
DEPLOY_DIFF = REPO / "scripts/ops/deploy-diff.sh"
DEPLOY_MN_HA_DEV = REPO / "scripts/home-assistant/deploy-mn-ha-dev.sh"
PROMOTE_LANE = REPO / "scripts/home-assistant/promote-lane.sh"

BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_PREFIX = "deploymap-auto-"

# ssot.jobs.yml host id -> ssh probe target. audit-hosts.py HOSTS uses
# tailnet names with user tony; the deploy maps use the same ids except
# the workstation pair which disagree on separators (tony_dell ->
# tony-dell, tony_omen -> tony-omen — same rule as render-jobs
# audit_host_key). nabu_casa (michael-ha prod) is remote HAOS — no
# systemctl --user, never probed.
SKIP_HOSTS = {"nabu_casa", "idc01"}  # retired / non-linux-user hosts

# unit-file states that count as "live/enabled" for LIVE-UNMAPPED.
# disabled/masked*/not-found are not deploy-relevant presence.
LIVE_FILE_STATES = {
    "enabled", "enabled-runtime", "linked", "linked-runtime",
    "alias", "static", "indirect", "generated", "transient",
}

REMOTE_PROBE = r'''
import json, subprocess, sys

def sh(*a, timeout=60):
    try:
        r = subprocess.run(list(a), capture_output=True, text=True,
                           timeout=timeout)
        return r.stdout or ""
    except Exception:
        return ""

files = {}
for line in sh("systemctl", "--user", "list-unit-files",
               "--type=service", "--no-legend", "--plain").splitlines():
    p = line.split()
    if len(p) >= 2:
        files[p[0]] = p[1]

active = []
for line in sh("systemctl", "--user", "list-units",
               "--type=service", "--state=active",
               "--no-legend", "--plain").splitlines():
    p = line.split()
    if p:
        active.append(p[0])

load = {}
for u in sys.argv[1:]:
    out = sh("systemctl", "--user", "show", u,
             "-p", "LoadState", "--value").strip()
    load[u] = out or "unknown"

print(json.dumps({"files": files, "active": active, "load": load}))
'''


def _ssh_host(host: str) -> str:
    """Deploy-map host id -> ssh target (user@tailnet-name)."""
    return f"tony@{host.replace('_', '-')}"


def _yaml(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}


# ------------------------------------------------------------ map parsers
# Each returns {host: {"units": set, "prefixes": set, "source": str}}
# or records an unparseable source. Prefixes scope LIVE-UNMAPPED: a live
# unit matching a mapped namespace but absent from every map is drift.

def _family_prefix(unit: str) -> str:
    """Namespace prefix for LIVE-UNMAPPED scoping.

    ada-line-relay.service -> 'ada-'; mn-ha-dev.service -> 'mn-ha-'
    (two-token families keep small namespaces); chaba-guest.service ->
    'chaba-'; single-token names contribute no prefix (exact-match only).
    """
    name = unit[:-8] if unit.endswith(".service") else unit
    parts = name.split("-")
    if len(parts) < 2:
        return ""
    if parts[0] == "mn" and len(parts) > 2:
        return "mn-ha-"
    return parts[0] + "-"


def _prefixes_for(units: set) -> set:
    return {p for p in (_family_prefix(u) for u in units) if p}


def parse_deploy_ada(unparseable: list) -> dict:
    """host_config() case arms: `  idc03) echo "svc1,svc2|ports" ;;`."""
    out = {}
    try:
        text = DEPLOY_ADA.read_text()
    except OSError:
        unparseable.append("deploy-ada: scripts/deploy-ada.sh unreadable")
        return out
    arm = re.compile(
        r'^\s*([a-z0-9-]+)\)\s+echo "([^"]+)"', re.M)
    for m in arm.finditer(text):
        host, cfg = m.group(1), m.group(2)
        if host == "all":
            continue  # union selector, not a deploy target
        units = {u.strip() for u in cfg.split("|")[0].split(",")
                 if u.strip()}
        if units:
            out.setdefault(host, {"units": set(), "source": "deploy-ada"})
            out[host]["units"] |= units
    if not out:
        unparseable.append(
            "deploy-ada: no host_config() arms parsed — script shape changed")
    return out


def parse_deploy_diff(unparseable: list) -> dict:
    """DEPLOY_POINTS='host|repo|units' rows (units space-separated)."""
    out = {}
    try:
        text = DEPLOY_DIFF.read_text()
    except OSError:
        unparseable.append("deploy-diff: scripts/ops/deploy-diff.sh unreadable")
        return out
    m = re.search(r'DEPLOY_POINTS="(.*?)"', text, re.S)
    if not m:
        unparseable.append(
            "deploy-diff: DEPLOY_POINTS block not found — script shape changed")
        return out
    rows = 0
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) < 3:
            continue
        host, _repo, units_s = parts[0], parts[1], parts[2]
        units = {u for u in units_s.split() if u.endswith(".service")}
        rows += 1
        out.setdefault(host, {"units": set(), "source": "deploy-diff"})
        out[host]["units"] |= units
    if rows == 0:
        unparseable.append(
            "deploy-diff: DEPLOY_POINTS parsed but zero rows — shape changed")
    return out


def parse_deploy_mn_ha_dev(unparseable: list) -> dict:
    """DEV_SERVICE default + host resolved via ssot.services.yml."""
    out = {}
    try:
        text = DEPLOY_MN_HA_DEV.read_text()
    except OSError:
        unparseable.append(
            "deploy-mn-ha-dev: script unreadable")
        return out
    m = re.search(r'DEV_SERVICE="\$\{MN_HA_DEV_SERVICE:-([^}"]+)\}"', text)
    if not m:
        unparseable.append(
            "deploy-mn-ha-dev: DEV_SERVICE default not found — shape changed")
        return out
    unit = m.group(1).strip()
    host = ""
    svc = _yaml(SERVICES_YML)
    for _h, entries in svc.items():
        if not isinstance(entries, dict):
            continue
        e = entries.get("mn-ha-dev")
        if isinstance(e, dict) and e.get("container") == "mn-ha-dev":
            host = str(e.get("host") or "")
            break
    if not host:
        unparseable.append(
            "deploy-mn-ha-dev: mn-ha-dev host not resolvable via "
            "ssot.services.yml")
        return out
    out[host] = {"units": {unit}, "source": "deploy-mn-ha-dev"}
    return out


def _resolve_instance_unit(inst: dict, services: dict) -> str:
    """Instance -> systemd unit name via ssot.services.yml quadlets.

    instances.<id>.service_unit may be a pointer
    'infrastructure/ssot.services.yml#<host>.<svc>.quadlet.service_unit';
    otherwise match the instance container against service entries on the
    instance's host.
    """
    ptr = inst.get("service_unit")
    if isinstance(ptr, str) and "#" in ptr:
        _f, ref = ptr.split("#", 1)
        parts = ref.split(".")
        if len(parts) >= 3:
            host_key, svc_name = parts[0], parts[1]
            e = ((services.get(host_key) or {}).get(svc_name) or {})
            qu = e.get("quadlet") or {}
            su = qu.get("service_unit") if isinstance(qu, dict) else None
            if su:
                return Path(str(su)).name
    container = inst.get("container")
    host = str(inst.get("host") or "")
    host_key = host.replace("_", "-")
    for cand_host in (host_key, host):
        entries = services.get(cand_host) or {}
        for e in entries.values():
            if not isinstance(e, dict):
                continue
            if e.get("container") == container:
                qu = e.get("quadlet") or {}
                su = qu.get("service_unit") if isinstance(qu, dict) else None
                if su:
                    return Path(str(su)).name
                svc = e.get("service")
                if isinstance(svc, str) and svc.endswith(".service"):
                    return svc
    return ""


def parse_promote_lane(unparseable: list) -> dict:
    """promote-lane.sh scope vocabulary + lanes registry prod instances.

    The scope selectors (dashboards,bundle,automations,helpers,users)
    decide which prod runtime a promote touches; the deploy-map analog is
    lane -> prod instance -> host -> systemd unit. Only prod instances
    whose runtime resolves to a user unit contribute claims; remote HAOS
    prod (nabu_casa) and unresolved runtimes are recorded, not flagged.
    """
    out = {}
    try:
        text = PROMOTE_LANE.read_text()
    except OSError:
        unparseable.append("promote-lane: script unreadable")
        return out
    if not re.search(r'dashboards\|bundle\|automations\|helpers\|users',
                     text):
        unparseable.append(
            "promote-lane: scope vocabulary changed — parser stale")
        return out
    lanes = (_yaml(LANES_YML).get("lanes") or {})
    lane_insts = (_yaml(LANES_YML).get("instances") or {})
    services = _yaml(SERVICES_YML)
    for lane, spec in lanes.items():
        if not isinstance(spec, dict):
            continue
        prod_id = spec.get("prod")
        inst = lane_insts.get(prod_id)
        if not isinstance(inst, dict):
            continue
        host = str(inst.get("host") or "")
        if not host or host in SKIP_HOSTS:
            continue
        unit = _resolve_instance_unit(inst, services)
        if not unit:
            continue
        out.setdefault(host, {"units": set(), "source": "promote-lane"})
        out[host]["units"].add(unit)
    return out


def jobs_coverage() -> dict:
    """ssot.jobs.yml declared systemd jobs -> rendered unit names per host.

    Coverage only: the render-jobs/install lane owns these units
    (jobs-render-drift.py diffs declared-vs-installed daily) — they are
    excluded from LIVE-UNMAPPED but never reported as MAPPED-MISSING here.
    """
    out = {}
    for j in _yaml(JOBS_YML).get("jobs") or []:
        if not isinstance(j, dict):
            continue
        if j.get("dispatch") != "systemd" or j.get("enabled") is False:
            continue
        host = str(j.get("host") or "").replace("_", "-")
        jid = j.get("id")
        if not jid:
            continue
        out.setdefault(host, set()).update({f"{jid}.service",
                                            f"{jid}.timer"})
    # dispatcher meta-units (chaba-jobs.*) — rendered per host with a
    # dispatcher job
    for j in _yaml(JOBS_YML).get("jobs") or []:
        if isinstance(j, dict) and j.get("dispatch") == "dispatcher" \
                and j.get("enabled") is not False:
            host = str(j.get("host") or "").replace("_", "-")
            out.setdefault(host, set()).update(
                {"chaba-jobs.service", "chaba-jobs.timer"})
    return out


def collect_maps(unparseable: list) -> dict:
    """host -> {'units': set, 'prefixes': set, 'sources': [str],
    'by_source': {source: [units]}}. Host ids normalized to the
    audit-hosts key form (underscores -> hyphens)."""
    merged = {}
    for parser in (parse_deploy_ada, parse_deploy_diff,
                   parse_deploy_mn_ha_dev, parse_promote_lane):
        for host, m in parser(unparseable).items():
            host = host.replace("_", "-")
            slot = merged.setdefault(
                host, {"units": set(), "prefixes": set(), "sources": [],
                       "by_source": {}})
            slot["units"] |= m["units"]
            src = m["source"]
            if src not in slot["by_source"]:
                slot["sources"].append(src)
                slot["by_source"][src] = set()
            slot["by_source"][src] |= m["units"]
    for host, slot in merged.items():
        slot["prefixes"] = _prefixes_for(slot["units"])
    return merged


# ------------------------------------------------------------ remote probe

def probe_host(host: str, claimed: set, timeout: int = 30) -> dict:
    """Read-only systemctl probe over ssh. Never mutates the host."""
    target = _ssh_host(host)
    units = sorted(u for u in claimed if u.endswith(".service"))
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
           "-o", "StrictHostKeyChecking=accept-new", target,
           "python3", "-", *units]
    try:
        r = subprocess.run(cmd, input=REMOTE_PROBE, capture_output=True,
                           text=True, timeout=timeout)
    except Exception as e:
        return {"host": host, "unreachable": f"{type(e).__name__}: {e}"}
    if r.returncode != 0:
        return {"host": host,
                "unreachable": (r.stderr or "").strip()[:200] or
                f"ssh rc={r.returncode}"}
    try:
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"host": host, "unreachable": "probe output unparseable"}
    data["host"] = host
    return data


# ------------------------------------------------------------ analysis

def analyze(host: str, maps: dict, probe: dict, coverage: set) -> dict:
    """Three finding classes for one host."""
    res = {"host": host, "mapped_missing": [], "live_unmapped": [],
           "notes": []}
    if probe.get("unreachable"):
        res["unreachable"] = probe["unreachable"]
        return res
    files = probe.get("files") or {}
    active = set(probe.get("active") or [])
    load = probe.get("load") or {}

    claimed = maps.get("units", set())
    prefixes = maps.get("prefixes", set())

    # MAPPED-MISSING: map claims a unit the host does not have.
    for u in sorted(claimed):
        if not u.endswith(".service"):
            continue
        ls = (load.get(u) or "").strip()
        fstate = files.get(u, "")
        if ls == "not-found" or (u not in files and ls in ("", "unknown")):
            res["mapped_missing"].append(f"{u} (LoadState=not-found)")
        elif fstate.startswith("masked"):
            res["mapped_missing"].append(f"{u} (masked)")

    # LIVE-UNMAPPED: live/enabled unit inside a mapped namespace that no
    # deploy map (or the jobs lane) mentions.
    covered = set(claimed) | set(coverage)
    for u, state in sorted(files.items()):
        if "@" in u or not u.endswith(".service"):
            continue
        if u in covered:
            continue
        live = state in LIVE_FILE_STATES or u in active
        if not live:
            continue
        if any(u.startswith(p) for p in prefixes):
            res["live_unmapped"].append(f"{u} ({state})")
    res["units_probed"] = len(files)
    res["units_covered"] = len(covered)
    return res


# ------------------------------------------------------------ board-api

def _api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "deploy-map-audit/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "deploy-map-audit/1.0"})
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


def _card_state(card_id: str) -> str:
    st, payload, _ = _api(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def _post(path: str, body: dict) -> tuple[bool, str]:
    msg = ""
    for attempt in range(4):
        st, payload, err = _api(path, body)
        if st == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True, str(payload.get("message") or "")
        msg = f"http {st}: {err or payload}"
        if "lock saturated" not in msg and "503" not in msg:
            break
        time.sleep(5 * (attempt + 1))
    return False, msg


def _comment(card_id: str, text: str) -> bool:
    ok, msg = _post("/comment", {"id": card_id, "from": "devin",
                                 "text": text[:3900]})
    if not ok:
        print(f"deploy-map-audit: comment {card_id} failed: {msg}",
              file=sys.stderr)
    return ok


def emit_cards(results: list, unparseable: list, ts: str,
               state_path: Path) -> None:
    """deploymap-auto-<host> lifecycle: open on drift, comment on change,
    close on clean (converge-check pattern — board-api is the write door)."""
    state = {}
    try:
        state = json.loads(state_path.read_text())
    except Exception:
        state = {}
    cards = {}
    for r in results:
        host = r["host"]
        if r.get("unreachable"):
            continue  # unreachable is not deploy-map drift
        findings = (r.get("mapped_missing") or []) + \
                   (r.get("live_unmapped") or [])
        card_id = f"{CARD_PREFIX}{host}"
        cards[host] = {"id": card_id, "findings": findings}
        if not findings:
            if _card_state(card_id) == "open":
                _comment(card_id,
                         f"[deploy-map-audit {ts}] {host} clean — every "
                         "deploy-map unit exists and every live fleet "
                         "unit in mapped namespaces is covered. Closing.")
                ok, msg = _post("/action", {"id": card_id, "do": "close",
                                            "from": "devin"})
                if not ok:
                    print(f"deploy-map-audit: close {card_id} failed: "
                          f"{msg}", file=sys.stderr)
            continue
        sig = "|".join(sorted(findings))
        exists = _card_state(card_id)
        names = "; ".join(findings)[:300]
        if exists == "missing":
            body = {
                "id": card_id,
                "title": f"Deploy-map drift on `{host}`: "
                         f"{len(findings)} finding(s)",
                "column": "review",
                "review_kind": "triage",
                "program": "chaba-ci",
                "priority": "high",
                "tags": ["ops", "deploy", "audit", host],
                "brief": ("Daily deploy-map-conformance audit "
                          "(scripts/deploy/deploy-map-audit.py, card "
                          "deploy-map-conformance-report) found units a "
                          "deploy would skip (MAPPED-MISSING) or live "
                          "fleet units no deploy map covers "
                          "(LIVE-UNMAPPED). Read-only report — fix the "
                          "map or the unit behind a separate card; this "
                          "audit never mutates hosts."),
                "note": f"{names}. Generated by deploy-map-audit — "
                        "do not dispatch.",
                "help": ("MAPPED-MISSING: edit the deploy script's unit "
                         "map (scripts/deploy-ada.sh host_config, "
                         "deploy-diff.sh DEPLOY_POINTS, promote-lane "
                         "lanes). LIVE-UNMAPPED: either add the unit to "
                         "the owning deploy map or remove/retire it — "
                         "removal is a host-hygiene decision, not this "
                         "card's. Live-vs-SSOT drift belongs to "
                         "audit-hosts.py reports/audit-hosts/."),
                "text": "auto-card from deploy-map-audit",
                "from": "devin",
            }
            ok, msg = _post("/card", body)
            if not ok and "already exists" not in msg:
                print(f"deploy-map-audit: card create {card_id} failed: "
                      f"{msg}", file=sys.stderr)
                continue
        elif exists == "done":
            ok, msg = _post("/action", {"id": card_id, "do": "move",
                                        "column": "review",
                                        "from": "devin"})
            if ok:
                _comment(card_id,
                         f"[deploy-map-audit {ts}] drift reappeared on "
                         f"{host} — card reopened. {names}")
            else:
                print(f"deploy-map-audit: reopen {card_id} failed: "
                      f"{msg}", file=sys.stderr)
                continue
        hs = state.setdefault(card_id, {})
        if sig != hs.get("signature", ""):
            body = [f"[deploy-map-audit {ts}] {host} — "
                    f"{len(findings)} finding(s):"]
            body += [f"- {f}" for f in findings]
            body.append("Reports: reports/deploy-map-audit/"
                        f"{host}.yml. Read-only — remediation is a "
                        "separate card.")
            _comment(card_id, "\n".join(body))
            hs["signature"] = sig
            hs["last_comment"] = ts
        else:
            today = ts[:10]
            if str(hs.get("last_comment", ""))[:10] != today:
                _comment(card_id,
                         f"[deploy-map-audit {ts}] {host} still has "
                         f"{len(findings)} finding(s) — unchanged.")
                hs["last_comment"] = ts
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=1))
    except Exception as e:
        print(f"deploy-map-audit: state write failed: {e}", file=sys.stderr)


# ------------------------------------------------------------ reports

def write_reports(results: list, unparseable: list, maps: dict,
                  coverage: dict) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    drift_hosts = []
    for r in results:
        host = r["host"]
        doc = {
            "host": host,
            "generated_at": ts,
            "generated_by": "scripts/deploy/deploy-map-audit.py",
            "deploy_maps": {
                s: sorted(units)
                for s, units in (maps.get(host, {})
                                 .get("by_source") or {}).items()
            },
            "jobs_covered_units": len(coverage.get(host, set())),
            "unreachable": r.get("unreachable"),
            "mapped_missing": r.get("mapped_missing") or [],
            "live_unmapped": r.get("live_unmapped") or [],
            "units_probed": r.get("units_probed"),
            "units_covered": r.get("units_covered"),
        }
        (REPORTS_DIR / f"{host}.yml").write_text(
            yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
        if not r.get("unreachable") and (
                r.get("mapped_missing") or r.get("live_unmapped")):
            drift_hosts.append(host)
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        from lib.report import write_meta
    except Exception as e:
        print(f"deploy-map-audit: lib.report unavailable ({e}) — "
              "meta skipped", file=sys.stderr)
        return
    extra_hosts = {}
    for r in results:
        if r.get("unreachable"):
            extra_hosts[r["host"]] = {"unreachable": r["unreachable"]}
            continue
        mm = r.get("mapped_missing") or []
        lu = r.get("live_unmapped") or []
        if mm or lu:
            extra_hosts[r["host"]] = {
                "mapped_missing": mm, "live_unmapped": lu}
    n_clean = sum(
        1 for r in results
        if not r.get("unreachable")
        and not (r.get("mapped_missing") or r.get("live_unmapped")))
    n_unreach = sum(1 for r in results if r.get("unreachable"))
    status = "delta" if (drift_hosts or unparseable) else "ok"
    summary = (f"{len(results)} deploy-target host(s) probed; "
               f"{n_clean} clean, {len(drift_hosts)} drift"
               + (f", {n_unreach} unreachable" if n_unreach else "")
               + (f", {len(unparseable)} unparseable map(s)"
                  if unparseable else ""))
    write_meta(
        META_PATH, node="deploy-map-audit", layer="L1-producer",
        generated_by="scripts/deploy/deploy-map-audit.py",
        purpose="Deploy-map vs systemctl conformance — would a deploy "
                "silently skip a service? (read-only)",
        status=status, summary=summary,
        sources=[str(REPORTS_DIR / f"{h}.yml") for h in
                 sorted(extra_hosts)][:10],
        extra={
            "drift_hosts": sorted(drift_hosts),
            "hosts": extra_hosts,
            "map_unparseable": unparseable,
            "maps": {h: {"sources": sorted(set(
                            maps[h]["sources"])),
                         "units": len(maps[h]["units"]),
                         "prefixes": sorted(maps[h]["prefixes"])}
                     for h in sorted(maps)},
        })


# ------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cards", action="store_true",
                    help="upsert deploymap-auto-<host> board cards")
    ap.add_argument("--host", help="probe only this host")
    ap.add_argument("--no-probe", action="store_true",
                    help="parse maps + write meta only (no ssh)")
    ap.add_argument("--state", type=Path,
                    default=Path.home() / ".local/state"
                    / "deploy-map-audit.json")
    args = ap.parse_args()

    unparseable: list = []
    maps = collect_maps(unparseable)
    coverage = jobs_coverage()

    hosts = sorted(maps)
    if args.host:
        want = args.host.replace("_", "-")
        hosts = [h for h in hosts if h == want]
        if not hosts:
            print(f"deploy-map-audit: {args.host} has no deploy map",
                  file=sys.stderr)
            return 1
    print(f"deploy-map-audit: {len(hosts)} deploy-target host(s), "
          f"{sum(len(v) for v in coverage.values())} jobs-covered units")

    results = []
    for host in hosts:
        if args.no_probe:
            results.append({"host": host, "skipped": "no-probe"})
            continue
        probe = probe_host(host, maps[host]["units"] | coverage.get(host, set()))
        results.append(analyze(host, maps[host], probe,
                               coverage.get(host, set())))
        r = results[-1]
        tag = r.get("unreachable") or (
            f"{len(r.get('mapped_missing') or [])} missing / "
            f"{len(r.get('live_unmapped') or [])} unmapped")
        print(f"  {host}: {tag}")

    write_reports(results, unparseable, maps, coverage)
    if unparseable:
        for u in unparseable:
            print(f"  MAP-UNPARSEABLE: {u}", file=sys.stderr)
    if args.cards:
        ts = time.strftime("%Y-%m-%d %H:%M")
        emit_cards(results, unparseable, ts, args.state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
