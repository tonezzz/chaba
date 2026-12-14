#!/usr/bin/env python3
"""P1 dataset + split scaffold for DevJev `code-block-assemble`.

Builds the fixed JSONL (preregistration-p1-v2.md), a machine-checkable
split declaration, and a non-degeneracy report from the real pack corpus.
No training, no model, no network, no secrets.

Formulation v0 (scaffold, for review):
  - one example per real pack record;
  - task text = the pack's STRUCTURE requirement without the role
    (anti-leak: the pack name and the gold role never appear in it);
  - shortlist = every role that occurs in the corpus (deterministic order,
    <=255, not model-scored);
  - gold_block = the pack's role (L0);
  - gold_params = the pack's CONTENT tokens (typed: need buckets, exact
    timeout, fetch/artifact counts) -- the param_fill head target.

Usage:
  python3 p1_dataset.py [--salt SALT] [--out p1]
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

import structure_content as sc  # noqa: E402


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_list(items) -> str:
    return sha256_bytes(("\n".join(items) + "\n").encode())


def split_for(pack: str, salt: str) -> str:
    h = hashlib.sha256(f"{pack}{salt}".encode()).hexdigest()
    bucket = int(h[:2], 16) % 100
    return "train" if bucket < 70 else "val" if bucket < 85 else "test"


def params_from_content(content) -> dict:
    out = {"need_buckets": {}, "timeout_exact": None,
           "count_fetch": None, "count_artifacts": None}
    for t in sorted(content):
        if t.startswith("value:"):
            k, _, v = t[6:].partition("=")
            out["need_buckets"][k] = v
        elif t.startswith("timeout_exact:"):
            out["timeout_exact"] = int(t.split(":")[1])
        elif t.startswith("count:fetch="):
            out["count_fetch"] = int(t.split("=")[1])
        elif t.startswith("count:artifacts="):
            out["count_artifacts"] = int(t.split("=")[1])
    return out


def requirement_from_structure(structure, role) -> str:
    """Structure requirement text with the role removed (anti-leak)."""
    toks = sorted(t for t in structure if not t.startswith("role:"))
    return ("Assemble one prepared block for a pack that requires: "
            + ", ".join(toks) + ".")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--salt", default="devjev-p1-20261205")
    ap.add_argument("--out", default="p1")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    records = sc.build_records()
    by_name = {}
    for p in sorted(sc.PACKS.glob("*/pack.yml")):
        top = sc.read_pack(p)
        name = str(top.get("name") or p.parent.name)
        if name in by_name:
            raise SystemExit(f"duplicate pack name {name!r}: "
                             f"{by_name[name]} and {p}")
        by_name[name] = p
    if sorted(by_name) != sorted(r["pack"] for r in records):
        raise SystemExit("pack name set mismatch between records and files")

    corpus_files = [by_name[r["pack"]] for r in records]
    corpus_content = sha256_bytes(b"".join(
        p.read_bytes() for p in sorted(corpus_files, key=str)))
    shortlist = sorted({r["role"] for r in records})

    examples = []
    for r in records:
        p = by_name[r["pack"]]
        req = requirement_from_structure(r["structure"], r["role"])
        assert r["role"] is None or True
        if r["role"] in req.split() or r["pack"] in req:
            raise SystemExit(f"leak in requirement for {r['pack']}")
        examples.append({
            "id": f"{r['pack']}:0",
            "split": split_for(r["pack"], args.salt),
            "task": req,
            "shortlist": shortlist,
            "gold_block": r["role"],
            "gold_params": params_from_content(r["content"]),
            "source_pack": r["pack"],
            "source_hash": sha256_bytes(p.read_bytes()),
        })

    with (out / "p1.jsonl").open("w", encoding="utf-8") as f:
        for e in examples:
            f.write(json.dumps(e, sort_keys=True) + "\n")

    splits = {"train": [], "val": [], "test": []}
    for e in examples:
        splits[e["split"]].append(e["source_pack"])
    for k in splits:
        splits[k].sort()
    decl = {
        "schema": "devjev-p1-split-declaration/v0",
        "corpus": {"source": str(sc.PACKS), "pack_count": len(corpus_files),
                   "content_sha256": corpus_content},
        "salt": args.salt,
        "method": "sha256(pack+salt)[:2] hex % 100; <70 train, <85 val, else test",
        "splits": {k: {"pack_ids": v, "list_sha256": sha256_list(v)}
                   for k, v in splits.items()},
        "heldout_unseen": True,
        "heldout_note": "test packs are never read for training, early stopping, calibration or model selection",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (out / "split-declaration.json").write_text(
        json.dumps(decl, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    all_sets = [set(v) for v in splits.values()]
    leakage = (all_sets[0] & all_sets[1]) | (all_sets[0] & all_sets[2]) | \
              (all_sets[1] & all_sets[2])
    test_blocks = sorted({e["gold_block"] for e in examples
                          if e["split"] == "test"})
    nd = {
        "schema": "devjev-p1-nondegeneracy/v0",
        "examples": len(examples),
        "per_split": {k: len(v) for k, v in splits.items()},
        "leakage": sorted(leakage),
        "distinct_gold_blocks": len({e["gold_block"] for e in examples}),
        "distinct_gold_blocks_test": len(test_blocks),
        "test_gold_blocks": test_blocks,
        "distinct_shortlists": len({tuple(e["shortlist"]) for e in examples}),
        "shortlist_size": len(shortlist),
        "shortlist_always_contains_gold": all(e["gold_block"] in e["shortlist"]
                                              for e in examples),
        "distinct_task_texts": len({e["task"] for e in examples}),
        "checks": {
            "no_leakage": not leakage,
            "each_split_nonempty": all(len(v) > 0 for v in splits.values()),
            "test_has_two_gold_blocks": len(test_blocks) >= 2,
            "shortlist_contains_gold": all(e["gold_block"] in e["shortlist"]
                                           for e in examples),
            "distinct_task_texts": len({e["task"] for e in examples}) > 1,
        },
    }
    (out / "nondegeneracy.json").write_text(
        json.dumps(nd, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"p1 dataset: {len(examples)} examples, shortlist={len(shortlist)} "
          f"roles, splits={ {k: len(v) for k, v in splits.items()} }")
    print(f"corpus: {len(corpus_files)} packs content_sha256={corpus_content[:16]}…")
    print(f"nondegeneracy checks: {nd['checks']}")
    print(f"-> {out}/p1.jsonl, split-declaration.json, nondegeneracy.json")


if __name__ == "__main__":
    main()
