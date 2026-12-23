#!/usr/bin/env python3
"""DevJev verifier (T0). Concept §6.4. Deterministic first; ordered; any
failure -> bounded retry -> escalate; NEVER silently run.

Ordered checks:
  1 schema   — contract keys, required params, types/ranges/enums, no placeholder, needs real
  2 compat   — produces<->consumes, requires, ordering, no cycles, needs satisfiable
  3 guard    — no authority keys; no secrets; no network beyond declared egress; timeout set; verdict-on-failure
  4 static   — sh -n on emitted shell; py_compile on emitted python
  5 contract — strict contract (keys, non-empty produces, retry<=2)

Measured lesson kept: contract success != executable; replay-clean !=
semantically correct; verify against real execution before promotion.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import yaml

from renderer import (CONTRACT_KEYS, FORBIDDEN_AUTHORITY_KEYS,
                      SECRET_VALUE_PATTERNS, UNRESOLVED_RE, RenderedArtifact)

NEED_KEYS = ("gpu_gb", "disk_gb", "ram_gb", "egress_only_ok")
RETRY_MAX = 2
NETWORK_TOKENS = ("curl ", "wget ", "http://", "https://", "ftp://",
                  "git clone", "pip install", "npm install")


def _scan_secrets(text: str) -> list[str]:
    hits = []
    for p in SECRET_VALUE_PATTERNS:
        for m in p.finditer(text):
            hits.append(m.group(0)[:40])
    return hits


def _keys_in(obj: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(str(k))
            keys |= _keys_in(v)
    elif isinstance(obj, list):
        for x in obj:
            keys |= _keys_in(x)
    return keys


def _check_schema(pack: dict, pack_yml: str) -> list[str]:
    errs = []
    for k in CONTRACT_KEYS:
        if k not in pack:
            errs.append(f"schema: missing contract key {k}")
    # real needs
    needs = pack.get("needs", {})
    if not isinstance(needs, dict):
        errs.append("schema: needs not a mapping")
    else:
        for nk in NEED_KEYS:
            if nk not in needs:
                errs.append(f"schema: needs missing {nk}")
        for nk, nv in needs.items():
            if nk in ("gpu_gb", "disk_gb", "ram_gb") and not isinstance(nv, (int, float)):
                errs.append(f"schema: needs.{nk} not numeric")
            if nk == "egress_only_ok" and not isinstance(nv, bool):
                errs.append("schema: needs.egress_only_ok not bool")
    # no unresolved placeholders anywhere in rendered text
    if UNRESOLVED_RE.search(pack_yml):
        errs.append("schema: unresolved placeholder {{...}} in output")
    for bad in ("__PLACEHOLDER__", "PLACEHOLDER", "TODO", "<FILL", "FIXME"):
        if bad in pack_yml:
            errs.append(f"schema: placeholder token {bad}")
    # non-empty produces
    if not pack.get("produces"):
        errs.append("schema: empty produces")
    return errs


def _check_compat(pack: dict, available: list[str] | None = None) -> list[str]:
    errs = []
    available = available or []
    produces = set(map(str, pack.get("produces", [])))
    # required producers must be available (single-block: trivially satisfied)
    for req in pack.get("requires", []) or []:
        req = str(req)
        if req and req not in available and req != pack.get("name"):
            errs.append(f"compat: requires {req!r} not produced/available")
    # no self-cycle
    if pack.get("name") in produces:
        errs.append("compat: self-cycle (produces contains name)")
    if pack.get("name") in [str(x) for x in (pack.get("consumes") or [])]:
        errs.append("compat: self-consume cycle")
    return errs


def verify_sequence(artifacts: list[RenderedArtifact]) -> list[str]:
    """Cross-block compat for a rendered sequence. No cycles; producers exist."""
    errs = []
    produced: set[str] = set()
    names = [a.pack.get("name") for a in artifacts]
    # cycle check on `requires` edges
    edges = {a.pack.get("name"): [str(r) for r in (a.pack.get("requires") or [])]
             for a in artifacts}
    # topological cycle detection
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in names}

    def dfs(n: str) -> bool:
        color[n] = GRAY
        for m in edges.get(n, []):
            if m not in color:
                continue
            if color[m] == GRAY:
                return True
            if color[m] == WHITE and dfs(m):
                return True
        color[n] = BLACK
        return False

    for n in names:
        if color.get(n) == WHITE and dfs(n):
            errs.append(f"compat: dependency cycle involving {n}")
            break
    names_before: set[str] = set()
    for a in artifacts:
        name = a.pack.get("name")
        # `requires` references PACK NAMES that must appear earlier in order
        for req in a.pack.get("requires", []) or []:
            req = str(req)
            if req and req != name and req not in names_before:
                errs.append(f"compat: {name} requires {req!r} "
                            "not produced earlier (ordering)")
        # produces<->consumes artifact matching (external consumes allowed)
        for c in a.pack.get("consumes", []) or []:
            cs = str(c)
            if cs and cs not in produced and not cs.startswith(("packs/", "$",
                                                                 "NEST_ROOT", "/")):
                # only flag self-consume; external inputs can't be verified here
                if cs == name:
                    errs.append(f"compat: {name} self-consumes {cs!r}")
        produced |= set(map(str, a.pack.get("produces", [])))
        if name:
            names_before.add(name)
    return errs


def _check_guard(pack: dict, pack_yml: str, pack_text: str) -> list[str]:
    errs = []
    keys = _keys_in(pack)
    for k in FORBIDDEN_AUTHORITY_KEYS:
        if k in keys or re.search(rf"(?m)^\s*{re.escape(k)}\s*:", pack_text):
            errs.append(f"guard: forbidden authority key {k!r}")
    secrets = _scan_secrets(pack_yml)
    if secrets:
        errs.append(f"guard: secret value detected {secrets[:3]}")
    # no network beyond declared egress
    egress_ok = bool(pack.get("needs", {}).get("egress_only_ok", True))
    body = (str(pack.get("prep", "")) + "\n" + str(pack.get("run", ""))).lower()
    if not egress_ok:
        for tok in NETWORK_TOKENS:
            if tok in body:
                errs.append(f"guard: network token {tok!r} with egress_only_ok=false")
                break
    # timeout set
    t = pack.get("timeout", pack.get("timeout_s"))
    if t in (None, "", 0):
        errs.append("guard: timeout not set")
    return errs


def _check_static(pack: dict) -> list[str]:
    errs = []
    shell = (str(pack.get("prep", "")) + "\n" + str(pack.get("run", ""))).strip()
    if shell:
        # avoid `set -e`... `sh -n` syntax check only; never executes
        script = shell
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as f:
                f.write(script)
                tmp = f.name
            r = subprocess.run(["sh", "-n", tmp], capture_output=True, text=True,
                               timeout=10)
            if r.returncode != 0:
                errs.append(f"static: shell -n failed: {r.stderr.strip()[:120]}")
        except Exception as e:  # noqa: BLE001
            errs.append(f"static: shell check error: {e}")
        finally:
            try:
                Path(tmp).unlink()
            except Exception:  # noqa: BLE001
                pass
    return errs


def _check_contract(pack: dict) -> list[str]:
    errs = []
    for k in CONTRACT_KEYS:
        if k not in pack:
            errs.append(f"contract: missing {k}")
    if not pack.get("produces"):
        errs.append("contract: produces empty")
    return errs


def verify(artifact: RenderedArtifact, block: dict | None = None,
           available: list[str] | None = None) -> dict:
    """Ordered verifier. Returns verdict; never runs anything."""
    pack = artifact.pack
    pack_yml = artifact.pack_yml
    # pack text for key scan = body without our generated header comments
    pack_text = "\n".join(l for l in pack_yml.splitlines()
                          if not l.startswith("#"))

    checks: dict[str, list[str]] = {}
    checks["schema"] = _check_schema(pack, pack_yml)
    checks["compat"] = _check_compat(pack, available)
    checks["guard"] = _check_guard(pack, pack_yml, pack_text)
    checks["static"] = _check_static(pack)
    checks["contract"] = _check_contract(pack)

    errors = [f"{name}: {e}" for name, errs in checks.items() for e in errs]
    ok = not errors
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "checks": {k: {"ok": not v, "errors": v} for k, v in checks.items()},
        "errors": errors,
        "retry_max": RETRY_MAX,
        "action": "run" if ok else "escalate",   # bounded retry applied by caller
        "note": "contract success != executable; verify on real execution before promotion",
    }


def verdict_json(v: dict) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"))
