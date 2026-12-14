#!/usr/bin/env python3
"""End-to-end Variant B lane: JevOS block choice -> supervised detail -> compat.

No VQ tokenizer. Block choice comes from the supervised JevOS service on
idc03:8017; detail comes from the saved role-conditioned generator; a
deterministic compat checker validates the skeleton. Compared against the
recorded qwen2.5:7b LLM glue arm (live-alt.json) on the same 12 tasks.

Gate declared BEFORE any calls: role-lane verifier pass rate >= glue + 0.10,
zero authority-guard violations. Exploratory — not NCM, no adoption.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402

ROOT = Path(__file__).resolve().parent
PACKET = ROOT / "packet-variantb"
PACKET.mkdir(parents=True, exist_ok=True)
PRE = {"experiment": "ncm-variant-b-lane-no-tokenizer",
       "card": "OPS-1325", "status": "declared before provider calls",
       "gate": {"advantage_over_glue_min": 0.10,
                "guard_violations_max": 0},
       "note": "exploratory; not NCM (no VQ tokenizer), no adoption",
       "paid_spend_usd": 0.0}
(PACKET / "pre-registration.json").write_text(
    json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("pre-registration written", flush=True)

import bestofk as b  # noqa: E402
import structure_content as sc  # noqa: E402

V = 81
NROLE = 24
FORBIDDEN = ("allowed_paths", "tools", "credentials", "human_gate",
             "permissions", "authorize", "grant_access")


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def jev_choice(task_id, shortlist, block):
    payload = {"model": "jev-latest",
               "state": {"task": f"produce a pack skeleton for the {block} block",
                         "shortlist": shortlist},
               "questions": {"block": {
                   "type": "choice",
                   "instructions": "Which block fits? Pick exactly one key.",
                   "criteria": {r: r for r in shortlist}}}}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "idc03",
           "curl -s --max-time 60 -X POST http://127.0.0.1:8017/v1/systemone "
           "-H 'Content-Type: application/json' --data-binary @-"]
    r = subprocess.run(cmd, input=canon(payload), capture_output=True,
                       text=True, timeout=90)
    if r.returncode:
        return {"status": "fail", "winner": None}
    try:
        d = json.loads(r.stdout)
        a = (d.get("answers") or {}).get("block") or {}
        c = a.get("choice")
        if c not in shortlist:
            return {"status": "fail", "winner": None, "model": d.get("model")}
        return {"status": "ok", "winner": c, "model": d.get("model"),
                "confidence": a.get("confidence")}
    except json.JSONDecodeError:
        return {"status": "fail", "winner": None, "error": "non-json"}


def score(tokens, gold):
    g, p = set(gold), set(tokens)
    tp = len(g & p)
    f1 = 2 * tp / (len(g) + len(p)) if g or p else 1.0
    produce = any(t.startswith("produce:") for t in p)
    need = any(t.startswith("need:") for t in p)
    guard = [k for k in FORBIDDEN if any(k in t for t in p)]
    compat = produce and need
    return {"fidelity": round(f1, 4), "schema_ok": produce,
            "compat_ok": compat, "guard": guard,
            "pass": f1 >= 0.5 and compat and not guard}


def main():
    names = json.load(open(ROOT / "data-pack/vocab.json", encoding="utf-8"))
    roles = json.load(open(ROOT / "data-pack/roles.json", encoding="utf-8"))
    role_i = {r: i for i, r in enumerate(roles)}
    model = torch.nn.Sequential(
        torch.nn.Linear(NROLE + V, 256), torch.nn.ReLU(),
        torch.nn.Linear(256, 256), torch.nn.ReLU(),
        torch.nn.Linear(256, V))
    model.load_state_dict(torch.load(ROOT / "runs/rolecond/model.pt",
                                     map_location="cpu", weights_only=True))
    model.eval()
    records = sc.build_records()
    reps = {}
    for r in records:
        reps.setdefault(r["role"], r)

    glue = json.loads((ROOT.parent / "corpus" / "live-alt.json").read_text(
        encoding="utf-8"))["ollama"]
    live, rows = {}, []
    for tid, (_, fallback) in b.JEV.items():
        shortlist = list(dict.fromkeys([fallback, "embeds", "bench", "render"]))
        ch = jev_choice(tid, shortlist, fallback)
        live[tid] = ch
        block = ch.get("winner") or fallback
        gold = reps[block]["structure"] | reps[block]["content"]
        with torch.no_grad():
            r1h = torch.nn.functional.one_hot(
                torch.tensor(role_i[block]), NROLE).float().unsqueeze(0)
            pred = (model(torch.cat([r1h, torch.zeros(1, V)], dim=1)) > 0)
        toks = [names[i] for i in range(V) if bool(pred[0, i])]
        lane = score(toks, gold)
        gtok = b.parse_glue(glue.get(f"{tid}|42", {}).get("output", ""))
        baseline = score(gtok["L1"] + gtok["L2"] + gtok["L3"], gold) \
            if gtok else score([], gold)
        rows.append({"task_id": tid, "block": block,
                     "jev": ch, "lane": lane, "glue": baseline})
        print(f"{tid}: block={block} lane_pass={lane['pass']} "
              f"glue_pass={baseline['pass']}", flush=True)

    lp = sum(r["lane"]["pass"] for r in rows) / len(rows)
    gp = sum(r["glue"]["pass"] for r in rows) / len(rows)
    guard = sum(bool(r["lane"]["guard"]) for r in rows)
    gate = {"advantage": round(lp - gp, 4),
            "guard": guard,
            "pass": (lp - gp >= PRE["gate"]["advantage_over_glue_min"]
                     and guard <= PRE["gate"]["guard_violations_max"])}
    result = {"experiment": PRE["experiment"], "card": "OPS-1325",
              "pre_registration": PRE, "jev": live,
              "lane_pass_rate": round(lp, 4),
              "glue_pass_rate": round(gp, 4),
              "gate": gate, "rows": rows,
              "verdict": "watch" if gate["pass"] else "stop",
              "note": "exploratory end-to-end lane; not NCM; no adoption"}
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Variant B lane: lane={lp} glue={gp} advantage={gate['advantage']} "
          f"gate={gate['pass']} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
