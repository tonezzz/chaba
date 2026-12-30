#!/usr/bin/env python3
"""ssot-ref-sweep — resolve every dynamic SSOT reference and report
dangling/broken ones plus YAML files that fail to parse.

Scans docs/ssot/**/*.yml for the three dynamic-reference forms defined
in docs/ssot/infrastructure/ssot.dynamic-references.yml:

  ${ssot("path", "key")}   string interpolation
  __ref__: {path, key}     single-value substitution
  !ssot_ref <scalar>       YAML-tag form (only loadable via
                           mcp_debug.ssot's SafeLoader constructor)

Each expression is resolved through mcp_debug.ssot's own code path
(_resolve_ref / _parse_ssot_args / _parse_ref), so a "broken" verdict
means the reference would fail for a real mcp_query_ssot consumer too.

Caveats:
  - `${ssot(...)}` inside narrative/docs (examples, anti-pattern
    illustrations, job write-ups) is reported but is usually
    intentional — check the surrounding prose before "fixing".
  - Exits 1 when any BROKEN ref or YAML load failure is found,
    0 otherwise. Read-only; writes nothing.

Usage: python3 scripts/ops/ssot-ref-sweep.py [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from mcp_debug import ssot  # noqa: E402

SSOT_EXPR = re.compile(r"\$\{ssot\(([^)]*)\)\}")


def walk(node, path, hits):
    if isinstance(node, dict):
        if "__ref__" in node:
            hits.append((path, "__ref__", node["__ref__"]))
        for k, v in node.items():
            walk(v, f"{path}.{k}" if path else str(k), hits)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, f"{path}[{i}]", hits)
    elif isinstance(node, str) and "${ssot(" in node:
        hits.append((path, "interp", node))


def resolve_one(kind, val):
    """Return (ok, detail)."""
    if kind == "__ref__":
        target = ssot._parse_ref(val)
        if not target:
            return False, f"unparseable __ref__ {val!r}"
        res = ssot._resolve_ref(target[0], target[1], set(), [])
        if res.get("error"):
            return False, res["error"]
        return True, repr(res.get("value"))[:80]
    bad = []
    placeholders = 0
    for m in SSOT_EXPR.finditer(val):
        expr = m.group(0)
        # literal '${ssot(...)}' is documentation placeholder syntax,
        # not a real reference — report separately, never as broken.
        if expr == "${ssot(...)}":
            placeholders += 1
            continue
        t = ssot._parse_ssot_args(m.group(1))
        if not t:
            bad.append(f"unparseable expr {expr!r}")
            continue
        res = ssot._resolve_ref(t[0], t[1], set(), [])
        if res.get("error"):
            bad.append(res["error"])
    if bad:
        return False, "; ".join(bad)
    if placeholders and not SSOT_EXPR.search(
            val.replace("${ssot(...)}", "")):
        return True, f"placeholder x{placeholders}"
    return True, "ok"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true",
                    help="machine-readable output")
    args = ap.parse_args()

    rows = []
    load_fails = []
    nfiles = nrefs = 0
    for p in sorted((REPO / "docs" / "ssot").rglob("*.yml")):
        rel = str(p.relative_to(REPO))
        try:
            data = ssot._load_yaml_cached(rel)
        except Exception as e:
            load_fails.append({"path": rel, "error": str(e).splitlines()[0]})
            continue
        nfiles += 1
        hits = []
        walk(data, "", hits)
        for loc, kind, val in hits:
            nrefs += 1
            ok, detail = resolve_one(kind, val)
            rows.append({"path": rel, "loc": loc, "kind": kind,
                         "status": "OK" if ok else "BROKEN",
                         "detail": detail})

    broken = [r for r in rows if r["status"] == "BROKEN"]
    payload = {"files_scanned": nfiles, "refs_found": nrefs,
               "broken": broken, "load_failures": load_fails}
    if args.json:
        print(json.dumps(payload, indent=1))
    else:
        print(f"files scanned: {nfiles}  refs found: {nrefs}  "
              f"broken: {len(broken)}  load failures: {len(load_fails)}")
        for lf in load_fails:
            print(f"  LOAD-FAIL {lf['path']}: {lf['error']}")
        byfile = {}
        for r in broken:
            byfile.setdefault(r["path"], []).append(r)
        for rel in sorted(byfile):
            print(f"\n== {rel} ({len(byfile[rel])} broken)")
            for r in byfile[rel]:
                print(f"   {r['loc']} [{r['kind']}] {r['detail'][:160]}")
    return 1 if (broken or load_fails) else 0


if __name__ == "__main__":
    sys.exit(main())
