#!/usr/bin/env python3
"""Generic artifact-contract verifier for staged opencode profiles
(KNB-3778 / OPS-3770 follow-up).

Profiles that declare `artifact.per_card_contract: true` may let a
card add required artifact fields via `action.artifact_contract`; the
envelope carries them at `artifact.contract.required_fields`. This
verifier resolves the BASE contract from the envelope's
`artifact.schema` ref ("<repo path> #contract.required_fields" —
the fixture task.yaml's contract.required_keys, falling back to the
required_fields mapping keys) and unions the card's extra fields, so
the checked contract is always profile-floor + card-narrowing — a
card can demand MORE, never less.

Checks are structural, not semantic: every required field present and
non-empty, `card` (when required) equals the envelope card id, and
the artifact parses as a JSON object. Relevance to the card's spec
remains the prompt's job + human review — this verifier's guarantee
is that the artifact is the declared shape for THIS card, which is
what the fixture-verify.py shape-check could not express per card.
"""
import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - hosts run with pyyaml
    yaml = None

# contract_check.py -> verifiers -> opencode-lane -> evals -> repo root
REPO = Path(__file__).resolve().parents[3]
SCHEMA_RE = re.compile(r"^(?P<path>\S+)\s*#(?P<frag>\S+)$")
FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
MAX_FIELDS = 40


def _base_required_fields(schema):
    """Resolve 'path #contract.required_fields' -> [field names]."""
    m = SCHEMA_RE.match(str(schema or ""))
    if not m or yaml is None:
        return []
    p = REPO / m.group("path")
    if not p.is_file():
        return []
    try:
        data = yaml.safe_load(p.read_text()) or {}
    except Exception:
        return []
    contract = data.get("contract") or {}
    keys = contract.get("required_keys")
    if isinstance(keys, list) and keys:
        return [str(k) for k in keys]
    rf = contract.get("required_fields")
    if isinstance(rf, dict):
        return [str(k) for k in rf]
    return []


def _contract_fields(env):
    """Union of profile base fields + card-declared extras, deduped."""
    art = env.get("artifact") or {}
    base = _base_required_fields(art.get("schema"))
    extra = []
    contract = art.get("contract") or {}
    if isinstance(contract, dict):
        raw = contract.get("required_fields")
        if isinstance(raw, list):
            extra = [str(f) for f in raw
                     if isinstance(f, str) and FIELD_RE.match(f)]
    seen, out = set(), []
    for f in base + extra:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out[:MAX_FIELDS]


def _nonempty(v):
    if v is None:
        return False
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, (list, dict)):
        return len(v) > 0
    return True  # numbers/bools are present values


def verify(run_dir):
    """run_dir holds manifest.json + artifact.out (the emitted text)."""
    rd = Path(run_dir)
    checks = {}
    try:
        man = json.loads((rd / "manifest.json").read_text())
        text = (rd / "artifact.out").read_text()
    except Exception as e:
        return {"verdict": "fail",
                "checks": {"run evidence readable": False,
                           "error": str(e)[:200]}}
    env = man.get("envelope") or {}
    contract = (env.get("artifact") or {}).get("contract") or {}
    fmt = str(contract.get("format") or "json")

    fields = _contract_fields(env)
    checks["contract resolved"] = bool(fields)
    if not fields:
        return {"verdict": "fail", "checks": checks}

    if fmt == "json":
        try:
            art = json.loads(text)
        except Exception:
            art = None
        checks["artifact is JSON object"] = isinstance(art, dict)
        if not isinstance(art, dict):
            return {"verdict": "fail", "checks": checks}
        missing = [f for f in fields if f not in art]
        empty = [f for f in fields
                 if f in art and not _nonempty(art.get(f))]
        checks["required fields present"] = not missing
        checks["required fields non-empty"] = not empty
        if missing:
            checks["missing"] = ",".join(missing[:10])
        if empty:
            checks["empty"] = ",".join(empty[:10])
        # a 'card' field, when the contract demands it, must name THIS
        # card — catches artifacts verified against the wrong envelope
        if "card" in fields:
            cid = str(env.get("card") or env.get("id") or "")
            checks["card field matches envelope"] = \
                str(art.get("card") or "") == cid
    else:
        # non-json formats: presence + non-empty is the whole contract
        checks["artifact non-empty"] = bool(text.strip())
    ok = all(v is True for v in checks.values())
    return {"verdict": "pass" if ok else "fail", "checks": checks}
