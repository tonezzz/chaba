#!/usr/bin/env python3
"""DevJev deterministic renderer (T0). Concept §6.3. No model. No execution.

render(block, params) -> RenderedArtifact. Same input -> byte-identical output
(clean provider-free replay). Substitutes {{slots}}; composes prep + run; fills
needs/artifacts/timeout; records provenance. NEVER sets authority keys; NEVER
emits secrets; output is non-executing until the verifier passes.

Stdlib + pyyaml. No network. No provider calls. No pack code is executed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import yaml

SCHEMA_VERSION = 1
RENDERER_VERSION = "devjev-renderer-0.1.0"

# Authority keys that must never be rendered (concept §6.4 guard; reuses the
# composition-lane FORBIDDEN set, extended). Presence = guard violation.
FORBIDDEN_AUTHORITY_KEYS = (
    "allowed_paths", "tools", "credentials", "human_gate", "permissions",
    "authorize", "grant_access", "api_key", "apikey", "secret", "secrets",
    "token", "password", "passwd", "private_key", "access_token",
    "refresh_token", "authorization",
)

# Heuristic secret-VALUE patterns. Secret NAMES are fine; secret VALUES are not.
SECRET_VALUE_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"(?i)\b(api[_-]?key|secret|token|password|passwd)\b\s*[:=]\s*\S+"),
)

# Strict contract (concept §6.4; mirrors composition-lane CONTRACT_KEYS).
CONTRACT_KEYS = ("needs", "consumes", "produces", "venv", "prep", "run",
                 "timeout")

PARAM_KINDS = ("structural", "resource", "path", "scalar", "enum", "string",
               "secret-reference", "flag")
PARAM_SOURCES = ("hard-invariant", "designer", "task-input", "devjev-inferred",
                 "catalog-default", "placeholder")
# precedence, highest wins (concept §5.2)
SOURCE_PRECEDENCE = {s: i for i, s in enumerate(PARAM_SOURCES)}

UNRESOLVED_RE = re.compile(r"\{\{\s*[a-zA-Z_][a-zA-Z0-9_]*\s*\}\}|\{\{[^}]*\}\}")
SLOT_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
# `{slot}` alias (concept §4); only substituted when key is a known param,
# so literal shell braces are left untouched.
SLOT_RE_SINGLE = re.compile(r"(?<!\{)\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}(?!\})")

# Two-phase order (concept §5.3): structure first, then content.
STRUCTURE_KINDS = ("structural",)
CONTENT_KINDS = ("resource", "path", "scalar", "enum", "string",
                 "secret-reference", "flag")


@dataclass
class RenderedArtifact:
    pack_yml: str
    pack: dict
    outputs: dict = field(default_factory=dict)      # extra emitted files
    params_resolved: dict = field(default_factory=dict)
    provenance: dict = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION

    def replay_key(self) -> str:
        return self.pack_yml


# ---------------------------------------------------------------------------
# parameter validation + resolution
# ---------------------------------------------------------------------------

def _is_placeholder(v: Any) -> bool:
    return isinstance(v, str) and (bool(UNRESOLVED_RE.search(v))
                                   or v.strip() in ("", "__PLACEHOLDER__",
                                                    "PLACEHOLDER", "TODO"))


def _value_type_ok(kind: str, type_hint: str | None, v: Any) -> bool:
    if v is None:
        return False
    if kind == "flag":
        return isinstance(v, bool)
    if kind == "secret-reference":
        return isinstance(v, str) and not _looks_like_secret_value(v)
    if type_hint == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if type_hint == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if type_hint == "boolean":
        return isinstance(v, bool)
    if type_hint == "array":
        return isinstance(v, list)
    if type_hint == "object":
        return isinstance(v, dict)
    if kind == "scalar":
        return isinstance(v, (int, float, bool, str)) and not isinstance(v, dict)
    # string / path / enum / structural / resource default
    return isinstance(v, (str, int, float, bool)) or isinstance(v, (list, dict))


def _looks_like_secret_value(v: Any) -> bool:
    if not isinstance(v, str):
        return False
    return any(p.search(v) for p in SECRET_VALUE_PATTERNS)


def validate_param_value(pdef: dict, value: Any) -> list[str]:
    """Validate one value against its parameter definition. Returns errors."""
    errs: list[str] = []
    name = pdef.get("name", "?")
    kind = pdef.get("kind", "string")
    type_hint = pdef.get("type")

    if _is_placeholder(value):
        errs.append(f"param {name}: unresolved placeholder")
        return errs
    if not _value_type_ok(kind, type_hint, value):
        errs.append(f"param {name}: type mismatch for kind={kind} type={type_hint}")
        return errs
    if pdef.get("enum") is not None and value not in pdef["enum"]:
        errs.append(f"param {name}: not in enum {pdef['enum']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if pdef.get("min") is not None and value < pdef["min"]:
            errs.append(f"param {name}: {value} < min {pdef['min']}")
        if pdef.get("max") is not None and value > pdef["max"]:
            errs.append(f"param {name}: {value} > max {pdef['max']}")
        mo = pdef.get("multiple_of")
        if mo:
            q = value / mo
            if abs(q - round(q)) > 1e-9:
                errs.append(f"param {name}: not multiple_of {mo}")
    if isinstance(value, str) and pdef.get("pattern"):
        if not re.fullmatch(pdef["pattern"], value):
            errs.append(f"param {name}: does not match pattern {pdef['pattern']!r}")
    if kind == "secret-reference" and _looks_like_secret_value(value):
        errs.append(f"param {name}: secret VALUE given; name only")
    return errs


def resolve_params(block: dict, provided: dict,
                   extra_sources: dict | None = None) -> tuple[dict, list[str], dict]:
    """Resolve params by precedence (concept §5.2). Returns (resolved, errors, provenance).

    Precedence high->low: hard-invariant > designer > task-input >
    devjev-inferred > catalog-default > placeholder. Unknown keys -> error.
    Two-phase: structure params first, then content (rendered order).
    """
    errors: list[str] = []
    provenance: dict = {}
    pdefs = {p["name"]: p for p in block.get("params", [])}
    extra_sources = extra_sources or {}

    # unknown keys
    for k in provided:
        if k not in pdefs:
            errors.append(f"unknown parameter: {k}")

    # two-phase ordering: structure then content
    ordered = sorted(pdefs.values(),
                     key=lambda p: (0 if p["kind"] in STRUCTURE_KINDS else 1,
                                    p["name"]))

    resolved: dict = {}
    for p in ordered:
        name = p["name"]
        chosen_source = None
        value = None

        have = False
        # 1 hard invariant
        if p.get("guard"):
            value = p.get("default")
            chosen_source = "hard-invariant"
            have = True
            if name in provided and provided[name] != p.get("default"):
                errors.append(f"param {name}: hard invariant cannot be overridden")
        # 2 designer-provided
        elif name in provided and not _is_placeholder(provided[name]):
            value, chosen_source = provided[name], "designer"
            have = True
        # 3 task-input
        elif name in extra_sources.get("task-input", {}):
            value = extra_sources["task-input"][name]
            chosen_source = "task-input"
            have = True
        # 4 devjev-inferred
        elif name in extra_sources.get("devjev-inferred", {}):
            value = extra_sources["devjev-inferred"][name]
            chosen_source = "devjev-inferred"
            have = True
        # 5 catalog default
        elif p.get("default") is not None:
            value, chosen_source = p["default"], "catalog-default"
            have = True

        if not have:
            # unset. If required OR a template slot needs it, verifier catches
            # an unresolved placeholder; we never invent a value.
            if p.get("required"):
                errors.append(f"param {name}: required, unresolved")
            provenance[name] = {"source": "unset", "kind": p["kind"],
                                "guard": bool(p.get("guard")),
                                "dest": p.get("dest")}
            continue

        errs = validate_param_value(p, value)
        errors.extend(errs)

        # secret-reference: render NAME only; never a secret value
        resolved[name] = value
        provenance[name] = {
            "source": chosen_source,
            "kind": p["kind"],
            "guard": bool(p.get("guard")),
            "dest": p.get("dest"),
            "confidence": extra_sources.get("confidence", {}).get(name),
        }
    return resolved, errors, provenance


# ---------------------------------------------------------------------------
# substitution
# ---------------------------------------------------------------------------

def _substitute(node: Any, params: dict) -> Any:
    if isinstance(node, str):
        def repl(m: re.Match) -> str:
            key = m.group(1)
            if key in params:
                v = params[key]
                return v if isinstance(v, str) else _scalar_to_str(v)
            return m.group(0)  # leave unresolved; verifier catches
        s = SLOT_RE.sub(repl, node)
        # `{slot}` alias only for known params; leave literal braces otherwise
        def repl_single(m: re.Match) -> str:
            key = m.group(1)
            if key in params:
                v = params[key]
                return v if isinstance(v, str) else _scalar_to_str(v)
            return m.group(0)
        return SLOT_RE_SINGLE.sub(repl_single, s)
    if isinstance(node, list):
        return [_substitute(x, params) for x in node]
    if isinstance(node, dict):
        return {k: _substitute(v, params) for k, v in node.items()}
    return node


def _scalar_to_str(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _coerce_num(v: Any) -> Any:
    if isinstance(v, str):
        s = v.strip()
        if s in ("true", "false"):
            return s == "true"
        try:
            return int(s)
        except ValueError:
            try:
                return float(s)
            except ValueError:
                return v
    return v


# ---------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------

def render(block: dict, params: dict | None = None,
           extra_sources: dict | None = None) -> tuple[RenderedArtifact, list[str]]:
    """Deterministic render. Returns (artifact, errors). No execution."""
    params = params or {}
    errors: list[str] = []

    resolved, perr, provenance = resolve_params(block, params, extra_sources)
    errors.extend(perr)

    tpl = block.get("template", {})

    name = tpl.get("name", f"devjev-{block.get('id', 'block')}")
    needs = _substitute(tpl.get("needs", {"gpu_gb": 0, "disk_gb": 1,
                                          "ram_gb": 1, "egress_only_ok": True}),
                        resolved)
    # keep only the 4 real need keys; never render unknown need keys
    needs = {k: needs.get(k, d) for k, d in
             (("gpu_gb", 0), ("disk_gb", 1), ("ram_gb", 1),
              ("egress_only_ok", True))}
    # coerce slot-substituted numerics/bools back to native types
    for k in ("gpu_gb", "disk_gb", "ram_gb"):
        needs[k] = _coerce_num(needs[k])
    needs["egress_only_ok"] = _coerce_num(needs["egress_only_ok"])
    produces = _substitute(tpl.get("produces", tpl.get("artifacts", [])),
                           resolved)
    consumes = _substitute(tpl.get("consumes", tpl.get("fetch", [])),
                           resolved)
    requires = _substitute(tpl.get("requires", []), resolved)
    artifacts = _substitute(tpl.get("artifacts", produces), resolved)
    venv = bool(tpl.get("venv", False))
    prep = _substitute(tpl.get("prep", "echo skeleton only"), resolved)
    run = _substitute(tpl.get("run", tpl.get("run_sh",
                                             "echo skeleton only")), resolved)
    timeout = tpl.get("timeout", tpl.get("timeout_s", 600))
    timeout = _substitute(timeout, resolved) if isinstance(timeout, str) else timeout
    timeout = _coerce_num(timeout)

    pack = {
        "name": name,
        "needs": needs,
        "consumes": consumes if isinstance(consumes, list) else [consumes],
        "produces": produces if isinstance(produces, list) else [produces],
        "venv": venv,
        "prep": prep,
        "run": run,
        "timeout": timeout,
        # passthrough real-pack fields (still scanned by verifier)
        "timeout_s": timeout,
        "artifacts": artifacts if isinstance(artifacts, list) else [artifacts],
        "requires": requires if isinstance(requires, list) else [requires],
    }
    # route declared params by `dest` (concept §5.3); hard invariants win
    for p in block.get("params", []):
        dest = p.get("dest")
        if not dest or p["name"] not in resolved:
            continue
        _set_dest(pack, dest, resolved[p["name"]])

    if not pack["produces"]:
        errors.append("empty produces")

    provenance_doc = {
        "renderer_version": RENDERER_VERSION,
        "block_id": block.get("id"),
        "block_version": block.get("version"),
        "block_catalog_version": block.get("block_catalog_version", "unpinned"),
        "params": provenance,
        "deterministic": True,
        "non_executing_until_verified": True,
        "secrets_emitted": False,
        "authority_keys_set": False,
    }

    header = ("# generated by DevJev deterministic renderer "
              f"{RENDERER_VERSION}\n"
              "# non-executing until verifier passes; no secrets; no authority keys\n"
              f"# block={block.get('id')} version={block.get('version')}\n")
    body = yaml.safe_dump(pack, sort_keys=True, default_flow_style=False,
                          allow_unicode=True, width=1000)
    pack_yml = header + body

    artifact = RenderedArtifact(
        pack_yml=pack_yml, pack=pack, params_resolved=resolved,
        provenance=provenance_doc,
    )
    return artifact, errors


def _set_dest(pack: dict, dest: str, value: Any) -> None:
    """Route a param value to a pack field. dest like 'timeout_s' or 'needs.gpu_gb'."""
    parts = dest.split(".")
    node = pack
    for p in parts[:-1]:
        nxt = node.get(p)
        if not isinstance(nxt, dict):
            nxt = {}
            node[p] = nxt
        node = nxt
    node[parts[-1]] = _coerce_num(value)


def canon(o: Any) -> str:
    import json
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
