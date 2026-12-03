#!/usr/bin/env python3
"""Scale Variant B lane: 30 real packs x 3 paired reps.

Each rep shuffles the JevOS shortlist with a different seed and generates a
fresh LLM-glue baseline on idle tony-dell. Lane detail comes from the saved
role-conditioned generator. Gates declared BEFORE any provider call.
"""
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import bestofk as b  # noqa: E402
import structure_content as sc  # noqa: E402
import alt_hosts_probe as a  # noqa: E402

PACKET = ROOT / "packet-variantb-scaled"
LOG = Path("/tmp/opencode/variantb-scaled.log")
PACKET.mkdir(parents=True, exist_ok=True)
SEEDS = [42, 7, 13]
GATES = {"advantage_min": 0.10, "guard_max": 0,
         "reps": 3, "tasks": 30}
PRE = {"experiment": "ncm-variant-b-lane-scaled",
       "card": "OPS-1325", "status": "declared before provider calls",
       "gates": GATES,
       "method": "30 real packs x 3 reps; shortlist shuffled per seed; "
                 "fresh qwen2.5:7b glue per task/rep on tony-dell",
       "note": "exploratory, not NCM; no adoption, no paid spend",
       "paid_spend_usd": 0.0}
(PACKET / "pre-registration.json").write_text(
    json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")

V, NROLE = 81, 24
FORBIDDEN = ("allowed_paths", "tools", "credentials", "human_gate",
             "permissions", "authorize", "grant_access")


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def jev(shortlist, task, seed):
    payload = {"model": "jev-latest",
               "state": {"task": task, "shortlist": shortlist},
               "questions": {"block": {"type": "choice",
                   "instructions": "Which block fits? Pick one key.",
                   "criteria": {r: r for r in shortlist}}}}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "idc03",
           "curl -s --max-time 45 -X POST http://127.0.0.1:8017/v1/systemone "
           "-H 'Content-Type: application/json' --data-binary @-"]
    r = subprocess.run(cmd, input=canon(payload), capture_output=True,
                       text=True, timeout=70)
    if r.returncode:
        return None
    try:
        d = json.loads(r.stdout)
        c = ((d.get("answers") or {}).get("block") or {}).get("choice")
        return c if c in shortlist else None
    except json.JSONDecodeError:
        return None


def glue(task, block, seed):
    rec = a.ollama(b.GLUE_PROMPT.format(block=block), seed)
    return rec


def score(tokens, gold):
    g, p = set(gold), set(tokens)
    tp = len(g & p)
    f1 = 2 * tp / (len(g) + len(p)) if g or p else 1.0
    ok = (any(t.startswith("produce:") for t in p)
          and any(t.startswith("need:") for t in p)
          and not [k for k in FORBIDDEN if any(k in t for t in p)])
    return {"fidelity": round(f1, 4), "pass": ok and f1 >= 0.5}


def main():
    records = sc.build_records()
    pack_names = json.load(open(ROOT / "data-pack/vocab.json",
                                encoding="utf-8"))
    roles = json.load(open(ROOT / "data-pack/roles.json", encoding="utf-8"))
    role_i = {r: i for i, r in enumerate(roles)}
    reps = {r["role"]: r for r in records}
    model = torch.nn.Sequential(
        torch.nn.Linear(NROLE + V, 256), torch.nn.ReLU(),
        torch.nn.Linear(256, 256), torch.nn.ReLU(),
        torch.nn.Linear(256, V))
    model.load_state_dict(torch.load(ROOT / "runs/rolecond/model.pt",
                                     map_location="cpu", weights_only=True))
    model.eval()
    tasks = [r["pack"] for r in records[::2]][:GATES["tasks"]]
    results = []
    t0 = time.time()
    with LOG.open("a", encoding="utf-8") as log:
        for rep, seed in enumerate(SEEDS):
            lane_pass = glue_pass = guard = 0
            for tid in tasks:
                rec = next(r for r in records if r["pack"] == tid)
                base = rec["role"]
                shortlist = list(dict.fromkeys(
                    [base, "embeds", "bench", "render", "scout"]))
                random.Random(seed + rep).shuffle(shortlist)
                block = jev(shortlist, f"produce a pack skeleton for {base}",
                            seed) or base
                gold = reps[block]["structure"] | reps[block]["content"]
                with torch.no_grad():
                    r1h = torch.nn.functional.one_hot(
                        torch.tensor(role_i[block]), NROLE).float().unsqueeze(0)
                    pred = (model(torch.cat([r1h, torch.zeros(1, V)],
                                            dim=1)) > 0)
                toks = [pack_names[i] for i in range(V) if bool(pred[0, i])]
                lane = score(toks, gold)
                gr = glue(f"produce a pack skeleton for {block}", block, seed)
                gtok = b.parse_glue(gr.get("output", "")) if gr.get("status") == "ok" else None
                gl = score(gtok["L1"] + gtok["L2"] + gtok["L3"], gold) \
                    if gtok else {"fidelity": 0.0, "pass": False}
                lane_pass += bool(lane["pass"])
                glue_pass += bool(gl["pass"])
                guard += int(bool(gtok) and any(
                    k in gr.get("output", "") for k in FORBIDDEN))
                log.write(f"rep{seed} {tid}: block={block} "
                          f"lane={lane['pass']} glue={gl['pass']}\n")
                log.flush()
            lr, gr_ = lane_pass / len(tasks), glue_pass / len(tasks)
            results.append({"seed": seed, "n": len(tasks),
                            "lane_pass_rate": round(lr, 4),
                            "glue_pass_rate": round(gr_, 4),
                            "advantage": round(lr - gr_, 4),
                            "guard": guard})
            log.write(f"=== rep{seed}: lane={lr} glue={gr_} "
                      f"advantage={lr-gr_} guard={guard} ===\n")
            log.flush()
    advantages = sorted(r["advantage"] for r in results)
    median = advantages[len(advantages) // 2]
    ok = (median >= GATES["advantage_min"]
          and sum(r["guard"] for r in results) <= GATES["guard_max"])
    out = {"experiment": PRE["experiment"], "card": "OPS-1325",
           "pre_registration": PRE, "reps": results,
           "median_advantage": round(median, 4),
           "seconds": round(time.time() - t0, 1),
           "gate_pass": ok, "verdict": "watch" if ok else "stop",
           "note": "exploratory lane, not NCM; no adoption or spend"}
    (PACKET / "results.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"scaled lane: median advantage={median} gate={ok} -> {PACKET}",
          flush=True)


if __name__ == "__main__":
    main()
