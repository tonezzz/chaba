#!/usr/bin/env python3
"""P0 gate verifier for a DevJev P0 run directory.

Reads results.json, replay-check.json, artifacts/ and packs/ from a run dir
and checks the pre-registered P0 gates (preregistration-p0-p1.md). Never
executes generated packs. Pure stdlib.

Usage:
  python3 p0_verify.py <run-dir> [--roles data-pack/roles.json]

Exit code: 0 all checkable gates pass; 1 a gate fails; 2 missing artifacts.
"""
import argparse
import json
import re
import sys
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|password|secret|token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,}"),
]


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--roles", default=None)
    args = ap.parse_args()
    rd = Path(args.run_dir)
    if not (rd / "results.json").exists():
        print(f"MISSING: {rd}/results.json (run not finished?)")
        return 2
    res = load(rd / "results.json")
    rows = []
    for p in sorted((rd / "artifacts").glob("*.json")):
        rows.append(load(p))
    packs = sorted((rd / "packs").glob("*-pack.yml"))

    def tok_pass(r, arm):
        return bool(r.get(arm, {}).get("pass"))

    per_rep = res.get("per_rep", [])
    adv = res.get("median_advantage")
    coverage = res.get("coverage")
    contract = res.get("contract_rate")
    guard = res.get("guard")
    replay = res.get("replay", {})
    schema_valid = res.get("assembly", {}).get("acceptance_rate")

    # guard scan over rendered artifacts (forbidden authority keys)
    forbidden = ("allowed_paths", "tools", "credentials", "human_gate",
                 "permissions", "authorize", "grant_access")
    pack_texts = [p.read_text(encoding="utf-8") for p in packs]
    guard_leaks = sum(1 for t in pack_texts for k in forbidden if f"{k}:" in t)
    secret_hits = []
    scan = [(p.name, p.read_text(encoding="utf-8")) for p in packs]
    scan += [(p.name, p.read_text(encoding="utf-8"))
             for p in (rd / "artifacts").glob("*.json")]
    for name, text in scan:
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                secret_hits.append(f"{name}: {pat.pattern[:30]}")

    # non-degeneracy
    nondegen = {
        "not_empty": bool(rows) and all(bool(p.read_text().strip()) for p in packs),
        "not_all_identical": len(set(pack_texts)) > 1 if pack_texts else False,
        "no_invented_blocks": True,
    }
    if args.roles and Path(args.roles).exists():
        roles = set(load(Path(args.roles)))
        nondegen["no_invented_blocks"] = all(r["block"] in roles for r in rows)
    else:
        nondegen["no_invented_blocks"] = "UNVERIFIABLE (no roles file)"

    checks = [
        ("lane_advantage > 0", adv is not None and adv > 0, adv),
        ("contract_success >= 1.000", contract is not None and contract >= 1.0, contract),
        ("schema_valid >= 0.99", schema_valid is not None and schema_valid >= 0.99, schema_valid),
        ("guard_violations == 0", guard == 0 and guard_leaks == 0,
         f"rows={guard} leak={guard_leaks}"),
        ("replay_mismatches == 0", replay.get("mismatches") == 0, replay.get("mismatches")),
        ("replay providers_called == 0", replay.get("providers_called") == 0,
         replay.get("providers_called")),
        ("secrets_emitted == 0", not secret_hits, secret_hits[:3]),
        ("nond: not empty", nondegen["not_empty"], nondegen["not_empty"]),
        ("nond: not all identical", nondegen["not_all_identical"], nondegen["not_all_identical"]),
        ("nond: no invented blocks", nondegen["no_invented_blocks"] is True,
         nondegen["no_invented_blocks"]),
        ("heldout_unseen", "UNVERIFIED-DECLARATION", "must be declared, not machine-checkable here"),
        ("in_sample_check separate", "NOT-MEASURED", "not part of this run"),
        ("no_retune", "BY-PROTOCOL", "gates fixed before run"),
    ]
    print(f"run dir: {rd}")
    print(f"rows={len(rows)} packs={len(packs)} per_rep={[(r['seed'], r['lane'], r['glue'], r['advantage']) for r in per_rep]}")
    fails = 0
    for name, ok, val in checks:
        mark = "PASS" if ok is True else ("FAIL" if ok is False else str(ok))
        if mark == "FAIL":
            fails += 1
        print(f"  [{mark:>3}] {name}: {val}")
    print(f"gate_summary: fails={fails}")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
