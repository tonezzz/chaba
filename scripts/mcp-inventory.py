#!/usr/bin/env python3
"""mcp-inventory.py — observed MCP inventory producer + fleet rollup.

Part of the layered reporting standard (docs/ssot/infrastructure/ssot.reports.yml):

* ``--host <name>``   L1 producer ``mcp-inventory/<name>``. Reads the MCP
  configs present on one host (Devin / Windsurf / Codeium / OpenCode), compares
  them with the declared servers in ssot.mcp.yml, probes running processes,
  then writes an L0 artifact + meta.yml via scripts/lib/report.py::write_meta.
  When the host is reachable it also runs the live-call probe —
  ``scripts/verify-all-mcp-servers.py --json`` on the host's devin
  ``mcp_config.json`` surface, locally or over SSH in the host's exec
  checkout — and turns failures on in-scope declared servers into
  ``live-probe-*`` findings (card nesttools-mcp-health-verdict: this is
  the ONE scheduled MCP-health verdict; the ansible audit-mcp-verify
  lane ran the same probe until 2026-12-07 and is now manual-only).
  ``--no-probe`` skips the live pass for quick drift checks.
* ``--all``           run the L1 producer for every host declared in
  ssot.mcp.yml (local read for this host, SSH probe for the rest).
* ``--consolidate``   L2 domain ``mcp-fleet``. Renders
  reports/mcp-fleet/MCP-FLEET-REPORT.md + meta.yml from the L1 metas/artifacts.
  Also runs the lane-coverage pass (card nesttools-lane-coverage-metric):
  every ``vocab.agent_lanes`` entry in ssot.tools.yml is compared against
  its live observation surface — devin -> per-host mcp_config.json on the
  agent-lane hosts (a surface scoped only to hosts that did not answer
  reports 'unobserved', never missing), ada-voice/ada-dev/ada-voice-guest -> the production
  ada-voice checkout (tools.d manifest + realtime_provider declarations +
  CHABA_ALLOW), ada-ocb -> opencode.json ``ada-control`` bridge hosts +
  ada_mcp.py ``@mcp.tool`` defs, antigravity -> ``agy`` probe (absent =
  'not installed', never a finding), devnest/future -> router/reserved
  planes with no rows by design. Per-lane {declared, observed,
  coverage_pct, missing[]} lands in the report, meta.yml ``extra.lanes``
  and the findings pipeline (coverage below ``lane_coverage.floor_pct``
  or any declared-but-unobserved row -> open finding).

Expected sets are computed from `fleet_observation.scope_model` in
ssot.mcp.yml: a server's `scope` (fleet | agent-lanes | [named hosts]) decides
which hosts expect it; `per_host` only overrides declaration details for a
host and never removes a host from scope. Findings carry stable IDs and human-owned
triage state read from `fleet_observation.finding_triage` — this producer
never writes triage state or card workflow fields.

Never writes secrets: every string is redacted before it reaches an artifact.
Declared truth stays in ssot.mcp.yml; this script only observes and reports.
Cards: KNB-0019 (fleet-mcp-inventory-report-wiki-edu), OPS-0025
(mcp-inventory-scope-status-standard — scope/status/finding standard).
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from lib.report import (  # noqa: E402
    append_timeline,
    inputs_snapshot,
    now_iso,
    write_meta,
)

SSOT_MCP = REPO / "docs" / "ssot" / "infrastructure" / "ssot.mcp.yml"
SSOT_TOOLS = REPO / "docs" / "ssot" / "infrastructure" / "ssot.tools.yml"
L1_DIR = REPO / "reports" / "mcp-inventory"
L2_DIR = REPO / "reports" / "mcp-fleet"

# Live-call probe (card nesttools-mcp-health-verdict). verify-all is the
# better per-host probe — MCP initialize + tools/list per configured
# server — so the producer calls IT rather than re-implementing. The
# probe covers the devin mcp_config.json surface only; windsurf/codeium/
# opencode entries stay config-observed, never live-probed.
VERIFY_SCRIPT = "scripts/verify-all-mcp-servers.py"
PROBE_TIMEOUT = int(os.environ.get("MCP_INVENTORY_PROBE_TIMEOUT", "240"))
_SKIP_PROBE_JSON = json.dumps(
    {"ok": True, "skipped": "no chaba checkout or verify script",
     "servers": {}, "ok_count": 0, "total": 0})
_REMOTE_PROBE_CMD = (
    'CO="$HOME/CascadeProjects/chaba"; '
    'if [ ! -f "$CO/scripts/verify-all-mcp-servers.py" ]; then '
    "printf '%s\\n' '" + _SKIP_PROBE_JSON + "'; "
    'else cd "$CO" && timeout ' + str(PROBE_TIMEOUT) +
    ' python3 scripts/verify-all-mcp-servers.py --json; fi')

# Agent config surfaces declared in ssot.tools.yml (agent_lanes).
CONFIG_PATHS = {
    "devin": "~/.config/devin/mcp_config.json",
    "windsurf": "~/.config/windsurf/mcp_config.json",
    "codeium": "~/.config/codeium/mcp_config.json",
    "opencode": "~/.config/opencode/opencode.json",
}

# Token-bearing URL query params and long opaque path tokens (HA/API keys).
_SECRET_QUERY = re.compile(r"(?i)([?&](?:apikey|api_key|token|key|secret)=)[^&\s\"']+")
_LONG_TOKEN = re.compile(r"(?<![\w/])([A-Za-z0-9_\-]{28,})(?![\w/])")


def redact(value):
    """Best-effort scrub so an artifact never carries a credential."""
    if isinstance(value, dict):
        return {str(k): redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if not isinstance(value, str):
        return value
    s = _SECRET_QUERY.sub(r"\1<redacted>", value)
    s = _LONG_TOKEN.sub("<redacted>", s)
    return s


def load_yaml(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}


def ssh_name(host: str) -> str:
    """ssot.mcp.yml uses underscores; tailnet names use hyphens."""
    return host.replace("_", "-")


def is_local(host: str) -> bool:
    return ssh_name(host) == os.uname().nodename.split(".")[0]


def run_remote(host: str, command: str, timeout: int = 8) -> tuple[int, str]:
    cmd = [
        "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
        "-o", "StrictHostKeyChecking=accept-new", ssh_name(host), command,
    ]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout
    except (subprocess.TimeoutExpired, OSError):
        return 124, ""


# --- config discovery -------------------------------------------------------

def server_names_from_config(path: str, text: str) -> list[str]:
    """Extract MCP server names from a JSON config; tolerate shape drift."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return []
    candidates = []
    if isinstance(data, dict):
        for key in ("mcpServers", "servers", "mcp"):
            node = data.get(key)
            if isinstance(node, dict):
                candidates.extend(node.keys())
    return sorted({str(n) for n in candidates})


def read_configs(host: str) -> tuple[dict, bool]:
    """Return {surface: {path, present, servers}} and a host-reachable flag.

    A missing config file is not proof of an unreachable host: `cat` exits 1
    for a file that is not there, while SSH failure exits 255 (or 124 on
    timeout). Only the latter means the host could not be observed.
    """
    out = {}
    codes = []
    for surface, rel in CONFIG_PATHS.items():
        expanded = os.path.expanduser(rel)
        if is_local(host):
            p = Path(expanded)
            present = p.exists()
            text = p.read_text(errors="replace") if present else ""
            rc = 0 if present else 1
        else:
            rc, text = run_remote(host, "cat %s 2>/dev/null" % rel)
            present = rc == 0 and bool(text.strip())
        codes.append(rc)
        out[surface] = {
            "path": rel,
            "present": present,
            "read_ok": rc == 0,
            "servers": redact(server_names_from_config(rel, text)) if present else [],
        }
    reachable = is_local(host) or any(rc in (0, 1) for rc in codes)
    return out, reachable


def running_processes(host: str) -> list[str]:
    """Command lines mentioning an MCP server, for the running-state hint."""
    if is_local(host):
        try:
            p = subprocess.run(["ps", "-eo", "args"], capture_output=True,
                               text=True, timeout=8)
            text = p.stdout
        except (subprocess.TimeoutExpired, OSError):
            text = ""
    else:
        _, text = run_remote(host, "ps -eo args 2>/dev/null")
    lines = []
    for line in text.splitlines():
        if re.search(r"(?i)mcp|mddbd|playlive|notebooklm", line):
            lines.append(redact(line.strip())[:300])
    return lines[:200]


# --- live-call probe (verify-all-mcp-servers.py) ----------------------------

def _parse_probe_json(text: str):
    """verify-all --json prints one JSON doc; tolerate stray output lines."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return None


def live_probe(host: str, config_path: str | None = None) -> dict:
    """Run verify-all-mcp-servers.py --json against a host MCP config.

    Defaults to ~/.config/devin/mcp_config.json when ``config_path`` is
    omitted; pass e.g. ``~/.gemini/config/mcp_config.json`` to probe the
    antigravity lane. Local fast-path runs this checkout's copy; remote
    hosts run it over SSH inside their exec checkout
    (~/CascadeProjects/chaba). Never raises: a probe that cannot run is
    data (``error``), not a crash.
    """
    if is_local(host):
        env = None
        if config_path:
            env = {**os.environ, "MCP_CONFIG": os.path.expanduser(config_path)}
        try:
            p = subprocess.run(
                [sys.executable, str(REPO / VERIFY_SCRIPT), "--json"],
                capture_output=True, text=True, timeout=PROBE_TIMEOUT,
                cwd=str(REPO), env=env)
            rc, out = p.returncode, p.stdout or ""
        except subprocess.TimeoutExpired:
            return {"ran": False, "error": f"probe timeout {PROBE_TIMEOUT}s"}
        except OSError as exc:
            return {"ran": False, "error": f"probe spawn failed: {exc}"}
    else:
        cmd = _REMOTE_PROBE_CMD
        if config_path:
            import shlex
            if config_path.startswith("~/"):
                cfg_expr = '"$HOME/"' + shlex.quote(config_path[2:])
            else:
                cfg_expr = shlex.quote(config_path)
            cmd = (
                'CO="$HOME/CascadeProjects/chaba"; '
                'if [ ! -f "$CO/scripts/verify-all-mcp-servers.py" ]; then '
                "printf '%s\\n' '" + _SKIP_PROBE_JSON + "'; "
                'else cd "$CO" && MCP_CONFIG=' + cfg_expr +
                ' timeout ' + str(PROBE_TIMEOUT) +
                ' python3 scripts/verify-all-mcp-servers.py --json; fi')
        rc, out = run_remote(host, cmd,
                             timeout=PROBE_TIMEOUT + 30)
        if rc == 124 and not out:
            return {"ran": False, "error": f"probe timeout {PROBE_TIMEOUT}s"}
    data = _parse_probe_json(out)
    if not isinstance(data, dict):
        tail = (out or "").strip()[-200:]
        return {"ran": False,
                "error": f"no JSON from probe (rc={rc}): {tail}"}
    servers = {}
    for name, res in (data.get("servers") or {}).items():
        if not isinstance(res, dict):
            continue
        entry = {"ok": bool(res.get("ok"))}
        for key in ("error", "tool_count", "status", "attempts"):
            if res.get(key) is not None:
                entry[key] = res[key]
        servers[str(name)] = entry
    return {
        "ran": True,
        "skipped": data.get("skipped"),
        "ok": data.get("ok"),
        "ok_count": data.get("ok_count"),
        "total": data.get("total"),
        "disabled": data.get("disabled") or [],
        "servers": servers,
        "error": None,
    }


def probe_failures(live: dict, declared: dict, expected) -> list:
    """In-scope declared servers that failed the live probe, sorted.

    Only servers declared for this host with an expected status count —
    the same gate missing-active uses. Failures on undeclared or
    retired/blocked servers stay in the artifact as data; the drift side
    is already covered by undeclared-configured / missing-active.
    """
    if not live or not live.get("ran") or live.get("skipped"):
        return []
    return sorted(
        name for name, res in (live.get("servers") or {}).items()
        if not res.get("ok")
        and name in declared
        and str(declared[name].get("status")) in expected)


def live_probe_findings(fleet: dict, host: str, live: dict,
                        declared: dict, expected, today: str) -> list:
    """live-probe-* findings for one host (stable IDs via make_finding)."""
    findings = []
    if not live:
        return findings
    if live.get("error"):
        findings.append(make_finding(
            fleet, host, "live-probe-error", "warn",
            f"live MCP probe could not run: {str(live['error'])[:160]}",
            [], today))
        return findings
    failing = probe_failures(live, declared, expected)
    if failing:
        findings.append(make_finding(
            fleet, host, "live-probe-fail", "warn",
            "in-scope declared servers failed the live "
            "initialize/tools-list probe",
            failing, today))
    return findings


def observation_config(ssot: dict) -> dict:
    return ssot.get("fleet_observation") or {}


def in_scope(fleet: dict, name: str, spec: dict, host: str) -> bool:
    """Evaluate a server's declared scope for a host.

    `per_host` is an implementation override applied by declared_for_host,
    not an inclusion filter. Treating it as a filter made every server with
    a single-host override (mcp-gpu, mcp-llama, mcp-weaviate) vanish from
    other agent lanes and manufacture false 'undeclared configured' findings.
    Use `scope: [host, ...]` to restrict a server to named hosts.

    Unknown or absent scope is a declaration bug: fail loudly so a bad
    SSOT edit cannot silently widen the expected set into false deltas.
    """
    model = fleet.get("scope_model") or {}
    if "scope" not in spec:
        raise ValueError(
            f"ssot.mcp.yml: server {name!r} has no scope "
            "(fleet_observation.scope_model requires one)")
    scope = spec["scope"]
    if isinstance(scope, list):
        applies = host in scope
    elif scope == "fleet":
        applies = True
    elif scope == "agent-lanes":
        applies = host in set(model.get("agent_lane_hosts") or [])
    else:
        raise ValueError(
            f"ssot.mcp.yml: server {name!r} has unsupported scope {scope!r}")
    return applies


def declared_for_host(ssot: dict, host: str) -> dict:
    """Declared server rows in scope for a host, with per_host overrides."""
    fleet = observation_config(ssot)
    rows = {}
    for name, spec in (ssot.get("servers") or {}).items():
        if not isinstance(spec, dict):
            continue
        if not in_scope(fleet, name, spec, host):
            continue
        row = dict(spec)
        override = (row.get("per_host") or {}).get(host)
        if isinstance(override, dict):
            row.update(override)
        elif override is not None:
            row["implementation"] = override
        rows[name] = {
            "status": str(row.get("status") or "unknown"),
            "implementation": redact(str(row.get("implementation") or "")),
            "transport": "http" if row.get("url") else (
                "stdio" if row.get("implementation") else "unknown"),
        }
    return rows


def finding_id(host: str, kind: str) -> str:
    """Stable across daily runs: one finding per host+kind, not per name set."""
    slug = re.sub(r"[^a-z0-9]+", "-", f"{host}-{kind}".lower()).strip("-")
    return f"mcp-{slug}"


def triage_for(fleet: dict, fid: str, today: str) -> dict:
    """Annotate a finding with human-owned triage; never write it back."""
    states = set(fleet.get("finding_states") or
                 ["open", "carded", "suppressed"])
    record = (fleet.get("finding_triage") or {}).get(fid) or {}
    state = str(record.get("state") or "open")
    if state not in states:
        raise ValueError(
            f"ssot.mcp.yml: finding {fid!r} has invalid triage state {state!r}")
    result = {"state": state, "reason": str(record.get("reason") or ""),
              "card": str(record.get("card") or ""),
              "by": str(record.get("by") or ""),
              "until": str(record.get("until") or "")}
    if state == "suppressed":
        if not result["reason"]:
            raise ValueError(
                f"ssot.mcp.yml: suppressed finding {fid!r} needs a reason")
        if result["until"] and result["until"] < today:
            result["state"] = "open"
            result["expired"] = True
    return result


def make_finding(fleet: dict, host: str, kind: str, severity: str,
                 detail: str, servers: list[str], today: str) -> dict:
    fid = finding_id(host, kind)
    return {"id": fid, "host": host, "kind": kind, "severity": severity,
            "detail": detail, "servers": sorted(servers),
            "triage": triage_for(fleet, fid, today)}


# --- L1 producer ------------------------------------------------------------

def produce_host(ssot: dict, host: str, force_local: bool = False,
                 probe: bool = True) -> dict:
    global is_local
    if force_local:
        real_is_local = is_local
        is_local = lambda h: True  # noqa: E731 - scoped override for this call
    try:
        return _produce_host(ssot, host, probe=probe)
    finally:
        if force_local:
            is_local = real_is_local


def _produce_host(ssot: dict, host: str, probe: bool = True) -> dict:
    fleet = observation_config(ssot)
    today = datetime.now().astimezone().date().isoformat()
    stamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
    configs, reachable = read_configs(host)
    procs = running_processes(host) if reachable else []
    declared = declared_for_host(ssot, host)
    configured = sorted({s for c in configs.values() for s in c["servers"]})

    missing = sorted(set(declared) - set(configured))
    extra = sorted(set(configured) - set(declared))
    # Only the statuses declared in SSOT are expected to be configured;
    # retired-*/blocked declarations are not findings.
    expected = set(fleet.get("expected_statuses") or ["operational"])
    active_declared = sorted(
        n for n, s in declared.items() if s["status"] in expected
    )
    missing_active = sorted(set(active_declared) - set(configured))

    findings = []
    if not reachable:
        status = "unreachable"
        summary = f"{host}: no config surfaces answered (SSH/probe failed)"
        # An unprobed host has no observed configuration — reporting its
        # servers as "missing" would be a false finding.
        missing_active = []
        findings.append(make_finding(
            fleet, host, "host-unreachable", "warn",
            "host did not answer its SSH/config probes; nothing observed",
            [], today))
    elif not configured:
        status = "no-config"
        summary = f"{host}: reachable, no MCP client configs present (0 configured)"
        # An infra host without agent configs is not a declaration drift:
        # global agent-lane entries are not expected there.
        missing_active = []
    elif missing_active:
        status = "delta"
        summary = (f"{host}: {len(configured)} configured, "
                   f"{len(missing_active)} in-scope active servers absent")
        findings.append(make_finding(
            fleet, host, "missing-active", "warn",
            "active servers declared in scope but absent from config surfaces",
            missing_active, today))
    elif not active_declared:
        status = "ok"
        summary = (f"{host}: {len(configured)} configured, no servers in scope "
                   "(informational — not an agent-lane host)")
    else:
        status = "ok"
        summary = (f"{host}: {len(configured)} configured, "
                   f"{len(active_declared)} in-scope active present")

    if reachable and extra:
        findings.append(make_finding(
            fleet, host, "undeclared-configured", "info",
            "configured on a client surface but not declared for this host",
            extra, today))

    # Live-call probe (card nesttools-mcp-health-verdict): the scheduled
    # fleet liveness verdict lives here — verify-all-mcp-servers.py
    # --json on the host's devin mcp_config.json surface. Unreachable
    # hosts are never probed; a probe that cannot run is recorded as
    # data (and a warn finding) rather than silently reading as "ok".
    live = live_probe(host) if (reachable and probe) else None
    if live is not None:
        findings += live_probe_findings(fleet, host, live, declared,
                                        expected, today)
        failing_expected = probe_failures(live, declared, expected)
        live_alert = bool(failing_expected) or bool(live.get("error"))
        if live_alert and status == "ok":
            status = "delta"
        if failing_expected:
            summary += (f"; {len(failing_expected)} in-scope server(s) "
                        "failed the live probe")
    probe_names = set((live or {}).get("servers") or {})
    unprobed_expected = sorted(
        n for n in active_declared
        if n in configured and n not in probe_names) \
        if live and live.get("ran") and not live.get("skipped") else []
    if live is None:
        live_art = {"ran": False,
                    "skipped": "host unreachable" if not reachable
                    else "probe disabled (--no-probe)"}
    else:
        live_art = dict(live)
    live_art["surface"] = "devin mcp_config.json"
    live_art["failing_expected"] = probe_failures(live, declared, expected) \
        if live else []
    live_art["unprobed_expected"] = unprobed_expected
    live_art = redact(live_art)

    scope = {
        "default": str((fleet.get("scope_model") or {}).get("default") or
                       "agent-lanes"),
        "agent_lane": host in set((fleet.get("scope_model") or {}).get(
            "agent_lane_hosts") or []),
        "declared_in_scope": len(declared),
        "active_in_scope": len(active_declared),
    }
    artifact = {
        "node": f"mcp-inventory/{host}",
        "host": host,
        "observed_at": now_iso(),
        "ssh_name": ssh_name(host),
        "scope": scope,
        "declared_count": len(declared),
        "active_declared": active_declared,
        "configured_count": len(configured),
        "configured": configured,
        "missing_declared": missing,
        "missing_active": missing_active,
        "undeclared_configured": extra,
        "findings": findings,
        "live_probe": live_art,
        "declared": declared,
        "configs": configs,
        "running_process_hints": procs,
        "status": status,
    }
    L1_DIR.mkdir(parents=True, exist_ok=True)
    art_path = L1_DIR / f"{host}-{stamp}.yml"
    art_path.write_text(yaml.safe_dump(redact(artifact), sort_keys=False,
                                       allow_unicode=True))

    meta_path = L1_DIR / f"meta.{host}.yml"
    write_meta(
        meta_path,
        node=f"mcp-inventory/{host}",
        layer="L1-producer",
        purpose="Observed MCP inventory, scoped declaration drift and triaged findings",
        generated_by=f"scripts/mcp-inventory.py --host {host}",
        status=status,
        summary=summary,
        sources=[str(art_path.relative_to(REPO)),
                 "docs/ssot/infrastructure/ssot.mcp.yml"],
        extra={
            "configured": len(configured),
            "declared": len(declared),
            "scope": scope,
            "missing_active": missing_active,
            "undeclared_configured": extra,
            "findings": findings,
            "live_probe": {
                "ran": bool(live_art.get("ran")),
                "skipped": live_art.get("skipped"),
                "error": live_art.get("error"),
                "ok": live_art.get("ok"),
                "ok_count": live_art.get("ok_count"),
                "total": live_art.get("total"),
                "failing_expected": live_art.get("failing_expected") or [],
                "unprobed_expected": live_art.get("unprobed_expected") or [],
            },
        },
    )
    append_timeline(f"mcp-inventory/{host}", "L1", status, summary,
                    ref=str(art_path.relative_to(REPO)))
    return artifact


# --- lane coverage (NestTools per-lane metric, card nesttools-lane-coverage-metric) --

def norm_tool_name(value) -> str:
    """Canonical comparison form: config keys use '-', surfaces use '_'."""
    return re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_")


def read_text_remote(host: str, path: str, timeout: int = 15):
    """cat a file on a host (local fast-path); None when absent/unreachable."""
    if is_local(host):
        p = Path(os.path.expanduser(path))
        try:
            return p.read_text(errors="replace")
        except OSError:
            return None
    rc, out = run_remote(host, "cat %s 2>/dev/null" % path, timeout=timeout)
    return out if rc == 0 and out.strip() else None


def surface_candidates(spec) -> list[tuple[str, str]]:
    """Declared lane surface -> (kind, value) observation candidates.

    Surfaces are '+'-joined name lists, sometimes with a parenthetical
    note ('host_status (staged drop ...)') or a repo path
    ('scripts/board/host_status.py <host> (CLI) or HTTP'). Anything that
    is neither a bare identifier nor a .py path is unobservable.
    """
    out = []
    for part in str(spec or "").split("+"):
        part = re.sub(r"\s*\(.*?\)", "", part).strip()
        if not part:
            continue
        m = re.search(r"([A-Za-z0-9_./-]+\.py)\b", part)
        if m:
            out.append(("path", m.group(1)))
        elif re.fullmatch(r"[A-Za-z0-9_.-]+", part):
            out.append(("name", part))
        else:
            out.append(("text", part))
    return out


def _ast_literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None


def ada_voice_names(provider_text: str, manifest_text: str):
    """Live ada-voice surface names from checkout file contents.

    Returns (builtin, guest, tools_d) name sets. Mirrors the AST approach
    of scripts/ada/tools-commands-catalog.py: a decl is a dict literal
    carrying literal 'name' + 'description' keys; dicts inside the
    CHABA_DECLARATIONS assignment span are the guest-scoped re-decls.
    tools_d names come from the manifest `tools:` keys (the registered
    drop-in surface).
    """
    builtin, guest = set(), set()
    try:
        tree = ast.parse(provider_text)
    except SyntaxError:
        tree = None
    if tree is not None:
        guest_spans = []
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "CHABA_DECLARATIONS"
                    for t in node.targets):
                guest_spans.append((node.lineno, node.end_lineno or node.lineno))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            name = desc = None
            for k, v in zip(node.keys, node.values):
                key = _ast_literal(k)
                if key == "name" and isinstance(_ast_literal(v), str):
                    name = _ast_literal(v)
                elif key == "description" and isinstance(_ast_literal(v), str):
                    desc = _ast_literal(v)
            if not (isinstance(name, str) and isinstance(desc, str)):
                continue
            if any(lo <= node.lineno <= hi for lo, hi in guest_spans):
                guest.add(name)
            else:
                builtin.add(name)
        # CHABA_ALLOW gates which builtin decls a guest session actually
        # gets; CHABA_DECLARATIONS re-declares the memory trio guest-scoped.
        allow = _chaba_allow(tree)
        if allow:
            guest |= allow
    tools_d = set()
    try:
        data = yaml.safe_load(manifest_text) or {}
        tools_d = {str(k) for k in (data.get("tools") or {})}
    except Exception:
        pass
    return builtin, guest, tools_d


def _chaba_allow(tree) -> set:
    """Evaluate CHABA_TOOLS | {...} -> the guest lane allowlist."""
    def eval_set(node, env):
        if isinstance(node, ast.Set):
            out = set()
            for elt in node.elts:
                v = _ast_literal(elt)
                if isinstance(v, str):
                    out.add(v)
            return out
        if isinstance(node, ast.Name):
            return set(env.get(node.id) or set())
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return eval_set(node.left, env) | eval_set(node.right, env)
        return set()

    env = {}
    wanted = {"CHABA_TOOLS", "CHABA_ALLOW"}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in wanted:
                env[target.id] = eval_set(node.value, env)
    return env.get("CHABA_ALLOW") or set()


def ada_mcp_tool_names(text: str) -> set:
    """@mcp.tool()-decorated def names in opencode/ada_mcp.py."""
    names = set()
    for m in re.finditer(
            r"@mcp\.tool[^)]*\)\s*\r?\n\s*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(",
            text or ""):
        names.add(m.group(1))
    return names


def _lane_cfg(ssot: dict) -> dict:
    return (observation_config(ssot).get("lane_coverage") or {})


def _ada_voice_target(ssot: dict):
    """(host, path) of the checkout whose tool surface is 'live'.

    Production ada-voice runs from idc03; ADA_VOICE_REPO overrides with a
    local checkout path for tests/offline runs.
    """
    local = os.environ.get("ADA_VOICE_REPO")
    if local:
        return None, local
    cfg = _lane_cfg(ssot)
    lane = cfg.get("ada_voice") or {}
    return (str(lane.get("host") or "idc03"),
            str(lane.get("path") or "~/CascadeProjects/ada-voice"))


def _read_checkout_file(host, path: str, rel: str):
    """Read <path>/<rel> from the ada-voice checkout (local or remote)."""
    if host is None:
        try:
            return (Path(os.path.expanduser(path)) / rel) \
                .read_text(errors="replace")
        except OSError:
            return None
    return read_text_remote(host, f"{path}/{rel}", timeout=20)


def observe_ada_voice_lanes(ssot: dict) -> dict:
    """Observed surface names for ada-voice / ada-dev / ada-voice-guest.

    The production checkout on idc03 is the live surface (tony-dell's is
    the edit point and can drift ahead/behind). ADA_VOICE_REPO reads a
    local checkout instead.
    """
    host, path = _ada_voice_target(ssot)
    manifest = _read_checkout_file(host, path, "backend/tools.d/manifest.yml")
    provider = _read_checkout_file(host, path, "backend/realtime_provider.py")
    if provider is None and manifest is None:
        return {"status": "unreachable",
                "note": f"ada-voice checkout unreadable at {host or path}"}
    builtin, guest, tools_d = ada_voice_names(provider or "", manifest or "")
    voice = builtin | tools_d
    return {
        "status": "ok",
        "host": host or "local",
        "path": path,
        "observed": {
            "ada-voice": voice,
            "ada-dev": voice,   # same code surface, separate deploy
            # guest sessions see CHABA_ALLOW builtin decls + the
            # CHABA_DECLARATIONS re-decls; tools.d tools are not in the
            # guest allowlist.
            "ada-voice-guest": guest,
        },
        "counts": {"builtin": len(builtin), "guest": len(guest),
                   "tools_d": len(tools_d)},
        "note": "tools.d manifest keys + realtime_provider declarations "
                "+ CHABA_ALLOW/CHABA_DECLARATIONS (guest)",
    }


def config_servers_detail(host: str, rel_path: str):
    """(present, {server: enabled}) for one MCP config file on one host.

    Tolerates the mcpServers/servers/mcp key drift like
    server_names_from_config, and honours explicit disabled/enabled:false
    entries — a disabled server is configured but not callable.
    """
    text = read_text_remote(host, rel_path, timeout=10)
    if text is None:
        return False, {}
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return True, {}
    node = None
    if isinstance(data, dict):
        for key in ("mcpServers", "servers", "mcp"):
            if isinstance(data.get(key), dict):
                node = data[key]
                break
    out = {}
    for name, spec in (node or {}).items():
        enabled = True
        if isinstance(spec, dict):
            if spec.get("disabled") or spec.get("enabled") is False:
                enabled = False
        out[str(name)] = enabled
    return True, out


def observe_devin_lane(ssot: dict) -> dict:
    """Enabled devin mcp_config.json servers, union over agent-lane hosts.

    Lane-level coverage is 'the lane can call it somewhere'; per-host
    presence is kept in per_host so host-vs-host gaps stay visible
    (per-host drift is already an L1 finding — this lane metric compares
    lanes, not hosts).
    """
    hosts = ((observation_config(ssot).get("scope_model") or {})
             .get("agent_lane_hosts") or [])
    per_host, observed = {}, set()
    for host in hosts:
        present, servers = config_servers_detail(host, CONFIG_PATHS["devin"])
        enabled = sorted(n for n, ok in servers.items() if ok)
        per_host[host] = {"present": present, "enabled": enabled}
        observed |= {norm_tool_name(n) for n in enabled}
    if not any(h["present"] for h in per_host.values()):
        return {"status": "unreachable",
                "note": "no agent-lane host answered its devin config",
                "per_host": per_host}
    return {"status": "ok", "per_host": per_host,
            "observed": observed,
            "note": "union of enabled servers across agent-lane hosts; "
                    "per-host gaps in per_host"}


def observe_ada_ocb_lane(ssot: dict, ada_voice: dict) -> dict:
    """ada-control bridge hosts (opencode.json) + ada_mcp.py tool defs."""
    bridge_hosts, per_host = [], {}
    for host in (ssot.get("hosts") or {}):
        present, servers = config_servers_detail(host, CONFIG_PATHS["opencode"])
        bridged = any(norm_tool_name(n) == "ada_control" and ok
                      for n, ok in servers.items())
        per_host[host] = {"present": present, "ada_control": bridged}
        if bridged:
            bridge_hosts.append(host)
    if not bridge_hosts:
        return {"status": "not-installed",
                "note": "no host carries an enabled ada-control bridge in "
                        "opencode.json",
                "per_host": per_host}
    if ada_voice.get("status") != "ok":
        return {"status": "unreachable",
                "note": "bridge live but the ada-voice checkout is "
                        "unreadable",
                "per_host": per_host}
    host, path = _ada_voice_target(ssot)
    text = _read_checkout_file(host, path, "opencode/ada_mcp.py")
    tools = ada_mcp_tool_names(text or "")
    observed = {norm_tool_name(n) for n in tools}
    observed.add("ada_control")  # the bridge server itself is a surface
    return {"status": "ok", "bridge_hosts": bridge_hosts,
            "per_host": per_host, "observed": observed,
            "tool_count": len(tools),
            "note": "tools from the production ada-voice checkout's "
                    "opencode/ada_mcp.py; bridge presence per opencode.json"}


def observe_antigravity_lane(ssot: dict, probe_live: bool = True) -> dict:
    """`agy` probe: absent everywhere = 'not installed', never a finding."""
    cfg_hosts = (_lane_cfg(ssot).get("antigravity_probe_hosts")
                 or list((ssot.get("hosts") or {}).keys()))
    probe = ('PATH="$HOME/.local/bin:$HOME/.gemini/antigravity/bin:$PATH" '
             'command -v agy >/dev/null 2>&1')
    installed, observed, per_host = [], set(), {}
    live_probe_failing, live_probe_errors = {}, {}
    for host in cfg_hosts:
        if is_local(host):
            has = subprocess.run(
                ["sh", "-c", probe],
                timeout=6).returncode == 0
        else:
            rc, _ = run_remote(host, probe, timeout=6)
            has = rc == 0
        names = []
        lp_summary = None
        if has:
            installed.append(host)
            _, servers = config_servers_detail(
                host, "~/.gemini/config/mcp_config.json")
            names = sorted(n for n, ok in servers.items() if ok)
            observed |= {norm_tool_name(n) for n in names}
            if probe_live and names:
                lp = live_probe(
                    host, config_path="~/.gemini/config/mcp_config.json")
                failing = []
                if lp.get("ran") and not lp.get("skipped") and not lp.get("error"):
                    enabled_set = set(names)
                    failing = sorted(
                        n for n, res in (lp.get("servers") or {}).items()
                        if not res.get("ok") and n in enabled_set)
                lp_summary = {
                    "ran": bool(lp.get("ran")),
                    "ok": lp.get("ok"),
                    "ok_count": lp.get("ok_count"),
                    "total": lp.get("total"),
                    "failing": failing,
                    "error": lp.get("error"),
                }
                if failing:
                    live_probe_failing[host] = failing
                elif lp.get("error"):
                    live_probe_errors[host] = lp["error"]
        per_host[host] = {"agy": has, "servers": names}
        if lp_summary is not None:
            per_host[host]["live_probe"] = lp_summary
    if not installed:
        return {"status": "not-installed",
                "note": "agy not installed on any probed host",
                "per_host": per_host}
    return {"status": "ok", "installed_hosts": installed,
            "per_host": per_host, "observed": observed,
            "live_probe_failing": live_probe_failing,
            "live_probe_errors": live_probe_errors,
            "note": "observed = ~/.gemini/config/mcp_config.json server keys "
                    "on hosts with agy (plus live initialize/tools-list probe)"}


def _row_verdict(row: dict, lane: str, observed_names) -> tuple[str, list]:
    """Classify one registry row for a lane.

    Returns (verdict, missing_parts): 'observed' | 'missing' | 'no-surface'.
    observed_names is a set of raw or normalized surface names — comparison
    normalizes both sides. A '+'-joined surface is covered only when every
    part is observed; 'path' candidates count when the repo file exists.
    """
    spec = (row.get("surfaces") or {}).get(lane)
    if spec is None:
        if lane in (row.get("agents") or []):
            return "no-surface", ["lane in agents: but no surfaces entry"]
        return "missing", []
    cands = surface_candidates(spec)
    if not cands:
        return "no-surface", [f"unparseable surface {spec!r}"]
    observed_n = {norm_tool_name(n) for n in observed_names}
    missing = []
    for kind, value in cands:
        if kind == "path":
            if not _repo_file_exists(value):
                missing.append(value)
        elif kind == "name":
            if norm_tool_name(value) not in observed_n:
                missing.append(value)
        else:
            missing.append(value)
    return ("missing" if missing else "observed"), missing


# Row statuses that expect a live surface; anything else (e.g. the
# intentionally-disabled mcp.google_home provider) is exempt from coverage.
EXPECTED_ROW_STATUSES = {"active", "operational"}


def _load_gen_mcp_config():
    """generate-mcp-config.py as a module — owns scope_includes_host."""
    path = REPO / "scripts" / "generate-mcp-config.py"
    spec = importlib.util.spec_from_file_location("gen_mcp_config", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def _devin_expected_hosts(value: str, lane_hosts: list, ssot: dict,
                          gmc) -> set:
    """agent_lane_hosts where devin surface `value` is expected to exist.

    Scope is declared per server key in ssot.mcp.yml `servers:` — the
    same resolution generate-mcp-config.py applies when it renders
    mcp_config.json. A surface with no servers entry (or no scope)
    defaults to every agent-lane host, preserving the union semantics
    the metric had before per-host reachability was considered.
    """
    cfg = (ssot.get("servers") or {}).get(value)
    scope = (cfg or {}).get("scope")
    if scope is None:
        return set(lane_hosts)
    return {h for h in lane_hosts
            if gmc.scope_includes_host(scope, h, ssot)}


def _row_verdict_devin(row: dict, lane: str, observed_names,
                       reachable_hosts: set, ssot: dict,
                       gmc) -> tuple[str, list]:
    """_row_verdict for the devin lane, reachability-aware.

    A name candidate whose declared scope expects it ONLY on agent-lane
    hosts that did not answer this run is unverifiable — it is neither
    missing nor observed (an offline workstation must not turn its
    scoped servers into false 'missing' rows; card
    mcp-devin-lane-coverage, 2026-12-19). When every candidate is
    unverifiable the row reports 'unobserved' and leaves the coverage
    denominator.
    """
    spec = (row.get("surfaces") or {}).get(lane)
    cands = surface_candidates(spec)
    if not cands:
        return "no-surface", [f"unparseable surface {spec!r}"]
    observed_n = {norm_tool_name(n) for n in observed_names}
    lane_hosts = ((observation_config(ssot).get("scope_model") or {})
                  .get("agent_lane_hosts") or [])
    missing, verifiable = [], False
    for kind, value in cands:
        if kind == "name":
            expected = _devin_expected_hosts(value, lane_hosts, ssot, gmc)
            if not (expected & reachable_hosts):
                continue
        verifiable = True
        if kind == "path":
            ok = _repo_file_exists(value)
        elif kind == "name":
            ok = norm_tool_name(value) in observed_n
        else:
            ok = False
        if not ok:
            missing.append(value)
    if not verifiable:
        return "unobserved", []
    return ("missing" if missing else "observed"), missing


def _row_expected(row: dict) -> bool:
    return str(row.get("status") or "active") in EXPECTED_ROW_STATUSES


def lane_coverage(ssot: dict) -> tuple[dict, list]:
    """Per-lane declared-vs-observed coverage over ssot.tools.yml rows."""
    registry = load_yaml_safe(SSOT_TOOLS)
    rows = registry.get("tools") or []
    lanes_cfg = _lane_cfg(ssot)
    floor = float(lanes_cfg.get("floor_pct") or 90)
    vocab = ((registry.get("vocab") or {}).get("agent_lanes") or {})
    fleet = observation_config(ssot)
    findings = []
    today = datetime.now().astimezone().date().isoformat()

    lane_rows = {
        lane: [r for r in rows
               if lane in (r.get("agents") or [])
               or lane in (r.get("surfaces") or {})]
        for lane in vocab
    }
    needed = {lane for lane, rs in lane_rows.items()
              if any(_row_expected(r) for r in rs)}

    # Observers run lazily — a lane with no expected rows (antigravity
    # today, devnest/future by design) costs no probes.
    observers = {}
    ada_voice = None
    if needed & {"ada-voice", "ada-dev", "ada-voice-guest", "ada-ocb"}:
        ada_voice = observe_ada_voice_lanes(ssot)
        for lane in ("ada-voice", "ada-dev", "ada-voice-guest"):
            if lane in needed:
                observers[lane] = ada_voice
    if "devin" in needed:
        observers["devin"] = observe_devin_lane(ssot)
    if "ada-ocb" in needed:
        observers["ada-ocb"] = observe_ada_ocb_lane(
            ssot, ada_voice or observe_ada_voice_lanes(ssot))
    if "antigravity" in needed:
        observers["antigravity"] = observe_antigravity_lane(ssot)

    result = {}
    for lane in vocab:
        rs = lane_rows[lane]
        exempt = sorted(n for n in (r.get("name") for r in rs
                                    if not _row_expected(r)) if n)
        expected_rows = [r for r in rs if _row_expected(r)]
        entry = {"declared": len(rs), "exempt": exempt, "observed": 0,
                 "coverage_pct": None, "missing": [], "no_surface": [],
                 "unobserved": [],
                 "status": "no-rows", "hosts": [], "note": ""}
        if not rs:
            entry["note"] = ("no registry rows — router/reserved plane "
                             "by design" if lane in ("devnest", "future")
                             else "no registry rows declared for this lane")
            result[lane] = entry
            continue
        if not expected_rows:
            entry["status"] = "exempt"
            entry["note"] = ("all declared rows are non-active status "
                             f"({', '.join(exempt)}) — excluded from floor")
            result[lane] = entry
            continue

        obs = observers.get(lane)
        if obs is None:
            entry["status"] = "no-observer"
            entry["note"] = "lane has rows but no observation source"
            result[lane] = entry
            findings.append(make_finding(
                fleet, lane, "lane-no-observer", "warn",
                f"{len(expected_rows)} expected rows but no live "
                "observation source",
                [r["name"] for r in expected_rows if r.get("name")], today))
            continue

        status = obs.get("status") or "ok"
        entry["status"] = status
        entry["hosts"] = (obs.get("bridge_hosts") or obs.get("installed_hosts")
                          or ([obs.get("host")] if obs.get("host") else [])
                          or sorted((obs.get("per_host") or {}).keys()))
        entry["note"] = obs.get("note") or ""
        if status in ("not-installed", "no-rows"):
            entry["note"] = entry["note"] or (
                "not installed on any probed host — excluded from floor")
            result[lane] = entry
            continue
        if status != "ok":
            result[lane] = entry
            findings.append(make_finding(
                fleet, lane, "lane-unreachable", "warn",
                f"observation failed ({status}) — {entry['note']}",
                [], today))
            continue

        lane_obs = obs.get("observed") or set()
        if isinstance(lane_obs, dict):
            lane_obs = lane_obs.get(lane) or set()
        missing, no_surface, covered = [], [], 0
        unobserved = []
        devin_gmc = None
        reachable_hosts = set()
        if lane == "devin":
            reachable_hosts = {
                h for h, d in (obs.get("per_host") or {}).items()
                if (d or {}).get("present")}
            devin_gmc = _load_gen_mcp_config()
        for row in expected_rows:
            if lane == "devin":
                verdict, _evidence = _row_verdict_devin(
                    row, lane, lane_obs, reachable_hosts, ssot, devin_gmc)
            else:
                verdict, _evidence = _row_verdict(row, lane, lane_obs)
            if verdict == "observed":
                covered += 1
            elif verdict == "unobserved":
                unobserved.append(row.get("name"))
            elif verdict == "no-surface":
                no_surface.append(row.get("name"))
                missing.append(row.get("name"))
            else:
                missing.append(row.get("name"))
        entry["observed"] = covered
        entry["missing"] = sorted(m for m in missing if m)
        entry["no_surface"] = sorted(n for n in no_surface if n)
        entry["unobserved"] = sorted(n for n in unobserved if n)
        denom = len(expected_rows) - len(unobserved)
        entry["coverage_pct"] = round(100.0 * covered / denom, 1) \
            if denom else None
        result[lane] = entry

        below_floor = (entry["coverage_pct"] is not None
                       and entry["coverage_pct"] < floor)
        if missing or below_floor:
            findings.append(make_finding(
                fleet, lane, "lane-coverage", "warn",
                f"coverage {entry['coverage_pct']}% "
                f"({covered}/{denom} expected rows), floor {floor:g}%"
                + (f"; missing: {', '.join(entry['missing'][:12])}"
                   + (" ..." if len(entry["missing"]) > 12 else "")
                   if entry["missing"] else "")
                + (f"; unobserved (expected hosts unreachable): "
                   f"{', '.join(entry['unobserved'][:12])}"
                   + (" ..." if len(entry["unobserved"]) > 12 else "")
                   if entry.get("unobserved") else ""),
                entry["missing"], today))

        if lane == "antigravity":
            lp_fail = obs.get("live_probe_failing") or {}
            lp_err = obs.get("live_probe_errors") or {}
            if lp_fail:
                entry["live_probe_failing"] = lp_fail
                all_failing = sorted(
                    {s for ss in lp_fail.values() for s in ss})
                findings.append(make_finding(
                    fleet, "antigravity", "live-probe-fail", "warn",
                    "antigravity live MCP probe failed on "
                    + ", ".join(sorted(lp_fail.keys())),
                    all_failing, today))
            elif lp_err:
                entry["live_probe_errors"] = lp_err
                findings.append(make_finding(
                    fleet, "antigravity", "live-probe-error", "warn",
                    "antigravity live MCP probe error on "
                    + ", ".join(sorted(lp_err.keys()))
                    + ": " + "; ".join(
                        f"{h}={str(e)[:100]}" for h, e in sorted(lp_err.items())),
                    [], today))
    return result, findings


def _repo_file_exists(rel: str) -> bool:
    """A surface naming a repo path counts as observed when the file exists."""
    rel = rel.lstrip("/")
    if not ("/" in rel or rel.endswith(".py")):
        return False
    return (REPO / rel).exists()


# --- L2 rollup --------------------------------------------------------------

def consolidate(ssot: dict) -> dict:
    hosts = list((ssot.get("hosts") or {}).keys())
    rows = []
    for host in hosts:
        meta = load_yaml_safe(L1_DIR / f"meta.{host}.yml")
        if not meta:
            continue
        extra = meta.get("extra") or {}
        rows.append({
            "host": host,
            "status": meta.get("status", "missing"),
            "summary": meta.get("summary", ""),
            "generated_at": meta.get("generated_at", ""),
            "configured": extra.get("configured", 0),
            "declared": extra.get("declared", 0),
            "scope": extra.get("scope") or {},
            "missing_active": extra.get("missing_active") or [],
            "findings": extra.get("findings") or [],
            "live": extra.get("live_probe") or {},
        })

    registry = load_yaml_safe(REPO / "docs" / "ssot" / "infrastructure"
                              / "ssot.reports.yml")
    node = next((n for n in (registry.get("nodes") or [])
                 if n.get("id") == "mcp-fleet"), {})
    inputs = inputs_snapshot(node, registry)

    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    findings = [f for r in rows for f in r["findings"]]

    # Lane coverage (card nesttools-lane-coverage-metric): declared
    # ssot.tools.yml rows vs each agent lane's live surface.
    lanes, lane_findings = lane_coverage(ssot)
    findings += lane_findings

    triage_counts = {}
    for f in findings:
        state = str((f.get("triage") or {}).get("state") or "open")
        triage_counts[state] = triage_counts.get(state, 0) + 1
    drift = [r for r in rows if r["status"] in ("delta", "unreachable", "error")]
    # "no-config" is informational: the host answered but runs no agent lane.
    # live-probe-* findings are the scheduled liveness verdict — they flip
    # the rollup to delta exactly like drift does (card
    # nesttools-mcp-health-verdict).
    live_alerts = [f for f in findings
                   if str(f.get("kind") or "").startswith("live-probe-")]
    status = "delta" if (drift or lane_findings or live_alerts) else "ok"
    lane_bits = ", ".join(
        f"{lane} {e['coverage_pct']}%"
        for lane, e in lanes.items() if e.get("coverage_pct") is not None)
    headline = (f"{len(rows)} hosts observed; "
                f"{len(drift)} with findings "
                f"({', '.join(f'{k}={v}' for k, v in sorted(counts.items()))}); "
                f"{len(findings)} findings "
                f"({', '.join(f'{k}={v}' for k, v in sorted(triage_counts.items()))})"
                + (f"; lanes: {lane_bits}" if lane_bits else ""))

    fleet = observation_config(ssot)
    model = fleet.get("scope_model") or {}
    agent_lanes = ", ".join(model.get("agent_lane_hosts") or []) or "none"
    named = ", ".join(
        f"{name} -> {','.join(spec['scope'])}"
        for name, spec in (ssot.get("servers") or {}).items()
        if isinstance(spec, dict) and isinstance(spec.get("scope"), list)
    ) or "none"
    expected = ", ".join(fleet.get("expected_statuses") or []) or "none"

    generated_at = now_iso()
    md = ["# Fleet MCP Inventory Report", "",
          f"_Generated: {generated_at}_  ",
          "_Source: scripts/mcp-inventory.py --consolidate (SSOT: ssot.mcp.yml)_",
          "", "## Headline", "", headline, "",
          "## Scope model", "",
          f"- Default scope: `{model.get('default') or 'agent-lanes'}`; "
          f"agent-lane hosts: `{agent_lanes}`.",
          f"- Named-host exceptions: `{named}`.",
          f"- Expected declaration statuses: `{expected}`; other statuses "
          "(retired/blocked) are never counted as missing.",
          "",
          "## Per-host state", "",
          "| Host | Status | Configured | In scope | Summary |",
          "|---|---|---:|---:|---|"]
    wiki = ["= Fleet MCP Inventory Report =", "",
            f"_Generated: {generated_at}_", "",
            "Source: <code>scripts/mcp-inventory.py --consolidate</code> "
            "(SSOT: <code>ssot.mcp.yml</code>).", "",
            "== Headline ==", "", headline, "",
            "== Scope model ==", "",
            f"* Default scope: <code>{model.get('default') or 'agent-lanes'}</code>; "
            f"agent-lane hosts: <code>{agent_lanes}</code>.",
            f"* Named-host exceptions: <code>{named}</code>.",
            f"* Expected declaration statuses: <code>{expected}</code>; other "
            "statuses (retired/blocked) are never counted as missing.", "",
            "== Per-host state ==", "",
            '{| class="wikitable"',
            "! Host !! Status !! Configured !! In scope !! Summary"]
    for r in rows:
        in_scope_n = (r["scope"] or {}).get("active_in_scope", 0)
        md.append(f"| {r['host']} | {r['status']} | {r['configured']} | "
                  f"{in_scope_n} | {r['summary']} |")
        wiki.append("|-")
        wiki.append(f"| {r['host']} || {r['status']} || {r['configured']} "
                    f"|| {in_scope_n} || {r['summary']}")
    wiki.append("|}")

    lane_floor = float((_lane_cfg(ssot).get("floor_pct") or 90))
    md += ["", "## Lane coverage", "",
           "Declared `ssot.tools.yml` rows vs each agent lane's live "
           f"surface; floor {lane_floor:g}%. Lanes reported "
           "'not-installed'/'no-rows' are excluded from the floor. "
           "Lane coverage is union-across-hosts for multi-host lanes — "
           "per-host gaps stay visible in the L1 findings above. A row "
           "whose devin surface is scoped only to unreachable agent-lane "
           "hosts reports 'unobserved' — excluded from the denominator, "
           "never counted missing.", "",
           "| Lane | Status | Declared | Observed | Coverage | Missing |",
           "|---|---|---:|---:|---:|---|"]
    wiki += ["", "== Lane coverage ==", "",
             "Declared <code>ssot.tools.yml</code> rows vs each agent "
             f"lane's live surface; floor {lane_floor:g}%. Lanes reported "
             "'not-installed'/'no-rows' are excluded from the floor. "
             "Lane coverage is union-across-hosts for multi-host lanes. "
             "A devin row scoped only to unreachable agent-lane hosts "
             "reports 'unobserved' — excluded from the denominator, "
             "never counted missing.", "",
             '{| class="wikitable"',
             "! Lane !! Status !! Declared !! Observed !! Coverage !! Missing"]
    for lane, e in lanes.items():
        pct = (f"{e['coverage_pct']}%" if e.get("coverage_pct") is not None
               else "—")
        miss = e.get("missing") or []
        missing = (", ".join(miss[:10])
                   + (f" +{len(miss) - 10} more" if len(miss) > 10 else "")
                   ) if miss else "—"
        unobs = e.get("unobserved") or []
        if unobs:
            missing += (" (+unobserved: "
                        + ", ".join(unobs[:6])
                        + (f" +{len(unobs) - 6} more"
                           if len(unobs) > 6 else "")
                        + ")")
        note = f" ({e['note']})" if e.get("note") and \
            e.get("status") in ("not-installed", "no-rows", "unreachable") else ""
        declared = (f"{e['declared']} ({len(e.get('exempt') or [])} exempt)"
                    if e.get("exempt") else str(e["declared"]))
        md.append(f"| {lane} | {e['status']}{note} | {declared} | "
                  f"{e['observed']} | {pct} | {missing} |")
        wiki.append("|-")
        wiki.append(f"| {lane} || {e['status']}{note} || {declared} "
                    f"|| {e['observed']} || {pct} || {missing}")
    wiki.append("|}")

    md += ["", "## Live-call probe", "",
           "Per-host `verify-all-mcp-servers.py --json` — MCP "
           "initialize + tools/list against the host's devin "
           "`mcp_config.json` surface, run by this producer. This is the "
           "scheduled fleet liveness verdict (card "
           "nesttools-mcp-health-verdict); the ansible "
           "audit-mcp-verify playbook runs the same probe for manual "
           "ad-hoc checks only. Failures on in-scope declared servers "
           "surface as `live-probe-*` findings; `unprobed` counts "
           "expected servers configured only on non-devin surfaces.",
           "",
           "| Host | Probe | OK | Failing (in-scope) | Unprobed |",
           "|---|---|---:|---|---:|"]
    wiki += ["", "== Live-call probe ==", "",
             "Per-host <code>verify-all-mcp-servers.py --json</code> — MCP "
             "initialize + tools/list against the host's devin "
             "<code>mcp_config.json</code> surface, run by this producer. "
             "This is the scheduled fleet liveness verdict (card "
             "nesttools-mcp-health-verdict). Failures on in-scope "
             "declared servers surface as <code>live-probe-*</code> "
             "findings.", "",
             '{| class="wikitable"',
             "! Host !! Probe !! OK !! Failing (in-scope) !! Unprobed"]
    for r in rows:
        lv = r.get("live") or {}
        if lv.get("error"):
            probe_state = f"error ({str(lv['error'])[:60]})"
            ok_s = fail_s = unprobed_s = "—"
        elif lv.get("skipped") or not lv.get("ran"):
            probe_state = (f"skipped ({lv.get('skipped') or 'not run'})"
                           if lv.get("skipped") else "not probed")
            ok_s = fail_s = unprobed_s = "—"
        else:
            lv_ok = lv.get("ok")
            if lv_ok is None and lv.get("total") is not None:
                lv_ok = lv.get("ok_count") == lv.get("total")
            probe_state = "ok" if lv_ok else "degraded"
            ok_s = f"{lv.get('ok_count')}/{lv.get('total')}"
            fail_s = ", ".join(lv.get("failing_expected") or []) or "—"
            unprobed_s = str(len(lv.get("unprobed_expected") or []))
        md.append(f"| {r['host']} | {probe_state} | {ok_s} | {fail_s} "
                  f"| {unprobed_s} |")
        wiki.append("|-")
        wiki.append(f"| {r['host']} || {probe_state} || {ok_s} || {fail_s} "
                    f"|| {unprobed_s}")
    wiki.append("|}")

    md += ["", "## Findings", "",
           "Triage state is human-owned in ssot.mcp.yml "
           "(open | carded | suppressed); producers only annotate it.", ""]
    wiki += ["", "== Findings ==", "",
             "Triage state is human-owned in <code>ssot.mcp.yml</code> "
             "(open | carded | suppressed); producers only annotate it.", ""]
    if findings:
        for f in findings:
            t = f.get("triage") or {}
            state = str(t.get("state") or "open")
            sev = str(f.get("severity") or "info")
            servers = ", ".join(f.get("servers") or []) or "none"
            tail = ""
            if t.get("card"):
                tail += f"; card: {t['card']}"
            if t.get("reason"):
                tail += f"; reason: {t['reason']}"
            if t.get("until"):
                tail += f"; until: {t['until']}"
            if t.get("expired"):
                tail += "; suppression expired -> open"
            md.append(f"- `{f['id']}` — **{state}**/{sev} — {f['host']}: "
                      f"{f['detail']} — servers: `{servers}`{tail}")
            wiki.append(f"* <code>{f['id']}</code> — '''{state}'''/{sev} — "
                        f"{f['host']}: {f['detail']} — servers: "
                        f"<code>{servers}</code>{tail}")
    else:
        md.append("_No findings in this run._")
        wiki.append("_No findings in this run._")

    L2_DIR.mkdir(parents=True, exist_ok=True)
    art = L2_DIR / "MCP-FLEET-REPORT.md"
    art.write_text("\n".join(md) + "\n")
    wiki_art = L2_DIR / "MCP-FLEET-REPORT.wiki"
    wiki_art.write_text("\n".join(wiki) + "\n")
    write_meta(
        L2_DIR / "meta.yml",
        node="mcp-fleet",
        layer="L2-domain",
        purpose="Cross-host MCP inventory drift, scoped declarations and triaged findings",
        generated_by="scripts/mcp-inventory.py --consolidate",
        status=status,
        summary=headline,
        sources=[str(a.relative_to(REPO)) for a in
                 sorted(L1_DIR.glob("*.yml")) if a.name.startswith("meta.")],
        children=[f"mcp-inventory/{h}" for h in hosts],
        inputs_at=inputs,
        extra={"hosts": len(rows), "counts": counts,
               "triage_counts": triage_counts,
               "lanes": lanes,
               "lane_floor_pct": lane_floor,
               "live_probe": {
                   "hosts_ran": sum(1 for r in rows
                                    if (r.get("live") or {}).get("ran")
                                    and not (r.get("live") or {}).get("skipped")),
                   "hosts_skipped": sum(1 for r in rows
                                        if (r.get("live") or {}).get("skipped")),
                   "hosts_error": sum(1 for r in rows
                                      if (r.get("live") or {}).get("error")),
                   "failing": {
                       r["host"]: (r["live"].get("failing_expected") or [])
                       for r in rows
                       if (r.get("live") or {}).get("failing_expected")},
               },
               "finding_ids": [f["id"] for f in findings],
               # Full finding objects (id/kind/severity/detail/servers/
               # triage) — the consumer scripts/mcp-fleet-findings.py
               # (card nesttools-fleet-findings-triage-loop) reads this
               # to act on open findings; ids alone carry no severity.
               "findings": findings,
               "chars": len("\n".join(md))},
    )
    append_timeline("mcp-fleet", "L2", status, headline,
                    ref=str(art.relative_to(REPO)))
    return {"status": status, "summary": headline, "hosts": len(rows)}


def load_yaml_safe(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}


# --- Reports: publication ---------------------------------------------------
# board-api is the only mutation door; no wiki credentials are read here.
# A stable wiki_title means the daily job UPDATES one Reports: page instead
# of spawning a new page each run. The board sink also records the event on
# the coordination card as an audit trail. Infrastructure: host pages go
# through POST /wiki/page — that prefix is allowlisted there since card
# wiki-page-door-infrastructure-namespace.
BOARD_API = os.environ.get(
    "BOARD_API_URL", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
WIKI_TITLE = os.environ.get(
    "MCP_FLEET_WIKI_TITLE", "Reports:Fleet-MCP-Inventory")
CARD_ID = os.environ.get(
    "MCP_FLEET_CARD_ID", "fleet-mcp-inventory-report-wiki-edu")


def publish_report() -> dict:
    """Upsert the L2 report into Reports: via POST /publish."""
    wiki_path = L2_DIR / "MCP-FLEET-REPORT.wiki"
    if not wiki_path.exists():
        raise RuntimeError("run --consolidate before --publish")
    meta = load_yaml_safe(L2_DIR / "meta.yml") or {}
    payload = {
        "kind": "report",
        "title": "Fleet MCP inventory",
        "source": "mcp-inventory",
        "from": "mcp-inventory",
        "body": wiki_path.read_text(encoding="utf-8"),
        "card": CARD_ID,
        "visibility": "private",
        "confidence": "observed",
        "sinks": ["wiki-reports", "board"],
        "meta": {
            "wiki_title": WIKI_TITLE,
            "report_type": "MCP Fleet Inventory",
            "period": "current",
            "format": "wikitext",
            "status": "current",
            "updated": str(meta.get("generated_at") or "")[:10],
            "source_key": "mcp-fleet",
        },
    }
    req = urllib.request.Request(
        f"{BOARD_API}/publish",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"board-api /publish -> {e.code}: "
                           f"{e.read()[:300].decode('utf-8', 'replace')}")
    receipts = result.get("receipts") or {}
    failures = {n: r for n, r in receipts.items()
                if isinstance(r, dict) and r.get("status") in
                ("queued", "skipped", "suppressed")}
    return {"event_id": result.get("event_id"), "deduped": result.get("deduped"),
            "receipts": receipts, "failures": failures,
            "message": result.get("message", "")}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", help="observe one host (matches ssot.mcp.yml key)")
    ap.add_argument("--all", action="store_true", help="observe every declared host")
    ap.add_argument("--consolidate", action="store_true", help="render L2 fleet report")
    ap.add_argument("--publish", action="store_true",
                    help="upsert the rendered report into Reports: via board-api")
    ap.add_argument("--local", action="store_true",
                    help="read local config paths even for another host name")
    ap.add_argument("--no-probe", action="store_true",
                    help="skip the live-call probe (verify-all-mcp-servers.py) "
                         "for quick drift-only runs")
    args = ap.parse_args()
    if not (args.host or args.all or args.consolidate or args.publish):
        ap.error("give --host, --all, --consolidate and/or --publish")

    ssot = load_yaml_safe(SSOT_MCP)
    hosts = list((ssot.get("hosts") or {}).keys())
    if args.host and args.host not in hosts:
        ap.error(f"unknown host {args.host!r}; declared: {', '.join(hosts)}")

    if args.host or args.all:
        targets = hosts if args.all else [args.host]
        for h in targets:
            art = produce_host(ssot, h, force_local=args.local,
                               probe=not args.no_probe)
            print(f"{h}: {art['status']} — {len(art['configured'])} configured "
                  f"({len(art['missing_active'])} active declared missing)")
    if args.consolidate:
        result = consolidate(ssot)
        print(f"mcp-fleet: {result['status']} — {result['summary']}")
    if args.publish:
        res = publish_report()
        print(f"Reports: upsert {res['event_id']} "
              f"(deduped={res['deduped']}): {res['message']}")
        for name, receipt in res["receipts"].items():
            print(f"  {name}: {receipt.get('status')} "
                  f"{receipt.get('ref') or receipt.get('reason') or ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
