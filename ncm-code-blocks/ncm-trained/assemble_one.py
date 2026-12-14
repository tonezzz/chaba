#!/usr/bin/env python3
"""Assemble one pack skeleton via the hardened composition lane.

JevOS chooses the block; the role-conditioned generator emits detail tokens;
a deterministic schema/compat gate validates the resulting pack.yml.
Writes only artifacts under --out; no pack code is executed. No paid spend.
"""
import argparse
import json
from pathlib import Path

import composition_lane as c
import structure_content as sc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True, help="task description")
    ap.add_argument("--block", default=None, help="fallback block role")
    ap.add_argument("--out", required=True, help="output directory")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    records = sc.build_records()
    roles = sorted({r["role"] for r in records})
    base = a.block or roles[0]
    shortlist = list(dict.fromkeys([base, "embeds", "bench", "render",
                                    "scout"]))
    ch = c.jev_choice(shortlist, a.task)
    block = ch.get("winner") or base
    model, names, role_i, reps = c.load_model()
    tokens = c.lane_tokens(model, names, role_i, block)
    gold = reps[block]["structure"] | reps[block]["content"]
    verdict = c.score(tokens, gold)
    yml = c.pack_yml(tokens, block)
    schema_errors = c.validate_pack(yml)
    ok = verdict["pass"] and not schema_errors
    result = {"task": a.task, "block": block, "jev": ch,
              "detail_tokens": tokens, "verdict": verdict,
              "schema_errors": schema_errors, "accepted": ok,
              "note": "non-executing skeleton; no side effects"}
    (out / "pack.yml").write_text(yml, encoding="utf-8")
    (out / "verdict.json").write_text(c.canon(result) + "\n",
                                      encoding="utf-8")
    (out / "manifest.json").write_text(c.canon({
        "choice": "jevos-v5/idc03", "generator": "runs/rolecond/model.pt",
        "schema": "pack-skeleton-v1"}) + "\n", encoding="utf-8")
    print(f"assembled block={block} jev={ch['status']} "
          f"accepted={ok} -> {out}")


if __name__ == "__main__":
    main()
