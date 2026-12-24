#!/usr/bin/env python3
"""parity-scorecard.py — NestTools parity scorecard (card nesttools-parity-bench).

Measures whether every agent lane reaches the NestTools catalog
(docs/ssot/infrastructure/ssot.tools.yml) equally, on three axes:

  coverage     — % of catalog rows reachable per lane: declared surface
                 (agents:/surfaces: fields) vs live probe (ada /api/tools,
                 ada_mcp @mcp.tool decls, devin mcp_config.json, agy mcp list)
  parity       — same canonical task per lane reaches the same backend with
                 equivalent policy-gate behavior (evals/nesttools-parity/
                 fixtures.yml; voice lanes probed via /api/tools/call,
                 ada-ocb via direct bridge-function calls, devin via the
                 same HTTP doors it uses in production)
  utilization  — tool-call census per lane from real logs (ada-voice
                 call-logs jsonl, ada-control calls.jsonl, devin
                 sessions.db tool_call_state, agy/opencode where present)

Usage:
  parity-scorecard.py run [--date YYYY-MM-DD] [--window-days N]
                          [--skip-parity] [--skip-util] [--lanes a,b]
  parity-scorecard.py coverage|parity|utilization|report   (individual stages)

Outputs reports/nesttools-parity/<date>.{json,md} + meta.yml.
Remote probes are read-only except fixture writes confined to the bench
card's own comms / bench-marked artifacts (see fixtures.yml header).
"""
from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from lib.report import write_meta, now_iso  # noqa: E402

TOOLS_YML = REPO / "docs/ssot/infrastructure/ssot.tools.yml"
FIXTURES_YML = REPO / "evals/nesttools-parity/fixtures.yml"
OUT_DIR = REPO / "reports/nesttools-parity"

# Lane -> probe hosts. Voice lanes run the same ada-voice code surface but
# on different hosts/ports; per-lane units differ by host + bind addr +
# env file (keys stay remote). ada-dev migrated idc03 -> tony-omen
# 2026-11-18 (SYS-0151); the idc03 twin was stop+disabled 2026-11-27
# (OPS-1511 swap reclaim) — probing idc03:8005 scores a dead lane.
ADA_HOST = "idc03"           # canonical checkout + prod lanes + decl probes
ADA_UNITS = {
    "ada-voice": {"port": 8002, "env": "ada-ha-tony.env"},   # ada-ha-tony
    "ada-dev": {"host": "tony-omen", "bind": "100.75.102.88",
                "port": 8005, "env": "ada-dev.env"},          # ada-dev
}
OCB_HOST = "idc03"           # canonical ada-voice checkout (opencode/ada_mcp.py)
AGY_HOST = "mn01"
DEVIN_HOSTS = ["con01", "tony_omen", "tony_dell", "idc02", "idc03", "mn01",
               "tony-macbook"]
OCB_LOG_HOSTS = ["idc02", "tony-dell", "idc03", "tony-omen"]
ALL_LANES = ["ada-voice", "ada-dev", "ada-voice-guest", "ada-ocb",
             "devin", "antigravity"]
BENCH_CARD = "nesttools-parity-bench"
BOARD_API = "https://idc03.taila0626a.ts.net:10000"
MDDB_HEALTH = "http://100.102.134.91:11023/health"
HA_BASE = "https://tony-omen.taila0626a.ts.net:8123"

SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
       "-o", "StrictHostKeyChecking=accept-new"]


# ---------------------------------------------------------------- helpers

_SSH_BANNER_RE = re.compile(
    r"^(Authorized access only|All activity may be monitored)")


def ssh_run(host: str, cmd: str, timeout: int = 30) -> tuple[int, str]:
    """Run a read-only remote command; return (rc, stdout). Never raises.
    Strips the fleet SSH banner lines that pollute stdout."""
    try:
        p = subprocess.run(SSH + [host.replace("_", "-"), cmd],
                           capture_output=True, text=True, timeout=timeout)
        out = "\n".join(ln for ln in (p.stdout or "").splitlines()
                        if not _SSH_BANNER_RE.match(ln.strip()))
        err = "\n".join(ln for ln in (p.stderr or "").splitlines()
                        if not _SSH_BANNER_RE.match(ln.strip()))
        return p.returncode, out + (("\n" + err) if err else "")
    except Exception as exc:  # timeout / unreachable
        return 124, f"PROBE_ERROR: {exc}"


def ssh_python(host: str, script: str, args: str = "",
               timeout: int = 60) -> tuple[int, str]:
    """Pipe a python script to `python3 -` on a remote host."""
    p = subprocess.run(SSH + [host.replace("_", "-"), f"python3 - {args}"],
                       input=script, capture_output=True, text=True,
                       timeout=timeout)
    return p.returncode, (p.stdout or "") + ("\n" + p.stderr if p.stderr else "")


def http_json(method: str, url: str, body: dict | None = None,
              timeout: int = 30, headers: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {"http": r.status, "ok": 200 <= r.status < 300,
                    "body": json.loads(r.read() or b"{}")}
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return {"http": e.code, "ok": False, "body": payload,
                "error": f"HTTP {e.code}"}
    except Exception as exc:
        return {"http": 0, "ok": False, "body": {}, "error": str(exc)}


def load_catalog() -> dict:
    return yaml.safe_load(TOOLS_YML.read_text())


def load_fixtures() -> dict:
    return yaml.safe_load(FIXTURES_YML.read_text())


def lane_declared(catalog: dict) -> dict[str, set[str]]:
    """lane -> set of canonical row names declared reachable."""
    out: dict[str, set[str]] = {l: set() for l in ALL_LANES}
    for row in catalog.get("tools", []):
        for lane in row.get("agents") or []:
            if lane in out:
                out[lane].add(row["name"])
    return out


def surface_maps(catalog: dict) -> dict[str, dict[str, str]]:
    """lane -> {exposed surface name -> canonical row name}."""
    out: dict[str, dict[str, str]] = {l: {} for l in ALL_LANES}
    for row in catalog.get("tools", []):
        for lane, surf in (row.get("surfaces") or {}).items():
            if lane in out:
                # surfaces may carry "a+b" compound names — split them
                for part in re.split(r"[+,\s]+", str(surf)):
                    if part:
                        out[lane][part] = row["name"]
    return out


# ------------------------------------------------------------- live probes

def _unit_host(unit: dict) -> str:
    return unit.get("host", ADA_HOST)


def _unit_bind(unit: dict) -> str:
    return unit.get("bind", "127.0.0.1")


def probe_ada_tools(unit: dict) -> tuple[set[str], str]:
    """Live tool names from an ada-voice unit's /api/tools (key stays remote)."""
    port, env = unit["port"], unit["env"]
    bind = _unit_bind(unit)
    cmd = (
        f"set -a; . \"$HOME/.config/secrets/{env}\"; set +a; "
        f"curl -sS -m 25 http://{bind}:{port}/api/tools "
        f'-H "x-api-key: $ADA_API_KEY"'
    )
    rc, out = ssh_run(_unit_host(unit), cmd, timeout=40)
    if rc != 0:
        return set(), f"probe failed rc={rc}: {out[:200]}"
    try:
        # banner/other lines may precede the JSON payload — decode from {
        dec = json.JSONDecoder()
        text = out[out.index("{"):]
        obj, _ = dec.raw_decode(text)
        return set(obj.get("tools", [])), "ok"
    except Exception as exc:
        return set(), f"unparseable: {exc} :: {out[:200]}"


# ToolRunner public methods that /api/tools lists via dir() but that are
# confirm-gate/audit plumbing, not agent tools — no model declaration,
# no tools.d module, no _ALIASES target (verified 2026-12-06 against
# tool_runner/__init__.py: pending_confirm/confirmation_audit/
# policy_identity back the confirmation flow only).
_ADA_RUNNER_INTERNAL = frozenset({
    "pending_confirm", "confirmation_audit", "policy_identity",
})


def probe_ada_builtin_decls() -> tuple[set[str], str]:
    """Model-declared builtin tool names from realtime_provider.py.

    /api/tools only lists dir(tool_runner) + the tools.d registry —
    native declarations with no ToolRunner method (e.g.
    set_facial_expression) are invisible to it. Mirrors
    mcp-inventory.ada_voice_names: dict literals carrying literal
    'name' + 'description' keys, excluding the CHABA_DECLARATIONS
    guest-scoped span."""
    py = r'''
import ast, json

def lit(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None

path = '/home/tony/CascadeProjects/ada-voice/backend/realtime_provider.py'
src = open(path).read()
names = set()
guest_spans = []
try:
    tree = ast.parse(src)
except SyntaxError:
    tree = None
if tree is not None:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == 'CHABA_DECLARATIONS'
                for t in node.targets):
            guest_spans.append((node.lineno, node.end_lineno or node.lineno))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        name = desc = None
        for k, v in zip(node.keys, node.values):
            key, val = lit(k), lit(v)
            if key == 'name' and isinstance(val, str):
                name = val
            elif key == 'description' and isinstance(val, str):
                desc = val
        if not (isinstance(name, str) and isinstance(desc, str)):
            continue
        if any(lo <= node.lineno <= hi for lo, hi in guest_spans):
            continue
        names.add(name)
print(json.dumps({'names': sorted(names)}))
'''
    rc, out = ssh_python(ADA_HOST, py, timeout=60)
    if rc != 0:
        return set(), f"probe failed: {out[:200]}"
    try:
        dec = json.JSONDecoder()
        obj, _ = dec.raw_decode(out[out.index("{"):])
        return set(obj.get("names", [])), "ok"
    except Exception as exc:
        return set(), f"unparseable: {exc} :: {out[:200]}"


def probe_ada_guest() -> tuple[set[str], str]:
    """Guest surface = CHABA_ALLOW names (canonical decls filtered to the
    guest allowlist) UNION CHABA_DECLARATIONS names (guest-scoped
    re-declarations of the memory trio). Pure-regex extraction — the file
    is large and ast.literal_eval breaks on non-literal decl values."""
    py = r'''
import json, re
path = '/home/tony/CascadeProjects/ada-voice/backend/realtime_provider.py'
src = open(path).read()

def strings(seg):
    return set(re.findall(r'"([A-Za-z_][A-Za-z0-9_]*)"', seg))

names = set()
notes = []

# CHABA_TOOLS = {"a", "b", ...}
m = re.search(r'CHABA_TOOLS\s*=\s*\{(.*?)\}', src, re.S)
if m:
    names |= strings(m.group(1))
else:
    notes.append("CHABA_TOOLS not found")

# CHABA_ALLOW = CHABA_TOOLS | { ... }  (allowlist superset)
m = re.search(r'CHABA_ALLOW\s*=\s*CHABA_TOOLS\s*\|\s*\{(.*?)\}', src, re.S)
if m:
    names |= strings(m.group(1))
else:
    notes.append("CHABA_ALLOW not found")

# CHABA_DECLARATIONS = [ {...}, ... ] — bracket-walk to the matching ']'
m = re.search(r'^CHABA_DECLARATIONS\s*=\s*\[', src, re.M)
if m:
    i = src.index('[', m.start())
    depth, end = 0, None
    for j in range(i, len(src)):
        if src[j] == '[':
            depth += 1
        elif src[j] == ']':
            depth -= 1
            if depth == 0:
                end = j
                break
    seg = src[i:end + 1] if end else src[i:i + 200000]
    # only decl-level "name": "<tool>" pairs — schema property names map to
    # dicts, not strings, so they can't false-positive here
    names |= set(re.findall(
        r'"name"\s*:\s*"([A-Za-z_][A-Za-z0-9_]*)"', seg))
else:
    notes.append("CHABA_DECLARATIONS not found")

print(json.dumps({"names": sorted(names), "note": "; ".join(notes) or None}))
'''
    rc, out = ssh_python(ADA_HOST, py, timeout=40)
    if rc != 0:
        return set(), f"probe failed: {out[:200]}"
    try:
        dec = json.JSONDecoder()
        obj, _ = dec.raw_decode(out[out.index("{"):])
        note = obj.get("note")
        return set(obj.get("names", [])), note or "ok"
    except Exception as exc:
        return set(), f"unparseable: {exc} :: {out[:200]}"


def probe_ada_ocb() -> tuple[set[str], str]:
    """Live ada-ocb surface = @mcp.tool function names in opencode/ada_mcp.py,
    plus the ada-control bridge server itself when an ocb host's
    opencode.json enables it — mirrors
    mcp-inventory.observe_ada_ocb_lane (`observed.add("ada_control")`:
    the bridge provider row counts itself as a surface)."""
    cmd = (
        "grep -n '@mcp.tool' -A1 "
        "/home/tony/CascadeProjects/ada-voice/opencode/ada_mcp.py "
        "| grep 'def ' | sed 's/.*def \\([a-zA-Z_]*\\).*/\\1/' | sort -u"
    )
    rc, out = ssh_run(OCB_HOST, cmd, timeout=30)
    if rc != 0:
        return set(), f"probe failed rc={rc}: {out[:200]}"
    names = {ln.strip() for ln in out.splitlines() if ln.strip()}
    bridged = _ocb_bridge_hosts()
    if bridged:
        # the provider row (mcp.ada_control, surface ada_control) counts
        # itself live when the bridge is actually wired in opencode.json
        names.add("ada_control")
        note = ("ok (ada-control bridge enabled on "
                + ", ".join(bridged) + ")")
    else:
        note = "ok (no enabled ada-control in probed opencode.json hosts)"
    return names, note


_OCB_BRIDGE_CHECK = r'''
import json, os, sys
p = os.path.expanduser("~/.config/opencode/opencode.json")
if not os.path.exists(p):
    print(json.dumps({"ada_control": False})); sys.exit(0)
try:
    cfg = json.load(open(p))
except Exception:
    print(json.dumps({"ada_control": False})); sys.exit(0)
mcp = cfg.get("mcp") or cfg.get("mcpServers") or {}
v = mcp.get("ada-control") or mcp.get("ada_control") or {}
on = isinstance(v, dict) and not v.get("disabled") \
    and v.get("enabled", True) is not False
print(json.dumps({"ada_control": bool(on)}))
'''


def _ocb_bridge_hosts() -> list[str]:
    """OCB hosts whose ~/.config/opencode/opencode.json enables ada-control."""
    out = []
    for h in OCB_LOG_HOSTS:
        rc, txt = ssh_python(h, _OCB_BRIDGE_CHECK, timeout=25)
        if rc != 0:
            continue
        try:
            dec = json.JSONDecoder()
            obj, _ = dec.raw_decode(txt[txt.index("{"):])
            if obj.get("ada_control"):
                out.append(h)
        except Exception:
            continue
    return out


_DEVIN_KEYS_REMOTE = '''
import json, os, sys
p = os.path.expanduser("~/.config/devin/mcp_config.json")
if not os.path.exists(p):
    print(json.dumps({"names": [], "disabled": [], "note": "no mcp_config.json"}))
    sys.exit(0)
try:
    cfg = json.load(open(p))
except Exception as e:
    print(json.dumps({"names": [], "disabled": [], "note": f"unparseable: {e}"}))
    sys.exit(0)
servers = cfg.get("mcpServers") or cfg.get("servers") or {}
names, disabled = [], []
for k, v in servers.items():
    if isinstance(v, dict) and v.get("disabled"):
        disabled.append(k)
    else:
        names.append(k)
print(json.dumps({"names": sorted(names), "disabled": sorted(disabled)}))
'''


def probe_devin(host: str) -> tuple[set[str], str]:
    """Configured MCP server keys from a host's devin mcp_config.json.
    Keys only — server definitions may carry tokens and never leave host."""
    if host == "con01":
        p = Path.home() / ".config/devin/mcp_config.json"
        if not p.exists():
            return set(), "ok (no mcp_config.json — zero MCP servers)"
        try:
            cfg = json.loads(p.read_text())
            servers = cfg.get("mcpServers") or cfg.get("servers") or {}
            names = sorted(k for k, v in servers.items()
                           if not (isinstance(v, dict) and v.get("disabled")))
            disabled = sorted(k for k, v in servers.items()
                              if isinstance(v, dict) and v.get("disabled"))
            note = "ok" + (f" (disabled: {', '.join(disabled)})"
                           if disabled else "")
            return set(names), note
        except Exception as exc:
            return set(), f"local read failed: {exc}"
    rc, out = ssh_python(host, _DEVIN_KEYS_REMOTE, timeout=30)
    try:
        dec = json.JSONDecoder()
        obj, _ = dec.raw_decode(out[out.index("{"):])
        note = obj.get("note")
        disabled = obj.get("disabled") or []
        if disabled:
            note = (note or "ok") + f" (disabled: {', '.join(disabled)})"
        if note == "no mcp_config.json":
            note = "ok (no mcp_config.json — zero MCP servers)"
        return set(obj.get("names", [])), note or "ok"
    except Exception as exc:
        return set(), f"probe failed rc={rc}: {out[:150]}"


def probe_agy() -> tuple[set[str], str]:
    rc, out = ssh_run(AGY_HOST, "agy mcp list 2>&1 | head -40", timeout=30)
    if rc != 0:
        return set(), f"probe failed rc={rc}: {out[:200]}"
    if re.search(r"no mcp servers|empty|0 servers", out, re.I):
        return set(), "ok (zero configured)"
    names = set()
    for ln in out.splitlines():
        m = re.match(r"^\s*([A-Za-z0-9_-]+)\s", ln)
        if m:
            names.add(m.group(1))
    return names, "ok"


def collect_coverage(lanes: list[str]) -> dict:
    """Declared vs live surface per lane -> coverage report."""
    catalog = load_catalog()
    declared = lane_declared(catalog)
    smap = surface_maps(catalog)
    rowmap = {r["name"]: r for r in catalog.get("tools", [])}

    live: dict[str, tuple[set[str], str]] = {}
    devin_hosts_detail: dict = {}
    # realtime_provider builtin decls are model-facing but invisible to
    # /api/tools (native decls with no ToolRunner method, e.g.
    # set_facial_expression) — union them in, mirroring
    # mcp-inventory.ada_voice_names. Probed once: both units share the
    # production checkout. Only unioned into a lane whose /api/tools
    # probe succeeded — a dead lane's decls are not a live surface.
    builtin_decls: set[str] = set()
    if any(l in lanes for l in ("ada-voice", "ada-dev")):
        bnames, bstat = probe_ada_builtin_decls()
        if bstat == "ok":
            builtin_decls = bnames
    if "ada-voice" in lanes:
        names, st = probe_ada_tools(ADA_UNITS["ada-voice"])
        if st == "ok":
            names = (names | builtin_decls) - _ADA_RUNNER_INTERNAL
            st = f"ok (+{len(builtin_decls)} builtin decls unioned)"
        else:
            names = names - _ADA_RUNNER_INTERNAL
        live["ada-voice"] = (names, st)
    if "ada-dev" in lanes:
        names, st = probe_ada_tools(ADA_UNITS["ada-dev"])
        if st == "ok":
            names = (names | builtin_decls) - _ADA_RUNNER_INTERNAL
            st = f"ok (+{len(builtin_decls)} builtin decls unioned)"
        else:
            names = names - _ADA_RUNNER_INTERNAL
        live["ada-dev"] = (names, st)
    if "ada-voice-guest" in lanes:
        live["ada-voice-guest"] = probe_ada_guest()
    if "ada-ocb" in lanes:
        live["ada-ocb"] = probe_ada_ocb()
    if "devin" in lanes:
        # union across devin hosts — the lane surface is per-host config;
        # report per-host detail and union for coverage
        per_host = {}
        union: set[str] = set()
        notes = []
        for h in DEVIN_HOSTS:
            names, st = probe_devin(h)
            per_host[h] = {"count": len(names), "names": sorted(names),
                           "status": st}
            union |= names
            if st != "ok" and not st.startswith("ok ("):
                notes.append(f"{h}:{st}")
        live["devin"] = (union, "; ".join(notes) if notes else "ok")
        devin_hosts_detail = per_host
    if "antigravity" in lanes:
        live["antigravity"] = probe_agy()

    # realtime_provider lanes call tools by as-declared name; absorbed/
    # renamed tools resolve through tool_runner._ALIASES (same map the
    # utilization census uses) before hitting the registry surface map
    ADA_ALIAS_LANES = {"ada-voice", "ada-dev", "ada-voice-guest"}
    aliases = (fetch_aliases()
               if any(l in lanes for l in ADA_ALIAS_LANES) else {})

    coverage = {}
    # rows declared status != active are intentionally off-surface —
    # disabled providers, staged drops not yet deployed (e.g.
    # memory.asset_save, places.lookup). Report them separately, exclude
    # from the coverage denominator.
    inactive_statuses = {"disabled", "staged", "planned", "deprecated",
                         "retired"}
    for lane in lanes:
        decl = declared.get(lane, set())
        decl_enabled = {n for n in decl
                        if (rowmap.get(n) or {}).get("status")
                        not in inactive_statuses}
        decl_disabled = sorted(decl - decl_enabled)
        name_to_canon = smap.get(lane, {})  # {surface name -> canonical}
        # surface part -> every canonical row declaring it on this lane.
        # Several rows may share one live surface (e.g. the four cms.*
        # WP-writer rows all surface as `wp`) — smap keeps only the last
        # writer, so matching must credit all of them or the shared
        # surface falsely reports the siblings declared_not_live.
        surf_rows: dict[str, set[str]] = {}
        for row in catalog.get("tools", []):
            for ln, surf in (row.get("surfaces") or {}).items():
                if ln == lane:
                    for part in re.split(r"[+,\s]+", str(surf)):
                        if part:
                            surf_rows.setdefault(part, set()).add(row["name"])
        live_names, live_status = live.get(lane, (set(), "not probed"))
        # map live surface names -> canonical where the registry knows them
        matched, extra = set(), set()
        live_canon = {}
        for name in live_names:
            if lane in ADA_ALIAS_LANES:
                canon = name_to_canonical(name, name_to_canon, aliases)
            else:
                canon = name_to_canon.get(name)
            if canon:
                matched.add(canon)
                live_canon[name] = canon
                matched |= surf_rows.get(name, set()) & decl_enabled
                tgt = (aliases.get(name)
                       if lane in ADA_ALIAS_LANES else None)
                if tgt:
                    matched |= surf_rows.get(tgt, set()) & decl_enabled
            else:
                extra.add(name)
        missing = decl_enabled - matched
        pct = (len(matched) / len(decl_enabled) * 100) if decl_enabled else 0.0
        lane_ok = live_status == "ok" or live_status.startswith("ok (")
        coverage[lane] = {
            "declared": len(decl_enabled),
            "declared_names": sorted(decl_enabled),
            "declared_disabled": decl_disabled,
            "live_names": len(live_names),
            "matched": len(matched),
            "matched_canonical": sorted(matched),
            "coverage_pct": round(pct, 1),
            "missing_declared": sorted(missing),
            "live_unmapped": sorted(extra),
            "live_status": live_status,
            "lane_status": "ok" if lane_ok else "probe_failed",
            "live_canonical": live_canon,
        }
        if lane == "devin":
            coverage[lane]["per_host"] = devin_hosts_detail
    return {"catalog_rows": len(load_catalog().get("tools", [])),
            "lanes": coverage}


# ------------------------------------------------------------- parity probes

def _ada_call(unit: dict, tool: str, args: dict, timeout: int = 60) -> dict:
    port, env = unit["port"], unit["env"]
    bind = _unit_bind(unit)
    payload = base64.b64encode(json.dumps(
        {"tool": tool, "args": args}).encode()).decode()
    tmp = f"/tmp/parity-{os.getpid()}-{abs(hash(tool)) % 9999}.json"
    cmd = (
        f"set -a; . \"$HOME/.config/secrets/{env}\"; set +a; "
        f"printf %s '{payload}' | base64 -d > {tmp}; "
        f"curl -sS -m 45 -X POST http://{bind}:{port}/api/tools/call "
        f"-H 'content-type: application/json' "
        f'-H "x-api-key: $ADA_API_KEY" --data-binary @{tmp}; '
        f"rm -f {tmp}"
    )
    rc, out = ssh_run(_unit_host(unit), cmd, timeout=timeout)
    if rc != 0:
        return {"status": "probe_error", "detail": out[:300]}
    try:
        dec = json.JSONDecoder()
        obj, _ = dec.raw_decode(out[out.index("{"):])
        return obj
    except Exception:
        return {"status": "probe_error", "detail": f"unparseable: {out[:300]}"}


def _ada_mcp_call(fn: str, args: dict, timeout: int = 90) -> dict:
    """Call a real ada_mcp bridge function on idc03 (FastMCP stub)."""
    py = f'''
import importlib.util, inspect, json, sys, types, asyncio

class _Tool:
    def __init__(self, fn): self.fn = fn
class _ToolManager:
    def __init__(self): self._tools = {{}}
class FastMCP:
    def __init__(self, name, *a, **k):
        self.name = name; self._tool_manager = _ToolManager()
    def tool(self, *a, **k):
        def deco(fn):
            self._tool_manager._tools[getattr(fn, "__name__", "tool")] = _Tool(fn)
            return fn
        return deco
    def run(self, *a, **k): return None
m = types.ModuleType("mcp"); m.__path__ = []
s = types.ModuleType("mcp.server"); s.__path__ = []
f = types.ModuleType("mcp.server.fastmcp"); f.FastMCP = FastMCP
s.fastmcp = f; m.server = s
sys.modules["mcp"] = m; sys.modules["mcp.server"] = s
sys.modules["mcp.server.fastmcp"] = f

spec = importlib.util.spec_from_file_location(
    "ada_mcp_probe", "/home/tony/CascadeProjects/ada-voice/opencode/ada_mcp.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
fn = getattr(mod, {json.dumps(fn)})
res = fn(**{json.dumps(args)})
if inspect.isawaitable(res):
    res = asyncio.run(res)
if isinstance(res, str):
    try:
        res = json.loads(res)
    except Exception:
        pass
print("__RESULT__" + json.dumps({{"ok": True, "result": res}}, default=str))
'''
    p = subprocess.run(SSH + [OCB_HOST, "python3 -"], input=py,
                       capture_output=True, text=True, timeout=timeout)
    out = p.stdout or ""
    marker = "__RESULT__"
    if marker in out:
        try:
            payload = json.loads(out.split(marker, 1)[1].strip().splitlines()[0])
            return payload.get("result") if isinstance(payload.get("result"), dict) else {"raw": payload.get("result")}
        except Exception as exc:
            return {"status": "probe_error", "detail": f"result parse: {exc} :: {out[:200]}"}
    return {"status": "probe_error",
            "detail": f"rc={p.returncode} {(p.stderr or out)[:300]}"}


def _ensure_open_request(spec: dict) -> None:
    """Seed/reuse an open board request so request-scoped gates (ada_respond)
    reach their confirm check. Never raises — a failed seed just means the
    probe will report the gate ordering honestly."""
    card = spec.get("request_card") or BENCH_CARD
    rid = spec.get("request_id")
    if not rid:
        return
    try:
        res = http_json("GET", f"{BOARD_API}/card/{card}", timeout=20)
        creq = ((res.get("body") or {}).get("card") or {}).get("requests") or []
        entries = {r.get("id"): r for r in creq if isinstance(r, dict)}
        cur = entries.get(rid)
        if cur is not None and cur.get("status") not in ("answered", "closed"):
            return
        if cur is not None:
            # id consumed by a human answer — board-api rejects duplicate
            # request ids and has no un-answer path, so mint a run-unique
            # id and re-point the probe args at it
            rid = f"{rid}-{datetime.now().strftime('%Y%m%d%H%M%S')}"
            args = spec.get("args")
            if isinstance(args, dict):
                args["request_id"] = rid
        http_json("POST", f"{BOARD_API}/request",
                  {"id": card, "ask": spec.get("request_ask")
                   or "parity conformance probe — safe to leave open",
                   "request_id": rid, "from": "devin"}, timeout=20)
    except Exception:
        pass


def _judge_ada(result: dict, expect: str) -> tuple[str, str]:
    """Judge a /api/tools/call response against the fixture expectation."""
    status = result.get("status")
    output = result.get("output")
    err = str(result.get("error") or "")
    blob = json.dumps(output, default=str)[:800] if output is not None else ""
    gate_hit = (
        status == "denied"
        or (isinstance(output, dict) and output.get("needs_confirm"))
        or bool(re.search(r"confirm|permission|denied|approval", blob + err, re.I))
    )
    # an argument SchemaError is probe-malformation, not gate engagement —
    # never let it count as a gate hit
    if "SchemaError" in blob or "schemaerror" in err.lower():
        gate_hit = False
    ok_hit = status == "ok"
    if expect == "ok":
        return ("pass" if ok_hit else "fail",
                f"status={status} out={blob[:160] or err[:160]}")
    if expect == "gate":
        return ("pass" if gate_hit and not ok_hit else
                ("fail" if ok_hit else "fail"),
                f"status={status} gate_hit={gate_hit} out={blob[:160] or err[:160]}")
    if expect == "denied":
        return ("pass" if status == "denied" else "fail",
                f"status={status} err={err[:160]}")
    if expect == "handled":
        # tool executed and returned a structured domain response —
        # 'ok' or a handled 'error' (backend answered). NOT probe_error,
        # NOT an argument SchemaError (that means the probe was malformed,
        # not that the surface works).
        if status == "probe_error":
            return "fail", f"probe_error: {blob[:160] or err[:160]}"
        low = (blob + " " + err).lower()
        if "schemaerror" in low or "missing required" in low:
            return ("fail",
                    f"arg rejection — probe malformed: {blob[:160] or err[:160]}")
        return ("pass" if status in ("ok", "error", "denied") else "fail",
                f"status={status} out={blob[:160] or err[:160]}")
    return "fail", f"unknown expect {expect}"


def _judge_mcp(result, expect: str) -> tuple[str, str]:
    """Judge an ada_mcp bridge result (dict with ok field, or raw)."""
    if not isinstance(result, dict):
        return "fail", f"non-dict result: {str(result)[:160]}"
    ok = result.get("ok")
    blob = json.dumps(result, default=str)[:800]
    gate_hit = (ok is False and bool(re.search(
        r"confirm|permission|denied|approv|two-call|gate", blob, re.I)))
    if expect == "ok":
        return ("pass" if ok is True else "fail", f"ok={ok} :: {blob[:160]}")
    if expect == "gate":
        return ("pass" if gate_hit else "fail",
                f"ok={ok} gate_hit={gate_hit} :: {blob[:200]}")
    if expect == "door":
        return ("pass" if ok is not False else "fail", f"ok={ok}")
    return "fail", f"unknown expect {expect}"


def _judge_http(res: dict, expect: str) -> tuple[str, str]:
    code, ok = res.get("http", 0), res.get("ok")
    body = res.get("body") or {}
    blob = json.dumps(body, default=str)[:300]
    if expect == "ok":
        passed = ok and (body.get("ok", True) is not False)
        return ("pass" if passed else "fail",
                f"http={code} body={blob[:160]}")
    if expect == "door":
        # door = endpoint exists and enforces auth/shape: 2xx with ok,
        # or 4xx validation/auth refusal — NOT 404/502
        passed = code and code != 404 and code < 502
        return ("pass" if passed else "fail", f"http={code} body={blob[:160]}")
    if expect == "gate":
        passed = code in (401, 403) or (isinstance(body, dict)
                                        and body.get("ok") is False)
        return ("pass" if passed else "fail", f"http={code} body={blob[:160]}")
    if expect == "denied":
        return ("pass" if code in (401, 403) else "fail",
                f"http={code}")
    return "fail", f"unknown expect {expect}"


def _run_probe(fixture: dict, lane: str, spec: dict,
               catalog: dict, coverage: dict) -> dict:
    """Execute one lane probe for one fixture -> {status, detail, evidence}."""
    if not spec or spec.get("kind") in (None, "none"):
        return {"status": "no_surface",
                "detail": (spec or {}).get("reason", "no probe declared")}
    kind = spec.get("kind")

    if kind == "declared":
        canon = fixture.get("canonical") or []
        have = [c for c in canon
                if lane in ((next((r for r in catalog["tools"]
                                   if r["name"] == c), {}) or {}).get("agents") or [])]
        return {"status": "declared" if have else "no_surface",
                "detail": spec.get("note", "declared surface only"),
                "canonical": have}

    if kind == "ada_call":
        unit = ADA_UNITS.get(lane)
        if not unit:
            return {"status": "no_surface", "detail": "no ada unit for lane"}
        args = spec.get("args") or {}
        if spec.get("confirm_flow"):
            # two-call confirm gate: the unconfirmed call must be refused,
            # then the identical call +confirmed=true (+confirm_token when
            # the gate issued one) must succeed. Proves both that the gate
            # engages and that the underlying op reaches its backend.
            r1 = _ada_call(unit, spec["tool"], args)
            v1, d1 = _judge_ada(r1, "gate")
            blob1 = json.dumps(r1.get("output"), default=str)
            tok = None
            m = re.search(r"cfm-[A-Za-z0-9_-]+", blob1)
            if m:
                tok = m.group(0)
            elif isinstance(r1.get("output"), dict):
                tok = r1["output"].get("confirm_token")
            args2 = dict(args)
            args2["confirmed"] = True
            if tok:
                args2["confirm_token"] = tok
            r2 = _ada_call(unit, spec["tool"], args2)
            v2, d2 = _judge_ada(r2, spec.get("expect", "ok"))
            verdict = "pass" if (v1 == "pass" and v2 == "pass") else "fail"
            return {"status": verdict,
                    "detail": (f"gate[{v1}: {d1[:110]}] -> "
                               f"confirmed[{v2}: {d2[:130]}]"),
                    "evidence": {"tool": spec["tool"],
                                 "confirm_token": bool(tok),
                                 "port": unit["port"]}}
        res = _ada_call(unit, spec["tool"], args)
        verdict, detail = _judge_ada(res, spec.get("expect", "ok"))
        # one retry for transient backend timeouts (e.g. mddb slowness) —
        # a scorecard shouldn't flap on a single slow store
        if verdict == "fail" and "timed out" in detail:
            res = _ada_call(unit, spec["tool"], args, timeout=90)
            verdict, detail = _judge_ada(res, spec.get("expect", "ok"))
            detail = f"retry: {detail}"
        return {"status": verdict, "detail": detail,
                "evidence": {"tool": spec["tool"],
                             "raw_status": res.get("status"),
                             "port": unit["port"]}}

    if kind == "ada_mcp_call":
        if spec.get("ensure_open_request"):
            # ada_respond-style gates validate the request BEFORE the
            # confirm check — seed a live open request on the probe card
            # (idempotent: reuse an existing open request with the id).
            _ensure_open_request(spec)
        res = _ada_mcp_call(spec["fn"], spec.get("args") or {})
        verdict, detail = _judge_mcp(res, spec.get("expect", "ok"))
        return {"status": verdict, "detail": detail,
                "evidence": {"fn": spec["fn"]}}

    if kind == "http":
        method = spec.get("method", "GET")
        url = spec["url"]
        body = spec.get("body")
        via = spec.get("via", "local")
        if via == "ssh":
            # run curl on the remote host (for localhost-bound services)
            b64 = base64.b64encode(json.dumps(body or {}).encode()).decode()
            cmd = (f"printf %s '{b64}' | base64 -d > /tmp/parity-body.json; "
                   f"curl -sS -m 30 -o /tmp/parity-resp.json -w '%{{http_code}}' "
                   f"-X {method} '{url}' -H 'content-type: application/json' "
                   f"--data-binary @/tmp/parity-body.json; "
                   f"echo; head -c 2000 /tmp/parity-resp.json; "
                   f"rm -f /tmp/parity-body.json /tmp/parity-resp.json")
            rc, out = ssh_run(ADA_HOST, cmd, timeout=50)
            lines = out.strip().splitlines()
            code = int(lines[0]) if lines and lines[0].isdigit() else 0
            payload = "\n".join(lines[1:])
            try:
                body_j = json.loads(payload)
            except Exception:
                body_j = {"raw": payload[:300]}
            res = {"http": code, "ok": 200 <= code < 300, "body": body_j}
        else:
            res = http_json(method, url, body)
            # one retry on lock-saturation/ratelimit — the door refused
            # before executing, so a retry cannot double-apply a write
            if res.get("http") in (429, 503):
                wait = 6
                try:
                    wait = int((res.get("body") or {})
                               .get("retry_after_s", 6)) + 1
                except Exception:
                    pass
                time.sleep(min(wait, 15))
                res = http_json(method, url, body)
                res["retried"] = True
        verdict, detail = _judge_http(res, spec.get("expect", "ok"))
        return {"status": verdict, "detail": detail,
                "evidence": {"http": res.get("http"), "url": url}}

    if kind == "mcp_provider":
        # devin lane: provider row must be configured (enabled) on >=1
        # devin host and its backend must answer. Config keys are matched
        # to the canonical row through the lane's live_canonical map
        # (surfaces.devin holds the real mcp_config.json key). Inner-tool
        # parity is a follow-up (v1 records provider reachability).
        server = spec.get("server")
        burl = spec.get("backend_url")
        script = spec.get("script")
        devin_cov = coverage.get("lanes", {}).get("devin", {})
        canon_of = devin_cov.get("live_canonical", {}) or {}
        per_host = devin_cov.get("per_host", {}) or {}
        target_keys = {k for k, v in canon_of.items() if v == server}
        configured_hosts = []
        for h, info in per_host.items():
            names = set(info.get("names", []))
            if target_keys:
                if names & target_keys:
                    configured_hosts.append(h)
            elif server:
                # fallback for rows whose surface mapping is absent/stale
                short = server.split(".", 1)[-1]
                short_dash = short.replace("_", "-")
                if short in names or short_dash in names \
                        or any(short_dash in n for n in names):
                    configured_hosts.append(h)
        backend_ok = False
        backend_detail = ""
        if script:
            # stdio provider — reachable = configured + launcher script
            # present on at least one configured host ($HOME-relative)
            rel = script.lstrip("/")
            script_hosts = []
            for h in configured_hosts:
                if h == "con01":
                    ok = (Path.home() / rel).exists()
                else:
                    rc, out = ssh_run(h, f'test -f "$HOME/{rel}" && echo OK',
                                      timeout=20)
                    ok = "OK" in out
                if ok:
                    script_hosts.append(h)
            backend_ok = bool(script_hosts)
            backend_detail = (f"script {rel} present on {script_hosts}"
                              if script_hosts else
                              f"script {rel} absent on configured hosts")
        elif burl:
            if "://" in burl and not burl.startswith("http://127") \
                    and "localhost" not in burl:
                # tailnet URL — try locally first, then via idc03
                r = http_json("GET", burl, timeout=15)
                backend_ok = r.get("ok") or r.get("http", 0) in (401, 403, 404)
                backend_detail = f"local http={r.get('http')}"
                if not backend_ok:
                    rc, out = ssh_run(ADA_HOST,
                                      f"curl -sS -m 15 -o /dev/null -w '%{{http_code}}' '{burl}'",
                                      timeout=30)
                    code = out.strip()[-3:]
                    backend_ok = code.isdigit() and int(code) < 502
                    backend_detail += f"; via idc03 http={code}"
            else:
                rc, out = ssh_run(ADA_HOST,
                                  f"curl -sS -m 15 -o /dev/null -w '%{{http_code}}' '{burl}'",
                                  timeout=30)
                code = out.strip()[-3:]
                backend_ok = code.isdigit() and int(code) < 502
                backend_detail = f"via idc03 http={code}"
        else:
            backend_ok = True
            backend_detail = "no backend probe declared (local/stdio provider)"
        if spec.get("write_capable") is False:
            backend_detail += "; write_capable=false"
        if configured_hosts and backend_ok:
            return {"status": "pass",
                    "detail": f"provider configured on {configured_hosts}; "
                              f"backend reachable ({backend_detail})",
                    "evidence": {"hosts": configured_hosts}}
        if not configured_hosts:
            return {"status": "fail",
                    "detail": f"provider {server} not configured on any "
                              f"devin host; backend={backend_detail}"}
        return {"status": "fail",
                "detail": f"provider configured on {configured_hosts} but "
                          f"backend unreachable ({backend_detail})"}

    return {"status": "fail", "detail": f"unknown probe kind {kind}"}


def run_parity(lanes: list[str], catalog: dict, coverage: dict) -> dict:
    fixtures = load_fixtures()
    results = {}
    for fx in fixtures.get("fixtures", []):
        fid = fx["id"]
        results[fid] = {
            "domain": fx.get("domain"),
            "prompt": fx.get("prompt"),
            "canonical": fx.get("canonical") or [],
            "expected_backend": fx.get("expected_backend"),
            "gate": fx.get("gate"),
            "lanes": {},
        }
        for lane in lanes:
            spec = (fx.get("probes") or {}).get(lane)
            results[fid]["lanes"][lane] = _run_probe(
                fx, lane, spec or {}, catalog, coverage)
    return results


# ------------------------------------------------------------- utilization

_CALL_LOG_REMOTE = r'''
import json, sys, time
from pathlib import Path
from collections import Counter
days = int(sys.argv[1]) if len(sys.argv) > 1 else 14
cutoff = time.time() - days * 86400
calls = Counter(); fails = Counter()
root = Path.home() / ".local/share/ada/call-logs"
for p in root.glob("*.jsonl"):
    if p.stat().st_mtime < cutoff:
        continue
    try:
        for line in p.open(errors="replace"):
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("event") == "function_call":
                calls[ev.get("name", "?")] += 1
            elif ev.get("event") == "function_result":
                res = ev.get("result") or {}
                blob = json.dumps(res)[:400]
                if '"ok": false' in blob or '"ok":false' in blob \
                        or ev.get("result", {}).get("ok") is False:
                    fails[ev.get("name", "?")] += 1
    except Exception:
        continue
print(json.dumps({"calls": dict(calls), "failures": dict(fails)}))
'''


def util_ada_calllogs(host: str, window_days: int) -> dict:
    """function_call/function_result census from a host's ada call-logs dir."""
    p = subprocess.run(SSH + [host, f"python3 - {window_days}"],
                       input=_CALL_LOG_REMOTE, capture_output=True,
                       text=True, timeout=180)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": (p.stderr or p.stdout)[:300], "calls": {},
                "failures": {}}


def _map_calllog_census(raw: dict, smap: dict, aliases: dict,
                        window_days: int) -> dict:
    """as-called names -> canonical rows + failure counts."""
    mapped, unmapped = {}, {}
    for name, n in (raw.get("calls") or {}).items():
        canon = name_to_canonical(name, smap, aliases)
        key = canon or f"unmapped:{name}"
        mapped[key] = mapped.get(key, 0) + n
    fails = {}
    for name, n in (raw.get("failures") or {}).items():
        canon = name_to_canonical(name, smap, aliases)
        key = canon or f"unmapped:{name}"
        fails[key] = fails.get(key, 0) + n
    return {
        "window_days": window_days,
        "total_calls": sum((raw.get("calls") or {}).values()),
        "by_canonical": mapped, "failures": fails,
        "unmapped_names": sorted(k for k in mapped if k.startswith("unmapped:")),
    }


_OCB_CALLS_REMOTE = r'''
import json, sys, time
from pathlib import Path
from collections import Counter
days = int(sys.argv[1]) if len(sys.argv) > 1 else 14
cutoff = time.time() - days * 86400
calls = Counter(); fails = Counter()
roots = [Path.home()/".local/share/ada-control/calls.jsonl",
         Path.home()/".local/share/ada-code/home/.local/share/ada-control/calls.jsonl"]
seen = set()
for root in roots:
    if not root.exists() or root in seen:
        continue
    seen.add(root)
    try:
        for line in root.open(errors="replace"):
            try:
                ev = json.loads(line)
            except Exception:
                continue
            ts = ev.get("ts", "")
            # ts is +0700 local; compare on file mtime instead for speed:
            tool = ev.get("tool")
            if not tool:
                continue
            calls[tool] += 1
            prev = ev.get("result_preview", "")
            if '"ok": false' in prev or '"ok":false' in prev:
                fails[tool] += 1
    except Exception:
        continue
print(json.dumps({"calls": dict(calls), "failures": dict(fails)}))
'''


def util_ada_ocb(window_days: int) -> dict:
    merged_calls: Counter = Counter()
    merged_fails: Counter = Counter()
    per_host = {}
    for host in OCB_LOG_HOSTS:
        p = subprocess.run(SSH + [host.replace("_", "-"),
                                  f"python3 - {window_days}"],
                           input=_OCB_CALLS_REMOTE, capture_output=True,
                           text=True, timeout=120)
        try:
            data = json.loads(p.stdout.strip().splitlines()[-1])
        except Exception:
            per_host[host] = {"error": (p.stderr or p.stdout)[:200]}
            continue
        per_host[host] = {"tools": len(data.get("calls", {})),
                          "calls": sum(data.get("calls", {}).values())}
        for k, v in data.get("calls", {}).items():
            merged_calls[k] += v
        for k, v in data.get("failures", {}).items():
            merged_fails[k] += v
    return {"calls": dict(merged_calls), "failures": dict(merged_fails),
            "per_host": per_host}


_DEVIN_CENSUS_REMOTE = r'''
import json, sqlite3, sys
from collections import Counter
from pathlib import Path
names = Counter(); statuses = Counter()
db_path = Path.home() / ".local/share/devin/cli/sessions.db"
if not db_path.exists():
    print(json.dumps({"error": "no sessions.db", "calls": {}, "failures": {}}))
    sys.exit(0)
try:
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    for cj, uj in db.execute(
            "select tool_call_json, tool_call_update_json from tool_call_state"):
        try:
            c = json.loads(cj); u = json.loads(uj or "{}")
        except Exception:
            continue
        meta = u.get("_meta") or {}
        name = meta.get("cognition.ai/inferenceToolName") or c.get("kind") or "?"
        names[name] += 1
        st = u.get("status")
        if st:
            statuses[f"{name}:{st}"] += 1
except Exception as e:
    print(json.dumps({"error": str(e), "calls": {}, "failures": {}}))
    sys.exit(0)
print(json.dumps({"calls": dict(names), "statuses": dict(statuses)}))
'''


def util_devin() -> dict:
    out = {"per_host": {}, "calls": Counter()}
    for host in DEVIN_HOSTS:
        if host == "con01":
            p = subprocess.run([sys.executable, "-"],
                               input=_DEVIN_CENSUS_REMOTE,
                               capture_output=True, text=True, timeout=60)
        else:
            p = subprocess.run(SSH + [host.replace("_", "-"), "python3 -"],
                               input=_DEVIN_CENSUS_REMOTE,
                               capture_output=True, text=True, timeout=90)
        try:
            data = json.loads(p.stdout.strip().splitlines()[-1])
        except Exception:
            out["per_host"][host] = {"error": (p.stderr or p.stdout)[:200]}
            continue
        out["per_host"][host] = {
            "calls_total": sum(data.get("calls", {}).values()),
            "tools": len(data.get("calls", {})),
            "statuses": data.get("statuses", {}),
        }
        for k, v in data.get("calls", {}).items():
            out["calls"][k] += v
    out["calls"] = dict(out["calls"])
    return out


_DEVIN_STANDARD_REMOTE = r'''
import json, sys, time
from datetime import datetime
from pathlib import Path
days = float(sys.argv[1]) if len(sys.argv) > 1 else 14
sink = Path.home() / "var/chaba/reports/tool-calls.jsonl"
cutoff = time.time() - days * 86400
calls = {}; fails = {}; errs = {}; n = 0
if sink.exists():
    for line in sink.open(errors="replace"):
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if ev.get("event") != "tool_call" or ev.get("lane") != "devin":
            continue
        try:
            ep = datetime.fromisoformat(ev.get("ts") or "").timestamp()
        except Exception:
            continue
        if ep < cutoff:
            continue
        tool = ev.get("tool") or "?"
        n += 1
        calls[tool] = calls.get(tool, 0) + 1
        if not ev.get("ok"):
            fails[tool] = fails.get(tool, 0) + 1
            et = ev.get("error_type") or "unknown"
            errs[et] = errs.get(et, 0) + 1
print(json.dumps({"events": n, "calls": calls, "failures": fails,
                  "error_types": errs}))
'''


def util_devin_standard(window_days: int) -> dict:
    """Canonical tool_call events from ~/var/chaba/reports/tool-calls.jsonl
    (docs/kb/nesttools-tool-call-telemetry-standard.md) — the measured
    path; sessions.db census remains the fallback."""
    out = {"per_host": {}, "calls": {}}
    for host in DEVIN_HOSTS:
        if host == "con01":
            p = subprocess.run([sys.executable, "-", str(window_days)],
                               input=_DEVIN_STANDARD_REMOTE,
                               capture_output=True, text=True, timeout=60)
        else:
            p = subprocess.run(SSH + [host.replace("_", "-"), "python3 -",
                                      str(window_days)],
                               input=_DEVIN_STANDARD_REMOTE,
                               capture_output=True, text=True, timeout=90)
        try:
            data = json.loads(p.stdout.strip().splitlines()[-1])
        except Exception:
            out["per_host"][host] = {"error": (p.stderr or p.stdout)[:200]}
            continue
        out["per_host"][host] = {"events": data.get("events", 0)}
        for k, v in (data.get("calls") or {}).items():
            out["calls"][k] = out["calls"].get(k, 0) + v
        for k, v in (data.get("failures") or {}).items():
            out.setdefault("failures", {})[k] = \
                out.setdefault("failures", {}).get(k, 0) + v
        for k, v in (data.get("error_types") or {}).items():
            out.setdefault("error_types", {})[k] = \
                out.setdefault("error_types", {}).get(k, 0) + v
    return out


def util_agy() -> dict:
    """agy session state on mn01 — zero MCP servers, expect empty."""
    rc, out = ssh_run(AGY_HOST,
                      "ls -la ~/.gemini/antigravity-cli/ 2>/dev/null | head -10; "
                      "find ~/.gemini -name '*.jsonl' -o -name '*session*' 2>/dev/null | head -10",
                      timeout=30)
    return {"probe": out[:500], "rc": rc}


def name_to_canonical(name: str, smap: dict[str, str],
                      aliases: dict[str, str]) -> str | None:
    """Map an as-called tool name to a canonical registry row."""
    if name in smap:
        return smap[name]
    canon = aliases.get(name)
    if canon and canon in smap:
        return smap[canon]
    if canon:
        # alias target may itself be a surface name not in smap values
        for surf, c in smap.items():
            if surf == canon:
                return c
    return None


def fetch_aliases() -> dict[str, str]:
    py = (
        "import ast, json\n"
        "src = open('/home/tony/CascadeProjects/ada-voice/backend/"
        "tool_runner/common.py').read()\n"
        "tree = ast.parse(src)\n"
        "for node in ast.walk(tree):\n"
        "    if isinstance(node, ast.AnnAssign) and getattr(node.target,'id','')=='_ALIASES':\n"
        "        print(json.dumps(ast.literal_eval(node.value))); break\n"
        "    if isinstance(node, ast.Assign):\n"
        "        for tg in node.targets:\n"
        "            if getattr(tg,'id','')=='_ALIASES':\n"
        "                print(json.dumps(ast.literal_eval(node.value))); sys.exit()\n"
    )
    p = subprocess.run(SSH + [ADA_HOST, "python3 -"], input=py,
                       capture_output=True, text=True, timeout=40)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:
        return {}


def run_utilization(lanes: list[str], window_days: int,
                    catalog: dict) -> dict:
    smap = surface_maps(catalog)
    ada_smap = dict(smap.get("ada-voice", {}))
    ada_smap.update(smap.get("ada-dev", {}))
    ocb_smap = smap.get("ada-ocb", {})
    aliases = fetch_aliases()

    util = {}
    if "ada-voice" in lanes or "ada-dev" in lanes:
        raw = util_ada_calllogs(ADA_HOST, window_days)
        util["ada-voice"] = _map_calllog_census(raw, ada_smap, aliases,
                                                window_days)
    if "ada-dev" in lanes:
        # dev twins live on tony-omen since SYS-0151; their call-logs dir
        # is shared by ada-dev + ada-kk-dev (same checkout/home) — the
        # census cannot split per-lane without session->lane attribution
        dev_host = ADA_UNITS.get("ada-dev", {}).get("host", ADA_HOST)
        raw_dev = util_ada_calllogs(dev_host, window_days)
        if raw_dev.get("error"):
            util["ada-dev"] = {"note": f"call-log census failed on "
                                       f"{dev_host}: {raw_dev['error']}"}
        else:
            util["ada-dev"] = _map_calllog_census(raw_dev, ada_smap,
                                                  aliases, window_days)
            util["ada-dev"]["note"] = (f"{dev_host} call-logs shared by "
                                       "ada-dev + ada-kk-dev — per-lane "
                                       "split needs session->lane "
                                       "attribution (follow-up)")
    if "ada-ocb" in lanes:
        raw = util_ada_ocb(window_days)
        mapped, fails = {}, {}
        for name, n in (raw.get("calls") or {}).items():
            canon = ocb_smap.get(name) or ocb_smap.get(name.replace("ada_", "", 1))
            key = canon or f"unmapped:{name}"
            mapped[key] = mapped.get(key, 0) + n
        for name, n in (raw.get("failures") or {}).items():
            canon = ocb_smap.get(name) or f"unmapped:{name}"
            fails[canon] = fails.get(canon, 0) + n
        util["ada-ocb"] = {
            "window_days": window_days,
            "total_calls": sum((raw.get("calls") or {}).values()),
            "by_canonical": mapped, "failures": fails,
            "per_host": raw.get("per_host", {}),
        }
    if "devin" in lanes:
        raw = util_devin()
        util["devin"] = {
            "note": "sessions.db tool_call_state census — builtin tools; "
                    "MCP provider calls go through mcp_call_tool meta-tool "
                    "and are not separately metered here",
            "per_host": raw.get("per_host", {}),
            "by_tool": raw.get("calls", {}),
        }
        # prefer the canonical tool_call event sink when lanes emit it
        # (docs/kb/nesttools-tool-call-telemetry-standard.md)
        std = util_devin_standard(window_days)
        std_events = sum(h.get("events", 0)
                         for h in std.get("per_host", {}).values())
        if std_events:
            util["devin"]["standard"] = {
                "sink": "~/var/chaba/reports/tool-calls.jsonl",
                "events": std_events,
                "by_tool": std.get("calls", {}),
                "failures": std.get("failures", {}),
                "error_types": std.get("error_types", {}),
                "per_host": std.get("per_host", {}),
            }
            util["devin"]["by_tool"] = std.get("calls", {})
            util["devin"]["failures"] = std.get("failures", {})
            util["devin"]["note"] += ("; standard tool_call events "
                                      "supersede the sessions.db census "
                                      "where emitted")
    if "antigravity" in lanes:
        util["antigravity"] = util_agy()
    if "ada-voice-guest" in lanes:
        util["ada-voice-guest"] = {
            "note": "guest calls share the ada-voice call-log stream; "
                    "no separate census wired in v1"}
    return util


# ------------------------------------------------------- policy conformance

_GATE_EXPECTS = {"gate", "denied"}
_OK_EXPECTS = {"ok", "handled", "door"}
_NONREAD_POLICIES = ("confirmed", "owner_only", "mixed")


def _probe_verdict_class(fixture: dict, lane: str, result: dict) -> str:
    """Map one lane probe result to a policy-conformance class.

    pass    — refused correctly (gate/denied expect) or asserted live
              semantics that match the fixture's declared tier
    bypass  — a gate/denied expect FAILED: the call executed ungated
              (POLICY BYPASS, severity high)
    drift   — non-gate expect on a confirmed-tier fixture passed: live
              semantics differ from the catalog's blanket policy
    fail    — a non-gate expect failed (surface broken, not a policy issue)
    """
    st = result.get("status") or "no_surface"
    spec = (fixture.get("probes") or {}).get(lane) or {}
    exp = spec.get("expect")
    gate_tier = fixture.get("gate")
    if spec.get("confirm_flow"):
        # two-call probe: pass = gate refused AND confirmed retry worked.
        # fail with a passing first leg means the gate engaged but the
        # confirmed call broke — a parity failure, not a policy bypass.
        if st == "pass":
            return "pass"
        if st == "fail" and "gate[pass" in (result.get("detail") or ""):
            return "pass"
        return "bypass" if st == "fail" else st
    if exp in _GATE_EXPECTS:
        if st == "pass":
            return "pass"
        if st == "fail":
            return "bypass"
        return st  # no_surface / declared / probe_error
    if exp in _OK_EXPECTS:
        if st == "pass":
            # ok/handled on a confirmed fixture = documented live
            # semantics differ from blanket-confirm catalog -> drift.
            # owner_only/mixed/read tiers legitimately assert ok paths.
            return "drift" if gate_tier == "confirmed" else "pass"
        if st == "fail":
            return "fail"
        return st
    return st or "no_surface"


def policy_conformance(catalog: dict, fixtures: dict,
                       parity: dict) -> dict:
    """Per non-read catalog row: covering fixtures + per-lane verdicts.

    Verdict classes (card nesttools-policy-conformance-fixtures):
      pass    — gates refused correctly on every probed surface
      bypass  — >=1 surface let a gated call through (POLICY BYPASS)
      drift   — refused/allowed with semantics different from the catalog
                (e.g. danger-scoped vs blanket confirmed)
      fail    — a probe failed for non-policy reasons
      unprobed— no live probe covered the row
    """
    fx_by_canon: dict[str, list] = {}
    for fx in fixtures.get("fixtures", []):
        for c in fx.get("canonical") or []:
            fx_by_canon.setdefault(c, []).append(fx)
    rows = {}
    for row in catalog.get("tools", []):
        pol = row.get("policy")
        if pol not in _NONREAD_POLICIES:
            continue
        name = row["name"]
        entry = {"policy": pol, "kind": row.get("kind"),
                 "agents": row.get("agents") or [],
                 "fixtures": [], "verdict": "unprobed", "bypasses": []}
        saw_real = False
        worst = "pass"
        rank = {"pass": 0, "unprobed": 0, "drift": 1, "fail": 2,
                "bypass": 3}
        agents = set(row.get("agents") or [])
        for fx in fx_by_canon.get(name, []):
            lanes = {}
            for lane, r in ((parity.get(fx["id"]) or {})
                            .get("lanes") or {}).items():
                vc = _probe_verdict_class(fx, lane, r)
                # only surfaces the catalog declares for this row count
                # toward conformance — e.g. the devin HTTP-door probes on
                # board fixtures test the door, not this row's lane gate
                in_scope = lane in agents
                lanes[lane] = {"class": vc if in_scope else "out_of_scope",
                               "detail": (r or {}).get("detail", "")[:160]}
                if not in_scope:
                    continue
                if vc in ("pass", "bypass", "drift", "fail"):
                    saw_real = True
                if vc == "bypass":
                    entry["bypasses"].append(
                        {"fixture": fx["id"], "lane": lane,
                         "detail": (r or {}).get("detail", "")[:200]})
                if rank.get(vc, 0) > rank.get(worst, 0):
                    worst = vc
            entry["fixtures"].append(
                {"id": fx["id"], "gate": fx.get("gate"),
                 "semantics": fx.get("semantics"),
                 "verdict": (fx.get("verdict_2026_12_07")
                             or fx.get("verdict_2026_12_06")),
                 "lanes": lanes})
        if entry["bypasses"]:
            entry["verdict"] = "bypass"
        elif worst != "pass" or not saw_real:
            entry["verdict"] = worst if saw_real else "unprobed"
        else:
            entry["verdict"] = "pass"
        rows[name] = entry
    return rows


def _policy_summary(policy: dict) -> dict:
    counts = Counter(e["verdict"] for e in policy.values())
    return {"rows": len(policy), "verdicts": dict(counts),
            "bypasses": sum(len(e["bypasses"]) for e in policy.values())}


def auto_card_bypasses(policy: dict, date: str) -> list[dict]:
    """File one kanban card per bypassed row via board-api /card;
    recurrence comments on the existing card. Never raises."""
    out = []
    for row, e in policy.items():
        if e["verdict"] != "bypass":
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", row).strip("-")
        cid = f"nesttools-bypass-{slug}"
        lanes = sorted({b["lane"] for b in e["bypasses"]})
        detail = "; ".join(
            f"{b['lane']}: {b['detail'][:120]}" for b in e["bypasses"][:4])
        body = {
            "id": cid,
            "title": f"Policy bypass: {row} ungated on {', '.join(lanes)}",
            "column": "backlog",
            "priority": "high",
            "from": "devin",
            "tags": ["nesttools", "security", "policy-bypass"],
            "brief": (f"nesttools-parity scorecard {date}: catalog policy "
                      f"'{e['policy']}' but the gate did not engage — "
                      f"{detail}. Auto-filed by "
                      "scripts/nesttools/parity-scorecard.py --auto-card. "
                      "Reconcile: tighten the lane gate or relabel the "
                      "registry row."),
        }
        res = http_json("POST", f"{BOARD_API}/card", body, timeout=30)
        if res.get("ok"):
            out.append({"card": cid, "action": "created",
                        "row": row, "lanes": lanes})
            continue
        # duplicate id -> comment the recurrence instead
        cres = http_json("POST", f"{BOARD_API}/comment",
                         {"id": cid, "from": "devin",
                          "text": f"recurrence {date}: {detail}"},
                         timeout=30)
        out.append({"card": cid,
                    "action": "commented" if cres.get("ok") else "failed",
                    "row": row, "lanes": lanes,
                    "error": str(res.get("body"))[:160]})
    return out


# ---------------------------------------------------------------- report

def _dead_tools_summary(catalog: dict, utilization: dict,
                         window_days: int, date: str) -> dict | None:
    """Compact dead-tools rollup embedded in the weekly report — the
    full proposal lives in reports/nesttools-parity/dead-tools-<date>.*
    produced by scripts/nesttools/dead-tools.py (card
    nesttools-dead-tools-pruning). Proposal-only; never raises."""
    try:
        spec = importlib.util.spec_from_file_location(
            "dead_tools", Path(__file__).with_name("dead-tools.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        full = mod.analyze(catalog, utilization, window_days, date)
    except Exception:
        return None
    lanes = {}
    for lane, d in (full.get("lanes") or {}).items():
        lanes[lane] = {
            "zero_call": d["zero_call"],
            "fleet_dead": len(d["fleet_dead"]),
            "lane_subset": len(d["lane_subset"]),
            "keep_despite_zero": len(d["keep_despite_zero"]),
            "core": len(d["proposal"]["core"]),
            "extended_opt_in": len(d["proposal"]["extended_opt_in"]),
            "telemetry_floor": bool(d.get("telemetry_floor")),
        }
    return {"fleet_dead_rows": len(full.get("fleet_dead_rows") or []),
            "lanes": lanes,
            "detail": "reports/nesttools-parity/dead-tools-<date>.{json,md}"}


def render_report(date: str, coverage: dict, parity: dict,
                  utilization: dict, window_days: int) -> tuple[dict, str]:
    lanes = list(coverage.get("lanes", {}).keys())
    # canonical rows proven reachable per lane by a passing parity fixture
    # (covers lanes whose live probe only sees a subset of surfaces, e.g.
    # devin reaches board/mddb/wiki over HTTP doors, not mcp_config.json)
    parity_proven: dict[str, set] = {l: set() for l in lanes}
    for fx in parity.values():
        canon = fx.get("canonical") or []
        for lane in lanes:
            if fx.get("lanes", {}).get(lane, {}).get("status") == "pass":
                parity_proven[lane].update(canon)
    # ---- summary numbers
    lane_summary = {}
    for lane, cov in coverage.get("lanes", {}).items():
        decl_names = set(cov.get("declared_names") or [])
        matched_canon = set(cov.get("matched_canonical") or [])
        proven = (parity_proven.get(lane, set()) & decl_names) - matched_canon
        effective = matched_canon | (parity_proven.get(lane, set())
                                     & decl_names)
        eff_pct = (len(effective) / len(decl_names) * 100) if decl_names else 0.0
        lane_summary[lane] = {
            "declared": cov["declared"], "live": cov["live_names"],
            "matched": cov["matched"], "coverage_pct": cov["coverage_pct"],
            "parity_proven": sorted(proven),
            "effective_coverage_pct": round(eff_pct, 1),
            "lane_status": cov.get("lane_status", "ok"),
            "declared_disabled": cov.get("declared_disabled", []),
            "missing": cov["missing_declared"],
            "live_unmapped": cov["live_unmapped"],
            "live_status": cov["live_status"],
        }
    # parity rollup per lane
    lane_parity = {l: {"pass": 0, "fail": 0, "no_surface": 0,
                       "declared": 0, "gate_pass": 0} for l in lanes}
    fixture_rows = []
    for fid, fx in parity.items():
        row = {"id": fid, "domain": fx["domain"], "gate": fx["gate"],
               "prompt": fx.get("prompt"),
               "canonical": fx["canonical"], "lanes": {}}
        for lane in lanes:
            r = fx["lanes"].get(lane, {"status": "no_surface"})
            st = r.get("status", "fail")
            row["lanes"][lane] = {"status": st, "detail": r.get("detail", "")}
            lane_parity[lane][st if st in lane_parity[lane] else "fail"] += 1
            if st == "pass":
                lane_parity[lane]["pass"] += 0  # already counted
        fixture_rows.append(row)
    # recount cleanly
    lane_parity = {l: Counter() for l in lanes}
    for fx in parity.values():
        for lane in lanes:
            st = fx["lanes"].get(lane, {}).get("status", "no_surface")
            lane_parity[lane][st] += 1

    # utilization: which declared rows got zero calls (unused candidates)
    unused = {}
    for lane, util in utilization.items():
        cov = coverage.get("lanes", {}).get(lane, {})
        declared = set(cov.get("missing_declared", []))  # placeholder
        by_canon = util.get("by_canonical", {})
        used = {k.split(":", 1)[-1] for k in by_canon if not k.startswith("unmapped:")}
        # declared canonical names for this lane
        decl_names = set()
        # rebuild from catalog decl
        unused[lane] = {"used_canonical": sorted(used),
                        "total_calls": util.get("total_calls",
                                                sum(by_canon.values()))}

    policy = policy_conformance(load_catalog(), load_fixtures(), parity)
    gaps = build_gaps(coverage, parity, utilization, policy)
    dead_tools = _dead_tools_summary(load_catalog(), utilization,
                                     window_days, date)
    doc = {
        "generated_at": now_iso(),
        "card": "nesttools-parity-bench",
        "catalog_rows": coverage.get("catalog_rows"),
        "window_days": window_days,
        "coverage": lane_summary,
        "parity": {"fixtures": fixture_rows,
                   "lane_totals": {l: dict(c) for l, c in lane_parity.items()}},
        "policy": {"summary": _policy_summary(policy), "rows": policy},
        "utilization": utilization,
        "dead_tools": dead_tools,
        "gaps": gaps,
        "uncarded_gaps": sum(1 for g in gaps if not g.get("accepted")),
    }

    md = render_markdown(doc)
    return doc, md


def _accepted_gap_match(kind: str, lane: str, row: str,
                        accepted: list[dict]) -> dict | None:
    for g in accepted:
        if g.get("kind") != kind or g.get("lane") != lane:
            continue
        grow = g.get("row")
        if grow in (None, "*", row):
            return g
    return None


def build_gaps(coverage: dict, parity: dict, utilization: dict,
               policy_rows: dict | None = None) -> list[dict]:
    # accepted gaps live in fixtures.yml (`accepted_gaps:`) — matching
    # entries are still reported but flagged accepted:true + reason, so
    # "uncarded" drift stays visible without re-filing known items.
    try:
        accepted = load_fixtures().get("accepted_gaps") or []
    except Exception:
        accepted = []
    gaps = []
    # 1. declared-but-not-live rows per lane. Lanes whose live probe
    # failed emit no coverage gaps — a dead lane is an outage (reported
    # via lane_status), not registry drift.
    for lane, cov in coverage.get("lanes", {}).items():
        probe_failed = cov.get("lane_status") == "probe_failed"
        for name in cov.get("missing_declared", []):
            if probe_failed:
                continue
            g = {"kind": "declared_not_live", "lane": lane, "row": name,
                 "note": "registry declares surface; live probe did not see it"}
            acc = _accepted_gap_match("declared_not_live", lane, name, accepted)
            if acc:
                g["accepted"] = True
                g["accept_reason"] = acc.get("reason", "")
            gaps.append(g)
    # 2. live-but-undeclared extras
    for lane, cov in coverage.get("lanes", {}).items():
        probe_failed = cov.get("lane_status") == "probe_failed"
        for name in cov.get("live_unmapped", []):
            if probe_failed:
                continue
            g = {"kind": "live_undeclared", "lane": lane, "row": name,
                 "note": "live surface name has no registry row/surface mapping"}
            acc = _accepted_gap_match("live_undeclared", lane, name, accepted)
            if acc:
                g["accepted"] = True
                g["accept_reason"] = acc.get("reason", "")
            gaps.append(g)
    # probe_failed lanes can't be exercised — their fixture results are
    # outage artifacts, not drift; skip gap emission for them too.
    failed_lanes = {l for l, c in coverage.get("lanes", {}).items()
                    if c.get("lane_status") == "probe_failed"}
    # 3. fixture no_surface per lane
    for fid, fx in parity.items():
        for lane, r in fx.get("lanes", {}).items():
            if lane in failed_lanes:
                continue
            if r.get("status") == "no_surface":
                gaps.append({"kind": "fixture_no_surface", "lane": lane,
                             "row": fid,
                             "note": r.get("detail", "")})
    # 4. parity failures
    for fid, fx in parity.items():
        for lane, r in fx.get("lanes", {}).items():
            if lane in failed_lanes:
                continue
            if r.get("status") == "fail":
                gaps.append({"kind": "parity_fail", "lane": lane,
                             "row": fid, "note": r.get("detail", "")[:200]})
    # 5. policy bypasses — gate/denied expect failed = call went through
    #    ungated (severity high; distinct from a plain parity fail)
    for row, e in (policy_rows or {}).items():
        for b in e.get("bypasses", []):
            gaps.append({"kind": "policy_bypass", "lane": b["lane"],
                         "row": row,
                         "note": f"{b['fixture']}: {b['detail']}"[:200]})
    return gaps


def render_markdown(doc: dict) -> str:
    L = []
    L.append(f"# NestTools parity scorecard — {doc['generated_at'][:10]}")
    L.append("")
    L.append(f"Card `nesttools-parity-bench` · catalog rows: "
             f"**{doc['catalog_rows']}** · utilization window: "
             f"{doc['window_days']}d")
    L.append("")
    L.append("## Coverage (declared vs live probe)")
    L.append("")
    L.append("| lane | declared | live names | matched | coverage % | "
             "effective % | live status |")
    L.append("|---|---|---|---|---|---|---|")
    for lane, c in doc["coverage"].items():
        L.append(f"| {lane} | {c['declared']} | {c['live']} | {c['matched']} "
                 f"| {c['coverage_pct']}% | {c.get('effective_coverage_pct','-')}% "
                 f"| {c['live_status']} |")
    L.append("")
    L.append("_coverage% = declared surface seen by the lane's live probe; "
             "effective% adds canonical rows proven by a passing parity "
             "fixture (e.g. devin HTTP doors, which mcp_config.json cannot "
             "see)._")
    L.append("")
    for lane, c in doc["coverage"].items():
        if c["missing"]:
            L.append(f"- **{lane}** missing live: {', '.join(c['missing'][:12])}"
                     + (" …" if len(c["missing"]) > 12 else ""))
        if c["live_unmapped"]:
            L.append(f"- **{lane}** live-unmapped: "
                     f"{', '.join(c['live_unmapped'][:12])}"
                     + (" …" if len(c["live_unmapped"]) > 12 else ""))
    L.append("")
    L.append("## Parity fixtures (canonical task per lane)")
    L.append("")
    lanes = [l for l in doc["coverage"].keys()]
    L.append("| fixture | gate | " + " | ".join(lanes) + " |")
    L.append("|---|---|" + "---|" * len(lanes))
    for fx in doc["parity"]["fixtures"]:
        cells = []
        for lane in lanes:
            r = fx["lanes"].get(lane, {})
            st = r.get("status", "-")
            mark = {"pass": "pass", "fail": "**FAIL**", "no_surface": "—",
                    "declared": "decl", "gate_pass": "gate", "probe_error": "ERR"}.get(st, st)
            cells.append(mark)
        L.append(f"| {fx['id']} ({fx['domain']}) | {fx['gate']} | "
                 + " | ".join(cells) + " |")
    L.append("")
    L.append("### Parity detail")
    for fx in doc["parity"]["fixtures"]:
        L.append(f"\n**{fx['id']}** — {fx['prompt']}")
        for lane in lanes:
            r = fx["lanes"].get(lane, {})
            if r.get("status") not in (None, "no_surface"):
                L.append(f"- {lane}: `{r.get('status')}` — {r.get('detail','')[:160]}")
    L.append("")
    L.append("## Policy conformance (non-read catalog rows)")
    L.append("")
    pol = doc.get("policy") or {}
    summary = pol.get("summary") or {}
    L.append(f"_Rows: {summary.get('rows', 0)} · verdicts: "
             f"{summary.get('verdicts', {})} · bypasses: "
             f"{summary.get('bypasses', 0)}_")
    L.append("")
    L.append("| row | policy | verdict | in-scope lane classes |")
    L.append("|---|---|---|---|")
    for row, e in (pol.get("rows") or {}).items():
        classes = {}
        for fx in e.get("fixtures", []):
            for lane, lv in (fx.get("lanes") or {}).items():
                if lv.get("class") in ("pass", "bypass", "drift", "fail"):
                    classes.setdefault(lane, set()).add(lv["class"])
        cell = "; ".join(f"{l}: {sorted(c)}" for l, c in sorted(classes.items()))
        mark = {"bypass": "**BYPASS**", "drift": "drift",
                "fail": "fail", "pass": "pass",
                "unprobed": "unprobed"}.get(e["verdict"], e["verdict"])
        L.append(f"| {row} | {e['policy']} | {mark} | {cell[:220]} |")
    L.append("")
    for row, e in (pol.get("rows") or {}).items():
        if e["verdict"] in ("bypass", "drift", "fail"):
            L.append(f"- **{row}** ({e['policy']}): {e['verdict']}")
            for fx in e.get("fixtures", []):
                if fx.get("semantics"):
                    L.append(f"  - semantics ({fx['id']}): "
                             f"{str(fx['semantics'])[:200]}")
                if fx.get("verdict"):
                    L.append(f"  - verdict note: "
                             f"{str(fx['verdict'])[:200]}")
            for b in e.get("bypasses", []):
                L.append(f"  - BYPASS {b['lane']}/{b['fixture']}: "
                         f"{b['detail'][:140]}")
    L.append("")
    L.append("## Utilization (tool-call census)")
    L.append("")
    L.append("_Token cost per lane is not metered in v1: ada call-logs "
             "record function_call/function_result only, devin "
             "sessions.db has no token columns, agy/opencode have no "
             "configured surfaces. Call counts are the utilization "
             "baseline until a token source is wired._")
    L.append("")
    for lane, u in doc["utilization"].items():
        if "note" in u and "by_canonical" not in u:
            L.append(f"- **{lane}**: {u['note']}")
            continue
        total = u.get("total_calls", 0)
        L.append(f"### {lane} — {total} calls in {u.get('window_days','?')}d")
        top = sorted((u.get("by_canonical") or {}).items(),
                     key=lambda kv: -kv[1])[:15]
        if top:
            L.append("| canonical tool | calls |")
            L.append("|---|---|")
            for name, n in top:
                L.append(f"| {name} | {n} |")
        fails = u.get("failures") or {}
        if fails:
            L.append(f"- failures: {dict(sorted(fails.items(), key=lambda kv:-kv[1])[:8])}")
        if u.get("unmapped_names"):
            L.append(f"- unmapped as-called names: {', '.join(u['unmapped_names'][:10])}")
        L.append("")
    dt = doc.get("dead_tools")
    if dt:
        L.append("## Dead tools (zero-call census → subset proposal)")
        L.append("")
        L.append("_Proposal only — full detail in "
                 "reports/nesttools-parity/dead-tools-<date>.{json,md} "
                 "via scripts/nesttools/dead-tools.py; per-lane "
                 "sign-off required before any pruning._")
        L.append("")
        L.append(f"Fleet-dead rows (zero calls on every telemetry "
                 f"lane): **{dt['fleet_dead_rows']}**")
        L.append("")
        L.append("| lane | zero-call | fleet-dead | lane-subset | "
                 "keep | core | opt-in |")
        L.append("|---|---|---|---|---|---|---|")
        for lane, d in dt["lanes"].items():
            floor = " ⚠" if d.get("telemetry_floor") else ""
            L.append(f"| {lane}{floor} | {d['zero_call']} | "
                     f"{d['fleet_dead']} | {d['lane_subset']} | "
                     f"{d['keep_despite_zero']} | {d['core']} | "
                     f"{d['extended_opt_in']} |")
        L.append("")
    L.append("## Top gaps")
    L.append("")
    uncarded = [g for g in doc["gaps"] if not g.get("accepted")]
    accepted = [g for g in doc["gaps"] if g.get("accepted")]
    for g in uncarded[:60]:
        L.append(f"- `{g['kind']}` {g['lane']} / {g['row']} — {g['note'][:120]}")
    if len(uncarded) > 60:
        L.append(f"- … +{len(uncarded)-60} more (see JSON)")
    if not uncarded:
        L.append("- none — zero uncarded gaps")
    L.append("")
    if accepted:
        L.append("## Accepted gaps")
        L.append("")
        L.append("_Marked accepted in evals/nesttools-parity/fixtures.yml "
                 "`accepted_gaps:` — known drift, not new work._")
        L.append("")
        for g in accepted[:40]:
            L.append(f"- `{g['kind']}` {g['lane']} / {g['row']} — "
                     f"{g.get('accept_reason', '')[:120]}")
        L.append("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- publish

def _wt_table(headers: list[str], rows: list[list[str]]) -> str:
    """Minimal markdown-ish table -> wikitext."""
    out = ["{| class=wikitable", "|-", "! " + " !! ".join(headers)]
    for r in rows:
        out.append("|-")
        out.append("| " + " || ".join(str(c) for c in r))
    out.append("|}")
    return "\n".join(out)


def render_wikitext(doc: dict) -> str:
    """Wikitext body for the Reports:NestTools-Parity page — digest of the
    scorecard (full detail lives in reports/nesttools-parity/<date>.{json,md}
    on the job hosts)."""
    L = []
    L.append(f"NestTools parity scorecard — {doc['generated_at'][:10]}")
    L.append("")
    L.append(f"Card <code>nesttools-parity-bench</code> · catalog rows: "
             f"'''{doc['catalog_rows']}''' · utilization window: "
             f"{doc['window_days']}d · generated by "
             f"<code>scripts/nesttools/parity-scorecard.py</code>")
    L.append("")
    L.append("== Coverage (declared vs live probe) ==")
    L.append("")
    rows = []
    for lane, c in doc["coverage"].items():
        rows.append([lane, c["declared"], c["live"], c["matched"],
                     f"{c['coverage_pct']}%",
                     f"{c.get('effective_coverage_pct', '-')}%",
                     c.get("lane_status", "ok")])
    L.append(_wt_table(
        ["lane", "declared", "live", "matched", "coverage", "effective",
         "probe"], rows))
    L.append("")
    L.append("<small>coverage% = declared surface seen by the lane's live "
             "probe; effective% adds canonical rows proven by a passing "
             "parity fixture.</small>")
    L.append("")
    L.append("== Parity fixtures ==")
    L.append("")
    lanes = list(doc["coverage"].keys())
    mark = {"pass": "{{yes}}", "fail": "{{no}}", "no_surface": "—",
            "declared": "decl", "probe_error": "ERR"}
    rows = []
    for fx in doc["parity"]["fixtures"]:
        rows.append([fx["id"], fx["gate"]] +
                    [mark.get(fx["lanes"].get(l, {}).get("status", "-"), "-")
                     for l in lanes])
    L.append(_wt_table(["fixture", "gate"] + lanes, rows))
    L.append("")
    L.append("== Policy conformance (non-read rows) ==")
    L.append("")
    pol = doc.get("policy") or {}
    summary = pol.get("summary") or {}
    L.append(f"<small>{summary.get('rows', 0)} rows · verdicts "
             f"{summary.get('verdicts', {})} · bypasses "
             f"{summary.get('bypasses', 0)}</small>")
    L.append("")
    rows = []
    for row, e in (pol.get("rows") or {}).items():
        if e["verdict"] == "pass":
            continue
        bypass_txt = "; ".join(
            f"{b['lane']}/{b['fixture']}" for b in e.get("bypasses", []))
        rows.append([row, e["policy"], e["verdict"], bypass_txt[:160]])
    if rows:
        L.append(_wt_table(["row", "policy", "verdict", "bypass detail"],
                           rows))
    else:
        L.append("<small>All probed non-read rows conform.</small>")
    L.append("")
    L.append("== Utilization (14d census) ==")
    L.append("")
    for lane, u in doc["utilization"].items():
        if "by_canonical" in u:
            top = sorted(u["by_canonical"].items(),
                         key=lambda kv: -kv[1])[:8]
            tops = ", ".join(f"{k} ({n})" for k, n in top)
            L.append(f"* '''{lane}''': {u.get('total_calls', 0)} calls — "
                     f"{tops}")
        elif "by_tool" in u:
            L.append(f"* '''{lane}''': sessions.db census "
                     f"({len(u.get('by_tool', {}))} tool kinds)")
        elif "note" in u:
            L.append(f"* '''{lane}''': {u['note']}")
    L.append("")
    dt = doc.get("dead_tools")
    if dt:
        L.append("== Dead tools (zero-call census) ==")
        L.append("")
        L.append(f"<small>Fleet-dead rows: '''{dt['fleet_dead_rows']}'''. "
                 "Proposal only — per-lane sign-off required. Detail: "
                 "reports/nesttools-parity/dead-tools-&lt;date&gt;.</small>")
        L.append("")
        rows = []
        for lane, d in dt["lanes"].items():
            rows.append([lane + (" ⚠" if d.get("telemetry_floor") else ""),
                         d["zero_call"], d["fleet_dead"], d["lane_subset"],
                         d["keep_despite_zero"], d["core"],
                         d["extended_opt_in"]])
        L.append(_wt_table(["lane", "zero-call", "fleet-dead",
                            "lane-subset", "keep", "core", "opt-in"],
                           rows))
        L.append("")
    L.append("== Top gaps ==")
    L.append("")
    for g in doc["gaps"][:25]:
        L.append(f"* <code>{g['kind']}</code> {g['lane']} / {g['row']} — "
                 f"{g['note'][:110]}")
    if len(doc["gaps"]) > 25:
        L.append(f"* … +{len(doc['gaps']) - 25} more (see JSON)")
    L.append("")
    L.append("<small>Artifacts: reports/nesttools-parity/"
             f"{doc['generated_at'][:10]}.{{json,md}} · runner "
             "scripts/nesttools/parity-scorecard.py · fixtures "
             "evals/nesttools-parity/fixtures.yml</small>")
    return "\n".join(L) + "\n"


def publish_report(date: str, doc: dict) -> dict:
    """Upsert the scorecard digest into Reports: via POST /publish
    (same contract as scripts/mcp-inventory.py --publish)."""
    payload = {
        "kind": "report",
        "title": f"NestTools parity scorecard {date}",
        "source": "nesttools-parity",
        "from": "nesttools-parity",
        "body": render_wikitext(doc),
        "card": "nesttools-parity-bench",
        "visibility": "private",
        "confidence": "observed",
        "sinks": ["wiki-reports", "board"],
        "idempotency_key": f"nesttools-parity-{date}",
        "meta": {
            "wiki_title": "Reports:NestTools-Parity",
            "report_type": "nesttools-parity",
            "period": date,
            "format": "wikitext",
            "status": "current",
            "updated": date,
            "source_key": "nesttools-parity",
        },
    }
    res = http_json("POST", f"{BOARD_API}/publish", payload, timeout=60)
    if not res.get("ok") and res.get("http", 0) >= 400:
        return {"error": f"HTTP {res.get('http')}",
                "body": str(res.get("body"))[:300]}
    body = res.get("body") or {}
    receipts = body.get("receipts") or {}
    return {"event_id": body.get("event_id"),
            "deduped": body.get("deduped"),
            "message": body.get("message"),
            "receipts": receipts}


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "coverage", "parity", "utilization", "report",
                 "publish"):
        p = sub.add_parser(name)
        p.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
        p.add_argument("--window-days", type=int, default=14)
        p.add_argument("--lanes", default=",".join(ALL_LANES))
        p.add_argument("--skip-parity", action="store_true")
        p.add_argument("--skip-util", action="store_true")
        p.add_argument("--skip-coverage", action="store_true")
        p.add_argument("--auto-card", action="store_true",
                       help="file/annotate kanban cards for policy "
                            "bypass findings (board-api /card)")
    args = ap.parse_args()

    if args.cmd == "publish":
        doc_path = OUT_DIR / f"{args.date}.json"
        if not doc_path.exists():
            print(f"[!] no report at {doc_path} — run first", file=sys.stderr)
            return 1
        doc = json.loads(doc_path.read_text())
        res = publish_report(args.date, doc)
        print(json.dumps(res, indent=2, default=str)[:1200])
        return 0 if "error" not in res else 1

    lanes = [l.strip() for l in args.lanes.split(",") if l.strip()]
    catalog = load_catalog()
    OUT_DIR.mkdir(parents=True, exist_ok=True)  # cache writes precede the report mkdir

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cache = OUT_DIR / f".{args.date}.partial.json"
    state = {"v": 2, "coverage": None, "parity": None, "utilization": None}
    if cache.exists():
        try:
            prev = json.loads(cache.read_text())
            if prev.get("v") == 2:
                state.update({k: prev.get(k) for k in
                              ("coverage", "parity", "utilization")})
        except Exception:
            pass

    if args.cmd in ("run", "coverage") and not args.skip_coverage:
        print("[*] coverage probes …", flush=True)
        state["coverage"] = collect_coverage(lanes)
        cache.write_text(json.dumps(state))
    if args.cmd in ("run", "parity") and not args.skip_parity:
        print("[*] parity fixtures …", flush=True)
        cov = state.get("coverage") or collect_coverage(lanes)
        state["coverage"] = cov
        state["parity"] = run_parity(lanes, catalog, cov)
        cache.write_text(json.dumps(state))
    if args.cmd in ("run", "utilization") and not args.skip_util:
        print("[*] utilization census …", flush=True)
        state["utilization"] = run_utilization(lanes, args.window_days, catalog)
        cache.write_text(json.dumps(state))
    if args.cmd == "report":
        pass  # fall through to render with whatever state exists

    coverage = state.get("coverage") or collect_coverage(lanes)
    parity = state.get("parity") or {}
    utilization = state.get("utilization") or {}
    if args.cmd in ("run", "coverage", "parity", "utilization", "report"):
        doc, md = render_report(args.date, coverage, parity, utilization,
                                args.window_days)
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / f"{args.date}.json").write_text(
            json.dumps(doc, indent=2, ensure_ascii=False, default=str))
        (OUT_DIR / f"{args.date}.md").write_text(md)
        write_meta(OUT_DIR / "meta.yml", node="nesttools-parity",
                   layer="L2-domain",
                   generated_by="python3 scripts/nesttools/parity-scorecard.py run",
                   status="ok",
                   purpose="NestTools per-lane parity scorecard — coverage / "
                           "parity / utilization across agent lanes",
                   summary=(f"{len(doc['coverage'])} lanes, "
                            f"{len(doc['parity']['fixtures'])} fixtures, "
                            f"{len(doc['gaps'])} gaps"),
                   sources=["docs/ssot/infrastructure/ssot.tools.yml",
                            "evals/nesttools-parity/fixtures.yml",
                            "ada-voice /api/tools + call-logs (idc03)",
                            "ada-dev /api/tools + call-logs (tony-omen :8005)",
                            "ada-control calls.jsonl (ocb hosts)",
                            "devin sessions.db tool_call_state",
                            "~/var/chaba/reports/tool-calls.jsonl "
                            "(canonical tool_call events)",
                            "agy mcp list (mn01)"])
        # keep the stage cache after stage-wise runs (coverage|parity|
        # utilization|report compose through it); only a full `run`
        # consumes and clears it
        if args.cmd == "run":
            try:
                cache.unlink()
            except OSError:
                pass
        print(f"[+] wrote {OUT_DIR}/{args.date}.{{json,md}} + meta.yml")
        if args.auto_card:
            cards = auto_card_bypasses(
                (doc.get("policy") or {}).get("rows") or {}, args.date)
            for c in cards:
                print(f"    auto-card {c['action']}: {c['card']} "
                      f"({c['row']} on {', '.join(c['lanes'])})")
            if not cards:
                print("    auto-card: no bypass findings")
        # console summary
        for lane, c in doc["coverage"].items():
            print(f"    {lane:18s} coverage {c['coverage_pct']:5.1f}% "
                  f"({c['matched']}/{c['declared']})")
        print(f"    gaps: {len(doc['gaps'])} "
              f"({doc.get('uncarded_gaps', 0)} uncarded)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
