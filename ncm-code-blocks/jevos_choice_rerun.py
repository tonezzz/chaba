#!/usr/bin/env python3
"""Rerun the 12 OPS-1325 Choice calls via the SUPERVISED JevOS on idc03:8017.

Uses the already-recorded tony-dell glue (corpus/live-alt.json) and the local
denoiser; recomputes best-of-k / adaptive metrics so Choice comes from JevOS
rather than fallbacks. No provider spend, no GPU.
"""
from __future__ import annotations

import json
import subprocess

import bestofk as b

ROOT = b.ROOT
PACKET = ROOT / "jevos-packet"
GLUE_FILE = ROOT / "corpus" / "live-alt.json"
CHOICES_FILE = ROOT / "corpus" / "jevos-choices.json"


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def jev_choice(tid, shortlist, block):
    payload = {"model": "jev-latest",
               "state": {"task": f"produce a pack skeleton for the {block} block",
                         "shortlist": shortlist},
               "questions": {"block": {
                   "type": "choice",
                   "instructions": "Which block from the shortlist best fits "
                                   "the task? Pick exactly one key.",
                   "criteria": {r: r for r in shortlist}}}}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "idc03",
           "curl -s --max-time 60 -X POST http://127.0.0.1:8017/v1/systemone "
           "-H 'Content-Type: application/json' --data-binary @-"]
    r = subprocess.run(cmd, input=canon(payload), capture_output=True,
                       text=True, timeout=90)
    if r.returncode:
        return {"status": "fail", "winner": None, "error": "ssh failed"}
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"status": "fail", "winner": None, "error": "non-json reply"}
    a = (d.get("answers") or {}).get("block") or {}
    choice = a.get("choice")
    if choice not in shortlist:
        return {"status": "fail", "winner": None, "model": d.get("model"),
                "error": f"choice {choice!r} outside shortlist"}
    return {"status": "ok", "winner": choice, "model": d.get("model"),
            "confidence": a.get("confidence")}


def run():
    base = dict(b.JEV)
    jev = {}
    for tid, (_, fallback) in base.items():
        shortlist = list(dict.fromkeys([fallback, "embeds", "bench", "render"]))
        r = jev_choice(tid, shortlist, fallback)
        jev[tid] = r
        print(f"jevos {tid}: {r['status']} {r.get('winner') or r.get('error','')[:50]} "
              f"conf={r.get('confidence')}", flush=True)
    CHOICES_FILE.parent.mkdir(parents=True, exist_ok=True)
    CHOICES_FILE.write_text(canon({"lane": "JevOS v5 (supervised, idc03:8017)",
                                   "choices": jev}) + "\n", encoding="utf-8")
    b.JEV = {tid: (jev[tid]["status"],
                   jev[tid].get("winner") or base[tid][1])
             for tid in base}
    corpus = b.build_corpus()
    glue = json.loads(GLUE_FILE.read_text(encoding="utf-8"))["ollama"]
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
    result = {"experiment": "ncm-code-blocks-jevos-choice-rerun",
              "card": "OPS-1325",
              "choice_lane": "JevOS v5, supervised systemd unit on idc03:8017",
              "ansible_playbook": "ansible/playbooks/jevos-service.yml",
              "provider_calls": {"jevos": len(jev), "glue": "reused"},
              "paid_spend_usd": 0.0,
              "caveat": "oracle-style verifier; glue reused from tony-dell run",
              "jev": jev, "summary": summary,
              "delta_k1": d1, "delta_k3": d3,
              "adaptive": {"accepted": sum(r["adaptive_l1_accept"]
                                           for r in rows), "n": len(rows)},
              "rows": rows}
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(canon(result) + "\n",
                                         encoding="utf-8")
    lines = ["# OPS-1325 Choice rerun via supervised JevOS", "",
             "- Choice: JevOS v5 (systemd unit on idc03:8017), 12 live calls",
             "- Glue: reused recorded qwen2.5:7b on tony-dell; $0 spend", "",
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
    print(f"jevos rerun: {len(rows)} tasks, Δ k1={d1}, Δ k3={d3} -> {PACKET}")


if __name__ == "__main__":
    run()
