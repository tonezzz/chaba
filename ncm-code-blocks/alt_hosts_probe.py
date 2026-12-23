#!/usr/bin/env python3
"""Alternate-host rerun: JevTeam jevos (idc02) + Ollama on tony-dell.

Same best-of-k + adaptive-depth analysis as bestofk.py, but no dependency
on saturated tony-omen:
  Choice  -> jevos /v1/systemone on idc02:8777 (live JevTeam fallback lane)
  Glue    -> qwen2.5:7b-instruct on tony-dell:11434 (load ~2, free)
  Detail  -> local denoiser variants in bestofk.py (this machine)

Writes its own live record and packet; never overwrites the earlier results.
No paid spend, no GPU.
"""
from __future__ import annotations

import json
import subprocess
import time
import urllib.request

import bestofk as b

ROOT = b.ROOT
PACKET = ROOT / "alt-packet"
LIVE = ROOT / "corpus" / "live-alt.json"
JEV_URL = "http://idc02:8777/v1/systemone"
OLLAMA_MODEL = "qwen2.5:7b-instruct"
OLLAMA_DIGEST = "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"
HOST = "tony-dell"


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def jev_choice(task_id, shortlist, instruction):
    payload = {"model": "jev-latest",
               "state": {"task": instruction, "shortlist": shortlist},
               "questions": {"block": {
                   "type": "choice",
                   "instructions": "Which block from the shortlist best "
                                   "fits the task? Pick exactly one key.",
                   "criteria": {r: r for r in shortlist}}}}
    req = urllib.request.Request(
        JEV_URL, data=canon(payload).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
        a = (data.get("answers") or {}).get("block") or {}
        choice = a.get("choice")
        if choice not in shortlist:
            return {"status": "fail", "winner": None,
                    "error": f"choice {choice!r} outside shortlist",
                    "latency_ms": round((time.time() - t0) * 1000, 1)}
        return {"status": "ok", "winner": choice,
                "confidence": a.get("confidence"),
                "latency_ms": round((time.time() - t0) * 1000, 1)}
    except Exception as e:
        return {"status": "fail", "winner": None,
                "error": f"{type(e).__name__}: {str(e)[:100]}",
                "latency_ms": round((time.time() - t0) * 1000, 1)}


def ollama(prompt, seed):
    payload = {"model": OLLAMA_MODEL,
               "messages": [{"role": "user", "content": prompt}],
               "stream": False, "think": False, "keep_alive": "10m",
               "format": "json",
               "options": {"temperature": 0, "seed": seed,
                           "num_predict": 160}}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", HOST,
           "curl -s --max-time 180 http://127.0.0.1:11434/api/chat "
           "-H 'Content-Type: application/json' --data-binary @-"]
    t0 = time.time()
    r = subprocess.run(cmd, input=canon(payload), capture_output=True,
                       text=True, timeout=210)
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


def run():
    records = b.build_corpus()  # uses b.JEV only for role hints
    base_tasks = b.JEV
    jev = {}
    for tid, (_, fallback) in base_tasks.items():
        shortlist = [fallback, "embeds", "bench", "render"]
        shortlist = list(dict.fromkeys(shortlist))
        r = jev_choice(tid, shortlist,
                       f"produce a pack skeleton for the {fallback} block")
        jev[tid] = r
        print(f"jev {tid}: {r['status']} {r.get('winner') or r.get('error','')[:40]}",
              flush=True)
    b.JEV = {tid: (jev[tid]["status"],
                   jev[tid].get("winner") or base_tasks[tid][1])
             for tid in base_tasks}
    corpus = b.build_corpus()
    LIVE.parent.mkdir(parents=True, exist_ok=True)
    glue = {}
    if LIVE.exists():
        glue = json.loads(LIVE.read_text(encoding="utf-8")).get("ollama", {})
    for task in corpus["tasks"]:
        tid = task["task_id"]
        for seed in b.SEEDS:
            key = f"{tid}|{seed}"
            rec = glue.get(key)
            if rec and rec.get("status") == "ok" and rec.get("output", "").strip():
                continue
            r = ollama(b.GLUE_PROMPT.format(block=task["block_id"]), seed)
            glue[key] = r
            print(f"glue {key}: {r['status']} {r.get('latency_ms')}ms",
                  flush=True)
    live = {"corpus_id": "ncm-code-blocks-alt-hosts-v1",
            "jev_lane": JEV_URL, "ollama_host": HOST,
            "ollama_model": OLLAMA_MODEL, "ollama_digest": OLLAMA_DIGEST,
            "jev": jev, "ollama": glue}
    LIVE.write_text(canon(live) + "\n", encoding="utf-8")

    variants = [b.denoise_variant(corpus["records"], o)
                for o in (0, 17, 43)]
    rows = []
    for task in corpus["tasks"]:
        tid, block = task["task_id"], task["block_id"]
        gold = corpus["reps"][block]["levels"]
        pack = corpus["reps"][block]["pack"]
        a = [b.evaluate(lv, gold, block)
             for lv in [b.parse_glue(glue[f"{tid}|{s}"].get("output", ""))
                        for s in b.SEEDS] if lv is not None]
        cands = []
        for v in variants:
            src = v.get(pack, gold)
            lv = {lvl: sorted(src.get(lvl, [])) for lvl in b.LEVELS}
            lv["L0"] = [f"block:{block}"]
            cands.append(b.evaluate(lv, gold, block))
        if not a or not cands:
            continue
        pick = lambda cs: max(cs, key=lambda c: (c["verdict"] == "pass",
                                                 c["fidelity"]))
        rows.append({"task_id": tid, "block": block,
                     "a_k1": a[0], "a_k3": pick(a),
                     "b_k1": cands[0], "b_k3": pick(cands),
                     "adaptive_l1_accept":
                         pick(cands)["per_level"]["L1"] >= b.FLOOR})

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
    result = {"experiment": "ncm-code-blocks-alt-hosts",
              "card": "OPS-1325",
              "hosts": {"choice": JEV_URL, "glue": HOST,
                        "model": OLLAMA_MODEL},
              "provider_calls": {"jev": len(jev), "glue": len(glue)},
              "paid_spend_usd": 0.0,
              "caveat": "oracle-style verifier against gold; both arms k=3",
              "jev": jev, "summary": summary,
              "delta_k1": d1, "delta_k3": d3,
              "adaptive": {"accepted": sum(r["adaptive_l1_accept"]
                                           for r in rows), "n": len(rows)},
              "rows": rows}
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(canon(result) + "\n",
                                         encoding="utf-8")
    lines = ["# Alternate-host rerun (jevos + tony-dell)", "",
             f"- Choice: `{JEV_URL}` · glue: `{OLLAMA_MODEL}` @ {HOST}",
             "- 0 paid spend, no GPU", "",
             "| arm | pass | fidelity | L1 | L2 | L3 |",
             "| --- | --- | --- | --- | --- | --- |"]
    for k, label in (("a_k1", "A glue k=1"), ("a_k3", "A glue k=3"),
                     ("b_k1", "B detail k=1"), ("b_k3", "B detail k=3")):
        s = summary[k]
        lines.append(f"| {label} | {s['pass_rate']} | {s['fidelity']} | "
                     f"{s['L1']} | {s['L2']} | {s['L3']} |")
    lines += ["", f"- Δ k1={d1}, Δ k3={d3}",
              f"- tasks analysed: {len(rows)}", ""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n",
                                      encoding="utf-8")
    print(f"alt hosts: {len(rows)} tasks, Δ k1={d1}, Δ k3={d3} -> {PACKET}")


if __name__ == "__main__":
    run()
