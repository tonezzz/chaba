#!/usr/bin/env python3
"""Local-only ChainCoder-style structure/content split toy.

Idea (VITA-Group, ICML 2023, github.com/VITA-Group/ChainCoder): decouple
code into a syntax-only and content-only component, then generate outline
first and details second. Here a pack skeleton is split into:

  structure: block role, need-key presence, artifact-kind presence,
             schema flags, timeout bucket  (the "syntax"/outline)
  content:   quantized need VALUES, exact timeout bucket,
             count flags for fetch/artifacts  (the "fill-in" details)

Compares a single-stage all-bits denoiser with a two-stage model:
  stage 1 predicts structure from corrupted structure;
  stage 2 predicts content from predicted structure + corrupted content.

No provider calls, no GPU, no paid spend. Reads chaba pack.yml read-only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
REPO = Path("/home/tony/CascadeProjects/chaba")
PACKS = REPO / "scripts" / "colab" / "packs"
PACKET = ROOT / "structure-packet"

LEVELS = ("L0", "L1", "L2", "L3")
KINDS = ("embeds", "shots", "vo", "out", "final", "candidates", "bench",
         "report")
NEEDS = ("disk_gb", "gpu_gb", "ram_gb", "egress_only_ok")
RULES = ("embeds", "vo", "assemble", "render", "bench", "score", "scout",
         "probe", "smoke", "recon", "extract", "preview", "tts", "i2v",
         "frames", "subs", "final", "music", "qc", "preflight", "shadow",
         "model-slot", "shortlist", "bridge", "delivery")
FLOOR = 0.75
SEEDS = [42, 7, 13]


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def f1(gold: set, pred: set) -> float:
    if not gold and not pred:
        return 1.0
    if not gold or not pred:
        return 0.0
    tp = len(gold & pred)
    p, r = tp / len(pred), tp / len(gold)
    return round(2 * p * r / (p + r), 4) if p + r else 0.0


def read_pack(path: Path) -> dict:
    top, section, block, block_lines = {}, None, None, []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if block is not None:
            if line.startswith((" ", "\t")):
                block_lines.append(line)
                continue
            top[block] = "\n".join(block_lines)
            block, block_lines = None, []
        indent = len(line) - len(line.lstrip())
        s = line.strip()
        if indent == 0:
            section = None
            if ":" not in s:
                continue
            k, _, v = s.partition(":")
            v = re.split(r"\s+#", v.strip(), maxsplit=1)[0].strip()
            if v in ("|", ">"):
                block, block_lines = k.strip(), []
            elif v:
                top[k.strip()] = v
            else:
                top[k.strip()] = None
                section = k.strip()
        elif section:
            if s.startswith("- "):
                if not isinstance(top.get(section), list):
                    top[section] = []
                top[section].append(s[2:].strip())
            elif ":" in s:
                k, _, v = s.partition(":")
                if not isinstance(top.get(section), dict):
                    top[section] = {}
                top[section][k.strip()] = v.strip()
    if block is not None:
        top[block] = "\n".join(block_lines)
    return top


def as_list(v):
    return v if isinstance(v, list) else ([v] if v else [])


def num(v):
    try:
        return float(str(v))
    except (TypeError, ValueError):
        return None


def build_records() -> list[dict]:
    out = []
    for p in sorted(PACKS.glob("*/pack.yml")):
        top = read_pack(p)
        name = str(top.get("name") or p.parent.name)
        role = next((r for r in RULES if r in name.lower()), "misc")
        needs = top.get("needs") or {}
        if not isinstance(needs, dict):
            needs = {}
        fetch, arts = as_list(top.get("fetch")), as_list(top.get("artifacts"))
        kinds = {k for x in fetch + arts for k in KINDS if k in x.lower()}
        t = num(top.get("timeout_s"))
        bucket = "short" if t is None or t <= 600 else \
                 "medium" if t <= 1800 else "long"

        structure = {f"role:{role}"}
        structure |= {f"need:{k}" for k in needs if k.lower() in
                      [n.lower() for n in NEEDS]}
        structure |= {f"consume:{k}" for k in kinds} | \
                     {f"produce:{k}" for k in kinds}
        structure |= {"schema:venv" if top.get("venv") else
                      "schema:novenv"}
        structure |= {"schema:prep" if top.get("prep") else
                      "schema:noprep"}
        structure |= {"schema:run" if top.get("run") else
                      "schema:norun"}
        structure.add(f"timeout:{bucket}")

        content = set()
        for k in NEEDS:
            v = num(needs.get(k))
            if v is None:
                continue
            if k == "gpu_gb":
                b = "0" if v == 0 else "1-8" if v <= 8 else "9+"
            elif k == "ram_gb":
                b = "0-16" if v <= 16 else "17-32" if v <= 32 else "33+"
            else:
                b = "0-10" if v <= 10 else "11-30" if v <= 30 else "31+"
            content.add(f"value:{k}={b}")
        content.add(f"timeout_exact:{int(t) if t is not None else 0}")
        content.add(f"count:fetch={min(len(fetch), 3)}")
        content.add(f"count:artifacts={min(len(arts), 3)}")
        out.append({"pack": name, "role": role, "structure": structure,
                    "content": content})
    return out


def make_vec(items, vocab, offset, dim):
    z = np.zeros(dim)
    for t in items:
        if t in vocab:
            z[offset + vocab.index(t)] = 1.0
    return z


def ridge(xs, ys, dim):
    return np.linalg.solve(np.asarray(xs).T @ np.asarray(xs) +
                           1.0 * np.eye(dim),
                           np.asarray(xs).T @ np.asarray(ys))


def corrupt(z, rate, salt):
    c = z.copy()
    flip = np.random.default_rng(salt).random(len(c)) < rate
    c[flip] = 1.0 - c[flip]
    return c


def unpack(z, vocab, offset):
    return {t for i, t in enumerate(vocab) if z[offset + i] >= 0.5}


def evaluate(records, sv, cv, so, co):
    sdim, cdim = len(sv), len(cv)
    dim = sdim + cdim
    S = {r["pack"]: make_vec(r["structure"], sv, 0, dim) for r in records}
    C = {r["pack"]: make_vec(r["content"], cv, sdim, dim) for r in records}
    metrics = {"single": {"s": [], "c": []}, "staged": {"s": [], "c": []}}
    for target in records:
        others = [r for r in records if r is not target]
        xs_s = [corrupt(S[r["pack"]][:sdim], 0.15, 42 + i)
                for i, r in enumerate(others) for _ in SEEDS]
        ys_s = [S[r["pack"]][:sdim] for r in others for _ in SEEDS]
        w_s = ridge(xs_s, ys_s, sdim)
        xs_c = [corrupt(C[r["pack"]][sdim:], 0.30, 7 + i)
                for i, r in enumerate(others) for _ in SEEDS]
        ys_c = [C[r["pack"]][sdim:] for r in others for _ in SEEDS]
        w_c_single = ridge([np.concatenate([corrupt(S[r["pack"]][:sdim],
                                                    0.15, 42 + i),
                                            corrupt(C[r["pack"]][sdim:],
                                                    0.30, 7 + i)])
                            for i, r in enumerate(others) for _ in SEEDS],
                           [np.concatenate([S[r["pack"]][:sdim],
                                            C[r["pack"]][sdim:]])
                            for r in others for _ in SEEDS], dim)
        # staged stage-2 input: (structure, corrupted content)
        xs_stage2 = [np.concatenate([S[r["pack"]][:sdim],
                                     corrupt(C[r["pack"]][sdim:], 0.30,
                                             7 + i)])
                     for i, r in enumerate(others) for _ in SEEDS]
        w_c_staged = ridge(xs_stage2, ys_c, cdim + sdim)

        gold_s, gold_c = target["structure"], target["content"]
        zs = S[target["pack"]][:sdim]
        zc = C[target["pack"]][sdim:]
        # single-stage: all bits from corrupted full vector
        pred_single = np.mean([
            ridge_predict(w_c_single, np.concatenate([
                corrupt(zs, 0.15, 42 + k), corrupt(zc, 0.30, 7 + k)]))
            for k in range(3)], axis=0)
        ps_single = unpack(pred_single[:sdim], sv, 0)
        pc_single = unpack(pred_single[sdim:], cv, 0)
        # staged: stage 1 predicts structure; stage 2 uses it
        pred_s = np.mean([ridge_predict(w_s, corrupt(zs, 0.15, 42 + k))
                          for k in range(3)], axis=0)
        ps_staged = unpack(pred_s, sv, 0)
        pred_c = np.mean([
            ridge_predict(w_c_staged,
                          np.concatenate([pred_s, corrupt(zc, 0.30, 7 + k)]))
            for k in range(3)], axis=0)
        pc_staged = unpack(pred_c, cv, 0)
        metrics["single"]["s"].append(f1(gold_s, ps_single))
        metrics["single"]["c"].append(f1(gold_c, pc_single))
        metrics["staged"]["s"].append(f1(gold_s, ps_staged))
        metrics["staged"]["c"].append(f1(gold_c, pc_staged))
    return {model: {k: round(sum(v) / len(v), 4) for k, v in parts.items()}
            for model, parts in metrics.items()}


def ridge_predict(w, x):
    return np.clip(x @ w, 0.0, 1.0)


def run():
    records = build_records()
    sv = sorted({t for r in records for t in r["structure"]})
    cv = sorted({t for r in records for t in r["content"]})
    sweep = sorted(((sum(1 for r in records if t in r["structure"]), t)
                    for t in sv), reverse=True)[:10]
    metrics = evaluate(records, sv, cv, 0, 0)
    result = {
        "experiment": "ncm-code-blocks-structure-content-toy",
        "card": "OPS-1325",
        "precedent": "ChainCoder ICML2023 github.com/VITA-Group/ChainCoder",
        "n_packs": len(records),
        "vocab_sizes": {"structure": len(sv), "content": len(cv)},
        "top_structure_tokens": [f"{t} ({n})" for n, t in sweep],
        "metrics": metrics,
        "caveats": [
            "Toy linear denoisers, not trained NCM",
            "content bits are coarse quantizations, not literal paths",
            "structure/content split is hand-designed from YAML, not AST",
            "no provider call, GPU or paid spend",
        ],
    }
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(canon(result) + "\n",
                                         encoding="utf-8")
    single, staged = metrics["single"], metrics["staged"]
    lines = [
        "# Structure/content split toy (local, ChainCoder-style)", "",
        f"- {len(records)} real packs; vocab structure={len(sv)}, "
        f"content={len(cv)}", "- 0 provider calls, $0 spend", "",
        "| model | structure F1 | content F1 |",
        "| --- | --- | --- |",
        f"| single-stage (all bits) | {single['s']} | {single['c']} |",
        f"| two-stage (outline → details) | {staged['s']} | {staged['c']} |",
        "", "## Top structure tokens (corpus sweep)", "",
    ] + [f"- {x}" for x in result["top_structure_tokens"]] + [
        "", "## Caveats", "",
    ] + [f"- {c}" for c in result["caveats"]] + [""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n",
                                      encoding="utf-8")
    (PACKET / "verdict.json").write_text(json.dumps({
        "verdict": "exploratory", "metrics": metrics,
        "note": "two-stage vs single-stage structure/content F1; "
                "not adoption evidence"}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(f"structure/content: {len(records)} packs, "
          f"single s={single['s']} c={single['c']}, "
          f"staged s={staged['s']} c={staged['c']} -> {PACKET}")


if __name__ == "__main__":
    run()
