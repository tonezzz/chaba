#!/usr/bin/env python3
"""Local-only depth ablation: 1, 2 or 4 detail groups.

Follows the hcr-core per-level error-compounding warning and our two
local findings (two-stage helps outline but hurts content; fixed order loses
the last group). Compares generating all detail tokens in one parallel pass
(1 group), two groups (structure then content), or four groups
(needs -> artifact kinds -> schema -> content).

Each group is predicted from the GIVEN block role plus the previously
generated groups (gold during training, predicted at inference — so exposure
bias / cascade is real). No provider call, GPU or paid spend.
"""
from __future__ import annotations

import json

import numpy as np

import structure_content as sc

ROOT = Path = __import__("pathlib").Path(__file__).resolve().parent
PACKET = ROOT / "depth-packet"


def group_of(t):
    for g in ("need:", "consume:", "produce:", "schema:", "timeout:",
              "value:", "count:"):
        if t.startswith(g):
            return g
    return "other:"


def make_groups(tokens, depth):
    kinds = ("consume:", "produce:")
    if depth == 1:
        return [list(tokens)]
    if depth == 2:
        return [[t for t in tokens if group_of(t) in
                 ("need:", "consume:", "produce:", "schema:")],
                [t for t in tokens if group_of(t) in
                 ("timeout:", "value:", "count:", "other:")]]
    return [[t for t in tokens if group_of(t) == "need:"],
            [t for t in tokens if group_of(t) in kinds],
            [t for t in tokens if group_of(t) == "schema:"],
            [t for t in tokens if group_of(t) in
             ("timeout:", "value:", "count:", "other:")]]


def predict_depth(records, tokens, groups, target, roles):
    train = [r for r in records if r is not target]
    idx = {t: i for i, t in enumerate(tokens)}
    role_idx = {r: i for i, r in enumerate(roles)}
    n_roles = len(roles)

    def bits(r):
        present = r["structure"] | r["content"]
        return np.array([1.0 if t in present else 0.0 for t in tokens])

    def prefix(r, gi, predicted=None):
        z = bits(r) if predicted is None else predicted
        parts = [np.zeros(n_roles)]
        parts[0][role_idx[r["role"]]] = 1.0
        for g in groups[:gi]:
            parts.append(np.array([z[idx[t]] for t in g]))
        return np.concatenate(parts)

    predicted = np.zeros(len(tokens))
    for gi, group in enumerate(groups):
        X = np.asarray([prefix(r, gi) for r in train])
        Y = np.asarray([[bits(r)[idx[t]] for t in group] for r in train])
        w = np.linalg.solve(X.T @ X + 1.0 * np.eye(X.shape[1]), X.T @ Y)
        x_inf = prefix(target, gi, predicted)
        out = np.clip(x_inf @ w, 0.0, 1.0)
        for j, t in enumerate(group):
            predicted[idx[t]] = 1.0 if out[j] >= 0.5 else 0.0
    gold = bits(target)
    return {t: bool(predicted[idx[t]]) for t in tokens}, gold


def run():
    records = sc.build_records()
    tokens = sorted({t for r in records for t in r["structure"] | r["content"]
                     if not t.startswith("role:")})
    roles = sorted({r["role"] for r in records})
    print(f"{len(records)} packs, {len(tokens)} tokens, {len(roles)} roles")
    result = {"experiment": "ncm-code-blocks-depth-ablation",
              "card": "OPS-1325", "n_packs": len(records),
              "n_tokens": len(tokens),
              "caveats": ["role given under Variant B",
                          "group-conditional ridge with exposure bias",
                          "toy — not NCM quality",
                          "no provider/GPU/paid spend"],
              "depths": {}}
    for depth in (1, 2, 4):
        groups = make_groups(tokens, depth)
        f1s, per_group = [], {g.rstrip(":"): [] for g in
                              ("need:", "consume:", "produce:", "schema:",
                               "timeout:", "value:", "count:")}
        for target in records:
            pred, gold = predict_depth(records, tokens, groups, target, roles)
            f1s.append(sc.f1({t for t in tokens if gold[tokens.index(t)]},
                             {t for t in tokens if pred[t]}))
            for g, values in per_group.items():
                gs = {t for t in tokens if group_of(t) == g + ":" and
                      gold[tokens.index(t)]}
                ps = {t for t in tokens if group_of(t) == g + ":" and pred[t]}
                values.append(sc.f1(gs, ps))
        result["depths"][depth] = {
            "n_groups": len(groups),
            "group_sizes": [len(g) for g in groups],
            "token_set_f1": round(sum(f1s) / len(f1s), 4),
            "per_group": {g: round(sum(v) / len(v), 4)
                          for g, v in per_group.items()}}

    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(sc.canon(result) + "\n",
                                         encoding="utf-8")
    lines = ["# Depth ablation (local, no provider)", "",
             f"- {len(records)} packs, {len(tokens)} detail tokens, "
             "0 provider calls, $0 spend", "",
             "| depth | token-set F1 | group sizes |",
             "| --- | --- | --- |"]
    for d, v in result["depths"].items():
        lines.append(f"| {d} groups | {v['token_set_f1']} | "
                     f"{v['group_sizes']} |")
    lines += ["", "## Per-group F1", "", "| group | 1 | 2 | 4 |",
              "| --- | --- | --- | --- |"]
    gnames = result["depths"][1]["per_group"]
    for g in gnames:
        lines.append(f"| {g} | " + " | ".join(
            str(result["depths"][d]["per_group"][g])
            for d in (1, 2, 4)) + " |")
    lines += ["", "## Caveats", ""] + [f"- {c}" for c in result["caveats"]] + [""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n",
                                      encoding="utf-8")
    (PACKET / "verdict.json").write_text(json.dumps({
        "verdict": "exploratory", "depths": result["depths"],
        "note": "depth vs error propagation; not adoption evidence"},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for d in (1, 2, 4):
        print(f"depth {d}: F1={result['depths'][d]['token_set_f1']}")
    print(f"-> {PACKET}")


if __name__ == "__main__":
    run()
