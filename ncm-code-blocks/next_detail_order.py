#!/usr/bin/env python3
"""Local-only DetailFlow-style 'next-detail ordering' toy.

DetailFlow (ByteDance, github.com/ByteVisionLab/DetailFlow) learns a
resolution-aware token order: each subsequent token adds higher-resolution
information. Here we learn an order over pack detail decisions:

  learned order — tokens sorted by how predictable they are from the block
                  role (high predictability = global/coarse first);
  fixed order   — the hand-built L1 need keys -> L2 artifact kinds ->
                  L3 schema -> content values sequence.

Both orders generate tokens sequentially with a prefix- and role-conditioned
Bernoulli model (Laplace backoff), evaluated leave-one-pack-out. This tests
whether a learned resolution order beats the fixed category order despite
sequential error propagation. No provider call, GPU or paid spend.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import structure_content as sc

ROOT = Path(__file__).resolve().parent
PACKET = ROOT / "detail-order-packet"
GROUPS = ("need:", "consume:", "produce:", "schema:", "timeout:",
          "value:", "count:")
ALPHA = 2.0


def group_of(token: str) -> str:
    return next((g for g in GROUPS if token.startswith(g)), "other:")


def entropy(p: float) -> float:
    p = min(1.0, max(0.0, p))
    if p in (0.0, 1.0):
        return 0.0
    return -p * math.log2(p) - (1 - p) * math.log2(1 - p)


def build_orders(records: list[dict], tokens: list[str]):
    # Information gain between the given block role and each detail token:
    # high IG = strongly determined by the coarse block = global/early.
    # Majority accuracy would reward rare always-absent tokens, so use IG.
    n = len(records)
    role_counts = {}
    for r in records:
        role_counts[r["role"]] = role_counts.get(r["role"], 0) + 1
    score = {}
    for t in tokens:
        yes = sum(1 for r in records
                  if (t in r["structure"] or t in r["content"]))
        h_global = entropy(yes / n)
        h_cond = 0.0
        for role, count in role_counts.items():
            group = [r for r in records if r["role"] == role]
            ry = sum(1 for r in group
                     if (t in r["structure"] or t in r["content"]))
            h_cond += (count / n) * entropy(ry / count)
        score[t] = h_global - h_cond
    learned = sorted(tokens, key=lambda t: (-score[t], t))
    def group_rank(t):
        g = group_of(t)
        return GROUPS.index(g) if g in GROUPS else len(GROUPS)
    fixed = sorted(tokens, key=lambda t: (group_rank(t), -score[t], t))
    return learned, fixed, score


def train_model(train: list[dict], order: list[str]):
    cond, base = {}, {}
    for t in order:
        yes = sum(1 for r in train
                  if (t in r["structure"] or t in r["content"]))
        base[t] = (yes + 1.0) / (len(train) + 2.0)
    for r in train:
        role = r["role"]
        present = [t for t in order
                   if (t in r["structure"] or t in r["content"])]
        for i, t in enumerate(present):
            prev = present[i - 1] if i else None
            key = (i, prev, role)
            c = cond.setdefault(key, [0, 0])
            c[0] += 1
            c[1] += 1
        for t in order:
            if t not in present:
                key = (t,)
                c = cond.setdefault(key, [0, 0])
                c[1] += 1
    return {"cond": cond, "base": base}


def generate(model: dict, order: list[str], role: str) -> set:
    cond, base = model["cond"], model["base"]
    out, prev = set(), None
    for i, t in enumerate(order):
        pos, total = cond.get((i, prev, role), (0, 0))
        p = (pos + ALPHA * base[t]) / (total + ALPHA)
        if p >= 0.5:
            out.add(t)
            prev = t
    return out


def group_f1(gold: set, pred: set) -> dict:
    out = {}
    for g in GROUPS:
        gs = {t for t in gold if t.startswith(g)}
        ps = {t for t in pred if t.startswith(g)}
        out[g.rstrip(":")] = sc.f1(gs, ps)
    return out


def run():
    records = sc.build_records()
    # L0 (role) is GIVEN under Variant B — never generate it.
    tokens = sorted({t for r in records for t in r["structure"] | r["content"]
                     if not t.startswith("role:")})
    learned, fixed, score = build_orders(records, tokens)
    print(f"{len(records)} packs, {len(tokens)} detail tokens")
    print("learned first 12:", learned[:12])
    print("fixed first 12:", fixed[:12])
    agg = {name: {"f1": [], "first": [], "groups": {g.rstrip(':'): []
            for g in GROUPS}} for name in ("learned", "fixed")}
    for target in records:
        train = [r for r in records if r is not target]
        gold = {t for t in target["structure"] | target["content"]
                if not t.startswith("role:")}
        for name, order in (("learned", learned), ("fixed", fixed)):
            model = train_model(train, order)
            pred = generate(model, order, target["role"])
            agg[name]["f1"].append(sc.f1(gold, pred))
            agg[name]["first"].append(
                1.0 if order[0] in gold and order[0] in pred else 0.0)
            gf = group_f1(gold, pred)
            for g, v in gf.items():
                agg[name]["groups"][g].append(v)
    result = {"experiment": "ncm-code-blocks-next-detail-order",
              "card": "OPS-1325",
              "precedent": "DetailFlow (ByteVisionLab, 2025)",
              "n_packs": len(records), "n_tokens": len(tokens),
              "learned_order_head": learned[:20],
              "fixed_order_head": fixed[:20],
              "metrics": {name: {
                  "token_set_f1": round(sum(v["f1"]) / len(v["f1"]), 4),
                  "first_token_hit": round(sum(v["first"]) / len(v["first"]), 4),
                  "per_group": {g: round(sum(x) / len(x), 4)
                                for g, x in v["groups"].items()}}
                  for name, v in agg.items()},
              "caveats": [
                  "Toy prefix-conditioned Bernoulli model, not NCM",
                  "learned order uses role-predictability as a resolution proxy",
                  "sequential generation still cascades errors",
                  "no provider call, GPU or paid spend"]}
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(sc.canon(result) + "\n",
                                         encoding="utf-8")
    m = result["metrics"]
    lines = ["# Next-detail ordering toy (local)", "",
             f"- {len(records)} packs, {len(tokens)} tokens, "
             "0 provider calls, $0 spend", "",
             "| order | token-set F1 | first-token hit |",
             "| --- | --- | --- |",
             f"| learned (resolution proxy) | {m['learned']['token_set_f1']} "
             f"| {m['learned']['first_token_hit']} |",
             f"| fixed (L1→L2→L3→content) | {m['fixed']['token_set_f1']} "
             f"| {m['fixed']['first_token_hit']} |", "",
             "## Per-group F1", "", "| group | learned | fixed |",
             "| --- | --- | --- |"]
    for g in m["learned"]["per_group"]:
        lines.append(f"| {g} | {m['learned']['per_group'][g]} | "
                     f"{m['fixed']['per_group'][g]} |")
    lines += ["", "## Order heads", "",
              f"- learned: {learned[:12]}", f"- fixed: {fixed[:12]}", "",
              "## Caveats", ""] + [f"- {c}" for c in result["caveats"]] + [""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n",
                                      encoding="utf-8")
    (PACKET / "verdict.json").write_text(json.dumps({
        "verdict": "exploratory", "metrics": m,
        "note": "learned vs fixed detail order; not adoption evidence"},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"next-detail: learned F1={m['learned']['token_set_f1']} "
          f"vs fixed F1={m['fixed']['token_set_f1']} -> {PACKET}")


if __name__ == "__main__":
    run()
