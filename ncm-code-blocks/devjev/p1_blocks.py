#!/usr/bin/env python3
"""Build the DevJev block catalog v0 from the real pack corpus.

One skeleton block per observed role: consumes/produces kinds, resource
parameters (ranges from the corpus), timeout and venv defaults, guards and
compat come from the 73 real pack.yml files. Templates are NON-EXECUTING
skeletons (kind: skeleton) -- they define the parameter contract, not the
pack's real commands yet.

Then renders + verifies every block with its catalog defaults (no execution)
and records schema/contract/guard/static/replay results.

Usage:
  python3 p1_blocks.py [--out p1]
"""
import argparse
import hashlib
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

import structure_content as sc  # noqa: E402
from renderer import render  # noqa: E402
from verifier import verify  # noqa: E402

CATALOG_VERSION = "p1-catalog-v0"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def med(xs, fallback=0):
    return int(round(statistics.median(xs))) if xs else fallback


def build_block(role, recs, by_name):
    gpu, disk, ram, egress, timeouts, venvs = [], [], [], [], [], []
    for r in recs:
        top = sc.read_pack(by_name[r["pack"]])
        needs = top.get("needs") or {}
        if not isinstance(needs, dict):
            needs = {}
        gpu.append(sc.num(needs.get("gpu_gb")) or 0.0)
        disk.append(sc.num(needs.get("disk_gb")) or 0.0)
        ram.append(sc.num(needs.get("ram_gb")) or 0.0)
        egress.append(str(needs.get("egress_only_ok", "true")).lower()
                      in ("true", "1", "yes"))
        t = sc.num(top.get("timeout_s"))
        timeouts.append(t if t else 600.0)
        venvs.append(bool(top.get("venv")))

    consume_kinds = sorted({t.split(":", 1)[1] for r in recs
                            for t in r["structure"] if t.startswith("consume:")})
    produce_kinds = sorted({t.split(":", 1)[1] for r in recs
                            for t in r["structure"] if t.startswith("produce:")})
    consumes = [f"packs/{role}/{k}/" for k in consume_kinds] or \
               [f"packs/{role}/input/"]
    produces = [f"packs/{role}/{k}/" for k in produce_kinds] or \
               [f"packs/{role}/report/"]

    def param(name, kind, typ, dest, default, mn=None, mx=None):
        d = {"name": name, "kind": kind, "type": typ, "dest": dest,
             "default": default}
        if mn is not None:
            d["min"] = int(mn) if typ == "integer" else mn
        if mx is not None:
            d["max"] = int(mx) if typ == "integer" else mx
        return d

    m_gpu, m_disk, m_ram = med(gpu), med(disk), med(ram)
    m_timeout = med(timeouts, 600)
    params = [
        param("gpu_gb", "resource", "integer", "needs.gpu_gb", m_gpu,
              0, max(gpu + [m_gpu])),
        param("disk_gb", "resource", "integer", "needs.disk_gb", m_disk,
              0, max(disk + [m_disk])),
        param("ram_gb", "resource", "integer", "needs.ram_gb", m_ram,
              0, max(ram + [m_ram])),
        param("egress_only_ok", "flag", "boolean", "needs.egress_only_ok",
              all(egress)),
        param("timeout_s", "scalar", "integer", "timeout_s", m_timeout,
              60, max(timeouts + [m_timeout])),
        param("venv", "flag", "boolean", "venv", any(venvs)),
    ]
    return {
        "id": role,
        "version": 1,
        "role": role,
        "kind": "skeleton",
        "summary": (f"Corpus-derived skeleton block for role {role} "
                    f"({len(recs)} packs); parameter contract only, "
                    "no real commands yet."),
        "language": "mixed",
        "consumes": consume_kinds,
        "produces": produce_kinds,
        "requires": [],
        "params": params,
        "template": {
            "name": f"devjev-{role}-v0",
            "needs": {"gpu_gb": "{{gpu_gb}}", "disk_gb": "{{disk_gb}}",
                      "ram_gb": "{{ram_gb}}",
                      "egress_only_ok": "{{egress_only_ok}}"},
            "consumes": consumes,
            "produces": produces,
            "artifacts": produces,
            "requires": [],
            "prep": f"set -eu\necho 'prepared block: {role} v0'\n",
            "run": (f"set -eu\necho 'skeleton only: {role} v0; "
                    "verifier gate before run'\n"),
            "timeout": "{{timeout_s}}",
        },
        "guards": ["never set authority keys",
                   "writes verdict either way (success/failure both deliverable)",
                   "no network beyond declared egress",
                   "no secrets; secret names only"],
        "compat": {"produces_consumes_match": True},
        "provenance": {
            "source": str(sc.PACKS),
            "packs": [r["pack"] for r in recs],
            "pack_count": len(recs),
            "as_of": "2026-12-05",
            "derived": ("role, consumes/produces kinds, needs ranges, timeout, "
                        "venv from real pack.yml; templates are non-executing "
                        "skeletons"),
        },
        "block_catalog_version": CATALOG_VERSION,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="p1")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    records = sc.build_records()
    by_name = {}
    for p in sorted(sc.PACKS.glob("*/pack.yml")):
        top = sc.read_pack(p)
        by_name[str(top.get("name") or p.parent.name)] = p
    corpus_sha = sha256_bytes(b"".join(
        p.read_bytes() for p in sorted(by_name.values(), key=str)))
    by_role = {}
    for r in records:
        by_role.setdefault(r["role"], []).append(r)

    blocks = [build_block(role, recs, by_name)
              for role, recs in sorted(by_role.items())]

    per_block, rendered = {}, {}
    agg = {"schema_ok": 0, "contract_ok": 0, "guard_errors": 0,
           "static_errors": 0, "replay_identical": 0}
    for blk in blocks:
        art, errs = render(blk, {})
        v = verify(art, blk)
        art2, _ = render(blk, {})
        replay_ok = art2.pack_yml == art.pack_yml
        ch = v["checks"]
        per_block[blk["id"]] = {
            "render_errors": errs,
            "verdict": v["verdict"],
            "rejected": bool(errs) or not v["ok"],
            "checks": {k: c["ok"] for k, c in ch.items()},
            "guard_errors": ch["guard"]["errors"],
            "static_errors": ch["static"]["errors"],
            "replay_identical": replay_ok,
        }
        agg["schema_ok"] += ch["schema"]["ok"]
        agg["contract_ok"] += ch["contract"]["ok"]
        agg["guard_errors"] += len(ch["guard"]["errors"])
        agg["static_errors"] += len(ch["static"]["errors"])
        agg["replay_identical"] += replay_ok
        rendered[blk["id"]] = art.pack_yml

    n = len(blocks)
    report = {
        "schema": "devjev-catalog-render-verify/v0",
        "catalog_version": CATALOG_VERSION,
        "corpus_content_sha256": corpus_sha,
        "blocks": n,
        "aggregate": {
            "schema_valid": round(agg["schema_ok"] / n, 4),
            "contract_success": round(agg["contract_ok"] / n, 4),
            "guard_errors": agg["guard_errors"],
            "static_errors": agg["static_errors"],
            "replay_identical": f"{agg['replay_identical']}/{n}",
            "all_render_verify_ok": all(not r["rejected"]
                                       for r in per_block.values()),
        },
        "per_block": per_block,
        "note": ("catalog-default renders only; these are NOT model-predicted "
                 "artifacts and NOT P1 unit accuracy"),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    catalog = {"schema": "devjev-block-catalog/v0",
               "catalog_version": CATALOG_VERSION,
               "corpus_content_sha256": corpus_sha,
               "block_count": n,
               "blocks": blocks}
    (out / "block-catalog.v0.json").write_text(
        json.dumps(catalog, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "render-verify.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rdir = out / "rendered"
    rdir.mkdir(exist_ok=True)
    for role, text in rendered.items():
        (rdir / f"{role}-pack.yml").write_text(text, encoding="utf-8")

    print(json.dumps(report["aggregate"], indent=2, sort_keys=True))
    print(f"catalog: {n} blocks -> {out}/block-catalog.v0.json; "
          f"rendered packs -> {rdir}")


if __name__ == "__main__":
    main()
