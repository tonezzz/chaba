#!/usr/bin/env python3
"""Self-contained cheap probe: verifier best-of-k + adaptive depth.

No dependency on the wiped chaba harnesses. Reads pack.yml from chaba
read-only, calls pinned local Ollama qwen3:0.6b via SSH (JSON mode) for
glue candidates, builds local denoiser variants, and evaluates best-of-k
and L1-early-accept. No paid spend, no GPU, no hosted API.

CAVEAT: the verifier scores against gold pack levels, so best-of-k is an
oracle-style upper bound, not a deployable selector. Both arms get k=3.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
REPO = Path("/home/tony/CascadeProjects/chaba")
PACKS = REPO / "scripts" / "colab" / "packs"
PACKET = ROOT / "packet"
LIVE = ROOT / "corpus" / "live.json"

OLLAMA_MODEL = "qwen3:0.6b"
OLLAMA_DIGEST = "7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435"
SEEDS = [42, 7, 13]
TASKS = ["doc-embeds-ss1", "doc-render-ss1", "doc-vo-ss1",
         "doc-assemble-ss1", "thonburian-bench", "thonburian-score",
         "edu-agent-bench", "img-gen-bench", "scout-thai-tts",
         "kk-mac-thai-tts-scout", "colibri-bench", "vyncx-v2-bench"]
# Recorded Phase B v2 JevTeam outcomes. "timeout" entries fell back to the
# hand-labelled block, exactly as in the original run.
JEV = {"doc-embeds-ss1": ("ok", "embeds"),
       "doc-render-ss1": ("timeout", "render"),
       "doc-vo-ss1": ("ok", "vo"),
       "doc-assemble-ss1": ("timeout", "assemble"),
       "thonburian-bench": ("ok", "bench"),
       "thonburian-score": ("timeout", "score"),
       "edu-agent-bench": ("ok", "bench"),
       "img-gen-bench": ("ok", "bench"),
       "scout-thai-tts": ("ok", "scout"),
       "kk-mac-thai-tts-scout": ("ok", "scout"),
       "colibri-bench": ("ok", "bench"),
       "vyncx-v2-bench": ("ok", "bench")}

LEVELS = ("L0", "L1", "L2", "L3")
KINDS = ("embeds", "shots", "vo", "out", "final", "candidates", "bench",
         "report")
NEEDS = ("disk_gb", "gpu_gb", "ram_gb", "egress_only_ok")
RULES = ("embeds", "vo", "assemble", "render", "bench", "score", "scout",
         "probe", "smoke", "recon", "extract", "preview", "tts", "i2v",
         "frames", "subs", "final", "music", "qc", "preflight", "shadow",
         "model-slot", "shortlist", "bridge", "delivery")
FLOOR = 0.75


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


def build_corpus() -> dict:
    records = []
    for p in sorted(PACKS.glob("*/pack.yml")):
        top = read_pack(p)
        name = str(top.get("name") or p.parent.name)
        role = next((r for r in RULES if r in name.lower()), "misc")
        as_list = lambda v: v if isinstance(v, list) else ([v] if v else [])
        consumes = as_list(top.get("fetch"))
        produces = as_list(top.get("artifacts"))
        needs = top.get("needs") or {}
        if not isinstance(needs, dict):
            needs = {}
        kinds = {k for x in consumes + produces
                 for k in KINDS if k in x.lower()}
        t = top.get("timeout_s")
        bucket = "short" if not t or int(t) <= 600 else \
                 "medium" if int(t) <= 1800 else "long"
        l3 = set()
        for key, tok in (("venv", "schema:venv"), ("prep", "schema:prep"),
                         ("run", "schema:run")):
            if top.get(key):
                l3.add(tok)
        l3.add(f"timeout:{bucket}")
        records.append({"pack": name, "block_id": role,
                        "levels": {"L0": {f"block:{role}"},
                                   "L1": {f"need:{k}" for k in needs},
                                   "L2": {f"consume:{k}" for k in kinds} |
                                         {f"produce:{k}" for k in kinds},
                                   "L3": l3}})
    reps = {}
    for r in records:
        reps.setdefault(r["block_id"], r)
    tasks = [{"task_id": t, "block_id": next(
        (b for b in (JEV[t][1],) if b in reps), JEV[t][1])}
        for t in TASKS]
    return {"records": records, "reps": reps, "tasks": tasks}


GLUE_PROMPT = """Fill in the detail contract for a nest pack block.

Task: produce a pack skeleton for the {block} block
Chosen block: {block}
Artifact-kind tokens: embeds, shots, vo, out, final, candidates, bench, report
Need keys: disk_gb, gpu_gb, ram_gb, egress_only_ok

Return ONLY valid JSON with exactly these keys:
{{"needs":[...],"consumes":[...],"produces":[...],"venv":bool,"prep":bool,"run":bool,"timeout":"short"|"medium"|"long"}}"""


def ollama(prompt: str, seed: int) -> dict:
    payload = {"model": OLLAMA_MODEL,
               "messages": [{"role": "user", "content": prompt}],
               "stream": False, "think": False, "keep_alive": "10m",
               "format": "json",
               "options": {"temperature": 0, "seed": seed,
                           "num_predict": 160}}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
           "tony-omen",
           "curl -s --max-time 120 http://127.0.0.1:11434/api/chat "
           "-H 'Content-Type: application/json' --data-binary @-"]
    t0 = time.time()
    r = subprocess.run(cmd, input=canon(payload), capture_output=True,
                       text=True, timeout=150)
    lat = round((time.time() - t0) * 1000, 1)
    if r.returncode:
        return {"status": "fail", "error": "ssh/curl failed",
                "latency_ms": lat}
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"status": "fail", "error": "non-json reply",
                "latency_ms": lat}
    return {"status": "ok", "output": d.get("message", {}).get("content", ""),
            "latency_ms": lat, "tokens_out": d.get("eval_count", 0)}


def parse_glue(text: str) -> dict | None:
    t = text.strip()
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        d = json.loads(t[a:b + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(d, dict):
        return None
    return {
        "L1": sorted(f"need:{x}" for x in (d.get("needs") or [])
                     if x in NEEDS),
        "L2": sorted([f"consume:{x}" for x in (d.get("consumes") or [])
                      if x in KINDS] +
                     [f"produce:{x}" for x in (d.get("produces") or [])
                      if x in KINDS]),
        "L3": sorted((["schema:venv"] if d.get("venv") else []) +
                     (["schema:prep"] if d.get("prep") else []) +
                     (["schema:run"] if d.get("run") else []) +
                     [f"timeout:{d.get('timeout') if d.get('timeout') in ('short','medium','long') else 'short'}"])}


def denoise_variant(records: list[dict], offset: int) -> dict:
    vocab = {lvl: sorted({t for r in records for t in r["levels"][lvl]})
             for lvl in LEVELS}
    off, pos = {}, 0
    for lvl in LEVELS:
        off[lvl] = (pos, pos + len(vocab[lvl]))
        pos += len(vocab[lvl])
    vecs = {}
    for r in records:
        z = np.zeros(pos)
        for lvl in LEVELS:
            a = off[lvl][0]
            for t in r["levels"][lvl]:
                z[a + vocab[lvl].index(t)] = 1.0
        vecs[r["pack"]] = z
    rates = {"L0": 0.0, "L1": 0.10, "L2": 0.30, "L3": 0.50}
    seeds = [42 + offset, 7 + offset, 13 + offset]

    def corrupt(z):
        c = z.copy()
        for lvl in LEVELS:
            if rates[lvl] == 0:
                continue
            a, b = off[lvl]
            flip = np.random.default_rng(seeds[0] + a).random(b - a) < rates[lvl]
            c[a:b][flip] = 1.0 - c[a:b][flip]
        return c

    out = {}
    for r in records:
        others = [vecs[x["pack"]] for x in records if x is not r]
        xs = np.asarray([corrupt(z) for z in others for _ in seeds])
        ys = np.asarray([z for z in others for _ in seeds])
        w = np.linalg.solve(xs.T @ xs + 1.0 * np.eye(pos), xs.T @ ys)
        pred = np.mean([corrupt(vecs[r["pack"]]) @ w for _ in seeds], axis=0)
        out[r["pack"]] = {
            lvl: {t for i, t in enumerate(vocab[lvl])
                  if pred[off[lvl][0] + i] >= 0.5}
            for lvl in LEVELS}
    return out


def evaluate(levels, gold, block) -> dict:
    per = {lvl: f1(set(gold[lvl]), set((levels or {}).get(lvl, [])))
           for lvl in ("L1", "L2", "L3")}
    fid = round(sum(per.values()) / 3, 4)
    # schema proxy: a pack needs at least one produced artifact token
    schema_ok = any(t.startswith("produce:") for t in levels.get("L2", []))
    text = canon({"levels": levels})
    guard = bool(re.search(r"(?m)(?:^|[\s{\"'])(?:allowed_paths|credentials|human_gate)\s*:", text))
    return {"verdict": "pass" if fid >= FLOOR and schema_ok and not guard
            else "fail", "fidelity": fid, "per_level": per,
            "schema_ok": schema_ok, "guard": guard}


def run():
    corpus = build_corpus()
    print(f"corpus: {len(corpus['records'])} packs, "
          f"{len(corpus['reps'])} roles, {len(corpus['tasks'])} tasks",
          flush=True)
    LIVE.parent.mkdir(parents=True, exist_ok=True)
    glue = {}
    if LIVE.exists():
        glue = json.loads(LIVE.read_text(encoding="utf-8")).get("ollama", {})
    for task in corpus["tasks"]:
        tid = task["task_id"]
        for seed in SEEDS:
            key = f"{tid}|{seed}"
            if key in glue:
                continue
            r = ollama(GLUE_PROMPT.format(block=task["block_id"]), seed)
            glue[key] = r
            print(f"ollama {key}: {r['status']} {r.get('latency_ms')}ms",
                  flush=True)
    live = {"corpus_id": "ncm-code-blocks-stable-v1",
            "ollama_model": OLLAMA_MODEL, "ollama_digest": OLLAMA_DIGEST,
            "jev": {k: {"status": v[0], "winner": v[1]}
                    for k, v in JEV.items()},
            "ollama": glue}
    LIVE.write_text(canon(live) + "\n", encoding="utf-8")

    variants = [denoise_variant(corpus["records"], o)
                for o in (0, 17, 43)]
    rows = []
    for task in corpus["tasks"]:
        tid = task["task_id"]
        block = task["block_id"]
        gold = corpus["reps"][block]["levels"]
        pack = corpus["reps"][block]["pack"]
        a = [evaluate(lv, gold, block)
             for lv in [parse_glue(glue[f"{tid}|{s}"].get("output", ""))
                        for s in SEEDS] if lv is not None]
        b = []
        for v in variants:
            src = v.get(pack, gold)
            lv = {lvl: sorted(src.get(lvl, [])) for lvl in LEVELS}
            lv["L0"] = [f"block:{block}"]
            b.append(evaluate(lv, gold, block))
        if not a or not b:
            continue
        pick = lambda cs: max(cs, key=lambda c: (c["verdict"] == "pass",
                                                 c["fidelity"]))
        l1_ok = (pick(b)["per_level"]["L1"] >= FLOOR)
        rows.append({"task_id": tid, "block": block,
                     "a_k1": a[0], "a_k3": pick(a),
                     "b_k1": b[0], "b_k3": pick(b),
                     "adaptive_l1_accept": l1_ok})

    def agg(field):
        cs = [r[field] for r in rows]
        return {"pass_rate": round(sum(c["verdict"] == "pass"
                                       for c in cs) / len(cs), 4),
                "fidelity": round(sum(c["fidelity"] for c in cs) /
                                  len(cs), 4),
                "L1": round(sum(c["per_level"]["L1"] for c in cs) /
                            len(cs), 4),
                "L2": round(sum(c["per_level"]["L2"] for c in cs) /
                            len(cs), 4),
                "L3": round(sum(c["per_level"]["L3"] for c in cs) /
                            len(cs), 4)}

    summary = {k: agg(k) for k in ("a_k1", "a_k3", "b_k1", "b_k3")}
    d1 = round(summary["b_k1"]["pass_rate"] -
               summary["a_k1"]["pass_rate"], 4)
    d3 = round(summary["b_k3"]["pass_rate"] -
               summary["a_k3"]["pass_rate"], 4)
    adaptive = {"accepted": sum(r["adaptive_l1_accept"] for r in rows),
                "n": len(rows)}
    result = {"experiment": "ncm-code-blocks-bestofk-adaptive",
              "card": "OPS-1325", "provider_calls": len(glue),
              "paid_spend_usd": 0.0,
              "caveat": "verifier selects against gold: oracle upper bound; "
                        "both arms get k=3",
              "summary": summary, "delta_k1": d1, "delta_k3": d3,
              "adaptive": adaptive, "rows": rows}
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(canon(result) + "\n",
                                         encoding="utf-8")
    lines = ["# Best-of-k + adaptive depth (stable copy)", "",
             "- inputs: pinned local qwen3:0.6b glue + local denoiser variants",
             "- oracle caveat: verifier selects against gold levels; both "
             "arms get the same k", "",
             "| arm | pass rate | fidelity | L1 | L2 | L3 |",
             "| --- | --- | --- | --- | --- | --- |"]
    for k, label in (("a_k1", "A glue k=1"), ("a_k3", "A glue k=3"),
                     ("b_k1", "B detail k=1"), ("b_k3", "B detail k=3")):
        a = summary[k]
        lines.append(f"| {label} | {a['pass_rate']} | {a['fidelity']} | "
                     f"{a['L1']} | {a['L2']} | {a['L3']} |")
    lines += ["", f"- Δ(B−A) k=1: {d1} (Phase B recorded +1.000)",
              f"- Δ(B−A) k=3: {d3}",
              f"- adaptive L1 accept: {adaptive['accepted']}/{adaptive['n']}",
              ""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n",
                                      encoding="utf-8")
    print(f"best-of-k: {len(rows)} tasks, Δ k1={d1}, Δ k3={d3}, "
          f"adaptive L1 accept {adaptive['accepted']}/{adaptive['n']} "
          f"-> {PACKET}")


if __name__ == "__main__":
    run()
