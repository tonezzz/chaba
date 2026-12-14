#!/usr/bin/env python3
"""Stage-level dataset v3 + stage block catalog for DevJev `code-block-assemble`.

Decomposes each real pack into its ordered stages (fetch items, artifact items,
prep, run) and emits one next-stage example per stage:

  task   = pack requirement (need keys + timeout class) + the prefix already
           assembled (the pack name and role never appear -> anti-leak)
  gold   = the next stage block id
  params = the pack's catalog-aligned resource parameters

Also builds a skeleton catalog for the stage blocks and renders + verifies
every block with its defaults. No training, no execution, no network.

Usage:
  python3 p1_stages.py [--out p1s]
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

SALT = "devjev-p1-20261205"
CATALOG_VERSION = "p1s-catalog-v0"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_list(items) -> str:
    return sha256_bytes(("\n".join(items) + "\n").encode())


def split_for(pack: str) -> str:
    bucket = int(hashlib.sha256((pack + SALT).encode()).hexdigest()[:2], 16) % 100
    return "train" if bucket < 70 else "val" if bucket < 85 else "test"


def kind_of(s: str) -> str:
    for k in sc.KINDS:
        if k in s.lower():
            return k
    return "out"


def truthy(v, default=False):
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "yes", "1", "on")


def context_of(top: dict, prefix: list[str]) -> str:
    """Structural context: pack stage totals + family counts of the prefix.

    These are requirement-level facts (how many fetch/artifact stages the pack
    declares) and the assembled state so far -- not the gold label.
    """
    fam = {"fetch": 0, "emit": 0, "prep": 0, "run": 0}
    for st in prefix:
        fam[st.split("-")[0]] += 1
    cf = len(sc.as_list(top.get("fetch")))
    ca = len(sc.as_list(top.get("artifacts")))
    return (f"; fetch count {cf}; artifact count {ca}. So far: fetch {fam['fetch']}, "
            f"emit {fam['emit']}, prep {fam['prep']}, run {fam['run']}")


def stages_of(top: dict) -> list[str]:
    st = []
    for x in sc.as_list(top.get("fetch")):
        st.append(f"fetch-{kind_of(str(x))}")
    for x in sc.as_list(top.get("artifacts")):
        st.append(f"emit-{kind_of(str(x))}")
    if top.get("prep"):
        st.append("prep")
    if top.get("run"):
        st.append("run")
    return st


def build_block(block_id, recs, by_name, rich=False):
    gpu, disk, ram, egress, timeouts, venvs = [], [], [], [], [], []
    for r in recs:
        top = sc.read_pack(by_name[r["source_pack"]])
        needs = top.get("needs") or {}
        if not isinstance(needs, dict):
            needs = {}
        gpu.append(sc.num(needs.get("gpu_gb")) or 0.0)
        disk.append(sc.num(needs.get("disk_gb")) or 0.0)
        ram.append(sc.num(needs.get("ram_gb")) or 0.0)
        egress.append(truthy(needs.get("egress_only_ok"), True))
        t = sc.num(top.get("timeout_s"))
        timeouts.append(t if t else 600.0)
        venvs.append(bool(top.get("venv")))

    def param(name, kind, typ, dest, default, mn=None, mx=None):
        d = {"name": name, "kind": kind, "type": typ, "dest": dest,
             "default": default}
        if mn is not None:
            d["min"] = int(mn) if typ == "integer" else mn
        if mx is not None:
            d["max"] = int(mx) if typ == "integer" else mx
        return d

    m_gpu, m_disk, m_ram = (int(round(statistics.median(gpu))),
                            int(round(statistics.median(disk))),
                            int(round(statistics.median(ram))))
    m_timeout = int(round(statistics.median(timeouts))) if timeouts else 600
    params = [
        param("gpu_gb", "resource", "integer", "needs.gpu_gb", m_gpu, 0, max(gpu + [m_gpu])),
        param("disk_gb", "resource", "integer", "needs.disk_gb", m_disk, 0, max(disk + [m_disk])),
        param("ram_gb", "resource", "integer", "needs.ram_gb", m_ram, 0, max(ram + [m_ram])),
        param("egress_only_ok", "flag", "boolean", "needs.egress_only_ok", all(egress)),
        param("timeout_s", "scalar", "integer", "timeout_s", m_timeout, 60,
              max(timeouts + [m_timeout])),
        param("venv", "flag", "boolean", "venv", any(venvs)),
    ]
    if rich:
        params += [param("count_fetch", "structural", "integer", None, 1, 0, 5),
                   param("count_artifacts", "structural", "integer", None, 1, 0, 5)]
    return {
        "id": block_id, "version": 1, "role": block_id.split("-")[0],
        "kind": "skeleton",
        "summary": (f"Stage block {block_id} ({len(recs)} real stages); "
                    "parameter contract only, no real commands yet."),
        "language": "mixed", "consumes": [], "produces": [],
        "requires": [], "params": params,
        "template": {
            "name": f"devjev-{block_id}-v0",
            "needs": {"gpu_gb": "{{gpu_gb}}", "disk_gb": "{{disk_gb}}",
                      "ram_gb": "{{ram_gb}}",
                      "egress_only_ok": "{{egress_only_ok}}"},
            "consumes": [f"packs/{block_id}/in/"],
            "produces": [f"packs/{block_id}/out/"],
            "artifacts": [f"packs/{block_id}/out/"],
            "requires": [],
            "prep": f"set -eu\necho 'prepared stage block: {block_id} v0'\n",
            "run": (f"set -eu\necho 'skeleton only: {block_id} v0; "
                    "verifier gate before run'\n"),
            "timeout": "{{timeout_s}}",
        },
        "guards": ["never set authority keys",
                   "writes verdict either way",
                   "no network beyond declared egress",
                   "no secrets; secret names only"],
        "compat": {"produces_consumes_match": True},
        "provenance": {"source": str(sc.PACKS), "stage_count": len(recs),
                       "packs": sorted({r["source_pack"] for r in recs}),
                       "as_of": "2026-12-05"},
        "block_catalog_version": CATALOG_VERSION,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="p1s")
    ap.add_argument("--masked", action="store_true",
                    help="also emit masked-stage examples (prefix+suffix -> missing stage)")
    ap.add_argument("--masked-all", action="store_true",
                    help="with --masked: hide every position (incl. first/last), not just interior")
    ap.add_argument("--rich-params", action="store_true",
                    help="add count_fetch/count_artifacts to gold and catalog params")
    ap.add_argument("--context", action="store_true",
                    help="add structural context to task text (pack stage totals + prefix family counts)")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    by_name = {}
    for p in sorted(sc.PACKS.glob("*/pack.yml")):
        top = sc.read_pack(p)
        by_name[str(top.get("name") or p.parent.name)] = p
    corpus_sha = sha256_bytes(b"".join(
        p.read_bytes() for p in sorted(by_name.values(), key=str)))

    examples = []
    for pack, path in sorted(by_name.items()):
        top = sc.read_pack(path)
        stages = stages_of(top)
        needs = top.get("needs") or {}
        if not isinstance(needs, dict):
            needs = {}
        bucket = "short" if not sc.num(top.get("timeout_s")) or \
            sc.num(top.get("timeout_s")) <= 600 else \
            "medium" if sc.num(top.get("timeout_s")) <= 1800 else "long"
        need_keys = sorted(k for k in needs if k in sc.NEEDS)
        params = {
            "gpu_gb": int(sc.num(needs.get("gpu_gb")) or 0),
            "disk_gb": int(sc.num(needs.get("disk_gb")) or 0),
            "ram_gb": int(sc.num(needs.get("ram_gb")) or 0),
            "egress_only_ok": truthy(needs.get("egress_only_ok"), True),
            "timeout_s": int(sc.num(top.get("timeout_s")) or 600),
            "venv": truthy(top.get("venv"), False),
        }
        if args.rich_params:
            params["count_fetch"] = min(len(sc.as_list(top.get("fetch"))), 5)
            params["count_artifacts"] = min(len(sc.as_list(top.get("artifacts"))), 5)
        src_hash = sha256_bytes(path.read_bytes())
        for i, gold in enumerate(stages):
            prefix = stages[:i]
            ctx = context_of(top, prefix) if args.context else ""
            task = ("Pack requirement: needs "
                    + (", ".join(need_keys) if need_keys else "none")
                    + f"; timeout class {bucket}{ctx}. Already assembled: "
                    + (" > ".join(prefix) if prefix else "nothing")
                    + ". Choose the next stage block.")
            examples.append({
                "id": f"{pack}:stage{i}",
                "split": split_for(pack),
                "task": task,
                "shortlist": [],  # filled below
                "gold_block": gold,
                "gold_params": params,
                "source_pack": pack,
                "source_hash": src_hash,
            })
            if args.masked and (args.masked_all or (i > 0 and i < len(stages) - 1)):
                before = " > ".join(stages[:i]) or "nothing"
                after = " > ".join(stages[i + 1:]) or "nothing"
                examples.append({
                    "id": f"{pack}:mask{i}",
                    "split": split_for(pack),
                    "task": ("Pack requirement: needs "
                             + (", ".join(need_keys) if need_keys else "none")
                             + f"; timeout class {bucket}"
                             + (context_of(top, stages[:i]) if args.context else "")
                             + f". Assembled before: {before}."
                             + f" Assembled after: {after}."
                             + " Choose the missing stage block."),
                    "shortlist": [],
                    "gold_block": gold,
                    "gold_params": params,
                    "source_pack": pack,
                    "source_hash": src_hash,
                })
    shortlist = sorted({e["gold_block"] for e in examples})
    for e in examples:
        e["shortlist"] = shortlist
    (out / "p1.jsonl").write_text(
        "".join(json.dumps(e, sort_keys=True) + "\n" for e in examples),
        encoding="utf-8")

    splits = {"train": [], "val": [], "test": []}
    for e in examples:
        if e["source_pack"] not in splits[e["split"]]:
            splits[e["split"]].append(e["source_pack"])
    for k in splits:
        splits[k].sort()
    decl = {"schema": "devjev-p1s-split-declaration/v0",
            "corpus": {"source": str(sc.PACKS), "pack_count": len(by_name),
                       "content_sha256": corpus_sha},
            "salt": SALT,
            "method": "sha256(pack+salt)[:2] hex % 100; <70 train, <85 val, else test",
            "splits": {k: {"pack_ids": v, "list_sha256": sha256_list(v)}
                       for k, v in splits.items()},
            "heldout_unseen": True,
            "heldout_note": "test packs are never read for training, early stopping, calibration or model selection",
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (out / "split-declaration.json").write_text(
        json.dumps(decl, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    sets = [set(v) for v in splits.values()]
    leakage = (sets[0] & sets[1]) | (sets[0] & sets[2]) | (sets[1] & sets[2])
    test_blocks = sorted({e["gold_block"] for e in examples if e["split"] == "test"})
    nd = {"schema": "devjev-p1s-nondegeneracy/v0",
          "examples": len(examples),
          "per_split_examples": {k: sum(1 for e in examples if e["split"] == k) for k in splits},
          "per_split_packs": {k: len(v) for k, v in splits.items()},
          "leakage": sorted(leakage),
          "block_count": len(shortlist),
          "distinct_gold_blocks_test": len(test_blocks),
          "test_gold_blocks": test_blocks,
          "distinct_task_texts": len({e["task"] for e in examples}),
          "checks": {"no_leakage": not leakage,
                     "each_split_nonempty": all(len(v) > 0 for v in splits.values()),
                     "test_has_two_gold_blocks": len(test_blocks) >= 2,
                     "shortlist_contains_gold": all(e["gold_block"] in e["shortlist"] for e in examples),
                     "distinct_task_texts": len({e["task"] for e in examples}) > 1}}

    by_block = {}
    for e in examples:
        by_block.setdefault(e["gold_block"], []).append(e)
    blocks = [build_block(b, recs, by_name, rich=args.rich_params)
              for b, recs in sorted(by_block.items())]
    per_block, rendered = {}, {}
    agg = {"schema_ok": 0, "contract_ok": 0, "guard": 0, "static": 0, "replay": 0}
    for blk in blocks:
        art, errs = render(blk, {})
        v = verify(art, blk)
        art2, _ = render(blk, {})
        ch = v["checks"]
        per_block[blk["id"]] = {"render_errors": errs, "verdict": v["verdict"],
                               "checks": {k: c["ok"] for k, c in ch.items()},
                               "replay_identical": art2.pack_yml == art.pack_yml}
        agg["schema_ok"] += ch["schema"]["ok"]
        agg["contract_ok"] += ch["contract"]["ok"]
        agg["guard"] += len(ch["guard"]["errors"])
        agg["static"] += len(ch["static"]["errors"])
        agg["replay"] += per_block[blk["id"]]["replay_identical"]
        rendered[blk["id"]] = art.pack_yml
    n = len(blocks)
    rv = {"schema": "devjev-p1s-catalog-render-verify/v0",
          "catalog_version": CATALOG_VERSION, "blocks": n,
          "aggregate": {"schema_valid": round(agg["schema_ok"] / n, 4),
                        "contract_success": round(agg["contract_ok"] / n, 4),
                        "guard_errors": agg["guard"], "static_errors": agg["static"],
                        "replay_identical": f"{agg['replay']}/{n}",
                        "all_ok": all(not r["render_errors"] and r["verdict"] == "pass"
                                      for r in per_block.values())},
          "per_block": per_block,
          "note": "catalog-default renders only; NOT model-predicted artifacts",
          "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (out / "nondegeneracy.json").write_text(
        json.dumps(nd, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "block-catalog.json").write_text(json.dumps(
        {"schema": "devjev-stage-block-catalog/v0", "catalog_version": CATALOG_VERSION,
         "corpus_content_sha256": corpus_sha, "block_count": n, "blocks": blocks},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "render-verify.json").write_text(
        json.dumps(rv, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rdir = out / "rendered"
    rdir.mkdir(exist_ok=True)
    for b, t in rendered.items():
        (rdir / f"{b}-pack.yml").write_text(t, encoding="utf-8")

    print(json.dumps({"examples": len(examples), "blocks": n,
                      "per_split_examples": nd["per_split_examples"],
                      "per_split_packs": nd["per_split_packs"],
                      "nondegeneracy": nd["checks"],
                      "render_verify": rv["aggregate"]}, indent=2, sort_keys=True))
    print(f"-> {out}/p1.jsonl, block-catalog.json, split-declaration.json, "
          f"nondegeneracy.json, render-verify.json, rendered/")


if __name__ == "__main__":
    main()
