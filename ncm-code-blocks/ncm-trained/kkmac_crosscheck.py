#!/usr/bin/env python3
"""12 tasks x 3 reps cross-check with qwen3:8b on KK-Mac Studio.

Runs alongside the tony-dell scaled run. Same lane (JevOS choice + role-
conditioned generator + deterministic compat), faster baseline host.
Gate declared BEFORE any provider call.
"""
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import bestofk as b  # noqa: E402
import structure_content as sc  # noqa: E402

PACKET = ROOT / "packet-kkmac-crosscheck"
PACKET.mkdir(parents=True, exist_ok=True)
SEEDS = [42, 7, 13]
PRE = {"experiment": "ncm-variant-b-kkmac-crosscheck",
       "card": "OPS-1325", "status": "declared before provider calls",
       "gate": {"advantage_min": 0.10, "guard_max": 0},
       "baseline": "qwen3:8b @ KK-Mac Studio 100.108.217.17:11434, JSON mode",
       "note": "cross-check only; different model than tony-dell arm; "
               "no adoption, no paid spend",
       "paid_spend_usd": 0.0}
(PACKET / "pre-registration.json").write_text(
    json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("pre-registration written", flush=True)

V, NROLE = 81, 24
FORBIDDEN = ("allowed_paths", "tools", "credentials", "human_gate",
             "permissions", "authorize", "grant_access")
MAC = "http://100.108.217.17:11434/api/chat"


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def jev(shortlist, task):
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


def mac_glue(block, seed):
    payload = {"model": "qwen3:8b",
               "messages": [{"role": "user", "content":
                             b.GLUE_PROMPT.format(block=block)}],
               "stream": False, "think": False, "format": "json",
               "options": {"temperature": 0, "seed": seed,
                           "num_predict": 160}}
    try:
        req = Request(MAC, data=canon(payload).encode(),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=90) as r:
            d = json.load(r)
        return {"status": "ok", "output": d.get("message", {}).get("content", "")}
    except Exception as e:
        return {"status": "fail", "error": str(e)[:100]}


def score(tokens, gold):
    g, p = set(gold), set(tokens)
    tp = len(g & p)
    f1 = 2 * tp / (len(g) + len(p)) if g or p else 1.0
    ok = (any(t.startswith("produce:") for t in p)
          and any(t.startswith("need:") for t in p)
          and not [k for k in FORBIDDEN if any(k in t for t in p)])
    return {"fidelity": round(f1, 4), "pass": ok and f1 >= 0.5}


def main():
    names = json.load(open(ROOT / "data-pack/vocab.json", encoding="utf-8"))
    roles = json.load(open(ROOT / "data-pack/roles.json", encoding="utf-8"))
    role_i = {r: i for i, r in enumerate(roles)}
    reps = {r["role"]: r for r in sc.build_records()}
    model = torch.nn.Sequential(
        torch.nn.Linear(NROLE + V, 256), torch.nn.ReLU(),
        torch.nn.Linear(256, 256), torch.nn.ReLU(),
        torch.nn.Linear(256, V))
    model.load_state_dict(torch.load(ROOT / "runs/rolecond/model.pt",
                                     map_location="cpu", weights_only=True))
    model.eval()
    out, t0 = [], time.time()
    for rep, seed in enumerate(SEEDS):
        lp = gp = 0
        for tid, (_, fallback) in b.JEV.items():
            sl = list(dict.fromkeys([fallback, "embeds", "bench", "render"]))
            random.Random(seed + rep).shuffle(sl)
            block = jev(sl, f"produce a pack skeleton for {fallback}") or fallback
            gold = reps[block]["structure"] | reps[block]["content"]
            with torch.no_grad():
                r1h = torch.nn.functional.one_hot(
                    torch.tensor(role_i[block]), NROLE).float().unsqueeze(0)
                pred = (model(torch.cat([r1h, torch.zeros(1, V)], dim=1)) > 0)
            toks = [names[i] for i in range(V) if bool(pred[0, i])]
            lane = score(toks, gold)
            gr = mac_glue(block, seed)
            gtok = b.parse_glue(gr.get("output", "")) if gr.get("status") == "ok" else None
            gl = score(gtok["L1"] + gtok["L2"] + gtok["L3"], gold) \
                if gtok else {"fidelity": 0.0, "pass": False}
            lp += bool(lane["pass"])
            gp += bool(gl["pass"])
            print(f"rep{seed} {tid}: block={block} lane={lane['pass']} "
                  f"glue={gl['pass']}", flush=True)
        out.append({"seed": seed, "n": len(b.JEV),
                    "lane": round(lp / len(b.JEV), 4),
                    "glue": round(gp / len(b.JEV), 4),
                    "advantage": round((lp - gp) / len(b.JEV), 4)})
    med = sorted(r["advantage"] for r in out)[1]
    ok = med >= PRE["gate"]["advantage_min"]
    res = {"experiment": PRE["experiment"], "card": "OPS-1325",
           "pre_registration": PRE, "reps": out,
           "median_advantage": med, "seconds": round(time.time() - t0, 1),
           "gate_pass": ok, "verdict": "watch" if ok else "stop",
           "note": "cross-check with different baseline model; no adoption"}
    (PACKET / "results.json").write_text(
        json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"KK-Mac crosscheck: median advantage={med} gate={ok} -> {PACKET}",
          flush=True)


if __name__ == "__main__":
    main()
