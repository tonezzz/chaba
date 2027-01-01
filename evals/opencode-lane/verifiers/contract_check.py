#!/usr/bin/env python3
"""Artifact-contract & content-truth verifier for staged opencode profiles
(KNB-3778 / OPS-3770 / OPS-3917).

Profiles that declare `artifact.per_card_contract: true` may let a
card add required artifact fields via `action.artifact_contract`; the
envelope carries them at `artifact.contract.required_fields`. This
verifier resolves the BASE contract from the envelope's
`artifact.schema` ref ("<repo path> #contract.required_fields" —
the fixture task.yaml's contract.required_keys, falling back to the
required_fields mapping keys) and unions the card's extra fields, so
the checked contract is always profile-floor + card-narrowing — a
card can demand MORE, never less.

Beyond structural schema checks (required fields present, non-empty,
`card` matches envelope), OPS-3917 adds hermetic content-truth guards
so hollow host-snapshot reports or vacuous prose cannot false-done:
  1. Placeholder markers (`TODO`, `TBD`, `FIXME`, `lorem ipsum`, etc.)
     fail closed, and `evidence` (when required) must contain at least
     one substantive non-placeholder entry.
  2. When `env["task"]` is present, salient spec tokens must appear in
     the substantive body (all fields except `card` and `host`).
  3. When `env["task"]` requests quantitative metrics (`spend`, `usd`,
     `counts`, `top-5`, `%`, `latency`, etc.), the body must contain
     at least one digit.
  4. Optional inline `verify_contains`, `verify_regex`, and
     `verify_min_terms` inside `env["artifact"]["contract"]` are
     enforced using the same fail-closed semantics as `artifact-write`.
"""
import json
import math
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

PLACEHOLDER_RE = re.compile(
    r"(?i)(?<![a-z])(?:TODO|TBD|FIXME|lorem ipsum|<placeholder|placeholder text)(?![a-z])"
)
VACUOUS_VALUES = {"n/a", "na", "none", "null", "unknown", "tbd", "todo", "-"}
STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "onto",
    "over", "under", "last", "next", "only", "each", "all", "any", "are",
    "was", "were", "has", "have", "had", "not", "but", "per", "via", "use",
    "using", "based", "check", "report", "card", "host", "hosts", "status",
    "run", "runs", "json", "summary", "findings", "evidence",
    "recommendation", "confidence", "opencode", "lane", "task", "spec",
    "output", "write", "please", "should", "must", "need", "needs",
    "canary", "degraded", "mode", "audit", "triage", "verify", "verified",
    "pass", "fail", "true", "false", "none", "null", "data", "info", "list",
    "show", "find", "get", "set", "add", "fix", "update", "create", "make",
    "return", "include", "including", "produce", "emit", "collect", "review",
    "answer", "question", "details", "detail", "source", "sources", "about",
    "what", "when", "where", "which", "how", "why",
}
QUANT_SPEC_RE = re.compile(
    r"\b(usd|spend|cost|costs|count|counts|top[- ]?\d+|percent|%|latency|"
    r"mb|gb|tb|tokens?|rows?|rate|p95|p50|total|totals|sum|average|avg|"
    r"bytes|hours?|days?|24h|7d|30d)\b",
    re.I,
)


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


def _is_vacuous_str(v):
    if not isinstance(v, str):
        return False
    s = v.strip()
    if not s:
        return True
    if s.lower() in VACUOUS_VALUES:
        return True
    return bool(PLACEHOLDER_RE.search(s))


def _substantive_evidence(val):
    """True when evidence contains at least one non-vacuous entry."""
    if isinstance(val, list):
        for item in val:
            if isinstance(item, dict):
                vals = [v for v in item.values() if _nonempty(v)]
                if not vals:
                    continue
                str_vals = [v for v in vals if isinstance(v, str)]
                # Reject dict whose string values are all vacuous/placeholder
                if str_vals and all(_is_vacuous_str(v) for v in str_vals) \
                        and len(str_vals) == len(vals):
                    continue
                return True
            elif isinstance(item, str) and not _is_vacuous_str(item):
                return True
            elif _nonempty(item):
                return True
        return False
    if isinstance(val, dict):
        return _substantive_evidence([val])
    if isinstance(val, str):
        return not _is_vacuous_str(val)
    return _nonempty(val)


def _salient_tokens(task):
    """Extract deduplicated non-boilerplate topic tokens from env.task."""
    seen, out = set(), []

    def _add(tok):
        t = tok.strip("._/-")
        if len(t) < 3 or t.isdigit() or t in STOPWORDS or t in seen:
            return
        seen.add(t)
        out.append(t)

    for raw in re.findall(r"[a-z0-9][a-z0-9_./-]{2,}", str(task or "").lower()):
        _add(raw)
        if any(sep in raw for sep in ("_", "/", "-", ".")):
            for part in re.split(r"[_/.\-]+", raw):
                _add(part)
    return out


def _str_list(v):
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return []
    return [str(s).strip() for s in v if str(s).strip()]


def _min_terms_spec(v):
    if isinstance(v, dict):
        terms = _str_list(v.get("terms"))
        raw = v.get("at_least")
        at_least = len(terms) if raw is None else int(raw)
    else:
        terms = _str_list(v)
        at_least = len(terms)
    return terms, at_least


def _check_inline_contract(contract, body_text, checks):
    sent = _str_list(contract.get("verify_contains"))
    if sent:
        missing = [s for s in sent if s not in body_text]
        checks["verify_contains present"] = not missing
        if missing:
            checks["missing_sentinels"] = ",".join(missing[:10])
    rx = _str_list(contract.get("verify_regex"))
    if rx:
        misses, uncompilable = [], []
        for pat in rx:
            try:
                if not re.search(pat, body_text):
                    misses.append(pat)
            except re.error:
                uncompilable.append(pat)
        checks["verify_regex matched"] = not misses and not uncompilable
        if misses:
            checks["regex_misses"] = ",".join(misses[:10])
        if uncompilable:
            checks["regex_uncompilable"] = ",".join(uncompilable[:10])
    if contract.get("verify_min_terms") not in (None, "", [], {}):
        try:
            terms, at_least = _min_terms_spec(contract["verify_min_terms"])
        except (TypeError, ValueError):
            terms, at_least = [], -1
        if not terms or at_least <= 0:
            checks["verify_min_terms coverage"] = False
            checks["min_terms_spec"] = f"terms={len(terms)} at_least={at_least}"
        else:
            low = body_text.lower()
            hit = [t for t in terms if t.lower() in low]
            miss = [t for t in terms if t.lower() not in low]
            checks["verify_min_terms coverage"] = len(hit) >= at_least
            checks["terms_matched"] = f"{len(hit)}/{len(terms)} (need {at_least})"
            if len(hit) < at_least:
                checks["terms_missed"] = ",".join(miss[:10])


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
    if not isinstance(contract, dict):
        contract = {}
    fmt = str(contract.get("format") or "json")

    fields = _contract_fields(env)
    checks["contract resolved"] = bool(fields)
    if not fields:
        return {"verdict": "fail", "checks": checks}

    body_text = text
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

        # Substantive report text excludes card/host so echoing envelope
        # identifiers alone never satisfies grounding checks.
        body_obj = {k: v for k, v in art.items() if k not in ("card", "host")}
        body_text = json.dumps(body_obj, ensure_ascii=False)
        bad_hit = PLACEHOLDER_RE.search(body_text)
        checks["no placeholder markers"] = bad_hit is None
        if bad_hit:
            checks["placeholder_found"] = bad_hit.group(0)
        if "evidence" in fields and "evidence" in art:
            checks["substantive evidence"] = _substantive_evidence(
                art.get("evidence"))
    else:
        # non-json formats: presence + non-empty + no placeholders
        checks["artifact non-empty"] = bool(text.strip())
        bad_hit = PLACEHOLDER_RE.search(text)
        checks["no placeholder markers"] = bad_hit is None
        if bad_hit:
            checks["placeholder_found"] = bad_hit.group(0)

    task_text = str(env.get("task") or "").strip()
    if task_text:
        salient = _salient_tokens(task_text)
        low_body = body_text.lower()
        if salient:
            need = (1 if len(salient) < 4
                    else max(2, min(4, math.ceil(len(salient) * 0.25))))
            hits = [t for t in salient if t in low_body]
            checks["spec topic grounded"] = len(hits) >= need
            checks["spec_terms_matched"] = f"{len(hits)}/{len(salient)} (need {need})"
            if len(hits) < need:
                missed = [t for t in salient if t not in low_body]
                checks["spec_terms_missed"] = ",".join(missed[:8])
        if QUANT_SPEC_RE.search(task_text):
            checks["quantitative evidence present"] = bool(
                re.search(r"\d", body_text))

    if contract:
        _check_inline_contract(contract, body_text, checks)

    ok = all(v is True for v in checks.values() if isinstance(v, bool))
    return {"verdict": "pass" if ok else "fail", "checks": checks}


if __name__ == "__main__":
    print(json.dumps(verify(sys.argv[1] if len(sys.argv) > 1 else ".")))
