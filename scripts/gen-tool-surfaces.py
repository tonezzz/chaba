#!/usr/bin/env python3
"""NestTools phase 3 — generate per-lane agent tool surfaces from the
canonical registry (docs/ssot/infrastructure/ssot.tools.yml).

Design: docs/kb/agent-tool-federation.md §Migration order phases 3-4.
Card: nesttools-phase3-generators (OPS-1891).

Emits, under --out-dir (default docs/ssot/generated/tool-surfaces/):

  ada-voice/tools.d.manifest.yml   — `tools:` map fragment for
      <ada-voice>/backend/tools.d/manifest.yml. One row per exposed
      surface name; policy -> manifest policy, secondary ->
      secondary_allowed, timeout_s -> timeout_s, module <- row.module or
      basename(source). manifest_extras keys pass through verbatim
      (daily_cap_usd, instances). Rows sharing one surface name (the
      wp(action=...) consolidation) merge to a single entry — strictest
      policy wins, secondary_allowed ANDs, timeout_s maxes.
  ada-voice/realtime_provider.decls.yml — decl stubs for native builtin
      declarations (rows whose source is realtime_provider.py). Full
      JSON schemas stay at the decl source (registry is not a schema
      mirror); the stub carries name/policy/secondary/guest_scoped/sig
      so drift CI and phase-4 adoption have a baseline. Rows carrying a
      `channels:` restriction emit it on the stub.
  ada-voice/channel-decls.yml — per-session-channel declaration subsets
      (card nesttools-channel-aware-decls): channel -> sorted exposed
      decl names (builtin decl names + tools.d manifest keys share this
      namespace). realtime_provider unions the complement into its
      env-derived excluded set; ADA_INCLUDED_TOOLS/ADA_EXCLUDED_TOOLS
      stay the operator override.
  ada-ocb/opencode.mcp.json         — the opencode.json `mcp` block for
      the ada-ocb lane, from provider rows carrying an `opencode:`
      mapping (currently just mcp.ada_control).
  ada-ocb/ada-control.tools.json    — the ada-control bridge tool list
      (every kind=tool row with a surfaces.ada-ocb entry, '+'-joined
      compounds split into one entry per exposed name).
  ada-ocb/opencode-serve.mcp.<host>.json — expected `mcp` block for a
      host's ~/.config/opencode-serve/opencode.json (the OPENCODE_CONFIG
      override `opencode serve` units load on top of the global
      ~/.config/opencode/opencode.json — a different file from the
      canonical ada-voice opencode.json above). One artifact per host
      named by provider rows' `opencode_serve:` specs (`hosts:` +
      `server_key:`); entries pass through verbatim with
      timeout_ms -> timeout. Host-absolute commands are legal here —
      these are per-host surfaces, unlike the canonical artifact.
  devin/mcpServers.<host>.json      — mcpServers fragment for
      ~/.config/devin/mcp_config.json: kind=provider rows with
      surfaces.devin, resolved through ssot.mcp.yml via
      generate-mcp-config.py's builders. Secrets never enter the
      registry — ssot.mcp.yml already carries <PRIVATE_*> placeholders.
  devin/mcp-wrappers.expected.yml   — expected server->launcher
      bindings for ssot.mcp-wrappers.yml (kind=provider, transport
      stdio-mcp, status operational, scope includes --host).

Every generated file carries the marker
`# generated from ssot.tools.yml — do not edit` (JSON artifacts use a
`_generated` key — JSON has no comments). Hand edits outside generated
blocks stay legal during the transition.

--check runs the drift gate (phase-4 tail, tools-lint extension seed):
  artifacts    committed files under --out-dir must equal a fresh
               generation (artifact drift).
  ada-voice    live backend/tools.d/manifest.yml + realtime_provider.py
               decls vs generated rows. Fleet ada-voice clones DRIFT
               (nesttools-checkout-drift audit 2026-12-06: tools.d
               modules 20-41/host) — the drift gate must NOT trust
               whatever checkout the runner sits in. Canonical live
               surface = the idc03 production checkout, pinned via
               --ada-voice-host (default idc03 for --check; pass
               --ada-voice-repo to check a local checkout instead).
  ada-ocb      live opencode/opencode.json mcp block + @mcp.tool names
               in opencode/ada_mcp.py (same source as ada-voice, or
               --opencode-json / --ada-mcp local overrides), plus each
               committed opencode-serve.mcp.<host>.json artifact vs the
               host's live ~/.config/opencode-serve/opencode.json mcp
               block (ssh, or --opencode-serve-config host=path).
  devin        live mcp_config.json (--mcp-config) server keys +
               normalized entries, and ssot.mcp-wrappers.yml bindings.

Drift classes: live_undeclared / field_mismatch / declared_not_live.
live_undeclared and field_mismatch fail (exit 1); declared_not_live is
a warning — the registry legitimately catalogs staged drops
(kk_places, asset_save) ahead of their ada-voice merges.

Secrets: nothing secret is ever emitted — endpoints resolve through
ssot.mcp.yml placeholders and wrapper/env VALUES are reduced to keys in
the wrappers artifact. The devin drift comparison redacts token-bearing
URL tails, header values and env values before diffing.

Usage:
  gen-tool-surfaces.py                      # write artifacts to --out-dir
  gen-tool-surfaces.py --check              # drift gate vs live surfaces
  gen-tool-surfaces.py --check --repo-only  # CI-safe subset: artifacts +
                                            # wrappers/pool bindings only
  gen-tool-surfaces.py --check --json       # machine-readable report
  gen-tool-surfaces.py --host tony_omen --profile home
  gen-tool-surfaces.py --surface ada-voice --outdir <dir>   # emit subset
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
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
SSOT_TOOLS = REPO / "docs/ssot/infrastructure/ssot.tools.yml"
SSOT_MCP = REPO / "docs/ssot/infrastructure/ssot.mcp.yml"
SSOT_WRAPPERS = REPO / "docs/ssot/infrastructure/ssot.mcp-wrappers.yml"
DEFAULT_OUT = REPO / "docs/ssot/generated/tool-surfaces"
ADA_VOICE = Path("~/CascadeProjects/ada-voice").expanduser()
MARKER = "# generated from ssot.tools.yml — do not edit"
JSON_MARKER = "ssot.tools.yml — do not edit"

POLICY_RANK = {"read": 0, "confirmed": 1, "owner_only": 2, "mixed": 1}

# Session channels a tool decl can be scoped to (ssot.tools.yml
# vocab.channels; realtime_provider self.channel values — None/'voice'
# is the full-duplex Live audio lane).
CHANNELS = ("voice", "telegram", "line", "web")


# ---------------------------------------------------------------- registry

def load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _ast_decl_names(source: str) -> set[str]:
    """Declaration dict names in python source — same heuristic as
    ada-voice scripts/tool-lint.py decl_details (name + description/
    parameters/parameters_json_schema keys)."""
    names: set[str] = set()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        keys = {}
        for k, v in zip(node.keys, node.values):
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                keys[k.value] = v
        nm = keys.get("name")
        if not (isinstance(nm, ast.Constant) and isinstance(nm.value, str)):
            continue
        if not ({"description", "parameters", "parameters_json_schema"}
                & keys.keys()):
            continue
        names.add(nm.value)
    return names


def surface_names(spec: Any) -> list[str]:
    """One surfaces.<lane> value -> exposed tool names.

    Values may be '+'-joined compounds (ada_adobe_stock_qc+..._decide),
    carry parenthetical notes, or be descriptive text (devin CLI/HTTP
    surfaces). Only bare identifiers survive; anything else yields [].
    """
    out: list[str] = []
    for part in re.split(r"[+,\s]+", re.sub(r"\s*\(.*?\)", "", str(spec or ""))):
        # '-' allowed: devin mcp_config keys and the ada-control opencode
        # server key are hyphenated (mcp-gpu, home-assistant, ada-control)
        if re.fullmatch(r"[a-z0-9_-]+", part):
            out.append(part)
    return out


def lane_surface(row: dict[str, Any], lane: str) -> str | None:
    names = surface_names((row.get("surfaces") or {}).get(lane))
    return names[0] if names else None


def is_tools_d_row(row: dict[str, Any]) -> bool:
    return "tools.d/" in str(row.get("source") or "")


def is_alias_row(row: dict[str, Any]) -> bool:
    """Registry rows carrying `alias_of: <canonical>` are absorbed-name
    records kept for backward-compat during a surface collapse (card
    agent-meta-tools-collapse). They document the alias->canonical map
    but emit NO decl/manifest/bridge surface — the canonical row owns
    the one exposed name. The drift gate still accepts their surface
    names live (transition window)."""
    return bool(row.get("alias_of"))


def ada_alias_map(reg: dict[str, Any]) -> dict[str, dict[str, str]]:
    """lane-group -> {exposed alias name: canonical name} for alias_of
    rows. 'ada-voice' covers builtin decls + tools.d manifest names;
    'ada-ocb' covers ada-control bridge tool names."""
    out: dict[str, dict[str, str]] = {"ada-voice": {}, "ada-ocb": {}}
    for row in reg.get("tools", []):
        if row.get("kind") != "tool" or not is_alias_row(row):
            continue
        canon = str(row["alias_of"])
        agents = set(row.get("agents") or [])
        if agents & {"ada-voice", "ada-dev", "ada-voice-guest"}:
            surf = (lane_surface(row, "ada-voice")
                    or lane_surface(row, "ada-dev")
                    or lane_surface(row, "ada-voice-guest"))
            if surf:
                out["ada-voice"][surf] = canon
        if "ada-ocb" in agents:
            for n in surface_names(
                    (row.get("surfaces") or {}).get("ada-ocb")):
                out["ada-ocb"][n] = canon
    return out


def ada_manifest_surfaces(reg: dict[str, Any]) -> dict[str, bool]:
    """exposed surface name -> True when any contributing registry row
    carries mutates: true. Parallel to ada_manifest_rows' filtering —
    kept out of the manifest spec dict so _manifest_spec_equal never
    compares it against the live manifest (tools.d manifest.yml has no
    mutates key; the flag surfaces as a '# mutates: true' comment)."""
    out: dict[str, bool] = {}
    for row in reg.get("tools", []):
        if (row.get("kind") != "tool" or row.get("status") == "disabled"
                or is_alias_row(row)):
            continue
        agents = row.get("agents") or []
        if not ({"ada-voice", "ada-dev"} & set(agents)):
            continue
        if not is_tools_d_row(row):
            continue
        surf = lane_surface(row, "ada-voice") or lane_surface(row, "ada-dev")
        if not surf:
            continue
        if row.get("mutates"):
            out[surf] = True
    return out


def row_channels(row: dict[str, Any]) -> list[str]:
    """Session channels the row's decl may load on — absent `channels:`
    means every channel (registry vocab.channels)."""
    chans = row.get("channels")
    if chans is None:
        return list(CHANNELS)
    out = [str(c).strip().lower() for c in chans]
    bad = [c for c in out if c not in CHANNELS]
    if bad:
        raise ValueError(
            f"{row.get('name')}: unknown channels {bad} "
            f"(vocab: {', '.join(CHANNELS)})")
    return out


def manifest_module(row: dict[str, Any]) -> str:
    if row.get("module"):
        return str(row["module"])
    src = str(row.get("source") or "")
    m = re.search(r"tools\.d/([A-Za-z0-9_]+)\.py", src)
    if m:
        return m.group(1)
    return lane_surface(row, "ada-voice") or ""


def merge_manifest_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Fold canonical rows sharing one exposed surface name into the
    single manifest entry the lane actually declares."""
    merged: dict[str, Any] = {
        "module": rows[0].get("module") or manifest_module(rows[0]),
        "policy": max((r.get("policy") or "read" for r in rows),
                      key=lambda p: POLICY_RANK.get(p, 0)),
        "secondary_allowed": all(bool(r.get("secondary")) for r in rows),
        "timeout_s": max(int(r.get("timeout_s") or 0) for r in rows),
        "_canonicals": [r["name"] for r in rows],
    }
    extras: dict[str, Any] = {}
    for r in rows:
        for k, v in (r.get("manifest_extras") or {}).items():
            if k in extras and extras[k] != v:
                raise ValueError(
                    f"manifest_extras.{k} conflict merging {r['name']}")
            extras[k] = v
    merged.update(extras)
    return merged


def ada_manifest_rows(reg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """exposed name -> manifest entry, for every registry row whose
    ada-voice/ada-dev surface is a tools.d module."""
    by_surface: dict[str, list[dict[str, Any]]] = {}
    for row in reg.get("tools", []):
        if (row.get("kind") != "tool" or row.get("status") == "disabled"
                or is_alias_row(row)):
            continue
        agents = row.get("agents") or []
        if not ({"ada-voice", "ada-dev"} & set(agents)):
            continue
        if not is_tools_d_row(row):
            continue
        surf = lane_surface(row, "ada-voice") or lane_surface(row, "ada-dev")
        if not surf:
            continue
        by_surface.setdefault(surf, []).append(row)
    out = {}
    for surf, rows in sorted(by_surface.items()):
        mods = {manifest_module(r) for r in rows}
        if len(mods) > 1:
            raise ValueError(f"surface {surf}: conflicting modules {mods}")
        out[surf] = merge_manifest_rows(rows)
    return out


def ada_decl_rows(reg: dict[str, Any]) -> list[dict[str, Any]]:
    """Decl stubs for native builtin declarations (non-tools.d
    native-decl rows reachable from ada-voice/ada-dev)."""
    out = []
    for row in reg.get("tools", []):
        if (row.get("kind") != "tool" or row.get("status") == "disabled"
                or is_alias_row(row)):
            continue
        agents = set(row.get("agents") or [])
        if not agents & {"ada-voice", "ada-dev", "ada-voice-guest"}:
            continue
        if is_tools_d_row(row):
            continue
        surf = lane_surface(row, "ada-voice") or lane_surface(row, "ada-dev")
        if not surf:
            continue
        out.append({
            "name": surf,
            "canonical": row["name"],
            "policy": row.get("policy"),
            "secondary": bool(row.get("secondary")),
            "guest_scoped": "ada-voice-guest" in agents,
            "mutates": bool(row.get("mutates")),
            "sig": row.get("sig"),
            "req": row.get("req"),
            "source": row.get("source"),
            "channels": row.get("channels"),
        })
    return sorted(out, key=lambda d: d["name"])


def ada_channel_decls(reg: dict[str, Any]) -> dict[str, list[str]]:
    """channel -> sorted exposed decl names served on that channel.

    Names are the DECLARED surface names — builtin decl names and tools.d
    manifest keys share one namespace (that is what realtime_provider's
    `excluded` set matches on). A row restricted by `channels:` drops out
    of the channels it does not list; absent `channels:` serves all.
    """
    out: dict[str, set[str]] = {c: set() for c in CHANNELS}
    for row in reg.get("tools", []):
        if (row.get("kind") != "tool" or row.get("status") == "disabled"
                or is_alias_row(row)):
            continue
        agents = set(row.get("agents") or [])
        if not agents & {"ada-voice", "ada-dev", "ada-voice-guest"}:
            continue
        surf = (lane_surface(row, "ada-voice")
                or lane_surface(row, "ada-dev")
                or lane_surface(row, "ada-voice-guest"))
        if not surf:
            continue
        for ch in row_channels(row):
            out[ch].add(surf)
    return {c: sorted(names) for c, names in out.items()}


def ocb_tool_rows(reg: dict[str, Any]) -> list[dict[str, Any]]:
    """ada-control bridge tool list — one entry per exposed name."""
    out = []
    for row in reg.get("tools", []):
        if (row.get("kind") != "tool" or row.get("status") == "disabled"
                or is_alias_row(row)):
            continue
        if "ada-ocb" not in (row.get("agents") or []):
            continue
        spec = (row.get("surfaces") or {}).get("ada-ocb")
        for name in surface_names(spec):
            entry = {
                "name": name,
                "canonical": row["name"],
                "policy": row.get("policy"),
                "sig": row.get("sig"),
            }
            if row.get("mutates"):
                entry["mutates"] = True
            out.append(entry)
    return sorted(out, key=lambda t: t["name"])


def opencode_mcp_block(reg: dict[str, Any]) -> dict[str, Any]:
    """opencode.json `mcp` block — provider rows carrying an `opencode:`
    launch mapping (mcp.ada_control today)."""
    block: dict[str, Any] = {}
    for row in reg.get("tools", []):
        if row.get("kind") != "provider" or "ada-ocb" not in (
                row.get("agents") or []):
            continue
        spec = row.get("opencode") or {}
        key = spec.get("server_key") or lane_surface(row, "ada-ocb")
        if not key:
            continue
        entry = {"type": spec.get("type", "local")}
        if spec.get("command"):
            entry["command"] = spec["command"]
        if spec.get("enabled") is not None:
            entry["enabled"] = spec["enabled"]
        if spec.get("timeout_ms") is not None:
            entry["timeout"] = spec["timeout_ms"]
        block[key] = entry
    return {"mcp": block}


def opencode_serve_mcp_blocks(reg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """host -> mcp-server entries for ~/.config/opencode-serve/opencode.json.

    Provider rows carrying an `opencode_serve:` spec declare entries in a
    host's opencode-serve config — the OPENCODE_CONFIG override layer that
    `opencode serve` units load on top of the global
    ~/.config/opencode/opencode.json (card
    gen-tool-surfaces-check-opencode-serve-config). Unlike `opencode:`
    specs (canonical ada-voice opencode/opencode.json — relative commands
    only), serve specs are per-host and may carry host-absolute paths.
    `hosts:` scopes which hosts' serve configs get the entry,
    `server_key` names the mcp key; remaining keys pass through verbatim
    with timeout_ms -> timeout (same convention as `opencode:`).
    """
    out: dict[str, dict[str, Any]] = {}
    for row in reg.get("tools", []):
        if row.get("kind") != "provider":
            continue
        spec = row.get("opencode_serve") or {}
        hosts = spec.get("hosts") or []
        key = spec.get("server_key")
        if hosts or key:
            if not hosts or not key:
                raise ValueError(
                    f"{row['name']}: opencode_serve needs both "
                    "hosts: and server_key:")
        else:
            continue
        entry = {k: v for k, v in spec.items()
                 if k not in ("hosts", "server_key")}
        if "timeout_ms" in entry:
            entry["timeout"] = entry.pop("timeout_ms")
        for host in hosts:
            out.setdefault(str(host), {})[key] = entry
    return {h: dict(sorted(b.items())) for h, b in sorted(out.items())}


# ------------------------------------------------------- devin resolution

def _load_gen_mcp_config():
    path = REPO / "scripts" / "generate-mcp-config.py"
    spec = importlib.util.spec_from_file_location("gen_mcp_config", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def devin_servers(reg: dict[str, Any], mcp: dict[str, Any], host: str,
                  profile: str) -> dict[str, Any]:
    """kind=provider rows with surfaces.devin -> mcpServers entries,
    resolved through ssot.mcp.yml (endpoints + wrappers; secrets stay
    as <PRIVATE_*> placeholders — never in the registry)."""
    gmc = _load_gen_mcp_config()
    out: dict[str, Any] = {}
    for row in reg.get("tools", []):
        if row.get("kind") != "provider":
            continue
        if "devin" not in (row.get("agents") or []):
            continue
        key = lane_surface(row, "devin")
        if not key:
            continue
        cfg = (mcp.get("servers") or {}).get(key)
        if cfg is None:
            raise ValueError(
                f"{row['name']}: surfaces.devin={key!r} has no "
                "ssot.mcp.yml servers entry")
        cfg = gmc.merge_host_overrides(dict(cfg), gmc.normalize_host(host))
        row_disabled = row.get("status") == "disabled"
        cfg_status = cfg.get("status")
        # scope decides WHERE a server exists — it applies even to
        # disabled rows (a disabled stub still shouldn't leak onto
        # hosts the scope excludes)
        scope = cfg.get("scope")
        if scope is not None and not gmc.scope_includes_host(
                scope, gmc.normalize_host(host), mcp):
            continue
        if not row_disabled:
            # retired-* drops out entirely; blocked stays as a
            # {"disabled": true} entry (live mcp_config.json convention)
            if cfg_status not in ("operational", "blocked"):
                continue
            if not gmc.should_include_for_target(cfg, "devin"):
                continue
        disabled = row_disabled or cfg_status == "blocked"
        try:
            server = gmc.build_server_config(key, cfg, mcp, profile)
        except (ValueError, KeyError) as e:
            if disabled:
                server = {}
            else:
                raise ValueError(f"{row['name']} ({key}): {e}")
        if disabled:
            # live mcp_config.json convention is "disabled": true
            server["disabled"] = True
        out[key] = server
    return dict(sorted(out.items()))


def _launchers_of(server: dict[str, Any]) -> list[str]:
    """Script-file basenames a generated mcpServers entry invokes —
    command plus args that resolve to .sh/.py/.json files. Infra
    supervisors (mcp-single-instance.sh, mcp-allowlist.py,
    mcp-stdio-bridge.py) are included; the drift check treats them as
    always-documented."""
    out = []
    for tok in [server.get("command")] + list(server.get("args") or []):
        if not isinstance(tok, str):
            continue
        base = Path(tok).name
        # only deployment-style script names count as launchers — bare
        # repo-relative files (server.py, config.json) are noise, and
        # path args only count when they live under mcp-scripts/
        if "/" in tok and "/mcp-scripts/" in tok and \
                _SCRIPT_ARG_RE.match(base):
            out.append(base)
        elif base.startswith(("mcp-", "run-", "allowlist.")) and \
                _SCRIPT_ARG_RE.match(base):
            out.append(base)
    return sorted(set(out))


def devin_wrappers_expected(reg: dict[str, Any], mcp: dict[str, Any],
                            host: str, profile: str) -> list[dict[str, Any]]:
    """Expected server->launcher bindings for ssot.mcp-wrappers.yml,
    derived from the GENERATED mcpServers entries (the same resolution
    live mcp_config.json goes through). Env VALUES are reduced to keys —
    secrets never land here."""
    servers = devin_servers(reg, mcp, host, profile)
    canon = {lane_surface(r, "devin"): r["name"]
             for r in reg.get("tools", [])
             if r.get("kind") == "provider" and "devin" in (
                 r.get("agents") or [])}
    out = []
    for key, server in servers.items():
        if server.get("disabled"):
            continue
        launchers = _launchers_of(server)
        if not launchers:
            continue
        entry = {"server": key, "canonical": canon.get(key, key),
                 "launchers": launchers}
        env = server.get("env") or {}
        if env:
            entry["env_keys"] = sorted(env.keys())
        out.append(entry)
    return sorted(out, key=lambda e: e["server"])


# ------------------------------------------------------------ emitters

def emit_all(reg: dict[str, Any], mcp: dict[str, Any], host: str,
             profile: str) -> dict[str, tuple[str, str]]:
    """relpath -> (text, kind) for every generated artifact."""
    files: dict[str, tuple[str, str]] = {}

    manifest = ada_manifest_rows(reg)
    manifest_mutates = ada_manifest_surfaces(reg)
    lines = [MARKER,
             "# merge under `tools:` in <ada-voice>/backend/tools.d/"
             "manifest.yml — hand edits outside generated blocks stay "
             "legal during transition (agent-tool-federation.md phase 3)",
             "tools:"]
    for surf in sorted(manifest):
        spec = manifest[surf]
        canon = ", ".join(spec.pop("_canonicals"))
        lines.append(f"  # canonical: {canon}")
        if manifest_mutates.get(surf):
            lines.append("  # mutates: true — registry flag: read-tier "
                         "surface with arg/action-scoped writes "
                         "(vocab.mutates); manifest contract has no "
                         "mutates key, gates stay in-tool/at the door")
        lines.append(f"  {surf}:")
        lines.append(f"    module: {spec['module']}")
        lines.append(f"    policy: {spec['policy']}")
        lines.append(f"    secondary_allowed: {str(spec['secondary_allowed']).lower()}")
        lines.append(f"    timeout_s: {spec['timeout_s']}")
        for k in sorted(spec):
            if k in ("module", "policy", "secondary_allowed", "timeout_s"):
                continue
            v = spec[k]
            if isinstance(v, list):
                lines.append(f"    {k}:")
                lines += [f"    - {i}" for i in v]
            else:
                lines.append(f"    {k}: {v}")
    files["ada-voice/tools.d.manifest.yml"] = ("\n".join(lines) + "\n", "yaml")

    decls = ada_decl_rows(reg)
    dlines = [MARKER,
              "# decl stubs for native builtin declarations — full schemas",
              "# stay at backend/realtime_provider.py until phase-4",
              "# adoption; this file is the drift/coverage baseline.",
              "decls:"]
    for d in decls:
        dlines.append(f"- name: {d['name']}")
        dlines.append(f"  canonical: {d['canonical']}")
        dlines.append(f"  policy: {d['policy']}")
        dlines.append(f"  secondary: {str(d['secondary']).lower()}")
        dlines.append(f"  guest_scoped: {str(d['guest_scoped']).lower()}")
        if d.get("mutates"):
            dlines.append("  mutates: true")
        if d.get("sig"):
            dlines.append(f"  sig: {d['sig']}")
        if d.get("req"):
            dlines.append(f"  req: {d['req']}")
        if d.get("channels"):
            dlines.append("  channels:")
            dlines += [f"  - {c}" for c in d["channels"]]
    alias_map = ada_alias_map(reg)
    if alias_map["ada-voice"]:
        dlines.append("aliases:  # alias_of rows — live-routable during")
        dlines.append("           # transition, emit no decl (agent.info collapse)")
        for name, canon in sorted(alias_map["ada-voice"].items()):
            dlines.append(f"  {name}: {canon}")
    files["ada-voice/realtime_provider.decls.yml"] = (
        "\n".join(dlines) + "\n", "yaml")

    chan = ada_channel_decls(reg)
    clines = [MARKER,
              "# per-session-channel declaration subsets — the names a",
              "# channel's session may declare (builtin decls + tools.d",
              "# manifest keys; voice-only rows drop out of text",
              "# channels). realtime_provider unions the complement into",
              "# its env-derived excluded set on top of",
              "# ADA_EXCLUDED_TOOLS/ADA_INCLUDED_TOOLS (env stays the",
              "# operator override). Registry rows carry `channels:`;",
              "# absent means every channel. Card",
              "# nesttools-channel-aware-decls.",
              "decls:"]
    for c in CHANNELS:
        clines.append(f"  {c}:")
        clines += [f"  - {n}" for n in chan[c]]
    files["ada-voice/channel-decls.yml"] = (
        "\n".join(clines) + "\n", "yaml")

    ocp = opencode_mcp_block(reg)
    files["ada-ocb/opencode.mcp.json"] = (
        json.dumps({"_generated": JSON_MARKER, **ocp}, indent=2,
                   ensure_ascii=False) + "\n", "json")

    tools = ocb_tool_rows(reg)
    ocb_doc: dict[str, Any] = {"_generated": JSON_MARKER,
                               "server": "ada-control", "tools": tools}
    if ada_alias_map(reg)["ada-ocb"]:
        ocb_doc["aliases"] = dict(sorted(ada_alias_map(reg)["ada-ocb"].items()))
    files["ada-ocb/ada-control.tools.json"] = (
        json.dumps(ocb_doc, indent=2, ensure_ascii=False) + "\n", "json")

    for serve_host, mcp_block in sorted(
            opencode_serve_mcp_blocks(reg).items()):
        files[f"ada-ocb/opencode-serve.mcp.{gmc_host(serve_host)}.json"] = (
            json.dumps({"_generated": JSON_MARKER, "mcp": mcp_block},
                       indent=2, ensure_ascii=False) + "\n", "json")

    servers = devin_servers(reg, mcp, host, profile)
    files[f"devin/mcpServers.{gmc_host(host)}.json"] = (
        json.dumps({"_generated": JSON_MARKER,
                    "mcpServers": servers}, indent=2,
                   ensure_ascii=False) + "\n", "json")

    wrappers = devin_wrappers_expected(reg, mcp, host, profile)
    wlines = [MARKER,
              "# expected server->launcher bindings for",
              "# docs/ssot/infrastructure/ssot.mcp-wrappers.yml — env and",
              "# header VALUES are reduced to keys (secrets stay in",
              "# ~/.config/secrets / live mcp_config.json).",
              "wrappers:"]
    for w in wrappers:
        wlines.append(f"- server: {w['server']}")
        wlines.append(f"  canonical: {w['canonical']}")
        wlines.append("  launchers:")
        wlines += [f"  - {l}" for l in w["launchers"]]
        if w.get("env_keys"):
            wlines.append("  env_keys:")
            wlines += [f"  - {k}" for k in w["env_keys"]]
    files[f"devin/mcp-wrappers.expected.{host}.yml"] = (
        "\n".join(wlines) + "\n", "yaml")

    return files


def gmc_host(host: str) -> str:
    return re.sub(r"[-.]+", "_", host).strip("_").lower()


# ------------------------------------------------------------- drift check

def _mcp_tool_names(source: str) -> set[str]:
    """Function names decorated with @mcp.tool / @tool in ada_mcp.py
    source — the ada-ocb bridge's live tool surface."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            f = dec.func if isinstance(dec, ast.Call) else dec
            if (isinstance(f, ast.Attribute) and f.attr == "tool"
                    ) or (isinstance(f, ast.Name) and f.id == "tool"):
                names.add(node.name)
    return names


def _ssh_cat(host: str, path: str, timeout: int = 20) -> str:
    """Read a remote file over ssh (BatchMode — key auth only, no
    prompts). Raises OSError on any failure."""
    p = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
         host, "cat", "--", path],
        capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise OSError(
            (p.stderr or "").strip()[:200] or f"ssh rc={p.returncode}")
    return p.stdout


def _opencode_serve_text(args, host: str) -> str | None:
    """Live ~/.config/opencode-serve/opencode.json for a declared serve
    host. --opencode-serve-config overrides win (host=path pairs, or a
    bare path applied to every declared host — single-host drift tests);
    otherwise ssh cat (BatchMode, underscores -> hyphens)."""
    for spec in getattr(args, "opencode_serve_config", None) or []:
        if "=" in spec:
            h, p = spec.split("=", 1)
            if h != host:
                continue
        else:
            p = spec
        try:
            return Path(p).expanduser().read_text(encoding="utf-8")
        except OSError:
            return None
    if args.repo_only:
        return None
    try:
        return _ssh_cat(host.replace("_", "-"),
                        "~/.config/opencode-serve/opencode.json")
    except Exception:
        return None


# repo-relative live surfaces the drift gate compares against
ADA_VOICE_LIVE_FILES = (
    "backend/tools.d/manifest.yml",
    "backend/realtime_provider.py",
    "opencode/opencode.json",
    "opencode/ada_mcp.py",
)


def _ada_live_texts(args) -> tuple[dict[str, str | None], str]:
    """Fetch the ada-voice live surface files for the drift gate.

    Returns ({relpath: text|None}, source-description). Source is the
    canonical checkout pinned by --ada-voice-host (ssh — fleet clones
    drift, see nesttools-checkout-drift), or the local --ada-voice-repo
    checkout. Explicit --opencode-json/--ada-mcp local overrides still
    win for their files.
    """
    out: dict[str, str | None] = {}
    if args.ada_voice_host:
        src = (f"ssh://{args.ada_voice_host}"
               " ~/CascadeProjects/ada-voice")
        for rel in ADA_VOICE_LIVE_FILES:
            try:
                out[rel] = _ssh_cat(
                    args.ada_voice_host,
                    f"~/CascadeProjects/ada-voice/{rel}")
            except Exception:
                out[rel] = None
    else:
        av = Path(args.ada_voice_repo).expanduser()
        src = str(av)
        for rel in ADA_VOICE_LIVE_FILES:
            p = av / rel
            try:
                out[rel] = p.read_text(encoding="utf-8")
            except OSError:
                out[rel] = None
    if args.opencode_json:
        p = Path(args.opencode_json)
        try:
            out["opencode/opencode.json"] = p.read_text(encoding="utf-8")
        except OSError:
            out["opencode/opencode.json"] = None
    if args.ada_mcp:
        p = Path(args.ada_mcp)
        try:
            out["opencode/ada_mcp.py"] = p.read_text(encoding="utf-8")
        except OSError:
            out["opencode/ada_mcp.py"] = None
    return out, src


_SECRET_KEY_RE = re.compile(
    r"(?i)(secret|token|password|credential|oauth|api[_-]?key)")
_SCRIPT_ARG_RE = re.compile(r"^[~/].*\.(sh|py|json)$|^[\w.-]+\.(sh|py|json)$")


def _redact(value: Any, key: str | None = None) -> Any:
    """Normalize a config value for drift comparison: token-bearing URL
    tails, secret-ish keys, header/env values and generated-only '_'
    keys collapse so secret rotation and fragment annotations never
    read as drift. Script-path args reduce to basename — the directory
    prefix (~/.config/devin/mcp-scripts) is host-deployment detail,
    the script identity is the drift signal."""
    if isinstance(value, dict):
        out = {}
        for k, v in sorted(value.items()):
            if str(k).startswith("_") or _SECRET_KEY_RE.search(str(k)):
                continue
            if k in ("headers", "env") and isinstance(v, dict):
                out[k] = {kk: "<redacted>" for kk in sorted(v)}
            else:
                out[k] = _redact(v, str(k))
        return out
    if isinstance(value, list):
        return [_redact(v, key) for v in value]
    if not isinstance(value, str):
        return value
    if key == "args" and "/" in value and _SCRIPT_ARG_RE.match(value):
        return Path(value).name
    s = re.sub(r"<PRIVATE_[A-Z_]+>", "<SECRET>", value)
    m = re.match(r"^(https?://[^/?]+)(/[^?]*)?(\?.*)?$", s)
    if m:
        # mask the last path segment — HA/mddb tokens live there; both
        # sides mask identically so real drift still compares equal
        path = m.group(2) or ""
        segs = [x for x in path.split("/") if x]
        if segs:
            segs[-1] = "<redacted>"
            path = "/" + "/".join(segs)
        return m.group(1) + path
    if re.search(r"[0-9a-f]{32,}", s):
        return "<redacted>"
    return s


def _manifest_spec_equal(gen: dict[str, Any], live: dict[str, Any]) -> list[str]:
    diffs = []
    checks = {
        "module": ("module", str),
        "policy": ("policy", str),
        "secondary_allowed": ("secondary_allowed", bool),
        "timeout_s": ("timeout_s", int),
    }
    for gk, (lk, cast) in checks.items():
        gv = gen.get(gk)
        lv = live.get(lk)
        if gv is None:
            continue
        if cast is bool:
            lv_b = bool(lv)
            if bool(gv) != lv_b:
                diffs.append(f"{lk}: registry={gv} live={lv_b}")
        elif cast is int:
            if int(gv) != int(lv or 0):
                diffs.append(f"{lk}: registry={gv} live={lv}")
        elif str(gv) != str(lv):
            diffs.append(f"{lk}: registry={gv!r} live={lv!r}")
    for k, v in gen.items():
        if k in checks or k == "_canonicals":
            continue
        if live.get(k) != v:
            diffs.append(f"{k}: registry={v!r} live={live.get(k)!r}")
    return diffs


def drift_check(args, reg, mcp, artifacts) -> dict[str, Any]:
    report: dict[str, Any] = {"failures": [], "warnings": [], "checks": {}}
    # alias_of rows: their surface names may still be live while the
    # canonical collapse rolls out — warn, don't fail (transition window)
    alias_map = ada_alias_map(reg)
    alias_voice = alias_map["ada-voice"]
    alias_ocb = alias_map["ada-ocb"]

    # -- artifact freshness: committed files == fresh generation
    out_dir = Path(args.out_dir)
    for rel, (text, _kind) in artifacts.items():
        f = out_dir / rel
        if not f.exists():
            report["failures"].append(f"artifact missing: {rel}")
        elif f.read_text(encoding="utf-8") != text:
            report["failures"].append(f"artifact drift: {rel}")

    # -- ada-voice live surfaces (canonical checkout pinned by
    # --ada-voice-host; fleet clones drift — never assume uniformity).
    # --repo-only skips every live-surface read (CI has no fleet
    # checkout): artifact freshness + ssot.mcp-wrappers/ansible-pool
    # binding checks still gate; live drift stays with the scheduled
    # tool-surfaces-drift-check job on idc03.
    if args.repo_only:
        report["checks"]["live-surfaces"] = "skipped (--repo-only)"
        live_texts: dict[str, str | None] = {}
        live_src = ""
    else:
        live_texts, live_src = _ada_live_texts(args)

    manifest_text = live_texts.get("backend/tools.d/manifest.yml")
    if manifest_text is not None:
        live_tools = ((yaml.safe_load(manifest_text) or {})
                      .get("tools") or {})
        gen_manifest = ada_manifest_rows(reg)
        for name, live in sorted(live_tools.items()):
            gen = gen_manifest.get(name)
            if gen is None:
                if name in alias_voice:
                    report["warnings"].append(
                        f"ada-voice manifest alias (transition): {name} "
                        f"-> {alias_voice[name]}")
                else:
                    report["failures"].append(
                        f"ada-voice manifest live_undeclared: {name}")
                continue
            for d in _manifest_spec_equal(gen, live):
                report["failures"].append(
                    f"ada-voice manifest {name} {d}")
        for name in sorted(set(gen_manifest) - set(live_tools)):
            report["warnings"].append(
                f"ada-voice manifest declared_not_live: {name}")
        report["checks"]["ada-voice.manifest"] = {
            "live": len(live_tools), "generated": len(gen_manifest)}
    elif not args.repo_only:
        report["warnings"].append(
            f"ada-voice manifest not readable at {live_src} "
            "— manifest check skipped")

    provider_text = live_texts.get("backend/realtime_provider.py")
    if provider_text is not None:
        live_names = _ast_decl_names(provider_text)
        gen_names = {d["name"] for d in ada_decl_rows(reg)}
        for n in sorted(live_names - gen_names):
            if n in alias_voice:
                report["warnings"].append(
                    f"realtime_provider alias (transition): {n} "
                    f"-> {alias_voice[n]}")
            else:
                report["failures"].append(
                    f"realtime_provider live_undeclared decl: {n}")
        for n in sorted(gen_names - live_names):
            report["warnings"].append(
                f"realtime_provider declared_not_live decl: {n}")
        report["checks"]["ada-voice.decls"] = {
            "live": len(live_names), "generated": len(gen_names)}

    ocp_text = live_texts.get("opencode/opencode.json")
    if ocp_text is not None:
        live = json.loads(ocp_text)
        gen = opencode_mcp_block(reg)["mcp"]
        live_mcp = live.get("mcp") or {}
        for k in sorted(set(live_mcp) | set(gen)):
            if k not in gen:
                report["failures"].append(
                    f"opencode.json mcp live_undeclared server: {k}")
            elif k not in live_mcp:
                report["failures"].append(
                    f"opencode.json mcp declared_not_live server: {k}")
            elif _redact(live_mcp[k]) != _redact(gen[k]):
                report["failures"].append(
                    f"opencode.json mcp {k}: entry mismatch")
        report["checks"]["ada-ocb.opencode"] = {
            "live": sorted(live_mcp), "generated": sorted(gen)}
    elif not args.repo_only:
        report["warnings"].append(
            f"opencode.json not readable at {live_src} — skipped")

    mcp_text = live_texts.get("opencode/ada_mcp.py")
    if mcp_text is not None:
        bridge_names = _mcp_tool_names(mcp_text)
        gen_names = {t["name"] for t in ocb_tool_rows(reg)}
        for n in sorted(bridge_names - gen_names):
            if n in alias_ocb:
                report["warnings"].append(
                    f"ada_mcp.py alias (transition): {n} "
                    f"-> {alias_ocb[n]}")
            else:
                report["failures"].append(
                    f"ada_mcp.py live_undeclared tool: {n}")
        for n in sorted(gen_names - bridge_names):
            report["warnings"].append(
                f"ada_mcp.py declared_not_live tool: {n}")
        report["checks"]["ada-ocb.bridge"] = {
            "live": len(bridge_names), "generated": len(gen_names)}
    elif not args.repo_only:
        report["warnings"].append(
            f"ada_mcp.py not readable at {live_src} — skipped")

    # -- opencode-serve per-host surfaces: ~/.config/opencode-serve/
    # opencode.json is the OPENCODE_CONFIG override `opencode serve`
    # units load on top of the global ~/.config/opencode/opencode.json —
    # a different file from the canonical ada-voice opencode.json checked
    # above (card gen-tool-surfaces-check-opencode-serve-config). Only
    # hosts with a committed opencode-serve.mcp.<host>.json artifact are
    # checked; the artifact's own mcp block is the expected side.
    if not args.repo_only:
        for rel, (text, _kind) in artifacts.items():
            prefix = "ada-ocb/opencode-serve.mcp."
            if not (rel.startswith(prefix) and rel.endswith(".json")):
                continue
            host = rel[len(prefix):-len(".json")]
            gen = json.loads(text).get("mcp") or {}
            live_text = _opencode_serve_text(args, host)
            if live_text is None:
                report["warnings"].append(
                    f"opencode-serve config not readable on {host} — "
                    "serve mcp check skipped")
                continue
            live_mcp = json.loads(live_text).get("mcp") or {}
            for k in sorted(set(live_mcp) | set(gen)):
                if k not in gen:
                    report["failures"].append(
                        f"opencode-serve {host} mcp live_undeclared "
                        f"server: {k}")
                elif k not in live_mcp:
                    report["failures"].append(
                        f"opencode-serve {host} mcp declared_not_live "
                        f"server: {k}")
                elif _redact(live_mcp[k]) != _redact(gen[k]):
                    report["failures"].append(
                        f"opencode-serve {host} mcp {k}: entry mismatch")
            report["checks"][f"ada-ocb.opencode-serve.{host}"] = {
                "live": sorted(live_mcp), "generated": sorted(gen)}

    # -- devin live surfaces
    gen_servers = devin_servers(reg, mcp, args.host, args.profile)
    if args.mcp_config:
        cfg_path = Path(args.mcp_config).expanduser()
        if cfg_path.exists():
            live = json.loads(cfg_path.read_text(encoding="utf-8"))
            live_servers = live.get("mcpServers") or {}
            for k in sorted(set(live_servers) - set(gen_servers)):
                report["failures"].append(
                    f"mcp_config live_undeclared server: {k}")
            for k in sorted(set(gen_servers) - set(live_servers)):
                report["failures"].append(
                    f"mcp_config declared_not_live server: {k}")
            for k in sorted(set(live_servers) & set(gen_servers)):
                if _redact(live_servers[k]) != _redact(gen_servers[k]):
                    report["failures"].append(
                        f"mcp_config {k}: entry mismatch")
            report["checks"]["devin.mcp_config"] = {
                "live": len(live_servers), "generated": len(gen_servers)}
        else:
            report["warnings"].append(
                f"mcp_config not found at {cfg_path} — skipped")
    else:
        report["warnings"].append(
            "no --mcp-config given — devin mcpServers drift skipped")

    wrappers_path = Path(args.wrappers) if args.wrappers else SSOT_WRAPPERS
    if wrappers_path.exists():
        live_w = load_yaml(wrappers_path).get("wrappers") or []
        live_bindings = {}
        for w in live_w:
            if w.get("status") in (None, "active") and w.get("server"):
                live_bindings.setdefault(w["server"], []).append(
                    Path(str(w.get("file") or "")).name)
        gen_bindings = {w["server"]: w
                        for w in devin_wrappers_expected(
                            reg, mcp, args.host, args.profile)}
        # launchers documented anywhere: wrappers `file:` rows (any
        # status) plus the ansible deployment pools
        documented = set()
        for w in live_w:
            if w.get("file"):
                documented.add(Path(str(w["file"])).name)
        for pool in sorted(REPO.glob(
                "ansible/files/**/mcp-scripts/*")):
            if pool.is_file():
                documented.add(pool.name)
        active = {s: [] for s in live_bindings}
        for srv, files in live_bindings.items():
            active[srv] = sorted({Path(f).name for f in files})
        # orphan check runs against the full declared devin keyspace —
        # a binding for an omen-only server is not orphan on dell
        declared = {lane_surface(r, "devin")
                    for r in reg.get("tools", [])
                    if r.get("kind") == "provider" and "devin" in (
                        r.get("agents") or [])}
        for srv in sorted(set(active) - set(gen_bindings)):
            if srv not in declared:
                report["failures"].append(
                    f"mcp-wrappers active binding has no registry row: {srv}")
        for srv, w in sorted(gen_bindings.items()):
            if srv not in gen_servers:
                continue
            want = set(w["launchers"])
            if not want:
                continue
            bound = set(active.get(srv) or [])
            if not bound:
                report["failures"].append(
                    f"mcp-wrappers missing active binding for server: {srv}")
            elif not (want & bound):
                report["warnings"].append(
                    f"mcp-wrappers {srv}: generated launchers "
                    f"{sorted(want)} vs bound {sorted(bound)} — review")
            for launcher in sorted(want - documented):
                report["failures"].append(
                    f"mcp-wrappers launcher not documented in "
                    f"ssot.mcp-wrappers.yml or ansible pool: {launcher}")
        report["checks"]["devin.mcp-wrappers"] = {
            "expected": len(gen_bindings),
            "live_bound_servers": len(active)}

    return report


# ------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="drift gate: artifacts + live surfaces vs registry")
    ap.add_argument("--repo-only", action="store_true",
                    help="with --check: skip live-surface reads (ada-voice/"
                         "opencode/ada_mcp/mcp_config) — gates artifact "
                         "freshness + ssot.mcp-wrappers/ansible-pool "
                         "bindings only. For CI runners with no fleet "
                         "checkout; live drift stays with the scheduled "
                         "tool-surfaces-drift-check job on idc03.")
    ap.add_argument("--out-dir", "--outdir", dest="out_dir",
                    default=str(DEFAULT_OUT),
                    help="artifact output root "
                         f"(default {DEFAULT_OUT})")
    ap.add_argument("--surface", choices=["all", "ada-voice", "ada-ocb",
                                          "devin"], default="all",
                    help="emit only one lane's artifacts "
                         "(ada-voice|ada-ocb|devin; default all)")
    ap.add_argument("--host", default="tony_omen",
                    help="devin-lane host for scope/per_host resolution "
                         "(default tony_omen — richest agent-lane surface)")
    ap.add_argument("--profile", default=None,
                    help="ssot.mcp.yml profile (default: generation.default_profile)")
    ap.add_argument("--ada-voice-repo", default=None,
                    help="local ada-voice checkout for drift checks "
                         "(default: canonical --ada-voice-host pin)")
    ap.add_argument("--ada-voice-host", default=None,
                    help="ssh host whose ~/CascadeProjects/ada-voice is "
                         "the canonical live surface for --check drift "
                         "(default idc03 — fleet clones drift, card "
                         "nesttools-checkout-drift)")
    ap.add_argument("--opencode-json", default=None,
                    help="live opencode.json path (default: canonical "
                         "ada-voice source)")
    ap.add_argument("--ada-mcp", default=None,
                    help="live ada_mcp.py path (default: canonical "
                         "ada-voice source)")
    ap.add_argument("--opencode-serve-config", action="append",
                    default=[], metavar="HOST=PATH",
                    help="local ~/.config/opencode-serve/opencode.json "
                         "override for --check drift (repeatable "
                         "host=path pairs; a bare PATH applies to every "
                         "declared serve host)")
    ap.add_argument("--mcp-config", default=None,
                    help="live devin mcp_config.json path")
    ap.add_argument("--wrappers", default=None,
                    help="ssot.mcp-wrappers.yml path (default repo file)")
    ap.add_argument("--ssot-tools", default=str(SSOT_TOOLS))
    ap.add_argument("--ssot-mcp", default=str(SSOT_MCP))
    ap.add_argument("--json", action="store_true",
                    help="machine-readable drift report")
    args = ap.parse_args()

    reg = load_yaml(Path(args.ssot_tools))
    mcp = load_yaml(Path(args.ssot_mcp))
    profile = args.profile or os.environ.get("DEVIN_MCP_PROFILE") or (
        mcp.get("generation") or {}).get("default_profile", "home")
    args.profile = profile

    # canonical pin: --check compares against the idc03 production
    # checkout unless an explicit local repo/host override is given —
    # fleet ada-voice clones drift (tools.d 20-41 modules/host), so the
    # runner's own checkout is never assumed canonical.
    if args.ada_voice_host is None and args.ada_voice_repo is None:
        if args.check:
            args.ada_voice_host = "idc03"
        else:
            args.ada_voice_repo = str(ADA_VOICE)

    artifacts = emit_all(reg, mcp, args.host, profile)
    if args.surface != "all":
        artifacts = {rel: v for rel, v in artifacts.items()
                     if rel.split("/", 1)[0] == args.surface}

    if args.check:
        report = drift_check(args, reg, mcp, artifacts)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            for c in report["checks"]:
                print(f"check {c}: {report['checks'][c]}")
            for w in report["warnings"]:
                print(f"WARN  {w}")
            for f_ in report["failures"]:
                print(f"FAIL  {f_}")
            print(f"\n{len(report['failures'])} failure(s), "
                  f"{len(report['warnings'])} warning(s)")
        return 1 if report["failures"] else 0

    out_dir = Path(args.out_dir)
    for rel, (text, _kind) in artifacts.items():
        f = out_dir / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        print(f"wrote {f.relative_to(REPO) if f.is_relative_to(REPO) else f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
